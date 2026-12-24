"""The scenes of TARS against the simulated Hue bridge, over real TLS on 127.0.0.1 and with the real session of Home
Assistant.

    .local/venv-ha/bin/python -m pytest tests/dev/test_hue_link.py

Time is real here: the simulated bridge has its own clock. Everything stays on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import ssl
import sys
import tempfile
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
import pytest_asyncio
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

pytest.importorskip("homeassistant")

import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402
from homeassistant import loader  # noqa: E402
from homeassistant.bootstrap import async_load_base_functionality  # noqa: E402
from homeassistant.config_entries import SOURCE_USER, ConfigEntries, ConfigEntry, ConfigEntryState  # noqa: E402
from homeassistant.core import CoreState, HomeAssistant  # noqa: E402
from homeassistant.helpers import aiohttp_client  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from custom_components.tars import hue  # noqa: E402
from custom_components.tars.features.moments import resolve  # noqa: E402
from custom_components.tars.hue import HueLink  # noqa: E402
from custom_components.tars.layers.curve import Glow  # noqa: E402
from custom_components.tars.runtime import Tars  # noqa: E402
from dev.hue_bridge import BRIDGE, create_app  # noqa: E402
from dev.hue_bridge.tls import server_context  # noqa: E402

HOME = yaml.safe_load((ROOT / "dev/homes/house.yaml").read_text(encoding="utf-8"))
BRIDGE_ID = "00005efffe005301"
THREE = ("reading_lamp", "arc_lamp", "living_spot_1")
ABOUT = {
    "supported_color_modes": ["color_temp"],
    "min_color_temp_kelvin": 2202,
    "max_color_temp_kelvin": 6535,
}


@pytest.fixture(scope="module")
def certificates():
    """Two bridges' worth: each folder gets a certificate of its own."""
    with tempfile.TemporaryDirectory() as folder:
        contexts = [server_context(Path(folder) / name) for name in ("first", "second")]
        der = ssl.PEM_cert_to_DER_cert((Path(folder) / "first" / "cert.pem").read_text(encoding="ascii"))
        yield contexts[0], contexts[1], hashlib.sha256(der).digest()


