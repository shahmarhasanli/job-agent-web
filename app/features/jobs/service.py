"""Fetch the companies' jobs, store them once for everyone, and close those that disappear."""

import csv
import hashlib
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import db
from app.features.jobs import sources
from app.features.jobs.models import Feed, Job
from app.features.jobs.sources import FetchedJob, Problem, SourceError
from app.features.matching import relocation

log = logging.getLogger(__name__)

COMPANIES = Path(__file__).with_name("companies.csv")
EVERY = timedelta(hours=1)
PAUSE = 0.5  # seconds between two boards of the same source
# A board that suddenly has no jobs, or can't be read, is more often a fault than the truth, so wait before closing.
EMPTY_GRACE = timedelta(days=3)
KEEP_TEXT = timedelta(days=30)  # after a job closed
MAX_TEXT = 20_000


def sync_companies() -> None:
    """Make the feeds match companies.csv. A removed company's jobs are closed."""
    with COMPANIES.open(encoding="utf-8", newline="") as f:
        rows = [row | {"enabled": True, "problem": ""} for row in csv.DictReader(f)]
    with db.session() as s:
        add = insert(Feed).values(rows)
        s.execute(
            add.on_conflict_do_update(
                index_elements=["source", "board"], set_={"name": add.excluded.name, "enabled": True}
            )
        )
        listed = {(row["source"], row["board"]) for row in rows}
        gone = [f.id for f in s.scalars(select(Feed)) if (f.source, f.board) not in listed]
        s.execute(update(Feed).where(Feed.id.in_(gone)).values(enabled=False))
        s.execute(update(Job).where(Job.feed_id.in_(gone), Job.closed_at.is_(None)).values(closed_at=db.now()))


def _content(item: FetchedJob) -> dict:
    clean = {
        name: getattr(item, name).replace("\x00", "").strip()
        for name in ("url", "title", "company", "location", "workplace", "salary", "description")
    }
    clean["description"] = clean["description"][:MAX_TEXT]
    return clean


def store(s: Session, feed: Feed, fetched: list[FetchedJob]) -> None:
    at = db.now()
    known = {j.external_id: j for j in s.scalars(select(Job).where(Job.feed_id == feed.id))}
    seen = set()
    for item in fetched:
        if not item.url.startswith("https://") or item.external_id in seen:
            continue
        seen.add(item.external_id)
        values = _content(item)
        digest = hashlib.sha256("\x1f".join(values.values()).encode()).hexdigest()
        job = known.get(item.external_id)
        if job is None:
            job = Job(feed_id=feed.id, external_id=item.external_id, first_seen_at=at)
            s.add(job)
        elif job.content_hash == digest and job.closed_at is None:
            continue
        for name, value in values.items():
            setattr(job, name, value)
        job.relocation, job.relocation_quote = relocation.read(job.title, job.description)
        job.content_hash, job.posted_at, job.closed_at = digest, item.posted_at, None
    if seen or feed.found_at is None or feed.found_at < at - EMPTY_GRACE:
        for external_id, job in known.items():
            if external_id not in seen and job.closed_at is None:
                job.closed_at = at
    if seen:
        feed.found_at = at
    feed.problem = ""


def _claim(source: str) -> Feed | None:
    """The next feed to check. Marked as tried first, so two workers never take the same one."""
    due = (
        select(Feed.id)
        .where(Feed.source == source, Feed.enabled, or_(Feed.tried_at.is_(None), Feed.tried_at < db.now() - EVERY))
        .order_by(Feed.tried_at.nulls_first(), Feed.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    with db.session() as s:
        return s.scalars(
            update(Feed).where(Feed.id == due.scalar_subquery()).values(tried_at=db.now()).returning(Feed),
            execution_options={"synchronize_session": False},
        ).first()


def _fetch_source(source: str) -> int:
    checked = 0
    while feed := _claim(source):
        try:
            found = sources.fetch(feed.source, feed.board, feed.name)
            with db.session() as s:
                store(s, s.get_one(Feed, feed.id), found)
        except SourceError as e:
            log.warning("Feed %s/%s failed: %s", feed.source, feed.board, e.problem)
            with db.session() as s:
                failed = s.get_one(Feed, feed.id)
                failed.problem = e.problem
                if failed.found_at and failed.found_at < db.now() - EMPTY_GRACE:
                    still_open = Job.feed_id == feed.id, Job.closed_at.is_(None)
                    s.execute(update(Job).where(*still_open).values(closed_at=db.now()))
            if e.problem == Problem.BUSY:
                break  # leave this source alone until the next round
        checked += 1
        time.sleep(PAUSE)
    return checked


def fetch_due() -> int:
    """Check every board that wasn't checked in the last hour. Returns how many were."""
    with ThreadPoolExecutor(len(sources.FETCHERS)) as pool:
        checked = sum(pool.map(_fetch_source, sources.FETCHERS))
    with db.session() as s:
        old = Job.closed_at < db.now() - KEEP_TEXT
        s.execute(update(Job).where(old, Job.description != "").values(description=""))
    return checked
