"""Many visitors, few database connections."""

import contextlib

from app.core import db


def test_two_versions_fit_into_the_database():
    pool = db.get_engine().pool
    each = pool.size() + pool._max_overflow
    assert 2 * 2 * each + 1 <= 35  # site and worker, old and new, and the migration of the new one


def test_without_a_free_connection_the_site_says_busy(ana, outbox, monkeypatch, caplog):
    pool = db.get_engine().pool
    monkeypatch.setattr(pool, "_timeout", 0.1)
    with contextlib.ExitStack() as taken:
        for _ in range(db.CONNECTIONS):
            taken.enter_context(db.get_engine().connect())
        answer = ana.get("/api/matches")
        assert (answer.status_code, answer.json()["detail"]["code"]) == (503, "busy")
        assert answer.headers["Retry-After"] == "5"
        assert "all database connections are in use" in caplog.text
    assert ana.get("/api/matches").status_code == 200
