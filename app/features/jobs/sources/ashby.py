"""https://developers.ashbyhq.com/docs/public-job-posting-api (public, no key)"""

from urllib.parse import quote

from app.features.jobs.sources.base import FetchedJob, get_json, parse_time

WORKPLACES = {"Remote": "remote", "Hybrid": "hybrid", "OnSite": "onsite"}


def fetch(board: str, name: str) -> list[FetchedJob]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{quote(board, safe='')}"
    data = get_json(url, {"includeCompensation": "true"})
    jobs = []
    for item in data["jobs"]:
        if not item.get("isListed", True):
            continue
        places = [item.get("location"), *(p.get("location") for p in item.get("secondaryLocations") or [])]
        workplace = WORKPLACES.get(item.get("workplaceType") or "", "")
        jobs.append(
            FetchedJob(
                external_id=item["id"],
                url=item["jobUrl"],
                title=item["title"],
                company=name,
                location="; ".join(p for p in places if p),
                workplace=workplace or ("remote" if item.get("isRemote") else ""),
                salary=(item.get("compensation") or {}).get("compensationTierSummary") or "",
                description=(item.get("descriptionPlain") or "").strip(),
                posted_at=parse_time(item.get("publishedAt")),
            )
        )
    return jobs
