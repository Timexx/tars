"""The book of the cameras: what is one report, what becomes of its recordings and what is left when space is made."""

from __future__ import annotations

import json
from datetime import datetime
from time import perf_counter
from zoneinfo import ZoneInfo

import pytest
from pace import SLOWER

from custom_components.tars.cameras.book import (
    FINAL,
    GIVE_UP,
    MOST,
    MOST_PHOTOS,
    REPORT_ID,
    TAKE_KEY,
    Book,
    months_back,
)

BERLIN = ZoneInfo("Europe/Berlin")
CAMERAS = [("cam1", "Hallway camera"), ("cam2", "Kitchen camera")]
GB = 1024**3


def at(*moment: int, fold: int = 0) -> float:
    return datetime(*moment, tzinfo=BERLIN, fold=fold).timestamp()


T = at(2026, 2, 14, 10, 20)


def book(saved=None) -> Book:
    return Book(saved, BERLIN)


def note(
    log: Book,
    now: float = T,
    place: str = "Hallway",
    what: str = "motion",
    device: str = "sensor1",
    why: str = "watch",
    room: str | None = "hall",
    cameras: list[tuple[str, str]] | None = None,
):
    entity = "" if why in ("asked", "test") else f"binary_sensor.{device}"
    device = "" if why in ("asked", "test") else device
    cameras = CAMERAS[:1] if cameras is None else cameras
    return log.note(what, place, room, device, entity, why, now, cameras)


def only(report):
    (take,) = report["takes"]
    return take


# ------------------------------------------------------------------ a new report


def test_a_new_report_is_as_it_is_kept() -> None:
    report, new = note(book(), cameras=CAMERAS)
    assert new and REPORT_ID.fullmatch(report["id"]) and report["id"].startswith("20260214-102000-")
    assert {key: report[key] for key in report if key not in ("id", "takes")} == {
        "what": "motion",
        "device": "sensor1",
        "entity": "binary_sensor.sensor1",
        "room": "hall",
        "place": "Hallway",
        "why": "watch",
        "at": T,
        "until": T,
        "done": None,
        "by": None,
    }
    first, second = report["takes"]
    assert [first["camera"], first["name"], second["camera"]] == ["cam1", "Hallway camera", "cam2"]
    assert TAKE_KEY.fullmatch(first["key"]) and first["key"] != second["key"]
    assert {key: first[key] for key in first if key not in ("camera", "name", "key")} == {
        "photos": [],
        "video": 0,
        "source": None,
        "state": "waiting",
        "lost": None,
        "upto": None,
        "tries": 0,
        "next": T + 25 + 20,
    }


def test_no_camera_is_still_a_line() -> None:
    log = book()
    report, new = note(log, cameras=[])
    assert new and report["takes"] == [] and log.open() == [report] and not log.due(T + 1e6)


def test_the_same_camera_films_once() -> None:
    report, _ = note(book(), cameras=[CAMERAS[0], CAMERAS[0]])
    assert len(report["takes"]) == 1


@pytest.mark.parametrize(("what", "why"), [("smoke", "watch"), ("motion", "because")])
def test_unknown_kinds_are_refused(what: str, why: str) -> None:
    with pytest.raises(ValueError):
        note(book(), what=what, why=why)


def test_finding_reports_and_takes() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    assert log.get(report["id"]) is report and log.get("nothing") is None
    assert log.take(report["id"], "cam2") is report["takes"][1]
    assert log.take(report["id"], "cam9") is None and log.take("nothing", "cam1") is None


# ------------------------------------------------------------------ the same place


def test_the_same_room_within_five_minutes_makes_it_longer() -> None:
    log = book()
    first, _ = note(log)
    again, new = note(log, T + 300, device="sensor2", place="Other name")
    assert again is first and not new and first["until"] == T + 300
    # the place stays as it was called then
    assert first["place"] == "Hallway"
    # counted from the last movement, not from the first
    assert note(log, T + 600)[0] is first
    assert note(log, T + 901)[1]


def test_without_a_room_the_sensor_is_the_place() -> None:
    log = book()
    first, _ = note(log, room=None)
    assert note(log, T + 10, room=None)[0] is first
    assert note(log, T + 20, room=None, device="sensor2")[1]


