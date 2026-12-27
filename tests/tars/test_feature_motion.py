"""Light on motion, see docs/features.md."""

from __future__ import annotations

import time
from datetime import datetime

import pytest
from conftest import BERLIN
from homeassistant.core import Context, Event, callback
from house import House, listeners, timers

from custom_components.tars.inventory import Reader

PERSON = Context(user_id="somebody")


def at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=BERLIN)


# after sunset, before the night
DUSK = at(6, 10, 22, 0)
NOON = at(6, 10, 12, 0)


@pytest.fixture
def start() -> datetime:
    return DUSK


@pytest.fixture
def flat(hass, house: House) -> House:
    """A hallway with two lamps and a sensor, chosen for motion, and a study with neither."""
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("ceiling", "hallway")
    house.lamp("wall", "hallway")
    house.sensor("eye", "hallway")
    house.lamp("desk", "study")
    house.settings["house"]["hold"] = "hour"
    return house


@pytest.fixture
def told(hass) -> list[tuple[float, str, bool]]:
    """When TARS switched something, and why. (The times of `house.calls` depend on the zone of the machine.)"""
    seen: list[tuple[float, str, bool]] = []

    @callback
    def note(event: Event) -> None:
        seen.append((time.time(), event.data["reason"], event.data["on"]))

    hass.bus.async_listen("tars_switched", note)
    return seen


async def begin(flat: House, rooms=("hallway",), without=(), dark=(), minutes=5, done=True):
    options = {"rooms": list(rooms), "without": [flat.ids[n] for n in without], "dark": list(dark), "minutes": minutes}
    return await flat.begin("motion", done=done, motion=options)


async def by_automation(hass, house: House, name: str, state: str = "on") -> None:
    """A change that no person made, so nothing is held."""
    run = Context()
    hass.bus.async_fire("automation_triggered", {"name": "x", "entity_id": "automation.x"}, context=run)
    await house.set(name, state, by=run)


async def come(house: House, sensor: str = "eye") -> None:
    await house.set(sensor, "on")


async def leave(house: House, sensor: str = "eye") -> None:
    await house.set(sensor, "off")


def light_sensor(hass, house: House, monkeypatch, sensor: str = "eye"):
    """Give the device of a motion sensor a light sensor, and return how it reports."""
    entity, owner, roles = f"sensor.{sensor}_lux", house.entity(sensor), Reader.roles
    monkeypatch.setattr(
        Reader, "roles", lambda self, main: roles(self, main) | ({"lux": entity} if main.entity_id == owner else {})
    )

    async def report(value: float | str) -> None:
        hass.states.async_set(entity, str(value))
        await hass.async_block_till_done()

    return report


# ------------------------------------------------------------------ on


