from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.features.applications.tailor import Draft
from app.features.guide.schemas import EnglishStatus, Fact
from app.features.matching.schemas import JobCard

Stage = Literal["", "applied", "replied", "interview", "offer", "rejected"]


class Choice(BaseModel):
    id: str
    label: str
    text: str


class Line(BaseModel):
    id: str
    original: str


class Section(BaseModel):
    """A job or project with the lines that can be shown under it."""

    title: str
    organization: str
    dates: str
    lines: list[Line]


class FormQuestion(BaseModel):
    key: str
    label: str
    required: bool
    kind: str
    options: list[str]
    values: list[str]
    status: str
    personal: bool


class Visa(BaseModel):
    message: str
    asked_at: datetime | None
    answer: str
    remind_at: datetime | None


class ApplicationState(BaseModel):
    job: JobCard
    closed: bool
    working: Literal["", "prepare", "answers"]
    problem: str
    by_ai: bool
    left_this_month: int
    draft: Draft | None
    outdated: bool  # the CV was replaced since, so the texts don't belong to it any more
    headlines: list[Choice]
    summary: str  # as in the CV
    skills: list[Choice]
    sections: list[Section]
    unsupported: dict[str, list[str]]
    letter_to_copy: str
    english: EnglishStatus
    english_lines: list[Fact]  # to confirm before a download, or without an English version yet
    questions: list[FormQuestion]
    stage: Stage
    opened_at: datetime | None
    applied_at: datetime | None
    remind_at: datetime | None
    follow_up: str
    visa: Visa


class Item(BaseModel):
    job: JobCard
    closed: bool
    ready: bool
    working: bool
    stage: Stage
    applied_at: datetime | None
    remind: Literal["", "applied", "follow_up", "visa"]  # what to ask the person now


class Overview(BaseModel):
    items: list[Item]
    ready: int  # prepared and not sent


Key = Annotated[str, StringConstraints(max_length=200)]
Value = Annotated[str, StringConstraints(max_length=5000)]


class Answers(BaseModel):
    values: dict[Key, list[Value]] = Field(max_length=100)
    remember: list[Key] = Field(default=[], max_length=100)


class Words(BaseModel):
    words: list[Annotated[str, StringConstraints(max_length=200)]] = Field(max_length=200)


class Pasted(BaseModel):
    text: str = Field(max_length=20_000)


class StageChange(BaseModel):
    stage: Stage


class Reminder(BaseModel):
    action: Literal["opened", "not_yet", "followed_up", "stop"]


class VisaChange(BaseModel):
    action: Literal["asked", "help", "none", "stop", "forget"]
