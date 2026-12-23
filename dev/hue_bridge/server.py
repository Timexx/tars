"""The HTTP face of the bridge: pairing, CLIP v2 resources, event stream and the /demo helpers."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Any

from aiohttp import web

from .bridge import API_VERSION, BRIDGE_ID, BRIDGE_MAC, RESOURCE_TYPES, SOFTWARE_VERSION, Bridge, timestamp, uid
from .tls import write_private
from .validate import ClipError

DEMO_KEY = "demo-app-key"
PAIRING_SECONDS = 30.0
KEEPALIVE_SECONDS = 20.0


class Events:
    """Server-sent events, with a short memory for clients that reconnect."""

    def __init__(self) -> None:
        self.clients: set[asyncio.Queue] = set()
        self.history: deque[tuple[str, bytes]] = deque(maxlen=200)
        self.number = 0

    def publish(self, kind: str, data: list[dict[str, Any]]) -> None:
        self.number += 1
        event_id = f"{int(time.time())}:{self.number}"
        event = {"creationtime": timestamp(), "id": uid(90, self.number), "type": kind, "data": data}
        message = f"id: {event_id}\ndata: {json.dumps([event], separators=(',', ':'))}\n\n".encode()
        self.history.append((event_id, message))
        for queue in self.clients:
            queue.put_nowait(message)

    def after(self, last_id: str) -> list[bytes]:
        ids = [event_id for event_id, _ in self.history]
        if last_id not in ids:
            return []
        return [message for _, message in list(self.history)[ids.index(last_id) + 1 :]]

    def close(self) -> None:
        for queue in self.clients:
            queue.put_nowait(None)


class Pacer:
    """A real bridge does one thing after the other and refuses when too much is waiting."""

    def __init__(self, queue_limit: int, light_ms: float, scene_ms: float) -> None:
        self.queue_limit = queue_limit
        self.light_ms = light_ms
        self.scene_ms = scene_ms
        self.lock = asyncio.Lock()
        self.waiting = 0

    def cost(self, method: str, rtype: str, body: Any) -> float:
        if method == "PUT" and rtype in ("light", "grouped_light"):
            return self.light_ms / 1000
        if method == "PUT" and rtype == "scene" and isinstance(body, dict) and "recall" in body:
            return self.scene_ms / 1000
        return 0.0


class State:
    def __init__(self, bridge: Bridge, pacer: Pacer | None, key_file: Path | None) -> None:
        self.bridge = bridge
        self.pacer = pacer
        self.key_file = key_file
        self.events = Events()
        self.pressed_until = 0.0
        self.keys = {DEMO_KEY}
        if key_file and key_file.is_file():
            self.keys.update(json.loads(key_file.read_text(encoding="utf-8")))
        bridge.publish = self.events.publish

    def press_button(self) -> None:
        self.pressed_until = time.monotonic() + PAIRING_SECONDS

    def new_key(self) -> str:
        key = secrets.token_urlsafe(30)
        self.keys.add(key)
        if self.key_file:
            self.key_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_private(self.key_file, json.dumps(sorted(self.keys - {DEMO_KEY})).encode())
        return key


BRIDGE = web.AppKey("hue_bridge", State)


def answer(data: list, status: int = 200) -> web.Response:
    return web.json_response({"errors": [], "data": data}, status=status)


def refusal(description: str, status: int) -> web.Response:
    return web.json_response({"errors": [{"description": description}], "data": []}, status=status)


@web.middleware
async def gate(request: web.Request, handler) -> web.StreamResponse:
    """Who may ask what. Errors become error documents."""
    state = request.app[BRIDGE]
    path = request.path
    if path.startswith("/demo/") and request.remote not in ("127.0.0.1", "::1"):
        return refusal("Not Found", 404)
    if path.startswith(("/clip/", "/eventstream/")) and request.headers.get("hue-application-key") not in state.keys:
        return refusal("unauthorized user", 403)
    try:
        return await handler(request)
    except ClipError as error:
        return refusal(error.description, error.status)


async def config(request: web.Request) -> web.Response:
    """What anyone may know; clients recognise a bridge by it."""
    name = next(iter(request.app[BRIDGE].bridge.devices.values()))["metadata"]["name"]
    return web.json_response(
        {
            "name": name,
            "datastoreversion": "170",
            "swversion": str(SOFTWARE_VERSION),
            "apiversion": API_VERSION,
            "mac": BRIDGE_MAC,
            "bridgeid": BRIDGE_ID.upper(),
            "factorynew": False,
            "replacesbridgeid": None,
            "modelid": "BSB002",
            "starterkitid": "",
        }
    )


async def pair(request: web.Request) -> web.Response:
    state = request.app[BRIDGE]

    def error(kind: int, description: str) -> web.Response:
        return web.json_response([{"error": {"type": kind, "address": "", "description": description}}])

    try:
        body = await request.json()
    except ValueError:
        return error(2, "body contains invalid json")
    device_type = body.get("devicetype") if isinstance(body, dict) else None
    if not isinstance(device_type, str) or not 0 < len(device_type) <= 40:
        return error(5, "invalid/missing parameters in body")
    if time.monotonic() >= state.pressed_until:
        return error(101, "link button not pressed")
    success = {"username": state.new_key()}
    if body.get("generateclientkey") is True:
        success["clientkey"] = secrets.token_hex(16).upper()
    return web.json_response([{"success": success}])


async def clip(request: web.Request) -> web.Response:
    state = request.app[BRIDGE]
    bridge, method = state.bridge, request.method
    rtype = request.match_info.get("rtype")
    rid = request.match_info.get("rid")
    if rtype is not None and rtype not in RESOURCE_TYPES:
        raise ClipError("Not Found", 404)
    body = None
    if method in ("PUT", "POST"):
        try:
            body = await request.json()
        except ValueError:
            raise ClipError("body contains invalid json") from None

    def run() -> web.Response:
        if method == "GET":
            if rtype is None:
                return answer(bridge.everything())
            return answer(bridge.collection(rtype) if rid is None else [bridge.find(rtype, rid)])
        if method == "PUT":
            bridge.put(rtype, rid, body)
            return answer([{"rid": rid, "rtype": rtype}])
        if method == "POST":
            return answer([{"rid": bridge.post(rtype, body), "rtype": rtype}])
        bridge.delete(rtype, rid)
        return answer([{"rid": rid, "rtype": rtype}])

    pacer = state.pacer
    if pacer is None:
        return run()
    if pacer.waiting >= pacer.queue_limit:
        return refusal("too many requests", 429)
    pacer.waiting += 1
    try:
        async with pacer.lock:
            await asyncio.sleep(pacer.cost(method, rtype, body))
            return run()
    finally:
        pacer.waiting -= 1


async def eventstream(request: web.Request) -> web.StreamResponse:
    events = request.app[BRIDGE].events
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    queue: asyncio.Queue = asyncio.Queue()
    for message in events.after(request.headers.get("last-event-id", "").strip()):
        queue.put_nowait(message)
    events.clients.add(queue)
    try:
        await response.prepare(request)
        await response.write(b": hi\n\n")
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
            except TimeoutError:
                message = b": keepalive\n\n"
            if message is None:
                break
            await response.write(message)
    except ConnectionError:
        pass
    finally:
        events.clients.discard(queue)
    return response


async def press(request: web.Request) -> web.Response:
    request.app[BRIDGE].press_button()
    return web.json_response({"pressed": True, "valid_for": PAIRING_SECONDS})


async def timeline(request: web.Request) -> web.Response:
    bridge = request.app[BRIDGE].bridge
    if request.method == "DELETE":
        bridge.timeline.clear()
    return web.json_response({"events": bridge.timeline_view()})


async def _end_streams(app: web.Application) -> None:
    app[BRIDGE].events.close()


def create_app(
    home: dict[str, Any],
    lang: str,
    *,
    realistic: bool = False,
    queue_limit: int = 20,
    light_ms: float = 130,
    scene_ms: float = 120,
    key_file: Path | None = None,
) -> web.Application:
    """The bridge of a demo home as an aiohttp application. Serve it over TLS on loopback only."""
    pacer = Pacer(queue_limit, light_ms, scene_ms) if realistic else None
    app = web.Application(middlewares=[gate])
    app[BRIDGE] = State(Bridge(home, lang), pacer, key_file)
    app.on_shutdown.append(_end_streams)
    routes = app.router
    for path in ("/api/config", "/api/0/config"):
        routes.add_get(path, config)
    routes.add_post("/api", pair)
    routes.add_post("/api/", pair)
    routes.add_get("/eventstream/clip/v2", eventstream)
    routes.add_get("/clip/v2/resource", clip)
    routes.add_get("/clip/v2/resource/{rtype}", clip)
    routes.add_post("/clip/v2/resource/{rtype}", clip)
    for method in ("GET", "PUT", "DELETE"):
        routes.add_route(method, "/clip/v2/resource/{rtype}/{rid}", clip)
    routes.add_post("/demo/press-button", press)
    routes.add_get("/demo/timeline", timeline)
    routes.add_delete("/demo/timeline", timeline)
    return app
