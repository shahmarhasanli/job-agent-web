"""One person's matches: which jobs to judge next, within their limits, and what they see."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import db, llm, queue
from app.core.llm import LlmError, Problem
from app.features.applications.models import Application
from app.features.auth.models import User
from app.features.guide.schemas import Search
from app.features.guide.service import current_search, get_guide
from app.features.jobs.models import Job
from app.features.matching import ranking, scoring
from app.features.matching.models import UserJob
from app.features.matching.schemas import JobCard, Matches, MoreJobs, ScoredJob

FIRST_DAY, EVERY_DAY = 10, 3  # jobs judged by AI in 24 hours
PARALLEL = 3
PAGE = 20
WAYS = {"remote", "hybrid", "on-site", "onsite", "in-office"}  # not a place, and shown separately


def left_today(s: Session, user_id: uuid.UUID) -> int:
    recent, first = llm.recent(s, user_id, "score")
    limit = FIRST_DAY if first is None or first > db.now() - timedelta(days=1) else EVERY_DAY
    return max(0, limit - recent)


# ---------- scoring ----------


def _todo(user_id: uuid.UUID, search: Search, basis: str, count: int) -> list[list[int]]:
    """The jobs to judge next, as the ids of each role: new ones first, then those judged on an older profile."""
    found = ranking.rank(search)
    with db.owned_session(user_id) as s:
        mine = {r.job_id: r for r in s.scalars(select(UserJob))}
    new, old = [], []
    for match in found:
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
    todo = [[job_id]] if job_id else _todo(user_id, search, scoring.basis(person), count)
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

    # The first runs alone: when AI doesn't work, the others aren't tried.
    problems = [one(ids) for ids in todo[:1]]
    with ThreadPoolExecutor(PARALLEL) as pool:
        # With the task's context, so a restarted task finds the runs of its threads too.
        running = [pool.submit(copy_context().run, one, ids) for ids in todo[1:]]
        problems += [r.result() for r in running]
    return stopped or (Problem.FAILED if problems and all(problems) else "")


def _report(user_id: uuid.UUID, _job_id: int | None, problem: str) -> None:
    with db.owned_session(user_id) as s:
        get_guide(s, user_id).match_problem = problem


queue.handlers["score"] = queue.Handler(_score, _report, urgent=False)


def put(s: Session, user_id: uuid.UUID, job_id: int, **values) -> None:
    """Save something about this job without touching the rest."""
    start = {"mark": "", "can_apply": "", "summary": "", "strengths": [], "gaps": [], "concerns": [], "basis_hash": ""}
    row = insert(UserJob).values(**{"user_id": user_id, "job_id": job_id} | start | values)
    s.execute(row.on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values))


# ---------- what the person sees ----------


def stages(s: Session) -> dict[int, str]:
    """The person's applications: "prepared", or what happened since they applied."""
    return {a.job_id: a.stage or "prepared" for a in s.scalars(select(Application))}


def card(job: Job, locations: list[str], mark: str, application: str = "") -> dict:
    names = ("id", "title", "company", "workplace", "salary", "url", "relocation", "relocation_quote", "posted_at")
    values = {n: getattr(job, n) for n in names} | {"mark": mark, "application": application}
    return values | {"locations": locations, "relocation_quote": job.relocation_quote.lstrip("-•* ")}


def split(location: str) -> list[str]:
    parts = [p.strip() for p in location.split(";")]
    return [p for p in parts if p and p.casefold() not in WAYS]


def matches(user_id: uuid.UUID) -> Matches:
    with db.session() as s:
        left = left_today(s, user_id)
    tasks = {job_id: how for (kind, job_id), how in queue.waiting(user_id).items() if kind == "score"}
    waiting = [job_id for job_id, how in tasks.items() if how == "working"]
    with db.owned_session(user_id) as s:
        guide = get_guide(s, user_id)
        applications = stages(s)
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
                **card(job, split(job.location), mine.mark, applications.get(job.id, "")),
                **{n: getattr(mine, n) for n in ("score", "can_apply", "summary", "strengths", "gaps", "concerns")},
                closed=job.closed_at is not None,
                outdated=mine.basis_hash != basis,
            )
            for mine, job in rows
            if applications.get(job.id, "prepared") == "prepared"  # the others have their own page
        ]
        ever = s.scalar(select(func.count()).select_from(UserJob).where(UserJob.score.is_not(None)))
        return Matches(
            jobs=scored,
            working=None in waiting,
            waiting=[w for w in waiting if w],
            left_today=left,
            problem="later" if "later" in tasks.values() else guide.match_problem,
            has_profile=person is not None,
            first_time=not ever,
        )


def more_jobs(user_id: uuid.UUID, page: int) -> MoreJobs:
    """Jobs that passed the free checks and that the AI hasn't judged for this person."""
    with db.owned_session(user_id) as s:
        search = current_search(s, get_guide(s, user_id))
    ranked = ranking.rank(search)
    with db.owned_session(user_id) as s:
        mine = {r.job_id: r for r in s.scalars(select(UserJob))}
        known = {i for i, r in mine.items() if r.score is not None or r.mark == "hidden"} | set(stages(s))
        found = [m for m in ranked if not any(j.id in known for j in m.role.jobs)]
        shown = found[page * PAGE : (page + 1) * PAGE]
        jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_([m.jobs[0].id for m in shown])))}
    cards = []
    for m in shown:
        job = jobs[m.jobs[0].id]
        locations = list(dict.fromkeys(p for j in m.jobs for p in split(j.location)))
        cards.append(JobCard(**card(job, locations, mine[job.id].mark if job.id in mine else "")))
    return MoreJobs(jobs=cards, total=len(found))
