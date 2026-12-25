from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, now


class Feed(Base):
    """A company's public job board. The list is in companies.csv."""

    __tablename__ = "feeds"
    __table_args__ = (UniqueConstraint("source", "board"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    board: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(default=True)
    tried_at: Mapped[datetime | None]
    found_at: Mapped[datetime | None]  # the last check that found any job
    problem: Mapped[str] = mapped_column(String(20), default="")  # a sources.Problem value


class Job(Base):
    """One advert, shared by everyone. Its text is only used to judge the job, and is never shown."""

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("feed_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    feed_id: Mapped[int] = mapped_column(ForeignKey("feeds.id"))
    external_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    company: Mapped[str] = mapped_column(String(300))
    location: Mapped[str] = mapped_column(Text)
    workplace: Mapped[str] = mapped_column(String(10))  # remote, hybrid, onsite or unknown ("")
    salary: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)  # plain text from outside: never trust it
    relocation: Mapped[str] = mapped_column(String(10))
    relocation_quote: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    posted_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime] = mapped_column(default=now)
    closed_at: Mapped[datetime | None] = mapped_column(index=True)
