#!/usr/bin/env python3
"""Pack what gets installed: the integration with its built interface, as tars.zip.

    cd frontend && npm ci && npm run build && cd ..
    python3 tools/release/pack.py [where]          default: .local/release/tars.zip

The repository does not hold the built interface, so an installation always comes from the zip of a release (hacs.json).
The same files make the same zip, whenever and wherever it is packed.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "custom_components" / "tars"
# without these there would be an integration that shows nothing
BUILT = ("www/tars.js", "guests/page/index", "guests/page/app", "guests/page/start")
NEVER = ("__pycache__", ".DS_Store")
WHEN = (2026, 1, 1, 0, 0, 0)


def files() -> list[Path]:
    found = sorted(path for path in SOURCE.rglob("*") if path.is_file())
    return [path for path in found if not any(part in NEVER or part.startswith("._") for part in path.parts)]


def pack(target: Path) -> list[str]:
    """Returns the names in the zip. They are those inside of custom_components/tars, as the Marketplace expects it."""
    if missing := [name for name in BUILT if not (SOURCE / name).is_file()]:
        raise SystemExit(f"Build the interface first, there is no {', '.join(missing)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    names = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as packed:
        for path in files():
            entry = zipfile.ZipInfo(path.relative_to(SOURCE).as_posix(), WHEN)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            packed.writestr(entry, path.read_bytes())
            names.append(entry.filename)
    return names


if __name__ == "__main__":
    zip_file = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / ".local" / "release" / "tars.zip"
    count = len(pack(zip_file))
    version = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))["version"]
    print(f"TARS {version}: {count} files, {zip_file.stat().st_size // 1024} kB in {zip_file}")
