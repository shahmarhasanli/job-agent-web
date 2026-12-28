from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.features.matching.places import REGIONS
from app.features.profile.english import numbers_differ
from app.features.profile.models import ProfileFact

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Region = Literal[REGIONS]
Workplace = Literal["remote", "hybrid", "onsite"]
EnglishStatus = Literal["working", "later", "missing", "ready"]  # see english.status
Step = Literal["cv", "reading", "check", "search", "questions", "done"]
AnswerKey = Literal["work_permit", "salary"]
QUESTIONS: tuple[AnswerKey, ...] = ("work_permit", "salary")


class Search(BaseModel):
    titles: list[Short] = Field(default=[], max_length=12)
    skills: list[Short] = Field(default=[], max_length=20)
    regions: list[Region] = Field(default=[], max_length=len(REGIONS))
    workplaces: list[Workplace] = Field(default=[], max_length=3)
    salary: str = Field(default="", max_length=100)  # as the person would say it: "4000 EUR a month"
    wishes: str = Field(default="", max_length=1000)  # in their own words


class Unclear(BaseModel):
    id: str
    question: str
    fact_id: str | None


class English(BaseModel):
    text: str
    label: str
    start: str
    end: str


class Fact(BaseModel):
    id: str
    parent_id: str | None
    kind: str
    label: str
    text: str
    organization: str
    start: str
    end: str
    in_cv: bool
    english: English | None  # only when it differs from the person's own words
    english_ok: bool
    check_numbers: bool  # the English version has other numbers

    @classmethod
    def of(cls, fact: ProfileFact) -> "Fact":
        return cls(
            **{c: getattr(fact, c) for c in ("kind", "label", "text", "organization", "start", "end", "in_cv")},
            id=str(fact.id),
            parent_id=str(fact.parent_id) if fact.parent_id else None,
            english=fact.english or None,
            english_ok=fact.english_ok,
            check_numbers=numbers_differ(fact),
        )


class StoredCv(BaseModel):
    kind: str
    saved_at: datetime


class State(BaseModel):
    step: Step
    problem: str
    english: EnglishStatus
    facts: list[Fact]
    unclear: list[Unclear]
    search: Search
    questions: list[AnswerKey]  # not answered yet
    answers: dict[AnswerKey, str]
    cv_file: StoredCv | None  # what they uploaded, when it is kept
