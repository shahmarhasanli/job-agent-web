from datetime import timedelta
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete

from app.core import db, llm, queue
from app.core.errors import AppError
from app.core.ratelimit import enforce
from app.features.applications import questions, service
from app.features.applications.models import Application
from app.features.applications.render import PdfFailed
from app.features.applications.schemas import (
    Answers,
    ApplicationState,
    Overview,
    Pasted,
    Reminder,
    StageChange,
    VisaChange,
    Words,
)
from app.features.applications.tailor import Draft
from app.features.auth.models import User
from app.features.auth.service import current_user

router = APIRouter(prefix="/api/applications", tags=["applications"])
TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
DAY = timedelta(days=1)


def _not_working(user: User, job_id: int) -> None:
    """The worker would overwrite a change made meanwhile."""
    if queue.waiting(user.id).get(("prepare", job_id)) == "working":
        raise AppError(409, "working")


@router.get("")
def get_overview(user: User = Depends(current_user)) -> Overview:
    return service.overview(user.id)


@router.get("/{job_id}")
def get_application(job_id: int, user: User = Depends(current_user)) -> ApplicationState:
    return service.state(user.id, job_id)


@router.post("/{job_id}/prepare", status_code=202)
def prepare(job_id: int, user: User = Depends(current_user)) -> None:
    """Without AI, or when this month's are used, the documents are the person's CV as it is."""
    enforce("prepare", str(user.id), 30, DAY)
    service.start(user.id, job_id)


@router.put("/{job_id}/draft", status_code=204)
def save_draft(job_id: int, body: Draft, user: User = Depends(current_user)) -> None:
    _not_working(user, job_id)
    stopped = queue.cancel(user.id, "prepare", job_id)  # a later text by the AI must not replace theirs
    with db.owned_session(user.id) as s:
        service.save_draft(s, job_id, body, stopped=stopped)


@router.post("/{job_id}/approve", status_code=204)
def approve(job_id: int, body: Words, user: User = Depends(current_user)) -> None:
    """The person says these words are true, although their profile doesn't mention them."""
    with db.owned_session(user.id) as s:
        row, _ = service.get(s, job_id, change=True)
        row.approved_words = sorted({*row.approved_words, *body.words})[:500]


@router.post("/{job_id}/questions", status_code=204)
def paste_questions(job_id: int, body: Pasted, user: User = Depends(current_user)) -> None:
    _not_working(user, job_id)
    with db.owned_session(user.id) as s:
        service.paste_questions(s, job_id, body.text)


@router.put("/{job_id}/answers", status_code=204)
def save_answers(job_id: int, body: Answers, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        service.save_answers(s, job_id, body.values, body.remember)


@router.post("/{job_id}/answers/ai", status_code=202)
def answer(job_id: int, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        row, _ = service.get(s, job_id, change=True)
        if not questions.still_open(row.questions):
            return
        if llm.this_month(s, user.id, "answers") >= service.ANSWERS_A_MONTH:
            raise AppError(429, "answers_limit")
        row.problem = ""
    queue.add("answers", user.id, job_id)


@router.put("/{job_id}/stage", status_code=204)
def set_stage(job_id: int, body: StageChange, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        service.set_stage(s, job_id, body.stage)


@router.post("/{job_id}/reminder", status_code=204)
def reminder(job_id: int, body: Reminder, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        service.remind(s, job_id, body.action)


@router.post("/{job_id}/visa", status_code=204)
def visa(job_id: int, body: VisaChange, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        service.visa(s, job_id, body.action)


@router.get("/{job_id}/files/{document}.{form}")
def download(
    job_id: int, document: Literal["cv", "letter"], form: Literal["pdf", "docx"], user: User = Depends(current_user)
) -> Response:
    enforce("download", str(user.id), 100, DAY)
    try:
        name, content = service.file(user.id, job_id, document, form)
    except PdfFailed:
        raise AppError(422, "pdf_failed") from None
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    return Response(content, media_type=TYPES[form], headers=headers)


@router.delete("/{job_id}", status_code=204)
def remove(job_id: int, user: User = Depends(current_user)) -> None:
    with db.owned_session(user.id) as s:
        s.execute(delete(Application).where(Application.job_id == job_id))
