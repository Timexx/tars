"""Finds what already switches the light. See docs/takeover.md."""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from typing import Any, Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.util import dt as dt_util

from ..settings import Settings
from .fingerprint import fingerprint
from .judge import Around, History, Subject, describe, judge, learn, outside, switches
from .read import Facts, Home, Reader, strings

_LOGGER = logging.getLogger(__name__)

ADAPTING: Final = ("adaptive_lighting", "circadian_lighting", "flux")
# the further switches adaptive lighting brings along, which only change how the main one works
ADAPTING_PARTS: Final = ("_sleep_mode", "_adapt_color", "_adapt_brightness")


@callback
def async_find(
    hass: HomeAssistant,
    settings: Settings,
    history: list[dict[str, Any]] | None = None,
    replaced: Collection[str] = frozenset(),
) -> dict[str, list[dict[str, Any]]]:
    """What switches the light today, and what of it can be taken over as a suggestion. Only reads.

    `replaced` are the entity ids that TARS itself has switched off. They are judged by what they do, not as "off".
    """
    home = Home(hass, settings)
    past = History(home, history)
    subjects = _read_automations(home, replaced)
    around = Around.of(subjects)
    judged = []
    found = []
    for subject in subjects:
        try:
            if (one := judge(home, subject, around, past)) is not None:
                found.append(describe(home, one, around, past))
                judged.append(one)
        except Exception as err:
            subject.facts.errors.append(type(err).__name__)
            found.append(_unreadable(home, subject))
    _report(subjects)
    others, fingerprints = _switches(home)
    found += switches(home, others, past, fingerprints, replaced)
    found += outside(home, past)
    return {"found": found, "learned": learn(home, judged, subjects, past)}


def _entities(hass: HomeAssistant, domain: str) -> list[Any]:
    component = hass.data.get(domain)
    return list(component.entities) if component else []


def _read_automations(home: Home, replaced: Collection[str]) -> list[Subject]:
    scripts: dict[str, Any] = {}
    for script in _entities(home.hass, "script"):
        scripts[script.entity_id] = script
        scripts[f"call:script.{script.unique_id}"] = script
    automations = {entity.entity_id: entity for entity in _entities(home.hass, "automation")}
    return [
        _read_one(home, entity, Reader(home, scripts, automations), entity_id in replaced)
        for entity_id, entity in sorted(automations.items())
    ]


def _read_one(home: Home, entity: Any, reader: Reader, ours: bool) -> Subject:
    state = home.hass.states.get(entity.entity_id)
    broken = not entity.available
    config = entity.raw_config
    facts = reader.facts
    returns = False
    mark = ""
    try:
        config = config or {}
        mark = fingerprint(config)
        if "initial_state" in config:
            returns = cv.boolean(config["initial_state"])
        if broken:
            # it can't run, so nothing about it is certain: any trace of a lamp counts
            reader.signs(config)
        reader.read(config)
    except Exception as err:
        facts.errors.append(type(err).__name__)
        # the walk stopped halfway, so whatever is mentioned further on still counts, safety above all
        try:
            reader.signs(config)
        except Exception as again:
            facts.errors.append(type(again).__name__)
    if reader.called:
        mark = fingerprint([config, reader.called])
    last = state.attributes.get("last_triggered") if state else None
    return Subject(
        entity_id=entity.entity_id,
        ref=home.ref(entity.entity_id),
        name=(state.name if state else None) or str(entity.name or entity.entity_id),
        facts=facts,
        enabled=ours or (state is not None and state.state == "on"),
        on=state is not None and state.state == "on",
        ours=ours,
        broken=broken,
        returns=returns,
        fingerprint=mark,
        last_triggered=dt_util.parse_datetime(last) if isinstance(last, str) else last,
    )


def _unreadable(home: Home, subject: Subject) -> dict[str, Any]:
    """An automation that could not be judged at all is shown rather than forgotten."""
    facts: Facts = subject.facts
    return {
        "id": subject.ref,
        "entity_id": subject.entity_id,
        "name": subject.name,
        "verdict": "safety" if facts.safety else "unsure",
        "from": "ha",
        "icon": "help",
        "does": "",
        "lamps": [],
        "returns": subject.returns,
        "enabled": subject.on,
        "fingerprint": subject.fingerprint,
    }


def _report(subjects: Iterable[Subject]) -> None:
    """How much could not be read, by kind of problem. No names, no configuration."""
    failed = [subject.facts.errors for subject in subjects if subject.facts.errors]
    if failed:
        kinds = sorted({kind for errors in failed for kind in errors})
        _LOGGER.warning("Could not fully read %d automations: %s", len(failed), ", ".join(kinds))


def _switches(home: Home) -> tuple[dict[str, tuple[str, set[str]]], dict[str, str]]:
    """Switches that stand for something which switches light by itself, with the lamps it names."""
    found: dict[str, tuple[str, set[str]]] = {}
    marks: dict[str, str] = {}

    def add(entity_id: str, source: str, named: Any, unique_id: str | None) -> None:
        lamps = home.hinted(named) if named else set()
        found[entity_id] = (source, lamps)
        marks[entity_id] = fingerprint({"platform": source, "unique_id": unique_id, "lamps": sorted(strings(named))})

    for entry in list(home.entities.entities.values()):
        if entry.domain != "switch" or entry.disabled:
            continue
        if entry.platform == "hue" and _is_hue_automation(home, entry):
            add(entry.entity_id, "hue", None, entry.unique_id)
        elif entry.platform in ADAPTING and not _is_adapting_part(entry):
            add(entry.entity_id, entry.platform, _lamps_of_entry(home, entry.config_entry_id), entry.unique_id)
    # Flux from YAML has no entry in the registry
    for platform in entity_platform.async_get_platforms(home.hass, "flux"):
        for entity_id, entity in platform.entities.items():
            if platform.domain == "switch":
                add(entity_id, "flux", list(getattr(entity, "_lights", ())), entity.unique_id)
    return found, marks


def _is_adapting_part(entry: Any) -> bool:
    name = str(entry.original_name or "").lower().replace(" ", "_")
    return entry.unique_id.endswith(ADAPTING_PARTS) or any(part[1:] in name for part in ADAPTING_PARTS)


def _is_hue_automation(home: Home, entry: Any) -> bool:
    """The Hue integration names the automations of its app like this. Its other switches turn sensors off."""
    state = home.hass.states.get(entry.entity_id)
    return str(entry.original_name or "").startswith("Automation: ") or (
        state is not None and "Automation: " in state.name
    )


def _lamps_of_entry(home: Home, entry_id: str | None) -> list[str]:
    entry = home.hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None:
        return []
    settings: Mapping[str, Any] = {**entry.data, **entry.options}
    lights = settings.get("lights")
    return [item for item in lights if isinstance(item, str)] if isinstance(lights, list) else []
