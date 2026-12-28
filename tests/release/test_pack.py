"""What gets installed is complete, and holds nothing else."""

from __future__ import annotations

import importlib.util
import json
import re
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("pack", REPO / "tools" / "release" / "pack.py")
pack = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pack)

needs_the_interface = pytest.mark.skipif(
    not all((pack.SOURCE / name).is_file() for name in pack.BUILT), reason="the interface is not built"
)


@needs_the_interface
def test_the_zip_is_the_integration(tmp_path):
    first, second = tmp_path / "a.zip", tmp_path / "b.zip"
    names = pack.pack(first)
    pack.pack(second)
    assert first.read_bytes() == second.read_bytes()
    assert {"manifest.json", "__init__.py", "services.yaml", "translations/de.json", *pack.BUILT} <= set(names)
    assert not [name for name in names if "__pycache__" in name or name.startswith("/") or ".." in name]
    with zipfile.ZipFile(first) as packed:
        assert packed.testzip() is None
        assert json.loads(packed.read("manifest.json"))["domain"] == "tars"


def test_the_logo_is_what_home_assistant_and_the_marketplace_take():
    """The folder `brand`, see homeassistant/components/brands: only these names, only these sizes."""
    image = pytest.importorskip("PIL.Image")
    found = {}
    for path in (pack.SOURCE / "brand").iterdir():
        with image.open(path) as opened:
            assert (opened.format, opened.mode) == ("PNG", "RGBA"), path.name
            found[path.stem] = opened.size
    assert (found.pop("icon"), found.pop("icon@2x")) == ((256, 256), (512, 512))
    for name in ("logo", "dark_logo"):
        (wide, high), (wider, higher) = found.pop(name), found.pop(f"{name}@2x")
        assert (high, higher) == (256, 512) and wide > high and wider > higher
    assert not found


def test_it_refuses_without_the_interface(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "SOURCE", tmp_path)
    with pytest.raises(SystemExit, match="Build the interface first"):
        pack.pack(tmp_path / "tars.zip")


def test_the_marketplace_finds_the_zip():
    told = json.loads((REPO / "hacs.json").read_text(encoding="utf-8"))
    assert (told["zip_release"], told["filename"]) == (True, "tars.zip")


@pytest.mark.parametrize("page", ["README.md", "docs/readme.de.md"])
def test_the_badges_say_what_is_so(page):
    text, needs = (
        (REPO / page).read_text(encoding="utf-8"),
        json.loads((REPO / "hacs.json").read_text(encoding="utf-8")),
    )
    version = json.loads((pack.SOURCE / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert f"/Version-{version}-" in text and f'alt="Version {version}"' in text
    assert f"/Home_Assistant-{needs['homeassistant']}%2B-" in text and f" {needs['homeassistant']}" in text
    assert "-Apache_2.0-" in text and "Apache License" in (REPO / "LICENSE").read_text(encoding="utf-8")[:200]
    # the button that installs it is there twice, at the top and at the very end
    assert text.count("badges/marketplace_repository.svg") == 2
    assert "badges/marketplace_repository.svg" in text[-400:]
    # a badge that leads to a place on the page finds it
    headings = {
        re.sub(r"[^\w -]", "", line[3:]).lower().replace(" ", "-")
        for line in text.splitlines()
        if line.startswith("## ")
    }
    assert set(re.findall(r'href="#([^"]+)"', text)) <= headings
