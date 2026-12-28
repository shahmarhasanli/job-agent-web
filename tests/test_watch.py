"""The owner hears about trouble before people write about it."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core import db, llm, queue, watch
from app.core.config import get_settings
from app.core.llm import LlmUsage
from app.core.queue import Task
from app.features.auth.models import User
from tests import fakes

OWNER = "owner@example.com"


@pytest.fixture
def owner(monkeypatch, outbox):
    monkeypatch.setattr(get_settings(), "admin_email", OWNER)
    outbox.clear()
    return outbox


def runs(*outcomes: str, minutes: int = 5, **values) -> None:
    at = db.now() - timedelta(minutes=minutes)
    with db.session() as s:
        s.add_all(LlmUsage(purpose="score", tokens=1, at=at, finished=True, outcome=o, **values) for o in outcomes)


def subjects(outbox) -> list[str]:
    return [subject for to, subject, _ in outbox if to == OWNER]


def wait(minutes: int, **values) -> None:
    with db.session() as s:
        s.execute(update(Task).values(created_at=db.now() - timedelta(minutes=minutes), **values))


def test_a_quiet_site_says_nothing(owner):
    assert watch.look() is False and owner == []


def test_work_that_waits_too_long(ana, owner):
    queue.add("score", ana.id)
    wait(14)
    watch.look()
    assert owner == []
    wait(20, alive_at=db.now())  # a worker is busy with it
    watch.look()
    assert owner == []
    wait(20, alive_at=None)
    watch.look()
    watch.look()  # the same trouble is told once
    assert subjects(owner) == ["Job agent: Work is waiting"] and "20 minutes" in owner[0][2]


def test_an_ai_that_fails_often(owner):
    runs("failed", "unavailable", "unfit", "failed", minutes=90)  # not in the last hour
    runs("answered", "answered", "answered", "answered", "failed", "")  # one in five, and one still runs
    watch.look()
    assert owner == []
    runs("unfit")
    watch.look()
    assert subjects(owner) == ["Job agent: AI fails often"] and "2 of 6" in owner[0][2]


def test_a_few_failures_say_nothing(owner):
    runs("failed", "failed", "failed", "failed")
    watch.look()
    assert owner == []


@pytest.mark.parametrize(
    ("answers", "outcomes"),
    [
        ([fakes.VERDICT], ["answered"]),
        ([{"wrong": 1}], ["unfit", "unfit"]),
        ([fakes.OFF], ["unavailable"]),
    ],
)
def test_every_run_is_noted(ana, ai, add, answers, outcomes):
    add({})
    with db.session() as s:
        before = set(s.scalars(select(LlmUsage.id)))
    ai.answers = answers
    ana.post("/api/matches/find")
    assert queue.run_next()
    with db.session() as s:
        new = [r for r in s.scalars(select(LlmUsage)) if r.id not in before]
    assert [r.outcome for r in new] == outcomes
    assert all(r.seconds is not None and r.seconds >= 0 for r in new)


def test_the_usual_time_to_matches_needs_five_people(browser, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_email", OWNER)
    client, now = browser(OWNER), db.now()
    for n in range(5):
        assert client.get("/api/admin").json()["minutes_to_matches"] is None
        with db.session() as s:
            s.add(person := User(email=f"p{n}@example.com"))
            s.flush()
            for purpose, ago in (("read_cv", 60), ("score", 60 - 2 * (n + 1))):
                at = now - timedelta(minutes=ago)
                s.add(LlmUsage(user_id=person.id, purpose=purpose, tokens=1000, finished=True, at=at))
    page = client.get("/api/admin").json()
    assert page["minutes_to_matches"] == 6
    assert page["room_for"] == (llm.get_settings().ai_monthly_tokens - 10_000) // 2000
