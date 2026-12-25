import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete

from app.core import db
from app.core.errors import AppError
from app.features.auth.models import User
from app.features.auth.service import current_user
from app.features.profile.models import ProfileFact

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
        for name, value in body.model_dump().items():
            setattr(fact, name, value)
        fact.in_cv = True  # the person says so


@router.delete("/facts/{fact_id}", status_code=204)
def delete_fact(fact_id: uuid.UUID, user: User = Depends(current_user)) -> None:
    """Also deletes what belongs to it, such as a job's bullets."""
    with db.owned_session(user.id) as s:
        s.execute(delete(ProfileFact).where(ProfileFact.id == fact_id))
