"""An invented flat with everything TARS does by itself, for the tests in test_feature_*.py.

The settings begin with every feature switched off and nothing chosen. Lamps answer at once, unless a test says otherwise.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.core import Context, HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.tars.features import Feature
from custom_components.tars.runtime import Tars

ROOMS = {
    "living_room": "mdi:sofa",
    "kitchen": "mdi:pot-steam-outline",
    "hallway": "mdi:door",
    "bedroom": "mdi:bed-king-outline",
    "bathroom": "mdi:shower",
    "study": "mdi:desk",
}
MODES = {
    "on": ["onoff"],
    "dim": ["brightness"],
    "temp": ["color_temp"],
    "color": ["color_temp", "xy"],
}
# device class of the sensors, by kind
SENSORS = {"motion": "motion", "presence": "occupancy", "door": "door", "window": "window"}


class House:
    """`house.ids["ceiling"]` is what the settings use, `house.entity("ceiling")` what Home Assistant uses."""

    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.settings = hass, settings
        self.tars: Tars | None = None
        self.ids: dict[str, str] = {}
        self._entities: dict[str, str] = {}
        # every call of an action: when, action, names, values
        self.calls: list[tuple[datetime, str, list[str], dict[str, Any]]] = []
        self.contexts: list[Context] = []
        # names of lamps that raise, and of those that never answer
        self.broken: set[str] = set()
        self.silent: set[str] = set()
        for domain in ("light", "switch", "media_player"):
            for service in ("turn_on", "turn_off"):
                hass.services.async_register(domain, service, self._switch)
        settings["floors"] = [{"id": "ground", "name": "Ground floor"}, {"id": "upper", "name": "Upper floor"}]
        settings["rooms"] = [
            {
                "id": room,
                "name": room.replace("_", " ").capitalize(),
                "icon": icon,
                "floor": "upper" if room in ("bedroom", "study") else "ground",
                "groups": [],
            }
            for room, icon in ROOMS.items()
        ]
        settings["devices"] = {}
        settings["features"] = dict.fromkeys(settings["features"], False)
        settings["house"]["modes"] = dict.fromkeys(settings["house"]["modes"], True)
        settings["house"]["freeDays"] = [5, 6]
        settings["house"]["skip"] = {"work": [], "free": []}
        settings["house"]["dusk"] = False
        settings["house"]["plan"] = {
            kind: {"early": 330, "waking": 390, "active": 420, "day": 510, "evening": 1080, "winddown": 1290, "night": 1380}
            for kind in ("work", "free")
        }  # fmt: skip
        settings["others"] = {}
        settings["roomModes"] = []
        settings["options"] = {
            "motion": {"rooms": [], "minutes": 5, "without": [], "dark": [], "each": {}},
            "evening": {"on": [], "off": [], "when": "dark"},
            "follow": {"lamps": []},
            "wake": {"lamps": []},
            "timer": {"devices": []},
            "climate": {"rooms": [], "from": 40, "to": 60},
            "simulation": {"lamps": []},
            "guard": {"sensors": [], "robot": True, "calm": 10},
            "choreo": {"moments": []},
            "guests": {"rooms": [], "shared": [], "open": {}, "wifi": ""},
            "camera": {"cameras": [], "watch": True, "empty": True, "sound": False, "people": [], "months": 0},
        }

    # ------------------------------------------------------------------ building

    def _add(
        self,
        domain: str,
        name: str,
        room: str | None,
        state: str,
        attributes: dict[str, Any],
        platform: str = "test",
        **placed: Any,
    ) -> str:
        entry = er.async_get(self.hass).async_get_or_create(domain, platform, name, object_id_base=name)
        self.ids[name], self._entities[name] = entry.id, entry.entity_id
        attributes = {"friendly_name": name.replace("_", " ").capitalize(), **attributes}
        self.hass.states.async_set(entry.entity_id, state, attributes)
        self.settings["devices"][entry.id] = {**({"room": room} if room else {}), **placed}
        return entry.id

    def lamp(
        self, name: str, room: str | None, can: str = "color", state: str = "off", effects: bool = False, **placed: Any
    ) -> str:
        """`effects`: it can burn like a candle, as Hue lamps do."""
        more = {"effect_list": ["off", "candle"], "effect": None} if effects else {}
        return self._add("light", name, room, state, {"supported_color_modes": MODES[can]} | more, **placed)

    def socket(self, name: str, room: str | None, state: str = "off", **placed: Any) -> str:
        return self._add("switch", name, room, state, {"device_class": "outlet"}, **placed)

    def tv(self, name: str, room: str | None, state: str = "playing") -> str:
        return self._add("media_player", name, room, state, {"device_class": "tv"})

    def sensor(self, name: str, room: str | None, kind: str = "motion", state: str = "off") -> str:
        """Kinds: motion, presence, door, window."""
        return self._add("binary_sensor", name, room, state, {"device_class": SENSORS[kind]})

    def camera(self, name: str, room: str | None, streams: bool = True, platform: str = "test") -> str:
        """With the platform of a recorder, such as unifiprotect, it has one."""
        return self._add("camera", name, room, "idle", {"supported_features": 2 if streams else 0}, platform)

    def vacuum(self, name: str, room: str | None, state: str = "docked") -> str:
        return self._add("vacuum", name, room, state, {})

    async def begin(self, *features: str, done: bool = True, **options: dict[str, Any]) -> Tars:
        """Switch these features on, with these options, and start TARS."""
        for feature in features:
            self.settings["features"][feature] = True
        for feature, chosen in options.items():
            self.settings["options"][feature] |= chosen
        self.tars = await Tars.async_create(self.hass)
        await self.save()
        await self.tars.store.async_set_place({"page": "done", "done": done})
        await self.tars.async_start()
        await self.hass.async_block_till_done()
        return self.tars

    # ------------------------------------------------------------------ things that happen

    async def save(self) -> None:
        """What was changed in `settings` is saved, as the settings page does it."""
        assert self.tars
        await self.tars.store.async_save(self.settings, self.tars.store.revision)
        await self.hass.async_block_till_done()

    async def mode(self, mode: str, on: bool = True) -> None:
        assert self.tars
        await self.tars.mode.async_set(mode, on)
        await self.hass.async_block_till_done()

    async def set(self, name: str, state: str, *, by: Context | None = None, **attributes: Any) -> None:
        """The state changes: a sensor sees something, somebody uses a lamp at the wall, a device is gone.
        `by`: Context(user_id=...) for somebody in Home Assistant, the context of an automation, or nothing for the wall.
        """
        self._put(name, state, by, attributes)
        await self.hass.async_block_till_done()

    def _put(self, name: str, state: str, by: Context | None, attributes: dict[str, Any]) -> None:
        old = self.hass.states.get(self._entities[name])
        kept = {} if state in ("off", "unavailable") else dict(old.attributes) if old else {}
        if old and state in ("off", "unavailable"):
            fixed = ("friendly_name", "supported_color_modes", "effect_list", "device_class", "entity_id")
            fixed += ("unit_of_measurement",)
            kept = {key: value for key, value in old.attributes.items() if key in fixed}
        self.hass.states.async_set(self._entities[name], state, kept | attributes, context=by or Context())

    async def restart(self, between: Any = None) -> Tars:
        """TARS stops, `between` happens (something to await), and it starts again. Lamps and sensors stay as they are."""
        assert self.tars
        await self.stop()
        if between is not None:
            await between
        self.tars = await Tars.async_create(self.hass)
        await self.tars.async_start()
        await self.hass.async_block_till_done()
        return self.tars

    async def stop(self) -> None:
        if self.tars:
            await self.hass.async_block_till_done()
            await self.tars.async_stop()
            self.tars = None

    # ------------------------------------------------------------------ looking

    def entity(self, name: str) -> str:
        return self._entities[name]

    def now(self, name: str) -> State:
        state = self.hass.states.get(self._entities[name])
        assert state
        return state

    def on(self, *names: str) -> bool:
        return all(self.now(name).state == "on" for name in names)

    def lit(self) -> set[str]:
        """The names of all lamps and sockets that are on."""
        return {
            name
            for name, entity in self._entities.items()
            if entity.split(".")[0] in ("light", "switch") and self.on(name)
        }

    def level(self, name: str) -> int:
        """Brightness in percent."""
        return round(self.now(name).attributes.get("brightness", 0) / 2.55)

    def feature(self, key: str) -> Feature:
        assert self.tars
        return self.tars.features[key]

    def why(self, name: str) -> str | None:
        """The reason TARS has for this lamp, or None if it was not TARS."""
        assert self.tars
        why = self.tars.automatic.why(self.ids[name])
        return why["reason"] if why else None

    def messages(self) -> list[tuple[str, str]]:
        """Level and text of every message there is, the newest first."""
        assert self.tars
        return [
            (m["level"], f"{m['title']}: {m['message']}" if m["title"] else m["message"])
            for m in self.tars.messages.items
        ]

    async def _switch(self, call: ServiceCall) -> None:
        ids = call.data["entity_id"]
        ids = [ids] if isinstance(ids, str) else list(ids)
        names = [name for entity in ids for name, known in self._entities.items() if known == entity]
        values = {key: value for key, value in call.data.items() if key != "entity_id"}
        self.calls.append((datetime.now(UTC), f"{call.domain}.{call.service}", names, values))
        self.contexts.append(call.context)
        for name in names:
            if name in self.broken or name in self.silent:
                continue
            state = self.now(name)
            if call.service == "turn_off":
                self._put(name, "off", call.context, {})
                continue
            modes, shown = state.attributes.get("supported_color_modes") or ["onoff"], {}
            if modes != ["onoff"]:
                shown["brightness"] = round(values.get("brightness_pct", 100) * 2.55)
                shown["color_mode"] = state.attributes.get("color_mode") or modes[0]
            if "color_temp_kelvin" in values and "color_temp" in modes:
                shown |= {
                    "color_temp_kelvin": values["color_temp_kelvin"],
                    "color_mode": "color_temp",
                    "hs_color": None,
                }
            if "rgb_color" in values and "xy" in modes:
                from homeassistant.util.color import color_RGB_to_hs

                shown |= {
                    "color_mode": "xy",
                    "color_temp_kelvin": None,
                    "hs_color": color_RGB_to_hs(*values["rgb_color"]),
                }
            if "effect_list" in state.attributes:
                # measured on a Hue lamp: an effect begins with values of its own, and a colour ends it
                effect = state.attributes.get("effect") or "off"
                if "color_temp_kelvin" in values or "rgb_color" in values:
                    effect = "off"
                if "effect" in values:
                    effect = values["effect"]
                    shown |= {"brightness": 84, "color_temp_kelvin": 2336, "color_mode": "color_temp"}
                shown["effect"] = effect
            self._put(name, "on", call.context, shown)
        if self.broken & set(names):
            raise HomeAssistantError("cannot be reached")


def listeners(hass: HomeAssistant) -> dict[str, int]:
    """To compare before a start and after a stop. The last one belongs to the memory, which saves at the very end."""
    return {event: count for event, count in hass.bus.async_listeners().items() if event != "homeassistant_final_write"}


def timers(hass: HomeAssistant) -> int:
    """How many calls are planned that belong to TARS."""
    return sum("custom_components.tars" in repr(handle) for handle in hass.loop._scheduled if not handle.cancelled())  # type: ignore[attr-defined]
