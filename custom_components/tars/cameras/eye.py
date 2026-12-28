"""One camera, live: a photo, its own recording and the seconds before it. docs/cameras.md.

Everything goes through the camera and stream components of Home Assistant, so it works with every maker. Nothing here
writes a picture, a name or an address to the log, and no exception carries any of them.
"""

from __future__ import annotations

import asyncio
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.components.camera import CameraEntityFeature, async_get_image, get_camera_from_entity_id
from homeassistant.components.camera.const import DATA_COMPONENT
from homeassistant.components.stream.const import HLS_PROVIDER, RECORDER_PROVIDER
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_loaded_integration

from .book import BEFORE as LOOKBACK  # the seconds before a video, as far as the stream was kept running
from .book import LONGEST as LIMIT  # no video is longer than this, the seconds before included
from .book import ONE_GO as LONGEST  # recording time
from .errors import NotThere

if TYPE_CHECKING:
    from homeassistant.components.camera import Camera
    from homeassistant.components.stream import Stream, StreamOutput

PHOTO_SECONDS = 8
TAIL = 1.5  # Home Assistant hands out a stream in parts of about a second: without this the last one is missing
WAKE = 10.0  # how often a watched stream is looked after. Home Assistant ends one nobody asked for in 30 seconds
RETRY = (5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 300.0)  # pauses before a stream is started again
ANSWER = 15  # how long a camera may take to say where its stream is
GRACE = 20  # how long Home Assistant may take to write the file after a recording was told to end


@dataclass
class _Span:
    """The recording that runs, in the time of the event loop."""

    end: float
    limit: float
    over: bool = False


def how_of(hass: HomeAssistant, entity_id: str) -> Literal["video", "photos"]:
    """What a camera can do by itself."""
    component = hass.data.get(DATA_COMPONENT)
    if entity := component.get_entity(entity_id) if component else None:
        features = entity.supported_features
    else:  # the registry knows it as well while the camera is away
        entry = er.async_get(hass).async_get(entity_id)
        features = entry.supported_features if entry else 0
    return "video" if features & CameraEntityFeature.STREAM else "photos"


