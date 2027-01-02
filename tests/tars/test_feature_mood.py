"""Light from before comes back, and what else a room can have of its own. See "One room of its own" in docs/features.md."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from conftest import BERLIN
from homeassistant.core import Context, HomeAssistant
from house import House
from test_feature_motion import by_automation, light_sensor

PERSON = Context(user_id="somebody")
DUSK = datetime(2026, 6, 10, 22, 0, tzinfo=BERLIN)
NOON = datetime(2026, 6, 10, 12, 0, tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return DUSK


@pytest.fixture
def flat(hass: HomeAssistant, house: House) -> House:
    """A kitchen with two lamps and a sensor, open to a living room with one."""
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("spots", "kitchen")
    house.lamp("pendant", "kitchen", effects=True)
    house.sensor("eye", "kitchen", "presence")
    house.lamp("sofa", "living_room")
    house.settings["house"]["hold"] = "morning"
    return house


async def begin(flat: House, minutes: int = 5, **each: Any) -> None:
    await flat.begin("motion", "choreo", motion={"rooms": ["kitchen"], "minutes": minutes, "each": {"kitchen": each}})


BACK = {"after": 30, "back": {"minutes": 20, "with": "living_room"}}


async def evening(hass: HomeAssistant, flat: House) -> None:
    """Somebody on the sofa has chosen light for both rooms: a pendant in colour, and no spots."""
    shade = {"color_mode": "xy", "hs_color": (20, 90), "rgb_color": (255, 102, 25), "color_temp_kelvin": None}
    await flat.set("sofa", "on", by=PERSON, brightness=77, color_mode="color_temp", color_temp_kelvin=2200)
    await flat.set("pendant", "on", by=PERSON, brightness=51, **shade)


def mood(flat: House) -> tuple[bool, int, Any]:
    now = flat.now("pendant").attributes
    return flat.on("spots"), flat.level("pendant"), now.get("color_mode")


MOOD = (False, 20, "xy")


async def walk(flat: House, clock: Any, seconds: float) -> None:
    """Come in, stay so long, and go."""
    await flat.set("eye", "on")
    await clock.on(seconds=seconds)
    await flat.set("eye", "off")


# ---------------------------------------------------------------- the mood comes back


async def test_bright_for_whoever_comes_and_then_as_before(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    assert flat.tars.hold.is_by_hand("kitchen")
    until = flat.tars.hold.holds["kitchen"]

    await flat.set("eye", "on")
    day = flat.tars.day.light
    assert flat.on("spots") and flat.level("spots") == flat.level("pendant") == day.level
    assert flat.now("pendant").attributes["color_mode"] == "color_temp" and flat.why("spots") == "motion"
    assert not flat.tars.hold.is_held("kitchen")
    await clock.on(seconds=40)
    await flat.set("eye", "off")
    await clock.on(seconds=28)
    assert flat.on("spots")
    await clock.on(seconds=3)
    assert mood(flat) == MOOD
    assert flat.now("pendant").attributes["hs_color"][0] == pytest.approx(20, abs=1)
    assert {call[3]["transition"] for call in flat.calls[-2:]} == {3.0} and flat.why("pendant") == "mood"
    # and it is theirs again, for as long as it would have been
    assert flat.tars.hold.is_by_hand("kitchen") and flat.tars.hold.holds["kitchen"] == until
    await clock.on(minutes=30)
    assert mood(flat) == MOOD and flat.level("sofa") == 30


async def test_as_often_as_somebody_comes(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    for pause in (300, 65, 31, 400):
        await clock.on(seconds=pause)
        await flat.set("eye", "on")
        assert flat.on("spots"), pause
        await clock.on(seconds=20)
        await flat.set("eye", "off")
        await clock.on(seconds=31)
        assert mood(flat) == MOOD, pause


async def test_other_lamps_of_the_scene_stay_untouched(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await walk(flat, clock, 30)
    await clock.on(minutes=1)
    assert not any("sofa" in names for _, _, names, _ in flat.calls)


@pytest.mark.parametrize(("minutes", "comes_back"), [(19, True), (21, False)])
async def test_after_cooking_it_goes_off(
    hass: HomeAssistant, flat: House, clock: Any, minutes: int, comes_back: bool
) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await walk(flat, clock, minutes * 60)
    await clock.on(seconds=31)
    assert mood(flat) == (MOOD if comes_back else (False, 0, None)) or not comes_back and not flat.on("pendant")
    assert flat.on("pendant") is comes_back and not flat.on("spots")
    assert flat.tars.hold.is_held("kitchen") is comes_back


async def test_gaps_of_the_sensor_are_no_new_visit(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    for _ in range(5):  # five minutes each, with three seconds in between
        await walk(flat, clock, 300)
        await clock.on(seconds=3)
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    assert flat.lit() == {"sofa"}


async def test_a_gap_long_enough_to_bring_it_back_is_still_one_visit(
    hass: HomeAssistant, flat: House, clock: Any
) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await walk(flat, clock, 15 * 60)
    await clock.on(seconds=40)
    assert mood(flat) == MOOD
    await walk(flat, clock, 6 * 60)
    await clock.on(seconds=31)
    assert flat.lit() == {"sofa"}


async def test_not_without_light_next_door(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await flat.set("sofa", "off", by=PERSON)
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    assert flat.lit() == set() and not flat.tars.hold.is_held("kitchen")


async def test_not_at_a_party(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await flat.mode("party")
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    assert flat.lit() == {"sofa"}


async def test_what_was_switched_off_meanwhile_stays_off(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await by_automation(hass, flat, "spots", "off")
    await by_automation(hass, flat, "pendant", "off")
    calls = len(flat.calls)
    await flat.set("eye", "off")
    await clock.on(minutes=2)
    assert flat.lit() == {"sofa"} and len(flat.calls) == calls


async def test_what_somebody_chooses_meanwhile_is_the_new_mood(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await clock.on(seconds=20)
    await flat.set("spots", "on", by=PERSON, brightness=26)
    await clock.on(seconds=5)
    assert flat.tars.hold.is_by_hand("kitchen")
    await flat.set("eye", "off")
    await clock.on(minutes=2)
    assert flat.level("spots") == 10 and flat.on("pendant")
    # and that one comes back after the next walk
    await walk(flat, clock, 20)
    assert flat.level("spots") > 10
    await clock.on(seconds=31)
    assert flat.level("spots") == 10


async def test_whoever_is_in_the_room_keeps_what_they_choose(hass: HomeAssistant, flat: House, clock: Any) -> None:
    """The sensor misses them for a moment. That is nobody who comes in."""
    await begin(flat, **BACK)
    await flat.set("eye", "on")
    await clock.on(seconds=20)
    await flat.set("spots", "off", by=PERSON)
    await flat.set("pendant", "on", by=PERSON, brightness=26)
    await clock.on(seconds=5)
    await flat.set("eye", "off")
    await clock.on(seconds=3)
    await flat.set("eye", "on")
    assert (flat.on("spots"), flat.level("pendant")) == (False, 10)


@pytest.mark.parametrize(("stays", "sofa", "lit"), [(10, True, True), (55, True, False), (10, False, False)])
async def test_who_chooses_light_in_the_room_and_stays_was_busy_there(
    hass: HomeAssistant, flat: House, clock: Any, stays: int, sofa: bool, lit: bool
) -> None:
    """Dimmed for dinner: whoever gets up after an hour does not leave it on until the night."""
    await begin(flat, **BACK)
    if sofa:
        await flat.set("sofa", "on", by=PERSON, brightness=77)
    await flat.set("eye", "on")
    await clock.on(minutes=30)
    await flat.set("spots", "off", by=PERSON)
    await flat.set("pendant", "on", by=PERSON, brightness=51)
    await clock.on(minutes=stays)
    assert flat.on("pendant")
    await flat.set("eye", "off")
    await clock.on(seconds=45)
    assert flat.on("pendant") is lit
    assert flat.tars.hold.is_by_hand("kitchen") is lit


async def test_one_lamp_by_hand_does_not_keep_the_others_on(hass: HomeAssistant, flat: House, clock: Any) -> None:
    """Another app switches off all lamps but the one it does not know."""
    await begin(flat, **BACK)
    await flat.set("eye", "on")
    await clock.on(minutes=2)
    assert flat.on("spots", "pendant")
    await flat.set("spots", "off")
    await clock.on(minutes=2)
    await flat.set("eye", "off")
    await clock.on(seconds=45)
    assert flat.lit() == set()


async def test_who_only_switches_off_leaves_nothing_on(hass: HomeAssistant, flat: House, clock: Any) -> None:
    """One lamp off, and the rest was on because of TARS. With light next door it would stay until the night."""
    await begin(flat, **BACK)
    await flat.set("sofa", "on", by=PERSON, brightness=77)
    await flat.set("eye", "on")
    await clock.on(minutes=2)
    assert flat.on("spots", "pendant")
    await flat.set("spots", "off", by=PERSON)
    await clock.on(minutes=2)
    assert flat.on("pendant") and flat.tars.hold.is_by_hand("kitchen")
    await flat.set("eye", "off")
    await clock.on(seconds=45)
    assert flat.lit() == {"sofa"}


async def test_without_a_room_next_door_only_the_time_counts(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, after=30, back={"minutes": 20})
    for minutes, lit in ((10, True), (25, False)):
        await flat.set("eye", "on")
        await flat.set("pendant", "on", by=PERSON, brightness=51)
        await clock.on(minutes=minutes)
        await flat.set("eye", "off")
        await clock.on(minutes=5)
        assert flat.on("pendant") is lit


async def test_who_only_walks_through_later_does_not_end_it(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The time since it was chosen does not count, only how long they stay. Also while it is too bright for a visit."""
    report = light_sensor(hass, flat, monkeypatch)
    await report(900)
    await begin(flat, **BACK)
    await evening(hass, flat)
    for _ in range(3):
        await clock.on(minutes=40)
        await walk(flat, clock, 30)
        await clock.on(minutes=1)
        assert mood(flat) == MOOD


