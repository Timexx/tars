"""Turns the facts about an automation, and what really happened, into a verdict."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from statistics import median
from typing import Any, Final

from homeassistant.util import dt as dt_util

from . import words
from .read import WEEK, Effect, Facts, Home, Switching, Trigger

LATELY: Final = timedelta(days=10)
EXPLAINS: Final = timedelta(seconds=60)
"""An unknown change right after a known one is its echo, not somebody else."""
TOGETHER: Final = timedelta(seconds=60)
"""Changes this close belong to the same run."""
PATTERN: Final = 3
MOTION: Final = frozenset(("motion", "motion_off", "motion_timer"))
# effects that may switch a lamp on a detour
DETOURS: Final = frozenset(("command", "event", "helper", "switch", "switch_on", "switch_off", "other", "automation"))
PHASE_ICONS: Final = {"night": "night", "evening": "evening"}


# ------------------------------------------------------------------ what really happened


@dataclass(frozen=True, slots=True)
class Change:
    lamp: str
    at: datetime
    on: bool


class History:
    """The last ten days: who changed which lamp."""

    def __init__(self, home: Home, entries: list[dict[str, Any]] | None) -> None:
        self.known = entries is not None
        self._by: dict[str, list[Change]] = {}
        unknown: list[Change] = []
        explained: dict[str, list[datetime]] = {}
        for entry in entries or ():
            lamp = home.resolve(entry.get("lamp"))
            at = entry.get("at")
            at = dt_util.parse_datetime(at) if isinstance(at, str) else at
            # a group only shows what its members do
            if not lamp or at is None or not home.is_lamp(lamp) or home.leaves(lamp) != {lamp}:
                continue
            change = Change(lamp, dt_util.as_utc(at), bool(entry.get("on")))
            if by := entry.get("by"):
                self._by.setdefault(by, []).append(change)
            if by or entry.get("user"):
                explained.setdefault(lamp, []).append(change.at)
            else:
                unknown.append(change)
        self.unknown: dict[str, list[Change]] = {}
        for change in sorted(unknown, key=lambda c: c.at):
            if not any(timedelta(0) <= change.at - at <= EXPLAINS for at in explained.get(change.lamp, ())):
                self.unknown.setdefault(change.lamp, []).append(change)

    def lamps_by(self, entity_id: str) -> set[str]:
        return {change.lamp for change in self._by.get(entity_id, ())}

    def runs(self, entity_id: str) -> int:
        return len(_apart(sorted(change.at for change in self._by.get(entity_id, ())), TOGETHER))

    def ran_lately(self, entity_id: str, last: datetime | None) -> bool:
        """By what it changed, or else by its own last run, which Home Assistant remembers over restarts."""
        return bool(self._by.get(entity_id)) or (last is not None and dt_util.utcnow() - last <= LATELY)


def _apart(moments: list[datetime], gap: timedelta) -> list[datetime]:
    kept: list[datetime] = []
    previous: datetime | None = None
    for moment in moments:
        if previous is None or moment - previous > gap:
            kept.append(moment)
        previous = moment
    return kept


# ------------------------------------------------------------------ one automation


@dataclass
class Subject:
    entity_id: str
    ref: str
    name: str
    facts: Facts
    enabled: bool
    """switched on, or switched off only because TARS took over"""
    on: bool
    ours: bool
    """TARS has switched it off itself, so it counts as running"""
    broken: bool
    returns: bool
    fingerprint: str
    last_triggered: datetime | None = None


@dataclass
class Around:
    """What the other automations do, as far as it changes how one is judged."""

    writers: dict[str, set[str]] = field(default_factory=dict)
    """helpers and switches that automations set, with who does it"""
    danger: set[str] = field(default_factory=set)
    """helpers, timers and events through which a safety automation passes its alarm on"""
    listeners: dict[str, list[Subject]] = field(default_factory=dict)
    """who waits for which timer"""
    motion_timers: dict[str, set[str]] = field(default_factory=dict)
    """timers that motion starts, with the sensors"""

    @classmethod
    def of(cls, subjects: list[Subject]) -> Around:
        around = cls()
        for subject in subjects:
            facts = subject.facts
            # a helper stays a person's if only hands, or something switched off, set it
            if subject.enabled and any(t.kind not in ("hand", "toggle") for t in facts.triggers):
                for entity_id in facts.writes:
                    around.writers.setdefault(entity_id, set()).add(subject.entity_id)
            if subject.enabled and facts.safety - facts.routine - {"lock"}:
                around.danger |= facts.writes | set(facts.started)
                around.danger |= {e.entity for e in facts.effects if e.kind == "event" and e.entity}
            for trigger in facts.triggers:
                if trigger.kind == "timer" and trigger.entity:
                    around.listeners.setdefault(trigger.entity, []).append(subject)
            sensors = {t.entity for t in facts.triggers if t.kind in ("motion", "motion_off") and t.entity}
            for timer in facts.started:
                if sensors:
                    around.motion_timers.setdefault(timer, set()).update(sensors)
        return around

    def triggers(self, subject: Subject) -> list[Trigger]:
        """The triggers with everything filled in that depends on the others."""
        found = []
        for trigger in subject.facts.triggers:
            if trigger.kind == "toggle":
                # resetting its own helper does not make a button any less a button
                others = self.writers.get(trigger.entity or "", set()) - {subject.entity_id}
                trigger = replace(trigger, kind="other" if others else "hand")
            elif trigger.kind == "timer" and trigger.entity in self.motion_timers:
                trigger = replace(trigger, kind="motion_timer")
            found.append(trigger)
        return found

    def only_light(self, timer: str) -> bool:
        """A timer that nothing but light waits for is part of the light, not something besides it."""
        listeners = self.listeners.get(timer, ())
        return bool(listeners) and all(
            listener.facts.certain()
            and not listener.facts.safety
            and all(effect.kind == "timer" for effect in listener.facts.effects)
            for listener in listeners
        )


@dataclass
class Judged:
    subject: Subject
    verdict: str
    lamps: list[str]
    triggers: list[Trigger]
    match: dict[str, str] | None
    after: int | None


def judge(home: Home, subject: Subject, around: Around, past: History) -> Judged | None:
    """None if the automation has nothing to do with any lamp."""
    facts = subject.facts
    certain, unclear = _lamps(facts, subject, past)
    # a broken one without a trace of a lamp has nothing to do with light
    if not certain and (not unclear or (subject.broken and not (facts.possible() or facts.open or facts.gone))):
        return None
    triggers = around.triggers(subject)
    if any(trigger.entity in around.danger for trigger in triggers):
        facts.safety.add("relayed")
    effects = _effects(facts, around)
    if not subject.enabled and not subject.broken:
        verdict = "off"
    elif facts.safety:
        verdict = "safety"
    elif subject.broken:
        verdict = "unsure"
    elif triggers and all(trigger.kind == "hand" for trigger in triggers):
        verdict = "hand"
    elif unclear or not certain or not triggers:
        verdict = "unsure"
    elif effects or any(trigger.kind == "hand" for trigger in triggers):
        verdict = "more"
    else:
        verdict = "clash"
    after = _after(facts, triggers, around) if verdict in ("clash", "more") else None
    match = _match(home, facts, triggers, around, certain) if verdict in ("clash", "more") else None
    return Judged(subject, verdict, certain, triggers, match, after)


def _lamps(facts: Facts, subject: Subject, past: History) -> tuple[list[str], bool]:
    """The lamps it surely switches, and whether there may be more."""
    ordered = list(dict.fromkeys(lamp for switching in facts.switchings for lamp in sorted(switching.lamps)))
    certain = [] if subject.broken else ordered
    possible = facts.possible() | (set(ordered) - set(certain))
    switched = past.lamps_by(subject.entity_id)
    certain += sorted((possible & switched) - set(certain))
    unclear = bool(facts.open or possible - switched or facts.errors or (facts.gone and not certain))
    # it changed more than what is written: whatever the reason, TARS does not understand it
    extra = switched - set(certain)
    if extra:
        certain += sorted(extra)
        unclear = True
    return certain, unclear


def _effects(facts: Facts, around: Around) -> list[Effect]:
    return [e for e in facts.effects if not (e.kind == "timer" and e.entity and around.only_light(e.entity))]


# ------------------------------------------------------------------ the function of TARS that does the same


def _reached(facts: Facts, trigger: Trigger) -> list[Switching]:
    return [switching for switching in facts.switchings if trigger.index in switching.reach]


def _match(
    home: Home, facts: Facts, triggers: list[Trigger], around: Around, lamps: list[str]
) -> dict[str, Any] | None:
    """A comparison of rooms, lamps and kind of trigger. Never a guess."""
    auto = [trigger for trigger in triggers if trigger.kind != "hand"]
    if not auto or not lamps:
        return None
    kinds = {trigger.kind for trigger in auto}
    if kinds <= MOTION:
        return _match_motion(home, facts, auto, around, lamps)
    if _is_wake(facts, auto):
        return {"by": "wake"}
    if kinds <= {"time", "sunset", "sunrise"}:
        return _match_phase(facts, auto)
    return None


def _match_motion(
    home: Home, facts: Facts, auto: list[Trigger], around: Around, lamps: list[str]
) -> dict[str, str] | None:
    detected = [s for t in auto if t.kind == "motion" for s in _reached(facts, t)]
    if detected and all(switching.do == "off" for switching in detected):
        return None
    for trigger in auto:
        # TARS lights the room somebody is in, and not the one next to it
        if trigger.kind == "motion" and trigger.entity:
            lit = {home.room(lamp) for switching in _reached(facts, trigger) for lamp in switching.lamps}
            if lit - {home.room(trigger.entity)}:
                return None
    sensors: set[str] = set()
    for trigger in auto:
        if trigger.kind == "motion_timer":
            sensors |= around.motion_timers.get(trigger.entity or "", set())
        elif trigger.entity:
            sensors.add(trigger.entity)
    watched = {home.room(sensor) for sensor in sensors} - {None}
    rooms = {home.room(lamp) for lamp in lamps}
    return {"by": "motion"} if rooms <= watched else None


def _morning(trigger: Trigger) -> bool:
    if trigger.kind == "sunrise":
        return True
    if trigger.kind != "time":
        return False
    # an alarm time from a sensor is not known here, a slow light makes it a morning
    return 180 <= trigger.at < 660 if trigger.at is not None else trigger.entity is not None


def _is_wake(facts: Facts, auto: list[Trigger]) -> bool:
    return all(_morning(trigger) for trigger in auto) and bool(_ramped(facts))


def _ramped(facts: Facts) -> set[str]:
    """Lamps that slowly get brighter: by a long fade, in a loop, or step by step."""
    lamps = {lamp for switching in facts.switchings if switching.ramp for lamp in switching.lamps}
    steps: dict[str, list[tuple[float, float]]] = {}
    for switching in facts.switchings:
        if switching.do == "on" and switching.level is not None and switching.waited is not None:
            for lamp in switching.lamps:
                steps.setdefault(lamp, []).append((switching.waited, switching.level))
    for lamp, taken in steps.items():
        if len(taken) >= 3 and all(a[0] < b[0] and a[1] < b[1] for a, b in zip(taken, taken[1:], strict=False)):
            lamps.add(lamp)
    return lamps


def _phase_of(trigger: Trigger, do: str, at: int | None) -> str | None:
    if do == "on" and (trigger.kind == "sunset" or (trigger.kind == "time" and at is not None and 900 <= at < 1380)):
        return "evening"
    if do == "off" and trigger.kind == "time" and at is not None and (at >= 1200 or at < 180):
        return "night"
    return None


def _match_phase(facts: Facts, auto: list[Trigger]) -> dict[str, Any] | None:
    phases: set[str | None] = set()
    for trigger in auto:
        for switching in _reached(facts, trigger):
            if switching.beside:
                continue
            # TARS has every evening, not one for some days of the week only
            if switching.days is None or switching.days & trigger.weekdays != WEEK:
                return None
            # a delay that is not written down is chance, and TARS has its own way of looking lived in
            phases.add(None if switching.waited is None else _phase_of(trigger, switching.do, trigger.at))
    if not phases or None in phases:
        return None
    if phases == {"night"}:
        return {"by": "phase", "phase": "night"}
    match: dict[str, Any] = {"by": "phase", "phase": "evening"}
    if "night" in phases:  # on in one, off in the other: TARS needs both
        match["until"] = "night"
    if any(trigger.kind == "sunset" for trigger in auto):
        match["sun"] = True
    return match


# ------------------------------------------------------------------ what there is becomes the suggestion


def _after(facts: Facts, triggers: list[Trigger], around: Around) -> int | None:
    """Minutes without motion after which the light goes off."""
    motion = [trigger for trigger in triggers if trigger.kind in ("motion", "motion_off")]
    if not motion:
        return None
    spans: list[float] = []
    ons = [s for s in facts.switchings if s.do == "on" and s.waited is not None]
    for off in (s for s in facts.switchings if s.do == "off"):
        reaching = [t for t in motion if t.index in off.reach]
        if not reaching or off.waited is None:
            continue
        stills = [t for t in reaching if t.kind == "motion_off"]
        holds = [t.hold for t in stills] if stills else [0.0]
        if None in holds:
            continue
        before = min((on.waited for on in ons if on.lamps & off.lamps), default=0.0)
        span = max(holds) + max(off.waited - before, 0.0)  # type: ignore[type-var, operator]
        if span == 0 and off.timeout:
            span = off.timeout
        spans.append(span)
    for timer, duration in facts.started.items():
        lamps = facts.certain()
        if duration and any(
            s.do == "off" and s.lamps & lamps
            for listener in around.listeners.get(timer, ())
            for s in listener.facts.switchings
        ):
            spans.append(duration)
    minutes = math.ceil(max(spans, default=0) / 60)
    return minutes if 1 <= minutes <= 240 else None


def _days(home: Home, days: frozenset[str] | None) -> str | None:
    """ "all", "work", or None for days that TARS has no word for."""
    if days == WEEK:
        return "all"
    free = {("mon", "tue", "wed", "thu", "fri", "sat", "sun")[d] for d in home.settings["house"]["freeDays"]}
    return (
        "work" if days is not None and days in (WEEK - free, frozenset(("mon", "tue", "wed", "thu", "fri"))) else None
    )


def _times(home: Home, judged: Judged) -> dict[str, tuple[int, str]]:
    """Phase to (minute, days), from fixed times only."""
    facts = judged.subject.facts
    found: dict[str, set[tuple[int, str]]] = {}
    wake = judged.match == {"by": "wake"}
    for trigger in judged.triggers:
        if trigger.kind != "time" or not trigger.fixed or trigger.at is None:
            continue
        for switching in _reached(facts, trigger):
            if switching.waited is None:
                continue
            both = None if switching.days is None else switching.days & trigger.weekdays
            if (days := _days(home, both)) is None:
                continue
            at = (trigger.at + round(switching.waited / 60)) % 1440
            if wake and switching.do == "on":
                # waking is when the light begins to rise
                found.setdefault("waking", set()).add((trigger.at, days))
            elif phase := _phase_of(trigger, switching.do, at):
                found.setdefault(phase, set()).add((at + 1440 if at < 180 else at, days))
    return {phase: (max if phase == "night" else min)(values) for phase, values in found.items()}


def learn(home: Home, judged: Iterable[Judged], quiet: list[Subject], past: History) -> list[dict[str, Any]]:
    """Values of automations that are read for certain, are switched on and ran lately."""
    values: list[tuple[tuple[str, ...], tuple[bool, int, str], dict[str, Any]]] = []
    for one in judged:
        subject = one.subject
        if one.verdict not in ("clash", "more") or not _running(subject, past):
            continue
        # what TARS took over comes first, then what ran more often
        rank = (not subject.ours, -past.runs(subject.entity_id), subject.entity_id)
        source = {"from": subject.name, "entity_id": subject.entity_id}

        def add(
            key: tuple[str, ...],
            value: dict[str, Any],
            rank: tuple[bool, int, str] = rank,
            source: dict[str, str] = source,
        ) -> None:
            values.append((key, rank, {**value, **source}))

        for phase, (at, days) in _times(home, one).items():
            add(("time", phase), {"what": "time", "phase": phase, "at": at, "days": days})
        if one.after:
            # with several the longest wins, so all of them are passed on
            add(("after", subject.entity_id), {"what": "after", "minutes": one.after})
        if one.match == {"by": "wake"}:
            lamps = [home.ref(lamp) for lamp in one.lamps if lamp in _ramped(subject.facts)]
            add(("wake",), {"what": "wake", "lamps": lamps})
    found: dict[tuple[str, ...], dict[str, Any]] = {}
    for key, _, value in sorted(values, key=lambda v: v[1]):
        found.setdefault(key, value)
    return [*found.values(), *_quiet(quiet, past)]


def _running(subject: Subject, past: History) -> bool:
    return subject.ours or past.ran_lately(subject.entity_id, subject.last_triggered)


def _quiet(subjects: list[Subject], past: History) -> list[dict[str, Any]]:
    """When phones are put to quiet and back."""
    ends: dict[bool, list[tuple[bool, int, str, str, int]]] = {True: [], False: []}
    for subject in subjects:
        facts = subject.facts
        if not subject.enabled or subject.broken or facts.safety:
            continue
        if not _running(subject, past):
            continue
        rank = (not subject.ours, -past.runs(subject.entity_id), subject.entity_id)
        for quiet in facts.quiet:
            for trigger in facts.triggers:
                if trigger.kind == "time" and trigger.fixed and trigger.at is not None and quiet.waited is not None:
                    if trigger.index in quiet.reach:
                        at = (trigger.at + round(quiet.waited / 60)) % 1440
                        ends[quiet.on].append((*rank, subject.name, at))
    if not ends[True] or not ends[False]:
        return []
    _, _, entity_id, name, start = min(ends[True])
    end = min(ends[False])[4]
    return [{"what": "quiet", "start": start, "end": end, "from": name, "entity_id": entity_id}]


# ------------------------------------------------------------------ what the person reads


def describe(home: Home, judged: Judged, around: Around, past: History) -> dict[str, Any]:
    subject = judged.subject
    found: dict[str, Any] = {
        "id": subject.ref,
        "entity_id": subject.entity_id,
        "name": subject.name,
        "verdict": judged.verdict,
        "from": "ha",
        "icon": _icon(judged),
        "does": _does(home, judged),
        "lamps": [home.ref(lamp) for lamp in judged.lamps],
        "returns": subject.returns,
        "enabled": subject.on,
        "fingerprint": subject.fingerprint,
    }
    if judged.verdict in ("more", "unsure") and (also := _also(home, judged, around)):
        found["also"] = also
    if judged.match:
        found["match"] = judged.match
    if past.known:
        found["runs"] = past.runs(subject.entity_id)
    return found


def _also(home: Home, judged: Judged, around: Around) -> list[str]:
    """Everything that would stop along with the light."""
    effects = _effects(judged.subject.facts, around)
    covers: dict[str | None, set[str]] = {}
    for effect in effects:
        if effect.kind.startswith("cover"):
            covers.setdefault(effect.entity, set()).add(effect.kind)
    sentences = []
    for effect in effects:
        kind = "cover" if effect.kind.startswith("cover") and len(covers[effect.entity]) > 1 else effect.kind
        sentences.append(words.also(home.language, kind, effect.name))
    if any(trigger.kind != "hand" for trigger in judged.triggers):
        for trigger in judged.triggers:
            if trigger.kind == "hand":
                name = home.name(trigger.entity) if trigger.entity else None
                sentences.append(words.also(home.language, "hand", name))
    return list(dict.fromkeys(sentences))


def _icon(judged: Judged) -> str:
    facts, triggers = judged.subject.facts, judged.triggers
    kinds = {trigger.kind for trigger in triggers}
    if facts.safety:
        return "smoke" if facts.safety & {"smoke", "gas", "carbon_monoxide", "heat"} else "guard"
    if kinds == {"hand"}:
        return "button"
    if kinds & MOTION:
        return "motion"
    if judged.match:
        return "waking" if judged.match["by"] == "wake" else PHASE_ICONS.get(judged.match.get("phase", ""), "light")
    if kinds & {"arrive", "leave"}:
        return "arrive"
    if facts.weather:
        return "weather"
    if "contact" in kinds:
        return "contact"
    return "clock" if kinds & {"time", "sunset", "sunrise"} else "light"


def _does(home: Home, judged: Judged) -> str:
    """One sentence about today. Those that stay as they are need none."""
    if judged.verdict in ("hand", "safety", "off"):
        return ""
    facts, language = judged.subject.facts, home.language
    auto = [trigger for trigger in judged.triggers if trigger.kind != "hand"]
    moments = {_moment(trigger) for trigger in auto}
    dos = {switching.do for switching in facts.switchings}
    workdays = bool(facts.switchings) and all(_days(home, switching.days) == "work" for switching in facts.switchings)
    if auto and judged.verdict != "unsure" and all(trigger.kind in MOTION for trigger in auto):
        if judged.after:
            kind = "after" if "on" in dos else "still"
        else:
            kind = "on_off" if {"on", "off"} <= dos else "off" if dos == {"off"} else "on"
        return words.motion(language, kind, judged.after, workdays)
    when, at = next(iter(moments)) if len(moments) == 1 else ("several" if moments else "other", None)
    if facts.weather and {kind for kind, _ in moments} <= {"time", "set_time", "other", "brightness", "weather"}:
        when, at = "weather", None
    if judged.verdict == "unsure":
        what = "unsure"
    elif _ramped(facts):
        what = "ramp"
    elif "toggle" in dos:
        what = "toggle"
    else:
        what = "on_off" if {"on", "off"} <= dos else "off" if dos == {"off"} else "on"
    return words.does(language, when, what, at, workdays)


def _moment(trigger: Trigger) -> tuple[str, int | None]:
    if trigger.kind == "time":
        return ("time", trigger.at) if trigger.at is not None else ("set_time", None)
    return ("motion" if trigger.kind in MOTION else trigger.kind, None)


# ------------------------------------------------------------------ outside Home Assistant


def outside(home: Home, past: History) -> list[dict[str, Any]]:
    """Lamps that something TARS doesn't know keeps switching."""
    found = []
    for lamp, changes in sorted(past.unknown.items()):
        moments = _apart([change.at for change in changes], timedelta(minutes=2))
        if len(moments) < PATTERN:
            continue
        ref = home.ref(lamp)
        at, on = _usual_time([change for change in changes if change.at in set(moments)])
        found.append(
            {
                "id": f"outside:{ref}",
                "entity_id": None,
                "name": "",
                "verdict": "other",
                "from": "outside",
                "icon": "help",
                "does": words.outside(home.language, at, on),
                "lamps": [ref],
                "runs": len(moments),
                "returns": False,
                "enabled": True,
                "fingerprint": "",
            }
        )
    return found


