"""What people have set survives every update. `published` holds the settings of an invented home that uses everything,
once for each version that was ever published, made by `tools/release/keep.py` with that version itself.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.tars.scenes import STORE as SCENES
from custom_components.tars.store import SettingsStore

REPO = Path(__file__).resolve().parents[2]
FILES = sorted((REPO / "tests" / "tars" / "published").glob("settings-*.json"))
# What is new changes nobody's light: with settings from before, all of this is the way it was. A new field belongs here.
AS_BEFORE: dict[str, Any] = {
    "look": {"picture": "none", "animals": True},
    "roomModes": [],
    "house.dusk": False,
    "house.up": None,
    "options.motion.each": {},
    "options.evening.level": None,
    "options.evening.until": None,
    "options.evening.morning": None,
    "options.evening.offAt": None,
    "options.wake.each": None,
    "options.wake.before": None,
    "options.wake.stays": None,
    "options.wake.home": None,
}


def lost(old: Any, new: Any, where: str = "") -> list[str]:
    """Every place where something that was set is gone or different."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [found for key in old for found in lost(old[key], new.get(key), f"{where}.{key}".strip("."))]
    return [] if old == new else [where]


def at(settings: dict[str, Any], path: str) -> Any:
    found: Any = settings
    for name in path.split("."):
        found = found.get(name) if isinstance(found, dict) else None
    return found


@pytest.fixture(params=FILES, ids=lambda path: path.stem)
def old(request: pytest.FixtureRequest) -> dict[str, Any]:
    path: Path = request.param
    return json.loads(path.read_text(encoding="utf-8"))


async def updated(hass: HomeAssistant, old: dict[str, Any]) -> SettingsStore:
    """The file as the older version has left it, read by this one."""
    step = copy.deepcopy(old)
    step["rooms"][0]["name"] = "Lounge"
    data = {"revision": 7, "settings": old, "place": {"page": "house", "done": True}, "past": [{"settings": step, "label": "renamed", "at": "2027-01-01T00:00:00+00:00"}]}  # fmt: skip
    await Store[dict[str, Any]](hass, 1, "tars.settings", private=True).async_save(copy.deepcopy(data))
    store = SettingsStore(hass)
    await store.async_load()
    return store


async def test_an_update_loses_nothing(hass: HomeAssistant, old: dict[str, Any]) -> None:
    store = await updated(hass, old)
    assert (store.settings is not None, store.started, store.revision, store.undo_label) == (True, True, 7, "renamed")
    assert lost(old, store.settings) == []
    # also not with the first change afterwards, and after one more restart
    changed = copy.deepcopy(store.settings)
    assert changed
    changed["rooms"][0]["name"] = "Salon"
    await store.async_save(changed, 7, "once more")
    again = SettingsStore(hass)
    await again.async_load()
    assert lost(old, again.settings) == ["rooms"] and again.settings == changed
    # and taking back a step from before the update works
    await again.async_undo(8)
    assert lost(old, again.settings) == []
    await again.async_undo(9)
    assert again.settings and again.settings["rooms"][0]["name"] == "Lounge"


async def test_an_update_changes_nobodys_light(hass: HomeAssistant, old: dict[str, Any]) -> None:
    store = await updated(hass, old)
    assert store.settings
    for path, before in AS_BEFORE.items():
        if at(old, path) is None:
            assert at(store.settings, path) == before, path


def test_every_field_that_is_new_has_been_thought_about(settings: dict[str, Any]) -> None:
    """A field that an older home does not have stands above, with what it means there."""
    from custom_components.tars.settings import check

    for path in FILES:
        old = json.loads(path.read_text(encoding="utf-8"))
        full = check(copy.deepcopy(old))
        assert [found for found in lost(full, old) if found not in AS_BEFORE] == [], path.stem


async def test_saved_scenes_and_their_order_lie_outside_of_the_program(hass: HomeAssistant) -> None:
    """An update replaces custom_components/tars. What people have made is in the storage of Home Assistant."""
    program = REPO / "custom_components" / "tars"
    for key in (SCENES, "tars.settings", "tars.state"):
        path = Path(Store[dict[str, Any]](hass, 1, key).path)
        assert path.parent.name == ".storage" and not path.is_relative_to(program)
