"""tars/camera/…, cameras/commands.py: who is answered, and what nobody ever gets. See docs/cameras.md."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import jwt
import pytest
import pytest_asyncio
from conftest import Clock
from homeassistant.auth.const import GROUP_ID_USER
from test_cameras_who import NAMES, NOT_ALLOWED, PERSONAS, Household, Page, cameras, family  # noqa: F401, fixtures

SUBSCRIBE = "tars/camera"
# a valid message for every command. A new command without one here makes the tests fail. "?" stands for a real report.
VALID: dict[str, dict[str, Any]] = {
    "tars/camera/list": {"count": 40},
    "tars/camera/times": {"since": 0, "until": 10_000_000_000},
    "tars/camera/one": {"report": "?"},
    "tars/camera/done": {"ids": ["?"], "on": True},
    "tars/camera/again": {"report": "?"},
    "tars/camera/delete": {"ids": ["?"]},
    "tars/camera/older": {"months": 1},
    "tars/camera/space": {},
    "tars/camera/export": {"ids": ["?"]},
    "tars/camera/test": {},
}
KEEPS = ("delete", "older", "space", "export", "test")
CHOSEN_WHO_MAY = [name for name, (watches, keeps) in PERSONAS.items() if watches and not keeps]
MEGABYTE = "a" * 1_000_000
NAN, INFINITY = float("nan"), float("inf")
WRONG: list[tuple[str, dict[str, Any]]] = [
    *(("list", {"count": count}) for count in (0, -1, 501, 10**30, 1.5, 1.0, True, False, "1", None, NAN, INFINITY, [1])),
    *(("list", {key: value}) for key in ("before", "since") for value in (-1, 1e12, NAN, -INFINITY, True, "0", None, [])),
    ("list", {"open": 1}),
    ("list", {"open": "false"}),
    *(("times", {"since": value, "until": 1}) for value in (-1, NAN, INFINITY, True, "1", None, 10**30)),
    ("times", {"since": 1}),
    ("times", {"until": 1}),
    *(
        (command, {"report": value})
        for command in ("one", "again")
        for value in ("", "a" * 65, MEGABYTE, 1, True, None, ["a"], {"a": 1})
    ),
    *(("done", {"on": on}) for on in (1, 0, "true", None)),
    *(
        (command, {"ids": ids} | ({"on": True} if command == "done" else {}))
        for command in ("done", "delete", "export")
        for ids in ([], ["a"] * 20_001, "a", [1], [""], [MEGABYTE], [None], {"a": 1}, None)
    ),
    *(("older", {"months": months}) for months in (2, -1, 13, 1.0, 3.5, True, False, "1", None, NAN, [1])),
    *(("export", {"camera": value, "since": 0, "until": 1}) for value in ("", MEGABYTE, 1, None)),
    *(("export", {"camera": "a", "since": value, "until": value}) for value in (-1, NAN, INFINITY, True, "1")),
    ("test", {"cameras": 1}),
]


def filled(values: dict[str, Any], report: str) -> dict[str, Any]:
    return {key: report if value == "?" else [report] if value == ["?"] else value for key, value in values.items()}


class Ready:
    """The family, one report with photo and video, and a server that answers."""

    def __init__(self, family: Household, report: dict[str, Any]) -> None:
        self.family, self.hass, self.report = family, family.hass, report

    @property
    def feature(self):
        return self.family.cameras.feature

    def untouched(self) -> None:
        assert [each["id"] for each in self.family.cameras.reports] == [self.report["id"]]
        assert self.report["done"] is None and self.report["takes"][0]["state"] == "there"
        assert self.report["takes"][0]["video"] and not self.feature.exports
        assert len(self.family.cameras.files()) == 2 * len(self.report["takes"])


@pytest_asyncio.fixture
async def ready(family: Household, clock: Clock) -> Ready:
    await family.move_in()
    return Ready(family, await family.filmed(clock))


async def unknown(page: Page) -> dict[str, Any]:
    """What Home Assistant answers to a command nobody has ever registered."""
    answer = await page.answer("tars/camera/nothing")
    assert answer["error"] == {"code": "unknown_command", "message": "Unknown command."}
    return answer


def test_every_command_is_known_here(ready: Ready) -> None:
    registered = {name for name in ready.hass.data["websocket_api"] if name.startswith("tars/camera")}
    assert registered == set(VALID) | {SUBSCRIBE}


# ====================================================================== who is answered


@pytest.mark.parametrize("who", NOT_ALLOWED)
async def test_to_everybody_else_no_command_exists(ready: Ready, who: str) -> None:
    page = ready.family.page(who)
    never = await unknown(page)
    for command, values in VALID.items():
        good = filled(values, ready.report["id"])
        # also not by what is said about a message that is wrong: that would tell that somebody is there to read it
        junk = [good, {}, good | {"extra": 1}, {key: None for key in good}, {key: MEGABYTE for key in good}]
        for message in junk:
            assert await page.answer(command, **message) == never, (command, str(message)[:80])
    for command, message in WRONG:
        assert await page.answer(f"tars/camera/{command}", **message) == never, (command, str(message)[:80])
    ready.untouched()


@pytest.mark.parametrize("who", CHOSEN_WHO_MAY)
async def test_what_only_administrators_may(ready: Ready, who: str) -> None:
    page = ready.family.page(who)
    never = await unknown(page)
    for command in KEEPS:
        good = filled(VALID[f"tars/camera/{command}"], ready.report["id"])
        for message in (good, {}, good | {"extra": 1}):
            assert await page.answer(f"tars/camera/{command}", **message) == never, command
    for command, message in WRONG:
        if command in KEEPS:
            assert await page.answer(f"tars/camera/{command}", **message) == never, command
    ready.untouched()


@pytest.mark.parametrize("who", ["admin", "owner"])
async def test_every_command_answers_an_administrator(ready: Ready, who: str) -> None:
    page = ready.family.page(who)
    for command, values in VALID.items():
        answer = await page.answer(command, **filled(values, ready.report["id"]))
        assert answer["success"], (command, answer)
    await ready.family.cameras.until(lambda: all(each["state"] != "running" for each in ready.feature.exports.values()))


async def test_chosen_people_may_look_and_tick_off(ready: Ready) -> None:
    for who in CHOSEN_WHO_MAY:
        page = ready.family.page(who)
        for command, values in VALID.items():
            if command.rsplit("/", 1)[1] not in KEEPS:
                assert (await page.answer(command, **filled(values, ready.report["id"])))["success"], (who, command)


@pytest.mark.parametrize("why", ["feature off", "not started", "stopped"])
async def test_without_cameras_there_are_no_commands(ready: Ready, why: str) -> None:
    family = ready.family
    if why == "feature off":
        await family.feature_off()
    elif why == "not started":
        await family.not_started()
    else:
        await family.house.stop()
    for who in ("owner", "alex"):
        page = family.page(who)
        never = await unknown(page)
        for command, values in VALID.items():
            assert await page.answer(command, **filled(values, ready.report["id"])) == never, (who, command)
        assert await page.ask(SUBSCRIBE) is None
        assert page.events == [None]


# ====================================================================== wrong values


async def test_wrong_values_do_nothing(ready: Ready) -> None:
    page = ready.family.page("admin")
    for command, message in WRONG:
        answer = await page.ask(f"tars/camera/{command}", **message)
        assert answer == "invalid_format", (command, str(message)[:80], answer)
    for command, values in VALID.items():
        assert await page.ask(command, **filled(values, ready.report["id"]) | {"extra": 1}) == "invalid_format", command
    ready.untouched()


async def test_ids_that_are_nobodys(ready: Ready) -> None:
    page = ready.family.page("admin")
    take = ready.report["takes"][0]
    ids = ["20260610-120000-000000", take["key"], take["camera"], "../../x", "%2e%2e%2f", "a\x00b", "__proto__"]
    for each in ids:
        assert await page.ask("tars/camera/one", report=each) is None
        assert await page.ask("tars/camera/again", report=each) == {"ok": False}
    assert await page.ask("tars/camera/done", ids=ids, on=True) == {"ids": []}
    assert await page.ask("tars/camera/delete", ids=ids) == {"count": 0}
    assert await page.ask("tars/camera/export", ids=ids) == "none"
    assert await page.ask("tars/camera/export") == "none"
    assert await page.ask("tars/camera/export", camera="../x", since=0, until=1) == "no_recorder"
    assert await page.ask("tars/camera/done", on=False) == "none"
    # many are fine, up to the limit
    assert await page.ask("tars/camera/done", ids=ids[:1] * 20_000, on=True) == {"ids": []}
    ready.untouched()


async def test_a_disk_that_refuses_says_nothing_about_the_files(
    ready: Ready, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Left to Home Assistant, the log would get the whole name of a file, with the part no browser is ever told."""
    path = ready.feature.shelf.video(ready.report, ready.report["takes"][0])

    def refuse(*_: Any) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(ready.feature.shelf, "remove", refuse)
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    assert await ready.family.page("admin").ask("tars/camera/delete", ids=[ready.report["id"]]) == "place"
    assert "PermissionError" in caplog.text
    for secret in (str(path), path.name, ready.report["takes"][0]["key"], *NAMES):
        assert secret not in caplog.text


