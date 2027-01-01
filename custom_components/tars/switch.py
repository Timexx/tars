"""Switches: the modes of the home, and those of single rooms."""

from __future__ import annotations

from typing import Any, Final, cast

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, MODES
from .entity import TarsEntity
from .features.modes import Mode, RoomModes, unique_id
from .runtime import Tars, TarsConfigEntry
from .scene import ICONS

PARALLEL_UPDATES = 0
# the icons for the modes of a room, as Home Assistant has them
ROOM_ICONS: Final = ICONS | {
    "bath": "mdi:bathtub-outline",
    "cook": "mdi:chef-hat",
    "active": "mdi:coffee-outline",
    "sleep": "mdi:bed-king-outline",
    "own": "mdi:star-four-points-outline",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """A mode only has a switch while it is chosen in the settings."""
    tars = entry.runtime_data
    there: set[str] = set()

    @callback
    def sort_out() -> None:
        settings = tars.store.settings
        wanted = {mode for mode in MODES if settings and settings["house"]["modes"][mode]}
        if new := wanted - there:
            async_add_entities(ModeSwitch(mode, tars.mode, tars.store) for mode in MODES if mode in new)
        registry = er.async_get(hass)
        for mode in there - wanted:
            if entity_id := registry.async_get_entity_id("switch", DOMAIN, mode):
                registry.async_remove(entity_id)
        there.clear()
        there.update(wanted)

    sort_out()
    entry.async_on_unload(tars.store.async_listen(sort_out))

    of_rooms: dict[str, RoomModeSwitch] = {}

    @callback
    def sort_out_rooms() -> None:
        """The modes of the rooms come, go and are renamed with the settings."""
        if (settings := tars.store.settings) is None:
            return  # nothing is known, so nothing is taken away
        wanted = {unique_id(mode["id"]): mode for mode in settings["roomModes"]}
        registry = er.async_get(hass)
        for known in er.async_entries_for_config_entry(registry, entry.entry_id):
            if known.domain == "switch" and known.unique_id.startswith(unique_id("")) and known.unique_id not in wanted:
                registry.async_remove(known.entity_id)
        for gone in of_rooms.keys() - wanted.keys():
            del of_rooms[gone]
        new: list[RoomModeSwitch] = []
        for key, mode in wanted.items():
            if switch := of_rooms.get(key):
                switch.take(mode)
            else:
                of_rooms[key] = switch = RoomModeSwitch(tars, mode)
                new.append(switch)
        if new:
            async_add_entities(new)

    sort_out_rooms()
    entry.async_on_unload(tars.store.async_listen(sort_out_rooms))


class ModeSwitch(TarsEntity, SwitchEntity):
    """Holiday, away, guests or party."""

    _platform = "switch"

    @property
    def is_on(self) -> bool:
        return self._layer.is_on(self._key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._layer.async_set(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._layer.async_set(self._key, False)


class RoomModeSwitch(SwitchEntity):
    """A mode of one room, for a button, for voice and for your own automations."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, tars: Tars, mode: Mode) -> None:
        self._tars, self._mode = tars, mode["id"]
        self._attr_unique_id = unique_id(self._mode)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)}, name="TARS", entry_type=DeviceEntryType.SERVICE
        )
        self.take(mode)

    @property
    def _modes(self) -> RoomModes:
        return cast(RoomModes, self._tars.features["modes"])

    @callback
    def take(self, mode: Mode) -> None:
        """The name and the icon the settings have for it now."""
        named = mode["name"], ROOM_ICONS.get(mode["icon"], ROOM_ICONS["own"])
        if named == (getattr(self, "_attr_name", None), getattr(self, "_attr_icon", None)):
            return
        self._attr_name, self._attr_icon = named
        if self.hass is None or self.registry_entry is None:
            return
        er.async_get(self.hass).async_update_entity(self.entity_id, original_name=named[0], original_icon=named[1])
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._modes.async_listen(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return self._modes.is_on(self._mode)

    def _person(self) -> Context | None:
        """A tap, a voice or a button that an automation passes on is a person. Any other automation is not."""
        context = self._context
        automation = context and not context.user_id and self._tars.automatic.behind(context) == "other"
        return None if automation else context or Context()

    async def async_turn_on(self, **kwargs: Any) -> None:
        if not self.is_on and not self._modes.begin_mode(self._mode, by=self._person()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="room_mode_not_now",
                translation_placeholders={"mode": str(self._attr_name)},
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._modes.end_mode(self._mode, by=self._person())
