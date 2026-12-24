"""Watch over the house, see "Watch over the house" in docs/features.md."""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from house import House, listeners, timers

from custom_components.tars.phones import Phone

BERLIN = ZoneInfo("Europe/Berlin")
PRESSED = "mobile_app_notification_action"
ALL = ("hall", "hall_two", "kitchen_eye", "study_eye", "front_door", "window")
TAGS = ("tars_guard", "tars_guard_seen", "tars_guard_danger")


def at(hour: int, minute: int, second: int = 0) -> datetime:
    """A moment of the day on which the tests begin, at noon."""
    return datetime(2026, 6, 10, hour, minute, second, tzinfo=BERLIN)


class Flat:
    """A hallway with two sensors and a door, a kitchen, a study and a window upstairs, a robot and one phone."""

    def __init__(self, house: House, hass: HomeAssistant, clock: Any) -> None:
        self.house, self.hass, self.clock = house, hass, clock
        # everything that reached the phone, with the state of the guard at that moment
        self.arrived: list[tuple[float, str | None, dict[str, Any]]] = []
        house.sensor("hall", "hallway")
        house.sensor("hall_two", "hallway", "presence")
        house.sensor("kitchen_eye", "kitchen")
        house.sensor("study_eye", "study")
        house.sensor("front_door", "hallway", "door")
        house.sensor("window", "bedroom", "window")
        house.vacuum("robot", "living_room")
        house.lamp("ceiling", "hallway")
        hass.services.async_register("notify", "mobile_app_sam", self._receive)

    async def _receive(self, call: ServiceCall) -> None:
        state = self.state if self.house.tars else None
        self.arrived.append((self.clock.now.timestamp(), state, dict(call.data)))

    async def begin(
        self,
        *sensors: str,
        calm: int = 10,
        robot: bool = True,
        language: str = "en",
        done: bool = True,
        on: bool = True,
    ) -> None:
        self.house.settings["language"] = language
        self.house.settings["messages"]["people"] = {"person.sam": ["danger", "urgent", "normal"]}
        chosen = [self.house.ids[name] for name in sensors or ALL]
        options = {"sensors": chosen, "calm": calm, "robot": robot}
        await self.house.begin(*(["guard"] if on else []), done=done, guard=options)

    # ------------------------------------------------------------------ doing

    async def away(self, on: bool = True) -> None:
        await self.house.mode("away", on)

    async def watch(self, *sensors: str, **options: Any) -> None:
        """Everybody leaves at noon, and a calm ten minutes later the watch begins."""
        await self.begin(*sensors, **options)
        await self.away()
        await self.clock.on(minutes=10, seconds=1)
        assert self.state == "watching"

    async def see(self, name: str, state: str = "on") -> None:
        await self.house.set(name, state)

    async def blip(self, name: str, seconds: float = 5) -> None:
        await self.see(name)
        await self.clock.on(seconds=seconds)
        await self.see(name, "off")

    async def press(self, action: str, user: str | None) -> None:
        self.hass.bus.async_fire(PRESSED, {"action": action}, context=Context(user_id=user))
        await self.hass.async_block_till_done()

    # ------------------------------------------------------------------ looking

    @property
    def guard(self) -> Any:
        return self.house.feature("guard")

    def shown(self, sees: Any = None) -> dict[str, Any] | None:
        return self.guard.shown(sees or (lambda _: True)).get("guard")

    @property
    def state(self) -> str | None:
        return shown["state"] if (shown := self.shown()) else None

    @property
    def seen(self) -> list[dict[str, Any]]:
        return self.shown()["seen"]

    def names(self) -> list[str]:
        return [entry["name"] for entry in self.seen]

    def sent(self, tag: str | None = None) -> list[tuple[str, str]]:
        """Title and text of what reached the phone, the oldest first."""
        return [
            (data["title"], data["message"])
            for _, _, data in self.arrived
            if data["message"] != "clear_notification" and (tag is None or data["data"]["tag"] == tag)
        ]

    def moved(self) -> list[tuple[str, str]]:
        return self.sent("tars_guard_seen")

    def danger(self) -> list[tuple[str, str]]:
        return self.sent("tars_guard_danger")

    def cleared(self) -> set[str]:
        return {data["data"]["tag"] for _, _, data in self.arrived if data["message"] == "clear_notification"}

    def kept(self) -> dict[str, str]:
        """What TARS shows: tag -> level."""
        return {item["tag"]: item["level"] for item in self.house.tars.messages.items}

    def button(self, what: str, tag: str = "tars_guard_seen") -> str:
        data = [data for _, _, data in self.arrived if data["data"]["tag"] == tag and "actions" in data["data"]][-1]
        return next(
            each["action"] for each in data["data"]["actions"] if each["action"].startswith(f"TARS_GUARD_{what}_")
        )


@pytest.fixture
async def flat(house: House, hass: HomeAssistant, clock: Any, monkeypatch: pytest.MonkeyPatch) -> Flat:
    phone = Phone("mobile_app_sam", "ios", "Sam")
    monkeypatch.setattr("custom_components.tars.layers.messages.phones_of", lambda hass, person: [phone])
    return Flat(house, hass, clock)


