"""A made-up CV and a Claude that answers from a script."""

import json
from io import BytesIO
from types import SimpleNamespace

from docx import Document
from fpdf import FPDF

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
