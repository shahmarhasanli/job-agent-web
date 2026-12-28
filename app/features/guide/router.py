"""The guided start: CV, check, search, two questions. Every step also works without AI."""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Response, UploadFile
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core import db, files, llm, queue
from app.core.errors import AppError
from app.core.ratelimit import enforce
from app.features.auth.models import User
from app.features.auth.service import current_user
from app.features.guide import cv_file, extract, service, wishes
from app.features.guide.cv_reader import suggest
from app.features.guide.schemas import AnswerKey, Search, State
from app.features.profile import english
from app.features.profile.models import FactKind, FactStatus, JobSearch, ProfileFact, SavedAnswer

router = APIRouter(prefix="/api/guide", tags=["guide"])
DAY = timedelta(days=1)


class CvWords(BaseModel):
    text: str = Field(max_length=extract.MAX_TEXT * 2)


Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Date = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class ShortProfile(BaseModel):
    name: Line = ""
    title: Annotated[Line, StringConstraints(min_length=1)]
    organization: Line = ""
    start: Date = ""
    end: Date = ""
    location: Line = ""
    skills: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class Wishes(BaseModel):
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    current: Search


class Answers(BaseModel):
    answers: dict[AnswerKey, Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]]


@router.get("")
def get_state(user: User = Depends(current_user)) -> State:
    return service.state(user.id)


class Uploaded(BaseModel):
    kept: bool  # the CV is read in any case


def _replace_waiting(user: User) -> None:
    """Another CV or the short form takes the place of one that waits for the AI."""
    if service.busy(user.id):
        raise AppError(409, "already_reading")
    queue.cancel(user.id, service.READ)


def _start(user: User) -> None:
    enforce("read-cv", str(user.id), 10, DAY)
    _replace_waiting(user)


def _read_now(user: User, cv: extract.CvText, tasks: BackgroundTasks) -> None:
    if not service.claim_reading(user.id):
        raise AppError(409, "already_reading")
    tasks.add_task(service.read_text, user.id, cv, user.language)


def _stored(user: User) -> tuple[str, bytes]:
    try:
        found = cv_file.load(user.id)
    except files.Unavailable:
        raise AppError(503, "storage_unavailable") from None
    if found is None:
        raise AppError(404, "not_found")
    return found


@router.post("/cv", status_code=202)
def upload_cv(file: UploadFile, tasks: BackgroundTasks, user: User = Depends(current_user)) -> Uploaded:
    enforce("upload", str(user.id), 30, DAY)
    try:
        data = file.file.read(extract.MAX_FILE + 1)
        cv = extract.read_file(data)
    except extract.Unreadable as e:
        raise AppError(400, e.code) from None
    _start(user)
    kept = cv_file.save(user.id, data, cv.kind)
    if kept:
        service.start_stored(user.id)
    else:
        _read_now(user, cv, tasks)
    tasks.add_task(files.delete_due)  # the file this one replaced
    return Uploaded(kept=kept)


@router.get("/cv")
def download_cv(user: User = Depends(current_user)) -> Response:
    enforce("download-cv", str(user.id), 30, timedelta(hours=1))
    kind, data = _stored(user)
    headers = {"Content-Disposition": f'attachment; filename="cv.{kind}"'}
    return Response(data, media_type=cv_file.TYPES[kind], headers=headers)


@router.delete("/cv", status_code=204)
def delete_cv(tasks: BackgroundTasks, user: User = Depends(current_user)) -> None:
    """Only the file. What was read from it stays."""
    queue.cancel(user.id, service.READ)
    cv_file.remove(user.id)
    tasks.add_task(files.delete_due)


@router.post("/cv/read", status_code=202)
def read_cv_again(user: User = Depends(current_user)) -> None:
    enforce("upload", str(user.id), 30, DAY)
    _stored(user)  # there is one, and it can be reached
    _start(user)
    service.start_stored(user.id)


