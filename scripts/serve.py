"""The API for development, with its database and worker:  uv run python -m scripts.serve

With --made-up-ai it needs no ShahAgent: every CV is read as the same made-up person, to try the pages for free. A CV
with the letter ə becomes another one, whose lines aren't in English.
"""

import itertools
import logging
import re
import sys
import threading
import time

import httpx
import uvicorn

from app.core import db
from scripts import database


def made_up_application(listed: str, title: str, company: str) -> dict:
    """Uses the numbers that the facts have in this request."""
    facts = {text: int(n) for n, text in re.findall(r"\[(\d+)\] \w+[^:\n]*: ([^(\n]*?)(?: \(.*\))?$", listed, re.M)}
    if "Chief Accountant" in facts:
        return {
            "headline_id": facts["Chief Accountant"],
            "summary": "Chief Accountant in Baku, with experience in payroll and VAT returns.",
            "skill_ids": [n for text, n in facts.items() if text == "1C, Excel"],
            "bullets": [{"fact_id": facts[t], "text": t} for t in ("Prepare monthly VAT returns",) if t in facts],
            "letter": f"I am applying for the {title} role at {company}.\n\nAt Xəzər Mebel MMC I calculate payroll for "
            "35 employees and prepare monthly VAT returns.\n\nI would be glad to talk about how I can help.",
        }
    bullets = {
        "Built a support assistant used by 40 teams": "Built a support assistant that 40 teams use, with Python and FastAPI",
        "Cut answer time from 9 to 2 seconds": "Cut answer time from 9 to 2 seconds",
        "Wrote import jobs for 12 sources": "Wrote import jobs for 12 data sources",
    }
    return {
        "headline_id": facts.get("AI Engineer", 0),
        "summary": "Engineer who ships search and assistants with Python.",
        "skill_ids": [n for text, n in facts.items() if text == "Python, C#"],
        "bullets": [{"fact_id": facts[old], "text": new} for old, new in bullets.items() if old in facts],
        "letter": f"I am applying for the {title} role at {company}.\n\nAt Nordlys AS I built a support assistant "
        "that 40 teams use. I also know Kafka.\n\nI would be glad to talk about how I can help.",
    }


def made_up_ai() -> None:
    from pydantic import SecretStr

    from app.core import shahagent
    from app.core.config import get_settings
    from tests.fakes import AZ_IN_ENGLISH, VERDICT, Ai, answer, az_answer

    scores = itertools.cycle((91, 84, 78, 73, 66, 58, 45))

    def reply(workflow: str, given: dict) -> dict:
        time.sleep(4)  # long enough to see the waiting screen
        if workflow == "read-cv":
            return az_answer() if "ə" in given["cv"] else answer()
        if workflow == "score-job":
            return VERDICT | {"score": next(scores)}
        if workflow == "write-application":
            return made_up_application(given["facts"], *re.match(r"Title: (.*)\nCompany: (.*)", given["job"]).groups())
        if workflow == "answer-questions":
            values = ["I ran Kafka at Nordlys AS."]
            return {"answers": [{"number": 1, "values": values, "sources": ["1", "2", "3"]}]}
        return {
            "titles": ["AI Engineer"],
            "skills": ["Python"],
            "regions": ["home", "europe"],
            "workplaces": ["remote"],
            "salary": "4000 EUR a month",
            "not_covered": ["no banks"],
        }

    ai = Ai(time)
    ai.answers, ai.english = [reply], AZ_IN_ENGLISH
    client = httpx.Client(base_url="https://shahagent.test", transport=httpx.MockTransport(ai))
    shahagent.client = lambda: client
    get_settings().shahagent_key = SecretStr("made-up")


if __name__ == "__main__":
    database.start()
    if "--made-up-ai" in sys.argv:
        made_up_ai()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from app import worker

    db.migrate()
    worker.start(threading.Event())  # in this process, so it ends with it; on a server it runs by itself
    uvicorn.run("app.main:app", host="127.0.0.1", port=8010)
