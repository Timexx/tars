"""TARS and an AI: who gets the tools, what they tell, the waiting proposal, and the entrance.

The entrance is the real integration `mcp_server` of Home Assistant, set up through its own config flow.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.components import mcp_server
from homeassistant.components.mcp_server.server import _format_tool
from homeassistant.config_entries import SOURCE_USER, ConfigEntryDisabler
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from house import House
from test_websocket import Panel

from custom_components import tars as integration
from custom_components.tars import ai, websocket
from custom_components.tars import proposal as proposals
from custom_components.tars.runtime import Tars
from custom_components.tars.scenes import unique_id

PRIVATE = re.compile(r"(?i)\brobin|\bsam\b|mobile_app|gartenhaus|person\.|hue_?paired|notify\.|secret")
NARROW = {"all_llm_apis": False, "llm_hass_api": ["tars"], "require_admin": True, "read_only": False}


@pytest_asyncio.fixture
async def web(hass: HomeAssistant) -> None:
    """As much of the web server and the assistant as `mcp_server` asks for."""
    hass.http = SimpleNamespace(register_view=lambda view: None)  # type: ignore[assignment]
    for component in ("http", "conversation"):
        hass.config.components.add(component)


@pytest_asyncio.fixture
async def admin(hass: HomeAssistant) -> str:
    # the first person of a new Home Assistant is its owner, so there has to be one before the visitors
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    return (await hass.auth.async_create_user("Somebody", group_ids=[GROUP_ID_ADMIN])).id


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, house: House, web: None, admin: str) -> AsyncGenerator[Tars]:
    """A started flat with everything an AI must never hear about."""
    await hass.config.async_update(location_name="Secret home of Robin")
    for who in ("Robin", "Sam"):
        hass.states.async_set(f"person.{who.lower()}", "home", {"friendly_name": who})
        hass.services.async_register("notify", f"mobile_app_{who.lower()}s_phone", lambda call: None)
    house.lamp("ceiling", "living_room")
    house.lamp("shelf", "living_room", can="dim")
    house.lamp("desk", "study")
    house.socket("plug", "living_room")
    house.sensor("eye", "hallway")
    house.settings["messages"]["people"] = {"person.robin": ["danger"], "person.sam": ["normal"]}
    house.settings["huePaired"] = True
    house.settings["others"] = {"automation.secret": {"do": "keep"}}
    house.settings["options"]["guests"] |= {"rooms": ["study"], "wifi": "Gartenhaus"}
    yield await house.begin()


@pytest_asyncio.fixture
async def opened(flat: Tars) -> Tars:
    assert await flat.ai.async_open()
    return flat


@pytest_asyncio.fixture
async def panel(hass: HomeAssistant, flat: Tars, admin: str, monkeypatch: pytest.MonkeyPatch) -> Panel:
    monkeypatch.setattr(websocket, "_tars", lambda _hass: flat)
    websocket.async_register(hass)
    return Panel(hass, await hass.auth.async_get_user(admin))


def asked(user: str | None, platform: str = "mcp_server", context: bool = True) -> llm.LLMContext:
    return llm.LLMContext(
        platform=platform,
        context=Context(user_id=user) if context else None,
        language="*",
        assistant="conversation",
        device_id=None,
    )


async def instance(hass: HomeAssistant, user: str | None, **more: Any) -> llm.APIInstance:
    return await llm.async_get_api(hass, "tars", asked(user, **more))


async def call(hass: HomeAssistant, user: str, tool: str, **args: Any) -> llm.ToolResult:
    api = await instance(hass, user)
    result = await api.async_call_tool(llm.ToolInput(tool_name=tool, tool_args=args))
    json.dumps(result.data)
    return result


def change(house: House, **fields: Any) -> dict[str, Any]:
    return {"tars": 1, "say": "Calmer evenings", **fields}


def mcp_entries(hass: HomeAssistant) -> list[Any]:
    return hass.config_entries.async_entries("mcp_server")


# ------------------------------------------------------------------ who gets the tools


async def test_an_administrator_gets_three_tools(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    api = await instance(hass, admin)
    assert [tool.name for tool in api.tools] == ["tars_read", "tars_check", "tars_propose"]
    assert "propose" in api.api_prompt
    assert [tool.integration for tool in api.tools] == ["tars"] * 3
    hints = [
        (
            tool.annotations.read_only,
            tool.annotations.destructive,
            tool.annotations.idempotent,
            tool.annotations.open_world,
        )
        for tool in api.tools
    ]
    assert hints == [(True, False, True, False), (True, False, True, False), (False, False, True, False)]
    shown = [_format_tool(tool, api.custom_serializer) for tool in api.tools]
    assert [each.input_schema.get("required") for each in shown] == [None, ["proposal"], ["proposal"]]


async def nobody(api: llm.APIInstance) -> None:
    assert api.tools == [] and api.api_prompt == ""


@pytest.mark.parametrize("group", [GROUP_ID_USER, GROUP_ID_READ_ONLY])
async def test_nothing_for_who_is_no_administrator(hass: HomeAssistant, opened: Tars, admin: str, group: str) -> None:
    visitor = await hass.auth.async_create_user("Visitor", group_ids=[group])
    await nobody(await instance(hass, visitor.id))


async def test_nothing_without_a_person(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    await nobody(await instance(hass, None))
    await nobody(await instance(hass, admin, context=False))
    await nobody(await instance(hass, "no such user"))
    system = await hass.auth.async_create_system_user("Supervisor", group_ids=[GROUP_ID_ADMIN])
    await nobody(await instance(hass, system.id))
    # a voice assistant, even with an administrator talking to it
    for platform in ("openai_conversation", "assist_pipeline", "conversation"):
        await nobody(await instance(hass, admin, platform=platform))


async def test_nothing_for_who_is_not_active(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    await hass.auth.async_deactivate_user(await hass.auth.async_get_user(admin))
    await nobody(await instance(hass, admin))


async def test_every_call_asks_again(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    api = await instance(hass, admin)
    await hass.auth.async_update_user(await hass.auth.async_get_user(admin), group_ids=[GROUP_ID_USER])
    for tool, args in (("tars_read", {}), ("tars_propose", {"proposal": {"tars": 1}})):
        result = await api.async_call_tool(llm.ToolInput(tool_name=tool, tool_args=args))
        assert (result.error, result.data) == (True, {"problems": ["not allowed"]})
    assert opened.ai.waiting is None


async def test_nothing_while_the_entrance_is_closed(hass: HomeAssistant, flat: Tars, admin: str) -> None:
    await nobody(await instance(hass, admin))
    assert await flat.ai.async_open()
    api = await instance(hass, admin)
    assert api.tools
    assert await flat.ai.async_close()
    # the web address stays until the next start of Home Assistant, the tools don't
    await nobody(await instance(hass, admin))
    assert (await api.async_call_tool(llm.ToolInput(tool_name="tars_read", tool_args={}))).error


async def test_it_does_not_break_other_apis(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    class Other(llm.API):
        async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
            return llm.APIInstance(api=self, api_prompt="other", llm_context=llm_context, tools=[])

    llm.async_register_api(hass, Other(hass=hass, id="other", name="Other"))
    for user in (None, admin):
        merged = await llm.async_get_api(hass, ["other", "tars"], asked(user))
        assert len(merged.tools) == (3 if user else 0)


async def test_gone_with_tars(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    await house.stop()
    assert "tars" not in [api.id for api in llm.async_get_apis(hass)]


async def test_who_started_last_answers(hass: HomeAssistant, opened: Tars, admin: str) -> None:
    """As with actions: a second TARS in the same Home Assistant takes over, the first one's end leaves it alone."""
    again = await Tars.async_create(hass)
    await again.async_start()
    await opened.ai.async_stop()
    api = await instance(hass, admin)
    assert [tool.ai for tool in api.tools] == [again.ai] * 3
    await again.async_stop()
    assert "tars" not in [api.id for api in llm.async_get_apis(hass)]


