"""The stored CV: who can reach it, and that nothing of it is left behind."""

import io
import json
import smtplib
import zipfile
from datetime import timedelta
from functools import cache

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from sqlalchemy import select, text, update

from app.core import db, files, mail, queue
from app.core.config import Settings, get_settings
from app.features.account import retention
from app.features.auth.models import User
from app.features.guide import cv_file, extract
from tests import fakes

real_storage = files.storage  # every test gets a fake one
PDF, DOCX = fakes.pdf(), fakes.docx()
read_once = cache(extract.read_file)  # it starts a process each time; tests/test_guide.py is about that


@pytest.fixture(autouse=True)
def quick_reading(monkeypatch):
    monkeypatch.setattr(extract, "read_file", read_once)


@pytest.fixture
def ana(browser, ai):
    return browser("ana@example.com")


@pytest.fixture
def bob(browser, ana):
    return browser("bob@example.com")


def upload(client, data: bytes):
    answer = client.post("/api/guide/cv", files={"file": ("Lina Berg.pdf", data)})
    while queue.run_next():  # the worker reads it
        pass
    return answer


def stored(client) -> dict | None:
    return client.get("/api/guide").json()["cv_file"]


def ana_id():
    with db.session() as s:
        return s.scalars(select(User.id).where(User.email == "ana@example.com")).one()


def waiting() -> list[str]:
    with db.session() as s:
        return list(s.scalars(select(files.FileDeletion.name)))


def time_passes() -> None:
    with db.session() as s:
        s.execute(update(files.FileDeletion).values(due_at=db.now() - timedelta(seconds=1)))


# ---------- keeping and reading it ----------


@pytest.mark.parametrize(("data", "kind"), [(PDF, "pdf"), (DOCX, "docx")], ids=["pdf", "docx"])
def test_an_uploaded_cv_can_be_downloaded(ana, data, kind):
    answer = upload(ana, data)
    assert (answer.status_code, answer.json()) == (202, {"kept": True})
    assert stored(ana)["kind"] == kind and waiting() == []
    found = ana.get("/api/guide/cv")
    assert found.content == data and found.headers["content-type"] == cv_file.TYPES[kind]
    assert found.headers["content-disposition"] == f'attachment; filename="cv.{kind}"'
    assert found.headers["cache-control"] == "no-store"


def test_the_stored_name_says_nothing_about_the_person(ana, bucket, owner_engine):
    upload(ana, PDF)
    (name,) = bucket.files
    assert len(name) == 32 and set(name) <= set("0123456789abcdef") and name != ana_id().hex
    with owner_engine.connect() as c:
        assert "Lina" not in str(c.execute(text("SELECT * FROM cv_files")).all())


def test_nobody_else_reaches_the_file(ana, bob, bucket):
    upload(ana, PDF)
    assert stored(bob) is None
    assert bob.get("/api/guide/cv").status_code == bob.post("/api/guide/cv/read").status_code == 404
    assert bob.delete("/api/guide/cv").status_code == 204
    assert len(bucket.files) == 1 and ana.get("/api/guide/cv").status_code == 200
    bob.delete("/api/account")
    assert len(bucket.files) == 1


def test_a_new_cv_replaces_only_the_persons_own(ana, bob, bucket):
    old, new = PDF, DOCX
    upload(bob, old)
    upload(ana, old)
    upload(ana, new)
    assert ana.get("/api/guide/cv").content == new and bob.get("/api/guide/cv").content == old
    assert len(bucket.files) == 2 and waiting() == []


def test_the_file_can_be_read_again(ana, ai):
    upload(ana, PDF)
    ana.post("/api/guide/confirm")
    ai.asked.clear()
    assert ana.post("/api/guide/cv/read").status_code == 202
    assert queue.run_next()
    assert "Lina Berg" in ai.asked[0]["cv"]
    assert ana.get("/api/guide").json()["step"] == "check"