@router.post("/text", status_code=202)
def paste_cv(body: CvWords, tasks: BackgroundTasks, user: User = Depends(current_user)) -> None:
    """A pasted CV, or a few sentences from someone who has none."""
    try:
        cv = extract.read_text(body.text)
    except extract.Unreadable as e:
        raise AppError(400, e.code) from None
    _start(user)
    _read_now(user, cv, tasks)


@router.post("/short", status_code=204)
def short_profile(body: ShortProfile, user: User = Depends(current_user)) -> None:
    """The same start without AI."""
    _replace_waiting(user)
    rows = [
        ProfileFact(kind=FactKind.CONTACT, label="name", text=body.name),
        ProfileFact(kind=FactKind.CONTACT, label="location", text=body.location),
        ProfileFact(
            kind=FactKind.ROLE, text=body.title, organization=body.organization, start=body.start, end=body.end
        ),
        ProfileFact(kind=FactKind.SKILLS, text=body.skills),
    ]
    facts = [f for f in rows if f.text]
    for position, fact in enumerate(facts):
        fact.id, fact.position, fact.status = uuid.uuid4(), position, FactStatus.CONFIRMED
    skills = body.skills.replace("\n", ",").split(",")
    with db.owned_session(user.id) as s:
        guide = service.get_guide(s, user.id)
        guide.problem, guide.reading_since, guide.unclear = "", None, []
        guide.suggestion = suggest(facts, [], skills).model_dump()
        service.replace_facts(s, facts)
    english.start(user.id)


class Confirmed(BaseModel):
    english: list[uuid.UUID] = Field(default=[], max_length=2000)  # lines whose English version was on the screen


@router.post("/confirm", status_code=204)
def confirm_profile(body: Confirmed | None = None, user: User = Depends(current_user)) -> None:
    """An English version that arrived a moment ago isn't confirmed unseen."""
    with db.owned_session(user.id) as s:
        service.get_guide(s, user.id).unclear = []
        s.execute(
            update(ProfileFact)
            .where(ProfileFact.status == FactStatus.PENDING)
            .values(status=FactStatus.CONFIRMED, in_cv=True)
        )
        if body and body.english:
            seen = ProfileFact.id.in_(body.english), ProfileFact.english.is_not(None)
            s.execute(update(ProfileFact).where(*seen).values(english_ok=True))


@router.delete("/unclear/{item}", status_code=204)
def settle_unclear(item: str, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        guide = service.get_guide(s, user.id)
        guide.unclear = [u for u in guide.unclear if u["id"] != item]


@router.post("/wishes")
def understand_wishes(body: Wishes, user: User = Depends(current_user)) -> Search:
    """Settings for what the person typed. Nothing is saved until they agree."""
    enforce("wishes", str(user.id), 30, DAY)
    try:
        return wishes.understand(user.id, body.words, body.current)
    except llm.LlmError as e:
        raise AppError(503, f"ai_{e.problem}") from None


@router.put("/search", status_code=204)
def save_search(body: Search, user: User = Depends(current_user)) -> None:
    values = {"settings": body.model_dump(), "updated_at": db.now()}
    with db.owned_session(user.id) as s:
        row = insert(JobSearch).values(id=uuid.uuid4(), user_id=user.id, **values)
        s.execute(row.on_conflict_do_update(index_elements=["user_id"], set_=values))


@router.put("/answers", status_code=204)
def save_answers(body: Answers, user: User = Depends(current_user)) -> None:
    """An empty answer removes the saved one."""
    with db.owned_session(user.id) as s:
        for key, answer in body.answers.items():
            s.execute(delete(SavedAnswer).where(SavedAnswer.key == key))
            if answer:
                s.add(SavedAnswer(key=key, answer=answer))
        guide = service.get_guide(s, user.id)
        # What was left empty isn't asked again.
        guide.skipped = sorted({*guide.skipped, "questions"})
        search = s.scalars(select(JobSearch)).first()
        if search and "salary" in body.answers:
            search.settings = search.settings | {"salary": body.answers["salary"][:100]}


@router.post("/skip/{step}", status_code=204)
def skip(step: Literal["cv", "search", "questions"], user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        guide = service.get_guide(s, user.id)
        guide.skipped = sorted({*guide.skipped, step})
