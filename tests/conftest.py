import os
import re
import threading
import traceback

# Several test runs at the same time each need a database of their own: JOBWEB_TEST_DATABASE=2 to 8.
HOST = f"127.0.0.1:5434/jobweb_test{os.environ.get('JOBWEB_TEST_DATABASE', '')}"
os.environ["JOBWEB_ENVIRONMENT"] = "development"
os.environ["JOBWEB_DATABASE_URL"] = f"postgresql+psycopg://jobweb_app:jobweb_app@{HOST}"
os.environ["JOBWEB_OWNER_DATABASE_URL"] = f"postgresql+psycopg://jobweb_owner:jobweb_owner@{HOST}"
os.environ["JOBWEB_SHAHAGENT_KEY"] = "sa_test"
KEEP = ("JOBWEB_ENVIRONMENT", "JOBWEB_DATABASE_URL", "JOBWEB_OWNER_DATABASE_URL", "JOBWEB_SHAHAGENT_KEY")
for name in [n for n in os.environ if n.startswith("JOBWEB_") and n not in KEEP]:
    del os.environ[name]

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import (  # noqa: E402
    create_engine,
    event,
    select,  # noqa: E402
    text,
)

from app.core import alerts, db, files, llm, mail, queue, shahagent, workflows  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.features.auth.models import User  # noqa: E402
from app.features.jobs.models import Feed, Job  # noqa: E402
from app.features.jobs.sources import base  # noqa: E402
from app.features.matching import ranking  # noqa: E402
from app.main import app, flood  # noqa: E402
from tests import fakes  # noqa: E402
from tests.fakes import Ai, Boards, Bucket, Clock  # noqa: E402


@pytest.fixture(scope="session")
def owner_engine():
    """The database owner, who sees every row. Only tests use it."""
    engine = create_engine(get_settings().owner_database_url.get_secret_value())
    assert re.fullmatch(r"jobweb_test\d?", engine.url.database)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.execute(text("GRANT USAGE ON SCHEMA public TO jobweb_app"))
    db.migrate()
    return engine


@pytest.fixture(autouse=True)
def clean(owner_engine):
    with owner_engine.begin() as connection:  # for a few rows, DELETE is much faster than TRUNCATE
        for table in reversed(db.Base.metadata.sorted_tables):
            connection.execute(table.delete())
    ranking.forget()
    flood.counts.clear()
    alerts._sent.clear()


@pytest.fixture(autouse=True)
def one_connection_each():
    """Whoever holds a connection and waits for a second one can block the whole site when all are in use."""
    held, twice = threading.local(), []

    def taken(*_):
        held.count = getattr(held, "count", 0) + 1
        ours = [f for f in traceback.extract_stack() if f"{os.sep}app{os.sep}" in f.filename]
        if held.count > 1 and ours:
            twice.append(" > ".join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in ours))

    def given_back(*_):
        held.count = getattr(held, "count", 1) - 1

    pool = db.get_engine().pool
    event.listen(pool, "checkout", taken)
    event.listen(pool, "checkin", given_back)
    yield
    event.remove(pool, "checkout", taken)
    event.remove(pool, "checkin", given_back)
    assert not twice, twice[0]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_):
        raise AssertionError("A test tried to reach ShahAgent")

    monkeypatch.setattr(shahagent, "client", refuse)


@pytest.fixture(autouse=True)
def bucket(monkeypatch) -> Bucket:
    """Stands in for Cloudflare R2."""
    fake = Bucket()
    monkeypatch.setattr(files, "storage", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def boards(monkeypatch) -> Boards:
    """Stands in for the network, so no test can reach a real job board."""
    fake = Boards()
    monkeypatch.setattr(base, "transport", lambda: httpx.MockTransport(fake))
    return fake


@pytest.fixture
def ai(monkeypatch) -> Ai:
    clock = Clock()
    fake = Ai(clock)
    client = httpx.Client(base_url="https://shahagent.test/api/v1/public", transport=httpx.MockTransport(fake))
    monkeypatch.setattr(shahagent, "client", lambda: client)
    monkeypatch.setattr(shahagent, "time", clock)
    monkeypatch.setattr(llm, "time", clock)
    monkeypatch.setattr(workflows, "revisions", dict)
    return fake


@pytest.fixture
def outbox(monkeypatch) -> list[tuple[str, str, str]]:
    sent = []
    monkeypatch.setattr(mail, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


@pytest.fixture
def browser(outbox):
    """Makes browsers. With an email, the browser is already signed in."""

    def make(email: str = "", language: str = "en") -> TestClient:
        client = TestClient(app, base_url="http://localhost:5174", headers={"Origin": "http://localhost:5174"})
        if email:
            assert client.post("/api/auth/code", json={"email": email, "language": language}).status_code == 204
            answer = client.post(
                "/api/auth/code/check", json={"email": email, "language": language, "code": code_in(outbox)}
            )
            assert answer.status_code == 204, answer.text
        return client

    return make


def code_in(outbox: list) -> str:
    return re.search(r"\d{6}", outbox[-1][1])[0]


@pytest.fixture
def add():
    """Adds open jobs. Each is a dict of what differs from a job that fits."""

    def make(*jobs: dict) -> list[int]:
        base = {
            "title": "AI Engineer",
            "location": "Berlin",
            "workplace": "remote",
            "salary": "",
            "description": "Python",
            "relocation": "unstated",
            "relocation_quote": "",
            "content_hash": "",
            "posted_at": db.now(),
        }
        with db.session() as s:
            feed = s.scalars(select(Feed)).first() or Feed(source="lever", board="x", name="X")
            s.add(feed)
            s.flush()
            count = len(s.scalars(select(Job.id)).all())
            rows = [
                Job(
                    feed_id=feed.id,
                    external_id=str(n),
                    **{"url": f"https://example.com/{n}", "company": f"Company {n}"} | base | job,
                )
                for n, job in enumerate(jobs, count + 1)
            ]
            s.add_all(rows)
            s.flush()
            ranking.forget()
            return [r.id for r in rows]

    return make


@pytest.fixture
def ana(browser, ai):
    """Someone who finished the start."""
    client = browser("ana@example.com")
    client.post("/api/guide/text", json={"text": fakes.CV})
    client.post("/api/guide/confirm")
    client.put("/api/guide/search", json=fakes.SEARCH)
    assert queue.run_next()  # looks for lines that aren't in English
    ai.asked.clear()
    ai.answers = [fakes.VERDICT]
    with db.session() as s:
        client.id = s.scalars(select(User.id)).one()
    return client
