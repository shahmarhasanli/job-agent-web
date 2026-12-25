from datetime import datetime

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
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
