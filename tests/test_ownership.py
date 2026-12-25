"""Nobody can reach another person's rows: not through the app's code, and not around it."""

import json

import pytest
from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core import db
from app.core.config import get_settings
from app.core.ownership import OwnershipError, bind
from app.features.account.router import owned_models
from app.features.applications.models import Application
from app.features.auth.models import User
from app.features.guide.models import Guide
from app.features.jobs.models import Feed, Job
from app.features.matching.models import UserJob
from app.features.profile.models import JobSearch, ProfileFact, SavedAnswer

# One example row for every table with personal data. A new table without one fails the tests.
EXAMPLES = {
    ProfileFact: {"kind": "role", "position": 0, "text": "SECRET"},
    SavedAnswer: {"key": "salary", "answer": "SECRET"},
    JobSearch: {"settings": {"titles": "SECRET"}},
    Guide: {"suggestion": {"titles": "SECRET"}},
    UserJob: {"job_id": 1, "summary": "SECRET"},
    Application: {"job_id": 1, "draft": {"letter": "SECRET"}},
}
every_table = pytest.mark.parametrize("model", list(EXAMPLES), ids=lambda m: m.__tablename__)


@pytest.fixture
def people(browser):
    """Ana, who has data everywhere, and Bob, who has none."""
    ana, bob = browser("ana@example.com"), browser("bob@example.com")
    with db.session() as s:
        ids = dict(s.execute(select(User.email, User.id)).all())
    ana.id, bob.id = ids["ana@example.com"], ids["bob@example.com"]
    with db.session() as s:
        s.add(Feed(id=1, source="lever", board="acme", name="Acme"))
        s.flush()
        texts = ("url", "title", "company", "location", "workplace", "salary", "description", "relocation")
        more = ("relocation_quote", "content_hash", "external_id")
        s.add(Job(id=1, feed_id=1, **dict.fromkeys(texts + more, "")))
    with db.owned_session(ana.id) as s:
        s.add_all(model(**values) for model, values in EXAMPLES.items())
    return ana, bob


def test_every_personal_table_is_covered(owner_engine):
    assert set(owned_models()) == set(EXAMPLES)
    with owner_engine.connect() as c:
        with_owner = set(
            c.execute(text("SELECT table_name FROM information_schema.columns WHERE column_name = 'user_id'")).scalars()
        )
        protected = set(
            c.execute(
                text("SELECT c.relname FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid WHERE c.relrowsecurity")
            ).scalars()
        )
    names = {m.__tablename__ for m in EXAMPLES}
    assert (
        with_owner - {"sessions", "llm_usage", "tasks"} == names
    )  # these must be read for everyone, and hold no texts
    assert protected == names


@every_table
def test_the_code_only_sees_own_rows(people, model):
    ana, bob = people
    with db.owned_session(ana.id) as s:
        row = s.scalars(select(model)).one()
    with db.owned_session(bob.id) as s:
        assert s.scalars(select(model)).all() == []
        assert s.get(model, row.id) is None
        assert s.execute(update(model).values(user_id=bob.id)).rowcount == 0
        assert s.execute(delete(model)).rowcount == 0
    with db.owned_session(ana.id) as s:
        assert s.scalars(select(model)).one().id == row.id


@every_table
def test_the_code_alone_is_enough(people, model, owner_engine):
    """As the database owner, where PostgreSQL checks nothing."""
    ana, bob = people
    with Session(owner_engine) as s:
        bind(s, bob.id)
        assert s.scalars(select(model)).all() == []
        assert s.execute(update(model).values(user_id=bob.id)).rowcount == 0
        assert s.execute(delete(model)).rowcount == 0
    with Session(owner_engine) as s:
        bind(s, ana.id)
        assert len(s.scalars(select(model)).all()) == 1


@every_table
def test_postgres_only_shows_own_rows_even_to_raw_sql(people, model):
    ana, bob = people
    table = model.__tablename__
    with db.owned_session(bob.id) as s:
        assert s.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        assert s.execute(text(f"DELETE FROM {table}")).rowcount == 0
    with db.session() as s:  # nobody
        assert s.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
    with db.owned_session(ana.id) as s:
        assert s.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1


