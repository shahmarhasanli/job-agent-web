"""Notices trouble before people write about it. The worker looks every minute; alerts.py emails each kind once."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import alerts, db
from app.core.llm import ANSWERED, LlmUsage
from app.core.queue import Task

TOO_LONG = timedelta(minutes=15)
FAILING = 0.2  # more than this share of the last hour's AI runs
ENOUGH = 5  # runs before a share says anything


def longest_wait(s: Session) -> timedelta:
    """Of the tasks that no worker is busy with, also those that wait for the AI to work again."""
    oldest: datetime | None = s.scalar(select(func.min(Task.created_at)).where(Task.alive_at.is_(None)))
    return max(db.now() - oldest, timedelta(0)) if oldest else timedelta(0)


def ai_runs(s: Session, since: datetime) -> tuple[int, int]:
    """How many runs ended, and how many of them without a usable answer."""
    failed = func.count().filter(LlmUsage.outcome != ANSWERED)
    ended = select(func.count(), failed).where(LlmUsage.at > since, LlmUsage.outcome != "")
    runs, bad = s.execute(ended).one()
    return runs, bad


def look() -> bool:
    """Returns False: it never needs to run again at once."""
    with db.session() as s:
        wait = longest_wait(s)
        runs, failed = ai_runs(s, db.now() - timedelta(hours=1))
    if wait > TOO_LONG:
        minutes = int(wait.total_seconds() // 60)
        alerts.tell(
            "Work is waiting", f"A task has waited for {minutes} minutes. The owner's page shows how many wait."
        )
    if runs >= ENOUGH and failed / runs > FAILING:
        alerts.tell("AI fails often", f"{failed} of {runs} AI runs in the last hour gave no usable answer.")
    return False
