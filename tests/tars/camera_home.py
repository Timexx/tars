"""Cameras for tests: they film nothing, but take as long as real ones, and say what was asked of them."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from house import House

from custom_components.tars.cameras.errors import NotThere
from custom_components.tars.features import camera as feature
from custom_components.tars.features.camera import Camera

SOUND = b"<sound>"


class FakeEye:
    """`Eye` of cameras/eye.py. What it films has sound in it until somebody takes it out."""

    known: dict[str, FakeEye] = {}
    # set by a test: camera entity -> code of what goes wrong
    broken: dict[str, str] = {}
    battery: set[str] = set()

    def __init__(self, hass: Any, entity_id: str) -> None:
        self.hass, self.entity_id = hass, entity_id
        self.watched, self.stopped = False, False
        self.photos, self.films = 0, 0
        self._end: float | None = None
        self.known[entity_id] = self

    @property
    def how(self) -> str:
        state = self.hass.states.get(self.entity_id)
        return "video" if state and state.attributes.get("supported_features") else "photos"

    @property
    def saves(self) -> bool:
        return self.entity_id in self.battery

    async def photo(self) -> bytes:
        if code := self.broken.get(self.entity_id):
            raise NotThere(code)
        self.photos += 1
        return f"photo {self.photos}".encode()

    def watch(self, on: bool) -> None:
        self.watched = on

    async def record(self, target: Path, seconds: float) -> None:
        if code := self.broken.get(self.entity_id):
            raise NotThere(code)
        loop = self.hass.loop
        self._end = loop.time() + seconds
        try:
            while (left := self._end - loop.time()) > 0 and not self.stopped:
                await asyncio.sleep(left)
        finally:
            self._end = None
        if self.stopped:
            raise NotThere("offline")
        self.films += 1
        target.write_bytes(f"film {self.films} ".encode() + SOUND)

    def longer(self, seconds: float) -> bool:
        if self._end is None:
            return False
        self._end = max(self._end, self.hass.loop.time() + seconds)
        return True

    async def stop(self) -> None:
        self.stopped = True


class FakeRecorder:
    """`Recorder` of cameras/recorders.py. `answers`: what it does next, the last one again and again."""

    by, key = "UniFi Protect", "recorder"

    def __init__(self) -> None:
        self.asked: list[tuple[float, float]] = []
        self.answers: list[Any] = [b"recorder "]

    async def video(self, start: float, end: float, target: Path) -> None:
        self.asked.append((start, end))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        target.write_bytes(answer + SOUND)

    async def photo(self, at: float) -> bytes:
        return b"photo of the recorder"


def mute(path: Path) -> None:
    if FakeEye.broken.get("sound"):
        path.unlink()
        raise NotThere("sound")
    path.write_bytes(path.read_bytes().replace(SOUND, b""))


def join(parts: list[Path], target: Path) -> None:
    target.write_bytes(b"".join(part.read_bytes() for part in parts))


class Cameras:
    """The feature of a house with invented cameras. Make it before `house.begin("camera", ...)`."""

    def __init__(self, house: House, media: Path, monkeypatch: Any) -> None:
        self.house, self.hass = house, house.hass
        FakeEye.known, FakeEye.broken, FakeEye.battery = {}, {}, set()
        # camera entity -> its recorder
        self.recorders: dict[str, FakeRecorder] = {}
        self.media = media
        house.hass.config.media_dirs = {"local": str(media)}
        media.mkdir(exist_ok=True)
        live = {
            "eye": SimpleNamespace(Eye=FakeEye, mute=mute, join=join),
            "recorders": SimpleNamespace(recorder_of=lambda hass, entity: self.recorders.get(entity)),
        }
        self.loaded: list[str] = []

        async def load(hass: Any, name: str) -> Any:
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
            return len(feature._work) == len(feature._filming)

        await self.until(still)
        await self.hass.async_block_till_done()

    def files(self) -> dict[str, bytes]:
        return {
            str(file.relative_to(self.media)): file.read_bytes() for file in sorted(self.media.rglob("*")) if file.is_file()
        }
