"""Where photos and videos are: hidden, never public, never outside their folder, and still there when TARS is gone."""

from __future__ import annotations

import mimetypes
import os
import re
import shutil
from pathlib import Path

import pytest

from custom_components.tars.cameras.book import MOST_PHOTOS
from custom_components.tars.cameras.shelf import Shelf, Space

GB = 1024**3
REPORT = {"id": "20261231-235959-a1b2c3"}
# invented, and plainly so
TAKE = {"key": "a" * 16}
OTHER = {"key": "b" * 16}
STEM = f"{REPORT['id']}-{TAKE['key']}"
# the folder of an earlier start
NAME = ".tars-" + "0" * 16


@pytest.fixture
def media(tmp_path: Path) -> Path:
    (tmp_path / "media").mkdir()
    return tmp_path / "media"


@pytest.fixture
def shelf(tmp_path: Path, media: Path) -> Shelf:
    made = Shelf({"local": str(media)}, str(tmp_path / "www"))
    made.prepare()
    return made


def files(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def test_hidden_in_the_media_folder_in_months(shelf: Shelf, media: Path) -> None:
    assert [each.name for each in media.iterdir()] == [shelf.folder.name]
    month = shelf.folder / "2026-12"
    assert shelf.photo(REPORT, TAKE) == month / f"{STEM}-0"
    assert shelf.photo(REPORT, TAKE, 4) == month / f"{STEM}-4"
    assert shelf.video(REPORT, TAKE) == month / f"{STEM}-video"
    assert shelf.export("0a1b2c3d") == shelf.folder / "export" / "0a1b2c3d"


def test_no_name_says_that_it_is_a_picture_or_a_video(shelf: Shelf) -> None:
    """Home Assistant hands out every file of the media whose name says so, to everybody who is signed in."""
    for path in (shelf.photo(REPORT, TAKE), shelf.video(REPORT, TAKE), shelf.export("0a1b2c3d")):
        # as it is, and the names it has while it is being made
        for ending in ("", ".part", ".own.part", ".own.part.live.part", ".own.part.live.part.tmp", ".recorder.part.rec.part"):
            assert mimetypes.guess_type(f"{path}{ending}", strict=False) == (None, None)


def test_the_name_of_the_folder_can_not_be_guessed(tmp_path: Path) -> None:
    names = set()
    for home in ("one", "two"):
        (tmp_path / home).mkdir()
        shelf = Shelf({"local": str(tmp_path / home)}, str(tmp_path / "www"))
        shelf.prepare()
        assert re.fullmatch(r"\.tars-[0-9a-f]{16}", shelf.folder.name)
        # the next start finds it again
        assert Shelf({"local": str(tmp_path / home)}, str(tmp_path / "www")).folder == shelf.folder
        names.add(shelf.folder.name)
    assert len(names) == 2


def test_only_a_folder_of_ours_is_taken_for_it(tmp_path: Path, media: Path) -> None:
    for name in (".tars", ".tars-x", f"{NAME}0", f"{NAME}\n", "tars-" + "0" * 16):
        (media / name).mkdir()
    assert Shelf({"local": str(media)}, str(tmp_path / "www")).folder.name not in [each.name for each in media.iterdir()]
    (media / NAME).mkdir()
    assert Shelf({"local": str(media)}, str(tmp_path / "www")).folder == media / NAME


def test_the_local_media_folder_or_else_the_first(tmp_path: Path) -> None:
    public = str(tmp_path / "www")
    folders = {"nas": str(tmp_path / "nas"), "local": str(tmp_path / "here")}
    assert Shelf(folders, public).folder.parent == tmp_path / "here"
    del folders["local"]
    folders["usb"] = str(tmp_path / "usb")
    assert Shelf(folders, public).folder.parent == tmp_path / "nas"
    with pytest.raises(ValueError):
        Shelf({}, public)


@pytest.mark.parametrize("media_at", ["www", "www/media", "other/../www"])
def test_never_below_www(tmp_path: Path, media_at: str) -> None:
    (tmp_path / "www" / "media").mkdir(parents=True)
    (tmp_path / "other").mkdir()
    with pytest.raises(ValueError):
        Shelf({"local": str(tmp_path / media_at)}, str(tmp_path / "www"))


@pytest.mark.parametrize("linked", ["media", "folder", "public"])
def test_links_don_t_get_it_below_www(tmp_path: Path, linked: str) -> None:
    public, media = tmp_path / "www", tmp_path / "media"
    if linked == "public":
        media.mkdir()
        public.symlink_to(media)
    else:
        (public / "inside").mkdir(parents=True)
        if linked == "media":
            media.symlink_to(public / "inside")
        else:
            media.mkdir()
            (media / NAME).symlink_to(public / "inside")
    with pytest.raises(ValueError):
        Shelf({"local": str(media)}, str(public))


def test_a_link_made_later_is_noticed(tmp_path: Path, media: Path) -> None:
    (tmp_path / "www").mkdir()
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    shelf.folder.symlink_to(tmp_path / "www")
    with pytest.raises(ValueError):
        shelf.prepare()


def test_www_inside_media_is_fine(tmp_path: Path) -> None:
    Shelf({"local": str(tmp_path)}, str(tmp_path / "www")).prepare()


@pytest.mark.parametrize(
    "report", ["../../secrets", "20261231-235959-a1b2c3/..", "20261231-235959-a1b2c3\n", "", "x" * 22]
)
def test_a_saved_id_never_leads_outside(shelf: Shelf, report: str) -> None:
    for where in (shelf.photo, shelf.video):
        with pytest.raises(ValueError):
            where({"id": report}, TAKE)


@pytest.mark.parametrize("key", ["../../../../etc/pw", "a" * 15 + "/", "A" * 16, "", "0" * 17])
def test_a_saved_key_never_leads_outside(shelf: Shelf, key: str) -> None:
    for where in (shelf.photo, shelf.video):
        with pytest.raises(ValueError):
            where(REPORT, {"key": key})
    with pytest.raises(ValueError):
        shelf.remove(REPORT, [{"key": key}])


@pytest.mark.parametrize("export", ["..", "../x", "a/b", "a.zip", "", "x" * 65])
def test_an_export_never_leads_outside(shelf: Shelf, export: str) -> None:
    with pytest.raises(ValueError):
        shelf.export(export)


@pytest.mark.parametrize("n", [-1, MOST_PHOTOS])
def test_only_five_photos(shelf: Shelf, n: int) -> None:
    with pytest.raises(ValueError):
        shelf.photo(REPORT, TAKE, n)


def test_written_beside_it_first(shelf: Shelf, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = shelf.photo(REPORT, TAKE)
    seen: list[list[str]] = []
    replace = Path.replace

    def watched(self: Path, target: Path) -> Path:
        seen.append(files(media))
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", watched)
    assert shelf.write(path, b"picture") == 7
    assert seen == [[f"{shelf.folder.name}/2026-12/{STEM}-0.part"]]
    assert path.read_bytes() == b"picture" and files(shelf.folder) == [f"2026-12/{STEM}-0"]


def test_a_write_that_fails_leaves_nothing(shelf: Shelf, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(self: Path, target: Path) -> Path:
        raise OSError("No space left")

    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(OSError, match="No space"):
        shelf.write(shelf.video(REPORT, TAKE), b"video")
    assert files(media) == []


def test_nothing_is_written_elsewhere(shelf: Shelf, media: Path, tmp_path: Path) -> None:
    for path in (tmp_path / "x", media / "x", shelf.folder / ".." / "x"):
        with pytest.raises(ValueError):
            shelf.write(path, b"x")
    assert files(tmp_path) == []


def test_removing_takes_only_their_files(shelf: Shelf, media: Path) -> None:
    for take in (TAKE, OTHER):
        shelf.write(shelf.video(REPORT, take), b"video")
        for n in range(MOST_PHOTOS):
            shelf.write(shelf.photo(REPORT, take, n), b"photo")
    Path(f"{shelf.video(REPORT, TAKE)}.part").write_bytes(b"half")
    shelf.remove(REPORT, [TAKE])
    assert len(files(media)) == MOST_PHOTOS + 1 and all(OTHER["key"] in name for name in files(media))
    # once more, and for what never was
    shelf.remove(REPORT, [TAKE])
    shelf.remove({"id": "20250101-000000-000000"}, [TAKE])


def test_a_restart_takes_away_what_was_half_done(shelf: Shelf, media: Path, tmp_path: Path) -> None:
    folder = shelf.folder
    shelf.write(shelf.video(REPORT, TAKE), b"video")
    (folder / "2026-12" / "x-video.own.part").write_bytes(b"half")
    # what the recorder of Home Assistant leaves behind
    (folder / "2026-12" / "x-video.own.part.live.part.tmp").write_bytes(b"half")
    (folder / "y.part").write_bytes(b"half")
    for name in ("old", "old.part", "old-1.part"):
        (folder / "export" / name).write_bytes(b"old")
    # none of this is ours to delete
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keep.part").write_bytes(b"keep")
    (folder / "2026-11").symlink_to(outside)
    (media / "theirs.part").write_bytes(b"keep")
    shelf.prepare()
    assert files(folder) == [f"2026-12/{STEM}-video"]
    assert files(outside) == ["keep.part"] and (media / "theirs.part").exists()


def test_a_linked_export_folder_is_left_alone(shelf: Shelf, media: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keep.zip").write_bytes(b"keep")
    (shelf.folder / "export").rmdir()
    (shelf.folder / "export").symlink_to(outside)
    shelf.prepare()
    assert files(outside) == ["keep.zip"]


@pytest.mark.parametrize(
    ("total", "free", "keep", "low"),
    [
        (100 * GB, 6 * GB, 5 * GB, False),
        (100 * GB, 5 * GB, 5 * GB, False),
        (100 * GB, 5 * GB - 1, 5 * GB, True),
        # a tenth of a small disk
        (16 * GB, 2 * GB, 16 * GB // 10, False),
        (16 * GB, GB, 16 * GB // 10, True),
    ],
)
def test_space(shelf: Shelf, monkeypatch: pytest.MonkeyPatch, total: int, free: int, keep: int, low: bool) -> None:
    usage = shutil._ntuple_diskusage(total, total - free, free)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage)
    assert shelf.space() == Space(total, free, keep, low)


def test_space_before_the_folder_is_there(tmp_path: Path, media: Path) -> None:
    assert Shelf({"local": str(media)}, str(tmp_path / "www")).space().total > 0


# ------------------------------------------------------------------ TARS is removed


def test_recordings_become_visible(shelf: Shelf, media: Path) -> None:
    shelf.write(shelf.video(REPORT, TAKE), b"video")
    shelf.write(shelf.export("abc"), b"zip")
    for n in range(MOST_PHOTOS):
        shelf.write(shelf.photo(REPORT, OTHER, n), b"photo")
    (shelf.folder / "2026-12" / "x-video.own.part").write_bytes(b"half")
    left = shelf.give_up()
    assert left == media / "TARS recordings" and [each.name for each in media.iterdir()] == [left.name]
    # now with an ending, so that every computer knows what it is
    photos = [f"2026-12/{REPORT['id']}-{OTHER['key']}-{n}.jpg" for n in range(MOST_PHOTOS)]
    assert files(left) == [f"2026-12/{STEM}-video.mp4", *photos] and not (left / "export").exists()


def test_a_recording_that_can_not_be_renamed_is_still_visible(
    shelf: Shelf, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf.write(shelf.video(REPORT, TAKE), b"video")

    rename = os.rename

    def refuse(source: Path, target: Path) -> None:
        if Path(source).is_file():
            raise PermissionError
        rename(source, target)

    monkeypatch.setattr("os.rename", refuse)
    assert shelf.give_up() == media / "TARS recordings"
    assert files(media / "TARS recordings") == [f"2026-12/{STEM}-video"]


def test_earlier_ones_are_not_overwritten(shelf: Shelf, media: Path) -> None:
    (media / "TARS recordings").mkdir()
    (media / "TARS recordings 2").write_bytes(b"x")
    shelf.write(shelf.photo(REPORT, TAKE), b"photo")
    assert shelf.give_up() == media / "TARS recordings 3"
    assert files(media / "TARS recordings 3") == [f"2026-12/{STEM}-0.jpg"]


def test_without_recordings_the_folder_goes(shelf: Shelf, media: Path) -> None:
    shelf.write(shelf.export("abc"), b"zip")
    path = shelf.photo(REPORT, TAKE)
    shelf.write(path, b"photo")
    shelf.remove(REPORT, [TAKE])
    assert shelf.give_up() is None and list(media.iterdir()) == []
    # and once more, when there is nothing
    assert shelf.give_up() is None


def test_a_linked_folder(tmp_path: Path, media: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    (media / NAME).symlink_to(disk)
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    shelf.prepare()
    shelf.write(shelf.video(REPORT, TAKE), b"video")
    assert shelf.give_up() == media / "TARS recordings" and (media / "TARS recordings").is_symlink()
    assert files(disk) == [f"2026-12/{STEM}-video.mp4"]


def test_a_linked_folder_without_recordings(tmp_path: Path, media: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    (media / NAME).symlink_to(disk)
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    shelf.prepare()
    assert shelf.give_up() is None and disk.is_dir() and list(media.iterdir()) == []