class Eye:
    """One camera of Home Assistant."""

    def __init__(self, hass: HomeAssistant, entity_id: str) -> None:
        self.hass = hass
        self.entity_id = entity_id
        self._stopped = False
        self._watching: asyncio.Task[None] | None = None
        self._held: tuple[Stream, StreamOutput, bool] | None = None  # the stream we keep awake, and whether we began it
        self._releasing: set[asyncio.Task[None]] = set()
        self._turn = asyncio.Lock()  # one recording at a time
        self._span: _Span | None = None

    # ------------------------------------------------------------ what it is

    def _entity(self) -> Any:
        component = self.hass.data.get(DATA_COMPONENT)
        return component.get_entity(self.entity_id) if component else None

    @property
    def how(self) -> Literal["video", "photos"]:
        return how_of(self.hass, self.entity_id)

    @property
    def saves(self) -> bool:
        """It runs on a battery or sends through a cloud: never keep it running."""
        registry = er.async_get(self.hass)
        entry = registry.async_get(self.entity_id)
        if entry and entry.device_id:
            for other in er.async_entries_for_device(registry, entry.device_id, include_disabled_entities=True):
                if (other.device_class or other.original_device_class) == "battery":
                    return True
        if entry:
            platform = entry.platform
        elif (entity := self._entity()) and entity.platform:
            platform = entity.platform.platform_name
        else:
            return True  # nothing is known about it
        try:
            iot_class = async_get_loaded_integration(self.hass, platform).iot_class
        except Exception:  # noqa: BLE001, not loaded or nothing known: rather leave it alone
            return True
        # none at all: helpers of the core such as ffmpeg, which talk to what is at home
        return iot_class is not None and not iot_class.startswith("local")

    # ------------------------------------------------------------ photo

    async def photo(self) -> bytes:
        """The picture the camera has now."""
        state = self.hass.states.get(self.entity_id)
        if state is None or state.state == "unavailable":
            raise NotThere("offline")
        try:
            async with asyncio.timeout(PHOTO_SECONDS):
                image = await async_get_image(self.hass, self.entity_id, timeout=PHOTO_SECONDS)
        except Exception:  # noqa: BLE001, whatever an integration raises: there is no picture
            raise NotThere("offline") from None
        if not image.content:
            raise NotThere("offline")
        return image.content

    # ------------------------------------------------------------ the seconds before

    @callback
    def watch(self, on: bool) -> None:
        """Keep the stream running, so that the seconds before a recording are there. Never for one that saves."""
        if on:
            if self._watching is None and not self._stopped:
                self._watching = self.hass.async_create_background_task(self._watch(), "tars camera watch")
            return
        if self._watching is not None:
            self._watching.cancel()
            self._watching = None
        self._release()

    async def _watch(self) -> None:
        loop = self.hass.loop
        failures = 0
        again: float | None = None  # when a stream that is down gets its next push
        while True:
            pause = WAKE
            try:
                stream = await self._keep()
                if stream is None or stream.available:
                    failures, again = 0, None
                elif again is None:
                    again = loop.time() + RETRY[0]
                elif loop.time() >= again:
                    # Home Assistant tries by itself, but waits longer every time and never shorter again
                    failures += 1
                    again = loop.time() + RETRY[min(failures, len(RETRY) - 1)]
                    await self._restart(stream)
            except Exception:  # noqa: BLE001, the camera or its integration is away. No address goes to the log
                pause = RETRY[min(failures, len(RETRY) - 1)]
                failures += 1
            await asyncio.sleep(pause)

    async def _keep(self) -> Stream | None:
        """Ask for the stream once more, so that it does not end."""
        if self.how != "video" or self.saves:
            self._release()
            return None
        _camera, stream = await self._stream()
        provider = stream.outputs().get(HLS_PROVIDER)
        if self._held is None or provider is None or self._held[1] is not provider:
            ours = provider is None
            provider = stream.add_provider(HLS_PROVIDER)
            self._held = (stream, provider, ours)
        await stream.start()
        if stream.outputs().get(HLS_PROVIDER) is provider:
            provider.idle_timer.awake()
        return stream

    async def _restart(self, stream: Stream) -> None:
        async with asyncio.timeout(ANSWER):
            source = await get_camera_from_entity_id(self.hass, self.entity_id).stream_source()
        if source:
            stream.update_source(source)

    @callback
    def _release(self) -> None:
        """Let go of the stream. What somebody else uses goes on."""
        if self._held is None:
            return
        stream, provider, ours = self._held
        outputs = stream.outputs()
        if RECORDER_PROVIDER in outputs and self._span is not None:
            return  # our own recording needs it, it calls again when it is done
        self._held = None
        if (
            not ours
            or outputs.get(HLS_PROVIDER) is not provider
            or RECORDER_PROVIDER in outputs
            or stream.access_token  # somebody has its address, and so may be watching
            or stream.dynamic_stream_settings.preload_stream
        ):
            return  # unused, Home Assistant ends it by itself
        task = self.hass.async_create_task(stream.remove_provider(provider), "tars camera release")
        self._releasing.add(task)
        task.add_done_callback(self._releasing.discard)

    async def _stream(self) -> tuple[Camera, Stream]:
        try:
            camera = get_camera_from_entity_id(self.hass, self.entity_id)
            async with asyncio.timeout(ANSWER):
                stream = await camera.async_create_stream()
        except Exception:  # noqa: BLE001, off, away or its integration says no
            raise NotThere("offline") from None
        if stream is None:
            raise NotThere("offline")
        return camera, stream

    # ------------------------------------------------------------ recording

    async def record(self, target: Path, seconds: float, missed: float = 0) -> None:
        """Film into `target`: the seconds before if the stream was running, then `seconds` from now. Ends by itself.

        `missed`: so long ago it should have begun. The sound of the camera is still in it, see mute(). While somebody
        else records the same stream, for example an automation, this waits; the seconds before cover what was missed.
        """
        if self._stopped or self.how != "video":
            raise NotThere("offline")
        called = self.hass.loop.time()
        limit = called + LONGEST + TAIL
        span = _Span(end=min(called + max(seconds, 0) + TAIL, limit), limit=limit)
        async with self._turn:
            if self._stopped:
                raise NotThere("offline")
            self._span = span
            try:
                await self._record(Path(target), span, called - missed)
            except (AttributeError, KeyError, TypeError, ImportError):
                raise NotThere("changed") from None  # Home Assistant is different from what this was made for
            finally:
                self._span = None
                if self._watching is None:
                    self._release()

    async def _record(self, target: Path, span: _Span, called: float) -> None:
        loop = self.hass.loop
        _camera, stream = await self._stream()
        while RECORDER_PROVIDER in stream.outputs():
            if loop.time() >= span.end:
                raise NotThere("offline")
            await asyncio.sleep(0.5)
        hls = stream.outputs().get(HLS_PROVIDER)
        part = target.with_name(target.name + ".live.part")
        # Home Assistant ends a recording after `duration`. It is given more than we ever need and ended by us.
        task = self.hass.async_create_background_task(
            stream.async_record(str(part), duration=LIMIT + GRACE, lookback=_lookback(hls, loop.time() - called)),
            "tars camera recording",
        )
        recorder = stream.outputs().get(RECORDER_PROVIDER)
        try:
            while not task.done() and stream.outputs().get(RECORDER_PROVIDER) is recorder:
                if (left := span.end - loop.time()) <= 0:
                    break
                await asyncio.wait([task], timeout=min(left, 0.5))
            span.over = True
            await _end(stream, recorder)
            await asyncio.wait([task], timeout=GRACE)
            if not task.done():
                raise NotThere("slow")
            if task.exception() is not None:
                if isinstance(task.exception(), (AttributeError, KeyError, TypeError, ImportError)):
                    raise NotThere("changed")
                raise NotThere("offline")
            await self.hass.async_add_executor_job(_finish, part, target)
        finally:
            await _end(stream, recorder)
            if not task.done():
                if not span.over:  # we were cancelled: what is being written must not appear after we tidied up
                    await asyncio.wait([task], timeout=GRACE)
                task.cancel()
            await self.hass.async_add_executor_job(_remove, part, part.with_name(part.name + ".tmp"))

    def longer(self, seconds: float) -> bool:
        """The recording that runs ends this many seconds from now. False if there is none to change."""
        span, now = self._span, self.hass.loop.time()
        if span is None or span.over or now >= min(span.end, span.limit):
            return False
        span.end = min(now + max(seconds, 0) + TAIL, span.limit)
        return True

    async def stop(self) -> None:
        """A recording that runs is ended and written. Nothing of ours is left afterwards."""
        self._stopped = True
        if self._span is not None:
            self._span.end = self.hass.loop.time()
        async with self._turn:
            pass
        watching = self._watching
        self.watch(False)
        if watching is not None:
            with suppress(asyncio.CancelledError):
                await watching
        if self._releasing:
            await asyncio.gather(*self._releasing, return_exceptions=True)


