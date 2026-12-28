"""What protects the site and its people once anyone can open it."""

import re
from datetime import timedelta

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import make_url, select, text, update

from app import main, worker
from app.core import alerts, db, llm, mail, pages, queue, ratelimit, worker_life
from app.core.config import get_settings
from app.features.account import retention
from app.features.applications import service as applications
from app.features.auth.models import SignIn, User
from app.features.jobs.models import Feed
from scripts import backup
from tests import fakes

OWNER = "owner@example.com"


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_email", "Owner@example.com")


# ---------- limits ----------


def test_big_and_unmeasured_requests_are_refused(browser, ana):
    big = "x" * 600_000
    assert ana.post("/api/guide/text", json={"text": big}).status_code == 413
    assert ana.post("/api/guide/cv", files={"file": big.encode()}).status_code == 400  # a CV file may be bigger
    assert ana.post("/api/guide/cv", files={"file": b"x" * 6_100_000}).status_code == 413
    assert browser().post("/api/auth/code", content=iter([b"{", b"}"])).status_code == 411


def test_one_address_cannot_flood_the_site(browser, monkeypatch):
    monkeypatch.setattr(main.flood, "limit", 3)
    client = browser()
    monkeypatch.setattr(ratelimit.time, "time", lambda: 6000.0)
    assert [client.get("/api/auth/options").status_code for _ in range(5)] == [200, 200, 200, 429, 429]
    monkeypatch.setattr(ratelimit.time, "time", lambda: 6060.0)
    assert client.get("/api/auth/options").status_code == 200


def test_one_address_cannot_open_many_accounts(browser, monkeypatch):
    for n in range(10):
        browser(f"person{n}@example.com")
    browser("person3@example.com")  # signing in again is not a new account
    from app.features.auth import service

    with db.session() as s, pytest.raises(ratelimit.AppError):
        service.user_for_email(s, "one-more@example.com", "testclient")


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    monkeypatch.setattr(get_settings(), "public_url", "https://jobs.example")


def test_visitors_cannot_choose_their_address(production):
    def ip(*headers: str) -> str:
        raw = [(b"x-forwarded-for", h.encode()) for h in headers]
        return ratelimit.client_ip(Request({"type": "http", "headers": raw, "client": ("169.254.1.1", 1)}))

    assert ip("192.0.2.7:51234") == ip("192.0.2.7") == ip("10.0.0.1, 192.0.2.7:1") == "192.0.2.7"
    assert ip("10.0.0.1", "192.0.2.7:1") == "192.0.2.7"
    assert ip("[2001:db8:1:2::9]:443") == ip("1.1.1.1, 2001:db8:1:2::1") == "2001:db8:1:2::/64"
    assert ip() == "169.254.1.1"


def test_the_header_means_nothing_without_the_server():
    raw = [(b"x-forwarded-for", b"192.0.2.7")]
    assert ratelimit.client_ip(Request({"type": "http", "headers": raw, "client": ("127.0.0.1", 1)})) == "127.0.0.1"


def test_every_other_name_leads_to_the_site(production, browser):
    client = browser()
    for host in ("www.jobs.example", "jobweb-1.azurewebsites.net", "evil.example"):
        response = client.get("/applications/5?x=1", headers={"host": host}, follow_redirects=False)
        assert (response.status_code, response.headers["location"]) == (308, "https://jobs.example/applications/5")
        # Azure asks for the health under the server's own name and doesn't follow redirects.
        assert client.get("/api/health", headers={"host": host}, follow_redirects=False).status_code == 503
    assert client.get("/", headers={"host": "jobs.example"}, follow_redirects=False).status_code != 308


def test_ipv6_addresses_of_one_home_count_together():
    def ip(host: str) -> str:
        return ratelimit.client_ip(type("Request", (), {"client": type("Client", (), {"host": host})}))

    assert ip("2001:db8:1:2:aaaa::1") == ip("2001:db8:1:2:bbbb::9") != ip("2001:db8:1:3::1")
    assert ip("192.0.2.7") == "192.0.2.7"


OPEN = {
    "/api/health",
    "/api/site",
    "/api/auth/options",
    "/api/auth/code",
    "/api/auth/code/check",
    "/api/auth/sign-out",
    "/api/auth/google/start",
    "/api/auth/google/callback",
}


def test_every_other_address_needs_a_sign_in(browser):
    client, checked = browser(), 0
    for path, methods in main.app.openapi()["paths"].items():
        if path in OPEN:
            continue
        for method in methods:
            address = path.replace("{document}", "cv").replace("{form}", "pdf").replace("{step}", "cv")
            address = re.sub(r"{\w+}", "1", address)
            assert client.request(method.upper(), address).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 30


# ---------- alerts ----------


@pytest.fixture
def broken(monkeypatch):
    def fail(*_):
        raise ValueError("SECRET words of a person")

    monkeypatch.setattr(applications, "overview", fail)


