"""The look into the past, with the real recorder on a file and real automations and scripts, so that the contexts
are the ones Home Assistant makes itself. The clock is the real one: the recorder writes in a thread of its own.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from pace import SLOWER

pytest.importorskip("homeassistant")
pytest.importorskip("sqlalchemy")

from homeassistant import loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import EVENT_HOMEASSISTANT_START
from homeassistant.core import Context, CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import async_initialize_recorder, get_instance
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.tars.layers.automatic import AutomaticLayer
from custom_components.tars.takeover import past
from custom_components.tars.takeover.find import async_find

LAMPS = ("desk", "shelf", "porch")


class Lamp(LightEntity):
    _attr_should_poll = False
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, key: str, *, on: bool = False, registered: bool = True) -> None:
        self.entity_id = f"light.{key}"
        self._attr_name = key.replace("_", " ").capitalize()
        self._attr_unique_id = key if registered else None
        self._attr_is_on = on
        self._attr_brightness = 100

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self._attr_brightness = kwargs.get("brightness", self._attr_brightness)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()

    def report(self, *, on: bool | None = None, brightness: int | None = None, available: bool = True) -> None:
        """The lamp says something by itself, or a wall switch changed it: a context that leads to nobody."""
        self.async_set_context(Context())
        self._attr_available = available
        self._attr_is_on = self._attr_is_on if on is None else on
        self._attr_brightness = brightness or self._attr_brightness
        self.async_write_ha_state()


def step(service: str, target: str, **data: Any) -> dict[str, Any]:
    return {"action": service, "target": {"entity_id": target}, **({"data": data} if data else {})}


def on(lamp: str, **data: Any) -> dict[str, Any]:
    return step("light.turn_on", f"light.{lamp}", **data)


def off(lamp: str) -> dict[str, Any]:
    return step("light.turn_off", f"light.{lamp}")


def run(script: str) -> dict[str, Any]:
    return {"action": f"script.{script}"}


def automation(key: str, *actions: dict[str, Any], trigger: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": key,
        "alias": key.replace("_", " ").capitalize(),
        "triggers": [trigger or {"trigger": "event", "event_type": f"go_{key}"}],
        "actions": list(actions),
    }


class House:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.robin = ""
        self.database = folder / "history.db"
        self.hass: HomeAssistant
        self.lamps: dict[str, Lamp] = {}

    async def start(
        self,
        automations: list[dict[str, Any]] | None = None,
        scripts: dict[str, list[dict[str, Any]]] | None = None,
        *,
        lamps: tuple[str, ...] = LAMPS,
        lit: tuple[str, ...] = (),
        unregistered: tuple[str, ...] = (),
        recorder: dict[str, Any] | None = None,
        record: bool = True,
        groups: dict[str, list[str]] | None = None,
    ) -> HomeAssistant:
        hass = self.hass = HomeAssistant(str(self.folder))
        loader.async_setup(hass)
        hass.config_entries = ConfigEntries(hass, {})
        async_initialize_recorder(hass)
        await async_load_base_functionality(hass)
        hass.auth = await auth_manager_from_config(hass, [], [])
        self.robin = (await hass.auth.async_create_user("Robin", group_ids=["system-admin"])).id
        await hass.config.async_set_time_zone("Europe/Berlin")
        hass.set_state(CoreState.running)
        if record:
            config = {"db_url": f"sqlite:///{self.database}", "commit_interval": 0, **(recorder or {})}
            assert await async_setup_component(hass, "recorder", {"recorder": config})
            await get_instance(hass).async_recorder_ready.wait()
        # brings back what the registry knows as unavailable, as after any restart
        hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
        await hass.async_block_till_done()
        platforms = [{"platform": "group", "name": name, "entities": of} for name, of in (groups or {}).items()]
        assert await async_setup_component(hass, "light", {"light": platforms})
        self.lamps = {key: Lamp(key, on=key in lit) for key in lamps}
        self.lamps |= {key: Lamp(key, registered=False) for key in unregistered}
        await hass.data["light"].async_add_entities(self.lamps.values())
        sequences = {key: {"sequence": sequence} for key, sequence in (scripts or {}).items()}
        assert await async_setup_component(hass, "script", {"script": sequences})
        assert await async_setup_component(hass, "automation", {"automation": automations or []})
        await self.settle()
        return hass

    async def settle(self) -> None:
        """Until everything that happened is in the database."""
        await self.hass.async_block_till_done()
        if "recorder" in self.hass.config.components:
            await get_instance(self.hass).async_block_till_done()

    async def stop(self) -> None:
        await self.hass.async_stop(force=True)

    async def fire(self, key: str) -> None:
        self.hass.bus.async_fire(f"go_{key}")
        await self.settle()

    async def call(self, service: str, target: str, *, signed_in: bool = True, **data: Any) -> Context:
        domain, name = service.split(".")
        context = Context(user_id=self.robin if signed_in else None)
        await self.hass.services.async_call(domain, name, {"entity_id": target, **data}, blocking=True, context=context)
        await self.settle()
        return context

    async def report(self, lamp: str, **what: Any) -> None:
        self.lamps[lamp].report(**what)
        await self.settle()

    async def past(self, *lamps: str) -> list[dict[str, Any]] | None:
        await self.settle()
        return await past.async_past(self.hass, [f"light.{key}" for key in lamps or LAMPS])

    async def seen(self, *lamps: str) -> list[tuple[str, str | None, bool, bool]]:
        found = await self.past(*lamps)
        assert found is not None
        return [(e["lamp"].removeprefix("light."), e["by"], e["on"], e["user"]) for e in found]

    def sql(self, statement: str, *values: Any) -> None:
        with sqlite3.connect(self.database) as connection:
            connection.execute(statement, values)
        connection.close()


@pytest_asyncio.fixture
async def house(tmp_path: Path) -> AsyncGenerator[House]:
    home = House(tmp_path)
    yield home
    if hasattr(home, "hass") and home.hass.state is not CoreState.stopped:
        await home.stop()


def complaints(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == past.__name__ and r.levelno >= logging.WARNING]


# ------------------------------------------------------------------ who it was


async def test_automation_and_the_form_of_an_entry(house: House) -> None:
    await house.start([automation("evening", on("desk"), off("desk"))])
    before = dt_util.utcnow()
    await house.fire("evening")

    found = await house.past()

    assert found is not None
    assert [(e["lamp"], e["by"], e["on"], e["user"]) for e in found] == [
        ("light.desk", "automation.evening", True, False),
        ("light.desk", "automation.evening", False, False),
    ]
    assert all(set(e) == {"lamp", "by", "at", "on", "user"} for e in found)
    moments = [dt_util.parse_datetime(e["at"]) for e in found]
    # Berlin is set, the times are UTC all the same, oldest first
    assert all(e["at"].endswith("+00:00") for e in found)
    assert before - timedelta(seconds=1) <= moments[0] <= moments[1] <= dt_util.utcnow()


async def test_scripts_are_followed_to_the_automation_or_the_outermost_one(house: House) -> None:
    await house.start(
        [automation("through", run("inner")), automation("deep", run("outer"))],
        {"inner": [on("desk")], "outer": [run("middle")], "middle": [run("last")], "last": [on("shelf")]},
    )
    await house.fire("through")
    await house.fire("deep")
    await house.call("script.turn_on", "script.outer")  # already on, nothing changes
    await house.call("light.turn_off", "light.shelf")
    await house.call("script.turn_on", "script.outer")

    assert await house.seen() == [
        ("desk", "automation.through", True, False),
        ("shelf", "automation.deep", True, False),
        ("shelf", None, False, True),
        ("shelf", "script.outer", True, True),
    ]


async def test_person_directly_and_through_a_script_nobody_signed_in(house: House) -> None:
    await house.start(scripts={"movie": [on("desk")]})
    await house.call("light.turn_on", "light.shelf")
    await house.call("script.turn_on", "script.movie")
    await house.call("script.turn_on", "script.movie", signed_in=False)
    await house.call("light.turn_off", "light.desk", signed_in=False)
    await house.call("script.turn_on", "script.movie", signed_in=False)

    assert await house.seen() == [
        ("shelf", None, True, True),
        ("desk", "script.movie", True, True),
        ("desk", None, False, False),
        ("desk", "script.movie", True, False),
    ]


async def test_automation_is_the_origin_even_when_a_person_started_it(house: House) -> None:
    follow = {"trigger": "state", "entity_id": "light.desk", "to": "on"}
    await house.start([automation("follow", on("shelf"), trigger=follow), automation("by_hand", on("porch"))])
    await house.call("light.turn_on", "light.desk")
    await house.call("automation.trigger", "automation.by_hand")

    assert await house.seen() == [
        ("desk", None, True, True),
        ("shelf", "automation.follow", True, False),
        ("porch", "automation.by_hand", True, False),
    ]


async def test_the_nearest_automation_of_a_chain_counts(house: House) -> None:
    follow = {"trigger": "state", "entity_id": "light.desk", "to": "on"}
    await house.start(
        [automation("first", on("desk")), automation("second", run("shelf_on"), trigger=follow)],
        {"shelf_on": [on("shelf")]},
    )
    await house.fire("first")

    assert await house.seen() == [
        ("desk", "automation.first", True, False),
        ("shelf", "automation.second", True, False),
    ]


async def test_person_behind_a_context_nobody_ran(house: House) -> None:
    await house.start()
    first = await house.call("light.turn_on", "light.desk")
    # an integration answers a person's change with a context of its own
    await house.hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.shelf"}, blocking=True, context=Context(parent_id=first.id)
    )

    assert await house.seen() == [("desk", None, True, True), ("shelf", None, True, True)]


async def test_group_and_its_members(house: House) -> None:
    await house.start([automation("all_up", on("both"))], groups={"Both": ["light.desk", "light.shelf"]})
    await house.fire("all_up")

    found = await house.seen("desk", "shelf", "both")

    assert {lamp for lamp, *_ in found} == {"desk", "shelf", "both"}
    assert {(by, lit, user) for _, by, lit, user in found} == {("automation.all_up", True, False)}


async def test_brightness_counts_only_with_a_known_origin(house: House) -> None:
    await house.start([automation("dim", on("desk", brightness=30))], lit=("desk",))
    await house.fire("dim")
    await house.report("desk", brightness=40)
    await house.call("light.turn_on", "light.desk", brightness=50)

    assert await house.seen() == [("desk", "automation.dim", True, False)]


async def test_unknown_origin(house: House) -> None:
    await house.start()
    await house.report("desk", on=True)

    assert await house.seen() == [("desk", None, True, False)]


async def test_tars_does_not_take_itself_for_a_stranger(house: House) -> None:
    """Otherwise its own light on motion would soon show up as "something else switches this lamp"."""
    hass = await house.start()
    settings = {"devices": {"light.desk": {"room": "study"}}, "rooms": [{"id": "study"}]}
    store = SimpleNamespace(started=True, settings=settings)
    free = SimpleNamespace(state="normal", is_held=lambda _room: False)
    memory = SimpleNamespace(get=lambda *_: None, async_set=lambda *_: None)
    automatic = AutomaticLayer(hass, store, memory, free, free, free)  # type: ignore[arg-type]
    lamp = next(iter(settings["devices"]))
    assert await automatic.async_switch([lamp], True, "motion") == [lamp]
    assert await house.seen() == [("desk", "tars", True, False)]
    await automatic.async_stop()


async def test_unavailable_and_unknown_are_no_changes(house: House) -> None:
    await house.start()
    await house.report("desk", available=False)
    await house.report("desk", on=True)
    house.hass.states.async_set("light.shelf", "unknown")
    house.hass.states.async_set("light.shelf", "on")

    assert await house.seen() == []


async def test_restart_brings_no_changes(house: House) -> None:
    lit = {"lamps": ("desk", "shelf"), "unregistered": ("porch",)}
    await house.start(**lit)
    await house.call("light.turn_on", "light.desk")
    await house.stop()

    # all come back different from how they were left, one of them with no memory in the registry
    await house.start(**lit, lit=("shelf",))
    assert await house.seen() == [("desk", None, True, True)]

    await house.call("light.turn_on", "light.porch")
    assert await house.seen() == [("desk", None, True, True), ("porch", None, True, True)]


async def test_renamed_lamp_keeps_its_past_under_the_new_name(house: House) -> None:
    await house.start([automation("evening", on("desk"))])
    await house.fire("evening")

    er.async_get(house.hass).async_update_entity("light.desk", new_entity_id="light.study")
    await house.settle()
    await house.call("light.turn_off", "light.study")

    assert await house.seen("study") == [
        ("study", "automation.evening", True, False),
        ("study", None, False, True),
    ]
    # nothing is left under the old name
    assert await house.past("desk") is None


# ------------------------------------------------------------------ when Home Assistant doesn't know


async def test_lamps_left_out_of_the_recorder(house: House, caplog: pytest.LogCaptureFixture) -> None:
    await house.start(recorder={"exclude": {"entities": ["light.shelf", "light.porch"]}})
    for key in LAMPS:
        await house.call("light.turn_on", f"light.{key}")

    assert await house.seen() == [("desk", None, True, True)]
    assert complaints(caplog) == []
    assert await house.past("shelf", "porch") is None
    assert len(complaints(caplog)) == 1
    assert "shelf" not in complaints(caplog)[0]


async def test_no_lamp_has_any_row(house: House) -> None:
    await house.start()

    assert await house.past("nothing_here") is None
    assert await past.async_past(house.hass, []) == []


async def test_left_out_automation_never_looks_like_nobody(house: House) -> None:
    behind = {"trigger": "state", "entity_id": "light.porch", "to": "off"}
    await house.start(
        [
            automation("hidden", on("desk")),
            automation("behind", off("desk"), trigger=behind),
            automation("seen", on("shelf")),
        ],
        recorder={"exclude": {"entities": ["automation.hidden", "automation.behind"]}},
    )
    await house.fire("hidden")
    await house.fire("seen")
    await house.report("porch", on=True)
    await house.call("light.turn_off", "light.porch")

    assert await house.seen() == [("shelf", "automation.seen", True, False), ("porch", None, False, True)]


async def test_runs_left_out_of_the_recorder(house: House) -> None:
    await house.start(recorder={"exclude": {"event_types": ["automation_triggered"]}})

    assert await house.past() is None


async def test_no_recorder(house: House, caplog: pytest.LogCaptureFixture) -> None:
    await house.start(record=False)

    assert await house.past() is None
    assert len(complaints(caplog)) == 1
    assert await past.async_past_days(house.hass) is None
    assert len(complaints(caplog)) == 1


async def test_busy_database(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    await house.start()
    instance = get_instance(house.hass)

    monkeypatch.setattr(instance, "migration_in_progress", True)
    assert await house.past() is None
    monkeypatch.setattr(instance, "migration_in_progress", False)

    monkeypatch.setattr(instance, "async_db_ready", house.hass.loop.create_future())
    assert await house.past() is None


async def test_broken_database_says_nothing_about_the_home(house: House, caplog: pytest.LogCaptureFixture) -> None:
    await house.start([automation("evening", on("desk"))])
    await house.fire("evening")
    house.sql("ALTER TABLE events RENAME COLUMN context_id_bin TO something_else")
    caplog.clear()

    assert await house.past() is None
    assert complaints(caplog) == ["Could not look into the past: OperationalError"]
    assert "light." not in caplog.text
    assert "evening" not in caplog.text


def reading(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Says when the thread is done, which goes on for a moment after nobody waits for it any more. Home Assistant closes
    the database before that when it stops, and then Python itself crashes now and then (python/cpython, issue 162288)."""
    done, look = threading.Event(), past._in_session

    def job(*args: Any) -> Any:
        try:
            return look(*args)
        finally:
            done.set()

    monkeypatch.setattr(past, "_in_session", job)
    return done


