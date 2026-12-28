"""From a match to an application the person sends themselves, and what happens afterwards."""

import hashlib
import logging
import re
import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import db, llm, queue
from app.core.errors import AppError
from app.core.llm import LlmError
from app.features.applications import messages, questions, render, tailor
from app.features.applications.schemas import (
    ApplicationState,
    Choice,
    Item,
    Line,
    Overview,
    Section,
    Visa,
)
from app.features.applications.tailor import Draft
from app.features.guide.schemas import Fact
from app.features.jobs.models import Feed, Job
from app.features.jobs.sources import SourceError, greenhouse
from app.features.matching import service as matching
from app.features.matching.models import Application, UserJob
from app.features.profile import english
from app.features.profile.models import FactKind, FactStatus, ProfileFact, SavedAnswer

log = logging.getLogger(__name__)
A_MONTH = 3  # applications written by AI
ANSWERS_A_MONTH = 10  # times AI fills in questions
REMIND_AFTER = timedelta(days=10)
VISA_WORKING_DAYS = 3
ENDED = ("offer", "rejected")  # no more reminders


def get(s: Session, job_id: int, *, change: bool = False) -> tuple[Application, Job]:
    """With `change`, others who want to change it wait until this session ends."""
    query = select(Application).where(Application.job_id == job_id)
    row = s.scalars(query.with_for_update() if change else query).first()
    if row is None:
        raise AppError(404, "not_found")
    return row, s.get_one(Job, job_id)


def own(s: Session) -> list[ProfileFact]:
    """The confirmed facts in the person's own words."""
    query = select(ProfileFact).where(ProfileFact.status == FactStatus.CONFIRMED).order_by(ProfileFact.position)
    return list(s.scalars(query))


def confirmed(s: Session) -> list[ProfileFact]:
    """The same in English, as far as there is an English version. Employers read this."""
    return english.in_english(own(s))


def left_this_month(s: Session, user_id: uuid.UUID) -> int:
    return max(0, A_MONTH - llm.this_month(s, user_id, "tailor"))


# ---------- preparing, in the worker ----------


def start(user_id: uuid.UUID, job_id: int) -> None:
    """Make the application if there is none, and let the worker write it."""
    with db.owned_session(user_id) as s:
        job = s.get(Job, job_id)
        if job is None or job.closed_at is not None:
            raise AppError(404, "job_closed")
        if not tailor.enough(confirmed(s)):
            raise AppError(409, "no_profile")
        row = s.scalars(select(Application).where(Application.job_id == job_id)).first()
        if row is None:
            s.add(Application(job_id=job_id))
        else:
            row.problem = ""
    queue.add("prepare", user_id, job_id)


def _read_form(user_id: uuid.UUID, job_id: int) -> None:
    """The form's questions, where the source publishes them. Without them the person can paste some."""
    with db.owned_session(user_id) as s:
        row, job = get(s, job_id)
        feed = s.get_one(Feed, job.feed_id)
        if row.form_read or feed.source != "greenhouse":
            return
    try:
        found = questions.from_form(greenhouse.fetch_questions(feed.board, job.external_id))
    except (SourceError, KeyError, TypeError, AttributeError, IndexError) as e:
        log.warning("A form of %s couldn't be read: %s", feed.board, type(e).__name__)
        return
    with db.owned_session(user_id) as s:
        row, _ = get(s, job_id, change=True)
        known = {q["key"] for q in row.questions}
        row.questions = [q for q in found if q["key"] not in known] + row.questions
        row.form_read = True


def _prepare(user_id: uuid.UUID, job_id: int) -> str:
    _read_form(user_id, job_id)
    english.fill(user_id)  # what an earlier problem left out; without it the person's own words are used
    with db.owned_session(user_id) as s:
        (row, job), facts, left = get(s, job_id, change=True), confirmed(s), left_this_month(s, user_id)
        row.questions = _prefilled(s, row, facts)
    if not tailor.enough(facts):
        return "no_profile"
    problem, draft = "month_limit", None
    if left:
        try:
            draft, problem = tailor.write(user_id, facts, job), ""
        except LlmError as e:
            problem = e.problem
    if draft or not row.draft or _outdated(row, facts):
        _store(user_id, job_id, draft or tailor.original(facts), by_ai=draft is not None)
    return problem


