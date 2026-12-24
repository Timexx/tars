"""The lamps and blinds of a room, as guests have them: how they are, and switching them through layer 4."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .light import Lamp, Shine, data, height, percent

if TYPE_CHECKING:
    from ..runtime import Tars

_LOGGER = logging.getLogger(__name__)

REASON: Final = "guests"
# what a guest may move: not an awning outside, not a window, not a garage
BLINDS: Final = (None, "blind", "shutter", "curtain", "shade")
# so long a lamp is out of reach until it counts as without power
POWERLESS: Final = timedelta(minutes=1)


class Rooms:
    def __init__(self, tars: Tars) -> None:
        self.tars, self.hass, self.things = tars, tars.hass, tars.things

    # ------------------------------------------------------------------ lamps

    def lamps(self, room: str) -> list[Lamp]:
        """Every lamp of the room, reachable or not."""
        settings = self.tars.store.settings
        if settings is None:
            return []
        found = []
        for lamp in self.things.lamps(room):
            device, placed = self.things.devices[lamp], settings["devices"][lamp]
            can = "color" if device.get("can") == "gradient" else device.get("can")
            found.append(Lamp(lamp, can, height(device["name"], device.get("can"), placed.get("at"))))
        return found

    def reachable(self, room: str) -> list[Lamp]:
        return [lamp for lamp in self.lamps(room) if self.things.state(lamp.id) is not None]

    def lit(self, room: str) -> list[str]:
        return [lamp for lamp in self.things.lamps(room) if self.is_on(lamp)]

    def is_on(self, lamp: str) -> bool:
        return (state := self.things.state(lamp)) is not None and state.state == STATE_ON

    def level(self, room: str) -> int:
        """The brightest lamp that is on, in percent. 0: all are off."""
        return max(
            (percent(self.things.state(lamp).attributes.get("brightness")) for lamp in self.lit(room)),  # type: ignore[union-attr]
            default=0,
        )

    def colour(self, room: str) -> str | None:
        """Of the brightest lamp that says one, as "#rrggbb"."""
        states = [state for lamp in self.lit(room) if (state := self.things.state(lamp))]
        for state in sorted(states, key=lambda state: -(state.attributes.get("brightness") or 255)):
            if rgb := state.attributes.get("rgb_color"):
                return "#" + "".join(f"{max(0, min(255, round(part))):02x}" for part in rgb[:3])
        return None

    async def async_shine(
        self, lamps: Sequence[Lamp], shines: Mapping[str, Shine], transition: float, *, person: bool = True
    ) -> list[str]:
        """Do what `shines` says, lamps it does not name stay. What is off already is left alone.

        `person`: a guest or a host asked for it, also in a room that belongs to somebody's visit.
        """
        groups: dict[str, tuple[bool, dict[str, Any], list[str]]] = {}
        for lamp in lamps:
            if (shine := shines.get(lamp.id)) is None or (not shine.on and not self.is_on(lamp.id)):
                continue
            values = data(lamp, shine, transition)
            groups.setdefault(f"{shine.on} {values}", (shine.on, values, []))[2].append(lamp.id)
        results = await asyncio.gather(
            *(
                self.tars.automatic.async_switch(found, on, REASON, values, urgent=True, person=person)
                for on, values, found in groups.values()
            )
        )
        return [lamp for result in results for lamp in result]

    async def async_off(self, lamps: Iterable[str], transition: float, *, person: bool = True) -> list[str]:
        if not (found := [lamp for lamp in lamps if self.is_on(lamp)]):
            return []
        return await self.tars.automatic.async_switch(
            found, False, REASON, {"transition": transition}, urgent=True, person=person
        )

    # ------------------------------------------------------------------ power

    def dead(self, room: str) -> bool:
        """A lamp can't be reached for a while, though others of the same make can: somebody used the wall switch."""
        now = dt_util.utcnow()
        gone = [
            lamp
            for lamp in self.things.lamps(room)
            if (entity := self.things.entity(lamp))
            and (state := self.hass.states.get(entity))
            and state.state == STATE_UNAVAILABLE
            and now - state.last_changed >= POWERLESS
        ]
        if not gone:
            return False
        answering = {
            self._maker(lamp)
            for lamp in self.things.lamps()
            if (entity := self.things.entity(lamp))
            and (state := self.hass.states.get(entity))
            and state.state in (STATE_ON, STATE_OFF)
        }
        return any(self._maker(lamp) in answering for lamp in gone)

    def _maker(self, lamp: str) -> tuple[str, str]:
        entry = er.async_get(self.hass).async_get(self.things.entity(lamp) or lamp)
        if entry is None:
            return "", ""
        device = dr.async_get(self.hass).async_get(entry.device_id) if entry.device_id else None
        return entry.platform, (device.manufacturer or "") if device else ""

    # ------------------------------------------------------------------ blinds and sensors

    def blinds(self, room: str) -> list[str]:
        """Entities."""
        found = []
        for device, about in self.things.devices.items():
            if about["room"] != room or about["kind"] != "cover" or not (entity := self.things.entity(device)):
                continue
            state = self.hass.states.get(entity)
            if entity.startswith("cover.") and (state is None or state.attributes.get("device_class") in BLINDS):
                found.append(entity)
        return found

    def blind(self, room: str) -> str | None:
        """ "up", "down", or None if nobody can tell."""
        found = set()
        for entity in self.blinds(room):
            state = self.hass.states.get(entity)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return None
            position = state.attributes.get("current_position")
            if state.state in ("closed", "closing"):
                found.add("down")
            elif state.state == "opening" or position is None or position >= 95:
                found.add("up")
            else:
                return None
        return found.pop() if len(found) == 1 else None

    @callback
    def move_blinds(self, room: str, to: str) -> None:
        if not (entities := self.blinds(room)):
            return
        service = "open_cover" if to == "up" else "close_cover"

        async def move() -> None:
            try:
                await self.hass.services.async_call(
                    "cover", service, {ATTR_ENTITY_ID: entities}, blocking=True, context=Context()
                )
            except Exception as error:  # whatever an integration raises, the light goes on as it should
                _LOGGER.warning("A blind did not move: %s", type(error).__name__)

        self.hass.async_create_task(move(), "tars guests blind")

    def sensors(self, rooms: Collection[str]) -> list[str]:
        """Entities of the motion and presence sensors."""
        return [
            entity
            for room in rooms
            for sensor in self.things.sensors(room, "motion", "presence")
            if (entity := self.things.entity(sensor))
        ]
