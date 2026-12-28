"""The cameras of TARS in a real test Home Assistant: they film, are attacked, restarted in the middle and removed.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_camera_night.py

Everything is real here but the hallway: the stream, the disk, the web server and the media of Home Assistant. The tests
build on each other, in the order in which they stand here.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
import zipfile

import pytest

av = pytest.importorskip("av")
Image = pytest.importorskip("PIL.Image")

from test_demo_home import wait_for
from test_real_tars import TarsHome

LIST = {"type": "tars/camera/list", "count": 50}
LOCAL = "media-source://media_source/local"
# every command, with something in it that would work for somebody who may
COMMANDS = [
    LIST,
    {"type": "tars/camera/times", "since": 0, "until": 9_000_000_000},
    {"type": "tars/camera/one", "report": "?"},
    {"type": "tars/camera/done", "ids": ["?"], "on": True},
    {"type": "tars/camera/again", "report": "?"},
    {"type": "tars/camera/delete", "ids": ["?"]},
    {"type": "tars/camera/older", "months": 1},
    {"type": "tars/camera/space"},
    {"type": "tars/camera/export", "ids": ["?"]},
    {"type": "tars/camera/test"},
]
KEEPS = ("delete", "older", "space", "export", "test")


class CameraNight(TarsHome):
    name = "camera-night"

    def get(self, path: str, who: str | None = None, method: str = "GET") -> tuple[int, dict, bytes]:
        headers = {"Authorization": f"Bearer {self.login[who]['token']}"} if who else {}
        request = urllib.request.Request(self.login["url"] + path, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def report(self, report: str) -> dict:
        return self.ask({"type": "tars/camera/one", "report": report})[0]

    def record(self) -> str:
        """The action for own automations. Returns the report."""
        before = self.ask(LIST)[0]["reports"]
        self.call("tars.record", {"place": "Front door"})
        reports = self.ask(LIST)[0]["reports"]
        assert len(reports) == len(before) + 1
        return reports[0]["id"]

    def filmed(self, report: str) -> dict:
        """The report, once its video is there."""
        wait_for(lambda: self.report(report)["takes"][0]["state"] == "there", 60)
        return self.report(report)

    @property
    def shelf(self):
        [folder] = (self.folder / "media").glob(".tars-*")
        return folder

    def recordings(self) -> list:
        return sorted(file for file in self.shelf.rglob("*") if file.is_file())


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    instance = CameraNight(tmp_path_factory.mktemp("night"))
    try:
        yield instance
    finally:
        instance.stop()


def kinds(data: bytes) -> list[tuple[str, str]]:
    with av.open(io.BytesIO(data)) as video:
        return [(stream.type, stream.codec_context.name) for stream in video.streams]


def same_as_nothing(home, path: str, who: str | None = None, method: str = "GET") -> None:
    """This address is answered like one that has never been there."""
    got, never = home.get(path, who, method), home.get("/api/never-there", who, method)
    assert got[0] == never[0] == 404 and got[2] == never[2], (path, who, got[0])
    assert {key for key in got[1] if key != "Date"} == {key for key in never[1] if key != "Date"}, path


def test_the_cameras_are_switched_on(home):
    flow = home.request("/api/config/config_entries/flow", {"handler": "tars"})
    home.request(f"/api/config/config_entries/flow/{flow['flow_id']}", {})
    settings = home.suggested()
    [camera] = [each for each in home.ask({"type": "tars/get"})[0]["inventory"]["devices"] if each["kind"] == "camera"]
    assert (camera["entities"]["main"], camera["camera"]["how"]) == ("camera.hallway_camera", "video")
    settings["devices"][camera["id"]] = {"room": "hallway"}
    settings["features"] |= {"guard": True, "camera": True}
    settings["options"]["camera"] |= {"cameras": [{"id": camera["id"], "rooms": []}]}
    assert home.ask({"type": "tars/save", "settings": settings, "revision": 0})[0]["revision"] == 1
    # nothing is there before the start
    assert home.ask(LIST) == ["unknown_command"]
    assert home.ask({"type": "tars/start"}) == [None]
    wait_for(lambda: list((home.folder / "media").glob(".tars-*")))
    assert home.ask(LIST) == [{"reports": [], "more": False}]


def test_it_films_without_sound(home):
    """The camera sends sound, and the settings say that nobody wants it."""
    report = home.filmed(home.record())
    [take] = report["takes"]
    assert (report["place"], report["why"], take["name"]) == ("Front door", "asked", "Camera")
    status, headers, photo = home.get(take["photos"][0])
    assert status == 200 and headers["Content-Type"] == "image/jpeg"
    assert Image.open(io.BytesIO(photo)).format == "JPEG"
    status, headers, video = home.get(take["video"])
    assert (status, headers["Content-Type"], headers["Cache-Control"]) == (200, "video/mp4", "private, no-store")
    assert kinds(video) == [("video", "h264")]
    with av.open(io.BytesIO(video)) as film:
        assert 20 <= film.duration / av.time_base <= 45
    assert len(home.recordings()) == 2 and not any(file.suffix for file in home.recordings())


def test_strangers_and_visitors_get_nothing(home):
    [report] = home.ask(LIST)[0]["reports"]
    [take] = report["takes"]
    signed = [take["photos"][0], take["video"]]
    plain = [address.partition("?")[0] for address in signed]
    for path in plain:
        for who in (None, "visitor"):
            for method in ("GET", "HEAD", "POST", "DELETE", "OPTIONS", "PROPFIND"):
                same_as_nothing(home, path, who, method)
    # an address of somebody else does not help who is signed in, and a changed one helps nobody
    for path in signed:
        same_as_nothing(home, path, "visitor")
        same_as_nothing(home, path[:-3] + "AAA")
        same_as_nothing(home, path, method="POST")
    # commands: the answer is that of one nobody has ever heard of
    junk = [{"type": each["type"], "extra": 1} for each in COMMANDS]
    good = json.loads(json.dumps(COMMANDS).replace('"?"', json.dumps(report["id"])))
    answers = home.ask({"type": "tars/camera/nothing"}, *good, *junk, visitor=True)
    assert set(answers) == {"unknown_command"}
    told = home.listen()[0]
    assert "camera" not in str(told["devices"]) and "Front door" not in str(told)
    with pytest.raises(urllib.error.HTTPError):
        home.request("/api/services/tars/record", {"place": "x"}, token=home.login["visitor"]["token"])
    assert len(home.ask(LIST)[0]["reports"]) == 1 and home.report(report["id"])["takes"][0]["state"] == "there"


def test_the_media_of_home_assistant_are_no_way_around(home):
    """Also not for somebody who has found out every name."""
    (home.folder / "media" / "holiday.jpg").write_bytes(b"holiday")
    [root] = home.ask({"type": "media_source/browse_media", "media_content_id": LOCAL}, visitor=True)
    assert "holiday.jpg" in str(root) and ".tars" not in str(root)
    assert home.get("/media/local/holiday.jpg", "visitor")[0] == 200
    shelf = home.shelf
    folders = [shelf, *(each for each in shelf.rglob("*") if each.is_dir())]
    assert len(folders) == 3
    for folder in folders:
        where = folder.relative_to(home.folder / "media")
        [found] = home.ask({"type": "media_source/browse_media", "media_content_id": f"{LOCAL}/{where}"}, visitor=True)
        assert not [child for child in found["children"] if child["can_play"]], where
    for file in home.recordings():
        name = file.relative_to(home.folder / "media")
        for who in (None, "visitor", "admin"):
            for method in ("GET", "HEAD"):
                assert home.get(f"/media/local/{name}", who, method)[0] in (401, 404), (name, who)
        answers = home.ask(
            {"type": "media_source/browse_media", "media_content_id": f"{LOCAL}/{name}"},
            {"type": "media_source/resolve_media", "media_content_id": f"{LOCAL}/{name}"},
            visitor=True,
        )
        assert all(isinstance(answer, str) for answer in answers), answers


def test_a_chosen_person_may_look_but_not_keep(home):
    [user] = home.ask({"type": "auth/current_user"}, visitor=True)
    [person] = home.ask({"type": "person/create", "name": "Kim", "user_id": user["id"], "device_trackers": []})
    wait_for(lambda: "person.kim" in home.states())
    assert person["user_id"] == user["id"]

    def choose(*people: str) -> None:
        now = home.ask({"type": "tars/get"})[0]
        now["settings"]["options"]["camera"]["people"] = list(people)
        saved = home.ask({"type": "tars/save", "settings": now["settings"], "revision": now["revision"]})[0]
        assert saved["revision"] == now["revision"] + 1, saved

    choose("person.kim")
    [listed] = home.ask(LIST, visitor=True)
    [take] = listed["reports"][0]["takes"]
    assert home.get(take["video"])[0] == home.get(take["photos"][0])[0] == 200
    keeps = [each for each in COMMANDS if each["type"].rpartition("/")[2] in KEEPS]
    assert home.ask(*keeps, visitor=True) == ["unknown_command"] * len(KEEPS)
    # taken off the list, the addresses they still have end at once
    choose()
    assert home.ask(LIST, visitor=True) == ["unknown_command"]
    same_as_nothing(home, take["video"])


def test_the_export(home):
    [report] = home.ask(LIST)[0]["reports"]
    [made] = home.ask({"type": "tars/camera/export", "ids": [report["id"]]})

    def ready() -> dict | None:
        exports = home.ask({"type": "tars/camera/space"})[0]["exports"]
        return next((each for each in exports if each["id"] == made["export"] and each["state"] == "ready"), None)

    export = wait_for(ready, 20)
    status, headers, data = home.get(export["url"])
    assert status == 200 and headers["Content-Disposition"] == f'attachment; filename="{export["name"]}"'
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        [video] = [archive.read(name) for name in archive.namelist() if name.endswith(".mp4")]
        assert kinds(video) == [("video", "h264")]
    same_as_nothing(home, export["url"].partition("?")[0], "visitor")
    same_as_nothing(home, export["url"], "visitor")


def test_a_restart_in_the_middle_keeps_what_there_is(home):
    report = home.record()
    time.sleep(8)
    assert home.stop() == 0
    assert not [file for file in home.recordings() if ".part" in file.name]
    home.start()
    wait_for(lambda: home.ask(LIST)[0] != "unknown_command", 20)
    [take] = home.filmed(report)["takes"]
    status, _, video = home.get(take["video"])
    assert status == 200 and kinds(video) == [("video", "h264")]
    # the export has not outlived it
    assert not list((home.shelf / "export").iterdir())


def test_what_is_deleted_goes(home):
    first, second = home.ask(LIST)[0]["reports"]
    assert home.ask({"type": "tars/camera/delete", "ids": [first["id"]]}) == [{"count": 1}]
    assert len(home.recordings()) == 2
    same_as_nothing(home, first["takes"][0]["video"])
    assert home.get(second["takes"][0]["video"].partition("?")[0], "admin")[0] == 200


def test_the_log_says_nothing_about_it(home):
    names = [home.shelf.name, *(file.name for file in home.recordings()), "Front door", "authSig"]
    log = home.log()
    assert not [name for name in names if name in log]
    trouble = [line for line in log.splitlines() if "tars" in line.lower() and (" ERROR " in line or "Traceback" in line)]
    assert not [line for line in trouble if "Unauthorized" not in line]


def test_removed_it_leaves_the_recordings_visible_and_nothing_else(home):
    entry = next(e for e in home.request("/api/config/config_entries/entry") if e["domain"] == "tars")
    request = urllib.request.Request(
        f"{home.login['url']}/api/config/config_entries/entry/{entry['entry_id']}",
        method="DELETE",
        headers={"Authorization": f"Bearer {home.login['token']}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        assert response.status == 200
    media = home.folder / "media"
    assert sorted(each.name for each in media.iterdir()) == ["TARS recordings", "holiday.jpg"]
    left = sorted(file for file in (media / "TARS recordings").rglob("*") if file.is_file())
    assert [file.suffix for file in left] == [".jpg", ".mp4"]
    assert kinds(left[1].read_bytes()) == [("video", "h264")]
    [notifications] = home.ask({"type": "persistent_notification/get"})
    assert any("TARS recordings" in each["message"] for each in notifications)
    assert not list((home.folder / ".storage").glob("tars*"))
    assert home.ask(LIST) == ["unknown_command"]
