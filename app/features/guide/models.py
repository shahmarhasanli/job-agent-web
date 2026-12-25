from datetime import datetime

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, now
from app.core.ownership import Owned


class Guide(Owned, Base):
    """How far someone is in the guided start. One row each; the step itself is worked out from their data."""

    __tablename__ = "guides"
    __table_args__ = (UniqueConstraint("user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    reading_since: Mapped[datetime | None]  # None: no CV is being read
    problem: Mapped[str] = mapped_column(String(20), default="")  # why the last CV couldn't be read
    match_problem: Mapped[str] = mapped_column(String(20), default="")  # why the last scoring stopped
    unclear: Mapped[list[dict]] = mapped_column(JSON, default=list)  # schemas.Unclear
    suggestion: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.Search
    skipped: Mapped[list[str]] = mapped_column(JSON, default=list)  # steps


class CvFile(Owned, Base):
    """The last CV file someone uploaded. When a row is deleted, the database adds its file to `file_deletions`."""

    __tablename__ = "cv_files"
    __table_args__ = (UniqueConstraint("user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40))  # random; see app/core/files.py. The person's own name isn't kept
    kind: Mapped[str] = mapped_column(String(10))  # pdf or docx
    size: Mapped[int]
    saved_at: Mapped[datetime] = mapped_column(default=now)