def test_another_room_is_another_report() -> None:
    log = book()
    first, _ = note(log)
    assert note(log, T + 10, room="kitchen")[1]
    assert note(log, T + 20)[0] is first


def test_ticked_off_never_grows() -> None:
    log = book()
    first, _ = note(log)
    log.done([first["id"]], True, "Alex", T + 5)
    second, new = note(log, T + 60)
    assert new and first["until"] == T
    # the new one grows
    assert note(log, T + 90)[0] is second
    # and taking the tick away from the old one does not bring it back
    log.done([first["id"]], False, "Alex", T + 100)
    assert note(log, T + 120)[0] is second


def test_a_clock_that_went_back_makes_a_new_one() -> None:
    log = book()
    note(log)
    report, new = note(log, T - 3600)
    assert new and log.page(None, 5)[0][-1] is report


@pytest.mark.parametrize("second", ["watch", "empty"])
def test_watching_and_an_empty_home_are_one(second: str) -> None:
    log = book()
    first, _ = note(log, why="empty")
    assert note(log, T + 5, why=second)[0] is first and first["why"] == "empty"


@pytest.mark.parametrize("why", ["asked", "test"])
def test_what_was_asked_for_stands_on_its_own(why: str) -> None:
    log = book()
    watched, _ = note(log)
    assert note(log, T + 5, why=why)[1]
    # neither does it swallow another one of its kind
    assert note(log, T + 6, why=why)[1]
    assert note(log, T + 7)[0] is watched


def test_a_door_is_a_report_of_its_own_each_time_and_ends_when_shut() -> None:
    log = book()
    first, _ = note(log, what="door", device="door1", place="Front door")
    assert first["until"] is None
    second, new = note(log, T + 30, what="door", device="door1", place="Front door")
    assert new
    # it must have been shut in between, although nobody has seen it
    assert first["until"] == T + 30 and log.ajar() == [second]
    assert log.closed("door1", T + 40) is second and second["until"] == T + 40
    assert log.ajar() == []
    assert log.closed("door1", T + 60) is None and log.closed("door2", T + 60) is None


def test_a_window_and_movement_don_t_mix() -> None:
    log = book()
    note(log, what="window", device="window1")
    motion, new = note(log, T + 5)
    assert new and log.closed("sensor1", T + 6) is None and motion["until"] == T + 5


def test_a_door_is_never_shut_before_it_opened() -> None:
    log = book()
    report, _ = note(log, what="door", device="door1")
    log.closed("door1", T - 100)
    assert report["until"] == T


# ------------------------------------------------------------------ the video


def test_ten_seconds_before_and_25_after() -> None:
    log = book()
    report, _ = note(log)
    assert log.span(report) == (T - 10, T + 25)
    note(log, T + 100)
    assert log.span(report) == (T - 10, T + 125)


def test_never_longer_than_five_minutes() -> None:
    log = book()
    report, _ = note(log)
    for step in range(1, 9):
        note(log, T + 100 * step)
    assert log.span(report) == (T - 10, T + 290)


@pytest.mark.parametrize("what", ["door", "window"])
def test_a_door_takes_35_seconds_however_long_it_stays_open(what: str) -> None:
    log = book()
    report, _ = note(log, what=what)
    assert log.span(report) == (T - 10, T + 60)
    log.closed("sensor1", T + 900)
    assert log.span(report) == (T - 10, T + 60)


def test_due_20_seconds_after_the_end() -> None:
    log = book()
    report, _ = note(log)
    assert not log.due(T + 44) and log.due(T + 45) == [(report, only(report))]


def test_due_again_when_the_report_grows() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.filmed(report, take, 1000, T + 25, "recorder", False)
    assert take["state"] == "there" and take["source"] == "recorder" and not log.due(T + 1e6)
    note(log, T + 100)
    assert take["state"] == "waiting" and take["video"] == 1000 and take["next"] == T + 145
    log.filmed(report, take, 9000, T + 125, "recorder", False)
    assert take["state"] == "there" and take["video"] == 9000