def _store(user_id: uuid.UUID, job_id: int, draft: Draft, *, by_ai: bool) -> None:
    with db.owned_session(user_id) as s:
        if not queue.wanted(s):
            return  # they changed the text themselves meanwhile
        row, _ = get(s, job_id, change=True)
        row.draft, row.by_ai, row.approved_words = draft.model_dump(), by_ai, []


def _prefilled(s: Session, row: Application, facts: list[ProfileFact]) -> list[dict]:
    return questions.prefill([dict(q) for q in row.questions], facts, list(s.scalars(select(SavedAnswer))))


def _answer(user_id: uuid.UUID, job_id: int) -> str:
    with db.owned_session(user_id) as s:
        (row, job), facts = get(s, job_id), confirmed(s)
        saved = list(s.scalars(select(SavedAnswer).order_by(SavedAnswer.key)))
        used = llm.this_month(s, user_id, "answers")
    if not questions.still_open(row.questions):
        return ""
    if used >= ANSWERS_A_MONTH:
        return "answers_limit"
    try:
        found = questions.answer(user_id, row.questions, job, facts, saved)
    except LlmError as e:
        return e.problem
    with db.owned_session(user_id) as s:
        row, _ = get(s, job_id, change=True)
        # The person may have answered some meanwhile. Theirs stay.
        row.questions = [
            q | dict(zip(("values", "status"), found[q["key"]], strict=True))
            if q["key"] in found and q["status"] == "missing"
            else q
            for q in row.questions
        ]
    return ""


def _report(user_id: uuid.UUID, job_id: int, problem: str) -> None:
    with db.owned_session(user_id) as s:
        row = s.scalars(select(Application).where(Application.job_id == job_id)).first()
        if row:  # they may have deleted it meanwhile
            row.problem = problem


def _report_prepared(user_id: uuid.UUID, job_id: int, problem: str) -> None:
    """The form's questions are a task of their own, so trouble there never costs another letter."""
    _report(user_id, job_id, problem)
    with db.owned_session(user_id) as s:
        row = s.scalars(select(Application).where(Application.job_id == job_id)).first()
        todo = row is not None and not problem and bool(questions.still_open(row.questions))
    if todo:
        queue.add("answers", user_id, job_id)


queue.handlers["prepare"] = queue.Handler(_prepare, _report_prepared)
queue.handlers["answers"] = queue.Handler(_answer, _report)


# ---------- editing ----------


def save_draft(s: Session, job_id: int, draft: Draft, *, stopped: bool = False) -> None:
    """The person's own version. They may leave out any line. `stopped`: they didn't wait for the AI's."""
    row, _ = get(s, job_id, change=True)
    if stopped and not row.by_ai:
        row.problem = queue.LATER
    ids = {str(f.id): f.kind for f in confirmed(s)}
    row.draft = draft.model_copy(
        update={
            "skill_ids": [i for i in dict.fromkeys(draft.skill_ids) if ids.get(i) == FactKind.SKILLS],
            "bullets": [b for b in draft.bullets if ids.get(b.fact_id) == FactKind.BULLET and b.text.strip()],
        }
    ).model_dump()


def english_changed(s: Session, fact: ProfileFact, before: str) -> None:
    """The person corrected a line's English version, so texts that still show the old one get it too."""
    after = (fact.english or {}).get("text", fact.text)
    for row in s.scalars(select(Application).with_for_update()):
        if not row.draft:
            continue
        draft = Draft.model_validate(row.draft)
        for bullet in draft.bullets:
            if bullet.fact_id == str(fact.id) and bullet.text == before:
                bullet.text = after
        if fact.kind == FactKind.SUMMARY:
            draft.summary = "\n\n".join(after if p == before else p for p in draft.summary.split("\n\n"))
        row.draft = draft.model_dump()


english.on_change.append(english_changed)


def paste_questions(s: Session, job_id: int, text: str) -> None:
    row, _ = get(s, job_id, change=True)
    row.questions = row.questions + questions.pasted(text, row.questions)
    row.questions = _prefilled(s, row, confirmed(s))


def save_answers(s: Session, job_id: int, values: dict[str, list[str]], remember: list[str]) -> None:
    """What the person entered counts as confirmed by them."""
    row, _ = get(s, job_id, change=True)
    changed = [dict(q) for q in row.questions]
    saved = {a.key: a for a in s.scalars(select(SavedAnswer))}
    for q in changed:
        if q["key"] not in values or q["personal"]:
            continue
        q["values"] = questions.valid(q, values[q["key"]])
        q["status"] = "ready" if q["values"] else "missing"
        if q["key"] in remember and q["values"]:
            key = "form_" + hashlib.sha256(questions.same_question(q["label"]).encode()).hexdigest()[:40]
            text = "\n".join(q["values"])
            if key in saved:
                saved[key].answer = text
            else:
                s.add(SavedAnswer(key=key, question=q["label"], answer=text))
    row.questions = changed