# ====================================================================== what somebody gets


async def test_what_a_chosen_person_gets(ready: Ready, caplog: pytest.LogCaptureFixture) -> None:
    family, report = ready.family, ready.report
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    page = family.page("alex")
    await page.ask(SUBSCRIBE)
    got = [page.events[-1]]
    for command, values in VALID.items():
        if command.rsplit("/", 1)[1] not in KEEPS:
            got.append(await page.ask(command, **filled(values, report["id"])))
    got.append(await page.ask("tars/camera/list", count=500))
    text = json.dumps(got)

    assert '"keep"' not in text
    assert set(re.findall(r'"entity": "([^"]*)"', text)) == {"camera.hall_camera", "camera.study_camera"}
    for domain in ("binary_sensor.", "sensor.", "person.", "switch.", "light."):
        assert domain not in text, domain
    # the sensor of a report is nobody's business. Doors and windows are listed apart, by their id, not their entity.
    assert family.house.ids["hall_motion"] not in text
    for take in report["takes"]:
        assert take["key"] not in text
    for part in (".jpg", ".mp4", ".zip", ".tars", str(family.cameras.media), ready.feature.shelf.folder.name):
        assert part not in text, part

    # every address is signed for this sign-in and nobody else's, for 12 hours
    addresses = re.findall(r'"(/api/tars/camera/[^"]*)"', text)
    assert addresses
    for address in addresses:
        claims = jwt.decode(address.partition("authSig=")[2], options={"verify_signature": False})
        assert claims["iss"] == family.tokens["alex"].id
        assert claims["exp"] - claims["iat"] == 12 * 3600
        assert claims["path"] == address.partition("?")[0]
    for secret in ("authSig", *NAMES):
        assert secret not in caplog.text, secret


