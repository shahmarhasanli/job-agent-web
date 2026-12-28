"""Talks to ShahAgent, whose workflows are the site's AI. Only llm.py uses this: it holds the limits and the counting.

Another AI provider needs `run`, `output` and `Stopped` with the same meaning, and nothing else changes.
"""

import logging
import re
import time
from functools import cache
from typing import NamedTuple

import httpx

from app.core import alerts, workflows
from app.core.config import get_settings
from app.core.workflows import Problem, Workflow

log = logging.getLogger(__name__)
WAIT = 25  # seconds that ShahAgent may hold one request open; it allows 30
LOST = 3  # requests in a row without an answer before giving up


class Run(NamedTuple):
    """A run that ended."""

    id: str
    status: str
    result: object  # what the AI wrote
    error: str  # ShahAgent's own sentence about a failure
    tokens: int | None  # None: ShahAgent didn't say

    @property
    def completed(self) -> bool:
        return self.status == "completed"

    @property
    def unreached(self) -> bool:
        """ShahAgent couldn't reach the AI provider. Often this lasts only a moment."""
        return self.status == "failed" and "be reached" in self.error


class Stopped(Exception):
    """There is no answer. `for_all`: nobody can use the AI now. `free`: it can't have cost anything."""

    def __init__(self, problem: Problem, *, for_all: bool = False, free: bool = False):
        super().__init__(problem.value)
        self.problem, self.for_all, self.free = problem, for_all, free


@cache
def client() -> httpx.Client:
    settings = get_settings()
    return httpx.Client(
        base_url=f"{settings.shahagent_url.rstrip('/')}/api/v1/public",
        headers={"Authorization": f"Bearer {settings.shahagent_key.get_secret_value()}"},
        timeout=httpx.Timeout(10, read=WAIT + 15),
    )


def _refused(workflow: Workflow, response: httpx.Response, *, free: bool) -> Stopped:
    """ShahAgent said no. Its error code is safe to show; its message might repeat what we sent."""
    try:
        code = str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        code = ""
    code = code if re.fullmatch(r"[A-Z_]{1,60}", code) else "no code"
    alerts.tell("AI can't be used", f"ShahAgent refused the {workflow.slug} workflow: {response.status_code}, {code}.")
    if response.status_code in (401, 403):
        return Stopped(Problem.UNAVAILABLE, for_all=True, free=free)
    return Stopped(Problem.FAILED if response.status_code in (400, 413) else Problem.UNAVAILABLE, free=free)


def _ended(run: dict) -> Run:
    usage = run.get("usage")
    tokens = usage.get("totalTokens") if isinstance(usage, dict) else None
    tokens = tokens if isinstance(tokens, int) and tokens >= 0 else None
    return Run(str(run.get("id")), run["status"], run.get("output"), str(run.get("error") or ""), tokens)


def run(workflow: Workflow, inputs: dict[str, str], key: str, deadline: float, *, begun: bool) -> Run:
    """Start a run and wait for its end. The same `key` again returns the same run, so it is both how we keep waiting
    and what we do after a lost connection or a restart (`begun`). Nothing is ever started twice. A run that takes too
    long isn't stopped: it ends by itself, and whoever asks the same again gets its answer."""
    body = {"input": inputs, "wait": WAIT}
    if revision := workflows.revisions().get(workflow.slug):
        body["revision"] = revision
    may_run, lost = begun, 0  # may_run: it can have cost something
    while lost < LOST and time.monotonic() < deadline:
        pause = 1.0
        try:
            response = client().post(f"/workflows/{workflow.slug}/runs", json=body, headers={"Idempotency-Key": key})
            if response.status_code == 429:  # busy, or too many requests this minute
                pause = min(float(response.headers.get("Retry-After") or 5), 30.0)
            elif response.is_client_error or response.is_redirect:
                raise _refused(workflow, response, free=not may_run)
            else:
                may_run = True  # also after a 5xx, which can hide a started run
                found = response.raise_for_status().json()
                if found["status"] not in ("queued", "running"):
                    return _ended(found)
                lost = 0
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            may_run = may_run or not isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout))
            lost += 1
            pause = 2.0**lost
            log.warning("No answer from ShahAgent for %s: %s", workflow.slug, type(e).__name__)
        time.sleep(pause)
    alerts.tell("AI doesn't answer", f"The {workflow.slug} workflow gave no answer in time.")
    raise Stopped(Problem.UNAVAILABLE, for_all=lost == LOST, free=not may_run)


def output(workflow: Workflow, run: Run) -> object:
    """What the AI wrote. Raises Stopped, and tells the owner, when the run ended without it."""
    if run.completed:
        return run.result
    if run.status == "cancelled":
        alerts.tell("AI doesn't answer", f"A run of the {workflow.slug} workflow was cancelled.")
        raise Stopped(Problem.UNAVAILABLE)
    # The reasons are ShahAgent's own sentences. The site only looks for the two that stop everything.
    if "monthly AI tokens" in run.error:
        alerts.tell(
            "AI tokens are used up", "ShahAgent's own monthly limit is reached. Until then, AI steps don't work."
        )
        raise Stopped(Problem.UNAVAILABLE, for_all=True)
    if run.unreached:
        alerts.tell("AI doesn't answer", "ShahAgent can't reach the AI provider.")
        raise Stopped(Problem.UNAVAILABLE, for_all=True)
    alerts.tell("An AI run failed", f"The {workflow.slug} workflow failed. ShahAgent shows why, in run {run.id}.")
    raise Stopped(Problem.FAILED)
