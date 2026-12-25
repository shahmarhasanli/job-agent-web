"""Every Claude call goes through `ask`: typed answers, and spending that can't pass a person's or the site's limit.

Before a call, its highest possible cost is written down as if it had been spent. Afterwards the row gets the real
cost. A call that ends without an answer keeps the highest cost, because it may have been billed.
"""

import json
import logging
import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cache

import anthropic
from pydantic import BaseModel, ValidationError
from sqlalchemy import ForeignKey, String, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import alerts, db, mail
from app.core.config import get_settings

log = logging.getLogger(__name__)

# USD per million tokens: input, output, cache read, cache write (5 minutes).
PRICES = {
    "claude-opus-5-6": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-6": (2.0, 10.0, 0.10, 2.5),
}
PDF_PAGE_TOKENS = 8000  # more than a page's picture and text together
ALERTS = (80, 50)  # percent of the site's month
_LOCK = 710_001  # any fixed number: the PostgreSQL lock that makes limit checks take turns


class LlmUsage(db.Base):
    """One Claude call and its cost. No content. Kept without the person when an account is deleted."""

    __tablename__ = "llm_usage"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    at: Mapped[datetime] = mapped_column(default=db.now, index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(60))
    finished: Mapped[bool] = mapped_column(default=False)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float]


class SiteSetting(db.Base):
    """Small facts about the whole site, such as which alerts were sent."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Problem(StrEnum):
    PERSON_LIMIT = "person_limit"  # this person used their month
    SITE_LIMIT = "site_limit"  # the site used its month
    UNAVAILABLE = "unavailable"  # not set up, no credit, overloaded or offline
    FAILED = "failed"  # this one request gave no usable answer


class LlmError(Exception):
    def __init__(self, problem: Problem):
        super().__init__(problem.value)
        self.problem = problem


@cache
def client() -> anthropic.Anthropic:
    # Retrying by itself could bill the same question twice, past the cost written down for it.
    return anthropic.Anthropic(timeout=240, max_retries=0)


def prices() -> tuple[float, float, float, float]:
    model = get_settings().model
    if model not in PRICES:
        raise RuntimeError(f"No price is known for {model}. Add it to llm.PRICES, or the limits can't work.")
    return PRICES[model]


def month() -> datetime:
    return db.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent(s: Session, user_id: uuid.UUID | None = None) -> float:
    """USD this month, for one person or for everyone."""
    query = select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(LlmUsage.at >= month())
    return s.scalar(query.where(LlmUsage.user_id == user_id) if user_id else query)


def recent(s: Session, user_id: uuid.UUID, purpose: str) -> tuple[int, datetime | None]:
    """How many paid calls of a kind this person had in the last 24 hours, and when the very first one was."""
    paid = select(func.count(), func.min(LlmUsage.at)).where(
        LlmUsage.user_id == user_id, LlmUsage.purpose == purpose, LlmUsage.cost_usd > 0
    )
    count = s.execute(paid.where(LlmUsage.at > db.now() - timedelta(days=1))).one()[0]
    return count, s.execute(paid).one()[1]


def this_month(s: Session, user_id: uuid.UUID, purpose: str) -> int:
    """How many paid calls of a kind this person had this month."""
    return s.scalar(
        select(func.count()).where(
            LlmUsage.user_id == user_id, LlmUsage.purpose == purpose, LlmUsage.cost_usd > 0, LlmUsage.at >= month()
        )
    )


def _reserve(user_id: uuid.UUID, purpose: str, worst: float) -> uuid.UUID:
    settings = get_settings()
    with db.session() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK})  # until this transaction ends
        if spent(s) + worst > settings.ai_monthly_usd:
            raise LlmError(Problem.SITE_LIMIT)
        if spent(s, user_id) + worst > settings.ai_person_monthly_usd:
            raise LlmError(Problem.PERSON_LIMIT)
        row = LlmUsage(user_id=user_id, purpose=purpose, model=settings.model, cost_usd=worst)
        s.add(row)
        s.flush()
        return row.id


def _settle(usage_id: uuid.UUID, usage: anthropic.types.Usage | None) -> None:
    """Replace the highest cost with the real one. None: the request was refused, which is free."""
    tokens = (0, 0, 0, 0)
    if usage:
        cache = (usage.cache_read_input_tokens or 0, usage.cache_creation_input_tokens or 0)
        tokens = (usage.input_tokens, usage.output_tokens, *cache)
    values = dict(
        zip(("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"), tokens, strict=True)
    )
    cost = sum(n * price for n, price in zip(tokens, prices(), strict=True)) / 1_000_000
    with db.session() as s:
        s.execute(update(LlmUsage).where(LlmUsage.id == usage_id).values(finished=True, cost_usd=cost, **values))


def _alert() -> None:
    """Tell the owner once a month at each level. Trouble with the email never disturbs the person's request."""
    settings = get_settings()
    if not settings.admin_email:
        return
    with db.session() as s:
        total = spent(s)
        level = next((a for a in ALERTS if total >= settings.ai_monthly_usd * a / 100), None)
        if level is None:
            return
        key = f"ai-alert-{month():%Y-%m}-{level}"
        first = s.scalar(
            insert(SiteSetting).values(key=key, value="sent").on_conflict_do_nothing().returning(SiteSetting.key)
        )
    if first:
        body = (
            f"This month's AI cost is ${total:.2f} of ${settings.ai_monthly_usd:.2f}.\nAt the limit, AI steps stop.\n"
        )
        try:
            mail.send(settings.admin_email, f"AI cost is over {level}% of the month's limit", body)
        except mail.MailFailed:
            log.error("The AI cost alert for %s%% couldn't be emailed", level)


