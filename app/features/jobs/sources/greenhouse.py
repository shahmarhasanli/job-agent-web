"""https://docs.greenhouse.io/job-board.html (public, no key)"""

from dataclasses import dataclass
from urllib.parse import quote

from app.features.jobs.sources.base import FetchedJob, get_json, html_to_text, parse_time, workplace_from

# The profile and the prepared files answer these.
STANDARD_FIELDS = {"first_name", "last_name", "email", "phone", "resume", "cover_letter"}
KINDS = {"multi_value_single_select": "single", "multi_value_multi_select": "multi", "input_file": "file"}


@dataclass
class Question:
    key: str
    label: str
    required: bool
    kind: str  # text, single, multi or file
    options: list[str]


def fetch_questions(board: str, job_id: str) -> list[Question]:
    """The application form's own questions. Separate demographic and legal sections are not included."""
    url = f"https://boards-api.greenhouse.io/v1/boards/{quote(board, safe='')}/jobs/{quote(job_id, safe='')}"
    questions = []
    for item in get_json(url, {"questions": "true"}).get("questions") or []:
        field = item["fields"][0]
        if field["name"] in STANDARD_FIELDS:
            continue
        options = [str(v["label"]).strip() for v in field.get("values") or []]
        kind = KINDS.get(field["type"], "text")
        questions.append(Question(field["name"], item["label"], bool(item["required"]), kind, options))
    return questions


def fetch(board: str, name: str) -> list[FetchedJob]:
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(board, safe='')}/jobs", {"content": "true"})
    jobs = []
    for item in data["jobs"]:
        location = (item.get("location") or {}).get("name") or ""
        jobs.append(
            FetchedJob(
                external_id=str(item["id"]),
                url=item["absolute_url"],
                title=item["title"],
                company=name,
                location=location,
                workplace=workplace_from(location),
                description=html_to_text(item.get("content") or "", escaped=True),
                posted_at=parse_time(item.get("first_published")),
            )
        )
    return jobs
