"""Slow work that waits in PostgreSQL for a worker. Features add what they can do to `handlers`."""

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ForeignKey, String, UniqueConstraint, delete, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, aliased, mapped_column

from app.core import db

log = logging.getLogger(__name__)
BEAT = 30  # seconds between two signs of life
STUCK = timedelta(minutes=3)  # no sign of life for so long: the worker must have been restarted
_CLAIM_LOCK = 710_002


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


@dataclass
class Handler:
    run: Callable[[uuid.UUID, int | None], str]  # returns the problem that stopped it, or nothing
    report: Callable[[uuid.UUID, int | None, str], None]  # saves that for the person


handlers: dict[str, Handler] = {}


def add(kind: str, user_id: uuid.UUID, job_id: int | None = None) -> None:
    """Adding the same work twice changes nothing."""
    with db.session() as s:
        values = {"kind": kind, "user_id": user_id, "job_id": job_id, "created_at": db.now()}
        s.execute(insert(Task).values(values).on_conflict_do_nothing())


def waiting(user_id: uuid.UUID) -> set[tuple[str, int | None]]:
    """What is waiting or running for this person."""
    with db.session() as s:
        return {(t.kind, t.job_id) for t in s.scalars(select(Task).where(Task.user_id == user_id))}


def claim() -> Task | None:
    """The oldest waiting task. Each person has one of a kind running, so limits hold and nobody blocks others."""
    other = aliased(Task)
    recent = db.now() - STUCK
    busy = select(other.id).where(other.user_id == Task.user_id, other.kind == Task.kind, other.alive_at > recent)
    free = or_(Task.alive_at.is_(None), Task.alive_at <= recent)
    with db.session() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _CLAIM_LOCK})
        task = s.scalars(select(Task).where(free, ~busy.exists()).order_by(Task.id).limit(1)).first()
        if task:
            task.alive_at = db.now()
        return task


def _stay_alive(task_id: int, done: threading.Event) -> None:
    while not done.wait(BEAT):
        with db.session() as s:
            s.execute(update(Task).where(Task.id == task_id).values(alive_at=db.now()))


def run_next() -> bool:
    """Do one waiting task. False when there is none."""
    task = claim()
    if task is None:
        return False
    handler, done = handlers[task.kind], threading.Event()
    threading.Thread(target=_stay_alive, args=(task.id, done), daemon=True).start()
    try:
        problem = handler.run(task.user_id, task.job_id)
    except Exception as e:
        # Not the message: it can contain personal data.
        log.error("A %s task failed: %s", task.kind, type(e).__name__)
        problem = "failed"
    finally:
        done.set()
    with db.session() as s:
        exists = s.execute(delete(Task).where(Task.id == task.id)).rowcount  # gone when the account was deleted
    if exists:
        handler.report(task.user_id, task.job_id, problem)
    return True
