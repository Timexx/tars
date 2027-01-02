"""Two buttons and a sensor: the night begins now, everybody is up, and guests next door are asleep. See docs/build.md."""

from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import Any

import pytest
from conftest import BERLIN, Clock
from guest_home import connect, do, guest_home, invite
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from house import House


@pytest.fixture
def start() -> datetime:
    return datetime(2026, 6, 10, 21, 45, tzinfo=BERLIN)


async def platform(hass: HomeAssistant, house: House, domain: str) -> None:
    assert await async_setup_component(hass, domain, {})
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain="tars", minor_version=1, options={}, source=SOURCE_USER,
        subentries_data=None, title="TARS", unique_id=None, version=1,
    )  # fmt: skip
    entry._async_set_state(hass, ConfigEntryState.LOADED, None)
    hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
    entry.runtime_data = house.tars
    hass.config.components.add("tars")
    assert await hass.data[domain].async_setup_entry(entry)
    await hass.async_block_till_done()


async def test_the_buttons(hass: HomeAssistant, house: House, clock: Clock) -> None:
    await house.begin()
    await platform(hass, house, "button")
    there = {state.entity_id: state.name for state in hass.states.async_all("button")}
    assert there == {"button.tars_night_now": "TARS Night now", "button.tars_up_now": "TARS We are up"}

    async def press(name: str) -> str | None:
        await hass.services.async_call("button", "press", {"entity_id": f"button.tars_{name}"}, blocking=True)
        await hass.async_block_till_done()
        return house.tars.day.phase

    assert await press("night_now") == await press("night_now") == "night"
    assert await press("up_now") == "winddown"  # still awake after all
    await clock.to(datetime(2026, 6, 11, 5, 0, tzinfo=BERLIN))
    assert await press("up_now") == "active"


async def test_a_visit_next_door_is_asleep(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings, guests={"open": {"study": ["living_room"]}})
    house.sensor("living_motion", "living_room")
    await house.save()
    await platform(hass, house, "binary_sensor")

    def sensor() -> str:
        return hass.states.get("binary_sensor.tars_guests_resting").state

    visit = await invite(house, "Robin")
    grant = await connect(house, visit)
    assert sensor() == "off"
    await do(house, grant, "scene", "cosy")
    await do(house, grant, "light", False)
    assert sensor() == "off"
    await clock.on(minutes=3)
    assert sensor() == "on"
    # nobody reads there who it is, or where
    said = str(hass.states.get("binary_sensor.tars_guests_resting").as_dict())
    assert "Robin" not in said and "study" not in said and visit not in said
    guests: Any = house.feature("guests")
    guests.rest.stop(visit)
    await hass.async_block_till_done()
    assert sensor() == "off"


async def test_the_sensor_ends_with_the_visit_and_with_guest_access(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house = await guest_home(hass, settings, guests={"open": {"study": ["living_room"]}})
    house.sensor("living_motion", "living_room")
    await house.save()
    await platform(hass, house, "binary_sensor")
    visit = await invite(house)
    grant = await connect(house, visit)
    await do(house, grant, "scene", "cosy")
    await do(house, grant, "light", False)
    await clock.on(minutes=3)
    assert hass.states.get("binary_sensor.tars_guests_resting").state == "on"
    await clock.to(datetime(2026, 6, 20, 12, tzinfo=BERLIN))
    assert hass.states.get("binary_sensor.tars_guests_resting").state == "off"
    house.settings["features"]["guests"] = False
    await house.save()
    assert hass.states.get("binary_sensor.tars_guests_resting") is None
    assert er.async_get(hass).async_get("binary_sensor.tars_guests_resting") is None
    house.settings["features"]["guests"] = True
    await house.save()
    assert hass.states.get("binary_sensor.tars_guests_resting").state == "off"


async def test_no_sensor_without_guest_access(hass: HomeAssistant, house: House) -> None:
    await house.begin()
    await platform(hass, house, "binary_sensor")
    assert not hass.states.async_all("binary_sensor")


@pytest.mark.parametrize(("kind", "away", "lit"), [("presence", 180, False), ("presence", 30, True), ("motion", 180, True)])
async def test_a_bath_that_ends_from_the_sofa_leaves_an_empty_bathroom_dark(
    hass: HomeAssistant, house: House, clock: Clock, kind: str, away: int, lit: bool
) -> None:
    """A sensor for motion can't see somebody who lies still in the tub, one for presence can."""
    house.lamp("tub", "bathroom")
    house.lamp("ceiling", "bathroom")
    house.sensor("eye", "bathroom", kind, state="on")
    house.settings["roomModes"] = [
        {
            "id": "bath", "name": "Bath", "icon": "bath", "room": "bathroom", "candle": [], "motion": "ignore", "empty": 30,
            "light": {house.ids["tub"]: {"bri": 15}},
        }
    ]  # fmt: skip
    await house.begin()
    modes: Any = house.feature("modes")
    assert modes.begin_mode("bath", by=Context(user_id="somebody"))
    await house.set("eye", "off")
    await clock.on(seconds=away)
    modes.end_mode("bath", by=Context(user_id="somebody"))
    await hass.async_block_till_done()
    assert house.on("ceiling") is lit and house.on("tub") is lit
