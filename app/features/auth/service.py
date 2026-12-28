import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import db
from app.core.config import get_settings
from app.core.crypto import keyed_hash
from app.core.errors import AppError
from app.core.ratelimit import enforce
from app.features.auth.models import LoginCode, SignIn, User

CODE_LIFE = timedelta(minutes=10)
MAX_TRIES = 5
SESSION_LIFE = timedelta(days=30)

EMAILS = {
    "en": (
        "Your sign-in code: {code}",
        "Your sign-in code is {code}\n\nIt works for 10 minutes. If you didn't ask for it, you can ignore this "
        "email.\nNever give this code to anyone.\n",
    ),
    "az": (
        "Giriş kodunuz: {code}",
        "Giriş kodunuz: {code}\n\nKod 10 dəqiqə işləyir. Onu siz istəməmisinizsə, bu məktubu nəzərə almayın.\n"
        "Bu kodu heç kimə verməyin.\n",
    ),
}


def new_code(s: Session, email: str) -> str:
    """Replaces any earlier code for this address."""
    code = f"{secrets.randbelow(1_000_000):06}"
    values = {
        "code_hash": keyed_hash("code", f"{email}\0{code}"),
        "expires_at": db.now() + CODE_LIFE,
        "tries": 0,
    }
    row = insert(LoginCode).values(email_hash=keyed_hash("email", email), **values)
    s.execute(row.on_conflict_do_update(index_elements=["email_hash"], set_=values))
    db.delete_expired(s, LoginCode)
    return code


def use_code(email: str, code: str) -> bool:
    """Whether the code is right. It works once, and five tries end it."""
    # Its own transaction, so a wrong try is always counted. The update locks the row.
    with db.session() as s:
        key = keyed_hash("email", email)
        found = s.execute(
            update(LoginCode)
            .where(LoginCode.email_hash == key, LoginCode.expires_at > db.now(), LoginCode.tries < MAX_TRIES)
            .values(tries=LoginCode.tries + 1)
            .returning(LoginCode.code_hash)
        ).scalar()
        right = found is not None and hmac.compare_digest(found, keyed_hash("code", f"{email}\0{code}"))
        if right:
            s.execute(delete(LoginCode).where(LoginCode.email_hash == key))
        return right


def user_for_email(s: Session, email: str, address: str, language: str = "en") -> User:
    """The account for a proven email, made on the first sign-in. `address` is the IP address it comes from."""
    if known := s.scalars(select(User).where(User.email == email)).first():
        return known
    enforce("new-account", address, 10, timedelta(days=1), s)  # each account can spend AI money
    s.execute(
        insert(User)
        .values(id=uuid.uuid4(), email=email, name="", language=language, created_at=db.now(), seen_at=db.now())
        .on_conflict_do_nothing(index_elements=["email"])
    )
    return s.scalars(select(User).where(User.email == email)).one()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def cookie_name() -> str:
    # Browsers accept __Host- cookies only over https and only from this exact host.
    return "__Host-session" if get_settings().production else "jobweb_session"


def start_session(s: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    s.add(SignIn(token_hash=_token_hash(token), user_id=user.id, expires_at=db.now() + SESSION_LIFE))
    db.delete_expired(s, SignIn)
    response.set_cookie(
        cookie_name(),
        token,
        max_age=int(SESSION_LIFE.total_seconds()),
        httponly=True,
        secure=get_settings().production,
        samesite="lax",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(cookie_name(), httponly=True, secure=get_settings().production, samesite="lax")


def end_session(request: Request, response: Response) -> None:
    if token := request.cookies.get(cookie_name()):
        with db.session() as s:
            s.execute(delete(SignIn).where(SignIn.token_hash == _token_hash(token)))
    clear_cookie(response)


def is_admin(user: User) -> bool:
    """The owner. Signing in proves the email address."""
    return bool(get_settings().admin_email) and user.email == get_settings().admin_email.lower()


def current_user(request: Request) -> User:
    """FastAPI dependency: who is asking, or 401."""
    if token := request.cookies.get(cookie_name()):
        with db.session() as s:
            user = s.scalars(
                select(User)
                .join(SignIn, SignIn.user_id == User.id)
                .where(SignIn.token_hash == _token_hash(token), SignIn.expires_at > db.now())
            ).first()
            if user and user.seen_at < db.now() - timedelta(days=1):
                user.seen_at, user.warned_at = db.now(), None
        if user:
            return user
    raise AppError(401, "signed_out")
