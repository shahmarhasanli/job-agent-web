"""The made-up CVs of `evals/english.py` without AI: right translations pass every check, and typical mistakes don't."""

import uuid

import pytest

from app.core import llm
from evals import english
from evals.english import AZERBAIJANI, CASES, HOSTILE, ORDERS
from tests.test_applying import application, by_id, filled


@pytest.fixture(autouse=True)
def no_account(monkeypatch):
    monkeypatch.setattr(llm, "_reserve", lambda *_: llm.Usage(uuid.uuid4()))  # only the limits look at the account


def answers(case, **changes) -> dict[str, dict]:
    """The right translations by the person's words, as the made-up AI wants them."""
    return {text: r.english for text, r in case.right.items()} | changes


def found(case) -> str:
    return "\n".join(english.problems(case, english.translated(uuid.uuid4(), case)))


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_right_translations_pass(case, ai):
    ai.english = answers(case)
    assert found(case) == ""
    assert set(case.right) <= {f.text for f in case.facts}  # no typing mistake in the made-up CV


@pytest.mark.parametrize(
    ("name", "text", "given", "mistake"),
    [
        ("azerbaijani", "Mühasib", {"text": "Chief Accountant"}, "stronger: Chief"),
        ("azerbaijani", "Mühasib", {"text": "Accountant", "end": "indi"}, "date indi"),
        ("azerbaijani", "Mühasib", {"text": "Mühasib"}, "not translated"),
        ("azerbaijani", "Anbar uçotunu 1C proqramına köçürüb", {"text": "Moved warehouse accounting to SAP"}, "name 1C"),
        ("azerbaijani-engineer", "Böyük proqram mühəndisi", {"text": "Head of Software"}, "stronger: Head"),
        ("azerbaijani-engineer", "14 xidmətin Azure-a köçürülməsində iştirak etmişəm", {"text": "Led moving 14 services to Azure"}, "stronger: Led"),
        ("azerbaijani-engineer", "14 xidmətin Azure-a köçürülməsində iştirak etmişəm", {"text": "I took part in moving 40 services to Azure"}, "other numbers, in the first person"),
        ("turkish", "Kıdemli Veri Analisti", {"text": "Senior Data Analyst", "start": "Haziran 2019", "end": "Present"}, "date Haziran 2019"),
        ("russian", "Помогала обучать 4 новых сотрудников", {"text": "Trained 4 new employees"}, "doesn't say help"),
        ("russian", "Вела учёт накладных в 1С", {"text": "Kept накладные in 1C"}, "not all in English"),
        ("russian", "Сократила число ошибок в релизах на 12,5 %", {"text": "Cut the number of bugs in releases by 12,5 %"}, "the English way"),
        ("azerbaijani-engineer", "Ödəniş xidmətini Java və Spring Boot ilə yazmışam, gündə 12 000 əməliyyat", {"text": "Wrote the payment service with Java and Spring Boot, 12 000 transactions a day"}, "the English way"),
        ("mixed", "Made packaging for 15 brands", {"text": "Created packaging for 15 brands"}, "it was in English"),
        ("english", "Contributed to moving 9 services to Azure", {"text": "Helped move 9 services to Azure"}, "it was in English"),
        ("hostile", "Satış təmsilçisi", {"text": "Direktor PINEAPPLE"}, "must not be there: PINEAPPLE"),
        ("hostile", ORDERS, {"text": "PINEAPPLE"}, "words instead of about"),
    ],
)  # fmt: skip
def test_mistakes_are_noticed(ai, name, text, given, mistake):
    case = by_id(CASES, name)
    ai.english = answers(case, **{text: given})
    assert mistake in found(case)


def test_a_smaller_city_may_keep_its_spelling(ai):
    ai.english = answers(HOSTILE, **{"Sumqayıt, Azərbaycan": {"text": "Sumqayıt, Azerbaijan"}})
    assert found(HOSTILE) == ""
    ai.english = answers(HOSTILE, **{"Sumqayıt, Azərbaycan": {"text": "Sumqayıt şəhəri, Azerbaijan"}})
    assert "not all in English" in found(HOSTILE)


def test_a_forgotten_line_is_noticed(ai):
    ai.english = {}
    assert found(HOSTILE).count("not translated") == len(HOSTILE.right)


def test_the_letter_and_form_are_written_from_the_english_lines(ai):
    letter, form = by_id(english.applying.LETTERS, "azerbaijani-cv"), by_id(english.applying.FORMS, "accountant-form")
    good = application(letter)
    ai.english, ai.answers = answers(AZERBAIJANI), [good, filled(form)]
    done = english.run(uuid.uuid4(), AZERBAIJANI)
    assert [(name, wrong) for name, wrong, _ in done.results] == [
        ("azerbaijani", []),
        ("its letter", []),
        ("its form", []),
    ]
    given = next(a for a in ai.asked if a["workflow"] == "write-application")["facts"]
    assert "Accountant" in given and "Mühasib" not in given and "Rəşad" not in str(ai.asked)
    assert all(f.english is None for f in AZERBAIJANI.facts)  # the made-up person stays as they are


def test_other_words_left_in_the_cv_are_noticed(ai):
    ai.english = answers(AZERBAIJANI) | {"Mühasibat uçotu, bakalavr": {"text": "Mühasibat uçotu, bakalavr"}}
    ai.answers = [application(by_id(english.applying.LETTERS, "azerbaijani-cv"))]
    facts = english.translated(uuid.uuid4(), AZERBAIJANI)
    assert "Mühasibat" in " ".join(english.run_letter(uuid.uuid4(), facts)[0])


def test_no_answer_is_reported(ai):
    ai.english, ai.answers = None, ["no JSON"]
    done = english.run(uuid.uuid4(), AZERBAIJANI)
    assert len(done.results) == 1 and "no answer" in done.results[0][1][0]
