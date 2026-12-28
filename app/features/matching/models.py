from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, now
from app.core.ownership import Owned


class UserJob(Owned, Base):
    """What one person has with one job: their mark, and its score once the AI judged it for them."""

    __tablename__ = "user_jobs"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    mark: Mapped[str] = mapped_column(String(10), default="")  # saved, hidden or nothing
    score: Mapped[int | None]  # 0 to 100
    can_apply: Mapped[str] = mapped_column(String(10), default="")  # yes, no or unclear
    summary: Mapped[str] = mapped_column(Text, default="")
    strengths: Mapped[list[str]] = mapped_column(JSON, default=list)
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    concerns: Mapped[list[str]] = mapped_column(JSON, default=list)
    basis_hash: Mapped[str] = mapped_column(String(64), default="")  # the profile and search it was scored with
    scored_at: Mapped[datetime | None]


class Application(Owned, Base):
    """One person's application for one job: the texts, and what happened after they sent it themselves."""

    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    draft: Mapped[dict] = mapped_column(JSON, default=dict)  # a tailor.Draft, or empty until it is written
    by_ai: Mapped[bool] = mapped_column(default=False)
    approved_words: Mapped[list[str]] = mapped_column(JSON, default=list)  # true, although the profile lacks them
    questions: Mapped[list[dict]] = mapped_column(JSON, default=list)  # see questions.new_question
    form_read: Mapped[bool] = mapped_column(default=False)
    problem: Mapped[str] = mapped_column(String(20), default="")  # why AI didn't finish

    stage: Mapped[str] = mapped_column(String(10), default="")  # nothing until they say they applied
    opened_at: Mapped[datetime | None]  # they went to the employer's page and haven't said whether they applied
    applied_at: Mapped[datetime | None]
    remind_at: Mapped[datetime | None]

    visa_asked_at: Mapped[datetime | None]  # they sent the employer the question about a visa
    visa_answer: Mapped[str] = mapped_column(String(10), default="")  # help or none
    visa_remind_at: Mapped[datetime | None]

    created_at: Mapped[datetime] = mapped_column(default=now)
