"""The report about a mistake is made for strangers: nothing in it may say whose home it is."""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterator
from types import SimpleNamespace
from pathlib import Path
from typing import Any

import pytest
from homeassistant.components.system_log import DedupStore, LogEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from house import House

from custom_components.tars.diagnostics import async_get_config_entry_diagnostics
from custom_components.tars.report import async_report, async_text

SECRET = "Zanzibar"
# words of TARS and Home Assistant. A new one has to be looked at before it is added here.
NUMBERED = re.compile(r"(room|light|plug|motion|presence|contact|button|media|cover|climate|vacuum|air) \d+")


def words(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from words(item)
    elif isinstance(value, list):
        for item in value:
            yield from words(item)
    elif isinstance(value, str):
        yield value


@pytest.fixture
def home(hass: HomeAssistant, settings: dict[str, Any]) -> House:
    return House(hass, settings)


async def private(home: House) -> None:
    """A home with the secret in every place that holds a name, an address or a key."""
    lamp, socket = home.lamp(f"{SECRET}_lamp", "living_room"), home.socket(f"{SECRET}_socket", "living_room", lamp=True)
    sensor = home.sensor(f"{SECRET}_door", "living_room", "door")
    home.settings["devices"][lamp]["name"] = f"{SECRET} by the bed"
    for number, room in enumerate(home.settings["rooms"]):
        room["name"] = f"{SECRET} {number}"
    for floor in home.settings["floors"]:
        floor["name"] = f"{SECRET} {floor['id']}"
    home.hass.config.location_name = f"House {SECRET}"
    home.hass.config.external_url = f"https://{SECRET.lower()}.example.com"
    home.hass.states.async_set("person.alex", "home", {"friendly_name": SECRET, "user_id": SECRET})
    await home.begin(
        "motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "guests",
        motion={"rooms": ["living_room"], "without": [lamp]}, evening={"on": [lamp], "off": [socket]},
        follow={"lamps": [lamp]}, wake={"room": "living_room", "lamps": [lamp]}, timer={"devices": [socket]},
        simulation={"lamps": [lamp]}, guard={"sensors": [sensor]},
        guests={"rooms": ["living_room"], "wifi": f"{SECRET} WiFi"},
    )  # fmt: skip


async def test_no_name_no_address_no_time(home: House) -> None:
    await private(home)
    text = async_text(home.hass, home.tars)
    assert SECRET.lower() not in text.lower()
    assert json.loads(text) == async_report(home.hass, home.tars)
    # nor what leads to one: entities, ids, areas
    registry = er.async_get(home.hass)
    for entry in registry.entities.values():
        assert entry.entity_id not in text
        assert entry.id not in text
    assert "living_room" not in text
    # and when people get up, sleep or are away is not in it
    assert not {"plan", "quiet", "people", "mode", "away_since"} & set(words(async_report(home.hass, home.tars)))
    assert not re.search(r"\d\d:\d\d", text)


async def test_it_says_what_helps(home: House) -> None:
    await private(home)
    report = async_report(home.hass, home.tars)
    assert report["running"] is report["started"] is True
    assert report["rooms"][0] == {"id": "room 1", "kind": "living"}
    lamp = next(device for device in report["devices"] if device["id"] == "light 1")
    assert lamp == {"id": "light 1", "room": "room 1", "from": "unknown", "answers": True, "can": "color"}
    motion = report["features"]["motion"]
    assert (motion["on"], motion["rooms"], motion["without"]) == (True, ["room 1"], ["light 1"])
    assert report["features"]["choreo"] == {"on": False}
    # which lamps make an empty home look lived in, and which sensors watch it, is nobody's business
    assert report["features"]["simulation"] == report["features"]["guard"] == {"on": True}
    assert "wifi" not in report["features"]["guests"]


async def test_a_lamp_that_does_not_answer_and_one_that_is_gone(home: House) -> None:
    lamp = home.lamp("arc", "living_room", state="unavailable")
    await home.begin("follow", follow={"lamps": [lamp, "long_gone"]})
    report = async_report(home.hass, home.tars)
    assert next(device for device in report["devices"] if device["id"] == "light 1")["answers"] is False
    assert report["features"]["follow"]["lamps"] == ["light 1", "gone"]


def mistake(name: str, path: str, message: str, error: BaseException | None = None) -> LogEntry:
    record = logging.LogRecord(name, logging.ERROR, path, 7, message, None, None)
    if error is not None:
        try:
            raise error
        except type(error):
            record.exc_info = sys.exc_info()
    return LogEntry(record, re.compile(r"(?:)"), logging.Formatter())


async def test_a_mistake_is_told_without_its_words(home: House) -> None:
    await home.begin()
    ours = f"/home/{SECRET}/config/custom_components/tars/features/motion.py"
    entry = mistake("custom_components.tars.features.motion", ours, f"{SECRET} at 192.0.2.9", ValueError(SECRET))
    entry.exception = (
        "Traceback (most recent call last):\n"
        f'  File "/home/{SECRET}/lib/homeassistant/core.py", line 12, in async_run\n    await job("{SECRET}")\n'
        f'  File "{ours}", line 34, in _switch\n    raise ValueError("{SECRET}")\n'
        f"ValueError: {SECRET}\n{SECRET}Error: a line of the message\n"
    )
    records = DedupStore(maxlen=50)
    records.add_entry(entry)
    records.add_entry(mistake("homeassistant.components.hue", "/x/homeassistant/components/hue/bridge.py", SECRET))
    home.hass.data["system_log"] = SimpleNamespace(records=records)

    found = async_report(home.hass, home.tars)["mistakes"]
    assert len(found) == 1, "what others did wrong is not in it"
    assert found[0] == {
        "level": "error",
        "at": "custom_components/tars/features/motion.py:7",
        "times": 1,
        "minutes_ago": found[0]["minutes_ago"],
        "kind": "ValueError",
        "trace": ["homeassistant/core.py:12 async_run", "custom_components/tars/features/motion.py:34 _switch"],
    }
    assert SECRET not in async_text(home.hass, home.tars)


async def test_a_log_kept_in_another_way_costs_nothing_else(home: House) -> None:
    await home.begin()
    for strange in (None, SimpleNamespace(), SimpleNamespace(records={"a": object(), "b": SimpleNamespace(source=1)})):
        home.hass.data["system_log"] = strange
        assert async_report(home.hass, home.tars)["mistakes"] == []


async def test_the_picture_is_told(home: House) -> None:
    home.settings["look"] = {"picture": "aurora", "animals": False}
    await home.begin()
    assert async_report(home.hass, home.tars)["look"] == {"picture": "aurora", "animals": False}


async def test_home_assistant_offers_it_too(home: House) -> None:
    entry: Any = SimpleNamespace()
    # TARS did not start: what went wrong is all there is
    found = await async_get_config_entry_diagnostics(home.hass, entry)
    assert set(found) == {"report", "tars", "home_assistant", "running", "mistakes"}
    assert found["running"] is False
    await private(home)
    entry.runtime_data = home.tars
    found = await async_get_config_entry_diagnostics(home.hass, entry)
    assert found == async_report(home.hass, home.tars)
    for word in words(found["devices"]):
        assert NUMBERED.fullmatch(word) or re.fullmatch(r"[a-z_]+", word), word


async def test_cameras_are_only_counted(home: House) -> None:
    registry = er.async_get(home.hass)
    entry = registry.async_get_or_create("camera", "unifiprotect", SECRET, suggested_object_id=f"{SECRET}_camera")
    home.hass.states.async_set(entry.entity_id, "idle", {"friendly_name": SECRET, "supported_features": 2})
    home.settings["devices"][entry.id] = {"room": "living_room", "name": f"{SECRET} eye"}
    await home.begin()
    report = async_report(home.hass, home.tars)
    assert report["cameras"] == {"count": 1, "how": {"recorder": 1}, "by": ["UniFi Protect"]}
    assert report["features"]["camera"] == {"on": False}
    assert not [device for device in report["devices"] if device["id"].startswith("camera")]
    assert SECRET.lower() not in async_text(home.hass, home.tars).lower()


async def test_extras_and_room_modes_are_only_counted(home: House, tmp_path: Path) -> None:
    home.hass.config.config_dir = str(tmp_path)
    for name, about in ((SECRET.lower(), f"api: 1\nname: {SECRET}\nplaces: {{ overview: }}"), ("broken", f"name: [{SECRET}")):
        folder = tmp_path / "tars_extras" / name
        folder.mkdir(parents=True)
        (folder / "extra.yaml").write_text(about)
        (folder / "main.js").write_text(f"// {SECRET}")
    lamp = home.lamp(f"{SECRET}_lamp", "living_room")
    mode = {"id": "mode_1", "name": SECRET, "icon": "bath", "room": "living_room", "light": {lamp: {"bri": 20, "kelvin": 2200}}}
    home.settings["roomModes"] = [mode | {"candle": [], "motion": "ignore", "until": 240}]
    await home.begin()
    await home.tars.extras.async_look(force=True)
    await home.tars.extras.async_turn(SECRET.lower(), True)
    report = async_report(home.hass, home.tars)
    assert report["extras"] == {"found": 2, "on": 1, "problems": ["unreadable"]}
    assert report["room_modes"] == [{"room": "room 1", "lamps": 1, "candles": 0, "motion": "ignore", "ends": ["until"]}]
    assert SECRET.lower() not in async_text(home.hass, home.tars).lower()
