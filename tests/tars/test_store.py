"""Settings are never lost, never overwritten by somebody who saw an older state, and survive a restart."""

from __future__ import annotations

import asyncio
import copy
from typing import Any

import probatio as vol
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import storage
from homeassistant.util.file import WriteError

from custom_components.tars.store import ConflictError, Memory, SettingsStore


def named(settings: dict[str, Any], name: str) -> dict[str, Any]:
    changed = copy.deepcopy(settings)
    changed["rooms"][0]["name"] = name
    return changed


def first_room(store: SettingsStore) -> str:
    assert store.settings
    return store.settings["rooms"][0]["name"]


async def fresh(hass: HomeAssistant) -> SettingsStore:
    store = SettingsStore(hass)
    await store.async_load()
    return store


async def test_begins_empty(hass: HomeAssistant) -> None:
    store = await fresh(hass)
    assert (store.settings, store.revision, store.started, store.language) == (None, 0, False, None)
    assert store.place == {"page": "language", "done": False}


async def test_survives_a_restart(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    store = await fresh(hass)
    await store.async_save(settings, 0)
    await store.async_save(named(settings, "Lounge"), 1, "renamed")
    await store.async_set_place({"page": "house", "done": True})
    again = await fresh(hass)
    assert (first_room(again), again.revision, again.place["page"], again.started) == ("Lounge", 2, "house", True)
    assert again.undo_label == "renamed"


async def test_nobody_is_overwritten(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    store = await fresh(hass)
    await store.async_save(settings, 0)
    results = await asyncio.gather(
        *(store.async_save(named(settings, f"Room {i}"), 1) for i in range(5)), return_exceptions=True
    )
    assert [type(r) for r in results] == [int, *[ConflictError] * 4]
    assert (first_room(store), store.revision) == ("Room 0", 2)


async def test_a_wrong_document_changes_nothing(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    store = await fresh(hass)
    await store.async_save(settings, 0)
    with pytest.raises(vol.Invalid):
        await store.async_save(named(settings, ""), 1)
    assert store.revision == 1
    assert first_room(await fresh(hass)) == settings["rooms"][0]["name"]


async def test_if_the_disk_is_full_the_old_state_stays(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Home Assistant itself only logs that it could not write."""
    store = await fresh(hass)
    await store.async_save(settings, 0)

    def full(*_args: Any, **_more: Any) -> None:
        raise WriteError("no space left")

    with monkeypatch.context() as patch:
        patch.setattr(storage, "write_utf8_file_atomic", full)
        patch.setattr(storage, "write_utf8_file", full)
        with pytest.raises(HomeAssistantError):
            await store.async_save(named(settings, "Lounge"), 1)
        with pytest.raises(HomeAssistantError):
            await store.async_set_place({"page": "done", "done": True})
    assert (first_room(store), store.revision, store.started) == (settings["rooms"][0]["name"], 1, False)
    await store.async_save(named(settings, "Lounge"), 1)
    assert first_room(await fresh(hass)) == "Lounge"


async def test_later_changes_to_the_document_do_not_reach_the_store(
    hass: HomeAssistant, settings: dict[str, Any]
) -> None:
    store = await fresh(hass)
    await store.async_save(settings, 0)
    settings["rooms"][0]["name"] = "Changed behind its back"
    assert first_room(store) != "Changed behind its back"


async def test_undo_goes_back_named_steps_and_keeps_twenty(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    store = await fresh(hass)
    await store.async_save(settings, 0)
    for i in range(25):
        await store.async_save(named(settings, f"Room {i}"), store.revision, f"step {i}")
    await store.async_save(named(settings, "typed"), store.revision)
    await store.async_undo(store.revision)
    assert first_room(store) == "Room 23"
    for _ in range(19):
        await store.async_undo(store.revision)
    assert (first_room(store), store.undo_label) == ("Room 4", None)
    with pytest.raises(ConflictError):
        await store.async_undo(store.revision)


async def test_what_was_saved_before_a_field_was_new_is_complete(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    """Also the older steps that are kept for undo."""
    store = await fresh(hass)
    await store.async_save(settings, 0)
    await store.async_save(named(settings, "Lounge"), 1, "renamed")
    file = storage.Store[dict[str, Any]](hass, 1, "tars.settings", private=True)
    data = await file.async_load()
    assert data
    del data["settings"]["house"]["power"], data["past"][0]["settings"]["house"]["power"]
    await file.async_save(data)

    again = await fresh(hass)
    assert again.settings and again.settings["house"]["power"] == "usual"
    await again.async_undo(again.revision)
    assert again.settings["house"]["power"] == "usual" and first_room(again) != "Lounge"


async def test_listeners_hear_every_change_and_can_leave(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    store, heard = await fresh(hass), []
    leave = store.async_listen(lambda: heard.append(store.revision))
    await store.async_save(settings, 0)
    await store.async_set_place({"page": "rooms", "done": False})
    leave()
    await store.async_save(settings, 1)
    assert heard == [1, 1]


async def test_memory_survives_and_hands_out_copies(hass: HomeAssistant) -> None:
    memory = Memory(hass)
    await memory.async_load()
    assert memory.get("hold", {}) == {}
    value = {"kitchen": 1}
    memory.async_set("hold", value)
    value["kitchen"] = 2
    memory.get("hold")["kitchen"] = 3
    await memory.async_flush()
    again = Memory(hass)
    await again.async_load()
    assert again.get("hold") == {"kitchen": 1}
