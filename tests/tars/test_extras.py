"""Extras: what others have built. Above all that nothing of it runs without a yes, that nobody gets more than they may,
and that a mistake in one of them stays in it. See docs/extras.md.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import AsyncGenerator
from datetime import datetime
from pathlib import Path
from typing import Any

import probatio as vol
import pytest
import pytest_asyncio
from conftest import BERLIN, Clock
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.models import RefreshToken
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from house import House, listeners, timers
from test_cameras_views import checks_of_home_assistant, client, server
from test_home import Shape
from test_websocket import Panel

from custom_components.tars import async_register_extra
from custom_components.tars.extras import BROUGHT, commands, views
from custom_components.tars.extras.gives import is_yes, moment
from custom_components.tars.extras.manifest import check, look, read
from custom_components.tars.extras.shelf import STORE

BINS = """
api: 1
name: { de: Müllabfuhr, en: Bin day }
about: { de: Erinnert am Abend vorher, en: Reminds you the evening before }
icon: mdi:trash-can-outline
by: Sam
version: 1.0
settings:
  pickup: { type: entity, domain: sensor, name: Next pickup }
  hour: { type: time, name: { en: Remind at, de: Erinnern um }, default: 19:00 }
  where: { type: room, name: Room, optional: true }
  loud: { type: toggle, name: Loud }
places:
  overview: { size: wide }
  climate:
  dialog: { wide: true }
gives:
  next: { at: $pickup, text: { en: "Bins: {{ states(pickup) }}", de: Tonne rausstellen } }
  status: { when: $loud, text: Bins are loud, level: urgent }
  hold: { room: $where, while: $loud }
  warn: { when: "{{ is_state(pickup, 'unknown') }}", text: The sensor says nothing }
