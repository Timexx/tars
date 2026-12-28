"""Eye against a real stream: the stream component of Home Assistant reads the invented hallway over HTTP.

Time is real here, the stream runs in threads of its own. Segments are short, so that the tests are.
"""

from __future__ import annotations

import asyncio
import inspect
import threading
import time
from collections.abc import AsyncGenerator, Iterator
from dataclasses import fields
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pytest_asyncio

pytest.importorskip("homeassistant")

import av
import numpy as np
from homeassistant import loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.components import stream
from homeassistant.components.camera import Camera, CameraEntityFeature, async_get_image
from homeassistant.components.camera.const import DATA_CAMERA_PREFS, DATA_COMPONENT
from homeassistant.components.camera.prefs import CameraPreferences
from homeassistant.components.stream.core import IdleTimer, Part, Segment, StreamOutput
from homeassistant.components.stream.hls import HlsStreamOutput
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.tars.cameras import eye as module
from custom_components.tars.cameras.errors import NotThere
from custom_components.tars.cameras.eye import Eye, join, mute
from dev.custom_components.demo_home import picture

CAMERA = "camera.hallway_camera"
SEGMENT = 2  # seconds


class Source:
    """A camera in the network: MPEG-TS with sound, in real time, for every reader."""

    def __init__(self) -> None:
        self.down = self.closed = False
        source = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if source.down:
                    self.send_error(503)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "video/mp2t")
                self.end_headers()
                encoder, began, frames = picture.Encoder(), time.monotonic(), 0
                try:
                    while not (source.down or source.closed):
                        if data := encoder.frame(picture.draw("hallway", datetime.now(), True, frames / picture.FPS)):
                            self.wfile.write(data)
                        frames += 1
                        time.sleep(max(0, began + frames / picture.FPS - time.monotonic()))
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    encoder.close()

            def log_message(self, *_args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/hallway.ts"

    def close(self) -> None:
        self.closed = True
        self.server.shutdown()
        self.server.server_close()


class Fake(Camera):
    """A camera entity of Home Assistant, without a platform around it."""

    def __init__(self, hass: HomeAssistant, entity_id: str, url: str | None) -> None:
        super().__init__()
        self.hass, self.entity_id, self.url = hass, entity_id, url
        self.platform = SimpleNamespace(platform_name="generic")  # local, see saves
        self.answer: bytes | Exception = picture.jpeg(picture.draw("hallway", datetime.now(), False, 0))
        self.slow = 0.0
        if url:
            self._attr_supported_features = CameraEntityFeature.STREAM

    async def stream_source(self) -> str | None:
        return self.url

    async def async_camera_image(self, width=None, height=None) -> bytes | None:
        await asyncio.sleep(self.slow)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def async_write_ha_state(self) -> None:
        pass


@pytest_asyncio.fixture
async def hass(tmp_path: Path) -> AsyncGenerator[HomeAssistant]:
    """Home Assistant with the stream component and no web server, in real time."""
    home = HomeAssistant(str(tmp_path))
    loader.async_setup(home)
    home.config_entries = ConfigEntries(home, {})
    await async_load_base_functionality(home)
    home.auth = await auth_manager_from_config(home, [], [])
    home.config.allowlist_external_dirs = {str(tmp_path.resolve())}
    home.set_state(CoreState.running)
    home.http = Mock()
    assert await stream.async_setup(home, {"stream": {"segment_duration": SEGMENT, "part_duration": 0.5}})
    home.config.components.add("stream")
    preferences = CameraPreferences(home)
    await preferences.async_load()
    home.data[DATA_CAMERA_PREFS] = preferences
    await loader.async_get_integration(home, "generic")
    cameras: dict[str, Fake] = {}
    home.data[DATA_COMPONENT] = Mock(get_entity=cameras.get)
    home.data["cameras"] = cameras
    yield home
    await home.async_stop(force=True)


@pytest.fixture
def source() -> Iterator[Source]:
    served = Source()
    yield served
    served.close()


def add(hass: HomeAssistant, url: str | None, entity_id: str = CAMERA) -> Fake:
    camera = hass.data["cameras"][entity_id] = Fake(hass, entity_id, url)
    hass.states.async_set(entity_id, "idle")
    return camera


def workers() -> int:
    return sum(thread.name == "stream_worker" and thread.is_alive() for thread in threading.enumerate())


async def until(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "it did not happen"
        await asyncio.sleep(0.05)


def seconds_of(path: Path) -> float:
    with av.open(str(path)) as video:
        return video.duration / av.time_base


def kinds(path: Path) -> list[str]:
    with av.open(str(path)) as video:
        return [each.type for each in video.streams]


def faststart(path: Path) -> bool:
    data = path.read_bytes()
    return 0 < data.find(b"moov") < data.find(b"mdat") and b"moof" not in data


def leftovers(folder: Path) -> list[str]:
    return [path.name for path in folder.iterdir() if ".part" in path.name or path.suffix == ".tmp"]


# ---------------------------------------------------------------- what it is


async def test_photo(hass, monkeypatch):
    camera = add(hass, None)
    eye = Eye(hass, CAMERA)
    assert await eye.photo() == camera.answer

    camera.answer = RuntimeError("rtsp://192.0.2.7/an-address-with-a-password is away")
    with pytest.raises(NotThere) as failed:
        await eye.photo()
    assert (failed.value.code, str(failed.value)) == ("offline", "offline")
    assert failed.value.__suppress_context__, "the address of the camera must not show up in a log"

    camera.answer = b""
    with pytest.raises(NotThere):
        await eye.photo()

    monkeypatch.setattr(module, "PHOTO_SECONDS", 0.2)
    camera.answer, camera.slow = b"picture", 5
    with pytest.raises(NotThere):
        await eye.photo()

    camera.slow = 0
    hass.states.async_set(CAMERA, "unavailable")
    with pytest.raises(NotThere):
        await eye.photo()
    with pytest.raises(NotThere):
        await Eye(hass, "camera.nobody").photo()


async def test_how_it_films_and_whether_it_saves(hass):
    add(hass, None)
    assert Eye(hass, CAMERA).how == "photos"
    add(hass, "http://127.0.0.1:1/x.ts")
    assert Eye(hass, CAMERA).how == "video"

    for domain in ("generic", "ring", "ffmpeg", "local_file"):
        await loader.async_get_integration(hass, domain)
    entry = ConfigEntry(
        data={}, domain="generic", title="x", version=1, minor_version=1, source="user", unique_id=None, options={},
        discovery_keys={}, subentries_data=(), state=ConfigEntryState.LOADED,
    )  # fmt: skip
    hass.config_entries._entries[entry.entry_id] = entry
    registry = er.async_get(hass)

    def camera(platform: str, key: str, battery: bool = False) -> Eye:
        device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("x", key)})
        found = registry.async_get_or_create("camera", platform, key, device_id=device.id)
        if battery:
            registry.async_get_or_create("sensor", platform, f"{key}_battery", device_id=device.id,
                                         original_device_class="battery")  # fmt: skip
        return Eye(hass, found.entity_id)

    assert not camera("generic", "a").saves
    assert not camera("local_file", "b").saves  # local_polling
    assert not camera("ffmpeg", "c").saves  # says nothing, a helper for what is at home
    assert camera("generic", "d", battery=True).saves
    assert camera("ring", "e").saves  # through a cloud
    assert camera("nobody_knows", "f").saves
    assert Eye(hass, "camera.nobody").saves


