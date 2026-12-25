from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.core import db, mail
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import client_ip, enforce
from app.features.auth import service

router = APIRouter(prefix="/api/auth", tags=["auth"])
HOUR = timedelta(hours=1)

Email = Annotated[EmailStr, Field(max_length=320), AfterValidator(str.lower)]
Language = Literal["en", "az"]


class CodeRequest(BaseModel):
    email: Email
    language: Language = "en"


class CodeCheck(CodeRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.get("/options")
def options() -> dict[str, bool]:
    return {"google": get_settings().google}


@router.post("/code", status_code=204)
def send_code(body: CodeRequest, request: Request) -> None:
    """Email a sign-in code. The answer is the same whether or not the address has an account."""
    enforce("code-ip", client_ip(request), 20, HOUR)
    enforce("code-email", body.email, 5, HOUR)
    with db.session() as s:
        code = service.new_code(s, body.email)
    subject, text = service.EMAILS[body.language]
    try:
        mail.send(body.email, subject.format(code=code), text.format(code=code))
    except mail.MailFailed as e:
        raise AppError(503, "email_failed") from e


@router.post("/code/check", status_code=204)
def check_code(body: CodeCheck, request: Request, response: Response) -> None:
    enforce("check-ip", client_ip(request), 60, HOUR)
    enforce("check-email", body.email, 20, HOUR)
    if not service.use_code(body.email, body.code):
        raise AppError(400, "wrong_code")
    with db.session() as s:
        service.start_session(s, service.user_for_email(s, body.email, client_ip(request), body.language), response)


@router.post("/sign-out", status_code=204)
def sign_out(request: Request, response: Response) -> None:
    service.end_session(request, response)
