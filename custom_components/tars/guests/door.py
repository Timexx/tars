"""The only door to the outside: /guest and /guest/api/…

It can be reached without a login to Home Assistant, so for every single request:

1. Nobody is home as long as the feature is off, the home has no address with HTTPS, or the request came by another
   name.
2. Without a connected phone and without a code that is being shown, everything answers like an address that does not
   exist. Strangers only ever get the files marked `neutral`, which say nothing about the home or what this is.
3. Writing only from our own page: `Origin`, a header of our own, JSON, small.
4. A key of a visit that runs right now, and only the actions of actions.py.

`HTTPUnauthorized` is never raised: Home Assistant would count it as a wrong login, and could ban guests, or everybody
behind the same address. The handlers are not wrapped by `request_handler_factory` either: while Home Assistant is
stopping it answers 503 for addresses that exist, and that would tell strangers that this one does.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlsplit

from aiohttp import web
from aiohttp.http_exceptions import ContentEncodingError, PayloadEncodingError

from .access import Refused
from .actions import check

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .access import Access, Brake, Grant

_LOGGER = logging.getLogger(__name__)

URL = "/guest"
COOKIE = "__Host-tars-guest"
COOKIE_LASTS = 400 * 86400
# sent by our own page only. A page of somebody else can't add it without asking first, and we never say yes.
OWN = "X-Guest-Page"
MOST_BYTES = 2048
# seconds for the body of a request. Nobody needs that long for two kilobytes.
READ_LASTS = 10
PAGE = Path(__file__).parent / "page"

type Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class File:
    kind: str
    # strangers may have it while the door is open
    neutral: bool
    lasts: bool = False


# Nothing else is ever sent. No endings: caches in between keep what looks like .js or .png, and give it to anybody.
FILES = {
    "index": File("text/html", neutral=True),
    "start": File("text/javascript", neutral=True),
    "camera": File("text/javascript", neutral=True),
    "font": File("font/woff2", neutral=True, lasts=True),
    "icon-180": File("image/png", neutral=True, lasts=True),
    "icon-192": File("image/png", neutral=True, lasts=True),
    "icon-512": File("image/png", neutral=True, lasts=True),
    "app": File("text/javascript", neutral=False),
    "manifest-en": File("application/manifest+json", neutral=False),
    "manifest-de": File("application/manifest+json", neutral=False),
}
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow",
}


class House(Protocol):
    """What the door needs to know from inside."""

    access: Access
    # wrong codes and tickets, by address
    tries: Brake
    # everything a connected phone does, by phone
    pace: Brake

    @property
    def address(self) -> str | None:
        """https://… without a path. None: no door."""

    def special(self, room: str) -> set[str]:
        """Which of actions.SPECIAL this room has."""

    def welcome(self, visit: str, language: str) -> Json:
        """The words for somebody with a valid code: title, text, question, go, and people with id and text."""

    def state(self, grant: Grant, at_home: bool | None) -> Json:
        """All the page shows. `at_home`: whether the phone is in the network of the home, None if nobody can tell."""

    async def async_connected(self, grant: Grant) -> None:
        """A phone that was not connected before. Save, and tell the hosts."""

    async def async_save(self) -> None:
        """At once. It is on the disk when this returns."""

    async def async_do(self, grant: Grant, what: str, value: Any) -> None:
        """One checked action."""


def load_files() -> dict[str, bytes]:
    """All of them, once, into memory. So nothing of a request ever becomes a path."""
    return {name: (PAGE / name).read_bytes() for name in FILES if (PAGE / name).is_file()}


def _answer(data: Json, status: int = HTTPStatus.OK) -> web.Response:
    return web.json_response(data, status=status, headers={**HEADERS, "Cache-Control": "no-store"})


def _with_key(response: web.Response, key: str) -> web.Response:
    # Lax and not Strict: opened from the home screen or the camera, the very first request has to know the phone.
    # Pages of others still can't do anything, see `_read`.
    response.set_cookie(COOKIE, key, max_age=COOKIE_LASTS, path="/", secure=True, httponly=True, samesite="Lax")
    return response


def _address_of(request: web.Request) -> str:
    """For the brake. With IPv6 everybody has billions of addresses, but only one network."""
    try:
        address = ipaddress.ip_address(request.remote or "")
    except ValueError:
        return "?"
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is None:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def _only(data: Json, *fields: str) -> None:
    """Nothing is ignored in silence: what is not known is refused."""
    if not data.keys() <= set(fields):
        raise Refused("json")


