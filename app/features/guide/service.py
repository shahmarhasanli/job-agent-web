import uuid
from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import alerts, db, llm, queue
from app.features.guide import cv_reader
from app.features.guide.extract import CvText
from app.features.guide.models import CvFile, Guide
from app.features.guide.schemas import QUESTIONS, Fact, Search, State, Step, StoredCv
from app.features.profile import english
from app.features.profile.models import FactStatus, JobSearch, ProfileFact, SavedAnswer

READING_LIMIT = timedelta(minutes=7)  # longer than llm.ask may take, so the server must have been restarted


def get_guide(s: Session, user_id: uuid.UUID) -> Guide:
    start = {"user_id": user_id, "problem": "", "match_problem": "", "unclear": [], "suggestion": {}, "skipped": []}
    s.execute(insert(Guide).values(**start).on_conflict_do_nothing(index_elements=["user_id"]))
    return s.scalars(select(Guide)).one()


def reading(guide: Guide) -> bool:
    return guide.reading_since is not None and guide.reading_since > db.now() - READING_LIMIT


def _step(guide: Guide, facts: list[ProfileFact], search: JobSearch | None, unanswered: list) -> Step:
    if reading(guide):
        return "reading"
    if not facts and "cv" not in guide.skipped:
        return "cv"
    if any(f.status == FactStatus.PENDING for f in facts):
        return "check"
    if search is None and "search" not in guide.skipped:
        return "search"
    if unanswered and "questions" not in guide.skipped:
        return "questions"
    return "done"


def current_search(s: Session, guide: Guide) -> Search:
    """What the person saved, or until then what was suggested from their CV."""
    saved = s.scalars(select(JobSearch)).first()
    return Search.model_validate(saved.settings if saved else guide.suggestion)


def _english(facts: list[ProfileFact], translating: bool) -> str:
    if not english.waiting(facts):
        return "ready"
    if translating:
        return "working"
    return "ready" if english.looks_english(facts) else "missing"


def state(user_id: uuid.UUID) -> State:
    translating = ("english", None) in queue.waiting(user_id)
    with db.owned_session(user_id) as s:
        return _state(s, user_id, translating)


def _state(s: Session, user_id: uuid.UUID, translating: bool) -> State:
    guide = get_guide(s, user_id)
    facts = s.scalars(select(ProfileFact).order_by(ProfileFact.position)).all()
    saved = s.scalars(select(JobSearch)).first()
    answers = {a.key: a.answer for a in s.scalars(select(SavedAnswer)) if a.key in QUESTIONS}
    search = current_search(s, guide)
    if search.salary:
        answers.setdefault("salary", search.salary)
    unanswered = [q for q in QUESTIONS if q not in answers]
    file = s.scalars(select(CvFile)).first()
    ids = {str(f.id) for f in facts}
    stopped = guide.reading_since is not None and not reading(guide)
    return State(
        step=_step(guide, facts, saved, unanswered),
        problem="failed" if stopped else guide.problem,
        english=_english(facts, translating),
        facts=[
            Fact(
                **{c: getattr(f, c) for c in ("kind", "label", "text", "organization", "start", "end", "in_cv")},
                english=f.english or None,
                english_ok=f.english_ok,
                check_numbers=english.numbers_differ(f),
                id=str(f.id),
                parent_id=str(f.parent_id) if f.parent_id else None,
            )
            for f in facts
        ],
        unclear=[u if u["fact_id"] in ids else u | {"fact_id": None} for u in guide.unclear],
        search=search,
        questions=unanswered,
        answers=answers,
        cv_file=StoredCv(kind=file.kind, saved_at=file.saved_at) if file else None,
    )


def claim_reading(user_id: uuid.UUID) -> bool:
    """Only one CV per person is read at a time."""
    with db.owned_session(user_id) as s:
        get_guide(s, user_id)
        free = or_(Guide.reading_since.is_(None), Guide.reading_since < db.now() - READING_LIMIT)
        return s.execute(update(Guide).where(free).values(reading_since=db.now(), problem="")).rowcount == 1


def replace_facts(s: Session, facts: list[ProfileFact]) -> None:
    s.execute(delete(ProfileFact))
    # Parents first, because a child's row points at its parent's.
    level: list[ProfileFact] = [f for f in facts if f.parent_id is None]
    while level:
        s.add_all(level)
        s.flush()
        above = {f.id for f in level}
        level = [f for f in facts if f.parent_id in above]


def read_cv(user_id: uuid.UUID, cv: CvText, language: str) -> None:
    """Runs after the upload was answered. The CV is only in memory here."""
    problem, result = "", None
    try:
        result = cv_reader.read(user_id, cv, language)
    except llm.LlmError as e:
        problem = e.problem
    except cv_reader.NotACv:
        problem = "not_a_cv"
    except Exception as e:
        alerts.failed("Reading a CV", e)
        problem = "failed"
    with db.owned_session(user_id) as s:
        guide = s.scalars(select(Guide)).first()
        if guide is None:
            return  # the account was deleted meanwhile
        guide.reading_since, guide.problem = None, problem
        if result:
            facts, guide.unclear, suggestion = result
            guide.suggestion = suggestion.model_dump()
            guide.skipped = [step for step in guide.skipped if step != "cv"]
            replace_facts(s, facts)
    if result:
        english.start(user_id)
