"""Cameras: the export, one question at a time for a recorder, and what is left when it goes wrong. docs/cameras.md."""

from __future__ import annotations

import asyncio
import errno
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from camera_home import SOUND, Cameras, FakeEye, FakeRecorder, cameras, flat, watch  # noqa: F401, a fixture
from house import House

from custom_components.tars.cameras.errors import Nothing, NotThere
from custom_components.tars.cameras.who import Refused
from custom_components.tars.features import camera as module

HALL = "camera.hall_camera"
HOUR = 3600


@pytest.fixture(autouse=True)
def nothing_left(cameras: Cameras) -> Iterator[None]:  # noqa: F811
    yield
    assert cameras.halves() == []


@pytest.fixture
def recorder(cameras: Cameras) -> FakeRecorder:
    made = cameras.recorders[HALL] = FakeRecorder()
    return made


def now() -> float:
    return datetime.now(UTC).timestamp()


async def begin(house: House, cameras: Cameras, clock, **options) -> str:
    """A camera with a recorder, and a report. Returns the camera."""
    await flat(house, cameras, platform="unifiprotect", **options)
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock, 60)
    return house.ids["hall_camera"]


async def packed(cameras: Cameras, key: str) -> dict:
    await cameras.until(lambda: cameras.feature.exports[key]["state"] != "running")
    await cameras.quiet()
    return cameras.feature.exports[key]


