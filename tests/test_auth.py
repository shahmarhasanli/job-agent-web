import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import text, update

from app.core import db, mail
from app.core.config import Settings, get_settings
from app.features.auth import google, service
from app.features.auth.models import LoginCode, SignIn
from tests.conftest import code_in

ANA = "ana@example.com"


def problem(response) -> str:
    return response.json()["detail"]["code"]


def test_sign_in_and_out(browser, outbox):
    ana = browser()
    assert problem(ana.get("/api/account")) == "signed_out"
    assert ana.post("/api/auth/code", json={"email": "Ana@Example.com", "language": "az"}).status_code == 204
    to, subject, _ = outbox[0]
    assert to == ANA and subject.startswith("Giriş kodunuz")
    answer = ana.post("/api/auth/code/check", json={"email": ANA, "code": code_in(outbox), "language": "az"})
    assert answer.status_code == 204
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert ana.get("/api/account").json() == {"email": ANA, "name": "", "language": "az", "admin": False}

    token = ana.cookies["jobweb_session"]
    assert ana.post("/api/auth/sign-out").status_code == 204
    ana.cookies.set("jobweb_session", token)  # a stolen copy is useless too
    assert problem(ana.get("/api/account")) == "signed_out"


def test_signing_in_again_opens_the_same_account(browser, owner_engine):
    browser(ANA)
    browser(ANA)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
        stored = c.execute(text("SELECT token_hash FROM sessions")).scalars().all()
    assert len(stored) == 2


def test_a_code_works_once_and_only_for_its_address(browser, outbox):
    b = browser()
    b.post("/api/auth/code", json={"email": ANA})
    code = code_in(outbox)
    assert problem(b.post("/api/auth/code/check", json={"email": "other@example.com", "code": code})) == "wrong_code"
    assert b.post("/api/auth/code/check", json={"email": ANA, "code": code}).status_code == 204
    assert problem(b.post("/api/auth/code/check", json={"email": ANA, "code": code})) == "wrong_code"


def test_a_new_code_replaces_the_old_one(browser, outbox):
    b = browser()
    b.post("/api/auth/code", json={"email": ANA})
    old = code_in(outbox)
    b.post("/api/auth/code", json={"email": ANA})
    if old != code_in(outbox):
        assert problem(b.post("/api/auth/code/check", json={"email": ANA, "code": old})) == "wrong_code"


def test_five_wrong_tries_end_the_code(browser, outbox):
    b = browser()
    b.post("/api/auth/code", json={"email": ANA})
    right = code_in(outbox)
    wrong = "000000" if right != "000000" else "111111"
    with ThreadPoolExecutor(5) as pool:  # at the same time, too
        assert not any(pool.map(lambda _: service.use_code(ANA, wrong), range(5)))
    assert problem(b.post("/api/auth/code/check", json={"email": ANA, "code": right})) == "wrong_code"


def test_a_code_used_twice_at_once_opens_one_session(browser, outbox):
    browser().post("/api/auth/code", json={"email": ANA})
    code = code_in(outbox)
    with ThreadPoolExecutor(5) as pool:
        assert sum(pool.map(lambda _: service.use_code(ANA, code), range(5))) == 1


def test_expired_codes_and_sessions_stop_working(browser, outbox):
    ana = browser(ANA)
    with db.session() as s:
        s.execute(update(SignIn).values(expires_at=db.now() - timedelta(seconds=1)))
    assert problem(ana.get("/api/account")) == "signed_out"
    ana.post("/api/auth/code", json={"email": ANA})
    with db.session() as s:
        s.execute(update(LoginCode).values(expires_at=db.now() - timedelta(seconds=1)))
    assert not service.use_code(ANA, code_in(outbox))


def test_too_many_emails_are_refused(browser, outbox):
    b = browser()
    answers = [b.post("/api/auth/code", json={"email": ANA}) for _ in range(6)]
    assert [a.status_code for a in answers] == [204] * 5 + [429]
    assert int(answers[-1].headers["retry-after"]) > 0
    assert len(outbox) == 5
    assert b.post("/api/auth/code", json={"email": "other@example.com"}).status_code == 204


