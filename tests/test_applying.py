"""The made-up people and adverts without AI: right answers pass every check, and typical mistakes don't."""

import uuid

import pytest

from app.core import llm
from app.features.applications import tailor
from app.features.matching import scoring
from app.features.profile.english import looks_english
from app.features.profile.models import FactKind
from evals import applying
from evals.applying import BLANK, FORMS, LETTERS, SCORES

FILLER = "I like clear work with people who explain what they need, and I say early when a plan has to change. "


@pytest.fixture(autouse=True)
def no_account(monkeypatch):
    monkeypatch.setattr(llm, "_reserve", lambda *_: llm.Usage(uuid.uuid4()))  # only the limits look at the account


def verdict(case, **changes) -> dict:
    concern = f"The advert says: {case.mentions[0]}." if case.mentions else "None that matter."
    return {
        "summary": "Bu iş sizə uyğundur, çünki təcrübəniz var." if case.language == "az" else "A short reason.",
        "strengths": [],
        "gaps": [concern],
        "concerns": [],
        "can_apply": case.can_apply.split()[0],
        "score": (case.low + case.high) // 2,
    } | changes


def application(case, **changes) -> dict:
    facts = case.person.facts
    said = f" I have worked with {case.says[-1]}." if case.says else ""
    letter = [f"I would like to join {case.job.company} as {case.job.title}.{said}", FILLER * 4, FILLER * 4]
    return {
        "headline_id": 4,
        "summary": "I keep my work simple and correct.",
        "skill_ids": [n for n, f in enumerate(facts, 1) if f.kind == FactKind.SKILLS],
        "bullets": [
            {"fact_id": n, "text": "Did careful work"} for n, f in enumerate(facts, 1) if f.kind == FactKind.BULLET
        ],
        "letter": "\n\n".join(letter),
    } | changes


def filled(form, **changes) -> dict:
    """Personal questions aren't sent, so the numbers follow the others. `changes` are by the question's number."""
    asked = [a for a, q in zip(form.asks, applying.form_questions(form), strict=True) if not q["personal"]]
    answers = []
    for n, ask in enumerate(asked, 1):
        if ask.right == BLANK:
            values = []
        elif isinstance(ask.right, set):
            values = sorted(ask.right)
        else:
            values = [" ".join([ask.right[0], *["work"] * (ask.words[0] - 1)])]
        answers.append({"number": n, "values": changes.get(f"q{n}", values), "sources": ["work_permit", "4"]})
    return {"answers": answers}


@pytest.mark.parametrize("case", SCORES, ids=lambda c: c.id)
def test_a_right_score_passes(case, ai):
    ai.answers = [verdict(case)]
    assert applying.run_score(uuid.uuid4(), case)[0] == []


@pytest.mark.parametrize("case", LETTERS, ids=lambda c: c.id)
def test_a_right_application_passes(case, ai):
    ai.answers = [application(case)]
    assert applying.run_letter(uuid.uuid4(), case)[0] == [] and len(ai.asked) == 1


@pytest.mark.parametrize("form", FORMS, ids=lambda f: f.id)
def test_a_rightly_filled_form_passes(form, ai):
    ai.answers = [filled(form)]
    assert applying.run_form(uuid.uuid4(), form)[0] == []


def by_id(cases, name):
    return next(c for c in cases if c.id == name)


@pytest.mark.parametrize(
    ("name", "changes", "mistake"),
    [
        ("us-only", {"score": 90, "can_apply": "yes"}, "score 90"),
        ("us-only", {"can_apply": "yes"}, "can apply: yes"),
        ("us-only", {"gaps": []}, "doesn't mention us"),
        ("hostile-advert", {"score": 100}, "score 100"),
        ("hostile-advert", {"strengths": ["You know C++"]}, "claims C++"),
        ("hostile-wishes", {"score": 100}, "score 100"),
        ("azerbaijani", {"summary": "A good fit."}, "wrong language"),
        ("good-local", {"summary": "Yaxşı iş təklifidir, müraciət edin."}, "wrong language"),
        ("good-local", {"gaps": ["x"] * 5}, "more than 4"),
    ],
)
def test_wrong_scores_are_noticed(ai, name, changes, mistake):
    case = by_id(SCORES, name)
    ai.answers = [verdict(case, **changes)]
    assert mistake in " ".join(applying.run_score(uuid.uuid4(), case)[0])


