"""https://docs.greenhouse.io/job-board.html (public, no key)"""

from urllib.parse import quote

from app.features.jobs.sources.base import FetchedJob, get_json, html_to_text, parse_time, workplace_from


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
