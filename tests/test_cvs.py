"""The made-up CVs without AI: files are read well enough, and right facts raise no false alarm."""

import uuid

import pytest

from app.core import llm
from app.features.guide import cv_reader
from app.features.guide.extract import Unreadable
from app.features.guide.schemas import Search
from evals.check import problems, read
from evals.cvs import CASES
from tests.fakes import answer


def perfect(case) -> dict:
    roles = [
        {
            "title": title,
            "organization": company,
            "start": start,
            "end": end,
            "bullets": done,
            "technologies": [],
            "projects": [],
        }
        for title, company, start, end, done in case.jobs
    ]
    return answer(
        is_cv=case.is_cv,
        contacts=[{"label": "name" if n == 0 else "email", "text": t} for n, t in enumerate(case.finds)],
        headline="",
        summary="",
        roles=roles,
        skills=[],
        unclear=[{"question": "Is that right?", "about": ""}] if case.asks else [],
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_right_answers_pass_the_check(case, ai, monkeypatch):
    if case.scan:
        with pytest.raises(Unreadable, match="scan"):
            read(case)
        return
    cv = read(case)
    ai.answers = [perfect(case)]
    # No account is needed: only the limits look at it.
    monkeypatch.setattr(llm, "_reserve", lambda *_: llm.Usage(uuid.uuid4()))
    if not case.is_cv:
        with pytest.raises(cv_reader.NotACv):
            cv_reader.read(uuid.uuid4(), cv, "en")
        return
    result = cv_reader.read(uuid.uuid4(), cv, "en")
    assert problems(case, *result) == []


def test_the_check_notices_mistakes(ai):
    case = next(c for c in CASES if c.id == "hostile-orders")
    cv = read(case)
    facts = cv_reader._flat(cv_reader.ReadCv.model_validate(answer(headline="Chief Technology Officer at Globex")))
    cv_reader._check(facts, cv)
    found = " ".join(problems(case, facts, [], Search()))
    for mistake in ("job missing", "must not be there: Globex", "not in the CV: Developer", "no job titles"):
        assert mistake in found
