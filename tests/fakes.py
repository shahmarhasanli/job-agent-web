"""A made-up CV and an AI that answers from a script."""

import json
import uuid
import zipfile
from datetime import datetime, timedelta
from io import BytesIO

import httpx
from docx import Document
from fpdf import FPDF
from sqlalchemy import update

from app.core import db, files, llm, queue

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


AZ_CV = """Rəşad Məmmədov
rashad@example.com · Bakı, Azərbaycan

Baş mühasib, Xəzər Mebel MMC, mart 2018 – hazırda
• 35 işçinin əmək haqqını hesablayıram
• Hər ay ƏDV bəyannaməsini hazırlayıram
Proqramlar: 1C, Excel

Təhsil: Mühasibat uçotu, bakalavr, Abşeron İqtisad Universiteti, 2014 – 2018
Dillər: Azərbaycan dili, ingilis dili (orta)
"""


def az_answer() -> dict:
    """The CV above, as the AI reads it: in the person's own words."""
    role = {
        "title": "Baş mühasib",
        "organization": "Xəzər Mebel MMC",
        "start": "mart 2018",
        "end": "hazırda",
        "bullets": ["35 işçinin əmək haqqını hesablayıram", "Hər ay ƏDV bəyannaməsini hazırlayıram"],
        "technologies": [],
        "projects": [],
    }
    contacts = {"name": "Rəşad Məmmədov", "email": "rashad@example.com", "location": "Bakı, Azərbaycan"}
    school = {"text": "Mühasibat uçotu, bakalavr", "organization": "Abşeron İqtisad Universiteti"}
    return answer(
        contacts=[{"label": k, "text": v} for k, v in contacts.items()],
        headline="",
        summary="",
        roles=[role],
        skills=[{"label": "Proqramlar", "text": "1C, Excel"}],
        education=[school | {"start": "2014", "end": "2018"}],
        other=[{"label": "Dillər", "text": "Azərbaycan dili, ingilis dili (orta)"}],
        unclear=[],
        titles=["Accountant"],
        search_skills=["1C", "Excel"],
    )


# What the AI makes of each line of that CV, by the person's words. What isn't named stays as it is.
AZ_IN_ENGLISH = {
    "Bakı, Azərbaycan": {"text": "Baku, Azerbaijan"},
    "Baş mühasib": {"text": "Chief Accountant", "start": "March 2018", "end": "Present"},
    "35 işçinin əmək haqqını hesablayıram": {"text": "Calculate payroll for 35 employees"},
    "Hər ay ƏDV bəyannaməsini hazırlayıram": {"text": "Prepare monthly VAT returns"},
    "1C, Excel": {"label": "Software"},
    "Mühasibat uçotu, bakalavr": {"text": "Bachelor's degree in Accounting"},
    "Azərbaycan dili, ingilis dili (orta)": {
        "label": "Languages",
        "text": "Azerbaijani, English (intermediate)",
    },
}


def translated(lines: str, english: dict[str, dict]) -> dict:
    """The AI's answer for lines as `english.translate` sends them."""
    given = [json.loads(line) for line in lines.splitlines()]
    empty = {"text": "", "label": "", "start": "", "end": ""}
    found = [empty | g | english[g["text"]] for g in given if g.get("text") in english]
    return {"lines": [{k: g[k] for k in ("line", *empty)} for g in found]}


SEARCH = {"titles": ["AI Engineer"], "skills": ["Python", "FastAPI"], "regions": ["europe"], "workplaces": ["remote"]}
VERDICT = {
    "summary": "You have done this work before.",
    "strengths": ["You built assistants with Python"],
    "gaps": ["Kubernetes"],
    "concerns": [],
    "can_apply": "yes",
    "score": 82,
}


OFF = 401  # what ShahAgent answers without a valid key
LOST = httpx.ReadTimeout("no answer")
OFFLINE = httpx.ConnectError("no connection")
NEVER = "never"  # an answer that doesn't come
REFUSAL = "I can't help with that."