async def test_only_administrators_get_what_is_about_keeping(ready: Ready) -> None:
    admin, chosen = ready.family.page("admin"), ready.family.page("alex")
    await admin.ask("tars/camera/export", ids=[ready.report["id"]])
    await ready.family.cameras.until(lambda: all(each["state"] == "ready" for each in ready.feature.exports.values()))
    await admin.ask(SUBSCRIBE)
    await chosen.ask(SUBSCRIBE)
    assert admin.events[-1]["keep"]["exports"][0]["url"].startswith("/api/tars/camera/export/")
    assert "keep" not in chosen.events[-1] and "export" not in str(chosen.events[-1])


async def test_which_cameras_lose_their_videos_is_told_to_administrators_only(ready: Ready, clock: Clock) -> None:
    """The settings name them, and the settings are for administrators. A report only says that its own video is gone."""
    for take in (report := await ready.family.filmed(clock, "Study"))["takes"]:
        ready.feature.book.lost(take)
        take["video"] = 0
    assert (await ready.family.page("admin").ask("tars/camera/space"))["lost"] == ["Hall camera", "Study camera"]
    for who in CHOSEN_WHO_MAY:
        page = ready.family.page(who)
        assert await page.answer("tars/camera/space") == await unknown(page)
        await page.ask(SUBSCRIBE)
        assert "lost" not in page.events[-1]
        shown = await page.ask("tars/camera/one", report=report["id"])
        assert [take["lost"] for take in shown["takes"]] == ["sound", "sound"]