# ---------------------------------------------------------------- the seconds before


async def test_watching_keeps_the_stream_and_lets_go(hass, source, monkeypatch):
    monkeypatch.setattr(stream, "OUTPUT_IDLE_TIMEOUT", 1)
    monkeypatch.setattr(stream, "OUTPUT_STARTUP_TIMEOUT", 3)
    monkeypatch.setattr(module, "WAKE", 0.2)
    camera = add(hass, source.url)
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    eye.watch(True)
    await until(lambda: camera.stream and camera.stream.outputs().get("hls") and workers() == 1)
    await asyncio.sleep(5)  # longer than Home Assistant keeps a stream nobody asked for
    assert camera.stream.outputs()["hls"].last_segment is not None and workers() == 1
    assert not camera.stream.dynamic_stream_settings.preload_stream, "the choice of the user stays as it is"

    eye.watch(False)
    await until(lambda: workers() == 0)
    assert dict(camera.stream.outputs()) == {}

    # somebody is watching: their stream goes on when we let go
    eye.watch(True)
    await until(lambda: camera.stream.outputs().get("hls") is not None)
    camera.stream.endpoint_url("hls")
    eye.watch(False)
    await asyncio.sleep(0.5)
    assert camera.stream.outputs().get("hls") is not None and workers() == 1

    await eye.stop()
    assert eye._watching is None and not eye._releasing
    eye.watch(True)
    assert eye._watching is None, "a stopped eye stays shut"


