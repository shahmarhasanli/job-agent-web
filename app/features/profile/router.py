import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, update

from app.core import db
from app.core.errors import AppError
from app.core.ratelimit import enforce
from app.features.applications import service as applications
from app.features.auth.models import User
from app.features.auth.service import current_user
from app.features.profile import english
from app.features.profile.models import ProfileFact, private

router = APIRouter(prefix="/api/profile", tags=["profile"])


class FactChange(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    organization: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    start: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    end: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""


@router.put("/facts/{fact_id}", status_code=204)
def change_fact(fact_id: uuid.UUID, body: FactChange, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        fact = s.get(ProfileFact, fact_id)
        if fact is None:
            raise AppError(404, "not_found")
        before = english.words(fact)
        for name, value in body.model_dump().items():
            setattr(fact, name, value)
        fact.in_cv = True  # the person says so
        if changed := english.words(fact) != before:
            fact.english, fact.english_ok = None, False
    if changed:
        english.start(user.id)


class EnglishChange(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    start: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    end: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""


@router.put("/facts/{fact_id}/english", status_code=204)
def change_english(fact_id: uuid.UUID, body: EnglishChange, user: User = Depends(current_user)) -> None:
    """The person's own version, so it is confirmed."""
    with db.owned_session(user.id) as s:
        fact = s.get(ProfileFact, fact_id)
        if fact is None or private(fact):
            raise AppError(404, "not_found")
        before = (fact.english or {}).get("text", fact.text)
        fact.english, fact.english_ok = english.version(fact, body.model_dump()), True
        applications.english_changed(s, fact, before)


class Seen(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=2000)  # the lines whose English version was on the screen


@router.post("/english/confirm", status_code=204)
def confirm_english(body: Seen, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        seen = ProfileFact.id.in_(body.ids), ProfileFact.english.is_not(None)
        s.execute(update(ProfileFact).where(*seen).values(english_ok=True))


@router.post("/english", status_code=202)
def translate_again(user: User = Depends(current_user)) -> None:
    """For lines that are still waiting, after AI wasn't available."""
    enforce("english", str(user.id), 20, timedelta(days=1))
    english.start(user.id)


@router.delete("/facts/{fact_id}", status_code=204)
def delete_fact(fact_id: uuid.UUID, user: User = Depends(current_user)) -> None:
    """Also deletes what belongs to it, such as a job's bullets."""
    with db.owned_session(user.id) as s:
        s.execute(delete(ProfileFact).where(ProfileFact.id == fact_id))
