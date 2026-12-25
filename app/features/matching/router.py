from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.core import db, queue
from app.core.errors import AppError
from app.core.ratelimit import enforce
from app.features.auth.models import User
from app.features.auth.service import current_user
from app.features.jobs.models import Job
from app.features.matching import service
from app.features.matching.schemas import Matches, MoreJobs

router = APIRouter(prefix="/api/matches", tags=["matches"])


class Mark(BaseModel):
    mark: Literal["", "saved", "hidden"]


def _open_job(job_id: int) -> None:
    with db.session() as s:
        job = s.get(Job, job_id)
        if job is None or job.closed_at is not None:
            raise AppError(404, "job_closed")


def _enqueue(user: User, job_id: int | None) -> None:
    enforce("find-matches", str(user.id), 60, timedelta(days=1))
    with db.session() as s:
        if not service.left_today(s, user.id):
            raise AppError(429, "day_limit")
    queue.add("score", user.id, job_id)


@router.get("")
def get_matches(user: User = Depends(current_user)) -> Matches:
    return service.matches(user.id)


@router.get("/more")
def get_more(page: int = Query(0, ge=0, le=50), user: User = Depends(current_user)) -> MoreJobs:
    return service.more_jobs(user.id, page)


@router.post("/find", status_code=202)
def find(user: User = Depends(current_user)) -> None:
    """Judge the next best jobs, as many as are left today."""
    _enqueue(user, None)


@router.post("/{job_id}/score", status_code=202)
def score(job_id: int, user: User = Depends(current_user)) -> None:
    _open_job(job_id)
    _enqueue(user, job_id)


@router.put("/{job_id}/mark", status_code=204)
def mark(job_id: int, body: Mark, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        if s.get(Job, job_id) is None:
            raise AppError(404, "not_found")
        service.put(s, user.id, job_id, mark=body.mark)