# ------------------------------------------------------------------ what the tools tell


async def test_read(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    result = await call(hass, admin, "tars_read")
    assert not result.error
    home = result.data
    assert home["language"] == "English" and home["floors"] == ["Ground floor", "Upper floor"]
    assert home["room_kinds"]["bath"] == "Bathroom" and home["last_proposal"] is None
    # only the beginning of an id, which is enough to say which one is meant
    short = min((device["id"] for device in home["devices"]), key=len)
    assert 4 <= len(short) < 32 and house.ids["ceiling"] not in json.dumps(home)
    ceiling = next(device for device in home["devices"] if house.ids["ceiling"].startswith(device["id"]))
    assert ceiling == {"id": house.ids["ceiling"][: len(short)], "name": "Ceiling", "kind": "light", "can": "color"}
    assert home["now"]["tars"] == 1 and home["now"]["features"]["guests"] == {"on": False}
    # a sound of its own is not offered yet
    assert set(home["features"]) == set(house.settings["features"]) - {"sound"}
    assert "turn_on" in home["features"]["evening"]["options"]
    assert "You can only propose" in home["guide"]
    # names of rooms and devices, never an entity or a state
    assert "light." not in json.dumps(home["devices"])


async def test_cameras_are_not_listed(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    peephole(hass)
    result = await call(hass, admin, "tars_read")
    assert "Peephole" not in json.dumps(result.data)
    assert not [device for device in result.data["devices"] if device["kind"] == "camera"]
    assert result.data["features"]["camera"]["options"] == {} and "people" not in result.data
    assert "messages" not in result.data and "messages" not in result.data["now"]


def peephole(hass: HomeAssistant) -> None:
    er.async_get(hass).async_get_or_create("camera", "demo", "porch", suggested_object_id="peephole")
    hass.states.async_set("camera.peephole", "idle", {"friendly_name": "Peephole"})


async def test_people_and_cameras_only_once_somebody_has_allowed_it(
    hass: HomeAssistant, house: House, panel: Panel, opened: Tars, admin: str
) -> None:
    peephole(hass)
    wish = {"messages": {"Robin": ["danger", "normal"]}, "features": {"guests": {"shared": ["Hallway"]}}}
    result = await call(hass, admin, "tars_propose", proposal=change(house, **wish))
    assert result.error and all("has to allow this first" in each for each in result.data["problems"])
    # an AI can't allow it itself
    for field in ("whole", "ai_whole", "allow"):
        assert (await call(hass, admin, "tars_propose", proposal=change(house, **{field: True}))).error

    await panel.ask("tars/subscribe")
    assert await panel.ask("tars/ai/allow", whole=True) == {"entrance": "open", "ours": True, "whole": True}
    assert panel.events[-1]["ai"]["whole"] is True
    told = (await call(hass, admin, "tars_read")).data
    assert told["people"] == ["Robin", "Sam"] and told["now"]["messages"]["Robin"] == ["danger"]
    assert [device["name"] for device in told["devices"] if device["kind"] == "camera"] == ["Peephole"]
    # the name of the Wi-Fi, who is at home and where the phones are stay untold all the same
    assert not re.search(r"Gartenhaus|person\.|notify|mobile_app|secret|Secret home", json.dumps(told))
    assert not (await call(hass, admin, "tars_propose", proposal=change(house, **wish))).error
    shown = opened.ai.proposal_view()
    assert shown["settings"]["messages"]["people"] == {"person.robin": ["danger", "normal"], "person.sam": ["normal"]}

    # taken back while it waits: what it says about people can't be accepted any more
    accept = yes(shown, opened.store.revision)
    await panel.ask("tars/ai/allow", whole=False)
    assert opened.ai.proposal_view()["settings"] is None
    assert await panel.ask("tars/proposal/accept", **accept) != {"revision": opened.store.revision}
    assert opened.store.settings["messages"]["people"]["person.robin"] == ["danger"]
    assert "people" not in (await call(hass, admin, "tars_read")).data


async def test_no_private_word_in_anything(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    said = [(await instance(hass, admin)).api_prompt, json.dumps((await call(hass, admin, "tars_read")).data)]
    for proposal in (
        {"tars": 1, "others": {}, "people": [], "guests": {}, "huePaired": True, "names": {"abc": "x"}},
        {"tars": 1, "rooms": [], "features": {"motion": {"rooms": ["Cellar"]}, "guests": {"on": True}}},
        {"tars": 1, "rooms": [{"name": "Attic"}], "features": {"guests": {"on": True}}},
    ):
        for tool in ("tars_check", "tars_propose"):
            said.append(json.dumps((await call(hass, admin, tool, proposal=proposal)).data))
    said += [opened.ai.text(True), opened.ai.text(False)]
    for text in said:
        found = PRIVATE.search(text)
        # the refusals name the fields an AI has sent itself
        assert not found or found[0].lower() in ("huepaired",), text[max(0, found.start() - 80) : found.end() + 80]


async def test_check_stores_nothing(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    result = await call(hass, admin, "tars_check", proposal=change(house, modes={"party": False}))
    assert not result.error and result.data == {"problems": [], "changes": ["mode party can no longer be chosen"]}
    result = await call(hass, admin, "tars_check", proposal=change(house, names={"abc": "x"}))
    assert result.data["problems"] == ['names: there is no device "abc", use the ids of the devices']
    assert opened.ai.waiting is None


async def test_propose(hass: HomeAssistant, house: House, opened: Tars, admin: str) -> None:
    before = (opened.store.revision, opened.store.settings)
    result = await call(hass, admin, "tars_propose", proposal=change(house, modes={"party": False}))
    assert (
        not result.error
        and result.data["proposed"]
        and result.data["changes"] == ["mode party can no longer be chosen"]
    )
    first = opened.ai.waiting
    assert (first["way"], first["changes"]["modes"]) == ("mcp", {"party": False})

    # a text instead of an object is read like a pasted answer
    text = json.dumps(change(house, modes={"away": False}))
    assert not (await call(hass, admin, "tars_propose", proposal=text)).error
    second = opened.ai.waiting
    assert second["changes"]["modes"] == {"away": False} and second["id"] != first["id"]

    result = await call(hass, admin, "tars_propose", proposal=change(house, backup=False))
    assert result.error and not result.data["proposed"] and "is refused" in result.data["problems"][0]
    assert opened.ai.waiting == second
    assert (await call(hass, admin, "tars_propose", proposal=1)).error
    assert (await call(hass, admin, "tars_propose", tars=1)).error
    assert (await call(hass, admin, "tars_read")).data["last_proposal"]["state"] == "waiting"
    assert (opened.store.revision, opened.store.settings) == before
    assert not house.calls


async def test_before_tars_is_set_up(hass: HomeAssistant, web: None, admin: str) -> None:
    tars = await Tars.async_create(hass)
    await tars.async_start()
    assert await tars.ai.async_open()
    for tool, args in (("tars_read", {}), ("tars_propose", {"proposal": {"tars": 1}})):
        result = await call(hass, admin, tool, **args)
        assert result.error and "not set up yet" in result.data["problems"][0]
    assert tars.ai.waiting is None
    await tars.async_stop()


# ------------------------------------------------------------------ the page


async def paste(panel: Panel, **fields: Any) -> dict[str, Any]:
    text = f"Here it is:\n```json\n{json.dumps({'tars': 1, 'say': 'Calmer evenings', **fields})}\n```"
    return await panel.ask("tars/proposal/paste", text=text)


def yes(shown: dict[str, Any], revision: int, *parts: str) -> dict[str, Any]:
    """What the page sends when somebody accepts these parts, or all of them, of what it shows."""
    every = [shown, *shown["fewer"]]
    result = next(x for x in every if x["parts"] == list(parts or shown["parts"]))
    return {"proposal": shown["id"], "revision": revision, "parts": result["parts"], "seal": result["seal"]}


async def test_paste_look_and_accept(house: House, panel: Panel, flat: Tars) -> None:
    await panel.ask("tars/subscribe")
    assert (await panel.ask("tars/get"))["proposal"] is None
    assert await paste(panel, modes={"party": False}, quiet={"from": "21:00"}) == {
        "ok": True, "readable": True, "problems": [],
    }  # fmt: skip
    shown = (await panel.ask("tars/get"))["proposal"]
    assert (shown["way"], shown["say"], shown["parts"]) == ("copy", "Calmer evenings", ["day"])
    assert shown["settings"]["house"]["modes"]["party"] is False
    assert flat.store.settings["house"]["modes"]["party"] is True
    assert panel.events[-1]["proposal"]["id"] == shown["id"]

    revision = flat.store.revision
    accept = yes(shown, revision)
    assert await panel.ask("tars/proposal/accept", **accept) == {
        "revision": revision + 1, "undo": "Proposal of your AI accepted",
    }  # fmt: skip
    assert flat.store.settings == shown["settings"]
    assert panel.events[-1]["proposal"] is None
    assert flat.ai.home(flat.store.settings)["last_proposal"]["state"] == "accepted"
    assert await panel.ask("tars/proposal/accept", **accept) == "not_found"

    back = await panel.ask("tars/undo", revision=revision + 1)
    assert back["settings"]["house"]["modes"]["party"] is True and back["proposal"] is None


def saved(tars: Tars, house: House) -> None:
    """Two scenes somebody has saved in TARS, in the order they want."""
    look = {house.ids["ceiling"]: [True, 40, 2400, None, None]}
    tars.scenes._data = {
        "scenes": {each: {"room": "living_room", "name": each.capitalize(), "looks": look} for each in ("cosy", "late")},
        "order": {"living_room": {"top": ["own/cosy", "own/late"], "more": []}},
    }
    for scene in tars.scenes.saved:
        entry = er.async_get(tars.hass).async_get_or_create("scene", "tars", unique_id(scene), suggested_object_id=f"tars_{scene}")
        tars.hass.states.async_set(entry.entity_id, "unknown", {"friendly_name": scene})


async def test_scenes_come_with_the_yes_and_go_back_with_it(house: House, panel: Panel, flat: Tars) -> None:
    saved(flat, house)
    before = flat.scenes.copy()
    room = {"top": ["Read", "Late"], "saved": {"Read": {"light": {house.ids["shelf"]: {"brightness": 80}}}, "Cosy": None}}
    await paste(panel, scenes={"Living room": room}, picture={"name": "sea"})
    shown = (await panel.ask("tars/get"))["proposal"]
    assert shown["parts"] == ["page"] and "scenes" not in shown["settings"]
    assert shown["scenes"] == [{
        "room": "living_room", "name": "Living room", "new": ["Read"], "gone": ["Cosy"], "light": [], "names": [],
        "top": ["Read", "Late"], "more": [],
    }]  # fmt: skip
    assert flat.scenes.copy() == before

    revision = flat.store.revision
    assert (await panel.ask("tars/proposal/accept", **yes(shown, revision)))["revision"] == revision + 1
    assert [scene["name"] for scene in flat.scenes.saved.values()] == ["Late", "Read"]
    new = next(key for key, scene in flat.scenes.saved.items() if scene["name"] == "Read")
    assert flat.scenes.copy()["order"]["living_room"] == {"top": [f"own/{new}", "own/late"], "more": []}
    assert flat.store.settings["look"]["picture"] == "sea"

    await panel.ask("tars/undo", revision=revision + 1)
    assert flat.scenes.copy() == before and flat.store.settings["look"]["picture"] != "sea"


async def test_the_page_takes_back_the_scenes_of_a_proposal(house: House, panel: Panel, flat: Tars) -> None:
    """It saves the settings of before by itself, whatever else has been changed in between."""
    saved(flat, house)
    before = flat.scenes.copy()
    await paste(panel, scenes={"Living room": {"saved": {"Cosy": None}}})
    shown = flat.ai.proposal_view()
    assert await panel.ask("tars/proposal/back", proposal=shown["id"]) == {"scenes": False}
    await panel.ask("tars/proposal/accept", **yes(shown, flat.store.revision))
    await panel.ask("tars/save", settings=flat.store.settings | {"language": "de"}, revision=flat.store.revision)
    assert await panel.ask("tars/proposal/back", proposal="another") == {"scenes": False}
    assert flat.scenes.copy() != before
    assert await panel.ask("tars/proposal/back", proposal=shown["id"]) == {"scenes": True}
    assert flat.scenes.copy() == before
    assert await panel.ask("tars/proposal/back", proposal=shown["id"]) == {"scenes": False}


async def test_undo_leaves_what_somebody_did_to_the_scenes_since(house: House, panel: Panel, flat: Tars) -> None:
    saved(flat, house)
    await paste(panel, scenes={"Living room": {"saved": {"Cosy": None}}})
    revision = flat.store.revision
    await panel.ask("tars/proposal/accept", **yes(flat.ai.proposal_view(), revision))
    flat.scenes._data["scenes"]["late"]["name"] = "Later"
    now = flat.scenes.copy()
    await panel.ask("tars/undo", revision=revision + 1)
    assert flat.scenes.copy() == now and flat.store.revision == revision + 2


async def test_no_yes_to_scenes_that_are_others_by_now(house: House, panel: Panel, flat: Tars) -> None:
    saved(flat, house)
    await paste(panel, scenes={"Living room": {"saved": {"Cosy": {"name": "Calm"}}}})
    accept = yes(flat.ai.proposal_view(), flat.store.revision)
    # somebody has deleted it in the meantime
    del flat.scenes._data["scenes"]["cosy"]
    before = (flat.scenes.copy(), flat.store.revision)
    assert isinstance(await panel.ask("tars/proposal/accept", **accept), str)
    assert (flat.scenes.copy(), flat.store.revision) == before


async def test_scenes_stay_if_the_settings_cannot_be_saved(
    house: House, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(flat, house)
    before = flat.scenes.copy()
    await paste(panel, scenes={"Living room": {"saved": {"Cosy": None}}})
    shown = flat.ai.proposal_view()

    async def full(*_args: Any) -> int:
        raise OSError("no space left")

    monkeypatch.setattr(flat.store, "async_save", full)
    with pytest.raises(OSError, match="no space"):
        await flat.ai.async_accept(shown["id"], flat.store.revision, shown["parts"], shown["seal"])
    assert flat.scenes.copy() == before and flat.ai.waiting


async def test_accept_only_a_part(house: House, panel: Panel, flat: Tars) -> None:
    await paste(panel, rooms=[{"name": "Office", "devices": [house.ids["desk"]]}], quiet={"from": "21:00"})
    shown = (await panel.ask("tars/get"))["proposal"]
    assert shown["parts"] == ["rooms", "day"]
    before = flat.store.settings
    await panel.ask("tars/proposal/accept", **yes(shown, flat.store.revision, "day"))
    assert flat.store.settings["rooms"] == before["rooms"]
    assert flat.store.settings["messages"]["quiet"]["from"] == 1260
    assert flat.ai.home(flat.store.settings)["last_proposal"]["parts"] == ["day"]


@pytest.mark.parametrize("parts", [[], ["others"], "day", ["day", "day"]])
async def test_parts_are_those_of_the_page(panel: Panel, flat: Tars, parts: Any) -> None:
    await paste(panel, modes={"party": False})
    accept = yes(flat.ai.proposal_view(), flat.store.revision) | {"parts": parts}
    assert await panel.ask("tars/proposal/accept", **accept) == "invalid_format" and flat.ai.waiting


@pytest.mark.parametrize("seal", [None, "", "x" * 64, 5])
async def test_no_yes_without_a_seal(panel: Panel, flat: Tars, seal: Any) -> None:
    await paste(panel, modes={"party": False})
    accept = yes(flat.ai.proposal_view(), flat.store.revision) | {"seal": seal}
    if seal is None:
        del accept["seal"]
    assert await panel.ask("tars/proposal/accept", **accept) == "invalid_format" and flat.ai.waiting


async def test_every_choice_is_told_and_saved_as_told(house: House, panel: Panel, flat: Tars) -> None:
    changes = {
        "rooms": [{"name": "Office", "devices": [house.ids["desk"]]}],
        "quiet": {"from": "21:00"},
        "features": {"motion": {"minutes": 9}},
    }
    before = flat.store.settings
    await paste(panel, **changes)
    shown = (await panel.ask("tars/get"))["proposal"]
    assert shown["parts"] == ["rooms", "day", "features"]
    assert sorted(x["parts"] for x in shown["fewer"]) == sorted(
        [["rooms"], ["day"], ["features"], ["rooms", "day"], ["rooms", "features"], ["day", "features"]]
    )
    results = [shown, *shown["fewer"]]
    assert len({x["seal"] for x in results}) == 7
    # the seal of one choice is no yes to another
    wrong = yes(shown, flat.store.revision, "day") | {"parts": ["rooms", "day"]}
    assert await panel.ask("tars/proposal/accept", **wrong) == "conflict"
    for each in results:
        await flat.store.async_save(before, flat.store.revision)
        await paste(panel, **changes)
        now = flat.ai.proposal_view()
        answer = await panel.ask("tars/proposal/accept", **yes(now, flat.store.revision, *each["parts"]))
        assert answer["revision"] == flat.store.revision
        assert flat.store.settings == each["settings"]
        assert ai.seal(flat.store.settings) == each["seal"]


async def test_what_changes_nothing_shows_the_present_state(panel: Panel, flat: Tars) -> None:
    await paste(panel, modes={"party": True})
    shown = flat.ai.proposal_view()
    assert (shown["settings"], shown["parts"], shown["fewer"]) == (flat.store.settings, [], [])


async def test_yes_only_to_the_result_that_was_seen(
    hass: HomeAssistant, house: House, panel: Panel, flat: Tars
) -> None:
    """A device that was missing comes back in between, and the same proposal leads to something else."""
    lamp, registry = house.ids["shelf"], er.async_get(hass)
    registry.async_update_entity(house.entity("shelf"), disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()
    # the AI reads the home without the lamp, and gives the same rooms back with one more
    rooms = flat.ai.home(flat.store.settings)["now"]["rooms"]
    await paste(panel, rooms=[*rooms, {"name": "Nook", "devices": []}])
    seen, before = await panel.ask("tars/get"), flat.store.settings
    assert seen["proposal"]["settings"]["devices"][lamp]["room"] == "living_room"

    registry.async_update_entity(house.entity("shelf"), disabled_by=None)
    hass.states.async_set(house.entity("shelf"), "on", {"supported_color_modes": ["brightness"]})
    await hass.async_block_till_done()
    assert await panel.ask("tars/proposal/accept", **yes(seen["proposal"], seen["revision"])) == "conflict"
    assert flat.store.settings == before and flat.ai.waiting

    # the page looks again: now it is told, together with the device
    seen = await panel.ask("tars/get")
    assert lamp in [device["id"] for device in seen["inventory"]["devices"]]
    assert "room" not in seen["proposal"]["settings"]["devices"][lamp]
    assert (await panel.ask("tars/proposal/accept", **yes(seen["proposal"], seen["revision"])))["revision"]
    assert flat.store.settings == seen["proposal"]["settings"]


async def test_other_news_do_not_work_it_out_again(
    house: House, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    worked: list[int] = []
    ways = proposals.ways
    monkeypatch.setattr(proposals, "ways", lambda *given: worked.append(1) or ways(*given))
    await panel.ask("tars/subscribe")
    await paste(panel, modes={"party": False})
    first = flat.ai.proposal_view()
    for _ in range(3):
        await flat.store.async_set_place({"page": "rooms", "done": True})
    assert len(panel.events) >= 4 and len(worked) == 1 and flat.ai.proposal_view() == first
    # other settings, other devices, another proposal: each once
    await house.save()
    flat.ai.proposal_view()
    assert len(worked) == 2
    house.lamp("new", "study")
    flat.ai.proposal_view()
    assert len(worked) == 3
    await paste(panel, modes={"party": False})
    assert flat.ai.proposal_view()["id"] != first["id"] and len(worked) == 4


async def test_yes_only_to_what_has_been_seen(house: House, panel: Panel, flat: Tars) -> None:
    await paste(panel, modes={"party": False})
    seen = flat.ai.proposal_view()
    await paste(panel, modes={"away": False})
    # another proposal has come
    assert await panel.ask("tars/proposal/accept", **yes(seen, flat.store.revision)) == "conflict"
    assert await panel.ask("tars/proposal/decline", proposal=seen["id"]) == "conflict"
    seen = flat.ai.proposal_view()
    # the settings have changed
    old = flat.store.revision
    await house.save()
    assert await panel.ask("tars/proposal/accept", **yes(seen, old)) == "conflict"
    assert flat.ai.waiting["id"] == seen["id"] and flat.store.settings["house"]["modes"]["away"] is True


async def test_it_goes_onto_the_settings_as_they_are_then(house: House, panel: Panel, flat: Tars) -> None:
    await paste(panel, modes={"party": False})
    house.settings["house"]["hold"] = "hour"
    await house.save()
    await panel.ask("tars/proposal/accept", **yes(flat.ai.proposal_view(), flat.store.revision))
    house_now = flat.store.settings["house"]
    assert house_now["hold"] == "hour" and house_now["modes"]["party"] is False


async def test_a_proposal_that_does_not_fit_any_more(house: House, panel: Panel, flat: Tars) -> None:
    await paste(panel, features={"climate": {"rooms": ["Study"]}})
    seen = flat.ai.proposal_view()
    for room in house.settings["rooms"]:
        if room["id"] == "study":
            room["name"] = "Office"
    await house.save()
    shown = (await panel.ask("tars/get"))["proposal"]
    assert (shown["settings"], shown["parts"], shown["seal"], shown["fewer"]) == (None, [], None, [])
    revision = flat.store.revision
    answer = await panel.ask("tars/proposal/accept", **yes(seen, revision))
    assert answer == "invalid_settings" and flat.store.revision == revision and flat.ai.waiting


async def test_decline(panel: Panel, flat: Tars) -> None:
    assert await panel.ask("tars/proposal/decline") == "not_found"
    await paste(panel, modes={"party": False})
    revision = flat.store.revision
    assert await panel.ask("tars/proposal/decline", proposal=flat.ai.waiting["id"]) is None
    assert flat.ai.waiting is None and flat.store.revision == revision
    assert flat.ai.home(flat.store.settings)["last_proposal"]["state"] == "declined"


async def test_what_cannot_be_pasted(panel: Panel, flat: Tars) -> None:
    answer = await panel.ask("tars/proposal/paste", text="I could not do it")
    assert (answer["ok"], answer["readable"], len(answer["problems"])) == (False, False, 1)
    answer = await paste(panel, others={}, names={"abc": "x"})
    assert (answer["ok"], answer["readable"], len(answer["problems"])) == (False, True, 2)
    assert flat.ai.waiting is None


async def test_the_waiting_proposal_survives_a_restart(house: House, panel: Panel, flat: Tars) -> None:
    await paste(panel, modes={"party": False})
    waiting = flat.ai.waiting
    again = await house.restart()
    assert again.ai.waiting == waiting


async def test_the_text_to_copy(house: House, panel: Panel, flat: Tars) -> None:
    text = (await panel.ask("tars/ai", copy=True))["text"]
    assert text.startswith("Help me set up TARS") and "Here is my home:" in text
    assert house.ids["desk"][:4] in text and house.ids["desk"] not in text
    home = json.loads(text.partition("Here is my home:\n")[2])
    assert home == {key: value for key, value in flat.ai.home(flat.store.settings).items() if key != "last_proposal"}
    short = (await panel.ask("tars/ai", copy=False))["text"]
    assert "tars_propose" in short and house.ids["desk"][:4] not in short and "tars_propose" not in text

    house.settings["language"] = "de"
    await house.save()
    text = (await panel.ask("tars/ai", copy=True))["text"]
    assert text.startswith("Hilf mir, TARS") and "Sprich Deutsch" in text and "Das ist mein Zuhause:" in text
    assert ai.guide("de") in (await panel.ask("tars/ai", copy=False))["text"]


async def test_nothing_said_is_logged(
    hass: HomeAssistant, panel: Panel, opened: Tars, admin: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, "custom_components.tars")
    await paste(panel, say="Secretword", rooms=[{"name": "Secretword"}])
    await paste(panel, say="Secretword", names={"Secretword": "Secretword"})
    await panel.ask("tars/proposal/paste", text="Secretword {")
    await call(hass, admin, "tars_propose", proposal={"tars": 1, "Secretword": 1})
    await panel.ask("tars/proposal/decline")
    ours = [record.getMessage() for record in caplog.records if record.name.startswith("custom_components.tars")]
    assert "A proposal came" in ours and "A proposal was refused" in ours
    assert "Secretword" not in " ".join(ours)


# ------------------------------------------------------------------ the entrance


async def test_opening_adds_a_narrow_entrance(
    hass: HomeAssistant, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    at_setup: list[dict[str, Any]] = []
    setup = mcp_server.async_setup_entry

    async def watched(hass: HomeAssistant, entry: Any) -> Any:
        at_setup.append(dict(entry.data))
        return await setup(hass, entry)

    monkeypatch.setattr(mcp_server, "async_setup_entry", watched)
    await panel.ask("tars/subscribe")
    assert (await panel.ask("tars/get"))["ai"] == {"entrance": "closed", "ours": False, "whole": False}
    assert await panel.ask("tars/ai/open") == {"entrance": "open", "ours": True, "whole": False}
    # narrow before it was set up: there was no moment in which it served more
    assert at_setup == [NARROW]
    [entry] = mcp_entries(hass)
    assert (dict(entry.data), entry.title) == (NARROW, "TARS")
    assert panel.events[-1]["ai"] == {"entrance": "open", "ours": True, "whole": False}
    assert await panel.ask("tars/ai/open") == {"entrance": "open", "ours": True, "whole": False}
    assert len(mcp_entries(hass)) == 1

    assert await panel.ask("tars/ai/close") == {"entrance": "closed", "ours": False, "whole": False}
    assert mcp_entries(hass) == []
    assert await panel.ask("tars/ai/close") == {"entrance": "closed", "ours": False, "whole": False}


def test_the_home_is_short_enough_to_be_pasted() -> None:
    home = {
        "devices": [{"id": f"{n:04x}", "name": f"Lamp {n}", "kind": "light"} for n in range(150)],
        "now": {"hidden": []},
    }
    text = ai.lines(home)
    assert json.loads(text) == home
    # one device in one line
    assert len(text.splitlines()) < 160 and len(text) < 9000


async def test_no_half_open_dialog_stays_behind(
    hass: HomeAssistant, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later Home Assistant may ask something first. That is for the person, not for TARS."""

    async def asks(self: Any, user_input: Any = None) -> Any:
        return self.async_show_form(step_id="user")

    monkeypatch.setattr(
        "homeassistant.components.mcp_server.config_flow.ModelContextServerProtocolConfigFlow.async_step_user", asks
    )
    assert await panel.ask("tars/ai/open") == "not_possible"
    assert hass.config_entries.flow.async_progress() == []
    assert mcp_entries(hass) == []


async def by_hand(hass: HomeAssistant) -> Any:
    """A person adds the integration in Home Assistant."""
    result = await hass.config_entries.flow.async_init("mcp_server", context={"source": SOURCE_USER}, data={})
    await hass.async_block_till_done()
    return result["result"]


async def test_an_entrance_that_was_there_stays_as_it_is(
    hass: HomeAssistant, panel: Panel, flat: Tars, admin: str
) -> None:
    entry = await by_hand(hass)
    before = (dict(entry.data), entry.title)
    assert entry.data["all_llm_apis"] is True
    assert await panel.ask("tars/ai/open") == {"entrance": "open", "ours": False, "whole": False}
    assert (await instance(hass, admin)).tools
    assert await panel.ask("tars/ai/close") == "not_possible"
    await integration.async_remove_entry(hass, SimpleNamespace())
    assert mcp_entries(hass) == [entry] and (dict(entry.data), entry.title) == before


async def options(hass: HomeAssistant, entry: Any) -> None:
    hass.config_entries.async_update_entry(entry, data={**entry.data, "llm_hass_api": ["tars", "assist"]})


async def renamed(hass: HomeAssistant, entry: Any) -> None:
    hass.config_entries.async_update_entry(entry, title="Mine")


async def switched_off(hass: HomeAssistant, entry: Any) -> None:
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)


@pytest.mark.parametrize("touched", [options, renamed, switched_off])
async def test_one_that_somebody_changed_is_theirs(
    hass: HomeAssistant, house: House, panel: Panel, opened: Tars, touched: Any
) -> None:
    [entry] = mcp_entries(hass)
    await touched(hass, entry)
    await hass.async_block_till_done()
    view = (await panel.ask("tars/get"))["ai"]
    assert view["ours"] is False
    assert not await opened.ai.async_close()
    await house.stop()
    await integration.async_remove_entry(hass, SimpleNamespace())
    assert mcp_entries(hass) == [entry]


async def test_an_entrance_that_does_not_run_can_not_be_opened(hass: HomeAssistant, panel: Panel, flat: Tars) -> None:
    entry = await by_hand(hass)
    await switched_off(hass, entry)
    assert (await panel.ask("tars/get"))["ai"] == {"entrance": "unavailable", "ours": False, "whole": False}
    assert await panel.ask("tars/ai/open") == "not_possible"
    assert entry.disabled_by and entry.data["all_llm_apis"] is True


async def test_taken_back_with_tars(hass: HomeAssistant, house: House, opened: Tars) -> None:
    await house.stop()
    await integration.async_remove_entry(hass, SimpleNamespace())
    assert mcp_entries(hass) == []


async def test_still_ours_after_a_restart(hass: HomeAssistant, house: House, opened: Tars) -> None:
    again = await house.restart()
    assert again.ai.view() == {"entrance": "open", "ours": True, "whole": False}


async def test_no_entrance_in_this_home_assistant(
    hass: HomeAssistant, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ai, "find_spec", lambda name: None)
    await flat.ai.async_load()
    assert (await panel.ask("tars/get"))["ai"] == {"entrance": "unavailable", "ours": False, "whole": False}
    assert await panel.ask("tars/ai/open") == "not_possible"
    assert mcp_entries(hass) == []


async def test_an_entrance_that_can_not_be_narrowed_is_taken_away(
    hass: HomeAssistant, panel: Panel, flat: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(flat.ai, "_narrow", lambda change, entry: None)
    assert await panel.ask("tars/ai/open") == "not_possible"
    assert mcp_entries(hass) == []
    assert flat.ai.view() == {"entrance": "closed", "ours": False, "whole": False}
