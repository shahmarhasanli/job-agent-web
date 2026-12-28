"""Work that isn't lost: after an outage, a restart or a crash it finishes by itself, and nobody pays twice."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core import db, queue, shahagent
from app.core.config import get_settings
from app.core.llm import LlmUsage
from app.features.applications import service
from app.features.guide import service as guide
from app.features.profile.models import ProfileFact
from tests import fakes


class Killed(BaseException):
    """The process ended in the middle, so nothing after it ran."""


@pytest.fixture
def job(add) -> int:
    return add({"company": "Acme", "description": "We need Kubernetes."})[0]


def application(client, job: int) -> dict:
    return client.get(f"/api/applications/{job}").json()


def letter(client, **changes) -> dict:
    with db.owned_session(client.id) as s:
        return fakes.tailored(service.confirmed(s), letter="I build assistants.", **changes)


def tasks() -> list[queue.Task]:
    with db.session() as s:
        return list(s.scalars(select(queue.Task).order_by(queue.Task.id)))


def killed(monkeypatch, ai, during: str) -> None:
    """The worker is stopped while it works on a task, and another one takes over later."""
    real = shahagent.run

    def run(workflow, *args, **options):
        result = real(workflow, *args, **options)
        if workflow.slug == during and len([a for a in ai.asked if a["workflow"] == during]) == killed.at:
            raise Killed
        return result

    with monkeypatch.context() as m:
        m.setattr(shahagent, "run", run)
        with pytest.raises(Killed):
            queue.run_next()
    assert not queue.run_next()  # nobody knows yet
    fakes.time_passes(minutes=3.1)


def minute_by_minute(client, minutes: int) -> int:
    """Runs what is due each minute. When nothing waits any more."""
    for minute in range(1, minutes + 1):
        fakes.time_passes(minutes=1)
        while queue.run_next():
            pass
        if not tasks():
            return minute
    return 0


# ---------- an outage ----------


def test_a_letter_is_written_by_itself_after_an_outage(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    assert queue.run_next() and not queue.run_next()
    now = application(ana, job)
    assert (now["working"], now["problem"], now["by_ai"], now["left_this_month"]) == ("", "later", False, 3)
    assert now["draft"] and ana.get(f"/api/applications/{job}/files/cv.docx").status_code == 200  # usable until then
    (item,) = ana.get("/api/applications").json()["items"]
    assert item["ready"] and not item["working"]

    assert minute_by_minute(ana, 10) == 0 and application(ana, job)["problem"] == "later"
    ai.answers = [letter(ana)]
    assert minute_by_minute(ana, 15)
    now = application(ana, job)
    assert (now["problem"], now["by_ai"], now["draft"]["letter"]) == ("", True, "I build assistants.")
    assert now["left_this_month"] == 2


def test_when_the_ai_works_again_everyones_work_is_tried_at_once(ana, job, add, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    minute_by_minute(ana, 9)
    (task,) = tasks()
    assert task.attempts == 4 and task.due_at > db.now() + timedelta(minutes=10)
    ai.answers = [fakes.VERDICT]
    ana.post("/api/matches/find")
    assert queue.run_next()
    ai.answers = [letter(ana)]
    assert queue.run_next() and application(ana, job)["by_ai"]


def test_an_uploaded_cv_is_read_after_an_outage(browser, ai):
    bob = browser("bob@example.com")
    ai.answers = [fakes.OFF]
    assert bob.post("/api/guide/cv", files={"file": ("cv.pdf", fakes.pdf())}).json() == {"kept": True}
    assert bob.get("/api/guide").json()["step"] == "reading"
    assert queue.run_next()
    now = bob.get("/api/guide").json()
    assert (now["step"], now["problem"]) == ("cv", "later")  # the short form is there meanwhile
    ai.answers = [fakes.answer()]
    assert minute_by_minute(bob, 3)
    now = bob.get("/api/guide").json()
    assert (now["step"], now["problem"]) == ("check", "")


def test_scores_come_by_themselves(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post("/api/matches/find")
    queue.run_next()
    now = ana.get("/api/matches").json()
    assert (now["working"], now["problem"], now["left_today"]) == (False, "later", 10)
    ai.answers = [fakes.VERDICT]
    assert minute_by_minute(ana, 3)
    now = ana.get("/api/matches").json()
    assert (len(now["jobs"]), now["problem"]) == (1, "")


def test_english_lines_come_by_themselves(browser, ai):
    person = browser("rashad@example.com")
    ai.answers, ai.english = [fakes.az_answer()], fakes.AZ_IN_ENGLISH
    person.post("/api/guide/text", json={"text": fakes.AZ_CV})
    ai.trouble = [401]
    queue.run_next()
    assert person.get("/api/guide").json()["english"] == "later"
    assert minute_by_minute(person, 3) and person.get("/api/guide").json()["english"] == "ready"


def test_after_a_day_it_ends(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    fakes.time_passes(hours=25)
    assert queue.run_next() and tasks() == []
    assert application(ana, job)["problem"] == "unavailable"


def test_pressing_the_button_tries_at_once(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    ana.post(f"/api/applications/{job}/prepare")
    assert application(ana, job)["working"] == "prepare" and len(tasks()) == 1
    assert queue.run_next()


def test_a_limit_is_not_tried_again(ana, job, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_person_monthly_tokens", 1000)
    ana.post(f"/api/applications/{job}/prepare")
    assert queue.run_next() and tasks() == [] and application(ana, job)["problem"] == "person_limit"


# ---------- what the person does meanwhile ----------


def test_a_late_letter_never_replaces_the_persons_own_text(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    mine = application(ana, job)["draft"] | {"letter": "My own words."}
    assert ana.put(f"/api/applications/{job}/draft", json=mine).status_code == 204
    ai.answers = [letter(ana)]
    fakes.time_passes(hours=1)
    assert tasks() == [] and not queue.run_next()
    now = application(ana, job)
    assert (now["draft"]["letter"], now["problem"]) == ("My own words.", "unavailable")


def test_not_even_when_it_is_just_being_written(ana, job, ai):
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    mine, late = application(ana, job)["draft"] | {"letter": "My own words."}, letter(ana)

    def answer(*_):
        assert ana.put(f"/api/applications/{job}/draft", json=mine).status_code == 204
        return late

    ai.answers = [answer]
    fakes.time_passes()
    assert queue.run_next() and application(ana, job)["draft"]["letter"] == "My own words."


@pytest.mark.parametrize("way", ["short", "text", "delete"])
def test_a_waiting_cv_makes_room_for_something_else(browser, ai, way):
    bob = browser("bob@example.com")
    ai.answers = [fakes.OFF]
    bob.post("/api/guide/cv", files={"file": ("cv.pdf", fakes.pdf())})
    queue.run_next()
    ai.answers = [fakes.answer()]
    fakes.time_passes()
    if way == "short":
        bob.post("/api/guide/short", json={"title": "Baker"})
    elif way == "text":
        bob.post("/api/guide/text", json={"text": fakes.CV})
    else:
        bob.delete("/api/guide/cv")
    assert guide.READ not in [t.kind for t in tasks()]
    now = bob.get("/api/guide").json()
    assert now["problem"] == "" and now["step"] == {"short": "search", "text": "check", "delete": "cv"}[way]


# ---------- a restart ----------


def test_a_letter_goes_on_after_a_restart(ana, job, ai, monkeypatch):
    ai.answers = [letter(ana)]
    ana.post(f"/api/applications/{job}/prepare")
    killed.at = 1
    killed(monkeypatch, ai, "write-application")
    assert application(ana, job)["working"] == "prepare"
    assert queue.run_next()
    now = application(ana, job)
    assert (now["by_ai"], now["left_this_month"], len(ai.asked)) == (True, 2, 1)
    with db.session() as s:
        assert [r.tokens for r in s.scalars(select(LlmUsage).where(LlmUsage.purpose == "tailor"))] == [3000]


def test_also_between_two_steps_and_with_the_last_letter_of_the_month(ana, job, ai, monkeypatch):
    with db.session() as s:
        s.add_all(LlmUsage(user_id=ana.id, purpose="tailor", tokens=1, finished=True) for _ in range(2))
    ai.answers = [letter(ana, summary="Expert in Kafka."), letter(ana)]  # the first makes a claim, so it asks again
    ana.post(f"/api/applications/{job}/prepare")
    killed.at = 2
    killed(monkeypatch, ai, "write-application")
    assert queue.run_next()
    now = application(ana, job)
    assert (now["by_ai"], now["problem"], now["left_this_month"], len(ai.asked)) == (True, "", 0, 2)


def test_scores_go_on_after_a_restart(ana, add, ai, monkeypatch):
    add(*({} for _ in range(12)))
    ana.post("/api/matches/find")
    killed.at = 10
    killed(monkeypatch, ai, "score-job")
    assert queue.run_next()
    now = ana.get("/api/matches").json()
    assert (len(now["jobs"]), now["left_today"], len(ai.asked)) == (10, 0, 10)


def test_a_cv_goes_on_after_a_restart(browser, ai, monkeypatch):
    bob = browser("bob@example.com")
    ai.answers = [fakes.answer()]
    bob.post("/api/guide/cv", files={"file": ("cv.pdf", fakes.pdf())})
    killed.at = 1
    killed(monkeypatch, ai, "read-cv")
    assert bob.get("/api/guide").json()["step"] == "reading"
    assert queue.run_next() and bob.get("/api/guide").json()["step"] == "check" and len(ai.asked) == 1


def test_writing_it_again_is_a_new_letter(ana, job, ai):
    ai.answers = [letter(ana)]
    for left in (2, 1):
        ana.post(f"/api/applications/{job}/prepare")
        queue.run_next()
        assert application(ana, job)["left_this_month"] == left
    assert len(ai.asked) == 2


def test_a_task_that_stops_its_worker_is_given_up(ana, job, monkeypatch, outbox):
    monkeypatch.setattr(get_settings(), "admin_email", "owner@example.com")
    outbox.clear()

    def stop(*_):
        raise Killed

    ana.post(f"/api/applications/{job}/prepare")
    with monkeypatch.context() as m:
        m.setattr(queue.handlers["prepare"], "run", stop)
        for _ in range(3):
            with pytest.raises(Killed):
                queue.run_next()
            fakes.time_passes(minutes=3.1)
        assert queue.run_next()
    assert tasks() == [] and application(ana, job)["problem"] == "failed"
    assert [s for _, s, _ in outbox] == ["Job agent: A prepare task was given up"]


# ---------- the queue itself ----------


def test_helpers_for_urgent_work_leave_the_rest(ana, job):
    ana.post("/api/matches/find")
    assert queue.claim(urgent=True) is None and queue.claim().kind == "score"


def test_rows_of_an_older_version_are_understood(ana, owner_engine):
    """During a release the old version still adds tasks, without the new columns."""
    with owner_engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO tasks (kind, user_id, created_at) VALUES ('score', %s, now() - interval '1 second')", (ana.id,)
        )
    assert queue.run_next() and tasks() == []


def test_the_inputs_of_a_run_are_forgotten(ana, job, ai):
    from app.features.account import retention

    ai.answers = [letter(ana)]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()

    def keys() -> list:
        with db.session() as s:
            return [r.input_key for r in s.scalars(select(LlmUsage)) if r.input_key]

    retention.tidy()
    assert keys()  # the task might still need them
    with db.session() as s:
        s.execute(update(LlmUsage).values(at=db.now() - timedelta(hours=26)))
    retention.tidy()
    assert keys() == []


def test_a_deleted_account_leaves_no_key(ana, job, ai):
    ai.answers = [letter(ana)]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    ana.delete("/api/account")
    with db.session() as s:
        assert not [r for r in s.scalars(select(LlmUsage)) if r.input_key or r.user_id]
    with db.owned_session(ana.id) as s:
        assert s.scalars(select(ProfileFact)).all() == []


def test_form_answers_that_wait_say_so(ana, job, ai):
    ai.answers = [letter(ana)]
    ana.post(f"/api/applications/{job}/prepare")
    queue.run_next()
    ana.post(f"/api/applications/{job}/questions", json={"text": "Why us?"})
    ai.answers = [fakes.OFF]
    ana.post(f"/api/applications/{job}/answers/ai")
    assert queue.run_next()
    now = application(ana, job)
    assert (now["working"], now["problem"], now["by_ai"]) == ("", "rest_later", True)
    ai.answers = [{"answers": []}]
    assert minute_by_minute(ana, 3) and application(ana, job)["problem"] == ""
