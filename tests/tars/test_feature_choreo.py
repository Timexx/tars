"""Light moments, see "How it plays" in docs/moments.md."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from typing import Any

import probatio as vol
import pytest
from conftest import BERLIN
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from house import House, listeners, timers

from custom_components.tars import services
from custom_components.tars.hue import Wave

PERSON = Context(user_id="somebody")
LIVING = ("ceiling", "floor", "shelf", "strip", "fairy")


def at(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 6, 10, hour, minute, second, tzinfo=BERLIN)


@pytest.fixture
def flat(hass: HomeAssistant, house: House) -> House:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("ceiling", "living_room", "color")
    house.lamp("floor", "living_room", "temp")
    house.lamp("shelf", "living_room", "dim")
    house.lamp("strip", "living_room", "color")
    house.socket("fairy", "living_room", lamp=True)
    house.lamp("counter", "kitchen")
    house.sensor("eye", "living_room")
    house.settings["house"]["hold"] = "hour"
    return house


def moment(
    house: House,
    key: str,
    *steps: tuple[Any, ...],
    plays: str = "button",
    room: str = "living_room",
    name: str | None = None,
    looks: dict[str, Any] | None = None,
    off: list[tuple[Any, ...]] | None = None,
) -> dict[str, Any]:
    """Each step: (at, len, lamps) or (at, len, lamps, to). The same lamps again are the same track."""
    tracks: dict[tuple[str, ...], str] = {}

    def made(way: str, listed: Any) -> list[dict[str, Any]]:
        out = []
        for number, step in enumerate(listed):
            start, length, lamps, *to = step
            track = tracks.setdefault(tuple(lamps), f"t{len(tracks)}")
            out.append(
                {"id": f"{way}{number}", "track": track, "at": start, "len": length, "to": to[0] if to else "look"}
            )
        return out

    built: dict[str, Any] = {"id": key, "name": name or key.capitalize(), "icon": "film", "room": room, "plays": plays}
    built["on"] = made("on", steps)
    if off is not None:
        built["off"] = made("off", off)
    built["tracks"] = [
        {"id": track, "name": track, "lamps": [house.ids[lamp] for lamp in lamps]} for lamps, track in tracks.items()
    ]
    built["looks"] = {"all": {}}
    for phase, goals in (looks or {}).items():
        built["looks"][phase] = {house.ids[lamp]: goal for lamp, goal in goals.items()}
    return built


def bri(level: int, **more: Any) -> dict[str, Any]:
    return {"bri": level, **more}


async def begin(house: House, *moments: dict[str, Any], **more: Any):
    return await house.begin("choreo", choreo={"moments": list(moments)}, **more)


def choreo(house: House):
    return house.feature("choreo")


async def play(house: House, key: str, on: bool = True, by: Context | None = PERSON, **more: Any) -> bool:
    done = choreo(house).play(key, on, by=by, **more)
    await house.hass.async_block_till_done()
    return done


def told(house: House, since: datetime | None = None) -> list[tuple[float, str, list[str], dict[str, Any]]]:
    """Seconds since `since`, on or off, the lamps of the call and what was asked."""
    start = since or at(12)
    return [
        (round((when - start).total_seconds(), 1), action.partition(".turn_")[2], sorted(names), values)
        for when, action, names, values in house.calls
    ]


def asked(house: House, lamp: str) -> list[dict[str, Any]]:
    return [values for _, _, names, values in house.calls if lamp in names]


def now(house: House, key: str) -> bool:
    return bool(shown(house)[key].get("now"))


def shown(house: House, sees=lambda _: True) -> dict[str, dict[str, Any]]:
    return {found["id"]: found for found in choreo(house).shown(sees).get("moments", [])}


def held(house: House, room: str = "living_room") -> bool:
    return house.tars.hold.is_held(room)


# ---------------------------------------------------------------------- one after the other


async def test_lamps_come_one_after_the_other(flat: House, clock) -> None:
    film = moment(
        flat,
        "film",
        (0, 500, ["ceiling"]),
        (700, 1000, ["floor", "shelf"]),
        (1400, 500, ["strip"]),
        looks={
            "all": {
                "ceiling": bri(30, kelvin=2200),
                "floor": bri(40),
                "shelf": bri(40),
                "strip": bri(20, rgb=[255, 0, 0]),
            }
        },
    )
    await begin(flat, film)
    assert await play(flat, "film")
    assert flat.lit() == {"ceiling"}
    await clock.on(3)
    assert told(flat) == [
        (0, "on", ["ceiling"], {"brightness_pct": 30, "color_temp_kelvin": 2200, "transition": 0.5}),
        # they start together and are asked the same, so one call
        (0.7, "on", ["floor", "shelf"], {"brightness_pct": 40, "transition": 1.0}),
        (1.4, "on", ["strip"], {"brightness_pct": 20, "rgb_color": [255, 0, 0], "transition": 0.5}),
    ]
    assert {flat.why(lamp) for lamp in ("ceiling", "floor", "shelf", "strip")} == {"choreo"}
    assert flat.tars.automatic.following == []  # exact goals do not go with the day


async def test_a_step_that_goes_out_and_one_that_takes_over(flat: House, clock) -> None:
    flash = moment(
        flat,
        "flash",
        (0, 0, ["ceiling"], bri(100)),
        (500, 0, ["ceiling"], "off"),
        (1000, 0, ["ceiling"], bri(10)),
    )
    await begin(flat, flash)
    await play(flat, "flash")
    await clock.on(2)
    assert [(second, way) for second, way, *_ in told(flat)] == [(0, "on"), (0.5, "off"), (1, "on")]
    assert flat.level("ceiling") == 10


async def test_a_socket_is_only_switched(flat: House) -> None:
    await begin(flat, moment(flat, "film", (0, 500, ["fairy"])))
    assert await play(flat, "film")
    assert flat.on("fairy") and told(flat)[0][3] == {}


async def test_nothing_to_play(flat: House) -> None:
    await begin(flat, moment(flat, "film", (0, 500, ["ceiling"])))
    assert not await play(flat, "nothing")
    assert not await play(flat, "film", lamps=[flat.ids["floor"]])
    flat.settings["features"]["choreo"] = False
    await flat.save()
    assert not await play(flat, "film")
    assert flat.calls == [] and choreo(flat).shown(lambda _: True) == {}


async def test_only_these_lamps(flat: House) -> None:
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling", "floor"])))
    await play(flat, "film", lamps=[flat.ids["floor"]])
    assert flat.lit() == {"floor"}


# ---------------------------------------------------------------------- the light of the day


async def test_lamps_with_day_go_on_with_their_share(flat: House, clock) -> None:
    looks = {"all": {"floor": {"day": 50}, "ceiling": {"day": 50, "rgb": [255, 0, 0]}, "shelf": bri(70)}}
    await begin(flat, moment(flat, "film", (0, 500, ["ceiling", "floor", "shelf"]), looks=looks), follow={"lamps": []})
    await flat.begin("follow")
    noon = flat.tars.day.light
    await play(flat, "film")
    assert asked(flat, "floor") == [
        {"brightness_pct": round(noon.level / 2), "color_temp_kelvin": noon.kelvin, "transition": 0.5}
    ]
    assert asked(flat, "ceiling")[0]["rgb_color"] == [255, 0, 0]
    assert sorted(flat.tars.automatic.following) == sorted([flat.ids["ceiling"], flat.ids["floor"]])
    flat.calls.clear()

    await clock.to(at(22, 0))
    evening = flat.tars.day.light
    # nobody would see a smaller difference, so it may stay
    assert flat.level("floor") == pytest.approx(evening.level / 2, abs=3)
    assert flat.now("floor").attributes["color_temp_kelvin"] == pytest.approx(evening.kelvin, rel=0.06)
    assert flat.level("ceiling") == pytest.approx(evening.level / 2, abs=3)
    # its own colour stays, and a lamp with an exact goal is left alone
    assert all("color_temp_kelvin" not in values for values in asked(flat, "ceiling"))
    assert asked(flat, "shelf") == [] and flat.level("shelf") == 70
    assert flat.why("floor") == "choreo"


async def test_share_colour_and_who_asked_outlive_a_restart(flat: House) -> None:
    looks = {"all": {"ceiling": {"day": 40, "rgb": [255, 0, 0]}}}
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling"]), looks=looks))
    await play(flat, "film")
    await flat.restart()
    automatic, lamp = flat.tars.automatic, flat.ids["ceiling"]
    assert automatic.light_share(lamp) == (40, True) and automatic.by_person(lamp) and automatic.mark(lamp)


# ---------------------------------------------------------------------- who asked?


async def test_a_person_does_not_care_about_a_hold_and_uses_the_room(flat: House, clock) -> None:
    looks = {"all": {"ceiling": {"day": 100}, "floor": bri(40)}}
    await begin(
        flat,
        moment(flat, "film", (0, 0, ["ceiling"]), (20_000, 0, ["floor"]), looks=looks),
        motion={"rooms": ["living_room"]},
    )
    await flat.begin("motion", "follow")
    await flat.tars.hold.async_hold(["living_room"], "night")
    await play(flat, "film")
    await clock.on(25)
    assert flat.lit() == {"ceiling", "floor"}
    assert held(flat) and not flat.tars.hold.is_by_hand("living_room")  # what was asked for stays
    # history shows the person
    assert {context.user_id for context in flat.contexts} == {"somebody"}
    assert {context.parent_id for context in flat.contexts} == {PERSON.id}


async def test_after_a_person_the_room_is_held_and_the_light_still_follows(flat: House, clock) -> None:
    looks = {"all": {"ceiling": {"day": 100}}}
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling"]), looks=looks), motion={"rooms": ["living_room"]})
    await flat.begin("motion", "follow")
    await play(flat, "film")
    assert flat.tars.hold.is_by_hand("living_room")
    flat.calls.clear()
    await clock.on(minutes=50)
    await flat.tars.hold.async_hold(["living_room"], "night")  # somebody asks for it: then TARS stays out
    flat.calls.clear()
    await clock.to(at(21, 0))
    assert asked(flat, "ceiling") == []


async def test_a_room_held_by_hand_still_follows_what_a_person_chose(flat: House, clock) -> None:
    looks = {"all": {"ceiling": {"day": 100}}}
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling"]), looks=looks), motion={"rooms": ["living_room"]})
    await flat.begin("motion", "follow")
    flat.settings["house"]["hold"] = "night"
    await flat.save()
    await clock.to(at(20, 0))
    await play(flat, "film")
    flat.calls.clear()
    await clock.to(at(22, 30))
    assert flat.tars.hold.is_by_hand("living_room")
    assert asked(flat, "ceiling")  # it went on with the day


async def test_switched_off_by_a_person_it_stays_dark_until_everybody_has_left(flat: House, clock) -> None:
    await begin(
        flat,
        moment(flat, "arrive", (0, 0, ["ceiling"], bri(50)), plays="room"),
        motion={"rooms": ["living_room"]},
    )
    await flat.begin("motion")
    flat.settings["options"]["motion"]["dark"] = ["living_room"]
    await flat.save()
    await flat.set("eye", "on")
    assert flat.lit() == {"ceiling"} and flat.why("ceiling") == "motion"
    await play(flat, "arrive", on=False)
    await clock.on(5)
    assert flat.lit() == set() and held(flat)
    await flat.set("eye", "off")
    await flat.set("eye", "on")
    assert flat.lit() == set()
    await flat.set("eye", "off")
    await clock.on(minutes=31)
    assert not held(flat)


async def test_an_automation_respects_a_hold_and_holds_nothing(flat: House) -> None:
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling"], bri(50))), motion={"rooms": ["living_room"]})
    await flat.begin("motion")
    assert await play(flat, "film", by=None)
    assert flat.why("ceiling") == "choreo" and not held(flat)
    assert flat.contexts[0].user_id is None
    await flat.tars.hold.async_hold(["living_room"], "night")
    flat.calls.clear()
    await play(flat, "film", on=False, by=None)
    assert flat.calls == [] and flat.on("ceiling")


# ---------------------------------------------------------------------- light on motion


async def motion_flat(flat: House, without: tuple[str, ...] = (), **kwargs: Any):
    looks = {"all": {"ceiling": bri(60), "floor": bri(30)}}
    arrive = moment(flat, "arrive", (0, 0, ["ceiling"]), (2000, 0, ["floor"]), plays="room", looks=looks, **kwargs)
    await motion_flat_with(flat, arrive, without)


async def motion_flat_with(flat: House, arrive: dict[str, Any], without: tuple[str, ...] = ()) -> None:
    await begin(flat, arrive, motion={"rooms": ["living_room"]})
    await flat.begin("motion")
    flat.settings["options"]["motion"] |= {"dark": ["living_room"], "without": [flat.ids[lamp] for lamp in without]}
    await flat.save()


async def test_motion_plays_the_moment_of_the_room(flat: House, clock) -> None:
    await motion_flat(flat)
    await flat.set("eye", "on")
    await clock.on(3)
    # the lamps outside of the moment stay off
    assert flat.lit() == {"ceiling", "floor"}
    assert flat.why("ceiling") == flat.why("floor") == "motion"
    assert flat.level("ceiling") == 60 and flat.level("floor") == 30
    assert not held(flat)


async def test_motion_only_takes_the_lamps_it_would_switch(flat: House, clock) -> None:
    await motion_flat(flat, without=("floor",))
    await flat.set("eye", "on")
    await clock.on(3)
    assert flat.lit() == {"ceiling"}


async def test_motion_without_a_lamp_of_the_moment_switches_the_others(flat: House, clock) -> None:
    await motion_flat(flat, without=("ceiling", "floor"))
    await flat.set("eye", "on")
    await clock.on(3)
    assert flat.lit() == {"shelf", "strip", "fairy"}


async def test_motion_does_not_begin_a_running_moment_anew(flat: House, clock) -> None:
    looks = {"all": {"ceiling": bri(60)}}
    await motion_flat_with(flat, moment(flat, "arrive", (3000, 0, ["ceiling"]), plays="room", looks=looks))
    await flat.set("eye", "on")
    await clock.on(2)
    await flat.set("eye", "off")
    await flat.set("eye", "on")
    await clock.on(2)
    assert flat.lit() == {"ceiling"}


async def test_motion_leaves_a_held_room_alone(flat: House) -> None:
    await motion_flat(flat)
    await flat.tars.hold.async_hold(["living_room"], "night")
    await flat.set("eye", "on")
    assert flat.calls == []


async def test_the_way_back_and_what_is_not_part_of_the_moment(flat: House, clock) -> None:
    await motion_flat(flat)
    await flat.set("eye", "on")
    await clock.on(3)
    await flat.set("shelf", "on")  # not part of the moment
    await clock.on(5)
    await flat.tars.hold.async_release(["living_room"])
    flat.calls.clear()
    await flat.set("eye", "off")
    start = clock.now
    await clock.on(minutes=5, seconds=5)
    assert flat.lit() == set()
    ways = told(flat, start + timedelta(minutes=5))
    # whoever came last goes first, the other lamp goes off as always
    moments = [(second, names) for second, _, names, values in ways if values["transition"] == 1.5]
    assert [names for _, names in moments] == [["floor"], ["ceiling"]]
    assert moments[1][0] - moments[0][0] == pytest.approx(1, abs=0.2)
    assert [names for _, _, names, values in ways if values["transition"] != 1.5] == [["shelf"]]


async def test_who_comes_while_the_light_is_going_out_gets_it_again(flat: House, clock) -> None:
    await motion_flat(flat, off=[(0, 0, ["ceiling"], "off"), (30_000, 0, ["floor"], "off")])
    await flat.set("eye", "on")
    await clock.on(3)
    await flat.set("eye", "off")
    await clock.on(minutes=5, seconds=5)
    assert flat.lit() == {"floor"} and choreo(flat).going_out(flat.ids["floor"])
    await flat.set("eye", "on")
    await clock.on(40)
    assert flat.lit() == {"ceiling", "floor"}  # the way off does not reach the new light


async def test_an_off_way_may_leave_a_light(flat: House, clock) -> None:
    await motion_flat(flat, off=[(0, 0, ["ceiling"], "off"), (0, 0, ["floor"], bri(5))])
    await flat.set("eye", "on")
    await clock.on(3)
    await flat.set("eye", "off")
    await clock.on(minutes=5, seconds=5)
    assert flat.lit() == {"floor"} and flat.level("floor") == 5
    # that lamp lights nobody: it does not go off again and again, and whoever comes gets the light of the room
    flat.calls.clear()
    await clock.on(minutes=20)
    assert not flat.calls
    await flat.set("eye", "on")
    await clock.on(3)
    assert flat.lit() == {"ceiling", "floor"} and flat.level("floor") > 5
    # changed by somebody it is a lamp like any other
    await flat.set("eye", "off")
    await clock.on(minutes=5, seconds=5)
    await flat.set("floor", "on", brightness=128)
    flat.calls.clear()
    await flat.set("eye", "on")
    await clock.on(3)
    assert not flat.calls


# ---------------------------------------------------------------------- whoever touches a lamp has it


def one_by_one(flat: House, key: str = "film", lamps=("ceiling", "floor", "shelf"), gap: int = 10_000, **more: Any):
    steps = [(number * gap, 0, [lamp], bri(50)) for number, lamp in enumerate(lamps)]
    return moment(flat, key, *steps, **more)


async def test_a_hand_in_the_middle(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat, lamps=("ceiling", "floor", "shelf")))
    await play(flat, "film")
    await flat.set("floor", "on", brightness=20)  # at the wall, before its turn
    flat.calls.clear()
    await clock.on(30)
    assert [names for _, _, names, _ in told(flat)] == [["shelf"]]
    assert flat.why("floor") is None and flat.level("floor") == 8


async def test_a_hand_on_a_lamp_that_has_had_its_turn(flat: House, clock) -> None:
    steps = [(0, 0, ["ceiling"], bri(50)), (10_000, 0, ["ceiling"], bri(80)), (10_000, 0, ["floor"], bri(80))]
    await begin(flat, moment(flat, "film", *steps, (0, 0, ["shelf"], bri(20))))
    await play(flat, "film")
    await flat.set("ceiling", "off")
    await clock.on(15)
    assert flat.lit() == {"floor", "shelf"}  # there is still light in the room, so it goes on without this one
    assert len(asked(flat, "ceiling")) == 1


async def test_whoever_switches_it_all_off_wants_it_dark(flat: House, clock) -> None:
    steps = [(0, 0, ["ceiling", "shelf"], bri(50)), (600_000, 0, ["floor"], bri(80))]
    await begin(flat, moment(flat, "calm", *steps))
    await play(flat, "calm")
    # the group in Home Assistant: one lamp reports after the other
    await flat.set("ceiling", "off")
    assert "until" in shown(flat)["calm"]
    await flat.set("shelf", "off")
    assert "until" not in shown(flat)["calm"] and not now(flat, "calm")
    await clock.on(minutes=20)
    assert flat.lit() == set() and not asked(flat, "floor")


async def test_on_the_way_off_a_hand_only_takes_its_lamp(flat: House, clock) -> None:
    off = [(0, 0, ["ceiling"], "off"), (30_000, 0, ["floor"], "off")]
    on = (0, 0, ["ceiling"], bri(50)), (0, 0, ["floor"], bri(50))
    await begin(flat, moment(flat, "arrive", *on, plays="room", off=off))
    await play(flat, "arrive")
    await play(flat, "arrive", on=False)
    await flat.set("ceiling", "on", brightness=200)
    await flat.set("ceiling", "off")
    await clock.on(40)
    assert flat.lit() == set()


async def test_another_part_of_tars_in_the_middle(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat))
    await play(flat, "film")
    await flat.tars.automatic.async_switch([flat.ids["floor"]], True, "timer", {"brightness_pct": 5})
    flat.calls.clear()
    await clock.on(30)
    assert [names for _, _, names, _ in told(flat)] == [["shelf"]]
    assert flat.why("floor") == "timer"


async def test_two_moments_share_a_lamp(flat: House, clock) -> None:
    first = one_by_one(flat, "film", ("ceiling", "floor", "shelf"))
    second = moment(flat, "dinner", (0, 0, ["floor"], bri(90)), (15_000, 0, ["strip"], bri(90)))
    await begin(flat, first, second)
    await play(flat, "film")
    await clock.on(2)
    await play(flat, "dinner")
    await clock.on(30)
    # the newer one has the lamp, the older one goes on with its others
    assert asked(flat, "floor") == [{"brightness_pct": 90, "transition": 0.0}]
    assert flat.lit() == {"ceiling", "floor", "shelf", "strip"}


async def test_the_same_moment_again_begins_anew(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat))
    await play(flat, "film")
    await clock.on(15)
    flat.calls.clear()
    await play(flat, "film")
    await clock.on(30)
    assert [(second, names) for second, _, names, _ in told(flat, at(12, 0, 15))] == [
        (0, ["ceiling"]),
        (10, ["floor"]),
        (20, ["shelf"]),
    ]


def ceiling_and_floor(flat: House) -> dict[str, Any]:
    """Both at once, and the floor lamp once more later."""
    steps = [(0, 0, ["ceiling"], bri(50)), (0, 0, ["floor"], bri(50)), (10_000, 0, ["floor"], bri(80))]
    return moment(flat, "film", *steps)


async def test_a_lamp_that_is_not_there_at_the_start(flat: House, clock) -> None:
    await begin(flat, ceiling_and_floor(flat))
    await flat.set("floor", "unavailable")
    await play(flat, "film")
    assert flat.lit() == {"ceiling"}
    await flat.set("floor", "off")  # it comes back before its next turn
    await clock.on(15)
    assert flat.lit() == {"ceiling", "floor"} and flat.level("floor") == 80


async def test_a_lamp_that_goes_away_in_the_middle(flat: House, clock) -> None:
    await begin(flat, ceiling_and_floor(flat))
    await play(flat, "film")
    await flat.set("floor", "unavailable")
    await clock.on(15)
    assert len(asked(flat, "floor")) == 1
    await flat.set("floor", "off")  # its power was gone: that is somebody else
    await clock.on(15)
    assert len(asked(flat, "floor")) == 1 and flat.why("floor") is None


async def test_a_lamp_that_fails(flat: House, clock) -> None:
    steps = [(0, 0, ["ceiling", "floor"], bri(50)), (10_000, 0, ["ceiling", "floor"], bri(80))]
    await begin(flat, moment(flat, "film", *steps))
    flat.broken.add("floor")
    await play(flat, "film")
    flat.broken.clear()
    await clock.on(15)
    assert flat.level("ceiling") == flat.level("floor") == 80


# ---------------------------------------------------------------------- long fades


async def test_a_long_fade_comes_in_pieces(flat: House, clock) -> None:
    looks = {"all": {"floor": {"day": 100}}}
    await begin(flat, moment(flat, "calm", (0, 150_000, ["floor"]), looks=looks))
    await flat.begin("follow")
    light = flat.tars.day.light
    await play(flat, "calm")
    assert flat.tars.automatic.following == []  # only at the end of its way
    await clock.on(200)
    pieces = [(second, values) for second, _, _, values in told(flat)]
    assert [(second, values["transition"]) for second, values in pieces] == [(0, 60), (60, 60), (120, 30)]
    levels = [values["brightness_pct"] for _, values in pieces]
    assert levels == [pytest.approx(light.level * share, abs=1) for share in (0.4, 0.8, 1)]
    assert flat.tars.automatic.following == [flat.ids["floor"]]


async def test_a_long_fade_begins_from_how_the_lamp_is(flat: House, clock) -> None:
    await begin(flat, moment(flat, "calm", (0, 120_000, ["floor"], bri(10))))
    await flat.set("floor", "on", brightness=round(90 * 2.55))
    await play(flat, "calm")
    await clock.on(130)
    assert [values["brightness_pct"] for values in asked(flat, "floor")] == [50, 10]


async def test_a_long_fade_out(flat: House, clock) -> None:
    await begin(flat, moment(flat, "calm", (0, 120_000, ["floor"], "off")))
    await flat.set("floor", "on", brightness=round(80 * 2.55))
    await play(flat, "calm")
    await clock.on(130)
    assert [(way, values.get("brightness_pct")) for _, way, _, values in told(flat)] == [("on", 40), ("off", None)]
    assert flat.lit() == set()


async def test_a_hand_is_noticed_in_a_long_fade(flat: House, clock) -> None:
    await begin(flat, moment(flat, "calm", (0, 600_000, ["floor"], bri(100))))
    await play(flat, "calm")
    await clock.on(70)
    await flat.set("floor", "off")
    await clock.on(minutes=20)
    assert len(asked(flat, "floor")) == 2 and flat.lit() == set()
    assert "until" not in shown(flat)["calm"]


# ---------------------------------------------------------------------- after a restart


def evening(flat: House, **more: Any) -> dict[str, Any]:
    """Twenty minutes: the floor lamp gets brighter, the ceiling comes on late, the shelf goes off in the middle."""
    steps = [
        (0, 0, ["shelf"], bri(50)),
        (0, 1_200_000, ["floor"], bri(100)),
        (600_000, 0, ["shelf"], "off"),
        (900_000, 0, ["ceiling"], bri(40)),
    ]
    return moment(flat, "calm", *steps, **more)


async def pause(clock, seconds: float):
    await clock.on(seconds)


async def test_restart_at_once(flat: House, clock) -> None:
    await begin(flat, evening(flat))
    await play(flat, "calm")
    until = shown(flat)["calm"]["until"]
    await flat.restart()
    assert shown(flat)["calm"]["until"] == until
    await clock.to(at(12, 25))
    assert flat.lit() == {"floor", "ceiling"}
    assert flat.level("floor") == 100 and flat.level("ceiling") == 40


async def test_restart_in_the_middle(flat: House, clock) -> None:
    await begin(flat, evening(flat))
    await play(flat, "calm")
    await clock.on(minutes=2)
    flat.calls.clear()
    # five minutes without TARS
    await flat.restart(between=pause(clock, 300))
    assert asked(flat, "floor")[0]["brightness_pct"] == 40  # where it would be by the end of this minute
    await clock.to(at(12, 25))
    assert flat.lit() == {"floor", "ceiling"}
    assert flat.level("floor") == 100 and flat.level("ceiling") == 40
    assert {context.user_id for context in flat.contexts} == {"somebody"}


async def test_restart_after_its_time(flat: House, clock) -> None:
    await begin(flat, evening(flat))
    await play(flat, "calm")
    await clock.on(minutes=2)
    flat.calls.clear()
    await flat.restart(between=pause(clock, 3600))
    await clock.on(minutes=1)
    # only what should have gone off goes off
    assert [(way, names) for _, way, names, _ in told(flat)] == [("off", ["shelf"])]
    assert "until" not in shown(flat)["calm"]


async def test_after_its_time_a_lamp_that_was_used_stays_on(flat: House, clock) -> None:
    await begin(flat, evening(flat))
    await play(flat, "calm")
    await clock.on(minutes=2)

    async def used() -> None:
        await clock.on(3600)
        await flat.set("shelf", "on", brightness=200)

    flat.calls.clear()
    await flat.restart(between=used())
    assert flat.calls == [] and flat.on("shelf")


async def test_a_lamp_that_was_used_during_a_restart_leaves(flat: House, clock) -> None:
    await begin(flat, evening(flat))
    await play(flat, "calm")
    await clock.on(minutes=2)

    async def used() -> None:
        await flat.set("floor", "off")
        await flat.set("ceiling", "on")  # it was still to come

    flat.calls.clear()
    await flat.restart(between=used())
    await clock.to(at(12, 25))
    assert asked(flat, "floor") == [] and asked(flat, "ceiling") == []
    assert flat.lit() == {"ceiling"}


async def test_a_short_one_is_not_kept(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat, gap=20_000))
    await play(flat, "film")
    await flat.restart()
    await clock.on(60)
    assert flat.lit() == {"ceiling"}


# ---------------------------------------------------------------------- settings


async def test_settings_change_in_the_middle(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat))
    await play(flat, "film")
    flat.settings["options"]["choreo"]["moments"] = [one_by_one(flat, lamps=("strip",))]
    await flat.save()
    await clock.on(30)
    assert flat.lit() == {"ceiling", "floor", "shelf"}  # as it began


@pytest.mark.parametrize("change", ["feature", "moment", "room"])
async def test_it_stops_where_it_is(flat: House, clock, change: str) -> None:
    await begin(flat, one_by_one(flat))
    await play(flat, "film")
    if change == "feature":
        flat.settings["features"]["choreo"] = False
    elif change == "moment":
        flat.settings["options"]["choreo"]["moments"] = []
    else:
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "living_room"]
        for placed in flat.settings["devices"].values():
            if placed.get("room") == "living_room":
                del placed["room"]
    await flat.save()
    flat.calls.clear()
    await clock.on(60)
    assert flat.calls == [] and flat.on("ceiling")
    assert choreo(flat)._runs == {} and choreo(flat)._stands == {}


# ---------------------------------------------------------------------- it stands


async def test_it_stands_until_somebody_changes_a_lamp(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat, gap=1000))
    assert not now(flat, "film")
    await play(flat, "film")
    await clock.on(60)
    assert now(flat, "film")
    await flat.set("floor", "on", brightness=30)
    assert not now(flat, "film")


async def test_it_stands_after_a_restart(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat, gap=1000))
    await play(flat, "film")
    await clock.on(60)
    await flat.restart()
    assert now(flat, "film")


async def test_another_part_of_tars_ends_it(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat, gap=1000))
    await play(flat, "film")
    await clock.on(60)
    await flat.tars.automatic.async_switch([flat.ids["floor"]], True, "timer", {"brightness_pct": 50})
    await flat.hass.async_block_till_done()
    assert not now(flat, "film")


async def test_it_stands_until_the_last_of_its_lamps_goes_off(flat: House, clock) -> None:
    steps = [(0, 0, ["ceiling"], bri(50)), (0, 0, ["floor"], "off"), (500, 0, ["ceiling"], "off")]
    await begin(flat, moment(flat, "film", (0, 0, ["shelf"], bri(5)), *steps))
    await flat.set("floor", "on")
    await play(flat, "film")
    await clock.on(5)
    assert flat.lit() == {"shelf"} and now(flat, "film")
    await flat.tars.automatic.async_switch([flat.ids["shelf"]], False, "timer")
    await flat.hass.async_block_till_done()
    assert not now(flat, "film")


async def test_the_light_of_a_room_never_says_now(flat: House) -> None:
    await begin(flat, moment(flat, "arrive", (0, 0, ["ceiling"]), plays="room"))
    await play(flat, "arrive")
    assert "now" not in shown(flat)["arrive"]


async def test_a_new_moment_takes_the_place_of_the_old_one(flat: House) -> None:
    first = moment(flat, "film", (0, 0, ["ceiling"], bri(50)))
    second = moment(flat, "dinner", (0, 0, ["ceiling"], bri(90)))
    await begin(flat, first, second)
    await play(flat, "film")
    await play(flat, "dinner")
    assert now(flat, "dinner") and not now(flat, "film")


# ---------------------------------------------------------------------- nobody at home


async def test_away_only_when_a_person_asks(flat: House, clock) -> None:
    looks = {"all": {"ceiling": {"day": 100}, "floor": bri(20)}}
    await begin(flat, moment(flat, "film", (0, 0, ["ceiling"]), (10_000, 0, ["floor"]), looks=looks))
    await flat.mode("away")
    assert not await play(flat, "film", by=None)
    assert flat.calls == []
    assert await play(flat, "film")
    await clock.on(15)
    assert flat.lit() == {"ceiling", "floor"} and asked(flat, "ceiling")[0]["brightness_pct"] > 1
    assert not held(flat)


async def test_leaving_stops_what_was_started_at_home(flat: House, clock) -> None:
    await begin(flat, one_by_one(flat))
    await play(flat, "film")
    await flat.mode("away")
    flat.calls.clear()
    await clock.on(30)
    assert flat.calls == []


# ---------------------------------------------------------------------- the light of a room as a whole


async def test_a_room_without_a_moment(flat: House) -> None:
    await begin(flat)
    lamps = [flat.ids["ceiling"], flat.ids["floor"]]
    assert choreo(flat).of_room("living_room") is None
    assert choreo(flat).room("living_room", True, lamps=lamps) == lamps
    assert choreo(flat).room("living_room", False) == flat.tars.things.lamps("living_room")


async def test_a_moment_takes_the_room(flat: House) -> None:
    arrive = moment(flat, "arrive", (0, 0, ["ceiling"], bri(50)), plays="room")
    await begin(flat, arrive, moment(flat, "film", (0, 0, ["floor"])))
    assert choreo(flat).of_room("living_room") == "arrive" and choreo(flat).of_room("kitchen") is None
    lamps = [flat.ids["ceiling"], flat.ids["floor"]]
    # on: the moment says what the room looks like. Off: what is not part of it goes off as always
    assert choreo(flat).room("living_room", True, lamps=lamps) == []
    await flat.hass.async_block_till_done()
    assert flat.lit() == {"ceiling"}
    assert choreo(flat).room("living_room", False, lamps=lamps) == [flat.ids["floor"]]
    await flat.hass.async_block_till_done()
    assert flat.lit() == set()


async def test_a_lamp_that_moved_to_another_room_is_left_out(flat: House) -> None:
    arrive = moment(flat, "arrive", (0, 0, ["ceiling", "counter"], bri(50)), plays="room")
    film = moment(flat, "film", (0, 0, ["ceiling", "counter"], bri(50)))
    await begin(flat, arrive, film)
    assert choreo(flat).lamps_of("arrive") == [flat.ids["ceiling"]]
    assert len(choreo(flat).lamps_of("film")) == 2  # one somebody asks for may reach anywhere


# ---------------------------------------------------------------------- what the interface gets


async def test_what_is_shown(flat: House) -> None:
    looks = {"all": {"ceiling": bri(50), "floor": {"off": True}, "strip": bri(9)}}
    night = {"night": {"ceiling": {"off": True}}}
    arrive = moment(flat, "zulu", (0, 0, ["ceiling"]), (500, 0, ["floor", "strip"]), plays="room", looks=looks | night)
    film = moment(flat, "beta", (100, 20_000, ["ceiling"], bri(10)))
    dinner = moment(flat, "alpha", (0, 0, ["counter"]), room="kitchen")
    await begin(flat, film, dinner, arrive)
    listed = choreo(flat).shown(lambda _: True)["moments"]
    assert [found["id"] for found in listed] == ["zulu", "alpha", "beta"]  # the light of a room first, then by name
    ceiling, floor, strip = (flat.ids[name] for name in ("ceiling", "floor", "strip"))
    zulu = listed[0]
    assert zulu["on"] == {ceiling: 0, strip: 500}  # the floor lamp does not light up
    assert set(zulu["off"]) == {ceiling, strip, floor} and "off" not in listed[1]
    assert zulu | {"on": 0, "off": 0} == {
        "id": "zulu",
        "name": "Zulu",
        "icon": "film",
        "room": "living_room",
        "plays": "room",
        "on": 0,
        "off": 0,
    }
    # somebody who may see only the kitchen
    counter = flat.entity("counter")
    assert [found["id"] for found in choreo(flat).shown(lambda entity: entity == counter)["moments"]] == ["alpha"]
    await play(flat, "beta")
    until = datetime.fromisoformat(shown(flat)["beta"]["until"])
    assert until.astimezone(UTC) == at(12, 0, 20).astimezone(UTC) + timedelta(milliseconds=100)


async def test_no_until_for_a_short_one(flat: House) -> None:
    await begin(flat, one_by_one(flat, gap=1000))
    await play(flat, "film")
    assert "until" not in shown(flat)["film"]


# ---------------------------------------------------------------------- nothing is left behind


async def test_stopping_leaves_nothing(flat: House, clock) -> None:
    before = listeners(flat.hass)
    await begin(flat, evening(flat))
    await play(flat, "calm")
    choreo(flat).try_out(evening(flat), True, 0, PERSON)
    await clock.on(5)
    await flat.stop()
    assert timers(flat.hass) == 0 and listeners(flat.hass) == before
    flat.calls.clear()
    await clock.on(minutes=30)
    assert flat.calls == []


# ---------------------------------------------------------------------- the bridge


class Bridge:
    """What tars.hue does, without a bridge: all cues that begin together go in one message."""

    def __init__(self, house: House, works: bool = True) -> None:
        self.house, self.works = house, works
        self.asked: list[tuple[str, bool, str | None, int]] = []
        self.played: list[list[str]] = []
        house.tars.hue.waves = self.waves

    def waves(self, key: str, on: bool, phase: str | None, cues: list[Any]) -> list[Wave]:
        self.asked.append((key, on, phase, len(cues)))
        starts = sorted({cue.at for cue in cues})
        found = []
        for start in starts:
            together = [cue for cue in cues if cue.at == start]
            if len(together) >= 2:
                found.append(Wave(together, self.message(together)))
        return found

    def message(self, cues: list[Any]):
        async def send() -> bool:
            self.played.append(sorted(self.name(cue.lamp) for cue in cues))
            if not self.works:
                return False
            for cue in cues:
                name = self.name(cue.lamp)
                level = {"brightness": round((cue.look.level or 0) * 2.55)} if cue.look.on else {}
                self.house._put(name, "on" if cue.look.on else "off", Context(), level)
            return True

        return send

    def name(self, lamp: str) -> str:
        return next(name for name, known in self.house.ids.items() if known == lamp)


def together(flat: House) -> dict[str, Any]:
    steps = [(0, 400, ["ceiling", "floor"], bri(50)), (10_000, 400, ["shelf", "strip"], bri(50))]
    return moment(flat, "film", *steps)


async def test_a_wave_starts_the_lamps(flat: House, clock) -> None:
    await begin(flat, together(flat))
    bridge = Bridge(flat)
    await play(flat, "film")
    await clock.on(15)
    assert bridge.played == [["ceiling", "floor"], ["shelf", "strip"]]
    assert flat.calls == []  # the bridge did it all
    assert bridge.asked == [("film", True, "day", 4)]  # once, with everything
    assert flat.why("ceiling") == flat.why("strip") == "choreo" and now(flat, "film")
    # what the lamps report afterwards is no hand
    await clock.on(60)
    assert flat.why("ceiling") == "choreo"


async def test_a_wave_that_fails(flat: House, clock) -> None:
    await begin(flat, together(flat))
    bridge = Bridge(flat, works=False)
    await play(flat, "film")
    assert flat.lit() == {"ceiling", "floor"}  # the normal way, at once
    await clock.on(15)
    assert flat.lit() == {"ceiling", "floor", "shelf", "strip"}
    assert [names for _, _, names, _ in told(flat)] == [["ceiling", "floor"], ["shelf", "strip"]]
    assert len(bridge.played) == 2 and now(flat, "film")


async def test_a_wave_leaves_out_who_has_been_touched(flat: House, clock) -> None:
    await begin(flat, together(flat))
    bridge = Bridge(flat)
    await play(flat, "film")
    await flat.set("shelf", "on", brightness=10)
    await clock.on(15)
    assert bridge.played == [["ceiling", "floor"]]
    assert [names for _, _, names, _ in told(flat)] == [["strip"]]
    assert flat.level("shelf") == 4


async def test_a_wave_where_one_lamp_may_not_be_switched(flat: House) -> None:
    await begin(flat, together(flat))
    bridge = Bridge(flat)
    await flat.set("floor", "unavailable")
    await play(flat, "film")
    assert bridge.played == [] and flat.lit() == {"ceiling"}
    assert flat.why("floor") is None


async def test_what_is_tried_never_reaches_the_bridge(flat: House) -> None:
    await begin(flat, together(flat))
    bridge = Bridge(flat)
    choreo(flat).try_out(together(flat), True, 0, PERSON)
    await flat.hass.async_block_till_done()
    assert bridge.asked == [] and flat.lit() == {"ceiling", "floor"}


# ---------------------------------------------------------------------- trying it out


async def test_trying_out_and_taking_it_back(flat: House, clock) -> None:
    await begin(flat)
    await flat.set("ceiling", "on", brightness=round(70 * 2.55), color_temp_kelvin=3000, color_mode="color_temp")
    draft = moment(flat, "draft", (0, 0, ["ceiling", "floor"], bri(10)))
    assert choreo(flat).try_out(draft, True, 0, PERSON)
    await flat.hass.async_block_till_done()
    assert flat.level("ceiling") == 10 and flat.lit() == {"ceiling", "floor"}
    assert shown(flat) == {}  # what is tried is not there for anybody else
    # a second try does not forget how it was before the first
    other = moment(flat, "draft", (0, 0, ["ceiling"], bri(90)))
    choreo(flat).try_out(other, True, 0, PERSON)
    await flat.hass.async_block_till_done()
    assert choreo(flat).back(PERSON)
    await flat.hass.async_block_till_done()
    assert flat.level("ceiling") == 70 and flat.lit() == {"ceiling"}
    assert flat.now("ceiling").attributes["color_temp_kelvin"] == 3000
    assert flat.contexts[-1].user_id == "somebody"
    assert not choreo(flat).back(PERSON)
    assert not held(flat)


async def test_the_way_back_is_forgotten_after_an_hour(flat: House, clock) -> None:
    await begin(flat)
    choreo(flat).try_out(moment(flat, "draft", (0, 0, ["ceiling"], bri(10))), True, 0, PERSON)
    await clock.on(minutes=59)
    await flat.restart()
    await clock.on(minutes=2)
    assert not choreo(flat).back(PERSON) and flat.on("ceiling")


async def test_trying_out_from_the_middle(flat: House, clock) -> None:
    await begin(flat)
    steps = [(0, 0, ["ceiling"], bri(50)), (0, 100_000, ["floor"], bri(100)), (90_000, 0, ["shelf"], bri(30))]
    draft = moment(flat, "draft", *steps)
    choreo(flat).try_out(draft, True, 50_000, PERSON)
    await flat.hass.async_block_till_done()
    assert flat.lit() == {"ceiling", "floor"}
    assert flat.level("floor") == 60  # where it is at the end of this piece
    await clock.on(45)
    assert flat.lit() == {"ceiling", "floor", "shelf"}
    await clock.on(60)
    assert flat.level("floor") == 100


async def test_trying_out_another_time_of_day_never_follows(flat: House, clock) -> None:
    await begin(flat)
    await flat.begin("follow")
    draft = moment(flat, "draft", (0, 0, ["floor"]), looks={"all": {"floor": {"day": 100}}})
    night = flat.settings["house"]["curve"]["night"]
    choreo(flat).try_out(draft, True, 0, PERSON, "night")
    await flat.hass.async_block_till_done()
    assert asked(flat, "floor") == [
        {"brightness_pct": night["level"], "color_temp_kelvin": night["kelvin"], "transition": 0.0}
    ]
    assert flat.tars.automatic.following == []
    flat.calls.clear()
    choreo(flat).try_out(draft, True, 0, PERSON)  # nor does the light of now
    await flat.hass.async_block_till_done()
    assert flat.tars.automatic.following == []
    await clock.to(at(22))
    assert len(flat.calls) == 1


async def test_trying_out_is_not_saved(flat: House, clock) -> None:
    await begin(flat)
    choreo(flat).try_out(evening(flat), True, 0, PERSON)
    await flat.restart()
    flat.calls.clear()
    await clock.on(minutes=30)
    assert flat.calls == []


async def test_how_the_lamps_look(flat: House) -> None:
    await begin(flat)
    await flat.set("ceiling", "on", brightness=128, color_mode="xy", hs_color=(0, 100))
    await flat.set("floor", "on", brightness=255, color_mode="color_temp", color_temp_kelvin=2700)
    await flat.set("shelf", "off")
    await flat.set("strip", "unavailable")
    ids = flat.ids
    assert choreo(flat).look([ids["ceiling"], ids["floor"], ids["shelf"], ids["strip"], "nothing"]) == {
        ids["ceiling"]: {"bri": 50, "rgb": [255, 0, 0]},
        ids["floor"]: {"bri": 100, "kelvin": 2700},
        ids["shelf"]: {"off": True},
    }


async def test_the_settings_are_not_changed_by_playing(flat: House) -> None:
    film = moment(flat, "film", (0, 0, ["ceiling"], bri(50)))
    await begin(flat, film)
    before = copy.deepcopy(flat.tars.store.settings)
    await play(flat, "film")
    assert flat.tars.store.settings == before


# ---------------------------------------------------------------------- tars.play


@pytest.fixture
def actions(flat: House, monkeypatch: pytest.MonkeyPatch) -> House:
    services.async_register(flat.hass)
    monkeypatch.setattr(services, "_running", lambda _hass: flat.tars)
    return flat


async def act(flat: House, by: Context | None = None, **data: Any) -> None:
    await flat.hass.services.async_call("tars", "play", data, blocking=True, context=by or Context())
    await flat.hass.async_block_till_done()


async def user(flat: House, *lamps: str, control: bool = True, group: str = GROUP_ID_USER) -> Context:
    """The context of somebody who may see and switch these lamps and nothing else. Without any: what the group may."""
    made = await flat.hass.auth.async_create_user("Somebody", group_ids=[group])
    if lamps:
        entities = {flat.entity(lamp): {"read": True, "control": control} for lamp in lamps}
        made.__dict__["permissions"] = PolicyPermissions({"entities": {"entity_ids": entities}}, made.perm_lookup)
    return Context(user_id=made.id)


async def playable(flat: House) -> None:
    await flat.hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    arrive = moment(flat, "arrive", (0, 0, ["ceiling"], bri(50)), plays="room")
    film = moment(flat, "film", (0, 0, ["strip", "floor"], bri(30)), name="Film night")
    await begin(flat, arrive, film, motion={"rooms": ["living_room"]})
    await flat.begin("motion")


@pytest.mark.parametrize("name", ["film", "Film night", "FILM NIGHT"])
async def test_the_action_takes_a_name_or_an_id(actions: House, name: str) -> None:
    await playable(actions)
    await act(actions, moment=name)
    assert actions.lit() == {"strip", "floor"}


async def test_the_action_for_a_room(actions: House) -> None:
    await playable(actions)
    await act(actions, room="Living room")
    assert actions.lit() == {"ceiling"}
    await act(actions, room=["living_room"], on=False)
    assert actions.lit() == set()
    await act(actions, room="kitchen")  # no moment: all of it, with the light of the day
    assert actions.lit() == {"counter"} and actions.tars.automatic.following == [actions.ids["counter"]]


async def test_the_action_without_a_person_is_an_automation(actions: House) -> None:
    await playable(actions)
    await actions.tars.hold.async_hold(["living_room"], "night")
    await act(actions, moment="film")
    assert actions.lit() == set()
    await act(actions, await user(actions), moment="film")
    assert actions.lit() == {"strip", "floor"}


async def test_a_button_that_an_automation_passes_on_is_a_person(actions: House) -> None:
    await playable(actions)
    await actions.tars.hold.async_hold(["living_room"], "night")
    button, pressed = Context(), Context()
    actions.tars.automatic.by_hand.add("automation.button")
    actions.hass.bus.async_fire("automation_triggered", {"entity_id": "automation.button"}, context=pressed)
    actions.hass.bus.async_fire("automation_triggered", {"entity_id": "automation.night"}, context=button)
    await act(actions, button, moment="film")
    assert actions.lit() == set()
    await act(actions, pressed, moment="film")
    assert actions.lit() == {"strip", "floor"}


@pytest.mark.parametrize(
    ("data", "key"),
    [({"moment": "nothing"}, "unknown_moment"), ({"room": "attic"}, "unknown_room")],
)
async def test_the_action_says_what_it_does_not_know(actions: House, data: dict[str, Any], key: str) -> None:
    await playable(actions)
    with pytest.raises(ServiceValidationError) as error:
        await act(actions, **data)
    assert error.value.translation_key == key


async def test_the_action_takes_one_of_both(actions: House) -> None:
    await playable(actions)
    for data in ({}, {"moment": "film", "room": "kitchen"}, {"moment": "film", "speed": 2}):
        with pytest.raises(vol.Invalid):
            await act(actions, **data)
    assert actions.calls == []


async def test_the_action_while_moments_are_off(actions: House) -> None:
    await playable(actions)
    actions.settings["features"]["choreo"] = False
    await actions.save()
    with pytest.raises(ServiceValidationError) as error:
        await act(actions, moment="film")
    assert error.value.translation_key == "moments_off"
    await act(actions, room="kitchen")  # the light of a room is still there
    assert actions.lit() == {"counter"}


@pytest.mark.parametrize("data", [{"moment": "film"}, {"room": "living_room"}])
async def test_the_action_needs_a_lamp_this_person_may_switch(actions: House, data: dict[str, Any]) -> None:
    await playable(actions)
    for context in (
        await user(actions, "counter"),
        await user(actions, "strip", "floor", "ceiling", control=False),
        await user(actions, group=GROUP_ID_READ_ONLY),
    ):
        with pytest.raises(Unauthorized):
            await act(actions, context, **data)
    assert actions.calls == []


async def test_the_action_only_switches_what_this_person_may(actions: House) -> None:
    await playable(actions)
    await act(actions, await user(actions, "floor"), moment="film")
    assert actions.lit() == {"floor"}
    await act(actions, await user(actions, "shelf"), room="living_room")
    assert actions.lit() == {"floor", "shelf"}  # the moment of the room has none of these


async def test_no_room_is_switched_if_one_is_not_allowed(actions: House) -> None:
    await playable(actions)
    with pytest.raises(Unauthorized):
        await act(actions, await user(actions, "counter"), room=["kitchen", "living_room"])
    assert actions.calls == []
