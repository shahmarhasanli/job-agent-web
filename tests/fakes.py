"""A made-up CV and a Claude that answers from a script."""

import json
import zipfile
from io import BytesIO
from types import SimpleNamespace

import httpx
from docx import Document
from fpdf import FPDF

from app.core import files

CV = """Lina Berg
AI Engineer
lina.berg@example.com · Oslo, Norway

Summary
Engineer who ships search and assistants.

Experience
AI Engineer, Nordlys AS, Mar 2021 – Present
• Built a support assistant used by 40 teams
• Cut answer time from 9 to 2 seconds
Technologies: Python, FastAPI
Developer, Fjord Data, 2017 – 2021
• Wrote import jobs for 12 sources

Skills
Languages: Python, C#
"""


def answer(**changes) -> dict:
    return {
        "is_cv": True,
        "contacts": [
            {"label": "name", "text": "Lina Berg"},
            {"label": "email", "text": "lina.berg@example.com"},
            {"label": "location", "text": "Oslo, Norway"},
        ],
        "headline": "AI Engineer",
        "summary": "Engineer who ships search and assistants.",
        "roles": [
            {
                "title": "AI Engineer",
                "organization": "Nordlys AS",
                "start": "Mar 2021",
                "end": "Present",
                "bullets": ["Built a support assistant used by 40 teams", "Cut answer time from 9 to 2 seconds"],
                "technologies": ["Python", "FastAPI"],
                "projects": [{"title": "", "start": "", "end": "", "bullets": ["dropped"], "technologies": []}],
            },
            {
                "title": "Developer",
                "organization": "Fjord Data",
                "start": "2017",
                "end": "2021",
                "bullets": ["Wrote import jobs for 12 sources"],
                "technologies": [],
                "projects": [],
            },
        ],
        "projects": [],
        "skills": [{"label": "Languages", "text": "Python, C#"}],
        "education": [],
        "other": [],
        "unclear": [{"question": "Do you still work at Nordlys?", "about": "AI Engineer"}],
        "titles": ["AI Engineer", "Machine Learning Engineer"],
        "search_skills": ["Python", "FastAPI"],
    } | changes


SEARCH = {"titles": ["AI Engineer"], "skills": ["Python", "FastAPI"], "regions": ["europe"], "workplaces": ["remote"]}
VERDICT = {
    "summary": "You have done this work before.",
    "strengths": ["You built assistants with Python"],
    "gaps": ["Kubernetes"],
    "concerns": [],
    "can_apply": "yes",
    "score": 82,
}


class Claude:
    """Stands in for llm._send. `answers` are dicts to return, or errors to raise, in turn; the last one repeats."""

    def __init__(self):
        self.answers: list = [answer()]
        self.asked: list[dict] = []
        self.stop_reason = "end_turn"
        self.usage = (1000, 2000)

    def __call__(self, system, content, schema, max_tokens, effort):
        self.asked.append({"system": system, "content": content, "max_tokens": max_tokens})
        reply = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=json.dumps(reply))],
            usage=SimpleNamespace(
                input_tokens=self.usage[0],
                output_tokens=self.usage[1],
                cache_read_input_tokens=None,
                cache_creation_input_tokens=0,
            ),
        )


class Bucket:
    """Stands in for the file storage. `down` makes it unreachable."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.down = False

    def _reach(self) -> None:
        if self.down:
            raise files.Unavailable

    def put(self, name: str, data: bytes) -> None:
        self._reach()
        self.files[name] = data

    def get(self, name: str) -> bytes | None:
        self._reach()
        return self.files.get(name)

    def delete(self, name: str) -> None:
        self._reach()
        self.files.pop(name, None)


def my_data(client) -> dict:
    """The JSON file inside someone's "Download my data"."""
    with zipfile.ZipFile(BytesIO(client.get("/api/account/data").content)) as z:
        return json.loads(z.read("my-data.json"))


def docx(text: str = CV) -> bytes:
    document, out = Document(), BytesIO()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(out)
    return out.getvalue()


def pdf(text: str = CV, pages: int = 1) -> bytes:
    document = FPDF()
    document.set_font("Helvetica", size=11)
    for _ in range(pages):
        document.add_page()
        if text:
            document.multi_cell(0, 6, text.replace("•", "-").replace("–", "-").replace("·", "|"))
    return bytes(document.output())


def greenhouse(*jobs: dict) -> dict:
    base = {
        "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/1",
        "company_name": "Acme",
        "location": {"name": "Remote, Germany"},
        "first_published": "2026-12-01T10:00:00-05:00",
        "content": "&lt;p&gt;Build &amp;amp; run APIs&lt;/p&gt;&lt;ul&gt;&lt;li&gt;C#&lt;/li&gt;&lt;/ul&gt;",
    }
    return {"jobs": [{**base, "id": i, "title": f"Job {i}", **job} for i, job in enumerate(jobs, 1)]}


LEVER = [
    {
        "id": "l-1",
        "text": "Backend Engineer",
        "hostedUrl": "https://jobs.lever.co/beta/l-1",
        "categories": {"location": "Berlin", "allLocations": ["Berlin", "Paris"]},
        "workplaceType": "on-site",
        "createdAt": 1789416167876,
        "descriptionPlain": "About us",
        "lists": [{"text": "You have", "content": "<li>Python</li>"}],
        "additionalPlain": "Benefits",
        "salaryRange": {"min": 50000, "max": 70000, "currency": "EUR", "interval": "per-year-salary"},
    }
]
ASHBY = {
    "jobs": [
        {
            "id": "a-1",
            "title": "AI Engineer",
            "jobUrl": "https://jobs.ashbyhq.com/gamma/a-1",
            "location": "London",
            "secondaryLocations": [{"location": "Lisbon"}],
            "workplaceType": "Remote",
            "isRemote": True,
            "isListed": True,
            "publishedAt": "2026-11-05T02:20:02.702+00:00",
            "descriptionPlain": "Agents",
            "compensation": {"compensationTierSummary": "£80K - £100K"},
        },
        {"id": "a-2", "title": "Secret", "jobUrl": "https://jobs.ashbyhq.com/gamma/a-2", "isListed": False},
    ]
}


class Boards:
    """Answers by host name. An int is returned as that HTTP status."""

    def __init__(self) -> None:
        self.answers: dict[str, object] = {}
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.host)
        answer = self.answers.get(request.url.host, 404)
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json=answer)


def tailored(facts, **changes) -> dict:
    """What Claude returns when it writes an application from the made-up CV. `facts` in the order Claude got them."""
    number = {f.text: n for n, f in enumerate(facts, 1)}
    return {
        "headline_id": number["AI Engineer"],
        "summary": "Engineer who ships assistants.",
        "skill_ids": [number["Python, C#"]],
        "bullets": [
            {"fact_id": number["Cut answer time from 9 to 2 seconds"], "text": "Cut answer time to 2 seconds"},
            {"fact_id": number["Wrote import jobs for 12 sources"], "text": "Wrote 12 import jobs"},
        ],
        "letter": "I am applying for the AI Engineer role at Acme.\n\nI build assistants with Python.",
    } | changes
