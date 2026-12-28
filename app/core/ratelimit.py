"""Limits that hold across processes, because the counters are in PostgreSQL.

Windows are fixed, so in the worst case someone gets two windows' worth in a row.
"""

import time
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timedelta
from ipaddress import ip_address, ip_network

from fastapi import Request
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import db
from app.core.config import get_settings
from app.core.crypto import keyed_hash
from app.core.errors import AppError


class RateLimit(db.Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # hashed: no email or IP address is stored
    expires_at: Mapped[datetime] = mapped_column(index=True)
    count: Mapped[int]


def enforce(name: str, subject: str, limit: int, window: timedelta, s: Session | None = None) -> None:
    """Count one try, and refuse it when `subject` had more than `limit` in this window. Pass `s` when one is open."""
    now = db.now()
    seconds = int(window.total_seconds())
    number = int(now.timestamp()) // seconds
    ends = datetime.fromtimestamp((number + 1) * seconds, now.tzinfo)
    row = insert(RateLimit).values(key=keyed_hash("limit", f"{name}\0{subject}\0{number}"), expires_at=ends, count=1)
    query = row.on_conflict_do_update(index_elements=["key"], set_={"count": RateLimit.count + 1})
    # Without `s`, its own transaction: a try counts even when the request fails afterwards.
    with nullcontext(s) if s else db.session() as s:
        count = s.scalar(query.returning(RateLimit.count))
        db.delete_expired(s, RateLimit)
    if count > limit:
        wait = max(1, int((ends - now).total_seconds()))
        raise AppError(429, "too_many_tries", {"Retry-After": str(wait)})


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    if get_settings().production and (seen := request.headers.getlist("x-forwarded-for")):
        # App Service adds the address it saw to the end, with its port. Visitors can write anything before that.
        host = seen[-1].split(",")[-1].strip()
        host = host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0] if host.count(":") == 1 else host
    try:
        address = ip_address(host)
    except ValueError:
        return host
    # One home or phone has billions of IPv6 addresses, all with the same first half.
    return str(ip_network((address, 64), strict=False)) if address.version == 6 else host


class Flood:
    """Stops one address from sending more than `limit` requests a minute. Counts in memory, so it costs nothing."""

    def __init__(self, limit: int):
        self.limit, self.minute, self.counts = limit, 0, Counter()

    def allows(self, address: str) -> bool:
        minute = int(time.time() // 60)
        if minute != self.minute:
            self.minute, self.counts = minute, Counter()
        self.counts[address] += 1
        return self.counts[address] <= self.limit
