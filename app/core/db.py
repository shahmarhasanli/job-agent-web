"""PostgreSQL access."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import cache

from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, Engine, MetaData, create_engine, delete, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Session

from app.core import ownership
from app.core.config import ROOT, get_settings


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


# The server's database takes 35. The site and the worker each have their own, and during a release two versions run.
CONNECTIONS = 8


@cache
def get_engine() -> Engine:
    """Who gets no connection in 5 seconds gets sqlalchemy.exc.TimeoutError, which app/main.py answers with "busy"."""
    url = get_settings().database_url.get_secret_value()
    # hide_parameters: a database error in the log must not show what people entered.
    return create_engine(
        url, pool_size=CONNECTIONS, max_overflow=0, pool_timeout=5, pool_pre_ping=True, hide_parameters=True
    )


@contextmanager
def session() -> Iterator[Session]:
    """One transaction without an owner, for signing in and shared data. Can't touch personal tables.

    Never open a session inside another one: when every connection is taken, both would wait for each other.
    """
    with Session(get_engine(), expire_on_commit=False) as s, s.begin():
        yield s


@contextmanager
def owned_session(user_id: uuid.UUID) -> Iterator[Session]:
    """One transaction that only sees this person's rows."""
    with Session(get_engine(), expire_on_commit=False) as s:
        ownership.bind(s, user_id)
        with s.begin():
            yield s


def delete_expired(s: Session, model: type[Base]) -> None:
    """Remove some rows whose `expires_at` has passed. Skips locked rows, so requests never wait for each other."""
    key = inspect(model).primary_key[0]
    old = select(key).where(model.expires_at < now()).limit(100).with_for_update(skip_locked=True)
    s.execute(delete(model).where(key.in_(old)).execution_options(synchronize_session=False))


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", (ROOT / "migrations").as_posix())
    command.upgrade(config, "head")


def check_role() -> None:
    """Refuse to run as a role that PostgreSQL lets past row-level security."""
    query = """
        SELECT r.rolsuper OR r.rolbypassrls OR EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND pg_has_role(r.oid, c.relowner, 'MEMBER')
        ) FROM pg_roles r WHERE r.rolname = current_user
    """
    with get_engine().connect() as connection:
        if connection.execute(text(query)).scalar_one():
            raise RuntimeError("The app must not use the database owner or a superuser. Use the jobweb_app role.")
