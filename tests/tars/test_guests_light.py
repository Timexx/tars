"""The light of a guest room and its times, worked out without a home."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("homeassistant")

from custom_components.tars.guests import light
from custom_components.tars.guests.light import Lamp

BERLIN = ZoneInfo("Europe/Berlin")
CEILING = Lamp("ceiling", "color", 11)
DESK = Lamp("desk", "dim", 58)
FLOOR = Lamp("floor", "color", 84)
PLAIN = Lamp("plain", None, 46)
ROOM = [CEILING, DESK, FLOOR]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN)


def test_the_height_comes_from_the_place_or_the_name() -> None:
    assert light.height("Anything", "color", [50, 30]) == 30
    assert light.height("Ceiling", "color", None) < light.height("Stehlampe", "color", None)


def test_the_four_scenes() -> None:
    bright = light.scene("bright", ROOM)
    assert all(shine.on and shine.level == 100 for shine in bright.values())
    night = light.scene("night", ROOM)
    assert night["floor"].level == 8 and not night["ceiling"].on
    assert not light.scene("read", ROOM)["ceiling"].on
    assert light.scene("read", [CEILING])["ceiling"].on
    assert not light.scene("cosy", [Lamp("top", None, 11), DESK])["top"].on


def test_waking_rises_from_below_and_spares_the_ceiling() -> None:
    early = light.waking(ROOM, 1, 1200, 100)
    assert early["floor"].on and not early.get("ceiling", light.OUT).on
    top = light.waking(ROOM, 1200, 1200, 100)
    assert top["ceiling"].level == light.CEILING_AT_MOST and top["floor"].level == 100
    assert light.waking([PLAIN], 1200, 1200, 100)["plain"].on


@pytest.mark.parametrize(
    ("given", "after", "expected"),
    [
        ("07:00", "2026-06-10T12:00", "2026-06-11T07:00:00+02:00"),
        ("07:00", "2026-06-11T06:59", "2026-06-11T07:00:00+02:00"),
        ("01:00", "2026-06-10T23:00", "2026-06-11T01:00:00+02:00"),
        # the clock jumps over 02:30, and passes 02:30 twice
        ("02:30", "2026-03-29T01:00", "2026-03-29T03:30:00+02:00"),
        ("02:30", "2026-10-25T01:00", "2026-10-25T02:30:00+02:00"),
        ("07:00", "2026-10-24T08:00", "2026-10-25T07:00:00+01:00"),
    ],
)
def test_the_next_time(given: str, after: str, expected: str) -> None:
    assert light.next_time(given, at(after)).isoformat() == expected


def test_the_course_of_a_waking_light() -> None:
    bright = light.course(at("2026-06-11T07:00"), "bright")
    assert (bright.first, bright.brightest) == (at("2026-06-11T06:40"), at("2026-06-11T07:00"))
    assert bright.off == at("2026-06-11T07:40")
    begin = light.course(at("2026-06-11T07:00"), "begin")
    assert (begin.first, begin.brightest) == (at("2026-06-11T07:00"), at("2026-06-11T07:20"))


def test_short_notice_fits_into_what_is_left() -> None:
    way = light.begun(light.course(at("2026-06-11T12:05"), "bright"), "bright", at("2026-06-11T12:00"))
    assert (way.first, way.brightest) == (at("2026-06-11T12:00"), at("2026-06-11T12:05"))


def test_ten_more_minutes() -> None:
    way = light.later("bright", at("2026-06-11T07:02:30"))
    assert way.brightest == at("2026-06-11T07:15")


def test_night_and_the_end_of_the_rest() -> None:
    assert light.in_night(at("2026-06-10T23:00")) and light.in_night(at("2026-06-11T05:00"))
    assert not light.in_night(at("2026-06-11T07:00"))
    began = at("2026-06-10T23:00")
    assert light.rest_ends(began, None) == at("2026-06-11T10:00")
    assert light.rest_ends(began, at("2026-06-11T07:00")) == at("2026-06-11T10:00")
    assert light.rest_ends(began, at("2026-06-11T11:00")) == at("2026-06-11T11:00")
    assert light.rest_ends(began, at("2026-06-11T15:00")) == at("2026-06-11T13:00")
