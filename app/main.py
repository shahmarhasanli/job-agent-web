import threading
from contextlib import asynccontextmanager
from datetime import date
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.exc import TimeoutError as NoConnection

from app.core import alerts, db, pages, worker_life
from app.core.config import ROOT, get_settings
from app.core.errors import AppError
from app.core.ratelimit import Flood, client_ip
from app.features.account.router import router as account
from app.features.admin.router import router as admin
from app.features.applications.router import router as applications
from app.features.auth.google import router as google
from app.features.auth.router import router as auth
from app.features.guide.router import router as guide
from app.features.matching import ranking
from app.features.matching.router import router as matching
from app.features.profile.router import router as profile

DIST = ROOT / "web" / "dist"
VERSION = ROOT / "version.txt"  # a release writes it
UPLOAD = "/api/guide/cv"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
MAX_BODY = 500_000  # the longest pasted CV and a little more
MAX_FILE = 6_000_000
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cache-Control": "no-store",
}
flood = Flood(600)  # a minute from one address, which a whole office or phone network may share


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not get_settings().production:
        db.migrate()  # in production a separate step does this, with the owner's password
    db.check_role()
    threading.Thread(target=ranking.board, daemon=True).start()  # so the first visitor doesn't wait for it
    yield


app = FastAPI(
    title="Job agent",
    lifespan=lifespan,
    docs_url=None if get_settings().production else "/api/docs",
    redoc_url=None,
    openapi_url=None if get_settings().production else "/api/openapi.json",
)
for router in (auth, google, account, guide, profile, matching, applications, admin):
    app.include_router(router)


@app.middleware("http")
async def protect(request: Request, call_next):
    api, settings = request.url.path.startswith("/api/"), get_settings()
    if settings.production and not api and request.headers.get("host") != urlsplit(settings.public_url).netloc:
        return RedirectResponse(settings.public_url + request.url.path, 308)  # www, or the server's own name
    # Browsers send Origin with every change that another site starts. The SameSite cookie is the first wall.
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and origin != settings.public_url:
        return JSONResponse({"detail": {"code": "wrong_site"}}, 403)
    if "transfer-encoding" in request.headers:  # a body without a size; browsers always send the size
        return JSONResponse({"detail": {"code": "invalid"}}, 411)
    if int(request.headers.get("content-length") or 0) > (MAX_FILE if request.url.path == UPLOAD else MAX_BODY):
        return JSONResponse({"detail": {"code": "file_too_big"}}, 413)
    if api and not flood.allows(client_ip(request)):
        return JSONResponse({"detail": {"code": "too_many_tries"}}, 429, {"Retry-After": "60"})
    try:
        response = await call_next(request)
    except NoConnection:
        await run_in_threadpool(alerts.tell, "busy", "Visitors were turned away: all database connections are in use.")
        response = JSONResponse({"detail": {"code": "busy"}}, 503, {"Retry-After": "5"})
    except Exception as e:
        # The path without its numbers: the same trouble with another job is the same trouble.
        where = f"{request.method} {getattr(request.scope.get('route'), 'path', 'unknown')}"
        await run_in_threadpool(alerts.failed, where, e)
        response = JSONResponse({"detail": {"code": "other"}}, 500)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if settings.production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
    # Only the names of the fields. The default answer repeats what the person typed.
    fields = sorted({str(e["loc"][-1]) for e in error.errors()})
    return JSONResponse({"detail": {"code": "invalid", "fields": fields}}, 422)


class Site(BaseModel):
    """Who runs the site, for the privacy and terms pages."""

    operator: str
    address: str
    contact: str
    reviewed_on: date | None


@app.get("/api/health")
def health() -> dict[str, bool | str]:
    """For a monitor outside: 503 when the worker stands still, 500 without the database."""
    with db.session() as s:
        working = worker_life.is_alive(s)
    if not working:
        raise AppError(503, "worker_silent")
    return {"ok": True, "version": VERSION.read_text().strip() if VERSION.exists() else "development"}


@app.get("/api/site")
def site() -> Site:
    settings = get_settings()
    return Site(
        operator=settings.operator_name,
        address=settings.operator_address,
        contact=settings.contact_email,
        reviewed_on=settings.legal_reviewed_on,
    )


if (DIST / "index.html").exists():
    app.include_router(pages.router(DIST))  # last, because it answers every address that is left