def _send(system: str, content: list[dict], schema: dict, max_tokens: int, effort: str) -> anthropic.types.Message:
    return client().messages.create(
        model=get_settings().model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )


def ask[T: BaseModel](
    user_id: uuid.UUID,
    purpose: str,
    system: str,
    content: str | list[dict],
    answer: type[T],
    *,
    pdf_pages: int = 0,
    max_tokens: int = 4000,
    effort: str = "medium",
) -> T:
    """One question for one person, answered as `answer`. Never call it while a database session is open."""
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    schema = anthropic.transform_schema(answer)
    price_in, price_out, _, price_write = prices()
    # Every token is at least one byte, but two bytes a token is already a safe upper guess for text.
    words = system + json.dumps(schema) + "".join(b["text"] for b in blocks if b["type"] == "text")
    tokens_in = len(words.encode()) / 2 + pdf_pages * PDF_PAGE_TOKENS
    usage_id = _reserve(user_id, purpose, (tokens_in * max(price_in, price_write) + max_tokens * price_out) / 1_000_000)
    try:
        response = _send(system, blocks, schema, max_tokens, effort)
    except (anthropic.APITimeoutError, anthropic.APIConnectionError) as e:
        raise LlmError(Problem.UNAVAILABLE) from e  # it may have been billed, so the highest cost stays
    except (anthropic.BadRequestError, anthropic.RequestTooLargeError, anthropic.UnprocessableEntityError) as e:
        _settle(usage_id, None)
        log.warning("Claude refused a %s request: %s %s", purpose, e.status_code, e.type)
        if "credit balance" not in e.message:
            raise LlmError(Problem.FAILED) from e
        alerts.tell("Claude has no credit left", "The Claude account needs credit. Until then, AI steps don't work.")
        raise LlmError(Problem.UNAVAILABLE) from e
    except (anthropic.AnthropicError, TypeError) as e:  # TypeError: the library found no key
        _settle(usage_id, None)
        alerts.tell("Claude can't be used", f"A request to Claude ended with {type(e).__name__}.")
        raise LlmError(Problem.UNAVAILABLE) from e
    _settle(usage_id, response.usage)
    _alert()

    if response.stop_reason != "end_turn":  # refusal, max_tokens or schema_enforcement_failed
        log.warning("Claude gave no usable answer for %s: %s", purpose, response.stop_reason)
        raise LlmError(Problem.FAILED)
    try:
        return answer.model_validate_json(next(b.text for b in reversed(response.content) if b.type == "text"))
    except (StopIteration, ValidationError) as e:
        log.warning("Claude's answer for %s didn't fit: %s", purpose, type(e).__name__)
        raise LlmError(Problem.FAILED) from None  # the error would repeat the person's data in the log
