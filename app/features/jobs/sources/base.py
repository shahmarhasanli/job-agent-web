"""What every job source shares: the job shape, HTTP, errors and text cleaning."""

import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from html.parser import HTMLParser

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)


class Problem(StrEnum):
    NOT_FOUND = "not_found"  # no such job board
    UNAVAILABLE = "unavailable"  # network trouble or a server error
    BUSY = "busy"  # it asked us to slow down
    INVALID = "invalid"  # the answer wasn't in the expected format


class SourceError(Exception):
    def __init__(self, problem: Problem):
        super().__init__(problem.value)
        self.problem = problem


@dataclass
class FetchedJob:
    external_id: str
    url: str
    title: str
    company: str
    location: str = ""
    workplace: str = ""
    salary: str = ""
    description: str = ""
    posted_at: datetime | None = None


def transport() -> httpx.BaseTransport | None:
    """None uses the network. Tests replace this."""
    return None


def get_json(url: str, params: dict[str, str] | None = None):
    try:
        with httpx.Client(timeout=30, transport=transport(), headers={"User-Agent": "job-agent-web/0.1"}) as client:
            response = client.get(url, params=params)
    except httpx.HTTPError as e:
        raise SourceError(Problem.UNAVAILABLE) from e
    if response.status_code == 404:
        raise SourceError(Problem.NOT_FOUND)
    if response.status_code == 429:
        raise SourceError(Problem.BUSY)
    if response.status_code != 200:
        raise SourceError(Problem.UNAVAILABLE)
    try:
        return response.json()
    except ValueError as e:
        raise SourceError(Problem.INVALID) from e


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def workplace_from(text: str) -> str:
    text = text.lower()
    return next((w for w in ("hybrid", "remote") if w in text), "")


class _Text(HTMLParser):
    BLOCKS = {"p", "div", "br", "ul", "ol", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section"}
    HIDDEN = {"script", "style"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(value: str, *, escaped: bool = False) -> str:
    parser = _Text()
    parser.feed(html.unescape(value) if escaped else value)
    parser.close()
    lines = (line.strip() for line in "".join(parser.parts).splitlines())
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return re.sub(r"- \n+", "- ", text).strip()  # <li><p>text</p></li>
