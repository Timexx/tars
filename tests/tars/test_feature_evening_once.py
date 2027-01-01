"""Evening light for once longer or not at all, with an end and a brightness of its own, and in the morning. See
docs/features.md."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from astral import Observer
from astral.sun import sunrise, sunset
from conftest import BERLIN
from homeassistant.core import Context
from house import House

PERSON = Context(user_id="somebody")
LATITUDE, LONGITUDE = 52.0, 13.0
MINUTE = timedelta(minutes=1)


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> datetime:
    """A moment in December 2026. The 9th is a Wednesday. The evening begins at 18:00, the night at 23:00."""
    return datetime(2026, month, day, hour, minute, tzinfo=BERLIN)


def dusk(day: int = 9) -> datetime:
    """At about 15:55."""
    return sunset(Observer(LATITUDE, LONGITUDE), date(2026, 12, day), tzinfo=BERLIN)


def dawn(day: int = 10) -> datetime:
    """At about 08:00."""
    return sunrise(Observer(LATITUDE, LONGITUDE), date(2026, 12, day), tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return at(9, 14)


@pytest.fixture
def flat(hass, house: House) -> House:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = LATITUDE, LONGITUDE, 0
    house.lamp("sofa", "living_room")
    house.lamp("shelf", "living_room", "dim")
    house.socket("string", "kitchen", lamp=True)
    house.lamp("counter", "kitchen")
    house.settings["house"]["hold"] = "night"
    return house


ON = ("sofa", "shelf", "string")


async def begin(flat: House, off: tuple[str, ...] = (*ON, "counter"), **more) -> None:
    options = {"on": [flat.ids[n] for n in ON], "off": [flat.ids[n] for n in off], "when": "dark", **more}
    await flat.begin("evening", evening=options)


def morning(flat: House, *lamps: str, begins: int = 360, until: int | str = "light") -> dict:
    return {"from": begins, "until": until, "lamps": [flat.ids[name] for name in lamps]}


def times(flat: House) -> dict[str, dict]:
    return {time["is"]: time for time in flat.feature("evening").shown(lambda _: True).get("evening", [])}


def until(flat: House, part: str = "evening") -> dict[str, datetime | None]:
    names = {lamp: name for name, lamp in flat.ids.items()}
    return {names[lamp]: to and datetime.fromisoformat(to) for lamp, to in times(flat)[part]["lamps"].items()}


def choose(flat: House, to, *names: str, part: str = "evening") -> bool:
    return flat.feature("evening").choose(part, [flat.ids[name] for name in names or ON], to, PERSON)


def same(one: datetime, other: datetime) -> bool:
    return abs((one - other).total_seconds()) < 2


# ------------------------------------------------------------------ what it is like


async def test_as_cosy_as_the_evening_from_the_first_minute(flat: House, clock) -> None:
    """It is dark two hours before the evening begins, and the day itself is still bright."""
    await begin(flat)
    await clock.to(dusk() + MINUTE)
    assert flat.tars.day.light == (100, 3500)
    assert flat.level("sofa") == 70 and abs(flat.now("sofa").attributes["color_temp_kelvin"] - 2700) < 10
    assert flat.level("shelf") == 70 and flat.on("string")
    flat.calls.clear()
    await clock.to(at(9, 21, 29))
    assert flat.calls == []  # it never gets brighter in between
    await clock.to(at(9, 22, 5))
    assert flat.level("sofa") == 35 and abs(flat.now("sofa").attributes["color_temp_kelvin"] - 2200) < 10


async def test_longer_than_the_night_it_does_not_get_as_dark_as_the_night(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(9, 22, 30))
    assert choose(flat, at(10, 0, 30))
    await clock.to(at(10, 0, 29))
    assert flat.tars.day.light.level == 5 and flat.level("sofa") == 35 and flat.level("shelf") == 35
    await clock.to(at(10, 0, 31))
    assert flat.lit() == set()


async def test_a_brightness_of_its_own(flat: House, clock) -> None:
    await begin(flat, level=40)
    await clock.to(dusk() + MINUTE)
    assert flat.level("sofa") == flat.level("shelf") == 40
    await clock.to(at(9, 22, 5))
    assert flat.level("sofa") == 40 and abs(flat.now("sofa").attributes["color_temp_kelvin"] - 2200) < 110
    # seen at once while somebody chooses it
    flat.settings["options"]["evening"]["level"] = 25
    await flat.save()
    await clock.on(seconds=1)
    assert flat.level("sofa") == flat.level("shelf") == 25


async def test_who_changes_a_lamp_keeps_it(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(9, 19))
    await flat.set("sofa", "on", by=PERSON, brightness=255)
    await clock.on(seconds=3)
    await flat.tars.hold.async_release()
    await clock.to(at(9, 22, 30))
    assert flat.level("sofa") == 100 and flat.level("shelf") == 35


async def test_power_again_in_the_evening(flat: House, clock) -> None:
    """In a room with a sensor TARS goes on as before: with the light of the evening, not that of the day."""
    flat.sensor("eye", "living_room")
    await begin(flat)
    await clock.to(at(9, 16, 30))
    await flat.set("sofa", "unavailable")
    await clock.on(seconds=20)
    await flat.set("sofa", "on", brightness=254, color_temp_kelvin=2732)
    await clock.on(seconds=40)
    assert flat.level("sofa") == 70 and flat.why("sofa") == "evening"


# ------------------------------------------------------------------ an end of its own


async def test_off_at_a_time_of_its_own(flat: House, clock) -> None:
    """On workdays at 00:00, on the evening before a day off at 01:00. Everything else goes off with the night."""
    await begin(flat, until={"work": 1440, "free": 1500})
    time = times(flat)["evening"]
    assert same(datetime.fromisoformat(time["from"]), dusk()) and datetime.fromisoformat(time["to"]) == at(10, 0)
    await clock.to(at(9, 22))
    await flat.set("counter", "on")
    await flat.tars.hold.async_release()
    await clock.to(at(9, 23, 1))
    assert flat.lit() == set(ON)
    await clock.to(at(9, 23, 59))
    assert flat.lit() == set(ON) and flat.level("sofa") == 35
    await clock.to(at(10, 0, 1))
    assert flat.lit() == set()
    assert datetime.fromisoformat(times(flat)["evening"]["to"]) == at(11, 0)
    # Friday evening
    await clock.to(at(12, 0, 59))
    assert flat.lit() == set(ON)
    await clock.to(at(12, 1, 1))
    assert flat.lit() == set()


async def test_an_end_of_its_own_is_for_all_of_them(flat: House, clock) -> None:
    """Also for a lamp nobody has chosen to go off with the night. Without an end of its own that one would stay."""
    await begin(flat, off=("counter",), until={"work": 1440, "free": 1500})
    time = times(flat)["evening"]
    assert "stays" not in time and until(flat) == dict.fromkeys(ON, at(10, 0))
    await clock.to(at(10, 0, 1))
    assert flat.lit() == set()


async def test_an_end_before_the_night(flat: House, clock) -> None:
    await begin(flat, until={"work": 1260, "free": 1260})
    await clock.to(at(9, 20, 59))
    assert flat.lit() == set(ON)
    await clock.to(at(9, 21, 1))
    assert flat.lit() == set()
    await clock.to(at(9, 22))
    await flat.restart()
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(10, 14, month=6)])
async def test_no_evening_if_the_sun_sets_after_its_end(flat: House, clock) -> None:
    await begin(flat, until={"work": 1260, "free": 1260})
    assert times(flat) == {}
    await clock.to(at(11, 2, month=6))
    assert flat.calls == []


# ------------------------------------------------------------------ for once


async def test_what_people_see(flat: House, clock) -> None:
    await begin(flat)
    time = times(flat)["evening"]
    assert set(time) == {"is", "from", "to", "most", "lamps"}
    assert same(datetime.fromisoformat(time["from"]), dusk()) and datetime.fromisoformat(time["to"]) == at(9, 23)
    assert datetime.fromisoformat(time["most"]) == at(10, 4)
    assert until(flat) == dict.fromkeys(ON, at(9, 23))
    sofa = flat.entity("sofa")
    assert [*flat.feature("evening").shown(lambda entity: entity == sofa)["evening"][0]["lamps"]] == [flat.ids["sofa"]]
    assert flat.feature("evening").shown(lambda _: False) == {}
    await clock.to(at(9, 23, 1))
    assert datetime.fromisoformat(times(flat)["evening"]["to"]) == at(10, 23)
    await flat.mode("away")
    assert times(flat) == {}


async def test_not_today(flat: House, clock) -> None:
    await begin(flat)
    heard: list[None] = []
    flat.feature("evening").async_listen(lambda: heard.append(None))
    assert choose(flat, None) and heard
    assert until(flat) == dict.fromkeys(ON)
    await flat.restart()
    await clock.to(at(9, 22, 59))
    assert flat.calls == [] and until(flat) == dict.fromkeys(ON)
    # what somebody switches on by hand goes off as always
    await flat.set("sofa", "on", by=PERSON)
    await flat.tars.hold.async_release()
    await clock.to(at(9, 23, 1))
    assert flat.lit() == set() and until(flat) == dict.fromkeys(ON, at(10, 23))
    await clock.to(dusk(10) + MINUTE)
    assert flat.lit() == set(ON)


async def test_off_now_and_on_again(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(9, 19))
    assert choose(flat, None)
    await clock.on(seconds=1)
    assert flat.lit() == set()
    await clock.on(minutes=30)
    await flat.restart()
    assert flat.lit() == set()
    assert choose(flat, "usual", "sofa")
    await clock.on(seconds=1)
    assert flat.lit() == {"sofa"} and flat.level("sofa") == 70 and flat.why("sofa") == "evening"
    await clock.to(at(9, 22, 5))
    assert flat.level("sofa") == 35  # it goes on with the evening
    await clock.to(at(9, 23, 1))
    assert flat.lit() == set()


async def test_one_lamp_longer(flat: House, clock) -> None:
    await begin(flat)
    assert choose(flat, at(10, 1), "string")
    await clock.to(at(9, 23, 1))
    assert flat.lit() == {"string"} and until(flat)["string"] == at(10, 1)
    await flat.restart()
    await clock.to(at(10, 0, 59))
    assert flat.lit() == {"string"}
    await clock.to(at(10, 1, 1))
    assert flat.lit() == set() and until(flat) == dict.fromkeys(ON, at(10, 23))


async def test_longer_does_not_undo_what_somebody_switched_off(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(at(9, 20))
    await flat.set("sofa", "off", by=PERSON)
    assert choose(flat, at(10, 0))
    await clock.on(seconds=1)
    assert flat.lit() == {"shelf", "string"}


async def test_longer_when_it_is_off_already(flat: House, clock) -> None:
    """One is still on, and from there somebody wants the others back."""
    await begin(flat)
    assert choose(flat, at(10, 1), "string")
    await clock.to(at(9, 23, 30))
    assert choose(flat, at(10, 0, 30), "sofa")
    await clock.on(seconds=1)
    assert flat.lit() == {"sofa", "string"} and flat.level("sofa") == 35
    await clock.to(at(10, 0, 31))
    assert flat.lit() == {"string"}


async def test_as_usual_after_the_usual_end(flat: House, clock) -> None:
    await begin(flat)
    assert choose(flat, at(10, 1))
    await clock.to(at(9, 23, 30))
    assert choose(flat, "usual")
    await clock.on(seconds=1)
    assert flat.lit() == set()


async def test_the_usual_end_is_as_usual(flat: House, clock) -> None:
    await begin(flat)
    assert choose(flat, at(10, 1)) and choose(flat, at(9, 23))
    assert "once" not in flat.tars.memory.get("evening")


async def test_what_can_not_be_chosen(flat: House, clock) -> None:
    await begin(flat)
    assert not choose(flat, at(9, 13)) and not choose(flat, at(10, 4, 1))
    assert not choose(flat, None, "counter") and not choose(flat, None, part="morning")
    assert not flat.feature("evening").choose("evening", [], None, None)
    await flat.mode("away")
    assert not choose(flat, None)
    await flat.mode("away", False)
    flat.settings["features"]["evening"] = False
    await flat.save()
    assert not choose(flat, None) and times(flat) == {}


async def test_coming_home_to_what_was_chosen(flat: House, clock) -> None:
    await begin(flat)
    assert choose(flat, None, "sofa")
    await flat.mode("away")
    await clock.to(at(9, 20))
    await flat.mode("away", False)
    await clock.on(seconds=1)
    assert flat.lit() == {"shelf", "string"} and flat.feature("evening").wanted() == {
        flat.ids["shelf"],
        flat.ids["string"],
    }


async def test_a_lamp_that_is_not_to_go_off(flat: House, clock) -> None:
    await begin(flat, off=("sofa",))
    assert set(times(flat)["evening"]["stays"]) == {flat.ids["shelf"], flat.ids["string"]}
    assert choose(flat, at(10, 0), "shelf")
    await clock.to(at(10, 0, 1))
    assert flat.lit() == {"string"}


async def test_chosen_in_the_settings_at_night(flat: House, clock) -> None:
    """Whoever adds a lamp to those that go off at night does not sit in the dark at once."""
    await begin(flat, off=ON)
    await clock.to(at(9, 23, 10))
    await flat.set("counter", "on")
    await flat.tars.hold.async_release()
    flat.settings["options"]["evening"]["off"].append(flat.ids["counter"])
    await flat.save()
    await clock.on(minutes=10)
    assert flat.lit() == {"counter"}
    await clock.to(at(10, 23, 1))
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(9, 23, 30)])
@pytest.mark.parametrize("waiting", [True, False])
async def test_a_night_from_before_the_update(flat: House, clock, waiting: bool) -> None:
    await begin(flat)
    await flat.set("sofa", "on")
    await flat.tars.hold.async_release()
    left = [flat.ids["sofa"]] if waiting else []
    flat.tars.memory.async_set("evening", {"on": "2026-12-09", "off": "2026-12-09", "waiting": left})
    await flat.restart()
    await clock.on(seconds=1)
    assert flat.lit() == (set() if waiting else {"sofa"})
    await clock.to(at(10, 23, 1))
    assert flat.lit() == set()


# ------------------------------------------------------------------ in the morning


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_until_it_is_light(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa", "string", "counter"))
    time = times(flat)["morning"]
    assert datetime.fromisoformat(time["from"]) == at(10, 6) and time["light"] is True
    assert same(datetime.fromisoformat(time["to"]), dawn()) and {*until(flat, "morning")} == {"sofa", "string"}
    await clock.to(at(10, 5, 59))
    assert flat.calls == []
    await clock.to(at(10, 6, 1))
    assert flat.lit() == {"sofa", "string"} and flat.why("sofa") == "morning" and flat.level("sofa") == 35
    await flat.restart()
    await clock.to(dawn() - MINUTE)
    assert flat.lit() == {"sofa", "string"} and flat.level("sofa") == 70  # never as bright as the day
    await clock.to(dawn() + MINUTE)
    assert flat.lit() == set() and len(flat.calls) < 60
    assert same(datetime.fromisoformat(times(flat)["morning"]["to"]), dawn(11))
    await clock.to(dusk(10) + MINUTE)
    assert flat.lit() == set(ON)
    await clock.to(at(11, 6, 1))
    assert flat.lit() == {"sofa", "string"}


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_until_a_time_and_what_somebody_touched_stays(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, *ON, until=540))
    await clock.to(at(10, 7))
    await flat.set("shelf", "on", by=PERSON, brightness=200)
    await clock.to(at(10, 9, 1))
    # that holds the room until the night, but the sofa was nobody's choice
    assert flat.tars.hold.is_by_hand("living_room") and flat.lit() == {"shelf"}


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_a_room_to_be_left_alone_in_the_morning(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa", until=540))
    await clock.to(at(10, 8, 30))
    await flat.tars.hold.async_hold(["living_room"], "hour")
    await clock.to(at(10, 9, 29))
    assert flat.lit() == {"sofa"}
    await clock.to(at(10, 9, 31))
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(10, 4, month=6)])
async def test_not_on_a_bright_morning(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa"))
    assert "morning" not in times(flat)
    await clock.to(at(10, 12, month=6))
    assert flat.calls == []


@pytest.mark.parametrize(("start", "noon"), [(at(10, 5), True), (at(10, 5, month=6), False)])
async def test_where_the_sun_does_not_rise(hass, flat: House, clock, start: datetime, noon: bool) -> None:
    hass.config.latitude = 75.0
    await begin(flat, morning=morning(flat, "sofa"))
    await clock.to(start.replace(hour=11, minute=59))
    assert flat.lit() == ({"sofa"} if noon else set())
    await clock.to(start.replace(hour=12, minute=1))
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(9, 22)])
async def test_not_tomorrow_morning(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa", "string"))
    assert choose(flat, None, "sofa", "string", part="morning")
    await clock.to(at(10, 7))
    assert flat.lit() == set()
    assert choose(flat, "usual", "string", part="morning")
    await clock.on(seconds=1)
    assert flat.lit() == {"string"}
    await clock.to(dawn() + MINUTE)
    assert flat.lit() == set()
    await clock.to(at(11, 6, 1))
    assert flat.lit() == {"sofa", "string"}


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_off_now_in_the_morning(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa", "string"))
    await clock.to(at(10, 7))
    assert choose(flat, None, "sofa", part="morning")
    await clock.on(seconds=1)
    assert flat.lit() == {"string"}


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_nobody_at_home_in_the_morning(flat: House, clock) -> None:
    await begin(flat, morning=morning(flat, "sofa"))
    await flat.mode("away")
    await clock.to(at(10, 7))
    assert flat.lit() == set()


@pytest.mark.parametrize("start", [at(10, 5)])
async def test_it_does_not_keep_the_waking_light_from_beginning(flat: House, clock) -> None:
    flat.lamp("bedside", "living_room")
    flat.settings["features"]["wake"] = True
    flat.settings["options"]["wake"] = {"room": "living_room", "lamps": [flat.ids["bedside"]]}
    await begin(flat, morning=morning(flat, "sofa", begins=345))
    await clock.to(at(10, 6, 31))
    assert flat.why("bedside") == "wake" and flat.level("bedside") == 60 and flat.why("sofa") == "morning"