async def test_on_when_somebody_comes_into_a_dark_room(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    light = flat.tars.day.light
    assert flat.lit() == {"ceiling", "wall"}
    assert flat.why("ceiling") == "motion"
    *_, names, values = flat.calls[-1]
    assert sorted(names) == ["ceiling", "wall"]
    assert values == {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin, "transition": 1}
    assert set(flat.tars.automatic.following) == {flat.ids["ceiling"], flat.ids["wall"]}


async def test_presence_sensors_count_too(flat: House) -> None:
    flat.sensor("seat", "study", "presence")
    await begin(flat, rooms=("study",))
    await come(flat, "seat")
    assert flat.lit() == {"desk"}


async def test_not_if_a_lamp_of_the_room_is_on(hass, flat: House) -> None:
    await begin(flat)
    await by_automation(hass, flat, "wall")
    await come(flat)
    assert flat.calls == []


@pytest.mark.parametrize("gone", ["unavailable", "unknown"])
async def test_only_off_to_on_is_somebody_coming(flat: House, clock, gone: str) -> None:
    await begin(flat)
    await flat.set("eye", gone)
    await flat.set("eye", "on")
    assert flat.calls == []


async def test_the_first_state_of_a_sensor_is_no_motion(hass, flat: House) -> None:
    await begin(flat)
    hass.states.async_remove(flat.entity("eye"))
    await hass.async_block_till_done()
    hass.states.async_set(flat.entity("eye"), "on", {"device_class": "motion"})
    await hass.async_block_till_done()
    assert flat.calls == []


async def test_coming_back_as_on_counts_as_occupied(hass, flat: House, clock) -> None:
    await begin(flat)
    await flat.set("eye", "unavailable")
    await by_automation(hass, flat, "wall")
    await flat.set("eye", "on")
    await clock.on(hours=2)
    assert flat.on("wall")


@pytest.mark.parametrize("start", [NOON])
async def test_in_daylight_only_rooms_that_are_said_to_be_dark(flat: House) -> None:
    await begin(flat)
    await come(flat)
    assert flat.calls == []
    flat.settings["options"]["motion"]["dark"] = ["hallway"]
    await flat.save()
    await leave(flat)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize(("start", "dark"), [(at(6, 10, 20, 0), False), (at(6, 10, 21, 0), True)])
async def test_dark_when_the_sun_is_less_than_five_degrees_up(flat: House, dark: bool) -> None:
    # on this day the sun sets at about 21:25 here: at 20:00 it is more than 5 degrees up, at 21:00 less
    await begin(flat)
    await come(flat)
    assert bool(flat.lit()) is dark


async def test_somebody_is_there_and_it_gets_dark(hass, flat: House, clock, monkeypatch) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(500)
    await come(flat)
    await lux(3)
    await clock.on(hours=1)
    assert flat.calls == []
    await leave(flat)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize(("start", "value", "lit"), [(NOON, 39, True), (NOON, 40, False), (DUSK, 41, False)])
async def test_the_light_sensor_decides(hass, flat: House, clock, monkeypatch, value: int, lit: bool) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat, dark=("hallway",))  # the sensor comes before the list and before the sun
    await clock.on(seconds=5)
    await lux(value)
    await come(flat)
    assert bool(flat.lit()) is lit


@pytest.mark.parametrize("start", [NOON])
async def test_its_own_light_does_not_count(hass, flat: House, clock, monkeypatch) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(10)
    await come(flat)
    await clock.on(seconds=5)
    await lux(300)
    await leave(flat)
    await clock.on(minutes=5, seconds=1)
    assert flat.lit() == set()
    await come(flat)  # right after: the 300 were its own light, the 10 before count
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize("start", [NOON])
async def test_the_last_value_that_counted_lasts_an_hour(hass, flat: House, clock, monkeypatch) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(10)
    await by_automation(hass, flat, "ceiling")
    await clock.on(seconds=5)
    await lux(300)
    await by_automation(hass, flat, "ceiling", "off")
    await clock.on(minutes=59)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}
    for name in ("ceiling", "wall"):
        await by_automation(hass, flat, name, "off")
    await leave(flat)
    await clock.on(hours=2)
    await come(flat)  # too old now, and at this time of the day the sun is high
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [NOON])
async def test_a_value_measured_in_the_dark_counts_however_old(hass, flat: House, clock, monkeypatch) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(10)
    await clock.on(hours=3)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize("answer", ["unavailable", "unknown", "nonsense"])
async def test_a_light_sensor_without_an_answer(hass, flat: House, clock, monkeypatch, answer: str) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(answer)
    await come(flat)  # as without a light sensor: the sun is down
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize("start", [NOON])
async def test_the_last_counting_value_survives_a_restart(hass, flat: House, clock, monkeypatch) -> None:
    lux = light_sensor(hass, flat, monkeypatch)
    await begin(flat)
    await clock.on(seconds=5)
    await lux(10)
    await by_automation(hass, flat, "ceiling")
    await clock.on(seconds=5)
    await lux(300)
    await flat.restart()
    await by_automation(hass, flat, "ceiling", "off")
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}


@pytest.mark.parametrize(
    ("start", "asleep"),
    [
        (at(6, 10, 22, 59), False),
        (at(6, 10, 23, 1), True),
        (at(6, 11, 3, 30), True),
        (at(6, 11, 5, 45), True),
        (at(6, 11, 6, 45), True),
        (at(6, 11, 7, 1), False),
    ],
)
@pytest.mark.parametrize("why", ["bed", "waking light"])
async def test_nobody_is_dazzled_in_bed(flat: House, start, asleep: bool, why: str) -> None:
    room = "bedroom" if why == "bed" else "study"
    flat.lamp("bedside", "bedroom")
    flat.sensor("corner", room)
    if why != "bed":
        flat.settings["features"]["wake"] = True
        flat.settings["options"]["wake"] = {"room": room, "lamps": []}
    await begin(flat, rooms=(room, "hallway"), dark=(room, "hallway"))
    await come(flat, "corner")
    assert bool(flat.lit()) is not asleep
    await come(flat)  # the hallway has no bed
    assert flat.on("ceiling")


