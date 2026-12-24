"""The house mode: holiday, away, guests and party."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("homeassistant")

from conftest import Clock
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.tars.layers.mode import ModeLayer
from custom_components.tars.store import Memory, SettingsStore

ALL = ("holiday", "away", "guests", "party")


@pytest.fixture
def home(settings: dict[str, Any]) -> dict[str, Any]:
    settings["house"]["modes"] = dict.fromkeys(ALL, True)
    return settings


async def run(hass: HomeAssistant, settings: dict[str, Any] | None = None) -> tuple[SettingsStore, Memory, ModeLayer]:
    """A fresh start on whatever was saved before."""
    store, memory = SettingsStore(hass), Memory(hass)
    await store.async_load()
    await memory.async_load()
    if settings:
        await store.async_save(settings, store.revision)
    mode = ModeLayer(hass, store, memory)
    await mode.async_start()
    return store, memory, mode


async def test_without_settings(hass: HomeAssistant, home: dict[str, Any]) -> None:
    store, _, mode = await run(hass)
    assert mode.state is None
    assert mode.light_mode == "normal"
    with pytest.raises(ServiceValidationError):
        await mode.async_set("holiday", True)
    await mode.async_set("holiday", False)  # it is off already
    told: list[str | None] = []
    mode.async_listen(lambda: told.append(mode.state))
    await store.async_save(home, store.revision)
    assert told == ["normal"]
    assert mode.attributes == {"guests": False, "party": False, "since": "2026-06-10T12:00:00+02:00"}
    await mode.async_stop()


async def test_away_before_holiday(hass: HomeAssistant, home: dict[str, Any]) -> None:
    _, _, mode = await run(hass, home)
    await mode.async_set("holiday", True)
    assert mode.state == "holiday"
    await mode.async_set("away", True)
    assert mode.state == "away"
    assert mode.is_on("holiday")
    await mode.async_set("away", False)
    assert mode.state == "holiday"


async def test_which_mode_decides_about_the_light(hass: HomeAssistant, home: dict[str, Any]) -> None:
    _, _, mode = await run(hass, home)
    for name, light_mode in (("holiday", "holiday"), ("guests", "guests"), ("party", "party"), ("away", "away")):
        await mode.async_set(name, True)
        assert mode.light_mode == light_mode
    assert not mode.is_on("guests")
    for name, light_mode in (("away", "party"), ("party", "holiday"), ("holiday", "normal")):
        await mode.async_set(name, False)
        assert mode.light_mode == light_mode


async def test_guests_and_away_never_go_together(hass: HomeAssistant, home: dict[str, Any]) -> None:
    _, _, mode = await run(hass, home)
    await mode.async_set("guests", True)
    await mode.async_set("away", True)
    assert mode.is_on("away") and not mode.is_on("guests")
    with pytest.raises(ServiceValidationError) as error:
        await mode.async_set("guests", True)
    assert error.value.translation_key == "guests_while_away" and not mode.is_on("guests")
    await mode.async_set("guests", False)  # switching off is always possible
    await mode.async_set("away", False)
    assert not mode.is_on("guests")
    await mode.async_set("guests", True)
    assert mode.is_on("guests")


async def test_guests_and_party_do_not_change_the_state(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any]
) -> None:
    _, _, mode = await run(hass, home)
    since = mode.attributes["since"]
    told: list[None] = []
    mode.async_listen(lambda: told.append(None))
    await clock.on(minutes=5)
    await mode.async_set("guests", True)
    await mode.async_set("party", True)
    assert mode.state == "normal"
    assert mode.attributes == {"guests": True, "party": True, "since": since}
    await mode.async_set("party", True)  # nothing changes, nothing to tell
    assert len(told) == 2
    await mode.async_set("away", True)
    assert mode.attributes["since"] == "2026-06-10T12:05:00+02:00"


async def test_what_is_not_there(hass: HomeAssistant, home: dict[str, Any]) -> None:
    home["house"]["modes"]["party"] = False
    _, _, mode = await run(hass, home)
    with pytest.raises(ValueError):
        await mode.async_set("vacation", True)
    with pytest.raises(ValueError):
        await mode.async_set("vacation", False)
    with pytest.raises(ServiceValidationError) as error:
        await mode.async_set("party", True)
    assert error.value.translation_domain == "tars"
    assert error.value.translation_key == "mode_not_chosen"
    assert error.value.translation_placeholders == {"mode": "party"}
    assert not mode.is_on("party")


async def test_a_mode_that_is_removed_goes_off(hass: HomeAssistant, home: dict[str, Any]) -> None:
    store, _, mode = await run(hass, home)
    await mode.async_set("away", True)
    told: list[str | None] = []
    mode.async_listen(lambda: told.append(mode.state))
    home["house"]["modes"]["away"] = False
    await store.async_save(home, store.revision)
    assert told == ["normal"]
    assert not mode.is_on("away")
    home["house"]["modes"]["away"] = True  # choosing it again does not switch it on
    await store.async_save(home, store.revision)
    assert not mode.is_on("away")
    assert told == ["normal"]


async def test_survives_a_restart(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    _, memory, mode = await run(hass, home)
    await mode.async_set("holiday", True)
    await mode.async_set("guests", True)
    since = mode.attributes["since"]
    await mode.async_stop()
    await memory.async_flush()
    await clock.on(hours=3)

    _, _, again = await run(hass)
    assert again.state == "holiday"
    assert again.attributes == {"guests": True, "party": False, "since": since}
    await again.async_stop()


async def test_stopping_lets_go_of_the_settings(hass: HomeAssistant, home: dict[str, Any]) -> None:
    store, _, mode = await run(hass, home)
    await mode.async_set("party", True)
    await mode.async_stop()
    told: list[None] = []
    mode.async_listen(lambda: told.append(None))
    home["house"]["modes"]["party"] = False
    await store.async_save(home, store.revision)
    assert told == []