def test_trouble_is_emailed_once_without_personal_data(ana, owner, broken, outbox, caplog, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    monkeypatch.setattr("app.features.auth.service.cookie_name", lambda: "jobweb_session")
    outbox.clear()
    for _ in range(3):
        answer = ana.get("/api/applications")
        assert (answer.status_code, answer.json()) == (500, {"detail": {"code": "other"}})
    ((to, subject, body),) = outbox
    assert to == "Owner@example.com" and "GET /api/applications failed" in subject
    assert "ValueError at" in body and "router.py" in body.replace("\\", "/")
    assert "SECRET" not in body + caplog.text and "ana@example.com" not in body + caplog.text
    alerts._sent.clear()  # another process has not told it yet, but the database knows
    ana.get("/api/applications")
    assert len(outbox) == 1


def test_trouble_with_alerts_does_not_make_more_trouble(ana, owner, broken, monkeypatch):
    def fail(*_):
        raise mail.MailFailed

    monkeypatch.setattr(mail, "send", fail)
    monkeypatch.setattr(ratelimit, "enforce", fail)
    assert ana.get("/api/applications").status_code == 500


def test_a_failed_task_is_told(ana, owner, outbox, monkeypatch):
    def fail(*_):
        raise KeyError("SECRET")

    outbox.clear()
    monkeypatch.setitem(queue.handlers, "score", queue.Handler(fail, lambda *_: None))
    queue.add("score", ana.id)
    queue.run_next()
    assert [s for _, s, _ in outbox] == ["Job agent: A score task failed"] and "SECRET" not in outbox[0][2]


def test_unusable_ai_is_told(ana, owner, ai, outbox):
    outbox.clear()
    ai.answers = [fakes.OFF]
    ana.post("/api/matches/find")
    ana.post("/api/guide/wishes", json={"words": "remote work", "current": {}})
    assert [s for _, s, _ in outbox] == ["Job agent: AI can't be used"]


def test_database_errors_do_not_repeat_what_people_entered():
    with pytest.raises(Exception) as caught, db.session() as s:
        s.execute(text("SELECT CAST(:value AS integer) / 0"), {"value": 7654321})
    assert "7654321" not in str(caught.value)


def test_health_notices_a_silent_worker(browser):
    client = browser()
    assert client.get("/api/health").status_code == 503
    worker_life.beat()
    assert client.get("/api/health").json() == {"ok": True, "version": "development"}
    with db.session() as s:
        s.get(worker_life.SiteSetting, worker_life.KEY).value = (db.now() - timedelta(minutes=6)).isoformat()
    assert client.get("/api/health").status_code == 503


def test_the_worker_survives_trouble(owner, outbox):
    import threading

    stop, rounds = threading.Event(), []

    def work():
        rounds.append(1)
        if len(rounds) > 2:
            stop.set()
        raise RuntimeError("SECRET")

    worker._repeat(work, 0, stop)
    assert len(rounds) == 3 and len(outbox) == 1


# ---------- the owner's page ----------


def ai_runs() -> list[str]:
    with db.session() as s:
        return list(s.scalars(select(llm.LlmUsage.outcome).where(llm.LlmUsage.outcome != "")))


def test_the_owner_sees_counts_and_nothing_else(ana, browser, owner, ai):
    ana.post("/api/matches/find")
    client = browser(OWNER)
    assert client.get("/api/account").json()["admin"] is True and ana.get("/api/account").json()["admin"] is False
    with db.session() as s:
        s.add(Feed(source="ashby", board="x", name="Broken Inc", problem="gone"))
    found = client.get("/api/admin")
    page = found.json()
    assert (page["people"], page["new_this_week"], page["active_this_week"]) == (2, 2, 2)
    assert page["steps"] == {"cv": 1, "search": 1, "matches": 0, "application": 0, "applied": 0}
    assert [p["purpose"] for p in page["purposes"]] and page["people_with_ai"] == 1
    assert page["broken_boards"] == [{"name": "Broken Inc", "source": "ashby", "problem": "gone"}]
    assert (page["waiting_tasks"], page["worker_ok"]) == (1, False)
    assert (page["longest_wait"], page["unread_boards"], page["minutes_to_matches"]) == (0, 1, None)
    assert (page["ai_runs"], page["ai_failed"]) == (len(ai_runs()), 0)
    assert page["room_for"] == (page["limit_tokens"] - page["used_tokens"]) // 35_000
    for private in ("ana@", "Lina", "Nordlys", str(ana.id)):
        assert private not in found.text


def test_nobody_else_sees_the_owners_page(ana, browser, monkeypatch):
    assert browser().get("/api/admin").status_code == 401
    assert ana.get("/api/admin").status_code == 404  # no owner is set
    monkeypatch.setattr(get_settings(), "admin_email", OWNER)
    assert ana.get("/api/admin").status_code == 404


# ---------- what isn't needed is deleted ----------


def visited(days: int, warned: int | None = None) -> None:
    with db.session() as s:
        at = db.now()
        warned_at = at - timedelta(days=warned) if warned is not None else None
        s.execute(update(User).values(seen_at=at - timedelta(days=days), warned_at=warned_at))


def accounts() -> int:
    with db.session() as s:
        return len(s.scalars(select(User.id)).all())


def test_unused_accounts_get_a_notice_and_are_deleted_a_month_later(browser, outbox):
    browser("ana@example.com", "az")
    outbox.clear()
    visited(699)
    retention.tidy()
    assert outbox == [] and accounts() == 1
    visited(800)  # even much too late, the notice comes first
    retention.tidy()
    retention.tidy()
    assert [(to, subject) for to, subject, _ in outbox] == [("ana@example.com", retention.EMAILS["az"][0])]
    assert "http://localhost:5174" in outbox[0][2] and accounts() == 1
    visited(800, warned=29)
    retention.tidy()
    assert accounts() == 1
    visited(800, warned=31)
    retention.tidy()
    assert accounts() == 0


def test_deleting_an_unused_account_deletes_its_data(ana, owner_engine):
    visited(800, warned=31)
    with owner_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM profile_facts")).scalar() > 0
    retention.tidy()
    with owner_engine.connect() as connection:
        for table in ("profile_facts", "searches", "sessions"):
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_a_visit_keeps_the_account(browser):
    client = browser("ana@example.com")
    visited(800, warned=31)
    client.get("/api/account")
    retention.tidy()
    assert accounts() == 1
    with db.session() as s:
        assert s.scalars(select(User)).one().warned_at is None


def test_nobody_is_deleted_when_notices_can_not_be_sent(browser, monkeypatch):
    browser("ana@example.com")

    def fail(*_):
        raise mail.MailFailed

    monkeypatch.setattr(mail, "send", fail)
    visited(800)
    retention.tidy()
    visited(800)
    retention.tidy()
    assert accounts() == 1


def test_old_sessions_are_removed(browser):
    browser("ana@example.com")
    with db.session() as s:
        s.execute(update(SignIn).values(expires_at=db.now() - timedelta(minutes=1)))
    retention.tidy()
    with db.session() as s:
        assert s.scalars(select(SignIn)).all() == []


# ---------- pages ----------


def test_built_pages_are_served_safely(tmp_path):
    (tmp_path / "secret.txt").write_text("SECRET")
    site = tmp_path / "dist"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<html>page</html>")
    (site / "assets" / "app-1.js").write_text("code()")
    app = FastAPI()
    app.include_router(pages.router(site))
    client = TestClient(app)
    for path in ("/", "/applications/5", "/index.html", "/privacy"):
        found = client.get(path)
        assert (
            found.text == "<html>page</html>" and "frame-ancestors 'none'" in found.headers["content-security-policy"]
        )
    asset = client.get("/assets/app-1.js")
    assert asset.text == "code()" and "immutable" in asset.headers["cache-control"]
    assert "javascript" in asset.headers["content-type"]
    for path in ("/assets/old.js", "/api/unknown", "/api"):
        assert client.get(path).status_code == 404
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/..%5c..%5c..%5csecret.txt"):
        assert "SECRET" not in client.get(path).text


def test_answers_carry_the_safety_headers(browser, monkeypatch):
    headers = browser().get("/api/site").headers
    assert headers["x-frame-options"] == "DENY" and headers["cache-control"] == "no-store"
    assert "strict-transport-security" not in headers
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert "max-age" in browser().get("/api/site").headers["strict-transport-security"]


# ---------- backups ----------


def test_a_backup_can_be_restored(ana, tmp_path):
    url = make_url(get_settings().owner_database_url.get_secret_value())
    file = backup.make(tmp_path, url)
    assert backup.check(file, backup.restore_server()) == []
    counts = file.with_suffix(".json")
    counts.write_text(counts.read_text().replace('"users": 1', '"users": 2'))
    assert backup.check(file, backup.restore_server()) == ["users: 1 rows instead of 2"]
    with backup._connect(backup.restore_server()) as connection:
        left = connection.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'restore_check_%'").fetchone()
    assert left == (0,)


def test_a_restored_database_without_protection_is_noticed(owner_engine, tmp_path):
    url = make_url(get_settings().owner_database_url.get_secret_value())
    with backup._connect(url) as connection:
        counts = backup._counts(connection)
    with owner_engine.begin() as connection:
        connection.execute(text("ALTER TABLE searches DISABLE ROW LEVEL SECURITY"))
    try:
        assert backup.problems(url, counts) == ["searches: people's rows aren't protected"]
    finally:
        with owner_engine.begin() as connection:
            connection.execute(text("ALTER TABLE searches ENABLE ROW LEVEL SECURITY"))
