"""The zip for the police: everything in it, nothing more than is known, and nothing that could do harm on opening."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.tars.cameras import export
from custom_components.tars.cameras.book import Book
from custom_components.tars.cameras.export import Files, Part, file_name, pack

BERLIN = ZoneInfo("Europe/Berlin")


def at(*moment: int, fold: int = 0) -> float:
    return datetime(*moment, tzinfo=BERLIN, fold=fold).timestamp()


T = at(2026, 2, 14, 10, 20)


@pytest.fixture
def disk(tmp_path: Path) -> Path:
    (tmp_path / "disk").mkdir()
    return tmp_path / "disk"


def saved(disk: Path, name: str, data: bytes) -> Path:
    path = disk / name
    path.write_bytes(data)
    return path


def report(
    disk: Path,
    files: dict[str, Files],
    now: float = T,
    place: str = "Hallway",
    cameras: tuple[str, ...] = ("Camera",),
    what: str = "motion",
    why: str = "watch",
    photos: int = 1,
    video: bool = True,
    log: Book | None = None,
):
    log = log or Book(None, BERLIN)
    entity = "" if why in ("asked", "test") else "binary_sensor.hallway"
    chosen = [(f"cam{index}", name) for index, name in enumerate(cameras)]
    made, _ = log.note(what, place, None, "sensor1", entity, why, now, chosen)
    for take in made["takes"]:
        stem = f"{made['id']}-{take['key']}"
        pictures = [saved(disk, f"{stem}-{n}.jpg", f"photo {n} of {take['name']}".encode()) for n in range(photos)]
        for n in range(photos):
            log.photo(take, n, 10)
        movie = saved(disk, f"{stem}.mp4", f"video of {take['name']}".encode()) if video else None
        log.filmed(made, take, 10 if video else 0, now + 60, "own", False)
        files[take["key"]] = Files(pictures, movie)
    return made


def build(tmp_path: Path, reports, files, language: str = "en", **more) -> zipfile.ZipFile:
    values = {"parts": [], "gaps": [], "stretch": None, "by": "Alex", "camera": "", "sound": False} | more
    target = tmp_path / "out" / "export.zip"
    size = pack(target, reports, files, zone=BERLIN, language=language, **values)
    assert size == target.stat().st_size and [path.name for path in target.parent.iterdir()] == ["export.zip"]
    return zipfile.ZipFile(target)


def read(archive: zipfile.ZipFile, name: str) -> str:
    return archive.read(name).decode("utf-8")


def table(archive: zipfile.ZipFile, name: str = "reports.csv") -> list[list[str]]:
    text = read(archive, name)
    assert text.startswith("\ufeff")
    return list(csv.reader(io.StringIO(text[1:], newline=""), delimiter=";"))


def test_everything_in_one_zip(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    made = report(disk, files, cameras=("Camera",))
    with build(tmp_path, [made], files) as archive:
        stem = "001_2026-02-14_10-20-00_Hallway_Camera"
        assert archive.namelist() == [
            f"photos/{stem}.jpg",
            f"videos/{stem}.mp4",
            "report.html",
            "reports.csv",
            "checksums-SHA256.txt",
        ]
        assert archive.testzip() is None
        assert all(entry.compress_type == zipfile.ZIP_STORED for entry in archive.infolist())
        assert archive.read(f"videos/{stem}.mp4") == b"video of Camera"
        assert table(archive) == [
            ["No", "Kind", "Place", "Start", "End", "Reason", "Sensor", "Camera", "Photos", "Video"],
            [
                "1",
                "Movement",
                "Hallway",
                "2026-02-14, 10:20:00 (UTC+01:00)",
                "2026-02-14, 10:20:00 (UTC+01:00)",
                "TARS was watching",
                "binary_sensor.hallway",
                "Camera",
                f"photos/{stem}.jpg",
                f"videos/{stem}.mp4",
            ],
        ]
        page = read(archive, "report.html")
        assert f'<a href="videos/{stem}.mp4">' in page and f'<img src="photos/{stem}.jpg"' in page
        assert "Camera: Camera. 1 report." in page and "by Alex." in page


def test_checksums_fit_every_file(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    made = report(disk, files, cameras=("Camera", "Other"), photos=2)
    with build(tmp_path, [made], files) as archive:
        lines = read(archive, "checksums-SHA256.txt").splitlines()
        sums = dict(reversed(line.split("  ", 1)) for line in lines)
        assert set(sums) == set(archive.namelist()) - {"checksums-SHA256.txt"} and len(sums) == 8
        for name, expected in sums.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == expected


def test_several_cameras_and_several_photos(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    # two that are called the same
    made = report(disk, files, cameras=("Front", "Front"), photos=1)
    other = report(disk, files, T + 100, "Kitchen", cameras=("Hall cam",), photos=3, video=False)
    with build(tmp_path, [other, made], files) as archive:
        names = [name for name in archive.namelist() if "/" in name]
        first, second = "001_2026-02-14_10-20-00_Hallway_Front", "002_2026-02-14_10-21-40_Kitchen_Hall-cam"
        assert names == [
            f"photos/{first}.jpg",
            f"videos/{first}.mp4",
            f"photos/{first}_2.jpg",
            f"videos/{first}_2.mp4",
            f"photos/{second}.jpg",
            f"photos/{second}_p2.jpg",
            f"photos/{second}_p3.jpg",
        ]
        rows = table(archive)
        assert [(row[0], row[7]) for row in rows[1:]] == [("1", "Front"), ("1", "Front"), ("2", "Hall cam")]
        assert rows[3][8] == ", ".join(names[-3:]) and rows[3][9] == ""
        page = read(archive, "report.html")
        assert "Cameras: Front, Hall cam. 2 reports." in page and "No video." in page


def test_the_same_name_never_twice(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    # the second photo of the first camera, and the first one of the second
    made = report(disk, files, cameras=("Front", "Front", "Front 2"), photos=3)
    with build(tmp_path, [made], files) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) and len([name for name in names if name.startswith("photos/")]) == 9


def test_in_german(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    made = report(disk, files, place="Küche", cameras=("Kamera",), what="door")
    with build(tmp_path, [made], files, "de") as archive:
        stem = "001_2026-02-14_10-20-00_Kueche_Kamera"
        assert archive.namelist() == [
            f"Fotos/{stem}.jpg",
            f"Videos/{stem}.mp4",
            "Bericht.html",
            "Meldungen.csv",
            "Pruefsummen-SHA256.txt",
        ]
        row = table(archive, "Meldungen.csv")[1]
        opened = "14.02.2026, 10:20:00 (UTC+01:00)"
        assert row[1:6] == ["Tür geöffnet", "Küche", opened, "noch offen", "TARS hat aufgepasst"]
        page = read(archive, "Bericht.html")
        assert '<html lang="de">' in page and "Bericht der Kameras" in page and "Ortszeit (Europe/Berlin)" in page


@pytest.mark.parametrize(("sound", "language"), [(False, "en"), (True, "en"), (False, "de"), (True, "de")])
def test_it_says_what_it_knows_and_no_more(tmp_path: Path, disk: Path, sound: bool, language: str) -> None:
    with build(tmp_path, [], {}, language, sound=sound) as archive:
        page = read(archive, "Bericht.html" if language == "de" else "report.html")
    said = {
        "en": [
            "by the clock of Home Assistant",
            "A clock in the picture is the one of the camera",
            "as the camera or recorder gave them",
            "have not been changed since this export. It proves nothing about the time before.",
        ],
        "de": [
            "nach der Uhr von Home Assistant",
            "Eine Uhr im Bild ist die der Kamera",
            "wie die Kamera oder der Rekorder sie geliefert hat",
            "seit diesem Export nicht verändert wurden. Über die Zeit davor sagt das nichts.",
        ],
    }[language]
    assert all(sentence in page for sentence in said)
    taken_out = "TARS has taken it out" if language == "en" else "hat TARS ihn entfernt"
    assert (taken_out in page) is not sound


@pytest.mark.parametrize(
    ("why", "kind", "reason"),
    [
        ("empty", "Movement", "Nobody was at home"),
        ("asked", "Recording", "An automation asked for it"),
        ("test", "Recording", "A test"),
    ],
)
def test_why_it_was_recorded(tmp_path: Path, disk: Path, why: str, kind: str, reason: str) -> None:
    files: dict[str, Files] = {}
    made = report(disk, files, why=why)
    with build(tmp_path, [made], files) as archive:
        row = table(archive)[1]
    assert (row[1], row[5]) == (kind, reason)
    assert (row[6] == "") is (why != "empty")


def test_names_can_t_become_markup(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    evil = '<script>alert("x")</script>'
    made = report(disk, files, place=evil, cameras=(f"<img src=x> {evil}",))
    made["entity"] = "<b>sensor"
    with build(tmp_path, [made], files, by="<i>Sam</i> & 'Kim'", camera=evil, stretch=(T, T + 60)) as archive:
        page = read(archive, "report.html")
    for raw in ("<script", "<img src=x", "<b>sensor", "<i>Sam"):
        assert raw not in page
    assert "&lt;script&gt;alert(&quot;x&quot;)" in page and "&lt;i&gt;Sam&lt;/i&gt; &amp; &#x27;Kim&#x27;" in page


@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_names_can_t_become_formulas(tmp_path: Path, disk: Path, start: str) -> None:
    files: dict[str, Files] = {}
    name = f'{start}HYPERLINK("x";1)'
    made = report(disk, files, place=name, cameras=(name,))
    made["entity"] = name
    with build(tmp_path, [made], files) as archive:
        row = table(archive)[1]
    assert row[2] == row[6] == row[7] == f"'{name}"
    assert not any(cell.startswith(export.FORMULA) for cell in row)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Küche Süd", "Kueche-Sued"),
        ("Äußere Öffnung", "Aeussere-Oeffnung"),
        # written with the dots apart, as some computers do
        ("Ku\u0308che", "Kueche"),
        ("Café à côté", "Cafe-a-cote"),
        ("../../etc/passwd", "etc-passwd"),
        ("a\\b/c:d*e?f", "a-b-c-d-e-f"),
        ("Hall–way", "Hall-way"),
        ("..", "Report"),
        ("", "Report"),
        ("Кухня", "Report"),
        ("x" * 100, "x" * 40),
        ("x" * 39 + " yz", "x" * 39),
    ],
)
def test_file_names(name: str, expected: str) -> None:
    assert file_name(name, "Report") == expected


def test_no_name_leads_out_of_the_zip(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    made = report(disk, files, place="../../x", cameras=("/etc/..",))
    empty = report(disk, files, T + 9, "§§", cameras=("..",))
    with build(tmp_path, [made, empty], files) as archive:
        for name in archive.namelist():
            assert re.fullmatch(r"(?:(?:photos|videos)/)?[A-Za-z0-9_.-]+", name) and ".." not in name
        assert "photos/002_2026-02-14_10-20-09_Report_Camera.jpg" in archive.namelist()


def test_what_is_not_there_is_said(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    log = Book(None, BERLIN)
    gone = report(disk, files, log=log)
    log.delete([gone["id"]], T)
    missing = report(disk, files, T + 1000, photos=0, video=False, log=log)
    waiting = report(disk, files, T + 2000, video=False, log=log)
    waiting["takes"][0]["state"] = "waiting"
    none = report(disk, files, T + 3000, cameras=(), log=log)
    # deleted from the disk while the zip is made
    lost = report(disk, files, T + 4000, log=log)
    for path in (files[lost["takes"][0]["key"]].video, *files[lost["takes"][0]["key"]].photos):
        path.unlink()
    with build(tmp_path, [gone, missing, waiting, none, lost], files) as archive:
        page = read(archive, "report.html")
        rows = table(archive)
        # nothing of the deleted one, even though its files were still named
        assert not any("/001_" in name for name in archive.namelist())
    assert "Photos and video have been deleted." in page
    assert "No video: nothing was recorded." in page and "No video yet." in page
    assert "No camera recorded this." in page and page.count("No photo.") == 2
    assert [row[7:] for row in rows[1:]][3] == ["", "", ""] and rows[5][8:] == ["", ""]
    assert len(rows) == 6


def test_the_times_on_the_night_the_clock_goes_back(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    first = report(disk, files, at(2026, 10, 25, 2, 30), "Hallway")
    second = report(disk, files, at(2026, 10, 25, 2, 30, fold=1), "Hallway")
    with build(tmp_path, [second, first], files) as archive:
        rows = table(archive)
        assert "videos/002_2026-10-25_02-30-00_Hallway_Camera.mp4" in archive.namelist()
    assert [row[3] for row in rows[1:]] == [
        "2026-10-25, 02:30:00 (UTC+02:00)",
        "2026-10-25, 02:30:00 (UTC+01:00)",
    ]


def test_the_times_on_the_night_the_clock_goes_forward(tmp_path: Path, disk: Path) -> None:
    files: dict[str, Files] = {}
    first = report(disk, files, at(2026, 3, 29, 1, 59, 59))
    second = report(disk, files, at(2026, 3, 29, 1, 59, 59) + 1)
    with build(tmp_path, [first, second], files) as archive:
        rows = table(archive)
    assert [row[3] for row in rows[1:]] == [
        "2026-03-29, 01:59:59 (UTC+01:00)",
        "2026-03-29, 03:00:00 (UTC+02:00)",
    ]


def test_a_stretch_of_time(tmp_path: Path, disk: Path) -> None:
    parts = [
        Part(T + 600, T + 900, saved(disk, "c", b"third")),
        Part(T, T + 300, saved(disk, "a", b"first")),
        Part(T + 900, T + 1000, disk / "never-came"),
    ]
    with build(
        tmp_path, [], {}, parts=parts, gaps=[(T + 300, T + 600)], stretch=(T, T + 1000), camera="Hall camera"
    ) as archive:
        names = [name for name in archive.namelist() if name.startswith("recording/")]
        assert names == [
            "recording/01_2026-02-14_10-20-00_Hall-camera.mp4",
            "recording/02_2026-02-14_10-30-00_Hall-camera.mp4",
        ]
        assert [archive.read(name) for name in names] == [b"first", b"third"]
        page = read(archive, "report.html")
        assert names[0] in read(archive, "checksums-SHA256.txt")
    assert "Camera: Hall camera." in page and "report." not in page.split("Created")[0]
    items = re.findall(r"<li[^>]*>(.*?)</li>", page)
    assert [item.startswith("No recording") for item in items] == [False, True, False, True]
    assert items[1] == "No recording: 2026-02-14, 10:25:00 (UTC+01:00) to 2026-02-14, 10:30:00 (UTC+01:00)"


def test_videos_are_never_read_at_once(tmp_path: Path, disk: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(export, "CHUNK", 1000)
    reads: list[int] = []
    opened = Path.open

    class Watched:
        def __init__(self, source) -> None:
            self.source = source

        def __getattr__(self, name: str):
            return getattr(self.source, name)

        def __enter__(self):
            return self

        def __exit__(self, *error) -> None:
            self.source.close()

        def read(self, size: int = -1) -> bytes:
            reads.append(size)
            return self.source.read(size)

    video = saved(disk, "big.mp4", bytes(range(256)) * 40)

    def watched(self: Path, *args, **more):
        source = opened(self, *args, **more)
        return Watched(source) if self == video else source

    monkeypatch.setattr(Path, "open", watched)
    with build(tmp_path, [], {}, parts=[Part(T, T + 9, video)], stretch=(T, T + 9), camera="Camera") as archive:
        assert archive.read(archive.namelist()[0]) == bytes(range(256)) * 40
    assert len(reads) == 12 and set(reads) == {1000}


def test_more_than_4_gb_is_possible(tmp_path: Path, disk: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # as if the limit of the old format were tiny
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 100)
    video = saved(disk, "big.mp4", b"x" * 1000)
    with build(tmp_path, [], {}, parts=[Part(T, T + 9, video)], stretch=(T, T + 9), camera="Camera") as archive:
        assert archive.testzip() is None and archive.infolist()[0].file_size == 1000


def test_a_failure_leaves_no_half_zip(tmp_path: Path, disk: Path) -> None:
    folder = disk / "folder"
    folder.mkdir()
    target = tmp_path / "out" / "export.zip"
    with pytest.raises(OSError):
        pack(target, [], {}, [Part(T, T + 9, folder)], [], (T, T + 9), "Alex", "Camera", BERLIN, "en", False)
    assert list(target.parent.iterdir()) == []
