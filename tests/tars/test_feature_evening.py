"""Evening light, see docs/features.md."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import pytest
from astral import Observer
from astral.sun import sunset
from conftest import BERLIN
from homeassistant.core import Context, Event, callback
from house import House, listeners, timers

PERSON = Context(user_id="somebody")
LATITUDE, LONGITUDE = 52.0, 13.0


def at(month: int, day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, second, tzinfo=BERLIN)


def dusk(month: int = 6, day: int = 10) -> datetime:
    return sunset(Observer(LATITUDE, LONGITUDE), date(2026, month, day), tzinfo=BERLIN)


# the evening begins at 18:00, the night at 23:00, on this day the sun sets at about 21:25
AFTERNOON = at(6, 10, 17, 0)
MINUTE = timedelta(minutes=1)


@pytest.fixture
def start() -> datetime:
    return AFTERNOON


@pytest.fixture
def flat(hass, house: House) -> House:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = LATITUDE, LONGITUDE, 0
    house.lamp("sofa", "living_room")
    house.lamp("shelf", "living_room")
    house.lamp("counter", "kitchen")
    house.settings["house"]["hold"] = "night"
    return house


async def begin(flat: House, on=("sofa", "shelf"), off=("sofa", "shelf", "counter"), when="dark", done=True):
    options = {"on": [flat.ids[n] for n in on], "off": [flat.ids[n] for n in off], "when": when}
    return await flat.begin("evening", done=done, evening=options)


@pytest.fixture(autouse=True)
def told(hass, house: House) -> None:
    """When this feature switched what. Others may switch too, and the times of `house.calls` depend on the zone of
    the machine."""
    house.told = []

    @callback
    def note(event: Event) -> None:
        if event.data["reason"] in ("evening", "night"):
            names = sorted(name for name in house.ids if house.entity(name) in event.data["entity_id"])
            house.told.append((time.time(), event.data["on"], names))

    hass.bus.async_listen("tars_switched", note)


def switched(flat: House, on: bool = True) -> list[tuple[float, list[str]]]:
    return [(when, names) for when, went_on, names in flat.told if went_on is on]


def near(when: float, expected: datetime) -> bool:
    return abs(when - expected.timestamp()) < 2


def leave_out(flat: House, *phases: str) -> None:
    flat.settings["house"]["skip"] = {"work": list(phases), "free": list(phases)}


def plan(flat: House, **times: int) -> None:
    for kind in ("work", "free"):
        flat.settings["house"]["plan"][kind] |= times


# ------------------------------------------------------------------ on


async def test_on_at_sunset(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(dusk() - MINUTE)
    assert flat.calls == []
    await clock.to(dusk() + MINUTE)
    assert flat.lit() == {"sofa", "shelf"}
    [(when, names)] = switched(flat)
    assert near(when, dusk()) and names == ["shelf", "sofa"]
    *_, values = flat.calls[0]
    light = flat.tars.day.light
    assert values["transition"] == 5 and abs(values["brightness_pct"] - light.level) <= 1
    assert abs(values["color_temp_kelvin"] - light.kelvin) <= 50
    assert flat.why("sofa") == "evening"
    assert set(flat.tars.automatic.following) == {flat.ids["sofa"], flat.ids["shelf"]}


@pytest.mark.parametrize("skip", [(), ("evening",)])
async def test_on_when_the_evening_begins(flat: House, clock, skip) -> None:
    leave_out(flat, *skip)
    await begin(flat, when="evening")
    await clock.to(at(6, 10, 22, 0))
    [(when, _)] = switched(flat)
    assert near(when, dusk() if skip else at(6, 10, 18))


@pytest.mark.parametrize("start", [at(6, 21, 17, 0)])
async def test_where_the_sun_does_not_set_the_evening_counts(hass, flat: House, clock) -> None:
    hass.config.latitude = 75.0
    await begin(flat)
    await clock.to(at(6, 21, 22, 0))
    [(when, _)] = switched(flat)
    assert near(when, at(6, 21, 18))


async def test_nothing_if_the_sun_sets_after_the_night_has_begun(flat: House, clock) -> None:
    plan(flat, winddown=1200, night=1230)
    await begin(flat)
    await clock.to(at(6, 11, 2, 0))
    assert switched(flat) == []


async def test_only_lamps_that_are_off(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("sofa", "on", brightness=20)
    await clock.on(seconds=3)
    await flat.tars.hold.async_release()
    await clock.to(dusk() + MINUTE)
    assert [names for _, names in switched(flat)] == [["shelf"]]


async def test_not_in_a_held_room_and_not_later(flat: House, clock) -> None:
    await begin(flat, on=("sofa", "counter"))
    await clock.to(dusk() - MINUTE)
    await flat.tars.hold.async_hold(["living_room"], "hour")
    await clock.to(at(6, 10, 22, 45))
    assert [names for _, names in switched(flat)] == [["counter"]]


async def test_once_a_day(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(dusk() + MINUTE)
    for name in ("sofa", "shelf"):
        await flat.set(name, "off", by=PERSON)
    await clock.on(seconds=3)
    await flat.tars.hold.async_release()
    await flat.save()
    await flat.restart()
    await clock.to(at(6, 10, 22, 50))
    assert len(switched(flat)) == 1 and not flat.lit()
    # and again the next day
    await clock.to(dusk(6, 11) + MINUTE)
    assert len(switched(flat)) == 2 and flat.lit() == {"sofa", "shelf"}


async def test_a_lamp_that_is_gone_is_not_made_up_for(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("shelf", "unavailable")
    await clock.to(dusk() + MINUTE)
    assert flat.lit() == {"sofa"}
    await flat.set("shelf", "off")
    await clock.on(minutes=5)
    assert flat.lit() == {"sofa"}


async def test_if_no_lamp_answers_it_has_not_been_on_yet(flat: House, clock) -> None:
    await begin(flat)
    for name in ("sofa", "shelf"):
        await flat.set(name, "unavailable")
    await clock.to(dusk() + MINUTE)
    assert flat.calls == []
    await flat.set("sofa", "off")
    await clock.on(seconds=5)
    assert flat.lit() == {"sofa"}


# ------------------------------------------------------------------ off


async def test_off_when_the_night_begins(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(dusk() + MINUTE)
    await flat.set("counter", "on", by=PERSON)  # by hand, until the night
    await clock.to(at(6, 10, 22, 59))
    assert flat.lit() == {"sofa", "shelf", "counter"}
    await clock.to(at(6, 10, 23, 1))
    assert not flat.lit()
    [(when, names)] = switched(flat, on=False)
    assert near(when, at(6, 10, 23)) and names == ["counter", "shelf", "sofa"]
    assert [values for _, called, _, values in flat.calls if called == "light.turn_off"] == [{"transition": 20}]
    assert flat.why("sofa") == "night"


async def test_off_only_what_is_in_the_list_and_only_once(flat: House, clock) -> None:
    await begin(flat, off=("sofa",))
    await clock.to(at(6, 10, 23, 1))
    assert flat.lit() == {"shelf"}
    await flat.set("sofa", "on", by=PERSON)
    await clock.on(hours=2)
    await flat.restart()
    await clock.on(minutes=5)
    assert flat.lit() == {"shelf", "sofa"}


async def test_somebody_just_before_the_night_is_not_undone(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 10, 22, 59, 59))
    await flat.set("counter", "on", by=PERSON)
    await clock.on(seconds=30)
    assert flat.on("counter")


async def test_without_a_night_off_at_three(flat: House, clock) -> None:
    leave_out(flat, "night")
    await begin(flat)
    await clock.to(at(6, 11, 2, 59))
    assert flat.lit() == {"sofa", "shelf"}
    await clock.to(at(6, 11, 3, 1))
    assert not flat.lit()
    assert near(switched(flat, on=False)[0][0], at(6, 11, 3))


@pytest.mark.parametrize(("until", "off"), [("hour", at(6, 10, 23, 30)), ("morning", None)])
async def test_a_held_room_when_the_hold_ends_as_long_as_it_is_night(flat: House, clock, until, off) -> None:
    await begin(flat)
    await clock.to(at(6, 10, 22, 30))
    await flat.tars.hold.async_hold(["living_room"], until)
    await flat.set("counter", "on")
    await flat.tars.hold.async_release(["kitchen"])
    await clock.to(at(6, 10, 23, 1))
    assert flat.lit() == {"sofa", "shelf"}
    await clock.to(at(6, 11, 12, 0))
    if off is None:
        assert flat.lit() == {"sofa", "shelf"}
    else:
        assert near(switched(flat, on=False)[-1][0], off) and not flat.lit()


async def test_after_a_party_as_long_as_it_is_night(flat: House, clock) -> None:
    await begin(flat)
    await flat.mode("party")
    await clock.to(at(6, 11, 1, 0))
    assert flat.lit() == {"sofa", "shelf"}
    await flat.mode("party", False)
    await clock.on(seconds=1)
    assert not flat.lit()


async def test_a_party_until_the_morning(flat: House, clock) -> None:
    await begin(flat)
    await flat.mode("party")
    await clock.to(at(6, 11, 6, 0))
    await flat.mode("party", False)
    await clock.on(minutes=5)
    assert flat.lit() == {"sofa", "shelf"}


# ------------------------------------------------------------------ restarts


@pytest.mark.parametrize(("back", "on"), [(at(6, 10, 22, 0), True), (at(6, 10, 23, 30), False)])
async def test_the_evening_began_in_between(flat: House, clock, back: datetime, on: bool) -> None:
    await begin(flat)
    await flat.restart(clock.to(back))
    assert flat.lit() == ({"sofa", "shelf"} if on else set())


@pytest.mark.parametrize(("back", "off"), [(at(6, 11, 1, 0), True), (at(6, 11, 4, 0), True), (at(6, 11, 6, 0), False)])
async def test_the_night_began_in_between(flat: House, clock, back: datetime, off: bool) -> None:
    await begin(flat)
    await clock.to(dusk() + MINUTE)
    await flat.restart(clock.to(back))
    assert flat.lit() == (set() if off else {"sofa", "shelf"})


async def test_a_restart_while_a_held_room_waits(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 10, 22, 30))
    await flat.tars.hold.async_hold(["living_room"], "hour")
    await clock.to(at(6, 10, 23, 10))
    await flat.restart()
    assert flat.lit() == {"sofa", "shelf"}
    await clock.to(at(6, 10, 23, 31))
    assert not flat.lit()


async def test_a_restart_in_the_night_before_the_lamps_answer(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(dusk() + MINUTE)
    names = ("sofa", "shelf", "counter")

    async def down() -> None:
        await clock.to(at(6, 11, 1, 0))
        for name in names:
            await flat.set(name, "unavailable")

    await flat.restart(down())
    for name in names:
        await flat.set(name, "on")
    await clock.on(seconds=5)
    assert not flat.lit()


async def test_long_after_the_start_a_lamp_that_comes_back_is_left_alone(flat: House, clock) -> None:
    await begin(flat, off=("counter",))
    await flat.set("counter", "unavailable")
    await clock.to(at(6, 11, 2, 0))
    await flat.set("counter", "on")  # somebody gives it power again, at the wall
    await clock.on(minutes=5)
    assert flat.on("counter")


@pytest.mark.parametrize(("late", "lit"), [(1, {"sofa", "shelf"}), (6, {"sofa"})])
async def test_right_after_a_start_it_waits_for_lamps_that_are_late(flat: House, clock, late: int, lit) -> None:
    await begin(flat)

    async def down() -> None:
        await flat.set("shelf", "unavailable")
        await clock.to(at(6, 10, 22, 0))

    await flat.restart(down())
    assert not flat.lit()
    await clock.on(minutes=late)
    await flat.set("shelf", "off")
    await clock.on(seconds=5)
    assert flat.lit() == lit


# ------------------------------------------------------------------ away, off, others


async def test_nothing_when_away_begins_or_while_away(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("counter", "on")
    await flat.mode("away")
    await clock.to(at(6, 11, 2, 0))
    assert switched(flat) == [] and switched(flat, on=False) == []


@pytest.mark.parametrize("been_on", [False, True])
async def test_coming_home_in_the_evening(flat: House, clock, been_on: bool) -> None:
    await begin(flat)
    if been_on:
        await clock.to(dusk() + MINUTE)
    await flat.mode("away")
    for name in ("sofa", "shelf"):
        await flat.set(name, "off")
    await clock.to(at(6, 10, 22, 0))
    await flat.restart()
    count = len(switched(flat))
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == {"sofa", "shelf"} and len(switched(flat)) == count + 1


async def test_coming_home_at_night(flat: House, clock) -> None:
    await begin(flat)
    await flat.mode("away")
    await clock.to(at(6, 11, 1, 0))
    await flat.set("counter", "on")  # whoever comes home switches it on
    await flat.mode("away", False)
    await clock.on(minutes=5)
    assert switched(flat) == [] and switched(flat, on=False) == [] and flat.on("counter")


@pytest.mark.parametrize("case", ["switched off", "not started"])
async def test_nothing(flat: House, clock, case: str) -> None:
    if case == "not started":
        await begin(flat, done=False)
    else:
        await flat.begin(evening={"on": [flat.ids["sofa"]], "off": [flat.ids["counter"]]})
    await flat.set("counter", "on")
    await clock.to(at(6, 11, 2, 0))
    assert flat.calls == []
    feature = flat.feature("evening")
    assert not feature.waits("on") and not feature.waits("off")


async def test_not_lamps_in_other_hands_hidden_or_without_a_room(flat: House, clock) -> None:
    flat.lamp("secret", "living_room", hidden=True)
    flat.lamp("lost", None)
    names = ("sofa", "shelf", "secret", "lost")
    await begin(flat, on=names, off=names)
    await clock.on(seconds=10)  # TARS has had its own look at what is in other hands
    flat.tars.automatic.kept = {flat.ids["shelf"]}
    await clock.to(dusk() + MINUTE)
    assert flat.lit() == {"sofa"}
    for name in names[1:]:
        await flat.set(name, "on")
    await flat.tars.hold.async_release()
    await clock.to(at(6, 10, 23, 1))
    assert flat.lit() == {"shelf", "secret", "lost"}


async def test_a_room_that_is_gone_while_it_waits(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 10, 22, 30))
    await flat.tars.hold.async_hold(["living_room"], "hour")
    await clock.to(at(6, 10, 23, 10))
    flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "living_room"]
    for name in ("sofa", "shelf"):
        del flat.settings["devices"][flat.ids[name]]["room"]
    await flat.save()
    await clock.on(hours=1)
    assert flat.lit() == {"sofa", "shelf"}


# ------------------------------------------------------------------ settings in the middle


async def test_the_night_moves(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(6, 10, 22, 0))
    plan(flat, winddown=1290, night=1310)
    await flat.save()
    await clock.on(seconds=1)
    assert not flat.lit()


async def test_switched_on_after_sunset_and_a_lamp_taken_out_in_time(flat: House, clock) -> None:
    await flat.begin(evening={"on": [flat.ids["sofa"]], "off": [flat.ids["sofa"]]})
    await clock.to(at(6, 10, 22, 0))
    flat.settings["features"]["evening"] = True
    await flat.save()
    await clock.on(seconds=1)
    assert flat.lit() == {"sofa"}
    flat.settings["options"]["evening"]["off"] = []
    await flat.save()
    await clock.to(at(6, 10, 23, 30))
    assert flat.lit() == {"sofa"}


@pytest.mark.parametrize("start", [at(6, 11, 17, 0)])
async def test_holiday_uses_the_plan_of_a_day_off(flat: House, clock) -> None:
    flat.settings["house"]["plan"]["free"]["night"] = 1440
    await begin(flat)
    await flat.mode("holiday")
    await clock.to(at(6, 11, 23, 30))
    assert flat.lit() == {"sofa", "shelf"}
    await clock.to(at(6, 12, 0, 1))
    assert not flat.lit()


# ------------------------------------------------------------------ the clock changes


@pytest.mark.parametrize(
    ("start", "night", "offs"),
    [
        # 02:30 does not exist on the first of these nights and comes twice on the second
        (at(3, 28, 17), 1590, [at(3, 29, 3, 30), at(3, 30, 2, 30)]),
        (at(10, 24, 15), 1590, [datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), at(10, 26, 2, 30)]),
        (at(3, 28, 17), None, [at(3, 29, 3), at(3, 30, 3)]),
        (at(10, 24, 15), None, [at(10, 25, 3), at(10, 26, 3)]),
    ],
)
async def test_once_each_when_the_clock_changes(flat: House, clock, start: datetime, night, offs) -> None:
    if night is None:
        leave_out(flat, "night")
    else:
        plan(flat, night=night)
    await begin(flat)
    await clock.to(offs[-1] + MINUTE)
    first, second = (start.month, start.day), (start.month, start.day + 1)
    for (when, _), day in zip(switched(flat), (first, second), strict=True):
        assert near(when, dusk(*day))
    for (when, _), off in zip(switched(flat, on=False), offs, strict=True):
        assert near(when, off)


# ------------------------------------------------------------------ taking over


@pytest.mark.parametrize(
    ("match", "lamps", "expected"),
    [
        ({"phase": "evening"}, ["sofa"], True),
        ({"phase": "evening"}, ["counter"], False),
        ({"phase": "night"}, ["counter"], True),
        ({"phase": "night"}, ["shelf"], False),
        ({"phase": "evening", "until": "night"}, ["sofa"], True),
        ({"phase": "evening", "until": "night"}, ["shelf"], False),
        ({"phase": "evening", "until": "night"}, ["counter"], False),
        ({"phase": "evening"}, ["sofa", "counter"], False),
        ({"phase": "evening"}, [], False),
    ],
)
async def test_serves_only_what_it_really_does(flat: House, match, lamps, expected: bool) -> None:
    await begin(flat, on=("sofa", "shelf"), off=("sofa", "counter"))
    finding = {"lamps": [flat.ids[name] for name in lamps], "match": {"by": "phase", **match}}
    assert flat.feature("evening").serves(finding) is expected


@pytest.mark.parametrize("why", ["switched off", "phase left out", "hidden"])
async def test_serves_not(flat: House, why: str) -> None:
    await begin(flat)
    feature = flat.feature("evening")
    finding = {"lamps": [flat.ids["sofa"]], "match": {"by": "phase", "phase": "evening", "until": "night"}}
    assert feature.serves(finding)
    if why == "switched off":
        flat.settings["features"]["evening"] = False
    elif why == "phase left out":
        leave_out(flat, "night")
    else:
        flat.settings["devices"][flat.ids["sofa"]]["hidden"] = True
    await flat.save()
    assert not feature.serves(finding)


async def test_its_rooms(flat: House) -> None:
    await begin(flat, on=("sofa",), off=("counter",))
    assert flat.feature("evening").rooms() == {"living_room", "kitchen"}


async def test_nothing_is_left_behind(hass, flat: House, clock) -> None:
    before = listeners(hass), timers(hass)
    await begin(flat)
    await clock.to(at(6, 10, 23, 1))
    await flat.stop()
    assert (listeners(hass), timers(hass)) == before


# ------------------------------------------------------------------ switched on in the night, and coming home


@pytest.mark.parametrize("start", [at(6, 11, 0, 30)])
async def test_nobody_who_sets_up_tars_at_night_sits_in_the_dark(flat: House, clock) -> None:
    await flat.set("sofa", "on")
    await begin(flat)
    await clock.on(minutes=30)
    assert flat.on("sofa") and flat.told == []
    # also not when the feature is only switched on now, after a while without it
    flat.settings["features"]["evening"] = False
    await flat.save()
    flat.settings["features"]["evening"] = True
    await flat.save()
    await clock.on(minutes=30)
    assert flat.on("sofa") and flat.told == []
    # from the next evening on everything is as usual
    await clock.to(at(6, 11, 23, 1))
    assert not flat.on("sofa") and switched(flat, on=False)


@pytest.mark.parametrize("start", [at(1, 14, 17, 0)])
async def test_coming_home_to_a_home_that_looked_lived_in(flat: House, clock) -> None:
    """What "Looks lived in" had on belongs to the evening now, and does not go out on whoever comes home."""
    flat.settings["house"]["modes"]["away"] = True
    lamps = {"lamps": [flat.ids["sofa"], flat.ids["shelf"]]}
    chosen = {"on": lamps["lamps"], "off": lamps["lamps"], "when": "dark"}
    await flat.begin("evening", "simulation", evening=chosen, simulation=lamps)
    await flat.mode("away")
    await clock.to(at(1, 14, 20, 0))
    assert "simulation" in {flat.why("sofa"), flat.why("shelf")}
    await flat.mode("away", False)
    await clock.on(seconds=30)
    assert flat.on("sofa", "shelf")
    assert (flat.why("sofa"), flat.why("shelf")) == ("evening", "evening")


# ---------------------------------------------------------------- beside the lamps of people


@pytest.mark.parametrize(
    ("case", "comes"),
    [
        ("another lamp", True),
        ("another lamp since the morning, and this one off by TARS", True),
        ("this one off by hand yesterday", True),
        ("this one off by hand", False),
        ("all of them off by hand", False),
        ("asked to be left alone", False),
    ],
)
async def test_it_comes_beside_a_lamp_somebody_has_on(hass, flat: House, clock, case: str, comes: bool) -> None:
    """Whoever sits on the sofa with light on is at home: that is what the light of the evening is for."""
    await begin(flat, on=("shelf",), when="evening")
    flat.settings["options"]["evening"]["morning"] = {"from": 400, "until": 500, "lamps": [flat.ids["shelf"]]}
    await flat.save()
    if "yesterday" in case:
        await clock.to(at(6, 10, 19))
        await flat.set("shelf", "off")
        await clock.to(at(6, 11, 12))
    if "morning" in case:
        await clock.to(at(6, 11, 7))
    await clock.on(minutes=5)
    await flat.set("sofa", "on", brightness=80)
    if "morning" in case:
        await clock.to(at(6, 11, 12))
        assert not flat.on("shelf")
    if case == "this one off by hand":
        await flat.set("shelf", "on")
        await clock.on(minutes=5)
        await flat.set("shelf", "off")
    if case == "all of them off by hand":
        await clock.on(minutes=5)
        await flat.set("sofa", "off")
    if "alone" in case:
        await flat.tars.hold.async_hold(["living_room"], at(6, 10, 22).time())
    await clock.on(minutes=5)
    assert flat.tars.hold.is_held("living_room")
    day = 11 if "yesterday" in case or "morning" in case else 10
    await clock.to(at(6, day, 18, 0, 10))
    assert flat.on("shelf") is comes
    # and the sofa stays as it was left
    assert flat.now("sofa").state == ("off" if "all" in case else "on")
