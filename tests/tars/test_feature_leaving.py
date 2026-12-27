"""Leaving, see "Leaving" in docs/features.md."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import BERLIN
from homeassistant.core import Context
from house import House, listeners, timers

PERSON = Context(user_id="somebody")
EVENING = datetime(2026, 1, 14, 18, 0, tzinfo=BERLIN)
LAMPS = ("sofa", "ceiling", "desk")


@pytest.fixture
def start() -> datetime:
    return EVENING


@pytest.fixture
async def flat(hass, house: House) -> House:
    hass.config.latitude, hass.config.longitude = 52.0, 10.0
    house.lamp("sofa", "living_room", state="on")
    house.lamp("ceiling", "hallway", state="on")
    house.lamp("desk", "study", state="on")
    house.sensor("eye", "hallway")
    house.sensor("there", "living_room", "presence")
    house.sensor("entrance", "hallway", "door")
    return house


def gone(house: House) -> bool:
    return house.feature("leaving").gone


async def leave(house: House, clock, minutes: float = 10.1) -> None:
    await house.mode("away")
    await clock.on(minutes=minutes)


async def test_nothing_changes_at_first(flat: House, clock) -> None:
    await flat.begin()
    await flat.mode("away")
    await clock.on(minutes=9, seconds=50)
    assert flat.lit() == set(LAMPS) and not flat.calls and not gone(flat)


async def test_after_ten_quiet_minutes_all_lamps_go_off(flat: House, clock) -> None:
    await flat.begin()
    told = []
    flat.feature("leaving").async_listen(lambda: told.append(gone(flat)))
    await leave(flat, clock)
    assert gone(flat) and flat.lit() == set()
    assert {flat.why(name) for name in LAMPS} == {"away"}
    assert told == [False, True]
    assert [action for _, action, _, _ in flat.calls] == ["light.turn_off"]
    assert flat.feature("leaving").since == EVENING


async def test_away_that_was_switched_off_again_does_nothing(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock, 9)
    await flat.mode("away", False)
    assert not gone(flat) and flat.feature("leaving").since is None
    await clock.on(hours=2)
    assert flat.lit() == set(LAMPS)


@pytest.mark.parametrize("name", ["eye", "there"])
async def test_somebody_who_is_seen_is_not_gone(flat: House, clock, name: str) -> None:
    await flat.begin()
    await leave(flat, clock, 8)
    await flat.set(name, "on")
    await clock.on(minutes=30)
    assert not gone(flat)
    await flat.set(name, "off")
    await clock.on(minutes=9, seconds=50)
    assert not gone(flat)
    await clock.on(seconds=20)
    assert gone(flat)


async def test_somebody_is_seen_when_away_begins(flat: House, clock) -> None:
    await flat.begin()
    await flat.set("eye", "on")
    await leave(flat, clock, 20)
    assert not gone(flat)


@pytest.mark.parametrize("states", [("on",), ("on", "off")])
async def test_a_door_that_changes_starts_the_minutes_anew(flat: House, clock, states) -> None:
    await flat.begin()
    await flat.set("entrance", states[0])
    if len(states) > 1:
        await flat.mode("away")
        await clock.on(minutes=6)
        await flat.set("entrance", states[1])
    else:
        await flat.set("entrance", "off")
        await flat.mode("away")
        await clock.on(minutes=6)
        await flat.set("entrance", "on")
    await clock.on(minutes=9, seconds=50)
    assert not gone(flat)
    await clock.on(seconds=20)
    # an open door is nothing that goes on: only that it has changed counts
    assert gone(flat)


async def test_an_answer_that_is_missing_is_no_touch(flat: House, clock) -> None:
    await flat.begin()
    await flat.mode("away")
    await clock.on(minutes=6)
    for name, state in (("eye", "unavailable"), ("entrance", "unavailable"), ("sofa", "unavailable")):
        await flat.set(name, state)
    await flat.set("entrance", "on")
    await flat.set("sofa", "on")
    await clock.on(minutes=4, seconds=5)
    assert gone(flat)


@pytest.mark.parametrize("by", [None, PERSON])
async def test_a_lamp_used_by_hand_starts_the_minutes_anew(flat: House, clock, by) -> None:
    await flat.begin()
    await flat.mode("away")
    await clock.on(minutes=8)
    await flat.set("desk", "off", by=by)
    await clock.on(minutes=9, seconds=50)
    assert not gone(flat)
    await clock.on(seconds=20)
    assert gone(flat)


async def test_neither_tars_nor_an_automation_touches_anything(hass, flat: House, clock) -> None:
    await flat.begin()
    await flat.mode("away")
    await clock.on(minutes=8)
    await flat.tars.automatic.async_switch([flat.ids["desk"]], False, "timer")
    await flat.tars.automatic.async_switch([flat.ids["ceiling"]], True, "timer", {"brightness_pct": 40})
    run = Context()
    hass.bus.async_fire("automation_triggered", {"name": "x", "entity_id": "automation.x"}, context=run)
    await flat.set("sofa", "off", by=run)
    await clock.on(seconds=20)
    # the lamp reports once more, rounded and without a name
    await flat.set("ceiling", "on", brightness=99)
    await clock.on(minutes=1, seconds=45)
    assert gone(flat)


async def test_a_sensor_that_is_stuck_does_not_count(flat: House, clock) -> None:
    await flat.begin()
    await flat.set("eye", "on")
    await leave(flat, clock, 44)
    assert not gone(flat)
    await clock.on(minutes=2)
    assert gone(flat) and flat.lit() == set()
    # and when it lets go after all, that is nothing either
    await flat.set("desk", "on", by=PERSON)
    await clock.on(minutes=8)
    await flat.set("eye", "off")
    await clock.on(minutes=2, seconds=5)
    assert flat.lit() == set()


async def test_a_sensor_that_had_been_stuck_before(flat: House, clock) -> None:
    await flat.begin()
    await flat.set("there", "on")
    await clock.on(hours=1)
    await leave(flat, clock)
    assert gone(flat)


async def test_without_any_sensor(house: House, clock) -> None:
    house.lamp("desk", "study", state="on")
    await house.begin()
    await leave(house, clock, 9.9)
    assert not gone(house)
    await clock.on(seconds=10)
    assert gone(house) and house.lit() == set()


async def test_what_is_switched_on_by_hand_afterwards_goes_off_the_same_way(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    for _ in range(2):
        await clock.on(hours=1)
        await flat.set("sofa", "on")
        await clock.on(minutes=5)
        # the neighbour is still walking about
        await flat.set("eye", "on")
        await clock.on(minutes=20)
        await flat.set("eye", "off")
        await clock.on(minutes=9, seconds=50)
        assert flat.on("sofa") and gone(flat)
        await clock.on(seconds=20)
        assert not flat.on("sofa") and flat.why("sofa") == "away"


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("power", ["usual", "stay"])
@pytest.mark.parametrize("name", ["sofa", "desk"], ids=["with a sensor", "without"])
async def test_a_lamp_with_power_again_does_not_burn_until_they_are_back(
    flat: House, clock, name: str, power: str, stale: bool
) -> None:
    """Everybody is on holiday, there was no power for a while, and now the lamp shines by itself."""
    flat.settings["house"]["power"] = power
    await flat.begin()
    await leave(flat, clock)
    await clock.on(hours=5)
    await flat.set(name, "unavailable")
    await clock.on(minutes=20)
    if stale:
        await flat.set(name, "off")
    await flat.set(name, "on", brightness=254)
    await clock.on(minutes=5)
    assert flat.lit() == {name}
    await clock.on(minutes=5, seconds=10)
    assert flat.lit() == set()


async def test_movement_alone_switches_nothing_off_once_they_are_gone(hass, flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    run = Context()
    hass.bus.async_fire("automation_triggered", {"name": "x", "entity_id": "automation.x"}, context=run)
    await flat.set("desk", "on", by=run)
    await flat.set("eye", "on")
    await flat.set("eye", "off")
    await clock.on(hours=1)
    assert flat.on("desk") and gone(flat)


async def test_gone_survives_a_restart(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    flat.calls.clear()
    await flat.restart()
    assert gone(flat)
    await clock.on(hours=1)
    assert not flat.calls


async def test_a_restart_before_they_are_gone(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock, 8)
    await flat.restart()
    await clock.on(minutes=9, seconds=50)
    assert not gone(flat) and flat.lit() == set(LAMPS)
    await clock.on(seconds=20)
    assert gone(flat) and flat.lit() == set()


async def test_a_restart_while_the_neighbour_has_light(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    await flat.set("sofa", "on")
    await clock.on(minutes=3)
    await flat.restart()
    assert flat.on("sofa")
    await clock.on(minutes=10, seconds=5)
    assert not flat.on("sofa")


async def test_a_new_away_begins_from_the_start(flat: House, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    await flat.mode("away", False)
    assert not gone(flat)
    await clock.on(seconds=1)
    await flat.set("desk", "on", by=PERSON)
    await flat.mode("away")
    assert not gone(flat)
    await flat.restart()
    assert not gone(flat)
    await clock.on(minutes=10, seconds=5)
    assert gone(flat) and flat.lit() == set()


async def test_not_before_the_start(flat: House, clock) -> None:
    await flat.begin(done=False)
    await leave(flat, clock, 60)
    assert flat.lit() == set(LAMPS) and not gone(flat) and flat.feature("leaving").shown(lambda _: True) == {}
    # started while away: the minutes begin then
    await flat.tars.store.async_set_place({"page": "done", "done": True})
    await clock.on(minutes=9)
    assert not gone(flat)
    await clock.on(minutes=2)
    assert gone(flat)


async def test_a_held_room_does_not_keep_its_light(flat: House, clock) -> None:
    await flat.begin()
    await flat.tars.hold.async_hold(["living_room"], "morning")
    await leave(flat, clock)
    assert flat.lit() == set()


async def test_not_the_lamps_that_are_not_for_tars(flat: House, clock) -> None:
    flat.lamp("theirs", "study", state="on")
    flat.lamp("secret", "study", state="on", hidden=True)
    flat.lamp("nowhere", None, state="on")
    flat.socket("fairy", "study", state="on", lamp=True)
    flat.socket("fridge", "kitchen", state="on")
    await flat.begin()
    await clock.on(seconds=10)  # TARS has had its own look at what is in other hands
    flat.tars.automatic.kept = {flat.ids["theirs"]}
    await leave(flat, clock)
    assert flat.lit() == {"theirs", "secret", "nowhere", "fridge"}


async def test_the_settings_change_in_the_middle(flat: House, clock) -> None:
    await flat.begin()
    await flat.set("eye", "on")
    await leave(flat, clock, 5)
    # the sensor that sees the cat is taken out, and a room goes away
    flat.settings["devices"][flat.ids["eye"]]["hidden"] = True
    del flat.settings["devices"][flat.ids["desk"]]["room"]
    flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "study"]
    await flat.save()
    await clock.on(minutes=6)
    assert gone(flat) and flat.lit() == {"desk"}


async def test_a_lamp_that_never_answers_does_not_stop_the_others(flat: House, clock) -> None:
    await flat.begin()
    flat.silent = {"sofa"}
    await flat.set("desk", "unavailable")
    await leave(flat, clock)
    assert gone(flat) and flat.lit() == {"sofa"}
    await flat.set("desk", "on")
    await clock.on(hours=1)
    # coming back is nobody
    assert flat.on("desk")


async def test_what_the_interface_is_told(flat: House, clock) -> None:
    await flat.begin()
    feature = flat.feature("leaving")
    assert feature.shown(lambda _: True) == {}
    await flat.mode("away")
    since = "2026-01-14T18:00:00+01:00"
    assert feature.shown(lambda _: True) == {"away": {"gone": False, "since": since}}
    await clock.on(minutes=11)
    assert feature.shown(lambda _: True) == {"away": {"gone": True, "since": since}}
    await flat.restart()
    assert flat.feature("leaving").shown(lambda _: True) == {"away": {"gone": True, "since": since}}


async def test_when_the_light_of_looks_lived_in_comes(flat: House, clock) -> None:
    await flat.begin("simulation", simulation={"lamps": [flat.ids["sofa"]]})
    feature = flat.feature("leaving")
    await flat.mode("away")
    assert "simulation" not in feature.shown(lambda _: True)["away"]
    await clock.on(minutes=11)
    shown = feature.shown(lambda _: True)["away"]["simulation"]
    begins, ends = (datetime.fromisoformat(shown[key]) for key in ("from", "until"))
    # a living room on a winter evening: from dusk until about bedtime, on the clock of the home
    assert datetime(2026, 1, 14, 15, 30, tzinfo=BERLIN) <= begins <= datetime(2026, 1, 14, 17, 15, tzinfo=BERLIN)
    assert datetime(2026, 1, 14, 22, 25, tzinfo=BERLIN) <= ends <= datetime(2026, 1, 14, 23, 15, tzinfo=BERLIN)
    assert shown["from"].endswith("+01:00")
    # only for who may see one of these lamps
    assert "simulation" not in feature.shown(lambda entity: entity == flat.entity("desk"))["away"]
    flat.settings["features"]["simulation"] = False
    await flat.save()
    assert "simulation" not in feature.shown(lambda _: True)["away"]


# the clock jumps from 2:00 to 3:00 on 29 March, and from 3:00 back to 2:00 on 25 October
@pytest.mark.parametrize(
    "start", [datetime(2026, 3, 29, 1, 55, tzinfo=BERLIN), datetime(2026, 10, 25, 2, 55, tzinfo=BERLIN)]
)
async def test_ten_minutes_are_ten_minutes_when_the_clock_changes(flat: House, clock, monkeypatch) -> None:
    # freezegun forgets which of the two half past twos it is, so the test clock has to count in UTC
    monkeypatch.setitem(type(clock).to.__globals__, "datetime", SimpleNamespace(now=lambda _: datetime.now(UTC)))
    await flat.begin()
    await flat.mode("away")
    # minutes that really pass, not minutes on the clock of the home
    switched = datetime.now(UTC)
    await clock.to(switched + timedelta(minutes=9.8))
    assert not gone(flat)
    await clock.to(switched + timedelta(minutes=10.1))
    assert gone(flat) and flat.lit() == set()


async def test_nothing_is_left_behind(hass, house: House, clock) -> None:
    before = listeners(hass), timers(hass)
    house.lamp("desk", "study", state="on")
    house.sensor("eye", "study")
    await house.begin()
    await house.mode("away")
    await house.set("eye", "on")
    await house.stop()
    assert (listeners(hass), timers(hass)) == before