def test_once_at_five_minutes_it_stays_as_it_is() -> None:
    log = book()
    report, _ = note(log)
    for step in range(1, 4):
        note(log, T + 100 * step)
    take = only(report)
    log.filmed(report, take, 9000, T + 290, "recorder", False)
    note(log, T + 400)
    assert take["state"] == "there"


def test_a_missing_one_is_tried_again_when_it_grows() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    missing = report["takes"][0]
    log.nothing(report, missing, T + 25 + FINAL + 1)
    note(log, T + 30, cameras=CAMERAS)
    assert missing["state"] == "waiting" and missing["tries"] == 0


def test_a_deleted_one_never_grows() -> None:
    """Nothing would be recorded for it any more, so what moves now is a report of its own."""
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    log.delete([report["id"]], T + 20)
    second, new = note(log, T + 30, cameras=CAMERAS)
    assert new and second is not report and [take["state"] for take in second["takes"]] == ["waiting", "waiting"]
    assert report["until"] == T and {take["state"] for take in report["takes"]} == {"deleted"}


def test_what_is_deleted_is_litter_until_its_files_are_gone() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    test, _ = note(log, T + 1, why="test")
    keys = [take["key"] for each in (report, test) for take in each["takes"]]
    assert log.litter() == [] and "litter" not in log.data()
    log.delete([report["id"], test["id"]], T + 30)
    assert log.litter() == [(report["id"], keys[0]), (report["id"], keys[1]), (test["id"], keys[2])]
    # also after a restart in between, and nothing else is ever taken for it
    saved = json.loads(json.dumps(log.data()))
    saved["litter"] |= {"../../x": report["id"], "a" * 16: "../x", "b" * 16: None}
    log = book(saved)
    log.swept(keys[:2])
    assert log.litter() == [(test["id"], keys[2])]
    log.swept(keys)
    assert log.litter() == [] and "litter" not in log.data()
    assert Book({"reports": [], "litter": ["x"]}).litter() == []


def test_doors_nobody_has_seen_shut() -> None:
    log = book()
    door, _ = note(log, what="door", device="door1")
    window, _ = note(log, T + 1, what="window", device="window1")
    note(log, T + 2)
    # ticked off is not shut
    log.done([door["id"]], True, "Alex", T + 5)
    log = book(log.data())
    assert [each["id"] for each in log.ajar()] == [door["id"], window["id"]]
    assert log.closed("door1", T + 60)["until"] == T + 60
    assert [each["id"] for each in log.ajar()] == [window["id"]]


def test_photos_alone_don_t_grow() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.photo(take, 0, 100)
    log.filmed(report, take, 0, T + 25, "own", False)
    note(log, T + 100)
    assert take["state"] == "there" and take["source"] is None


def test_a_camera_that_joins_gets_its_take() -> None:
    log = book()
    report, _ = note(log)
    note(log, T + 10, cameras=CAMERAS)
    assert [take["camera"] for take in report["takes"]] == ["cam1", "cam2"]
    assert report["takes"][1]["next"] == T + 35 + 20


def test_growing_while_it_is_fetched() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    note(log, T + 40)
    log.filmed(report, take, 5, T + 25, "recorder", False)
    assert take["state"] == "waiting" and take["video"] == 5 and take["upto"] == T + 25 and take["next"] == T + 85


def test_the_own_video_is_there_at_once_and_the_recorder_still_asked() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.filmed(report, take, 500, T + 25, "own", True)
    assert (take["state"], take["video"], take["source"]) == ("waiting", 500, "own") and log.due(T + 45)
    log.filmed(report, take, 900, T + 25, "recorder", False)
    assert (take["state"], take["video"], take["source"]) == ("there", 900, "recorder")


def test_no_own_video_but_a_recorder() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.filmed(report, take, 0, T + 25, "own", True)
    assert (take["state"], take["video"], take["source"], take["upto"]) == ("waiting", 0, None, None)


def test_without_any_picture_no_video_means_missing() -> None:
    log = book()
    report, _ = note(log)
    log.filmed(report, only(report), 0, T + 25, "own", False)
    assert only(report)["state"] == "missing"


# ------------------------------------------------------------------ photos


