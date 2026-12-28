from datetime import timedelta
from io import BytesIO

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import select, update

from app.core import db, queue
from app.core.config import get_settings
from app.core.llm import LlmUsage
from app.features.applications import messages, questions, render, service, tailor
from app.features.applications.models import Application
from app.features.applications.verify import unsupported
from app.features.jobs.models import Feed, Job
from app.features.profile.models import FactKind
from tests import fakes

GREENHOUSE = "boards-api.greenhouse.io"
SOURCES = ["Built APIs in C# and .NET 8 for 12,000 users since 2019.", "Technologies: Redis, REST API"]
SELECT = "multi_value_single_select"


@pytest.fixture
def job(add) -> int:
    return add({"company": "Acme", "description": "We need Kubernetes."})[0]


def facts(client) -> list:
    with db.owned_session(client.id) as s:
        return service.confirmed(s)


def fact(client, text: str) -> str:
    return next(str(f.id) for f in facts(client) if f.text == text)


def get(client, job: int) -> dict:
    return client.get(f"/api/applications/{job}").json()


def prepare(client, job: int) -> dict:
    assert client.post(f"/api/applications/{job}/prepare").status_code == 202
    assert queue.run_next()
    queue.run_next()  # the form's questions, if there are any
    return get(client, job)


def change(client, job: int, **values) -> dict:
    draft = get(client, job)["draft"] | values
    assert client.put(f"/api/applications/{job}/draft", json=draft).status_code == 204
    return get(client, job)


def file(client, job: int, name: str):
    return client.get(f"/api/applications/{job}/files/{name}")


def code(response) -> str:
    return response.json()["detail"]["code"]


# ---------- the fact check ----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Built REST APIs with C#, .NET and Redis.", []),
        ("Served 12000 users since 2019.", []),
        ("Served 15,000 users.", ["15,000"]),
        ("Worked with Kafka.", ["Kafka"]),
        ("Kubernetes deployments and terraform.", ["Kubernetes", "terraform"]),
        ("Uses .NET 10.", ["10"]),
        ("Led the work.", ["Led"]),
        ("Mentored five people at Google.", ["Mentored", "five", "Google"]),
        ("Certified in GraphQL.", ["Certified", "GraphQL"]),
        ("My work at Acme helped.", []),
        ("Eight of nine services.", ["nine"]),  # the sources say 8
    ],
)
def test_check_finds_what_the_sources_do_not_say(text, expected):
    assert unsupported(text, SOURCES, ["Acme"]) == expected


def test_words_of_an_allowed_job_title_are_not_allowed_elsewhere():
    text = "I want the Kubernetes Engineer role. I know Kubernetes."
    assert unsupported(text, SOURCES, ["Kubernetes Engineer"]) == ["Kubernetes"]


@pytest.mark.parametrize(
    ("text", "source", "expected"),
    [
        ("Prepares monthly VAT returns.", "Hər ay ƏDV bəyannaməsini hazırlayır", []),
        ("Prepares monthly VAT returns.", "KDV beyannamesi hazırlar", []),
        ("I live in Baku and speak English.", "BAKI, İNGİLİS DİLİ", []),
        ("I live in Baku and speak Russian.", "Баку, русский язык", []),
        ("Holds a Master of Economics.", "İqtisadiyyat, magistr", []),
        ("Holds a Master of Economics.", "İqtisadiyyat, bakalavr", ["Master"]),
        ("I speak English and German.", "ingilis dili", ["German"]),
        ("I speak Russian.", "Built Rust services", ["Russian"]),
        ("I live in Baku.", "Baking bread", ["Baku"]),
        ("Trained 5 people in 6 weeks.", "Trained five people", ["6"]),
        ("Worked at Google with SAP for 9 years.", "Mühasib, 3 il", ["Google", "SAP", "9"]),
    ],
)
def test_right_translations_are_not_taken_for_claims(text, source, expected):
    assert unsupported(text, [source]) == expected


# ---------- preparing ----------


