"""Photos, videos and exports: /api/tars/camera/…

Whoever may not see them gets what everybody gets for an address that does not exist, for every reason: not signed in,
not allowed, unknown, another method, TARS is not running, Home Assistant is stopping. Two things follow from that:

- `requires_auth` of Home Assistant is not used. It answers 401, which gives the address away and counts as a wrong
  login.
- Its wrapper for handlers is not used either. It answers 503 while Home Assistant is stopping, but only where there is
  something.

Nothing of a request ever becomes part of a path: an id is looked up, and the file belongs to what was found. The
addresses have no ending like .jpg, because caches in between keep what looks like a picture, and give it to anybody.
"""

from __future__ import annotations

import os
import time
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from aiohttp import web
from homeassistant.auth.models import User
from homeassistant.components.http import KEY_HASS_USER
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.http import KEY_AUTHENTICATED

from ..const import DOMAIN
from .who import may_keep, may_watch

if TYPE_CHECKING:
    from ..features.camera import Camera

URL: Final = f"/api/{DOMAIN}/camera"
HEADERS: Final = {
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
}
# a photo may be kept, but the browser has to ask every time whether it still may show it
ASK: Final = "private, no-cache"
NEVER: Final = "private, no-store"
# seconds an address is good for. It is made anew after half of it, so that a page that stays open never runs out.
LASTS: Final = 12 * 3600
MOST: Final = 4000


def photo_path(report: str, camera: str, n: int, size: int) -> str:
    """`size` makes it another address when the photo has been replaced by a better one."""
    return f"{URL}/photo/{report}/{camera}/{n}?v={size}"


def video_path(report: str, camera: str, size: int) -> str:
    return f"{URL}/video/{report}/{camera}?v={size}"


def export_path(export: str) -> str:
    return f"{URL}/export/{export}"


class Addresses:
    """Signed addresses, for what a browser loads by itself and can't sign in for: <img> and <video>.

    Each belongs to one sign-in: it ends when somebody signs out. It is remembered, so that a photo keeps its address
    and is not loaded again and again.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._known: dict[tuple[str, str], tuple[str, float]] = {}

    @callback
    def sign(self, sign_in: str, path: str) -> str:
        now = time.time()
        if (known := self._known.get((sign_in, path))) and known[1] > now:
            return known[0]
        if len(self._known) >= MOST:
            self._known = {key: value for key, value in self._known.items() if value[1] > now}
        if len(self._known) >= MOST:
            self._known.clear()
        signed = async_sign_path(self._hass, path, timedelta(seconds=LASTS), refresh_token_id=sign_in)
        self._known[sign_in, path] = signed, now + LASTS / 2
        return signed


class Files:
    """Registered once. Whose files they are changes with every reload of TARS."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        # None: not running
        self.camera: Camera | None = None

    @callback
    def register(self, app: web.Application) -> None:
        for path, handler in (
            ("/photo/{report}/{camera}/{n}", self._photo),
            ("/video/{report}/{camera}", self._video),
            ("/export/{export}", self._export),
        ):
            app.router.add_route("*", URL + path, handler)

    def _who(self, request: web.Request) -> tuple[Camera, User]:
        """Whoever asks and may see it. Everybody else is told that there is nothing."""
        user = request.get(KEY_HASS_USER)
        camera = self.camera
        if (
            request.method not in ("GET", "HEAD")
            or not request.get(KEY_AUTHENTICATED)
            or self._hass.is_stopping
            or camera is None
            or not camera.active
            or not may_watch(self._hass, camera.store, user)
        ):
            raise web.HTTPNotFound
        return camera, user

    async def _photo(self, request: web.Request) -> web.StreamResponse:
        camera, _ = self._who(request)
        info = request.match_info
        # only a small plain number: int() would also take " 1", "+1" and "1_0"
        n = info["n"]
        found = camera.photo_file(info["report"], info["camera"], int(n)) if n in ("0", "1", "2", "3", "4") else None
        return await self._send(found, "image/jpeg", ASK)

    async def _video(self, request: web.Request) -> web.StreamResponse:
        camera, _ = self._who(request)
        return await self._send(
            camera.video_file(request.match_info["report"], request.match_info["camera"]), "video/mp4", NEVER
        )

    async def _export(self, request: web.Request) -> web.StreamResponse:
        camera, user = self._who(request)
        found = camera.export_file(request.match_info["export"]) if may_keep(self._hass, camera.store, user) else None
        if not found:
            raise web.HTTPNotFound
        path, name = found
        if request.method == "GET":
            camera.export_fetched(request.match_info["export"])
        # the name is made by export.py out of letters, numbers, "-", "_" and "."
        more = {"Content-Disposition": f'attachment; filename="{name}"'}
        return await self._send(path, "application/zip", NEVER, more)

    async def _send(
        self, path: Path | None, kind: str, keep: str, more: dict[str, Any] | None = None
    ) -> web.StreamResponse:
        def readable() -> bool:
            # a file that can't be read is none: aiohttp would answer 403
            return path is not None and path.is_file() and os.access(path, os.R_OK)

        if path is None or not await self._hass.async_add_executor_job(readable):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={**HEADERS, "Content-Type": kind, "Cache-Control": keep, **(more or {})})
