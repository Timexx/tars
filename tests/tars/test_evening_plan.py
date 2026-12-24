"""The plan of an evening, see "Looks lived in" in docs/features.md: thousands of random evenings."""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, datetime, time, timedelta
from random import Random
from zoneinfo import ZoneInfo

import pytest
from astral import Observer
from astral.sun import sunrise, sunset

from custom_components.tars.features.evening_plan import Block, Room, Times, kind_of, plan

ZONE = ZoneInfo("Europe/Berlin")
WHERE = Observer(52.0, 10.0)
MIN, HOUR = 60, 3600
# rounding to whole seconds
SLACK = 1
KINDS = ("living", "kitchen", "bedroom", "passage", "bathroom", "other")


def wall(day: date, minute: int) -> float:
    return (datetime.combine(day, time(), ZONE) + timedelta(minutes=minute)).timestamp()


class Evening:
    """One evening of one home, with what it was made from."""

    def __init__(
        self,
        day: date,
        secret: str,
        rooms: dict[str, Room],
        night: int = 23 * 60,
        waking: int | None = 390,
        active: int | None = 420,
    ) -> None:
        self.day, self.secret, self.rooms = day, secret, rooms
        self.noon = wall(day, 720)
        self.night = wall(day, night)
        following = day + timedelta(days=1)
        self.waking = None if waking is None else wall(following, waking)
        self.active = None if active is None else wall(following, active)
        self.sunset = sunset(WHERE, day, tzinfo=ZONE).timestamp()
        self.sunrise = sunrise(WHERE, following, tzinfo=ZONE).timestamp()
        self.plan = plan(
            day, secret, rooms, self.sunset, self.sunrise, Times(self.noon, self.night, self.waking, self.active)
        )
        # the first light of an evening, the earliest and the latest
        self.dusk = (
            max(self.sunset - 10 * MIN, self.noon + 3.5 * HOUR),
            max(self.sunset + 30 * MIN, self.noon + 3.5 * HOUR),
        )
        self.bed = (self.night - 35 * MIN, self.night + 10 * MIN)
        living = {room for room, each in rooms.items() if each.kind == "living"}
        if not living:
            living = {max(sorted(rooms), key=lambda room: len(rooms[room].lamps))}
        self.roles = {room: "living" if room in living else each.kind for room, each in rooms.items()}

    def evening(self, room: str) -> list[Block]:
        return [block for block in self.plan.get(room, []) if block.start < self.noon + 15 * HOUR]

    def morning(self, room: str) -> list[Block]:
        return [block for block in self.plan.get(room, []) if block.start >= self.noon + 15 * HOUR]


def home(chance: Random) -> dict[str, Room]:
    rooms = {}
    for number in range(chance.randint(1, 8)):
        lamps = tuple(f"lamp_{number}_{each}" for each in range(chance.randint(1, 7)))
        rooms[f"room_{number}"] = Room(chance.choice(KINDS), lamps)
    return rooms


def random_evenings(count: int) -> list[Evening]:
    found = []
    for number in range(count):
        chance = Random(number)
        day = date(2026, 1, 1) + timedelta(days=number % 365)
        waking = chance.choice([None, chance.randint(5 * 60, 9 * 60)])
        found.append(
            Evening(
                day,
                f"{chance.getrandbits(128):032x}",
                home(chance),
                night=chance.randint(21 * 60, 24 * 60 + 30),
                waking=waking,
                active=chance.choice([None, (waking or 420) + 30]),
            )
        )
    return found


@pytest.fixture(scope="module")
def evenings() -> list[Evening]:
    return random_evenings(4000)


def length(block: Block) -> float:
    return block.end - block.start


def within(value: float, low: float, high: float) -> bool:
    return low - SLACK <= value <= high + SLACK


def test_no_room_beyond_its_lamps_and_two_thirds_at_most(evenings) -> None:
    for each in evenings:
        assert set(each.plan) <= set(each.rooms)
        for room, blocks in each.plan.items():
            chosen = blocks[0].lamps
            assert all(block.lamps == chosen for block in blocks), "the same ones for all blocks of an evening"
            assert set(chosen) <= set(each.rooms[room].lamps) and len(set(chosen)) == len(chosen)
            assert 1 <= len(chosen) <= math.ceil(len(each.rooms[room].lamps) * 2 / 3)


def test_blocks_are_in_order_and_inside_their_day(evenings) -> None:
    for each in evenings:
        for blocks in each.plan.values():
            assert blocks == sorted(blocks)
            for block in blocks:
                assert each.noon <= block.start < block.end <= each.noon + 24 * HOUR
                assert length(block) >= MIN - SLACK


