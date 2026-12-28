"""Cameras: when they film, and which. docs/cameras.md, "When it films"."""

from __future__ import annotations

import pytest
from camera_home import Cameras, FakeEye, FakeRecorder, cameras, flat, people, watch  # noqa: F401, a fixture
from homeassistant.helpers import entity_registry as er
from house import House

from custom_components.tars.cameras.who import Refused


async def test_a_photo_at_once_and_a_video_a_moment_later(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    assert cameras.eye("hall_camera").watched
    await cameras.move()
    report = cameras.report
    assert (report["what"], report["place"], report["why"]) == ("motion", "Hallway", "watch")
    assert cameras.take["photos"] and cameras.take["state"] == "waiting"
    await cameras.done(clock, 26)
    assert cameras.take["state"] == "there"
    assert sorted(cameras.files().values()) == [b"film 1 ", b"photo 1"]


@pytest.mark.parametrize("why", ["not started", "switched off", "no camera chosen"])
async def test_off(house: House, cameras: Cameras, clock, why: str) -> None:
    sensor, camera = house.sensor("hall_motion", "hallway"), house.camera("hall_camera", "hallway")
    chosen = [] if why == "no camera chosen" else [{"id": camera, "rooms": []}]
    features = ("guard",) if why == "switched off" else ("guard", "camera")
    await house.begin(*features, done=why != "not started", guard={"sensors": [sensor]}, camera={"cameras": chosen})
    await people(house, alex="not_home")
    await house.mode("away")
    await clock.on(minutes=30)
    await house.set("hall_motion", "on")
    await clock.on(hours=2)
    await cameras.quiet()
    assert cameras.feature.films() is None
    assert cameras.reports == [] and cameras.loaded == [] and FakeEye.made == []
    assert not [name for name in cameras.files()]
    if why != "no camera chosen":
        with pytest.raises(Refused, match="off"):
            cameras.feature.record("Front door")


async def test_nobody_at_home_is_nothing_without_the_setting(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras, watch=False, empty=False)
    await people(house, alex="not_home")
    await house.mode("away")
    await clock.on(minutes=30)
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched
    await cameras.move()
    assert cameras.reports == []


async def test_without_the_watch_setting_only_an_empty_home_counts(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras, watch=False)
    await house.mode("away")
    await clock.on(minutes=30)
    # nobody knows whether anybody is at home: there is no person
    assert cameras.feature.films() is None
    await people(house, alex="not_home")
    await clock.on(seconds=1)
    assert cameras.feature.films() == "empty"


# ------------------------------------------------------------------ an empty home


async def test_empty_after_ten_minutes(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="home", sam="home")
    await clock.on(minutes=1)
    await people(house, alex="not_home")
    await clock.on(minutes=30)
    assert cameras.feature.films() is None
    await people(house, sam="Work")
    await clock.on(seconds=599)
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched
    await cameras.move()
    assert cameras.reports == []
    await clock.on(seconds=2)
    assert cameras.feature.films() == "empty" and cameras.eye("hall_camera").watched
    await cameras.move()
    assert cameras.report["why"] == "empty"


@pytest.mark.parametrize("state", ["unknown", "unavailable", "home"])
async def test_one_who_may_be_there_is_there(house: House, cameras: Cameras, clock, state: str) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home", sam=state)
    await clock.on(hours=2)
    assert cameras.feature.films() is None
    await cameras.move()
    assert cameras.reports == []


async def test_nobody_known_for_a_moment_does_not_start_the_ten_minutes_anew(
    house: House, cameras: Cameras, clock
) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home", sam="not_home")
    await clock.on(minutes=6)
    await people(house, sam="unavailable")
    await clock.on(minutes=1)
    await people(house, sam="Work")
    await clock.on(minutes=2)
    assert cameras.feature.films() is None
    await clock.on(minutes=2)
    assert cameras.feature.films() == "empty"
    # from one place to another, away from home
    await people(house, alex="Gym")
    assert cameras.feature.films() == "empty" and cameras.eye("hall_camera").watched


@pytest.mark.parametrize("moment", ["unknown", "unavailable"])
async def test_a_restart_goes_on_with_the_same_ten_minutes(house: House, cameras: Cameras, clock, moment: str) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=8)

    async def between() -> None:
        await people(house, alex=moment)
        await clock.on(minutes=1)

    await house.restart(between())
    await cameras.ready()
    assert cameras.feature.films() is None
    await people(house, alex="not_home")
    await clock.on(seconds=61)
    assert cameras.feature.films() == "empty"


