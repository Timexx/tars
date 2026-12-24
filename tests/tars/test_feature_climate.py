"""Room air, see docs/features.md."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import MappingProxyType

import conftest
import pytest
from conftest import BERLIN, WEDNESDAY_NOON
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from house import House, listeners, timers

WATCHED = ("living_room", "bathroom", "bedroom")
DAMP = "Living room: Too damp since Wednesday, 12:00: 68 % on average. Good is 40 to 60 %."


def measuring(hass: HomeAssistant, house: House, name: str, room: str, value: str, main: str = "temperature") -> None:
    """A device that knows the humidity: a room sensor, or a motion sensor that measures it as well.
    `house.set(name, ...)` sets the humidity.
    """
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain="demo", minor_version=1, options={}, source=SOURCE_USER,
        subentries_data=None, title="demo", unique_id=None, version=1,
    )  # fmt: skip
    hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("demo", name)}, name=name
    )
    registry = er.async_get(hass)
    found = {}
    for domain, device_class, state in (
        ("binary_sensor" if main == "motion" else "sensor", main, "off" if main == "motion" else "21"),
        ("sensor", "humidity", value),
    ):
        found[device_class] = registry.async_get_or_create(
            domain,
            "demo",
            f"{name}_{device_class}",
            suggested_object_id=f"{name}_{device_class}",
            device_id=device.id,
            original_device_class=device_class,
        )
        hass.states.async_set(found[device_class].entity_id, state, {"device_class": device_class})
    house.ids[name] = found[main].id
    house._entities[name] = found["humidity"].entity_id
    house.settings["devices"][found[main].id] = {"room": room}


@pytest.fixture
def flat(hass, house: House) -> House:
    measuring(hass, house, "sofa_air", "living_room", "68")
    measuring(hass, house, "bath_air", "bathroom", "50")
    house.lamp("sofa", "living_room", state="on")
    return house


async def begin(house: House, **options) -> None:
    await house.begin("climate", climate={"rooms": list(WATCHED), "from": 40, "to": 60} | options)


def air(house: House, room: str = "living_room") -> dict | None:
    return house.feature("climate").shown(lambda _: True)["air"].get(room)


def later(hours: float) -> datetime:
    return WEDNESDAY_NOON + timedelta(hours=hours)


async def test_one_message_when_a_room_has_been_damp_for_long(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(5.9))
    assert flat.messages() == [] and air(flat) == {}
    await clock.to(later(6))
    assert flat.messages() == [("normal", DAMP)]
    assert flat.tars.messages.items[0]["tag"] == "tars_air_living_room"
    assert air(flat) == {"mean": 68, "bad": "damp", "since": "2026-06-10T12:00:00+02:00"}
    assert air(flat, "bathroom") == {"mean": 50} and air(flat, "bedroom") is None
    first = flat.tars.messages.items[0]["id"]
    # it does not come back every day, and nothing is ever switched
    await clock.to(later(50))
    assert [item["id"] for item in flat.tars.messages.items] == [first]
    assert flat.calls == []


@pytest.mark.parametrize(
    ("language", "value", "text"),
    [
        ("de", "68", "Living room: Seit Mittwoch, 12:00 Uhr, zu feucht: im Schnitt 68 %. Gut sind 40 bis 60 %."),
        ("en", "31", "Living room: Too dry since Wednesday, 12:00: 31 % on average. Good is 40 to 60 %."),
        ("de", "31", "Living room: Seit Mittwoch, 12:00 Uhr, zu trocken: im Schnitt 31 %. Gut sind 40 bis 60 %."),
    ],
)
async def test_what_the_message_says(flat: House, clock, language: str, value: str, text: str) -> None:
    flat.settings["language"] = language
    await flat.set("sofa_air", value)
    await begin(flat)
    await clock.to(later(6))
    assert flat.messages() == [("normal", text)]


async def test_a_shower_is_no_reason(flat: House, clock) -> None:
    await flat.set("sofa_air", "50")
    await begin(flat)
    await clock.to(later(23))
    await flat.set("sofa_air", "100")
    await clock.to(later(24))
    await flat.set("sofa_air", "50")
    await clock.to(later(30))
    assert flat.messages() == [] and air(flat) == {"mean": 52}


async def test_the_mean_is_weighted_by_time(flat: House, clock) -> None:
    await flat.set("sofa_air", "40")
    await begin(flat)
    await clock.to(later(3.25))
    await flat.set("sofa_air", "80")
    await clock.to(later(12))
    # 3 h 15 min at 40 and 8 h 45 min at 80
    assert air(flat)["mean"] == 69


async def test_only_the_last_day_counts(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(10))
    assert air(flat)["bad"] == "damp"
    await flat.set("sofa_air", "50")
    await clock.to(later(36))
    assert air(flat) == {"mean": 50} and flat.messages() == []


async def test_it_ends_two_points_inside(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(6))
    await flat.set("sofa_air", "59")
    await clock.to(later(40))
    assert air(flat)["mean"] == 59 and air(flat)["bad"] == "damp" and len(flat.messages()) == 1
    await flat.set("sofa_air", "58")
    await clock.to(later(70))
    assert air(flat) == {"mean": 58} and flat.messages() == []
    # and at the limit it stays fine
    await flat.set("sofa_air", "60")
    await clock.to(later(100))
    assert air(flat) == {"mean": 60}


async def test_dry_ends_two_points_inside(flat: House, clock) -> None:
    await flat.set("sofa_air", "30")
    await begin(flat)
    await clock.to(later(6))
    await flat.set("sofa_air", "41")
    await clock.to(later(40))
    assert air(flat)["bad"] == "dry"
    await flat.set("sofa_air", "42")
    await clock.to(later(70))
    assert air(flat) == {"mean": 42} and flat.messages() == []


async def test_several_sensors(hass, flat: House, clock) -> None:
    measuring(hass, flat, "door_eye", "living_room", "50", main="motion")
    measuring(hass, flat, "quiet_air", "living_room", "unavailable")
    await flat.set("sofa_air", "80")
    await begin(flat)
    await clock.to(later(6))
    assert air(flat)["mean"] == 65 and air(flat)["bad"] == "damp"


@pytest.mark.parametrize("nothing", ["unavailable", "unknown", "120", "-1", "nan", "wet"])
async def test_no_answer_is_no_time(flat: House, clock, nothing: str) -> None:
    await begin(flat)
    await clock.to(later(4))
    await flat.set("sofa_air", nothing)
    await clock.to(later(10))
    assert air(flat) == {} and flat.messages() == []
    await flat.set("sofa_air", "68")
    await clock.to(later(13))
    assert air(flat)["mean"] == 68 and len(flat.messages()) == 1


async def test_a_sensor_that_never_answers(flat: House, clock) -> None:
    await flat.set("sofa_air", "unavailable")
    await begin(flat)
    await clock.to(later(30))
    assert air(flat) == {} and flat.messages() == []


async def test_what_is_missing_later_takes_nothing_back(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(8))
    await flat.set("sofa_air", "unavailable")
    await clock.to(later(40))
    assert air(flat) == {"bad": "damp", "since": "2026-06-10T12:00:00+02:00"} and len(flat.messages()) == 1


async def test_what_is_good_changes(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(6))
    options = flat.settings["options"]["climate"]
    options["to"] = 70  # 68 is two points inside
    await flat.save()
    assert air(flat) == {"mean": 68} and flat.messages() == []
    assert flat.feature("climate").shown(lambda _: True)["band"] == {"from": 40, "to": 70}
    options["to"] = 65
    await flat.save()
    assert air(flat)["bad"] == "damp" and flat.messages()[0][1].endswith("Good is 40 to 65 %.")
    options["to"] = 69  # inside, but not far enough
    await flat.save()
    assert air(flat)["bad"] == "damp"
    options.update({"from": 75, "to": 90})
    await flat.save()
    # now the bathroom is too dry as well, and each room has one message
    assert air(flat)["bad"] == "dry" and air(flat, "bathroom")["bad"] == "dry" and len(flat.messages()) == 2


@pytest.mark.parametrize("how", ["feature off", "not chosen", "room gone", "hidden"])
async def test_no_longer_watched(flat: House, clock, how: str) -> None:
    await begin(flat)
    await clock.to(later(6))
    assert flat.messages()
    if how == "feature off":
        flat.settings["features"]["climate"] = False
    elif how == "not chosen":
        flat.settings["options"]["climate"]["rooms"] = ["bathroom"]
    elif how == "hidden":
        flat.settings["devices"][flat.ids["sofa_air"]]["hidden"] = True
    else:
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "living_room"]
        for placed in flat.settings["devices"].values():
            if placed.get("room") == "living_room":
                del placed["room"]
    await flat.save()
    assert flat.messages() == []
    shown = flat.feature("climate").shown(lambda _: True)
    assert shown == {} if how == "feature off" else "living_room" not in shown["air"]


@pytest.mark.parametrize("case", ["off", "not started"])
async def test_nothing_happens(flat: House, clock, case: str) -> None:
    options = {"rooms": list(WATCHED), "from": 40, "to": 60}
    if case == "off":
        await flat.begin(climate=options)
    else:
        await flat.begin("climate", done=False, climate=options)
    await clock.to(later(30))
    assert flat.messages() == [] and flat.feature("climate").shown(lambda _: True) == {}


@pytest.mark.parametrize("case", ["away", "held"])
async def test_it_only_looks_so_it_goes_on(flat: House, clock, case: str) -> None:
    await begin(flat)
    if case == "away":
        await flat.mode("away")
    else:
        await flat.tars.hold.async_hold(["living_room"], "morning")
    await clock.to(later(6))
    assert flat.messages()[-1] == ("normal", DAMP)


async def test_a_restart_before_there_is_a_verdict(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(3.5))
    # off for five hours, which count for nothing
    await flat.restart(clock.to(later(8.5)))
    await clock.to(later(10.9))
    assert flat.messages() == [] and air(flat) == {}
    await clock.to(later(11))
    assert flat.messages() == [("normal", DAMP)]


async def test_a_restart_says_nothing_twice(flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(8.5))
    before = air(flat), [item["id"] for item in flat.tars.messages.items]
    await flat.restart()
    assert (air(flat), [item["id"] for item in flat.tars.messages.items]) == before
    await clock.to(later(20))
    assert [item["id"] for item in flat.tars.messages.items] == before[1]
    # and afterwards it can still be taken back
    await flat.set("sofa_air", "45")
    await clock.to(later(50))
    assert flat.messages() == []


async def test_saved_once_an_hour_and_when_stopping(hass, flat: House, clock) -> None:
    await begin(flat)
    memory = flat.tars.memory

    def saved() -> float:
        return sum(known for hours in memory.get("climate")["hours"].values() for _, known in hours.values())

    await clock.to(later(2.5))
    assert saved() == pytest.approx(2 * 2 * 3600, abs=1)
    hass.bus.async_fire("homeassistant_stop")
    await hass.async_block_till_done()
    assert saved() == pytest.approx(2 * 2.5 * 3600, abs=1)
    await clock.to(later(2.75))
    await flat.stop()
    assert saved() == pytest.approx(2 * 2.75 * 3600, abs=1)


async def test_a_renamed_sensor_keeps_what_it_has_measured(hass, flat: House, clock) -> None:
    await begin(flat)
    await clock.to(later(5))
    old = flat.entity("sofa_air")
    er.async_get(hass).async_update_entity(old, new_entity_id="sensor.another_name")
    hass.states.async_remove(old)
    hass.states.async_set("sensor.another_name", "68", {"device_class": "humidity"})
    await clock.to(later(7))
    assert air(flat)["mean"] == 68 and len(flat.messages()) == 1


@pytest.mark.parametrize(
    "start",
    [datetime(2026, 3, 28, 22, 30, tzinfo=BERLIN), datetime(2026, 10, 24, 22, 30, tzinfo=BERLIN)],
    ids=["spring", "autumn"],
)
async def test_the_nights_the_clock_changes(flat: House, clock, monkeypatch, start: datetime) -> None:
    # the clock of the tests would lose its way in the hour that comes twice, in UTC it can't
    monkeypatch.setattr(conftest, "BERLIN", UTC)

    def after(hours: float) -> datetime:
        return datetime.fromtimestamp(start.timestamp() + hours * 3600, UTC)

    await begin(flat)
    # six hours as they pass, whatever the clock on the wall says. Verdicts come on the full hour.
    await clock.to(after(5.9))
    assert flat.messages() == []
    await clock.to(after(6.5))
    assert len(flat.messages()) == 1 and air(flat)["mean"] == 68
    await clock.to(after(30))
    saved = flat.tars.memory.get("climate")["hours"]
    assert all(len(hours) <= 25 and all(known <= 3600 for _, known in hours.values()) for hours in saved.values())


async def test_what_the_interface_sees_and_hears(flat: House, clock) -> None:
    await begin(flat)
    feature = flat.feature("climate")
    heard: list[None] = []
    feature.async_listen(lambda: heard.append(None))
    await clock.to(later(5.5))
    assert not heard
    await clock.to(later(6))
    assert len(heard) == 1
    assert feature.shown(lambda _: True) == {
        "air": {
            "living_room": {"mean": 68, "bad": "damp", "since": "2026-06-10T12:00:00+02:00"},
            "bathroom": {"mean": 50},
        },
        "band": {"from": 40, "to": 60},
    }
    bath = flat.entity("bath_air")
    assert list(feature.shown(lambda entity: entity == bath)["air"]) == ["bathroom"]
    assert feature.shown(lambda _: False) == {"air": {}, "band": {"from": 40, "to": 60}}
    assert feature.rooms() == set() and not feature.serves({"lamps": [flat.ids["sofa"]]})


async def test_nothing_is_left_behind(hass, flat: House, clock) -> None:
    before = listeners(hass), timers(hass)
    await begin(flat)
    await clock.to(later(7))
    await flat.stop()
    assert (listeners(hass), timers(hass)) == before
