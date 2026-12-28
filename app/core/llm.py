"""Every AI answer comes through `ask`: typed answers, and use that can't pass a person's or the site's limit.

The AI is a workflow in the site's ShahAgent workspace, which also decides the model. Limits are in tokens, because
their price depends on that model. Before a run, the most it could use is written down as if it had been used. The real
number replaces it afterwards. A run that ends without an answer keeps the highest number, because it may be billed.

A run isn't paid for twice: when the same task asks the same thing again, after a restart or an outage, it gets the run
it had. During an outage nobody asks, except one request a minute that finds out whether it is over.
"""

import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cache
from typing import NamedTuple

import httpx
from pydantic import BaseModel
from sqlalchemy import BigInteger, ForeignKey, String, cast, delete, func, or_, select, text, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import alerts, db, mail, queue, workflows
from app.core.config import get_settings
from app.core.crypto import keyed_hash
from app.core.gate import Gate
from app.core.workflows import Workflow

log = logging.getLogger(__name__)

ANSWERED, UNFIT = "answered", "unfit"  # how a run ended: one of these, or a Problem
AGAIN = "again"  # the purpose of a second try, so it doesn't count as another letter or score
WAIT = 25  # seconds that ShahAgent may hold one request open; it allows 30
LOST = 3  # requests in a row without an answer before giving up
PAUSE = 3  # seconds before a second try when the AI provider couldn't be reached
FRAME_TOKENS = 500  # what ShahAgent adds to our instructions
ALERTS = (80, 50)  # percent of the site's month
OUTAGE = timedelta(minutes=1)  # before the next request finds out whether the AI works again
OUTAGE_KEY = "ai-outage"  # in `settings`, with the time of that request
KEEP = timedelta(hours=25)  # how long a run can be continued; a task tries for a day
_gate = Gate()
_LOCK = 710_001  # any fixed number: the PostgreSQL lock that makes limit checks take turns


