"""Who may do what, and until when: the attacks on guests/access.py, see docs/guests.md."""

from __future__ import annotations

import json
import random
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tars.guests.access import Access, Brake, Grant, Refused, nothing

BERLIN = ZoneInfo("Europe/Berlin")
# a Wednesday noon in Berlin
START = datetime(2026, 6, 10, 10, 0, tzinfo=UTC)
ROOMS = ("attic", "study", "den")
SHARED = ("kitchen", "bath", "study")


class Clock:
    """Kept in UTC, so that time really passes over a change of the clock. Answers like Home Assistant: local time."""

    def __init__(self, at: datetime = START) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at.astimezone(BERLIN)

    def on(self, **time: float) -> None:
        self.at += timedelta(**time)

    def to(self, *local: int) -> None:
        self.at = datetime(*local, tzinfo=BERLIN).astimezone(UTC)


class Home:
    def __init__(self) -> None:
        self.clock = Clock()
        self.rooms, self.shared = list(ROOMS), list(SHARED)
        self.access = self._access(nothing())

    def _access(self, data: dict) -> Access:
        return Access(data, self.clock, lambda: self.rooms, lambda: self.shared)

    def restart(self) -> None:
        """Only what was saved is still there."""
        self.access = self._access(json.loads(json.dumps(self.access.data)))

    def invite(self, room="attic", names=("Robin",), days=2, shared=(), known=()) -> str:
        return self.access.invite(room, list(names), days, list(shared), list(known))

    def people(self, visit: str) -> list[str]:
        return self.access.data["visits"][visit]["people"]

    def connect(self, visit: str, who: int = 0, key: str | None = None) -> tuple[str, Grant]:
        code, _ = self.access.new_code(visit)
        return self.access.connect(code, self.people(visit)[who], "iphone", key)

    def saved(self) -> str:
        return json.dumps(self.access.data, sort_keys=True)


@pytest.fixture
def home() -> Home:
    return Home()


def refused(why: str, call, *args, **more) -> None:
    with pytest.raises(Refused) as no:
        call(*args, **more)
    assert no.value.why == why


def no_change(home: Home, why: str, call, *args, **more) -> None:
    """A refusal leaves everything as it was."""
    before = home.saved()
    refused(why, call, *args, **more)
    assert home.saved() == before


def why_not(access: Access, key: object) -> Grant | str:
    try:
        return access.grant(key)
    except Refused as no:
        return no.why


# ---------------------------------------------------------------------- inviting

WRONG_DAYS = [0, 7, -1, 100, 10**30, True, False, "3", 1.5, 2.0, float("nan"), None, [1], {"days": 1}]


@pytest.mark.parametrize("days", WRONG_DAYS, ids=repr)
def test_wrong_days_are_refused(home: Home, days: object) -> None:
    no_change(home, "days", home.invite, days=days)
    visit = home.invite()
    if days is not None:  # None means: leave the days as they are
        no_change(home, "days", home.access.change, visit, days=days)


@pytest.mark.parametrize("days", range(1, 7))
def test_every_allowed_number_of_days_ends_at_six_in_the_evening(home: Home, days: int) -> None:
    visit = home.invite(days=days)
    until = datetime.fromisoformat(home.access.data["visits"][visit]["until"])
    assert until == datetime(2026, 6, 10 + days, 18, 0, tzinfo=BERLIN)


def test_no_people_and_too_many_people(home: Home) -> None:
    no_change(home, "people", home.invite, names=[])
    no_change(home, "people", home.invite, names=[f"Robin {i}" for i in range(9)])
    visit = home.invite(names=[f"Robin {i}" for i in range(8)])
    assert len(home.people(visit)) == 8


def test_known_and_new_people_are_counted_together(home: Home) -> None:
    first = home.invite()
    robin = home.connect(first)[1].person
    home.access.end(first)
    no_change(home, "people", home.invite, names=[f"Kim {i}" for i in range(8)], known=[robin])
    assert len(home.people(home.invite(names=[], known=[robin, robin, robin]))) == 1
    no_change(home, "person", home.invite, room="den", known=["nobody"])
    no_change(home, "already_here", home.invite, room="den", known=[robin])


NO_NAMES = ["", "   ", "\n\t ", "\x00\x07\x1b", "\u200b\u200c\u200d", "\u200e\u200f", "\u202e\u202c", "\u2066\u2069"]
NO_NAMES += ["\ufeff", "\u00a0\u2003", "\u2028\u2029", "\U000e0041", "\ue000", None, 5, True, b"Robin", ["Robin"], {}]


@pytest.mark.parametrize("name", NO_NAMES, ids=ascii)
def test_an_empty_or_invisible_name_is_refused(home: Home, name: object) -> None:
    no_change(home, "name", home.invite, names=[name])
    no_change(home, "name", home.invite, names=["Robin", name])


@pytest.mark.parametrize("name", ["\u3164", "\u115f\u1160", "\u2800", "\ufe0f", "\u034f", "\u0301", "\U000e0159\U000e0157"], ids=ascii)
def test_a_name_that_shows_nothing_is_refused(home: Home, name: str) -> None:
    refused("name", home.invite, names=[name])


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("  Robin \n  Kim ", "Robin Kim"),
        ("\u202eRobin\u200f", "Robin"),
        ("Ro\x00bi\u200bn", "Robin"),
        ("R" * 25, "R" * 24),
        ("R" * 1_000_000, "R" * 24),
        ("R" * 23 + " Kim", "R" * 23),
        ("Zoe\u0308", "Zo\u00eb"),
    ],
    ids=["spaces", "right to left", "hidden", "long", "huge", "cut at a space", "composed"],
)
def test_names_are_cleaned(home: Home, typed: str, shown: str) -> None:
    person = home.people(home.invite(names=[typed]))[0]
    assert home.access.data["people"][person]["name"] == shown


