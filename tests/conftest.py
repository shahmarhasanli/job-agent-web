import os
import re

HOST = "127.0.0.1:5434/jobweb_test"
os.environ["JOBWEB_ENVIRONMENT"] = "development"
os.environ["JOBWEB_DATABASE_URL"] = f"postgresql+psycopg://jobweb_app:jobweb_app@{HOST}"
os.environ["JOBWEB_OWNER_DATABASE_URL"] = f"postgresql+psycopg://jobweb_owner:jobweb_owner@{HOST}"
for name in ("JOBWEB_SMTP_HOST", "JOBWEB_GOOGLE_CLIENT_ID", "JOBWEB_GOOGLE_CLIENT_SECRET", "JOBWEB_PUBLIC_URL"):
    os.environ.pop(name, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core import db, mail  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def owner_engine():
    """The database owner, who sees every row. Only tests use it."""
    engine = create_engine(get_settings().owner_database_url.get_secret_value())
    assert engine.url.database == "jobweb_test"
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.execute(text("GRANT USAGE ON SCHEMA public TO jobweb_app"))
    db.migrate()
    return engine


@pytest.fixture(autouse=True)
def clean(owner_engine):
    tables = ", ".join(t.name for t in db.Base.metadata.sorted_tables)
    with owner_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables}"))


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