async def test_a_battery_is_never_kept_running(hass, source, monkeypatch):
    camera = add(hass, source.url)
    monkeypatch.setattr(Eye, "saves", property(lambda self: True))
    monkeypatch.setattr(module, "WAKE", 0.1)
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    await asyncio.sleep(0.5)
    assert camera.stream is None and workers() == 0
    await eye.stop()


async def test_a_stream_that_is_down_is_pushed_again(hass, source, monkeypatch):
    monkeypatch.setattr(module, "WAKE", 0.2)
    monkeypatch.setattr(module, "RETRY", (1.0, 2.0))
    camera = add(hass, source.url)
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    await until(lambda: camera.stream and camera.stream.outputs().get("hls")
                and camera.stream.outputs()["hls"].last_segment)  # fmt: skip
    source.down = True
    await until(lambda: not camera.stream.available)
    source.down = False
    # Home Assistant alone would wait 10 seconds and more
    await until(lambda: camera.stream.available, 6)
    await eye.stop()
    await until(lambda: workers() == 0)


async def test_an_eye_on_a_camera_that_is_not_there_yet(hass, source, monkeypatch):
    monkeypatch.setattr(module, "RETRY", (0.1, 0.2))
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    await asyncio.sleep(0.3)
    camera = add(hass, source.url)  # appears later, and filming is noticed
    monkeypatch.setattr(module, "WAKE", 0.2)
    await until(lambda: camera.stream is not None and workers() == 1)
    await eye.stop()


# ---------------------------------------------------------------- recording


async def test_recording_begins_with_the_seconds_before(hass, source, tmp_path):
    add(hass, source.url)
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    await asyncio.sleep(16)
    target = tmp_path / "shelf" / "a1b2c3d4e5f6g7h8"
    target.parent.mkdir()
    began = time.monotonic()
    await eye.record(target, 3)
    took = time.monotonic() - began
    length = seconds_of(target)
    assert 3 + 9 <= length <= 3 + module.LOOKBACK + 2 * SEGMENT + 2, length
    assert took < 3 + module.TAIL + SEGMENT + 3, took
    assert kinds(target) == ["video", "audio"], "the sound is taken out by mute, not here"
    with av.open(str(target)) as video:
        assert video.streams.video[0].codec_context.name == "h264"
    assert faststart(target) and leftovers(target.parent) == []
    mute(target)
    assert kinds(target) == ["video"] and seconds_of(target) == pytest.approx(length, abs=0.3)
    await eye.stop()
    await until(lambda: workers() == 0)


async def test_recording_without_watching(hass, source, tmp_path):
    camera = add(hass, source.url)
    eye = Eye(hass, CAMERA)
    assert eye.longer(5) is False
    target = tmp_path / "video"
    await eye.record(target, 4)
    assert 1.5 <= seconds_of(target) <= 4 + module.TAIL + 1, seconds_of(target)
    assert dict(camera.stream.outputs()) == {}, "nothing of ours is left"
    await until(lambda: workers() == 0)
    assert eye.longer(5) is False


