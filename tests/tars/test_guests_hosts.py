"""tars/guests/…: what those who live here may ask."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock
from guest_home import ADDRESS, connect, guest_home
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.core import HomeAssistant
from house import House
from test_websocket import Panel, signed_in

from custom_components.tars.features.guests import PASSWORD
from custom_components.tars.guests import hosts

INVITE = {"room": "study", "days": 2, "names": ["Robin"], "known": [], "shared": ["kitchen"]}
COMMANDS: dict[str, dict[str, Any]] = {
    "subscribe": {},
    "invite": INVITE,
    "change": {"visit": "x", "days": 1},
    "code": {"visit": "x"},
    "wifi": {},
    "drop": {"visit": "x", "person": "y"},
    "end": {"visit": "x"},
    "forget": {"person": "y"},
    "help": {"visit": "x", "on": True},
    "do": {"visit": "x", "what": "light", "value": False},
}


async def admin(hass: HomeAssistant, settings: dict[str, Any], **options: Any) -> tuple[House, Panel]:
    house = await guest_home(hass, settings, **options)
    hosts.async_register(hass)
    return house, await signed_in(hass, GROUP_ID_ADMIN)


@pytest.mark.parametrize("group", [GROUP_ID_USER, GROUP_ID_READ_ONLY])
async def test_only_administrators(hass: HomeAssistant, settings: dict[str, Any], group: str) -> None:
    await admin(hass, settings)
    visitor = await signed_in(hass, group)
    for command, values in COMMANDS.items():
        assert await visitor.ask(f"tars/guests/{command}", **values) == "unauthorized", command


async def test_off_while_the_feature_is_off(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house, panel = await admin(hass, settings)
    house.settings["features"]["guests"] = False
    await house.save()
    for command, values in COMMANDS.items():
        assert await panel.ask(f"tars/guests/{command}", **values) == "off", command


async def test_nobody_is_invited_while_away_or_without_a_door(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house, panel = await admin(hass, settings)
    visit = (await panel.ask("tars/guests/invite", **INVITE))["visit"]
    await house.mode("away")
    assert await panel.ask("tars/guests/invite", **INVITE | {"room": "bedroom"}) == "away"
    assert await panel.ask("tars/guests/code", visit=visit) == "away"
    await house.mode("away", False)
    await hass.config.async_update(external_url="http://home.example.org")
    await hass.async_block_till_done()
    assert await panel.ask("tars/guests/code", visit=visit) == "address"


async def test_invite_code_and_end(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house, panel = await admin(hass, settings)
    visit = (await panel.ask("tars/guests/invite", **INVITE))["visit"]
    assert await panel.ask("tars/guests/invite", **INVITE) == "room_taken"
    code = await panel.ask("tars/guests/code", visit=visit)
    assert code["url"].startswith(f"{ADDRESS}/guest#c=") and code["until"]
    assert await panel.ask("tars/guests/change", visit=visit, days=3, shared=[]) is None
    guests: Any = house.feature("guests")
    person = guests.data["visits"][visit]["people"][0]
    await connect(house, visit)
    assert await panel.ask("tars/guests/drop", visit=visit, person=person) is None
    assert not guests.data["people"][person]["phones"]
    assert await panel.ask("tars/guests/forget", person=person) == "already_here"
    assert await panel.ask("tars/guests/end", visit=visit) is None
    assert await panel.ask("tars/guests/end", visit=visit) == "visit"
    assert await panel.ask("tars/guests/code", visit=visit) == "visit"


async def test_a_name_is_no_list(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    _, panel = await admin(hass, settings)
    assert await panel.ask("tars/guests/invite", **INVITE | {"names": "Robin"}) == "invalid_format"


async def test_the_wifi_code(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house, panel = await admin(hass, settings, guests={"wifi": "Home;Guests"})
    assert await panel.ask("tars/guests/wifi") == "wifi"
    entry = type("Entry", (), {"options": {PASSWORD: 'se:cret"12'}})()
    hass.config_entries.async_entries = lambda domain=None: [entry]  # type: ignore[method-assign, assignment]
    assert await panel.ask("tars/guests/wifi") == {
        "name": "Home;Guests",
        "code": 'WIFI:T:WPA;S:Home\\;Guests;P:se\\:cret\\"12;;',
    }


async def test_help_and_doing_it_for_them(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house, panel = await admin(hass, settings)
    visit = (await panel.ask("tars/guests/invite", **INVITE))["visit"]
    assert await panel.ask("tars/guests/help", visit=visit, on=True) is None
    guests: Any = house.feature("guests")
    assert guests.visits()["visits"][0]["helped"]
    assert await panel.ask("tars/guests/do", visit=visit, what="scene", value="bright") is None
    assert {"ceiling", "desk", "floor_lamp"} <= house.lit()
    assert await panel.ask("tars/guests/do", visit=visit, what="off", value={"on": False}) is None
    assert guests.visits()["visits"][0]["off"] == {"on": False, "at": "01:00", "once": False, "by": ""}
    assert await panel.ask("tars/guests/do", visit=visit, what="help", value=True) != None  # noqa: E711


async def test_a_subscription_hears_of_changes(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house, panel = await admin(hass, settings)
    assert await panel.ask("tars/guests/subscribe") is None

    def documents() -> list[dict[str, Any]]:
        return [message["event"] for message in panel.heard if message["type"] == "event"]

    first = documents()[0]
    assert first["visits"] == [] and first["why"] is None and not first["wifi"]
    assert [room["id"] for room in first["rooms"]] == ["study", "bedroom"]
    await panel.ask("tars/guests/invite", **INVITE)
    await clock.on(seconds=2)
    visit = documents()[-1]["visits"][0]
    assert visit["room"]["id"] == "study" and visit["people"][0] == {
        "id": visit["people"][0]["id"],
        "name": "Robin",
        "phones": 0,
        "step": None,
    }
    # nothing new is not told again
    heard = len(documents())
    guests: Any = house.feature("guests")
    guests.async_tell()
    await clock.on(seconds=3)
    assert len(documents()) == heard