def test_photos_by_number() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.photo(take, 2, 30)
    log.photo(take, 0, 10)
    assert take["photos"] == [10, 0, 30]
    log.photo(take, 0, 40)
    assert take["photos"] == [40, 0, 30]
    for wrong in (-1, MOST_PHOTOS):
        with pytest.raises(ValueError):
            log.photo(take, wrong, 1)


def test_nothing_comes_back_after_deleting() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.delete([report["id"]], T + 1)
    log.photo(take, 0, 10)
    log.filmed(report, take, 10, T + 25, "recorder", True)
    log.missed(report, take, T + 50)
    log.nothing(report, take, T + 1e6)
    assert (take["state"], take["photos"], take["video"]) == ("deleted", [], 0) and not log.again(report["id"], T + 9)


# ------------------------------------------------------------------ trying again


def test_tries_after_1_5_30_minutes_2_and_6_hours_for_three_days() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    now, waits = T, []
    while take["state"] == "waiting":
        now = max(take["next"], now)
        log.missed(report, take, now)
        waits.append(take["next"] - now)
    assert waits[:6] == [60, 300, 1800, 7200, 21600, 21600] and set(waits[4:]) == {21600}
    assert take["state"] == "missing" and GIVE_UP < now - T < GIVE_UP + 7 * 3600
    assert not log.due(now + 1e6)


def test_given_up_only_after_more_than_three_tries() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    for tried in range(1, 5):
        log.missed(report, take, T + GIVE_UP + tried)
        assert take["state"] == ("waiting" if tried < 4 else "missing")


def test_the_own_video_stays_when_the_recorder_never_answers() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.filmed(report, take, 500, T + 25, "own", True)
    for tried in range(10):
        log.missed(report, take, T + GIVE_UP + tried)
    assert (take["state"], take["video"], take["source"]) == ("there", 500, "own")


def test_nothing_recorded_is_final_after_ten_minutes() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.nothing(report, take, T + 45)
    assert take["state"] == "waiting" and take["next"] == T + 45 + 60
    log.nothing(report, take, T + 25 + FINAL)
    assert take["state"] == "waiting"
    log.nothing(report, take, T + 25 + FINAL + 1)
    assert take["state"] == "missing"


def test_nothing_recorded_keeps_the_own_video() -> None:
    log = book()
    report, _ = note(log)
    take = only(report)
    log.filmed(report, take, 500, T + 25, "own", True)
    log.nothing(report, take, T + 3600)
    assert (take["state"], take["video"]) == ("there", 500)


def test_once_more_on_request() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    first, second = report["takes"]
    assert not log.again(report["id"], T + 9) and not log.again("nothing", T)
    log.nothing(report, first, T + 3600)
    assert log.again(report["id"], T + 4000)
    assert (first["state"], first["tries"], first["next"]) == ("waiting", 0, T + 4000)
    assert (report, first) in log.due(T + 4000) and second["tries"] == 0


# ------------------------------------------------------------------ tick off and delete


def test_ticking_off_all_and_taking_it_back() -> None:
    log = book()
    first, _ = note(log)
    second, _ = note(log, T + 1, room="kitchen")
    assert log.open() == [second, first]
    changed = log.done(None, True, "Alex", T + 9)
    assert changed == [second["id"], first["id"]] and not log.open()
    assert (first["done"], first["by"]) == (T + 9, "Alex")
    assert log.done(None, True, "Sam", T + 10) == [] and first["by"] == "Alex"
    assert set(log.done(changed, False, "Sam", T + 11)) == set(changed)
    assert len(log.open()) == 2 and first["by"] is None and first["done"] is None
    assert log.done(["nothing"], True, "Sam", T) == []
    assert log.done([first["id"], first["id"]], True, "Sam", T) == [first["id"]]


def test_deleting_takes_the_recordings_and_leaves_the_line() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    for take in report["takes"]:
        log.photo(take, 0, 10)
        log.filmed(report, take, 90, T + 25, "own", False)
    assert log.used() == (2, 200)
    gone = log.delete([report["id"], report["id"], "nothing"], T + 99)
    assert gone == [(report, report["takes"])]
    assert all(take["state"] == "deleted" and not take["photos"] and not take["video"] for take in report["takes"])
    assert log.used() == (0, 0) and log.get(report["id"]) is report and not log.due(T + 1e6)
    assert (report["place"], report["at"]) == ("Hallway", T)
    assert log.delete([report["id"]], T + 100) == []