@pytest.mark.parametrize("data", [b"MZ not a cv", b"%PDF-1.7 broken", b"PK\x03\x04 broken"])
def test_files_of_a_wrong_type_are_not_stored(ana, bucket, data):
    upload(ana, PDF)
    before = dict(bucket.files)
    assert upload(ana, data).status_code == 400
    assert bucket.files == before and stored(ana)["kind"] == "pdf"


def test_pasted_text_is_not_stored(ana, bucket):
    ana.post("/api/guide/text", json={"text": fakes.CV})
    assert bucket.files == {} and stored(ana) is None


def test_my_data_has_the_file(ana):
    data = DOCX
    upload(ana, data)
    z = zipfile.ZipFile(io.BytesIO(ana.get("/api/account/data").content))
    assert sorted(z.namelist()) == ["cv.docx", "my-data.json"] and z.read("cv.docx") == data


# ---------- deleting it ----------


def delete_file(ana):
    assert ana.delete("/api/guide/cv").status_code == 204


def delete_account(ana):
    assert ana.delete("/api/account").status_code == 204


def stay_away(_):
    with db.session() as s:
        now = db.now()
        s.execute(update(User).values(seen_at=now - timedelta(days=800), warned_at=now - timedelta(days=31)))
    retention.tidy()


every_way = pytest.mark.parametrize("way", [delete_file, delete_account, stay_away])


@every_way
def test_every_way_of_deleting_deletes_the_file(ana, bucket, way):
    upload(ana, PDF)
    way(ana)
    assert bucket.files == {} and waiting() == []


