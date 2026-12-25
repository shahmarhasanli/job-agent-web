"""What every migration that makes a table must call, or the app can't use the table."""

from alembic import op

ROLE = "jobweb_app"


def shared(table: str) -> None:
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {ROLE}")


def owned(table: str) -> None:
    """Row-level security: PostgreSQL itself only shows and accepts the current person's rows."""
    shared(table)
    owner = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY own_rows ON {table} TO {ROLE} USING ({owner}) WITH CHECK ({owner})")
