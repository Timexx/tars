"""The scenes of each room: which ones there are, in which order they stand, and light that somebody has saved as one.

See docs/home.md. The names people give their scenes stay in Home Assistant, in a store of their own.
"""

from __future__ import annotations

import asyncio
import copy
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, cast

from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_now

from .const import DOMAIN
from .features.moments import packed, unpacked
from .hue import OWN as OF_THE_BRIDGE
from .layers.automatic import counts_as_lamp
from .proposal_forms import labels
from .scene_looks import Looks, colours, looks_of
from .settings import Settings

if TYPE_CHECKING:
    from .features.choreo import Choreo
    from .runtime import Tars

type Json = dict[str, Any]

STORE: Final = f"{DOMAIN}.scenes"
# so many stand on the page of a room that nobody has sorted, the others are under "more"
FIRST: Final = 8
MOST_SCENES: Final = 300
# places of one room that are remembered, also of scenes that are not there right now
MOST_PLACES: Final = 500
# scenes that were deleted since the start and can be brought back
MOST_DELETED: Final = 20


@dataclass(slots=True)
class Tile:
    """What a room shows for a scene. Scenes of the same name in the same Hue room or zone are one."""

    # the entities, and what each is called in a saved order
    ids: list[str]
    keys: list[str]
    name: str
    # the entities of its lamps, by the scene they belong to
    lamps: dict[str, list[str]]
    # other rooms in which it switches something
    also: list[str] = field(default_factory=list)
    # the Hue zone, where it does not cover the room
    part: str | None = None
    # somebody has saved it in TARS
    own: str | None = None
    group: str | None = None
    # what each of its scenes makes of its lamps, by entity
    looks: dict[str, Looks] = field(default_factory=dict)


@dataclass(slots=True)
class Places:
    """The order of a room: on its page, and under "more"."""

    top: list[str]
    more: list[str]


