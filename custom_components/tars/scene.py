"""Scenes: every light moment somebody asks for is one, and all light that somebody has saved. So both are there for
dashboards, voice and HomeKit as well. See docs/moments.md and docs/home.md.
"""

from __future__ import annotations

from typing import Any, Final, cast

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .features.choreo import Choreo
from .runtime import Tars, TarsConfigEntry
from .scenes import own_id, unique_id

PARALLEL_UPDATES = 0
# the icons of the editor, as Home Assistant has them
ICONS: Final = {
    "arrive": "mdi:door-open",
    "film": "mdi:movie-open-outline",
    "dinner": "mdi:silverware-fork-knife",
    "winddown": "mdi:sofa-outline",
    "evening": "mdi:weather-sunset-down",
    "read": "mdi:book-open-variant-outline",
    "party": "mdi:party-popper",
    "night": "mdi:weather-night",
    "early": "mdi:weather-sunset-up",
    "day": "mdi:weather-sunny",
    "media": "mdi:play-circle-outline",
    "flash": "mdi:flash-outline",
    "guests": "mdi:account-multiple-outline",
    "bulb": "mdi:lightbulb-outline",
    "moment": "mdi:motion-play-outline",
}
SAVED: Final = "mdi:palette-outline"


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Scenes come, go and are renamed with the settings, and with what people save."""
    tars = entry.runtime_data
    there: dict[str, TarsScene] = {}

    @callback
    def sort_out() -> None:
        if (settings := tars.store.settings) is None:
            return  # nothing is known, so nothing is taken away
        moments = settings["options"]["choreo"]["moments"] if settings["features"]["choreo"] else []
        wanted: dict[str, tuple[str, str]] = {  # its name and its icon
            moment["id"]: (moment["name"], ICONS.get(moment["icon"], ICONS["moment"]))
            for moment in moments
            if moment["plays"] == "button" and own_id(moment["id"]) is None
        }
        wanted |= {unique_id(scene): (saved["name"], SAVED) for scene, saved in tars.scenes.saved.items()}
        registry = er.async_get(hass)
        for known in er.async_entries_for_config_entry(registry, entry.entry_id):
            if known.domain == "scene" and known.unique_id not in wanted:
                registry.async_remove(known.entity_id)
        for unique in there.keys() - wanted.keys():
            del there[unique]
        new: list[TarsScene] = []
        for unique, named in wanted.items():
            if scene := there.get(unique):
                scene.take(*named)
            else:
                there[unique] = scene = TarsScene(tars, unique, *named)
                new.append(scene)
        if new:
            async_add_entities(new)

    sort_out()
    entry.async_on_unload(tars.store.async_listen(sort_out))
    entry.async_on_unload(tars.scenes.async_listen(sort_out))


class TarsScene(Scene):
    """One light moment, or light that somebody has saved. Activating it plays it."""

    _attr_has_entity_name = True

    def __init__(self, tars: Tars, unique: str, name: str, icon: str) -> None:
        self._tars = tars
        self._attr_unique_id = unique
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)}, name="TARS", entry_type=DeviceEntryType.SERVICE
        )
        self.take(name, icon)

    @callback
    def take(self, name: str, icon: str) -> None:
        """The name and the icon it has now."""
        named = name, icon
        if named == (getattr(self, "_attr_name", None), getattr(self, "_attr_icon", None)):
            return
        self._attr_name, self._attr_icon = named
        if self.hass is None or self.registry_entry is None:
            return
        er.async_get(self.hass).async_update_entity(self.entity_id, original_name=named[0], original_icon=named[1])
        self.async_write_ha_state()

    async def async_activate(self, **kwargs: Any) -> None:
        context = self._context
        # a tap, a voice or a button that an automation passes on is a person. Any other automation is not.
        automation = context and not context.user_id and self._tars.automatic.behind(context) == "other"
        by = None if automation else context
        unique = self._attr_unique_id
        if (saved := own_id(unique)) is not None:
            self._tars.scenes.play(saved, by=by)
        else:
            cast(Choreo, self._tars.features["choreo"]).play(unique, by=by)