@pytest.mark.parametrize("room", ["cellar", "", "Attic", "attic ", "kitchen", None, 1])
def test_an_unknown_room_is_refused(home: Home, room: object) -> None:
    no_change(home, "room", home.invite, room=room)


def test_a_room_has_one_visit_at_a_time(home: Home) -> None:
    visit = home.invite()
    no_change(home, "room_taken", home.invite, names=["Kim"])
    home.access.end(visit)
    home.invite(days=1)
    home.clock.on(days=3)  # over, but nobody tidied up
    home.invite(names=["Kim"])
    assert len(home.access.data["visits"]) == 1


WRONG_SHARED = [["cellar"], ["attic"], ["kitchen", "cellar"], "kitchen", "", ("kitchen",), {"kitchen"}, {"kitchen": 1}]
WRONG_SHARED += [[1], [None], [["kitchen"]], [{"id": "kitchen"}], ["Kitchen"], 1, True]


@pytest.mark.parametrize("shared", WRONG_SHARED, ids=repr)
def test_only_offered_rooms_can_be_shared(home: Home, shared: object) -> None:
    no_change(home, "shared", home.access.invite, "attic", ["Robin"], 1, shared)
    visit = home.invite(shared=["bath"])
    no_change(home, "shared", home.access.change, visit, shared=shared)
    # days and rooms together: nothing of it, if one is wrong
    no_change(home, "shared", home.access.change, visit, days=5, shared=shared)


def test_shared_rooms_are_kept_once_and_never_the_own_room(home: Home) -> None:
    visit = home.invite(room="study", shared=["study", "kitchen", "kitchen", "bath"])
    assert home.access.shared_with(visit) == ["bath", "kitchen"]
    home.access.change(visit, shared=[])
    assert home.access.shared_with(visit) == []


# ---------------------------------------------------------------------- time


@pytest.mark.parametrize(
    ("invited", "days", "until"),
    [
        ((2026, 3, 28, 12), 1, "2026-03-29T18:00:00+02:00"),
        ((2026, 3, 27, 23, 59), 3, "2026-03-30T18:00:00+02:00"),
        ((2026, 10, 24, 12), 1, "2026-10-25T18:00:00+01:00"),
        ((2026, 10, 25, 2, 30), 1, "2026-10-26T18:00:00+01:00"),
        ((2026, 12, 31, 20), 1, "2027-01-01T18:00:00+01:00"),
        ((2028, 2, 28, 12), 1, "2028-02-29T18:00:00+01:00"),
    ],
)
def test_the_end_is_six_in_the_evening_also_over_a_change_of_the_clock(home: Home, invited, days, until) -> None:
    home.clock.to(*invited)
    visit = home.invite(days=days)
    assert home.access.data["visits"][visit]["until"] == until
    key, _ = home.connect(visit)
    home.clock.at = datetime.fromisoformat(until).astimezone(UTC) - timedelta(seconds=1)
    assert home.access.grant(key).visit == visit
    home.clock.on(seconds=1)
    assert why_not(home.access, key) == "resting"


@pytest.mark.parametrize(
    ("invited", "until"),
    [((2026, 3, 27, 12), "2026-03-31T18:00:00+02:00"), ((2026, 10, 23, 12), "2026-10-27T18:00:00+01:00")],
    ids=["to summer time", "to winter time"],
)
def test_days_changed_after_a_restart_count_from_the_first_day(home: Home, invited, until) -> None:
    home.clock.to(*invited)
    visit = home.invite(days=1)
    home.clock.on(hours=20)
    home.restart()
    home.access.change(visit, days=4)
    saved = home.access.data["visits"][visit]
    assert (saved["days"], saved["until"]) == (4, until)
    home.restart()
    assert home.access.runs(visit)


def test_days_that_are_already_over_are_refused_and_change_nothing(home: Home) -> None:
    visit = home.invite(days=5)
    home.clock.on(days=2)
    no_change(home, "days", home.access.change, visit, days=1)
    no_change(home, "days", home.access.change, visit, days=1, shared=["bath"])
    home.clock.to(2026, 6, 12, 18, 0)
    no_change(home, "days", home.access.change, visit, days=2)
    home.clock.on(seconds=-1)
    home.access.change(visit, days=2)
    home.clock.on(seconds=1)
    no_change(home, "visit", home.access.change, visit, days=6)


def test_rights_end_by_the_clock_without_tidying_up(home: Home) -> None:
    visit = home.invite(days=1, shared=["bath"])
    key, grant = home.connect(visit)
    home.clock.to(2026, 6, 11, 17, 59, 59)
    code, _ = home.access.new_code(visit)
    ticket = home.access.new_ticket(grant)
    assert home.access.grant(key) == grant and home.access.visit_of(code) == visit
    home.clock.on(seconds=1)
    assert why_not(home.access, key) == "resting"
    assert home.access.running() == [] and home.access.visit_in("attic") is None and not home.access.is_open()
    refused("code", home.access.visit_of, code)
    refused("code", home.access.connect, code, grant.person)
    refused("ticket", home.access.use_ticket, ticket)
    no_change(home, "visit", home.access.new_code, visit)
    no_change(home, "visit", home.access.change, visit, days=6)
    no_change(home, "visit", home.access.drop_phones, visit, grant.person)
    assert visit in home.access.data["visits"] and home.access.is_known(key)


def test_a_room_taken_out_of_the_settings_stops_everything(home: Home) -> None:
    visit = home.invite()
    key, grant = home.connect(visit)
    code, _ = home.access.new_code(visit)
    ticket = home.access.new_ticket(grant)
    home.rooms.remove("attic")
    assert why_not(home.access, key) == "resting" and not home.access.is_open()
    refused("code", home.access.visit_of, code)
    refused("ticket", home.access.use_ticket, ticket)
    refused("visit", home.access.new_code, visit)
    assert home.access.tidy() == [visit] and home.access.data["visits"] == {}