def _lookback(hls: Any, missed: float) -> int:
    """What async_record has to be asked for, to reach LOOKBACK seconds (and what was missed while waiting).

    Home Assistant takes whole segments: the one in progress and `int(lookback / target)` before it. How much of the
    one in progress is there is told by its parts; its start time runs late by as long as the camera took to answer.
    """
    if hls is None:
        return 0
    target = hls.target_duration
    last = hls.last_segment
    there = sum(part.duration for part in last.parts) if last is not None and not last.complete else 0.0
    more = math.ceil(max(0.0, LOOKBACK + missed - there) / target)
    return math.ceil(more * target)


async def _end(stream: Stream, recorder: StreamOutput | None) -> None:
    """Tell the recorder of Home Assistant to write its file now."""
    if recorder is None:
        return
    if stream.outputs().get(RECORDER_PROVIDER) is recorder:
        await stream.remove_provider(recorder)
    else:
        recorder.cleanup()  # the stream was stopped under it, it would wait for ever


def _finish(part: Path, target: Path) -> None:
    """The file of Home Assistant comes in pieces. Put it together so that every browser can seek in it."""
    if not part.is_file() or not part.stat().st_size:
        raise NotThere("offline")
    try:
        join([part], target)
    except NotThere:
        os.replace(part, target)  # as Home Assistant wrote it, it plays as well


def _remove(*paths: Path) -> None:
    for path in paths:
        with suppress(OSError):
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------- files, in the executor


def mute(path: Path) -> None:
    """Take the sound out of a video, nothing is encoded anew.

    Never leaves a file with sound: if it cannot be taken out, the file is removed and NotThere("sound") raised.
    """
    import av

    path = Path(path)
    part = path.with_name(path.name + ".part")
    try:
        with av.open(str(path)) as source:
            if all(stream.type == "video" for stream in source.streams):
                return  # anything else, also what it cannot name, may be sound
        _remux([path], part, sound=False)
        with av.open(str(part)) as result:
            if [stream.type for stream in result.streams] != ["video"]:
                raise NotThere("sound")
        os.replace(part, path)
    except BaseException as error:
        _remove(part)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            with suppress(OSError):
                path.write_bytes(b"")  # what cannot be removed is at least empty
        if isinstance(error, Exception):
            raise NotThere("sound") from None
        raise