class Scenes:
    """What people have saved, and where they want which scene."""

    def __init__(self, tars: Tars) -> None:
        self.tars, self.hass = tars, tars.hass
        self._store: Store[Json] = Store(self.hass, 1, STORE, private=True, atomic_writes=True)
        self._data: Json = {"scenes": {}, "order": {}}
        self._deleted: dict[str, Json] = {}
        self._lock = asyncio.Lock()
        self._listeners: dict[Callable[[], None], None] = {}

    async def async_load(self) -> None:
        self._data |= await self._store.async_load() or {}

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    async def _async_keep(self, data: Json) -> None:
        """First on disk, so that what people see is what survives a restart."""
        await self._store.async_save(data)
        self._data = data
        for listener in list(self._listeners):
            listener()

    @property
    def saved(self) -> Mapping[str, Json]:
        """What somebody has saved, by id: `name`, `room` and the `looks` of its lamps."""
        return self._data["scenes"]

    def places(self, room: str) -> Places | None:
        found = self._data["order"].get(room)
        return Places(found["top"], found["more"]) if found else None

    @property
    def _choreo(self) -> Choreo:
        return cast("Choreo", self.tars.features["choreo"])

    # ------------------------------------------------------------------ light that somebody saves

    def _now(self, rooms: Iterable[str], mine: Callable[[str], bool]) -> dict[str, Any]:
        """How the lamps of these rooms look. Those that can't be reached, or are not `mine`, are left out."""
        things = self.tars.things
        return {
            lamp: packed(look)
            for room in rooms
            for lamp in things.lamps(room)
            if (entity_id := things.entity(lamp)) and mine(entity_id)
            if (look := self._choreo.look_of_lamp(lamp, effects=True))
        }

    async def async_save(self, room: str, name: str, others: Sequence[str], mine: Callable[[str], bool]) -> str | None:
        """Save the light of a room, and of `others`, the way it is now. None if nothing is lit, or there are too many."""
        looks = self._now(dict.fromkeys((room, *others)), mine)
        here = [look for lamp, look in looks.items() if self.tars.things.room_of(lamp) == room]
        if not any(look[0] for look in here) or len(self.saved) >= MOST_SCENES:
            return None
        scene = ulid_now().lower()
        async with self._lock:
            data = copy.deepcopy(self._data)
            data["scenes"][scene] = {"name": name, "room": room, "looks": looks}
            await self._async_keep(data)
        return scene

    def lamps_of(self, scene: str) -> list[str]:
        """The entities of its lamps that are there."""
        looks = (self.saved.get(scene) or self._deleted.get(scene) or {}).get("looks", {})
        return [entity_id for lamp in looks if (entity_id := self.tars.things.entity(lamp))]

    async def async_rename(self, scene: str, name: str) -> bool:
        return await self._async_change(scene, lambda saved: {**saved, "name": name})

    async def async_take_light(self, scene: str, mine: Callable[[str], bool]) -> bool:
        """It becomes the light of now, in the rooms it is for. Lamps that are not `mine` stay as they were saved."""
        if (saved := self.saved.get(scene)) is None:
            return False
        rooms = dict.fromkeys(room for lamp in saved["looks"] if (room := self.tars.things.room_of(lamp)))
        looks = self._now(rooms, mine)
        if not any(look[0] for look in looks.values()):
            return False
        return await self._async_change(scene, lambda saved: {**saved, "looks": {**saved["looks"], **looks}})

    async def async_delete(self, scene: str) -> bool:
        if (saved := self.saved.get(scene)) is None:
            return False
        self._deleted[scene] = saved
        while len(self._deleted) > MOST_DELETED:
            del self._deleted[next(iter(self._deleted))]
        return await self._async_change(scene, lambda _: None)

    async def async_bring_back(self, scene: str) -> bool:
        """Take back that it was deleted. It gets its old place, which is still remembered."""
        if (saved := self._deleted.pop(scene, None)) is None or len(self.saved) >= MOST_SCENES:
            return False
        async with self._lock:
            data = copy.deepcopy(self._data)
            data["scenes"].setdefault(scene, saved)
            await self._async_keep(data)
        return True

    async def _async_change(self, scene: str, change: Callable[[Json], Json | None]) -> bool:
        async with self._lock:
            data = copy.deepcopy(self._data)
            if (saved := data["scenes"].pop(scene, None)) is None:
                return False
            if changed := change(saved):
                data["scenes"][scene] = changed
            await self._async_keep(data)
        return True

    @callback
    def play(self, scene: str, *, by: Context | None) -> bool:
        """Like a light moment: a person gets it in any case, an automation only where nobody is in charge."""
        if (saved := self.saved.get(scene)) is None:
            return False
        looks = {lamp: unpacked(look) for lamp, look in saved["looks"].items() if self.tars.things.device(lamp)}
        return self._choreo.show(looks, by=by)

    # ------------------------------------------------------------------ for an AI, see docs/ai.md

    def told(self, settings: Settings, found: Json) -> dict[str, list[Json]]:
        """The scenes of each room in their order, each with a name that is there only once. Of those saved in TARS also
        how their lamps look."""
        result: dict[str, list[Json]] = {}
        for room, tiles in scenes_of(self.hass, settings, found, self.saved).items():
            top, more = arrange(tiles, self.places(room))
            names = labels([{"name": f"{tile.name} ({tile.part})" if tile.part else tile.name} for tile in (*top, *more)])
            result[room] = [
                {
                    "id": tile.ids[0],
                    "label": label,
                    "name": tile.name,
                    **({"more": True} if number >= len(top) else {}),
                    **({"own": tile.own, "light": self.saved[tile.own]["looks"]} if tile.own else {}),
                }
                for number, (tile, label) in enumerate(zip((*top, *more), names, strict=True))
            ]
        return result

    def copy(self) -> Json:
        """Everything as it is now, for taking back what comes next."""
        return copy.deepcopy(self._data)

    async def async_take(self, changes: Json, settings: Settings, found: Json) -> Json | None:
        """What a person has said yes to, see `scene_changes` in proposal.py. All of it, or nothing: None."""
        tiles = {tile.ids[0]: tile for each in scenes_of(self.hass, settings, found, self.saved).values() for tile in each}
        async with self._lock:
            data = copy.deepcopy(self._data)
            if len(data["scenes"]) + len(changes["new"]) > MOST_SCENES:
                return None
            for scene, change in changes["saved"].items():
                if (saved := data["scenes"].pop(scene, None)) is None:
                    return None
                if change is not None:
                    data["scenes"][scene] = {**saved, **change}
            keys: dict[str, list[str]] = {}
            for number, new in enumerate(changes["new"]):
                scene = ulid_now().lower()
                data["scenes"][scene] = new
                keys[f"new/{number}"] = [f"own/{scene}"]
            for room, order in changes["sort"].items():
                old = self.places(room)
                parts = Places(*([key for ref in order[part] for key in keys.get(ref) or tiles[ref].keys if ref in keys or ref in tiles] for part in ("top", "more")))
                known = {*parts.top, *parts.more, *(f"own/{scene}" for scene, change in changes["saved"].items() if change is None)}
                if old:
                    _slip_in(old.top, parts.top, known)
                    _slip_in(old.more, parts.more, known)
                data["order"][room] = {"top": parts.top[:MOST_PLACES], "more": parts.more[: max(0, MOST_PLACES - len(parts.top))]}
            await self._async_keep(data)
            return copy.deepcopy(data)

    async def async_take_back(self, before: Json, after: Json) -> bool:
        """As it was before a proposal. Not if somebody has changed a scene since: what they did stays."""
        async with self._lock:
            if self._data != after:
                return False
            await self._async_keep(copy.deepcopy(before))
        return True

    # ------------------------------------------------------------------ their order

    async def async_sort(self, room: str, tiles: Sequence[Tile], top: Sequence[str], more: Sequence[str]) -> None:
        """Somebody has sorted a room. `top` and `more` are entities. What they leave out keeps its place: that is not
        there right now, somebody else has only just saved it, or this person may not see it.
        """
        async with self._lock:
            old = _all_places(tiles, self.places(room))
            keys = {entity_id: tile.keys for tile in tiles for entity_id in tile.ids}
            seen: set[str] = set()

            def named(ids: Sequence[str]) -> list[str]:
                found = [key for entity_id in ids for key in keys.get(entity_id, ()) if key not in seen]
                unique = list(dict.fromkeys(found))
                seen.update(unique)
                return unique

            new = Places(named(top), named(more))
            for before, after in ((old.top, new.top), (old.more, new.more)):
                _slip_in(before, after, seen)
            data = copy.deepcopy(self._data)
            rooms = {each["id"] for each in (self.tars.store.settings or {"rooms": []})["rooms"]}
            order = {each: places for each, places in data["order"].items() if each in rooms}
            room_for = max(0, MOST_PLACES - len(new.top))
            order[room] = {"top": new.top[:MOST_PLACES], "more": new.more[:room_for]}
            await self._async_keep({**data, "order": order})