async def test_longer_moves_the_end(hass, source, tmp_path):
    add(hass, source.url)
    eye = Eye(hass, CAMERA)
    target = tmp_path / "video"
    began = time.monotonic()
    recording = asyncio.create_task(eye.record(target, 3))
    await asyncio.sleep(2)
    assert eye.longer(5) is True
    await recording
    assert time.monotonic() - began >= 7
    assert seconds_of(target) >= 4.5, seconds_of(target)


async def test_five_minutes_at_most(hass, source, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "LONGEST", 3)
    add(hass, source.url)
    eye = Eye(hass, CAMERA)
    recording = asyncio.create_task(eye.record(tmp_path / "video", 100))
    await asyncio.sleep(1)
    assert eye.longer(100) is True
    async with asyncio.timeout(3 + module.TAIL + 3):
        await recording


async def test_somebody_else_is_recording(hass, source, tmp_path):
    camera = add(hass, source.url)
    own = await camera.async_create_stream()
    theirs = asyncio.create_task(own.async_record(str(tmp_path / "theirs.mp4"), duration=4, lookback=0))
    await asyncio.sleep(0.5)
    eye = Eye(hass, CAMERA)
    # no time left when they are done: nothing
    with pytest.raises(NotThere) as failed:
        await eye.record(tmp_path / "too_late", 0)
    assert failed.value.code == "offline"
    await eye.record(tmp_path / "video", 8)  # waits, then films what is left
    assert seconds_of(tmp_path / "video") >= 2
    await theirs
    assert seconds_of(tmp_path / "theirs.mp4") >= 2


async def test_two_recordings_one_after_the_other(hass, source, tmp_path):
    add(hass, source.url)
    eye = Eye(hass, CAMERA)
    await asyncio.gather(eye.record(tmp_path / "one", 3), eye.record(tmp_path / "two", 9))
    assert seconds_of(tmp_path / "one") >= 1 and seconds_of(tmp_path / "two") >= 3


async def test_stop_ends_and_writes_what_is_running(hass, source, tmp_path):
    camera = add(hass, source.url)
    eye = Eye(hass, CAMERA)
    eye.watch(True)
    target = tmp_path / "video"
    recording = asyncio.create_task(eye.record(target, 60))
    await asyncio.sleep(5)
    async with asyncio.timeout(10):
        await eye.stop()
    await recording
    assert seconds_of(target) >= 2 and leftovers(tmp_path) == []
    await until(lambda: workers() == 0)
    assert dict(camera.stream.outputs()) == {}
    with pytest.raises(NotThere):
        await eye.record(target, 3)


async def test_a_recording_that_is_cancelled_leaves_nothing(hass, source, tmp_path):
    camera = add(hass, source.url)
    recording = asyncio.create_task(Eye(hass, CAMERA).record(tmp_path / "video", 30))
    await asyncio.sleep(4)
    recording.cancel()
    with pytest.raises(asyncio.CancelledError):
        await recording
    await until(lambda: workers() == 0)
    await asyncio.sleep(0.5)
    assert list(tmp_path.glob("video*")) == [] and dict(camera.stream.outputs()) == {}


async def test_a_stream_that_is_stopped_under_the_recording(hass, source, tmp_path):
    camera = add(hass, source.url)
    eye = Eye(hass, CAMERA)
    target = tmp_path / "video"
    recording = asyncio.create_task(eye.record(target, 30))
    await asyncio.sleep(4)
    await camera.stream.stop()  # for example when the integration of the camera is loaded again
    async with asyncio.timeout(module.GRACE + 5):
        await recording
    assert seconds_of(target) >= 1 and leftovers(tmp_path) == []


async def test_no_picture_from_the_camera(hass, source, tmp_path, monkeypatch):
    add(hass, source.url)
    source.down = True
    eye = Eye(hass, CAMERA)
    with pytest.raises(NotThere) as failed:
        await eye.record(tmp_path / "video", 2)
    assert failed.value.code == "offline"
    assert list(tmp_path.glob("video*")) == []
    add(hass, None, "camera.photo_only")
    with pytest.raises(NotThere):
        await Eye(hass, "camera.photo_only").record(tmp_path / "video", 2)