@every_table
def test_nobody_can_write_for_someone_else(people, model):
    ana, bob = people
    values = EXAMPLES[model]
    with pytest.raises(OwnershipError), db.owned_session(bob.id) as s:
        s.add(model(user_id=ana.id, **values))
    with pytest.raises(OwnershipError), db.session() as s:
        s.add(model(**values))
    with pytest.raises(OwnershipError), db.session() as s:
        s.scalars(select(model)).all()
    with pytest.raises(ProgrammingError, match="row-level security"), db.owned_session(bob.id) as s:
        s.execute(insert(model).values(user_id=ana.id, **values))
    with pytest.raises(ProgrammingError, match="row-level security"), db.owned_session(ana.id) as s:
        s.connection().execute(update(model.__table__).values(user_id=bob.id))


def test_a_connection_does_not_remember_the_last_person(people):
    ana, _ = people
    with db.get_engine().connect() as connection:
        with Session(bind=connection) as s:
            bind(s, ana.id)
            assert s.scalars(select(SavedAnswer)).one()
        connection.rollback()
        assert connection.execute(text("SELECT count(*) FROM saved_answers")).scalar_one() == 0


def test_a_session_cannot_change_owner(people):
    ana, bob = people
    with pytest.raises(OwnershipError), db.owned_session(ana.id) as s:
        bind(s, bob.id)


def test_a_child_cannot_belong_to_someone_elses_fact(people):
    ana, bob = people
    with db.owned_session(ana.id) as s:
        fact = s.scalars(select(ProfileFact)).one()
    with pytest.raises(Exception, match="fk_profile_facts_parent"), db.owned_session(bob.id) as s:
        s.add(ProfileFact(parent_id=fact.id, kind="bullet", position=0, text="x"))


def test_the_app_refuses_to_run_as_the_database_owner(monkeypatch, owner_engine):
    db.check_role()
    monkeypatch.setattr(db, "get_engine", lambda: owner_engine)
    with pytest.raises(RuntimeError, match="jobweb_app"):
        db.check_role()


# ---------- the account page ----------


def test_download_has_everything_of_mine_and_nothing_of_others(people):
    ana, bob = people
    answer = ana.get("/api/account/data")
    assert "attachment" in answer.headers["content-disposition"] and answer.headers["cache-control"] == "no-store"
    mine = answer.json()
    assert mine["account"]["email"] == "ana@example.com"
    for model in EXAMPLES:
        assert "SECRET" in json.dumps(mine[model.__tablename__])
    theirs = bob.get("/api/account/data").text
    assert "SECRET" not in theirs and "ana@" not in theirs


def test_deleting_leaves_nothing_behind(people, owner_engine):
    ana, bob = people
    ana.post("/api/auth/code", json={"email": "ana@example.com"})
    assert ana.delete("/api/account").status_code == 204
    assert ana.get("/api/account").status_code == 401
    assert bob.get("/api/account").status_code == 200
    with owner_engine.connect() as c:
        for table in db.Base.metadata.tables:
            if table != "rate_limits":  # hashed counters that expire within the hour
                rows = str(c.execute(text(f"SELECT * FROM {table}")).mappings().all())
                assert str(ana.id) not in rows and "ana@" not in rows and "SECRET" not in rows
        assert c.execute(text("SELECT count(*) FROM login_codes")).scalar_one() == 0


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/account"), ("PATCH", "/api/account"), ("GET", "/api/account/data"), ("DELETE", "/api/account")],
)
def test_the_account_needs_a_sign_in(browser, method, path):
    assert browser().request(method, path, json={"language": "az"}).status_code == 401


def test_language_is_kept(browser):
    ana = browser("ana@example.com")
    assert ana.patch("/api/account", json={"language": "az"}).status_code == 204
    assert ana.get("/api/account").json()["language"] == "az"
    assert ana.patch("/api/account", json={"language": "xx"}).status_code == 422


def test_health(browser):
    assert browser().get("/api/health").json() == {"ok": True}
    assert not get_settings().production
