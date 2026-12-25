"""The API for development, with its database and worker:  uv run python -m scripts.serve

With --made-up-ai it needs no Claude: every CV is read as the same made-up person, to try the pages for free.
"""

import logging
import re
import sys
import threading
import time

import uvicorn

from app.core import db
from scripts import database


def made_up_application(system: str, title: str, company: str) -> dict:
    """Uses the numbers that the facts have in this request."""
    facts = {text: int(n) for n, text in re.findall(r"\[(\d+)\] \w+[^:\n]*: ([^(\n]*?)(?: \(.*\))?$", system, re.M)}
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
    from app.core import llm
    from tests.fakes import VERDICT, Claude, answer

    cv, wishes, scores, write, form = (Claude() for _ in range(5))
    form.answers = [{"answers": [{"number": 1, "values": ["I ran Kafka at Nordlys AS."], "sources": ["1", "2", "3"]}]}]
    scores.answers = [VERDICT | {"score": n} for n in (91, 84, 78, 73, 66, 58, 45)]
    cv.answers = [answer()]
    wishes.answers = [
        {
            "titles": ["AI Engineer"],
            "skills": ["Python"],
            "regions": ["home", "europe"],
            "workplaces": ["remote"],
            "salary": "4000 EUR a month",
            "not_covered": ["no banks"],
        }
    ]

    def send(system, content, schema, max_tokens, effort):
        time.sleep(4)  # long enough to see the waiting screen
        fields = schema["properties"]
        if "letter" in fields:
            job = re.match(r"Title: (.*)\nCompany: (.*)", content[0]["text"])
            write.answers = [made_up_application(system, *job.groups())]
            fake = write
        elif "answers" in fields:
            fake = form
        else:
            fake = scores if "score" in fields else wishes if "workplaces" in fields else cv
        return fake(system, content, schema, max_tokens, effort)

    llm._send = send


if __name__ == "__main__":
    database.start()
    if "--made-up-ai" in sys.argv:
        made_up_ai()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from app import worker

    db.migrate()
    worker.start(threading.Event())  # in this process, so it ends with it; on a server it runs by itself
    uvicorn.run("app.main:app", host="127.0.0.1", port=8010)
