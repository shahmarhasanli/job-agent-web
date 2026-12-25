from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.ownership import Owned


class UserJob(Owned, Base):
    """What one person has with one job: their mark, and its score once Claude judged it for them."""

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