def test_nothing_in_bright_daylight(evenings) -> None:
    for each in evenings:
        for room in each.plan:
            for block in each.evening(room):
                assert block.start >= each.dusk[0] - SLACK
            for block in each.morning(room):
                assert block.start < each.sunrise + SLACK or each.roles[room] != "bedroom"
                assert block.end <= each.sunrise + 30 * MIN + SLACK


def test_nobody_is_up_at_three(evenings) -> None:
    for each in evenings:
        three = wall(each.day + timedelta(days=1), 180)
        for blocks in each.plan.values():
            assert not any(block.start <= three < block.end for block in blocks), each.day


@pytest.mark.parametrize("night", [25 * 60, 26 * 60, 27 * 60])
def test_nobody_is_up_at_three_however_late_the_night_begins(night: int) -> None:
    rooms = {kind: Room(kind, ("a", "b")) for kind in KINDS}
    for number in range(365):
        each = Evening(date(2026, 1, 1) + timedelta(days=number), str(number), rooms, night=night, waking=180)
        three = wall(each.day + timedelta(days=1), 180)
        assert not any(block.start <= three < block.end for blocks in each.plan.values() for block in blocks)


def test_the_living_room_from_dusk_until_about_bedtime(evenings) -> None:
    seen = 0
    for each in evenings:
        if each.dusk[1] > each.bed[0] - 30 * MIN:
            continue
        for room, role in each.roles.items():
            if role == "living":
                (block,) = each.evening(room)
                seen += 1
                assert within(block.start, *each.dusk)
                assert within(block.end, each.bed[0], each.bed[1] + 5 * MIN)
    assert seen > 1000


def test_the_bedroom_from_bedtime_for_up_to_an_hour(evenings) -> None:
    for each in evenings:
        if each.dusk[1] > each.bed[0]:
            continue
        starts = set()
        for room, role in each.roles.items():
            if role == "bedroom":
                (block,) = each.evening(room)
                starts.add(block.start)
                assert within(block.start, *each.bed) and within(length(block), 20 * MIN, 60 * MIN)
        assert len(starts) <= 1, "one bedtime for the home"


def test_kitchen_passage_bathroom_and_the_others_in_a_long_evening(evenings) -> None:
    visits, passes, baths, others = Counter(), Counter(), Counter(), Counter()
    for each in evenings:
        if each.bed[0] - each.dusk[1] < 3 * HOUR:
            continue
        for room, role in each.roles.items():
            blocks = each.evening(room)
            assert all(block.start >= each.dusk[0] - SLACK for block in blocks)
            if role in ("kitchen", "passage", "other"):
                assert all(block.end <= each.bed[1] + SLACK for block in blocks), "done by bedtime"
            if role == "kitchen":
                long = [block for block in blocks if length(block) >= 25 * MIN - SLACK]
                short = [block for block in blocks if block not in long]
                (cooking,) = long
                assert within(length(cooking), 25 * MIN, 70 * MIN)
                # in the early evening: not long after dusk, or after half past five when it is dark before
                assert cooking.start <= max(each.dusk[1], each.noon + 5.5 * HOUR) + 90 * MIN + SLACK
                assert all(within(length(block), 2 * MIN, 9 * MIN) for block in short)
                assert 2 <= len(short) <= 4
                visits[len(short)] += 1
            elif role == "passage":
                assert 2 <= len(blocks) <= 4 and all(within(length(block), MIN, 3 * MIN) for block in blocks)
                assert within(blocks[-1].end, each.bed[0] - 3 * MIN, each.bed[1])
                passes[len(blocks)] += 1
            elif role == "bathroom":
                assert 1 <= len(blocks) <= 2 and all(within(length(block), 5 * MIN, 12 * MIN) for block in blocks)
                assert within(blocks[-1].start, each.bed[0] - 15 * MIN, each.bed[1])
                baths[len(blocks)] += 1
            elif role == "other":
                assert len(blocks) <= 1 and all(within(length(block), 30 * MIN, 100 * MIN) for block in blocks)
                others[len(blocks)] += 1
    assert set(visits) == set(passes) == {2, 3, 4} and set(baths) == {1, 2}
    assert 0.4 < others[1] / others.total() < 0.6


