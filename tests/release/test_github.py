"""What GitHub runs and shows. It can only be tried there, so at least its shape is checked here."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((REPO / ".github" / "workflows").glob("*.yml"))
FORMS = [path for path in sorted((REPO / ".github" / "ISSUE_TEMPLATE").glob("*.yml")) if path.name != "config.yml"]


def read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_a_workflow_only_uses_what_is_pinned_and_may_only_do_what_it_needs(path):
    told = read(path)
    # YAML reads the key `on` as true
    assert "pull_request_target" not in told[True]
    assert told["permissions"] == {"contents": "read"}
    for name, job in told["jobs"].items():
        for used in [job.get("uses"), *(step.get("uses") for step in job.get("steps", ()))]:
            assert used is None or used.startswith("./") or re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", used), used
        assert "uses" in job or job["timeout-minutes"], name
        # only what makes a release may write
        assert "permissions" not in job or (path.stem, name) == ("release", "draft")
        for step in job.get("steps", ()):
            # what somebody else wrote never becomes part of a command
            assert "${{" not in step.get("run", ""), step
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False


@pytest.mark.parametrize("path", FORMS, ids=lambda path: path.stem)
def test_a_form_is_one_github_can_show(path):
    told = read(path)
    assert {"name", "description", "body"} <= set(told)
    asked = [part for part in told["body"] if part["type"] != "markdown"]
    assert {part["type"] for part in asked} <= {"input", "textarea", "dropdown", "checkboxes"}
    assert len({part["id"] for part in asked}) == len(asked)
    for part in asked:
        # in both languages, and each one by itself
        assert part["attributes"]["label"].count(" / ") == 1
    assert len({part["attributes"]["label"] for part in asked}) == len(asked)
    # the first thing somebody reads: this is public
    assert "können alle lesen" in told["body"][0]["attributes"]["value"]


def test_the_links_lead_to_these_forms():
    page = (REPO / "frontend" / "src" / "setup" / "help.ts").read_text(encoding="utf-8")
    template = re.search(r"/issues/new\?template=([\w.]+)", page).group(1)
    assert template in {path.name for path in FORMS}
    private = read(REPO / ".github" / "ISSUE_TEMPLATE" / "config.yml")["contact_links"][0]["url"]
    assert private in (REPO / "SECURITY.md").read_text(encoding="utf-8")