def _slip_in(before: Sequence[str], after: list[str], known: set[str]) -> None:
    """Whatever is missing in `after` comes behind the one it stood behind, if that is still in this part."""
    last: str | None = None
    for key in before:
        if key not in known:
            after.insert(after.index(last) + 1 if last in after else 0, key)
            known.add(key)
        if key in after:
            last = key


def _by_name(tile: Tile) -> tuple[Any, ...]:
    return (tile.part is not None, tile.name.casefold(), tile.ids[0])


def arrange(tiles: Sequence[Tile], places: Places | None) -> tuple[list[Tile], list[Tile]]:
    """What stands on the page of a room, and what is under "more"."""
    fresh = sorted(tiles, key=_by_name)
    if places is None:
        return fresh[:FIRST], fresh[FIRST:]
    of_key = {key: tile for tile in tiles for key in tile.keys}
    placed: list[Tile] = []

    def take(keys: Sequence[str]) -> list[Tile]:
        found = []
        for key in keys:
            if (tile := of_key.get(key)) and not any(tile is other for other in placed):
                placed.append(tile)
                found.append(tile)
        return found

    top, more = take(places.top), take(places.more)
    # New ones move nothing: one that somebody has saved here is wanted here, and so comes last on the page of the room.
    # What another app has made waits at the beginning of the others.
    new = [tile for tile in fresh if not any(tile is other for other in placed)]
    return [*top, *(tile for tile in new if tile.own)], [*(tile for tile in new if not tile.own), *more]


