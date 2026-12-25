"""One person's matches: which jobs to judge next, within their limits, and what they see."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import db, llm
from app.core.llm import LlmError, Problem
from app.features.auth.models import User
from app.features.guide.schemas import Search
from app.features.guide.service import current_search, get_guide
from app.features.jobs.models import Job
from app.features.matching import ranking, scoring
from app.features.matching.models import Task, UserJob
from app.features.matching.schemas import JobCard, Matches, MoreJobs, ScoredJob

log = logging.getLogger(__name__)
FIRST_DAY, EVERY_DAY = 10, 3  # jobs judged by Claude in 24 hours
STUCK = timedelta(minutes=6)  # the worker must have been restarted
PARALLEL = 3
PAGE = 20
WAYS = {"remote", "hybrid", "on-site", "onsite", "in-office"}  # not a place, and shown separately
_CLAIM_LOCK = 710_002


def left_today(s: Session, user_id: uuid.UUID) -> int:
    recent, first = llm.recent(s, user_id, "score")
    limit = FIRST_DAY if first is None or first > db.now() - timedelta(days=1) else EVERY_DAY
    return max(0, limit - recent)


# ---------- the queue ----------


def enqueue(user_id: uuid.UUID, job_id: int | None) -> None:
    with db.session() as s:
        s.execute(insert(Task).values(user_id=user_id, job_id=job_id, created_at=db.now()).on_conflict_do_nothing())


def _claim() -> Task | None:
    """The oldest waiting task of someone who has none running, so nobody gets past their limit or blocks others."""
    alive = Task.started_at > db.now() - STUCK
    busy = select(Task.user_id).where(alive)
    with db.session() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _CLAIM_LOCK})
        waiting = or_(Task.started_at.is_(None), ~alive)
        task = s.scalars(select(Task).where(waiting, Task.user_id.not_in(busy)).order_by(Task.id).limit(1)).first()
        if task:
            task.started_at = db.now()
        return task


def run_next() -> bool:
    """Do one waiting task. False when there is none."""
    task = _claim()
    if task is None:
        return False
    problem = ""
    try:
        problem = _score(task.user_id, task.job_id)
    except Exception as e:
        log.error("Scoring failed: %s", type(e).__name__)  # not the message: it can contain personal data
        problem = Problem.FAILED
    with db.session() as s:
        alive = s.scalar(select(func.count()).select_from(User).where(User.id == task.user_id))
        s.execute(delete(Task).where(Task.id == task.id))
    if alive:
        with db.owned_session(task.user_id) as s:
            get_guide(s, task.user_id).match_problem = problem
    return True


# ---------- scoring ----------


def _todo(s: Session, search: Search, basis: str, count: int) -> list[list[int]]:
    """The jobs to judge next, as the ids of each role: new ones first, then those judged on an older profile."""
    mine = {r.job_id: r for r in s.scalars(select(UserJob))}
    new, old = [], []
    for match in ranking.rank(search):
        rows = [mine[j.id] for j in match.role.jobs if j.id in mine]
        if any(r.mark == "hidden" for r in rows):
            continue
        scored = [r for r in rows if r.score is not None]
        if not scored:
            new.append(match)
        elif all(r.basis_hash != basis for r in scored):
            old.append(match)
    chosen = (ranking.varied(new, count) + old)[:count]
    return [[j.id for j in m.jobs] for m in chosen]


def _score(user_id: uuid.UUID, job_id: int | None) -> str:
    """Returns the problem that stopped it, or nothing."""
    with db.session() as s:
        count = left_today(s, user_id)
        language = s.scalar(select(User.language).where(User.id == user_id))
    if not count:
        return "day_limit"
    with db.owned_session(user_id) as s:
        search = current_search(s, get_guide(s, user_id))
        person = scoring.candidate(s, search)
        if person is None:
            return "no_profile"
        todo = [[job_id]] if job_id else _todo(s, search, scoring.basis(person), count)
    stopped = ""

    def one(ids: list[int]) -> str:
        nonlocal stopped
        if stopped:
            return stopped
        with db.session() as s:
            jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_(ids), Job.closed_at.is_(None)))}
        jobs = [jobs[i] for i in ids if i in jobs]
        if not jobs:
            return ""
        try:
            places = list(dict.fromkeys(j.location for j in jobs if j.location))
            values = scoring.judge(user_id, person, language or "en", jobs[0], places)
        except LlmError as e:
            if e.problem != Problem.FAILED:
                stopped = e.problem  # the others can't work now either
            return e.problem
        with db.owned_session(user_id) as s:
            put(s, user_id, jobs[0].id, scored_at=db.now(), **values)
        return ""

    # The first runs alone, so the others can read the profile from the cache.
    problems = [one(ids) for ids in todo[:1]]
    with ThreadPoolExecutor(PARALLEL) as pool:
        problems += pool.map(one, todo[1:])
    return stopped or (Problem.FAILED if problems and all(problems) else "")


def put(s: Session, user_id: uuid.UUID, job_id: int, **values) -> None:
    """Save something about this job without touching the rest."""
    start = {"mark": "", "can_apply": "", "summary": "", "strengths": [], "gaps": [], "concerns": [], "basis_hash": ""}
    row = insert(UserJob).values(**{"user_id": user_id, "job_id": job_id} | start | values)
    s.execute(row.on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values))


# ---------- what the person sees ----------


def _card(job: Job, locations: list[str], mark: str) -> dict:
    names = ("id", "title", "company", "workplace", "salary", "url", "relocation", "relocation_quote", "posted_at")
    card = {n: getattr(job, n) for n in names}
    return card | {"locations": locations, "mark": mark, "relocation_quote": job.relocation_quote.lstrip("-•* ")}


def _split(location: str) -> list[str]:
    parts = [p.strip() for p in location.split(";")]
    return [p for p in parts if p and p.casefold() not in WAYS]


def matches(user_id: uuid.UUID) -> Matches:
    with db.session() as s:
        left = left_today(s, user_id)
        waiting = s.execute(select(Task.job_id).where(Task.user_id == user_id)).scalars().all()
    with db.owned_session(user_id) as s:
        guide = get_guide(s, user_id)
        search = current_search(s, guide)
        person = scoring.candidate(s, search)
        basis = scoring.basis(person) if person else ""
        rows = s.execute(
            select(UserJob, Job)
            .join(Job, UserJob.job_id == Job.id)
            .where(UserJob.score.is_not(None), UserJob.mark != "hidden")
            .where(or_(Job.closed_at.is_(None), UserJob.mark == "saved"))
            .order_by(UserJob.score.desc(), UserJob.scored_at.desc())
        ).all()
        scored = [
            ScoredJob(
                **_card(job, _split(job.location), mine.mark),
                **{n: getattr(mine, n) for n in ("score", "can_apply", "summary", "strengths", "gaps", "concerns")},
                closed=job.closed_at is not None,
                outdated=mine.basis_hash != basis,
            )
            for mine, job in rows
        ]
        ever = s.scalar(select(func.count()).select_from(UserJob).where(UserJob.score.is_not(None)))
        return Matches(
            jobs=scored,
            working=None in waiting,
            waiting=[w for w in waiting if w],
            left_today=left,
            problem=guide.match_problem,
            has_profile=person is not None,
            first_time=not ever,
        )


def more_jobs(user_id: uuid.UUID, page: int) -> MoreJobs:
    """Jobs that passed the free checks and that Claude hasn't judged for this person."""
    with db.owned_session(user_id) as s:
        search = current_search(s, get_guide(s, user_id))
        mine = {r.job_id: r for r in s.scalars(select(UserJob))}
        known = {i for i, r in mine.items() if r.score is not None or r.mark == "hidden"}
        found = [m for m in ranking.rank(search) if not any(j.id in known for j in m.role.jobs)]
        shown = found[page * PAGE : (page + 1) * PAGE]
        jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_([m.jobs[0].id for m in shown])))}
    cards = []
    for m in shown:
        job = jobs[m.jobs[0].id]
        locations = list(dict.fromkeys(p for j in m.jobs for p in _split(j.location)))
        cards.append(JobCard(**_card(job, locations, mine[job.id].mark if job.id in mine else "")))
    return MoreJobs(jobs=cards, total=len(found))