def test_ai_writes_an_application(ana, job, ai):
    ai.answers = [fakes.tailored(facts(ana))]
    ana.post(f"/api/applications/{job}/prepare")
    ana.post(f"/api/applications/{job}/prepare")  # pressing twice changes nothing
    waiting = get(ana, job)
    assert (waiting["working"], waiting["draft"]) == ("prepare", None)
    assert code(ana.put(f"/api/applications/{job}/draft", json=tailor.original(facts(ana)).model_dump())) == "working"
    assert queue.run_next() and not queue.run_next()
    now = get(ana, job)
    assert (now["working"], now["problem"], now["by_ai"], now["left_this_month"]) == ("", "", True, 2)
    assert [b["text"] for b in now["draft"]["bullets"]] == ["Cut answer time to 2 seconds", "Wrote 12 import jobs"]
    assert now["unsupported"] == {} and now["letter_to_copy"].endswith("Kind regards,\nLina Berg")
    sent = str(ai.asked)
    assert len(ai.asked) == 1 and "Nordlys AS" in sent and "We need Kubernetes." in sent
    assert "Lina" not in sent and "lina.berg@example.com" not in sent


def test_invented_claims_are_sent_back_once_then_replaced(ana, job, ai):
    cut = fact(ana, "Cut answer time from 9 to 2 seconds")
    number = [str(f.id) for f in facts(ana)].index(cut) + 1
    ai.answers = [
        fakes.tailored(
            facts(ana),
            summary="Expert in Kafka.",
            bullets=[{"fact_id": number, "text": "Cut costs by 45%"}],
            letter="I know Kubernetes well.",
        )
    ]
    now = prepare(ana, job)
    assert len(ai.asked) == 2
    again = ai.asked[1]
    assert "Kafka" in again["previous_answer"] and f'"bullet {number}": ["45"]' in again["unsupported"]
    assert cut not in str(again) and "previous_answer" not in ai.asked[0]
    assert now["draft"]["summary"] == now["summary"]
    texts = {b["text"] for b in now["draft"]["bullets"]}
    assert texts == {"Cut answer time from 9 to 2 seconds", "Wrote import jobs for 12 sources"}  # no job left empty
    assert now["unsupported"] == {"letter": ["Kubernetes"]}  # a letter has no original to fall back to
    assert now["left_this_month"] == 2  # the second try is not another application


def test_a_skill_from_another_job_is_not_moved(ana, job):
    prepare(ana, job)
    other = fact(ana, "Wrote import jobs for 12 sources")
    now = change(ana, job, bullets=[{"fact_id": other, "text": "Wrote jobs with FastAPI"}])
    assert now["unsupported"] == {f"bullet_{other}": ["FastAPI"]}


def test_ids_that_do_not_exist_are_dropped(ana, job, ai):
    ai.answers = [
        fakes.tailored(facts(ana), headline_id=999, skill_ids=[999], bullets=[{"fact_id": 999, "text": "Ran Acme."}])
    ]
    draft = prepare(ana, job)["draft"]
    assert len(draft["bullets"]) == 3 and "Ran Acme." not in str(draft)
    assert draft["skill_ids"] == [fact(ana, "Python, C#")] and draft["headline_id"]


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (fakes.OFF, "later"),
        (fakes.NEVER, "later"),
        ({"wrong": 1}, "failed"),
    ],
    ids=["off", "slow", "wrong"],
)
def test_without_ai_the_cv_is_used_as_it_is(ana, job, ai, error, problem):
    ai.answers = [error]
    now = prepare(ana, job)
    assert (now["problem"], now["by_ai"], now["draft"]["letter"], now["unsupported"]) == (problem, False, "", {})
    assert file(ana, job, "cv.docx").status_code == 200
    assert code(file(ana, job, "letter.docx")) == "not_ready"


def test_three_a_month_then_the_plain_cv(ana, add, ai):
    jobs = add(*({"company": f"Acme {n}"} for n in "abcd"))
    ai.answers = [fakes.tailored(facts(ana), letter="I build assistants.")]
    left = [prepare(ana, j)["left_this_month"] for j in jobs[:3]]
    assert left == [2, 1, 0]
    now = prepare(ana, jobs[3])
    assert (now["problem"], now["by_ai"], len(ai.asked)) == ("month_limit", False, 3)
    assert prepare(ana, jobs[0])["by_ai"]  # trying again never replaces a good text with the plain CV
    with db.session() as s:
        s.execute(update(LlmUsage).values(at=db.now() - timedelta(days=32)))
    assert get(ana, jobs[0])["left_this_month"] == 3


