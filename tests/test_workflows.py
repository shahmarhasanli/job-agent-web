"""The workflow files, and the script that compares them with the workspace. Nothing here reaches ShahAgent."""

import json
import re

import httpx
import pytest

from app.core import shahagent, workflows
from app.core.workflows import FOLDER, MAX_TEXT
from scripts import workflows as script

WORKFLOWS = script.WORKFLOWS


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda w: w.slug)
def test_the_files_match_the_code_and_shahagents_limits(workflow):
    file = FOLDER / f"{workflow.slug}.json"
    assert file.read_text(encoding="utf8") == script.text(workflow.definition()), "Run: scripts.workflows write"
    (step,) = workflow.definition()["steps"]
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", workflow.slug)
    assert len(step["instructions"]) <= MAX_TEXT and "{{" not in step["instructions"]
    assert 256 <= step["maxOutputTokens"] <= 32_000 and 30 <= workflow.seconds <= 3600
    assert set(re.findall(r"\{\{input\.(\w+)\}\}", step["prompt"])) == set(workflow.inputs)
    # No tools while it reads strangers' texts, and no model, so the workspace decides.
    assert not {"toolIds", "modelId", "chatProvider"} & step.keys()
    assert workflow.definition()["payloadRetentionHours"] == 2


def test_wrong_inputs_are_noticed():
    with pytest.raises(ValueError, match="words"):
        script.UNDERSTAND_WISHES.prepare({"settings": "x"})
    with pytest.raises(ValueError, match="extra"):
        script.UNDERSTAND_WISHES.prepare({"settings": "x", "words": "y", "extra": "z"})
    assert script.WRITE_APPLICATION.prepare({"facts": "a", "job": "b"}) == {"facts": "a", "job": "b"}


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    """A workspace with all five workflows at revision 3."""
    found = {}
    for w in WORKFLOWS:
        properties = {name: {"type": "string"} for name in w.inputs}
        required = [name for name in w.inputs if name not in w.optional]
        schema = {"type": "object", "properties": properties, "required": required}
        found[w.slug] = {"slug": w.slug, "inputSchema": schema, "revision": 3, "currentRevision": 3}

    def respond(request: httpx.Request) -> httpx.Response:
        slug = request.url.path.split("/")[-1]
        known = slug in found and int(request.url.params.get("revision", 1)) <= 3
        return httpx.Response(200, json=found[slug]) if known else httpx.Response(404)

    client = httpx.Client(base_url="https://shahagent.test", transport=httpx.MockTransport(respond))
    monkeypatch.setattr(shahagent, "client", lambda: client)
    monkeypatch.setattr(workflows, "FOLDER", tmp_path)
    monkeypatch.setattr(script, "FOLDER", tmp_path)
    workflows.revisions.cache_clear()
    yield found
    workflows.revisions.cache_clear()


def test_revisions_are_pinned_and_checked(workspace, tmp_path, capsys):
    assert not script.check() and "no revision is pinned" in capsys.readouterr().out
    assert script.pin() and script.check()
    assert json.loads((tmp_path / "revisions.json").read_text()) == {w.slug: 3 for w in WORKFLOWS}
    workspace["read-cv"]["currentRevision"] = 4
    assert script.check() and "revision 4 exists" in capsys.readouterr().out  # an edit there changes nothing here


def test_differences_are_named(workspace, tmp_path, capsys):
    assert script.pin()
    workspace["score-job"]["inputSchema"]["properties"].pop("language")
    del workspace["read-cv"]
    assert not script.check()
    out = capsys.readouterr().out
    assert "WRONG read-cv" in out and "its inputs are candidate, job\n" in out and "ok    understand-wishes" in out
    assert not script.pin()
