"""Cameras: what becomes of a recording, also when something goes wrong or TARS stops in the middle. docs/cameras.md."""

from __future__ import annotations

import asyncio
import copy
import errno
import logging
from pathlib import Path

import pytest
from camera_home import Cameras, FakeEye, FakeRecorder, cameras, flat, people, watch  # noqa: F401, a fixture
from homeassistant.helpers.storage import Store
from house import House

from custom_components.tars.cameras import shelf as shelves
from custom_components.tars.cameras.errors import Nothing, NotThere
from custom_components.tars.cameras.who import Refused
from custom_components.tars.features.camera import Camera

HALL = "camera.hall_camera"


@pytest.fixture
def recorder(cameras: Cameras) -> FakeRecorder:
    made = cameras.recorders[HALL] = FakeRecorder()
    return made


async def begin(house: House, cameras: Cameras, clock, **options) -> FakeEye:
    await flat(house, cameras, **options)
    await watch(house, cameras, clock)
    return cameras.eye("hall_camera")


def states(cameras: Cameras) -> dict[str, tuple[str, str | None]]:
    return {each["place"]: (each["takes"][0]["state"], each["takes"][0]["source"]) for each in cameras.reports}


def videos(cameras: Cameras) -> dict[str, bytes]:
    """What is in the video of each place."""
    shelf = cameras.feature.shelf
    return {
        report["place"]: shelf.video(report, take).read_bytes()
        for report in cameras.reports
        for take in report["takes"]
        if take["video"]
    }


# ------------------------------------------------------------------ several at the same time


async def test_what_happens_at_the_same_time_shares_one_recording(house: House, cameras: Cameras, clock) -> None:
    """Somebody walks from room to room, and one camera sees it all. No report may be without its beginning."""
    eye = await begin(house, cameras, clock)
    await cameras.move("hall_motion")
    await clock.on(seconds=10)
    await cameras.move("kitchen_motion")
    await clock.on(seconds=10)
    await cameras.move("front_door")
    # the door goes on for longest: 35 seconds and 25 more
    await clock.on(seconds=5)
    await cameras.move("hall_motion")
    await cameras.done(clock, 60)
    assert eye.lengths == pytest.approx([80], abs=1.5)
    assert states(cameras) == dict.fromkeys(("Hallway", "Kitchen", "Front door"), ("there", "own"))
    assert videos(cameras) == dict.fromkeys(("Hallway", "Kitchen", "Front door"), b"film 1 ")
    assert cameras.halves() == []
    # each has its own: one that is deleted takes nothing away from the others
    await cameras.feature.async_delete([cameras.reports[0]["id"]])
    assert len(videos(cameras)) == 2


