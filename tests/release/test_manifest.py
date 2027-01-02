"""Home Assistant wants every other integration named that the code uses. Its own check only runs on GitHub."""

from __future__ import annotations

import ast
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "custom_components" / "tars"
# what hassfest doesn't ask for: these are always there. A file named like an integration is a part made for it, as backup.py.
ALWAYS = {"light", "persistent_notification", "sensor", "switch"}


def used() -> dict[str, str]:
    """Each integration the code imports, and a file that does."""
    found: dict[str, str] = {}
    for file in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [f"{node.module}.{each.name}" for each in node.names]
            elif isinstance(node, ast.Import):
                names = [each.name for each in node.names]
            else:
                continue
            for name in names:
                if name.startswith("homeassistant.components."):
                    found.setdefault(name.split(".")[2], file.name)
    return found


def test_every_integration_that_is_used_is_named():
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    named = {*manifest["dependencies"], *manifest["after_dependencies"]}
    assert {"camera", "ffmpeg", "reolink"} <= set(used())
    assert not {name: file for name, file in used().items() if name not in named | ALWAYS and file != f"{name}.py"}
    assert manifest["after_dependencies"] == sorted(manifest["after_dependencies"])


def test_the_settings_of_this_version_are_kept_for_later_ones():
    """Every later version has to be able to read them: tests/tars/test_published.py. `tools/release/keep.py` writes them."""
    version = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert (SOURCE.parents[1] / "tests" / "tars" / "published" / f"settings-{version}.json").is_file()
