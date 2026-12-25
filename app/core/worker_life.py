"""The worker's sign of life, so the site notices when the slow work stands still."""

from datetime import datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import db
from app.core.llm import SiteSetting

KEY = "worker-alive"
SILENT = timedelta(minutes=5)


def beat() -> bool:
    row = insert(SiteSetting).values(key=KEY, value=db.now().isoformat())
    with db.session() as s:
        s.execute(row.on_conflict_do_update(index_elements=["key"], set_={"value": row.excluded.value}))
    return False


def is_alive(s: Session) -> bool:
    row = s.get(SiteSetting, KEY)
    return row is not None and datetime.fromisoformat(row.value) > db.now() - SILENT
