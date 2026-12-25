"""https://github.com/lever/postings-api (public, no key)"""

from datetime import UTC, datetime
from urllib.parse import quote

from app.features.jobs.sources.base import FetchedJob, get_json, html_to_text

EU = "eu/"  # a board on Lever's EU servers is stored as "eu/<name>"
WORKPLACES = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}


def _salary(item: dict) -> str:
    pay = item.get("salaryRange") or {}
    amounts = [f"{pay[k]:,}" for k in ("min", "max") if pay.get(k)]
    if not amounts:
        return ""
    interval = (pay.get("interval") or "").replace("-", " ")
    return " ".join(p for p in (" - ".join(amounts), pay.get("currency") or "", interval) if p)


def _description(item: dict) -> str:
    parts = [item.get("descriptionPlain") or ""]
    parts += [f"{part.get('text', '')}\n{html_to_text(part.get('content') or '')}" for part in item.get("lists") or []]
    parts.append(item.get("additionalPlain") or "")
    return "\n\n".join(p.strip() for p in parts if p.strip())


def fetch(board: str, name: str) -> list[FetchedJob]:
    host = "api.eu.lever.co" if board.startswith(EU) else "api.lever.co"
    data = get_json(f"https://{host}/v0/postings/{quote(board.removeprefix(EU), safe='')}", {"mode": "json"})
    jobs = []
    for item in data:
        categories = item.get("categories") or {}
        places = categories.get("allLocations") or [categories.get("location") or ""]
        created = item.get("createdAt")
        jobs.append(
            FetchedJob(
                external_id=item["id"],
                url=item["hostedUrl"],
                title=item["text"],
                company=name,
                location="; ".join(p for p in places if p),
                workplace=WORKPLACES.get((item.get("workplaceType") or "").lower(), ""),
                salary=_salary(item),
                description=_description(item),
                posted_at=datetime.fromtimestamp(created / 1000, UTC) if created else None,
            )
        )
    return jobs