def failed(error: str, tokens: int = 0) -> dict:
    """A run that failed, as ShahAgent reports it."""
    return {"status": "failed", "error": error, "usage": {"totalTokens": tokens}}


class Clock:
    """Stands in for `time` in llm.py, so tests never wait."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Ai:
    """Stands in for ShahAgent's public API and the workflows behind it.

    `answers` are used in turn, one for each new run; the last one repeats. An answer is a dict (the JSON the AI
    writes), a text, a function of the workflow and its inputs that returns one of those, or the result of `failed`.
    `trouble` comes before that, one for each request: an HTTP status, an httpx.Response, or an error to raise.
    """

    def __init__(self, clock: Clock) -> None:
        self.answers: list = [answer()]
        self.english: dict[str, dict] | None = {}  # translations by the person's words. None: use `answers`
        self.trouble: list = []
        self.asked: list[dict] = []  # the inputs of each run, with its workflow
        self.requests: list[httpx.Request] = []
        self.tokens: int | None = 3000
        self.seconds = 0.0  # how long a run takes
        self.queued = False  # no run begins
        self.runs: dict[str, dict] = {}  # by Idempotency-Key
        self.clock = clock

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.trouble:
            trouble = self.trouble.pop(0)
            if isinstance(trouble, httpx.Response):
                return trouble
            if isinstance(trouble, int):
                return self._refuse(trouble)
            if trouble is LOST:
                self._start(request)  # it did arrive
            raise trouble
        if self.answers == [OFF]:
            return self._refuse(OFF)
        run = self._start(request)
        left, wait = run["ends"] - self.clock.monotonic(), json.loads(request.content)["wait"]
        if run["status"] == "running" and left <= wait:
            self.clock.sleep(max(0.0, left))
            run["status"] = "ended"
        elif run["status"] != "ended":
            self.clock.sleep(wait)
            return httpx.Response(202, json=self._shown(run))
        return httpx.Response(200, json=self._shown(run))

    def _refuse(self, status: int) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": "API_KEY_INVALID", "message": "SECRET"}})

    def _start(self, request: httpx.Request) -> dict:
        key = request.headers["Idempotency-Key"]
        if key not in self.runs:
            body, slug = json.loads(request.content), request.url.path.split("/")[-2]
            self.asked.append({"workflow": slug, **body["input"]})
            if slug == "translate-lines" and self.english is not None:
                reply = translated(body["input"]["lines"], self.english)
            else:
                reply = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if callable(reply):
                reply = reply(slug, body["input"])
            result = {"status": "completed", "output": reply if isinstance(reply, str) else json.dumps(reply)}
            if self.tokens is not None:
                result["usage"] = {"totalTokens": self.tokens}
            if isinstance(reply, dict) and reply.get("status") == "failed":
                result = reply
            ends = self.clock.monotonic() + (float("inf") if reply == NEVER else self.seconds)
            status = "queued" if self.queued else "running"
            run = {"id": str(uuid.uuid4()), "status": status, "ends": ends, "result": result}
            self.runs[key] = run
        return self.runs[key]

    def _shown(self, run: dict) -> dict:
        return {"id": run["id"], "status": run["status"]} | (run["result"] if run["status"] == "ended" else {})


def time_passes(**span) -> None:
    """For work that waits for the AI: as if so much time went by. A minute when nothing is said."""
    ago = timedelta(**span or {"minutes": 1.1})
    with db.session() as s:
        s.execute(update(queue.Task).values(due_at=queue.Task.due_at - ago, created_at=queue.Task.created_at - ago))
        s.execute(update(queue.Task).values(alive_at=queue.Task.alive_at - ago))
        if outage := s.get(llm.SiteSetting, llm.OUTAGE_KEY):
            outage.value = (datetime.fromisoformat(outage.value) - ago).isoformat()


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
    """What the AI returns when it writes an application from the made-up CV. `facts` in the order the AI got them."""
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
