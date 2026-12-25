from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, now
from app.core.ownership import Owned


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
