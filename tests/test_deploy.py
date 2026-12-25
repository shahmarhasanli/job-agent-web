"""The files that set up the server. Nothing here reaches Azure."""

import json
import re
import uuid
import zipfile
from io import BytesIO

import pytest
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import OperationalError

from app.core.config import ROOT, Settings, get_settings
from scripts import prepare, server

DEPLOY = ROOT / "deploy"
OWNER_FILLS_IN = {"JOBWEB_LEGAL_REVIEWED_ON": "2027-01-15"}


def made(existing: set[str] = frozenset()) -> dict[str, str]:
    return server.settings("jobs.example", "db.example", "Pg1owner", existing)


def test_the_servers_settings_are_the_ones_the_site_needs(monkeypatch):
    known = {f"JOBWEB_{name.upper()}" for name in Settings.model_fields}
    ours = {k: v for k, v in made().items() if k.startswith("JOBWEB_")}
    assert ours.keys() <= known
    for name, value in ours.items():
        monkeypatch.setenv(name, value or OWNER_FILLS_IN.get(name, "x"))
    settings = Settings()
    assert settings.production and settings.r2 and settings.google and settings.public_url == "https://jobs.example"
    assert make_url(settings.database_url.get_secret_value()).query == {"sslmode": "verify-full"}


def test_creating_again_keeps_what_the_owner_filled_in():
    first, second = made(), made(set(made()))
    assert not {"JOBWEB_SECRET", "JOBWEB_SHAHAGENT_KEY", "JOBWEB_SMTP_HOST"} & second.keys()
    # The database gets a new owner's password each time, and the site a new one of its own.
    assert "Pg1owner" in second["JOBWEB_OWNER_DATABASE_URL"] and "Pg1owner" not in second["JOBWEB_DATABASE_URL"]
    assert first["JOBWEB_DATABASE_URL"] != second["JOBWEB_DATABASE_URL"]


def test_wrong_settings_do_not_print_secrets(monkeypatch):
    monkeypatch.setenv("JOBWEB_ENVIRONMENT", "production")
    monkeypatch.setenv("JOBWEB_SECRET", "hush" * 10)
    monkeypatch.setenv("JOBWEB_OWNER_DATABASE_URL", "postgresql://a:hush@b/c")
    with pytest.raises(ValueError, match="JOBWEB_SMTP_HOST") as caught:
        Settings()
    assert "hush" not in str(caught.value)


def test_the_role_gets_the_password_from_the_settings(owner_engine):
    role = f"test_{uuid.uuid4().hex[:8]}"
    owner = get_settings().owner_database_url.get_secret_value()

    def sign_in(password: str) -> None:
        engine = create_engine(make_url(owner).set(username=role, password=password))
        with engine.connect() as c:
            assert c.execute(text("SELECT current_user")).scalar_one() == role
        engine.dispose()

    try:
        for password in ("first", "it's second"):
            app = make_url(owner).set(username=role, password=password)
            prepare.role(owner, app.render_as_string(hide_password=False))
            sign_in(password)
        with pytest.raises(OperationalError):
            sign_in("first")
        with owner_engine.connect() as c:
            query = "SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname = :r"
            assert c.execute(text(query), {"r": role}).scalar_one() is False
    finally:
        with owner_engine.begin() as c:
            c.execute(text(f"DROP ROLE IF EXISTS {role}"))
    with pytest.raises(SystemExit, match="role of its own"):
        prepare.role(owner, owner)


def test_sent_files_are_complete_and_have_linux_line_ends(tmp_path):
    (tmp_path / "a.sh").write_bytes(b"one\r\ntwo\r\n")
    (tmp_path / "b.bin").write_bytes(b"\0\r\n")
    data = server.packed({"x/a.sh": tmp_path / "a.sh", "b.bin": tmp_path / "b.bin"}, {"version.txt": "abc"})
    with zipfile.ZipFile(BytesIO(data)) as sent:
        assert sent.read("x/a.sh") == b"one\ntwo\n" and sent.read("b.bin") == b"\0\r\n"
        assert sent.read("version.txt") == b"abc"
    names = server.release_files().keys()
    assert {"app/main.py", "app/features/jobs/companies.csv", "migrations/env.py"} <= names
    assert not [n for n in names if n.startswith(("tests/", "evals/")) or "site.json" in n or n == "deploy/azure.json"]


def test_the_template_starts_what_we_send():
    template = (DEPLOY / "azure.json").read_text(encoding="utf8")
    [command] = re.findall(r'"appCommandLine": "bash (.*?)"', template)
    assert command in server.SENT and "appSettings" not in template
    # The site must never keep the owner's password: App Service gives each setting under two names.
    start = (ROOT / command).read_bytes()
    assert b"\r" not in start
    left = start.split(b"scripts.prepare")[1]
    assert b"unset JOBWEB_OWNER_DATABASE_URL APPSETTING_JOBWEB_OWNER_DATABASE_URL" in left.split(b"app.worker")[0]


def test_site_values_are_checked(tmp_path):
    values = json.loads((DEPLOY / "site.example.json").read_text(encoding="utf8"))
    file = tmp_path / "site.json"
    file.write_text(json.dumps(values))
    assert server.site(file) == values
    file.write_text("{}")
    with pytest.raises(SystemExit, match="domain"):
        server.site(file)
