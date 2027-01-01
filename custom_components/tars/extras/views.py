"""The files of extras: /api/tars/extras/<key>/<extra>/<stamp>/<file>

Only for who is signed in. A browser loads the parts of a module by itself and can't sign in for them, and an address
that is signed as a whole would lose its signature on the way from one part to the next. So the key is a part of the
path: `./more.js` next to `main.js` has it as well.

The key belongs to one sign-in and is checked with every file. Who signs out, is removed or may no longer sign in from
where they are gets nothing any more. Everybody who may not gets what everybody gets for an address that does not
exist, for every reason, as with the cameras (cameras/views.py).

Nothing of a request becomes part of a path without a check: the file has to lie in the folder of an extra that is
switched on, also after following every link, and has to be of a kind that is known here.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from aiohttp import web
from homeassistant.components.http.auth import async_user_not_allowed_do_auth
from homeassistant.core import HomeAssistant, callback

from ..const import DOMAIN

if TYPE_CHECKING:
    from .shelf import Shelf

URL: Final = f"/api/{DOMAIN}/extras"
KINDS: Final = {
    "js": "text/javascript", "mjs": "text/javascript", "css": "text/css", "json": "application/json",
    "map": "application/json", "txt": "text/plain", "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg",
    "jpeg": "image/jpeg", "webp": "image/webp", "avif": "image/avif", "gif": "image/gif", "woff2": "font/woff2",
    "mp3": "audio/mpeg", "ogg": "audio/ogg", "wav": "audio/wav", "mp4": "video/mp4", "webm": "video/webm",
    "wasm": "application/wasm", "glb": "model/gltf-binary", "gltf": "model/gltf+json", "bin": "application/octet-stream",
    "ktx2": "image/ktx2", "hdr": "application/octet-stream",
}  # fmt: skip
HEADERS: Final = {
    # it may be kept, but the browser has to ask every time whether it still may use it
    "Cache-Control": "private, no-cache",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
}
# a picture that is opened by itself could carry a script. Modules are never opened, and workers need their own rules.
ALONE: Final = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}


def find(folder: Path, file: str) -> Path | None:
    """The file, if it may be handed out. Runs outside the event loop."""
    parts = file.split("/")
    if "\\" in file or "\0" in file or any(not part or part.startswith(".") for part in parts):
        return None
    if parts[-1].rpartition(".")[2].lower() not in KINDS or "." not in parts[-1]:
        return None
    try:
        path = (folder / file).resolve(strict=True)
        # a link may have another ending than what it leads to
        known = path.name.rpartition(".")[2].lower() in KINDS
        return path if known and path.is_relative_to(folder) and path.is_file() else None
    except (OSError, ValueError):
        return None


class Files:
    """Registered once. Whose files they are changes with every reload of TARS."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        # None: not running
        self.shelf: Shelf | None = None

    @callback
    def register(self, app: web.Application) -> None:
        app.router.add_route("*", URL + "/{key}/{extra}/{stamp}/{file:.+}", self._file)

    async def _file(self, request: web.Request) -> web.StreamResponse:
        info = request.match_info
        shelf = self.shelf
        if request.method not in ("GET", "HEAD") or self._hass.is_stopping or shelf is None:
            raise web.HTTPNotFound
        sign_in = shelf.keys.sign_in(info["key"])
        if sign_in is None or async_user_not_allowed_do_auth(self._hass, sign_in.user, request):
            raise web.HTTPNotFound
        found = shelf.found.get(info["extra"])
        if found is None or not (
            shelf.is_on(found.id) or (sign_in.user.is_admin and found.picture and info["file"] == found.picture)
        ):
            raise web.HTTPNotFound
        path = await self._hass.async_add_executor_job(find, found.path, info["file"])
        if path is None:
            raise web.HTTPNotFound
        kind = KINDS[path.name.rpartition(".")[2].lower()]
        headers = HEADERS | {"Content-Type": kind} | ({} if kind == "text/javascript" else ALONE)
        return web.FileResponse(path, headers=headers)
