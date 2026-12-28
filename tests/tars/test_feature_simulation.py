"""Looks lived in, see "Looks lived in" in docs/features.md.

The evening itself is random and tested in test_evening_plan.py. Here most tests write their own, to see how it is followed.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import BERLIN
from homeassistant.core import Context
from house import House, listeners, timers

from custom_components.tars.features.evening_plan import Block
from custom_components.tars.layers.day import wall_time

PERSON = Context(user_id="somebody")
EVENING = datetime(2026, 1, 14, 18, 0, tzinfo=BERLIN)
LAMPS = ("sofa", "floor", "counter", "ceiling", "bedside")


def at(hour: int, minute: int = 0, second: int = 0, day: int = 14) -> datetime:
    return datetime(2026, 1, day, hour, minute, second, tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return EVENING


@pytest.fixture
async def flat(hass, house: House) -> House:
    hass.config.latitude, hass.config.longitude = 52.0, 10.0
    house.lamp("sofa", "living_room")
    house.lamp("floor", "living_room")
    house.lamp("counter", "kitchen")
    house.lamp("ceiling", "hallway")
    house.lamp("bedside", "bedroom")
    house.sensor("eye", "hallway")
    return house


class Script:
    """A plan written by the test: name of a lamp -> from and until on the clock. Before noon means the morning."""

    def __init__(self, house: House) -> None:
        self.house = house
        self.lamps: dict[str, list[tuple[str, str]]] = {
            "sofa": [("17:00", "22:00")],
            "counter": [("18:30", "19:00")],
            "bedside": [("22:00", "22:40")],
        }
        # what the plan was asked for: day, secret, rooms, sunset, sunrise, times
        self.asked: list[tuple[Any, ...]] = []

    def __call__(self, day: date, secret: str, rooms, sunset, sunrise, times) -> dict[str, list[Block]]:
        self.asked.append((day, secret, rooms, sunset, sunrise, times))

        def moment(clock: str) -> float:
            hour, minute = map(int, clock.split(":"))
            return wall_time(day + timedelta(days=hour < 12), hour * 60 + minute)

        found = {}
        for room, each in rooms.items():
            if blocks := sorted(
                Block(moment(begin), moment(end), (self.house.ids[name],))
                for name, spans in self.lamps.items()
                if self.house.ids[name] in each.lamps
                for begin, end in spans
            ):
                found[room] = blocks
        return found


@pytest.fixture
def script(flat: House, monkeypatch) -> Script:
    script = Script(flat)
    monkeypatch.setattr("custom_components.tars.features.simulation.plan", script)
    return script


async def begin(house: House, *names: str, **kwargs: Any) -> None:
    chosen = [house.ids[name] for name in names or LAMPS]
    await house.begin("simulation", simulation={"lamps": chosen}, **kwargs)


async def leave(house: House, clock, minutes: float = 10.5) -> None:
    await house.mode("away")
    await clock.on(minutes=minutes)


async def lived_in(house: House, clock) -> None:
    """Everybody left at six, and it is a little later."""
    await begin(house)
    await leave(house, clock)


def moment(when: datetime) -> datetime:
    """When a lamp was called, to the second. The house notes the time in UTC and calls it local."""
    return when.replace(tzinfo=UTC, microsecond=0)


def switched(house: House) -> list[tuple[str, str, str]]:
    """Time on the clock of the home, on or off, and which lamps."""
    return [
        (moment(when).astimezone(BERLIN).strftime("%H:%M"), action.rpartition("_")[2], " ".join(sorted(names)))
        for when, action, names, _ in house.calls
    ]


# ------------------------------------------------------------------ from leaving to coming back


async def test_it_begins_when_everybody_is_gone(flat: House, script, clock) -> None:
    await begin(flat)
    feature = flat.feature("simulation")
    await flat.mode("away")
    await clock.on(minutes=9, seconds=50)
    assert not flat.calls and feature.wanted() == set()
    await clock.on(seconds=20)
    assert flat.lit() == {"sofa"} and flat.why("sofa") == "simulation"
    assert feature.wanted() == {flat.ids["sofa"]}


async def test_exactly_the_lamps_that_change(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    flat.calls.clear()
    await clock.to(at(23, 30))
    assert switched(flat) == [
        ("18:30", "on", "counter"),
        ("19:00", "off", "counter"),
        ("22:00", "on", "bedside"),
        ("22:00", "off", "sofa"),
        ("22:40", "off", "bedside"),
    ]
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(19, 30)])
async def test_the_light_of_the_day_and_soft_fades(flat: House, script, clock) -> None:
    await begin(flat)
    await leave(flat, clock)
    # nobody has light by itself while away, the lamps get what they would have if somebody were at home
    assert flat.tars.day.light is None
    ((_, _, _, values),) = [call for call in flat.calls if call[1] == "light.turn_on"]
    assert values == {"brightness_pct": 70, "color_temp_kelvin": 2700, "transition": 2}
    flat.calls.clear()
    await clock.to(at(22, 1))
    on, off = sorted(flat.calls, key=lambda call: call[1], reverse=True)
    # half past nine the day has begun to wind down
    assert (on[3]["brightness_pct"], on[3]["color_temp_kelvin"]) == (35, 2200)
    assert off[3] == {"transition": 2}


async def test_guests_and_party_do_not_change_that_light(flat: House, script, clock) -> None:
    await begin(flat)
    await flat.mode("party")
    script.lamps = {"sofa": [("23:30", "23:50")]}
    await leave(flat, clock)
    await clock.to(at(23, 31))
    assert flat.level("sofa") == 5


async def test_it_ends_with_away(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 40))
    await flat.set("ceiling", "on", by=PERSON)
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == {"ceiling"}
    assert flat.feature("simulation").wanted() == set()
    flat.calls.clear()
    await clock.to(at(23, 30))
    assert not flat.calls


async def test_not_what_somebody_has_switched_on_by_hand(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await flat.set("sofa", "off", by=PERSON)
    await flat.set("sofa", "on", by=PERSON, brightness=200)
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == {"sofa"}


async def test_switched_off_in_the_middle(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 40))
    flat.settings["features"]["simulation"] = False
    await flat.save()
    assert flat.lit() == set() and flat.feature("simulation").wanted() == set()
    flat.calls.clear()
    await clock.to(at(19, 30))
    assert not flat.calls
    flat.settings["features"]["simulation"] = True
    await flat.save()
    assert flat.lit() == {"sofa"}


async def test_switched_on_when_they_are_gone_already(flat: House, script, clock) -> None:
    await flat.begin()
    await leave(flat, clock)
    flat.settings["features"]["simulation"] = True
    flat.settings["options"]["simulation"]["lamps"] = [flat.ids["sofa"]]
    await flat.save()
    assert flat.lit() == {"sofa"}


async def test_not_before_the_start(flat: House, script, clock) -> None:
    await begin(flat, done=False)
    await leave(flat, clock, 60)
    assert not flat.calls and flat.feature("simulation").wanted() == set()


async def test_what_the_plan_wants_is_not_swept_away(flat: House, script, clock) -> None:
    await flat.set("sofa", "on", by=PERSON)
    await flat.set("floor", "on", by=PERSON)
    await lived_in(flat, clock)
    assert flat.lit() == {"sofa"}
    assert (flat.why("sofa"), flat.why("floor")) == ("simulation", "away")
    # each lamp is switched off only once
    assert [name for _, action, names, _ in flat.calls if action == "light.turn_off" for name in names] == ["floor"]


# ------------------------------------------------------------------ which lamps


async def test_a_held_room_is_lit_all_the_same(flat: House, script, clock) -> None:
    await begin(flat)
    await flat.tars.hold.async_hold(["living_room"], "morning")
    await leave(flat, clock)
    assert flat.lit() == {"sofa"}


async def test_only_lamps_that_are_there_and_free(flat: House, script, clock) -> None:
    flat.lamp("secret", "study", hidden=True)
    flat.lamp("lost", None)
    flat.socket("fridge", "kitchen")
    flat.socket("fairy", "study", lamp=True)
    await begin(flat, *LAMPS, "secret", "lost", "fridge", "fairy")
    await clock.on(seconds=10)  # TARS has had its own look at what is in other hands
    flat.tars.automatic.kept = {flat.ids["counter"]}
    script.lamps |= {name: [("17:00", "22:00")] for name in ("secret", "lost", "fridge", "fairy")}
    await leave(flat, clock)
    rooms = script.asked[-1][2]
    names = {key: name for name, key in flat.ids.items()}
    assert {names[lamp] for room in rooms.values() for lamp in room.lamps} == {
        "sofa", "floor", "ceiling", "bedside", "fairy",
    }  # fmt: skip
    assert {room: each.kind for room, each in rooms.items()} == {
        "living_room": "living",
        "hallway": "passage",
        "bedroom": "bedroom",
        "study": "other",
    }
    assert flat.lit() == {"sofa", "fairy"}


async def test_a_room_that_is_gone(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "living_room"]
    for name in ("sofa", "floor"):
        del flat.settings["devices"][flat.ids[name]]["room"]
    flat.calls.clear()
    await flat.save()
    await clock.on(minutes=1)
    assert "living_room" not in script.asked[-1][2]


# ------------------------------------------------------------------ lamps that do not do what they are told


async def test_a_lamp_that_cannot_be_reached_comes_back(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await flat.set("counter", "unavailable")
    await clock.to(at(18, 40))
    assert not flat.on("counter")
    await flat.set("counter", "off")
    await clock.on(seconds=2)
    assert flat.on("counter") and flat.why("counter") == "simulation"
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == set()


async def test_a_lamp_that_comes_back_when_its_turn_is_over(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await flat.set("counter", "unavailable")
    await clock.to(at(19, 10))
    flat.calls.clear()
    await flat.set("counter", "off")
    await clock.on(minutes=1)
    assert not flat.calls


@pytest.mark.parametrize("trouble", ["silent", "broken"])
async def test_once_more_after_fifteen_seconds(flat: House, script, clock, trouble: str) -> None:
    await lived_in(flat, clock)
    setattr(flat, trouble, {"counter"})
    flat.calls.clear()
    await clock.to(at(18, 30, 14))
    assert len(flat.calls) == 1
    await clock.to(at(18, 30, 16))
    assert switched(flat) == [("18:30", "on", "counter")] * 2
    await clock.to(at(18, 59))
    assert len(flat.calls) == 2


async def test_once_more_when_it_did_not_go_off(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 40))
    flat.silent = {"counter"}
    flat.calls.clear()
    await clock.to(at(19, 1))
    assert switched(flat) == [("19:00", "off", "counter")] * 2


async def test_not_once_more_when_somebody_has_touched_it(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 30, 5))
    await flat.set("counter", "off")
    flat.calls.clear()
    await clock.to(at(18, 50))
    assert not flat.calls and not flat.on("counter")


async def test_it_does_not_fight_with_a_neighbour(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.on(minutes=1)
    await flat.set("sofa", "off", by=PERSON)
    await flat.set("ceiling", "on", by=PERSON)
    flat.calls.clear()
    await clock.on(minutes=9)
    assert not flat.calls
    # after ten quiet minutes the light the neighbour has left on goes, the plan stays as it was
    await clock.on(minutes=2)
    assert [(action, names) for _, action, names, _ in flat.calls] == [("light.turn_off", ["ceiling"])]
    await clock.to(at(18, 31))
    assert not flat.on("sofa") and flat.on("counter")


# ------------------------------------------------------------------ restarts


async def test_a_restart_before_they_are_gone(flat: House, script, clock) -> None:
    await begin(flat)
    await leave(flat, clock, 5)
    await flat.restart()
    assert not flat.calls
    await clock.on(minutes=10, seconds=5)
    assert flat.lit() == {"sofa"}


async def test_a_restart_in_the_middle(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 40))
    flat.calls.clear()
    await flat.restart()
    assert flat.lit() == {"sofa", "counter"}
    assert (flat.why("sofa"), flat.why("counter")) == ("simulation", "simulation")
    await clock.to(at(19, 1))
    assert flat.lit() == {"sofa"}
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == set()


async def test_a_restart_that_lasted_past_changes(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(18, 40))
    flat.calls.clear()
    await flat.restart(clock.to(at(22, 10)))
    await clock.on(seconds=1)
    assert flat.lit() == {"bedside"}
    assert sorted(switched(flat)) == [("22:10", "off", "counter sofa"), ("22:10", "on", "bedside")]


async def test_a_restart_after_the_evening(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await clock.to(at(23, 30))
    flat.calls.clear()
    await flat.restart()
    await clock.on(hours=1)
    assert not flat.calls


async def test_a_lamp_that_is_late_after_a_restart(flat: House, script, clock) -> None:
    await lived_in(flat, clock)

    async def gone_for_now() -> None:
        flat.hass.states.async_set(flat.entity("sofa"), "unavailable")

    await flat.restart(gone_for_now())
    await clock.on(minutes=1)
    await flat.set("sofa", "on")
    await clock.on(seconds=1)
    assert flat.why("sofa") == "simulation"
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == set()


# ------------------------------------------------------------------ settings, noon and the clock


async def test_the_settings_change_in_the_middle(flat: House, script, clock) -> None:
    await begin(flat, "sofa", "counter")
    script.lamps["floor"] = [("17:00", "22:00")]
    await leave(flat, clock)
    assert flat.lit() == {"sofa"}
    flat.settings["options"]["simulation"]["lamps"] = [flat.ids["floor"]]
    await flat.save()
    assert flat.lit() == {"floor"}


async def test_a_change_that_leaves_the_evening_as_it_is(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    await flat.set("floor", "on", by=PERSON)
    flat.calls.clear()
    flat.settings["options"]["climate"]["from"] = 41
    await flat.save()
    await clock.on(seconds=30)
    assert not flat.calls


async def test_one_plan_from_noon_to_noon(flat: House, script, clock) -> None:
    script.lamps = {"sofa": [("17:00", "22:00")], "bedside": [("07:00", "07:30")]}
    await lived_in(flat, clock)
    assert len(script.asked) == 1 and script.asked[0][0] == date(2026, 1, 14)
    flat.calls.clear()
    await clock.to(at(11, 59, day=15))
    assert [each[1:] for each in switched(flat)] == [("off", "sofa"), ("on", "bedside"), ("off", "bedside")]
    assert len(script.asked) == 1
    # what a neighbour has on over noon is none of the business of the new plan
    await flat.set("floor", "on", by=PERSON)
    flat.calls.clear()
    await clock.to(at(12, 5, day=15))
    assert script.asked[-1][0] == date(2026, 1, 15) and len(script.asked) == 2
    await clock.to(at(17, 1, day=15))
    assert flat.on("sofa")


async def test_what_the_plan_is_made_from(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    day, secret, _, sunset, sunrise, times = script.asked[-1]
    assert day == date(2026, 1, 14)
    assert times.noon == at(12).timestamp() and times.night == at(23).timestamp()
    assert (times.waking, times.active) == (at(6, 30, day=15).timestamp(), at(7, day=15).timestamp())
    assert at(16).timestamp() < sunset < at(17).timestamp()
    assert at(7, 45, day=15).timestamp() < sunrise < at(8, 45, day=15).timestamp()
    assert 0 < times.noon_height < 30 and len(secret) == 32
    # a phase that is left out does not exist, and a holiday changes the times of the day
    flat.settings["house"]["skip"]["work"] = ["waking"]
    flat.settings["house"]["plan"]["free"]["night"] = 1410
    await flat.save()
    assert script.asked[-1][5].waking is None
    await flat.mode("holiday")
    assert script.asked[-1][5].night == at(23, 30).timestamp()


async def test_the_plan_is_worked_out_only_when_something_changes(flat: House, script, clock) -> None:
    await lived_in(flat, clock)
    for _ in range(5):
        flat.feature("simulation").async_review()
        flat.feature("simulation").wanted()
        flat.feature("simulation").span()
    await clock.to(at(23))
    assert len(script.asked) == 1


async def test_the_span_of_tonight(flat: House, script, clock) -> None:
    await begin(flat)
    feature = flat.feature("simulation")
    assert feature.span() == (at(17), at(22, 40))
    assert feature.shown(lambda _: True) == {}
    script.lamps = {}
    flat.settings["options"]["climate"]["from"] = 41
    await flat.save()
    assert feature.span() is None


# ------------------------------------------------------------------ the secret


async def test_the_secret_is_made_once_and_stays_at_home(flat: House, script, clock, caplog) -> None:
    caplog.set_level("DEBUG")
    await lived_in(flat, clock)
    secret = script.asked[-1][1]
    assert len(secret) == 32 and int(secret, 16) >= 0
    await flat.restart()
    assert script.asked[-1][1] == secret
    assert flat.tars.memory.get("simulation") == {"secret": secret}
    shown = [flat.feature(key).shown(lambda _: True) for key in ("leaving", "simulation")]
    assert secret not in f"{shown} {flat.tars.store.settings} {flat.calls}"
    assert secret not in caplog.text


# the clock jumps from 2:00 to 3:00 on 29 March, and from 3:00 back to 2:00 on 25 October
@pytest.mark.parametrize(
    "start", [datetime(2026, 3, 28, 19, 0, tzinfo=BERLIN), datetime(2026, 10, 24, 19, 0, tzinfo=BERLIN)]
)
async def test_the_nights_the_clock_changes(flat: House, script, clock, start: datetime, monkeypatch) -> None:
    # freezegun forgets which of the two half past twos it is, so the test clock has to count in UTC
    monkeypatch.setitem(type(clock).to.__globals__, "datetime", SimpleNamespace(now=lambda _: datetime.now(UTC)))
    script.lamps = {"sofa": [("23:00", "01:30")], "ceiling": [("03:10", "03:20")], "bedside": [("06:40", "07:00")]}
    await begin(flat)
    await flat.mode("away")
    night, morning = start.date(), start.date() + timedelta(days=1)

    def on_the_clock(day: date, hour: int, minute: int = 0) -> datetime:
        return datetime(day.year, day.month, day.day, hour, minute, tzinfo=BERLIN).astimezone(UTC)

    await clock.to(on_the_clock(night, 23, 1))
    assert flat.lit() == {"sofa"}
    times = script.asked[-1][5]
    assert times.night == on_the_clock(night, 23).timestamp()
    assert times.waking == on_the_clock(morning, 6, 30).timestamp()
    flat.calls.clear()
    await clock.to(on_the_clock(morning, 11, 59))
    assert [(action.rpartition("_")[2], names) for _, action, names, _ in flat.calls] == [
        ("off", ["sofa"]),
        ("on", ["ceiling"]),
        ("off", ["ceiling"]),
        ("on", ["bedside"]),
        ("off", ["bedside"]),
    ]
    assert [moment(when) for when, *_ in flat.calls] == [
        on_the_clock(morning, hour, minute) for hour, minute in ((1, 30), (3, 10), (3, 20), (6, 40), (7, 0))
    ]
    assert len(script.asked) == 1


# ------------------------------------------------------------------ with the real plan


async def test_a_winter_evening_that_nobody_wrote(flat: House, clock) -> None:
    flat.lamp("shelf", "living_room")
    living = {"sofa", "floor", "shelf"}
    await begin(flat, *LAMPS, "shelf")
    await leave(flat, clock)
    await clock.to(at(20))
    assert 1 <= len(flat.lit() & living) <= 2
    chosen = flat.lit() & living
    await clock.to(at(22, 20))
    assert flat.lit() & living == chosen
    # bedtime is between 22:25 and 23:10, and the bedroom is lit from then on. The last lamp in the living room follows
    # within four minutes.
    await clock.to(at(23, 15))
    assert not flat.lit() & living
    await clock.to(at(3, day=15))
    assert flat.lit() == set()
    ups = [moment(when) for when, action, names, _ in flat.calls if action == "light.turn_on" and "bedside" in names]
    assert at(22, 25) <= ups[0] <= at(23, 11)
    # a dark morning: light around waking
    await clock.to(at(11, day=15))
    ups = [moment(when) for when, action, names, _ in flat.calls if action == "light.turn_on" and "bedside" in names]
    assert at(6, 20, day=15) <= ups[-1] <= at(6, 41, day=15)
    assert flat.lit() == set()


async def test_nothing_is_left_behind(hass, house: House, clock) -> None:
    before = listeners(hass), timers(hass)
    house.lamp("sofa", "living_room")
    await house.begin("simulation", simulation={"lamps": [house.ids["sofa"]]})
    await leave(house, clock)
    await house.set("sofa", "unavailable")
    await house.stop()
    assert (listeners(hass), timers(hass)) == before