# ---------- after applying ----------


def set_stage(s: Session, job_id: int, stage: str) -> None:
    row, _ = get(s, job_id, change=True)
    row.stage, row.opened_at = stage, None
    if not stage:  # they clicked by mistake
        row.applied_at = row.remind_at = None
        return
    row.applied_at = row.applied_at or db.now()
    row.remind_at = None if stage in ENDED else db.now() + REMIND_AFTER
    row.visa_remind_at = None


def remind(s: Session, job_id: int, action: str) -> None:
    row, _ = get(s, job_id, change=True)
    if action == "opened" and not row.stage:
        row.opened_at = db.now()
    elif action == "not_yet":
        row.opened_at = None
    elif action == "followed_up" and row.stage and row.stage not in ENDED:
        row.remind_at = db.now() + REMIND_AFTER
    elif action == "stop":
        row.remind_at = None


def after_working_days(start: datetime, days: int = VISA_WORKING_DAYS) -> datetime:
    """Monday to Friday count, holidays are not known."""
    while days:
        start += timedelta(days=1)
        days -= start.weekday() < 5
    return start


def visa(s: Session, job_id: int, action: str) -> None:
    row, _ = get(s, job_id, change=True)
    if action == "asked":
        row.visa_asked_at, row.visa_answer = db.now(), ""
        row.visa_remind_at = after_working_days(row.visa_asked_at)
        return
    row.visa_remind_at = None
    if action == "forget":
        row.visa_asked_at, row.visa_answer = None, ""
    elif action != "stop":
        row.visa_answer = action


# ---------- what the person sees ----------


def _outdated(row: Application, facts: list[ProfileFact]) -> bool:
    draft = row.draft
    used = {draft["headline_id"], *draft["skill_ids"], *(b["fact_id"] for b in draft["bullets"])} - {""}
    return bool(used) and not used & {str(f.id) for f in facts}


def _job(s: Session, row: Application, job: Job) -> dict:
    mark = s.scalar(select(UserJob.mark).where(UserJob.job_id == job.id)) or ""
    return matching.card(job, matching.split(job.location), mark, row.stage or "prepared")


def _sections(facts: list[ProfileFact]) -> list[Section]:
    lines = defaultdict(list)
    names = {f.id: f.organization or f.text for f in facts}
    for f in facts:
        if f.kind == FactKind.BULLET:
            lines[f.parent_id].append(Line(id=str(f.id), original=f.text))
    return [
        Section(
            title=f.text,
            organization=f.organization or names.get(f.parent_id, ""),
            dates=" – ".join(d for d in (f.start, f.end) if d),
            lines=lines[f.id],
        )
        for f in facts
        if lines[f.id]
    ]


def _draft(row: Application, mine: list[ProfileFact], facts: list[ProfileFact]) -> Draft | None:
    """The person's own words that were copied before there was an English version are replaced by it."""
    if not row.draft:
        return None
    draft = Draft.model_validate(row.draft)
    texts = {str(a.id): (a.text, b.text) for a, b in zip(mine, facts, strict=True)}
    for bullet in draft.bullets:
        before, after = texts.get(bullet.fact_id, ("", ""))
        if bullet.text == before:
            bullet.text = after
    if draft.summary == tailor.original(mine).summary:
        draft.summary = tailor.original(facts).summary
    return draft


def _english_lines(mine: list[ProfileFact], status: str) -> list[Fact]:
    lines = english.unconfirmed(mine) + (english.waiting(mine) if status in ("missing", "later") else [])
    return sorted(map(Fact.of, lines), key=lambda f: not f.check_numbers)


def _problem(row: Application, tasks: dict[str, str]) -> str:
    """later: the texts will still be written. rest_later: they are there, and something else is still to come."""
    if tasks.get("prepare") == "later":
        return "rest_later" if row.by_ai else "later"
    return "rest_later" if tasks.get("answers") == "later" else row.problem