def test_the_money_limit_also_gives_the_plain_cv(ana, job, ai, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_person_monthly_tokens", 10_000)
    assert prepare(ana, job)["problem"] == "person_limit" and ai.asked == []


def test_what_can_not_be_prepared(ana, job, browser):
    assert ana.get(f"/api/applications/{job}").status_code == 404
    assert ana.post("/api/applications/999999/prepare").status_code == 404
    assert code(browser("bob@example.com").post(f"/api/applications/{job}/prepare")) == "no_profile"
    with db.session() as s:
        s.execute(update(Job).values(closed_at=db.now()))
    assert code(ana.post(f"/api/applications/{job}/prepare")) == "job_closed"


def test_someone_without_a_job_yet_gets_a_cv(browser, job, ai):
    ai.answers = [fakes.answer(roles=[], headline="", summary="")]
    bob = browser("bob@example.com")
    bob.post("/api/guide/text", json={"text": fakes.CV})
    assert queue.run_next()  # looks for lines that aren't in English
    bob.post("/api/guide/confirm")
    ai.answers = [fakes.OFF]
    now = prepare(bob, job)
    assert now["draft"]["headline_id"] == "" and not now["outdated"]
    assert file(bob, job, "cv.docx").status_code == 200


def test_a_new_cv_makes_the_texts_outdated(ana, job, ai):
    ai.answers = [{"wrong": 1}]
    prepare(ana, job)
    ai.answers = [fakes.answer()]
    ana.post("/api/guide/text", json={"text": fakes.CV})
    assert queue.run_next()  # looks for lines that aren't in English
    ana.post("/api/guide/confirm")
    assert get(ana, job)["outdated"] and code(file(ana, job, "cv.docx")) == "not_ready"
    ai.answers = [fakes.OFF]
    assert not prepare(ana, job)["outdated"]


def test_deleting_while_it_is_written(ana, job, ai):
    ana.post(f"/api/applications/{job}/prepare")
    ana.delete(f"/api/applications/{job}")
    assert queue.run_next() and ana.get(f"/api/applications/{job}").status_code == 404


def test_scoring_does_not_hold_up_an_application(ana, job):
    ana.post("/api/matches/find")
    ana.post(f"/api/applications/{job}/prepare")
    assert [queue.claim().kind, queue.claim().kind] == ["prepare", "score"]  # someone waits for it


# ---------- editing and files ----------


def test_a_claim_of_their_own_must_be_confirmed(ana, job, ai):
    ai.answers = [fakes.tailored(facts(ana))]
    prepare(ana, job)
    assert change(ana, job, letter="I use Kafka.")["unsupported"] == {"letter": ["Kafka"]}
    assert code(file(ana, job, "letter.docx")) == "unsupported"
    assert file(ana, job, "cv.docx").status_code == 200  # the CV is fine
    ana.post(f"/api/applications/{job}/approve", json={"words": ["Kafka"]})
    assert get(ana, job)["unsupported"] == {} and file(ana, job, "letter.docx").status_code == 200


def test_lines_can_be_left_out_and_foreign_ids_are_ignored(ana, job, browser):
    prepare(ana, job)
    keep = {"fact_id": fact(ana, "Wrote import jobs for 12 sources"), "text": "Wrote import jobs"}
    foreign = {"fact_id": "0" * 36, "text": "Ran Acme."}
    name = {"fact_id": fact(ana, "Lina Berg"), "text": "x"}
    now = change(ana, job, bullets=[keep, foreign, name], skill_ids=[], headline_id="x")
    assert now["draft"]["bullets"] == [keep] and now["draft"]["skill_ids"] == []
    text = "\n".join(p.text for p in Document(BytesIO(file(ana, job, "cv.docx").content)).paragraphs)
    assert "Wrote import jobs" in text and "Ran Acme" not in text and "SKILLS" not in text
    assert "AI Engineer\tMar 2021 – Present" in text and "Nordlys AS" in text


def test_letter_file(ana, job, ai):
    ai.answers = [fakes.tailored(facts(ana))]
    prepare(ana, job)
    change(ana, job, letter="One\x0b <b>\n \nHello")
    response = file(ana, job, "letter.docx")
    assert response.headers["content-disposition"].endswith("Lina-Berg-Cover-Letter-Acme.docx")
    text = [p.text for p in Document(BytesIO(response.content)).paragraphs]
    assert text[-5:] == ["Dear Hiring Team,", "One <b>", "Hello", "Kind regards,", "Lina Berg"]
    assert "Dear Hiring Team, One <b> Hello Kind regards, Lina Berg" in pdf_text(file(ana, job, "letter.pdf").content)


def pdf_text(data: bytes) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages).split())


