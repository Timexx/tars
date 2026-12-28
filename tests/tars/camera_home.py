"""Cameras for tests: they film nothing, but take as long as real ones, and say what was asked of them.

`FakeEye` behaves like `Eye` of cameras/eye.py where the feature can notice it: one recording at a time, `longer` sets a new
end and says no once the recording is over, `stop` ends a recording and still writes it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from house import House

from custom_components.tars.cameras.errors import NotThere
from custom_components.tars.features import camera as feature
from custom_components.tars.features.camera import Camera

SOUND = b"<sound>"


def how_of(hass: Any, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return "video" if state and state.attributes.get("supported_features") else "photos"


class FakeEye:
    """`Eye` of cameras/eye.py. What it films has sound in it until somebody takes it out."""

    known: dict[str, FakeEye] = {}
    made: list[FakeEye] = []
    # set by a test: camera entity -> code with which its videos fail, also "sound" and "join"
    broken: dict[str, str] = {}
    # cameras that give no photo
    blind: set[str] = set()
    battery: set[str] = set()
    # camera entity -> its photo, or the file of its video, only comes when the test says so
    slow: dict[str, asyncio.Event] = {}
    writing: dict[str, asyncio.Event] = {}

    def __init__(self, hass: Any, entity_id: str) -> None:
        self.hass, self.entity_id = hass, entity_id
        self.watched, self.stopped = False, False
        self.photos, self.films = 0, 0
        # how long each recording was, in seconds, and how late it began
        self.lengths: list[float] = []
        self.missed: list[float] = []
        self._end: float | None = None
        self._turn = asyncio.Lock()
        self._wake = asyncio.Event()
        self.known[entity_id] = self
        self.made.append(self)

    @property
    def how(self) -> str:
        return how_of(self.hass, self.entity_id)

    @property
    def saves(self) -> bool:
        return self.entity_id in self.battery

    @property
    def records(self) -> bool:
        return self._end is not None

    async def photo(self) -> bytes:
        if gate := self.slow.get(self.entity_id):
            await gate.wait()
        if self.entity_id in self.blind:
            raise NotThere("offline")
        self.photos += 1
        return f"photo {self.photos}".encode()

    def watch(self, on: bool) -> None:
        self.watched = on and not self.stopped

    async def record(self, target: Path, seconds: float, missed: float = 0) -> None:
        if self.stopped or self.how != "video":
            raise NotThere("offline")
        loop = self.hass.loop
        # as the real one: the end counts from the call, also while another recording has its turn first
        end = loop.time() + seconds
        async with self._turn:
            if self.stopped or (begun := loop.time()) >= end:
                raise NotThere("offline")
            self._end = end
            try:
                while not self.stopped and (left := self._end - loop.time()) > 0:
                    self._wake.clear()
                    with suppress(TimeoutError):
                        async with asyncio.timeout(left):
                            await self._wake.wait()
            finally:
                self._end = None
            self.lengths.append(loop.time() - begun)
            self.missed.append(missed)
            if code := self.broken.get(self.entity_id):
                raise NotThere(code)
            if gate := self.writing.get(self.entity_id):
                await gate.wait()
            self.films += 1
            target.write_bytes(f"film {self.films} ".encode() + SOUND)

    def longer(self, seconds: float) -> bool:
        if self._end is None or self.hass.loop.time() >= self._end:
            return False
        self._end = self.hass.loop.time() + seconds
        self._wake.set()
        return True

    async def stop(self) -> None:
        self.stopped, self.watched = True, False
        self._wake.set()
        async with self._turn:
            pass


class FakeRecorder:
    """`Recorder` of cameras/recorders.py. `answers`: what it does next, the last one again and again."""

    by = "UniFi Protect"

    def __init__(self, key: str = "recorder") -> None:
        self.key = key
        self.asked: list[tuple[float, float]] = []
        # when it was asked
        self.times: list[float] = []
        self.answers: list[Any] = [b"recorder "]
        self.picture: Any = b"photo of the recorder"
        # it only answers when the test says so
        self.gate: asyncio.Event | None = None
        self.now = 0
        self.most = 0

    async def video(self, start: float, end: float, target: Path) -> None:
        self.asked.append((start, end))
        self.times.append(datetime.now(UTC).timestamp())
        self.now += 1
        self.most = max(self.most, self.now)
        try:
            if self.gate:
                target.write_bytes(b"half " + SOUND)
                await self.gate.wait()
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, Exception):
                raise answer
            target.write_bytes(answer + SOUND)
        finally:
            self.now -= 1

    async def photo(self, at: float) -> bytes:
        if isinstance(self.picture, Exception):
            raise self.picture
        return self.picture


def mute(path: Path) -> None:
    if FakeEye.broken.get("sound"):
        path.unlink()
        raise NotThere("sound")
    path.write_bytes(path.read_bytes().replace(SOUND, b""))


def join(parts: list[Path], target: Path, last: float | None = None) -> None:
    if FakeEye.broken.get("join"):
        raise NotThere(FakeEye.broken["join"])
    target.write_bytes(b"".join(part.read_bytes() for part in parts))


class Cameras:
    """The feature of a house with invented cameras. Make it before `house.begin("camera", ...)`."""

    def __init__(self, house: House, media: Path, monkeypatch: Any) -> None:
        self.house, self.hass = house, house.hass
        FakeEye.known, FakeEye.made, FakeEye.broken, FakeEye.blind, FakeEye.battery = {}, [], {}, set(), set()
        FakeEye.slow, FakeEye.writing = {}, {}
        # camera entity -> its recorder, and those whose integration has no connection
        self.recorders: dict[str, FakeRecorder] = {}
        self.away: set[str] = set()
        self.media = media
        house.hass.config.media_dirs = {"local": str(media)}
        media.mkdir(exist_ok=True)
        live = {
            "eye": SimpleNamespace(Eye=FakeEye, how_of=lambda hass, entity: how_of(hass, entity), mute=mute, join=join),
            "recorders": SimpleNamespace(
                recorder_of=lambda hass, entity: None if entity in self.away else self.recorders.get(entity),
                away=lambda hass, entity: entity in self.away,
            ),
        }
        self.loaded: list[str] = []
        # set by a test: a file of a video that never comes
        self.held = False
        # set by a test: loading fails
        self.missing = False

        async def load(hass: Any, name: str) -> Any:
            if self.missing:
                raise ImportError("No module named av")
            self.loaded.append(name.rpartition(".")[2])
            return live[name.rpartition(".")[2]]

        monkeypatch.setattr(feature, "async_import_module", load)

    @property
    def feature(self) -> Camera:
        assert self.house.tars
        return self.house.tars.features["camera"]  # type: ignore[return-value]

    @property
    def reports(self) -> list[dict[str, Any]]:
        return self.feature.book.page(None, 100)[0]

    @property
    def report(self) -> dict[str, Any]:
        """The only one there is."""
        [report] = self.reports
        return report

    @property
    def take(self) -> dict[str, Any]:
        [take] = self.report["takes"]
        return take

    def eye(self, name: str) -> FakeEye:
        return FakeEye.known[f"camera.{name}"]

    async def until(self, true: Callable[[], Any]) -> None:
        """Wait for what happens beside the clock, on the disk."""
        for _ in range(1000):
            if true():
                return
            await asyncio.sleep(0.002)
        raise AssertionError("it never happened")

    async def ready(self) -> None:
        await self.until(lambda: self.feature.shelf and self.feature._live and not self.feature._preparing)
        await self.hass.async_block_till_done()

    async def quiet(self) -> None:
        """Until nothing is being written any more. Recordings go on."""

        def still() -> bool:
            feature = self.feature
            writing = [task for task in feature._work if task.get_name().rpartition(" ")[2] not in ("film", "shot")]
            # what is being put on the shelf belongs to a recording that is over
            return all(task.done() for task in writing) and not any(
                film.over and not self.held for film in feature._filming
            )

        await self.until(still)
        for _ in range(3):
            await asyncio.sleep(0.003)
        await self.hass.async_block_till_done()

    async def passes(self, clock: Any, seconds: int) -> None:
        """Second by second, so that what is written on the way is done before time goes on."""
        for _ in range(seconds):
            await clock.on(seconds=1)
            await self.quiet()

    async def photographed(self, clock: Any) -> None:
        """Second by second until cameras that only have photos have given all of theirs."""
        for _ in range(60):
            await self.passes(clock, 1)
            if not self.feature._shooting:
                return
        raise AssertionError("it never ended")

    async def done(self, clock: Any, seconds: float = 40) -> None:
        """Let every recording end and be put on the shelf."""
        await clock.on(seconds=seconds)
        await self.until(lambda: not self.feature._filming)
        await self.quiet()

    async def move(self, name: str = "hall_motion") -> None:
        """This sensor sees something new."""
        if self.house.now(name).state == "on":
            await self.house.set(name, "off")
        await self.house.set(name, "on")
        await self.quiet()

    def files(self) -> dict[str, bytes]:
        return {
            str(file.relative_to(self.media)): file.read_bytes()
            for file in sorted(self.media.rglob("*"))
            if file.is_file()
        }

    def halves(self) -> list[str]:
        """What is half written."""
        return [name for name in self.files() if name.endswith((".part", ".tmp"))]


@pytest.fixture
def cameras(house: House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cameras:
    return Cameras(house, tmp_path / "media", monkeypatch)


async def flat(
    house: House, cameras: Cameras, *, platform: str = "test", streams: bool = True, **options: Any
) -> None:
    """A hallway with a sensor, a door and a camera, and a kitchen with a sensor. The guard and the cameras are on."""
    sensors = [
        house.sensor("hall_motion", "hallway"),
        house.sensor("front_door", "hallway", "door"),
        house.sensor("kitchen_motion", "kitchen"),
    ]
    camera = house.camera("hall_camera", "hallway", streams=streams, platform=platform)
    await house.begin(
        "guard", "camera",
        guard={"sensors": sensors, "calm": 10},
        camera={"cameras": [{"id": camera, "rooms": []}], **options},
    )  # fmt: skip
    await cameras.ready()


async def watch(house: House, cameras: Cameras, clock: Any) -> None:
    """Everybody leaves, and the guard begins to watch."""
    await house.mode("away")
    await clock.on(minutes=11)
    await cameras.quiet()
    assert cameras.feature.films() == "watch"


async def people(house: House, **states: str) -> None:
    """The persons of Home Assistant and where they are."""
    for name, state in states.items():
        house.hass.states.async_set(f"person.{name}", state)
    await house.hass.async_block_till_done()
