"""Serves the built pages (web/dist) next to the API, with the headers that keep other sites and scripts out."""

import mimetypes
from pathlib import Path

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse

from app.core.errors import AppError

POLICY = "; ".join(
    (
        "default-src 'self'",
        "img-src 'self' data:",
        "font-src 'self' data:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)


def router(folder: Path) -> APIRouter:
    """The folder is read once at the start, so a request can only ever get one of its files."""
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    pages = APIRouter(include_in_schema=False)

    @pages.api_route("/{path:path}", methods=["GET", "HEAD"])
    def page(path: str) -> Response:
        if path == "api" or path.startswith("api/") or path.startswith("assets/") and path not in files:
            raise AppError(404, "not_found")
        found = files.get(path)
        if found is None or path == "index.html":  # the pages' own addresses, such as /applications/5
            return FileResponse(files["index.html"], headers={"Content-Security-Policy": POLICY})
        # Vite puts a hash of the content in the names of assets, so they never change.
        keep = "public, max-age=31536000, immutable" if path.startswith("assets/") else "public, max-age=3600"
        kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
        return FileResponse(found, media_type=kind, headers={"Cache-Control": keep, "Content-Security-Policy": POLICY})

    return pages