async def test_a_changed_home_assistant(hass, source, tmp_path, monkeypatch):
    camera = add(hass, source.url)
    own = await camera.async_create_stream()
    monkeypatch.setattr(own, "async_record", lambda video_path: None)  # other parameters than today
    with pytest.raises(NotThere) as failed:
        await Eye(hass, CAMERA).record(tmp_path / "video", 2)
    assert failed.value.code == "changed"


@pytest.mark.parametrize(("missed", "asked"), [(0, 10), (3, 14), (20, 30)])
def test_what_was_missed_is_asked_for_as_well(missed, asked):
    """Another recording had to end first. Whole segments, so it is a little more."""
    hls = SimpleNamespace(target_duration=2, last_segment=None)
    assert module._lookback(hls, missed) == asked and module._lookback(None, missed) == 0


def test_what_eye_asks_home_assistant_for():
    """An update that changes one of these has to be looked at in cameras/eye.py."""

    def parameters(function) -> list[str]:
        return list(inspect.signature(function).parameters)

    assert parameters(stream.Stream.async_record) == ["self", "video_path", "duration", "lookback"]
    assert parameters(stream.Stream.add_provider)[:2] == ["self", "fmt"]
    assert parameters(stream.Stream.remove_provider) == ["self", "provider"]
    assert parameters(stream.Stream.update_source) == ["self", "new_source"]
    assert parameters(async_get_image)[:3] == ["hass", "entity_id", "timeout"]
    for owner, name in (
        (stream.Stream, "outputs"), (stream.Stream, "start"), (stream.Stream, "available"),
        (IdleTimer, "awake"), (StreamOutput, "cleanup"), (HlsStreamOutput, "target_duration"),
        (StreamOutput, "last_segment"), (Segment, "complete"), (Camera, "async_create_stream"), (Camera, "stream_source"),
    ):  # fmt: skip
        assert hasattr(owner, name), f"{owner.__name__}.{name} is gone"
    assert {"duration"} <= {field.name for field in fields(Part)}
    assert {"parts"} <= {field.name for field in fields(Segment)}


# ---------------------------------------------------------------- files


def film(path: Path, seconds: int = 2, sound: bool = True, width: int = 320, form: str = "mp4") -> Path:
    with av.open(str(path), "w", format=form) as output:
        video = output.add_stream("libx264", rate=10)
        video.width, video.height, video.pix_fmt = width, 240, "yuv420p"
        # a whole picture every second, as cameras send it
        video.codec_context.gop_size = 10
        audio = output.add_stream("aac", rate=16000) if sound else None
        if audio:
            audio.layout = "mono"
        heard = 0
        for number in range(seconds * 10):
            frame = av.VideoFrame.from_ndarray(np.full((240, width, 3), number * 7 % 255, np.uint8), format="rgb24")
            frame.pts = number
            for packet in video.encode(frame):
                output.mux(packet)
            while audio and heard < (number + 1) * 1600:
                tone = av.AudioFrame.from_ndarray(
                    (0.03 * np.sin(np.arange(1024) * 0.17)).astype(np.float32)[None], format="fltp", layout="mono"
                )
                tone.sample_rate, tone.pts = 16000, heard
                heard += 1024
                for packet in audio.encode(tone):
                    output.mux(packet)
        for packet in video.encode():
            output.mux(packet)
        for packet in audio.encode() if audio else []:
            output.mux(packet)
    return path


def packets(path: Path) -> list[bytes]:
    with av.open(str(path)) as video:
        return [bytes(each) for each in video.demux(video.streams.video[0]) if each.size]


@pytest.mark.parametrize("form", ["mp4", "mpegts"])
def test_mute_takes_the_sound_and_nothing_else(tmp_path, form):
    path = film(tmp_path / "video", form=form)
    before = packets(path)
    mute(path)
    assert kinds(path) == ["video"] and faststart(path) and leftovers(tmp_path) == []
    if form == "mp4":
        assert packets(path) == before, "nothing is encoded anew"


