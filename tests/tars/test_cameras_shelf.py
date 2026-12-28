"""Where photos and videos are: hidden, never public, never outside their folder, and still there when TARS is gone."""

from __future__ import annotations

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
    month = media / ".tars" / "2026-12"
    assert shelf.photo(REPORT, TAKE) == month / f"{STEM}-0.jpg"
    assert shelf.photo(REPORT, TAKE, 4) == month / f"{STEM}-4.jpg"
    assert shelf.video(REPORT, TAKE) == month / f"{STEM}.mp4"
    assert shelf.export("0a1b2c3d") == media / ".tars" / "export" / "0a1b2c3d.zip"


def test_the_local_media_folder_or_else_the_first(tmp_path: Path) -> None:
    public = str(tmp_path / "www")
    folders = {"nas": str(tmp_path / "nas"), "local": str(tmp_path / "here")}
    assert Shelf(folders, public).video(REPORT, TAKE).is_relative_to(tmp_path / "here" / ".tars")
    del folders["local"]
    folders["usb"] = str(tmp_path / "usb")
    assert Shelf(folders, public).video(REPORT, TAKE).is_relative_to(tmp_path / "nas" / ".tars")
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
            (media / ".tars").symlink_to(public / "inside")
    with pytest.raises(ValueError):
        Shelf({"local": str(media)}, str(public))


def test_a_link_made_later_is_noticed(tmp_path: Path, media: Path) -> None:
    (tmp_path / "www").mkdir()
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    (media / ".tars").symlink_to(tmp_path / "www")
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
    assert seen == [[f".tars/2026-12/{STEM}-0.jpg.part"]]
    assert path.read_bytes() == b"picture" and files(media) == [f".tars/2026-12/{STEM}-0.jpg"]


def test_a_write_that_fails_leaves_nothing(shelf: Shelf, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(self: Path, target: Path) -> Path:
        raise OSError("No space left")

    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(OSError, match="No space"):
        shelf.write(shelf.video(REPORT, TAKE), b"video")
    assert files(media) == []


def test_nothing_is_written_elsewhere(shelf: Shelf, media: Path, tmp_path: Path) -> None:
    for path in (tmp_path / "x", media / "x", media / ".tars" / ".." / "x"):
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
    folder = media / ".tars"
    shelf.write(shelf.video(REPORT, TAKE), b"video")
    (folder / "2026-12" / "x.mp4.part").write_bytes(b"half")
    (folder / "y.part").write_bytes(b"half")
    for name in ("old.zip", "old.zip.part", "old-1.mp4"):
        (folder / "export" / name).write_bytes(b"old")
    # none of this is ours to delete
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keep.part").write_bytes(b"keep")
    (folder / "2026-11").symlink_to(outside)
    (media / "theirs.part").write_bytes(b"keep")
    shelf.prepare()
    assert files(folder) == [f"2026-12/{STEM}.mp4"]
    assert files(outside) == ["keep.part"] and (media / "theirs.part").exists()


def test_a_linked_export_folder_is_left_alone(shelf: Shelf, media: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keep.zip").write_bytes(b"keep")
    (media / ".tars" / "export").rmdir()
    (media / ".tars" / "export").symlink_to(outside)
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
    (media / ".tars" / "2026-12" / "x.mp4.part").write_bytes(b"half")
    left = shelf.give_up()
    assert left == media / "TARS recordings" and not (media / ".tars").exists()
    assert files(left) == [f"2026-12/{STEM}.mp4"] and not (left / "export").exists()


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
    (media / ".tars").symlink_to(disk)
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    shelf.prepare()
    shelf.write(shelf.video(REPORT, TAKE), b"video")
    assert shelf.give_up() == media / "TARS recordings" and (media / "TARS recordings").is_symlink()
    assert files(disk) == [f"2026-12/{STEM}.mp4"]


def test_a_linked_folder_without_recordings(tmp_path: Path, media: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    (media / ".tars").symlink_to(disk)
    shelf = Shelf({"local": str(media)}, str(tmp_path / "www"))
    shelf.prepare()
    assert shelf.give_up() is None and disk.is_dir() and list(media.iterdir()) == []