class LlmUsage(db.Base):
    """One workflow run and its tokens. No content. Kept without the person when an account is deleted."""

    __tablename__ = "llm_usage"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)  # also the run's Idempotency-Key
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    at: Mapped[datetime] = mapped_column(default=db.now, index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    finished: Mapped[bool] = mapped_column(default=False)
    tokens: Mapped[int] = mapped_column(BigInteger)
    task_id: Mapped[int | None]  # the queue's task it was for
    input_key: Mapped[str | None] = mapped_column(String(64), index=True)  # while it can be continued; see _input_key
    seconds: Mapped[int | None]  # how long the last try took
    outcome: Mapped[str] = mapped_column(String(15), default="", server_default="")  # empty until it ended


class Usage(NamedTuple):
    """The row of a run, for the one who asks."""

    id: uuid.UUID
    begun: bool = False  # by an earlier try, which didn't get its answer or couldn't save it
    finished: bool = False


class SiteSetting(db.Base):
    """Small facts about the whole site, such as which alerts were sent."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Problem(StrEnum):
    PERSON_LIMIT = "person_limit"  # this person used their month
    SITE_LIMIT = "site_limit"  # the site used its month
    UNAVAILABLE = "unavailable"  # not set up, over ShahAgent's limits, busy or offline
    FAILED = "failed"  # this one request gave no usable answer


class LlmError(Exception):
    def __init__(self, problem: Problem):
        super().__init__(problem.value)
        self.problem = problem


@cache
def client() -> httpx.Client:
    settings = get_settings()
    return httpx.Client(
        base_url=f"{settings.shahagent_url.rstrip('/')}/api/v1/public",
        headers={"Authorization": f"Bearer {settings.shahagent_key.get_secret_value()}"},
        timeout=httpx.Timeout(10, read=WAIT + 15),
    )


def month() -> datetime:
    return db.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent(s: Session, user_id: uuid.UUID | None = None) -> int:
    """Tokens this month, for one person or for everyone."""
    query = select(func.coalesce(func.sum(LlmUsage.tokens), 0)).where(LlmUsage.at >= month())
    return int(s.scalar(query.where(LlmUsage.user_id == user_id) if user_id else query))


def recent(s: Session, user_id: uuid.UUID, purpose: str) -> tuple[int, datetime | None]:
    """How many paid runs of a kind this person had in the last 24 hours, and when the very first one was. Without
    those that haven't ended, because their task may still continue them."""
    paid = select(func.count(), func.min(LlmUsage.at)).where(
        LlmUsage.user_id == user_id, LlmUsage.purpose == purpose, LlmUsage.tokens > 0, LlmUsage.finished
    )
    count = s.execute(paid.where(LlmUsage.at > db.now() - timedelta(days=1))).one()[0]
    return count, s.execute(paid).one()[1]


def this_month(s: Session, user_id: uuid.UUID, purpose: str) -> int:
    """How many times AI did this for the person this month. A task counts once, however often it had to try, and it
    doesn't count itself."""
    paid = LlmUsage.user_id == user_id, LlmUsage.purpose == purpose, LlmUsage.tokens > 0, LlmUsage.at >= month()
    one = func.coalesce(cast(LlmUsage.task_id, String), cast(LlmUsage.id, String))
    task = queue.current()
    others = or_(LlmUsage.task_id.is_(None), LlmUsage.task_id != task) if task else true()
    return s.scalar(select(func.count(one.distinct())).where(*paid, others))


def forget_inputs(s: Session, *where) -> None:
    """Runs that nobody continues any more keep only their numbers."""
    s.execute(update(LlmUsage).where(LlmUsage.input_key.is_not(None), *where).values(input_key=None))


def _check_outage() -> None:
    with db.session() as s:
        row = s.get(SiteSetting, OUTAGE_KEY, with_for_update=True)
        if row is None:
            return
        if datetime.fromisoformat(row.value) > db.now():
            raise LlmError(Problem.UNAVAILABLE)
        row.value = (db.now() + OUTAGE).isoformat()  # this request finds out, the others keep waiting


def _outage() -> LlmError:
    """Nobody can use the AI now."""
    row = insert(SiteSetting).values(key=OUTAGE_KEY, value=(db.now() + OUTAGE).isoformat())
    with db.session() as s:
        s.execute(row.on_conflict_do_update(index_elements=["key"], set_={"value": row.excluded.value}))
    return LlmError(Problem.UNAVAILABLE)


def _outage_ended() -> None:
    with db.session() as s:
        ended = s.execute(delete(SiteSetting).where(SiteSetting.key == OUTAGE_KEY)).rowcount
    if ended:
        log.info("The AI works again")
        queue.wake()


def _reserve(user_id: uuid.UUID, purpose: str, worst: int, input_key: str) -> Usage:
    """The run to continue, or a new one within the limits."""
    settings = get_settings()
    with db.session() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK})  # until this transaction ends
        same = LlmUsage.input_key == input_key, LlmUsage.at > db.now() - KEEP
        if row := s.scalars(select(LlmUsage).where(*same).limit(1)).first():
            return Usage(row.id, begun=True, finished=row.finished)
        if spent(s) + worst > settings.ai_monthly_tokens:
            raise LlmError(Problem.SITE_LIMIT)
        if spent(s, user_id) + worst > settings.ai_person_monthly_tokens:
            raise LlmError(Problem.PERSON_LIMIT)
        ids = {"user_id": user_id, "task_id": queue.current(), "input_key": input_key}
        row = LlmUsage(purpose=purpose, tokens=worst, **ids)
        s.add(row)
        s.flush()
        return Usage(row.id)


def _settle(usage_id: uuid.UUID, tokens: int | None, *, keep: bool = False) -> None:
    """Replace the highest number with the real one. None: ShahAgent didn't say, so the highest stays. With `keep`, the
    task gets the same answer again if it has to start over."""
    values = {"finished": True} | ({} if tokens is None else {"tokens": tokens}) | ({} if keep else {"input_key": None})
    with db.session() as s:
        s.execute(update(LlmUsage).where(LlmUsage.id == usage_id).values(values))