def test_mute_leaves_a_silent_video_as_it_is(tmp_path):
    path = film(tmp_path / "video", sound=False)
    before = path.read_bytes()
    mute(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("content", [b"", b"no video at all" * 100])
def test_mute_fails_closed(tmp_path, content):
    path = tmp_path / "video"
    path.write_bytes(content)
    with pytest.raises(NotThere) as failed:
        mute(path)
    assert failed.value.code == "sound" and list(tmp_path.iterdir()) == []


def test_mute_fails_closed_when_the_sound_cannot_be_taken_out(tmp_path, monkeypatch):
    path = film(tmp_path / "video")

    def broken(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(module, "_remux", broken)
    with pytest.raises(NotThere):
        mute(path)
    assert list(tmp_path.iterdir()) == []


def test_mute_of_sound_only_and_of_nothing(tmp_path):
    path = tmp_path / "video"
    with av.open(str(path), "w", format="mp4") as output:
        audio = output.add_stream("aac", rate=16000)
        audio.layout = "mono"
        tone = av.AudioFrame.from_ndarray(np.zeros((1, 1024), np.float32), format="fltp", layout="mono")
        tone.sample_rate, tone.pts = 16000, 0
        for packet in [*audio.encode(tone), *audio.encode()]:
            output.mux(packet)
    with pytest.raises(NotThere):
        mute(path)
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(NotThere):
        mute(tmp_path / "missing")


def test_join_puts_one_behind_the_other(tmp_path):
    parts = [film(tmp_path / "a", 2), film(tmp_path / "b", 3, form="mpegts")]
    join(parts, tmp_path / "joined")
    assert seconds_of(tmp_path / "joined") == pytest.approx(5, abs=0.4)
    assert kinds(tmp_path / "joined") == ["video", "audio"] and faststart(tmp_path / "joined")
    assert len(packets(tmp_path / "joined")) == 50
    assert leftovers(tmp_path) == []


def shades(path: Path) -> list[int]:
    """The grey of every picture, in the order in which they are seen."""
    with av.open(str(path)) as video:
        return [int(frame.to_ndarray(format="gray")[120, 160]) for frame in video.decode(video=0)]


@pytest.mark.parametrize("form", ["mp4", "mpegts"])
@pytest.mark.parametrize("sound", [True, False])
def test_join_takes_only_the_new_end_of_the_last_one(tmp_path, form, sound):
    """The second recording begins with the seconds before the movement, which the first one has already."""
    first, second = film(tmp_path / "a", 3, sound), film(tmp_path / "b", 5, sound, form=form)
    join([first, second], tmp_path / "joined", 2)
    seen, before, after = shades(tmp_path / "joined"), shades(first), shades(second)
    # nothing is missing, and only as much is there twice as a video needs to begin with a whole picture
    more = len(seen) - len(before)
    assert 20 <= more <= 20 + 12 and seen[: len(before)] == pytest.approx(before, abs=2)
    assert seen[len(before) :] == pytest.approx(after[-more:], abs=2)
    assert seconds_of(tmp_path / "joined") == pytest.approx(len(seen) / 10, abs=0.3)
    assert kinds(tmp_path / "joined") == (["video", "audio"] if sound else ["video"]) and leftovers(tmp_path) == []


def test_join_with_all_of_the_last_one(tmp_path):
    parts = [film(tmp_path / "a", 2), film(tmp_path / "b", 3)]
    for last in (3, 100, None):
        join(parts, tmp_path / "joined", last)
        assert len(packets(tmp_path / "joined")) == 50


def test_join_refuses_what_does_not_go_together(tmp_path):
    parts = [film(tmp_path / "a", 1), film(tmp_path / "b", 1, width=640)]
    with pytest.raises(NotThere) as failed:
        join(parts, tmp_path / "joined")
    assert failed.value.code == "changed"
    (tmp_path / "c").write_bytes(b"nonsense")
    with pytest.raises(NotThere):
        join([tmp_path / "c"], tmp_path / "joined")
    assert not (tmp_path / "joined").exists() and leftovers(tmp_path) == []
