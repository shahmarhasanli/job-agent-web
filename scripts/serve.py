"""The API for development, with its database:  uv run python -m scripts.serve

With --made-up-ai it needs no Claude: every CV is read as the same made-up person, to try the pages for free.
"""

import sys
import time

import uvicorn

from scripts import database


def made_up_ai() -> None:
    from app.core import llm
    from tests.fakes import Claude, answer

    cv = Claude()
    wishes = Claude()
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
        return (wishes if "workplaces" in schema["properties"] else cv)(system, content, schema, max_tokens, effort)

    llm._send = send


if __name__ == "__main__":
    database.start()
    if "--made-up-ai" in sys.argv:
        made_up_ai()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8010)
