"""The person's account: language, all their data as a file, and deleting everything."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import delete, inspect, select, update

from app import models
from app.core import db
from app.core.crypto import keyed_hash
from app.core.llm import LlmUsage
from app.core.ownership import Owned
from app.core.ratelimit import enforce
from app.features.auth import service
from app.features.auth.models import LoginCode, User
from app.features.auth.router import Language

router = APIRouter(prefix="/api/account", tags=["account"])


class Account(BaseModel):
    email: str
    name: str
    language: Language
    admin: bool


class AccountChange(BaseModel):
    language: Language


def owned_models() -> list[type[Owned]]:
    """Every table with personal data, so a new one can't be forgotten in the download."""
    found = [m for m in map(models.__dict__.get, models.__all__) if issubclass(m, Owned)]
    return sorted(found, key=lambda m: m.__tablename__)


def _row(row) -> dict:
    return {c.key: getattr(row, c.key) for c in inspect(type(row)).column_attrs if c.key != "user_id"}


@router.get("")
def get_account(user: User = Depends(service.current_user)) -> Account:
    return Account(email=user.email, name=user.name, language=user.language, admin=service.is_admin(user))


@router.patch("", status_code=204)
def change_account(body: AccountChange, user: User = Depends(service.current_user)) -> None:
    with db.session() as s:
        s.execute(update(User).where(User.id == user.id).values(language=body.language))


@router.get("/data")
def download_data(user: User = Depends(service.current_user)) -> JSONResponse:
    enforce("download", str(user.id), 10, timedelta(hours=1))
    data = {
        "account": {
            "email": user.email,
            "name": user.name,
            "language": user.language,
            "since": user.created_at,
            "last_visit": user.seen_at,
        }
    }
    with db.owned_session(user.id) as s:
        for model in owned_models():
            data[model.__tablename__] = [_row(row) for row in s.scalars(select(model))]
        usage = select(LlmUsage).where(LlmUsage.user_id == user.id).order_by(LlmUsage.at)
        data["ai_usage"] = [_row(row) for row in s.scalars(usage)]
    return JSONResponse(jsonable_encoder(data), headers={"Content-Disposition": 'attachment; filename="my-data.json"'})


@router.delete("", status_code=204)
def delete_account(response: Response, user: User = Depends(service.current_user)) -> None:
    """Deletes the account and, through the foreign keys, everything that belongs to it. It can't be undone."""
    with db.session() as s:
        s.execute(delete(LoginCode).where(LoginCode.email_hash == keyed_hash("email", user.email)))
        s.execute(delete(User).where(User.id == user.id))
    service.clear_cookie(response)
