"""A private PostgreSQL for development and tests, from the PostgreSQL programs installed on this computer.

    uv run python -m scripts.database start | stop | status

It keeps its data in `.postgres/`, listens only on this computer at port 5434, and never touches another
PostgreSQL server that may be running. The passwords are for this local database only.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

from app.core.config import ROOT

FOLDER = ROOT / ".postgres"
DATA, LOG = FOLDER / "data", FOLDER / "server.log"
PORT = 5434
CONFIG = f"""
listen_addresses = '127.0.0.1'
port = {PORT}
timezone = 'UTC'
"""
SETUP = (
    # The app signs in as this role. It owns nothing, so row-level security always applies to it.
    "CREATE ROLE jobweb_app LOGIN PASSWORD 'jobweb_app' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
    "CREATE DATABASE jobweb",
    *(f"CREATE DATABASE jobweb_test{n}" for n in ("", *range(2, 9))),  # see tests/conftest.py
)


def program(name: str) -> str:
    """JOBWEB_POSTGRES_BIN first, then PATH, then the newest version in the usual Windows folder."""
    if folder := os.environ.get("JOBWEB_POSTGRES_BIN"):
        return str(Path(folder) / name)
    if found := shutil.which(name):
        return found
    installed = Path("C:/Program Files/PostgreSQL").glob(f"*/bin/{name}.exe")
    newest = max(installed, key=lambda p: int(p.parts[-3]) if p.parts[-3].isdigit() else 0, default=None)
    if newest is None:
        sys.exit("PostgreSQL was not found. Install it, or set JOBWEB_POSTGRES_BIN to its bin folder.")
    return str(newest)


def running() -> bool:
    return (
        DATA.exists() and subprocess.run([program("pg_ctl"), "-D", DATA, "status"], capture_output=True).returncode == 0
    )


def _create() -> None:
    FOLDER.mkdir(exist_ok=True)
    # Built in a second folder, so a stopped setup never looks like a finished one.
    unfinished = FOLDER / "unfinished"
    shutil.rmtree(unfinished, ignore_errors=True)
    with tempfile.TemporaryDirectory() as folder:
        password = Path(folder) / "password"
        password.write_text("jobweb_owner")
        subprocess.run(
            [program("initdb"), "-D", unfinished, "-U", "jobweb_owner", "--pwfile", password]
            + ["--auth=scram-sha-256", "--encoding=UTF8", "--no-locale"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    with (unfinished / "postgresql.conf").open("a", encoding="utf8") as f:
        f.write(CONFIG)
    unfinished.rename(DATA)


def _setup() -> None:
    url = f"postgresql://jobweb_owner:jobweb_owner@127.0.0.1:{PORT}/postgres"
    with psycopg.connect(url, autocommit=True) as connection:
        for statement in SETUP:
            try:
                connection.execute(statement)
            except (psycopg.errors.DuplicateObject, psycopg.errors.DuplicateDatabase):
                pass


def start() -> None:
    if not DATA.exists():
        _create()
    if not running():
        # Without its own output handles, the server would keep this terminal's open.
        done = subprocess.run(
            [program("pg_ctl"), "-D", DATA, "-l", LOG, "-w", "-t", "30", "start"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if done.returncode:
            sys.exit(f"PostgreSQL didn't start. See {LOG}")
    _setup()


def stop() -> None:
    if running():
        subprocess.run(
            [program("pg_ctl"), "-D", DATA, "-m", "fast", "-w", "stop"], check=True, stdout=subprocess.DEVNULL
        )


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    if action not in ("start", "stop", "status"):
        sys.exit(__doc__)
    if action != "status":
        globals()[action]()
    print("running" if running() else "stopped")