@pytest.fixture
async def users(hass: HomeAssistant) -> dict[str, str]:
    er.async_get(hass).async_get_or_create("switch", "tars", "away")
    made: dict[str, str] = {}
    # the first one becomes the owner, who may do anything
    for name, groups in (
        ("owner", ["system-admin"]),
        ("admin", ["system-admin"]),
        ("member", ["system-users"]),
        ("reader", ["system-read-only"]),
        ("nothing", []),
    ):
        made[name] = (await hass.auth.async_create_user(name, group_ids=groups)).id
    return made


# ---------------------------------------------------------------------- on and off


@pytest.mark.parametrize("why", ["not started", "switched off", "not away"])
async def test_off(flat: Flat, why: str) -> None:
    await flat.begin(done=why != "not started", on=why != "switched off")
    if why != "not away":
        await flat.away()
    await flat.clock.on(minutes=30)
    await flat.blip("hall")
    await flat.blip("front_door")
    await flat.clock.on(hours=3)
    assert flat.shown() is None
    assert flat.sent() == [] and flat.house.messages() == []
    assert flat.house.tars.status.watched == set()
    assert flat.guard.all_good() is False and flat.guard.empty() is False


async def test_waiting_from_away_and_watching_after_calm(flat: Flat) -> None:
    await flat.begin()
    await flat.away()
    assert flat.shown() == {"state": "waiting", "since": "2026-06-10T12:00:00+02:00", "seen": []}
    await flat.clock.to(at(12, 9, 59))
    assert flat.state == "waiting" and flat.house.messages() == []
    await flat.clock.to(at(12, 10, 1))
    assert flat.state == "watching" and flat.shown()["since"][:19] == "2026-06-10T12:10:00"
    # a quiet note: only in TARS
    assert flat.house.messages() == [("quiet", "TARS: The watch has begun.")]
    assert flat.sent() == []


@pytest.mark.parametrize("name", ["hall", "hall_two", "front_door"])
async def test_leaving_the_house_is_no_alarm(flat: Flat, name: str) -> None:
    await flat.begin()
    await flat.away()
    await flat.clock.to(at(12, 5))
    await flat.blip(name, 60)
    await flat.clock.to(at(12, 15, 59))
    assert flat.state == "waiting"
    await flat.clock.to(at(12, 16, 1))
    assert flat.state == "watching"
    assert flat.sent() == []


async def test_a_sensor_that_is_on_holds_the_watch_back_until_it_is_stuck(flat: Flat) -> None:
    await flat.begin()
    await flat.see("hall")
    await flat.away()
    await flat.clock.to(at(12, 44, 59))
    assert flat.state == "waiting"
    await flat.clock.to(at(12, 45, 1))
    assert flat.state == "watching"


async def test_an_open_window_does_not_hold_the_watch_back_but_is_named(flat: Flat) -> None:
    await flat.see("window")
    await flat.see("kitchen_eye", "unavailable")
    await flat.watch()
    text = "The watch has begun. Open: Window. Not reachable: Kitchen eye."
    assert flat.sent("tars_guard") == [("TARS", text)]
    assert flat.kept() == {"tars_guard": "normal"}


async def test_after_two_hours_without_calm_it_asks_once(flat: Flat) -> None:
    await flat.begin()
    await flat.away()
    for _ in range(40):  # something every five minutes, for more than three hours
        await flat.blip("hall")
        await flat.clock.on(minutes=5)
        if flat.clock.now < at(14, 0):
            assert flat.sent() == []
    assert flat.state == "waiting"
    assert flat.sent() == [
        ("TARS", "Is somebody still there? It has not been calm for 2 hours, so the watch has not begun.")
    ]
    await flat.clock.on(minutes=20)
    assert flat.state == "watching"
    # the question is taken from the phone, the quiet note is only in TARS
    assert flat.cleared() == {"tars_guard"}
    assert flat.house.messages() == [("quiet", "TARS: The watch has begun.")]


# ---------------------------------------------------------------------- what moves


