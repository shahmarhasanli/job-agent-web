import uuid
from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import alerts, db, files, llm, queue
from app.features.auth.models import User
from app.features.guide import cv_file, cv_reader, extract
from app.features.guide.extract import CvText
from app.features.guide.models import CvFile, Guide
from app.features.guide.schemas import QUESTIONS, Fact, Search, State, Step, StoredCv
from app.features.profile import english
from app.features.profile.models import FactStatus, JobSearch, ProfileFact, SavedAnswer

READ = "read_cv"  # the task that reads the stored file
READING_LIMIT = timedelta(minutes=7)  # longer than llm.ask may take, so the server must have been restarted


def get_guide(s: Session, user_id: uuid.UUID) -> Guide:
    start = {"user_id": user_id, "problem": "", "match_problem": "", "unclear": [], "suggestion": {}, "skipped": []}
    s.execute(insert(Guide).values(**start).on_conflict_do_nothing(index_elements=["user_id"]))
    return s.scalars(select(Guide)).one()


def reading(guide: Guide) -> bool:
    return guide.reading_since is not None and guide.reading_since > db.now() - READING_LIMIT


def _step(guide: Guide, busy: bool, facts: list[ProfileFact], search: JobSearch | None, unanswered: list) -> Step:
    if busy:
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


def state(user_id: uuid.UUID) -> State:
    tasks = {kind: how for (kind, _), how in queue.waiting(user_id).items()}
    with db.owned_session(user_id) as s:
        return _state(s, user_id, tasks)


def _state(s: Session, user_id: uuid.UUID, tasks: dict[str, str]) -> State:
    guide = get_guide(s, user_id)
    busy = reading(guide) or tasks.get(READ) == "working"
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
        step=_step(guide, busy, facts, saved, unanswered),
        problem="later" if tasks.get(READ) == "later" else "failed" if stopped else guide.problem,
        english=english.status(facts, tasks.get("english")),
        facts=[Fact.of(f) for f in facts],
        unclear=[u if u["fact_id"] in ids else u | {"fact_id": None} for u in guide.unclear],
        search=search,
        questions=unanswered,
        answers=answers,
        cv_file=StoredCv(kind=file.kind, saved_at=file.saved_at) if file else None,
    )


def busy(user_id: uuid.UUID) -> bool:
    """Whether a CV is being read. One that waits for the AI is replaced by whatever the person gives instead."""
    if queue.waiting(user_id).get((READ, None)) == "working":
        return True
    with db.owned_session(user_id) as s:
        return reading(get_guide(s, user_id))


def claim_reading(user_id: uuid.UUID) -> bool:
    """For a CV that is read in this process. Only one per person at a time."""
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


def _read(user_id: uuid.UUID, cv: CvText, language: str) -> str:
    """Returns the problem that stopped it, or nothing."""
    try:
        facts, unclear, suggestion = cv_reader.read(user_id, cv, language)
    except llm.LlmError as e:
        return e.problem
    except cv_reader.NotACv:
        return "not_a_cv"
    with db.owned_session(user_id) as s:
        guide = s.scalars(select(Guide)).first()
        if guide is None or not queue.wanted(s):
            return ""  # the account was deleted, or they gave another CV meanwhile
        guide.unclear, guide.suggestion = unclear, suggestion.model_dump()
        guide.skipped = [step for step in guide.skipped if step != "cv"]
        replace_facts(s, facts)
    english.start(user_id)
    return ""


def _report(user_id: uuid.UUID, _job_id: int | None, problem: str) -> None:
    with db.owned_session(user_id) as s:
        if guide := s.scalars(select(Guide)).first():
            guide.reading_since, guide.problem = None, problem


def read_text(user_id: uuid.UUID, cv: CvText, language: str) -> None:
    """Runs after the request was answered, in the same process: a text that isn't stored can't wait in the queue."""
    try:
        problem = _read(user_id, cv, language)
    except Exception as e:
        alerts.failed("Reading a CV", e)
        problem = "failed"
    _report(user_id, None, problem)


def start_stored(user_id: uuid.UUID) -> None:
    """Let the worker read the stored file."""
    with db.owned_session(user_id) as s:
        get_guide(s, user_id).problem = ""
    queue.add(READ, user_id)


def _read_stored(user_id: uuid.UUID, _job_id: int | None) -> str:
    try:
        found = cv_file.load(user_id)
    except files.Unavailable:
        return queue.LATER
    if found is None:
        return ""  # they deleted it meanwhile
    with db.session() as s:
        language = s.scalar(select(User.language).where(User.id == user_id))
    try:
        return _read(user_id, extract.read_file(found[1]), language or "en")
    except extract.Unreadable:
        return "failed"


queue.handlers[READ] = queue.Handler(_read_stored, _report)
