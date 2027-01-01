"""The light curve gives exactly what the interface draws."""

import json
from pathlib import Path

from custom_components.tars.layers.curve import light_at

SHARED = json.loads((Path(__file__).resolve().parents[1] / "shared" / "curve.json").read_text(encoding="utf-8"))


def test_is_what_the_interface_calculates() -> None:
    for case in SHARED["cases"]:
        light = light_at(case["plan"], case["skip"], SHARED["curve"], case["minute"], case["mode"], case.get("sunset"))
        assert (light and light._asdict()) == case["light"], case