class Server:
    """The simulated bridge, listening. `seen` holds method, path and key of every request."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, str | None]] = []
        self.delay = 0.0
        self.port = 0

    async def start(self, context: ssl.SSLContext, port: int = 0) -> None:
        app = create_app(HOME, "en")

        @web.middleware
        async def watch(request: web.Request, handler: Any) -> web.StreamResponse:
            self.seen.append((request.method, request.path, request.headers.get("hue-application-key")))
            if request.method == "PUT":
                await asyncio.sleep(self.delay)
            return await handler(request)

        app.middlewares.insert(0, watch)
        self.state = app[BRIDGE]
        self.runner = web.AppRunner(app, shutdown_timeout=0.1)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", port, ssl_context=context).start()
        self.port = self.runner.addresses[0][1]
        self.host = f"127.0.0.1:{self.port}"

    async def stop(self) -> None:
        await self.runner.cleanup()

    async def demo(self, method: str, path: str) -> Any:
        async with aiohttp.ClientSession() as session:
            async with session.request(method, f"https://{self.host}{path}", ssl=False) as response:
                return await response.json()

    def dump(self) -> Any:
        """Zones and scenes as they are, without what a recall says about them."""
        return json.loads(
            json.dumps(
                [
                    self.state.bridge.collection("zone"),
                    [{**s, "status": None} for s in self.state.bridge.collection("scene")],
                ]
            )
        )


@asynccontextmanager
async def serving(context: ssl.SSLContext) -> AsyncGenerator[Server]:
    server = Server()
    await server.start(context)
    try:
        yield server
    finally:
        await server.stop()


class Resolver(aiohttp.ThreadedResolver):
    async def real_close(self) -> None:
        pass


@pytest_asyncio.fixture
async def hass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[HomeAssistant]:
    # Home Assistant's own resolver would look for names by multicast, and these tests stay on this computer
    monkeypatch.setattr(aiohttp_client, "_async_make_resolver", lambda _hass: Resolver())
    monkeypatch.setattr(hue, "SETTLE", 0.05)
    monkeypatch.setattr(hue, "PAUSE", 0.01)
    home = HomeAssistant(str(tmp_path))
    loader.async_setup(home)
    home.config_entries = ConfigEntries(home, {})
    await async_load_base_functionality(home)
    await home.config.async_set_time_zone("Europe/Berlin")
    home.set_state(CoreState.running)
    yield home
    await home.async_stop(force=True)


class Flat:
    """Three lamps of the living room that hang on the simulated bridge, and one light moment for them."""

    def __init__(self, hass: HomeAssistant, server: Server) -> None:
        self.hass, self.server = hass, server
        self.tars: Tars
        self.link: HueLink

    async def begin(self) -> HueLink:
        entry = ConfigEntry(
            data={"host": self.server.host, "api_version": 2},
            discovery_keys=MappingProxyType({}),
            domain="hue",
            minor_version=1,
            options={},
            source=SOURCE_USER,
            subentries_data=None,
            title="Bridge",
            unique_id=BRIDGE_ID,
            version=1,
        )
        entry._async_set_state(self.hass, ConfigEntryState.LOADED, None)
        self.hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record

        settings = json.loads((ROOT / "tests/shared/settings.json").read_text(encoding="utf-8"))
        rids = {lamp.key: lamp.rid for lamp in self.server.state.bridge.lamps.values()}
        self.ids = {}
        for name in THREE:
            lamp = er.async_get(self.hass).async_get_or_create(
                "light", "hue", rids[name], config_entry=entry, capabilities=ABOUT, object_id_base=name
            )
            self.ids[name], self.rids = lamp.id, rids
            self.hass.states.async_set(lamp.entity_id, "off", ABOUT)
            settings["devices"][lamp.id] = {"room": "living_room"}
        settings["features"]["choreo"] = True
        settings["huePaired"] = True
        self.moment = {
            "id": "welcome",
            "name": "Welcome",
            "icon": "mdi:movie-open-outline",
            "room": "living_room",
            "plays": "button",
            "tracks": [{"id": "all", "name": "All", "lamps": [self.ids[name] for name in THREE]}],
            "on": [{"id": "s", "track": "all", "at": 0, "len": 1000, "to": {"bri": 40, "kelvin": 2700}}],
            "looks": {"all": {}},
        }
        settings["options"]["choreo"] = {"moments": [self.moment]}

        self.tars = await Tars.async_create(self.hass)
        await self.tars.store.async_save(settings, self.tars.store.revision)
        await self.tars.things.async_start()
        self.link = HueLink(self.tars)
        await self.link.async_start()
        return self.link

    async def pair(self, pressed: bool = True) -> list[dict[str, Any]]:
        """The events of one pairing, to its end."""
        events: list[dict[str, Any]] = []
        if pressed:
            await self.server.demo("POST", "/demo/press-button")
        self.link.pair(self.link.pairable(), events.append)
        await asyncio.wait([self.link._pairing], timeout=10)
        return events

    def waves(self) -> list[Any]:
        cues = resolve(self.moment, True, "day", Glow(100, 3500))
        return self.link.waves("welcome", True, "day", cues)

    async def ready(self) -> Any:
        """Paired, and the scenes are on the bridge."""
        assert (await self.pair())[-1] == {"state": "paired"}
        # not by asking for waves: that means a moment is playing, and then nothing is written
        await until(lambda: self.link._ready and self.link._syncing.done())
        (wave,) = self.waves()
        return wave

    async def stop(self) -> None:
        await self.link.async_stop()
        await self.tars.things.async_stop()


async def until(condition: Any, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the expected state never arrived"
        await asyncio.sleep(0.01)


@pytest_asyncio.fixture
async def server(certificates) -> AsyncGenerator[Server]:
    async with serving(certificates[0]) as running:
        yield running


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, server: Server) -> AsyncGenerator[Flat]:
    flat = Flat(hass, server)
    await flat.begin()
    yield flat
    await flat.stop()


async def test_pairing_waits_for_the_button(flat, server, certificates, caplog):
    caplog.set_level(logging.DEBUG)
    events: list[dict[str, Any]] = []
    flat.link.pair(flat.link.pairable(), events.append)
    await until(lambda: events)
    await asyncio.sleep(0.5)
    assert [e["state"] for e in events] == ["waiting"] and not flat.link.state()["paired"]
    await server.demo("POST", "/demo/press-button")
    await until(lambda: events[-1]["state"] == "paired")

    saved = (await flat.link._store.async_load())["bridges"][BRIDGE_ID]
    assert saved["key"] in server.state.keys and saved["fingerprint"] == certificates[2].hex()
    assert flat.link.state() == {"paired": True, "bridges": 1, "lost": False}
    for text in (json.dumps(events), json.dumps(flat.link.state()), caplog.text):
        assert saved["key"] not in text


async def test_pairing_without_the_button_is_late(flat, server, monkeypatch):
    monkeypatch.setattr(hue, "PAIR_SECONDS", 2)
    events = await flat.pair(pressed=False)
    assert [e["state"] for e in events] == ["waiting", "waiting", "late"]
    assert not flat.link.state()["paired"] and server.state.keys == {"demo-app-key"}


async def test_scenes_are_written_and_start_the_lamps_together(flat, server):
    wave = await flat.ready()
    zone = next(z for z in server.state.bridge.zones.values() if z["metadata"]["name"] == "TARS Living room")
    assert {c["rid"] for c in zone["children"]} == {flat.rids[name] for name in THREE}
    scene = next(s for s in server.state.bridge.scenes.values() if s["group"]["rid"] == zone["id"])
    assert scene["metadata"]["name"] == "Welcome"
    assert all(a["action"]["dynamics"] == {"duration": 1000} for a in scene["actions"])

    await server.demo("DELETE", "/demo/timeline")
    assert await wave.play() is True
    events = (await server.demo("GET", "/demo/timeline"))["events"]
    assert {e["lamp"] for e in events} == set(THREE) and len(events) == 3
    assert {(e["start"], e["duration"], e["source"]) for e in events} == {(0, 1000, "scene")}
    assert all(e["target"]["brightness"] == 40 and e["target"]["mirek"] == 370 for e in events)


async def test_another_certificate_ends_the_pairing_and_gets_no_key(flat, server, certificates):
    wave = await flat.ready()
    await flat.link.async_stop()  # no run of its own in between, only the recall
    port = server.port
    await server.stop()
    server.seen.clear()
    await server.start(certificates[1], port)

    assert await wave.play() is False
    assert server.seen == []  # not one request arrived, so no key either
    assert flat.link.state()["lost"] is True
    assert (await flat.link._store.async_load())["bridges"][BRIDGE_ID]["lost"] is True
    assert flat.waves() == []


async def test_a_key_that_is_no_longer_accepted_ends_the_pairing(flat, server):
    wave = await flat.ready()
    server.state.keys = {"demo-app-key"}
    assert await wave.play() is False
    assert flat.link.state()["lost"] is True


@pytest.mark.parametrize("trouble", ["gone", "slow"])
async def test_a_bridge_that_does_not_answer_falls_back_within_a_second(flat, server, trouble):
    wave = await flat.ready()
    if trouble == "gone":
        await server.stop()
    else:
        server.delay = 5
    started = time.monotonic()
    assert await wave.play() is False
    assert time.monotonic() - started < 1.5
    assert flat.link.state()["lost"] is False


async def test_unpair_removes_what_is_ours_and_nothing_else(flat, server):
    lamps = [{"rid": lamp.rid, "rtype": "light"} for lamp in list(server.state.bridge.lamps.values())[:3]]
    zone = server.state.bridge.post("zone", {"metadata": {"name": "Own", "archetype": "other"}, "children": lamps})
    server.state.bridge.post(
        "scene",
        {
            "metadata": {"name": "Own"},
            "group": {"rid": zone, "rtype": "zone"},
            "actions": [{"target": lamps[0], "action": {"on": {"on": True}}}],
        },
    )
    before = server.dump()
    await flat.ready()
    assert server.dump() != before
    await flat.link.async_unpair()
    assert server.dump() == before
    assert await flat.link._store.async_load() is None and not flat.link.state()["paired"]
