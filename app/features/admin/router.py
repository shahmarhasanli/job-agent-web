"""How the site is doing, for its owner: counts and AI use only. No page or call here shows anything about one person."""

from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text

from app.core import db, llm, worker_life
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.queue import Task
from app.features.auth.models import User
from app.features.auth.service import current_user, is_admin
from app.features.jobs.models import Feed, Job

router = APIRouter(prefix="/api/admin", tags=["admin"])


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
    purposes: list[Purpose]
    open_jobs: int
    boards: int
    broken_boards: list[BrokenBoard]
    waiting_tasks: int
    worker_ok: bool


def admin(user: User = Depends(current_user)) -> User:
    if not is_admin(user):
        raise AppError(404, "not_found")
    return user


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
        broken = s.scalars(select(Feed).where(Feed.enabled, Feed.problem != "").order_by(Feed.name)).all()
        return Overview(
            people=count(User),
            new_this_week=count(User, User.created_at > week),
            active_this_week=count(User, User.seen_at > week),
            # Row-level security hides personal tables from this session. This function only returns five numbers.
            steps=s.execute(text("SELECT site_steps()")).scalar_one(),
            used_tokens=llm.spent(s),
            limit_tokens=get_settings().ai_monthly_tokens,
            people_with_ai=s.scalar(select(func.count(llm.LlmUsage.user_id.distinct())).where(this_month)),
            purposes=[Purpose(purpose=p, calls=n, tokens=used) for p, n, used in purposes],
            open_jobs=count(Job, Job.closed_at.is_(None)),
            boards=count(Feed, Feed.enabled),
            broken_boards=[BrokenBoard(name=f.name, source=f.source, problem=f.problem) for f in broken],
            waiting_tasks=count(Task),
            worker_ok=worker_life.is_alive(s),
        )