@pytest.mark.parametrize("walked", [False, True])
async def test_it_goes_with_the_light_next_door(hass: HomeAssistant, flat: House, clock: Any, walked: bool) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    if walked:
        await walk(flat, clock, 20)
        await clock.on(minutes=5)
    # one scene after the other: for a moment it is dark there
    await flat.set("sofa", "off", by=PERSON)
    await clock.on(seconds=10)
    await flat.set("sofa", "on", by=PERSON, brightness=30)
    await clock.on(minutes=5)
    assert mood(flat) == MOOD
    await flat.set("sofa", "off", by=PERSON)
    await clock.on(seconds=20)
    assert mood(flat) == MOOD
    await clock.on(seconds=20)
    assert flat.lit() == set() and not flat.tars.hold.is_by_hand("kitchen")


async def test_chosen_while_it_is_dark_next_door_it_stays(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await flat.set("pendant", "on", by=PERSON, brightness=51)
    await clock.on(minutes=30)
    assert flat.on("pendant")


async def test_chosen_from_next_door_right_after_leaving(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await walk(flat, clock, 20)
    await clock.on(seconds=10)
    await evening(hass, flat)
    await flat.set("spots", "off", by=PERSON)
    await clock.on(seconds=5)
    await flat.set("eye", "on")
    assert flat.on("spots")
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    assert mood(flat) == MOOD


async def test_a_dark_mood_is_dark_again_and_nothing_more(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(seconds=20)
    await flat.set("pendant", "off", by=PERSON)
    await clock.on(seconds=20)
    await flat.set("eye", "on")  # seconds after it was switched off: they want it dark
    await flat.set("eye", "off")
    assert flat.lit() == {"sofa"}
    await clock.on(minutes=5)
    await walk(flat, clock, 20)
    assert flat.on("spots", "pendant")
    await clock.on(seconds=31)
    assert flat.lit() == {"sofa"}


async def test_not_while_it_is_bright_outside_or_bright_already(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = light_sensor(hass, flat, monkeypatch)
    await clock.on(seconds=1)
    await report(300)
    await begin(flat, lux=250, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await walk(flat, clock, 20)
    assert mood(flat) == MOOD and flat.calls == []
    await clock.on(minutes=5)
    await report(120)  # with the light of the mood in it, so it is dark for certain
    await flat.set("eye", "on")
    assert flat.on("spots")
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    for lamp in ("spots", "pendant"):
        await flat.set(lamp, "on", by=PERSON, brightness=255)
    await clock.on(minutes=5)
    calls = len(flat.calls)
    await walk(flat, clock, 20)
    await clock.on(minutes=1)
    assert len(flat.calls) == calls and flat.level("spots") == 100


async def test_a_lamp_that_cannot_be_reached_is_left_alone(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await flat.set("spots", "unavailable")
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    assert flat.level("pendant") == flat.tars.day.light.level
    await flat.set("eye", "off")
    await clock.on(seconds=31)
    assert flat.level("pendant") == 20 and not any("spots" in names for _, _, names, _ in flat.calls)


async def test_a_candle_burns_again(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await flat.set("pendant", "on", by=PERSON, brightness=77, effect="candle", color_mode="color_temp", color_temp_kelvin=2000)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    assert flat.now("pendant").attributes["effect"] == "off"
    await flat.set("eye", "off")
    await clock.on(seconds=33)
    assert flat.now("pendant").attributes["effect"] == "candle" and flat.level("pendant") == 30


async def test_light_that_went_with_the_day_goes_on_with_it(hass: HomeAssistant, flat: House, clock: Any) -> None:
    """Somebody asked TARS for it. An hour later the day is another one, and so is this light."""
    flat.settings["options"]["choreo"]["moments"] = [{
        "id": "low", "name": "Low", "icon": "film", "room": "kitchen", "plays": "button",
        "tracks": [{"id": "t", "name": "All", "lamps": [flat.ids["pendant"]]}],
        "on": [{"id": "s", "track": "t", "at": 0, "len": 500, "to": {"day": 30}}], "looks": {"all": {}},
    }]  # fmt: skip
    await begin(flat, after=30, back={"minutes": 20})
    flat.feature("choreo").play("low", by=PERSON)
    await hass.async_block_till_done()
    await clock.on(minutes=5)
    assert flat.ids["pendant"] in flat.tars.automatic.following
    await walk(flat, clock, 20)
    await clock.on(seconds=31)
    assert flat.level("pendant") == int(flat.tars.day.light.level * 0.3 + 0.5)
    assert flat.ids["pendant"] in flat.tars.automatic.following and flat.tars.automatic.by_person(flat.ids["pendant"])
    assert flat.tars.automatic.light_share(flat.ids["pendant"]) == (30, False)


async def test_it_survives_a_restart_in_the_middle(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await clock.on(seconds=20)
    await flat.restart(flat.set("eye", "off"))
    await clock.on(seconds=35)
    assert mood(flat) == MOOD and flat.tars.hold.is_by_hand("kitchen")


async def test_after_a_restart_not_over_what_somebody_did_meanwhile(
    hass: HomeAssistant, flat: House, clock: Any
) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await flat.restart(flat.set("spots", "on", brightness=30))
    await flat.set("eye", "off")
    await clock.on(seconds=35)
    assert mood(flat) != MOOD and flat.why("pendant") != "mood"


async def test_away_ends_it(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await flat.set("eye", "on")
    await flat.mode("away")
    await flat.set("eye", "off")
    await clock.on(minutes=2)
    assert flat.why("pendant") != "mood"
    await flat.mode("away", False)
    assert hass.data and flat.tars.memory.get("mood") == {}


async def test_a_hold_somebody_asked_for_is_not_touched(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, **BACK)
    await evening(hass, flat)
    await flat.tars.hold.async_hold(["kitchen"], "night")
    await clock.on(minutes=5)
    await walk(flat, clock, 20)
    assert mood(flat) == MOOD and flat.calls == []


async def test_a_room_without_it_stays_as_it_was(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat)
    await evening(hass, flat)
    await clock.on(minutes=5)
    await walk(flat, clock, 20)
    await clock.on(minutes=10)
    assert mood(flat) == MOOD and flat.calls == []


# ---------------------------------------------------------------- what else a room has of its own


@pytest.mark.parametrize("after", [5, 45, 180])
async def test_each_room_has_its_own_time(hass: HomeAssistant, flat: House, clock: Any, after: int) -> None:
    flat.lamp("ceiling", "hallway")
    flat.sensor("door", "hallway")
    await flat.begin("motion", motion={"rooms": ["kitchen", "hallway"], "each": {"kitchen": {"after": after}}})
    for sensor in ("eye", "door"):
        await flat.set(sensor, "on")
        await flat.set(sensor, "off")
    await clock.on(seconds=after - 1)
    assert flat.on("spots", "ceiling")
    await clock.on(seconds=2)
    assert flat.lit() == {"ceiling"}
    await clock.on(minutes=5)
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [NOON])
@pytest.mark.parametrize(("limit", "value", "lit"), [(250, 249, True), (250, 251, False), (30, 35, False), (None, 39, True), (None, 41, False)])
async def test_each_room_has_its_own_darkness(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch, limit: int | None, value: int, lit: bool
) -> None:
    report = light_sensor(hass, flat, monkeypatch)
    await begin(flat, **({"lux": limit} if limit else {}))
    await clock.on(seconds=1)
    await report(value)
    await flat.set("eye", "on")
    assert flat.on("spots") is lit


async def test_by_hand_until_the_room_is_empty(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, after=60, empty=True)
    await flat.set("eye", "on")
    await flat.set("spots", "on", by=PERSON, brightness=26)
    await clock.on(seconds=5)
    assert flat.tars.hold.is_by_hand("kitchen")
    await clock.on(minutes=50)
    assert flat.level("spots") == 10
    await flat.set("eye", "off")
    await clock.on(seconds=50)
    await flat.set("eye", "on")  # back again in time
    await clock.on(minutes=3)
    assert flat.level("spots") == 10
    await flat.set("eye", "off")
    await clock.on(seconds=61)
    assert flat.lit() == set() and not flat.tars.hold.is_held("kitchen")
    await flat.set("eye", "on")
    assert flat.level("spots") > 10


async def test_switched_on_for_who_is_on_the_way(hass: HomeAssistant, flat: House, clock: Any) -> None:
    """With the phone, before they get there. Seconds later it would be dark again."""
    await begin(flat, after=5, empty=True)
    await flat.set("pendant", "on", by=PERSON, brightness=51)
    await clock.on(minutes=9)
    assert flat.on("pendant")
    await walk(flat, clock, 60)
    await clock.on(seconds=10)
    assert flat.lit() == set()
    await flat.set("pendant", "on", by=PERSON, brightness=51)
    await clock.on(minutes=11)
    assert flat.lit() == set()  # nobody has come


async def test_dark_by_hand_until_the_room_is_empty(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, after=60, empty=True)
    await flat.set("eye", "on")
    for lamp in ("spots", "pendant"):
        await flat.set(lamp, "off", by=PERSON)
    await clock.on(seconds=5)
    assert flat.tars.hold.is_by_hand("kitchen")
    await flat.set("eye", "off")
    await clock.on(seconds=61)
    assert not flat.tars.hold.is_held("kitchen") and flat.lit() == set()


async def test_a_silent_sensor_ends_nothing(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, after=60, empty=True)
    await flat.set("spots", "on", by=PERSON, brightness=26)
    await clock.on(seconds=5)
    await flat.set("eye", "unavailable")
    await clock.on(hours=2)
    assert flat.level("spots") == 10


async def test_a_hold_somebody_asked_for_does_not_end_with_the_room(hass: HomeAssistant, flat: House, clock: Any) -> None:
    await begin(flat, after=60, empty=True)
    await flat.set("spots", "on", by=PERSON, brightness=26)
    await flat.tars.hold.async_hold(["kitchen"], "night")
    await clock.on(minutes=10)
    assert flat.level("spots") == 10


@pytest.mark.parametrize("start", [NOON - timedelta(hours=3)])
async def test_off_again_when_the_sun_is_enough(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = light_sensor(hass, flat, monkeypatch)
    await begin(flat, lux=250, bright=450)
    await clock.on(seconds=1)
    await report(200)
    await flat.set("eye", "on")
    assert flat.on("spots")
    await report(500)
    await clock.on(minutes=9)
    await report(430)  # a cloud
    await report(520)
    await clock.on(minutes=9)
    assert flat.on("spots")
    await clock.on(minutes=1, seconds=1)
    assert flat.lit() == set() and flat.calls[-1][3] == {"transition": 5.0}
    # still somebody there, and a thunderstorm comes
    await clock.on(minutes=30)
    await report(260)
    assert flat.lit() == set()
    await report(240)
    assert flat.on("spots")


@pytest.mark.parametrize("start", [NOON - timedelta(hours=3)])
async def test_its_own_light_deceives_it_only_once(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = light_sensor(hass, flat, monkeypatch)
    await begin(flat, lux=250, bright=450)
    await clock.on(seconds=1)
    await report(200)
    await flat.set("eye", "on")
    await report(470)
    await clock.on(minutes=11)
    assert flat.lit() == set()
    await report(210)
    assert flat.on("spots")
    await report(470)
    await clock.on(minutes=30)
    assert flat.on("spots")


@pytest.mark.parametrize("start", [NOON - timedelta(hours=3)])
async def test_light_by_hand_stays_in_the_sun(
    hass: HomeAssistant, flat: House, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = light_sensor(hass, flat, monkeypatch)
    await begin(flat, lux=250, bright=450)
    await flat.set("eye", "on")
    await flat.set("spots", "on", by=PERSON, brightness=200)
    await report(900)
    await clock.on(minutes=30)
    assert flat.on("spots")


async def test_light_for_whoever_comes_home(hass: HomeAssistant, flat: House, clock: Any) -> None:
    flat.lamp("ceiling", "hallway")
    flat.sensor("door", "hallway")
    flat.vacuum("robot", "kitchen")
    await flat.begin("motion", "choreo", motion={"rooms": ["kitchen", "hallway"], "each": {"hallway": {"away": True, "after": 60}}})
    await flat.mode("away")
    for sensor in ("eye", "door"):
        await flat.set(sensor, "on")
    assert flat.lit() == {"ceiling"} and flat.level("ceiling") > 1
    await flat.set("door", "off")
    await clock.on(seconds=61)
    assert flat.lit() == set()
    # the robot is nobody who comes home
    await flat.set("robot", "cleaning")
    await flat.set("door", "on")
    assert flat.lit() == set()
