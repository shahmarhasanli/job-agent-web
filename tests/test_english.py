import json

import pytest
from sqlalchemy import select, update

from app.core import db, queue
from app.features.auth.models import User
from app.features.profile import english
from app.features.profile.models import FactKind, ProfileFact
from tests import fakes


@pytest.fixture
def person(browser, ai):
    """Someone whose CV in Azerbaijani was just read."""
    client = browser("rashad@example.com")
    ai.answers, ai.english = [fakes.az_answer()], fakes.AZ_IN_ENGLISH
    client.post("/api/guide/text", json={"text": fakes.AZ_CV})
    ai.asked.clear()
    with db.session() as s:
        client.id = s.scalars(select(User.id)).one()
    return client


def state(client) -> dict:
    return client.get("/api/guide").json()


def line(client, text: str) -> dict:
    return next(f for f in state(client)["facts"] if f["text"] == text)


def sent(ai, run: int = -1) -> list[dict]:
    return [json.loads(row) for row in ai.asked[run]["lines"].splitlines()]


def test_lines_get_an_english_version_that_the_person_confirms(person, ai):
    before = state(person)
    assert before["step"] == "check" and before["english"] == "working"  # nobody waits for it
    assert all(f["english"] is None for f in before["facts"])
    assert queue.run_next() and not queue.run_next()

    now = state(person)
    assert now["english"] == "ready" and not any(f["english_ok"] or f["check_numbers"] for f in now["facts"])
    job = line(person, "Baş mühasib")
    assert job["english"] == {"text": "Chief Accountant", "label": "", "start": "March 2018", "end": "Present"}
    assert job["organization"] == "Xəzər Mebel MMC"
    skills = line(person, "1C, Excel")["english"]
    assert (skills["label"], skills["text"]) == ("Software", "1C, Excel")

    assert person.post("/api/guide/confirm", json={"english": [job["id"]]}).status_code == 204
    now = state(person)
    assert [f["text"] for f in now["facts"] if f["english_ok"]] == ["Baş mühasib"]  # only what was on the screen
    assert now["step"] == "search"


def test_who_the_person_is_is_never_sent(person, ai):
    assert queue.run_next()
    everything = str(ai.asked)
    assert "Bakı" in everything and "Xəzər" in everything
    assert "Rəşad" not in everything and "rashad@example.com" not in everything


def test_an_english_cv_stays_as_it_is(browser, ai):
    ana = browser("ana@example.com")
    ana.post("/api/guide/text", json={"text": fakes.CV})
    assert queue.run_next()
    now = state(ana)
    assert now["english"] == "ready" and all(f["english"] is None for f in now["facts"])
    ana.post("/api/profile/english")
    ai.asked.clear()
    assert queue.run_next() and ai.asked == []  # looked at once, never again


def test_without_ai_the_person_types_it(person, ai, browser):
    ai.answers = [fakes.OFF]
    assert queue.run_next()
    assert state(person)["english"] == "missing"
    job = line(person, "Baş mühasib")
    url = f"/api/profile/facts/{job['id']}/english"
    typed = {"text": "Chief Accountant", "start": "March 2018", "end": "Present"}
    assert browser("bob@example.com").put(url, json=typed).status_code == 404
    assert person.put(url, json=typed).status_code == 204
    job = line(person, "Baş mühasib")
    assert job["english"]["end"] == "Present" and job["english_ok"]

    ai.answers = [fakes.az_answer()]
    assert person.post("/api/profile/english").status_code == 202
    assert queue.run_next() and state(person)["english"] == "ready"
    assert "Baş mühasib" not in [row["text"] for row in sent(ai)]  # theirs is kept
    assert line(person, "Baş mühasib")["english_ok"]


def test_a_name_has_no_english_version(person):
    name = line(person, "Rəşad Məmmədov")
    assert person.put(f"/api/profile/facts/{name['id']}/english", json={"text": "Rashad"}).status_code == 404


def test_an_english_cv_without_ai_shows_no_problem(browser, ai):
    ana = browser("ana@example.com")
    ana.post("/api/guide/text", json={"text": fakes.CV})
    ai.answers = [fakes.OFF]
    assert queue.run_next() and state(ana)["english"] == "ready"


def test_the_short_form_is_translated_too(person, ai):
    assert queue.run_next()
    form = {"title": "Mühasib", "organization": "Şəfəq MMC", "end": "hazırda"}
    ai.english = {"Mühasib": {"text": "Accountant", "end": "Present"}}
    assert person.post("/api/guide/short", json=form).status_code == 204
    assert state(person)["english"] == "working" and queue.run_next()
    assert line(person, "Mühasib")["english"] == {"text": "Accountant", "label": "", "start": "", "end": "Present"}


