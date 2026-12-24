"""The password of the Wi-Fi for guests, in the options of the integration."""

from __future__ import annotations

from typing import Any

from conftest import Clock  # noqa: F401, the fixtures
from guest_home import connect, guest_home, invite
from homeassistant.core import HomeAssistant

from custom_components.tars.config_flow import REMOVE, TarsOptionsFlow
from custom_components.tars.features.guests import PASSWORD

SECRET = "invented-password"


class Entries:
    """Only what the flow and the feature ask of the config entries."""

    def __init__(self) -> None:
        self.options: dict[str, Any] = {}
        self.entry_id = "entry"

    def update(self, entry: Any, *, options: dict[str, Any]) -> None:
        self.options = options


def flow(hass: HomeAssistant, entry: Entries) -> TarsOptionsFlow:
    hass.config_entries.async_entries = lambda domain=None: [entry]  # type: ignore[method-assign, assignment]
    hass.config_entries.async_update_entry = entry.update  # type: ignore[method-assign, assignment]
    hass.config_entries.async_get_known_entry = lambda entry_id: entry  # type: ignore[method-assign, assignment]
    found = TarsOptionsFlow()
    found.hass, found.handler, found.flow_id, found.context = hass, entry.entry_id, "flow", {}
    return found


async def test_the_password_goes_in_and_is_never_shown(hass: HomeAssistant) -> None:
    entry = Entries()
    form = await flow(hass, entry).async_step_init()
    assert form["step_id"] == "init" and REMOVE not in form["data_schema"].schema
    await flow(hass, entry).async_step_init({PASSWORD: SECRET})
    assert entry.options == {PASSWORD: SECRET}
    form = await flow(hass, entry).async_step_init()
    assert form["step_id"] == "stored" and SECRET not in repr(form) + repr(form["data_schema"].schema)
    # an empty field keeps it, only the switch removes it
    await flow(hass, entry).async_step_stored({})
    assert entry.options == {PASSWORD: SECRET}
    await flow(hass, entry).async_step_stored({REMOVE: True})
    assert entry.options == {}


async def test_the_length_of_a_password(hass: HomeAssistant) -> None:
    for wrong in ("short", "x" * 64):
        form = await flow(hass, Entries()).async_step_init({PASSWORD: wrong})
        assert form["errors"] == {PASSWORD: "wifi_password"} and wrong not in repr(form)


async def test_connected_phones_get_the_wifi(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings, guests={"wifi": "Guests"})
    grant = await connect(house, await invite(house))
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["wifi"] is None
    entry = Entries()
    await flow(hass, entry).async_step_init({PASSWORD: SECRET})
    assert guests.state(grant, True)["wifi"] == {"name": "Guests", "password": SECRET, "connected": True, "was": False}
    assert guests.state(grant, False)["wifi"]["was"] is True
    assert SECRET not in repr(guests.data) + repr(guests.visits()) + repr(house.tars and house.tars.store.settings)