def test_a_test_disappears_completely() -> None:
    log = book()
    real, _ = note(log)
    # two at the very same moment
    test, _ = note(log, why="test", cameras=CAMERAS)
    other, _ = note(log, why="test")
    gone = log.delete([real["id"], test["id"]], T + 9)
    assert [report for report, _ in gone] == [real, test] and len(gone[1][1]) == 2
    assert log.page(None, 9)[0] == [other, real] and log.get(test["id"]) is None


def test_a_test_without_a_camera_disappears_too() -> None:
    log = book()
    test, _ = note(log, why="test", cameras=[])
    assert log.delete([test["id"]], T) == [(test, [])] and not log.open()


def test_older_than_so_many_months() -> None:
    log = book()
    old, _ = note(log, at(2026, 4, 10, 12))
    young, _ = note(log, at(2026, 6, 20, 12))
    for report in (old, young):
        log.filmed(report, only(report), 10, report["at"] + 25, "own", False)
    now = at(2026, 7, 25, 9)
    assert log.older(now, 0) == [] and log.older(now, 6) == []
    assert log.older(now, 3) == [old["id"]] and log.older(now, 1) == [old["id"], young["id"]]
    log.delete([old["id"]], now)
    assert log.older(now, 3) == []


def test_only_what_has_something_to_delete_is_old() -> None:
    log = book()
    empty, _ = note(log, at(2026, 1, 1), cameras=[])
    missed, _ = note(log, at(2026, 1, 2), room="kitchen")
    log.filmed(missed, only(missed), 0, missed["at"] + 25, "own", False)
    photo, _ = note(log, at(2026, 1, 3), room="study")
    log.photo(only(photo), 0, 10)
    assert log.older(at(2026, 12, 1), 1) == [photo["id"]] and empty["id"] not in log.older(at(2026, 12, 1), 1)


@pytest.mark.parametrize(
    ("now", "months", "then"),
    [
        ((2025, 3, 31, 8), 1, (2025, 2, 28, 8)),
        ((2024, 3, 31, 8), 1, (2024, 2, 29, 8)),
        ((2025, 2, 10), 12, (2024, 2, 10)),
        ((2025, 1, 31), 3, (2024, 10, 31)),
        ((2025, 8, 31), 6, (2025, 2, 28)),
        ((2024, 2, 29), 12, (2023, 2, 28)),
        # the night the clock goes forward and the one it goes back
        ((2026, 3, 29, 12), 1, (2026, 2, 28, 12)),
        ((2026, 4, 29, 12), 1, (2026, 3, 29, 12)),
        ((2026, 10, 25, 12), 1, (2026, 9, 25, 12)),
        ((2026, 11, 25, 12), 1, (2026, 10, 25, 12)),
    ],
)
def test_calendar_months(now, months: int, then) -> None:
    assert months_back(at(*now), months, BERLIN) == at(*then)


def test_a_time_that_did_not_exist_is_still_a_time() -> None:
    # 02:30 was skipped on 29 March
    assert at(2026, 3, 29, 1) < months_back(at(2026, 4, 29, 2, 30), 1, BERLIN) < at(2026, 3, 29, 4)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # 01:59 and two minutes later it is 03:01
        (at(2026, 3, 29, 1, 59), at(2026, 3, 29, 3, 1)),
        # 02:59 the first time and two minutes later 02:01 again
        (at(2026, 10, 25, 2, 59), at(2026, 10, 25, 2, 1, fold=1)),
    ],
)
def test_the_nights_the_clock_changes(before: float, after: float) -> None:
    assert after - before == 120
    log = book()
    first, _ = note(log, before)
    assert note(log, after)[0] is first and log.span(first) == (before - 10, after + 25)
    second, new = note(log, after + 301)
    assert new
    # in the order in which it happened, even where the local time in the id goes back
    assert log.page(None, 5)[0] == [second, first] and log.between(before, after) == [first]