def join(parts: list[Path], target: Path, last: float | None = None) -> None:
    """Put videos of one camera one behind the other into one mp4 that can be seeked at once.

    `last`: only so many seconds of the last one, counted from its end, because the one before has the rest already. A
    video can only begin with a whole picture, so it may be a little more.
    """
    target = Path(target)
    part = target.with_name(target.name + ".part")
    try:
        _remux([Path(each) for each in parts], part, sound=True, last=last)
        os.replace(part, target)
    except NotThere:
        raise
    except Exception:  # noqa: BLE001, not a video, or not one that goes with the others
        raise NotThere("changed") from None
    finally:
        _remove(part)


@contextmanager
def _open_mp4(path: Path) -> Iterator[Any]:
    import av

    with av.open(str(path), "w", format="mp4", options={"movflags": "faststart"}) as output:
        yield output


def _begin(path: Path, last: float) -> float:
    """Where the last seconds of a video begin: at the whole picture before them. Minus infinity: all of it."""
    import av

    with av.open(str(path)) as source:
        video = source.streams.video[0]
        # when each picture begins and ends, and whether it is a whole one
        found = [
            (
                float(each.pts * each.time_base),
                float((each.pts + (each.duration or 0)) * each.time_base),
                each.is_keyframe,
            )
            for each in source.demux(video)
            if each.pts is not None
        ]
    if not found:
        return -math.inf
    wanted = max(end for _, end, _ in found) - last
    return max((begin for begin, _, whole in found if whole and begin <= wanted), default=-math.inf)


def _remux(parts: list[Path], target: Path, *, sound: bool, last: float | None = None) -> None:
    """Copy the packets of the parts into one mp4. The first part decides what is in it."""
    import av

    if not parts:
        raise NotThere("changed")
    with _open_mp4(target) as output:
        streams: dict[str, Any] = {}
        shape: tuple[Any, ...] = ()
        end = 0.0  # seconds, where the next part begins
        written: dict[str, float] = {}
        begun: set[Path] = set()
        for number, part in enumerate(parts, 1):
            first = _begin(part, last) if last is not None and number == len(parts) else -math.inf
            with av.open(str(part)) as source:
                video = source.streams.video[0]
                wanted = [video] + list(source.streams.audio[:1] if sound else [])
                found = (video.codec_context.name, video.codec_context.width, video.codec_context.height)
                if not streams:
                    shape = found
                    for stream in wanted:
                        streams[stream.type] = _add(output, stream)
                    if video.codec_context.name == "hevc":
                        streams["video"].codec_context.codec_tag = "hvc1"  # Safari plays no other
                elif found != shape:
                    raise NotThere("changed")
                offset = end - (first if first > -math.inf else (source.start_time or 0) / av.time_base)
                for packet in source.demux([stream for stream in wanted if stream.type in streams]):
                    if packet.dts is None:
                        continue
                    kind = packet.stream.type
                    begin = float((packet.dts if packet.pts is None else packet.pts) * packet.time_base)
                    if begin < first:
                        continue
                    if number > 1 and kind == "video" and part not in begun:
                        # the first picture must not be lost: with some cameras it is to be read before it is shown
                        begun.add(part)
                        behind = written.get(kind, -math.inf) + 0.001
                        offset = max(offset, behind - float(packet.dts * packet.time_base))
                    shift = round(offset / packet.time_base)
                    packet.dts += shift
                    if packet.pts is not None:
                        packet.pts += shift
                    moment = float(packet.dts * packet.time_base)
                    if moment <= written.get(kind, -math.inf):
                        continue  # the writer of mp4 gives up on time that goes back
                    written[kind] = moment
                    if packet.pts is not None:
                        end = max(end, float((packet.pts + (packet.duration or 0)) * packet.time_base))
                    packet.stream = streams[kind]
                    output.mux(packet)
        if "video" not in written:
            raise NotThere("changed")


def _add(output: Any, template: Any) -> Any:
    """A stream like this one. Decoders without an encoder, such as that of AV1, need `opaque`."""
    from av.codec.codec import UnknownCodecError

    try:
        return output.add_stream_from_template(template)
    except UnknownCodecError:
        return output.add_stream_from_template(template, opaque=True)
