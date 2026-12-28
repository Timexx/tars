"""Recorders that can be asked for what they have filmed: UniFi Protect, Reolink and Frigate behind one interface.

Each one reaches into the integration that is already set up. It has no login of its own and stores nothing. These are
insides of other integrations, which an update can change: then it says so with NotThere("changed") and TARS keeps the
video it filmed itself. Exceptions carry no addresses, several of them would have passwords in them.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing, asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .errors import Nothing, NotThere
from .eye import join

PHOTO_SECONDS = 15
# a video may take this long, plus this much for every second of it
VIDEO_SECONDS, VIDEO_PER_SECOND = 120, 2
VIDEO_BYTES = 4 * 1024**3  # an hour of a sharp camera
PHOTO_BYTES = 20 * 1024**2
CHUNK = 256 * 1024


class Recorder(Protocol):
    by: str  # as people call it
    key: str  # one request at a time for each

    async def photo(self, at: float) -> bytes: ...

    async def video(self, start: float, end: float, target: Path) -> None: ...


@asynccontextmanager
async def _asking(seconds: float) -> AsyncIterator[None]:
    """Whatever a recorder or its integration raises becomes one of the two answers TARS knows."""
    try:
        async with asyncio.timeout(seconds):
            yield
    except NotThere:
        raise
    except (AttributeError, KeyError, TypeError, ImportError):
        raise NotThere("changed") from None
    except Exception:  # noqa: BLE001, every library has its own, and their messages hold addresses
        raise NotThere("recorder") from None


class _Adapter:
    by = ""
    platform = ""

    def __init__(self, hass: HomeAssistant, entry: er.RegistryEntry) -> None:
        self.hass = hass
        self.key = entry.config_entry_id or ""
        self.entity_id = entry.entity_id

    def _config_entry(self) -> ConfigEntry:
        found = self.hass.config_entries.async_get_entry(self.key)
        if found is None or found.domain != self.platform or found.state is not ConfigEntryState.LOADED:
            raise NotThere("recorder")
        return found

    def _device(self) -> dr.DeviceEntry:
        entry = er.async_get(self.hass).async_get(self.entity_id)
        device = dr.async_get(self.hass).async_get(entry.device_id) if entry and entry.device_id else None
        if device is None:
            raise NotThere("recorder")
        return device

    def usable(self) -> bool:
        """It can be asked for videos, as far as can be told without asking it."""
        raise NotImplementedError

    async def _photo(self, at: float) -> bytes | None:
        raise NotImplementedError

    async def _video(self, start: float, end: float, target: Path) -> None:
        raise NotImplementedError

    async def photo(self, at: float) -> bytes:
        async with _asking(PHOTO_SECONDS):
            picture = await self._photo(at)
        if not picture:
            raise Nothing
        return picture

    async def video(self, start: float, end: float, target: Path) -> None:
        """The video from `start` to `end` as an mp4 in `target`. It may have sound, see eye.mute()."""
        target = Path(target)
        raw = target.with_name(target.name + ".rec.part")
        try:
            async with _asking(VIDEO_SECONDS + VIDEO_PER_SECOND * max(end - start, 0)):
                await self._video(start, end, raw)
            if not await self.hass.async_add_executor_job(_size, raw):
                raise Nothing
            try:
                await self.hass.async_add_executor_job(join, [raw], target)
            except NotThere:
                raise NotThere("recorder") from None  # what it sent is no video
        finally:
            await self.hass.async_add_executor_job(_remove, raw)

    async def _to_disk(self, path: Path, chunks: AsyncIterator[bytes]) -> None:
        file = await self.hass.async_add_executor_job(path.open, "wb")
        try:
            size = 0
            async for chunk in chunks:
                size += len(chunk)
                if size > VIDEO_BYTES:
                    raise NotThere("recorder")
                await self.hass.async_add_executor_job(file.write, chunk)
        finally:
            await self.hass.async_add_executor_job(file.close)


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def _remove(path: Path) -> None:
    with suppress(OSError):
        path.unlink(missing_ok=True)


class UniFiProtect(_Adapter):
    """Needs the local user of Protect in Home Assistant: the public interface has no recordings."""

    by = "UniFi Protect"
    platform = "unifiprotect"

    def _camera(self) -> Any:
        api = self._config_entry().runtime_data.api
        if api.is_public_only:
            raise NotThere("recorder")
        entry = er.async_get(self.hass).async_get(self.entity_id)
        mac = next(
            (value for kind, value in self._device().connections if kind == dr.CONNECTION_NETWORK_MAC),
            entry.unique_id.split("_")[0],
        )
        camera = api.bootstrap.get_device_from_mac(mac)
        if camera is None or not camera.can_read_media(api.bootstrap.auth_user):
            raise NotThere("recorder")
        return camera

    def usable(self) -> bool:
        return hasattr(self._camera(), "get_video")

    async def _photo(self, at: float) -> bytes | None:
        return await self._camera().get_snapshot(dt=datetime.fromtimestamp(at, UTC))

    async def _video(self, start: float, end: float, target: Path) -> None:
        size = 0

        async def count(_total: int, chunk: bytes | None) -> None:
            nonlocal size
            size += len(chunk or b"")
            if size > VIDEO_BYTES:
                raise NotThere("recorder")

        try:
            await self._camera().get_video(
                datetime.fromtimestamp(start, UTC),
                datetime.fromtimestamp(end, UTC),
                output_file=target,
                iterator_callback=count,
            )
        except NotThere:
            raise
        except Exception as error:
            if "Status: 404" in str(error):  # how Protect says that nothing was recorded then
                raise Nothing from None
            raise


class Reolink(_Adapter):
    """A camera or a recorder with storage. Recordings come over the Baichuan protocol of the integration.

    The library asks a recorder for one download at a time, so a playback somebody is watching in Home Assistant is
    not cut off: we wait for it, and are told to try later if it takes too long.
    """

    by = "Reolink"
    platform = "reolink"

    def _channel(self) -> tuple[Any, int]:
        from homeassistant.components.reolink.util import get_device_uid_and_ch

        host = self._config_entry().runtime_data.host
        _uid, channel, chime = get_device_uid_and_ch(self._device().identifiers, host)
        if channel is None or chime:
            raise NotThere("recorder")
        return host, channel

    def usable(self) -> bool:
        host, channel = self._channel()
        # as the media browser of the integration decides it
        return bool(host.api.supported(channel, "replay") and host.api.hdd_info)

    async def _clock(self, api: Any) -> Callable[[float], datetime]:
        """What the clock of the camera showed at a moment. It files its recordings by that, without a zone."""
        if api.time() is None:
            await api.async_get_time()
        zone: tzinfo | None = api.timezone()
        if zone is None:
            raise NotThere("recorder")
        ahead = api.time().replace(tzinfo=None) - datetime.now(zone).replace(tzinfo=None)
        wrong = timedelta(seconds=round(ahead.total_seconds()))
        return lambda at: (datetime.fromtimestamp(at, zone).replace(tzinfo=None) + wrong).replace(microsecond=0)

    def _ffmpeg(self) -> str:
        from homeassistant.components.ffmpeg import get_ffmpeg_manager

        return get_ffmpeg_manager(self.hass).binary

    @asynccontextmanager
    async def _nothing_there(self) -> AsyncIterator[None]:
        from reolink_aio.exceptions import NoDataError, UnexpectedDataError

        try:
            yield
        except NoDataError:
            raise Nothing from None
        except UnexpectedDataError as error:
            if "no video" in str(error) or "i-frame" in str(error):
                raise Nothing from None
            raise

    async def _photo(self, at: float) -> bytes | None:
        host, channel = self._channel()
        clock = await self._clock(host.api)
        async with self._nothing_there():
            return await host.api.baichuan.snapshot_past(channel, clock(at), "main", self._ffmpeg())

    async def _video(self, start: float, end: float, target: Path) -> None:
        host, channel = self._channel()
        clock = await self._clock(host.api)
        async with self._nothing_there():
            recording = host.api.baichuan.stream_mp4(channel, clock(start), clock(end), "main", self._ffmpeg())
            async with aclosing(recording) as chunks:
                await self._to_disk(target, chunks)


class Frigate(_Adapter):
    """Frigate, through the client of its integration (installed with HACS)."""

    by = "Frigate"
    platform = "frigate"

    def _camera(self) -> tuple[ConfigEntry, Any, str]:
        entry = self._config_entry()
        data = self.hass.data["frigate"][entry.entry_id]
        parts = er.async_get(self.hass).async_get(self.entity_id).unique_id.split(":", 2)
        # birdseye is all cameras in one picture and has no recordings
        if len(parts) != 3 or parts[1] != "camera" or parts[2] == "birdseye":
            raise NotThere("recorder")
        return entry, data, parts[2]

    def usable(self) -> bool:
        _entry, data, name = self._camera()
        record = data.get("config", {}).get("cameras", {}).get(name, {}).get("record", {})
        return data["client"] is not None and record.get("enabled", True) is not False

    @asynccontextmanager
    async def _get(self, path: Callable[[str], str]) -> AsyncIterator[Any]:
        from aiohttp import ClientTimeout
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        from yarl import URL

        entry, data, name = self._camera()
        client = data["client"]
        url = URL(f"{str(entry.data['url']).rstrip('/')}/api/{path(quote(name, safe=''))}", encoded=True)
        async with async_get_clientsession(self.hass).get(
            url,
            headers=await client.get_auth_headers(),
            ssl=client.validate_ssl,
            timeout=ClientTimeout(total=None),  # ours is around it
        ) as response:
            if response.status in (400, 404):  # how it says that nothing was recorded then
                raise Nothing
            if response.status != 200:
                raise NotThere("recorder")
            yield response

    async def _photo(self, at: float) -> bytes | None:
        async with self._get(lambda camera: f"{camera}/recordings/{at:.3f}/snapshot.jpg") as response:
            picture = bytearray()
            async for chunk in response.content.iter_chunked(CHUNK):
                picture += chunk
                if len(picture) > PHOTO_BYTES:
                    raise NotThere("recorder")
            return bytes(picture)

    async def _video(self, start: float, end: float, target: Path) -> None:
        async with self._get(lambda camera: f"{camera}/start/{start:.3f}/end/{end:.3f}/clip.mp4") as response:
            await self._to_disk(target, response.content.iter_chunked(CHUNK))


_MAKERS: dict[str, type[_Adapter]] = {kind.platform: kind for kind in (UniFiProtect, Reolink, Frigate)}


def away(hass: HomeAssistant, entity_id: str) -> bool:
    """The integration of its recorder is just starting or has no connection, so nobody can tell yet what it has."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or entry.disabled_by or entry.platform not in _MAKERS:
        return False
    found = hass.config_entries.async_get_entry(entry.config_entry_id or "")
    return found is not None and not found.disabled_by and found.state is not ConfigEntryState.LOADED


def recorder_of(hass: HomeAssistant, entity_id: str) -> Recorder | None:
    """The recorder behind a camera. None: there is none, or it can't be asked for videos."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or (maker := _MAKERS.get(entry.platform)) is None:
        return None
    adapter = maker(hass, entry)
    try:
        return adapter if adapter.usable() else None
    except Exception:  # noqa: BLE001, not set up, or not as it was: TARS films by itself
        return None
