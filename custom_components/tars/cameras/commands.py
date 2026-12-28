"""What people may ask about the cameras: tars/camera/…, see docs/cameras.md.

Who may see it is asked in who.py for every single message. Everybody else gets the answer that Home Assistant gives for
a command it does not know, and the subscription only ever says `null`, whether there are cameras or not. That also goes
for a message that is wrong: what it may contain is only checked after who sends it.

Times come in as seconds since 1970 and go out as ISO in the zone of the home.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, Final

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN, KEPT_MONTHS
from ..features.camera import CAMERA, SIGNAL, Camera
from .views import Addresses, export_path, photo_path, video_path
from .who import Refused, may_keep, may_watch

_LOGGER = logging.getLogger(__name__)

NAME: Final = f"{DOMAIN}/camera"
ADDRESSES: HassKey[Addresses] = HassKey(f"{DOMAIN}_camera_addresses")
# seconds between two events of a subscription, at least
PAUSE: Final = 0.5
SHOWN: Final = 30


def _whole(value: Any) -> int:
    """True is 1 to Python, not to anybody who asks. And 1.0 months can't be reckoned with."""
    if type(value) is not int:
        raise vol.Invalid("expected a whole number")
    return value


def _number(value: Any) -> float:
    if type(value) not in (int, float):
        raise vol.Invalid("expected a number")
    return value


ID = vol.All(str, vol.Length(min=1, max=64))
IDS = vol.All([ID], vol.Length(min=1, max=20_000))
WHEN = vol.All(_number, vol.Range(min=0, max=100_000_000_000))

type Json = dict[str, Any]
type Connection = websocket_api.ActiveConnection
type Command = Callable[[Camera, Connection, Json], Awaitable[Any]]


def _iso(moment: float) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(moment)).isoformat()


# ---------------------------------------------------------------- what people see


def report_view(hass: HomeAssistant, connection: Connection, report: Json) -> Json:
    """`Report` of core/camera.ts. Neither the sensor nor the name of a file is in it."""
    addresses, sign_in = hass.data[ADDRESSES], connection.refresh_token_id

    def sign(path: str) -> str:
        # without a sign-in of its own there is nothing an address could belong to
        return addresses.sign(sign_in, path) if sign_in else path

    takes = []
    for take in report["takes"]:
        shown = {
            "camera": take["camera"],
            "name": take["name"],
            "state": take["state"],
            "photos": [
                sign(photo_path(report["id"], take["camera"], n, size)) for n, size in enumerate(take["photos"]) if size
            ],
            "bytes": take["video"] + sum(take["photos"]),
        }
        if take["video"]:
            shown["video"] = sign(video_path(report["id"], take["camera"], take["video"]))
        elif take["lost"] and take["state"] in ("there", "missing"):
            shown["lost"] = take["lost"]
        takes.append(shown)
    view = {key: report[key] for key in ("id", "what", "place", "why")} | {"at": _iso(report["at"]), "takes": takes}
    if report["room"]:
        view["room"] = report["room"]
    if report["until"] is not None:
        view["until"] = _iso(report["until"])
    if report["done"] is not None:
        view["done"] = {"at": _iso(report["done"]), "by": report["by"] or ""}
    return view


def _keep_view(hass: HomeAssistant, connection: Connection, camera: Camera) -> Json:
    """Space, outlook and exports, for administrators."""
    takes, size = camera.book.used()
    space = camera.space
    free, keep = (space.free, space.keep) if space else (0, 0)
    outlook = camera.book.forecast(dt_util.utcnow().timestamp(), free, keep)
    exports = []
    for export in camera.exports.values():
        shown = {key: export[key] for key in ("id", "state", "name", "bytes")} | {"at": _iso(export["at"])}
        if export["state"] == "ready":
            path = export_path(export["id"])
            sign_in = connection.refresh_token_id
            shown["url"] = hass.data[ADDRESSES].sign(sign_in, path) if sign_in else path
        if export["gaps"]:
            shown["gaps"] = export["gaps"]
        if export["problem"]:
            shown["problem"] = export["problem"]
        exports.append(shown)
    return {
        "months": camera.options["months"],
        "space": {
            "takes": takes,
            "bytes": size,
            "free": free,
            "total": space.total if space else 0,
            "low": bool(space and space.low),
        },
        "outlook": outlook
        | {
            "steps": [
                {key: value for key, value in step.items() if key != "full"}
                | ({"full": _iso(step["full"])} if step["full"] is not None else {})
                for step in outlook["steps"]
            ]
        },
        "exports": exports,
    }


