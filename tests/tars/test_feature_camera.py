"""Cameras: when they film, what comes of it, and what never happens. docs/cameras.md."""

from __future__ import annotations

from pathlib import Path

import pytest
from camera_home import Cameras, FakeEye, FakeRecorder
from house import House


@pytest.fixture
def cameras(house: House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cameras:
    return Cameras(house, tmp_path / "media", monkeypatch)


async def watching(house: House, cameras: Cameras, clock, platform: str = "test", **options) -> None:
    """A hallway with a camera and a sensor, and the guard has begun to watch."""
    sensor, camera = house.sensor("hall_motion", "hallway"), house.camera("hall_camera", "hallway", platform=platform)
    house.sensor("front_door", "hallway", "door")
    await house.begin(
        "guard", "camera",
        guard={"sensors": [sensor, house.ids["front_door"]], "calm": 10},
        camera={"cameras": [{"id": camera, "rooms": []}], **options},
    )  # fmt: skip
    await cameras.ready()
    await house.mode("away")
    await clock.on(minutes=11)
    assert cameras.feature.films() == "watch"


async def test_a_photo_at_once_and_a_video_a_moment_later(house: House, cameras: Cameras, clock) -> None:
    await watching(house, cameras, clock)
    assert cameras.eye("hall_camera").watched
    await house.set("hall_motion", "on")
    await cameras.until(lambda: cameras.reports and cameras.reports[0]["takes"][0]["photos"])
    [report] = cameras.reports
    assert (report["what"], report["place"], report["why"]) == ("motion", "Hallway", "watch")
    assert report["takes"][0]["state"] == "waiting"
    await clock.on(seconds=26)
    await cameras.until(lambda: report["takes"][0]["state"] == "there")
    await cameras.quiet()
    assert sorted(cameras.files().values()) == [b"film 1 ", b"photo 1"]


async def test_the_recorder_replaces_it(house: House, cameras: Cameras, clock) -> None:
    recorder = cameras.recorders["camera.hall_camera"] = FakeRecorder()
    await watching(house, cameras, clock, "unifiprotect")
    await house.set("hall_motion", "on")
    await clock.on(seconds=26)
    [report] = cameras.reports
    await cameras.until(lambda: report["takes"][0]["video"])
    assert report["takes"][0]["state"] == "waiting" and report["takes"][0]["source"] == "own"
    await clock.on(seconds=25)
    await cameras.until(lambda: report["takes"][0]["state"] == "there")
    assert report["takes"][0]["source"] == "recorder" and b"recorder " in cameras.files().values()
    assert [round(end - start) for start, end in recorder.asked] == [35]


async def test_a_video_whose_sound_stays_in_is_gone_and_people_hear_why(house: House, cameras: Cameras, clock) -> None:
    await watching(house, cameras, clock)
    FakeEye.broken["sound"] = "sound"
    await house.set("hall_motion", "on")
    await clock.on(seconds=26)
    [report] = cameras.reports
    [take] = report["takes"]
    await cameras.until(lambda: take["state"] == "there")
    await cameras.quiet()
    assert (take["video"], take["lost"]) == (0, "sound")
    assert list(cameras.files().values()) == [b"photo 1"]
    assert cameras.feature.losing == [cameras.feature.view()[0]["name"]]

    # the next one works again: nothing to warn of any more, and the old report still says it
    FakeEye.broken.clear()
    await house.set("hall_motion", "off")
    await clock.on(minutes=6)
    await house.set("hall_motion", "on")
    await clock.on(seconds=26)
    await cameras.until(lambda: cameras.reports[0]["takes"][0]["video"])
    assert cameras.feature.losing == [] and take["lost"] == "sound"