reads: [The calendar]
does: [{ en: Flashes a lamp, de: Lässt eine Lampe blinken }]
"""
MAIN = 'import "./parts/more.js";\nexport default () => ({});\n'


def at(hour: int, minute: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 6, day, hour, minute, tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return at(18)


def put(folder: Path, files: dict[str, str | bytes]) -> Path:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
    return folder


# ====================================================================== extra.yaml


def test_what_an_extra_says_about_itself(tmp_path: Path) -> None:
    found = read("bins", put(tmp_path / "bins", {"extra.yaml": BINS, "main.js": MAIN}))
    assert (found.problem, found.detail, found.main, found.picture) == (None, "", True, None)
    about = found.about
    assert about
    assert about["name"] == {"de": "Müllabfuhr", "en": "Bin day"}
    assert about["version"] == "1.0"
    # YAML makes a number of 19:00 without quotes, and it is the right one
    assert about["settings"]["hour"]["default"] == 19 * 60
    assert about["places"] == {"overview": {"size": "wide"}, "climate": {"size": "card"}, "dialog": {"wide": True}}
    # one thing or a list of them
    assert [len(entries) for entries in about["gives"].values()] == [1, 1, 1, 1]
    assert about["reads"] == [{"en": "The calendar", "de": "The calendar"}]


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"api": None}, "api"),
        ({"name": ""}, "name"),
        ({"icon": "https://example.org/x.png"}, "icon"),
        ({"settings": {"x": {"type": "secret", "name": "X"}}}, "settings / x"),
        ({"settings": {"X Y": {"type": "text", "name": "X"}}}, "settings"),
        ({"settings": {"x": {"type": "time", "name": "X", "default": "25:00"}}}, "settings / x / default"),
        ({"settings": {"x": {"type": "entity", "name": "X", "default": "pickup"}}}, "settings / x / default"),
        ({"settings": {"x": {"type": "entity", "name": "X", "default": ["sensor.a"]}}}, "settings / x / default"),
        ({"settings": {"x": {"type": "entity", "name": "X", "many": True, "default": "sensor.a"}}}, "settings / x"),
        ({"settings": {"x": {"type": "number", "name": "X", "min": 5, "max": 1}}}, "settings / x / min"),
        ({"settings": {"x": {"type": "number", "name": "X", "default": 500}}}, "settings / x / default"),
        ({"settings": {"x": {"type": "choice", "name": "X", "options": ["a"], "default": "b"}}}, "settings / x"),
        ({"places": {"kitchen": {}}}, "places / kitchen"),
        ({"places": {"room": {"rooms": "$nothing"}}}, "places / room / rooms"),
        ({"gives": {"next": {"at": "$nothing", "text": "x"}}}, "gives / next / at"),
        ({"gives": {"status": {"text": "x"}}}, "gives / status"),
        ({"gives": {"sound": {}}}, "gives / sound"),
        ({"something": 1}, "something"),
    ],
)
def test_a_mistake_says_where_it_is(tmp_path: Path, change: dict[str, Any], where: str) -> None:
    raw = {"api": 1, "name": "X", "places": {"overview": {}}} | change
    with pytest.raises(vol.Invalid):
        check(raw)
    found = read("x", put(tmp_path / "x", {"extra.yaml": json.dumps(raw), "main.js": ""}))
    assert found.problem == "unreadable" and where in found.detail


@pytest.mark.parametrize(
    ("files", "problem", "detail"),
    [
        ({"extra.yaml": "name: [x"}, "unreadable", "extra.yaml, line 1: no valid YAML"),
        ({"extra.yaml": "name: !include ../secrets.yaml"}, "unreadable", "no valid YAML"),
        ({"extra.yaml": "- a"}, "unreadable", "extra.yaml"),
        ({"extra.yaml": b"\xff\xfe\x00"}, "unreadable", "extra.yaml"),
        ({"extra.yaml": "x" * 70_000}, "unreadable", "too large"),
        ({"extra.yaml": "api: 2\nname: X\nnew: thing"}, "newer", "api: 2"),
        ({"extra.yaml": "api: 1\nname: X\nplaces: { tech: }"}, "unreadable", "main.js is missing"),
        ({"extra.yaml": "api: 1\nname: X", "main.js": ""}, "nothing", ""),
    ],
)
def test_what_can_be_wrong_with_a_folder(tmp_path: Path, files: dict[str, Any], problem: str, detail: str) -> None:
    found = read("x", put(tmp_path / "x", files))
    assert found.problem == problem and detail in found.detail


def test_the_stamp_changes_with_every_file(tmp_path: Path) -> None:
    folder = put(tmp_path / "bins", {"extra.yaml": BINS, "main.js": MAIN, "parts/more.js": "1"})
    seen = {read("bins", folder).stamp}
    put(folder, {"parts/more.js": "22"})
    seen.add(read("bins", folder).stamp)
    put(folder, {"parts/other.js": ""})
    seen.add(read("bins", folder).stamp)
    os.utime(folder / "main.js", (1, 1))
    seen.add(read("bins", folder).stamp)
    assert len(seen) == 4
    put(folder, {".git/HEAD": "x", "node_modules/a.js": "x"})
    assert read("bins", folder).stamp in seen


def test_which_folders_count(tmp_path: Path) -> None:
    good = {"extra.yaml": "api: 1\nname: X\ngives: { warn: { when: 'on', text: x } }"}
    for name in ("good", "Big", ".hidden", "with space", "9lives"):
        put(tmp_path / "all" / name, good)
    put(tmp_path / "all" / "half", {"main.js": ""})
    put(tmp_path / "all", {"file": ""})
    put(tmp_path / "brought", good)
    found = look(tmp_path / "all", {"bins": tmp_path / "brought", "good": tmp_path / "brought", "lost": tmp_path / "x"})
    assert set(found) == {"good", "bins", "lost"}
    # what an integration brings along is not replaced by a folder of the same name
    assert found["good"].path == (tmp_path / "brought").resolve()
    assert found["lost"].problem == "unreadable"
    assert look(tmp_path / "nowhere", {}) == {}


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("2026-06-11T07:00:00+02:00", at(7, day=11)), ("2026-06-11 07:00:00", at(7, day=11)), ("19:30", at(19, 30)),
        ("2026-06-11", at(0, day=11)), (str(at(20).timestamp()), at(20)), ("unknown", None), ("", None), ("nan", None),
    ],
)  # fmt: skip
def test_points_in_time(hass: HomeAssistant, said: str, expected: datetime | None) -> None:
    assert moment(said, at(18)) == expected


def test_what_counts_as_yes() -> None:
    assert all(map(is_yes, ("on", "True", "1", "0.5", " open ", "home", "playing")))
    assert not any(map(is_yes, ("off", "False", "0", "", "unknown", "unavailable", "closed", "None")))


# ====================================================================== in a home


class Shelves(House):
    """The home of `house.py` with a folder for extras, and people who look at them."""

    async def open(self) -> None:
        await self.begin()
        self.hass.data["tars_test"] = self.tars

    @property
    def shelf(self):
        assert self.tars
        return self.tars.extras

    async def person(self, *entities: str, group: str = GROUP_ID_USER) -> Person:
        """Somebody who may use these entities and nothing else. Without any: everything the group may."""
        user = await self.hass.auth.async_create_user("Somebody", group_ids=[group])
        if entities:
            rights = {"entities": {"entity_ids": dict.fromkeys(entities, {"read": True, "control": True})}}
            user.__dict__["permissions"] = PolicyPermissions(rights, user.perm_lookup)
        token = await self.hass.auth.async_create_refresh_token(user, "https://home.example.org/")
        return Person(self.hass, user, token)


class Person(Panel):
    def __init__(self, hass: HomeAssistant, user: Any, token: RefreshToken) -> None:
        super().__init__(hass, user)
        self.token = token
        self.connection = ActiveConnection(logging.getLogger("test"), hass, self._hear, user, token, "127.0.0.1")


@pytest.fixture
def folder(hass: HomeAssistant, tmp_path: Path) -> Path:
    hass.config.config_dir = str(tmp_path)
    return tmp_path / "tars_extras"


@pytest_asyncio.fixture
async def home(
    hass: HomeAssistant, settings: dict[str, Any], folder: Path, monkeypatch: pytest.MonkeyPatch, clock: Clock
) -> AsyncGenerator[Shelves]:
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    made = Shelves(hass, settings)
    made.lamp("hall", "hallway")
    registry = er.async_get(hass)
    entry = registry.async_get_or_create("sensor", "test", "pickup", suggested_object_id="pickup")
    made.ids["pickup"] = entry.id
    hass.states.async_set("sensor.pickup", at(20).isoformat(), {"friendly_name": "Pickup"})
    put(folder / "bins", {"extra.yaml": BINS, "main.js": MAIN, "parts/more.js": "export const a = 1;"})
    monkeypatch.setattr(commands, "_tars", lambda _hass: made.tars)
    commands.async_register(hass)
    await made.open()
    yield made
    await made.stop()


async def test_nothing_runs_before_somebody_says_yes(home: Shelves) -> None:
    admin = await home.person(group=GROUP_ID_ADMIN)
    listed = await admin.ask("tars/extras/list")
    Shape().fits(listed[0], "FoundExtra", "FoundExtra")
    assert (listed[0]["id"], listed[0]["new"], listed[0]["on"]) == ("bins", True, False)
    await admin.ask("tars/extras")
    assert admin.events[-1] == {
        "extras": [], "order": {"overview": ["*"], "room": ["*"], "climate": ["*"], "tech": ["*"]},
        "status": [], "next": [], "warn": [],
    }  # fmt: skip


async def test_switched_on_it_is_there_for_everybody(home: Shelves, clock: Clock) -> None:
    admin, sam = await home.person(group=GROUP_ID_ADMIN), await home.person()
    for page in (admin, sam):
        await page.ask("tars/extras")
    await admin.ask("tars/extras/turn", extra="bins", on=True)
    # it waits for what it can't do without, and only who can help sees that
    assert [one.get("missing") for one in admin.events[-1]["extras"]] == [True]
    assert sam.events[-1]["extras"] == [] and sam.events[-1]["order"]["overview"] == ["*"]
    listed = await admin.ask("tars/extras/set", extra="bins", key="pickup", value="sensor.pickup")
    assert listed[0]["missing"] == []
    for page in (admin, sam):
        shown = page.events[-1]
        Shape().fits(shown, "Extras", "Extras")
        assert shown["extras"][0]["settings"] == {"pickup": "sensor.pickup", "hour": "19:00", "loud": False}
        assert shown["next"] == [{"text": f"Bins: {at(20).isoformat()}", "at": at(20).isoformat()}]
        assert shown["order"]["overview"] == ["*", "bins"]
    # everybody has an address of their own
    assert admin.events[-1]["extras"][0]["main"] != sam.events[-1]["extras"][0]["main"]


@pytest.mark.parametrize("group", [GROUP_ID_USER, GROUP_ID_READ_ONLY])
@pytest.mark.parametrize(
    ("command", "values"),
    [
        ("list", {}),
        ("turn", {"extra": "bins", "on": True}),
        ("set", {"extra": "bins", "key": "loud", "value": True}),
        ("place", {"extra": "bins", "place": "overview", "shown": False}),
        ("sort", {"place": "overview", "order": ["bins", "*"]}),
    ],
)
async def test_only_administrators_decide(home: Shelves, group: str, command: str, values: dict[str, Any]) -> None:
    visitor = await home.person(group=group)
    before = json.dumps(home.shelf._data)
    assert await visitor.ask(f"tars/extras/{command}", **values) == "unauthorized"
    assert json.dumps(home.shelf._data) == before


async def ready(home: Shelves, **more: Any) -> Person:
    """The extra is on and set."""
    admin = await home.person(group=GROUP_ID_ADMIN)
    await admin.ask("tars/extras/set", extra="bins", key="pickup", value="sensor.pickup")
    for key, value in more.items():
        await admin.ask("tars/extras/set", extra="bins", key=key, value=value)
    await admin.ask("tars/extras/turn", extra="bins", on=True)
    await admin.ask("tars/extras")
    return admin


async def test_nobody_hears_of_what_they_may_not_see(home: Shelves) -> None:
    await ready(home)
    guest = await home.person(home.entity("hall"))
    await guest.ask("tars/extras")
    shown = guest.events[-1]
    assert shown["next"] == [] and "pickup" not in shown["extras"][0]["settings"]
    assert "sensor.pickup" not in str(shown)


async def test_a_new_name_in_home_assistant_changes_nothing(
    home: Shelves, hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    admin = await ready(home)
    er.async_get(hass).async_update_entity("sensor.pickup", new_entity_id="sensor.bins")
    hass.states.async_set("sensor.bins", at(21).isoformat())
    await hass.async_block_till_done()
    shown = admin.events[-1]
    assert shown["extras"][0]["settings"]["pickup"] == "sensor.bins"
    assert shown["next"][0]["at"] == at(21).isoformat()
    # Home Assistant stops whatever listens beside its loop, and only says so in the log
    assert "thread" not in caplog.text and "never retrieved" not in caplog.text


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("pickup", "light.hall"), ("pickup", "nonsense"), ("pickup", 5), ("hour", "26:00"), ("hour", True),
        ("where", "attic"), ("loud", "yes"), ("nothing", 1),
    ],
)  # fmt: skip
async def test_a_setting_has_to_fit(home: Shelves, key: str, value: Any) -> None:
    admin = await ready(home)
    before = home.shelf.listed(None)
    assert await admin.ask("tars/extras/set", extra="bins", key=key, value=value) == "not_allowed"
    assert home.shelf.listed(None) == before


async def test_what_it_gives(home: Shelves, hass: HomeAssistant, clock: Clock) -> None:
    hallway = home.settings["rooms"][0]["id"]
    admin = await ready(home, where=hallway, loud=True)
    tars = home.tars
    assert tars
    # a sentence of its own, and a room that is left alone
    assert (tars.status.state, tars.status.attributes["kind"]) == ("Bins are loud", "extra")
    assert admin.events[-1]["status"] == [{"text": "Bins are loud", "urgent": True}]
    assert tars.hold.is_held(hallway) and tars.hold.kept[hallway] == ("Bin day", None)
    # a person ends it, and it stays so for as long as nothing changes
    await tars.hold.async_release([hallway])
    assert not tars.hold.is_held(hallway)
    hass.states.async_set("sensor.pickup", "unknown")
    await hass.async_block_till_done()
    assert not tars.hold.is_held(hallway)
    assert admin.events[-1]["warn"] == [{"text": "The sensor says nothing", "extra": "Bin day"}]
    assert admin.events[-1]["next"] == []
    await admin.ask("tars/extras/set", extra="bins", key="loud", value=False)
    await admin.ask("tars/extras/set", extra="bins", key="loud", value=True)
    assert tars.hold.is_held(hallway)
    await admin.ask("tars/extras/turn", extra="bins", on=False)
    assert not tars.hold.is_held(hallway) and tars.status.state != "Bins are loud"


async def test_what_was_coming_up_goes_by_itself(home: Shelves, clock: Clock) -> None:
    admin = await ready(home)
    assert admin.events[-1]["next"]
    await clock.to(at(20, 2))
    assert admin.events[-1]["next"] == []


async def test_it_speaks_the_language_of_tars(home: Shelves) -> None:
    admin = await ready(home)
    home.settings["language"] = "de"
    await home.save()
    assert admin.events[-1]["extras"][0]["name"] == "Müllabfuhr"
    assert admin.events[-1]["next"][0]["text"] == "Tonne rausstellen"


async def test_a_mistake_in_a_template_stays_in_the_extra(home: Shelves, folder: Path, caplog: Any) -> None:
    put(folder / "broken", {"extra.yaml": "api: 1\nname: X\ngives: { warn: { when: '{{ 1 / 0 }}', text: x } }"})
    put(folder / "worse", {"extra.yaml": "api: 1\nname: Y\ngives: { warn: { when: '{{ nope(', text: x } }"})
    admin = await ready(home)
    await admin.ask("tars/extras/list")
    for extra in ("broken", "worse"):
        await admin.ask("tars/extras/turn", extra=extra, on=True)
    listed = {one["id"]: one for one in await admin.ask("tars/extras/list")}
    assert "gives" in listed["broken"]["detail"] and "gives" in listed["worse"]["detail"]
    assert admin.events[-1]["next"] and admin.events[-1]["warn"] == []


async def test_where_it_is_and_in_which_order(home: Shelves, folder: Path) -> None:
    for name in ("one", "two"):
        put(folder / name, {"extra.yaml": f"api: 1\nname: {name}\nplaces: {{ overview: }}", "main.js": ""})
    admin = await ready(home)
    await admin.ask("tars/extras/list")
    for name in ("one", "two"):
        await admin.ask("tars/extras/turn", extra=name, on=True)
    assert admin.events[-1]["order"]["overview"] == ["*", "bins", "one", "two"]
    await admin.ask("tars/extras/sort", place="overview", order=["two", "*", "bins", "one"])
    assert admin.events[-1]["order"]["overview"] == ["two", "*", "bins", "one"]
    # one that is off keeps its place while the others change theirs
    await admin.ask("tars/extras/turn", extra="bins", on=False)
    await admin.ask("tars/extras/sort", place="overview", order=["one", "*", "two"])
    await admin.ask("tars/extras/turn", extra="bins", on=True)
    assert admin.events[-1]["order"]["overview"] == ["one", "*", "bins", "two"]
    for order in (["one", "one"], ["nothing"]):
        assert await admin.ask("tars/extras/sort", place="overview", order=order) == "not_allowed"

    await admin.ask("tars/extras/place", extra="bins", place="overview", shown=False)
    bins = next(one for one in admin.events[-1]["extras"] if one["id"] == "bins")
    assert bins["places"] == {"climate": "card"} and bins["dialog"] == "wide"
    assert await admin.ask("tars/extras/place", extra="bins", place="tech", shown=True) == "not_allowed"


async def test_it_remembers_on_every_screen(home: Shelves) -> None:
    admin, sam = await ready(home), await home.person()
    await sam.ask("tars/extras")
    await sam.ask("tars/extras/remember", extra="bins", key="out", value={"day": "2026-06-10"})
    for page in (admin, sam):
        assert page.events[-1]["extras"][0]["memory"] == {"out": {"day": "2026-06-10"}}
    await sam.ask("tars/extras/remember", extra="bins", key="out", value=None)
    assert admin.events[-1]["extras"][0]["memory"] == {}
    assert await sam.ask("tars/extras/remember", extra="bins", key="big", value="x" * 70_000) == "not_allowed"
    assert await sam.ask("tars/extras/remember", extra="other", key="a", value=1) == "not_allowed"
    looking = await home.person(group=GROUP_ID_READ_ONLY)
    assert await looking.ask("tars/extras/remember", extra="bins", key="a", value=1) == "unauthorized"


async def test_everything_is_there_after_a_restart(home: Shelves, clock: Clock) -> None:
    admin = await ready(home, loud=True)
    await admin.ask("tars/extras/remember", extra="bins", key="out", value=1)
    main = admin.events[-1]["extras"][0]["main"]
    await clock.on(seconds=2)
    await home.restart()
    await admin.ask("tars/extras")
    shown = admin.events[-1]["extras"][0]
    # also the addresses, so that a page that stays open can go on loading
    assert (shown["main"], shown["memory"], shown["settings"]["loud"]) == (main, {"out": 1}, True)


async def test_what_is_remembered_while_something_is_saved(home: Shelves) -> None:
    admin = await ready(home)
    saving = asyncio.ensure_future(home.shelf.async_turn("bins", True))
    await asyncio.sleep(0)
    home.shelf.remember("bins", "out", 1)
    await saving
    assert admin.events[-1]["extras"][0]["memory"] == {"out": 1}


async def test_changes_are_there_when_a_page_is_opened(home: Shelves, folder: Path, clock: Clock) -> None:
    admin = await ready(home)
    before = admin.events[-1]["extras"][0]["main"]
    put(folder / "bins", {"parts/more.js": "export const a = 22;"})
    await clock.on(seconds=5)
    other = await home.person()
    await other.ask("tars/extras")
    after = admin.events[-1]["extras"][0]["main"]
    assert before != after and before.split("/")[:5] == after.split("/")[:5]

    # a mistake takes it away everywhere, and nothing else
    put(folder / "bins", {"extra.yaml": "api: 1"})
    await admin.ask("tars/extras/list")
    assert admin.events[-1]["extras"] == [] and admin.events[-1]["next"] == []
    put(folder / "bins", {"extra.yaml": BINS})
    await admin.ask("tars/extras/list")
    assert admin.events[-1]["extras"][0]["settings"]["pickup"] == "sensor.pickup"


async def test_an_integration_brings_one_along(home: Shelves, hass: HomeAssistant, tmp_path: Path) -> None:
    async_register_extra(hass, "aquarium", put(tmp_path / "aquarium", {"extra.yaml": BINS, "main.js": MAIN}))
    assert hass.data[BROUGHT] == {"aquarium": tmp_path / "aquarium"}
    admin = await home.person(group=GROUP_ID_ADMIN)
    listed = {one["id"]: one for one in await admin.ask("tars/extras/list")}
    # it, too, needs a yes
    assert listed["aquarium"]["new"] and not listed["aquarium"]["on"]


async def test_it_may_know_its_entity_itself(home: Shelves, folder: Path) -> None:
    put(folder / "ready", {"extra.yaml": BINS.replace("domain: sensor", "domain: sensor, default: sensor.pickup"), "main.js": MAIN})
    admin = await home.person(group=GROUP_ID_ADMIN)
    listed = {one["id"]: one for one in await admin.ask("tars/extras/list")}
    assert listed["ready"]["missing"] == [] and listed["ready"]["values"]["pickup"] == "sensor.pickup"
    assert listed["bins"]["missing"] == ["pickup"]
    # another one that people choose goes first
    await admin.ask("tars/extras/turn", extra="ready", on=True)
    changed = await admin.ask("tars/extras/set", extra="ready", key="pickup", value="sensor.other")
    assert next(one for one in changed if one["id"] == "ready")["values"]["pickup"] == "sensor.other"


async def test_no_ai_and_no_report_sees_them(home: Shelves) -> None:
    await ready(home)
    tars = home.tars
    assert tars
    assert "bins" not in json.dumps(tars.store.settings) and "extras" not in tars.store.settings  # type: ignore[operator]


async def test_it_leaves_nothing_behind(home: Shelves, hass: HomeAssistant) -> None:
    await home.stop()
    heard, waiting = listeners(hass), timers(hass)
    await home.open()
    await home.shelf.async_turn("bins", True)
    await home.shelf.async_set("bins", "pickup", "sensor.pickup")
    await home.stop()
    assert (listeners(hass), timers(hass)) == (heard, waiting)


# ====================================================================== the files


@pytest_asyncio.fixture
async def site(home: Shelves, hass: HomeAssistant) -> AsyncGenerator[Any]:
    app = server(hass)
    await checks_of_home_assistant(hass, app)
    files = views.Files(hass)
    files.register(app)
    files.shelf = home.shelf
    async with client(app) as made:
        made.files = files  # type: ignore[attr-defined]
        yield made


NOWHERE = "/api/never-there"


async def same_as_nothing(site: Any, path: str, method: str = "GET", headers: dict[str, str] | None = None) -> None:
    """This is answered exactly like an address that was never registered."""
    answers = []
    for wanted in (path, NOWHERE):
        async with site.request(method, wanted, headers=headers or {}, allow_redirects=False) as got:
            head = {key: value for key, value in got.headers.items() if key != "Date"}
            answers.append((got.status, head, await got.read()))
    assert answers[0] == answers[1], (method, path, answers[0])
    assert answers[0][0] in (404, 400, 405)


async def test_the_files_come_with_the_right_rules(home: Shelves, site: Any, folder: Path) -> None:
    put(folder / "bins", {"a.svg": "<svg/>", "b.woff2": b"x"})
    admin = await ready(home)
    await admin.ask("tars/extras/list")
    base = admin.events[-1]["extras"][0]["main"].removesuffix("main.js")
    for file, kind in (("main.js", "text/javascript"), ("parts/more.js", "text/javascript"), ("a.svg", "image/svg+xml")):
        async with site.get(base + file) as got:
            assert (got.status, got.headers["Content-Type"]) == (200, kind)
            assert got.headers["Cache-Control"] == "private, no-cache"
            assert got.headers["X-Content-Type-Options"] == "nosniff"
            assert got.headers["Cross-Origin-Resource-Policy"] == "same-origin"
            # a picture that is opened by itself may run nothing
            assert ("sandbox" in got.headers.get("Content-Security-Policy", "")) == (kind != "text/javascript")
            assert "Access-Control-Allow-Origin" not in got.headers
    # an older stamp still gets the file, for a page that is open
    async with site.get(re.sub(r"/[0-9a-f]{12}/", "/000000000000/", base) + "main.js") as got:
        assert got.status == 200


async def test_what_is_never_handed_out(home: Shelves, site: Any, folder: Path, tmp_path: Path) -> None:
    put(tmp_path, {"secrets.yaml": "x", "outside.js": "x"})
    put(folder / "bins", {".env.js": "x", "notes.yaml": "x", "page.html": "x", "deep/.git/a.js": "x", "odd": "x"})
    put(folder / "other", {"extra.yaml": BINS, "main.js": "x"})
    os.symlink(tmp_path / "outside.js", folder / "bins" / "link.js")
    os.symlink(tmp_path, folder / "bins" / "up")
    os.symlink(folder / "bins" / "notes.yaml", folder / "bins" / "notes.js")
    admin = await ready(home)
    await admin.ask("tars/extras/list")
    main = admin.events[-1]["extras"][0]["main"]
    base = main.removesuffix("main.js")
    for file in (
        "extra.yaml", ".env.js", "notes.yaml", "page.html", "odd", "link.js", "up/outside.js", "up/secrets.yaml",
        "notes.js", "deep/.git/a.js", "parts", "parts/", "missing.js", "main.js/", "main.js%00.js", "/main.js",
    ):  # fmt: skip
        await same_as_nothing(site, base + file)
    # one that nobody has switched on
    await same_as_nothing(site, main.replace("/bins/", "/other/"))
    for method in ("POST", "PUT", "DELETE", "OPTIONS", "PATCH"):
        await same_as_nothing(site, main, method)


async def test_the_key_belongs_to_one_sign_in(home: Shelves, site: Any, hass: HomeAssistant) -> None:
    admin, sam = await ready(home), await home.person()
    await sam.ask("tars/extras")
    main = sam.events[-1]["extras"][0]["main"]
    key = main.split("/")[4]
    assert sam.token.token not in main and sam.token.jwt_key not in main
    sign_in, mark = key.split(".")
    for wrong in (
        "x", ".", sign_in, f"{sign_in}.", f"{sign_in}.{'0' * 40}", f"{admin.token.id}.{mark}", f"{'0' * 32}.{mark}",
        f"{sign_in}.{mark}0", f"{sign_in}.ä", key.upper(),
    ):  # fmt: skip
        await same_as_nothing(site, main.replace(key, wrong))
    async with site.get(main) as got:
        assert got.status == 200

    # signed out: nothing any more, at once
    hass.auth.async_remove_refresh_token(sam.token)
    await same_as_nothing(site, main)


async def test_who_may_not_sign_in_gets_nothing(home: Shelves, site: Any, hass: HomeAssistant) -> None:
    admin, sam = await ready(home), await home.person()
    await sam.ask("tars/extras")
    main = sam.events[-1]["extras"][0]["main"]
    user = sam.connection.user
    await hass.auth.async_update_user(user, local_only=True)
    await same_as_nothing(site, main, headers={"X-Test-Remote": "203.0.113.7"})
    async with site.get(main) as got:
        assert got.status == 200
    await hass.auth.async_deactivate_user(user)
    await same_as_nothing(site, main)
    # switched off: also for everybody else
    await admin.ask("tars/extras/turn", extra="bins", on=False)
    await same_as_nothing(site, admin.events[0]["extras"][0]["main"])


async def test_nothing_while_tars_is_not_running(home: Shelves, site: Any) -> None:
    admin = await ready(home)
    main = admin.events[-1]["extras"][0]["main"]
    site.files.shelf = None
    await same_as_nothing(site, main)


async def test_the_picture_before_it_is_switched_on(home: Shelves, site: Any, folder: Path) -> None:
    put(folder / "bins", {"picture.webp": b"RIFF"})
    admin, sam = await home.person(group=GROUP_ID_ADMIN), await home.person()
    picture = (await admin.ask("tars/extras/list"))[0]["picture"]
    async with site.get(picture) as got:
        assert (got.status, got.headers["Content-Type"]) == (200, "image/webp")
    # only that, and only for who decides
    await same_as_nothing(site, picture.replace("picture.webp", "main.js"))
    key = home.shelf.keys.of(sam.token.id)
    await same_as_nothing(site, picture.replace(picture.split("/")[4], key))


async def test_the_store_goes_with_tars(home: Shelves, hass: HomeAssistant, tmp_path: Path) -> None:
    await ready(home)
    assert home.shelf._store.key == STORE
    await home.shelf.async_remove()
    # the folders belong to the person
    assert (tmp_path / "tars_extras" / "bins" / "main.js").is_file()


# ====================================================================== the examples in docs/examples

EXAMPLES = Path(__file__).parents[2] / "docs" / "examples"


@pytest.mark.parametrize("name", [path.name for path in sorted(EXAMPLES.iterdir()) if path.is_dir()])
def test_the_examples_are_fine(name: str) -> None:
    found = read(name, EXAMPLES / name)
    assert (found.problem, found.detail) == (None, "") and found.main and found.about
    for said in (found.about["name"], found.about["about"]):
        assert said["en"] != said["de"]


async def test_the_bins_are_only_coming_up_the_evening_before(
    home: Shelves, hass: HomeAssistant, folder: Path, clock: Clock
) -> None:
    put(folder / "bin_day", {name: (EXAMPLES / "bin_day" / name).read_text() for name in ("extra.yaml", "main.js")})
    admin = await home.person(group=GROUP_ID_ADMIN)
    await admin.ask("tars/extras/list")
    await admin.ask("tars/extras/set", extra="bin_day", key="pickup", value="sensor.pickup")
    await admin.ask("tars/extras/turn", extra="bin_day", on=True)
    await admin.ask("tars/extras")
    assert admin.events[-1]["next"] == []  # it is today, so it is too late for the evening before
    hass.states.async_set("sensor.pickup", at(7, day=11).isoformat())
    await hass.async_block_till_done()
    assert admin.events[-1]["next"] == [{"text": "Put the bins out", "at": at(19).isoformat()}]
    await clock.to(at(19, 2))
    assert admin.events[-1]["next"] == []
    hass.states.async_set("sensor.pickup", "unavailable")
    await hass.async_block_till_done()
    assert not [one for one in await admin.ask("tars/extras/list") if one.get("detail")]
