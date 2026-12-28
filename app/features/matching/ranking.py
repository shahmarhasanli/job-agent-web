"""Free checks that sort all open jobs for one person, so the AI only reads the most promising ones."""

import re
import threading
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache

from sqlalchemy import select

from app.core import alerts, db
from app.features.guide.schemas import Search
from app.features.jobs.models import Feed, Job
from app.features.matching import places

FRESH = 300  # seconds until the list of open jobs in memory is compared with the database
STORING = timedelta(minutes=5)  # a board's jobs are saved within this time after its check began
SEARCHES = 300  # how many people's rankings are kept
READ = 400  # how many adverts are searched for skills
ENOUGH = 2  # skills that make up for a title that only fits partly

SAME = {
    "developer": "engineer",
    "programmer": "engineer",
    "dev": "engineer",
    "swe": "software engineer",
    "ml": "machine learning",
    "front-end": "frontend",
    "back-end": "backend",
    "full-stack": "fullstack",
    "genai": "ai",
    "dotnet": ".net",
    "k8s": "kubernetes",
    "sre": "site reliability engineer",
}
PAIRS = (("front end", "frontend"), ("back end", "backend"), ("full stack", "fullstack"), ("generative ai", "ai"))
# How senior a job is doesn't say what it is. The AI judges the level.
LEVELS = set("senior sr junior jr lead staff principal mid middle level i ii iii iv the a of and for".split())
BEGINNER = re.compile(r"\b(intern|internship|trainee\w*|apprentice\w*|working student|werkstudent\w*|graduate)\b", re.I)

allowed = lru_cache(maxsize=50_000)(places.allowed)


@dataclass
class Role:
    """One job, also when a company lists it once per location."""

    title: str
    company: str
    words: frozenset[str]
    beginner: bool
    number: int  # the newest first; of two that fit equally well, the newer one wins
    jobs: list = field(default_factory=list)  # rows of _load, newest first


@dataclass
class Match:
    role: Role
    jobs: list  # the ones in a place and way of working that suits the person
    fit: float


@lru_cache(maxsize=50_000)
def words(title: str) -> frozenset[str]:
    title = title.casefold()
    for pair, single in PAIRS:
        title = title.replace(pair, single)
    found = re.findall(r"(?:(?<!\w)\.)?\w[\w+#-]*", title)
    return frozenset(w for f in found for w in SAME.get(f, f).split()) - LEVELS


def _head(title: str) -> str:
    """The word that says what the person would be: "engineer" in "AI Engineer"."""
    plain = [w for w in re.findall(r"[\w.+#-]+", title.casefold()) if w not in LEVELS]
    return SAME.get(plain[-1], plain[-1]).split()[-1] if plain else ""


def same_text(text: str) -> str:
    return re.sub(r"[^\w+#]", "", text.casefold())  # keep "C#" and "C++" apart from "C"


class Board:
    """All open jobs at one moment, and the rankings made from them. Never changed, only replaced."""

    def __init__(self) -> None:
        self.at, self.roles = db.now(), _load()
        self.by_word: dict[str, list[Role]] = defaultdict(list)
        for role in self.roles:
            for word in role.words:
                self.by_word[word].append(role)
        self._ranked: OrderedDict[tuple, list[Match]] = OrderedDict()
        self._used: dict[tuple, Search] = {}
        self._lock = threading.Lock()

    def ranked(self, search: Search) -> list[Match]:
        """The same search gets the same list again. The date is part of it, because older jobs count less."""
        lists = (tuple(getattr(search, n)) for n in ("titles", "skills", "regions", "workplaces"))
        key = (db.now().date(), *lists)
        with self._lock:
            self._used[key] = search.model_copy(update={"wishes": "", "salary": ""})  # not needed here
            if key in self._ranked:
                self._ranked.move_to_end(key)
                return self._ranked[key]
        found = _rank(self.by_word, search)
        with self._lock:
            self._ranked[key] = found
            while len(self._ranked) > SEARCHES:
                self._used.pop(self._ranked.popitem(last=False)[0], None)
        return found

    def prepare_for(self, before: "Board") -> None:
        """Rank for the visitors of the board before this one, so they don't all wait when it is replaced."""
        with before._lock:
            searches = list(before._used.values())
        for search in searches:
            self.ranked(search)
            time.sleep(0.02)  # let the visitors' requests go first
        with self._lock:
            self._used.clear()  # whoever doesn't come back isn't ranked for again


def _load() -> list[Role]:
    columns = (Job.id, Job.title, Job.company, Job.location, Job.workplace, Job.posted_at, Job.first_seen_at)
    query = select(*columns).where(Job.closed_at.is_(None)).order_by(Job.first_seen_at.desc(), Job.id.desc())
    roles: dict[tuple, Role] = {}
    with db.session() as s:
        for row in s.execute(query):
            key = (same_text(row.company), same_text(row.title))
            if key not in roles:
                roles[key] = Role(
                    row.title, row.company, words(row.title), bool(BEGINNER.search(row.title)), len(roles)
                )
            roles[key].jobs.append(row)
    return list(roles.values())


