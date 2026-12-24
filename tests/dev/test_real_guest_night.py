"""A night of guests in a real test home, with a clock that really runs: what tests/tars plays in no time takes minutes here.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_guest_night.py

Two visits at the same time, so that nobody waits twice. Robin's light goes off by itself, and wakes them a little later.
Kim sleeps next to the living room, without a door. The home is told to be in a zone where it is night right now. About
four minutes. The tests build on each other.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("aiohttp")
pytest.importorskip("yaml")

from test_demo_home import wait_for
from test_real_guests import GuestHome, Phone

ROBINS, KIMS, OPEN = "study", "bedroom", "living_room"


class NightHome(GuestHome):
    instance = "night"

    def choose(self, settings: dict) -> None:
        ahead = (22 - datetime.now(UTC).hour + 11) % 24 - 11
        # the names of these zones count the other way round
        assert self.ask({"type": "config/core/update", "time_zone": f"Etc/GMT{-ahead:+d}"}) == [None]
        self.ahead = timedelta(hours=ahead)
        settings["features"]["motion"] = True
        settings["house"]["modes"]["guests"] = True
        settings["options"]["guests"] |= {"rooms": [ROBINS, KIMS], "shared": [], "open": {KIMS: [OPEN]}}
        settings["options"]["motion"] = {"rooms": [ROBINS, OPEN, "landing"], "minutes": 1, "without": [], "dark": [ROBINS, "landing"]}
        # for tonight the study has a motion sensor and a blind
        for device in ("hallway_motion", "bedroom_blind"):
            settings["devices"][self.real[device]]["room"] = ROBINS

    def clock(self, minutes: int) -> str:
        """So many full minutes from now, as the clock on the wall shows it there."""
        return (datetime.now(UTC) + self.ahead + timedelta(minutes=minutes)).strftime("%H:%M")

    def sees(self, sensor: str, on: bool) -> None:
        kind = "occupied" if sensor == "living_presence" else "motion"
        self.call("demo_home.set", {"device": sensor, kind: on})

    def visit_of(self, name: str, room: str) -> Phone:
        made = self.guests("invite", room=room, days=2, names=[name], known=[], shared=[])
        code = self.guests("code", visit=made["visit"])["url"].partition("#c=")[2]
        phone = Phone(self)
        [person] = phone.post("connect", {"code": code, "language": "en"})[1]["people"]
        assert phone.post("connect", {"code": code, "person": person["id"]})[0] == 200
        return phone

    def levels(self, room: str) -> dict[str, int]:
        """Brightness in percent of every lamp that is on."""
        lit = {lamp: self.state(lamp)["attributes"].get("brightness") or 255 for lamp in self.burning(room)}
        return {lamp.removeprefix("light."): round(level / 2.55) for lamp, level in lit.items()}


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    instance = NightHome(tmp_path_factory.mktemp("night"))
    try:
        yield instance
    finally:
        instance.stop()


def test_motion_lights_a_room_only_while_it_is_nobodys(home):
    home.sees("living_presence", False)
    for room in (ROBINS, OPEN, KIMS):
        home.call("light.turn_off", {"entity_id": home.lamps(room)})
    home.call("tars.release")
    wait_for(lambda: not home.burning(ROBINS) and not home.burning(OPEN))
    time.sleep(3)  # what was just used by hand is left alone for two seconds
    home.call("tars.release")
    home.sees("hallway_motion", True)
    wait_for(lambda: home.burning(ROBINS))
    home.sees("hallway_motion", False)
    home.call("light.turn_off", {"entity_id": home.lamps(ROBINS)})
    wait_for(lambda: not home.burning(ROBINS))

    home.robin, home.kim = home.visit_of("Robin", ROBINS), home.visit_of("Kim", KIMS)
    assert home.state("switch.tars_guests")["state"] == "on"
    time.sleep(3)
    home.call("tars.release")
    home.sees("hallway_motion", True)
    home.sees("landing_motion", True)
    wait_for(lambda: home.burning("landing"))  # motion works, only not there
    time.sleep(2)
    assert not home.burning(ROBINS)


def test_what_they_set(home):
    """Kim goes to bed now. Robin's light goes off at the next minute, and they want to be awake two minutes later."""
    home.call("cover.open_cover", {"entity_id": "cover.bedroom_blind"})
    if datetime.now(UTC).second > 50:
        time.sleep(11)
    assert home.kim.do("scene", "cosy") == home.robin.do("scene", "cosy") == 200
    wait_for(lambda: home.burning(KIMS) and home.burning(ROBINS))
    home.call("light.turn_on", {"entity_id": home.lamps(OPEN)[0], "brightness_pct": 60})
    assert home.robin.do("off", {"on": True, "at": home.clock(1), "once": True}) == 200
    assert home.robin.do("wake", {"on": True, "at": home.clock(3), "once": True, "kind": "bright"}) == 200
    home.due = time.monotonic() + 60 - datetime.now(UTC).second
    assert home.kim.do("light", False) == 200
    state = home.kim.post("state")[1]
    assert state["rest"] in ("waits", "on") and not state["light"]["on"]


