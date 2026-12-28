"""Photos and videos on the disk, and how much space there is.

Everything is in one hidden folder of the media folder, so that the media browser does not show it, and never below
`www`, which anybody may fetch. Everything here touches the disk and runs in the executor.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Final, NamedTuple

from .book import MOST_PHOTOS, REPORT_ID, TAKE_KEY, Json

FOLDER: Final = ".tars"
# what the folder is called once TARS is removed, so that somebody finds it
LEFT: Final = "TARS recordings"
EXPORTS: Final = "export"
# half written, renamed when it is whole. Home Assistant and av add endings of their own, and sound may still be in it.
PART: Final = ".part"
RECORDINGS: Final = (".jpg", ".mp4")
EXPORT_ID: Final = re.compile(r"[0-9A-Za-z_-]{1,64}")
# below this no new videos are kept, or a tenth of the disk if that is less
KEEP: Final = 5 * 1024**3


class Space(NamedTuple):
    """The disk the shelf is on, all in bytes."""

    total: int
    free: int
    # what should stay free
    keep: int
    low: bool


class Shelf:
    def __init__(self, media: Mapping[str, str], public: str) -> None:
        """`media`: the media folders of Home Assistant. `public`: the folder whose files anybody may fetch."""
        if not media:
            raise ValueError("There is no folder for media")
        self._base = Path(media.get("local") or next(iter(media.values())))
        self._folder = self._base / FOLDER
        self._public = Path(public)
        self._refuse_public()

    def _refuse_public(self) -> None:
        folder, public = self._folder.resolve(), self._public.resolve()
        for each in (folder, *folder.parents):
            # the same folder may be known under two names, for example where upper case doesn't count
            if each == public or (each.exists() and public.exists() and each.samefile(public)):
                raise ValueError("The folder for media is public, photos and videos must not be in it")

    def prepare(self) -> None:
        """Make the folder and take away what a restart has left half done."""
        self._refuse_public()
        (self._folder / EXPORTS).mkdir(parents=True, exist_ok=True)
        self._clear_leftovers()

    def _clear_leftovers(self) -> None:
        """Exports and half written files. Links to other folders are not followed: what is there is not ours."""
        with os.scandir(self._folder) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    with os.scandir(entry.path) as files:
                        for file in files:
                            # an export does not outlive the run that made it
                            if not file.is_dir(follow_symlinks=False) and (
                                entry.name == EXPORTS or PART in file.name
                            ):
                                os.unlink(file.path)
                elif PART in entry.name:
                    os.unlink(entry.path)

    # ------------------------------------------------------------------ where what is

    def _stem(self, report: Json, take: Json) -> Path:
        name, key = report["id"], take["key"]
        if not REPORT_ID.fullmatch(name) or not TAKE_KEY.fullmatch(key):
            raise ValueError("Not a report of TARS")
        return self._folder / f"{name[:4]}-{name[4:6]}" / f"{name}-{key}"

    def photo(self, report: Json, take: Json, n: int = 0) -> Path:
        stem = self._stem(report, take)
        if not 0 <= n < MOST_PHOTOS:
            raise ValueError("No such photo")
        return stem.with_name(f"{stem.name}-{n:d}.jpg")

    def video(self, report: Json, take: Json) -> Path:
        stem = self._stem(report, take)
        return stem.with_name(f"{stem.name}.mp4")

    def export(self, export: str) -> Path:
        if not EXPORT_ID.fullmatch(export):
            raise ValueError("Not an export of TARS")
        return self._folder / EXPORTS / f"{export}.zip"

    # ------------------------------------------------------------------ files

    def write(self, path: Path, data: bytes) -> int:
        """First beside it, then in one step: nobody ever sees half a file. Returns the bytes."""
        if ".." in path.parts or not path.is_relative_to(self._folder):
            raise ValueError("Not a place on the shelf")
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + PART)
        try:
            part.write_bytes(data)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
        return len(data)

    def remove(self, report: Json, takes: Iterable[Json]) -> None:
        """Photos and videos of these takes, also half written ones."""
        for take in takes:
            paths = [self.video(report, take), *(self.photo(report, take, n) for n in range(MOST_PHOTOS))]
            for path in paths:
                path.unlink(missing_ok=True)
                path.with_name(path.name + PART).unlink(missing_ok=True)

    def space(self) -> Space:
        usage = shutil.disk_usage(self._folder if self._folder.is_dir() else self._base)
        keep = min(KEEP, usage.total // 10)
        return Space(usage.total, usage.free, keep, usage.free < keep)

    # ------------------------------------------------------------------ the end

    def give_up(self) -> Path | None:
        """TARS is removed, and nothing hidden stays.

        Somebody may still need the recordings: the folder becomes visible, and its new place is returned. Without any
        it goes. None: there was nothing to keep.
        """
        if not self._folder.is_dir():
            return None
        self._clear_leftovers()
        exports = self._folder / EXPORTS
        if exports.is_dir() and not exports.is_symlink():
            shutil.rmtree(exports)
        holds = any(
            name.endswith(RECORDINGS) and not name.startswith(".")
            for _, _, names in os.walk(self._folder)
            for name in names
        )
        if not holds:
            # a link is only taken away, not what it points to
            if self._folder.is_symlink():
                self._folder.unlink()
            else:
                shutil.rmtree(self._folder)
            return None
        target, number = self._base / LEFT, 1
        while os.path.lexists(target):
            number += 1
            target = self._base / f"{LEFT} {number}"
        self._folder.rename(target)
        return target