async def test_who_came_home_during_a_restart_counts(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=20)
    assert cameras.feature.films() == "empty"
    await house.restart(people(house, alex="home"))
    await cameras.ready()
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched


async def test_somebody_new_who_is_at_home(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await people(house, sam="home")
    assert cameras.feature.films() is None
    house.hass.states.async_remove("person.sam")
    await house.hass.async_block_till_done()
    assert cameras.feature.films() is None
    await clock.on(minutes=11)
    assert cameras.feature.films() == "empty"
    house.hass.states.async_remove("person.alex")
    await house.hass.async_block_till_done()
    # nobody left at all: never empty
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched


async def test_away_with_nobody_at_home_films_at_once(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="home")
    await house.mode("away")
    assert cameras.feature.films() is None
    await people(house, alex="not_home")
    assert cameras.feature.films() == "empty" and cameras.eye("hall_camera").watched
    await cameras.move()
    assert cameras.report["why"] == "empty"
    await house.set("hall_motion", "off")
    await clock.on(minutes=11)
    assert cameras.feature.films() == "watch" and cameras.eye("hall_camera").watched


async def test_away_switched_on_while_the_home_is_already_empty(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=2)
    await house.mode("away")
    assert cameras.feature.films() == "empty"
    await house.mode("away", False)
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched
    await clock.on(minutes=9)
    assert cameras.feature.films() == "empty"


async def test_somebody_comes_home_during_a_recording(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await cameras.move()
    await clock.on(seconds=5)
    await people(house, alex="home")
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched
    await cameras.move("kitchen_motion")
    # what was begun is finished, nothing new begins
    await cameras.done(clock)
    assert [report["place"] for report in cameras.reports] == ["Hallway"]
    assert cameras.take["state"] == "there" and cameras.take["video"]


async def test_not_while_guests_mode_is_on(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await house.mode("guests")
    assert cameras.feature.films() is None and not cameras.eye("hall_camera").watched
    await cameras.move()
    assert cameras.reports == []
    await house.mode("guests", False)
    assert cameras.feature.films() == "empty" and cameras.eye("hall_camera").watched


# ------------------------------------------------------------------ sensors


@pytest.mark.parametrize("before", ["unavailable", "unknown"])
async def test_a_sensor_that_comes_back_has_seen_nothing(house: House, cameras: Cameras, clock, before: str) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    for name in ("hall_motion", "front_door"):
        await house.set(name, before)
        await house.set(name, "on")
        await house.set(name, before)
        await house.set(name, "on")
    await cameras.quiet()
    assert cameras.reports == []


async def test_a_sensor_that_is_on_for_hours_is_one_report(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock)
    for _ in range(4):
        await clock.on(hours=1)
        await house.set("hall_motion", "on", battery=50)
    await house.set("hall_motion", "off")
    await cameras.quiet()
    assert cameras.report["takes"][0]["state"] == "there"
    assert len(cameras.eye("hall_camera").lengths) == 1


async def test_while_the_robot_is_out_on_this_floor(house: House, cameras: Cameras, clock) -> None:
    house.vacuum("robot", "kitchen")
    house.sensor("study_motion", "study")
    await flat(house, cameras)
    house.settings["options"]["guard"]["sensors"].append(house.ids["study_motion"])
    await house.save()
    await watch(house, cameras, clock)
    await house.set("robot", "cleaning")
    await cameras.move("hall_motion")
    assert cameras.reports == []
    # upstairs and doors count
    await cameras.move("study_motion")
    await cameras.move("front_door")
    assert [report["place"] for report in cameras.reports] == ["Front door", "Study"]
    await house.set("robot", "docked")
    await clock.on(minutes=4)
    await cameras.move("hall_motion")
    assert cameras.reports[0]["place"] == "Hallway"


async def test_the_list_of_the_guard_also_while_the_guard_is_off(house: House, cameras: Cameras, clock) -> None:
    sensor, other = house.sensor("hall_motion", "hallway"), house.sensor("hall_two", "hallway")
    camera = house.camera("hall_camera", "hallway")
    await house.begin("camera", guard={"sensors": [sensor]}, camera={"cameras": [{"id": camera, "rooms": []}]})
    await cameras.ready()
    assert other
    await people(house, alex="not_home")
    await clock.on(minutes=11)
    await cameras.move("hall_two")
    assert cameras.reports == []
    await cameras.move("hall_motion")
    assert cameras.report["why"] == "empty"


# ------------------------------------------------------------------ which camera


async def three(house: House, cameras: Cameras, clock) -> None:
    """One for everything, one for the kitchen, and one without a room that films what moves in the hallway."""
    sensors = [
        house.sensor("hall_motion", "hallway"),
        house.sensor("kitchen_motion", "kitchen"),
        house.sensor("living_motion", "living_room"),
    ]
    chosen = [
        {"id": house.camera("hall_camera", "hallway"), "rooms": []},
        {"id": house.camera("kitchen_camera", "kitchen"), "rooms": ["kitchen"]},
        {"id": house.camera("loose_camera", None), "rooms": ["hallway"]},
    ]
    await house.begin("guard", "camera", guard={"sensors": sensors}, camera={"cameras": chosen})
    await cameras.ready()
    await watch(house, cameras, clock)


def filming(cameras: Cameras) -> dict[str, list[str]]:
    return {report["place"]: sorted(take["name"] for take in report["takes"]) for report in cameras.reports}


async def test_which_camera_films(house: House, cameras: Cameras, clock) -> None:
    await three(house, cameras, clock)
    for name in ("hall_motion", "kitchen_motion", "living_motion"):
        await cameras.move(name)
    assert filming(cameras) == {
        "Hallway": ["Hall camera", "Loose camera"],
        "Kitchen": ["Hall camera", "Kitchen camera"],
        "Living room": ["Hall camera"],
    }


async def test_a_report_no_camera_belongs_to_is_still_a_line(house: House, cameras: Cameras, clock) -> None:
    await three(house, cameras, clock)
    chosen = house.settings["options"]["camera"]["cameras"]
    house.settings["options"]["camera"]["cameras"] = [chosen[1]]
    await house.save()
    await cameras.move("living_motion")
    assert cameras.report["takes"] == [] and cameras.report["place"] == "Living room"
    await cameras.done(clock)
    assert cameras.files() == {}


@pytest.mark.parametrize("how", ["hidden", "removed"])
async def test_a_camera_that_is_hidden_or_gone(house: House, cameras: Cameras, clock, how: str) -> None:
    await three(house, cameras, clock)
    eye = cameras.eye("hall_camera")
    if how == "hidden":
        house.settings["devices"][house.ids["hall_camera"]]["hidden"] = True
        await house.save()
    else:
        entity_id = house.entity("hall_camera")
        er.async_get(house.hass).async_remove(entity_id)
        house.hass.states.async_remove(entity_id)
        await clock.on(seconds=3)
    await cameras.quiet()
    assert eye.stopped
    await cameras.move("living_motion")
    assert cameras.report["takes"] == []


async def test_a_camera_taken_away_while_it_films(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    await clock.on(seconds=5)
    eye = cameras.eye("hall_camera")
    house.settings["options"]["camera"]["cameras"] = []
    await house.save()
    await cameras.quiet()
    assert eye.stopped
    # what it had filmed until then stays, and the movement that goes on is only a line
    assert cameras.take["state"] == "there" and cameras.take["video"]
    await cameras.move()
    await cameras.done(clock)
    assert len(eye.lengths) == 1 and cameras.take["state"] == "there"


async def test_a_camera_chosen_while_another_films(house: House, cameras: Cameras, clock) -> None:
    await three(house, cameras, clock)
    chosen = house.settings["options"]["camera"]["cameras"]
    house.settings["options"]["camera"]["cameras"] = [chosen[0]]
    await house.save()
    await cameras.move("hall_motion")
    await clock.on(seconds=5)
    house.settings["options"]["camera"]["cameras"] = chosen
    await house.save()
    await cameras.quiet()
    await cameras.move("hall_motion")
    await cameras.done(clock)
    assert [take["state"] for take in cameras.report["takes"]] == ["there", "there"]


# ------------------------------------------------------------------ never running without a reason


@pytest.mark.parametrize("why", ["battery", "cloud"])
async def test_a_camera_that_saves_is_never_watched(house: House, cameras: Cameras, clock, why: str) -> None:
    FakeEye.battery.add("camera.hall_camera")
    await flat(house, cameras)
    await watch(house, cameras, clock)
    assert why and not cameras.eye("hall_camera").watched
    await cameras.move()
    await cameras.done(clock)
    assert cameras.take["video"]


@pytest.mark.parametrize("end", ["away is over", "guests", "the guard is off", "the cameras are off"])
async def test_the_stream_stops_when_the_reason_ends(house: House, cameras: Cameras, clock, end: str) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    eye = cameras.eye("hall_camera")
    assert eye.watched
    if end == "away is over":
        await house.mode("away", False)
    elif end == "guests":
        await people(house, alex="home")
        await house.mode("away", False)
        await house.mode("guests")
    else:
        house.settings["features"]["guard" if end == "the guard is off" else "camera"] = False
        await house.save()
        await clock.on(seconds=1)
    await cameras.quiet()
    assert not eye.watched


async def test_an_automation_films_without_any_reason_and_on_its_own(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    assert cameras.feature.films() is None
    first = cameras.feature.record("Front door")
    await clock.on(seconds=5)
    second = cameras.feature.record("Front door")
    assert first != second
    assert [(report["why"], report["entity"], report["place"]) for report in cameras.reports] == [
        ("asked", "", "Front door")
    ] * 2
    await cameras.done(clock)
    assert [report["takes"][0]["state"] for report in cameras.reports] == ["there", "there"]
    assert not cameras.eye("hall_camera").watched


@pytest.mark.parametrize(("language", "place"), [("en", "Test recording"), ("de", "Probeaufnahme")])
async def test_trying_it_out(house: House, cameras: Cameras, clock, language: str, place: str) -> None:
    house.settings["language"] = language
    await flat(house, cameras)
    report = cameras.feature.test()
    assert (cameras.report["id"], cameras.report["why"], cameras.report["place"]) == (report, "test", place)
    await cameras.done(clock)
    await cameras.feature.async_delete([report])
    assert cameras.reports == [] and cameras.files() == {}


# ------------------------------------------------------------------ what becomes of it


async def test_the_recorder_replaces_it(house: House, cameras: Cameras, clock) -> None:
    recorder = cameras.recorders["camera.hall_camera"] = FakeRecorder()
    await flat(house, cameras, platform="unifiprotect")
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock, 26)
    assert cameras.take["state"] == "waiting" and cameras.take["source"] == "own"
    await clock.on(seconds=25)
    await cameras.until(lambda: cameras.take["state"] == "there")
    assert cameras.take["source"] == "recorder" and b"recorder " in cameras.files().values()
    assert [round(end - start) for start, end in recorder.asked] == [35]


async def test_a_video_whose_sound_stays_in_is_gone_and_people_hear_why(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    FakeEye.broken["sound"] = "sound"
    await cameras.move()
    take = cameras.take
    await cameras.done(clock, 26)
    assert (take["state"], take["video"], take["lost"]) == ("there", 0, "sound")
    assert list(cameras.files().values()) == [b"photo 1"]
    assert cameras.feature.losing == [cameras.feature.view()[0]["name"]]

    # the next one works again: nothing to warn of any more, and the old report still says it
    FakeEye.broken.clear()
    await clock.on(minutes=6)
    await cameras.move()
    await cameras.done(clock, 26)
    assert cameras.reports[0]["takes"][0]["video"]
    assert cameras.feature.losing == [] and take["lost"] == "sound"


async def test_cameras_with_the_same_name_can_be_told_apart(house: House, cameras: Cameras) -> None:
    """Many are just called "Camera", and in the dialog and in an export the room does not stand beside it."""
    rooms = {"hall": "hallway", "kitchen": "kitchen", "oven": "kitchen", "door": "hallway"}
    found = [house.camera(f"{key}_camera", room) for key, room in rooms.items()]
    for each in found:
        house.settings["devices"][each]["name"] = "Front door" if each == found[-1] else "Camera"
    await house.begin("guard", "camera", camera={"cameras": [{"id": each, "rooms": []} for each in found]})
    await cameras.ready()
    said = [camera["name"] for camera in cameras.feature.view()]
    assert said == ["Hallway", "Kitchen 1", "Kitchen 2", "Front door"]
    cameras.feature.record("Front door")
    assert [take["name"] for take in cameras.report["takes"]] == said