def cameras_view(hass: HomeAssistant, connection: Connection, camera: Camera) -> Json:
    """`Cameras` of core/camera.ts for this person."""
    waiting, last = camera.book.open(), camera.book.page(None, 1)[0]
    view = {
        "cameras": camera.view(),
        "films": camera.films(),
        "open": [report_view(hass, connection, report) for report in waiting[:SHOWN]],
        "openCount": len(waiting),
        "total": camera.book.count,
        "last": report_view(hass, connection, last[0]) if last else None,
        "doors": camera.doors(),
        "problem": camera.problem,
        "sound": camera.options["sound"],
    }
    if may_keep(hass, camera.store, connection.user):
        view["keep"] = _keep_view(hass, connection, camera)
    return view


# ---------------------------------------------------------------- commands


def _camera(hass: HomeAssistant, connection: Connection, keeps: bool = False) -> Camera | None:
    """The cameras, if this person may see them, and with `keeps` also delete and export."""
    camera = hass.data.get(CAMERA)
    if camera is None or not camera.active:
        return None
    return camera if (may_keep if keeps else may_watch)(hass, camera.store, connection.user) else None


def command(name: str, schema: dict[Any, Any], keeps: bool = False) -> Callable[[Command], Any]:
    """One for whoever may see the cameras, or with `keeps` for administrators only."""

    def decorate(work: Command) -> Any:
        # Home Assistant checks a schema before anything of ours runs, and says what is wrong: a stranger would learn
        # that the command exists. So it lets everything through, and `schema` is checked here, after who is asking.
        checked = vol.Schema({vol.Required("id"): int, vol.Required("type"): str, **schema})
        anything = vol.All(vol.Schema({vol.Required("type"): f"{NAME}/{name}"}, extra=vol.ALLOW_EXTRA))

        @wraps(work)
        async def handle(hass: HomeAssistant, connection: Connection, msg: Json) -> None:
            if (camera := _camera(hass, connection, keeps)) is None:
                connection.send_error(msg["id"], websocket_api.ERR_UNKNOWN_COMMAND, "Unknown command.")
                return
            msg = checked(msg)  # what is wrong with it, Home Assistant says as for any other command
            try:
                result = await work(camera, connection, msg)
            except Refused as refused:
                connection.send_error(msg["id"], refused.why, "Not possible")
                return
            except OSError as why:
                # left to Home Assistant, the log would get the name of a file
                _LOGGER.warning("The folder with recordings can't be used: %s", type(why).__name__)
                connection.send_error(msg["id"], "place", "Not possible")
                return
            connection.send_result(msg["id"], result)

        return websocket_api.websocket_command(anything)(websocket_api.async_response(handle))

    return decorate


@websocket_api.websocket_command({vol.Required("type"): NAME})
@callback
def ws_subscribe(hass: HomeAssistant, connection: Connection, msg: Json) -> None:
    """`Cameras` or null, at once and after every change.

    It stays while TARS is reloaded, and for who may see it only later.
    """
    told: Any = ()
    last = float("-inf")
    waiting: CALLBACK_TYPE | None = None

    @callback
    def send(*_: Any) -> None:
        nonlocal told, last, waiting
        waiting = None
        camera = _camera(hass, connection)
        view = cameras_view(hass, connection, camera) if camera else None
        if view != told:
            told, last = view, hass.loop.time()
            connection.send_event(msg["id"], view)

    @callback
    def changed() -> None:
        nonlocal waiting
        if told is not None and _camera(hass, connection) is None:
            if waiting:
                waiting()
            send()  # whoever may no longer see it does not get another half second
        elif waiting is None:
            waiting = async_call_later(hass, max(0.05, last + PAUSE - hass.loop.time()), send)

    stop = async_dispatcher_connect(hass, SIGNAL, changed)

    @callback
    def leave() -> None:
        stop()
        if waiting:
            waiting()

    connection.subscriptions[msg["id"]] = leave
    connection.send_result(msg["id"])
    send()


