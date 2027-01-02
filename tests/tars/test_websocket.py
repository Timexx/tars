"""What the panel may ask, and above all: who may not."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from custom_components.tars import websocket
from custom_components.tars.runtime import Tars

# a valid message for every command. A new command without one here makes the tests fail.
VALID: dict[str, dict[str, Any]] = {
    "tars/get": {},
    "tars/subscribe": {},
    "tars/save": {"settings": {}, "revision": 0},
    "tars/undo": {"revision": 0},
    "tars/place": {"page": "rooms"},
    "tars/start": {},
    "tars/start_page": {"on": True},
    "tars/replace": {"found": "automation.demo"},
    "tars/blink": {"devices": ["light.demo"]},
    "tars/test_message": {},
    "tars/report": {},
    "tars/moment/try": {"moment": {}, "on": True},
    "tars/moment/back": {},
    "tars/moment/look": {"lamps": ["demo"]},
    "tars/mode/try": {"mode": {}},
    "tars/mode/back": {},
    "tars/ai": {"copy": True},
    "tars/ai/open": {},
    "tars/ai/allow": {"whole": True},
    "tars/proposal/back": {"proposal": "x"},
    "tars/ai/close": {},
    "tars/proposal/paste": {"text": '{"tars": 1}'},
    "tars/proposal/accept": {"proposal": "demo", "revision": 1, "parts": ["day"], "seal": "0" * 64},
    "tars/proposal/decline": {},
}


class Panel:
    """A signed-in browser."""

    def __init__(self, hass: HomeAssistant, user: Any) -> None:
        self.hass, self.heard, self.id = hass, [], 0
        self.connection = ActiveConnection(
            logging.getLogger("test.websocket"), hass, self._hear, user, None, "127.0.0.1"
        )

    def _hear(self, message: Any) -> None:
        self.heard.append(json.loads(message) if isinstance(message, (bytes, str)) else message)

    async def ask(self, command: str, **values: Any) -> Any:
        """The result, or the code of the error."""
        self.id += 1
        self.connection.async_handle({"id": self.id, "type": command, **copy.deepcopy(values)})
        # commands that take longer run in the background, where Home Assistant doesn't wait for them
        while not (found := [a for a in self.heard if a["id"] == self.id and a["type"] == "result"]):
            await asyncio.sleep(0)
        await self.hass.async_block_till_done()
        answer = found[0]
        return answer["result"] if answer["success"] else answer["error"]["code"]

    @property
    def events(self) -> list[dict[str, Any]]:
        return [a["event"] for a in self.heard if a["type"] == "event"]


@pytest_asyncio.fixture
async def tars(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> Tars:
    running = await Tars.async_create(hass)
    monkeypatch.setattr(websocket, "_tars", lambda _hass: running)
    websocket.async_register(hass)
    return running


async def signed_in(hass: HomeAssistant, group: str) -> Panel:
    return Panel(hass, await hass.auth.async_create_user("Somebody", group_ids=[group]))


@pytest_asyncio.fixture
async def panel(hass: HomeAssistant, tars: Tars) -> Panel:
    # the first person of a new Home Assistant is its owner, so there has to be one before the visitors
    return await signed_in(hass, GROUP_ID_ADMIN)


def lamp(hass: HomeAssistant, domain: str = "light", **attributes: Any) -> str:
    entry = er.async_get(hass).async_get_or_create(domain, "demo", f"{domain}_{len(hass.states.async_all())}")
    hass.states.async_set(entry.entity_id, "off", attributes)
    return entry.id


def test_every_command_is_known_here(hass: HomeAssistant, tars: Tars) -> None:
    assert {name for name in hass.data["websocket_api"] if name.startswith("tars/")} == set(VALID)


@pytest.mark.parametrize("group", [GROUP_ID_USER, GROUP_ID_READ_ONLY])
@pytest.mark.parametrize("command", VALID)
async def test_only_administrators(
    hass: HomeAssistant, tars: Tars, panel: Panel, settings: dict[str, Any], command: str, group: str
) -> None:
    await tars.store.async_save(settings, 0)
    tars.ai.propose({"tars": 1}, "copy")
    before = (tars.store.revision, tars.store.place, tars.store.settings, tars.ai.waiting)
    switched: list[ServiceCall] = []
    for service in ("turn_on", "turn_off", "toggle"):
        hass.services.async_register("light", service, switched.append)
    visitor = await signed_in(hass, group)
    assert await visitor.ask(command, **VALID[command]) == "unauthorized"
    assert (tars.store.revision, tars.store.place, tars.store.settings, tars.ai.waiting) == before
    assert not hass.config_entries.async_entries("mcp_server")
    assert not switched
    assert not tars.messages.items
    # nothing about the home, and no later news either
    assert "inventory" not in str(visitor.heard)
    await tars.store.async_save(settings, 1)
    assert not visitor.events


async def test_save_undo_and_who_was_faster(panel: Panel, tars: Tars, settings: dict[str, Any]) -> None:
    assert await panel.ask("tars/save", settings=settings, revision=0) == {"revision": 1, "undo": None}
    settings["rooms"][0]["name"] = "Lounge"
    assert await panel.ask("tars/save", settings=settings, revision=0) == "conflict"
    assert await panel.ask("tars/save", settings=settings, revision=1, label="Renamed") == {
        "revision": 2, "undo": "Renamed",
    }  # fmt: skip
    assert await panel.ask("tars/undo", revision=1) == "conflict"
    back = await panel.ask("tars/undo", revision=2)
    assert back["settings"]["rooms"][0]["name"] != "Lounge"
    assert back["revision"] == 3


async def test_names_never_reach_the_log(
    panel: Panel, tars: Tars, settings: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    settings["rooms"][0]["name"] = "Secretroom" * 20
    assert await panel.ask("tars/save", settings=settings, revision=0) == "invalid_settings"
    settings["rooms"][0]["name"] = "Secretroom"
    settings["devices"]["Secretroom"] = {"room": "Secretroom"}
    assert await panel.ask("tars/save", settings=settings, revision=0) == "invalid_settings"
    assert "Settings refused at" in caplog.text
    assert "Secretroom" not in caplog.text


@pytest.mark.parametrize(
    "values",
    [{"page": "../x"}, {"page": "Rooms"}, {"page": "a" * 30}, {"page": ""}, {"page": "rooms", "done": True},
     {"page": "rooms\n"}, {"page": "rooms", "way": "other"}, {"page": 1}],
)  # fmt: skip
async def test_place_takes_only_pages(panel: Panel, tars: Tars, values: dict[str, Any]) -> None:
    assert await panel.ask("tars/place", **values) == "invalid_format"
    assert tars.store.place == {"page": "language", "done": False}


async def test_only_start_finishes_the_setup(panel: Panel, tars: Tars, settings: dict[str, Any]) -> None:
    assert await panel.ask("tars/start") == "invalid_settings"
    settings["backup"] = False
    await panel.ask("tars/save", settings=settings, revision=0)
    await panel.ask("tars/place", page="done")
    assert not tars.store.started
    assert await panel.ask("tars/start") is None
    assert tars.store.started
    await panel.ask("tars/place", page="rooms")
    assert tars.store.started


@pytest.mark.parametrize("works", [True, False])
async def test_without_the_backup_nothing_starts(
    panel: Panel, tars: Tars, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch, works: bool
) -> None:
    made = []

    async def backup(_hass: HomeAssistant) -> None:
        made.append(1)
        if not works:
            raise OSError("disk full")

    monkeypatch.setattr(websocket, "async_backup", backup)
    settings["backup"] = True
    await panel.ask("tars/save", settings=settings, revision=0)
    assert await panel.ask("tars/start") == (None if works else "backup_failed")
    assert (tars.store.started, made) == (works, [1])


async def test_blink_never_touches_a_socket(hass: HomeAssistant, panel: Panel, tars: Tars) -> None:
    calls: list[ServiceCall] = []
    for domain in ("light", "switch", "homeassistant"):
        for service in ("turn_on", "turn_off", "toggle"):
            hass.services.async_register(domain, service, calls.append)
    bulb, socket = lamp(hass, supported_color_modes=["onoff"], supported_features=8), lamp(hass, "switch")
    assert await panel.ask("tars/blink", devices=[socket, "light.nowhere", "lock.door"]) == {"lamps": 0}
    assert not calls
    assert await panel.ask("tars/blink", devices=[bulb, socket]) == {"lamps": 1}
    assert [(c.domain, c.service, c.data.get("flash")) for c in calls] == [("light", "turn_on", "short")]
    assert await panel.ask("tars/blink", devices=[bulb] * 51) == "invalid_format"


async def test_a_lamp_that_cannot_flash_ends_as_it_was(hass: HomeAssistant, clock: Any, panel: Panel) -> None:
    calls: list[str] = []

    async def switch(call: ServiceCall) -> None:
        calls.append(call.service)

    hass.services.async_register("light", "toggle", switch)
    bulb = lamp(hass, supported_color_modes=["onoff"])
    await panel.ask("tars/blink", devices=[bulb])
    assert calls == ["toggle"]
    await clock.on(seconds=2)
    assert calls == ["toggle", "toggle"]


async def test_hears_about_changes_until_it_leaves(panel: Panel, tars: Tars, settings: dict[str, Any]) -> None:
    await panel.ask("tars/subscribe")
    await tars.store.async_save(settings, 0)
    assert [event["revision"] for event in panel.events] == [1]
    panel.connection.async_handle_close()
    await tars.store.async_save(settings, 1)
    assert len(panel.events) == 1


async def test_the_test_message_says_who_got_it(panel: Panel, tars: Tars, settings: dict[str, Any]) -> None:
    assert await panel.ask("tars/test_message") == "not_sent"
    settings["messages"]["people"] = {"person.demo": ["normal"]}
    await panel.ask("tars/save", settings=settings, revision=0)
    assert await panel.ask("tars/test_message") == {"sent": [], "failed": ["person.demo"]}
