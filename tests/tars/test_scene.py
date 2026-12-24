"""Every light moment somebody asks for is a scene of Home Assistant, see docs/moments.md."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import MappingProxyType
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from house import House


def moment(
    house: House, key: str, plays: str = "button", name: str | None = None, icon: str = "film"
) -> dict[str, Any]:
    return {
        "id": key, "name": name or key.capitalize(), "icon": icon, "room": "living_room", "plays": plays,
        "tracks": [{"id": "t", "name": "Lamps", "lamps": [house.ids["sofa"]]}],
        "on": [{"id": "s", "track": "t", "at": 0, "len": 500, "to": {"bri": 40}}],
        "looks": {"all": {}},
    }  # fmt: skip


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, house: House) -> AsyncGenerator[House]:
    """TARS with two moments to ask for and the light of a room, and its scenes as Home Assistant has them."""
    house.lamp("sofa", "living_room")
    house.settings["house"]["hold"] = "hour"
    await house.begin("choreo")
    chosen = [moment(house, "film", name="Film night"), moment(house, "arrive", "room"), moment(house, "read")]
    house.settings["options"]["choreo"]["moments"] = chosen
    await house.save()

    assert await async_setup_component(hass, "scene", {})
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain="tars", minor_version=1, options={}, source=SOURCE_USER,
        subentries_data=None, title="TARS", unique_id=None, version=1,
    )  # fmt: skip
    entry._async_set_state(hass, ConfigEntryState.LOADED, None)
    hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
    entry.runtime_data = house.tars
    hass.config.components.add("tars")
    assert await hass.data["scene"].async_setup_entry(entry)
    await hass.async_block_till_done()
    yield house


def scenes(hass: HomeAssistant) -> dict[str, State]:
    return {state.entity_id: state for state in hass.states.async_all("scene")}


async def activate(hass: HomeAssistant, entity_id: str, context: Context) -> None:
    await hass.services.async_call("scene", "turn_on", {"entity_id": entity_id}, blocking=True, context=context)
    await hass.async_block_till_done()


async def test_one_scene_for_every_moment_to_ask_for(hass: HomeAssistant, flat: House) -> None:
    there = scenes(hass)
    assert set(there) == {"scene.tars_film_night", "scene.tars_read"}
    assert there["scene.tars_film_night"].attributes["friendly_name"] == "TARS Film night"
    assert there["scene.tars_film_night"].attributes["icon"] == "mdi:movie-open-outline"
    entry = er.async_get(hass).async_get("scene.tars_film_night")
    assert (entry.unique_id, entry.platform) == ("film", "tars")
    assert dr.async_get(hass).async_get(entry.device_id).name == "TARS"


async def test_activating_plays_it_for_a_person(hass: HomeAssistant, flat: House) -> None:
    await flat.tars.hold.async_hold(["living_room"], "night")
    human = await hass.auth.async_create_user("Somebody", group_ids=[GROUP_ID_ADMIN])
    await activate(hass, "scene.tars_film_night", Context(user_id=human.id))
    assert flat.on("sofa") and flat.level("sofa") == 40
    assert flat.contexts[0].user_id == human.id


async def test_a_voice_is_a_person_and_an_automation_is_not(hass: HomeAssistant, flat: House) -> None:
    await flat.tars.hold.async_hold(["living_room"], "night")
    automation = Context()
    hass.bus.async_fire("automation_triggered", {"entity_id": "automation.night"}, context=automation)
    await activate(hass, "scene.tars_film_night", automation)
    assert not flat.on("sofa")
    await activate(hass, "scene.tars_film_night", Context())  # nobody's name, but nobody's automation either
    assert flat.on("sofa")


async def test_they_come_go_and_are_renamed_with_the_settings(hass: HomeAssistant, flat: House) -> None:
    moments = flat.settings["options"]["choreo"]["moments"]
    moments[0] |= {"name": "Cinema", "icon": "party"}
    del moments[2]
    moments.append(moment(flat, "dinner"))
    await flat.save()
    there = scenes(hass)
    # the entity id stays, so dashboards go on working
    assert set(there) == {"scene.tars_film_night", "scene.tars_dinner"}
    assert there["scene.tars_film_night"].attributes["friendly_name"] == "TARS Cinema"
    assert there["scene.tars_film_night"].attributes["icon"] == "mdi:party-popper"
    registry = er.async_get(hass)
    assert registry.async_get("scene.tars_read") is None
    assert registry.async_get("scene.tars_film_night").original_name == "Cinema"


async def test_the_light_of_a_room_is_no_scene(hass: HomeAssistant, flat: House) -> None:
    flat.settings["options"]["choreo"]["moments"][0]["plays"] = "room"
    del flat.settings["options"]["choreo"]["moments"][1]
    await flat.save()
    assert set(scenes(hass)) == {"scene.tars_read"}


async def test_no_scenes_while_the_feature_is_off(hass: HomeAssistant, flat: House) -> None:
    flat.settings["features"]["choreo"] = False
    await flat.save()
    assert scenes(hass) == {}
    assert not [each for each in er.async_get(hass).entities.values() if each.domain == "scene"]
    flat.settings["features"]["choreo"] = True
    await flat.save()
    assert set(scenes(hass)) == {"scene.tars_film_night", "scene.tars_read"}


@pytest.mark.parametrize("icon", ["unheard_of", "moment"])
async def test_an_icon_of_its_own_for_every_one(hass: HomeAssistant, flat: House, icon: str) -> None:
    flat.settings["options"]["choreo"]["moments"][2]["icon"] = icon
    await flat.save()
    assert scenes(hass)["scene.tars_read"].attributes["icon"] == "mdi:motion-play-outline"