def test_pdf_text_keeps_dates_next_to_their_job(ana):
    """Applicant systems read the PDF's text in the order it is stored."""
    mine = facts(ana)
    text = pdf_text(render.cv_pdf(tailor.build_cv(mine, tailor.original(mine))))
    places = [text.index(x) for x in ("Lina Berg", "Mar 2021 – Present", "Built a support", "2017 – 2021", "SKILLS")]
    assert places == sorted(places)


def test_a_pdf_never_loses_letters(ana, job):
    names = "Əliyev İşığı Чехов Παπάς Nguyễn Łódź"
    data = render.letter_pdf(tailor.Cv(name=names), f"{names} \u2705 kept 95 ≥ 90 → so")
    assert f"{names} kept 95 >= 90 -> so" in pdf_text(data)
    for lacking in ("مرحبا", "你好", "👩 ∑"):
        with pytest.raises(render.PdfFailed):
            render.letter_pdf(tailor.Cv(name="A"), lacking)
    prepare(ana, job)
    change(ana, job, letter="你好")
    assert code(file(ana, job, "letter.pdf")) == "pdf_failed" and file(ana, job, "letter.docx").status_code == 200


def test_long_cvs_fit_on_pages_and_headings_stay_with_their_text():
    long = "word " * 400
    entry = tailor.Entry("Title " * 60, "Employer", "Mar 2021 – Present", ["Bullet"] * 9, ["Python"])
    cv = tailor.Cv(name="N" * 300, links=["x" * 900], summary=[long], experience=[entry] * 12)
    cv.projects = [tailor.Entry(long, long, "2020 " * 60, [long])]
    pages = [p.extract_text().strip() for p in PdfReader(BytesIO(render.cv_pdf(cv))).pages]
    assert len(pages) > 3 and not any(p.endswith(("Employer", "EXPERIENCE", "Present")) for p in pages)
    assert "".join(pages).count("Bullet") == 12 * 9


def test_every_kind_of_fact_is_placed_in_the_cv():
    """A new kind must not vanish from the CV silently."""
    import uuid

    from app.features.profile.models import ProfileFact

    parent = uuid.uuid4()
    under = (FactKind.BULLET, FactKind.TECHNOLOGIES)
    all_kinds = [
        ProfileFact(
            id=parent if kind == FactKind.ROLE else uuid.uuid4(),
            parent_id=parent if kind in under else None,
            kind=kind,
            label="",
            text=f"Text of {kind}",
            organization="",
            start="",
            end="",
        )
        for kind in FactKind
    ]
    text = repr(tailor.build_cv(all_kinds, tailor.original(all_kinds)))
    assert all(f.text in text for f in all_kinds)


# ---------- form questions ----------


def form(*items: tuple) -> dict:
    """(label, type, options)"""
    own = [("Email", "input_text", []), ("Your portfolio file", "input_file", []), *items]
    names = ["email", "file", *(f"q{n}" for n in range(1, 20))]
    return {
        "questions": [
            {
                "label": label,
                "required": True,
                "fields": [{"name": name, "type": kind, "values": [{"label": o, "value": 1} for o in options]}],
            }
            for name, (label, kind, options) in zip(names, own, strict=False)
        ]
    }


def reply(number, *values, sources=()):
    return {"number": number, "values": list(values), "sources": list(sources)}


@pytest.fixture
def ask(ana, job, boards, ai):
    """Prepare for a Greenhouse form with these questions and return {label: (values, status)}."""
    with db.session() as s:
        s.execute(update(Feed).values(source="greenhouse"))

    def run(items: list[tuple], replies: list[dict]) -> dict:
        boards.answers[GREENHOUSE] = form(*items)
        ai.answers = [fakes.tailored(facts(ana)), {"answers": replies}]
        return {q["label"]: (q["values"], q["status"]) for q in prepare(ana, job)["questions"]}

    return run


def number(client, text: str) -> str:
    return str([f.text for f in facts(client)].index(text) + 1)


def test_answers_need_a_source_and_an_offered_option(ask, ana):
    skills = number(ana, "Python, C#")
    result = ask(
        [
            ("Do you know C#?", SELECT, ["Yes", "No"]),
            ("Have you worked here?", SELECT, ["Yes", "No"]),
            ("Which office?", SELECT, ["Berlin"]),
        ],
        [reply(1, "Yes", sources=[skills]), reply(2, "No"), reply(3, "Paris", sources=[skills])],
    )
    assert result.keys() == {"Do you know C#?", "Have you worked here?", "Which office?"}
    assert list(result.values()) == [(["Yes"], "ready"), ([], "missing"), ([], "missing")]


