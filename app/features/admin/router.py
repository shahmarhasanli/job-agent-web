"""How the site is doing, for its owner: counts and AI use only. No page or call here shows anything about one person."""

import statistics
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.core import db, llm, watch, worker_life
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.queue import Task
from app.features.auth.models import User
from app.features.auth.service import current_user, is_admin
from app.features.jobs.models import Feed, Job

router = APIRouter(prefix="/api/admin", tags=["admin"])
START_TOKENS = 35_000  # what a new person's start uses, until enough people show the real number
ENOUGH = 5  # people, before a number about them says something and nothing about one of them
UNREAD = timedelta(hours=3)  # boards are read every hour


class Purpose(BaseModel):
    purpose: str
    calls: int
    tokens: int


class BrokenBoard(BaseModel):
    name: str
    source: str
    problem: str


class Overview(BaseModel):
    people: int
    new_this_week: int
    active_this_week: int
    steps: dict[str, int]  # how many people got this far
    used_tokens: int
    limit_tokens: int
    people_with_ai: int  # this month
    room_for: int  # how many more people this month's tokens are enough for
    ai_runs: int  # in the last 24 hours
    ai_failed: int  # of those, without a usable answer
    minutes_to_matches: int | None  # usually, from the CV to the first match; None: too few people yet
    purposes: list[Purpose]
    open_jobs: int
    boards: int
    unread_boards: int
    broken_boards: list[BrokenBoard]
    waiting_tasks: int
    longest_wait: int  # minutes
    worker_ok: bool


def admin(user: User = Depends(current_user)) -> User:
    if not is_admin(user):
        raise AppError(404, "not_found")
    return user


def _minutes_to_matches(s: Session) -> int | None:
    """The middle of the people who came in the last 30 days."""

    def first(purpose: str):
        use = llm.LlmUsage
        mine = select(use.user_id, func.min(use.at).label("at")).where(use.purpose == purpose, use.finished)
        return mine.where(use.user_id.is_not(None)).group_by(use.user_id).subquery()

    cv, match = first("read_cv"), first("score")
    pairs = select(cv.c.at, match.c.at).join(match, match.c.user_id == cv.c.user_id)
    times = [
        end - start for start, end in s.execute(pairs.where(cv.c.at > db.now() - timedelta(days=30))) if end > start
    ]
    return round(statistics.median(times).total_seconds() / 60) if len(times) >= ENOUGH else None


@router.get("", dependencies=[Depends(admin)])
def overview() -> Overview:
    week = db.now() - timedelta(days=7)
    with db.session() as s:

        def count(model, *where) -> int:
            return s.scalar(select(func.count()).select_from(model).where(*where))

        this_month = llm.LlmUsage.at >= llm.month()
        used = func.sum(llm.LlmUsage.tokens)
        purposes = s.execute(
            select(llm.LlmUsage.purpose, func.count(), used)
            .where(this_month)
            .group_by(llm.LlmUsage.purpose)
            .order_by(used.desc())
        ).all()
        people = s.scalar(select(func.count(llm.LlmUsage.user_id.distinct())).where(this_month))
        spent, limit = llm.spent(s), get_settings().ai_monthly_tokens
        each = max(1, spent // people) if people >= ENOUGH else START_TOKENS
        runs, failed = watch.ai_runs(s, db.now() - timedelta(days=1))
        unread = or_(Feed.tried_at.is_(None), Feed.tried_at < db.now() - UNREAD)
        broken = s.scalars(select(Feed).where(Feed.enabled, Feed.problem != "").order_by(Feed.name)).all()
        return Overview(
            people=count(User),
            new_this_week=count(User, User.created_at > week),
            active_this_week=count(User, User.seen_at > week),
            # Row-level security hides personal tables from this session. This function only returns five numbers.
            steps=s.execute(text("SELECT site_steps()")).scalar_one(),
            used_tokens=spent,
            limit_tokens=limit,
            people_with_ai=people,
            room_for=max(0, limit - spent) // each,
            ai_runs=runs,
            ai_failed=failed,
            minutes_to_matches=_minutes_to_matches(s),
            purposes=[Purpose(purpose=p, calls=n, tokens=used) for p, n, used in purposes],
            open_jobs=count(Job, Job.closed_at.is_(None)),
            boards=count(Feed, Feed.enabled),
            unread_boards=count(Feed, Feed.enabled, unread),
            broken_boards=[BrokenBoard(name=f.name, source=f.source, problem=f.problem) for f in broken],
            waiting_tasks=count(Task),
            longest_wait=int(watch.longest_wait(s).total_seconds() // 60),
            worker_ok=worker_life.is_alive(s),
        )