async def test_movement_is_written_down_and_told(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.blip("hall")
    assert flat.moved() == [("Movement: Hallway", "12:11.")]
    assert flat.kept()["tars_guard_seen"] == "urgent"
    [entry] = flat.seen
    assert entry.pop("id")
    assert entry == {
        "device": flat.house.ids["hall"],
        "name": "Hall",
        "room": "hallway",
        "at": "2026-06-10T12:11:00+02:00",
        "until": "2026-06-10T12:11:05+02:00",
    }


async def test_where_it_was_before_and_doors_by_their_name(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.blip("front_door")
    await flat.clock.to(at(12, 12))
    await flat.blip("kitchen_eye")
    await flat.clock.to(at(12, 12, 30))
    await flat.blip("study_eye")
    assert flat.moved() == [
        ("Opened: Front door", "12:11."),
        ("Movement: Kitchen", "12:12. Before: Front door 12:11."),
        ("Movement: Study", "12:12. Before: Kitchen 12:12, Front door 12:11."),
    ]
    assert flat.names() == ["Study eye", "Kitchen eye", "Front door"]
    # only the last 30 minutes
    await flat.clock.to(at(12, 50))
    await flat.blip("hall")
    assert flat.moved()[-1] == ("Movement: Hallway", "12:50.")


async def test_in_german(flat: Flat) -> None:
    await flat.see("window")
    await flat.watch(language="de")
    assert flat.sent() == [("TARS", "Ab jetzt passt TARS auf. Offen: Window.")]
    await flat.clock.to(at(12, 11))
    await flat.blip("front_door")
    await flat.clock.to(at(12, 12))
    await flat.see("hall")
    await flat.clock.on(minutes=2, seconds=1)
    assert flat.sent()[1:] == [
        ("Geöffnet: Front door", "12:11 Uhr."),
        ("Bewegung: Hallway", "12:12 Uhr. Davor: Front door 12:11."),
        ("Jemand ist in eurem Zuhause", "Seit 12:11 Uhr. Zuletzt: Hallway 12:12, Front door 12:11."),
    ]
    data = flat.arrived[-1][2]["data"]
    assert [each["title"] for each in data["actions"]] == ["Ausschalten", "Alles in Ordnung"]


async def test_never_two_messages_within_ten_seconds(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("front_door")
    await flat.clock.on(seconds=3)
    await flat.see("kitchen_eye")
    await flat.clock.on(seconds=3)
    await flat.see("study_eye")
    assert len(flat.moved()) == 1
    await flat.clock.on(seconds=3)
    assert len(flat.moved()) == 1
    await flat.clock.on(seconds=2)
    # the newest, with the others before it
    assert flat.moved()[1:] == [("Movement: Study", "12:11. Before: Kitchen 12:11, Front door 12:11.")]
    times = [moment for moment, _, data in flat.arrived if data["data"]["tag"] == "tars_guard_seen"]
    assert times[1] - times[0] >= 10


async def test_two_sensors_of_one_room_are_told_once(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.see("hall_two")
    await flat.clock.on(seconds=30)
    assert flat.names() == ["Hall two", "Hall"]
    assert len(flat.moved()) == 1


async def test_the_same_again_only_makes_the_entry_longer(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.blip("front_door")
    await flat.clock.to(at(12, 15, 59))
    await flat.blip("front_door", 60)
    [entry] = flat.seen
    assert (entry["at"][11:19], entry["until"][11:19]) == ("12:11:00", "12:16:59")
    assert len(flat.moved()) == 1
    await flat.clock.to(at(12, 22, 30))
    await flat.blip("front_door")
    assert len(flat.seen) == 2 and len(flat.moved()) == 2


async def test_until_moves_when_the_sensor_goes_off_or_is_gone(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("hall")
    await flat.see("kitchen_eye")
    await flat.clock.to(at(12, 18))
    await flat.see("hall", "off")
    await flat.clock.to(at(12, 19))
    await flat.see("kitchen_eye", "unavailable")
    assert [entry["until"][11:16] for entry in flat.seen] == ["12:19", "12:18"]


async def test_gone_and_back_is_no_movement(flat: Flat) -> None:
    await flat.watch()
    for name in ("hall", "front_door"):
        await flat.see(name, "unavailable")
        await flat.clock.on(minutes=1)
        await flat.see(name)
        await flat.see(name, "unknown")
        await flat.see(name)
    await flat.clock.on(minutes=20)
    assert flat.seen == [] and flat.moved() == [] and flat.danger() == []


async def test_the_list_holds_fifty(flat: Flat) -> None:
    await flat.watch()
    for number in range(30):
        await flat.clock.on(minutes=6)
        await flat.blip("front_door")
        await flat.blip("window")
        assert len(flat.seen) == min(2 * number + 2, 50)


# ---------------------------------------------------------------------- somebody stays


async def test_somebody_is_in_your_home_if_it_still_moves_after_two_minutes(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("hall")
    await flat.clock.to(at(12, 12, 59))
    assert flat.danger() == []
    await flat.clock.to(at(12, 13, 1))
    assert flat.danger() == [("Somebody is in your home", "Since 12:11. Last: Hallway 12:11.")]
    assert flat.kept()["tars_guard_danger"] == "danger"
    assert flat.arrived[-1][2]["data"]["push"]["interruption-level"] == "critical"


@pytest.mark.parametrize(("when", "alarm"), [((12, 14), True), ((12, 22, 59), True), ((12, 23, 1), False)])
async def test_or_if_it_moves_again_within_the_next_ten(flat: Flat, when: tuple[int, ...], alarm: bool) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.blip("hall")
    await flat.clock.to(at(*when))
    assert flat.danger() == []
    await flat.blip("kitchen_eye", 1)
    assert bool(flat.danger()) is alarm


async def test_movement_only_within_the_two_minutes_is_no_danger(flat: Flat) -> None:
    await flat.watch()
    await flat.blip("hall")
    await flat.clock.on(seconds=60)
    await flat.blip("kitchen_eye")
    await flat.clock.on(minutes=40)
    assert flat.danger() == []


async def test_a_door_alone_is_no_danger(flat: Flat) -> None:
    await flat.watch()
    await flat.see("front_door")
    await flat.clock.on(minutes=4)
    await flat.blip("window")
    await flat.clock.on(minutes=30)
    assert flat.danger() == []


async def test_a_stuck_sensor_is_not_somebody(flat: Flat) -> None:
    await flat.see("hall")
    await flat.begin()
    await flat.away()
    await flat.clock.on(minutes=46)
    await flat.blip("front_door")
    await flat.clock.on(minutes=20)
    assert flat.danger() == []
    # once it has been off it counts again
    await flat.clock.on(minutes=40)
    await flat.see("hall", "off")
    await flat.see("hall")
    await flat.clock.on(minutes=3)
    assert len(flat.danger()) == 1


async def test_four_updates_a_quarter_of_an_hour_apart_then_quiet(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("hall")
    await flat.clock.to(at(12, 13, 1))
    await flat.see("hall", "off")
    before = len(flat.moved())
    for _ in range(30):  # something every three minutes for an hour and a half
        await flat.clock.on(minutes=3)
        await flat.blip("kitchen_eye")
    updates = [(moment, data) for moment, _, data in flat.arrived if data["data"]["tag"] == "tars_guard_seen"][before:]
    assert len(updates) == 4 and len(flat.danger()) == 1
    assert updates[0][0] == pytest.approx(at(12, 28).timestamp(), abs=1)
    assert all(later[0] - earlier[0] >= 900 for earlier, later in zip(updates, updates[1:], strict=False))
    assert updates[0][1]["title"] == "Movement: Kitchen"
    assert updates[0][1]["data"]["actions"]


async def test_an_update_only_if_something_moved(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(minutes=2, seconds=1)
    await flat.see("hall", "off")
    before = len(flat.moved())
    await flat.clock.on(minutes=25)
    assert len(flat.moved()) == before
    # the quarter of an hour is long over: told at once
    await flat.blip("study_eye")
    assert len(flat.moved()) == before + 1


async def test_somebody_who_keeps_moving_is_told_again(flat: Flat) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("hall")
    await flat.blip("kitchen_eye")
    await flat.clock.on(minutes=2, seconds=1)
    before = len(flat.moved())
    await flat.clock.on(minutes=15)
    assert len(flat.moved()) == before + 1
    # nothing new, somebody is still in the hallway: that is where, and the time is now
    assert flat.moved()[-1] == ("Movement: Hallway", "12:28. Before: Kitchen 12:11.")
    # after 45 minutes it is stuck and says nothing more
    await flat.clock.on(hours=2)
    assert len(flat.moved()) == before + 2


async def test_after_thirty_calm_minutes_a_new_incident_begins(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(minutes=3)
    first = flat.button("OFF", "tars_guard_danger")
    await flat.see("hall", "off")
    await flat.clock.on(minutes=29)
    await flat.see("hall")  # still the same incident
    assert len(flat.danger()) == 1
    await flat.see("hall", "off")
    await flat.clock.on(minutes=31)
    await flat.see("kitchen_eye")
    assert flat.moved()[-1][0] == "Movement: Kitchen"
    await flat.clock.on(minutes=3)
    assert len(flat.danger()) == 2
    assert flat.button("OFF", "tars_guard_danger") != first


# ---------------------------------------------------------------------- what people do


async def test_buttons(flat: Flat, users: dict[str, str]) -> None:
    await flat.watch()
    await flat.blip("hall")
    off, good = flat.button("OFF"), flat.button("GOOD")
    assert off.removeprefix("TARS_GUARD_OFF_") == good.removeprefix("TARS_GUARD_GOOD_")
    assert len(off.removeprefix("TARS_GUARD_OFF_")) == 8
    data = flat.arrived[-1][2]["data"]
    assert [each["title"] for each in data["actions"]] == ["Switch off", "All good"]
    assert all(each["authenticationRequired"] for each in data["actions"])


@pytest.mark.parametrize("who", ["owner", "admin", "member"])
@pytest.mark.parametrize("what", ["OFF", "GOOD"])
async def test_who_may_switch_away_may_answer(flat: Flat, users: dict[str, str], who: str, what: str) -> None:
    await flat.watch()
    await flat.blip("hall")
    await flat.press(flat.button(what), users[who])
    if what == "OFF":
        assert not flat.house.tars.mode.is_on("away") and flat.shown() is None
    else:
        assert flat.state == "waiting" and flat.seen == []
    assert "tars_guard_seen" not in flat.kept() and "tars_guard_seen" in flat.cleared()


@pytest.mark.parametrize("who", ["reader", "nothing", "unknown", None])
async def test_who_may_not_is_ignored(
    flat: Flat, users: dict[str, str], who: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    await flat.watch()
    await flat.blip("hall")
    sent = len(flat.arrived)
    user = users.get(who, "f" * 32) if who else None
    caplog.clear()
    await flat.press(flat.button("OFF"), user)
    await flat.press(flat.button("GOOD"), user)
    assert flat.house.tars.mode.is_on("away") and flat.state == "watching" and len(flat.seen) == 1
    assert len(flat.arrived) == sent
    lines = [record for record in caplog.records if record.name.endswith("features.guard")]
    assert [record.levelno for record in lines] == [logging.WARNING] * 2
    assert not any(flat.button("OFF")[-8:] in record.getMessage() for record in lines)


async def test_only_the_number_of_this_incident_counts(flat: Flat, users: dict[str, str]) -> None:
    await flat.watch()
    await flat.blip("hall")
    old = flat.button("OFF")
    await flat.clock.on(minutes=40)
    await flat.blip("hall")
    for wrong in (old, "TARS_GUARD_OFF_", "TARS_GUARD_OFF_00000000", "TARS_GUARD_", "SOMETHING_ELSE"):
        await flat.press(wrong, users["admin"])
    assert flat.house.tars.mode.is_on("away") and flat.state == "watching"
    # twice: the second time there is nothing left to answer
    good = flat.button("GOOD")
    await flat.press(good, users["admin"])
    since = flat.shown()["since"]
    await flat.clock.on(minutes=1)
    await flat.press(good, users["admin"])
    assert flat.shown()["since"] == since
    await flat.press(flat.button("OFF"), users["admin"])
    assert flat.house.tars.mode.is_on("away")


async def test_switching_away_off_ends_everything(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(minutes=3)
    await flat.away(False)
    assert flat.shown() is None and flat.kept() == {}
    # the quiet note was never on the phone
    assert flat.cleared() == {"tars_guard_seen", "tars_guard_danger"}
    assert flat.house.tars.status.watched == set()
    sent = len(flat.arrived)
    await flat.blip("kitchen_eye")
    await flat.clock.on(hours=1)
    assert len(flat.arrived) == sent
    # the list is kept, though not shown, until the next time
    kept = flat.guard.memory.get("guard")["seen"]
    assert [entry["name"] for entry in kept] == ["Hall"]
    await flat.away()
    assert flat.state == "waiting" and flat.seen == []


async def test_switching_the_feature_off_and_on_keeps_the_list_of_this_time(flat: Flat) -> None:
    await flat.watch()
    await flat.blip("hall")
    flat.house.settings["features"]["guard"] = False
    await flat.house.save()
    assert flat.shown() is None and flat.kept() == {}
    flat.house.settings["features"]["guard"] = True
    await flat.house.save()
    assert flat.state == "waiting" and flat.names() == ["Hall"]


async def test_all_good(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(minutes=3)
    await flat.see("hall", "off")
    assert flat.guard.all_good() is True
    await flat.hass.async_block_till_done()
    assert flat.state == "waiting" and flat.seen == [] and flat.kept() == {}
    assert flat.cleared() == {"tars_guard_seen", "tars_guard_danger"}
    await flat.clock.on(minutes=10, seconds=1)
    assert flat.state == "watching"


async def test_empty_goes_on_watching(flat: Flat) -> None:
    await flat.watch()
    await flat.blip("hall")
    since = flat.shown()["since"]
    assert flat.guard.empty() is True
    await flat.hass.async_block_till_done()
    assert flat.shown() == {"state": "watching", "since": since, "seen": []}
    assert "tars_guard_seen" not in flat.kept() and flat.cleared() == {"tars_guard_seen"}
    await flat.clock.on(seconds=30)
    await flat.blip("hall")
    assert len(flat.moved()) == 2 and flat.names() == ["Hall"]


async def test_emptying_is_no_answer_to_somebody_in_the_home(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    flat.guard.empty()
    await flat.clock.on(minutes=2, seconds=1)
    assert len(flat.danger()) == 1


# ---------------------------------------------------------------------- the robot


@pytest.mark.parametrize("driving", ["cleaning", "returning", "paused"])
async def test_while_the_robot_drives_its_floor_does_not_count(flat: Flat, driving: str) -> None:
    await flat.watch()
    await flat.house.set("robot", driving)
    await flat.blip("hall")
    await flat.blip("kitchen_eye")
    assert flat.seen == []
    await flat.blip("study_eye")  # upstairs
    await flat.blip("front_door")  # doors and windows always
    assert flat.names() == ["Front door", "Study eye"]


@pytest.mark.parametrize("rest", ["docked", "idle", "error"])
async def test_and_three_minutes_after(flat: Flat, rest: str) -> None:
    await flat.watch()
    await flat.house.set("robot", "cleaning")
    await flat.clock.on(minutes=20)
    await flat.house.set("robot", rest)
    await flat.clock.on(minutes=2, seconds=50)
    await flat.blip("hall", 1)
    assert flat.seen == []
    await flat.clock.on(seconds=10)
    await flat.blip("hall", 1)
    assert flat.names() == ["Hall"]


async def test_a_robot_that_drives_for_two_hours_is_stuck(flat: Flat) -> None:
    await flat.watch()
    await flat.house.set("robot", "cleaning")
    await flat.clock.on(minutes=60)
    await flat.house.set("robot", "paused")
    await flat.clock.on(minutes=59)
    await flat.blip("hall")
    assert flat.seen == []
    await flat.clock.on(minutes=2)
    await flat.blip("hall")
    assert flat.names() == ["Hall"]


async def test_a_robot_keeps_the_calm(flat: Flat) -> None:
    await flat.begin()
    await flat.house.set("robot", "cleaning")
    await flat.away()
    await flat.clock.on(minutes=5)
    await flat.blip("hall")
    await flat.clock.on(minutes=5, seconds=10)
    assert flat.state == "watching"


@pytest.mark.parametrize("how", ["no floor", "unavailable", "option off", "never drove"])
async def test_robot_cases(flat: Flat, how: str) -> None:
    if how == "no floor":
        del next(room for room in flat.house.settings["rooms"] if room["id"] == "living_room")["floor"]
    await flat.watch(robot=how != "option off")
    if how == "never drove":
        await flat.house.set("robot", "idle")
    else:
        await flat.house.set("robot", "cleaning")
    if how == "unavailable":
        await flat.house.set("robot", "unavailable")
    await flat.blip("study_eye")
    await flat.blip("hall")
    expected = {"no floor": [], "unavailable": ["Hall", "Study eye"], "option off": ["Hall", "Study eye"]}
    assert flat.names() == expected.get(how, ["Hall", "Study eye"])


async def test_a_docked_robot_after_a_restart_has_not_been_driving(flat: Flat) -> None:
    await flat.watch()
    await flat.house.set("robot", "cleaning")
    await flat.house.restart(flat.house.set("robot", "docked"))
    await flat.blip("hall")
    assert flat.names() == ["Hall"]


async def test_a_restart_while_the_robot_drives_or_has_just_docked(flat: Flat) -> None:
    await flat.watch()
    await flat.house.set("robot", "cleaning")
    await flat.clock.on(minutes=110)
    await flat.house.restart()
    await flat.blip("hall")
    assert flat.seen == []
    await flat.clock.on(minutes=11)  # two hours since it set off, restart or not
    await flat.blip("hall")
    assert flat.names() == ["Hall"]
    await flat.house.set("robot", "cleaning")
    await flat.house.set("robot", "docked")
    await flat.house.set("robot", "cleaning")
    await flat.house.set("robot", "docked")
    await flat.clock.on(minutes=1)
    await flat.house.restart()
    await flat.blip("kitchen_eye")
    assert flat.names() == ["Hall"]


# ---------------------------------------------------------------------- settings, rights, devices


async def test_the_sensors_must_not_fail_while_it_is_on(flat: Flat) -> None:
    watched = None
    await flat.begin("hall", "front_door")
    watched = flat.house.tars.status.watched
    watched.add("binary_sensor.of_somebody_else")
    await flat.away()
    mine = {flat.house.entity("hall"), flat.house.entity("front_door")}
    assert watched == mine | {"binary_sensor.of_somebody_else"}
    await flat.clock.on(minutes=11)
    assert watched >= mine
    await flat.away(False)
    assert watched == {"binary_sensor.of_somebody_else"}
    await flat.away()
    await flat.house.stop()
    assert watched == {"binary_sensor.of_somebody_else"}


async def test_shown_only_what_somebody_may_see(flat: Flat) -> None:
    await flat.watch()
    await flat.blip("hall")
    await flat.blip("kitchen_eye")
    hall = flat.house.entity("hall")
    assert [entry["name"] for entry in flat.shown(lambda entity: entity == hall)["seen"]] == ["Hall"]
    door = flat.house.entity("front_door")
    assert flat.shown(lambda entity: entity == door)["seen"] == []
    assert flat.shown(lambda entity: entity == flat.house.entity("ceiling")) is None


async def test_it_tells_when_what_it_shows_changes(flat: Flat) -> None:
    await flat.begin()
    told: list[Any] = []
    flat.guard.async_listen(lambda: told.append(flat.shown()))
    await flat.away()
    assert told[-1]["state"] == "waiting"
    await flat.clock.on(minutes=11)
    assert told[-1]["state"] == "watching"
    await flat.see("hall")
    assert len(told[-1]["seen"]) == 1
    await flat.clock.on(seconds=30)
    await flat.see("hall", "off")
    assert told[-1]["seen"][0]["until"] != told[-1]["seen"][0]["at"]
    count = len(told)
    flat.guard.async_review()
    flat.guard.async_review()
    assert len(told) == count
    await flat.away(False)
    assert told[-1] is None


@pytest.mark.parametrize("how", ["deselected", "hidden", "removed"])
async def test_a_sensor_that_goes_in_the_middle(flat: Flat, how: str) -> None:
    await flat.begin()
    await flat.see("hall")  # it would hold the watch back
    await flat.away()
    await flat.clock.on(minutes=20)
    assert flat.state == "waiting"
    device, entity = flat.house.ids["hall"], flat.house.entity("hall")
    if how == "deselected":
        flat.house.settings["options"]["guard"]["sensors"].remove(device)
        await flat.house.save()
    elif how == "hidden":
        flat.house.settings["devices"][device]["hidden"] = True
        await flat.house.save()
    else:
        er.async_get(flat.hass).async_remove(entity)
        flat.hass.states.async_remove(entity)
    await flat.clock.on(seconds=2)
    assert flat.state == "watching"
    assert entity not in flat.house.tars.status.watched
    if how != "removed":
        await flat.blip("hall")
        assert flat.seen == [] and flat.moved() == []


async def test_a_sensor_added_in_the_middle_is_watched(flat: Flat) -> None:
    await flat.watch("front_door")
    flat.house.settings["options"]["guard"]["sensors"].append(flat.house.ids["hall"])
    await flat.house.save()
    await flat.clock.on(seconds=1)
    await flat.blip("hall")
    assert flat.names() == ["Hall"]
    assert flat.house.entity("hall") in flat.house.tars.status.watched


async def test_calm_changes_while_waiting(flat: Flat) -> None:
    await flat.begin(calm=60)
    await flat.away()
    await flat.clock.on(minutes=20)
    flat.house.settings["options"]["guard"]["calm"] = 30
    await flat.house.save()
    await flat.clock.to(at(12, 29, 59))
    assert flat.state == "waiting"
    await flat.clock.to(at(12, 30, 1))
    assert flat.state == "watching"


async def test_without_sensors_it_promises_nothing(flat: Flat) -> None:
    await flat.begin()
    flat.house.settings["options"]["guard"]["sensors"] = []
    await flat.house.save()
    await flat.away()
    await flat.clock.on(minutes=20)
    assert flat.shown() is None and flat.house.messages() == []


async def test_it_never_switches_a_lamp(flat: Flat) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(hours=2)
    flat.guard.all_good()
    await flat.away(False)
    assert flat.house.calls == []


# ---------------------------------------------------------------------- restarts


async def test_a_restart_while_waiting_goes_on_where_it_was(flat: Flat) -> None:
    await flat.begin()
    await flat.away()
    await flat.clock.to(at(12, 5))
    await flat.blip("hall")
    await flat.house.restart(flat.clock.on(minutes=2))
    assert flat.state == "waiting"
    await flat.clock.to(at(12, 15))
    assert flat.state == "waiting"
    await flat.clock.to(at(12, 15, 6))
    assert flat.state == "watching"


async def test_the_question_is_not_asked_twice(flat: Flat) -> None:
    await flat.see("hall")
    await flat.begin(calm=240)
    await flat.away()
    await flat.clock.on(hours=2, minutes=1)
    await flat.house.restart()
    await flat.clock.on(hours=1)
    assert len(flat.sent()) == 1


async def test_a_restart_while_watching_stays_watching(flat: Flat) -> None:
    await flat.watch()
    since = flat.shown()["since"]
    await flat.house.restart(flat.see("hall", "unavailable"))
    assert flat.shown() == {"state": "watching", "since": since, "seen": []}
    await flat.see("hall")  # its first state says nothing
    await flat.clock.on(minutes=20)
    assert flat.moved() == [] and flat.danger() == []
    await flat.see("hall", "off")
    await flat.see("hall")
    assert len(flat.moved()) == 1


async def test_what_came_on_during_the_restart_is_not_movement(flat: Flat) -> None:
    await flat.watch()
    await flat.house.restart(flat.see("hall"))
    await flat.clock.on(minutes=20)
    assert flat.seen == [] and flat.sent() == []


@pytest.mark.parametrize("down", [0.5, 5])
async def test_a_restart_in_the_two_minutes_before_danger(flat: Flat, down: float) -> None:
    await flat.watch()
    await flat.clock.to(at(12, 11))
    await flat.see("hall")
    await flat.clock.on(minutes=1)
    await flat.house.restart(flat.clock.on(minutes=down))
    await flat.clock.to(at(12, 17))
    assert len(flat.danger()) == 1
    assert len(flat.moved()) == 1
    await flat.house.restart()
    assert len(flat.danger()) == 1


async def test_a_message_that_waits_survives_a_restart(flat: Flat) -> None:
    await flat.watch()
    await flat.see("front_door")
    await flat.see("kitchen_eye")
    await flat.house.restart(flat.clock.on(minutes=1))
    assert [title for title, _ in flat.moved()] == ["Opened: Front door", "Movement: Kitchen"]


async def test_a_restart_during_the_updates(flat: Flat, users: dict[str, str]) -> None:
    await flat.watch()
    await flat.see("hall")
    await flat.clock.on(minutes=3)
    await flat.see("hall", "off")
    before = len(flat.moved())
    off = flat.button("OFF", "tars_guard_danger")
    for _ in range(30):
        await flat.clock.on(minutes=3)
        await flat.blip("kitchen_eye")
        await flat.house.restart()
    assert len(flat.moved()) == before + 4 and len(flat.danger()) == 1
    await flat.press(off, users["admin"])
    assert not flat.house.tars.mode.is_on("away")


async def test_away_switched_off_and_on_again_around_a_restart(flat: Flat) -> None:
    await flat.watch()
    await flat.blip("hall")
    await flat.house.restart()
    assert flat.names() == ["Hall"]
    await flat.away(False)
    await flat.house.restart()
    await flat.clock.on(minutes=1)
    await flat.away()
    assert flat.state == "waiting" and flat.seen == []


# ---------------------------------------------------------------------- the clocks change


@pytest.fixture
def steady(clock: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Let the clock of the tests count in UTC. In Berlin time it goes wrong in these two nights: `on` adds to the clock
    on the wall, and freezegun forgets which of the two times between two and three it is.
    """
    monkeypatch.setitem(type(clock).to.__globals__, "BERLIN", UTC)


@pytest.mark.parametrize(
    ("start", "moved", "danger"),
    [
        (datetime(2026, 3, 29, 1, 45, tzinfo=BERLIN), "01:59", "03:01"),
        (datetime(2026, 10, 25, 2, 45, tzinfo=BERLIN), "02:59", "02:01"),
    ],
)
async def test_the_nights_the_clocks_change(flat: Flat, steady: None, moved: str, danger: str) -> None:
    await flat.begin()
    begin = flat.clock.now.timestamp()
    await flat.away()
    await flat.clock.on(minutes=9, seconds=59)
    assert flat.state == "waiting"
    await flat.clock.on(seconds=2)
    assert flat.state == "watching"
    await flat.clock.on(minutes=3, seconds=59)
    await flat.see("hall")
    assert flat.moved() == [("Movement: Hallway", f"{moved}.")]
    await flat.clock.on(minutes=2, seconds=1)
    assert flat.danger() == [("Somebody is in your home", f"Since {moved}. Last: Hallway {moved}.")]
    assert flat.arrived[-1][0] - begin == pytest.approx(16 * 60, abs=1)
    assert flat.clock.now.astimezone(BERLIN).strftime("%H:%M") == danger
    await flat.clock.on(minutes=15)
    assert len(flat.moved()) == 2


@pytest.mark.parametrize(
    "start", [datetime(2026, 3, 29, 1, 30, tzinfo=BERLIN), datetime(2026, 10, 25, 1, 30, tzinfo=BERLIN)]
)
async def test_two_hours_are_two_hours_when_the_clocks_change(flat: Flat, steady: None) -> None:
    await flat.see("hall")
    await flat.begin(calm=240)
    begin = flat.clock.now.timestamp()
    await flat.away()
    await flat.clock.on(hours=3)
    [(moment, _, _)] = flat.arrived
    assert moment - begin == pytest.approx(7200, abs=1)


# ---------------------------------------------------------------------- nothing left, and by chance


async def test_nothing_is_left_behind(flat: Flat, hass: HomeAssistant) -> None:
    before = listeners(hass), timers(hass)
    await flat.watch()
    await flat.house.set("robot", "cleaning")
    await flat.see("front_door")
    await flat.see("study_eye")  # a message waits
    await flat.house.stop()
    assert (listeners(hass), timers(hass)) == before


async def test_a_long_random_time(flat: Flat, users: dict[str, str]) -> None:
    chance = random.Random(7)
    await flat.begin(calm=3)
    await flat.away()
    # the robot as docs/features.md sees it: since when it drives, and when it stopped
    since = stopped = None
    buttons: list[str] = []
    checked = 0

    def robot_out() -> bool:
        now, state = flat.clock.now.timestamp(), flat.house.now("robot").state
        if state == "docked":
            return stopped is not None and now - stopped < 180
        return since is not None and now - since < 7200

    for _ in range(800):
        what = chance.choices(
            ("sensor", "time", "robot", "restart", "away", "good", "empty", "button"),
            weights=(45, 36, 5, 4, 4, 2, 2, 2),
        )[0]
        if what == "sensor":
            name = chance.choice(ALL)
            state = chance.choices(("on", "off", "unavailable"), weights=(5, 5, 1))[0]
            rose = flat.house.now(name).state == "off" and state == "on"
            # the study and the bedroom are upstairs, the robot lives downstairs
            hidden = robot_out() and name in ("hall", "hall_two", "kitchen_eye")
            expected = rose and flat.state == "watching" and not hidden
            await flat.see(name, state)
            if expected:
                checked += 1
                await flat.clock.on(seconds=11)
                assert flat.state == "watching"
                device = flat.house.ids[name]
                assert any(entry["device"] == device for entry in flat.seen), name
                number = flat.guard.memory.get("guard")["number"]
                place = {"front_door": "Front door", "window": "Window", "kitchen_eye": "Kitchen", "study_eye": "Study"}
                told = [
                    data
                    for _, _, data in flat.arrived
                    if any(each["action"].endswith(number) for each in data["data"].get("actions", ()))
                ]
                assert any(
                    data["data"]["tag"] == "tars_guard_danger"
                    or place.get(name, "Hallway") in data["title"] + data["message"]
                    for data in told
                ), name
        elif what == "time":
            await flat.clock.on(seconds=chance.choice((1, 5, 30, 90, 200, 400, 900, 2000, 3000)))
        elif what == "robot":
            state = chance.choice(("cleaning", "returning", "paused", "docked", "docked"))
            now = flat.clock.now.timestamp()
            if state == "docked":
                if since is not None and stopped is None:
                    stopped = now
            elif since is None or stopped is not None:
                since, stopped = now, None
            await flat.house.set("robot", state)
        elif what == "restart":
            before = flat.shown()
            await flat.house.restart()
            after = flat.shown()
            # a restart never switches the watch off, and keeps what has moved
            assert (before is None) == (after is None)
            if before and before["state"] == "watching":
                assert after == before
        elif what == "away":
            await flat.away(not flat.house.tars.mode.is_on("away") or chance.random() < 0.3)
        elif what == "good":
            flat.guard.all_good()
        elif what == "empty":
            flat.guard.empty()
        elif buttons:
            await flat.press(chance.choice(buttons[-3:]), users[chance.choice(("admin", "reader"))])
        if flat.house.tars.mode.is_on("away") is False and chance.random() < 0.5:
            await flat.away()
        await flat.hass.async_block_till_done()
        buttons = [
            each["action"] for _, _, data in flat.arrived[-3:] for each in data["data"].get("actions", ())
        ] or buttons

    # never a message while not watching, except the ones about the watch itself while it is on
    dangers: list[str] = []
    for _, state, data in flat.arrived:
        if data["message"] == "clear_notification":
            continue
        tag = data["data"]["tag"]
        assert tag in TAGS
        assert state == "watching" or (tag == "tars_guard" and state == "waiting"), data
        if tag == "tars_guard_danger":
            dangers.append(data["data"]["actions"][0]["action"])
    # never two danger messages in one incident
    assert len(dangers) == len(set(dangers))
    assert flat.house.calls == []
    # the run has been through what it is meant to test
    assert checked > 30 and len(dangers) > 3