def test_visa_and_salary_need_a_saved_answer(ask, ana):
    ana.put("/api/guide/answers", json={"answers": {"salary": "60000 EUR"}})
    result = ask(
        [("Do you need visa sponsorship?", SELECT, ["Yes", "No"]), ("Expected salary?", "input_text", [])],
        [reply(1, "No", sources=[number(ana, "Python, C#")]), reply(2, "60000 EUR", sources=["salary"])],
    )
    assert list(result.values()) == [([], "missing"), (["60000 EUR"], "ready")]


def test_personal_and_legal_questions_never_reach_the_ai(ask, ana, job, ai):
    items = [
        ("What is your gender?", SELECT, ["Male", "Female"]),
        ("Do you agree to our privacy policy?", SELECT, ["Yes"]),
        ("Why us?", "textarea", []),
    ]
    ask(items, [reply(1, "I build assistants.", sources=[number(ana, "Python, C#")])])
    sent = str(ai.asked)
    assert "Why us?" in sent and "gender" not in sent and "privacy policy" not in sent
    found = get(ana, job)["questions"]
    assert [q["personal"] for q in found] == [True, True, False]
    ana.put(f"/api/applications/{job}/answers", json={"values": {found[0]["key"]: ["Male"]}})
    assert get(ana, job)["questions"][0]["values"] == []  # not even kept


def test_an_answer_with_an_unsupported_claim_must_be_checked(ask, ana):
    skills = number(ana, "Python, C#")
    result = ask([("Why us?", "textarea", [])], [reply(1, "I ran Kafka.", sources=[skills])])
    assert result == {"Why us?": (["I ran Kafka."], "check")}


def test_a_form_that_can_not_be_read_stops_nothing(ana, job, boards, ai):
    with db.session() as s:
        s.execute(update(Feed).values(source="greenhouse"))
    boards.answers[GREENHOUSE] = 500
    ai.answers = [fakes.tailored(facts(ana))]
    now = prepare(ana, job)
    assert (now["by_ai"], now["problem"], now["questions"]) == (True, "", [])


def test_pasted_questions_and_remembered_answers(ana, add, ai):
    first, second = add({}, {})
    ai.answers = [{"wrong": 1}]  # their CV as it is
    prepare(ana, first)
    ana.post(f"/api/applications/{first}/questions", json={"text": "Favourite editor?\n\nFavourite editor?\nWhy us?"})
    editor, why = get(ana, first)["questions"]
    values = {editor["key"]: ["Rider"], "unknown": ["x"]}
    ana.put(f"/api/applications/{first}/answers", json={"values": values, "remember": [editor["key"], why["key"]]})
    prepare(ana, second)
    ana.post(f"/api/applications/{second}/questions", json={"text": "favourite editor? *"})
    assert get(ana, second)["questions"][0]["values"] == ["Rider"]
    assert ana.get("/api/guide").json()["answers"] == {}  # our own two questions are still open

    ai.answers = [{"answers": [reply(1, "I like it.", sources=[number(ana, "Python, C#")])]}]
    assert ana.post(f"/api/applications/{first}/answers/ai").status_code == 202
    assert get(ana, first)["working"] == "answers"
    queue.run_next()
    assert [q["values"] for q in get(ana, first)["questions"]] == [["Rider"], ["I like it."]]
    asked = ai.asked[-1]
    assert "Rider" in asked["saved_answers"] and "Favourite editor" not in asked["questions"]


def test_questions_have_limits(ana, job, ai):
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    ana.post(f"/api/applications/{job}/questions", json={"text": "\n".join(f"Question {n}?" for n in range(100))})
    assert len(get(ana, job)["questions"]) == questions.MAX_QUESTIONS
    with db.session() as s:
        s.add_all(LlmUsage(user_id=ana.id, purpose="answers", tokens=100) for _ in range(10))
    assert code(ana.post(f"/api/applications/{job}/answers/ai")) == "answers_limit"


# ---------- afterwards ----------


def overview(client) -> tuple[list, int]:
    found = client.get("/api/applications").json()
    return [(i["job"]["id"], i["stage"], i["remind"]) for i in found["items"]], found["ready"]


