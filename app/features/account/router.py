"""The person's account: language, all their data as a file, and deleting everything."""

import io
import json
import zipfile
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import delete, inspect, select, update

from app import models
from app.core import db, files
from app.core.crypto import keyed_hash
from app.core.errors import AppError
from app.core.llm import LlmUsage, forget_inputs
from app.core.ownership import Owned
from app.core.ratelimit import enforce
from app.features.auth import service
from app.features.auth.models import LoginCode, User
from app.features.auth.router import Language
from app.features.guide import cv_file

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
def download_data(user: User = Depends(service.current_user)) -> Response:
    """Everything as one zip: my-data.json and the CV file."""
    enforce("download", str(user.id), 10, timedelta(hours=1))
    try:
        cv = cv_file.load(user.id)
    except files.Unavailable:
        raise AppError(503, "storage_unavailable") from None  # better than a copy with a gap nobody notices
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
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("my-data.json", json.dumps(jsonable_encoder(data), ensure_ascii=False, indent=2))
        if cv:
            kind, content = cv
            z.writestr(f"cv.{kind}", content)
    headers = {"Content-Disposition": 'attachment; filename="my-data.zip"'}
    return Response(out.getvalue(), media_type="application/zip", headers=headers)


@router.delete("", status_code=204)
def delete_account(response: Response, tasks: BackgroundTasks, user: User = Depends(service.current_user)) -> None:
    """Deletes the account and, through the foreign keys, everything that belongs to it. It can't be undone."""
    with db.session() as s:
        s.execute(delete(LoginCode).where(LoginCode.email_hash == keyed_hash("email", user.email)))
        forget_inputs(s, LlmUsage.user_id == user.id)
        s.execute(delete(User).where(User.id == user.id))
    service.clear_cookie(response)
    tasks.add_task(files.delete_due)  # the CV file; if that fails, the worker tries again