def test_a_room_taken_out_of_the_settings_ends_its_visit_for_good(home: Home) -> None:
    visit = home.invite()
    key, _ = home.connect(visit)
    home.rooms.remove("attic")
    assert why_not(home.access, key) == "resting"  # no rights from the very moment
    home.access.tidy()  # with every change of the settings
    home.rooms.append("attic")
    assert why_not(home.access, key) == "resting"


def test_somebody_who_is_forgotten_leaves_no_visit_behind(home: Home) -> None:
    visit = home.invite()
    _, grant = home.connect(visit)
    home.rooms.remove("attic")
    home.access.forget(grant.person)
    home.rooms.append("attic")
    assert home.access.running() == [] and grant.person not in home.access.data["people"]


def test_a_shared_room_taken_out_of_the_settings_is_gone_at_once(home: Home) -> None:
    visit = home.invite(shared=["bath", "kitchen"])
    home.shared.remove("bath")
    assert home.access.shared_with(visit) == ["kitchen"]
    home.shared.clear()
    assert home.access.shared_with(visit) == []


# ---------------------------------------------------------------------- codes


def test_a_code_counts_for_fifteen_minutes(home: Home) -> None:
    visit = home.invite()
    code, until = home.access.new_code(visit)
    assert until - home.clock() == timedelta(minutes=15)
    home.clock.on(minutes=15, seconds=-1)
    assert home.access.visit_of(code) == visit
    home.clock.on(seconds=1)
    refused("code", home.access.visit_of, code)
    no_change(home, "code", home.access.connect, code, home.people(visit)[0])


def test_an_expired_code_stays_expired_when_the_clock_goes_back(home: Home) -> None:
    home.clock.at = datetime(2026, 10, 25, 0, 10, tzinfo=UTC)  # 02:10, the first time
    visit = home.invite()
    code, _ = home.access.new_code(visit)
    home.clock.on(minutes=16)
    refused("code", home.access.visit_of, code)
    home.clock.on(minutes=44)  # 02:10, the second time
    refused("code", home.access.visit_of, code)
    assert not home.access.is_open()


def test_a_new_code_ends_the_one_before_but_only_of_this_visit(home: Home) -> None:
    attic, den = home.invite(), home.invite("den", ["Kim"])
    old, _ = home.access.new_code(attic)
    other, _ = home.access.new_code(den)
    new, _ = home.access.new_code(attic)
    refused("code", home.access.visit_of, old)
    assert home.access.visit_of(new) == attic and home.access.visit_of(other) == den


