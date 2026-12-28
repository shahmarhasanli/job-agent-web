import json
import re
from io import BytesIO

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import select, update

from app.core import db, queue
from app.features.applications.models import Application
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
    assert state(person)["english"] == "later"
    job = line(person, "Baş mühasib")
    url = f"/api/profile/facts/{job['id']}/english"
    typed = {"text": "Chief Accountant", "start": "March 2018", "end": "Present"}
    assert browser("bob@example.com").put(url, json=typed).status_code == 404
    assert person.put(url, json=typed).status_code == 204
    job = line(person, "Baş mühasib")
    assert job["english"]["end"] == "Present" and job["english_ok"]

    ai.answers = [fakes.az_answer()]
    fakes.time_passes()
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
    ("text", "translation", "differ"),
    [
        ("Оборот 1 200 000 тенге", "Turnover of 1,200,000 tenge", False),
        ("Gündə 12 000 əməliyyat", "12,000 transactions a day", False),
        ("Gündə 12 000 əməliyyat", "120,000 transactions a day", True),
        ("2019 500 müştəri", "500 customers in 2019", False),  # a year and a number
        ("Сократил на 12,5 %", "Cut by 12.5%", False),
        ("2.500 müşteri", "2,500 customers", False),
        ("2.500 müşteri", "2.5 customers", True),
    ],
)
def test_numbers_are_compared_as_people_write_them(text, translation, differ):
    fact = ProfileFact(kind=FactKind.BULLET, text=text, label="", start="", end="", organization="")
    fact.english = english.version(fact, {"text": translation})
    assert english.numbers_differ(fact) is differ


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


# ---------- in applications ----------


def words_of(data: bytes) -> str:
    return "\n".join(p.text for p in Document(BytesIO(data)).paragraphs)


def pdf_words(data: bytes) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages).split())


def application(client, job: int) -> dict:
    return client.get(f"/api/applications/{job}").json()


def download(client, job: int, name: str = "cv.docx"):
    return client.get(f"/api/applications/{job}/files/{name}")


def written(_, given: dict) -> dict:
    """An application, by the numbers in the facts the AI got."""
    number = {text: int(n) for n, text in re.findall(r"\[(\d+)\] \w+[^:]*: (.*?)(?: \(.*\))?$", given["facts"], re.M)}
    bullet = {"fact_id": number["Prepare monthly VAT returns"], "text": "Prepare VAT returns every month"}
    skills = [n for text, n in number.items() if text == "1C, Excel"]
    return {
        "headline_id": number["Chief Accountant"],
        "summary": "Chief Accountant in Baku.",
        "skill_ids": skills,
        "bullets": [bullet],
        "letter": "I prepare monthly VAT returns.",
    }


def prepare(client, job: int) -> dict:
    assert client.post(f"/api/applications/{job}/prepare").status_code == 202
    while queue.run_next():
        pass
    return application(client, job)


OWN_WORDS = ("mühasib", "mart", "hazırda", "bakalavr", "Proqramlar", "Dillər", "Bakı", "əmək")


def confirm_all(client) -> None:
    seen = [f["id"] for f in state(client)["facts"] if f["english"]]
    assert client.post("/api/guide/confirm", json={"english": seen}).status_code == 204


@pytest.mark.parametrize("with_ai", [True, False])
def test_the_whole_cv_is_in_english(person, ai, add, with_ai):
    (job,) = add({"company": "Acme"})
    assert queue.run_next()
    confirm_all(person)
    ai.answers = [written if with_ai else fakes.OFF]
    found = prepare(person, job)
    assert found["by_ai"] is with_ai and found["english_lines"] == [] and found["unsupported"] == {}
    for text in (words_of(download(person, job).content), pdf_words(download(person, job, "cv.pdf").content)):
        for word in (
            "Chief Accountant",
            "March 2018",
            "Present",
            "Bachelor's degree in Accounting",
            "Baku, Azerbaijan",
        ):
            assert word in text
        assert "Software" in text and "Azerbaijani, English (intermediate)" in text
        assert not [w for w in OWN_WORDS if w.casefold() in text.casefold()]
        assert "Xəzər Mebel MMC" in text and "Abşeron İqtisad Universiteti" in text  # names stay
    if with_ai:
        sent_facts = next(a["facts"] for a in ai.asked if a["workflow"] == "write-application")
        assert "Chief Accountant" in sent_facts and "mühasib" not in sent_facts.casefold()


