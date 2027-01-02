"""Waking up gently, see docs/features.md."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import conftest
import pytest
from conftest import BERLIN
from homeassistant.core import Context
from house import House, listeners, timers

PERSON = Context(user_id="somebody")
# a Wednesday, the alarm time is 06:30
MORNING = datetime(2026, 6, 10, 6, 0, tzinfo=BERLIN)
CHOSEN = ("left", "right", "reading", "string")
# 1 % twenty minutes before, the goal of "waking" (60 %) at the alarm time, slowly at first
LEVELS = [round(1 + 59 * (minute / 20) ** 2) for minute in range(21)]


@pytest.fixture
def start() -> datetime:
    return MORNING


def at(hour: int, minute: int = 0, second: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 6, day, hour, minute, second, tzinfo=BERLIN)


@pytest.fixture
async def flat(house: House) -> House:
    house.lamp("left", "bedroom", "color")
    house.lamp("right", "bedroom", "temp")
    house.lamp("reading", "bedroom", "dim")
    house.socket("string", "bedroom", lamp=True)
    house.lamp("ceiling", "bedroom")  # in the room, not chosen
    house.lamp("hall", "hallway")
    return house


async def begin(house: House, *chosen: str, **more) -> None:
    lamps = [house.ids[name] for name in chosen or CHOSEN]
    await house.begin("wake", wake={"room": "bedroom", "lamps": lamps}, **more)


def shown(house: House) -> dict | None:
    return house.feature("wake").shown(lambda _: True).get("wake")


def coming(house: House) -> tuple[datetime, bool, bool]:
    wake = shown(house)
    return datetime.fromisoformat(wake["at"]), wake["skip"], wake["now"]


def asked(house: House, name: str) -> list[dict]:
    return [values for _, action, names, values in house.calls if name in names and action.endswith("turn_on")]


def of_wake(house: House, name: str) -> list[dict]:
    """What was asked of a lamp during the ramp, without the light of the day."""
    return [values for values in asked(house, name) if values.get("transition") != 30]


def offs(house: House) -> list[tuple[list[str], dict]]:
    return [(names, values) for _, action, names, values in house.calls if action.endswith("turn_off")]


async def test_it_gets_brighter_until_the_alarm_time(flat: House, clock) -> None:
    await begin(flat)
    assert coming(flat) == (at(6, 30), False, False) and shown(flat)["room"] == "bedroom"
    await clock.to(at(6, 9, 59))
    assert flat.calls == []

    await clock.to(at(6, 10))
    assert flat.lit() == {"left", "right", "reading"} and coming(flat) == (at(6, 30), False, True)
    assert asked(flat, "left") == [{"brightness_pct": 1, "rgb_color": [255, 118, 38], "transition": 60}]
    assert asked(flat, "right") == [{"brightness_pct": 1, "color_temp_kelvin": 2000, "transition": 60}]
    assert asked(flat, "reading") == [{"brightness_pct": 1, "transition": 60}]
    assert flat.why("left") == "wake" and flat.tars.automatic.following == []

    await clock.to(at(6, 29, 30))
    # one step a minute, along the curve
    assert [values["brightness_pct"] for values in asked(flat, "reading")] == LEVELS[:20]
    assert all(values["color_temp_kelvin"] == 2000 for values in asked(flat, "right"))
    colours = [values["rgb_color"] for values in asked(flat, "left")]
    assert colours[10] == [255, 142, 62] and colours == sorted(colours)
    assert not flat.on("string")  # what can only be on or off waits for the alarm time

    await clock.to(at(6, 30))
    assert asked(flat, "left")[-1] == {"brightness_pct": 60, "rgb_color": [255, 165, 85], "transition": 60}
    assert asked(flat, "reading")[-1] == {"brightness_pct": 60, "transition": 60}
    assert flat.on("string") and len(asked(flat, "string")) == 0 + 1
    assert flat.lit() == set(CHOSEN)
    # they keep this light, for that of the day is only just getting brighter, and the next one is heard of
    assert flat.tars.automatic.following == []
    assert coming(flat) == (at(6, 30, day=11), False, False)


async def test_after_an_hour_the_light_goes_off(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 31))
    calls, level = len(flat.calls), flat.level("reading")
    await clock.to(at(7, 29, 59))
    # nobody who is just getting up sees it drop
    assert flat.lit() == set(CHOSEN) and len(flat.calls) == calls and flat.level("reading") == level
    await clock.to(at(7, 30))
    assert flat.lit() == set()
    assert {name for names, _ in offs(flat) for name in names} == set(CHOSEN)
    assert all(values.get("transition") == 60 for names, values in offs(flat) if "string" not in names)


@pytest.mark.parametrize("who", ["person", "wall", "automation"])
@pytest.mark.parametrize("state", ["on", "off"])
async def test_who_touches_a_lamp_ends_it(hass, flat: House, clock, who: str, state: str) -> None:
    await begin(flat)
    await clock.to(at(6, 20, 30))
    by = {"person": PERSON, "wall": None, "automation": Context()}[who]
    if who == "automation":
        hass.bus.async_fire("automation_triggered", {"name": "a", "entity_id": "automation.a"}, context=by)
    await flat.set("left", state, by=by, **({"brightness": 255} if state == "on" else {}))
    before = {name: flat.now(name).state for name in (*CHOSEN, "left")}
    flat.calls.clear()
    await clock.to(at(8))
    # no lamp is switched again today, not even off: what they did stays
    assert flat.calls == [] and {name: flat.now(name).state for name in before} == before
    assert coming(flat) == (at(6, 30, day=11), False, False)


async def test_a_touch_after_the_alarm_time(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 45))
    await flat.set("left", "off", by=PERSON)
    await clock.to(at(8))
    assert flat.lit() == {"right", "reading", "string"}


async def test_a_lamp_nobody_switched_yet_means_somebody_is_up(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 15, 30))
    await flat.set("string", "on", by=PERSON)
    flat.calls.clear()
    await clock.to(at(8))
    assert flat.calls == [] and flat.lit() == {"left", "right", "reading", "string"}


@pytest.mark.parametrize("name", ["ceiling", "left", "string"])
async def test_a_lamp_of_the_room_is_already_on(flat: House, clock, name: str) -> None:
    await begin(flat)
    await flat.set(name, "on", by=PERSON)
    await clock.to(at(8))
    assert flat.calls == []
    assert coming(flat) == (at(6, 30, day=11), False, False)


async def test_a_lamp_elsewhere_does_not_matter(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("hall", "on", by=PERSON)
    await clock.to(at(6, 11))
    assert flat.why("left") == "wake"


@pytest.mark.parametrize("back", ["as it was", "off", "bright"])
async def test_a_lamp_that_is_away_for_a_while_is_no_touch(flat: House, clock, back: str) -> None:
    flat.sensor("eye", "bedroom")  # without one, a lamp that comes back bright counts as by hand
    await begin(flat)
    await clock.to(at(6, 15, 10))
    level = flat.now("left").attributes["brightness"]
    await flat.set("left", "unavailable")
    await clock.to(at(6, 17, 10))
    if back == "as it was":
        await flat.set("left", "on", brightness=level)
    else:
        await flat.set("left", back.replace("bright", "on"), **({"brightness": 255} if back == "bright" else {}))
    await clock.to(at(6, 30, 5))
    assert flat.lit() == set(CHOSEN) and flat.why("left") == "wake" and flat.level("left") == 60
    await clock.to(at(7, 30))
    assert flat.lit() == set()


async def test_without_a_sensor_a_lamp_that_comes_back_bright_was_touched(flat: House, clock) -> None:
    """See "Power again" in docs/features.md: its light stays, and the room is held as after any other touch."""
    await begin(flat)
    await clock.to(at(6, 15, 10))
    await flat.set("left", "unavailable")
    await clock.to(at(6, 17, 10))
    await flat.set("left", "on", brightness=255)
    await clock.to(at(6, 17, 20))
    flat.calls.clear()
    await clock.to(at(6, 45))
    assert flat.tars.hold.is_by_hand("bedroom") and flat.level("left") == 100 and flat.calls == []


async def test_and_a_touch_after_it_has_come_back_still_counts(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 15, 10))
    level = flat.now("left").attributes["brightness"]
    await flat.set("left", "unavailable")
    await flat.set("left", "on", brightness=level)
    await clock.to(at(6, 16, 10))
    await flat.set("left", "off", by=PERSON)
    flat.calls.clear()
    await clock.to(at(8))
    assert flat.calls == []


@pytest.mark.parametrize("trouble", ["silent", "broken", "unavailable"])
async def test_a_lamp_that_never_answers(flat: House, clock, trouble: str) -> None:
    await begin(flat)
    if trouble == "unavailable":
        await flat.set("left", "unavailable")
    else:
        getattr(flat, trouble).add("left")
    await clock.to(at(6, 30, 5))
    assert flat.lit() == {"right", "reading", "string"}
    await clock.to(at(7, 30))
    assert flat.lit() == set()


async def test_sleep_in_once(flat: House, clock) -> None:
    await begin(flat)
    feature = flat.feature("wake")
    assert feature.leave_out(True)
    assert coming(flat) == (at(6, 30), True, False)
    await clock.to(at(6, 29))
    assert flat.calls == []
    await clock.to(at(6, 31))
    assert flat.calls == []
    # never for longer
    assert coming(flat) == (at(6, 30, day=11), False, False)
    await clock.to(at(6, 30, day=11))
    assert flat.lit() == set(CHOSEN)


async def test_sleeping_in_can_be_taken_back(flat: House, clock) -> None:
    await begin(flat)
    feature = flat.feature("wake")
    assert feature.leave_out(True) and feature.leave_out(False)
    assert coming(flat) == (at(6, 30), False, False)
    assert feature.leave_out(False)
    await clock.to(at(6, 10))
    assert flat.why("left") == "wake"


async def test_sleeping_in_while_it_gets_brighter(flat: House, clock) -> None:
    await begin(flat)
    feature = flat.feature("wake")
    await clock.to(at(6, 15, 30))
    assert feature.leave_out(True)
    await clock.on(seconds=1)
    assert flat.lit() == set() and coming(flat) == (at(6, 30), True, False)
    flat.calls.clear()
    await clock.to(at(6, 20, 30))
    assert flat.calls == []
    # and back: where it would be now
    assert feature.leave_out(False)
    await clock.on(seconds=1)
    assert flat.level("reading") == LEVELS[10] and coming(flat) == (at(6, 30), False, True)
    await clock.to(at(7, 30))
    assert flat.lit() == set()


async def test_left_out_is_remembered(flat: House, clock) -> None:
    await begin(flat)
    flat.feature("wake").leave_out(True)
    await flat.restart()
    assert coming(flat) == (at(6, 30), True, False)
    await clock.to(at(7))
    assert flat.calls == []


async def test_nothing_to_leave_out(flat: House, clock) -> None:
    await flat.begin()
    assert not flat.feature("wake").leave_out(True) and not flat.feature("wake").leave_out(False)
    flat.settings["features"]["wake"] = True
    await flat.save()
    assert not flat.feature("wake").leave_out(True)  # no lamps
    flat.settings["options"]["wake"]["lamps"] = [flat.ids["left"]]
    await flat.save()
    assert flat.feature("wake").leave_out(True)
    await flat.mode("away")
    assert not flat.feature("wake").leave_out(True)


@pytest.mark.parametrize(
    "case", ["off", "not started", "away", "hidden", "other hands", "no room", "room gone", "held"]
)
async def test_nothing_happens(flat: House, clock, monkeypatch, case: str) -> None:
    if case == "other hands":
        kept = {flat.ids["left"]}
        monkeypatch.setattr("custom_components.tars.takeover.others.lamps_in_other_hands", lambda *_: set(kept))
    device = flat.settings["devices"][flat.ids["left"]]
    if case == "hidden":
        device["hidden"] = True
    if case == "no room":
        del device["room"]
    if case == "off":
        await flat.begin(wake={"lamps": [flat.ids["left"]]})
    elif case == "not started":
        await flat.begin("wake", done=False, wake={"lamps": [flat.ids["left"]]})
    else:
        await begin(flat, "left")
    if case == "away":
        await flat.mode("away")
    if case == "room gone":
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "bedroom"]
        for placed in flat.settings["devices"].values():
            if placed.get("room") == "bedroom":
                del placed["room"]
        del flat.settings["options"]["wake"]["room"]
        await flat.save()
    if case == "held":
        await flat.tars.hold.async_hold(["bedroom"], datetime(2026, 6, 10, 12, 0).time())
    await clock.to(at(8))
    assert flat.calls == []
    if case in ("off", "not started", "away", "hidden", "no room", "room gone"):
        assert shown(flat) is None


@pytest.mark.parametrize("asked_for", [False, True], ids=["by hand", "asked for"])
async def test_the_light_that_was_switched_off_in_the_evening(flat: House, clock, asked_for: bool) -> None:
    """Going to bed is by hand and holds the room, until long after the alarm time. That is no wish to sleep on."""
    flat.settings["house"]["hold"] = "night"
    await begin(flat, "left")
    if asked_for:
        await flat.tars.hold.async_hold(["bedroom"], at(9).time())
    else:
        flat.tars.hold.hold_by_hand("bedroom")
    assert flat.tars.hold.is_held("bedroom")
    await clock.to(at(6, 11))
    assert (flat.why("left") == "wake") is not asked_for
    await clock.to(at(8, 59))
    # and what was refused does not come all at once later
    assert bool(flat.calls) is not asked_for


async def test_another_lamp_of_the_room_does_not_keep_it_on_all_day(flat: House, clock) -> None:
    """Whoever switches on the lamp beside the bed holds the room until the night. The waking light ends as planned."""
    flat.settings["house"]["hold"] = "night"
    flat.lamp("bedside", "bedroom")
    await begin(flat, "left", "right")
    await clock.to(at(6, 50))
    await flat.set("bedside", "on", brightness=80)
    await clock.to(at(7, 20))
    assert flat.tars.hold.is_by_hand("bedroom") and flat.lit() == {"left", "right", "bedside"}
    await clock.to(at(7, 31))
    assert flat.lit() == {"bedside"}


@pytest.mark.parametrize("case", ["in use", "out of reach"])
async def test_what_can_not_go_off_after_an_hour_goes_off_later(flat: House, clock, case: str) -> None:
    await begin(flat, "left", "right")
    await clock.to(at(7, 20))
    if case == "in use":  # somebody has asked TARS to leave the room alone
        await flat.tars.hold.async_hold(["bedroom"], at(9).time())
    else:
        await flat.set("left", "unavailable")
    await clock.to(at(7, 40))
    assert flat.lit() == ({"left", "right"} if case == "in use" else set())
    if case == "in use":
        await flat.tars.hold.async_release(["bedroom"])
    else:
        await flat.set("left", "on", brightness=153, color_mode="rgb", rgb_color=(255, 165, 85), hs_color=(28, 67))
    await clock.on(seconds=2)
    assert flat.lit() == set()
    # the next morning is a morning like any other
    await clock.to(at(6, 30, 5, day=11))
    assert flat.lit() == {"left", "right"}


async def test_a_lamp_that_gets_a_room_is_planned_at_once(flat: House, clock) -> None:
    del flat.settings["devices"][flat.ids["left"]]["room"]
    await begin(flat, "left")
    assert shown(flat) is None
    flat.settings["devices"][flat.ids["left"]]["room"] = "bedroom"
    await flat.save()
    assert shown(flat)["room"] == "bedroom"
    await clock.to(at(6, 10))
    assert flat.why("left") == "wake"


async def test_the_time_is_moved(flat: House, clock) -> None:
    await begin(flat)
    plan = flat.settings["house"]["plan"]["work"]
    plan["waking"], plan["active"] = 420, 450
    await flat.save()
    assert coming(flat) == (at(7), False, False)
    await clock.to(at(6, 39))
    assert flat.calls == []
    await clock.to(at(6, 45))
    assert flat.why("left") == "wake"
    # later, after it has begun: today's goes on as it was, and is not planned a second time
    plan["waking"], plan["active"] = 480, 500
    await flat.save()
    await clock.to(at(7))
    assert flat.level("reading") > 40 and flat.on("string")
    flat.calls.clear()
    await clock.to(at(8, 0))
    assert flat.lit() == set()
    assert not any(action.endswith("turn_on") and values.get("transition") == 60 for _, action, _, values in flat.calls)
    assert coming(flat)[0] == at(8, 0, day=11)


async def test_moved_into_the_next_twenty_minutes(flat: House, clock) -> None:
    await begin(flat)
    plan = flat.settings["house"]["plan"]["work"]
    plan["waking"] = 370  # 06:10, ten minutes from now
    await flat.save()
    await clock.on(seconds=1)
    assert flat.level("reading") == LEVELS[10]


async def test_other_lamps_in_the_middle(flat: House, clock) -> None:
    await begin(flat, "left")
    await clock.to(at(6, 15, 30))
    flat.settings["options"]["wake"]["lamps"] = [flat.ids["right"]]
    await flat.save()
    await clock.to(at(6, 30, 5))
    assert flat.level("right") == 60 and flat.on("left")
    # what this switched on goes off again
    await clock.to(at(7, 30))
    assert flat.lit() == set()


@pytest.mark.parametrize("how", ["feature off", "away"])
async def test_stopped_in_the_middle(flat: House, clock, how: str) -> None:
    await begin(flat)
    await clock.to(at(6, 15, 30))
    if how == "away":
        await flat.mode("away")
    else:
        flat.settings["features"]["wake"] = False
        await flat.save()
    lit, level = flat.lit(), flat.level("reading")
    assert shown(flat) is None
    flat.calls.clear()
    await clock.to(at(8))
    # where it is, and the lamps as they are. While away, leaving puts them out, which is not our doing.
    assert not any(values.get("transition") == 60 for *_, values in flat.calls)
    if how == "feature off":
        assert not offs(flat) and flat.lit() == lit and flat.level("reading") == level


async def test_a_day_without_waking_and_a_holiday(flat: House, clock) -> None:
    flat.settings["house"]["skip"]["work"] = ["waking"]
    flat.settings["house"]["plan"]["free"].update(waking=480, active=500)
    await begin(flat)
    # Wednesday to Friday have none, Saturday is a day off
    assert coming(flat)[0] == at(8, 0, day=13)
    await flat.mode("holiday")
    assert coming(flat)[0] == at(8)
    await clock.to(at(7, 40))
    assert flat.why("left") == "wake"


async def test_no_waking_at_all(flat: House, clock) -> None:
    flat.settings["house"]["skip"] = {"work": ["waking"], "free": ["waking"]}
    await begin(flat)
    assert shown(flat) is None and not flat.feature("wake").leave_out(True)
    assert not flat.feature("wake").serves({"lamps": [flat.ids["left"]]})
    await clock.on(hours=30)
    assert flat.calls == []


async def test_restart_before(flat: House, clock) -> None:
    await begin(flat)
    await flat.restart()
    await clock.to(at(6, 10))
    assert flat.level("reading") == LEVELS[0] and flat.why("left") == "wake"


async def test_switched_on_in_the_middle_of_it(flat: House, clock) -> None:
    await flat.begin()
    await clock.to(at(6, 20))
    flat.settings["features"]["wake"] = True
    flat.settings["options"]["wake"] = {"room": "bedroom", "lamps": [flat.ids["reading"]]}
    await flat.save()
    await clock.on(seconds=1)
    assert flat.level("reading") == LEVELS[10]


async def test_restart_in_the_middle(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 15, 30))
    await flat.restart(clock.to(at(6, 20, 30)))
    assert flat.level("reading") == LEVELS[10] and flat.on("left", "right") and not flat.on("string")
    await clock.to(at(6, 30, 5))
    assert flat.lit() == set(CHOSEN) and flat.level("reading") == 60
    await clock.to(at(7, 30))
    assert flat.lit() == set()


@pytest.mark.parametrize("touch", ["brighter", "off", "the string", "another"])
async def test_restart_in_the_middle_after_somebody_did_something(flat: House, clock, touch: str) -> None:
    await begin(flat)
    await clock.to(at(6, 15, 30))

    async def between() -> None:
        if touch == "brighter":
            await flat.set("reading", "on", brightness=200)
        elif touch == "off":
            await flat.set("reading", "off")
        elif touch == "the string":
            await flat.set("string", "on")
        else:
            await flat.set("left", "on", brightness=255)

    await flat.restart(between())
    before = {name: (flat.now(name).state, flat.level(name)) for name in CHOSEN}
    flat.calls.clear()
    await clock.to(at(8))
    assert not offs(flat) and not any(values.get("transition") == 60 for *_, values in flat.calls)
    assert {name: flat.now(name).state for name in CHOSEN} == {name: state for name, (state, _) in before.items()}


async def test_restart_in_the_middle_with_a_lamp_out_of_reach(flat: House, clock) -> None:
    flat.sensor("eye", "bedroom")
    await begin(flat)
    await clock.to(at(6, 15, 30))
    await flat.restart(flat.set("left", "unavailable"))
    await clock.to(at(6, 18, 30))
    # it had no power and comes back bright: it is a waking lamp again, and goes on with the others
    await flat.set("left", "on", brightness=250)
    await clock.to(at(6, 25, 30))
    assert flat.level("left") == flat.level("reading") == LEVELS[15]


async def test_restart_after_the_alarm_time(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 45))
    await flat.restart()
    assert flat.why("left") == "wake"  # as TARS left it, so it still knows
    await clock.to(at(7, 29))
    assert flat.lit() == set(CHOSEN)
    await clock.to(at(7, 30))
    assert flat.lit() == set()


async def test_restart_after_the_alarm_time_when_somebody_used_a_lamp_meanwhile(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 45))
    await flat.restart(flat.set("reading", "on", brightness=26))
    await clock.to(at(7, 30, 5))
    # what they did stays, the rest still goes off
    assert flat.lit() == {"reading"}


async def test_down_until_long_after(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 20, 30))
    flat.calls.clear()
    await flat.restart(clock.to(at(9)))
    await clock.on(seconds=1)
    assert flat.lit() == set()
    # nothing is made up for, only switched off
    assert all(action.endswith("turn_off") for _, action, _, _ in flat.calls)


async def test_down_over_the_whole_morning(flat: House, clock) -> None:
    await begin(flat)
    await flat.restart(clock.to(at(6, 31)))
    await clock.to(at(8))
    assert flat.calls == [] and coming(flat)[0] == at(6, 30, day=11)


async def test_every_morning(flat: House, clock) -> None:
    await begin(flat)
    for day in (10, 11, 12):
        await clock.to(at(6, 30, 5, day=day))
        assert flat.lit() == set(CHOSEN)
        await clock.to(at(7, 30, day=day))
        assert flat.lit() == set()


@pytest.mark.parametrize(
    "start",
    [datetime(2026, 3, 29, 1, 0, tzinfo=BERLIN), datetime(2026, 10, 25, 1, 0, tzinfo=BERLIN)],
    ids=["spring", "autumn"],
)
async def test_the_nights_the_clock_changes(flat: House, clock, monkeypatch, start: datetime) -> None:
    # the clock of the tests would lose its way in the hour that comes twice, in UTC it can't
    monkeypatch.setattr(conftest, "BERLIN", UTC)
    for plan in flat.settings["house"]["plan"].values():
        plan.update(early=180, waking=190)  # 03:10
    await begin(flat)
    alarm = datetime(start.year, start.month, start.day, 3, 10, tzinfo=BERLIN)
    assert coming(flat)[0] == alarm

    # twenty minutes as they pass, not as the clock shows them
    def after(seconds: int) -> datetime:
        return datetime.fromtimestamp(alarm.timestamp() + seconds, UTC)

    await clock.to(after(-1201))
    assert flat.calls == []
    await clock.to(after(-1200))
    assert flat.level("reading") == 1
    await clock.to(after(5))
    assert [values["brightness_pct"] for values in of_wake(flat, "reading")] == LEVELS
    await clock.to(after(3600))
    assert flat.lit() == set()
    assert coming(flat)[0] == alarm + timedelta(days=1)


async def test_what_the_interface_and_the_takeover_hear(flat: House, clock) -> None:
    await begin(flat, "left", "string", "hall")
    feature = flat.feature("wake")
    heard: list[None] = []
    feature.async_listen(lambda: heard.append(None))
    left, string, hall, ceiling = (flat.ids[name] for name in ("left", "string", "hall", "ceiling"))
    assert feature.rooms() == {"bedroom", "hallway"}
    assert feature.serves({"lamps": [left, string]})
    assert not feature.serves({"lamps": [left, ceiling]}) and not feature.serves({"lamps": []})
    assert feature.shown(lambda _: False) == {}
    assert feature.shown(lambda entity: entity == flat.entity("string"))["wake"]["room"] == "bedroom"
    await clock.to(at(6, 10))
    assert heard  # it is getting brighter
    del heard[:]
    await clock.to(at(6, 30))
    assert heard
    del heard[:]
    feature.leave_out(True)
    assert heard
    flat.settings["features"]["wake"] = False
    await flat.save()
    assert not feature.serves({"lamps": [left]}) and feature.shown(lambda _: True) == {}


# ------------------------------------------------------------------ another time on a single day


def days(house: House) -> dict[str, tuple[int | None, int | None]]:
    return {day["date"]: (day["at"], day["usual"]) for day in shown(house)["days"]}


def june(day: int) -> date:
    return date(2026, 6, day)


async def test_later_on_one_day(flat: House, clock) -> None:
    await begin(flat)
    wake = flat.feature("wake")
    assert len(days(flat)) == 14 and set(days(flat).values()) == {(390, 390)}
    assert wake.choose(june(10), 480) and coming(flat) == (at(8), False, False)
    assert days(flat)["2026-06-10"] == (480, 390) and days(flat)["2026-06-11"] == (390, 390)
    await clock.to(at(7, 39, 59))
    assert flat.calls == []
    await clock.to(at(8))
    assert flat.lit() == set(CHOSEN) and flat.level("reading") == 60
    await clock.to(at(9))
    assert flat.lit() == set()
    # the day after is as usual again, and what is over is gone
    assert coming(flat) == (at(6, 30, day=11), False, False) and "2026-06-10" not in days(flat)
    await clock.to(at(6, 10, day=11))
    assert flat.why("left") == "wake"


async def test_once_on_a_day_without_waking(flat: House, clock) -> None:
    flat.settings["house"]["skip"]["free"] = ["waking"]
    await begin(flat)
    wake = flat.feature("wake")
    assert days(flat)["2026-06-13"] == (None, None)  # Saturday
    assert wake.choose(june(13), 420) and days(flat)["2026-06-13"] == (420, None)
    assert wake.choose(june(11), None) and wake.choose(june(12), None)
    await clock.to(at(7, day=12))
    assert flat.lit() == set() and coming(flat) == (at(7, day=13), False, False)
    await clock.to(at(7, day=13))
    assert flat.lit() == set(CHOSEN)
    await clock.to(at(12, day=13))
    assert coming(flat) == (at(6, 30, day=15), False, False)
    assert wake.choose(june(14), 500) and wake.choose(june(14), "usual")
    assert days(flat)["2026-06-14"] == (None, None)


@pytest.mark.parametrize("start", [at(23)])
async def test_two_weeks_ahead(flat: House, clock) -> None:
    flat.settings["house"]["skip"] = {"work": ["waking"], "free": ["waking"]}
    await begin(flat)
    wake = flat.feature("wake")
    assert shown(flat) is None  # there is no alarm time at all
    assert wake.choose(june(24), 300)
    assert coming(flat) == (at(5, day=24), False, False) and [*days(flat)][-1] == "2026-06-24"
    assert not wake.choose(june(25), 300) and not wake.choose(june(10), 300)
    await clock.to(at(5, day=24))
    assert flat.lit() == set(CHOSEN)


async def test_what_has_passed_can_not_be_chosen(flat: House, clock) -> None:
    await begin(flat)
    wake = flat.feature("wake")
    assert not wake.choose(june(10), 360) and not wake.choose(june(9), 480)
    await clock.to(at(6, 31))
    assert not wake.choose(june(10), 480)  # it was today already
    await flat.mode("away")
    assert not wake.choose(june(11), 480)


@pytest.mark.parametrize(("to", "level"), [(at(6, 35), LEVELS[10]), (at(6, 26), LEVELS[19])])
async def test_moved_a_little_while_it_gets_brighter(flat: House, clock, to: datetime, level: int) -> None:
    await begin(flat)
    await clock.to(at(6, 25))
    assert flat.feature("wake").choose(june(10), to.hour * 60 + to.minute)
    await clock.on(seconds=1)
    assert coming(flat) == (to, False, True) and flat.level("reading") == level and flat.why("left") == "wake"
    await clock.to(to)
    assert flat.level("reading") == 60
    await clock.to(to + timedelta(minutes=59))
    assert flat.lit() == set(CHOSEN)
    await clock.to(to + timedelta(hours=1))
    assert flat.lit() == set()


async def test_an_hour_later_while_it_gets_brighter(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 20, 30))
    assert flat.feature("wake").choose(june(10), 450)
    await clock.on(seconds=1)
    assert flat.lit() == set() and coming(flat) == (at(7, 30), False, False)
    await clock.to(at(7, 9, 59))
    assert flat.lit() == set()
    await clock.to(at(7, 30))
    assert flat.lit() == set(CHOSEN)


async def test_single_days_are_remembered_and_forgotten(flat: House, clock) -> None:
    await begin(flat)
    wake = flat.feature("wake")
    assert wake.choose(june(11), 400) and wake.choose(june(12), None)
    await flat.restart()
    assert days(flat)["2026-06-11"] == (400, 390) and days(flat)["2026-06-12"] == (None, 390)
    await clock.to(at(9, day=14))
    assert flat.tars.memory.get("wake")["days"] == {}


async def test_a_morning_left_out_before_the_update(flat: House, clock) -> None:
    await begin(flat)
    flat.tars.memory.async_set("wake", {"done": None, "skip": "2026-06-10", "run": None})
    await flat.restart()
    assert coming(flat) == (at(6, 30), True, False)
    await clock.to(at(7))
    assert flat.calls == [] and coming(flat) == (at(6, 30, day=11), False, False)


async def test_nothing_is_left_behind(hass, flat: House, clock) -> None:
    before = listeners(hass), timers(hass)
    await begin(flat)
    await clock.to(at(6, 15, 30))
    await flat.stop()
    assert (listeners(hass), timers(hass)) == before
    flat.calls.clear()
    await clock.to(at(8))
    assert flat.calls == []


# ---------------------------------------------------------------- one after the other, and never brighter than somebody likes


def levels(flat: House, name: str) -> list[int]:
    return [values["brightness_pct"] for values in asked(flat, name) if "brightness_pct" in values]


async def test_one_lamp_after_the_other_each_with_its_limit(flat: House, clock) -> None:
    """The floor first, the ceiling after five minutes up to half, and the lamp beside the bed last and only a little."""
    each = {flat.ids["ceiling"]: {"after": 5, "most": 50}, flat.ids["reading"]: {"after": 10, "most": 12}}
    flat.lamp("floor", "bedroom")
    flat.settings["house"]["curve"]["waking"]["level"] = 60
    lamps = [flat.ids[name] for name in ("floor", "ceiling", "reading")]
    await flat.begin("wake", wake={"lamps": lamps, "each": each, "stays": 45})
    alarm = coming(flat)[0]
    await clock.to(alarm - timedelta(minutes=20) + timedelta(seconds=1))
    assert flat.lit() == {"floor"}
    await clock.to(alarm - timedelta(minutes=15) - timedelta(seconds=1))
    assert flat.lit() == {"floor"}
    await clock.to(alarm - timedelta(minutes=15) + timedelta(seconds=1))
    assert flat.lit() == {"floor", "ceiling"} and flat.level("ceiling") == 1
    await clock.to(alarm - timedelta(minutes=10) + timedelta(seconds=1))
    assert flat.lit() == {"floor", "ceiling", "reading"}
    await clock.to(alarm + timedelta(seconds=1))
    assert [flat.level(name) for name in ("floor", "ceiling", "reading")] == [60, 50, 12]
    for name in ("floor", "ceiling", "reading"):
        assert levels(flat, name) == sorted(levels(flat, name)), name
    await clock.to(alarm + timedelta(minutes=44, seconds=58))
    assert flat.lit() == {"floor", "ceiling", "reading"}
    await clock.to(alarm + timedelta(minutes=45, seconds=1))
    assert flat.lit() == set()


async def test_a_restart_before_a_later_lamp_has_begun(flat: House, clock) -> None:
    each = {flat.ids["reading"]: {"after": 10}}
    await flat.begin("wake", wake={"lamps": [flat.ids["ceiling"], flat.ids["reading"]], "each": each})
    alarm = coming(flat)[0]
    await clock.to(alarm - timedelta(minutes=14))
    await flat.restart()
    await clock.to(alarm - timedelta(minutes=11))
    assert flat.lit() == {"ceiling"}
    await clock.to(alarm - timedelta(minutes=9))
    assert flat.lit() == {"ceiling", "reading"}


async def test_who_switches_a_later_lamp_on_is_up(flat: House, clock) -> None:
    each = {flat.ids["reading"]: {"after": 10}}
    await flat.begin("wake", wake={"lamps": [flat.ids["ceiling"], flat.ids["reading"]], "each": each})
    alarm = coming(flat)[0]
    await clock.to(alarm - timedelta(minutes=14))
    await flat.set("reading", "on", by=Context(user_id="somebody"), brightness=255)
    level = flat.level("ceiling")
    await clock.to(alarm)
    assert flat.level("ceiling") == level and flat.level("reading") == 100


@pytest.mark.parametrize(
    ("people", "chosen", "wakes"),
    [
        ((), True, True),  # nobody is known, so nobody knows
        (("not_home", "not_home"), True, False),
        (("not_home", "Office"), True, False),
        (("not_home", "home"), True, True),
        (("not_home", "unknown"), True, True),
        (("unavailable",), True, True),
        (("not_home",), False, True),
    ],
)
async def test_only_while_somebody_is_at_home(flat: House, clock, people, chosen: bool, wakes: bool) -> None:
    for index, state in enumerate(people):
        flat.hass.states.async_set(f"person.someone_{index}", state)
    await flat.begin("wake", wake={"lamps": [flat.ids["ceiling"]], **({"home": True} if chosen else {})})
    alarm = coming(flat)[0]
    await clock.to(alarm)
    assert flat.on("ceiling") is wakes
    # the morning after is another one
    assert coming(flat)[0] > alarm or wakes


# ---------------------------------------------------------------- before the alarm time, or with it


async def chosen(flat: House, before: int | None, *names: str, **more) -> datetime:
    options = {"lamps": [flat.ids[name] for name in names or ("left", "string")], **more}
    await flat.begin("wake", wake=options | ({} if before is None else {"before": before}))
    return coming(flat)[0]


@pytest.mark.parametrize(("before", "first", "full"), [(None, -20, 0), (20, -20, 0), (10, -10, 0), (29, -29, 0), (0, 0, 20)])
async def test_when_it_begins_is_a_choice(flat: House, clock, before: int | None, first: int, full: int) -> None:
    alarm = await chosen(flat, before)
    assert shown(flat)["before"] == (20 if before is None else before)
    goal = flat.settings["house"]["curve"]["waking"]["level"]
    await clock.to(alarm + timedelta(minutes=first, seconds=-2))
    assert flat.lit() == set()
    await clock.to(alarm + timedelta(minutes=first, seconds=2))
    assert flat.on("left") and flat.level("left") == 1 and coming(flat) == (alarm, False, True)
    # what can only be on or off comes at the alarm time, whenever the others have begun
    assert flat.on("string") is (before == 0)
    await clock.to(alarm + timedelta(minutes=full, seconds=-62))
    assert flat.level("left") < goal
    await clock.to(alarm + timedelta(minutes=full, seconds=2))
    assert flat.on("string") and flat.level("left") == goal and levels(flat, "left") == sorted(levels(flat, "left"))
    assert not coming(flat)[2] and coming(flat)[0] == alarm + timedelta(days=1)
    await clock.to(alarm + timedelta(minutes=full + 60, seconds=-2))
    assert flat.on("left")
    await clock.to(alarm + timedelta(minutes=full + 61))
    assert flat.lit() == set()


async def test_with_the_alarm_time_one_after_the_other(flat: House, clock) -> None:
    alarm = await chosen(flat, 0, "left", "right", each={flat.ids["right"]: {"after": 5, "most": 30}}, stays=35)
    await clock.to(alarm + timedelta(minutes=4, seconds=58))
    assert flat.lit() == {"left"}
    await clock.to(alarm + timedelta(minutes=5, seconds=2))
    assert flat.lit() == {"left", "right"}
    await clock.to(alarm + timedelta(minutes=20, seconds=2))
    assert flat.level("right") == 30
    await clock.to(alarm + timedelta(minutes=56))
    assert flat.lit() == set()


async def test_a_lamp_that_comes_later_than_there_is_time(flat: House, clock) -> None:
    """Fifteen minutes later was chosen while there were twenty. With ten it comes in the last one."""
    alarm = await chosen(flat, 10, "left", "right", each={flat.ids["right"]: {"after": 15}})
    await clock.to(alarm - timedelta(seconds=58))
    assert flat.on("right") and flat.level("right") == 1
    await clock.to(alarm + timedelta(seconds=2))
    assert flat.level("right") == flat.level("left")


async def test_sleeping_on_after_the_alarm_time(flat: House, clock) -> None:
    """It has only just begun, and they want to sleep. Then it is dark, and can come back or come later."""
    alarm = await chosen(flat, 0)
    wake = flat.feature("wake")
    await clock.to(alarm + timedelta(minutes=6))
    assert wake.leave_out(True)
    await flat.hass.async_block_till_done()
    assert flat.lit() == set() and coming(flat) == (alarm, True, False)
    assert wake.leave_out(False)
    await clock.on(seconds=2)
    assert flat.on("left") and coming(flat) == (alarm, False, True)
    later = alarm + timedelta(minutes=30)
    assert wake.choose(later.date(), later.hour * 60 + later.minute)
    await flat.hass.async_block_till_done()
    assert flat.lit() == set()
    await clock.to(later + timedelta(seconds=2))
    assert flat.on("left") and flat.level("left") == 1


async def test_left_out_and_nothing_before_the_next_day(flat: House, clock) -> None:
    alarm = await chosen(flat, 0)
    assert flat.feature("wake").leave_out(True)
    await clock.to(alarm + timedelta(minutes=21))
    assert flat.calls == [] and coming(flat) == (alarm + timedelta(days=1), False, False)


async def test_a_restart_after_the_alarm_time_goes_on(flat: House, clock) -> None:
    alarm = await chosen(flat, 0)
    await clock.to(alarm + timedelta(minutes=8))
    level = flat.level("left")
    await flat.restart()
    await clock.to(alarm + timedelta(minutes=12))
    assert flat.level("left") > level and coming(flat) == (alarm, False, True)
    await clock.to(alarm + timedelta(minutes=82))
    assert flat.lit() == set()


async def test_chosen_in_the_middle_it_counts_from_the_next_morning(flat: House, clock) -> None:
    alarm = await chosen(flat, None)
    await clock.to(alarm - timedelta(minutes=10))
    level = flat.level("left")
    flat.settings["options"]["wake"]["before"] = 0
    await flat.save()
    await clock.to(alarm - timedelta(minutes=5))
    assert flat.level("left") > level and shown(flat)["before"] == 20
    await clock.to(alarm + timedelta(seconds=2))
    assert shown(flat)["before"] == 0
    flat.calls.clear()
    await clock.to(alarm + timedelta(days=1, seconds=-2))
    assert asked(flat, "left") == []
    await clock.to(alarm + timedelta(days=1, seconds=2))
    assert flat.level("left") == 1


async def test_a_light_that_had_begun_before_the_update(flat: House, clock) -> None:
    """What was written down by 1.3 does not say how long before."""
    alarm = await chosen(flat, None)
    await clock.to(alarm - timedelta(minutes=10))
    saved = flat.tars.memory.get("wake")
    del saved["run"]["before"]
    flat.tars.memory.async_set("wake", saved)
    await flat.restart()
    await clock.to(alarm + timedelta(seconds=2))
    assert flat.level("left") == flat.settings["house"]["curve"]["waking"]["level"]
