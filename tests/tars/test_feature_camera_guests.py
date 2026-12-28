"""Cameras and guests: not in the room of a visit, neither then nor later. docs/cameras.md, rule 5."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from camera_home import Cameras, FakeEye, FakeRecorder, cameras, people  # noqa: F401, a fixture
from guest_home import invite
from house import House

from custom_components.tars.cameras.who import Refused


async def home(
    house: House, cameras: Cameras, clock, *, streams: bool = True, platform: str = "test", chosen: bool = True
) -> None:
    """A study that can be a guest room, with a sensor and a camera of its own, and the same in the hallway."""
    sensors = [house.sensor("study_motion", "study"), house.sensor("hall_motion", "hallway")]
    sensors.append(house.sensor("study_window", "study", "window"))
    study = house.camera("study_camera", "study", streams=streams, platform=platform)
    hall = house.camera("hall_camera", "hallway")
    chosen_cameras = [{"id": hall, "rooms": []}]
    if chosen:
        chosen_cameras.append({"id": study, "rooms": []})
    await house.begin(
        "guests", "guard", "camera",
        guests={"rooms": ["study"], "shared": ["kitchen"]},
        guard={"sensors": sensors},
        camera={"cameras": chosen_cameras},
    )  # fmt: skip
    await cameras.ready()


async def away(house: House, cameras: Cameras, clock) -> None:
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await cameras.quiet()


async def end(house: House, visit: str) -> None:
    guests = house.feature("guests")
    guests.access.end(visit)  # type: ignore[attr-defined]
    guests.async_review()
    await house.hass.async_block_till_done()


def of(cameras: Cameras, report: dict) -> dict[str, dict]:
    return {take["name"]: take for take in report["takes"]}


async def test_no_report_while_a_visit_lasts_and_again_afterwards(house: House, cameras: Cameras, clock) -> None:
    await home(house, cameras, clock)
    await away(house, cameras, clock)
    visit = await invite(house, room="study")
    # a running visit: the home is not empty
    assert cameras.feature.films() is None
    assert not cameras.eye("study_camera").watched and not cameras.eye("hall_camera").watched
    for name in ("study_motion", "study_window", "hall_motion"):
        await cameras.move(name)
    assert cameras.reports == []
    await end(house, visit)
    assert cameras.feature.films() == "empty" and cameras.eye("study_camera").watched


async def test_the_guest_room_neither_films_nor_is_watched(house: House, cameras: Cameras, clock) -> None:
    await home(house, cameras, clock)
    await invite(house, room="study")
    await house.mode("away")
    await clock.on(minutes=11)
    await cameras.quiet()
    assert cameras.feature.films() == "watch"
    assert not cameras.eye("study_camera").watched and cameras.eye("hall_camera").watched
    [study] = [each for each in cameras.feature.view() if each["name"] == "Study camera"]
    assert study["resting"] and study["how"] == "video"
    # sensors of the guest room start nothing
    await cameras.move("study_motion")
    await cameras.move("study_window")
    assert cameras.reports == []
    await cameras.move("hall_motion")
    assert set(of(cameras, cameras.report)) == {"Hall camera"}
    cameras.feature.test()
    assert set(of(cameras, cameras.reports[0])) == {"Hall camera"}
    with pytest.raises(Refused, match="none"):
        cameras.feature.record("Study", [house.ids["study_camera"]])
    await cameras.done(clock)
    assert cameras.eye("study_camera").lengths == []


async def test_a_visit_begins_while_the_room_is_filmed(house: House, cameras: Cameras, clock) -> None:
    await home(house, cameras, clock)
    await away(house, cameras, clock)
    await cameras.move("hall_motion")
    await clock.on(seconds=5)
    await invite(house, room="study")
    await cameras.quiet()
    study = [eye for eye in FakeEye.made if eye.entity_id == "camera.study_camera"]
    # ended at once, what there is from before stays
    assert study[0].lengths == pytest.approx([5], abs=1.5)
    assert not any(eye.records or eye.watched for eye in study)
    take = of(cameras, cameras.report)["Study camera"]
    await cameras.done(clock)
    assert take["video"] and take["state"] == "there"
    assert len([length for eye in study for length in eye.lengths]) == 1


async def test_the_movement_that_goes_on_elsewhere_does_not_film_the_guest(
    house: House, cameras: Cameras, clock
) -> None:
    await home(house, cameras, clock)
    await house.mode("away")
    await clock.on(minutes=11)
    await cameras.move("hall_motion")
    await cameras.done(clock)
    await invite(house, room="study")
    # the same place within five minutes: the same report, which has a take of the camera that now rests
    await cameras.move("hall_motion")
    assert len(cameras.reports) == 1
    await cameras.done(clock, 120)
    lengths = {
        name: [len(eye.lengths) for eye in FakeEye.made if eye.entity_id == f"camera.{name}"]
        for name in ("study_camera", "hall_camera")
    }
    assert sum(lengths["study_camera"]) == 1 and sum(lengths["hall_camera"]) == 2
    assert not any(eye.records for eye in FakeEye.made)


async def test_no_more_photos_once_a_visit_has_begun(house: House, cameras: Cameras, clock) -> None:
    await home(house, cameras, clock, streams=False)
    await away(house, cameras, clock)
    await cameras.move("hall_motion")
    await cameras.passes(clock, 6)
    await invite(house, room="study")
    study = cameras.eye("study_camera")
    taken = study.photos
    await cameras.photographed(clock)
    assert study.photos == taken == 2
    assert of(cameras, cameras.report)["Study camera"]["state"] == "there"


async def test_a_photo_that_is_on_its_way_when_a_visit_begins(house: House, cameras: Cameras, clock) -> None:
    gate = FakeEye.slow["camera.study_camera"] = asyncio.Event()
    await home(house, cameras, clock, streams=False)
    await away(house, cameras, clock)
    await cameras.move("hall_motion")
    await invite(house, room="study")
    gate.set()
    await cameras.photographed(clock)
    assert of(cameras, cameras.report)["Study camera"]["photos"] == []


# ------------------------------------------------------------------ never afterwards


def stamp() -> float:
    return datetime.now(UTC).timestamp()


async def test_the_recorder_is_never_asked_for_the_time_of_a_visit(house: House, cameras: Cameras, clock) -> None:
    recorder = cameras.recorders["camera.study_camera"] = FakeRecorder()
    await home(house, cameras, clock, platform="unifiprotect")
    await house.mode("away")
    await clock.on(minutes=11)
    await cameras.move("hall_motion")
    await clock.on(seconds=15)
    # before the video has ended, so its time reaches into the visit
    await invite(house, room="study")
    await cameras.done(clock, 3600)
    assert recorder.asked == []
    assert of(cameras, cameras.report)["Study camera"]["state"] == "there"


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("how", ["chosen", "chosen only later", "cameras off meanwhile"])
async def test_no_export_of_the_time_of_a_visit(house: House, cameras: Cameras, clock, how: str, restart: bool) -> None:
    cameras.recorders["camera.study_camera"] = FakeRecorder()
    await home(house, cameras, clock, platform="unifiprotect", chosen=how != "chosen only later")
    study = house.ids["study_camera"]
    if how == "cameras off meanwhile":
        house.settings["features"]["camera"] = False
        await house.save()
    await clock.on(hours=1)
    began = stamp()
    visit = await invite(house, room="study")
    await clock.on(hours=1)
    if restart:
        await house.restart()
    await end(house, visit)
    ended = stamp()
    await clock.on(hours=1)
    if how == "chosen only later":
        house.settings["options"]["camera"]["cameras"].append({"id": study, "rooms": []})
        await house.save()
    elif how == "cameras off meanwhile":
        house.settings["features"]["camera"] = True
        await house.save()
    await cameras.ready()
    for since, until in ((began + 60, began + 600), (began - 600, began + 60), (ended - 60, ended + 600)):
        with pytest.raises(Refused, match="guest"):
            await cameras.feature.async_export("Alex", stretch=(study, since, until))
    await cameras.feature.async_export("Alex", stretch=(study, ended + 60, ended + 600))
    await cameras.until(lambda: all(export["state"] == "ready" for export in cameras.feature.exports.values()))


async def test_a_visit_that_ends_while_tars_is_stopped(house: House, cameras: Cameras, clock) -> None:
    cameras.recorders["camera.study_camera"] = FakeRecorder()
    await home(house, cameras, clock, platform="unifiprotect")
    began = stamp()
    await invite(house, room="study", days=1)
    await house.restart(clock.on(hours=50))
    await cameras.ready()
    await clock.on(hours=1)
    with pytest.raises(Refused, match="guest"):
        await cameras.feature.async_export("Alex", stretch=(house.ids["study_camera"], began + 60, began + 600))