_loading = threading.Lock()
_board: Board | None = None
_checked = 0.0


def board() -> Board:
    """The open jobs. Only the very first visitor waits for them; later ones are loaded beside the visitors."""
    global _checked
    if _board is None:
        with _loading:
            if _board is None:
                _replace()
    elif time.monotonic() - _checked >= FRESH and _loading.acquire(blocking=False):
        _checked = time.monotonic()
        threading.Thread(target=_refresh, daemon=True).start()  # it gives the lock back
    return _board


def _replace(before: Board | None = None) -> None:
    global _board, _checked
    new = Board()
    if before:
        new.prepare_for(before)
    _board, _checked = new, time.monotonic()


def _refresh() -> None:
    try:
        if _changed(_board.at):
            _replace(_board)
    except Exception as e:  # visitors keep the jobs they have
        alerts.failed("Loading the open jobs", e)
    finally:
        _loading.release()


def _changed(since: datetime) -> bool:
    """Whether a job board was checked since then. That is once an hour, so most of the time nothing is loaded."""
    with db.session() as s:
        return s.scalar(select(Feed.id).where(Feed.tried_at > since - STORING).limit(1)) is not None


def reload() -> None:
    """Load the jobs now. For the worker, which knows when they changed."""
    with _loading:
        _replace()


def forget() -> None:
    """Load the jobs again next time."""
    global _board
    _board = None


def _named(skill: str, text: str) -> bool:
    """Whole words only: "ai" must not match "retail", nor "c" match "c#". Much faster here than a pattern."""
    at = text.find(skill)
    while at >= 0:
        end = at + len(skill)
        before, after = text[at - 1 : at] if at else "", text[end : end + 1]
        if not (before.isalnum() or before in {"_", "."} or after.isalnum() or after in {"_", "+", "#"}):
            return True
        at = text.find(skill, at + 1)
    return False


def _count(skills: list[str], text: str) -> int:
    """How many of the skills an advert names, both in lower case. "SQL Server" isn't also "SQL"."""
    found = 0
    for skill in sorted(skills, key=len, reverse=True):
        if _named(skill, text):
            found += 1
            if any(skill != s and s in skill for s in skills):
                text = text.replace(skill, " ")
    return found


def _freshness(posted: datetime | None, seen: datetime) -> float:
    days = (db.now() - (posted or seen)).days
    return max(0.0, 1 - days / 45)


def rank(search: Search) -> list[Match]:
    """Every role that may fit, best first. Shared with other visitors, so never change the list."""
    return board().ranked(search)


def _rank(by_word: dict[str, list[Role]], search: Search) -> list[Match]:
    wanted = [(words(t), _head(t)) for t in search.titles]
    wanted = [(w, h) for w, h in wanted if w]
    beginner = any(BEGINNER.search(t) for t in search.titles)
    regions = tuple(search.regions)
    # Only roles with a word that decides below, instead of all: the title's last word, or its rarest one.
    deciding = {h for _, h in wanted} | {min(w, key=lambda x: len(by_word.get(x, ()))) for w, _ in wanted}
    roles = {r.number: r for word in deciding for r in by_word.get(word, ())}
    likely: list[tuple[float, float, float, Role, list]] = []
    for _, role in sorted(roles.items()):
        title, close = max(
            (
                (len(w & role.words) / len(w), len(w & role.words) / len(role.words))
                for w, head in wanted
                if head in role.words or w <= role.words
            ),
            default=(0, 0),
        )
        if title < 0.5 or (not beginner and role.beginner):
            continue
        jobs = [
            j
            for j in role.jobs
            if (not search.workplaces or not j.workplace or j.workplace in search.workplaces)
            and allowed(j.location, regions)
        ]
        if jobs:
            fresh = max(_freshness(j.posted_at, j.first_seen_at) for j in jobs)
            likely.append((title, close, fresh, role, jobs))
    likely.sort(key=lambda x: (-x[0], -x[1], -x[2]))
    likely = likely[:READ]

    wanted_skills = list(dict.fromkeys(s.casefold() for s in search.skills if s.strip()))
    texts = {}
    if wanted_skills:
        with db.session() as s:
            ids = [jobs[0].id for *_, jobs in likely]
            texts = dict(s.execute(select(Job.id, Job.description).where(Job.id.in_(ids))).all())
    matches = []
    for title, close, fresh, role, jobs in likely:
        skills = _count(wanted_skills, texts.get(jobs[0].id, "").casefold())
        if title == 1 or skills >= ENOUGH:
            matches.append(Match(role, jobs, 3 * title + 1.5 * close + 2 * min(skills, 5) / 5 + fresh))
    return sorted(matches, key=lambda m: -m.fit)


def varied(matches: list[Match], count: int, per_company: int = 2) -> list[Match]:
    """The best ones without filling the list with one company."""
    taken: dict[str, int] = defaultdict(int)
    first, rest = [], []
    for match in matches:
        taken[match.role.company] += 1
        (first if taken[match.role.company] <= per_company else rest).append(match)
    return (first + rest)[:count]