@pytest.mark.parametrize("start", [at(6, 10, 23, 30)])
async def test_the_waking_light_only_counts_while_it_is_on(flat: House) -> None:
    flat.sensor("seat", "study")
    flat.settings["options"]["wake"] = {"room": "study", "lamps": []}
    await begin(flat, rooms=("study",))
    await come(flat, "seat")
    assert flat.lit() == {"desk"}


@pytest.mark.parametrize("start", [at(6, 10, 23, 30)])
async def test_a_night_that_is_left_out(flat: House) -> None:
    flat.lamp("bedside", "bedroom")
    flat.sensor("corner", "bedroom")
    flat.settings["house"]["skip"] = {"work": ["night"], "free": ["night"]}
    await begin(flat, rooms=("bedroom",))
    await come(flat, "corner")
    assert flat.lit() == {"bedside"}  # the phase before goes on


# ------------------------------------------------------------------ off


async def test_off_when_empty_for_long_enough(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    await clock.on(minutes=20)
    assert flat.lit()
    await leave(flat)
    await clock.on(minutes=4, seconds=59)
    assert flat.lit() == {"ceiling", "wall"}
    await clock.on(seconds=2)
    assert flat.lit() == set()
    assert flat.calls[-1][1] == "light.turn_off" and flat.calls[-1][3] == {"transition": 3}
    assert flat.why("ceiling") == "motion"


async def test_somebody_again_starts_the_minutes_anew(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    await leave(flat)
    await clock.on(minutes=4)
    await come(flat)
    await clock.on(minutes=4)
    await leave(flat)
    await clock.on(minutes=4)
    assert flat.lit()
    await clock.on(minutes=2)
    assert not flat.lit()


async def test_every_sensor_has_to_be_off(flat: House, clock) -> None:
    flat.sensor("second", "hallway", "presence")
    await begin(flat)
    await come(flat)
    await come(flat, "second")
    await leave(flat)
    await clock.on(minutes=30)
    assert flat.lit()
    await leave(flat, "second")
    await clock.on(minutes=4)
    assert flat.lit()
    await clock.on(minutes=2)
    assert not flat.lit()


async def test_no_matter_who_switched_it_on(hass, flat: House, clock) -> None:
    await begin(flat)
    await by_automation(hass, flat, "wall")
    await clock.on(minutes=4)
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert flat.lit() == set()


async def test_switched_on_in_a_room_long_empty(hass, flat: House, clock) -> None:
    await begin(flat)
    await clock.on(minutes=30)
    await by_automation(hass, flat, "wall")
    await clock.on(minutes=4)
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert flat.lit() == set()


async def test_not_while_held_and_then_the_minutes_begin_anew(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("wall", "on", by=PERSON)  # by hand, so held for an hour
    await clock.on(minutes=59)
    assert flat.on("wall")
    await clock.on(minutes=5)  # the hold has ended a few minutes ago
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert not flat.on("wall")


async def test_a_held_room_gets_no_light(flat: House) -> None:
    await begin(flat)
    await flat.tars.hold.async_hold(["hallway"], "hour")
    await come(flat)
    assert flat.calls == []


async def test_what_somebody_switches_off_stays_off(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    await clock.on(seconds=30)
    for name in ("ceiling", "wall"):
        await flat.set(name, "off", by=PERSON)
    await leave(flat)
    await come(flat)  # before "by hand" has made up its mind
    assert not flat.lit()
    await clock.on(seconds=3)
    await leave(flat)
    await come(flat)
    assert not flat.lit()


async def test_a_sensor_that_is_gone_says_nothing(flat: House, clock) -> None:
    flat.sensor("second", "hallway")
    await begin(flat)
    await come(flat)
    await flat.set("second", "unavailable")
    await leave(flat)
    await clock.on(minutes=5, seconds=2)
    assert not flat.lit()


async def test_a_sensor_that_goes_silent_saw_somebody_until_then(flat: House, clock) -> None:
    flat.sensor("second", "hallway")
    await begin(flat)
    await come(flat)
    await clock.on(minutes=20)
    await flat.set("eye", "unavailable")
    await clock.on(minutes=4)
    assert flat.lit()
    await clock.on(minutes=2)
    assert not flat.lit()


@pytest.mark.parametrize("gone", ["unavailable", "unknown"])
async def test_without_any_sensor_only_its_own_after_half_an_hour(hass, flat: House, clock, gone: str) -> None:
    await begin(flat)
    await come(flat)
    # off and on again by somebody else: this one is not TARS's any more
    await by_automation(hass, flat, "ceiling", "off")
    await by_automation(hass, flat, "ceiling")
    await flat.set("eye", gone)
    await clock.on(minutes=29)
    assert flat.lit() == {"ceiling", "wall"}
    await clock.on(minutes=2)
    assert flat.lit() == {"ceiling"}  # motion had switched on the other one


async def test_a_sensor_that_never_answers(flat: House, clock) -> None:
    flat.sensor("broken", "study", state="unavailable")
    await begin(flat, rooms=("study",))
    await flat.set("desk", "on")
    await clock.on(hours=3)
    assert flat.on("desk")


async def test_a_sensor_that_comes_back(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    await flat.set("eye", "unavailable")
    await clock.on(minutes=10)
    await flat.set("eye", "off")
    await clock.on(minutes=4)
    assert flat.lit()
    await clock.on(minutes=2)
    assert not flat.lit()


async def test_lamps_that_are_gone_or_do_not_answer(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("wall", "unavailable")
    await come(flat)
    assert flat.lit() == {"ceiling"}
    assert flat.calls[-1][2] == ["ceiling"]
    flat.silent.add("ceiling")
    await leave(flat)
    await clock.on(minutes=6)
    assert flat.on("ceiling") and flat.calls[-1][1] == "light.turn_off"
    count = len(flat.calls)
    await clock.on(hours=1)
    assert len(flat.calls) == count  # not again and again
    await flat.set("wall", "on")
    flat.silent.clear()
    await clock.on(minutes=6)
    assert not flat.lit()


# ------------------------------------------------------------------ which lamps


async def test_lamps_left_out(hass, flat: House, clock) -> None:
    await begin(flat, without=("wall",))
    await by_automation(hass, flat, "wall")
    await come(flat)  # the lamp left out doesn't count as a lamp that is on
    assert flat.lit() == {"ceiling", "wall"}
    await leave(flat)
    await clock.on(minutes=6)
    assert flat.lit() == {"wall"}


@pytest.mark.parametrize("reason", ["evening", "wake", "simulation"])
async def test_not_the_light_of_others(flat: House, clock, reason: str) -> None:
    await begin(flat)
    await flat.tars.automatic.async_switch([flat.ids["wall"]], True, reason)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall"}
    assert flat.calls[-1][2] == ["ceiling"]
    await leave(flat)
    await clock.on(minutes=40)
    assert not flat.on("ceiling")
    assert [names for _, called, names, _ in flat.calls if called == "light.turn_off" and "ceiling" in names] == [
        ["ceiling"]
    ]


async def test_not_the_lamps_in_other_hands(flat: House, clock) -> None:
    await begin(flat)
    await clock.on(seconds=10)  # TARS has had its own look at what is in other hands
    flat.tars.automatic.kept = {flat.ids["wall"]}
    flat.tars.features["motion"].async_review()
    await come(flat)
    assert flat.lit() == {"ceiling"}
    await leave(flat)
    await flat.set("wall", "on")
    await clock.on(minutes=40)
    assert flat.on("wall")
    # given to TARS: the minutes begin anew
    await flat.tars.hold.async_release()
    flat.tars.automatic.kept = set()
    flat.tars.features["motion"].async_review()
    await clock.on(minutes=4)
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert not flat.on("wall")


async def test_not_hidden_lamps_and_sockets_only_with_a_lamp(flat: House, clock) -> None:
    flat.lamp("secret", "hallway", hidden=True)
    flat.socket("floor_lamp", "hallway", lamp=True)
    flat.socket("charger", "hallway")
    await begin(flat)
    await come(flat)
    assert flat.lit() == {"ceiling", "wall", "floor_lamp"}


# ------------------------------------------------------------------ when it does nothing


@pytest.mark.parametrize("case", ["switched off", "not started", "away", "room not chosen"])
async def test_nothing(hass, flat: House, clock, case: str) -> None:
    if case == "switched off":
        await flat.begin(motion={"rooms": ["hallway"]})
    else:
        await begin(flat, done=case != "not started", rooms=() if case == "room not chosen" else ("hallway",))
    if case == "away":
        await flat.mode("away")
        await clock.on(minutes=30)
    await come(flat)
    assert not flat.lit()
    await leave(flat)
    await by_automation(hass, flat, "wall")
    await clock.on(minutes=40)
    assert flat.lit() == {"wall"}
    assert not flat.feature("motion").waits("off hallway")


async def test_after_away_the_minutes_begin_anew(hass, flat: House, clock) -> None:
    await begin(flat)
    await flat.mode("away")
    await clock.on(minutes=30)
    await by_automation(hass, flat, "wall")
    await clock.on(minutes=30)
    await flat.mode("away", False)
    await clock.on(minutes=4)
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert not flat.on("wall")


@pytest.mark.parametrize("gone", ["room", "sensor", "lamps"])
async def test_a_room_that_is_gone(hass, flat: House, clock, gone: str) -> None:
    await begin(flat)
    await come(flat)
    await leave(flat)
    if gone == "room":
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "hallway"]
        for name in ("ceiling", "wall", "eye"):
            del flat.settings["devices"][flat.ids[name]]["room"]
    else:
        for name in ("eye",) if gone == "sensor" else ("ceiling", "wall"):
            flat.settings["devices"][flat.ids[name]]["hidden"] = True
    await flat.save()
    assert flat.feature("motion").rooms() == set()
    await clock.on(minutes=40)
    assert flat.lit() == {"ceiling", "wall"}


# ------------------------------------------------------------------ restarts and settings


@pytest.mark.parametrize("before", [0, 4, 30])
async def test_a_restart_gives_an_empty_room_its_minutes_again(flat: House, clock, before: int) -> None:
    await begin(flat)
    await come(flat)
    await clock.on(seconds=30)
    await leave(flat)
    await clock.on(minutes=before)
    lit = flat.lit()
    await flat.restart()
    assert flat.lit() == lit  # nothing goes on
    await clock.on(minutes=4)
    assert flat.lit() == lit
    await clock.on(minutes=2)
    assert not flat.lit()


async def test_after_a_restart_nothing_goes_on(flat: House, clock) -> None:
    await begin(flat)
    await flat.restart(flat.set("eye", "on"))
    await clock.on(minutes=1)
    assert flat.calls == []


async def test_the_minutes_change_in_the_middle(flat: House, clock) -> None:
    await begin(flat, minutes=30)
    await come(flat)
    await leave(flat)
    await clock.on(minutes=10)
    flat.settings["options"]["motion"]["minutes"] = 60
    await flat.save()
    await clock.on(minutes=40)
    assert flat.lit()
    flat.settings["options"]["motion"]["minutes"] = 5
    await flat.save()
    await clock.on(seconds=1)
    assert not flat.lit()


async def test_switched_on_in_the_middle(hass, flat: House, clock) -> None:
    await flat.begin(motion={"rooms": ["hallway"]})
    await by_automation(hass, flat, "wall")
    await clock.on(minutes=30)
    flat.settings["features"]["motion"] = True
    await flat.save()
    await clock.on(minutes=4)
    assert flat.on("wall")
    await clock.on(minutes=2)
    assert not flat.lit()


# ------------------------------------------------------------------ the clock changes


@pytest.mark.parametrize(
    "start", [datetime(2026, 3, 29, 1, 57, tzinfo=BERLIN), datetime(2026, 10, 25, 2, 57, tzinfo=BERLIN)]
)
async def test_the_minutes_are_real_ones_when_the_clock_changes(flat: House, told, clock, start) -> None:
    # long enough to end after the hour that is left out or comes twice: the test clock can't stop inside that one
    await begin(flat, minutes=90)
    await come(flat)
    await leave(flat)
    since = time.time()

    async def pass_until(minutes: float) -> None:
        await clock.to(datetime.fromtimestamp(since + minutes * 60, BERLIN))

    await pass_until(89)
    assert flat.lit()
    await pass_until(91)
    assert not flat.lit()
    when, reason, on = told[-1]
    assert (reason, on) == ("motion", False) and when - since == pytest.approx(90 * 60, abs=1)
    await come(flat)
    assert flat.lit()


# ------------------------------------------------------------------ taking over


async def test_serves_only_what_it_really_does(flat: House, clock) -> None:
    flat.sensor("seat", "study")
    ceiling, wall, desk = (flat.ids[name] for name in ("ceiling", "wall", "desk"))
    await begin(flat, without=("wall",))
    motion = flat.feature("motion")

    def serves(*lamps: str) -> bool:
        return motion.serves({"lamps": list(lamps), "match": {"by": "motion"}})

    assert serves(ceiling)
    assert not serves() and not serves(wall) and not serves(desk) and not serves(ceiling, desk)
    # they are still in the hands of what is to be replaced
    flat.tars.automatic.kept = {ceiling}
    assert serves(ceiling)
    await flat.set("eye", "unavailable")
    assert not serves(ceiling)
    await flat.set("eye", "on")
    assert serves(ceiling)
    flat.settings["devices"][ceiling]["hidden"] = True
    await flat.save()
    assert not serves(ceiling)
    del flat.settings["devices"][ceiling]["hidden"]
    flat.settings["features"]["motion"] = False
    await flat.save()
    assert not serves(ceiling)


async def test_its_rooms(flat: House) -> None:
    flat.sensor("seat", "kitchen")
    await begin(flat, rooms=("hallway", "study", "kitchen", "nowhere"))
    # the study has no sensor, the kitchen no lamp
    assert flat.feature("motion").rooms() == {"hallway"}


async def test_nothing_is_left_behind(hass, flat: House, clock) -> None:
    before = listeners(hass), timers(hass)
    await begin(flat)
    await come(flat)
    await leave(flat)
    assert flat.feature("motion").waits("off hallway")
    await flat.stop()
    assert (listeners(hass), timers(hass)) == before


# ------------------------------------------------------------------ a lamp has power again


async def power_again(flat: House, clock, name: str = "ceiling") -> None:
    await flat.set(name, "unavailable")
    await clock.on(minutes=2)
    await flat.set(name, "on", brightness=254, color_mode="color_temp", color_temp_kelvin=2732)


@pytest.mark.parametrize("had", ["off", "nothing"])
async def test_power_again_in_a_room_long_empty(flat: House, clock, had: str) -> None:
    """Somebody may have used the switch on the wall to have light. The minutes count from then on."""
    await begin(flat)
    if had == "off":
        await come(flat)
        await leave(flat)
    await clock.on(hours=5)
    assert not flat.lit()
    await power_again(flat, clock)
    await clock.on(minutes=4.5)
    assert flat.lit() == {"ceiling"} and flat.level("ceiling") == 100
    await clock.on(minutes=1)
    assert not flat.lit()


async def test_power_again_while_somebody_is_there(flat: House, clock) -> None:
    await begin(flat)
    await come(flat)
    await clock.on(minutes=1)
    await power_again(flat, clock)
    assert flat.level("ceiling") == 100
    await clock.on(seconds=31)
    assert flat.level("ceiling") == flat.tars.day.light.level and flat.why("ceiling") == "motion"
    assert flat.ids["ceiling"] in flat.tars.automatic.following
    await leave(flat)
    await clock.on(minutes=6)
    assert not flat.lit()


async def test_power_again_stays_until_the_hold_is_over(flat: House, clock) -> None:
    flat.settings["house"]["power"] = "stay"
    await begin(flat)
    await come(flat)
    await leave(flat)
    await power_again(flat, clock)
    await clock.on(minutes=50)
    assert flat.on("ceiling") and flat.level("ceiling") == 100
    await clock.on(minutes=20)  # the hold of an hour, and the minutes
    assert not flat.lit()


async def test_power_again_leaves_the_evening_light_to_the_evening(flat: House, clock) -> None:
    lamp = flat.ids["ceiling"]
    options = {"rooms": ["hallway"], "without": [], "dark": [], "minutes": 5}
    await flat.begin("motion", "evening", motion=options, evening={"on": [lamp], "off": [lamp]})
    assert flat.why("ceiling") == "evening"
    await power_again(flat, clock)
    await clock.on(minutes=30)
    assert flat.why("ceiling") == "evening" and flat.level("ceiling") == flat.tars.day.light.level