def test_the_light_goes_off_by_itself_and_the_blind_with_it(home):
    assert home.levels(ROBINS)
    time.sleep(max(0.0, home.due - time.monotonic() - 2))
    assert home.burning(ROBINS), "it went off too early"
    wait_for(lambda: home.state("cover.bedroom_blind")["state"] in ("closing", "closed"), 6)
    wait_for(lambda: not home.robin.post("state")[1]["off"]["on"], 5)


def test_the_waking_light_begins_low_and_gets_brighter(home):
    state = wait_for(lambda: (now := home.robin.post("state")[1])["rising"] and now, 75)
    assert state["wake"]["on"] and state["waking_until"]
    time.sleep(3)
    home.first = home.levels(ROBINS)
    assert home.first and max(home.first.values()) < 40, home.first


def test_next_door_it_gets_dark_and_motion_only_gives_a_night_light(home):
    """Two minutes after the last motion there."""
    wait_for(lambda: home.kim.post("state")[1]["rest"] == "on", 125)
    wait_for(lambda: not home.burning(OPEN), 6)
    home.sees("living_presence", True)
    wait_for(lambda: home.burning(OPEN))
    time.sleep(2)
    levels = home.levels(OPEN)
    assert 1 <= len(levels) <= 2 and max(levels.values()) <= 6, levels


def test_a_restart_of_tars_in_the_middle_forgets_nothing(home):
    """Only of TARS: with Home Assistant the simulated bridge would start anew too, and with it every lamp."""
    [entry] = [one for one in home.request("/api/config/config_entries/entry") if one["domain"] == "tars"]
    home.request(f"/api/config/config_entries/entry/{entry['entry_id']}/reload", {})
    assert home.robin.post("state")[1]["me"] == "Robin" and home.kim.post("state")[1]["rest"] == "on"


def test_at_the_time_it_is_brightest_and_the_blind_is_up(home):
    time.sleep(max(0.0, home.due + 120 - time.monotonic()))
    state = wait_for(lambda: (now := home.robin.post("state")[1])["waking"] and not now["rising"] and now, 15)
    assert state["waking_until"] and state["light"]["on"]
    wait_for(lambda: home.state("cover.bedroom_blind")["state"] in ("opening", "open"), 5)
    wait_for(lambda: len(home.levels(ROBINS)) == 2, 15)
    time.sleep(1)
    assert home.levels(ROBINS)["study_ceiling"] <= 37


def test_ten_more_minutes_and_getting_up(home):
    assert home.robin.do("waking", "later") == 200
    state = home.robin.post("state")[1]
    assert state["wake"]["again"] and not state["waking"]
    assert home.robin.do("light", True) == 200  # light by a person: awake
    state = home.robin.post("state")[1]
    assert not state["waking"] and state["wake"]["again"] is None and state["light"]["on"]


def test_the_night_light_goes_off_and_the_rest_ends_with_real_light(home):
    assert home.burning(OPEN)
    home.sees("living_presence", False)
    assert home.kim.do("scene", "bright") == 200
    assert home.kim.post("state")[1]["rest"] == "off"
    wait_for(lambda: not home.burning(OPEN), 75)


def test_the_log_is_quiet(home):
    log = home.log()
    assert "Robin" not in log and "Kim" not in log
    assert not [line for line in log.splitlines() if " ERROR " in line and "tars" in line.lower()]
