"""Slow work that waits in PostgreSQL for a worker. Features add what they can do to `handlers`.

A task that couldn't be done because a service is down stays here and is tried again by itself, for a day. A task whose
worker disappeared is taken by another one.
"""

import logging
import threading
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import ForeignKey, String, UniqueConstraint, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, aliased, mapped_column

from app.core import alerts, db

log = logging.getLogger(__name__)
BEAT = 30  # seconds between two signs of life
STUCK = timedelta(minutes=3)  # no sign of life for so long: the worker must have been restarted
LATER = "unavailable"  # the problem that ends by itself, so the task is tried again
WAITS = (1, 2, 5, 15, 30)  # minutes before each new try; the last one repeats
GIVE_UP = timedelta(days=1)
CRASHES = 3  # a task whose worker stopped so often is probably the reason
_CLAIM_LOCK = 710_002
_current: ContextVar[int | None] = ContextVar("task", default=None)


class Task(db.Base):
    """Shared, because a worker has to see everyone's. It holds no personal text."""

    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("user_id", "job_id", "kind", postgresql_nulls_not_distinct=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(default=db.now)
    alive_at: Mapped[datetime | None]  # while a worker is busy with it
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")  # tries that ended with LATER
    crashes: Mapped[int] = mapped_column(default=0, server_default="0")  # workers that disappeared with it
    due_at: Mapped[datetime] = mapped_column(default=db.now, server_default=func.now())  # not before


@dataclass
class Handler:
    run: Callable[[uuid.UUID, int | None], str]  # returns the problem that stopped it, or nothing
    report: Callable[[uuid.UUID, int | None, str], None]  # saves that for the person, once it is final
    urgent: bool = True  # someone waits for it on the page, so it goes before the others


handlers: dict[str, Handler] = {}


def add(kind: str, user_id: uuid.UUID, job_id: int | None = None) -> None:
    """Adding the same work twice changes nothing, except that work which waits for a new try is tried now."""
    fresh = {"created_at": db.now(), "due_at": db.now(), "attempts": 0}
    row = insert(Task).values(kind=kind, user_id=user_id, job_id=job_id, **fresh)
    with db.session() as s:
        s.execute(
            row.on_conflict_do_update(
                index_elements=["user_id", "job_id", "kind"], set_=fresh, where=Task.alive_at.is_(None)
            )
        )


def waiting(user_id: uuid.UUID) -> dict[tuple[str, int | None], Literal["working", "later"]]:
    """This person's work. "later": a service was down, and it is tried again until it works."""
    with db.session() as s:
        tasks = s.scalars(select(Task).where(Task.user_id == user_id))
        return {(t.kind, t.job_id): "later" if t.attempts else "working" for t in tasks}


def cancel(user_id: uuid.UUID, kind: str, job_id: int | None = None) -> bool:
    """Drop work that waits for a new try, also in the middle of one. Afterwards `wanted` is false there."""
    mine = Task.user_id == user_id, Task.kind == kind, Task.job_id.is_not_distinct_from(job_id)
    with db.session() as s:
        return s.execute(delete(Task).where(*mine, Task.attempts > 0)).rowcount > 0


def current() -> int | None:
    """The id of the task that this code runs for."""
    return _current.get()


def wanted(s: Session) -> bool:
    """Ask before a result is saved, in the same session: false when the person did something else meanwhile."""
    return current() is None or s.scalar(select(Task.id).where(Task.id == current()).with_for_update()) is not None


def wake() -> None:
    """The service works again: try what waits for it now."""
    with db.session() as s:
        s.execute(update(Task).where(Task.attempts > 0, Task.alive_at.is_(None)).values(due_at=db.now()))


def claim(urgent: bool = False) -> Task | None:
    """The next task: urgent ones first (or only those), then the oldest. Each person has one of a kind running, so
    limits hold and nobody blocks others."""
    other = aliased(Task)
    recent = db.now() - STUCK
    busy = select(other.id).where(other.user_id == Task.user_id, other.kind == Task.kind, other.alive_at > recent)
    free = or_(Task.alive_at.is_(None), Task.alive_at <= recent)
    first = Task.kind.in_([kind for kind, handler in handlers.items() if handler.urgent])
    query = select(Task).where(free, Task.due_at <= db.now(), ~busy.exists()).order_by(first.desc(), Task.id)
    with db.session() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _CLAIM_LOCK})
        task = s.scalars((query.where(first) if urgent else query).limit(1)).first()
        if task:
            task.crashes += task.alive_at is not None
            task.alive_at = db.now()
        return task


def _stay_alive(task_id: int, done: threading.Event) -> None:
    while not done.wait(BEAT):
        try:
            with db.session() as s:
                s.execute(update(Task).where(Task.id == task_id).values(alive_at=db.now()))
        except Exception as e:  # one missed sign is no trouble
            log.warning("A task's sign of life failed: %s", type(e).__name__)


def _do(task: Task) -> str:
    if task.crashes >= CRASHES:
        alerts.tell(
            f"A {task.kind} task was given up", f"The worker stopped {CRASHES} times during the same {task.kind} task."
        )
        return "failed"
    done, before = threading.Event(), _current.set(task.id)
    threading.Thread(target=_stay_alive, args=(task.id, done), daemon=True).start()
    try:
        return handlers[task.kind].run(task.user_id, task.job_id)
    except Exception as e:
        alerts.failed(f"A {task.kind} task", e)
        return "failed"
    finally:
        done.set()
        _current.reset(before)


def run_next(urgent: bool = False) -> bool:
    """Do one waiting task. False when there is none."""
    task = claim(urgent)
    if task is None:
        return False
    problem, mine = _do(task), Task.id == task.id
    with db.session() as s:
        if problem == LATER and task.created_at > db.now() - GIVE_UP:
            due = db.now() + timedelta(minutes=WAITS[min(task.attempts, len(WAITS) - 1)])
            s.execute(update(Task).where(mine).values(alive_at=None, attempts=Task.attempts + 1, due_at=due))
            return True
        exists = s.execute(delete(Task).where(mine)).rowcount  # gone when it was cancelled or the account deleted
    if exists:
        handlers[task.kind].report(task.user_id, task.job_id, problem)
    return True
