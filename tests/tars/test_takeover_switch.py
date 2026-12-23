"""Switching over and back, written from "Switching over, step by step", "Afterwards" and "Must always hold"
in docs/takeover.md. The automations are real ones of Home Assistant.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import shutil
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("homeassistant")

from homeassistant import loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context, CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import restore_state
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
from homeassistant.util.file import WriteError

from custom_components.tars.store import Memory, SettingsStore
from custom_components.tars.takeover import switch
from custom_components.tars.takeover.fingerprint import fingerprint
from custom_components.tars.takeover.switch import Handover

PERSON = "admin-user"


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(switch, "PAUSE", 0)


def automation(key: str, *, delay: int = 0, mode: str = "single", **more: Any) -> dict[str, Any]:
    """On the event go_<key> the lamp of this automation goes on, and off again after `delay` seconds."""
    lamp = f"light.lamp_{key}"
    actions: list[dict[str, Any]] = [{"action": "test.lamp", "data": {"lamp": lamp, "on": True}}]
    if delay:
        actions += [{"delay": {"seconds": delay}}, {"action": "test.lamp", "data": {"lamp": lamp, "on": False}}]
    return {
        "id": key,
        "alias": f"Case {key}",
        "mode": mode,
        "triggers": [{"trigger": "event", "event_type": f"go_{key}"}],
        "actions": actions,
        **more,
    }


class Home:
    """A Home Assistant with automations, and TARS as far as the handover sees it."""

    def __init__(self, hass: HomeAssistant, automations: list[dict[str, Any]]) -> None:
        self.hass = hass
        self.automations = automations
        self.verdicts: dict[str, str] = {}
        self.switches: dict[str, str] = {}  # entity_id -> fingerprint
        self.told: list[tuple[str, str]] = []
        self.asked: list[str] = []
        self.lamp_calls: list[tuple[str, bool]] = []
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.answer: Callable[[dict[str, Any]], Awaitable[bool]] = self.yes
        self.ids: dict[str, str] = {}
        self.memory: Memory
        self.store: SettingsStore
        self.handover: Handover

    # ---- Home Assistant

    async def setup(self) -> None:
        async def lamp(call: ServiceCall) -> None:
            self.lamp_calls.append((call.data["lamp"], call.data["on"]))

        self.hass.services.async_register("test", "lamp", lamp)
        self.write_config()
        assert await async_setup_component(self.hass, "automation", {"automation": self.automations})
        await self.hass.async_block_till_done()
        self.learn_ids()
        self.hass.bus.async_listen("call_service", self._record)

    def _record(self, event: Any) -> None:
        data = event.data
        if data["domain"] in ("automation", "switch", "backup"):
            self.calls.append((data["domain"], data["service"], dict(data["service_data"])))

    def switching(self) -> list[tuple[str, str]]:
        """Every turn_on and turn_off so far, as (service, entity)."""
        return [(s, d["entity_id"]) for domain, s, d in self.calls if s in ("turn_on", "turn_off")]

    def write_config(self) -> None:
        text = json.dumps({"automation": self.automations})
        Path(self.hass.config.config_dir, "configuration.yaml").write_text(text, encoding="utf-8")

    def learn_ids(self) -> None:
        registry = er.async_get(self.hass)
        for config in self.automations:
            entity_id = registry.async_get_entity_id("automation", "automation", config["id"])
            if entity_id:
                self.ids[config["id"]] = registry.async_get(entity_id).id  # type: ignore[union-attr]

    def entity(self, key: str) -> str:
        return er.async_get(self.hass).async_get(self.ids[key]).entity_id  # type: ignore[union-attr]

    def state(self, key: str) -> str:
        return self.hass.states.get(self.entity(key)).state  # type: ignore[union-attr]

    def running(self, key: str) -> int:
        return self.hass.states.get(self.entity(key)).attributes["current"]  # type: ignore[union-attr]

    async def reload(self, automations: list[dict[str, Any]]) -> None:
        self.automations = automations
        self.write_config()
        await self.hass.services.async_call("automation", "reload", blocking=True)
        await self.hass.async_block_till_done()
        self.learn_ids()

    async def delete(self, key: str) -> None:
        """As the visual editor does it."""
        entity_id = self.entity(key)
        await self.reload([a for a in self.automations if a["id"] != key])
        er.async_get(self.hass).async_remove(entity_id)
        await self.hass.async_block_till_done()

    async def person(self, service: str, key: str) -> None:
        """Somebody else switches, with a context of their own."""
        data = {"entity_id": self.entity(key)}
        await self.hass.services.async_call("automation", service, data, blocking=True, context=Context())
        await asyncio.sleep(0.02)

    async def add_hue_switch(self, key: str, *, state: str = "on") -> str:
        """An automation of the Hue app, as a switch that works."""
        entry = er.async_get(self.hass).async_get_or_create("switch", "hue", key, suggested_object_id=key)
        self.ids[key] = entry.id
        self.switches[entry.entity_id] = f"hue-{key}"
        self.hass.states.async_set(entry.entity_id, state)

        async def turn(call: ServiceCall) -> None:
            entity_id = call.data["entity_id"]
            if self.hass.states.get(entity_id).state != "unavailable":  # type: ignore[union-attr]
                self.hass.states.async_set(entity_id, "on" if call.service == "turn_on" else "off")

        for service in ("turn_on", "turn_off"):
            self.hass.services.async_register("switch", service, turn)
        return entry.entity_id

    # ---- what TARS gives the handover

    def read(self) -> list[dict[str, Any]]:
        found = []
        registry = er.async_get(self.hass)
        for key, finding_id in self.ids.items():
            entry = registry.async_get(finding_id)
            if entry is None or (state := self.hass.states.get(entry.entity_id)) is None:
                continue
            if entry.domain == "switch":
                mark, returns = self.switches[entry.entity_id], False
            else:
                entity = self.hass.data[DATA_COMPONENT].get_entity(entry.entity_id)
                if entity is None:
                    continue
                mark, returns = fingerprint(entity.raw_config), entity.raw_config.get("initial_state") is True
            found.append(
                {
                    "id": finding_id,
                    "entity_id": entry.entity_id,
                    "name": f"Case {key}",
                    "verdict": self.verdicts.get(key, "off" if state.state == "off" else "clash"),
                    "lamps": [f"light.lamp_{key}"],
                    "fingerprint": mark,
                    "enabled": state.state == "on",
                    "returns": returns,
                }
            )
        return found

    def seen(self, key: str) -> str:
        return next(f["fingerprint"] for f in self.read() if f["id"] == self.ids[key])

    async def yes(self, finding: dict[str, Any]) -> bool:
        return True

    async def serve(self, finding: dict[str, Any]) -> bool:
        self.asked.append(finding["id"])
        return await self.answer(finding)

    def tell(self, event: str, data: dict[str, Any]) -> None:
        key = next((k for k, v in self.ids.items() if v == data["id"]), data["id"])
        self.told.append((event, key))

    # ---- the handover

    async def start(self) -> None:
        self.memory, self.store = Memory(self.hass), SettingsStore(self.hass)
        await self.memory.async_load()
        await self.store.async_load()
        self.handover = Handover(self.hass, self.store, self.memory, self.read, self.serve, self.tell)
        await self.handover.async_start()

    async def replace(self, key: str, **more: Any) -> dict[str, Any]:
        seen = more.get("seen") or self.seen(key)
        return await self.handover.async_replace(self.ids[key], seen, more.get("user", PERSON))

    async def restore(self, key: str) -> dict[str, Any]:
        return await self.handover.async_restore(self.ids[key])

    def note(self, key: str) -> dict[str, Any] | None:
        return self.handover.notes.get(self.ids[key])

    def phase(self, key: str) -> str | None:
        note = self.note(key)
        return note["phase"] if note else None

    def serving(self, key: str) -> bool:
        """TARS switches the lamp of this one by itself."""
        return self.phase(key) == "done" and f"light.lamp_{key}" not in self.handover.lamps_given_back()

    def check_one_master(self, key: str) -> None:
        assert not (self.serving(key) and self.state(key) == "on"), f"two masters for {key}"
        assert self.serving(key) or self.state(key) == "on", f"no master for {key}"


OK = {"ok": True, "problem": None}


def no(problem: str) -> dict[str, Any]:
    return {"ok": False, "problem": problem}


async def home_with(hass: HomeAssistant, *automations: dict[str, Any]) -> Home:
    home = Home(hass, list(automations) or [automation("a"), automation("b")])
    await home.setup()
    await home.start()
    return home


@pytest.fixture
async def home(hass: HomeAssistant) -> Home:
    return await home_with(hass)


async def later(clock: Any, seconds: float) -> None:
    """Let time pass while an automation is waiting. `clock.on` would wait for it to end first."""
    clock._offset += seconds
    clock._frozen.tick(timedelta(seconds=seconds))
    await asyncio.sleep(0.05)


async def soon(hass: HomeAssistant, until: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not until():
            await asyncio.sleep(0.001)


# ------------------------------------------------------------------ one yes, one automation


async def test_replaces_exactly_the_confirmed_one(home: Home) -> None:
    assert await home.replace("a") == OK

    assert (home.state("a"), home.state("b")) == ("off", "on")
    assert home.switching() == [("turn_off", home.entity("a"))]
    assert home.calls[0][2]["stop_actions"] is False
    assert home.asked == [home.ids["a"]]
    assert home.told == [("replaced", "a")]
    note = home.note("a")
    assert note is not None
    assert (note["phase"], note["name"], note["was_on"], note["by"]) == ("done", "Case a", True, PERSON)
    assert note["fingerprint"] == home.seen("a")
    assert note["lamps"] == ["light.lamp_a"]
    assert home.serving("a")
    assert home.handover.lamps_given_back() == set()


async def test_note_is_on_disk_before_anything_changes(home: Home, hass: HomeAssistant) -> None:
    on_disk: list[Any] = []

    async def turn_off(call: ServiceCall) -> None:
        data = await Store(hass, 1, "tars.state", private=True).async_load()
        on_disk.append(data["handover"]["notes"][home.ids["a"]]["phase"])
        hass.states.async_set(call.data["entity_id"], "off")

    hass.services.async_register("automation", "turn_off", turn_off)
    assert await home.replace("a") == OK
    assert on_disk == ["switching"]


async def test_chosen_lamps_are_written_down(home: Home, settings: dict[str, Any]) -> None:
    settings["backup"] = False
    settings["others"] = {home.ids["a"]: {"do": "replace", "lamps": ["light.named"]}}
    await home.store.async_save(settings, 0)
    assert await home.replace("a") == OK
    assert home.note("a")["lamps"] == ["light.lamp_a", "light.named"]  # type: ignore[index]


@pytest.mark.parametrize("verdict", ["safety", "hand", "off", "other", "something_new"])
async def test_never_these(home: Home, verdict: str) -> None:
    home.verdicts["a"] = verdict
    assert await home.replace("a") == no("not_allowed")
    assert home.switching() == []
    assert home.note("a") is None


@pytest.mark.parametrize("verdict", ["clash", "more", "unsure"])
async def test_these_can_be_decided(home: Home, verdict: str) -> None:
    home.verdicts["a"] = verdict
    assert await home.replace("a") == OK


async def test_refuses_without_a_person_an_unknown_one_and_a_disabled_one(home: Home) -> None:
    assert await home.replace("a", user="") == no("not_allowed")
    assert await home.handover.async_replace("nothing", "x", PERSON) == no("gone")
    assert await home.replace("a", seen="another") == no("changed")
    await home.person("turn_off", "a")
    home.verdicts["a"] = "clash"
    assert await home.replace("a") == no("not_allowed")
    assert home.switching() == [("turn_off", home.entity("a"))]  # the person's own
    assert home.handover.notes == {}
    assert home.asked == []


async def test_asking_again_for_what_is_replaced_changes_nothing(home: Home) -> None:
    await home.replace("a")
    before = (home.note("a"), len(home.calls), list(home.asked))
    assert await home.replace("a") == OK
    assert (home.note("a"), len(home.calls), home.asked) == before


# ------------------------------------------------------------------ let it finish


async def test_waits_for_the_light_to_go_off_again(hass: HomeAssistant, clock: Any) -> None:
    home = await home_with(hass, automation("a", delay=120))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)

    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")
    await asyncio.sleep(0.02)
    assert not task.done()
    assert home.asked == []
    assert home.lamp_calls == [("light.lamp_a", True)]

    await later(clock, 121)
    assert await task == OK
    assert home.lamp_calls == [("light.lamp_a", True), ("light.lamp_a", False)]
    assert home.asked == [home.ids["a"]]
    assert home.serving("a")


@pytest.mark.parametrize(("mode", "runs"), [("queued", 2), ("parallel", 2), ("restart", 1), ("single", 1)])
async def test_waits_for_every_run(hass: HomeAssistant, clock: Any, mode: str, runs: int) -> None:
    home = await home_with(hass, automation("a", delay=60, mode=mode))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    hass.bus.async_fire("go_a")
    await asyncio.sleep(0.02)
    assert home.running("a") == runs

    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")
    for passed in range(1, (runs if mode == "queued" else 1) + 1):
        assert not task.done(), passed
        await later(clock, 61)
    assert await task == OK
    assert home.lamp_calls[-1] == ("light.lamp_a", False)
    assert home.running("a") == 0


async def test_still_running_after_ten_minutes_is_taken_back(hass: HomeAssistant, clock: Any) -> None:
    home = await home_with(hass, automation("a", delay=900))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")

    await later(clock, 595)
    assert not task.done()
    await later(clock, 10)
    assert await task == no("still_running")
    assert home.state("a") == "on"
    assert home.asked == []
    assert home.phase("a") == "restored"
    assert home.told == [("failed", "a")]
    await later(clock, 310)
    assert home.lamp_calls[-1] == ("light.lamp_a", False)  # the run was not cut off


async def test_one_at_a_time_and_nobody_waits_behind_a_long_one(hass: HomeAssistant, clock: Any) -> None:
    home = await home_with(hass, automation("a", delay=60), automation("b"))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    first = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")

    assert await home.replace("b") == no("busy")
    assert await home.replace("a") == no("busy")
    assert home.state("b") == "on"
    await later(clock, 61)
    assert await first == OK
    assert await home.replace("b") == OK


@pytest.mark.parametrize("other", ["a", "b"])
async def test_two_people_at_once(home: Home, other: str) -> None:
    answers = await asyncio.gather(home.replace("a"), home.replace(other, user="second"))
    assert answers == [OK, no("busy")]
    assert home.asked == [home.ids["a"]]
    assert home.switching() == [("turn_off", home.entity("a"))]


# ------------------------------------------------------------------ changed or deleted


def changed(config: dict[str, Any]) -> dict[str, Any]:
    return {**config, "description": "edited"}


async def test_changed_or_deleted_between_seeing_and_saying_yes(home: Home) -> None:
    seen = home.seen("a")
    await home.reload([changed(home.automations[0]), home.automations[1]])
    assert await home.replace("a", seen=seen) == no("changed")

    seen = home.seen("b")
    await home.delete("b")
    assert await home.handover.async_replace(home.ids["b"], seen, PERSON) == no("gone")
    assert home.switching() == []
    assert home.handover.notes == {}


async def test_changed_while_it_finishes(hass: HomeAssistant) -> None:
    home = await home_with(hass, automation("a", delay=60))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")

    await home.reload([changed(home.automations[0])])
    assert await task == no("changed")
    assert home.state("a") == "on"
    assert home.asked == []


async def test_deleted_while_it_finishes(hass: HomeAssistant) -> None:
    home = await home_with(hass, automation("a", delay=60))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")

    await home.delete("a")
    assert await task == no("gone")
    assert home.note("a")["gone"]  # type: ignore[index]
    assert home.handover.lamps_given_back() == set()
    assert home.asked == []
    assert await home.restore("a") == no("gone")


async def test_what_comes_back_from_a_mended_configuration_is_switched_on(hass: HomeAssistant, clock: Any) -> None:
    home = await home_with(hass, automation("a", delay=60), automation("b"))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")
    both = list(home.automations)
    await home.reload(both[1:])
    assert await task == no("gone")

    await home.reload(both)
    await clock.on(seconds=10)
    await soon(hass, lambda: home.phase("a") == "restored")
    assert home.state("a") == "on"


async def test_changed_while_tars_takes_over(home: Home) -> None:
    async def meanwhile(finding: dict[str, Any]) -> bool:
        await home.reload([changed(home.automations[0]), home.automations[1]])
        return True

    home.answer = meanwhile
    assert await home.replace("a") == no("changed")
    assert home.state("a") == "on"
    assert not home.serving("a")


# ------------------------------------------------------------------ a step fails


@pytest.mark.parametrize("how", ["does nothing", "raises"])
async def test_switching_off_refused(home: Home, hass: HomeAssistant, how: str) -> None:
    tries: list[str] = []

    async def turn_off(call: ServiceCall) -> None:
        tries.append(call.data["entity_id"])
        if how == "raises":
            raise HomeAssistantError("no")

    hass.services.async_register("automation", "turn_off", turn_off)
    assert await home.replace("a") == no("refused")
    assert len(tries) == 3
    assert home.asked == []
    assert home.phase("a") == "restored"
    home.check_one_master("a")


async def test_second_attempt_is_enough(home: Home, hass: HomeAssistant) -> None:
    tries: list[str] = []

    async def turn_off(call: ServiceCall) -> None:
        tries.append(call.data["entity_id"])
        if len(tries) == 2:
            hass.states.async_set(call.data["entity_id"], "off")

    hass.services.async_register("automation", "turn_off", turn_off)
    assert await home.replace("a") == OK
    assert len(tries) == 2


@pytest.mark.parametrize("how", ["false", "raises", "cancelled", "not a bool"])
async def test_tars_cannot_take_over(home: Home, how: str) -> None:
    given_back: list[set[str]] = []

    async def answer(finding: dict[str, Any]) -> Any:
        given_back.append(home.handover.lamps_given_back())
        if how == "raises":
            raise RuntimeError("no")
        if how == "cancelled":
            raise asyncio.CancelledError
        return False if how == "false" else "yes"

    home.answer = answer
    assert await home.replace("a") == no("not_served")
    assert given_back == [set()]  # while it is asked, it may take them
    assert home.handover.lamps_given_back() == {"light.lamp_a"}
    assert home.phase("a") == "restored"
    assert home.told == [("failed", "a")]
    home.check_one_master("a")


async def test_lamps_are_left_alone_until_tars_is_asked(home: Home, hass: HomeAssistant) -> None:
    during: list[set[str]] = []

    async def turn_off(call: ServiceCall) -> None:
        during.append(home.handover.lamps_given_back())
        hass.states.async_set(call.data["entity_id"], "off")

    hass.services.async_register("automation", "turn_off", turn_off)
    await home.replace("a")
    assert during == [{"light.lamp_a"}]


@pytest.mark.parametrize("where", ["waiting", "serving", "backup"])
async def test_cancelled_by_the_caller(hass: HomeAssistant, settings: dict[str, Any], where: str) -> None:
    home = await home_with(hass, automation("a", delay=60 if where == "waiting" else 0))
    reached = asyncio.Event()

    async def hang(*_: Any) -> bool:
        reached.set()
        await asyncio.Event().wait()
        return True

    if where == "waiting":
        hass.bus.async_fire("go_a")
        await soon(hass, lambda: home.running("a") == 1)
    elif where == "serving":
        home.answer = hang
    else:
        await home.store.async_save(settings, 0)
        hass.services.async_register("backup", "create", hang)

    task = asyncio.create_task(home.replace("a"))
    if where == "waiting":
        await soon(hass, lambda: home.state("a") == "off")
    else:
        await reached.wait()
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()  # and once more, while it is taking back
    with pytest.raises(asyncio.CancelledError):
        await task

    assert home.state("a") == "on"
    assert not home.serving("a")
    assert home.phase("a") == "restored"
    home.answer = home.yes
    if where == "serving":
        assert await home.replace("a") == OK


async def test_disk_full_nothing_is_switched(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    async def full() -> None:
        raise OSError("disk full")

    monkeypatch.setattr(home.memory, "async_flush", full)
    assert await home.replace("a") == no("refused")
    assert home.switching() == []
    assert home.handover.notes == {}


def fill_the_disk(monkeypatch: pytest.MonkeyPatch, after: int = 0) -> None:
    """As Home Assistant behaves: a write that fails is only logged."""
    write = Store._async_write_data
    writes = 0

    async def full(store: Store[Any], data: dict[str, Any]) -> None:
        nonlocal writes
        if store.key == "tars.state":
            writes += 1
            if writes > after:
                raise WriteError("disk full")
        await write(store, data)

    monkeypatch.setattr(Store, "_async_write_data", full)


async def test_disk_full_without_an_error_is_noticed(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    fill_the_disk(monkeypatch)
    assert await home.replace("a") == no("refused")
    assert home.switching() == []


@pytest.mark.parametrize("after", [1, 2])
async def test_disk_full_half_way_is_taken_back(home: Home, monkeypatch: pytest.MonkeyPatch, after: int) -> None:
    fill_the_disk(monkeypatch, after)
    assert await home.replace("a") == no("refused")
    home.check_one_master("a")
    assert home.state("a") == "on"
    assert home.asked == ([] if after == 1 else [home.ids["a"]])


async def test_disk_full_does_not_close_the_way_back(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    await home.replace("a")
    fill_the_disk(monkeypatch)
    assert await home.restore("a") == OK
    home.check_one_master("a")


# ------------------------------------------------------------------ the backup


async def with_backup(hass: HomeAssistant, settings: dict[str, Any], *, fails: bool = False) -> tuple[Home, list[str]]:
    home = await home_with(hass)
    await home.store.async_save(settings, 0)
    made: list[str] = []

    async def create(call: ServiceCall) -> None:
        made.append(home.state("a"))
        if fails:
            raise HomeAssistantError("no space")

    hass.services.async_register("backup", "create", create)
    return home, made


async def test_backup_before_the_first_change(hass: HomeAssistant, settings: dict[str, Any], clock: Any) -> None:
    home, made = await with_backup(hass, settings)
    assert await home.replace("a") == OK
    assert made == ["on"]
    assert await home.replace("b") == OK
    assert len(made) == 1
    await clock.on(hours=2)
    await home.restore("a")
    assert await home.replace("a") == OK
    assert len(made) == 2


async def test_backup_that_fails_stops_it(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    home, _ = await with_backup(hass, settings, fails=True)
    assert await home.replace("a") == no("refused")
    assert home.switching() == []
    home.check_one_master("a")


async def test_backup_wanted_and_none_possible(home: Home, settings: dict[str, Any]) -> None:
    await home.store.async_save(settings, 0)
    assert await home.replace("a") == no("refused")
    assert home.switching() == []


# ------------------------------------------------------------------ restart


async def keep_on_disk(hass: HomeAssistant) -> None:
    registry = er.async_get(hass)
    await registry._store.async_save(registry._data_to_save())


async def power_cut(hass: HomeAssistant, to: Path, *, clean: bool) -> None:
    """What is on disk at this moment. A clean stop saves on and off, a crash does not."""
    await keep_on_disk(hass)
    if clean:
        await restore_state.async_get(hass).async_dump_states()
    shutil.copytree(Path(hass.config.config_dir, ".storage"), to / ".storage")


async def boot(folder: Path, before: Home) -> Home:
    """Home Assistant starts again on what is on disk, with the same configuration."""
    hass = HomeAssistant(str(folder))
    loader.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await async_load_base_functionality(hass)
    hass.auth = await auth_manager_from_config(hass, [], [])
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.set_state(CoreState.starting)
    home = Home(hass, before.automations)
    home.verdicts = before.verdicts
    await home.setup()
    await home.start()
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    return home


@pytest.fixture
async def booted() -> Any:
    homes: list[Home] = []
    yield homes
    for home in homes:
        await home.hass.async_stop(force=True)


# name: (which write of the journal, or None; where else; the replacement had succeeded)
CUTS = {
    "1 checked": False,
    "2 written down": False,
    "3 backup made": False,
    "4 waiting for it to finish": False,
    "5 switched off": False,
    "6 tars has taken over": False,
    "6 noted as done": True,
    "7 taking back, still off": False,
    "7 taking back, on again": False,
    "7 taken back": False,
}


@pytest.mark.parametrize("clean", [True, False], ids=["restart", "crash"])
@pytest.mark.parametrize("cut", CUTS)
async def test_restart_at_every_step(
    hass: HomeAssistant,
    clock: Any,
    settings: dict[str, Any],
    tmp_path_factory: pytest.TempPathFactory,
    booted: list[Home],
    monkeypatch: pytest.MonkeyPatch,
    cut: str,
    clean: bool,
) -> None:
    waiting = cut.startswith("4")
    home = await home_with(hass, automation("a", delay=60 if waiting else 0), automation("b"))
    await home.store.async_save(settings, 0)
    await keep_on_disk(hass)
    await restore_state.async_get(hass).async_dump_states()
    folder = tmp_path_factory.mktemp("after")
    done: list[str] = []

    async def here() -> None:
        if not done:
            done.append(cut)
            await power_cut(hass, folder, clean=clean)

    async def backup(call: ServiceCall) -> None:
        if cut.startswith("3"):
            await here()

    hass.services.async_register("backup", "create", backup)

    writes = 0
    flush = home.memory.async_flush

    async def counting() -> None:
        nonlocal writes
        await flush()
        writes += 1
        wanted = {
            "2 written down": 1,
            "5 switched off": 2,
            "6 noted as done": 3,
            "7 taking back, still off": 3,
            "7 taken back": 4,
        }
        if wanted.get(cut) == writes:
            await here()

    monkeypatch.setattr(home.memory, "async_flush", counting)

    async def answer(finding: dict[str, Any]) -> bool:
        if cut.startswith("6 tars"):
            await here()
        return not cut.startswith("7")

    home.answer = answer
    if cut.startswith("7 taking back, on again"):
        remember = home.handover._remember_states
        calls = 0

        async def after_turning_on() -> None:
            nonlocal calls
            calls += 1
            await here()
            await remember()

        monkeypatch.setattr(home.handover, "_remember_states", after_turning_on)
    if cut.startswith("1"):
        await here()
    if waiting:
        hass.bus.async_fire("go_a")
        await soon(hass, lambda: home.running("a") == 1)

    task = asyncio.create_task(home.replace("a"))
    if waiting:
        await soon(hass, lambda: home.state("a") == "off")
        await asyncio.sleep(0.02)
        await here()
        await later(clock, 61)
    await task
    assert done, "the moment was never reached"

    after = await boot(folder, home)
    booted.append(after)
    assert after.state("b") == "on"
    if CUTS[cut]:
        assert (after.state("a"), after.phase("a")) == ("off", "done")
        assert after.serving("a")
    else:
        assert after.state("a") == "on"
        assert after.phase("a") in (None, "restored")
        assert not after.serving("a")
        assert after.asked == []  # taken back, not continued
    after.check_one_master("a")


async def replaced_then_restarted(
    hass: HomeAssistant,
    folders: pytest.TempPathFactory,
    booted: list[Home],
    config: dict[str, Any],
    *,
    clean: bool = True,
    before_boot: Callable[[Home], Awaitable[None]] | None = None,
) -> Home:
    home = await home_with(hass, config, automation("b"))
    await keep_on_disk(hass)
    await restore_state.async_get(hass).async_dump_states()
    assert await home.replace("a") == OK
    if before_boot:
        await before_boot(home)
    folder = folders.mktemp("after")
    await power_cut(hass, folder, clean=clean)
    after = await boot(folder, home)
    booted.append(after)
    return after


@pytest.mark.parametrize("clean", [True, False], ids=["restart", "crash"])
@pytest.mark.parametrize("initial", [True, None], ids=["initial_state", "plain"])
async def test_after_a_restart_it_is_off_again(
    hass: HomeAssistant, tmp_path_factory: pytest.TempPathFactory, booted: list[Home], initial: bool, clean: bool
) -> None:
    config = automation("a", initial_state=True) if initial else automation("a")
    after = await replaced_then_restarted(hass, tmp_path_factory, booted, config, clean=clean)
    assert (after.state("a"), after.phase("a"), after.state("b")) == ("off", "done", "on")
    assert after.serving("a")
    assert after.told == []


async def test_a_crash_right_after_bringing_back(
    hass: HomeAssistant, tmp_path_factory: pytest.TempPathFactory, booted: list[Home]
) -> None:
    async def restore(home: Home) -> None:
        await restore_state.async_get(hass).async_dump_states()  # the one Home Assistant does now and then
        assert await home.restore("a") == OK

    after = await replaced_then_restarted(
        hass, tmp_path_factory, booted, automation("a"), clean=False, before_boot=restore
    )
    assert after.state("a") == "on"
    after.check_one_master("a")


async def test_changed_while_it_was_down_stays_on(
    hass: HomeAssistant, tmp_path_factory: pytest.TempPathFactory, booted: list[Home]
) -> None:
    async def edit(home: Home) -> None:
        home.automations = [changed(home.automations[0]), home.automations[1]]

    config = automation("a", initial_state=True)
    after = await replaced_then_restarted(hass, tmp_path_factory, booted, config, before_boot=edit)
    assert after.state("a") == "on"
    assert after.told == [("changed", "a")]
    assert after.note("a")["changed"] == after.seen("a")  # type: ignore[index]
    after.check_one_master("a")
    assert await after.restore("a") == no("changed")


async def test_switched_on_by_a_person_stays_on_after_a_restart(
    hass: HomeAssistant, tmp_path_factory: pytest.TempPathFactory, booted: list[Home]
) -> None:
    async def person(home: Home) -> None:
        await home.person("turn_on", "a")

    config = automation("a", initial_state=True)
    after = await replaced_then_restarted(hass, tmp_path_factory, booted, config, before_boot=person)
    assert after.state("a") == "on"
    assert after.told == []  # told once, before the restart
    after.check_one_master("a")


async def test_a_reload_of_tars_does_not_fight(home: Home, hass: HomeAssistant) -> None:
    await home.replace("a")
    await home.handover.async_stop()
    await home.person("turn_on", "a")
    await home.start()
    assert home.state("a") == "on"
    assert ("back_on", "a") in home.told
    home.check_one_master("a")


async def test_nothing_happens_before_home_assistant_has_started(home: Home, hass: HomeAssistant) -> None:
    await home.handover.async_stop()
    hass.set_state(CoreState.starting)
    await home.start()
    assert await home.replace("a") == no("busy")
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert await home.replace("a") == OK


# ------------------------------------------------------------------ switched on again


async def test_a_person_switches_it_on_again(home: Home, clock: Any) -> None:
    await home.replace("a")
    calls = len(home.calls)
    await home.person("turn_on", "a")
    await home.person("turn_off", "a")
    await home.person("turn_on", "a")
    await clock.on(seconds=30)

    assert home.state("a") == "on"
    assert home.told == [("replaced", "a"), ("back_on", "a")]
    assert home.handover.lamps_given_back() == {"light.lamp_a"}
    assert len(home.calls) == calls + 3  # nothing but the person's own
    assert home.phase("a") == "done"

    assert await home.replace("a") == OK  # the person says which of the two it should be
    assert home.serving("a")


async def test_another_automation_switches_it_on_again(hass: HomeAssistant, clock: Any) -> None:
    waker = automation("b")
    home = await home_with(hass, automation("a"), waker)
    waker["actions"] = [{"action": "automation.turn_on", "target": {"entity_id": home.entity("a")}}]
    await home.reload([home.automations[0], changed(waker)])
    await home.replace("a")
    hass.bus.async_fire("go_b")
    await soon(hass, lambda: home.state("a") == "on")
    await clock.on(seconds=10)
    assert ("back_on", "a") in home.told
    home.check_one_master("a")
    assert home.state("a") == "on"


@pytest.mark.parametrize("where", ["waiting", "serving"])
async def test_switched_on_while_it_is_being_replaced(hass: HomeAssistant, where: str) -> None:
    home = await home_with(hass, automation("a", delay=60 if where == "waiting" else 0))

    async def meanwhile(finding: dict[str, Any]) -> bool:
        await home.person("turn_on", "a")
        await asyncio.sleep(10)
        return True

    if where == "waiting":
        hass.bus.async_fire("go_a")
        await soon(hass, lambda: home.running("a") == 1)
    else:
        home.answer = meanwhile
    task = asyncio.create_task(home.replace("a"))
    if where == "waiting":
        await soon(hass, lambda: home.state("a") == "off")
        await home.person("turn_on", "a")

    assert await task == no("changed")
    assert home.state("a") == "on"
    assert home.told == [("back_on", "a")]
    home.check_one_master("a")


# ------------------------------------------------------------------ Hue app and other switches


async def test_a_switch_of_the_hue_app(home: Home, hass: HomeAssistant, clock: Any) -> None:
    entity_id = await home.add_hue_switch("hue")
    assert await home.replace("hue") == OK
    assert hass.states.get(entity_id).state == "off"  # type: ignore[union-attr]
    assert "stop_actions" not in home.calls[0][2]
    home.check_one_master("hue")

    hass.states.async_set(entity_id, "unavailable")
    await clock.on(seconds=10)
    hass.states.async_set(entity_id, "on")  # switched in the Hue app while it could not be reached
    await clock.on(seconds=10)
    assert ("back_on", "hue") in home.told
    home.check_one_master("hue")


async def test_hue_bridge_not_reachable(home: Home, hass: HomeAssistant) -> None:
    await home.add_hue_switch("hue", state="unavailable")
    assert await home.replace("hue") == no("refused")
    assert home.handover.notes == {}
    assert home.switching() == []


async def test_hue_bridge_goes_away_while_switching(home: Home, hass: HomeAssistant, clock: Any) -> None:
    entity_id = await home.add_hue_switch("hue")

    async def turn_off(call: ServiceCall) -> None:
        hass.states.async_set(entity_id, "unavailable")

    hass.services.async_register("switch", "turn_off", turn_off)
    assert await home.replace("hue") == no("refused")
    assert home.phase("hue") == "restoring"  # not done yet: the old one is not known to be on
    assert not home.serving("hue")
    assert ("failed", "hue") in home.told

    hass.states.async_set(entity_id, "off")
    await clock.on(seconds=10)
    assert hass.states.get(entity_id).state == "on"  # type: ignore[union-attr]
    assert home.phase("hue") == "restored"


@pytest.mark.parametrize(("then", "problem"), [(["unavailable"], "refused"), (["unavailable", "on"], "changed")])
async def test_hue_switch_lost_while_tars_takes_over(
    home: Home, hass: HomeAssistant, then: list[str], problem: str
) -> None:
    entity_id = await home.add_hue_switch("hue")

    async def meanwhile(finding: dict[str, Any]) -> bool:
        for value in then:
            hass.states.async_set(entity_id, value)
        return True

    home.answer = meanwhile
    assert await home.replace("hue") == no(problem)
    assert not home.serving("hue")
    assert home.phase("hue") == ("restored" if then[-1] == "on" else "restoring")


async def test_the_way_back_is_tried_again(home: Home, hass: HomeAssistant, clock: Any) -> None:
    entity_id = await home.add_hue_switch("hue")
    await home.replace("hue")
    works = False

    async def turn_on(call: ServiceCall) -> None:
        if works:
            hass.states.async_set(entity_id, "on")

    hass.services.async_register("switch", "turn_on", turn_on)
    assert await home.restore("hue") == no("refused")
    works = True
    await clock.on(minutes=6)
    await soon(hass, lambda: home.told[-1] == ("restored", "hue"))
    assert hass.states.get(entity_id).state == "on"  # type: ignore[union-attr]


# ------------------------------------------------------------------ the way back


async def test_restore_one(home: Home) -> None:
    await home.replace("a")
    await home.replace("b")
    assert await home.restore("a") == OK
    assert (home.state("a"), home.state("b")) == ("on", "off")
    assert home.phase("a") == "restored"
    assert home.handover.lamps_given_back() == {"light.lamp_a"}
    assert home.told[-1] == ("restored", "a")
    assert await home.restore("a") == OK
    assert await home.handover.async_restore("nothing") == no("gone")


async def test_restore_touches_only_what_tars_switched_off(home: Home) -> None:
    await home.person("turn_off", "b")
    await home.replace("a")
    assert await home.handover.async_restore_all() == {home.ids["a"]: OK}
    assert (home.state("a"), home.state("b")) == ("on", "off")


async def test_restore_all_with_changed_and_deleted_ones(hass: HomeAssistant, clock: Any) -> None:
    home = await home_with(hass, automation("a"), automation("b"), automation("c"))
    for key in "abc":
        await home.replace(key)
    await home.reload([home.automations[0], changed(home.automations[1]), home.automations[2]])
    await home.delete("c")
    await clock.on(seconds=10)
    assert {("changed", "b"), ("changed", "c")} <= set(home.told)

    answers = await home.handover.async_restore_all()
    assert answers == {home.ids["a"]: OK, home.ids["b"]: no("changed"), home.ids["c"]: no("gone")}
    assert (home.state("a"), home.state("b")) == ("on", "off")


async def test_restore_while_it_is_being_replaced(hass: HomeAssistant) -> None:
    home = await home_with(hass, automation("a", delay=60), automation("b"))
    await home.replace("b")
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")

    answers = await home.handover.async_restore_all()
    assert await task == no("changed")
    assert answers == {home.ids["b"]: OK}
    assert (home.state("a"), home.state("b")) == ("on", "on")
    assert home.asked == [home.ids["b"]]


async def test_no_replacement_while_everything_comes_back(home: Home) -> None:
    await home.replace("a")
    answers = await asyncio.gather(home.handover.async_restore_all(), home.replace("b"))
    assert answers[1] == no("busy")
    assert (home.state("a"), home.state("b")) == ("on", "on")


async def test_renamed_entity(home: Home, hass: HomeAssistant, clock: Any) -> None:
    await home.replace("a")
    er.async_get(hass).async_update_entity(home.entity("a"), new_entity_id="automation.new_name")
    await clock.on(seconds=10)
    assert home.entity("a") == "automation.new_name"
    assert home.note("a")["entity_id"] == "automation.new_name"  # type: ignore[index]
    assert home.state("a") == "off"
    assert home.told == [("replaced", "a")]
    assert await home.restore("a") == OK
    assert home.state("a") == "on"


async def test_renamed_while_tars_was_not_loaded(home: Home, hass: HomeAssistant) -> None:
    await home.replace("a")
    await home.handover.async_stop()
    er.async_get(hass).async_update_entity(home.entity("a"), new_entity_id="automation.new_name")
    await hass.async_block_till_done()
    await home.start()
    assert home.state("a") == "off"
    assert await home.restore("a") == OK
    assert home.state("a") == "on"


async def test_bringing_back_without_having_started(home: Home, hass: HomeAssistant) -> None:
    """As when TARS is removed after it was unloaded."""
    await home.replace("a")
    await home.handover.async_stop()
    await home.memory.async_flush()
    memory = Memory(hass)
    await memory.async_load()
    after = Handover(hass, home.store, memory, home.read, home.serve, home.tell)
    assert await after.async_restore_all() == {home.ids["a"]: OK}
    assert home.state("a") == "on"


# ------------------------------------------------------------------ reload and new ones


async def test_reload_that_changes_nothing(home: Home, clock: Any) -> None:
    await home.replace("a")
    await home.reload(list(home.automations))
    await clock.on(seconds=10)
    assert home.state("a") == "off"
    assert home.told == [("replaced", "a")]


async def test_somebody_changes_it(home: Home, clock: Any) -> None:
    await home.replace("a")
    await home.reload([changed(home.automations[0]), home.automations[1]])
    await clock.on(seconds=10)
    await home.reload(list(home.automations))
    await clock.on(seconds=10)
    assert home.told == [("replaced", "a"), ("changed", "a")]
    assert home.state("a") == "off"  # TARS switches nothing without a yes


@pytest.mark.parametrize("verdict", ["safety", "hand", None])
async def test_what_has_become_something_else_comes_back(home: Home, clock: Any, verdict: str | None) -> None:
    """Somebody builds an alarm into it, or it has nothing to do with light any more: never off because of TARS."""
    await home.replace("a")
    if verdict:
        home.verdicts["a"] = verdict
    else:
        read = home.handover._read
        home.handover._read = lambda: [each for each in read() if each["id"] != home.ids["a"]]
    await home.reload([changed(home.automations[0]), home.automations[1]])
    await clock.on(seconds=10)
    for _ in range(200):  # writing it down happens on another thread, which takes real time
        if home.phase("a") == "restored":
            break
        await asyncio.sleep(0.01)
    assert home.state("a") == "on"
    assert home.phase("a") == "restored"
    assert home.told == [("replaced", "a"), ("needed", "a")]


async def test_a_new_automation_is_mentioned_once(home: Home, clock: Any) -> None:
    await home.reload([*home.automations, automation("new")])
    await clock.on(seconds=10)
    await home.reload(list(home.automations))
    await clock.on(seconds=10)
    assert home.told == [("new", "new")]
    assert home.switching() == []


async def test_stopping_changes_nothing(home: Home, clock: Any) -> None:
    await home.replace("a")
    calls, told = len(home.calls), list(home.told)
    await home.handover.async_stop()
    await home.person("turn_on", "a")
    await clock.on(minutes=10)
    assert len(home.calls) == calls + 1
    assert home.told == told


async def test_stopped_in_the_middle(hass: HomeAssistant) -> None:
    home = await home_with(hass, automation("a", delay=60))
    hass.bus.async_fire("go_a")
    await soon(hass, lambda: home.running("a") == 1)
    task = asyncio.create_task(home.replace("a"))
    await soon(hass, lambda: home.state("a") == "off")
    await home.handover.async_stop()
    assert await task == no("busy")
    home.check_one_master("a")


async def test_no_names_in_the_log(home: Home, hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.tars")

    async def answer(finding: dict[str, Any]) -> bool:
        raise RuntimeError(finding["name"])

    home.answer = answer
    await home.replace("a")
    home.answer = home.yes
    await home.replace("a")
    await home.restore("a")
    mine = [r.getMessage() for r in caplog.records if r.name == switch.__name__]
    assert mine
    assert not [line for line in mine if "Case" in line or "case_a" in line or "lamp" in line]


# ------------------------------------------------------------------ thousands of sequences


class World:
    """A small Home Assistant of switches, so that thousands of sequences run in seconds.

    It keeps its own account of what each person wanted and checks the promises after every event.
    """

    KEYS = ("a", "b", "c")

    def __init__(self, hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, dice: random.Random) -> None:
        self.hass, self.monkeypatch, self.dice = hass, monkeypatch, dice
        self.disk: dict[str, Any] = {}
        self.ids = {key: f"switch.auto_{key}" for key in self.KEYS}
        self.full = False

        async def write(store: Store[Any], data: dict[str, Any]) -> None:
            if self.full:
                raise WriteError("disk full")
            if "data_func" in data:
                data["data"] = data.pop("data_func")()
            self.disk[store.key] = json.dumps(data["data"])

        async def read(store: Store[Any]) -> Any:
            if store._data is not None:
                return store._data["data"]
            return json.loads(self.disk[store.key]) if store.key in self.disk else None

        async def no_dump(data: Any) -> None:
            return None

        monkeypatch.setattr(Store, "_async_write_data", write)
        monkeypatch.setattr(Store, "async_load", read)
        monkeypatch.setattr(restore_state.RestoreStateData, "async_dump_states", no_dump)
        for service in ("turn_on", "turn_off"):
            hass.services.async_register("switch", service, self._turn)

    async def fresh(self) -> None:
        """A home nobody has decided anything about yet."""
        self.disk.clear()
        self.full = False
        self.marks = dict.fromkeys(self.KEYS, "v1")
        self.verdicts = {key: self.dice.choice(["clash", "clash", "more", "unsure", "safety", "hand"]) for key in "abc"}
        self.returns = {key: self.dice.random() < 0.3 for key in self.KEYS}
        self.deaf: set[str] = set()
        self.answer: str = "yes"
        self.meanwhile: str | None = None
        self.told: list[tuple[str, str]] = []
        self.log: list[str] = []
        self.said_yes: set[str] = set()
        self.last: dict[str, str] = {}  # what a switch was before it could not be reached
        self.decided_by_person: set[str] = set()
        self.cut: int | None = None
        self.snapshot: tuple[dict[str, Any], dict[str, str]] | None = None
        for key in self.KEYS:
            self.hass.states.async_set(self.ids[key], "on")
        await self.boot(restart=True)

    async def boot(self, *, restart: bool) -> None:
        if restart:
            self.hass.data.pop(switch._RAN_BEFORE, None)
        self.memory, store = Memory(self.hass), SettingsStore(self.hass)
        await self.memory.async_load()
        self.handover = Handover(self.hass, store, self.memory, self.read, self.serve, self.tell)
        await self.handover.async_start()

    def read(self) -> list[dict[str, Any]]:
        return [
            {
                "id": self.ids[key],
                "entity_id": self.ids[key],
                "name": key,
                "verdict": "off"
                if self.value(key) == "off" and self.verdicts[key] not in ("safety", "hand")
                else self.verdicts[key],
                "lamps": [f"light.{key}"],
                "fingerprint": self.marks[key],
                "enabled": self.value(key) == "on",
                "returns": self.returns[key],
            }
            for key in self.KEYS
            if self.hass.states.get(self.ids[key])
        ]

    def value(self, key: str) -> str | None:
        state = self.hass.states.get(self.ids[key])
        return state.state if state else None

    def key(self, entity_id: str) -> str:
        return entity_id.rsplit("_", 1)[1]

    async def _turn(self, call: ServiceCall) -> None:
        entity_id, key = call.data["entity_id"], self.key(call.data["entity_id"])
        if call.service == "turn_off":
            # never a change without a yes, never more than the one that was confirmed
            assert key in self.said_yes, f"switched off without a yes: {key} {self.log}"
            assert self.verdicts[key] not in ("safety", "hand"), f"switched off what stays on: {self.log}"
        else:
            assert key in self.said_yes, f"switched on what TARS never switched off: {key} {self.log}"
        self.log.append(f"  {call.service} {key}")
        self.may_cut()
        if key not in self.deaf and self.value(key) not in (None, "unavailable"):
            self.hass.states.async_set(entity_id, "on" if call.service == "turn_on" else "off")
        self.may_cut()

    def may_cut(self) -> None:
        """Remember the world at this moment, to go back to it as after a power cut."""
        if self.cut is None:
            return
        self.cut -= 1
        if self.cut < 0:
            states = {key: self.value(key) for key in self.KEYS if self.value(key)}
            self.snapshot, self.cut = (dict(self.disk), states), None  # type: ignore[assignment]

    async def serve(self, finding: dict[str, Any]) -> bool:
        key = self.key(finding["entity_id"])
        assert self.value(key) == "off", f"asked to take over while the old one is on: {self.log}"
        self.may_cut()
        if self.meanwhile:
            happening, self.meanwhile = self.meanwhile, None
            await self.happen(happening, key)
        if self.answer == "raises":
            raise RuntimeError("no")
        return self.answer == "yes"

    def tell(self, event: str, data: dict[str, Any]) -> None:
        self.log.append(f"  told {event} {self.key(data['id'])}")
        self.told.append((event, self.key(data["id"])))

    async def happen(self, what: str, key: str) -> None:
        """Something in the home, not done by TARS."""
        self.log.append(f"{what} {key}")
        entity_id, value = self.ids[key], self.value(key)
        match what:
            case "person on" | "person off" if value in ("on", "off"):
                self.hass.states.async_set(entity_id, what.removeprefix("person "))
                self.decided_by_person.add(key)
            case "unreachable" if value in ("on", "off"):
                self.last[key] = value
                self.hass.states.async_set(entity_id, "unavailable")
            case "reachable" if value == "unavailable":
                self.hass.states.async_set(entity_id, self.dice.choice(["on", "off"]))
                self.decided_by_person.add(key)
            case "edit" if value is not None:
                self.marks[key] = f"v{self.dice.randrange(3)}"
            case "delete" if value is not None:
                self.hass.states.async_remove(entity_id)
            case "deaf":
                self.deaf ^= {key}

    async def unload(self, *, power_cut: bool = False) -> None:
        """As TARS is unloaded. After a power cut nothing that was still waiting to be written gets to the disk."""
        await self.handover.async_stop()
        if power_cut:
            self.memory._store._async_cleanup_delay_listener()
            self.memory._store._async_cleanup_final_write_listener()
        else:
            await self.memory.async_flush()

    async def settle(self) -> None:
        await self.handover._compare(restarted=False)

    async def event(self) -> None:
        dice, key = self.dice, self.dice.choice(self.KEYS)
        what = dice.choices(
            ["replace", "restore", "restore all", "person on", "person off", "unreachable", "reachable", "edit",
             "delete", "deaf", "reload tars", "restart", "power cut", "disk"],
            weights=[30, 10, 4, 8, 5, 4, 6, 5, 2, 4, 3, 7, 8, 3],
        )[0]  # fmt: skip
        if what == "replace":
            self.answer = dice.choice(["yes", "yes", "yes", "no", "raises"])
            self.meanwhile = (
                dice.choice(["person on", "edit", "delete", "unreachable"]) if dice.random() < 0.15 else None
            )
            seen = self.marks[key] if dice.random() < 0.85 else "stale"
            user = PERSON if dice.random() < 0.9 else ""
            self.log.append(f"replace {key} {self.answer} meanwhile={self.meanwhile} seen={seen} user={bool(user)}")
            before = {k: self.value(k) for k in self.KEYS}
            asked_for = bool(user) and seen == self.marks[key] and self.verdicts[key] not in ("safety", "hand")
            if asked_for:
                self.said_yes.add(key)
            answer = await self.handover.async_replace(self.ids[key], seen, user)
            self.log.append(f"  -> {answer}")
            assert asked_for or not answer["ok"], self.log
            if answer["ok"] and self.value(key) == "off":
                self.decided_by_person.discard(key)
            for other in self.KEYS:
                if other != key:
                    assert self.value(other) == before[other], self.log
        elif what == "restore":
            self.log.append(f"restore {key}")
            self.answered({self.ids[key]: await self.handover.async_restore(self.ids[key])})
        elif what == "restore all":
            self.log.append("restore all")
            self.answered(await self.handover.async_restore_all())
        elif what == "reload tars":
            self.log.append(what)
            await self.unload()
            await self.boot(restart=False)
        elif what == "restart":
            self.log.append(what)
            states = {k: self.value(k) for k in self.KEYS if self.value(k)}
            await self.unload()
            await self.restart(states)  # type: ignore[arg-type]
        elif what == "power cut":
            # the next time something is switched or asked, the state of that moment is what survives
            self.cut = dice.randrange(4)
            self.log.append(f"power cut after {self.cut}")
        elif what == "disk":
            self.full = not self.full
            self.log.append(f"disk full={self.full}")
        else:
            await self.happen(what, key)
        if self.snapshot:
            disk, states = self.snapshot
            self.snapshot = None
            self.log.append(f"  back to the cut: {states}")
            await self.unload(power_cut=True)
            self.disk.clear()
            self.disk.update(disk)
            await self.restart(states)

    def answered(self, answers: dict[str, dict[str, Any]]) -> None:
        """A problem in the answer is told to the person who asked."""
        self.log.append(f"  -> {answers}")
        self.told += [("failed", self.key(i)) for i, answer in answers.items() if not answer["ok"]]

    async def restart(self, states: dict[str, str]) -> None:
        self.full = False
        for key in self.KEYS:
            if key not in states:
                self.hass.states.async_remove(self.ids[key])
                continue
            # an automation with initial_state is on again
            value = "on" if self.returns[key] and states[key] == "off" else states[key]
            self.hass.states.async_set(self.ids[key], value)
        await self.boot(restart=True)

    def check(self) -> None:
        notes, back = self.handover.notes, self.handover.lamps_given_back()
        for key in self.KEYS:
            entity_id, lamp, value = self.ids[key], f"light.{key}", self.value(key)
            note = notes.get(entity_id)
            serving = note is not None and note["phase"] == "done" and lamp not in back
            assert not (serving and value == "on"), f"two masters for {key}: {self.log}"
            assert note is None or note["phase"] in ("done", "restoring", "restored"), self.log
            if value != "off" or serving or key in self.decided_by_person:
                continue
            # off and TARS does not serve: only if somebody was told, or it can't be switched back right now
            told = any(k == key and e in ("failed", "back_on", "changed") for e, k in self.told)
            assert told, f"nobody switches {key} and nobody knows: {note} {self.log}"

    async def all_back(self) -> None:
        """Everything works again and TARS gives everything back."""
        self.full, self.deaf = False, set()
        for key in self.KEYS:
            if self.value(key) == "unavailable":
                self.hass.states.async_set(self.ids[key], self.last[key])
        await self.settle()
        self.log.append("at the end: restore all")
        answers = await self.handover.async_restore_all()
        for key in self.KEYS:
            answer = answers.get(self.ids[key])
            if self.value(key) is None or key in self.decided_by_person:
                continue
            if answer and answer["problem"] == "changed":
                continue  # named, and left as it is
            assert self.value(key) == "on", f"{key} is not as before: {answer} {self.log}"
        assert not [n for n in self.handover.notes.values() if n["phase"] in ("switching", "serving")]


async def test_thousands_of_sequences(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(switch, "ATTEMPTS", 2)
    monkeypatch.setattr(switch, "RETRY", 100_000.0)
    logging.getLogger(switch.__name__).setLevel(logging.ERROR)
    dice = random.Random(20260610)
    world = World(hass, monkeypatch, dice)
    seen: dict[str, int] = {}
    for _ in range(10000):
        await world.fresh()
        for _ in range(dice.randrange(3, 14)):
            await world.event()
            await world.settle()
            world.check()
        for event, _key in world.told:
            seen[event] = seen.get(event, 0) + 1
        await world.all_back()
        await world.unload(power_cut=True)
    # the sequences really got everywhere
    assert min(seen.get(e, 0) for e in ("replaced", "failed", "changed", "back_on", "restored")) > 100, seen
    logging.getLogger(switch.__name__).setLevel(logging.NOTSET)