def test_ids_say_the_time_of_the_home() -> None:
    assert note(book(), at(2026, 10, 25, 2, 30, fold=1))[0]["id"].startswith("20261025-023000-")
    assert note(Book(None, ZoneInfo("UTC")), at(2026, 2, 14, 11))[0]["id"].startswith("20260214-100000-")


# ------------------------------------------------------------------ reading


def test_pages_newest_first() -> None:
    log = book()
    reports = [note(log, T + 1000 * step)[0] for step in range(5)]
    log.done([reports[3]["id"]], True, "Alex", T)
    first, more = log.page(None, 2)
    assert first == [reports[4], reports[3]] and more
    rest, more = log.page(first[-1]["at"], 5)
    assert rest == [reports[2], reports[1], reports[0]] and not more
    assert log.page(None, 3, only_open=True) == ([reports[4], reports[2], reports[1]], True)
    assert log.page(None, 9, since=T + 2000) == ([reports[4], reports[3], reports[2]], False)
    assert log.page(T + 4000, 9, since=T + 2000) == ([reports[3], reports[2]], False)
    assert log.page(None, 5) == (reports[::-1], False) and log.page(T, 5) == ([], False)


def test_between_two_times() -> None:
    log = book()
    early, _ = note(log)
    note(log, T + 250)
    late, _ = note(log, T + 4000)
    assert log.between(T - 5, T + 100) == [early]
    # it was still going on
    assert log.between(T + 200, T + 300) == [early]
    assert log.between(T + 260, T + 3999) == [] and log.between(T, T + 4000) == [early, late]


def test_reports_noted_late_are_in_their_place() -> None:
    log = book()
    second, _ = note(log)
    first, _ = note(log, T - 5000, room="kitchen")
    assert log.page(None, 2)[0] == [second, first]


# ------------------------------------------------------------------ what is saved


def test_saved_and_read_again() -> None:
    log = book()
    report, _ = note(log, cameras=CAMERAS)
    log.photo(report["takes"][0], 0, 10)
    door, _ = note(log, T + 9, what="door", device="door1")
    saved = json.loads(json.dumps(log.data()))
    read = book(saved)
    assert read.data() == log.data() and read.get(door["id"])["until"] is None
    # movement goes on after a restart
    assert read.note("motion", "Hallway", "hall", "sensor1", "x", "watch", T + 20, [])[0]["id"] == report["id"]
    # what is read is a copy
    assert saved["reports"][0]["until"] == T
    read.photo(read.get(report["id"])["takes"][0], 1, 5)
    assert saved["reports"][0]["takes"][0]["photos"] == [10]


def test_unknown_keys_are_kept() -> None:
    log = book()
    note(log)
    saved = log.data()
    saved["reports"][0]["later"] = 1
    assert book(saved).data()["reports"][0]["later"] == 1


@pytest.mark.parametrize("saved", [None, {}, [], "x", 3, {"reports": None}, {"reports": "abc"}, {"reports": {}}])
def test_odd_data_gives_an_empty_book(saved) -> None:
    assert book(saved).data() == {"reports": []}


def _saved():
    log = book()
    note(log, cameras=CAMERAS)
    note(log, T + 1000, room="kitchen")
    return json.loads(json.dumps(log.data()))


BROKEN = [
    ("id", "../../etc"),
    ("id", "20260214-102000-A1B2C3"),
    ("id", "20260214-102000-a1b2c3\n"),
    ("id", 5),
    ("what", "smoke"),
    ("what", []),
    ("why", None),
    ("device", None),
    ("entity", 1),
    ("place", {}),
    ("room", 1),
    ("at", "now"),
    ("at", None),
    ("at", float("nan")),
    ("at", float("inf")),
    ("at", -1),
    ("at", 1e300),
    ("at", True),
    ("until", "x"),
    ("done", "x"),
    ("by", 1),
    ("takes", None),
    ("takes", "ab"),
    ("takes", [1]),
    ("takes", [{}]),
]
BROKEN_TAKES = [
    ("camera", None),
    ("name", 1),
    ("key", "../" + "a" * 13),
    ("key", None),
    ("photos", None),
    ("photos", [1, "2"]),
    ("photos", [-1]),
    ("photos", [1] * (MOST_PHOTOS + 1)),
    ("video", "9"),
    ("video", 1.5),
    ("source", "cloud"),
    ("state", "here"),
    ("upto", "x"),
    ("lost", "x"),
    ("tries", None),
    ("next", None),
]


