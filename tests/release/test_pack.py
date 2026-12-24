"""What gets installed is complete, and holds nothing else."""

from __future__ import annotations

import importlib.util
import json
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


def test_it_refuses_without_the_interface(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "SOURCE", tmp_path)
    with pytest.raises(SystemExit, match="Build the interface first"):
        pack.pack(tmp_path / "tars.zip")


def test_the_marketplace_finds_the_zip():
    told = json.loads((REPO / "hacs.json").read_text(encoding="utf-8"))
    assert (told["zip_release"], told["filename"]) == (True, "tars.zip")
