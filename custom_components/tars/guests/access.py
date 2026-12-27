"""Who may do what in which room, and until when. Pure, without Home Assistant. When in doubt, no: a refusal raises.

A code only connects a phone. From then on the phone carries a key of its own. Of codes, keys and tickets only the
SHA-256 value is kept, all of them are 256 bits of chance.
"""

from __future__ import annotations

import hashlib
import secrets
import unicodedata
from collections import OrderedDict, deque
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

type Json = dict[str, Any]

CODE_LASTS = timedelta(minutes=15)
# so long a scan that comes too late still gets an answer. Afterwards the page does not exist for strangers.
CODE_ECHO = timedelta(minutes=15)
TICKET_LASTS = timedelta(hours=24)
# as long as a browser keeps the key at most
KNOWN_FOR = timedelta(days=400)
MOST_DAYS, ENDS_AT = 6, 18
MOST_PEOPLE, MOST_PHONES, MOST_KEYS = 8, 4, 4
LONGEST_NAME = 24
SECRET_LENGTH = 43  # secrets.token_urlsafe(32)
# letters and signs that show nothing, although Unicode does not call them invisible
BLANK = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0, *range(0x180B, 0x1810), *range(0xFE00, 0xFE10)}
# the other variation selectors: a whole hidden text can stand in them
BLANK |= {*range(0xE0100, 0xE01F0)}


