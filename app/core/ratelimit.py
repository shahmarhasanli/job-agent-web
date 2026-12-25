"""Limits that hold across processes, because the counters are in PostgreSQL.

Windows are fixed, so in the worst case someone gets two windows' worth in a row.
"""

from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core import db
from app.core.crypto import keyed_hash
from app.core.errors import AppError


class RateLimit(db.Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # hashed: no email or IP address is stored
    expires_at: Mapped[datetime] = mapped_column(index=True)
    count: Mapped[int]


def enforce(name: str, subject: str, limit: int, window: timedelta) -> None:
    """Count one try, and refuse it when `subject` had more than `limit` in this window."""
    now = db.now()
    seconds = int(window.total_seconds())
    number = int(now.timestamp()) // seconds
    ends = datetime.fromtimestamp((number + 1) * seconds, now.tzinfo)
    row = insert(RateLimit).values(key=keyed_hash("limit", f"{name}\0{subject}\0{number}"), expires_at=ends, count=1)
    query = row.on_conflict_do_update(index_elements=["key"], set_={"count": RateLimit.count + 1})
    # Its own transaction: a try counts even when the request fails afterwards.
    with db.session() as s:
        count = s.scalar(query.returning(RateLimit.count))
        db.delete_expired(s, RateLimit)
    if count > limit:
        wait = max(1, int((ends - now).total_seconds()))
        raise AppError(429, "too_many_tries", {"Retry-After": str(wait)})


def client_ip(request: Request) -> str:
    # Behind a proxy, start uvicorn with --proxy-headers and --forwarded-allow-ips.
    return request.client.host if request.client else "unknown"
