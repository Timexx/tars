"""TEST ONLY: the core hue integration may only ever see the simulated bridge.

Real bridges are found by asking a cloud service (and by mDNS, which is not loaded at
all). The functions that do the asking are replaced here, so that the Hue config flow
of a test instance can offer nothing but the simulated bridge on this computer.
"""

from __future__ import annotations

import asyncio
import logging
from types import MappingProxyType
from urllib.parse import urlsplit

import aiohttp

from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_API_VERSION, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

from .model import Home
from .netguard import is_loopback
from .places import async_rename

_LOGGER = logging.getLogger(__name__)
APP_KEY = "demo-app-key"  # fixed by dev/hue_bridge


async def async_restrict_discovery(hass: HomeAssistant, bridge: str | None) -> None:
    """Patch the lookup of the config flow. TEST ONLY."""
    integration = await async_get_integration(hass, "hue")
    flow = await integration.async_get_platform("config_flow")
    aiohue = await hass.async_add_import_executor_job(__import__, "aiohue.discovery")
    real_discover_bridge = flow.discover_bridge

    async def discover_bridge(host, websession=None):
        if not is_loopback(urlsplit(f"//{host}").hostname):
            raise aiohttp.ClientConnectionError("test instance: only the simulated bridge exists")
        return await real_discover_bridge(host, websession=websession)

    async def discover_nupnp(websession=None):
        if not bridge:
            return []
        try:
            return [await discover_bridge(bridge, websession)]
        except aiohttp.ClientError:
            return []

    flow.discover_bridge = discover_bridge
    flow.discover_nupnp = discover_nupnp
    aiohue.discovery.URL_NUPNP = "https://127.0.0.1:9/"  # in case something else calls aiohue


async def async_setup_bridge(hass: HomeAssistant, home: Home) -> list[str]:
    """Add the config entry of the simulated bridge and give its entities the demo IDs.

    Returns what could not be found.
    """
    data = {CONF_HOST: home.bridge, CONF_API_KEY: APP_KEY, CONF_API_VERSION: 2}
    if entries := hass.config_entries.async_entries("hue"):
        entry = entries[0]
        if entry.data[CONF_HOST] != home.bridge:  # another --bridge-port than last time
            hass.config_entries.async_update_entry(entry, data=data)
            await hass.config_entries.async_reload(entry.entry_id)
    else:
        entry = ConfigEntry(
            data=data,
            discovery_keys=MappingProxyType({}),
            domain="hue",
            minor_version=2,
            options=None,
            source=SOURCE_USER,
            subentries_data=None,
            title=home.data["hue_bridge"]["name"],
            unique_id=None,
            version=1,
        )
        await hass.config_entries.async_add(entry)

    await asyncio.sleep(0.1)  # see __init__: let registry changes arrive before renaming
    missing = [f"not set up: {home.bridge}"]
    for _ in range(100):  # entities appear shortly after the entry is loaded
        missing = _async_adopt(hass, home, entry.entry_id)
        if not missing:
            break
        await asyncio.sleep(0.1)
    for item in missing:
        _LOGGER.warning("Simulated bridge: %s not found", item)
    return missing


def _async_adopt(hass: HomeAssistant, home: Home, entry_id: str) -> list[str]:
    """Match bridge devices to the home file by name and room, then rename."""
    areas, devices, entities = ar.async_get(hass), dr.async_get(hass), er.async_get(hass)
    missing: list[str] = []
    hue_devices = dr.async_entries_for_config_entry(devices, entry_id)

    def entities_of(device_id: str, domain: str) -> list[er.RegistryEntry]:
        return sorted(
            (
                e
                for e in er.async_entries_for_device(entities, device_id, True)
                if e.domain == domain and e.platform == "hue"
            ),
            key=lambda e: e.unique_id,
        )

    for wanted in home.devices.values():
        if not wanted.via_hue:
            continue
        domain = "event" if wanted.kind == "button" else "light"
        found = next(
            (
                device
                for device in hue_devices
                if device.name == wanted.name
                and device.entry_type is None
                and device.area_id == wanted.area
                and entities_of(device.id, domain)
            ),
            None,
        )
        if found is None:
            missing.append(wanted.id)
            continue
        segments = 0
        for entry in entities_of(found.id, domain):
            # A gradient lamp has one more (hidden) light per colour point.
            _, is_segment, number = entry.unique_id.partition("_segment_")
            segments += bool(is_segment)
            async_rename(hass, entry.entity_id, f"{wanted.id}_segment_{number}" if is_segment else wanted.id)
        if segments < wanted.points:
            missing.append(f"{wanted.id} segments")
        for entry in entities_of(found.id, "sensor"):
            if entry.original_device_class == "battery":
                async_rename(hass, entry.entity_id, f"{wanted.id}_battery")

    for group in home.groups:
        if not group["source"].startswith("hue_"):
            continue
        name = home.text(group["name"])
        kind = "Room" if group["source"] == "hue_room" else "Zone"
        found = next((d for d in hue_devices if d.name == name and d.model == kind), None)
        lights = entities_of(found.id, "light") if found else []
        if not lights:
            missing.append(group["id"])
            continue
        async_rename(hass, lights[0].entity_id, group["id"])
        for entry in entities_of(found.id, "select"):  # "activate a scene" of this group
            async_rename(hass, entry.entity_id, f"{group['id']}_scene")
        if (area := group.get("area")) and areas.async_get_area(area):
            devices.async_update_device(found.id, area_id=area)
        for scene in home.scenes:
            if scene.get("group") != group["id"]:
                continue
            title = home.text(scene["name"])
            entry = next((e for e in entities_of(found.id, "scene") if e.original_name == title), None)
            if entry is None:
                missing.append(scene["id"])
            else:
                async_rename(hass, entry.entity_id, scene["id"])
    return missing
