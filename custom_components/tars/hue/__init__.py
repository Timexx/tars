"""The Hue Bridge, if the person has paired it: scenes of TARS, so that many lamps start at the same moment.

"The bridge" in docs/moments.md describes it. Without a pairing everything here says no, and the lamps go the normal
way. Keys, hosts and names never go to a log or to the interface.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Collection, Coroutine, Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Any, Final

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import color as color_util
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from ..features.moments import Cue, length_of
from .client import TIMEOUT, Client, HueError, Lost, async_fingerprint, async_pair
from .scenes import MIREK, Lamp, Plan, SceneKey, fits, plan_of, waves
from .sync import Gate, Interrupted, clear, reconcile

if TYPE_CHECKING:
    from ..runtime import Tars

_LOGGER = logging.getLogger(__name__)

# ids of the zones, scenes and grouped lights of TARS, for those who have no way to the running object
OWN: HassKey[set[str]] = HassKey(f"{DOMAIN}_hue_own")

# seconds after the last change until the bridge is looked at, and between two writes
SETTLE: Final = 5.0
PAUSE: Final = 0.2
# after a failure, the last one again and again
RETRY: Final = (300, 1800, 3600)
PAIR_SECONDS: Final = 30
# how long a moment can keep the bridge from being written to
LONGEST_PLAY: Final = 60
REMOVE_SECONDS: Final = 10
STOP_SECONDS: Final = 1.0

COLOUR_MODES: Final = frozenset({"hs", "xy", "rgb", "rgbw", "rgbww"})

type Send = Callable[[dict[str, Any]], None]


class PairError(Exception):
    """There is nothing to pair with, or somebody is at it already."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Wave:
    """Lamps that one message to the bridge sets going, with what each of them will do then."""

    def __init__(self, cues: Sequence[Cue], play: Callable[[], Awaitable[bool]]) -> None:
        self.cues, self.play = cues, play


