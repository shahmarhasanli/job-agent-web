"""The API for development, with its database and worker:  uv run python -m scripts.serve

With --made-up-ai it needs no Claude: every CV is read as the same made-up person, to try the pages for free.
"""

import logging
import sys
import threading
import time

import uvicorn

from app.core import db
from scripts import database


def made_up_ai() -> None:
    from app.core import llm
    from tests.fakes import VERDICT, Claude, answer

    cv, wishes, scores = Claude(), Claude(), Claude()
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