def _kind(request: web.Request) -> str:
    agent = request.headers.get("User-Agent", "")
    return next((kind for kind in ("iPhone", "iPad", "Android") if kind in agent), "other").lower()


class Door:
    """Registered once, for as long as Home Assistant runs. Who is behind it changes with every reload of TARS."""

    def __init__(self, hass: HomeAssistant, files: dict[str, bytes]) -> None:
        self._hass, self._files = hass, files
        self.house: House | None = None

    def register(self, app: web.Application) -> None:
        """For every method, or a wrong one would answer 405 and give the address away."""
        for path, handler in (
            (URL, self._page),
            (f"{URL}/{{name}}", self._page),
            (f"{URL}/api/state", self._writing(self._state)),
            (f"{URL}/api/connect", self._writing(self._connect)),
            (f"{URL}/api/move", self._writing(self._move)),
            (f"{URL}/api/do", self._writing(self._do)),
        ):
            app.router.add_route("*", path, handler)

    # ------------------------------------------------------------------ is anybody home?

    def _inside(self, request: web.Request) -> House:
        """The house, if this request may see at all that there is one."""
        if self.house is None or not (address := self.house.address):
            raise web.HTTPNotFound
        if request.host.lower() != urlsplit(address).netloc.lower():
            raise web.HTTPNotFound
        return self.house

    @staticmethod
    def _key(request: web.Request) -> str | None:
        return request.cookies.get(COOKIE)

    # ------------------------------------------------------------------ files

    async def _page(self, request: web.Request) -> web.StreamResponse:
        house, name = self._inside(request), request.match_info.get("name", "index")
        file, body = FILES.get(name), self._files.get(name)
        if request.method != "GET" or file is None or body is None:
            raise web.HTTPNotFound
        if name == "index" and "name" in request.match_info:
            raise web.HTTPNotFound  # it has one address
        if not house.access.is_known(self._key(request)) and not (file.neutral and house.access.is_open()):
            raise web.HTTPNotFound
        return web.Response(
            body=body,
            content_type=file.kind,
            charset="utf-8" if file.kind.startswith("text/") else None,
            headers={
                **HEADERS,
                "Cache-Control": "private, max-age=604800" if file.lasts else "private, no-cache",
                "Vary": "Cookie",
            },
        )

    # ------------------------------------------------------------------ everything else

    def _writing(
        self, handler: Callable[[web.Request, House, Json], Awaitable[web.Response]]
    ) -> Callable[[web.Request], Awaitable[web.StreamResponse]]:
        """The checks they all have in common. Reading the state is one of them, so no other page can even ask."""

        async def handle(request: web.Request) -> web.StreamResponse:
            house = self._inside(request)
            key = self._key(request)
            seen = house.access.is_known(key) or house.access.is_open() or house.access.was_removed(key)
            if request.method != "POST" or not seen:
                raise web.HTTPNotFound
            try:
                return await handler(request, house, await self._read(request, house))
            except Refused as refused:
                _LOGGER.debug("Refused at %s: %s", request.path, refused.why)
                return _answer({"ok": False}, HTTPStatus.FORBIDDEN)

        return handle

    @staticmethod
    async def _read(request: web.Request, house: House) -> Json:
        address = urlsplit(house.address or "")
        if request.headers.get("Origin", "").lower() != f"{address.scheme}://{address.netloc}".lower():
            raise Refused("origin")
        if request.headers.get(OWN) != "1" or request.content_type != "application/json":
            raise Refused("origin")
        if (request.content_length or 0) > MOST_BYTES:
            raise Refused("size")
        if request.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise Refused("json")  # our page never packs anything, and unpacking could make much out of little
        raw = bytearray()
        try:
            async with asyncio.timeout(READ_LASTS):
                async for piece in request.content.iter_chunked(1024):
                    raw += piece
                    if len(raw) > MOST_BYTES:
                        raise Refused("size")
        except (PayloadEncodingError, ContentEncodingError, TimeoutError) as error:
            raise Refused("json") from error
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as error:
            raise Refused("json") from error
        if not isinstance(data, dict):
            raise Refused("json")
        return data

    def _wrong(self, request: web.Request, house: House, refused: Refused) -> web.Response:
        """A wrong code or ticket counts. Ten of them, and this address has to wait."""
        _LOGGER.debug("Refused at %s: %s", request.path, refused.why)
        if refused.why in ("code", "ticket") and house.tries.tried(self._who(request, house)):
            _LOGGER.warning("Guest access: too many wrong codes, whoever it was has to wait 15 minutes")
        return _answer({"ok": False}, HTTPStatus.FORBIDDEN)

    def _who(self, request: web.Request, house: House) -> str:
        """Who is trying codes: a phone that is known, whatever address it has right now, otherwise the address."""
        return house.access.phone_of(self._key(request)) or _address_of(request)

    def _at_home(self, request: web.Request) -> bool | None:
        """Only what is certain. A proxy that does not say who asks, or the cloud, looks like a device of the home."""
        try:
            address = ipaddress.ip_address(request.remote or "")
        except ValueError:
            return None
        proxies = getattr(self._hass.http, "trusted_proxies", None) or ()
        if address.is_loopback or any(address in proxy for proxy in proxies):
            return None
        return address.is_private

    async def _state(self, request: web.Request, house: House, data: Json) -> web.Response:
        _only(data)
        key = self._key(request)
        try:
            grant = house.access.grant(key)
        except Refused as refused:
            if refused.why == "resting":  # they are greeted by their name, also between two visits
                return _answer({"state": "resting", "me": house.access.name_of(key)}, HTTPStatus.FORBIDDEN)
            return _answer({"state": "unknown"}, HTTPStatus.FORBIDDEN)
        assert key is not None
        return _with_key(_answer(house.state(grant, self._at_home(request))), key)

    async def _connect(self, request: web.Request, house: House, data: Json) -> web.Response:
        """{code, language} -> who could that be? {code, person} -> connected."""
        _only(data, "code", "language", "person")
        if house.tries.holds(self._who(request, house)):
            return _answer({"ok": False, "wait": True}, HTTPStatus.TOO_MANY_REQUESTS)
        access, old = house.access, self._key(request)
        try:
            visit = access.visit_of(data.get("code"))
            if "person" not in data:
                try:
                    here = access.grant(old).visit == visit
                except Refused:
                    here = False
                if here:
                    return _answer({"ok": True, "here": True})
                language = "de" if data.get("language") == "de" else "en"
                return _answer({"ok": True, **house.welcome(visit, language)})
            key, grant = access.connect(data.get("code"), data["person"], _kind(request), old)
        except Refused as refused:
            return self._wrong(request, house, refused)
        # hosts hear of new phones only, or one guest could send them any number of messages
        await (house.async_save() if key == old else house.async_connected(grant))
        return _with_key(_answer({"ok": True}), key)

    async def _move(self, request: web.Request, house: House, data: Json) -> web.Response:
        """{} -> a ticket for the home screen. {ticket} -> a key for it."""
        _only(data, "ticket")
        access = house.access
        if "ticket" not in data:
            grant = access.grant(self._key(request))
            if self._too_fast(house, grant):
                return _answer({"ok": False, "wait": True}, HTTPStatus.TOO_MANY_REQUESTS)
            ticket = access.new_ticket(grant)
            await house.async_save()
            return _answer({"ok": True, "ticket": ticket})
        if house.tries.holds(self._who(request, house)):
            return _answer({"ok": False, "wait": True}, HTTPStatus.TOO_MANY_REQUESTS)
        try:
            key, _ = access.use_ticket(data["ticket"])
        except Refused as refused:
            return self._wrong(request, house, refused)
        await house.async_save()
        return _with_key(_answer({"ok": True}), key)

    @staticmethod
    def _too_fast(house: House, grant: Grant) -> bool:
        if house.pace.holds(grant.phone):
            return True
        house.pace.tried(grant.phone)
        return False

    async def _do(self, request: web.Request, house: House, data: Json) -> web.Response:
        """{what, value} -> done, and how it is now."""
        _only(data, "what", "value")
        access = house.access
        grant = access.grant(self._key(request))
        if self._too_fast(house, grant):
            return _answer({"ok": False, "wait": True}, HTTPStatus.TOO_MANY_REQUESTS)
        room = access.data["visits"][grant.visit]["room"]
        what, value = check(data.get("what"), data.get("value"), access.shared_with(grant.visit), house.special(room))
        await house.async_do(grant, what, value)
        # the visit may have ended while that was being done
        return _answer(house.state(access.grant(self._key(request)), self._at_home(request)))
