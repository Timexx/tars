"""The scenes of a real test home with its simulated Hue Bridge, and what people make of them: it is there after a restart.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_scenes.py

The tests build on each other.
"""

from __future__ import annotations

import pytest

pytest.importorskip("aiohttp")

from test_demo_home import wait_for
from test_real_moments import MomentHome

SOFA = ("sofa_strip", "reading_lamp", "arc_lamp")


class SceneHome(MomentHome):
    instance = "scenes"

    def room(self, name: str = "living_room") -> dict:
        return next(room for room in self.listen()[0]["rooms"] if room["id"] == name)

    def order(self, name: str = "living_room") -> list[tuple[str, bool]]:
        return [(scene["name"], scene.get("more", False)) for scene in self.room(name)["scenes"]]


@pytest.fixture(scope="module")
def house(tmp_path_factory):
    instance = SceneHome(tmp_path_factory.mktemp("scenes"), "house", "settings.json")
    try:
        instance.set_up()
        yield instance
    finally:
        instance.stop()


def test_each_scene_is_in_one_room_and_in_its_colours(house):
    wait_for(lambda: len(house.room()["scenes"]) == 3, 30)
    scenes = {scene["name"]: scene for scene in house.room()["scenes"]}
    assert set(scenes) == {"Cosy", "Bright", "Evening"}
    # across three rooms: it belongs where most of its lamps are, and says so
    assert {"dining_room", "kitchen"} == set(scenes["Evening"]["also"]) and "also" not in scenes["Cosy"]
    assert house.order("dining_room") == [("Dinner", False)] and house.order("bedroom") == [("Night", False)]
    # the bridge is not paired with TARS here: Home Assistant knows what its scenes look like
    assert any("h" in colour for colour in scenes["Cosy"]["colors"])
    assert all("k" in colour for colour in scenes["Bright"]["colors"])


def test_people_sort_them_and_save_their_light(house):
    ids = {scene["name"]: scene["id"] for scene in house.room()["scenes"]}
    asked = {"type": "tars/home/scenes/sort", "room": "living_room", "top": [ids["Evening"], ids["Cosy"]], "more": [ids["Bright"]]}
    assert house.ask(asked) == [None]
    assert house.order() == [("Evening", False), ("Cosy", False), ("Bright", True)]
    house.call("light.turn_on", {"entity_id": "light.sofa_strip", "rgb_color": [0, 60, 255], "brightness_pct": 50})
    wait_for(lambda: house.lit("sofa_strip"))
    [made] = house.ask({"type": "tars/home/scenes/save", "room": "living_room", "name": "Ours"})
    wait_for(lambda: len(house.order()) == 4)
    assert house.order() == [("Evening", False), ("Cosy", False), ("Ours", False), ("Bright", True)]
    saved = next(scene for scene in house.room()["scenes"] if scene["name"] == "Ours")
    assert saved["own"] == made["scene"] and saved["id"].startswith("scene.tars_")
    assert any(210 <= colour.get("h", 0) <= 250 for colour in saved["colors"])


def test_all_of_it_is_there_after_a_restart(house):
    before = house.room()["scenes"]
    house.stop()
    house.start()
    wait_for(lambda: len(house.room()["scenes"]) == 4, 60)
    wait_for(lambda: house.room()["scenes"] == before, 30)
    # and the saved one still does what it says
    house.call("light.turn_off", {"entity_id": "all"})
    wait_for(lambda: not house.lit("sofa_strip"))
    house.call("scene.turn_on", {"entity_id": next(scene["id"] for scene in before if scene["name"] == "Ours")})
    wait_for(lambda: house.lit("sofa_strip"))


def test_the_night_begins_when_somebody_says_so(house):
    phase = lambda: house.state("sensor.tars_day_phase")["state"]  # noqa: E731
    day = house.listen()[0]["day"]
    now, button = phase(), {"night": "button.tars_night_now", "up": "button.tars_up_now"}
    assert day.get("may") in (None, *button)
    if day.get("may") is None:
        pytest.skip("at this hour nothing can begin early")
    house.call("button.press", {"entity_id": button[day["may"]]})
    wait_for(lambda: house.listen()[0]["day"].get("turned") == day["may"])
    assert phase() != now
    house.call("tars.day", {"to": "plan"})
    wait_for(lambda: phase() == now and "turned" not in house.listen()[0]["day"])
