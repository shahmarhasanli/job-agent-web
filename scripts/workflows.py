"""The site's six AI workflows in ShahAgent.

uv run python -m scripts.workflows write      make workflows/*.json again, after changing instructions in the code
uv run python -m scripts.workflows check      does the workspace have what the site expects? Runs nothing, costs nothing
uv run python -m scripts.workflows pin        use the workspace's current revisions from now on (workflows/revisions.json)

The public API doesn't show a workflow's instructions, so `check` compares the inputs and the revision only.
"""

import json
import sys

import httpx

from app.core import shahagent
from app.core.config import get_settings
from app.core.workflows import FOLDER, Workflow, revisions
from app.features.applications.questions import ANSWER_QUESTIONS
from app.features.applications.tailor import WRITE_APPLICATION
from app.features.guide.cv_reader import READ_CV
from app.features.guide.wishes import UNDERSTAND_WISHES
from app.features.matching.scoring import SCORE_JOB
from app.features.profile.english import TRANSLATE_LINES

WORKFLOWS: tuple[Workflow, ...] = (
    READ_CV,
    TRANSLATE_LINES,
    UNDERSTAND_WISHES,
    SCORE_JOB,
    WRITE_APPLICATION,
    ANSWER_QUESTIONS,
)


def text(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def write() -> None:
    for workflow in WORKFLOWS:
        (FOLDER / f"{workflow.slug}.json").write_text(text(workflow.definition()), encoding="utf8", newline="\n")


def compare(workflow: Workflow, found: dict, pinned: int | None) -> list[str]:
    schema = found["inputSchema"]
    wrong = []
    if set(schema.get("properties", {})) != set(workflow.inputs):
        wrong.append(f"its inputs are {', '.join(schema.get('properties', {})) or 'none'}")
    if set(schema.get("required", [])) != set(workflow.inputs) - set(workflow.optional):
        wrong.append(f"it requires {', '.join(schema.get('required', [])) or 'nothing'}")
    if pinned is None:
        wrong.append(f"no revision is pinned; the current one is {found['currentRevision']}")
    return wrong


def look(workflow: Workflow, revision: int | None) -> dict | str:
    """The workflow as the workspace has it, or what is wrong."""
    try:
        params = {"revision": revision} if revision else {}
        response = shahagent.client().get(f"/workflows/{workflow.slug}", params=params)
    except httpx.HTTPError as e:
        return f"ShahAgent can't be reached: {type(e).__name__}"
    if response.status_code == 401:
        return "the key isn't valid"
    if response.status_code == 404:
        return "not found: missing, turned off, outside the key's scope, or the pinned revision doesn't exist"
    return response.json() if response.is_success else f"ShahAgent answered {response.status_code}"


def check() -> bool:
    good = True
    for workflow in WORKFLOWS:
        pinned = revisions().get(workflow.slug)
        found = look(workflow, pinned)
        wrong = [found] if isinstance(found, str) else compare(workflow, found, pinned)
        good = good and not wrong
        print(f"{'WRONG' if wrong else 'ok   '} {workflow.slug}" + "".join(f"\n      {w}" for w in wrong))
        if not isinstance(found, str) and pinned and found["currentRevision"] != pinned:
            print(f"      the site uses revision {pinned}; revision {found['currentRevision']} exists")
    return good


def pin() -> bool:
    found = {w.slug: look(w, None) for w in WORKFLOWS}
    wrong = [f"{slug}: {f}" for slug, f in found.items() if isinstance(f, str)]
    if wrong:
        print("Nothing was pinned.\n" + "\n".join(wrong))
        return False
    pins = {slug: f["currentRevision"] for slug, f in found.items()}
    (FOLDER / "revisions.json").write_text(text(pins), encoding="utf8", newline="\n")
    revisions.cache_clear()
    return check()


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command not in ("write", "check", "pin"):
        sys.exit(__doc__)
    if command == "write":
        write()
    elif not get_settings().shahagent_key.get_secret_value():
        sys.exit("JOBWEB_SHAHAGENT_KEY is missing")
    elif not {"check": check, "pin": pin}[command]():
        sys.exit(1)
