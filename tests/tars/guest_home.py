"""The invented flat with guest access switched on. The study is the guest room, the kitchen is shared."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from house import House

from custom_components.tars.features.guests import PAGE
from custom_components.tars.guests.access import Grant

ADDRESS = "https://home.example.org"


async def guest_home(hass: HomeAssistant, settings: dict[str, Any], *features: str, **options: Any) -> House:
    hass.config.external_url = ADDRESS
    hass.data[PAGE] = True
    house = House(hass, settings)
    house.lamp("ceiling", "study", "color", at=[50, 10])
    house.lamp("desk", "study", "dim", at=[20, 58])
    house.lamp("floor_lamp", "study", "color", at=[80, 85])
    house.lamp("kitchen_lamp", "kitchen", "dim")
    house.lamp("sofa", "living_room", "color")
    guests = {"rooms": ["study", "bedroom"], "shared": ["kitchen"]} | options.pop("guests", {})
    await house.begin("guests", *features, guests=guests, **options)
    return house


async def invite(house: House, *names: str, room: str = "study", days: int = 2) -> str:
    guests: Any = house.feature("guests")
    visit = guests.access.invite(room, list(names or ["Robin"]), days, ["kitchen"])
    await guests.async_save()
    guests.async_review()
    await house.hass.async_block_till_done()
    return visit


async def connect(house: House, visit: str, which: int = 0) -> Grant:
    guests: Any = house.feature("guests")
    code, _ = guests.access.new_code(visit)
    person = guests.data["visits"][visit]["people"][which]
    _, grant = guests.access.connect(code, person, "iphone", None)
    await guests.async_connected(grant)
    await house.hass.async_block_till_done()
    return grant


async def do(house: House, grant: Grant, what: str, value: Any) -> dict[str, Any]:
    """What the door does for a tap, and what the page gets back."""
    guests: Any = house.feature("guests")
    await guests.async_do(grant, what, value)
    await house.hass.async_block_till_done()
    return guests.state(grant, None)