class Refused(Exception):
    """No. `why` is for tests, hosts and the debug log, guests never see it."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True, slots=True)
class Grant:
    """This phone, of this person, in this visit, right now."""

    visit: str
    person: str
    phone: str


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _secret() -> str:
    return secrets.token_urlsafe(32)


def _id() -> str:
    return secrets.token_hex(8)


def _looks_right(value: Any) -> bool:
    return isinstance(value, str) and len(value) == SECRET_LENGTH and value.isascii()


def _utc(saved: str) -> datetime:
    """Moments are compared in UTC only. On the clock of the home an hour comes twice in autumn."""
    return datetime.fromisoformat(saved).astimezone(UTC)


def clean_name(value: Any) -> str:
    """A name that can be shown: nothing invisible, not too long, not empty."""
    if not isinstance(value, str):
        raise Refused("name")
    text = "".join(
        c
        for c in unicodedata.normalize("NFC", value[:200])
        if (unicodedata.category(c)[0] != "C" or c in "\t\n") and ord(c) not in BLANK
    )
    text = " ".join(text.split())[:LONGEST_NAME].strip()
    if not any(unicodedata.category(c)[0] in "LNPS" for c in text):  # accents alone are no name
        raise Refused("name")
    return text


def nothing() -> Json:
    return {"people": {}, "visits": {}, "tickets": {}}


class Access:
    """People, phones and visits. `data` is what is saved, and is changed in place.

    `now` has the time zone of the home. `rooms` and `shared` are asked every time: without its room a visit gives no
    rights any more, and the next `tidy` ends it.
    """

    def __init__(
        self,
        data: Json,
        now: Callable[[], datetime],
        rooms: Callable[[], Collection[str]],
        shared: Callable[[], Collection[str]],
    ) -> None:
        self.data = data
        self._now, self._rooms, self._shared = now, rooms, shared
        # only in memory: a restart makes every code worthless. hash -> visit, until
        self._codes: dict[str, tuple[str, datetime]] = {}
        # keys that were just taken away. Those phones get a clear answer.
        self._removed: deque[str] = deque(maxlen=200)

    def _moment(self) -> datetime:
        return self._now().astimezone(UTC)

    # ------------------------------------------------------------------ visits, only for hosts

    def runs(self, visit: str) -> bool:
        known = self.data["visits"].get(visit)
        return known is not None and known["room"] in self._rooms() and self._moment() < _utc(known["until"])

    def running(self) -> list[str]:
        return [visit for visit in self.data["visits"] if self.runs(visit)]

    def visit_in(self, room: str) -> str | None:
        return next((visit for visit in self.running() if self.data["visits"][visit]["room"] == room), None)

    def shared_with(self, visit: str) -> list[str]:
        """The other rooms whose light they may switch right now."""
        known = self.data["visits"][visit]
        return [room for room in known["shared"] if room in self._shared() and room != known["room"]]

    def _visit(self, visit: Any) -> Json:
        if not isinstance(visit, str) or not self.runs(visit):
            raise Refused("visit")
        return self.data["visits"][visit]

    @staticmethod
    def _days(days: Any) -> int:
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MOST_DAYS:
            raise Refused("days")
        return days

    def _share(self, rooms: Any) -> list[str]:
        if not isinstance(rooms, list) or not all(isinstance(room, str) for room in rooms):
            raise Refused("shared")
        if not set(rooms) <= set(self._shared()):
            raise Refused("shared")
        return sorted(set(rooms))

    def _until(self, since: datetime, days: int) -> str:
        # with the clock of the home: a visit over the change to summer time still ends at 18:00
        last = since.astimezone(self._now().tzinfo) + timedelta(days=days)
        return last.replace(hour=ENDS_AT, minute=0, second=0, microsecond=0).isoformat()

    def _guests_now(self) -> set[str]:
        return {person for visit in self.running() for person in self.data["visits"][visit]["people"]}

    def invite(self, room: str, names: list[str], days: int, shared: list[str], known: Iterable[str] = ()) -> str:
        """A new visit. `known` are people from last time: their phones work again at once."""
        if room not in self._rooms():
            raise Refused("room")
        if self.visit_in(room):
            raise Refused("room_taken")
        days, shared = self._days(days), self._share(shared)
        back = list(dict.fromkeys(known))
        if any(person not in self.data["people"] for person in back):
            raise Refused("person")
        if self._guests_now().intersection(back):
            raise Refused("already_here")
        new = [clean_name(name) for name in names]
        if not 1 <= len(back) + len(new) <= MOST_PEOPLE:
            raise Refused("people")
        since, visit = self._now(), _id()
        for old in [other for other, one in self.data["visits"].items() if one["room"] == room]:
            self.end(old)  # over, but not tidied up yet
        people = [*back, *(self._new_person(name) for name in new)]
        self.data["visits"][visit] = {
            "room": room, "people": people, "from": since.isoformat(), "days": days,
            "until": self._until(since, days), "shared": shared,
        }  # fmt: skip
        return visit

    def _new_person(self, name: str) -> str:
        person = _id()
        self.data["people"][person] = {"name": name, "phones": {}, "last": None}
        return person

    def change(self, visit: str, days: int | None = None, shared: list[str] | None = None) -> None:
        known = self._visit(visit)
        until = None
        if days is not None:
            until = self._until(datetime.fromisoformat(known["from"]), self._days(days))
            if _utc(until) <= self._moment():
                raise Refused("days")
        if shared is not None:
            known["shared"] = self._share(shared)
        if until is not None:
            known["days"], known["until"] = days, until

    def end(self, visit: str) -> None:
        """Over, at once: the visit, its codes and its tickets. People and phones are only known from now on."""
        if gone := self.data["visits"].pop(visit, None):
            for person in gone["people"]:
                if (one := self.data["people"].get(person)) and one["phones"]:
                    one["last"] = self._now().isoformat()
        self._forget_codes(visit)
        self.data["tickets"] = {key: one for key, one in self.data["tickets"].items() if one["visit"] != visit}

    def _forget_codes(self, visit: str) -> None:
        self._codes = {key: code for key, code in self._codes.items() if code[0] != visit}

    def tidy(self) -> list[str]:
        """What is over. Nobody's rights depend on this, every question compares with the clock by itself."""
        now = self._moment()
        over = [visit for visit in self.data["visits"] if not self.runs(visit)]
        for visit in over:
            self.end(visit)
        here = {person for one in self.data["visits"].values() for person in one["people"]}
        for person, one in list(self.data["people"].items()):
            long_ago = one["last"] and now - _utc(one["last"]) > KNOWN_FOR
            if person not in here and (not one["phones"] or long_ago):
                del self.data["people"][person]
        self._codes = {key: code for key, code in self._codes.items() if now < code[1] + CODE_ECHO}
        self.data["tickets"] = {key: one for key, one in self.data["tickets"].items() if self._ticket_counts(one)}
        return over

    def drop_phones(self, visit: str, person: str) -> None:
        """Every phone of a person. Codes end with it, or it could come straight back in."""
        if person not in self._visit(visit)["people"]:
            raise Refused("person")
        phones = self.data["people"][person]["phones"]
        self._removed.extend(key for phone in phones.values() for key in phone["keys"])
        self.data["people"][person]["phones"] = {}
        self._forget_codes(visit)
        self.data["tickets"] = {key: one for key, one in self.data["tickets"].items() if one["person"] != person}

    def forget(self, person: str) -> None:
        self.tidy()  # a visit that is over must not keep somebody who no longer exists
        if person in self._guests_now():
            raise Refused("already_here")
        self.data["people"].pop(person, None)

    def known(self) -> list[tuple[str, str]]:
        """People with a phone who are not here right now, the last ones first."""
        here = self._guests_now()
        people = [
            (_utc(one["last"]) if one["last"] else datetime.min.replace(tzinfo=UTC), person, one["name"])
            for person, one in self.data["people"].items()
            if one["phones"] and person not in here
        ]
        return [(person, name) for _, person, name in sorted(people, reverse=True)]

    # ------------------------------------------------------------------ connecting

    def new_code(self, visit: str) -> tuple[str, datetime]:
        """The one before does not count any more."""
        self._visit(visit)
        self._forget_codes(visit)
        code, until = _secret(), self._moment() + CODE_LASTS
        self._codes[_hash(code)] = (visit, until)
        return code, until

    def close(self) -> None:
        """No code counts any more. Phones that are connected stay connected."""
        self._codes.clear()

    def visit_of(self, code: Any) -> str:
        if not _looks_right(code):
            raise Refused("code")
        found = self._codes.get(_hash(code))
        if found is None or self._moment() >= found[1] or not self.runs(found[0]):
            raise Refused("code")
        return found[0]

    def connect(self, code: Any, person: Any, kind: str = "", key: Any = None) -> tuple[str, Grant]:
        """Connect a phone as somebody of the visit. `key` is what the phone already has, if it was here before."""
        visit = self.visit_of(code)
        people = self.data["people"]
        guests = self.data["visits"][visit]["people"]
        old = self._phone(key)
        if old and old[0] in guests:
            return key, Grant(visit, *old)
        if not isinstance(person, str) or person not in guests:
            raise Refused("person")
        phones = people[person]["phones"]
        if (
            old
            and not phones
            and old[0] not in self._guests_now()
            and people[old[0]]["name"].casefold() == people[person]["name"].casefold()
        ):
            # the name was typed anew, but the phone is an old friend: the person it belongs to takes the place
            guests[guests.index(person)] = old[0]
            del people[person]
            return key, Grant(visit, *old)
        if len(phones) >= MOST_PHONES:
            raise Refused("too_many_phones")
        if old:  # it belonged to somebody else, so that key ends here, and what it was about to do
            people[old[0]]["phones"].pop(old[1], None)
            self._forget_tickets(old[1])
        new, phone, now = _secret(), _id(), self._now().isoformat()
        phones[phone] = {"keys": [_hash(new)], "kind": kind[:16], "since": now, "home": False, "wifi": False}
        people[person]["last"] = now
        return new, Grant(visit, person, phone)

    # ------------------------------------------------------------------ every single request

    def _phone(self, key: Any) -> tuple[str, str] | None:
        if not _looks_right(key):
            return None
        wanted = _hash(key)
        for person, one in self.data["people"].items():
            for phone, about in one["phones"].items():
                if wanted in about["keys"]:
                    return person, phone
        return None

    def grant(self, key: Any) -> Grant:
        """Does this key count right now? `resting`: known, but no visit at the moment."""
        if (phone := self._phone(key)) is None:
            raise Refused("unknown")
        for visit in self.running():
            if phone[0] in self.data["visits"][visit]["people"]:
                return Grant(visit, *phone)
        raise Refused("resting")

    def phone_of(self, key: Any) -> str | None:
        """Which phone this is, with or without a visit."""
        return phone[1] if (phone := self._phone(key)) else None

    def name_of(self, key: Any) -> str:
        """Whose phone this is. Only for the answer to this very phone."""
        return self.data["people"][phone[0]]["name"] if (phone := self._phone(key)) else ""

    def is_known(self, key: Any) -> bool:
        """A phone that was connected before, with or without a visit."""
        return self._phone(key) is not None

    def was_removed(self, key: Any) -> bool:
        return _looks_right(key) and _hash(key) in self._removed

    def is_open(self) -> bool:
        """Whether there is a reason for strangers to see the page: a code is or was just shown, or a phone is on its
        way to its home screen.
        """
        now = self._moment()
        return any(now < until + CODE_ECHO and self.runs(visit) for visit, until in self._codes.values()) or any(
            self._ticket_counts(ticket) for ticket in self.data["tickets"].values()
        )

    # ------------------------------------------------------------------ to the home screen of an iPhone

    def _ticket_counts(self, ticket: Json) -> bool:
        return self.runs(ticket["visit"]) and self._moment() < _utc(ticket["until"])

    def new_ticket(self, grant: Grant) -> str:
        """The icon on the home screen keeps its own cookies, so the phone needs a second key. One ticket per phone."""
        self._forget_tickets(grant.phone)
        ticket = _secret()
        self.data["tickets"][_hash(ticket)] = {
            "visit": grant.visit, "person": grant.person, "phone": grant.phone,
            "until": (self._moment() + TICKET_LASTS).isoformat(),
        }  # fmt: skip
        return ticket

    def _forget_tickets(self, phone: str) -> None:
        self.data["tickets"] = {key: one for key, one in self.data["tickets"].items() if one["phone"] != phone}

    def use_ticket(self, ticket: Any) -> tuple[str, Grant]:
        """Once. It is gone, whatever the answer is."""
        if not _looks_right(ticket):
            raise Refused("ticket")
        one = self.data["tickets"].pop(_hash(ticket), None)
        if one is None or not self._ticket_counts(one):
            raise Refused("ticket")
        phone = self.data["people"].get(one["person"], {}).get("phones", {}).get(one["phone"])
        if phone is None or one["person"] not in self.data["visits"][one["visit"]]["people"]:
            raise Refused("ticket")
        key = _secret()
        phone["keys"] = [*phone["keys"], _hash(key)][-MOST_KEYS:]
        phone["home"] = True
        return key, Grant(one["visit"], one["person"], one["phone"])


class Brake:
    """After `count` tries within `window` seconds, nothing for `pause` seconds. For each of them on their own."""

    def __init__(
        self, count: int, window: float, pause: float, clock: Callable[[], float], remember: int = 2000
    ) -> None:
        self._count, self._window, self._pause, self._clock, self._most = count, window, pause, clock, remember
        self._who: OrderedDict[str, tuple[list[float], float]] = OrderedDict()

    def holds(self, who: str) -> bool:
        return self._clock() < self._who.get(who, ([], 0.0))[1]

    def tried(self, who: str) -> bool:
        """Count one. True: from now on it holds."""
        now = self._clock()
        times, until = self._who.pop(who, ([], 0.0))
        times = [*(time for time in times if now - time < self._window), now]
        if len(times) >= self._count:
            times, until = [], now + self._pause
        self._who[who] = (times, until)
        while len(self._who) > self._most:
            # somebody with many addresses must not push out one that has to wait
            free = next((one for one, (_, held) in self._who.items() if held <= now and one != who), None)
            self._who.pop(free if free is not None else next(iter(self._who)))
        return now < until
