"""Free checks that sort all open jobs for one person, so the AI only reads the most promising ones."""

import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache

from sqlalchemy import select

from app.core import db
from app.features.guide.schemas import Search
from app.features.jobs.models import Job
from app.features.matching import places

FRESH = 300  # seconds that the list of open jobs is kept in memory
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


def _load() -> list[Role]:
    columns = (Job.id, Job.title, Job.company, Job.location, Job.workplace, Job.posted_at, Job.first_seen_at)
    query = select(*columns).where(Job.closed_at.is_(None)).order_by(Job.first_seen_at.desc(), Job.id.desc())
    roles: dict[tuple, Role] = {}
    with db.session() as s:
        for row in s.execute(query):
            key = (same_text(row.company), same_text(row.title))
            if key not in roles:
                roles[key] = Role(row.title, row.company, words(row.title))
            roles[key].jobs.append(row)
    return list(roles.values())


_lock = threading.Lock()
_roles: list[Role] = []
_loaded_at = -FRESH


def open_roles() -> list[Role]:
    global _roles, _loaded_at
    with _lock:
        if time.monotonic() - _loaded_at >= FRESH:
            _roles, _loaded_at = _load(), time.monotonic()
        return _roles


def forget() -> None:
    """Load the jobs again next time."""
    global _loaded_at
    _loaded_at = -FRESH


def _pattern(skills: list[str]) -> re.Pattern | None:
    """Whole words only: "ai" must not match "retail"."""
    parts = sorted((re.escape(s.casefold()) for s in skills if s.strip()), key=len, reverse=True)
    return re.compile(rf"(?<![\w.])(?:{'|'.join(parts)})(?![\w+#])") if parts else None


def _freshness(posted: datetime | None, seen: datetime) -> float:
    days = (db.now() - (posted or seen)).days
    return max(0.0, 1 - days / 45)


def rank(search: Search) -> list[Match]:
    """Every role that may fit, best first."""
    wanted = [(words(t), _head(t)) for t in search.titles]
    wanted = [(w, h) for w, h in wanted if w]
    beginner = any(BEGINNER.search(t) for t in search.titles)
    regions = tuple(search.regions)
    likely: list[tuple[float, float, float, Role, list]] = []
    for role in open_roles():
        title, close = max(
            (
                (len(w & role.words) / len(w), len(w & role.words) / len(role.words))
                for w, head in wanted
                if head in role.words or w <= role.words
            ),
            default=(0, 0),
        )
        if title < 0.5 or (not beginner and BEGINNER.search(role.title)):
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

    pattern = _pattern(search.skills)
    texts = {}
    if pattern:
        with db.session() as s:
            ids = [jobs[0].id for *_, jobs in likely]
            texts = dict(s.execute(select(Job.id, Job.description).where(Job.id.in_(ids))).all())
    matches = []
    for title, close, fresh, role, jobs in likely:
        skills = len(set(pattern.findall(texts.get(jobs[0].id, "").casefold()))) if pattern else 0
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
