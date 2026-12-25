"""Sign in with Google: only the name and email, with state, nonce and PKCE."""

import base64
import hashlib
import json
import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import db
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import client_ip
from app.features.auth import service
from app.features.auth.models import User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth/google", tags=["auth"])
CALLBACK = "/api/auth/google/callback"


class NotLinked(Exception):
    """Google can't prove that this person owns the address, so it must not open that address's account."""


def cookie_name() -> str:
    return "__Secure-google" if get_settings().production else "jobweb_google"


def _back(result: str = "") -> RedirectResponse:
    response = RedirectResponse(get_settings().public_url + (f"/?signin={result}" if result else "/"), 303)
    response.delete_cookie(cookie_name(), path=CALLBACK, secure=get_settings().production, httponly=True)
    return response


@router.get("/start")
def start() -> RedirectResponse:
    settings = get_settings()
    if not settings.google:
        raise AppError(404, "not_found")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.public_url + CALLBACK,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    response = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(query), 303)
    response.set_cookie(
        cookie_name(),
        base64.urlsafe_b64encode(json.dumps([state, nonce, verifier]).encode()).decode(),
        max_age=600,
        httponly=True,
        secure=settings.production,
        samesite="lax",
        path=CALLBACK,
    )
    return response


def exchange(code: str, verifier: str) -> dict:
    """Google's checked claims about the person."""
    settings = get_settings()
    answer = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret.get_secret_value(),
            "redirect_uri": settings.public_url + CALLBACK,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=15,
    )
    answer.raise_for_status()
    # Checks the signature, the audience, the issuer and the expiry.
    return id_token.verify_oauth2_token(answer.json()["id_token"], GoogleRequest(), settings.google_client_id)


def user_for(s: Session, claims: dict, address: str) -> User:
    if user := s.scalars(select(User).where(User.google_id == claims["sub"])).first():
        return user
    email = claims["email"].lower()
    # Google vouches only for addresses it hosts. Others may have changed hands since Google checked them.
    if not claims.get("email_verified") or not (email.endswith("@gmail.com") or claims.get("hd")):
        raise NotLinked
    user = service.user_for_email(s, email, address)
    if user.google_id:
        raise NotLinked  # a different Google account already uses this address
    user.google_id = claims["sub"]
    user.name = user.name or str(claims.get("name", ""))[:200]
    return user


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "") -> RedirectResponse:
    if not get_settings().google:
        raise AppError(404, "not_found")
    try:
        expected, nonce, verifier = json.loads(base64.urlsafe_b64decode(request.cookies.get(cookie_name(), "")))
        if not code or not secrets.compare_digest(state.encode(), expected.encode()):
            return _back("cancelled")
        claims = exchange(code, verifier)
        if claims.get("nonce") != nonce:
            return _back("failed")
        response = _back()
        with db.session() as s:
            service.start_session(s, user_for(s, claims, client_ip(request)), response)
        return response
    except NotLinked:
        return _back("use_email")
    except (ValueError, KeyError, httpx.HTTPError, GoogleAuthError) as e:
        log.warning("Google sign-in failed: %s", type(e).__name__)
        return _back("failed")
