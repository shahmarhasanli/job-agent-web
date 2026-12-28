"""What the site asks of ShahAgent: each workflow is one AI step without tools that answers with JSON.

The code is the source. `python -m scripts.workflows write` puts each into `workflows/<slug>.json`, in the form that
ShahAgent saves. The site runs the revision in `workflows/revisions.json`, so an edit there can't change it by surprise.
"""

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from functools import cache

from pydantic import BaseModel, ValidationError

from app.core.config import ROOT

FOLDER = ROOT / "workflows"
KEEP_HOURS = 2  # the shortest time ShahAgent can keep a run's texts
MAX_TEXT = 20_000  # the longest instructions ShahAgent accepts
_DATA_TAGS = re.compile(r"</?\s*data\b[^>]*>", re.I)


class Problem(StrEnum):
    PERSON_LIMIT = "person_limit"  # this person used their month
    SITE_LIMIT = "site_limit"  # the site used its month
    UNAVAILABLE = "unavailable"  # not set up, over ShahAgent's limits, busy or offline
    FAILED = "failed"  # this one request gave no usable answer


@dataclass(frozen=True)
class Workflow[T: BaseModel]:
    slug: str
    name: str
    instructions: str
    inputs: dict[str, str]  # name -> what the AI is told it is
    answer: type[T]
    max_tokens: int  # the longest answer, the AI's own thinking included
    seconds: int = 300  # how long the site waits in all, a second try included
    optional: tuple[str, ...] = ()
    urgent: bool = True  # goes before the others when many wait for the AI

    @property
    def full_instructions(self) -> str:
        schema = json.dumps(_plain(self.answer.model_json_schema()), ensure_ascii=False, separators=(",", ":"))
        return (
            f"{self.instructions}\nAnswer with one JSON object and nothing else: no introduction and no code fence. "
            f"Give every field, empty when there is nothing to say. It must fit this JSON Schema:\n{schema}"
        )

    @property
    def prompt(self) -> str:
        return "\n\n".join(f"{label}:\n{{{{input.{name}}}}}" for name, label in self.inputs.items())

    def definition(self) -> dict:
        """The body that ShahAgent's `POST api/v1/ai/workflows` takes. It names no model, so the workspace decides."""
        return {
            "name": self.name,
            "slug": self.slug,
            "description": "Called by the job site. Made from its code: change it there.",
            "isActive": True,
            "inputFields": [
                {"name": name, "type": "string", "required": name not in self.optional, "description": label}
                for name, label in self.inputs.items()
            ],
            "steps": [
                {
                    "key": "answer",
                    "kind": "ai",
                    "name": self.name,
                    "instructions": self.full_instructions,
                    "prompt": self.prompt,
                    "maxOutputTokens": self.max_tokens,
                }
            ],
            "output": "",
            "maxRunSeconds": self.seconds,
            "payloadRetentionHours": KEEP_HOURS,
        }

    def prepare(self, inputs: dict[str, str]) -> dict[str, str]:
        """ShahAgent puts each input between <data> tags, so a text can't bring its own and step out of them."""
        if wrong := (inputs.keys() - self.inputs.keys()) | (self.inputs.keys() - inputs.keys() - set(self.optional)):
            raise ValueError(f"{self.slug} was called with the wrong inputs: {sorted(wrong)}")
        return {name: _DATA_TAGS.sub("", value) for name, value in inputs.items()}

    def read(self, output: object) -> T | None:
        """The answer, also when a model wrapped it in a code fence. None when it doesn't fit."""
        if not isinstance(output, str):
            return None
        try:
            return self.answer.model_validate_json(output[output.find("{") : output.rfind("}") + 1])
        except ValidationError:
            return None  # the error would repeat the person's data in the log


def _plain(schema):
    """Without the titles that Pydantic adds to everything."""
    if isinstance(schema, list):
        return [_plain(v) for v in schema]
    if not isinstance(schema, dict):
        return schema
    return {k: _plain(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}


@cache
def revisions() -> dict[str, int]:
    file = FOLDER / "revisions.json"
    return json.loads(file.read_text(encoding="utf8")) if file.exists() else {}
