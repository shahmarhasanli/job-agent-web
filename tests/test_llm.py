from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import anthropic
import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select, text, update

from app.core import db, llm, mail
from app.core.config import get_settings
from app.core.llm import LlmError, LlmUsage, Problem
from app.features.auth.models import User


class Reply(BaseModel):
    word: str


@pytest.fixture
def ana(browser, claude):
    claude.answers = [{"word": "yes"}]
    browser("ana@example.com")
    with db.session() as s:
        return s.scalars(select(User.id)).one()


def ask(user_id, **options):
    return llm.ask(user_id, "test", "system", "question", Reply, **options)


def rows() -> list[LlmUsage]:
    with db.session() as s:
        return list(s.scalars(select(LlmUsage).order_by(LlmUsage.at)))


def status_error(kind, status, message="no"):
    return kind(message, response=httpx.Response(status, request=httpx.Request("POST", "http://x")), body=None)


def test_the_real_cost_is_recorded(ana, claude):
    assert ask(ana).word == "yes"
    (row,) = rows()
    assert row.finished and row.user_id == ana
    assert row.cost_usd == pytest.approx((1000 * 4 + 2000 * 20) / 1_000_000)


def test_a_call_that_could_pass_the_persons_limit_never_starts(ana, claude, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_person_monthly_usd", 0.079)  # 4000 answer tokens could cost 0.08
    with pytest.raises(LlmError) as e:
        ask(ana)
    assert e.value.problem == Problem.PERSON_LIMIT and claude.asked == [] and rows() == []
    ask(ana, max_tokens=3000)


def test_one_persons_limit_does_not_stop_others(ana, browser, monkeypatch):
    browser("bob@example.com")
    with db.session() as s:
        bob = s.scalars(select(User.id).where(User.email == "bob@example.com")).one()
        s.add(LlmUsage(user_id=ana, purpose="x", model="m", cost_usd=get_settings().ai_person_monthly_usd))
    with pytest.raises(LlmError):
        ask(ana)
    assert ask(bob).word == "yes"


@pytest.mark.parametrize("limit", ["ai_monthly_usd", "ai_person_monthly_usd"])
def test_many_calls_at_once_cannot_pass_a_limit(ana, claude, monkeypatch, limit):
    monkeypatch.setattr(get_settings(), limit, 0.35)
    claude.usage = (0, 4000)  # each uses all it may: 0.08

    def one(_):
        try:
            return ask(ana) is not None
        except LlmError:
            return False

    with ThreadPoolExecutor(10) as pool:
        worked = sum(pool.map(one, range(10)))
    with db.session() as s:
        assert llm.spent(s) <= 0.35
    assert worked == len(claude.asked) == 4


def test_last_month_does_not_count(ana, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_monthly_usd", 0.1)
    ask(ana)
    with pytest.raises(LlmError) as e:
        ask(ana)
    assert e.value.problem == Problem.SITE_LIMIT
    with db.session() as s:
        s.execute(update(LlmUsage).values(at=db.now() - timedelta(days=32)))
    ask(ana)


def test_a_lost_answer_keeps_the_highest_cost(ana, claude):
    claude.answers = [anthropic.APITimeoutError(request=httpx.Request("POST", "http://x"))]
    with pytest.raises(LlmError) as e:
        ask(ana)
    (row,) = rows()
    assert e.value.problem == Problem.UNAVAILABLE and not row.finished and row.cost_usd > 0.08


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (status_error(anthropic.RateLimitError, 429), Problem.UNAVAILABLE),
        (status_error(anthropic.OverloadedError, 529), Problem.UNAVAILABLE),
        (status_error(anthropic.AuthenticationError, 401), Problem.UNAVAILABLE),
        (status_error(anthropic.BadRequestError, 400, "credit balance is too low"), Problem.UNAVAILABLE),
        (status_error(anthropic.BadRequestError, 400), Problem.FAILED),
        (TypeError("Could not resolve authentication method"), Problem.UNAVAILABLE),
    ],
    ids=lambda v: type(v).__name__,
)
def test_a_refused_request_costs_nothing(ana, claude, error, problem):
    claude.answers = [error]
    with pytest.raises(LlmError) as e:
        ask(ana)
    assert e.value.problem == problem and rows()[0].cost_usd == 0


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_answers_fail_and_still_cost(ana, claude, reason):
    claude.stop_reason = reason
    with pytest.raises(LlmError) as e:
        ask(ana)
    assert e.value.problem == Problem.FAILED and rows()[0].cost_usd > 0


def test_a_wrong_answer_is_not_logged(ana, claude, caplog):
    claude.answers = [{"wrong": "PRIVATE"}]
    with pytest.raises(LlmError):
        ask(ana)
    assert "PRIVATE" not in caplog.text


def test_the_owner_is_told_once_per_level(ana, claude, monkeypatch, outbox):
    outbox.clear()
    monkeypatch.setattr(get_settings(), "admin_email", "owner@example.com")
    monkeypatch.setattr(get_settings(), "ai_monthly_usd", 1.0)
    claude.usage = (0, 5000)  # 0.10 a call
    for _ in range(9):
        ask(ana)
    assert [subject for _, subject, _ in outbox] == [
        "AI cost is over 50% of the month's limit",
        "AI cost is over 80% of the month's limit",
    ]

    def fail(*_):
        raise mail.MailFailed

    monkeypatch.setattr(mail, "send", fail)
    with db.session() as s:
        s.execute(text("DELETE FROM settings"))
    assert ask(ana, max_tokens=100).word == "yes"  # email trouble doesn't disturb anyone


def test_deleting_an_account_keeps_the_sites_total(ana, browser, claude):
    ask(ana)
    browser("ana@example.com").delete("/api/account")
    (row,) = rows()
    assert row.user_id is None and row.cost_usd > 0