def test_a_changed_line_is_translated_again(person, ai):
    assert queue.run_next()
    job = line(person, "Baş mühasib")
    person.post("/api/guide/confirm", json={"english": [f["id"] for f in state(person)["facts"]]})
    url = f"/api/profile/facts/{job['id']}"
    own = {"text": "Baş mühasib", "start": "mart 2018", "end": "hazırda"}
    person.put(url, json=own | {"organization": "Xəzər MMC"})
    assert line(person, "Baş mühasib")["english_ok"]  # a company's name isn't translated
    assert not queue.run_next()

    person.put(url, json=own | {"text": "Mühasib"})
    job = line(person, "Mühasib")
    assert (job["english"], job["english_ok"]) == (None, False)
    ai.english = {"Mühasib": {"text": "Accountant"}}
    assert queue.run_next() and [row["text"] for row in sent(ai)] == ["Mühasib"]
    job = line(person, "Mühasib")
    assert job["english"]["text"] == "Accountant" and not job["english_ok"]


def test_a_late_answer_never_replaces_the_persons_change(person, ai):
    role = line(person, "Baş mühasib")["id"]
    bullet = line(person, "Hər ay ƏDV bəyannaməsini hazırlayıram")["id"]
    ai.english = None

    def slow(_, given):
        person.put(f"/api/profile/facts/{role}/english", json={"text": "Head of Accounting"})
        person.put(f"/api/profile/facts/{bullet}", json={"text": "Vergi hesabatlarını hazırlayıram"})
        ai.english = {"Vergi hesabatlarını hazırlayıram": {"text": "Prepare tax reports"}}
        return fakes.translated(given["lines"], fakes.AZ_IN_ENGLISH)

    ai.answers = [slow]
    assert queue.run_next()
    assert line(person, "Baş mühasib")["english"]["text"] == "Head of Accounting"
    changed = line(person, "Vergi hesabatlarını hazırlayıram")["english"]
    assert changed["text"] == "Prepare tax reports"  # translated in the same task's next round
    assert len(ai.asked) == 2 and len(sent(ai)) == 1


def test_runs_are_limited(person, ai, monkeypatch):
    monkeypatch.setattr(english, "A_MONTH", 0)
    assert queue.run_next() and ai.asked == [] and state(person)["english"] == "missing"


def test_an_account_deleted_meanwhile_is_no_trouble(person, ai):
    ai.english, ai.answers = None, [lambda *_: person.delete("/api/account") and {"lines": []}]
    assert queue.run_next()


def test_other_numbers_are_pointed_out(person, ai):
    ai.english = fakes.AZ_IN_ENGLISH | {
        "35 işçinin əmək haqqını hesablayıram": {"text": "Calculate payroll for 350 employees"}
    }
    assert queue.run_next()
    assert [f["text"] for f in state(person)["facts"] if f["check_numbers"]] == ["35 işçinin əmək haqqını hesablayıram"]


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ({"text": " Accountant\n", "start": "2018"}, {"text": "Accountant", "label": "", "start": "2018", "end": "indi"}),
        ({"text": "", "start": "", "end": "Present"}, {"text": "Mühasib", "label": "", "start": "2018", "end": "Present"}),
        ({"text": "Accountant", "label": "Boss", "end": "Present"}, {"text": "Accountant", "label": "", "start": "2018", "end": "Present"}),
        ({"text": "Mühasib", "start": "2018", "end": "indi"}, {}),
        ({}, {}),
    ],
)  # fmt: skip
def test_nothing_appears_or_disappears(given, expected):
    fact = ProfileFact(kind=FactKind.ROLE, text="Mühasib", label="", start="2018", end="indi", organization="")
    assert english.version(fact, given) == expected


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        (FactKind.BULLET, "Built the search for a team of nine", True),
        (FactKind.BULLET, "Satis hesabatlari hazirlayiram", False),
        (FactKind.SKILLS, "Python, SQL", True),
        (FactKind.EDUCATION, "Mühasibat uçotu", False),
        (FactKind.CONTACT, "Bakı", True),  # a place alone says nothing about the CV
    ],
)
def test_guessing_the_language(kind, text, expected):
    assert english.looks_english([ProfileFact(kind=kind, text=text, label="")]) is expected


def test_rows_from_before_are_waiting(person, ai):
    assert queue.run_next()
    with db.owned_session(person.id) as s:
        s.execute(update(ProfileFact).values(english=None))
    with db.owned_session(person.id) as s:
        facts = list(s.scalars(select(ProfileFact)))
    assert len(english.waiting(facts)) == len(facts) - 2  # not the name and the email