def _usual_time(changes: list[Change]) -> tuple[int | None, bool | None]:
    """The time of day around which most of them happen, if there is one."""
    times: list[tuple[int, bool]] = []
    for change in changes:
        local = dt_util.as_local(change.at)
        times.append((local.hour * 60 + local.minute, change.on))
    best: list[tuple[int, bool]] = []
    for middle, _ in times:
        # distance on the clock, across midnight
        near = [((minute - middle + 720) % 1440 - 720, on) for minute, on in times]
        near = [(offset + middle, on) for offset, on in near if abs(offset) <= 30]
        if len(near) > len(best):
            best = near
    if len(best) < PATTERN or len(best) * 3 < len(times) * 2:
        return None, None
    at = round(median(minute for minute, _ in best) / 5) * 5 % 1440
    ons = sum(on for _, on in best)
    on = True if ons * 3 >= len(best) * 2 else False if ons * 3 <= len(best) else None
    return at, on


def switches(
    home: Home,
    found: Mapping[str, tuple[str, set[str]]],
    past: History,
    fingerprints: Mapping[str, str],
    replaced: Collection[str],
) -> list[dict[str, Any]]:
    """Automations of the Hue app, adaptive lighting and the like, which are on or off through a switch."""
    result = []
    for entity_id, (source, lamps) in sorted(found.items()):
        state = home.hass.states.get(entity_id)
        enabled = state is not None and state.state == "on"
        hue = source == "hue"
        certain = sorted(lamps | past.lamps_by(entity_id))
        verdict = "off" if not enabled and entity_id not in replaced else "unsure" if hue or not certain else "clash"
        name = home.name(entity_id)
        if hue:
            name = name.rpartition("Automation: ")[2]
        entry = {
            "id": home.ref(entity_id),
            "entity_id": entity_id,
            "name": name,
            "verdict": verdict,
            "from": "hue" if hue else "ha",
            "icon": "bridge" if hue else "day",
            "does": "" if verdict == "off" else words.hue(home.language) if hue else words.adaptive(home.language),
            "lamps": [home.ref(lamp) for lamp in certain],
            "returns": False,
            "enabled": enabled,
            "fingerprint": fingerprints[entity_id],
        }
        if verdict == "clash":
            entry["match"] = {"by": "curve"}
        if past.known:
            entry["runs"] = past.runs(entity_id)
        result.append(entry)
    return result