def past(**columns):
    with db.owned_session(columns.pop("user")) as s:
        s.execute(update(Application).values({k: db.now() - timedelta(minutes=1) for k in columns}))


def test_from_the_employers_page_to_an_offer(ana, job, ai):
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    assert overview(ana) == ([(job, "", "")], 1)
    act = lambda action: ana.post(f"/api/applications/{job}/reminder", json={"action": action})  # noqa: E731
    act("opened")
    assert overview(ana)[0] == [(job, "", "applied")]
    act("not_yet")
    assert overview(ana)[0] == [(job, "", "")]
    act("opened")
    stage = lambda value: ana.put(f"/api/applications/{job}/stage", json={"stage": value})  # noqa: E731
    stage("applied")
    assert overview(ana) == ([(job, "applied", "")], 0)
    past(user=ana.id, remind_at=1)
    assert overview(ana)[0] == [(job, "applied", "follow_up")]
    assert "AI Engineer role at Acme" in get(ana, job)["follow_up"]
    act("followed_up")
    assert overview(ana)[0] == [(job, "applied", "")]
    stage("offer")
    act("followed_up")
    assert get(ana, job)["remind_at"] is None and get(ana, job)["applied_at"]
    stage("")
    assert get(ana, job)["applied_at"] is None
    assert ana.put(f"/api/applications/{job}/stage", json={"stage": "x"}).status_code == 422


def test_matches_know_about_applications(ana, job, ai):
    ana.post("/api/matches/find")
    queue.run_next()
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    assert ana.get("/api/matches").json()["jobs"][0]["application"] == "prepared"
    ana.put(f"/api/applications/{job}/stage", json={"stage": "applied"})
    assert ana.get("/api/matches").json()["jobs"] == []


def test_a_prepared_job_is_not_offered_again(ana, job, ai):
    assert ana.get("/api/matches/more").json()["total"] == 1
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    assert ana.get("/api/matches/more").json()["total"] == 0


def test_asking_about_a_visa(ana, job):
    prepare(ana, job)
    act = lambda action: ana.post(f"/api/applications/{job}/visa", json={"action": action})  # noqa: E731
    assert "based in Oslo" in get(ana, job)["visa"]["message"]
    act("asked")
    asked = get(ana, job)["visa"]
    assert asked["asked_at"] and asked["remind_at"] > asked["asked_at"]
    past(user=ana.id, visa_remind_at=1)
    assert overview(ana)[0] == [(job, "", "visa")]
    act("help")
    assert overview(ana)[0] == [(job, "", "")] and get(ana, job)["visa"]["answer"] == "help"
    act("forget")
    assert get(ana, job)["visa"]["asked_at"] is None


def test_working_days_skip_the_weekend():
    from datetime import UTC, datetime

    friday = datetime(2026, 12, 25, tzinfo=UTC)
    assert service.after_working_days(friday).day == 30


def test_messages_leave_out_what_is_not_known():
    remote = Job(title="Dev", company="Acme", location="Berlin", workplace="remote")
    assert messages.visa_question(remote, []).startswith("Hi, I'm interested in the Dev role at Acme. Can this role")


def test_applications_belong_to_one_person(ana, job, browser, ai):
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    bob = browser("bob@example.com")
    assert overview(bob) == ([], 0)
    draft = {"headline_id": "", "summary": "", "skill_ids": [], "bullets": [], "letter": ""}
    for method, path, body in (
        ("GET", "", None),
        ("PUT", "/draft", draft),
        ("POST", "/approve", {"words": ["x"]}),
        ("POST", "/questions", {"text": "x"}),
        ("PUT", "/answers", {"values": {}}),
        ("POST", "/answers/ai", None),
        ("PUT", "/stage", {"stage": "applied"}),
        ("POST", "/reminder", {"action": "opened"}),
        ("POST", "/visa", {"action": "asked"}),
        ("GET", "/files/cv.docx", None),
    ):
        assert bob.request(method, f"/api/applications/{job}{path}", json=body).status_code == 404, path
    bob.delete(f"/api/applications/{job}")
    assert get(ana, job)["draft"]


def test_everything_is_deleted_with_the_account(ana, job, ai, owner_engine):
    ai.answers = [fakes.OFF]
    prepare(ana, job)
    assert fakes.my_data(ana)["applications"][0]["draft"]["summary"]
    ana.delete("/api/account")
    with owner_engine.connect() as c:
        assert c.execute(select(Application.id)).all() == []