async def test_a_connection_without_a_sign_in_gets_addresses_that_open_nothing(ready: Ready) -> None:
    shown = await ready.family.page(user=ready.family.users["owner"]).ask("tars/camera/one", report=ready.report["id"])
    assert "authSig" not in str(shown)


# ====================================================================== the subscription


@pytest.mark.parametrize("who", NOT_ALLOWED)
async def test_everybody_else_hears_nothing_but_null(ready: Ready, clock: Clock, who: str) -> None:
    page = ready.family.page(who)
    assert await page.ask(SUBSCRIBE) is None
    await ready.family.filmed(clock, "Study")
    await ready.family.page("admin").ask("tars/camera/done", on=True)
    await clock.on(seconds=2)
    await ready.family.feature_off()
    await clock.on(seconds=2)
    assert page.events == [None]


@pytest.mark.parametrize(
    ("who", "why"),
    [
        ("alex", "taken off the list"),
        ("admin", "a normal user"),
        ("owner", "feature off"),
        ("alex", "feature off"),
        ("alex", "not started"),
        ("alex", "another user"),
        ("alex", "no person any more"),
    ],
)
async def test_an_open_page_hears_null_at_once(ready: Ready, who: str, why: str) -> None:
    family = ready.family
    page = family.page(who)
    await page.ask(SUBSCRIBE)
    assert page.events[-1]["cameras"]
    if why == "taken off the list":
        await family.choose("reader")
    elif why == "a normal user":
        await ready.hass.auth.async_update_user(family.users[who], group_ids=[GROUP_ID_USER])
    elif why == "feature off":
        await family.feature_off()
    elif why == "not started":
        await family.not_started()
    elif why == "another user":
        ready.hass.states.async_set("person.alex", "home", {"user_id": family.users["sam"].id})
    else:
        ready.hass.states.async_remove("person.alex")
    await ready.hass.async_block_till_done()
    # no time has passed
    assert page.events[-1] is None
    assert await page.ask("tars/camera/one", report=ready.report["id"]) == "unknown_command"


async def test_an_administrator_who_stays_chosen_no_longer_gets_what_is_about_keeping(
    ready: Ready, clock: Clock
) -> None:
    family = ready.family
    await family.choose("admin")
    page = family.page("admin")
    await page.ask(SUBSCRIBE)
    assert "keep" in page.events[-1]
    await ready.hass.auth.async_update_user(family.users["admin"], group_ids=[GROUP_ID_USER])
    await clock.on(seconds=1)
    assert "keep" not in page.events[-1] and page.events[-1]["cameras"]


@pytest.mark.parametrize("why", ["chosen", "an administrator", "the user of a chosen person"])
async def test_an_open_page_gets_the_cameras_as_soon_as_somebody_may(ready: Ready, clock: Clock, why: str) -> None:
    family = ready.family
    page = family.page("sam")
    await page.ask(SUBSCRIBE)
    assert page.events == [None]
    if why == "chosen":
        await family.choose("sam")
    elif why == "an administrator":
        await ready.hass.auth.async_update_user(family.users["sam"], group_ids=["system-admin"])
    else:
        ready.hass.states.async_set("person.alex", "home", {"user_id": family.users["sam"].id})
    await clock.on(seconds=1)
    assert page.events[-1]["cameras"]


@pytest.mark.parametrize("how", ["unsubscribes", "closes", "is removed"])
async def test_nothing_reaches_a_connection_after_it_has_left(ready: Ready, clock: Clock, how: str) -> None:
    family = ready.family
    page = family.page("alex")
    connection = page.connection
    # as Home Assistant does it for every websocket
    connection._cancel_ws = connection.async_handle_close
    ready.hass.auth.async_register_revoke_token_callback(family.tokens["alex"].id, connection.async_auth_revoked)
    await page.ask(SUBSCRIBE)
    subscription = page.id
    # something is waiting to be told
    await page.ask("tars/camera/done", ids=[ready.report["id"]], on=True)
    heard = len(page.heard)
    if how == "unsubscribes":
        connection.subscriptions.pop(subscription)()  # what unsubscribe_events does
    elif how == "closes":
        connection.async_handle_close()
    else:
        await ready.hass.auth.async_remove_user(family.users["alex"])
    await clock.on(seconds=5)
    family.cameras.feature.async_tell()
    await clock.on(seconds=5)
    assert len(page.heard) == heard