def _ended(usage_id: uuid.UUID, outcome: str, seconds: float) -> None:
    """For the owner's page and app/core/watch.py."""
    values = {"outcome": outcome, "seconds": round(seconds)}
    with db.session() as s:
        s.execute(update(LlmUsage).where(LlmUsage.id == usage_id).values(values))


def _alert() -> None:
    """Tell the owner once a month at each level. Trouble with the email never disturbs the person's request."""
    settings = get_settings()
    if not settings.admin_email:
        return
    with db.session() as s:
        total = spent(s)
        level = next((a for a in ALERTS if total >= settings.ai_monthly_tokens * a / 100), None)
        if level is None:
            return
        key = f"ai-alert-{month():%Y-%m}-{level}"
        first = s.scalar(
            insert(SiteSetting).values(key=key, value="sent").on_conflict_do_nothing().returning(SiteSetting.key)
        )
    if first:
        body = f"This month the AI used {total:,} of {settings.ai_monthly_tokens:,} tokens.\nAt the limit, AI steps stop.\n"
        try:
            mail.send(settings.admin_email, f"AI use is over {level}% of the month's limit", body)
        except mail.MailFailed:
            log.error("The AI use alert for %s%% couldn't be emailed", level)


def _refused(workflow: Workflow, response: httpx.Response) -> LlmError:
    """ShahAgent said no. Its error code is safe to show; its message might repeat what we sent."""
    try:
        code = str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        code = ""
    code = code if re.fullmatch(r"[A-Z_]{1,60}", code) else "no code"
    alerts.tell("AI can't be used", f"ShahAgent refused the {workflow.slug} workflow: {response.status_code}, {code}.")
    if response.status_code in (401, 403):
        return _outage()
    return LlmError(Problem.FAILED if response.status_code in (400, 413) else Problem.UNAVAILABLE)


def _run(workflow: Workflow, inputs: dict[str, str], usage: Usage, deadline: float) -> dict:
    """Start a run and wait for its end. The same request again returns the same run, thanks to its key, so it is both
    how we keep waiting and what we do after a lost connection or a restart. Nothing is ever started twice. A run that
    takes too long isn't stopped: it ends by itself, and whoever asks the same again gets its answer."""
    body = {"input": inputs, "wait": WAIT}
    if revision := workflows.revisions().get(workflow.slug):
        body["revision"] = revision
    may_run, lost = usage.begun, 0  # may_run: it can have cost something
    while lost < LOST and time.monotonic() < deadline:
        pause = 1.0
        try:
            response = client().post(
                f"/workflows/{workflow.slug}/runs", json=body, headers={"Idempotency-Key": str(usage.id)}
            )
            if response.status_code == 429:  # busy, or too many requests this minute
                pause = min(float(response.headers.get("Retry-After") or 5), 30.0)
            elif response.is_client_error or response.is_redirect:
                if not may_run:
                    _settle(usage.id, 0)
                raise _refused(workflow, response)
            else:
                may_run = True  # also after a 5xx, which can hide a started run
                run = response.raise_for_status().json()
                if run["status"] not in ("queued", "running"):
                    return run
                lost = 0
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            may_run = may_run or not isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout))
            lost += 1
            pause = 2.0**lost
            log.warning("No answer from ShahAgent for %s: %s", workflow.slug, type(e).__name__)
        time.sleep(pause)
    if not may_run:
        _settle(usage.id, 0)
    alerts.tell("AI doesn't answer", f"The {workflow.slug} workflow gave no answer in time.")
    raise _outage() if lost == LOST else LlmError(Problem.UNAVAILABLE)


def _tokens(run: dict) -> int | None:
    usage = run.get("usage")
    tokens = usage.get("totalTokens") if isinstance(usage, dict) else None
    return tokens if isinstance(tokens, int) and tokens >= 0 else None


