"""The CV file someone uploaded, kept so they can download it or have it read again. One for each person."""

import uuid

from sqlalchemy import delete, select

from app.core import alerts, db, files
from app.features.guide.models import CvFile

TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def save(user_id: uuid.UUID, data: bytes, kind: str) -> bool:
    """Replaces the earlier file. False when it couldn't be kept, which must never stop the reading."""
    if files.storage() is None:
        return False
    try:
        name = files.put(data)
        with db.owned_session(user_id) as s:
            s.execute(delete(CvFile))
            s.add(CvFile(name=name, kind=kind, size=len(data)))
            files.keep(s, name)
    except Exception as e:
        alerts.failed("Keeping a CV", e)
        return False
    return True


def load(user_id: uuid.UUID) -> tuple[str, bytes] | None:
    """Its kind and content. None when there is no file. Raises files.Unavailable."""
    with db.owned_session(user_id) as s:
        row = s.scalars(select(CvFile)).first()
    data = files.get(row.name) if row else None
    return (row.kind, data) if row and data is not None else None


def remove(user_id: uuid.UUID) -> None:
    """Afterwards `files.delete_due` deletes the file itself."""
    with db.owned_session(user_id) as s:
        s.execute(delete(CvFile))