def test_right_before_bedtime_is_the_same_bedtime_for_all(evenings) -> None:
    rooms = {kind: Room(kind, ("a", "b", "c")) for kind in KINDS}
    for number in range(365):
        each = Evening(date(2026, 1, 1) + timedelta(days=number), f"secret {number}", rooms)
        if each.dusk[1] > each.bed[0] - 30 * MIN:
            continue
        bedtime = each.evening("bedroom")[0].start
        assert within(bedtime, *each.bed)
        assert within(each.evening("living")[0].end, bedtime, bedtime + 5 * MIN)
        assert within(each.evening("passage")[-1].end, bedtime - 3 * MIN, bedtime)
        assert within(each.evening("bathroom")[-1].start, bedtime - 15 * MIN, bedtime)


def test_bedtime_and_dusk_move_from_evening_to_evening() -> None:
    rooms = {"a": Room("living", ("l",)), "b": Room("bedroom", ("m",))}
    found = [Evening(date(2026, 1, 1) + timedelta(days=number), "s", rooms) for number in range(60)]
    bedtimes = {round((each.evening("b")[0].start - each.night) / MIN) for each in found}
    dusks = {round((each.evening("a")[0].start - each.sunset) / MIN) for each in found}
    assert len(bedtimes) > 25 and len(dusks) > 25


def test_summer_only_a_short_evening(evenings) -> None:
    seen = 0
    for each in evenings:
        if each.dusk[0] <= each.bed[1]:
            continue
        for room in each.plan:
            for block in each.evening(room):
                seen += 1
                assert each.roles[room] in ("living", "bedroom")
                assert block.end <= each.bed[1] + 45 * MIN + SLACK
    assert seen > 20


def test_a_june_evening_has_light_in_living_room_and_bedroom() -> None:
    rooms = {kind: Room(kind, ("a", "b")) for kind in KINDS}
    for number in range(30):
        each = Evening(date(2026, 6, 10) + timedelta(days=number), "s", rooms, night=21 * 60)
        assert each.dusk[0] > each.bed[1]
        lit = {room for room in rooms if each.evening(room)}
        assert lit <= {"living", "bedroom"}
        # as long as dusk is not too long after bedtime
        if each.dusk[1] < each.bed[0] + 30 * MIN:
            assert lit == {"living", "bedroom"}


def test_a_dark_morning(evenings) -> None:
    dark = 0
    for each in evenings:
        wake = each.waking if each.waking is not None else each.active
        for room in each.rooms:
            kind, blocks = each.rooms[room].kind, each.morning(room)
            if kind not in ("bedroom", "kitchen", "passage") or wake is None or wake > each.sunrise + 10 * MIN:
                assert not blocks, "only those three, and no light once the sun is up"
                continue
            if wake > each.sunrise - 70 * MIN:
                continue  # towards sunrise it may be cut short, or not happen at all
            (block,) = blocks
            dark += 1
            if kind == "bedroom":
                assert within(block.start, wake - 10 * MIN, wake + 10 * MIN)
                assert within(length(block), 20 * MIN, 40 * MIN)
            elif kind == "kitchen":
                assert within(block.start, wake + 10 * MIN, wake + 45 * MIN)
                assert within(length(block), 15 * MIN, 45 * MIN)
            else:
                assert within(block.start, wake, wake + 45 * MIN) and within(length(block), MIN, 3 * MIN)
    assert dark > 500


def test_the_kitchen_comes_after_the_bedroom_in_the_morning() -> None:
    rooms = {kind: Room(kind, ("a",)) for kind in KINDS}
    for number in range(60):
        each = Evening(date(2026, 1, 1) + timedelta(days=number), "s", rooms)
        (up,), (breakfast,), (passing,) = (each.morning(room) for room in ("bedroom", "kitchen", "passage"))
        assert within(breakfast.start - up.start, 20 * MIN, 35 * MIN)
        assert up.start < passing.start < breakfast.start


def test_without_waking_the_beginning_of_active_and_without_both_no_morning() -> None:
    rooms = {"bed": Room("bedroom", ("a",)), "sofa": Room("living", ("b",))}
    each = Evening(date(2026, 1, 14), "s", rooms, waking=None, active=420)
    assert within(each.morning("bed")[0].start, each.active - 10 * MIN, each.active + 10 * MIN)
    assert not Evening(date(2026, 1, 14), "s", rooms, waking=None, active=None).morning("bed")


def test_no_two_evenings_are_the_same() -> None:
    rooms = {kind: Room(kind, ("a", "b", "c")) for kind in KINDS}
    seen = set()
    for number in range(365):
        each = Evening(date(2026, 1, 1) + timedelta(days=number), "one secret", rooms)
        seen.add(
            tuple(
                (room, round(block.start - each.noon), round(block.end - each.noon), block.lamps)
                for room, blocks in each.plan.items()
                for block in blocks
            )
        )
    assert len(seen) == 365