def _unreached(run: dict) -> bool:
    """ShahAgent couldn't reach the AI provider. Often this lasts only a moment."""
    return run["status"] == "failed" and "be reached" in str(run.get("error") or "")


def _output(workflow: Workflow, run: dict) -> object:
    if run["status"] == "completed":
        return run.get("output")
    if run["status"] == "cancelled":
        alerts.tell("AI doesn't answer", f"A run of the {workflow.slug} workflow was cancelled.")
        raise LlmError(Problem.UNAVAILABLE)
    # The reasons are ShahAgent's own sentences. The site only looks for the two that stop everything.
    reason = str(run.get("error") or "")
    if "monthly AI tokens" in reason:
        alerts.tell(
            "AI tokens are used up", "ShahAgent's own monthly limit is reached. Until then, AI steps don't work."
        )
        raise _outage()
    if _unreached(run):
        alerts.tell("AI doesn't answer", "ShahAgent can't reach the AI provider.")
        raise _outage()
    alerts.tell(
        "An AI run failed", f"The {workflow.slug} workflow failed. ShahAgent shows why, in run {run.get('id')}."
    )
    raise LlmError(Problem.FAILED)


def _input_key(workflow: Workflow, user_id: uuid.UUID, sent: dict[str, str], number: int) -> str:
    """The same question in the same task. A task that starts over after a restart finds its runs by this."""
    revision = workflows.revisions().get(workflow.slug)
    return keyed_hash("ai-run", json.dumps([queue.current(), str(user_id), workflow.slug, revision, number, sent]))


def ask[T: BaseModel](user_id: uuid.UUID, purpose: str, workflow: Workflow[T], **inputs: str) -> T:
    """One question for one person. Never call it while a database session is open."""
    if not get_settings().shahagent_key.get_secret_value():
        alerts.tell("AI isn't set up", "JOBWEB_SHAHAGENT_KEY is missing, so AI steps don't work.")
        raise LlmError(Problem.UNAVAILABLE)
    sent = workflow.prepare(inputs)
    with _gate.turn(get_settings().ai_parallel, workflow.urgent):
        return _ask(user_id, purpose, workflow, sent)


def _ask[T: BaseModel](user_id: uuid.UUID, purpose: str, workflow: Workflow[T], sent: dict[str, str]) -> T:
    _check_outage()
    # Every token is at least one byte, but two bytes a token is already a safe upper guess for text.
    words = workflow.full_instructions + workflow.prompt + "".join(sent.values())
    worst = len(words.encode()) // 2 + FRAME_TOKENS + workflow.max_tokens
    deadline = time.monotonic() + workflow.seconds
    attempt = purpose
    for number, last in enumerate((False, True)):
        usage = _reserve(user_id, attempt, worst, _input_key(workflow, user_id, sent, number))
        started, outcome = time.monotonic(), str(Problem.FAILED)
        try:
            run = _run(workflow, sent, usage, deadline)
            tokens = _tokens(run)
            if not usage.finished:
                _settle(usage.id, tokens, keep=run["status"] == "completed" and queue.current() is not None)
                _alert()
            late = time.monotonic() > deadline - workflow.seconds / 3  # too late for another try
            if tokens != 0:
                attempt = AGAIN  # after a free failure, the second try is the one that counts
            if _unreached(run) and not last and not late:
                log.warning("The AI provider couldn't be reached for %s", workflow.slug)
                outcome = str(Problem.UNAVAILABLE)
                time.sleep(PAUSE)
                continue
            output = _output(workflow, run)
            _outage_ended()
            answer = workflow.read(output)
            outcome = UNFIT if answer is None else ANSWERED
            if answer is not None:
                return answer
        except LlmError as e:
            outcome = str(e.problem)
            raise
        finally:
            _ended(usage.id, outcome, time.monotonic() - started)
        log.warning("The answer of %s didn't fit", workflow.slug)
        if late:
            break
    raise LlmError(Problem.FAILED)