async def test_a_disk_that_can_not_share_copies(
    house: House, cameras: Cameras, clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr("os.link", refuse)
    await begin(house, cameras, clock)
    await cameras.move("hall_motion")
    await cameras.move("kitchen_motion")
    await cameras.done(clock)
    assert videos(cameras) == {"Hallway": b"film 1 ", "Kitchen": b"film 1 "} and cameras.halves() == []


async def test_one_recording_is_never_too_long_for_the_camera(house: House, cameras: Cameras, clock) -> None:
    """After almost five minutes another one takes over, and what began late has all of its time."""
    eye = await begin(house, cameras, clock)
    for _ in range(14):
        await cameras.move("hall_motion")
        await clock.on(seconds=20)
    await cameras.move("kitchen_motion")
    await cameras.done(clock, 90)
    # up to 25 seconds after the last movement in the hallway, then the kitchen, which had to wait for it
    assert eye.lengths == pytest.approx([285, 20], abs=1.5)
    assert eye.missed == pytest.approx([0, 5], abs=1.5)
    assert states(cameras) == {"Hallway": ("there", "own"), "Kitchen": ("there", "own")}


async def test_five_minutes_of_one_place_are_the_end(house: House, cameras: Cameras, clock) -> None:
    eye = await begin(house, cameras, clock)
    for _ in range(20):
        await cameras.move("hall_motion")
        await clock.on(seconds=20)
    await cameras.done(clock, 60)
    assert eye.lengths == pytest.approx([290], abs=1.5)
    assert len(cameras.reports) == 1 and cameras.take["state"] == "there"


# ------------------------------------------------------------------ it goes on


async def test_movement_that_goes_on_makes_it_longer(house: House, cameras: Cameras, clock) -> None:
    eye = await begin(house, cameras, clock)
    await cameras.move()
    await clock.on(seconds=20)
    await cameras.move()
    await cameras.done(clock, 26)
    assert eye.lengths == pytest.approx([45], abs=1.5)
    assert cameras.take["photos"] == [len(b"photo 1")] and eye.photos == 1


async def test_movement_after_the_end_is_put_behind_it(house: House, cameras: Cameras, clock) -> None:
    eye = await begin(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock, 26)
    await clock.on(seconds=60)
    await cameras.move()
    assert cameras.take["state"] == "waiting" and cameras.take["video"]
    await cameras.done(clock, 26)
    assert len(eye.lengths) == 2 and videos(cameras) == {"Hallway": b"film 1 film 2 "}
    assert cameras.take["state"] == "there" and cameras.halves() == []


async def test_movement_while_it_is_being_written_is_not_lost(house: House, cameras: Cameras, clock) -> None:
    eye = await begin(house, cameras, clock)
    gate = FakeEye.writing[HALL] = asyncio.Event()
    await cameras.move()
    await clock.on(seconds=26)
    # it has ended, and Home Assistant takes its time to write the file
    cameras.held = True
    await cameras.move("hall_motion")
    await clock.on(seconds=3)
    del FakeEye.writing[HALL]
    gate.set()
    cameras.held = False
    await cameras.done(clock, 30)
    assert len(eye.lengths) == 2 and eye.missed[1] == pytest.approx(3, abs=1.5)
    assert videos(cameras) == {"Hallway": b"film 1 film 2 "} and cameras.take["state"] == "there"


async def test_the_first_one_takes_longer_to_lose_its_sound(
    house: House, cameras: Cameras, clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a slow computer. The second one is ready before it, and still comes behind it."""
    gate, silence = asyncio.Event(), Camera._async_silence

    async def slowly(self: Camera, path: Path) -> None:
        if b"film 1" in path.read_bytes():
            await gate.wait()
        await silence(self, path)

    monkeypatch.setattr(Camera, "_async_silence", slowly)
    eye = await begin(house, cameras, clock)
    cameras.held = True
    await cameras.move()
    await clock.on(seconds=26)
    await cameras.move()
    await clock.on(seconds=30)
    await cameras.until(lambda: len(eye.lengths) == 2)
    await asyncio.sleep(0.05)
    assert not cameras.take["video"]
    gate.set()
    cameras.held = False
    await cameras.done(clock, 30)
    assert videos(cameras) == {"Hallway": b"film 1 film 2 "} and cameras.take["state"] == "there"


async def test_two_that_do_not_go_together(house: House, cameras: Cameras, clock) -> None:
    """The first one stays, and nobody is told that something was wrong with a recorder."""
    await begin(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock, 26)
    FakeEye.broken["join"] = "changed"
    await clock.on(seconds=30)
    await cameras.move()
    await cameras.done(clock, 60)
    assert videos(cameras) == {"Hallway": b"film 1 "} and cameras.take["state"] == "there"
    assert cameras.feature.problem is None and cameras.halves() == []


async def test_a_deleted_one_does_not_come_back_and_what_moves_then_is_new(
    house: House, cameras: Cameras, clock
) -> None:
    await begin(house, cameras, clock)
    await cameras.move()
    await clock.on(seconds=5)
    assert await cameras.feature.async_delete([cameras.report["id"]]) == 1
    await cameras.move()
    assert len(cameras.reports) == 2
    await cameras.done(clock, 60)
    assert [report["takes"][0]["state"] for report in cameras.reports] == ["there", "deleted"]
    assert len(cameras.files()) == 2 and cameras.feature.book.litter() == []


# ------------------------------------------------------------------ something is wrong


async def test_a_camera_that_does_not_answer(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    FakeEye.broken[HALL] = "offline"
    FakeEye.blind.add(HALL)
    await cameras.move()
    await cameras.done(clock)
    assert cameras.take["state"] == "missing" and cameras.feature.problem == "offline"
    assert cameras.files() == {}
    FakeEye.broken.clear()
    await clock.on(minutes=6)
    await cameras.move()
    await cameras.done(clock)
    # no photo, but a video: the camera works
    assert cameras.reports[0]["takes"][0]["state"] == "there" and cameras.feature.problem is None


async def test_a_camera_with_photos_only_says_whether_it_works(house: House, cameras: Cameras, clock) -> None:
    FakeEye.blind.add(HALL)
    await begin(house, cameras, clock, streams=False)
    await cameras.move()
    await cameras.photographed(clock)
    assert cameras.take["state"] == "missing" and cameras.feature.problem == "offline"
    FakeEye.blind.clear()
    await clock.on(minutes=6)
    await cameras.move()
    await cameras.photographed(clock)
    take = cameras.reports[0]["takes"][0]
    assert (take["state"], len(take["photos"])) == ("there", 5) and cameras.feature.problem is None


async def test_home_assistant_without_video(house: House, cameras: Cameras, clock) -> None:
    """Reports go on, and the hint stays until it works, whatever the disk says meanwhile."""
    cameras.missing = True
    sensor, camera = house.sensor("hall_motion", "hallway"), house.camera("hall_camera", "hallway")
    await house.begin(
        "guard", "camera", guard={"sensors": [sensor]}, camera={"cameras": [{"id": camera, "rooms": []}]}
    )
    await cameras.until(lambda: cameras.feature.problem)
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await cameras.move()
    await cameras.quiet()
    assert cameras.report["takes"] and cameras.feature.problem == "video"
    await clock.on(minutes=40)
    await cameras.quiet()
    assert cameras.feature.problem == "video"
    cameras.missing = False
    await clock.on(hours=1)
    await cameras.ready()
    assert cameras.feature.problem is None and cameras.eye("hall_camera").watched


@pytest.mark.parametrize(("number", "code"), [(errno.ENOSPC, "full"), (errno.EACCES, "place")])
async def test_a_disk_that_refuses(
    house: House, cameras: Cameras, clock, monkeypatch: pytest.MonkeyPatch, number: int, code: str
) -> None:
    await begin(house, cameras, clock)

    def refuse(self: Path, *_: object) -> None:
        raise OSError(number, "no", str(self))

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", refuse)
        await cameras.move()
        await cameras.done(clock)
        assert cameras.feature.problem == code
    assert cameras.take["state"] == "missing" and cameras.files() == {}
    await clock.on(hours=1)
    await cameras.quiet()
    assert cameras.feature.problem is None


async def test_no_videos_when_the_disk_is_almost_full(
    house: House, cameras: Cameras, clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    eye = await begin(house, cameras, clock)
    monkeypatch.setattr(shelves, "KEEP", 1 << 62)
    monkeypatch.setattr(shelves.shutil, "disk_usage", lambda _: shelves.shutil._ntuple_diskusage(100, 95, 5))
    await cameras.move()
    await cameras.done(clock)
    assert eye.lengths == [] and (cameras.take["state"], cameras.take["photos"]) == ("there", [7])
    assert cameras.feature.problem == "full" and cameras.feature.space.low


async def test_an_error_nobody_has_thought_of(
    house: House, cameras: Cameras, clock, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    eye = await begin(house, cameras, clock)

    async def record(*_: object) -> None:
        raise RuntimeError(str(cameras.media))

    monkeypatch.setattr(eye, "record", record)
    await cameras.move()
    await cameras.done(clock, 60)
    assert cameras.take["state"] == "there" and not cameras.take["video"] and cameras.halves() == []
    assert "RuntimeError" in caplog.text and str(cameras.media) not in caplog.text


# ------------------------------------------------------------------ recorders


async def test_a_recorder_is_never_asked_for_more_than_five_minutes(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    await begin(house, cameras, clock, platform="unifiprotect")
    for _ in range(20):
        await cameras.move("hall_motion")
        await clock.on(seconds=20)
    await cameras.done(clock, 400)
    assert recorder.asked and max(end - start for start, end in recorder.asked) == pytest.approx(300)
    assert cameras.take["source"] == "recorder"


async def test_a_recorder_whose_integration_comes_later(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    cameras.away.add(HALL)
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 60)
    assert (cameras.take["state"], cameras.take["source"]) == ("waiting", "own") and recorder.asked == []
    cameras.away.clear()
    await clock.on(minutes=6)
    await cameras.quiet()
    assert (cameras.take["state"], cameras.take["source"]) == ("there", "recorder") and len(recorder.asked) == 1


async def test_a_recorder_that_can_not_be_asked_is_none(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 26)
    assert cameras.take["state"] == "there" and cameras.feature.view()[0]["how"] == "video"


@pytest.mark.parametrize("answer", [NotThere("recorder"), RuntimeError("http://secret"), OSError(errno.EIO, "x")])
async def test_a_recorder_that_fails_is_asked_again_later_not_at_once(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder, caplog: pytest.LogCaptureFixture, answer: Exception
) -> None:
    recorder.answers = [answer]
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock)
    for _ in range(170):
        await clock.on(minutes=1)
        await cameras.quiet()
    waits = [(after - before) / 60 for before, after in zip(recorder.times, recorder.times[1:], strict=False)]
    assert len(waits) == 4
    for wait, wanted in zip(waits, (1, 5, 30, 120), strict=True):
        assert wanted <= wait <= wanted + 1.1
    assert cameras.take["source"] == "own" and cameras.halves() == []
    assert cameras.feature.problem == {NotThere: "recorder", RuntimeError: "changed", OSError: None}[type(answer)]
    assert "secret" not in caplog.text
    # and it says so once it answers again
    recorder.answers = [b"recorder "]
    await clock.on(hours=7)
    await cameras.quiet()
    assert cameras.take["source"] == "recorder" and cameras.feature.problem is None


async def test_a_recorder_that_has_nothing_keeps_the_own_one(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    recorder.answers = [Nothing()]
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 3600)
    assert states(cameras) == {"Hallway": ("there", "own")} and cameras.feature.problem is None
    asked = len(recorder.asked)
    await clock.on(hours=12)
    assert len(recorder.asked) == asked


async def test_a_recorder_whose_sound_stays_in_does_not_replace_the_own_one(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 26)
    FakeEye.broken["sound"] = "sound"
    await clock.on(hours=8)
    await cameras.quiet()
    # there is a video, so none was lost, and it would be the same every time
    assert states(cameras) == {"Hallway": ("there", "own")} and len(recorder.asked) == 1
    assert cameras.take["lost"] is None and cameras.feature.losing == []
    assert videos(cameras) == {"Hallway": b"film 1 "}


async def test_a_recorder_gives_the_photo_the_camera_did_not(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    FakeEye.blind.add(HALL)
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 60)
    assert b"photo of the recorder" in cameras.files().values() and cameras.take["state"] == "there"


async def test_a_recorder_without_a_photo_is_no_problem(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    FakeEye.blind.add(HALL)
    recorder.picture = NotThere("recorder")
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await cameras.done(clock, 60)
    assert states(cameras) == {"Hallway": ("there", "recorder")} and cameras.feature.problem is None


async def test_it_grows_while_a_recorder_is_asked(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    gate = recorder.gate = asyncio.Event()
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await clock.on(seconds=50)
    await cameras.until(lambda: recorder.now)
    await house.set("hall_motion", "off")
    await house.set("hall_motion", "on")
    gate.set()
    await cameras.done(clock, 120)
    assert [round(end - start) for start, end in recorder.asked] == [35, 85]
    assert states(cameras) == {"Hallway": ("there", "recorder")} and cameras.halves() == []


async def test_deleted_while_a_recorder_is_asked(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    gate = recorder.gate = asyncio.Event()
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await clock.on(seconds=50)
    await cameras.until(lambda: recorder.now)
    await cameras.feature.async_delete([cameras.report["id"]])
    gate.set()
    await cameras.done(clock, 60)
    assert cameras.take["state"] == "deleted" and cameras.files() == {}


# ------------------------------------------------------------------ TARS stops, and starts again


@pytest.mark.parametrize("how", ["TARS", "Home Assistant"])
async def test_what_runs_when_it_stops_is_kept(house: House, cameras: Cameras, clock, how: str) -> None:
    await begin(house, cameras, clock)
    await cameras.move()
    await clock.on(seconds=8)
    if how == "Home Assistant":
        # in the order of Home Assistant: what asked to be waited for, then nothing in the background goes on
        for job in list(house.hass._shutdown_jobs):
            if (work := house.hass.async_run_hass_job(job.job, *job.args)) is not None:
                await work
        for task in list(house.hass._background_tasks):
            task.cancel()
        assert not cameras.feature._filming
    await house.restart()
    await cameras.ready()
    assert videos(cameras) == {"Hallway": b"film 1 "} and cameras.take["state"] == "there"
    assert cameras.halves() == []


async def test_a_file_that_never_comes_does_not_hold_up_the_stop(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    FakeEye.writing[HALL] = asyncio.Event()
    await cameras.move()
    await clock.on(seconds=8)
    stopping = asyncio.ensure_future(house.restart())
    await asyncio.sleep(0)
    await clock.on(seconds=16)
    await stopping
    await cameras.ready()
    await clock.on(seconds=60)
    await cameras.quiet()
    # the photo is there, the seconds that were just being filmed are not
    assert cameras.take["state"] == "there" and not cameras.take["video"] and cameras.halves() == []


async def test_a_crash_in_the_middle(house: House, cameras: Cameras, clock, recorder: FakeRecorder) -> None:
    """Nothing was said to anybody: half a file is there, and the book of a moment ago."""
    await begin(house, cameras, clock, platform="unifiprotect")
    await cameras.move()
    await clock.on(seconds=8)
    saved = copy.deepcopy(cameras.feature.book.data())
    video = cameras.feature.shelf.video(cameras.report, cameras.take)

    async def as_after_a_crash() -> None:
        video.unlink()
        video.with_name(f"{video.name}.0a1b2c3d.part.live.part.tmp").write_bytes(b"half <sound>")
        await Store(house.hass, 1, "tars.cameras").async_save(saved)
        await clock.on(minutes=5)

    await house.restart(as_after_a_crash())
    await cameras.ready()
    assert not [name for name in cameras.files() if "0a1b2c3d" in name]
    await clock.on(seconds=60)
    await cameras.quiet()
    # the recorder still has it all
    assert states(cameras) == {"Hallway": ("there", "recorder")} and cameras.halves() == []


async def test_a_door_that_was_ticked_off_and_shut_during_a_restart(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    await house.set("front_door", "on")
    await cameras.done(clock, 70)
    await cameras.feature.async_done([cameras.report["id"]], True, "Alex")
    assert cameras.report["until"] is None
    await house.restart(house.set("front_door", "off"))
    await cameras.ready()
    assert cameras.report["until"] is not None and cameras.report["done"]


# ------------------------------------------------------------------ switched off


async def test_switching_off_leaves_nothing_behind(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    recorder.answers = [NotThere("recorder")]
    await flat(house, cameras, platform="unifiprotect")
    await house.set("hall_camera", "unavailable")
    await watch(house, cameras, clock)
    assert [text for _, text in house.messages() if "Hall camera" in text]
    await house.set("hall_camera", "idle", supported_features=2)
    await cameras.move()
    await cameras.done(clock, 60)
    feature = cameras.feature
    assert feature.waits("fetch") and feature.problem == "recorder"
    house.settings["features"]["camera"] = False
    await house.save()
    await clock.on(seconds=1)
    await cameras.quiet()
    assert not feature.waits("fetch") and not feature.waits("alone") and feature.problem is None
    assert not [text for _, text in house.messages() if "Hall camera" in text]
    # what was promised to go still goes
    assert feature.waits("clean")


async def test_the_message_goes_also_after_a_restart(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await house.set("hall_camera", "unavailable")
    await watch(house, cameras, clock)

    def told() -> int:
        return len([text for _, text in house.messages() if "Hall camera" in text])

    assert told() == 1
    await house.restart()
    await cameras.ready()
    assert told() == 1
    await house.mode("away", False)
    await cameras.quiet()
    assert told() == 0


# ------------------------------------------------------------------ deleting


async def test_a_disk_that_refuses_to_delete(
    house: House, cameras: Cameras, clock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """It is gone for everybody at once, somebody is told, and it goes as soon as the disk lets it, also after a restart."""
    await begin(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock)
    key, report = cameras.take["key"], cameras.report["id"]
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if key in self.name and self.exists():
            raise PermissionError(errno.EACCES, "Permission denied", str(self))
        unlink(self, missing_ok)

    caplog.set_level(logging.DEBUG)
    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", refuse)
        with pytest.raises(Refused, match="place"):
            await cameras.feature.async_delete([report])
        assert cameras.feature.problem == "place" and len(cameras.files()) == 2
        assert cameras.feature.video_file(report, cameras.take["camera"]) is None
        await clock.on(hours=1)
        await cameras.quiet()
        assert len(cameras.files()) == 2
        await house.restart()
        await cameras.ready()
        await cameras.quiet()
        assert cameras.feature.problem == "place"
    await clock.on(hours=1)
    await cameras.quiet()
    assert cameras.files() == {} and cameras.feature.problem is None and cameras.feature.book.litter() == []
    assert "PermissionError" in caplog.text and key not in caplog.text and str(cameras.media) not in caplog.text


@pytest.mark.parametrize("on", [True, False])
async def test_every_hour_what_is_too_old_goes(house: House, cameras: Cameras, clock, on: bool) -> None:
    """Also while the cameras are switched off: what was promised to go goes."""
    await begin(house, cameras, clock, months=1)
    await cameras.move()
    await cameras.done(clock)
    old = cameras.report
    await house.mode("away", False)
    if not on:
        house.settings["features"]["camera"] = False
        await house.save()
    await clock.on(hours=24 * 30 - 2)
    await cameras.quiet()
    assert len(cameras.files()) == 2
    if not on:
        await house.restart()
        await cameras.quiet()
        old = cameras.report
    await clock.on(hours=5)
    await cameras.quiet()
    assert cameras.files() == {} and old["takes"][0]["state"] == "deleted" and cameras.reports == [old]


async def test_kept_for_ever_is_for_ever(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock)
    await house.mode("away", False)
    await clock.on(hours=24 * 60)
    await cameras.quiet()
    assert len(cameras.files()) == 2