def _all_places(tiles: Sequence[Tile], places: Places | None) -> Places:
    """The order of now, with the places of what is not there."""
    top, more = arrange(tiles, places)
    now = Places([key for tile in top for key in tile.keys], [key for tile in more for key in tile.keys])
    if places:
        known = {*now.top, *now.more}
        _slip_in(places.top, now.top, known)
        _slip_in(places.more, now.more, known)
    return now


# ---------------------------------------------------------------- what there is


@callback
def scenes_of(hass: HomeAssistant, settings: Settings, found: Json, saved: Mapping[str, Json]) -> dict[str, list[Tile]]:
    """Every scene, by the room it belongs to: the one with most of its lamps.

    A Hue scene belongs where the lamps of its Hue room or zone are. Another scene that lists its lamps belongs where
    those are. Whatever that doesn't settle goes by the area of the scene.
    """
    registry, devices = er.async_get(hass), dr.async_get(hass)
    rooms = {room["id"]: number for number, room in enumerate(settings["rooms"])}

    main: dict[str, str] = {}  # lamp -> entity
    room_of: dict[str, str] = {}  # lamp -> room
    lamp_at: dict[str, str] = {}  # entity -> lamp
    wanted: dict[str, set[str]] = {}  # room -> the lamps a zone needs to cover all of it
    for device in found["devices"]:
        placed = settings["devices"].get(device["id"])
        if placed is None or device["kind"] not in ("light", "plug"):
            continue
        if not counts_as_lamp(device["entities"]["main"], placed):
            continue
        lamp = device["id"]
        main[lamp] = device["entities"]["main"]
        for entity_id in (main[lamp], *device.get("segments", ())):
            lamp_at[entity_id] = lamp
        if (room := placed.get("room")) in rooms:
            room_of[lamp] = room
            if not placed.get("hidden"):
                wanted.setdefault(room, set()).add(lamp)

    light_groups: dict[str, list[str]] = {}  # entity of a group -> its lamps
    hue_groups: dict[str, Json] = {}  # Hue device -> its room or zone
    for group in found["groups"]:
        entry = registry.async_get(group["id"])
        light_groups[entry.entity_id if entry else group["id"]] = group["members"]
        if group["source"].startswith("hue_") and entry and entry.device_id:
            hue_groups[entry.device_id] = group

    def spread(lamps: Iterable[str]) -> list[str]:
        """The rooms of these lamps, first the one with most of them. A hidden lamp counts only among its like."""
        placed = [lamp for lamp in dict.fromkeys(lamps) if lamp in room_of]
        shown = [lamp for lamp in placed if lamp in wanted.get(room_of[lamp], ())]
        count = Counter(room_of[lamp] for lamp in shown or placed)
        return sorted(count, key=lambda room: (-count[room], rooms[room]))

    result: dict[str, list[Tile]] = {}
    for state in hass.states.async_all("scene"):
        entry = registry.async_get(state.entity_id)
        if (entry and (entry.hidden or entry.disabled)) or state.attributes.get("restored"):
            continue
        name, group, part, lamps, at, own = state.name.strip(), None, None, [], [], None
        # light moments are shown as what they are, and what TARS keeps on a Hue Bridge is nobody's scene
        if entry and entry.platform == DOMAIN:
            own = own_id(entry.unique_id)
            if (mine := saved.get(own or "")) is None:
                continue
            name, lamps = mine["name"], [lamp for lamp in mine["looks"] if lamp in main]
            at = spread(lamps)
            if mine["room"] in at:  # where it was saved
                at = [mine["room"], *(room for room in at if room != mine["room"])]
            if not at:
                continue
        elif entry and entry.platform == "hue" and entry.unique_id in hass.data.get(OF_THE_BRIDGE, ()):
            continue
        if entry and entry.platform == "hue" and (group := hue_groups.get(entry.device_id or "")):
            lamps = [lamp for lamp in group["members"] if lamp in main]
            at = spread(lamps)
            if len(at) == 1 and group["source"] == "hue_zone" and not wanted.get(at[0], set()) <= set(lamps):
                part = group["name"]

        if not at:
            listed = state.attributes.get("entity_id") or ()
            lamps = [
                lamp
                for entity_id in listed
                for lamp in light_groups.get(entity_id, [lamp_at.get(entity_id)])
                if lamp in main
            ]
            at = spread(lamps)

        device = devices.async_get(entry.device_id) if entry and entry.device_id else None
        if not at:
            area = entry.area_id if entry else None
            if not area and device:
                area = dr.async_get_effective_area_id(hass, device)
            # a room that was taken over from an area has the id of the area
            if area not in rooms or not ar.async_get(hass).async_get_area(area):
                continue
            at, lamps = [area], list(wanted.get(area, ()))

        # Home Assistant puts the name of the Hue room or zone in front, which is said by where the scene is shown
        prefix = ((device.name_by_user or device.name) if device and not own else "") or ""
        if prefix and name[: len(prefix) + 1].casefold() == f"{prefix} ".casefold():
            name = name[len(prefix) + 1 :].strip()
        key = f"own/{own}" if own else entry.id if entry else state.entity_id
        tile = Tile([state.entity_id], [key], name, {state.entity_id: [main[lamp] for lamp in lamps]}, at[1:], part, own)
        if group:
            tile.group = group["name"]
        tile.looks[state.entity_id] = (
            {main[lamp]: [unpacked(saved[own]["looks"][lamp])] for lamp in lamps}
            if own
            else looks_of(hass, state.entity_id, entry)
        )
        _add(result.setdefault(at[0], []), tile)

    for tiles in result.values():
        for tile in tiles:
            pairs = sorted(zip(tile.ids, tile.keys, strict=True))
            tile.ids, tile.keys = [entity_id for entity_id, _ in pairs], [key for _, key in pairs]
        # two zones across the same rooms, each with a scene of this name: then the zone says which one it is
        names = Counter((tile.name.casefold(), tuple(tile.also)) for tile in tiles if tile.also)
        for tile in tiles:
            if tile.also and tile.group and names[tile.name.casefold(), tuple(tile.also)] > 1:
                tile.part = tile.group
    return result