@pytest.mark.parametrize(("key", "value"), BROKEN)
def test_only_the_broken_report_is_dropped(key: str, value: object) -> None:
    saved = _saved()
    saved["reports"][0][key] = value
    kept = book(saved).data()["reports"]
    assert [report["room"] for report in kept] == ["kitchen"]


@pytest.mark.parametrize(("key", "value"), BROKEN_TAKES)
def test_a_broken_take_drops_its_report(key: str, value: object) -> None:
    saved = _saved()
    saved["reports"][0]["takes"][1][key] = value
    assert [report["room"] for report in book(saved).data()["reports"]] == ["kitchen"]


@pytest.mark.parametrize("key", ["id", "what", "until", "by", "takes"])
def test_incomplete_reports_are_dropped(key: str) -> None:
    saved = _saved()
    del saved["reports"][0][key]
    saved["reports"] += [None, 7, "x", [], saved["reports"][-1]]
    assert [report["room"] for report in book(saved).data()["reports"]] == ["kitchen"]


def test_incomplete_takes_are_dropped() -> None:
    saved = _saved()
    del saved["reports"][0]["takes"][0]["next"]
    assert len(book(saved).data()["reports"]) == 1


def test_saved_data_is_sorted_and_movement_has_an_end() -> None:
    saved = _saved()
    saved["reports"].reverse()
    saved["reports"][1]["until"] = None
    read = book(saved).data()["reports"]
    assert [report["at"] for report in read] == [T, T + 1000] and read[0]["until"] == T


# ------------------------------------------------------------------ many lines


def many(count: int, files: bool = False) -> dict:
    take = {"camera": "cam1", "name": "Camera", "photos": [], "video": 0, "source": None, "state": "missing"}
    take |= {"lost": None, "upto": None, "tries": 0, "next": 0, "key": "a" * 16}
    reports = []
    for index in range(count):
        report = {"id": f"20260101-000000-{index:06x}", "what": "motion", "device": "sensor1", "entity": "x"}
        report |= {"room": "hall", "place": "Hallway", "why": "watch", "at": T + index * 400, "until": T + index * 400}
        report |= {"done": None, "by": None, "takes": [take | ({"video": 1, "state": "there"} if files else {})]}
        reports.append(report)
    return {"reports": reports}


def test_at_most_20000_lines_the_oldest_without_a_recording_go() -> None:
    saved = many(MOST)
    saved["reports"][0]["takes"][0] |= {"video": 5, "state": "there"}
    saved["reports"][1]["takes"][0] |= {"photos": [5], "state": "there"}
    log = book(saved)
    third = log.get("20260101-000000-000002")
    report, _ = note(log, T + MOST * 400)
    kept = log.data()["reports"]
    assert len(kept) == MOST and kept[-1] is report and log.get(third["id"]) is None
    assert [each["id"][-1] for each in kept[:3]] == ["0", "1", "3"]
    # whoever is just fetching for it learns that it is not wanted
    assert third["takes"][0]["state"] == "deleted"
    note(log, T + MOST * 400 + 400)
    assert len(log.data()["reports"]) == MOST and log.get("20260101-000000-000003") is None


def test_recordings_are_never_dropped_to_make_room() -> None:
    log = book(many(MOST, files=True))
    first, _ = note(log, T + MOST * 400)
    assert len(log.data()["reports"]) == MOST + 1 and log.get(first["id"]) is first
    # its recording is still to come, so it stays as well
    second, _ = note(log, T + MOST * 400 + 400)
    assert log.get(first["id"]) is first and len(log.data()["reports"]) == MOST + 2
    # none came: now it makes room, the newest stays
    log.filmed(first, first["takes"][0], 0, log.span(first)[1], "own", False)
    third, _ = note(log, T + MOST * 400 + 800)
    assert log.get(first["id"]) is None and log.get(second["id"]) is second and log.get(third["id"]) is third
    # once one is deleted it can go
    log.delete(["20260101-000000-000000"], T)
    note(log, T + MOST * 400 + 1200)
    assert log.get("20260101-000000-000000") is None