class HueLink:
    """The own scenes of TARS on the bridges that are paired."""

    def __init__(self, tars: Tars) -> None:
        self.tars, self.hass = tars, tars.hass
        # a loop time until which a moment plays
        self.busy_until = 0.0
        self._store: Store[dict[str, Any]] = Store(self.hass, 1, f"{DOMAIN}.hue", private=True, atomic_writes=True)
        self._bridges: dict[str, dict[str, Any]] = {}
        self._loaded = False
        self._running = False
        self._stops: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._syncing: asyncio.Task[None] | None = None
        self._pairing: asyncio.Task[None] | None = None
        self._writing: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._changes = 0
        self._clients: dict[str, Client] = {}
        self._plan = Plan()
        # the scenes that are on a bridge as they should be
        self._ready: dict[tuple[str, SceneKey], str] = {}
        self._failures, self._failed, self._retry_at = 0, "", 0.0

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        """Read what is paired, and see to the scenes once Home Assistant has started."""
        await self._load()
        self._stops.append(async_at_started(self.hass, self._begin))

    async def async_stop(self) -> None:
        """Leave no timer and no listener behind."""
        self._running = False
        self._changes += 1
        while self._stops:
            self._stops.pop()()
        self._cancel_timer()
        tasks = [task for task in (self._syncing, self._pairing) if task and not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
        if self._writing and not self._writing.done():
            await asyncio.wait([self._writing], timeout=STOP_SECONDS)

    async def async_remove(self) -> None:
        """TARS is being removed: its zones and scenes go, then the key."""
        await self.async_stop()
        try:
            await self._load()
        except Exception:  # a record that cannot be read goes all the same
            _LOGGER.warning("What was paired with the Hue Bridge could not be read")
        await self._forget_all()

    async def _load(self) -> None:
        if not self._loaded:
            self._bridges = (await self._store.async_load() or {}).get("bridges", {})
            self._loaded = True
        self._publish()

    async def _save(self) -> None:
        self._publish()
        await self._store.async_save({"bridges": self._bridges})

    @callback
    def _publish(self) -> None:
        own = self.hass.data.setdefault(OWN, set())
        own.clear()
        for record in self._bridges.values():
            own.update(record["zones"], record["scenes"])
            own.update(zone["grouped"] for zone in record["zones"].values() if zone["grouped"])

    @callback
    def _begin(self, hass: HomeAssistant) -> None:
        self._running = True
        self._stops += [
            self.tars.store.async_listen(self._changed),
            *(
                hass.bus.async_listen(event, self._changed)
                for event in (er.EVENT_ENTITY_REGISTRY_UPDATED, dr.EVENT_DEVICE_REGISTRY_UPDATED)
            ),
        ]
        self._changed()

    # ------------------------------------------------------------------ what others ask

    @callback
    def waves(self, moment: str, on: bool, phase: str | None, cues: Sequence[Cue]) -> list[Wave]:
        """The part of these cues that prepared scenes can take over right now. Each cue is in one wave at most."""
        if cues:
            until = self.hass.loop.time() + min(length_of(cues) / 1000, LONGEST_PLAY)
            self.busy_until = max(self.busy_until, until)
        if phase is None or not self._wanted():
            return []
        lamps, uses = self._plan.uses.get((moment, on, phase), ({}, []))
        found: list[Wave] = []
        for bridge, wave in waves(cues, lamps):
            asked = {cue.lamp for cue, _ in wave}
            for use in uses:
                if use.bridge != bridge or use.members.keys() != asked or self._lost(bridge):
                    continue
                if not (scene := self._ready.get((bridge, use.scene))):
                    continue
                if not all(
                    fits(use.members[cue.lamp], cue, duration) and self._reachable(use.members[cue.lamp].lamp)
                    for cue, duration in wave
                ):
                    continue
                # for lamps that go with the day, what the scene really does is what TARS has to remember
                shown = tuple(
                    cue if cue.share is None else replace(cue, look=use.members[cue.lamp].look) for cue, _ in wave
                )
                found.append(Wave(shown, partial(self._recall, bridge, scene)))
                break
        return found

    @callback
    def _lost(self, bridge: str) -> bool:
        return self._bridges.get(bridge, {}).get("lost", True)

    @callback
    def owns(self, resource: str) -> bool:
        """Whether a room, zone or scene of the bridge is one of TARS. For the inventory, which shows none of them."""
        return resource in self.hass.data.get(OWN, ())

    @callback
    def state(self) -> dict[str, Any]:
        return {
            "paired": bool(self._bridges),
            "bridges": len(self._connected()),
            "lost": any(record["lost"] for record in self._bridges.values()),
        }

    # ------------------------------------------------------------------ pairing

    @callback
    def pairable(self) -> dict[str, str]:
        """Host by bridge of those that have to be paired."""
        if self._pairing and not self._pairing.done():
            raise PairError("busy")
        if not (entries := self._connected()):
            raise PairError("old_bridge" if self.hass.config_entries.async_loaded_entries("hue") else "no_bridge")
        return {
            bridge: entry.data["host"]
            for bridge, entry in entries.items()
            if self._bridges.get(bridge, {"lost": True})["lost"]
        }

    @callback
    def pair(self, asked: Mapping[str, str], send: Send) -> CALLBACK_TYPE:
        """Wait for the button. Returns how to give up."""
        task = self._pairing = self.hass.async_create_background_task(
            self._pair(asked, send), f"{DOMAIN} hue pairing", eager_start=False
        )

        @callback
        def cancel() -> None:
            task.cancel()

        return cancel

    async def _pair(self, asked: Mapping[str, str], send: Send) -> None:
        try:
            if not asked:
                send({"state": "paired"})
                return
            loop = self.hass.loop
            deadline = loop.time() + PAIR_SECONDS
            pins: dict[str, bytes] = {}
            answered = False
            while (left := deadline - loop.time()) > 0.05:
                send({"state": "waiting", "left": math.ceil(left - 0.05)})
                tick = loop.time()
                keys = await asyncio.gather(
                    *(self._ask(bridge, host, pins, min(TIMEOUT, left)) for bridge, host in asked.items())
                )
                for bridge, key in zip(asked, keys, strict=True):
                    if key:
                        await asyncio.shield(self._keep(bridge, key, pins[bridge]))
                        send({"state": "paired"})
                        return
                answered = answered or "" in keys
                await asyncio.sleep(max(0.0, min(tick + 1, deadline) - loop.time()))
            send({"state": "late" if answered else "failed"})
        except Exception as error:
            _LOGGER.warning("Pairing with the Hue Bridge failed: %s", type(error).__name__)
            send({"state": "failed"})

    async def _ask(self, bridge: str, host: str, pins: dict[str, bytes], timeout: float) -> str | None:
        """The key, "" if the button was not pressed, None without an answer."""
        try:
            if bridge not in pins:
                pins[bridge] = await async_fingerprint(host, timeout)
            return await async_pair(self._session(), host, pins[bridge], timeout) or ""
        except HueError:
            return None

    async def _keep(self, bridge: str, key: str, fingerprint: bytes) -> None:
        old = self._bridges.get(bridge, {"zones": {}, "scenes": {}})
        self._bridges[bridge] = {**old, "key": key, "fingerprint": fingerprint.hex(), "lost": False}
        await self._save()
        self._failed = ""
        self._changed()

    async def async_unpair(self) -> None:
        if self._pairing and not self._pairing.done():
            self._pairing.cancel()
            await asyncio.wait([self._pairing])  # a key that is just being kept is there to be forgotten
        self._changes += 1  # a run that is writing gives up
        await self._forget_all()

    async def _forget_all(self) -> None:
        """Remove what is ours from every bridge that answers, then forget the keys."""
        async with self._lock:
            self._ready.clear()
            self._plan = Plan()
            try:
                async with asyncio.timeout(REMOVE_SECONDS):
                    await asyncio.gather(*(self._clear(bridge) for bridge in self._bridges))
            except TimeoutError:
                _LOGGER.warning("Not all scenes of TARS could be removed from the Hue Bridge in time")
            finally:  # whatever happened on the bridge, no key stays behind
                self._bridges, self._clients = {}, {}
                self._publish()
                await self._store.async_remove()

    async def _clear(self, bridge: str) -> None:
        try:
            record = self._bridges[bridge]
            if not record["zones"] and not record["scenes"]:
                return
            # none for a pairing that is lost, or a bridge that Home Assistant no longer has
            client = None if record["lost"] else self._client(bridge, loaded=False)
            if client is None:
                raise HueError
            await clear(client, record, partial(asyncio.sleep, PAUSE))
        except Exception:  # whatever it is, the key still has to go
            _LOGGER.warning("Scenes of TARS stay on a Hue Bridge that could not be reached")

    # ------------------------------------------------------------------ keeping the bridge right

    @callback
    def _changed(self, *_: object) -> None:
        if self._running:
            self._changes += 1
            self._later(SETTLE)

    @callback
    def _later(self, seconds: float) -> None:
        self._cancel_timer()
        self._timer = async_call_later(self.hass, seconds, self._due)

    @callback
    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    @callback
    def _due(self, _: object) -> None:
        self._timer = None
        if self._syncing is None or self._syncing.done():  # a running one plans the next itself
            self._syncing = self.hass.async_create_background_task(self._sync(), f"{DOMAIN} hue scenes")

    def _wanted(self) -> bool:
        settings = self.tars.store.settings
        return bool(self._bridges and settings and settings["huePaired"] and settings["features"]["choreo"])

    async def _sync(self) -> None:
        async with self._lock:
            changes = self._changes
            try:
                await self._reconcile(changes)
            except Exception as error:  # a traceback could name the host
                _LOGGER.warning("The scenes on the Hue Bridge could not be looked after: %s", type(error).__name__)
                self._fail(self._plan.signature, changes)
        if changes != self._changes and self._running and self._timer is None:
            self._later(SETTLE)

    async def _reconcile(self, changes: int) -> None:
        settings = self.tars.store.settings
        self._plan = plan = plan_of(settings, self._lamps) if self._wanted() else Plan()
        signature = plan.signature
        now = self.hass.loop.time()
        if signature == self._failed and now < self._retry_at - 0.5:
            self._later(self._retry_at - now)
            return
        failed = False
        for bridge, record in list(self._bridges.items()):
            zones = plan.zones.get(bridge, {})
            if record["lost"] or not (zones or record["zones"] or record["scenes"]):
                continue
            if bridge not in self._connected(loaded=False):  # taken out of Home Assistant
                continue
            if (client := self._client(bridge)) is None:
                failed = True
                continue
            gate = Gate(partial(self._wait, changes), self._save, self._unready, self._hold)
            try:
                await self._wait(changes)
                failed |= await reconcile(
                    client,
                    record,
                    zones,
                    plan.scenes.get(bridge, {}),
                    plan.slots.get(bridge, {}),
                    gate,
                    partial(self._set_ready, bridge),
                )
            except Interrupted:
                return
            except Lost:
                await self._lose(bridge)
            except HueError:
                failed = True
        if failed:
            self._fail(signature, changes)
        else:
            self._failures, self._failed = 0, ""

    @callback
    def _fail(self, signature: str, changes: int) -> None:
        if not self._failures:
            _LOGGER.warning("The Hue Bridge did not take the scenes of TARS, trying again later")
        delay = RETRY[min(self._failures, len(RETRY) - 1)]
        self._failures += 1
        self._failed, self._retry_at = signature, self.hass.loop.time() + delay
        if changes == self._changes and self._running:
            self._later(delay)

    async def _wait(self, changes: int) -> None:
        """The bridge stores scenes in the lamps: not while a moment plays, and never in a hurry."""
        await asyncio.sleep(PAUSE)
        while (left := self.busy_until - self.hass.loop.time()) > 0 and changes == self._changes:
            await asyncio.sleep(min(left, 1))
        if changes != self._changes:
            raise Interrupted

    async def _hold(self, work: Coroutine[Any, Any, None]) -> None:
        self._writing = task = self.hass.async_create_background_task(work, f"{DOMAIN} hue write")
        task.add_done_callback(lambda done: done.cancelled() or done.exception())  # also if nobody waits any more
        await asyncio.shield(task)

    @callback
    def _set_ready(self, bridge: str, key: SceneKey, scene: str) -> None:
        self._ready[bridge, key] = scene

    @callback
    def _unready(self, scene: str) -> None:
        for key in [key for key, rid in self._ready.items() if rid == scene]:
            del self._ready[key]

    # ------------------------------------------------------------------ playing

    async def _recall(self, bridge: str, scene: str) -> bool:
        record, client = self._bridges.get(bridge), self._client(bridge)
        if not record or record["lost"] or client is None or scene not in self._ready.values():
            return False
        try:
            await client.recall(scene)
        except Lost:
            await self._lose(bridge)
            return False
        except Exception:  # whatever it is, the lamps go the normal way
            self._changed()  # somebody may have deleted it
            return False
        return True

    async def _lose(self, bridge: str) -> None:
        if (record := self._bridges.get(bridge)) and not record["lost"]:
            record["lost"] = True
            for key in [key for key in self._ready if key[0] == bridge]:
                del self._ready[key]
            _LOGGER.warning("The pairing with the Hue Bridge no longer holds, it has to be paired again")
            await self._save()

    # ------------------------------------------------------------------ the bridges and lamps of Home Assistant

    def _session(self) -> Any:
        # the certificate is checked by its fingerprint, request by request
        return async_get_clientsession(self.hass, verify_ssl=False)

    @callback
    def _connected(self, loaded: bool = True) -> dict[str, ConfigEntry]:
        """The version 2 bridges of Home Assistant, by their id."""
        entries = (
            self.hass.config_entries.async_loaded_entries("hue")
            if loaded
            else self.hass.config_entries.async_entries("hue")
        )
        return {entry.unique_id: entry for entry in entries if entry.data.get("api_version") == 2 and entry.unique_id}

    @callback
    def _client(self, bridge: str, loaded: bool = True) -> Client | None:
        entry, record = self._connected(loaded).get(bridge), self._bridges.get(bridge)
        if entry is None or record is None:
            return None
        about = (entry.data["host"], record["key"], bytes.fromhex(record["fingerprint"]))
        if (client := self._clients.get(bridge)) is None or client.about != about:
            client = self._clients[bridge] = Client(self._session(), *about)
        return client

    @callback
    def _lamps(self, moment: Mapping[str, Any]) -> dict[str, Lamp]:
        """The lamps of a moment that a scene can switch, the same ones the moment itself plays."""
        lamps: dict[str, Lamp] = {}
        for track in moment["tracks"]:
            for device in track["lamps"]:
                found = self.tars.things.device(device)
                if not found or not found["lamp"] or (moment["plays"] == "room" and found["room"] != moment["room"]):
                    continue
                if lamp := self._lamp(found["entities"]["main"]):
                    lamps[device] = lamp
        return lamps

    @callback
    def _lamp(self, entity_id: str) -> Lamp | None:
        entry = er.async_get(self.hass).async_get(entity_id)
        if (
            not entry
            or entry.platform != "hue"
            or entry.domain != "light"
            or entry.translation_key in ("gradient_segment", "hue_grouped_light")
        ):
            return None
        config = self.hass.config_entries.async_get_entry(entry.config_entry_id or "")
        if not config or config.unique_id not in self._bridges or self._bridges[config.unique_id]["lost"]:
            return None
        state = self.hass.states.get(entity_id)
        about = {**(entry.capabilities or {}), **(state.attributes if state else {})}
        modes = set(about.get("supported_color_modes") or ())
        warmest, coldest = about.get("min_color_temp_kelvin"), about.get("max_color_temp_kelvin")
        mirek = MIREK
        if warmest and coldest:
            mirek = (
                max(MIREK[0], color_util.color_temperature_kelvin_to_mired(coldest)),
                min(MIREK[1], color_util.color_temperature_kelvin_to_mired(warmest)),
            )
        return Lamp(
            entry.unique_id,
            config.unique_id,
            entity_id,
            dim=bool(modes - {"onoff"}),
            temp="color_temp" in modes,
            colour=bool(modes & COLOUR_MODES),
            mirek=mirek,
        )

    @callback
    def _reachable(self, lamp: Lamp) -> bool:
        state = self.hass.states.get(lamp.entity)
        return state is not None and state.state != STATE_UNAVAILABLE


# ---------------------------------------------------------------------- commands


@callback
def _link(hass: HomeAssistant) -> HueLink:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data.hue
    raise HomeAssistantError("TARS is not running")


@websocket_api.websocket_command({vol.Required("type"): "tars/hue/pair"})
@websocket_api.require_admin
@callback
def ws_pair(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A subscription: how the wait for the button goes. Unsubscribing gives up."""
    link = _link(hass)
    try:
        asked = link.pairable()
    except PairError as error:
        connection.send_error(msg["id"], error.code, "Pairing is not possible right now")
        return
    connection.send_result(msg["id"])

    @callback
    def send(event: dict[str, Any]) -> None:
        connection.send_event(msg["id"], event)

    connection.subscriptions[msg["id"]] = link.pair(asked, send)


@websocket_api.websocket_command({vol.Required("type"): "tars/hue/unpair"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_unpair(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    await _link(hass).async_unpair()
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "tars/hue/state"})
@websocket_api.require_admin
@callback
def ws_state(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_result(msg["id"], _link(hass).state())


@callback
def async_register(hass: HomeAssistant) -> None:
    """The commands for pairing."""
    for command in (ws_pair, ws_unpair, ws_state):
        websocket_api.async_register_command(hass, command)


__all__: Collection[str] = ("OWN", "HueLink", "PairError", "Wave", "async_register")