@every_way
def test_a_file_that_cannot_be_deleted_now_is_deleted_later(ana, bucket, way, owner_engine, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_email", "owner@example.com")
    upload(ana, PDF)
    me, name = str(ana_id()), next(iter(bucket.files))
    bucket.down = True
    outbox.clear()
    way(ana)
    assert waiting() == [name]
    ((_, subject, body),) = outbox
    assert subject == "Job agent: Files can't be deleted" and name not in body and "ana@" not in body
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM cv_files")).scalar_one() == 0
        assert me not in str(c.execute(text("SELECT * FROM file_deletions")).all())
    time_passes()
    files.delete_due()
    assert waiting() == [name]  # still down
    bucket.down = False
    files.delete_due()
    assert waiting() == [name]  # it waits a few minutes between two tries
    time_passes()
    files.delete_due()
    assert bucket.files == {} and waiting() == []


def test_deleting_the_file_keeps_the_profile(ana):
    upload(ana, PDF)
    delete_file(ana)
    assert stored(ana) is None and ana.get("/api/guide").json()["facts"]
    assert ana.get("/api/guide/cv").status_code == 404


def test_after_an_account_is_deleted_nothing_of_it_is_left(ana, bucket, owner_engine):
    upload(ana, PDF)
    me, name = str(ana_id()), next(iter(bucket.files))
    delete_account(ana)
    assert bucket.files == {}
    with owner_engine.connect() as c:
        for table in db.Base.metadata.tables:
            if table != "rate_limits":  # hashed counters that expire within a day
                rows = str(c.execute(text(f"SELECT * FROM {table}")).mappings().all())
                assert not [private for private in (me, name, "ana@", "Lina", "Nordlys") if private in rows], table


def test_an_upload_that_never_finished_is_cleaned_up(bucket):
    """The server stopped after the file was stored and before its row was."""
    name = files.put(b"%PDF-")
    files.delete_due()
    assert list(bucket.files) == [name]  # it may still be going on
    time_passes()
    files.delete_due()
    assert bucket.files == {}
    with pytest.raises(files.Unavailable), db.session() as s:
        files.keep(s, name)


# ---------- without storage ----------


def test_a_cv_is_read_even_when_it_cannot_be_kept(ana, bucket, caplog):
    bucket.down = True
    answer = upload(ana, PDF)
    assert (answer.status_code, answer.json()) == (202, {"kept": False})
    guide = ana.get("/api/guide").json()
    assert guide["step"] == "check" and guide["cv_file"] is None
    assert "Lina" not in caplog.text and "ana@" not in caplog.text


def test_a_failed_upload_leaves_the_earlier_file(ana, bucket):
    upload(ana, PDF)
    bucket.down = True
    upload(ana, DOCX)
    bucket.down = False
    assert stored(ana)["kind"] == "pdf" and ana.get("/api/guide/cv").status_code == 200


def test_people_are_told_when_the_storage_is_down(ana, bucket):
    upload(ana, PDF)
    bucket.down = True
    for method, path in [("GET", "/api/guide/cv"), ("POST", "/api/guide/cv/read"), ("GET", "/api/account/data")]:
        answer = ana.request(method, path)
        assert (answer.status_code, answer.json()["detail"]["code"]) == (503, "storage_unavailable")
    assert ana.get("/api/guide").json()["step"] == "check"  # not stuck in reading


def test_production_without_settings_keeps_no_files(ana, monkeypatch):
    real_storage.cache_clear()
    with monkeypatch.context() as m:
        m.setattr(get_settings(), "environment", "production")
        assert real_storage() is None
    real_storage.cache_clear()
    monkeypatch.setattr(files, "storage", lambda: None)
    assert upload(ana, PDF).json() == {"kept": False}
    assert ana.get("/api/guide").json()["step"] == "check" and waiting() == []


def test_half_of_the_storage_settings_are_refused_in_production(monkeypatch):
    monkeypatch.setenv("JOBWEB_ENVIRONMENT", "production")
    monkeypatch.setenv("JOBWEB_R2_BUCKET", "cvs")
    with pytest.raises(ValueError, match="JOBWEB_R2"):
        Settings()


def test_the_development_folder(tmp_path):
    folder = files.Folder(tmp_path / "files")
    assert folder.get("a") is None
    folder.delete("a")
    folder.put("a", b"1")
    assert folder.get("a") == b"1"
    folder.delete("a")
    assert folder.get("a") is None


class BrokenClient:
    """boto3's client, where every call fails."""

    def __init__(self, error: Exception):
        self.error = error

    def __getattr__(self, _):
        def fail(**_):
            raise self.error

        return fail


def test_r2_uses_the_eu_address_and_tells_problems_apart():
    r2 = files.R2("account", "bucket", "key", "secret")
    assert r2.client.meta.endpoint_url == "https://account.eu.r2.cloudflarestorage.com"
    assert r2.client.meta.region_name == "auto"
    r2.client = BrokenClient(ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject"))
    assert r2.get("a") is None
    for error in (ClientError({"Error": {"Code": "AccessDenied"}}, "x"), EndpointConnectionError(endpoint_url="x")):
        r2.client = BrokenClient(error)
        for call, arguments in ((r2.get, ["a"]), (r2.put, ["a", b""]), (r2.delete, ["a"])):
            with pytest.raises(files.Unavailable):
                call(*arguments)


# ---------- emails ----------


class Smtp:
    sent: list = []

    def __init__(self, *_, **__): ...
    def __enter__(self):
        return self

    def __exit__(self, *_): ...
    def starttls(self, **_): ...
    def send_message(self, message):
        self.sent.append(message)


@pytest.mark.parametrize(
    ("host", "off"),
    [("smtp.sendgrid.net", True), ("smtp.eu.sendgrid.net", True), ("smtp.example.com", False)],
)
def test_only_sendgrid_is_told_not_to_track(monkeypatch, host, off):
    monkeypatch.setattr(Smtp, "sent", [])
    monkeypatch.setattr(smtplib, "SMTP", Smtp)
    monkeypatch.setattr(get_settings(), "smtp_host", host)
    monkeypatch.setattr(get_settings(), "email_from", "hello@example.com")
    mail.send("ana@example.com", "Hi", "Text")
    raw = Smtp.sent[0].as_bytes().decode().replace("\n ", " ")  # as it is sent, with long lines joined again
    values = [line.removeprefix("X-SMTPAPI: ") for line in raw.splitlines() if line.startswith("X-SMTPAPI")]
    never = {"settings": {"enable": 0}}
    assert [json.loads(v) for v in values] == ([{"filters": {"clicktrack": never, "opentrack": never}}] if off else [])
