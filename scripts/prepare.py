"""Prepares the database at every start on a server, as its owner: the site's restricted role, then the migrations.

uv run python -m scripts.prepare
"""

import psycopg
from psycopg import sql
from sqlalchemy import make_url

from app.core import db
from app.core.config import get_settings


def role(owner_url: str, app_url: str) -> None:
    """Create the role the site signs in as, or give it the password from the settings."""
    owner, app = make_url(owner_url), make_url(app_url)
    if app.username in (None, owner.username):
        raise SystemExit("JOBWEB_DATABASE_URL must name a role of its own, not the database's owner")
    name = sql.Identifier(app.username)
    with psycopg.connect(owner.set(drivername="postgresql").render_as_string(hide_password=False)) as c:
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [app.username]).fetchone():
            c.execute(sql.SQL("CREATE ROLE {} LOGIN").format(name))
        # Already scrambled, so the password itself never reaches the database's log.
        hidden = c.pgconn.encrypt_password((app.password or "").encode(), app.username.encode(), b"scram-sha-256")
        c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(name, sql.Literal(hidden.decode())))


if __name__ == "__main__":
    settings = get_settings()
    role(settings.owner_database_url.get_secret_value(), settings.database_url.get_secret_value())
    db.migrate()