def test_one_code_connects_several_phones(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"])
    code, _ = home.access.new_code(visit)
    keys = [home.access.connect(code, person)[0] for person in home.people(visit)]
    assert len(set(keys)) == 2


def test_the_code_of_an_ended_visit_is_worthless(home: Home) -> None:
    visit = home.invite()
    person = home.people(visit)[0]
    code, _ = home.access.new_code(visit)
    home.access.end(visit)
    refused("code", home.access.visit_of, code)
    refused("code", home.access.connect, code, person)
    refused("visit", home.access.new_code, visit)
    home.invite(names=["Kim"])
    refused("code", home.access.visit_of, code)


@pytest.mark.parametrize(
    "code",
    [None, 1, True, "", "a" * 42, "a" * 43, "a" * 44, "a" * 100_000, "ä" * 43, "\ud800" * 43, "a" * 42 + "\x00"]
    + [b"a" * 43, ["a" * 43], {"code": "a" * 43}],
    ids=lambda value: ascii(value)[:20],
)
def test_a_code_of_the_wrong_kind_is_refused(home: Home, code: object) -> None:
    visit = home.invite()
    home.access.new_code(visit)
    no_change(home, "code", home.access.visit_of, code)
    no_change(home, "code", home.access.connect, code, home.people(visit)[0])


def test_a_restart_makes_every_code_worthless(home: Home) -> None:
    visit = home.invite()
    code, _ = home.access.new_code(visit)
    home.restart()
    refused("code", home.access.visit_of, code)
    assert not home.access.is_open()


# ---------------------------------------------------------------------- connecting


@pytest.mark.parametrize("person", [None, "", "nobody", 1, True, [], {}], ids=repr)
def test_only_people_of_this_visit_can_be_chosen(home: Home, person: object) -> None:
    visit = home.invite()
    code, _ = home.access.new_code(visit)
    no_change(home, "person", home.access.connect, code, person)


def test_the_person_of_another_visit_can_not_be_chosen(home: Home) -> None:
    attic, den = home.invite(), home.invite("den", ["Kim"])
    code, _ = home.access.new_code(attic)
    no_change(home, "person", home.access.connect, code, home.people(den)[0])


def test_the_fifth_phone_is_refused(home: Home) -> None:
    visit = home.invite()
    code, _ = home.access.new_code(visit)
    person = home.people(visit)[0]
    keys = [home.access.connect(code, person)[0] for _ in range(4)]
    no_change(home, "too_many_phones", home.access.connect, code, person)
    assert all(home.access.grant(key).person == person for key in keys)


def test_a_known_phone_stays_who_it_is(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"])
    robin, kim = home.people(visit)
    key, grant = home.connect(visit)
    code, _ = home.access.new_code(visit)
    before = home.saved()
    # as the same person, and as somebody else of the same visit
    assert home.access.connect(code, robin, "", key) == (key, grant)
    assert home.access.connect(code, kim, "", key) == (key, grant)
    assert home.saved() == before


def test_a_phone_that_moves_to_another_person_loses_its_old_key(home: Home) -> None:
    attic, den = home.invite(), home.invite("den", ["Kim"])
    key, grant = home.connect(attic)
    new, moved = home.connect(den, key=key)
    assert new != key and moved.visit == den
    assert why_not(home.access, key) == "unknown" and home.access.grant(new) == moved
    assert home.access.data["people"][grant.person]["phones"] == {}
    assert not home.access.was_removed(key)


def test_a_name_typed_anew_is_the_person_the_phone_belongs_to(home: Home) -> None:
    first = home.invite()
    key, before = home.connect(first)
    home.access.end(first)
    again = home.invite(names=["ROBIN", "Kim"])
    new_person = home.people(again)[0]
    same, grant = home.connect(again, key=key)
    assert same == key and grant == Grant(again, before.person, before.phone)
    assert home.people(again)[0] == before.person and new_person not in home.access.data["people"]
    assert home.access.grant(key) == grant


def test_the_name_does_not_take_somebody_out_of_another_room(home: Home) -> None:
    attic, den = home.invite(), home.invite("den", ["robin"])
    key, grant = home.connect(attic)
    new, moved = home.connect(den, key=key)
    assert moved.person == home.people(den)[0] != grant.person and home.people(attic) == [grant.person]
    assert why_not(home.access, key) == "unknown" and new != key


def test_a_person_with_a_phone_is_not_replaced_by_the_name(home: Home) -> None:
    first = home.invite()
    old_key, old = home.connect(first)
    home.access.end(first)
    again = home.invite(names=["Robin"])
    person = home.people(again)[0]
    home.connect(again)
    _, grant = home.connect(again, key=old_key)
    assert grant.person == person != old.person and why_not(home.access, old_key) == "unknown"


@pytest.mark.parametrize("key", [None, "", "a" * 43, "ä" * 43, 1, ["a"]], ids=ascii)
def test_an_invented_key_is_no_key(home: Home, key: object) -> None:
    visit = home.invite()
    code, _ = home.access.new_code(visit)
    new, grant = home.access.connect(code, home.people(visit)[0], "x" * 1000, key)
    assert new != key and len(home.access.data["people"][grant.person]["phones"][grant.phone]["kind"]) == 16
    assert why_not(home.access, key) == "unknown" and not home.access.is_known(key)


# ---------------------------------------------------------------------- tickets for the home screen


def moving(home: Home) -> tuple[str, str, Grant, str]:
    visit = home.invite(days=6)
    key, grant = home.connect(visit)
    return visit, key, grant, home.access.new_ticket(grant)


def test_a_ticket_counts_once_and_the_phone_keeps_both_keys(home: Home) -> None:
    _, key, grant, ticket = moving(home)
    second, same = home.access.use_ticket(ticket)
    assert same == grant and second != key
    assert home.access.grant(key) == home.access.grant(second) == grant
    refused("ticket", home.access.use_ticket, ticket)


@pytest.mark.parametrize("ticket", [None, "", "a" * 43, "ä" * 43, 5, ["a"]], ids=ascii)
def test_an_invented_ticket_is_refused(home: Home, ticket: object) -> None:
    moving(home)
    no_change(home, "ticket", home.access.use_ticket, ticket)


def test_a_ticket_is_gone_also_when_the_answer_is_no(home: Home) -> None:
    _, _, _, ticket = moving(home)
    home.rooms.remove("attic")
    refused("ticket", home.access.use_ticket, ticket)
    home.rooms.append("attic")
    refused("ticket", home.access.use_ticket, ticket)
    assert home.access.data["tickets"] == {}


def test_a_ticket_lasts_24_hours(home: Home) -> None:
    _, _, grant, ticket = moving(home)
    home.clock.on(hours=24, seconds=-1)
    home.access.use_ticket(ticket)
    ticket = home.access.new_ticket(grant)
    home.clock.on(hours=24)
    refused("ticket", home.access.use_ticket, ticket)


def test_a_ticket_lasts_24_hours_also_when_the_clock_goes_back(home: Home) -> None:
    home.clock.to(2026, 10, 24, 12)
    _, _, _, ticket = moving(home)
    home.clock.on(hours=24, minutes=1)
    refused("ticket", home.access.use_ticket, ticket)


def test_a_new_ticket_ends_the_one_before_for_this_phone_only(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"])
    _, robin = home.connect(visit, 0)
    _, kim = home.connect(visit, 1)
    old, other = home.access.new_ticket(robin), home.access.new_ticket(kim)
    new = home.access.new_ticket(robin)
    refused("ticket", home.access.use_ticket, old)
    assert home.access.use_ticket(new)[1] == robin and home.access.use_ticket(other)[1] == kim


@pytest.mark.parametrize("what", ["dropped", "ended", "moved"])
def test_a_ticket_dies_with_what_it_stands_for(home: Home, what: str) -> None:
    visit, key, grant, ticket = moving(home)
    if what == "dropped":
        home.access.drop_phones(visit, grant.person)
    elif what == "ended":
        home.access.end(visit)
    else:
        home.connect(home.invite("den", ["Kim"]), key=key)
    refused("ticket", home.access.use_ticket, ticket)


def test_a_phone_holds_at_most_four_keys_and_the_oldest_goes(home: Home) -> None:
    _, key, grant, ticket = moving(home)
    keys = [key]
    for _ in range(5):
        keys.append(home.access.use_ticket(ticket)[0])
        ticket = home.access.new_ticket(grant)
    assert [why_not(home.access, one) == grant for one in keys] == [False, False, True, True, True, True]
    assert len(home.access.data["people"][grant.person]["phones"][grant.phone]["keys"]) == 4


def test_the_ticket_of_a_phone_that_is_gone_does_not_keep_the_door_open(home: Home) -> None:
    _, key, _, _ = moving(home)
    home.clock.on(hours=1)  # the code and its echo are over
    den = home.invite("den", ["Kim"])
    home.connect(den, key=key)
    home.clock.on(minutes=31)
    assert not home.access.is_open()


# ---------------------------------------------------------------------- taking away, forgetting


def test_dropping_phones_ends_their_keys_codes_and_tickets(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"])
    robin, kim = home.people(visit)
    key, grant = home.connect(visit, 0)
    other, _ = home.connect(visit, 1)
    ticket, others = home.access.new_ticket(grant), home.access.new_ticket(home.access.grant(other))
    second = home.access.use_ticket(ticket)[0]
    ticket = home.access.new_ticket(grant)
    code, _ = home.access.new_code(visit)
    home.access.drop_phones(visit, robin)
    for gone in (key, second):
        assert why_not(home.access, gone) == "unknown" and home.access.was_removed(gone)
    assert home.access.grant(other).person == kim and not home.access.was_removed(other)
    refused("code", home.access.connect, code, robin, "", key)
    refused("ticket", home.access.use_ticket, ticket)
    assert home.access.use_ticket(others)[1].person == kim
    home.restart()
    assert why_not(home.access, key) == "unknown" and not home.access.was_removed(key)


def test_only_a_person_of_this_visit_can_be_dropped(home: Home) -> None:
    attic, den = home.invite(), home.invite("den", ["Kim"])
    no_change(home, "person", home.access.drop_phones, attic, home.people(den)[0])
    no_change(home, "person", home.access.drop_phones, attic, "nobody")


def test_the_memory_of_removed_keys_is_bounded(home: Home) -> None:
    visit = home.invite()
    keys = []
    for _ in range(210):
        keys.append(home.connect(visit)[0])
        home.access.drop_phones(visit, home.people(visit)[0])
    assert sum(home.access.was_removed(key) for key in keys) == 200


def test_who_is_a_guest_right_now_can_not_be_forgotten(home: Home) -> None:
    visit = home.invite()
    key, grant = home.connect(visit)
    no_change(home, "already_here", home.access.forget, grant.person)
    home.access.end(visit)
    home.access.forget(grant.person)
    home.access.forget("nobody")
    assert why_not(home.access, key) == "unknown" and home.access.known() == []


def test_a_person_without_a_visit_has_no_rights_but_comes_back_without_a_code(home: Home) -> None:
    visit = home.invite(shared=["bath"])
    key, grant = home.connect(visit)
    home.access.end(visit)
    assert why_not(home.access, key) == "resting" and home.access.is_known(key) and not home.access.is_open()
    again = home.invite("den", [], known=[grant.person])
    assert home.access.grant(key) == Grant(again, grant.person, grant.phone)


def test_known_people_are_the_last_ones_first_and_only_who_is_not_here(home: Home) -> None:
    robins = home.invite()
    robin = home.connect(robins)[1].person
    home.access.end(robins)
    home.clock.on(days=1)
    kims = home.invite(names=["Kim", "Alex"])
    kim = home.connect(kims)[1].person
    assert home.access.known() == [(robin, "Robin")]
    home.access.end(kims)
    assert home.access.known() == [(kim, "Kim"), (robin, "Robin")]  # Alex never connected


def test_known_people_are_in_order_also_when_the_clock_goes_back(home: Home) -> None:
    home.clock.at = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # 02:30 summer time
    first = home.invite()
    robin = home.connect(first)[1].person
    home.access.end(first)
    home.clock.on(minutes=40)  # 02:10 winter time, later than the above
    second = home.invite(names=["Kim"])
    kim = home.connect(second)[1].person
    home.access.end(second)
    assert [person for person, _ in home.access.known()] == [kim, robin]


def test_who_never_connected_is_forgotten_after_the_visit(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"], days=1)
    robin, kim = home.people(visit)
    home.connect(visit)
    home.access.tidy()
    assert set(home.access.data["people"]) == {robin, kim}
    home.clock.on(days=2)
    assert home.access.tidy() == [visit] and set(home.access.data["people"]) == {robin}


def test_forgotten_after_400_days(home: Home) -> None:
    visit = home.invite(days=1)
    key, grant = home.connect(visit)
    home.clock.on(days=2)
    home.access.tidy()
    home.clock.on(days=400)
    home.access.tidy()
    assert home.access.is_known(key)
    home.clock.on(seconds=1)
    home.access.tidy()
    assert not home.access.is_known(key) and grant.person not in home.access.data["people"]


# ---------------------------------------------------------------------- is there a reason to be seen?


def test_the_door_is_only_open_while_a_code_is_shown_and_a_bit_longer(home: Home) -> None:
    assert not home.access.is_open()
    visit = home.invite()
    assert not home.access.is_open()
    home.access.new_code(visit)
    home.clock.on(minutes=30, seconds=-1)
    assert home.access.is_open()
    home.clock.on(seconds=1)
    assert not home.access.is_open()


@pytest.mark.parametrize("what", ["ended", "room", "dropped", "restart", "over"])
def test_the_door_closes_with_the_reason_for_the_code(home: Home, what: str) -> None:
    home.clock.to(2026, 6, 10, 17, 50)
    visit = home.invite(days=1)
    home.clock.on(days=1)
    person = home.people(visit)[0]
    home.access.new_code(visit)
    assert home.access.is_open()
    {
        "ended": lambda: home.access.end(visit),
        "room": lambda: home.rooms.remove("attic"),
        "dropped": lambda: home.access.drop_phones(visit, person),
        "restart": home.restart,
        "over": lambda: home.clock.on(minutes=10),
    }[what]()
    assert not home.access.is_open()


def test_the_door_is_open_while_a_phone_is_on_its_way_to_the_home_screen(home: Home) -> None:
    _, _, grant, ticket = moving(home)
    home.clock.on(hours=1)
    home.restart()  # a ticket is saved, a code is not
    assert home.access.is_open()
    home.access.use_ticket(ticket)
    assert not home.access.is_open()
    home.access.new_ticket(grant)
    home.clock.on(hours=24)
    assert not home.access.is_open()


def test_nothing_secret_is_ever_saved_in_clear_text(home: Home) -> None:
    visit = home.invite(names=["Robin", "Kim"])
    secrets = [home.access.new_code(visit)[0]]
    key, grant = home.access.connect(secrets[0], home.people(visit)[0])
    ticket = home.access.new_ticket(grant)
    secrets += [key, ticket]
    assert all(secret not in home.saved() for secret in secrets)
    secrets.append(home.access.use_ticket(ticket)[0])
    secrets.append(home.access.new_ticket(grant))
    home.access.drop_phones(visit, grant.person)
    home.access.end(visit)
    assert all(secret not in home.saved() for secret in secrets)


# ---------------------------------------------------------------------- the brake


class Ticking:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_brake_holds_after_so_many_tries_and_lets_go_after_the_pause() -> None:
    time = Ticking()
    brake = Brake(3, 10, 60, time)
    assert [brake.tried("a"), brake.tried("a")] == [False, False] and not brake.holds("a")
    assert brake.tried("a") and brake.holds("a") and not brake.holds("b")
    time.now += 59.9
    assert brake.holds("a")
    time.now += 0.1
    assert not brake.holds("a") and not brake.tried("a")


def test_the_brake_only_counts_what_is_inside_the_window() -> None:
    time = Ticking()
    brake = Brake(3, 10, 60, time)
    for _ in range(20):
        assert not brake.tried("a")
        time.now += 5
    time.now += 100
    brake.tried("a")
    brake.tried("a")
    time.now += 9.9
    assert brake.tried("a")


def test_each_has_a_brake_of_their_own_and_asking_does_not_count() -> None:
    brake = Brake(2, 10, 60, Ticking())
    for _ in range(50):
        assert not brake.holds("a")
    assert not brake.tried("a") and not brake.tried("b")
    assert brake.tried("a") and not brake.holds("b")


def test_the_memory_of_the_brake_is_bounded() -> None:
    brake = Brake(10, 600, 900, Ticking(), remember=50)
    for who in range(10_000):
        brake.tried(str(who))
    assert len(brake._who) == 50
    for _ in range(10_000):
        brake.tried("same")
    assert all(len(times) < 10 for times, _ in brake._who.values())


# ---------------------------------------------------------------------- everything at random, against a simple model


@dataclass
class Person:
    name: str
    last: datetime | None = None
    phones: dict[str, list[str]] = field(default_factory=dict)  # phone -> its keys


@dataclass
class Stay:
    room: str
    first: date
    until: datetime
    people: list[str]
    shared: set[str]


def six_on(first: date, days: int) -> datetime:
    last = first + timedelta(days=days)
    return datetime(last.year, last.month, last.day, 18, tzinfo=BERLIN).astimezone(UTC)


class Model:
    """What docs/guests.md says, written down a second time and as simply as possible. All times in UTC."""

    def __init__(self, clock: Clock, rooms: list[str], shared: list[str]) -> None:
        self.clock, self.rooms, self.shared = clock, rooms, shared
        self.people: dict[str, Person] = {}
        self.visits: dict[str, Stay] = {}
        self.codes: dict[str, tuple[str, datetime]] = {}  # visit -> code, when
        self.tickets: dict[str, tuple[str, str, str, datetime]] = {}  # ticket -> visit, person, phone, when
        self.removed: deque[str] = deque(maxlen=200)

    def runs(self, visit: str) -> bool:
        stay = self.visits.get(visit)
        return stay is not None and stay.room in self.rooms and self.clock.at < stay.until

    def running(self) -> list[str]:
        return [visit for visit in self.visits if self.runs(visit)]

    def guests(self) -> set[str]:
        return {person for visit in self.running() for person in self.visits[visit].people}

    def phone(self, key: str | None) -> tuple[str, str] | None:
        for person, one in self.people.items():
            for phone, keys in one.phones.items():
                if key in keys:
                    return person, phone
        return None

    def grant(self, key: str) -> Grant | str:
        if (found := self.phone(key)) is None:
            return "unknown"
        for visit in self.running():
            if found[0] in self.visits[visit].people:
                return Grant(visit, *found)
        return "resting"

    def code_counts(self, visit: str, code: str) -> bool:
        shown = self.codes.get(visit)
        return (
            shown is not None
            and shown[0] == code
            and self.clock.at - shown[1] < timedelta(minutes=15)
            and self.runs(visit)
        )

    def is_open(self) -> bool:
        shown = any(
            self.clock.at - when < timedelta(minutes=30) and self.runs(v) for v, (_, when) in self.codes.items()
        )
        return shown or any(
            self.clock.at - when < timedelta(hours=24) and self.runs(v) for v, _, _, when in self.tickets.values()
        )

    def end(self, visit: str) -> None:
        if stay := self.visits.pop(visit, None):
            for person in stay.people:
                if (one := self.people.get(person)) and one.phones:
                    one.last = self.clock.at
        self.codes.pop(visit, None)
        self.tickets = {t: one for t, one in self.tickets.items() if one[0] != visit}

    def tidy(self) -> None:
        for visit in [visit for visit in self.visits if not self.runs(visit)]:
            self.end(visit)
        here = {person for stay in self.visits.values() for person in stay.people}
        for person, one in list(self.people.items()):
            long_ago = one.last is not None and self.clock.at - one.last > timedelta(days=400)
            if person not in here and (not one.phones or long_ago):
                del self.people[person]
        self.tickets = {
            t: one
            for t, one in self.tickets.items()
            if self.runs(one[0]) and self.clock.at - one[3] < timedelta(hours=24)
        }


class Chaos:
    """Hosts, guests and time do whatever they like. Every step goes to the code and to the model."""

    NAMES = ("Robin", "robin", "Kim", "Alex")

    def __init__(self, seed: int) -> None:
        self.random = random.Random(seed)
        self.home = Home()
        self.home.clock.at = datetime(2026, 1, 5, 11, 0, tzinfo=UTC)
        self.model = Model(self.home.clock, self.home.rooms, self.home.shared)
        # everything ever given out
        self.keys: list[str] = []
        self.codes: list[tuple[str, str]] = []  # visit, code
        self.tickets: list[str] = []
        self.ever_visits: list[str] = []
        self.ever_people: list[str] = []
        self.seen: Counter[str] = Counter()

    def pick(self, likely: list, ever: list, otherwise: object = "nothing") -> object:
        if likely and self.random.random() < 0.85:
            return self.random.choice(likely)
        return self.random.choice(ever) if ever else otherwise

    def some_shared(self) -> list[str]:
        offered = [*self.home.shared, "cellar"] if self.random.random() < 0.1 else list(self.home.shared)
        return self.random.sample(offered, self.random.randint(0, len(offered)))

    def expect(self, why: str | None, call):
        """Run it. `why` is what the model says: None means yes."""
        try:
            result = call()
        except Refused as no:
            assert no.why == why, f"refused with {no.why}, the model says {why}"
            self.seen[no.why] += 1
            return None
        assert why is None, f"allowed, the model says {why}"
        return result

    # ------------------------------------------------------------------ what can happen

    def invite(self) -> None:
        model, rnd = self.model, self.random
        room = rnd.choice([*ROOMS, *ROOMS, "cellar"])
        days = rnd.choice([1, 1, 2, 3, 6, 0, 7])
        shared = self.some_shared()
        with_phone = [p for p, one in model.people.items() if one.phones]
        back = rnd.sample(with_phone, min(len(with_phone), rnd.choice([0, 0, 1, 2])))
        names = [rnd.choice(self.NAMES) for _ in range(rnd.choice([0, 1, 1, 2, 2]))]
        why = None
        if room not in model.rooms:
            why = "room"
        elif any(model.visits[v].room == room for v in model.running()):
            why = "room_taken"
        elif not 1 <= days <= 6:
            why = "days"
        elif not set(shared) <= set(model.shared):
            why = "shared"
        elif model.guests() & set(back):
            why = "already_here"
        elif not back and not names:
            why = "people"
        visit = self.expect(why, lambda: self.home.access.invite(room, names, days, shared, back))
        if visit is None:
            return
        for old in [v for v, stay in model.visits.items() if stay.room == room]:
            model.end(old)
        people = self.home.people(visit)
        assert people[: len(back)] == back and len(people) == len(back) + len(names)
        for person, name in zip(people[len(back) :], names, strict=True):
            model.people[person] = Person(name)
            self.ever_people.append(person)
        first = self.home.clock().date()
        model.visits[visit] = Stay(room, first, six_on(first, days), list(people), set(shared))
        self.ever_visits.append(visit)

    def change(self) -> None:
        model, rnd = self.model, self.random
        visit = self.pick(model.running(), self.ever_visits)
        days = rnd.choice([None, 1, 2, 3, 6, 9])
        shared = rnd.choice([None, self.some_shared()])
        why = None
        if not model.runs(visit):
            why = "visit"
        elif days is not None and (not 1 <= days <= 6 or six_on(model.visits[visit].first, days) <= model.clock.at):
            why = "days"
        elif shared is not None and not set(shared) <= set(model.shared):
            why = "shared"
        self.expect(why, lambda: self.home.access.change(visit, days, shared))
        if why is None:
            if days is not None:
                model.visits[visit].until = six_on(model.visits[visit].first, days)
            if shared is not None:
                model.visits[visit].shared = set(shared)

    def end(self) -> None:
        visit = self.pick(self.model.running(), self.ever_visits)
        self.home.access.end(visit)
        self.model.end(visit)

    def new_code(self) -> None:
        visit = self.pick(self.model.running(), self.ever_visits)
        why = None if self.model.runs(visit) else "visit"
        result = self.expect(why, lambda: self.home.access.new_code(visit))
        if result:
            self.model.codes[visit] = (result[0], self.model.clock.at)
            self.codes.append((visit, result[0]))

    def connect(self) -> None:
        model, rnd = self.model, self.random
        current = [(v, code) for v, (code, _) in model.codes.items() if model.code_counts(v, code)]
        visit, code = self.pick(current, self.codes, ("nothing", "a" * 43))
        stay = model.visits.get(visit)
        person = self.pick(stay.people if stay else [], self.ever_people)
        # often a phone from an earlier visit, which is what makes moving and coming back happen
        resting = [key for key in self.keys if model.grant(key) == "resting"]
        key = self.pick(resting or self.keys[-30:], self.keys, None) if rnd.random() < 0.6 else None
        old = model.phone(key)
        why, outcome = None, "new phone"
        if not model.code_counts(visit, code):
            why = "code"
        elif old and old[0] in stay.people:
            outcome = "as before"
        elif person not in stay.people:
            why = "person"
        elif (
            old
            and not model.people[person].phones
            and old[0] not in model.guests()
            and model.people[old[0]].name.casefold() == model.people[person].name.casefold()
        ):
            outcome = "old friend"
        elif len(model.people[person].phones) >= 4:
            why = "too_many_phones"
        result = self.expect(why, lambda: self.home.access.connect(code, person, "", key))
        if result is None:
            return
        new, grant = result
        self.seen[outcome] += 1
        if outcome == "as before":
            assert (new, grant) == (key, Grant(visit, *old))
        elif outcome == "old friend":
            assert (new, grant) == (key, Grant(visit, *old))
            stay.people[stay.people.index(person)] = old[0]
            del model.people[person]
        else:
            assert grant.visit == visit and grant.person == person and new not in self.keys
            if old:
                del model.people[old[0]].phones[old[1]]
                self.seen["moved"] += 1
            model.people[person].phones[grant.phone] = [new]
            model.people[person].last = model.clock.at
            self.keys.append(new)

    def new_ticket(self) -> None:
        live = [key for key in self.keys if isinstance(self.model.grant(key), Grant)]
        if not live:
            return
        grant = self.home.access.grant(self.random.choice(live))
        ticket = self.home.access.new_ticket(grant)
        model = self.model
        model.tickets = {t: one for t, one in model.tickets.items() if one[2] != grant.phone}
        model.tickets[ticket] = (grant.visit, grant.person, grant.phone, model.clock.at)
        self.tickets.append(ticket)

    def use_ticket(self) -> None:
        model = self.model
        ticket = self.pick(list(model.tickets), self.tickets, "a" * 43)
        one = model.tickets.pop(ticket, None)
        why = "ticket"
        if one:
            visit, person, phone, when = one
            if (
                model.runs(visit)
                and model.clock.at - when < timedelta(hours=24)
                and phone in model.people.get(person, Person("")).phones
                and person in model.visits[visit].people
            ):
                why = None
        result = self.expect(why, lambda: self.home.access.use_ticket(ticket))
        if result:
            new, grant = result
            assert grant == Grant(visit, person, phone) and new not in self.keys
            keys = model.people[person].phones[phone]
            keys.append(new)
            del keys[:-4]
            self.keys.append(new)
            self.seen["moved to home screen"] += 1

    def drop_phones(self) -> None:
        model = self.model
        visit = self.pick(model.running(), self.ever_visits)
        stay = model.visits.get(visit)
        person = self.pick(stay.people if stay else [], self.ever_people)
        why = "visit" if not model.runs(visit) else None if person in stay.people else "person"
        self.expect(why, lambda: self.home.access.drop_phones(visit, person))
        if why is None:
            model.removed.extend(key for keys in model.people[person].phones.values() for key in keys)
            model.people[person].phones = {}
            model.codes.pop(visit, None)
            model.tickets = {t: one for t, one in model.tickets.items() if one[1] != person}
            self.seen["dropped"] += 1

    def forget(self) -> None:
        person = self.pick(list(self.model.people), self.ever_people)
        why = "already_here" if person in self.model.guests() else None
        self.expect(why, lambda: self.home.access.forget(person))
        if why is None:
            self.model.people.pop(person, None)

    def tidy(self) -> None:
        self.home.access.tidy()
        self.model.tidy()

    def time(self) -> None:
        rnd = self.random
        unit, most = rnd.choices(
            [("seconds", 90), ("minutes", 12), ("hours", 30), ("days", 4), ("days", 420)], [50, 35, 10, 4, 1]
        )[0]
        self.home.clock.on(**{unit: rnd.randint(1, most)})

    def rooms(self) -> None:
        """A room leaves or comes back. The house tidies up whenever the settings change."""
        gone = [room for room in ROOMS if room not in self.home.rooms]
        room = self.random.choice(gone if gone and self.random.random() < 0.8 else ROOMS)
        if room in self.home.rooms:
            self.home.rooms.remove(room)
        else:
            self.home.rooms.append(room)
        self.tidy()

    def offered(self) -> None:
        room = self.random.choice(SHARED)
        if room in self.home.shared:
            self.home.shared.remove(room)
        else:
            self.home.shared.append(room)

    def restart(self) -> None:
        self.home.restart()
        self.model.codes.clear()
        self.model.removed.clear()

    # ------------------------------------------------------------------ what must always be true

    def check(self) -> None:
        access, model = self.home.access, self.model
        for key in self.keys:
            assert why_not(access, key) == model.grant(key)
            assert access.was_removed(key) == (key in model.removed)
        assert access.is_open() == model.is_open()
        running = access.running()
        assert sorted(running) == sorted(model.running())
        rooms = [access.data["visits"][v]["room"] for v in running]
        people = [person for v in running for person in access.data["visits"][v]["people"]]
        assert len(rooms) == len(set(rooms)) and len(people) == len(set(people))
        for visit in running:
            stay = model.visits[visit]
            assert datetime.fromisoformat(access.data["visits"][visit]["until"]) == stay.until
            assert set(access.shared_with(visit)) == (stay.shared & set(model.shared)) - {stay.room}
        for one in access.data["people"].values():
            assert len(one["phones"]) <= 4 and all(len(phone["keys"]) <= 4 for phone in one["phones"].values())


@pytest.mark.parametrize("seed", [2, 6, 25])
def test_whatever_happens_only_the_right_phones_have_rights(seed: int) -> None:
    chaos = Chaos(seed)
    steps = {
        chaos.invite: 9, chaos.change: 5, chaos.end: 4, chaos.new_code: 14, chaos.connect: 30, chaos.new_ticket: 7,
        chaos.use_ticket: 8, chaos.drop_phones: 3, chaos.forget: 2, chaos.tidy: 3, chaos.time: 12, chaos.rooms: 2,
        chaos.offered: 1, chaos.restart: 1,
    }  # fmt: skip
    for number in range(1500):
        step = chaos.random.choices(list(steps), list(steps.values()))[0]
        try:
            step()
            chaos.check()
        except AssertionError as error:
            raise AssertionError(f"seed {seed}, step {number} ({step.__name__}): {error}") from error
        if number % 100 == 99:
            saved = chaos.home.saved()
            assert not [s for s in (*chaos.keys, *chaos.tickets, *(c for _, c in chaos.codes)) if s in saved]
    # it has really been everywhere
    for outcome in ("new phone", "as before", "old friend", "moved", "dropped", "moved to home screen", "code"):
        assert chaos.seen[outcome], (outcome, chaos.seen)
    for no in ("ticket", "already_here", "room_taken", "too_many_phones", "visit", "person", "days", "shared"):
        assert chaos.seen[no], (no, chaos.seen)
