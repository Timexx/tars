"""What those who live here may ask about their guests: tars/guests/…, administrators only, see docs/guests.md.

A refusal has its reason as the code of the error.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, Final

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later

from ..const import DOMAIN
from ..features.guests import GUESTS, SIGNAL, Guests
from .access import Refused
from .actions import check

GUEST: Final = f"{DOMAIN}/guests"
# seconds between two events of a subscription, at least
PAUSE: Final = 1.0

# real lists: a single string would be taken apart into letters
TEXTS = vol.All(list, [vol.All(str, vol.Length(max=200))], vol.Length(max=20))
ID = vol.All(str, vol.Length(min=1, max=64))

type Message = dict[str, Any]
type Connection = websocket_api.ActiveConnection
type Command = Callable[[Guests, Message], Awaitable[Any]]


def _running(hass: HomeAssistant) -> Guests | None:
    guests = hass.data.get(GUESTS)
    return guests if guests and guests.chosen else None


def command(name: str, schema: dict[Any, Any]) -> Callable[[Command], Any]:
    """A command for administrators, while the feature is on."""

    def decorate(work: Command) -> Any:
        @wraps(work)
        async def handle(hass: HomeAssistant, connection: Connection, msg: Message) -> None:
            if (guests := _running(hass)) is None:
                connection.send_error(msg["id"], "off", "Guest access is off")
                return
            try:
                result = await work(guests, msg)
            except Refused as refused:
                connection.send_error(msg["id"], refused.why, "Not possible")
                return
            connection.send_result(msg["id"], result)

        return websocket_api.websocket_command({vol.Required("type"): f"{GUEST}/{name}", **schema})(
            websocket_api.require_admin(websocket_api.async_response(handle))
        )

    return decorate


async def _commit(guests: Guests) -> None:
    await guests.async_save()
    guests.async_review()


def _need_door(guests: Guests) -> str:
    """Nobody is invited while nobody is at home, or without a door to come in by."""
    if guests.away:
        raise Refused("away")
    if (address := guests.address) is None:
        raise Refused("address")
    return address


@command(
    "invite",
    {
        vol.Required("room"): ID,
        vol.Required("days"): int,
        vol.Required("names"): TEXTS,
        vol.Required("known"): TEXTS,
        vol.Required("shared"): TEXTS,
    },
)
async def ws_invite(guests: Guests, msg: Message) -> Any:
    _need_door(guests)
    visit = guests.access.invite(msg["room"], msg["names"], msg["days"], msg["shared"], msg["known"])
    await _commit(guests)
    return {"visit": visit}


@command("change", {vol.Required("visit"): ID, vol.Optional("days"): int, vol.Optional("shared"): TEXTS})
async def ws_change(guests: Guests, msg: Message) -> None:
    guests.access.change(msg["visit"], msg.get("days"), msg.get("shared"))
    await _commit(guests)


@command("code", {vol.Required("visit"): ID})
async def ws_code(guests: Guests, msg: Message) -> Any:
    address = _need_door(guests)
    code, until = guests.access.new_code(msg["visit"])
    # behind the "#", so it never reaches a server log
    return {"url": f"{address}/guest#c={code}", "until": until.isoformat()}


def _escaped(text: str) -> str:
    return "".join(f"\\{char}" if char in '\\;,:"' else char for char in text)


@command("wifi", {})
async def ws_wifi(guests: Guests, msg: Message) -> Any:
    if (wifi := guests.wifi()) is None:
        raise Refused("wifi")
    name, password = wifi
    return {"name": name, "code": f"WIFI:T:WPA;S:{_escaped(name)};P:{_escaped(password)};;"}


@command("drop", {vol.Required("visit"): ID, vol.Required("person"): ID})
async def ws_drop(guests: Guests, msg: Message) -> None:
    guests.access.drop_phones(msg["visit"], msg["person"])
    await _commit(guests)


@command("end", {vol.Required("visit"): ID})
async def ws_end(guests: Guests, msg: Message) -> None:
    if not guests.access.runs(msg["visit"]):
        raise Refused("visit")
    guests.access.end(msg["visit"])
    await _commit(guests)


@command("forget", {vol.Required("person"): ID})
async def ws_forget(guests: Guests, msg: Message) -> None:
    guests.access.forget(msg["person"])
    await _commit(guests)


@command("help", {vol.Required("visit"): ID, vol.Required("on"): bool})
async def ws_help(guests: Guests, msg: Message) -> None:
    if not guests.live(msg["visit"]):
        raise Refused("visit")
    guests.help(msg["visit"], msg["on"])


@command("do", {vol.Required("visit"): ID, vol.Required("what"): str, vol.Required("value"): object})
async def ws_do(guests: Guests, msg: Message) -> None:
    """The same as a guest may do, without help and step."""
    visit = msg["visit"]
    if not guests.live(visit):
        raise Refused("visit")
    room = guests.data["visits"][visit]["room"]
    what, value = check(msg["what"], msg["value"], guests.shared_now(visit), guests.special(room), host=True)
    await guests.async_host_do(visit, what, value)


@websocket_api.websocket_command({vol.Required("type"): f"{GUEST}/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: Connection, msg: Message) -> None:
    """`Visits`, at once and within a second after every change, at most about once a second.

    It stays while TARS is reloaded.
    """
    if _running(hass) is None:
        connection.send_error(msg["id"], "off", "Guest access is off")
        return
    told: Any = None
    last = float("-inf")
    waiting: CALLBACK_TYPE | None = None

    @callback
    def send(*_: Any) -> None:
        nonlocal told, last, waiting
        waiting = None
        if (guests := _running(hass)) is None:
            return
        document = guests.visits()
        # the clock alone is no news
        news = {**document, "visits": [{**visit, "now": None} for visit in document["visits"]]}
        if news != told:
            told, last = news, hass.loop.time()
            connection.send_event(msg["id"], document)

    @callback
    def changed() -> None:
        nonlocal waiting
        if waiting is None:
            waiting = async_call_later(hass, max(0.1, last + PAUSE - hass.loop.time()), send)

    stop = async_dispatcher_connect(hass, SIGNAL, changed)

    @callback
    def leave() -> None:
        stop()
        if waiting:
            waiting()

    connection.subscriptions[msg["id"]] = leave
    connection.send_result(msg["id"])
    send()


@callback
def async_register(hass: HomeAssistant) -> None:
    for handler in (
        ws_subscribe,
        ws_invite,
        ws_change,
        ws_code,
        ws_wifi,
        ws_drop,
        ws_end,
        ws_forget,
        ws_help,
        ws_do,
    ):
        websocket_api.async_register_command(hass, handler)