@command(
    "list",
    {
        vol.Optional("before"): WHEN,
        vol.Optional("since"): WHEN,
        vol.Optional("count", default=40): vol.All(_whole, vol.Range(min=1, max=500)),
        vol.Optional("open", default=False): bool,
    },
)
async def ws_list(camera: Camera, connection: Connection, msg: Json) -> Json:
    found, more = camera.book.page(msg.get("before"), msg["count"], msg["open"], msg.get("since"))
    return {"reports": [report_view(camera.hass, connection, report) for report in found], "more": more}


@command("times", {vol.Required("since"): WHEN, vol.Required("until"): WHEN})
async def ws_times(camera: Camera, connection: Connection, msg: Json) -> Json:
    """Only when there was something, for the points in the calendar."""
    found = camera.book.between(msg["since"], msg["until"])
    return {"times": [_iso(report["at"]) for report in found if report["at"] >= msg["since"]]}


# not `id`: that one numbers the messages of the connection itself
@command("one", {vol.Required("report"): ID})
async def ws_one(camera: Camera, connection: Connection, msg: Json) -> Json | None:
    report = camera.book.get(msg["report"])
    return report_view(camera.hass, connection, report) if report else None


@command("done", {vol.Optional("ids"): IDS, vol.Required("on"): bool})
async def ws_done(camera: Camera, connection: Connection, msg: Json) -> Json:
    if "ids" not in msg and not msg["on"]:
        raise Refused("none")  # taking back every tick there ever was is never meant
    return {"ids": await camera.async_done(msg.get("ids"), msg["on"], connection.user.name or "")}


@command("again", {vol.Required("report"): ID})
async def ws_again(camera: Camera, connection: Connection, msg: Json) -> Json:
    return {"ok": await camera.async_again(msg["report"])}


@command("delete", {vol.Required("ids"): IDS}, keeps=True)
async def ws_delete(camera: Camera, connection: Connection, msg: Json) -> Json:
    return {"count": await camera.async_delete(msg["ids"])}


@command("older", {vol.Required("months"): vol.All(_whole, vol.In(KEPT_MONTHS))}, keeps=True)
async def ws_older(camera: Camera, connection: Connection, msg: Json) -> Json:
    """How many recordings a setting would delete."""
    return {"count": len(camera.book.older(dt_util.utcnow().timestamp(), msg["months"]))}


@command("space", {}, keeps=True)
async def ws_space(camera: Camera, connection: Connection, msg: Json) -> Json:
    """For the settings: what is used, what is free, how it goes on, and which cameras lose their videos."""
    return _keep_view(camera.hass, connection, camera) | {"lost": camera.losing}


@command(
    "export",
    {
        vol.Optional("ids"): IDS,
        vol.Optional("camera"): ID,
        vol.Optional("since"): WHEN,
        vol.Optional("until"): WHEN,
    },
    keeps=True,
)
async def ws_export(camera: Camera, connection: Connection, msg: Json) -> Json:
    stretch = (msg["camera"], msg["since"], msg["until"]) if {"camera", "since", "until"} <= msg.keys() else None
    return {"export": await camera.async_export(connection.user.name or "", msg.get("ids"), stretch)}


@command("test", {}, keeps=True)
async def ws_test(camera: Camera, connection: Connection, msg: Json) -> Json:
    return {"report": camera.test()}


@callback
def async_register(hass: HomeAssistant) -> None:
    hass.data[ADDRESSES] = Addresses(hass)
    for handler in (
        ws_subscribe, ws_list, ws_times, ws_one, ws_done, ws_again, ws_delete, ws_older, ws_space, ws_export, ws_test,
    ):  # fmt: skip
        websocket_api.async_register_command(hass, handler)
