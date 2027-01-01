"""Switch-off timer, see docs/features.md."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import conftest
import pytest
from conftest import BERLIN, WEDNESDAY_NOON
from homeassistant.core import Context
from house import House, listeners, timers

PERSON = Context(user_id="somebody")
DEVICES = ("heater", "tv", "fan")


@pytest.fixture
async def flat(house: House) -> House:
    house.socket("heater", "bathroom", state="on")
    house.tv("tv", "living_room")
    house.socket("fan", "study", state="off")
    house.socket("kettle", "kitchen", state="on")  # not chosen
    return house


async def begin(house: House, *chosen: str, **more) -> None:
    await house.begin("timer", timer={"devices": [house.ids[name] for name in chosen or DEVICES]}, **more)


def put(house: House, name: str, minutes: int | None) -> bool:
    return house.feature("timer").set(house.ids[name], minutes)


def ends(house: House) -> dict[str, datetime]:
    names = {device: name for name, device in house.ids.items()}
    return {names[device]: end for device, end in house.feature("timer").ends.items()}


def turned_off(house: House) -> list[str]:
    return [name for _, action, names, _ in house.calls if action.endswith("turn_off") for name in names]


def in_minutes(minutes: float) -> datetime:
    return WEDNESDAY_NOON + timedelta(minutes=minutes)


@pytest.mark.parametrize("name", ["heater", "tv"])
async def test_at_the_end_the_device_goes_off(flat: House, clock, name: str) -> None:
    await begin(flat)
    assert put(flat, name, 30)
    assert ends(flat) == {name: in_minutes(30)} and ends(flat)[name].tzinfo == UTC
    await clock.to(in_minutes(29.9))
    assert flat.now(name).state != "off" and flat.calls == []
    await clock.to(in_minutes(30))
    assert flat.now(name).state == "off" and ends(flat) == {}
    await clock.on(hours=1)
    assert turned_off(flat) == [name] and flat.messages() == []


async def test_a_socket_of_hue_goes_off_as_any_other(flat: House, clock) -> None:
    """Hue shows it as a light. It is no lamp once somebody has said so, and then light leaves it alone."""
    flat.lamp("printer", "study", can="on", state="on", lamp=False)
    flat.lamp("bulb", "study", can="on", state="on")
    await begin(flat, "printer", "bulb")
    assert put(flat, "printer", 30) and not put(flat, "bulb", 30)
    await clock.to(in_minutes(30))
    assert turned_off(flat) == ["printer"] and flat.on("bulb")


async def test_a_new_time_replaces_the_old_one_and_none_cancels(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    put(flat, "heater", 60)
    await clock.to(in_minutes(45))
    assert flat.on("heater")
    assert put(flat, "heater", 5)
    await clock.to(in_minutes(50))
    assert not flat.on("heater")
    await flat.set("heater", "on", by=PERSON)
    put(flat, "heater", 5)
    assert put(flat, "heater", None) and put(flat, "heater", None)
    await clock.on(hours=2)
    assert flat.on("heater") and ends(flat) == {}


@pytest.mark.parametrize(("name", "off"), [("heater", "off"), ("tv", "off"), ("tv", "standby")])
async def test_switched_off_before_and_the_timer_is_gone(flat: House, clock, name: str, off: str) -> None:
    await begin(flat)
    put(flat, name, 30)
    await flat.set(name, off, by=PERSON)
    assert ends(flat) == {}
    await flat.set(name, "on", by=PERSON)
    await clock.on(hours=2)
    assert flat.on(name) and flat.calls == []


async def test_out_of_reach_in_between_does_not_cancel_it(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "tv", 30)
    put(flat, "heater", 30)
    await flat.set("tv", "unavailable")
    await flat.set("heater", "unavailable")
    assert set(ends(flat)) == {"tv", "heater"}
    await flat.set("tv", "playing")
    await flat.set("heater", "on")
    await clock.to(in_minutes(30))
    assert sorted(turned_off(flat)) == ["heater", "tv"]


async def test_a_device_that_is_off_is_switched_on_in_the_same_breath(flat: House, clock) -> None:
    await begin(flat)
    assert put(flat, "fan", 30)
    # still off, and that does not count
    await flat.set("fan", "unavailable")
    await flat.set("fan", "off")
    assert set(ends(flat)) == {"fan"}
    await flat.set("fan", "on", by=PERSON)
    await flat.set("fan", "off", by=PERSON)
    assert ends(flat) == {}


async def test_never_switched_on_it_just_runs_out(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "fan", 30)
    await clock.to(in_minutes(31))
    assert ends(flat) == {} and flat.calls == [] and flat.messages() == []


@pytest.mark.parametrize("trouble", ["unavailable", "silent", "broken"])
@pytest.mark.parametrize(
    ("language", "text"), [("en", "Heater did not switch off."), ("de", "Heater ist nicht ausgegangen.")]
)
async def test_it_keeps_trying_and_then_says_so(flat: House, clock, trouble: str, language: str, text: str) -> None:
    flat.settings["language"] = language
    await begin(flat)
    put(flat, "heater", 30)
    if trouble == "unavailable":
        await flat.set("heater", "unavailable")
    else:
        getattr(flat, trouble).add("heater")
    await clock.to(in_minutes(39.9))
    assert flat.messages() == [] and set(ends(flat)) == {"heater"}
    if trouble != "unavailable":
        # every 30 seconds
        assert len(turned_off(flat)) == 20
    await clock.to(in_minutes(40.5))
    assert flat.messages() == [("normal", text)] and ends(flat) == {}
    assert flat.tars.messages.items[0]["tag"] == f"tars_timer_{flat.ids['heater']}"
    tried = len(flat.calls)
    await clock.on(hours=1)
    assert len(flat.calls) == tried and len(flat.messages()) == 1


@pytest.mark.parametrize("over", ["it goes off", "a new time", "cancelled", "off during a restart"])
async def test_the_message_goes_when_it_is_over(flat: House, clock, over: str) -> None:
    await begin(flat)
    put(flat, "heater", 1)
    flat.silent.add("heater")
    await clock.to(in_minutes(12))
    assert flat.messages()
    flat.silent.clear()
    if over == "it goes off":
        await flat.set("heater", "unavailable")
        assert flat.messages()
        await flat.set("heater", "off")
    elif over == "off during a restart":
        await flat.restart(flat.set("heater", "off"))
    else:
        put(flat, "heater", 30 if over == "a new time" else None)
    await clock.on(seconds=1)
    assert flat.messages() == []


async def test_the_message_is_still_cleared_after_a_restart(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 1)
    flat.silent.add("heater")
    await clock.to(in_minutes(12))
    await flat.restart()
    assert len(flat.messages()) == 1
    await flat.set("heater", "off", by=PERSON)
    assert flat.messages() == []


async def test_it_comes_back_while_still_trying(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    await flat.set("heater", "unavailable")
    await clock.to(in_minutes(35))
    await flat.set("heater", "on")
    await clock.on(seconds=30)
    assert not flat.on("heater") and ends(flat) == {} and flat.messages() == []


async def test_a_restart_does_not_stop_it(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    await flat.restart(clock.to(in_minutes(10)))
    assert ends(flat) == {"heater": in_minutes(30)}
    await clock.to(in_minutes(29.9))
    assert flat.on("heater")
    await clock.to(in_minutes(30))
    assert not flat.on("heater")


async def test_run_out_while_home_assistant_was_off(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    put(flat, "tv", 30)
    await flat.restart(clock.to(in_minutes(300)))
    await clock.on(seconds=1)
    assert sorted(turned_off(flat)) == ["heater", "tv"] and ends(flat) == {}


async def test_back_but_the_device_is_not_yet(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)

    async def between() -> None:
        await flat.set("heater", "unavailable")
        await clock.to(in_minutes(300))

    await flat.restart(between())
    await clock.on(minutes=2)
    await flat.set("heater", "on")
    await clock.on(seconds=31)
    assert not flat.on("heater") and flat.messages() == []


async def test_a_restart_while_it_is_trying(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 1)
    flat.silent.add("heater")
    await clock.to(in_minutes(5))
    await flat.restart()
    await clock.to(in_minutes(14.9))
    assert flat.messages() == []
    await clock.to(in_minutes(15.5))
    assert len(flat.messages()) == 1


async def test_off_at_the_first_look_after_a_restart_says_nothing(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    await flat.restart(flat.set("heater", "off"))
    await clock.to(in_minutes(31))
    assert ends(flat) == {} and flat.calls == []


@pytest.mark.parametrize("case", ["away", "held", "other hands", "no room", "room gone"])
async def test_what_does_not_stand_in_the_way(flat: House, clock, monkeypatch, case: str) -> None:
    if case == "other hands":
        kept = {flat.ids["heater"]}
        monkeypatch.setattr("custom_components.tars.takeover.others.lamps_in_other_hands", lambda *_: set(kept))
    if case == "no room":
        del flat.settings["devices"][flat.ids["heater"]]["room"]
    await begin(flat)
    assert put(flat, "heater", 30)
    if case == "away":
        await flat.mode("away")
    if case == "held":
        await flat.tars.hold.async_hold(["bathroom"], "morning")
    if case == "room gone":
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "bathroom"]
        del flat.settings["devices"][flat.ids["heater"]]["room"]
        await flat.save()
    await clock.to(in_minutes(31))
    assert not flat.on("heater")


@pytest.mark.parametrize(
    "case", ["off", "not started", "not chosen", "hidden", "a lamp in it", "a lamp", "not there", "no such thing"]
)
async def test_what_may_not_have_a_timer(flat: House, clock, case: str) -> None:
    device = flat.ids["heater"]
    if case == "hidden":
        flat.settings["devices"][device]["hidden"] = True
    if case == "a lamp in it":
        flat.settings["devices"][device]["lamp"] = True
    if case == "a lamp":
        device = flat.lamp("ceiling", "bathroom", state="on")
    if case == "not there":
        flat.settings["devices"]["switch.gone"] = {"room": "kitchen"}
        device = "switch.gone"
    if case == "not chosen":
        device = flat.ids["kettle"]
    if case == "no such thing":
        device = "switch.nothing"
    # the ceiling light is chosen as well, and still may not: lamps go off by other rules
    chosen = {"devices": [flat.ids["heater"], "switch.gone", *([device] if case == "a lamp" else [])]}
    if case == "off":
        await flat.begin(timer=chosen)
    else:
        await flat.begin("timer", done=case != "not started", timer=chosen)
    feature = flat.feature("timer")
    assert not feature.set(device, 30) and not feature.set(device, None)
    assert feature.ends == {}
    await clock.on(hours=1)
    assert flat.calls == []


@pytest.mark.parametrize("how", ["feature off", "no longer chosen", "hidden"])
async def test_the_settings_change_in_the_middle(flat: House, clock, how: str) -> None:
    await begin(flat)
    put(flat, "heater", 30)
    put(flat, "tv", 30)
    if how == "feature off":
        flat.settings["features"]["timer"] = False
    elif how == "no longer chosen":
        flat.settings["options"]["timer"]["devices"].remove(flat.ids["heater"])
    else:
        flat.settings["devices"][flat.ids["heater"]]["hidden"] = True
    await flat.save()
    await clock.to(in_minutes(31))
    assert flat.on("heater")
    assert turned_off(flat) == ([] if how == "feature off" else ["tv"])


async def test_switching_it_off_takes_the_message_away(flat: House, clock) -> None:
    await begin(flat)
    put(flat, "heater", 1)
    flat.silent.add("heater")
    await clock.to(in_minutes(12))
    flat.settings["features"]["timer"] = False
    await flat.save()
    assert flat.messages() == []


@pytest.mark.parametrize(
    "start",
    [datetime(2026, 3, 29, 1, 30, tzinfo=BERLIN), datetime(2026, 10, 25, 1, 30, tzinfo=BERLIN)],
    ids=["spring", "autumn"],
)
async def test_the_nights_the_clock_changes(flat: House, clock, monkeypatch, start: datetime) -> None:
    # the clock of the tests would lose its way in the hour that comes twice, in UTC it can't
    monkeypatch.setattr(conftest, "BERLIN", UTC)

    def after(minutes: float) -> datetime:
        return datetime.fromtimestamp(start.timestamp() + minutes * 60, UTC)

    await begin(flat)
    put(flat, "heater", 90)
    await clock.to(after(89.9))
    assert flat.on("heater")
    await clock.to(after(90))
    assert not flat.on("heater")


async def test_what_the_interface_hears(flat: House, clock) -> None:
    await begin(flat)
    feature = flat.feature("timer")
    heard: list[None] = []
    feature.async_listen(lambda: heard.append(None))
    put(flat, "heater", 30)
    assert len(heard) == 1
    put(flat, "tv", 45)
    assert feature.shown(lambda _: True) == {
        "timers": {flat.ids["heater"]: "2026-06-10T12:30:00+02:00", flat.ids["tv"]: "2026-06-10T12:45:00+02:00"}
    }
    tv = flat.entity("tv")
    assert list(feature.shown(lambda entity: entity == tv)["timers"]) == [flat.ids["tv"]]
    del heard[:]
    await flat.set("tv", "off")
    assert len(heard) == 1
    await clock.to(in_minutes(31))
    assert len(heard) == 2 and feature.shown(lambda _: True) == {"timers": {}}
    assert feature.rooms() == set() and not feature.serves({"lamps": [flat.ids["heater"]]})
    flat.settings["features"]["timer"] = False
    await flat.save()
    assert feature.shown(lambda _: True) == {}


async def test_nothing_is_left_behind(hass, flat: House, clock) -> None:
    before = listeners(hass), timers(hass)
    await begin(flat)
    put(flat, "heater", 30)
    put(flat, "tv", 1)
    flat.silent.add("tv")
    await clock.to(in_minutes(2))
    await flat.stop()
    assert (listeners(hass), timers(hass)) == before
    calls = len(flat.calls)
    await clock.on(hours=1)
    assert len(flat.calls) == calls
