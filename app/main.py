from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core import db
from app.core.config import get_settings
from app.features.account.router import router as account
from app.features.applications.router import router as applications
from app.features.auth.google import router as google
from app.features.auth.router import router as auth
from app.features.guide.router import router as guide
from app.features.matching.router import router as matching
from app.features.profile.router import router as profile

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
MAX_BODY = 6_000_000  # a CV and a little more


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not get_settings().production:
        db.migrate()  # in production a separate step does this, with the owner's password
    db.check_role()
    yield


app = FastAPI(
    title="Job agent",
    lifespan=lifespan,
    docs_url=None if get_settings().production else "/api/docs",
    redoc_url=None,
    openapi_url=None if get_settings().production else "/api/openapi.json",
)
for router in (auth, google, account, guide, profile, matching, applications):
    app.include_router(router)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Browsers send Origin with every change that another site starts. The SameSite cookie is the first wall.
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and origin != get_settings().public_url:
        return JSONResponse({"detail": {"code": "wrong_site"}}, 403)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return JSONResponse({"detail": {"code": "file_too_big"}}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
    # Only the names of the fields. The default answer repeats what the person typed.
    fields = sorted({str(e["loc"][-1]) for e in error.errors()})
    return JSONResponse({"detail": {"code": "invalid", "fields": fields}}, 422)


@app.get("/api/health")
def health() -> dict[str, bool]:
    with db.session() as s:
        s.execute(text("SELECT 1"))
    return {"ok": True}