async def test_takes_too_long(house: House, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    await house.start()
    monkeypatch.setattr(past, "TIMEOUT", 0)
    read = reading(monkeypatch)

    assert await house.past() is None
    assert len(complaints(caplog)) == 1
    await asyncio.to_thread(read.wait, 5)


# ------------------------------------------------------------------ much of it


async def test_only_the_newest_fit_and_many_lamps_are_asked_in_parts(
    house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = tuple(f"lamp_{number}" for number in range(8))
    await house.start([automation("all", *(on(key) for key in keys))], lamps=keys)
    monkeypatch.setattr(past, "CHUNK", 3)
    await house.fire("all")

    assert [lamp for lamp, *_ in await house.seen(*keys)] == list(keys)
    assert {by for _, by, *_ in await house.seen(*keys)} == {"automation.all"}
    monkeypatch.setattr(past, "LIMIT", 3)
    assert [lamp for lamp, *_ in await house.seen(*keys)] == list(keys[-3:])


async def test_ten_days_and_no_more(house: House) -> None:
    await house.start()
    await house.call("light.turn_on", "light.desk")
    assert 0 <= await past.async_past_days(house.hass) < 0.01

    house.sql("UPDATE states SET last_updated_ts = last_updated_ts - ?", 3 * past.DAY)
    assert await past.async_past_days(house.hass) == pytest.approx(3, abs=0.01)
    assert await house.seen() == [("desk", None, True, True)]

    house.sql("UPDATE states SET last_updated_ts = last_updated_ts - ?", 8 * past.DAY)
    assert await past.async_past_days(house.hass) == 10
    assert await house.seen() == []


def fill(database: Path, lamps: int, rows: int, per_run: int) -> None:
    """Ten days of a busy home, written as the recorder would. Every run was set off by something to look up too."""
    now = time.time()
    connection = sqlite3.connect(database)
    with connection:
        for table in ("states", "states_meta", "events", "event_data"):
            connection.execute(f"DELETE FROM {table}")  # noqa: S608
        connection.execute("INSERT OR IGNORE INTO event_types (event_type) VALUES (?)", (past.AUTOMATION_RUN,))
        kind = connection.execute(
            "SELECT event_type_id FROM event_types WHERE event_type = ?", (past.AUTOMATION_RUN,)
        ).fetchone()[0]
        connection.executemany(
            "INSERT INTO states_meta (metadata_id, entity_id) VALUES (?, ?)",
            [(n, f"light.lamp_{n}") for n in range(1, lamps + 1)],
        )
        connection.executemany(
            "INSERT INTO event_data (data_id, shared_data) VALUES (?, ?)",
            [(n, json.dumps({"entity_id": f"automation.number_{n}"})) for n in range(1, 101)],
        )
        contexts = [uuid.uuid4().bytes for _ in range(rows // per_run + 1)]
        connection.executemany(
            "INSERT INTO events (event_type_id, data_id, time_fired_ts, context_id_bin, context_parent_id_bin)"
            " VALUES (?, ?, ?, ?, ?)",
            [(kind, n % 100 + 1, now - 9.9 * past.DAY, key, uuid.uuid4().bytes) for n, key in enumerate(contexts)],
        )
        connection.executemany(
            "INSERT INTO states (state_id, metadata_id, state, last_updated_ts, old_state_id, context_id_bin)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    n + 1,
                    n % lamps + 1,
                    "on" if n // lamps % 2 else "off",
                    now - 9.9 * past.DAY + n * (9.8 * past.DAY / rows),
                    n + 1 - lamps if n >= lamps else None,
                    contexts[n // per_run],
                )
                for n in range(rows)
            ],
        )
    connection.close()


async def test_two_hundred_lamps_and_a_hundred_thousand_rows(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    await house.start()
    fill(house.database, lamps=200, rows=100_000, per_run=4)
    lamps = [f"light.lamp_{n}" for n in range(1, 201)]

    async def timed() -> list[dict[str, Any]]:
        started = time.perf_counter()
        found = await past.async_past(house.hass, lamps)
        took = time.perf_counter() - started
        print(f"\n100,000 rows, {len(found or ())} entries in {took:.2f} s")
        assert found is not None and took < 2 * SLOWER
        return found

    newest = await timed()
    monkeypatch.setattr(past, "LIMIT", 100_000)
    everything = await timed()

    # the first row of each lamp has nothing before it
    assert len(everything) == 100_000 - 200
    assert newest == everything[-50_000:]
    assert all(entry["by"].startswith("automation.number_") for entry in everything)
    assert [e["at"] for e in everything] == sorted(e["at"] for e in everything)


# ------------------------------------------------------------------ together with what is written


async def test_makes_a_templated_automation_certain(house: House, settings: dict[str, Any]) -> None:
    await house.start([automation("template", step("light.turn_on", "{{ 'light.' ~ 'desk' }}"))])
    await house.fire("template")

    def verdict(history: list[dict[str, Any]] | None) -> tuple[str, list[str]]:
        found = async_find(house.hass, settings, history)["found"]
        entry = next(entry for entry in found if entry["entity_id"] == "automation.template")
        return entry["verdict"], entry["lamps"]

    assert verdict(None) == ("unsure", [])
    # certain for the lamp it switched; a template may still mean others, so the verdict stays open
    assert verdict(await house.past()) == ("unsure", [er.async_get(house.hass).async_get("light.desk").id])
