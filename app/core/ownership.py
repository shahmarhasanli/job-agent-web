"""Keeps every person's data apart.

Every table with personal data mixes in `Owned`. A session made by `db.owned_session(user_id)`:

- adds `user_id = :me` to every ORM SELECT, UPDATE and DELETE on those tables
- puts the owner on new rows and refuses rows of someone else
- tells PostgreSQL who the owner is, and row-level security there checks everything again

A session without an owner can't use those tables at all.
"""

import uuid

from sqlalchemy import ForeignKey, event, text
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, mapped_column, with_loader_criteria

_KEY = "user_id"


class Owned:
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class OwnershipError(RuntimeError):
    pass


def bind(session: Session, user_id: uuid.UUID) -> None:
    """Must be called before the session is used."""
    if session.info.setdefault(_KEY, user_id) != user_id:
        raise OwnershipError("The session already belongs to someone else")


@event.listens_for(Session, "after_begin")
def _tell_postgres(session: Session, _transaction, connection) -> None:
    # Only for this transaction, so a pooled connection never carries an owner to the next request.
    if owner := session.info.get(_KEY):
        connection.execute(text("SELECT set_config('app.user_id', :id, true)"), {"id": str(owner)})


@event.listens_for(Session, "do_orm_execute")
def _only_own_rows(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    owner = state.session.info.get(_KEY)
    if owner is None:
        if any(issubclass(m.class_, Owned) for m in state.all_mappers):
            raise OwnershipError("Personal data was read without an owner. Use db.owned_session().")
        return
    state.statement = state.statement.options(
        with_loader_criteria(Owned, lambda cls: cls.user_id == owner, include_aliases=True)
    )


@event.listens_for(Session, "before_flush")
def _only_own_changes(session: Session, _context, _instances) -> None:
    owner = session.info.get(_KEY)
    for row in session.new:
        if isinstance(row, Owned) and row.user_id is None:
            row.user_id = owner
    for row in [*session.new, *session.dirty, *session.deleted]:
        if isinstance(row, Owned) and (owner is None or row.user_id != owner):
            raise OwnershipError(f"This {type(row).__name__} belongs to someone else")