async def test_reports(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    key = await cameras.feature.async_export("Alex", [cameras.report["id"], "20260610-120000-000000"])
    export = await packed(cameras, key)
    assert export["state"] == "ready" and export["problem"] is None
    path, name = cameras.feature.export_file(key)
    assert name.startswith("TARS_2026-06-10_") and path.stat().st_size == export["bytes"]
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert [each.partition("/")[0] for each in names] == [
            "photos", "videos", "report.html", "reports.csv", "checksums-SHA256.txt",
        ]  # fmt: skip
        assert archive.testzip() is None


async def test_a_stretch_of_time_in_pieces_without_sound(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    camera = await begin(house, cameras, clock)
    await clock.on(hours=2)
    recorder.asked.clear()
    recorder.answers = [b"one ", Nothing(), b"three "]
    until = now()
    key = await cameras.feature.async_export("Alex", stretch=(camera, until - 700, until))
    export = await packed(cameras, key)
    assert (export["state"], export["gaps"]) == ("ready", 1)
    assert [round(end - start) for start, end in recorder.asked] == [300, 300, 100]
    with zipfile.ZipFile(cameras.feature.export_file(key)[0]) as archive:
        parts = [archive.read(name) for name in archive.namelist() if name.startswith("recording/")]
    assert parts == [b"one ", b"three "] and not any(SOUND in part for part in parts)


async def test_with_sound_only_if_somebody_wants_it(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    camera = await begin(house, cameras, clock, sound=True)
    key = await cameras.feature.async_export("Alex", stretch=(camera, now() - 100, now()))
    assert (await packed(cameras, key))["state"] == "ready"
    with zipfile.ZipFile(cameras.feature.export_file(key)[0]) as archive:
        [part] = [archive.read(name) for name in archive.namelist() if name.startswith("recording/")]
    assert SOUND in part


async def test_reports_and_a_stretch_both_count(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = await begin(house, cameras, clock)
    take, feature = cameras.take, cameras.feature
    until, wanted = now(), 100 * module.RICH * 2
    size = take["video"] + sum(take["photos"])

    async def space() -> bool:
        return True

    monkeypatch.setattr(feature, "_async_has_space", space)
    # one byte too little for both of them, but enough for each
    feature.space = feature.space._replace(free=feature.space.keep + wanted + size - 1, low=False)
    with pytest.raises(Refused, match="full"):
        await feature.async_export("Alex", [cameras.report["id"]], (camera, until - 100, until))
    feature.space = feature.space._replace(free=feature.space.free + 1)
    export = await packed(cameras, await feature.async_export("Alex", [cameras.report["id"]], (camera, until - 100, until)))
    assert export["state"] == "ready"
    with zipfile.ZipFile(feature.export_file(export["id"])[0]) as archive:
        assert {name.partition("/")[0] for name in archive.namelist()} >= {"photos", "videos", "recording"}


async def test_what_is_refused(house: House, cameras: Cameras, clock, recorder: FakeRecorder) -> None:
    camera = await begin(house, cameras, clock)
    feature, until = cameras.feature, now()
    for reports, stretch, why in (
        (None, None, "none"),
        ([], None, "none"),
        (["x"], None, "none"),
        (None, ("x", until - 100, until), "no_recorder"),
        (None, (camera, until - HOUR - 1, until), "long"),
        (None, (camera, until, until), "long"),
        (None, (camera, until, until - 1), "long"),
        (None, (camera, until - 100, until + 1), "future"),
    ):
        with pytest.raises(Refused) as refused:
            await feature.async_export("Alex", reports, stretch)
        assert refused.value.why == why, (reports, stretch)
    gate = recorder.gate = asyncio.Event()
    key = await feature.async_export("Alex", stretch=(camera, until - 100, until))
    with pytest.raises(Refused, match="busy"):
        await feature.async_export("Alex", [cameras.report["id"]])
    assert feature.export_file(key) is None
    gate.set()
    await packed(cameras, key)
    house.settings["features"]["camera"] = False
    await house.save()
    with pytest.raises(Refused, match="off"):
        await feature.async_export("Alex", [cameras.report["id"]])


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (NotThere("recorder"), "recorder"),
        (NotThere("slow"), "slow"),
        (Nothing(), "nothing"),
        (OSError(errno.ENOSPC, "full"), "full"),
        (OSError(errno.EACCES, "no"), "place"),
        (RuntimeError("http://secret"), "changed"),
        (TypeError("http://secret"), "changed"),
    ],
)
async def test_one_that_fails_ends_and_blocks_nobody(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder, caplog: pytest.LogCaptureFixture, answer, problem: str
) -> None:
    camera = await begin(house, cameras, clock)
    recorder.answers = [b"one ", answer] if problem != "nothing" else [answer]
    export = await packed(cameras, await cameras.feature.async_export("Alex", stretch=(camera, now() - 400, now())))
    assert (export["state"], export["problem"]) == ("failed", problem)
    assert cameras.feature.export_file(export["id"]) is None and "secret" not in caplog.text
    recorder.answers = [b"again "]
    export = await packed(cameras, await cameras.feature.async_export("Alex", stretch=(camera, now() - 400, now())))
    assert export["state"] == "ready"


async def test_sound_that_stays_in_never_gets_into_an_export(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    camera = await begin(house, cameras, clock)
    FakeEye.broken["sound"] = "sound"
    export = await packed(cameras, await cameras.feature.async_export("Alex", stretch=(camera, now() - 100, now())))
    assert (export["state"], export["problem"]) == ("failed", "sound")


async def test_one_question_at_a_time_for_each_recorder(
    house: House, cameras: Cameras, clock, recorder: FakeRecorder
) -> None:
    """A long export and the videos of new reports take turns."""
    camera = await begin(house, cameras, clock)
    await clock.on(minutes=6)
    recorder.asked.clear()
    recorder.most = 0
    gate = recorder.gate = asyncio.Event()
    key = await cameras.feature.async_export("Alex", stretch=(camera, now() - 900, now()))
    await cameras.until(lambda: recorder.now)
    await house.set("hall_motion", "off")
    await house.set("hall_motion", "on")
    await clock.on(seconds=50)
    # the video of the new report waits for its turn
    await cameras.until(lambda: cameras.feature._turns["ask", recorder.key]._waiters)
    assert recorder.now == 1
    gate.set()
    await packed(cameras, key)
    await cameras.done(clock, 60)
    assert recorder.most == 1 and len(recorder.asked) == 4
    # the report did not have to wait for the end of the export
    assert round(recorder.asked[1][1] - recorder.asked[1][0]) == 35
    assert cameras.reports[0]["takes"][0]["source"] == "recorder"


async def test_it_goes_after_five_minutes_and_with_a_stop(house: House, cameras: Cameras, clock) -> None:
    await begin(house, cameras, clock)
    kept = set(cameras.files())
    key = await cameras.feature.async_export("Alex", [cameras.report["id"]])
    await packed(cameras, key)
    assert len(cameras.files()) == len(kept) + 1
    await clock.on(minutes=4)
    cameras.feature.export_fetched(key)
    await clock.on(minutes=4)
    assert cameras.feature.export_file(key)
    await clock.on(minutes=2)
    await cameras.quiet()
    assert not cameras.feature.exports and set(cameras.files()) == kept
    await packed(cameras, await cameras.feature.async_export("Alex", [cameras.report["id"]]))
    await house.stop()
    assert set(cameras.files()) == kept


async def test_a_stop_while_it_is_packed(house: House, cameras: Cameras, clock, recorder: FakeRecorder) -> None:
    camera = await begin(house, cameras, clock)
    kept = set(cameras.files())
    recorder.gate = asyncio.Event()
    await cameras.feature.async_export("Alex", stretch=(camera, now() - 400, now()))
    await cameras.until(lambda: recorder.now)
    await house.restart()
    await cameras.ready()
    assert set(cameras.files()) == kept and cameras.feature.exports == {}
