"""UniFi Protect, Reolink and Frigate: what we ask their integrations and libraries for, and what we make of the answers.

The behaviour is tried against small stand-ins, the calls against the real libraries, so that an update which changes
them is noticed. Never tried with a real Reolink or Frigate.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio

pytest.importorskip("homeassistant")

import aiohttp
import av
import numpy as np
from aiohttp import web

from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.tars.cameras import recorders
from custom_components.tars.cameras.errors import Nothing, NotThere
from custom_components.tars.cameras.recorders import recorder_of

START = datetime(2026, 7, 14, 1, 30, tzinfo=UTC).timestamp()
END = START + 35
MAC = "00:00:5e:00:53:01"
SECRET = "rtsp://192.0.2.7/an-address-with-a-password"
PICTURE = b"\xff\xd8 a picture"


def clip(path: Path) -> None:
    """A short video, as a recorder would send it."""
    with av.open(str(path), "w", format="mp4") as output:
        video = output.add_stream("libx264", rate=10)
        video.width, video.height, video.pix_fmt = 160, 90, "yuv420p"
        for number in range(10):
            frame = av.VideoFrame.from_ndarray(np.zeros((90, 160, 3), np.uint8), format="rgb24")
            frame.pts = number
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)


@pytest.fixture(scope="module")
def footage(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    clip(path)
    return path.read_bytes()


@pytest_asyncio.fixture
async def hass(tmp_path: Path) -> AsyncGenerator[HomeAssistant]:
    home = HomeAssistant(str(tmp_path))
    loader.async_setup(home)
    home.config_entries = ConfigEntries(home, {})
    await async_load_base_functionality(home)
    yield home
    await home.async_stop(force=True)


def setup(hass: HomeAssistant, platform: str, runtime: Any = None, data: dict | None = None,
          unique_id: str = "u", connections: set | None = None, identifiers: set | None = None,
          state: ConfigEntryState = ConfigEntryState.LOADED) -> tuple[str, ConfigEntry]:  # fmt: skip
    """A camera of an integration that is set up, as far as the adapters look at it."""
    entry = ConfigEntry(
        data=data or {}, domain=platform, title="x", version=1, minor_version=1, source="user", unique_id=None,
        options={}, discovery_keys={}, subentries_data=(), state=state,
    )  # fmt: skip
    entry.runtime_data = runtime
    hass.config_entries._entries[entry.entry_id] = entry
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers=identifiers or {(platform, unique_id)},
        connections=connections or set(),
    )
    camera = er.async_get(hass).async_get_or_create("camera", platform, unique_id, config_entry=entry,
                                                    device_id=device.id)  # fmt: skip
    return camera.entity_id, entry


def no_files(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir() if path.is_file())


# ---------------------------------------------------------------- UniFi Protect


class ProtectCamera:
    def __init__(self, footage: bytes) -> None:
        self.footage, self.reads, self.raises = footage, True, None
        self.asked: list[tuple] = []

    def can_read_media(self, user: Any) -> bool:
        return self.reads

    async def get_snapshot(self, dt: datetime | None = None) -> bytes | None:
        self.asked.append(("photo", dt))
        if self.raises:
            raise self.raises
        return PICTURE if self.footage else None

    async def get_video(self, start, end, output_file=None, iterator_callback=None) -> None:
        self.asked.append(("video", start, end))
        if self.raises:
            output_file.write_bytes(b"half")
            raise self.raises
        await iterator_callback(len(self.footage), self.footage)
        output_file.write_bytes(self.footage)


def protect(hass: HomeAssistant, camera: ProtectCamera, public: bool = False, found: bool = True, **more: Any) -> str:
    macs: list[str] = []
    api = SimpleNamespace(
        is_public_only=public,
        bootstrap=SimpleNamespace(
            auth_user=object(), get_device_from_mac=lambda mac: macs.append(mac) or (camera if found else None)
        ),
    )
    entity_id, _entry = setup(hass, "unifiprotect", SimpleNamespace(api=api), unique_id="00005E005301_0",
                              connections={("mac", MAC)}, **more)  # fmt: skip
    return entity_id


async def test_unifi_protect(hass, footage, tmp_path):
    camera = ProtectCamera(footage)
    recorder = recorder_of(hass, protect(hass, camera))
    assert (recorder.by, bool(recorder.key)) == ("UniFi Protect", True)
    assert await recorder.photo(START) == PICTURE
    target = tmp_path / "video"
    await recorder.video(START, END, target)
    with av.open(str(target)) as video:
        assert [each.type for each in video.streams] == ["video"]
    assert no_files(tmp_path) == ["video"]
    moment = datetime.fromtimestamp(START, UTC)
    assert camera.asked == [("photo", moment), ("video", moment, moment + timedelta(seconds=35))]


@pytest.mark.parametrize("why", ["public", "rights", "unknown", "not_loaded"])
async def test_unifi_protect_that_cannot_be_asked(hass, footage, why):
    camera = ProtectCamera(footage)
    camera.reads = why != "rights"
    state = ConfigEntryState.SETUP_RETRY if why == "not_loaded" else ConfigEntryState.LOADED
    assert recorder_of(hass, protect(hass, camera, public=why == "public", found=why != "unknown", state=state)) is None


@pytest.mark.parametrize(
    ("raises", "wanted", "code"),
    [
        (RuntimeError(f"Request failed: {SECRET} - Status: 404 - Reason: none"), Nothing, "recorder"),
        (RuntimeError(f"Request failed: {SECRET} - Status: 500"), NotThere, "recorder"),
        (AttributeError("renamed"), NotThere, "changed"),
        (TypeError("another parameter"), NotThere, "changed"),
        (KeyError("gone"), NotThere, "changed"),
        (TimeoutError(), NotThere, "recorder"),
    ],
)
async def test_unifi_protect_says_no(hass, footage, tmp_path, raises, wanted, code):
    camera = ProtectCamera(footage)
    recorder = recorder_of(hass, protect(hass, camera))
    camera.raises = raises
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert (type(failed.value), failed.value.code, str(failed.value)) == (wanted, code, code)
    assert failed.value.__suppress_context__ or failed.value.__context__ is None, "addresses must not reach a log"
    assert no_files(tmp_path) == []


async def test_unifi_protect_answers_nothing_or_nonsense(hass, footage, tmp_path):
    camera = ProtectCamera(footage)
    recorder = recorder_of(hass, protect(hass, camera))
    camera.footage = b""
    with pytest.raises(Nothing):
        await recorder.video(START, END, tmp_path / "video")
    with pytest.raises(Nothing):
        await recorder.photo(START)
    camera.footage = b"no video" * 100
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert failed.value.code == "recorder" and no_files(tmp_path) == []


async def test_a_video_that_is_too_large(hass, footage, tmp_path, monkeypatch):
    monkeypatch.setattr(recorders, "VIDEO_BYTES", 10)
    recorder = recorder_of(hass, protect(hass, ProtectCamera(footage)))
    with pytest.raises(NotThere):
        await recorder.video(START, END, tmp_path / "video")
    assert no_files(tmp_path) == []


async def test_a_recorder_that_takes_for_ever(hass, footage, tmp_path, monkeypatch):
    monkeypatch.setattr(recorders, "VIDEO_SECONDS", 0.1)
    monkeypatch.setattr(recorders, "VIDEO_PER_SECOND", 0)
    camera = ProtectCamera(footage)
    recorder = recorder_of(hass, protect(hass, camera))

    async def never(*_args, **_kwargs) -> None:
        await asyncio.sleep(60)

    camera.get_video = never
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert failed.value.code == "recorder"


# ---------------------------------------------------------------- Reolink


class Baichuan:
    def __init__(self, footage: bytes) -> None:
        self.footage, self.raises = footage, None
        self.asked: list[tuple] = []

    async def snapshot_past(self, channel, time, snapType="sub", ffmpeg="ffmpeg") -> bytes:  # noqa: N803
        self.asked.append(("photo", channel, time, snapType, ffmpeg))
        if self.raises:
            raise self.raises
        return PICTURE

    async def stream_mp4(self, channel, start, end, stream="sub", ffmpeg="ffmpeg") -> AsyncIterator[bytes]:
        self.asked.append(("video", channel, start, end, stream, ffmpeg))
        for position in range(0, len(self.footage), 100):
            yield self.footage[position : position + 100]
        if self.raises:
            raise self.raises


ZONE = ZoneInfo("Europe/Berlin")


def reolink(hass: HomeAssistant, baichuan: Baichuan, monkeypatch, supported: bool = True, storage: bool = True,
            device: str = "nvr_ch2", behind: int = 0, zone: Any = ZONE) -> str:  # fmt: skip
    """`behind`: how many seconds the clock of the camera is wrong."""
    monkeypatch.setattr(recorders.Reolink, "_ffmpeg", lambda self: "ffmpeg")
    api = SimpleNamespace(
        supported=lambda channel, capability: supported and capability == "replay" and channel == 2,
        hdd_info=[{"size": 1}] if storage else [],
        timezone=lambda: zone,
        time=lambda: datetime.now(ZONE).replace(tzinfo=None).replace(tzinfo=zone) - timedelta(seconds=behind),
        async_get_time=AsyncMock(),
        baichuan=baichuan,
        channel_for_uid=lambda uid: 2,
    )
    host = SimpleNamespace(api=api, unique_id="nvr")
    entity_id, _entry = setup(hass, "reolink", SimpleNamespace(host=host), unique_id=device)
    return entity_id


@pytest.mark.parametrize(("device", "behind"), [("nvr_ch2", 0), ("nvr_ch2", 90), ("nvr_SOMEUID", 0)])
async def test_reolink(hass, footage, tmp_path, monkeypatch, device, behind):
    baichuan = Baichuan(footage)
    recorder = recorder_of(hass, reolink(hass, baichuan, monkeypatch, device=device, behind=behind))
    assert (recorder.by, bool(recorder.key)) == ("Reolink", True)
    assert await recorder.photo(START) == PICTURE
    await recorder.video(START, END, tmp_path / "video")
    assert no_files(tmp_path) == ["video"]
    # 01:30 UTC is 03:30 in the summer of Berlin, on the clock of the camera
    wall = datetime(2026, 7, 14, 3, 30) - timedelta(seconds=behind)
    assert baichuan.asked[0][:2] == ("photo", 2) and abs((baichuan.asked[0][2] - wall).total_seconds()) <= 1
    _kind, channel, start, end, stream, ffmpeg = baichuan.asked[1]
    assert (channel, stream, ffmpeg, start.tzinfo, end.tzinfo) == (2, "main", "ffmpeg", None, None)
    assert abs((start - wall).total_seconds()) <= 1 and (end - start).total_seconds() == 35


@pytest.mark.parametrize(
    "how", [{"supported": False}, {"storage": False}, {"device": "nvr"}, {"device": "nvr_chime3"}]
)
async def test_reolink_that_cannot_be_asked(hass, footage, monkeypatch, how):
    assert recorder_of(hass, reolink(hass, Baichuan(footage), monkeypatch, **how)) is None


async def test_reolink_says_no(hass, footage, tmp_path, monkeypatch):
    from reolink_aio.exceptions import NoDataError, ReolinkTimeoutError, UnexpectedDataError

    baichuan = Baichuan(footage)
    recorder = recorder_of(hass, reolink(hass, baichuan, monkeypatch))
    for raises, wanted, code in (
        (NoDataError("none"), Nothing, "recorder"),
        (UnexpectedDataError("Media stream has no video frames"), Nothing, "recorder"),
        (UnexpectedDataError("Media stream does not contain an i-frame to convert"), Nothing, "recorder"),
        (UnexpectedDataError("something else"), NotThere, "recorder"),
        (ReolinkTimeoutError(f"no answer from {SECRET}"), NotThere, "recorder"),
        (AttributeError("renamed"), NotThere, "changed"),
    ):
        baichuan.raises = raises
        with pytest.raises(NotThere) as failed:
            await recorder.video(START, END, tmp_path / "video")
        assert (type(failed.value), failed.value.code) == (wanted, code), raises
        assert no_files(tmp_path) == [], "half a video is no video"
        with pytest.raises(NotThere):
            await recorder.photo(START)


async def test_reolink_without_a_clock(hass, footage, tmp_path, monkeypatch):
    recorder = recorder_of(hass, reolink(hass, Baichuan(footage), monkeypatch, zone=None))
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert failed.value.code == "recorder"


# ---------------------------------------------------------------- Frigate


class FrigateServer:
    def __init__(self, footage: bytes) -> None:
        self.footage, self.status = footage, 200
        self.asked: list[tuple[str, str | None]] = []

    async def answer(self, request: web.Request) -> web.Response:
        self.asked.append((request.raw_path, request.headers.get("Authorization")))
        if self.status != 200:
            return web.Response(status=self.status, text="No recordings found for the specified time range")
        return web.Response(body=self.footage if request.raw_path.endswith(".mp4") else PICTURE)


@pytest_asyncio.fixture
async def frigate_server(footage, monkeypatch) -> AsyncGenerator[tuple[FrigateServer, str]]:
    served = FrigateServer(footage)
    app = web.Application()
    app.router.add_get("/{path:.*}", served.answer)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    async with aiohttp.ClientSession() as session:
        monkeypatch.setattr(aiohttp_client, "async_get_clientsession", lambda hass: session)
        yield served, f"http://127.0.0.1:{port}/behind/"
    await runner.cleanup()


def frigate(hass: HomeAssistant, url: str, camera: str = "front door", record: bool | None = True,
            kind: str = "camera") -> str:  # fmt: skip
    client = SimpleNamespace(validate_ssl=True, get_auth_headers=AsyncMock(return_value={"Authorization": "Bearer x"}))
    config = {"cameras": {camera: {} if record is None else {"record": {"enabled": record}}}}
    number = len(hass.config_entries.async_entries("frigate"))
    entity_id, entry = setup(hass, "frigate", data={"url": url}, unique_id=f"e{number}:{kind}:{camera}")
    hass.data.setdefault("frigate", {})[entry.entry_id] = {"client": client, "config": config}
    return entity_id


async def test_frigate(hass, tmp_path, frigate_server):
    served, url = frigate_server
    recorder = recorder_of(hass, frigate(hass, url))
    assert (recorder.by, bool(recorder.key)) == ("Frigate", True)
    assert await recorder.photo(START) == PICTURE
    await recorder.video(START, END, tmp_path / "video")
    assert no_files(tmp_path) == ["video"]
    assert served.asked == [
        (f"/behind/api/front%20door/recordings/{START:.3f}/snapshot.jpg", "Bearer x"),
        (f"/behind/api/front%20door/start/{START:.3f}/end/{END:.3f}/clip.mp4", "Bearer x"),
    ]


async def test_frigate_a_name_cannot_leave_its_place(hass, frigate_server):
    served, url = frigate_server
    await recorder_of(hass, frigate(hass, url, camera="../config?x=1")).photo(START)
    assert served.asked[0][0].startswith("/behind/api/..%2Fconfig%3Fx%3D1/recordings/")


@pytest.mark.parametrize(("status", "wanted"), [(400, Nothing), (404, Nothing), (401, NotThere), (500, NotThere)])
async def test_frigate_says_no(hass, tmp_path, frigate_server, status, wanted):
    served, url = frigate_server
    recorder = recorder_of(hass, frigate(hass, url))
    served.status = status
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert type(failed.value) is wanted and failed.value.code == "recorder"
    with pytest.raises(wanted):
        await recorder.photo(START)
    assert no_files(tmp_path) == []


async def test_frigate_that_is_not_there(hass, tmp_path, frigate_server):
    recorder = recorder_of(hass, frigate(hass, "http://127.0.0.1:1"))
    with pytest.raises(NotThere) as failed:
        await recorder.video(START, END, tmp_path / "video")
    assert failed.value.code == "recorder" and failed.value.__suppress_context__


async def test_frigate_that_cannot_be_asked(hass, frigate_server):
    _served, url = frigate_server
    assert recorder_of(hass, frigate(hass, url, record=False)) is None
    assert recorder_of(hass, frigate(hass, url, camera="birdseye")) is None
    assert recorder_of(hass, frigate(hass, url, record=None)) is not None
    entity_id = frigate(hass, url, camera="garage")
    hass.data["frigate"].clear()  # an integration that looks different
    assert recorder_of(hass, entity_id) is None


async def test_no_recorder(hass):
    entity_id, _entry = setup(hass, "generic")
    assert recorder_of(hass, entity_id) is None
    assert recorder_of(hass, "camera.nobody") is None


async def test_an_integration_that_changes_after_we_looked(hass, footage, tmp_path):
    camera = ProtectCamera(footage)
    entity_id = protect(hass, camera)
    recorder = recorder_of(hass, entity_id)
    entry = hass.config_entries.async_entries("unifiprotect")[0]
    entry.runtime_data = object()
    for ask in (recorder.photo(START), recorder.video(START, END, tmp_path / "video")):
        with pytest.raises(NotThere) as failed:
            await ask
        assert failed.value.code == "changed"


# ---------------------------------------------------------------- the real libraries


def parameters(function: Any) -> list[str]:
    return list(inspect.signature(function).parameters)


def test_uiprotect_still_has_what_we_call():
    from uiprotect import ProtectApiClient
    from uiprotect.data import Bootstrap, Camera

    changed = "uiprotect has changed: look at UniFiProtect in cameras/recorders.py"
    assert {"start", "end", "output_file", "iterator_callback"} <= set(parameters(Camera.get_video)), changed
    assert parameters(Camera.get_video)[1:3] == ["start", "end"], changed
    assert "dt" in parameters(Camera.get_snapshot), changed
    assert parameters(Camera.can_read_media) == ["self", "user"], changed
    assert parameters(Bootstrap.get_device_from_mac) == ["self", "mac"], changed
    assert "auth_user" in Bootstrap.model_fields or hasattr(Bootstrap, "auth_user"), changed
    assert isinstance(ProtectApiClient.is_public_only, property) and hasattr(ProtectApiClient, "bootstrap"), changed
    assert "Status: %s" in inspect.getsource(ProtectApiClient.request.__globals__["BaseApiClient"]._raise_for_status), (
        "uiprotect words the answer 404 differently: that means nothing was recorded"
    )


def test_reolink_aio_still_has_what_we_call():
    from reolink_aio import exceptions
    from reolink_aio.api import Host
    from reolink_aio.baichuan import media_decoder
    from reolink_aio.baichuan.baichuan import Baichuan as Real

    changed = "reolink-aio has changed: look at Reolink in cameras/recorders.py"
    assert parameters(Real.stream_mp4) == ["self", "channel", "start", "end", "stream", "ffmpeg"], changed
    assert parameters(Real.snapshot_past) == ["self", "channel", "time", "snapType", "ffmpeg"], changed
    assert inspect.isasyncgenfunction(Real.stream_mp4), changed
    assert parameters(Host.supported)[1:3] == ["channel", "capability"], changed
    assert parameters(Host.timezone) == parameters(Host.time) == ["self"], changed
    assert inspect.iscoroutinefunction(Host.async_get_time) and isinstance(Host.hdd_info, property), changed
    assert issubclass(exceptions.NoDataError, exceptions.ReolinkError), changed
    assert issubclass(exceptions.UnexpectedDataError, exceptions.ReolinkError), changed
    source = inspect.getsource(media_decoder)
    assert "has no video" in source and "i-frame" in source, "it words an empty recording differently"


def test_home_assistant_still_has_what_we_call():
    from homeassistant.components.ffmpeg import get_ffmpeg_manager
    from homeassistant.components.reolink.host import ReolinkHost
    from homeassistant.components.reolink.util import ReolinkData, get_device_uid_and_ch
    from homeassistant.components.unifiprotect.data import ProtectData

    changed = "an integration of Home Assistant has changed: look at cameras/recorders.py"
    # its annotations name types that only exist for type checkers, so inspect.signature cannot read them
    code = get_device_uid_and_ch.__code__
    assert code.co_varnames[: code.co_argcount] == ("identifiers", "host"), changed
    host = Mock(unique_id="nvr")
    assert get_device_uid_and_ch({("reolink", "nvr_ch3")}, host)[1:] == (3, False), changed
    assert get_device_uid_and_ch({("reolink", "nvr")}, host)[1] is None, changed
    assert "host" in ReolinkData.__dataclass_fields__ and isinstance(ReolinkHost.api, property), changed
    assert "self.api = protect" in inspect.getsource(ProtectData.__init__), changed
    assert callable(get_ffmpeg_manager)
