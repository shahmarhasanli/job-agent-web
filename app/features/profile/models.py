"""What a person told us about themselves."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, now
from app.core.ownership import Owned


class FactKind(StrEnum):
    CONTACT = "contact"
    HEADLINE = "headline"
    SUMMARY = "summary"
    ROLE = "role"
    PROJECT = "project"
    BULLET = "bullet"
    TECHNOLOGIES = "technologies"
    SKILLS = "skills"
    EDUCATION = "education"
    OTHER = "other"


class FactStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class ProfileFact(Owned, Base):
    """One statement from the CV. Documents may only use facts the person confirmed."""

    __tablename__ = "profile_facts"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        # A parent always belongs to the same person.
        ForeignKeyConstraint(
            ["user_id", "parent_id"],
            ["profile_facts.user_id", "profile_facts.id"],
            ondelete="CASCADE",
            name="fk_profile_facts_parent",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=FactStatus.PENDING)
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(200), default="")  # "email", or a skill group's name
    text: Mapped[str] = mapped_column(Text)  # the job title, for a role
    organization: Mapped[str] = mapped_column(String(300), default="")
    start: Mapped[str] = mapped_column(String(40), default="")
    end: Mapped[str] = mapped_column(String(40), default="")
    in_cv: Mapped[bool] = mapped_column(default=True)  # False: AI wrote it, but the CV's text doesn't show it
    # The line in English for employers: text, label, start and end. {}: it is in English already. None: not looked at yet.
    english: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    english_ok: Mapped[bool] = mapped_column(default=False)  # the person confirmed that version
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


def private(fact: ProfileFact) -> bool:
    """Contact details other than the place aren't sent to the AI."""
    return fact.kind == FactKind.CONTACT and fact.label != "location"


class SavedAnswer(Owned, Base):
    """An answer to something forms often ask. No row means "ask the person"."""

    __tablename__ = "saved_answers"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(60))
    question: Mapped[str] = mapped_column(Text, default="")  # a form's question; empty for our own keys
    answer: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class JobSearch(Owned, Base):
    """What the person is looking for, a guide.schemas.Search. One row each."""

    __tablename__ = "searches"
    __table_args__ = (UniqueConstraint("user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    settings: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)