def test_nothing_private_is_stored_readably(browser, outbox, owner_engine):
    b = browser()
    b.post("/api/auth/code", json={"email": ANA})
    with owner_engine.connect() as c:
        stored = str(
            c.execute(text("SELECT * FROM login_codes")).all() + c.execute(text("SELECT * FROM rate_limits")).all()
        )
    assert ANA not in stored and code_in(outbox) not in stored and "testclient" not in stored


def test_email_trouble_is_reported(browser, monkeypatch):
    def fail(*_):
        raise mail.MailFailed("down")

    b = browser()
    monkeypatch.setattr(mail, "send", fail)
    assert problem(b.post("/api/auth/code", json={"email": ANA})) == "email_failed"


def test_invalid_input_is_not_repeated(browser):
    answer = browser().post("/api/auth/code", json={"email": "<script>secret"})
    assert answer.status_code == 422 and answer.json()["detail"] == {"code": "invalid", "fields": ["email"]}


def test_other_sites_cannot_change_anything(browser):
    ana = browser(ANA)
    assert problem(ana.delete("/api/account", headers={"Origin": "https://evil.example"})) == "wrong_site"
    assert ana.get("/api/account").status_code == 200


# ---------- Google ----------


@pytest.fixture
def with_google(monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "id")
    monkeypatch.setattr(type(get_settings()), "google", True)

    def sign_in(client, **claims):
        """Everything but Google's own page. Returns where the person lands."""
        start = client.get("/api/auth/google/start", follow_redirects=False)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        claims = {"sub": "g1", "email": "ana@gmail.com", "email_verified": True, "nonce": query["nonce"][0]} | claims
        monkeypatch.setattr(google, "exchange", lambda code, verifier: claims)
        back = client.get(
            "/api/auth/google/callback", params={"state": query["state"][0], "code": "c"}, follow_redirects=False
        )
        return urlsplit(back.headers["location"]).query

    return sign_in


def test_google_sign_in(browser, with_google):
    b = browser()
    assert b.get("/api/auth/options").json() == {"google": True}
    assert with_google(b, name="Ana") == ""
    assert b.get("/api/account").json()["name"] == "Ana"
    # The same person later, after changing the address at Google.
    again = browser()
    assert with_google(again, email="new@gmail.com") == ""
    assert again.get("/api/account").json()["email"] == "ana@gmail.com"


def test_google_opens_an_account_made_with_a_code(browser, with_google, owner_engine):
    browser("ana@gmail.com")
    b = browser()
    assert with_google(b) == ""
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM users")).scalar_one() == 1


@pytest.mark.parametrize("claims", [{"email": ANA}, {"email_verified": False}, {"sub": "someone-else"}])
def test_google_cannot_open_an_account_it_cannot_prove(browser, with_google, claims):
    browser(ANA)
    with_google(browser())
    b = browser()
    assert with_google(b, **({"sub": "g2"} | claims)) == "signin=use_email"
    assert b.get("/api/account").status_code == 401


def test_google_answers_must_belong_to_this_browser(browser, with_google):
    b = browser()
    assert with_google(b, nonce="other") == "signin=failed"
    b.get("/api/auth/google/start", follow_redirects=False)
    back = b.get("/api/auth/google/callback", params={"state": "forged", "code": "c"}, follow_redirects=False)
    assert back.headers["location"].endswith("signin=cancelled")
    stranger = browser().get("/api/auth/google/callback", params={"state": "x", "code": "c"}, follow_redirects=False)
    assert stranger.headers["location"].endswith("signin=failed")
    assert b.get("/api/account").status_code == 401


def test_google_is_hidden_until_it_is_set_up(browser):
    b = browser()
    assert b.get("/api/auth/options").json() == {"google": False}
    assert b.get("/api/auth/google/start").status_code == 404


def test_google_cookie_keeps_state_in_the_browser(browser, with_google):
    start = browser().get("/api/auth/google/start", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    value = start.headers["set-cookie"].split("=", 1)[1].split(";")[0].strip('"')
    assert json.loads(base64.urlsafe_b64decode(value))[0] == state


# ---------- settings ----------


def test_production_needs_real_settings():
    with pytest.raises(ValueError, match="JOBWEB_SECRET.*JOBWEB_PUBLIC_URL.*JOBWEB_SMTP_HOST"):
        Settings(environment="production")