def _add(tiles: list[Tile], tile: Tile) -> None:
    """Hue can have several scenes of one name in a room. For people they are one, the last used counts."""
    for other in tiles:
        same = (other.name.casefold(), other.part, other.also) == (tile.name.casefold(), tile.part, tile.also)
        # across rooms only within one Hue room or zone, within one room the part says enough
        if same and tile.group and other.group and (not tile.also or tile.group == other.group):
            other.ids += tile.ids
            other.keys += tile.keys
            other.lamps |= tile.lamps
            other.looks |= tile.looks
            return
    tiles.append(tile)


@callback
def shown(tiles: Sequence[Tile], places: Places | None, sees: Callable[[str], bool], rooms: Mapping[str, Any]) -> list[Json]:
    """The scenes of a room for one person, in their order. Twin: `HomeScene` in frontend/src/core/home.ts.

    A scene names what it switches, so somebody who may see none of that doesn't hear of it. `rooms`: the devices this
    person sees in each of them, so that nobody hears of a room they know nothing of.
    """
    result: list[Json] = []
    top, more = arrange(tiles, places)
    for tile in (*top, *more):
        ids = [
            entity_id
            for entity_id in tile.ids
            if sees(entity_id) and (not (lamps := tile.lamps[entity_id]) or any(sees(lamp) for lamp in lamps))
        ]
        if not ids:
            continue
        scene: Json = {"id": ids[0], "name": tile.name}
        if tile.part:
            scene["part"] = tile.part
        if len(ids) > 1:
            scene["twins"] = ids[1:]
        if also := [room for room in tile.also if rooms.get(room)]:
            scene["also"] = also
        if tile.own:
            scene["own"] = tile.own
        if any(tile is other for other in more):
            scene["more"] = True
        # only of lamps this person may see
        looks = tile.looks.get(ids[0], {})
        if found := colours(look for lamp, each in looks.items() if sees(lamp) for look in each):
            scene["colors"] = found
        result.append(scene)
    return result


# ---------------------------------------------------------------- names of entities

# the unique id of a scene that somebody has saved. Light moments have the plain id of the settings.
_PREFIX: Final = "scene/"


def unique_id(scene: str) -> str:
    return _PREFIX + scene


def own_id(unique: str) -> str | None:
    return unique.removeprefix(_PREFIX) if unique.startswith(_PREFIX) else None
