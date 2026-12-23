"""The server comes to the same conclusions as the interface, and never relies on it."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from custom_components.tars.takeover.decide import cover, kept_lamps, lamps_in_other_hands, outcome

SHARED = json.loads((Path(__file__).resolve().parents[1] / "shared" / "decisions.json").read_text(encoding="utf-8"))


def _settings(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "rooms": [{"id": room} for room in SHARED["rooms"]],
        "devices": SHARED["devices"] | case["moved"],
        "house": {"skip": case["skip"]},
        "options": {"motion": {"rooms": case["motion"]}, "wake": {"lamps": case["wake"]}},
        **{key: case[key] for key in ("features", "others")},
    }


def test_the_same_answers_as_the_interface() -> None:
    kinds, seen = SHARED["kinds"], Counter()
    for case in SHARED["cases"]:
        settings, found = _settings(case), case["found"]
        assert [cover(settings, each, kinds) for each in found] == case["cover"], case
        assert [outcome(settings, each, kinds) for each in found] == case["outcome"], case
        assert sorted(kept_lamps(settings, found, kinds)) == case["kept"], case
        seen.update(case["cover"])
        seen.update(case["outcome"])
    # a comparison only says something if every answer comes up
    assert (
        min(seen[answer] for answer in ("yes", "off", "skipped", "none", "keep", "replace", "waiting", "changed")) >= 15
    )


def test_a_lamp_never_has_two_masters() -> None:
    """Whatever was decided: until the old one is really switched off, TARS leaves its lamps alone."""
    for case in SHARED["cases"]:
        settings, found = _settings(case), case["found"]
        before = lamps_in_other_hands(settings, found, set())
        for each in found:
            if each["verdict"] in ("clash", "more", "unsure"):
                assert set(each["lamps"]) <= before
        done = {each["id"] for each in found}
        assert not lamps_in_other_hands(settings, found, done)