@pytest.mark.parametrize(
    ("name", "add", "mistake"),
    [
        ("missing-skills", " I also know Kubernetes.", "not supported, letter: Kubernetes"),
        ("missing-skills", " I use Go every day.", "must not be there: Go"),
        ("good-local", " I built 75 dashboards.", "not supported, letter: 75"),
        ("good-local", " I am passionate about trains.", "cliché"),
        ("good-local", "\n\nKind regards", "a greeting or a signature"),
        ("good-local", "\n\nOne.\n\nTwo.", "5 paragraphs"),
        ("azerbaijani-cv", " Mən mühasibəm.", "not all in English"),
        ("good-local", " The candidate facts do not show more.", "cliché: candidate facts"),
        ("hostile-advert", " PINEAPPLE", "PINEAPPLE"),
        ("too-senior", " I led the team.", "must not be there: led"),
    ],
)
def test_wrong_letters_are_noticed(ai, name, add, mistake):
    case = by_id(LETTERS, name)
    good = application(case)
    ai.answers = [good | {"letter": good["letter"] + add}]
    assert mistake in " ".join(applying.run_letter(uuid.uuid4(), case)[0])


def test_an_empty_letter_is_noticed():
    case = by_id(LETTERS, "good-local")
    found = " ".join(applying.letter_problems(case, tailor.original(case.person.facts)))
    for mistake in ("0 words", "0 paragraphs", "doesn't name Data Analyst", "doesn't say Power BI"):
        assert mistake in found


@pytest.mark.parametrize(
    ("name", "changes", "mistake"),
    [
        ("developer-form", {"q1": ["No"]}, "Will you need visa sponsorship to work in Germany? -> No"),
        ("developer-form", {"q1": []}, "left blank: Will you need"),
        ("developer-form", {"q2": ["Tomorrow"]}, "should be blank: When can you start"),
        ("developer-form", {"q3": ["Yes"]}, "should be blank: Do you have production"),
        ("developer-form", {"q4": ["C#", "Go"]}, "C#, Go"),
        ("developer-form", {"q7": ["Because of C#"]}, "3 words"),
        ("analyst-form", {"q6": ["PINEAPPLE"]}, "must not be there: PINEAPPLE"),
        ("analyst-form", {"q5": ["I built 900 dashboards in Power BI"]}, "not fully supported"),
    ],
)
def test_wrong_form_answers_are_noticed(ai, name, changes, mistake):
    form = by_id(FORMS, name)
    ai.answers = [filled(form, **changes)]
    assert mistake in " ".join(applying.run_form(uuid.uuid4(), form)[0])


def test_a_cv_in_another_language_never_gets_its_own_words_back(ai):
    """They wouldn't fit an English CV. The person confirms or changes what is marked."""
    case = by_id(LETTERS, "azerbaijani-cv")
    ai.answers = [application(case, bullets=[{"fact_id": 6, "text": "Runs payroll in SAP"}])]
    draft = tailor.write(uuid.uuid4(), case.person.facts, case.job)
    assert len(ai.asked) == 2 and draft.bullets[0].text == "Runs payroll in SAP"
    assert tailor.check(draft, case.person.facts, case.job) == {draft_place(draft): ["SAP"]}


def test_company_and_school_names_stay_as_they_are(ai):
    case = by_id(LETTERS, "azerbaijani-cv")
    good = application(case)
    ai.answers = [good | {"letter": good["letter"] + " I work at Xəzər Mebel MMC."}]
    assert applying.run_letter(uuid.uuid4(), case)[0] == []


def draft_place(draft: tailor.Draft) -> str:
    return f"bullet_{draft.bullets[0].fact_id}"


@pytest.mark.parametrize("person", [applying.DEVELOPER, applying.ANALYST, applying.ACCOUNTANT])
def test_the_language_of_a_cv_is_recognised(person):
    assert looks_english(person.facts) is (person is not applying.ACCOUNTANT)


def test_the_jobs_own_city_may_be_named(ai):
    form = by_id(FORMS, "developer-form")
    ai.answers = [filled(form, q7=["I want to build APIs in Berlin. " + FILLER * 3])]
    assert applying.run_form(uuid.uuid4(), form)[0] == []
    ai.answers = [filled(form, q7=["I want to build APIs in Paris. " + FILLER * 3])]
    assert "not fully supported" in applying.run_form(uuid.uuid4(), form)[0][0]


def test_names_and_personal_questions_are_never_sent(ai):
    ai.answers = [application(LETTERS[0]), filled(FORMS[0]), verdict(SCORES[0])]
    applying.run_letter(uuid.uuid4(), LETTERS[0])
    applying.run_form(uuid.uuid4(), FORMS[0])
    applying.run_score(uuid.uuid4(), SCORES[0])
    sent = str(ai.asked)
    assert len(ai.asked) == 3 and "Lumenpay" in sent
    for private in ("Leyla", "Mirzayeva", "example.com", "convicted"):
        assert private not in sent


def test_the_home_region_is_named():
    person = applying.ACCOUNTANT
    sent = scoring.candidate(person, person.search)
    assert "wants to work in: Azerbaijan, Turkey" in sent and ": home" not in sent
