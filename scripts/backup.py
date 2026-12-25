"""A copy of the whole database in one file, and the proof that a copy can be restored.

    uv run python -m scripts.backup make  <folder>    copy the database of JOBWEB_OWNER_DATABASE_URL
    uv run python -m scripts.backup check <file>      restore it into a new database, compare, and remove that again

`check` uses the local development server unless JOBWEB_RESTORE_DATABASE_URL names another one.
A copy holds people's personal data: keep it encrypted, and delete it when it isn't needed any more.
"""

import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from alembic.script import ScriptDirectory
from psycopg import sql
from sqlalchemy import URL, make_url

import app.models  # noqa: F401  registers every table
from app.core.config import ROOT, get_settings
from app.core.db import Base
from app.core.ownership import Owned
from scripts import database


def _options(url: URL) -> dict:
    return {"host": url.host, "port": url.port or 5432, "user": url.username, "dbname": url.database} | dict(url.query)


def _connect(url: URL, **options) -> psycopg.Connection:
    return psycopg.connect(**_options(url), password=url.password, **options)


def _run(program: str, url: URL, *arguments: str | Path) -> None:
    # The password goes through the environment, because other programs can see a command's arguments.
    names = {"host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "dbname": "PGDATABASE", "sslmode": "PGSSLMODE"}
    known = {names[k]: str(v) for k, v in _options(url).items() if k in names}
    done = subprocess.run(
        [database.program(program), "--no-password", *map(str, arguments)],
        env=os.environ | known | {"PGPASSWORD": url.password or ""},
        capture_output=True,
        text=True,
    )
    if done.returncode:
        sys.exit(f"{program} failed:\n{done.stderr}")


def _counts(connection: psycopg.Connection) -> dict[str, int]:
    names = [*sorted(Base.metadata.tables), "alembic_version"]
    query = sql.SQL("SELECT count(*) FROM {}")
    return {n: connection.execute(query.format(sql.Identifier(n))).fetchone()[0] for n in names}


def make(folder: Path, url: URL) -> Path:
    """The rows are counted in the same snapshot that is copied, so `check` can compare exactly."""
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"jobweb-{datetime.now(UTC):%Y%m%d-%H%M%S}.dump"
    with _connect(url) as connection:
        connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        snapshot = connection.execute("SELECT pg_export_snapshot()").fetchone()[0]
        counts = _counts(connection)
        _run("pg_dump", url, "--format=custom", f"--snapshot={snapshot}", f"--file={file}")
    file.with_suffix(".json").write_text(json.dumps(counts, indent=2), encoding="utf8")
    return file


def problems(restored: URL, counts: dict[str, int]) -> list[str]:
    """What is wrong with a restored database."""
    found = []
    with _connect(restored) as connection:
        now = _counts(connection)
        found += [f"{t}: {now.get(t)} rows instead of {n}" for t, n in counts.items() if now.get(t) != n]
        head = ScriptDirectory((ROOT / "migrations").as_posix()).get_current_head()
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        if version != (head,):
            found.append(f"version {version} instead of {head}: run the migrations after restoring")
        protected = {
            row[0]
            for row in connection.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid WHERE c.relrowsecurity"
            )
        }
        owned = {m.class_.__tablename__ for m in Base.registry.mappers if issubclass(m.class_, Owned)}
        found += [f"{t}: people's rows aren't protected" for t in sorted(owned - protected)]
        connection.execute("SET ROLE jobweb_app")
        for table in sorted(owned):
            if connection.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()[0]:
                found.append(f"{table}: the app sees rows without an owner")
    return found


def check(file: Path, server: URL) -> list[str]:
    counts = json.loads(file.with_suffix(".json").read_text(encoding="utf8"))
    restored = server.set(database=f"restore_check_{uuid.uuid4().hex[:8]}")
    name = sql.Identifier(restored.database)
    with _connect(server, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
        try:
            _run("pg_restore", restored, "--exit-on-error", "--no-owner", f"--dbname={restored.database}", file)
            return problems(restored, counts)
        finally:
            connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(name))


def restore_server() -> URL:
    local = f"postgresql://jobweb_owner:jobweb_owner@127.0.0.1:{database.PORT}/postgres"
    return make_url(os.environ.get("JOBWEB_RESTORE_DATABASE_URL") or local)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("make", "check"):
        sys.exit(__doc__)
    if sys.argv[1] == "make":
        print(make(Path(sys.argv[2]), make_url(get_settings().owner_database_url.get_secret_value())))
    elif wrong := check(Path(sys.argv[2]), restore_server()):
        sys.exit("The copy is not good:\n" + "\n".join(wrong))
    else:
        print("The copy was restored and is complete.")
