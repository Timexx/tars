"""Demo cameras: drawn pictures, and for some of them a live stream over HTTP on 127.0.0.1.

The stream goes through the web server of this Home Assistant, so no further port is opened. The stream component reads
it like the stream of a real camera. Pictures are only encoded while somebody reads.
"""

from __future__ import annotations

import asyncio
import secrets

from aiohttp import web

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.http import HomeAssistantView
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import picture
from .const import DOMAIN
from .entity import DemoEntity
from .model import Device, Home

PATH = "/api/demo_home/stream/{token}/{camera}.ts"


def _walking(home: Home, camera: Device) -> bool:
    """Somebody moves where this camera looks: a sensor of its room says so, or it is set on the camera itself."""
    if camera.values["motion"]:
        return True
    return any(
        device.values.get("motion") or device.values.get("occupied")
        for device in home.devices.values()
        if device.area == camera.area and device.kind in ("motion", "presence")
    )


class DemoStreamView(HomeAssistantView):
    """The live picture of one camera as MPEG-TS, in real time, for as long as somebody reads."""

    url = PATH
    name = "api:demo_home:stream"
    requires_auth = False  # the stream component has no token of a user; the address has its own

    def __init__(self, hass: HomeAssistant, token: str) -> None:
        self.hass, self.token = hass, token
        self.closing = False

        async def close(_event) -> None:
            self.closing = True

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_FINAL_WRITE, close)

    async def get(self, request: web.Request, token: str, camera: str) -> web.StreamResponse:
        home = self.hass.data[DOMAIN].home
        device = home.devices.get(camera)
        if token != self.token or device is None or device.kind != "camera" or not device.stream:
            raise web.HTTPNotFound
        if not device.values["available"]:
            raise web.HTTPServiceUnavailable
        response = web.StreamResponse()
        response.content_type = "video/mp2t"
        await response.prepare(request)
        encoder = await self.hass.async_add_executor_job(picture.Encoder)

        def next_part(at: float) -> bytes:
            walking = _walking(home, device)
            return encoder.frame(picture.draw(device.area, dt_util.now(), walking, at))

        loop = self.hass.loop
        began, frames = loop.time(), 0
        try:
            while device.values["available"] and not self.closing:
                if data := await self.hass.async_add_executor_job(next_part, frames / picture.FPS):
                    await response.write(data)
                frames += 1
                wait = began + frames / picture.FPS - loop.time()
                if wait < -2:  # the computer was busy or asleep: go on from now
                    began = loop.time() - frames / picture.FPS
                await asyncio.sleep(max(wait, 0))
        except (ConnectionResetError, ConnectionError):
            pass  # nobody reads any more
        finally:
            await self.hass.async_add_executor_job(encoder.close)
        return response


class DemoCamera(DemoEntity, Camera):
    _attr_name = None

    def __init__(self, device: Device, home: Home, stream_url: str | None) -> None:
        Camera.__init__(self)
        DemoEntity.__init__(self, "camera", device)
        self._home, self._stream_url = home, stream_url
        if stream_url:
            self._attr_supported_features = CameraEntityFeature.STREAM

    async def stream_source(self) -> str | None:
        return self._stream_url

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        if not self.available:
            return None
        walking, now = _walking(self._home, self.device), dt_util.now()

        def still() -> bytes:
            # the figure stands somewhere in the middle: a photo at any moment of a walk shows it
            return picture.jpeg(picture.draw(self.device.area, now, walking, 3.0))

        return await self.hass.async_add_executor_job(still)


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = hass.data[DOMAIN]
    token = secrets.token_hex(16)
    hass.http.register_view(DemoStreamView(hass, token))
    async_add_entities(
        DemoCamera(
            device,
            runtime.home,
            runtime.url + PATH.format(token=token, camera=device.id) if device.stream else None,
        )
        for device in runtime.home.own_devices("camera")
    )
