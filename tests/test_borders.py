"""Each part of the code only uses parts below it, so a change never comes back around. See docs/architecture.md."""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import ROOT

FEATURES = ("auth", "jobs", "profile", "guide", "matching", "applications", "account", "admin")  # the lowest first
APP = ROOT / "app"


def used(file: Path) -> Iterator[str]:
    """Every module that a file imports, also inside a function."""
    for node in ast.walk(ast.parse(file.read_text(encoding="utf8"))):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not node.level, f"{file.name} should name the module in full"
            yield from (f"{node.module}.{a.name}" for a in node.names)


def test_every_feature_has_its_place():
    assert {f.name for f in (APP / "features").iterdir() if (f / "__init__.py").exists()} <= set(FEATURES)
    assert all((APP / "features" / name).is_dir() for name in FEATURES)


@pytest.mark.parametrize("name", FEATURES)
def test_a_feature_uses_only_those_below_it(name):
    allowed = FEATURES[: FEATURES.index(name) + 1]
    for file in (APP / "features" / name).rglob("*.py"):
        found = {m.split(".")[2] for m in used(file) if m.startswith("app.features.")}
        assert found <= set(allowed), f"{name}/{file.name} uses {found - set(allowed)}"


def test_the_core_knows_no_feature():
    for file in (APP / "core").rglob("*.py"):
        assert not [m for m in used(file) if m.startswith(("app.features", "app.main", "app.worker"))], file.name


def test_only_one_file_talks_to_the_ai():
    users = {f.relative_to(APP).as_posix() for f in APP.rglob("*.py") if "app.core.shahagent" in used(f)}
    assert users == {"core/llm.py"}