def test_more_than_allowed_in_what_is_saved() -> None:
    log = book(many(MOST + 50))
    note(log, T + (MOST + 50) * 400)
    assert len(log.data()["reports"]) == MOST


def quickest(work, times: int = 20) -> float:
    took = []
    for index in range(times):
        start = perf_counter()
        work(index)
        took.append(perf_counter() - start)
    return min(took)


@pytest.mark.parametrize("files", [False, True])
def test_stays_fast_with_20000_lines(files: bool) -> None:
    log = book(many(MOST, files))
    log.done([f"20260101-000000-{index:06x}" for index in range(MOST - 100)], True, "Alex", T)
    end = T + MOST * 400
    limit = 0.005 * SLOWER
    assert quickest(lambda _: log.page(None, 30)) < limit
    assert quickest(lambda _: log.page(T + 5000 * 400, 30, since=T)) < limit
    assert quickest(lambda _: log.page(None, 200, only_open=True)) < limit
    assert quickest(lambda _: log.open()) < limit
    assert quickest(lambda index: note(log, end + index * 400)) < limit
    assert quickest(lambda index: note(log, end + 20 * 400 + index)) < limit


# ------------------------------------------------------------------ the outlook


def test_outlook_with_little_experience() -> None:
    outlook = book().forecast(T, 20 * GB, 5 * GB)
    assert (outlook["week"], outlook["size"], outlook["rough"]) == (7.0, 10_000_000, True)
    steps = outlook["steps"]
    assert [step["months"] for step in steps] == [1, 3, 6, 12, 0]
    assert all(step["full"] is None and step["free"] + step["takes"] == 20 * GB for step in steps)
    assert [step["free"] for step in steps] == sorted((step["free"] for step in steps), reverse=True)
    assert abs(steps[-1]["takes"] - 730 * 10_000_000) < 2


def test_experience_displaces_the_assumption() -> None:
    log = book()
    for index in range(400):
        report, _ = note(log, T - 80 * 86400 + index * 17000, room=f"room{index}", cameras=CAMERAS)
        for take in report["takes"]:
            log.photo(take, 0, 500_000)
            log.filmed(report, take, 19_500_000, report["at"] + 25, "own", False)
    outlook = log.forecast(T, 20 * GB, 5 * GB)
    # per report, over both cameras
    assert not outlook["rough"] and 28 < outlook["week"] < 33 and 39_000_000 < outlook["size"] <= 40_000_000
    steps = {step["months"]: step for step in outlook["steps"]}
    assert steps[0]["full"] and T < steps[0]["full"] < T + 730 * 86400 and steps[0]["free"] == 5 * GB
    assert steps[1]["full"] is None
    # deleting does not change how often something happens
    log.delete([report["id"] for report in log.page(None, 500)[0][100:]], T)
    assert log.forecast(T, 32 * GB, 5 * GB)["week"] == outlook["week"]


def test_the_outlook_counts_what_a_camera_records() -> None:
    log = book()
    for index in range(50):
        note(log, T - 100 - index * 3600, room=f"room{index}", cameras=[])
        note(log, T - 100 - index * 3600, why="test")
    assert log.forecast(T, GB, 0)["week"] == 7.0
    report, _ = note(log, T - 50, room="study")
    log.photo(only(report), 0, 100)
    # a video is still to come: the size says nothing yet
    assert log.forecast(T, GB, 0)["size"] == 10_000_000
    log.filmed(report, only(report), 0, T + 25, "own", False)
    # photos alone are a recording too
    assert log.forecast(T, GB, 0)["size"] == round((50_000_000 + 100) / 6)


def test_a_disk_that_is_full_already() -> None:
    steps = book().forecast(T, 2 * GB, 5 * GB)["steps"]
    assert all(step["free"] == 2 * GB and step["takes"] == 0 and step["full"] == T for step in steps)
