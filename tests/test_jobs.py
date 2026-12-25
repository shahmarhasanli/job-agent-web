import csv
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core import db
from app.features.jobs import service, sources
from app.features.jobs.models import Feed, Job
from app.features.jobs.sources import Problem
from tests import fakes

GREENHOUSE = "boards-api.greenhouse.io"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(service, "PAUSE", 0)


@pytest.fixture
def companies(monkeypatch, tmp_path):
    def write(*rows: tuple[str, str, str]):
        path = tmp_path / "companies.csv"
        path.write_text("source,board,name\n" + "".join(",".join(r) + "\n" for r in rows), encoding="utf-8")
        monkeypatch.setattr(service, "COMPANIES", path)
        service.sync_companies()

    write(("greenhouse", "acme", "Acme"))
    return write


def hour_later(**ago):
    with db.session() as s:
        s.execute(
            update(Feed).values(**{k: db.now() - v for k, v in (ago or {"tried_at": timedelta(hours=2)}).items()})
        )


def fetch_again() -> int:
    hour_later()
    return service.fetch_due()


def jobs(open_only: bool = True) -> dict[str, Job]:
    with db.session() as s:
        return {j.title: j for j in s.scalars(select(Job)) if not (open_only and j.closed_at)}


def feed() -> Feed:
    with db.session() as s:
        return s.scalars(select(Feed)).one()


def test_each_source_is_read_into_the_same_shape(boards):
    boards.answers = {
        GREENHOUSE: fakes.greenhouse({}),
        "api.lever.co": fakes.LEVER,
        "api.ashbyhq.com": fakes.ASHBY,
    }
    [g] = sources.fetch("greenhouse", "acme", "Acme")
    assert (g.company, g.workplace, g.description) == ("Acme", "remote", "Build & run APIs\n\n- C#")
    [lever] = sources.fetch("lever", "beta", "Beta")
    assert (lever.company, lever.location, lever.workplace) == ("Beta", "Berlin; Paris", "onsite")
    assert lever.salary == "50,000 - 70,000 EUR per year salary"
    [a] = sources.fetch("ashby", "gamma", "Gamma")  # the unlisted job is left out
    assert (a.location, a.workplace, a.salary) == ("London; Lisbon", "remote", "£80K - £100K")


def test_every_listed_company_is_usable():
    with service.COMPANIES.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({(r["source"], r["board"]) for r in rows}) == 200
    assert {r["source"] for r in rows} == set(sources.FETCHERS) and all(r["name"] for r in rows)


def test_boards_are_checked_once_an_hour(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({}, {})
    assert service.fetch_due() == 1 and jobs().keys() == {"Job 1", "Job 2"}
    assert service.fetch_due() == 0 and len(boards.calls) == 1
    first = jobs()["Job 1"]
    assert fetch_again() == 1
    assert jobs()["Job 1"].id == first.id and len(jobs()) == 2


def test_a_changed_advert_is_read_again(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    service.fetch_due()
    assert jobs()["Job 1"].relocation == "unstated"
    boards.answers[GREENHOUSE] = fakes.greenhouse({"content": "We offer visa sponsorship.\x00"})
    fetch_again()
    assert jobs()["Job 1"].relocation == "help"


def test_a_job_that_disappears_is_closed_and_can_return(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({}, {})
    service.fetch_due()
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    fetch_again()
    assert jobs().keys() == {"Job 1"} and len(jobs(open_only=False)) == 2
    with db.session() as s:
        s.execute(update(Job).where(Job.closed_at.is_not(None)).values(closed_at=db.now() - timedelta(days=31)))
    fetch_again()
    assert jobs(open_only=False)["Job 2"].description == ""  # old texts aren't kept
    boards.answers[GREENHOUSE] = fakes.greenhouse({}, {})
    fetch_again()
    assert "Build" in jobs()["Job 2"].description


def test_a_board_that_stays_broken_loses_its_jobs(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    service.fetch_due()
    boards.answers[GREENHOUSE] = 404
    fetch_again()
    assert len(jobs()) == 1
    hour_later(tried_at=timedelta(hours=2), found_at=timedelta(days=4))
    service.fetch_due()
    assert jobs() == {}


def test_a_suddenly_empty_board_closes_jobs_only_after_a_few_days(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    service.fetch_due()
    boards.answers[GREENHOUSE] = {"jobs": []}
    fetch_again()
    assert len(jobs()) == 1
    hour_later(tried_at=timedelta(hours=2), found_at=timedelta(days=4))
    service.fetch_due()
    assert jobs() == {}


@pytest.mark.parametrize(
    ("answer", "problem"), [(500, "unavailable"), (404, "not_found"), ({"other": 1}, "invalid"), ([1], "invalid")]
)
def test_a_failing_board_does_not_stop_the_others(companies, boards, answer, problem):
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    service.fetch_due()
    companies(("greenhouse", "acme", "Acme"), ("lever", "beta", "Beta"))
    boards.answers = {GREENHOUSE: answer, "api.lever.co": fakes.LEVER}
    fetch_again()
    assert jobs().keys() == {"Job 1", "Backend Engineer"}
    with db.session() as s:
        assert s.scalars(select(Feed.problem).where(Feed.board == "acme")).one() == problem


def test_a_source_that_asks_us_to_slow_down_is_left_alone(companies, boards):
    companies(("greenhouse", "a", "A"), ("greenhouse", "b", "B"), ("greenhouse", "c", "C"))
    boards.answers[GREENHOUSE] = 429
    service.fetch_due()
    assert boards.calls == [GREENHOUSE]


def test_a_removed_company_loses_its_jobs(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({})
    service.fetch_due()
    companies(("lever", "beta", "Beta"))
    assert jobs() == {}
    companies(("greenhouse", "acme", "Acme"))
    fetch_again()
    assert len(jobs()) == 1


def test_only_web_links_are_stored(companies, boards):
    boards.answers[GREENHOUSE] = fakes.greenhouse({"absolute_url": "javascript:alert(1)"}, {}, {"id": 2})
    service.fetch_due()
    assert jobs().keys() == {"Job 2"}
    assert feed().problem == ""


def test_problems_are_named():
    assert {p.value for p in Problem} == {"not_found", "unavailable", "busy", "invalid"}