def state(user_id: uuid.UUID, job_id: int) -> ApplicationState:
    tasks = queue.waiting(user_id)
    here = {k: how for (k, waiting_for), how in tasks.items() if waiting_for == job_id and k in ("prepare", "answers")}
    with db.owned_session(user_id) as s:
        (row, job), mine = get(s, job_id), own(s)
        facts, status = english.in_english(mine), english.status(mine, tasks.get(("english", None)))
        draft = _draft(row, mine, facts)
        name = next((f.text for f in facts if f.kind == FactKind.CONTACT and f.label == "name"), "")
        letter = "\n\n".join(tailor.paragraphs(draft.letter)) if draft else ""
        return ApplicationState(
            job=_job(s, row, job),
            closed=job.closed_at is not None,
            working=next((k for k in ("prepare", "answers") if here.get(k) == "working"), ""),
            problem=_problem(row, here),
            by_ai=row.by_ai,
            left_this_month=left_this_month(s, user_id),
            draft=draft,
            outdated=draft is not None and _outdated(row, facts),
            headlines=[Choice(id=str(f.id), label="", text=f.text) for f in tailor.headline_choices(facts)],
            summary=tailor.original(facts).summary,
            skills=[Choice(id=str(f.id), label=f.label, text=f.text) for f in facts if f.kind == FactKind.SKILLS],
            sections=_sections(facts),
            unsupported=tailor.check(draft, facts, job, row.approved_words) if draft else {},
            letter_to_copy=f"{render.GREETING}\n\n{letter}\n\n{render.CLOSING}\n{name}" if letter else "",
            english=status,
            english_lines=_english_lines(mine, status),
            questions=row.questions,
            stage=row.stage,
            opened_at=row.opened_at,
            applied_at=row.applied_at,
            remind_at=row.remind_at,
            follow_up=messages.follow_up(job, facts, row.applied_at) if row.applied_at else "",
            visa=Visa(
                message=messages.visa_question(job, facts),
                asked_at=row.visa_asked_at,
                answer=row.visa_answer,
                remind_at=row.visa_remind_at,
            ),
        )


def overview(user_id: uuid.UUID) -> Overview:
    """Every application. Those that need something now come first, then the latest."""
    tasks = queue.waiting(user_id)
    working = {job_id for (kind, job_id), how in tasks.items() if (kind, how) == ("prepare", "working")}
    now, items = db.now(), []
    with db.owned_session(user_id) as s:
        rows = s.execute(
            select(Application, Job)
            .join(Job, Job.id == Application.job_id)
            .order_by(Application.applied_at.desc().nulls_first(), Application.created_at.desc())
        ).all()
        for row, job in rows:
            remind = ""
            if row.opened_at and not row.stage:
                remind = "applied"
            elif row.remind_at and row.remind_at <= now:
                remind = "follow_up"
            elif row.visa_remind_at and row.visa_remind_at <= now and not job.closed_at:
                remind = "visa"
            items.append(
                Item(
                    job=_job(s, row, job),
                    closed=job.closed_at is not None,
                    ready=bool(row.draft) and job.id not in working,
                    working=job.id in working,
                    stage=row.stage,
                    applied_at=row.applied_at,
                    remind=remind,
                )
            )
    items.sort(key=lambda i: not i.remind)
    return Overview(items=items, ready=sum(i.ready and not i.stage and not i.closed for i in items))


# ---------- files ----------


def _slug(text: str) -> str:
    return re.sub(r"\W+", "-", text).strip("-")[:60] or "document"


def file(user_id: uuid.UUID, job_id: int, document: str, form: str) -> tuple[str, bytes]:
    """The name and content of a file, made now and never stored."""
    with db.owned_session(user_id) as s:
        (row, job), mine = get(s, job_id), own(s)
    facts = english.in_english(mine)
    draft = _draft(row, mine, facts)
    if draft is None or _outdated(row, facts):
        raise AppError(409, "not_ready")
    if english.unconfirmed(mine):
        raise AppError(409, "english_unconfirmed")
    problems = tailor.check(draft, facts, job, row.approved_words)
    concerned = [p for p in problems if (p == "letter") == (document == "letter")]
    if concerned:
        raise AppError(409, "unsupported")
    if document == "letter" and not draft.letter.strip():
        raise AppError(409, "not_ready")
    cv = tailor.build_cv(facts, draft)
    if document == "cv":
        content = render.cv_docx(cv) if form == "docx" else render.cv_pdf(cv)
    elif form == "docx":
        content = render.letter_docx(cv, draft.letter)
    else:
        content = render.letter_pdf(cv, draft.letter)
    kind = "CV" if document == "cv" else "Cover-Letter"
    return f"{_slug(cv.name)}-{kind}-{_slug(job.company)}.{form}", content
