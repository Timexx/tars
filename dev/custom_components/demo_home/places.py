"""Floors, areas, persons, devices and fixed entity IDs."""

from __future__ import annotations

import logging

from homeassistant.components.person import async_create_person
from homeassistant.core import HomeAssistant, split_entity_id
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr

from .const import DOMAIN, MANUFACTURER
from .model import Home

_LOGGER = logging.getLogger(__name__)


def async_create_floors_and_areas(hass: HomeAssistant, home: Home) -> None:
    """Create floors and areas whose registry IDs are the IDs of the home file.

    A registry derives the ID from the first name, so the ID is used as the name first.
    """
    floors, areas = fr.async_get(hass), ar.async_get(hass)
    for floor in home.floors:
        if not floors.async_get_floor(floor["id"]):
            created = floors.async_create(floor["id"], level=floor.get("level"))
            floors.async_update(created.floor_id, name=home.text(floor["name"]))
    for area in home.areas:
        if not areas.async_get_area(area["id"]):
            created = areas.async_create(area["id"])
            areas.async_update(
                created.id, name=home.text(area["name"]), floor_id=area.get("floor"), icon=area.get("icon")
            )


def async_create_devices(hass: HomeAssistant, home: Home, entry_id: str) -> None:
    """Register the devices of demo_home with their names and areas."""
    devices = dr.async_get(hass)
    for wanted in home.own_devices():
        device = devices.async_get_or_create(
            config_entry_id=entry_id,
            identifiers={(DOMAIN, wanted.id)},
            manufacturer=MANUFACTURER,
            model=f"{wanted.kind} ({wanted.can})" if wanted.can else wanted.kind,
            name=wanted.name,
        )
        devices.async_update_device(device.id, area_id=wanted.area)


async def async_create_persons(hass: HomeAssistant, home: Home, admin_user_id: str) -> None:
    """Create the persons; the first one is the admin user "demo"."""
    for number, person in enumerate(home.persons):
        if hass.states.get(f"person.{person['id']}"):
            continue
        await async_create_person(
            hass,
            person["name"],
            user_id=admin_user_id if number == 0 else None,
            device_trackers=[f"device_tracker.{person['id']}_phone"],
        )


def async_rename(hass: HomeAssistant, entity_id: str, object_id: str, area_id: str | None = None) -> None:
    """Give an entity the ID <domain>.<object_id>, and optionally an area.

    One registry update for both: two in a row make Home Assistant trip over itself.
    """
    entities = er.async_get(hass)
    changes: dict = {}
    if area_id:
        changes["area_id"] = area_id
    new_entity_id = f"{split_entity_id(entity_id)[0]}.{object_id}"
    if entity_id != new_entity_id:
        if entities.async_get(new_entity_id):
            _LOGGER.error("Cannot rename %s, %s is taken", entity_id, new_entity_id)
        else:
            changes["new_entity_id"] = new_entity_id
    if changes:
        entities.async_update_entity(entity_id, **changes)


def async_adopt_yaml_entities(hass: HomeAssistant, home: Home) -> list[str]:
    """Fix IDs and areas of light groups, scenes and automations from configuration.yaml.

    Home Assistant derives their IDs from the localized name. Returns what is missing.
    """
    entities = er.async_get(hass)
    wanted: list[tuple[str, str, str, str | None]] = []  # domain, platform, id, area
    wanted += [
        ("light", "group", group["id"], group.get("area"))
        for group in home.groups
        if not home.from_bridge(group["id"])
    ]
    for scene in home.scenes:
        if not home.from_bridge(scene.get("group")):
            group = home.group(scene.get("group")) or {}
            wanted.append(("scene", "homeassistant", scene["id"], scene.get("area") or group.get("area")))
    wanted += [("automation", "automation", automation["id"], None) for automation in home.automations]

    missing = []
    for domain, platform, object_id, area in wanted:
        entity_id = entities.async_get_entity_id(domain, platform, object_id)
        if entity_id is None:
            missing.append(object_id)
            continue
        async_rename(hass, entity_id, object_id, area)
    return missing