def test_a_download_waits_until_the_english_lines_were_seen(person, ai, add):
    """Translated only when the application was written, so the person hasn't seen it."""
    (job,) = add({})
    person.post("/api/guide/confirm")
    ai.answers = [written]
    found = prepare(person, job)
    lines = {f["text"]: f["english"]["text"] for f in found["english_lines"]}
    assert lines["Baş mühasib"] == "Chief Accountant" and found["draft"]["letter"]
    for name in ("cv.docx", "cv.pdf", "letter.docx"):
        assert download(person, job, name).json()["detail"]["code"] == "english_unconfirmed"
    ids = [f["id"] for f in found["english_lines"]]
    assert person.post("/api/profile/english/confirm", json={"ids": ids[1:]}).status_code == 204
    assert [f["id"] for f in application(person, job)["english_lines"]] == ids[:1]
    assert person.post("/api/profile/english/confirm", json={"ids": ids}).status_code == 204
    assert application(person, job)["english_lines"] == [] and download(person, job).status_code == 200


def test_nobody_confirms_the_lines_of_someone_else(person, browser):
    assert queue.run_next()
    ids = [f["id"] for f in state(person)["facts"] if f["english"]]
    assert browser("other@example.com").post("/api/profile/english/confirm", json={"ids": ids}).status_code == 204
    assert not any(f["english_ok"] for f in state(person)["facts"])


def test_without_any_english_version_the_cv_is_as_it_was(person, ai, add):
    (job,) = add({})
    person.post("/api/guide/confirm")
    ai.answers, ai.english = [{"wrong": 1}], None
    while queue.run_next():
        pass
    found = prepare(person, job)
    assert found["english"] == "missing" and "Baş mühasib" in [f["text"] for f in found["english_lines"]]
    assert "Baş mühasib" in words_of(download(person, job).content)

    ai.answers, ai.english = [written], fakes.AZ_IN_ENGLISH  # AI is back: the lines copied from the CV follow
    person.post("/api/profile/english")
    assert queue.run_next()
    found = application(person, job)
    assert found["english"] == "ready" and "Prepare monthly VAT returns" in [
        b["text"] for b in found["draft"]["bullets"]
    ]
    confirm_all(person)
    text = words_of(download(person, job).content)
    assert "Prepare monthly VAT returns" in text and "ƏDV" not in text


def test_a_corrected_english_line_reaches_the_application(person, ai, add):
    first, second = add({}, {})
    assert queue.run_next()
    confirm_all(person)
    ai.answers = [fakes.OFF]
    prepare(person, first)
    with db.owned_session(person.id) as s:
        s.add(Application(job_id=second))  # nothing is written yet
    fact = line(person, "Hər ay ƏDV bəyannaməsini hazırlayıram")["id"]
    changed = {"text": "File monthly VAT returns"}
    assert person.put(f"/api/profile/facts/{fact}/english", json=changed).status_code == 204
    assert "File monthly VAT returns" in [b["text"] for b in application(person, first)["draft"]["bullets"]]
    assert "File monthly VAT returns" in words_of(download(person, first).content)


def test_an_english_cv_has_nothing_to_confirm(ana, ai, add):
    (job,) = add({})
    ai.answers = [fakes.OFF]
    found = prepare(ana, job)
    assert found["english"] == "ready" and found["english_lines"] == [] and download(ana, job).status_code == 200