def test_two_secrets_never_give_the_same_evening(evenings) -> None:
    for each in evenings:
        other = Evening(each.day, each.secret + "!", each.rooms)
        same = Evening(each.day, each.secret, each.rooms)
        assert not other.plan or other.plan != same.plan


def test_other_lamps_every_evening() -> None:
    rooms = {"sofa": Room("living", tuple("abcdef"))}
    chosen = [
        Evening(date(2026, 1, 1) + timedelta(days=number), "s", rooms).plan["sofa"][0].lamps for number in range(14)
    ]
    assert len(set(chosen)) > 7 and {lamp for each in chosen for lamp in each} == set("abcdef")


def test_the_same_evening_always_has_the_same_plan() -> None:
    for each in random_evenings(200):
        again = plan(
            each.day,
            each.secret,
            {room: Room(found.kind, found.lamps[::-1]) for room, found in reversed(each.rooms.items())},
            each.sunset,
            each.sunrise,
            Times(each.noon, each.night, each.waking, each.active),
        )
        assert again == each.plan


def test_another_room_does_not_change_the_evening_of_the_others() -> None:
    for number in range(300):
        chance = Random(number)
        rooms = {"sofa": Room("living", ("s",)), **home(chance)}
        day = date(2026, 1, 1) + timedelta(days=number % 365)
        before = Evening(day, "s", rooms)
        after = Evening(day, "s", rooms | {"new": Room(chance.choice(KINDS), ("n", "m"))})
        assert {room: blocks for room, blocks in after.plan.items() if room != "new"} == before.plan


def test_without_a_living_room_the_room_with_most_lamps_takes_its_part() -> None:
    rooms = {"desk": Room("other", tuple("abcd")), "bed": Room("bedroom", ("e", "f"))}
    for number in range(20):
        each = Evening(date(2026, 1, 1) + timedelta(days=number), "s", rooms)
        (block,) = each.evening("desk")
        assert within(block.start, *each.dusk) and within(block.end, each.bed[0], each.bed[1] + 5 * MIN)
    # with a living room it is one of the others again
    each = Evening(date(2026, 1, 1), "s", rooms | {"sofa": Room("living", ("g",))})
    assert all(length(block) <= 100 * MIN for block in each.evening("desk"))


def test_no_rooms_no_plan() -> None:
    assert plan(date(2026, 1, 1), "s", {}, 1.0, 2.0, Times(0.0, 1.0, None, None)) == {}
    assert plan(date(2026, 1, 1), "s", {"a": Room("living", ())}, 1.0, 2.0, Times(0.0, 1.0, None, None)) == {}


@pytest.mark.parametrize(("day", "height"), [(date(2026, 6, 20), 40.0), (date(2026, 6, 20), 22.0)])
def test_far_north_in_summer_needs_no_light(day: date, height: float) -> None:
    rooms = {kind: Room(kind, ("a",)) for kind in KINDS}
    times = Times(wall(day, 720), wall(day, 1380), wall(day, 1440 + 390), None, height)
    assert plan(day, "s", rooms, None, None, times) == {}
    # a sun that sets after midnight makes no evening either
    assert plan(day, "s", rooms, wall(day, 20), wall(day, 1440 + 100), times) == {}


def test_far_north_in_winter() -> None:
    rooms = {kind: Room(kind, ("a",)) for kind in KINDS}
    for number in range(100):
        day = date(2026, 12, 1) + timedelta(days=number % 30)
        noon, following = wall(day, 720), day + timedelta(days=1)
        times = Times(noon, wall(day, 1380), wall(following, 600), None, -3.0)
        found = plan(day, str(number), rooms, None, None, times)
        assert within(found["living"][0].start, noon + 3.5 * HOUR, noon + 4 * HOUR)
        # no sunrise, so no end of the dark morning: nothing is cut short
        up = found["bedroom"][-1]
        assert within(up.start, wall(following, 590), wall(following, 610))
        assert within(length(up), 20 * MIN, 40 * MIN)


def test_what_a_room_is_for_follows_from_its_icon() -> None:
    assert [
        kind_of(icon)
        for icon in (
            "mdi:sofa", "mdi:pot-steam-outline", "mdi:bed", "mdi:bed-king-outline", "mdi:door", "mdi:stairs",
            "mdi:shower", "mdi:desk", "mdi:silverware-fork-knife", "mdi:baby-face-outline", "mdi:home-outline", "",
        )
    ] == [
        "living", "kitchen", "bedroom", "bedroom", "passage", "passage",
        "bathroom", "other", "other", "other", "other", "other",
    ]  # fmt: skip
