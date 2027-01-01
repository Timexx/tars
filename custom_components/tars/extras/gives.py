"""What an extra gives to TARS without anybody looking: a sentence, something that is coming up, a hold, a note.

Everything in `gives` is a template of Home Assistant. "$pickup" is short for what the setting `pickup` says right now:
the state of the chosen entity, or the value itself. "$pickup.start_time" is one of its attributes.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.event import TrackTemplate, async_track_template_result
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

from .manifest import REF, Json

_LOGGER = logging.getLogger(__name__)
LONGEST: Final = 200
# what lies further away is nothing that is coming up
AHEAD: Final = timedelta(hours=24)
YES: Final = frozenset({"on", "true", "yes", "open", "home", "playing", "active", "detected"})


@dataclass(frozen=True, slots=True)
class Given:
    """One thing, as it is right now."""

    kind: str
    text: str = ""
    at: datetime | None = None
    urgent: bool = False
    room: str = ""
    # who may not see all of these is not told. None: it may come from anything.
    entities: frozenset[str] | None = frozenset()


def is_yes(said: str) -> bool:
    word = said.strip().casefold()
    if word in YES:
        return True
    try:
        return float(word) != 0
    except ValueError:
        return False


def moment(said: str, now: datetime) -> datetime | None:
    """A point in time: with a date, as seconds since 1970, or only a time, which means today."""
    said = said.strip()
    if found := dt_util.parse_datetime(said):
        return dt_util.as_utc(found)
    if day := dt_util.parse_date(said):
        return _local(day, time())
    if clock := dt_util.parse_time(said):
        return _local(dt_util.as_local(now).date(), clock)
    try:
        return dt_util.utc_from_timestamp(float(said))
    except (ValueError, OverflowError, OSError):
        return None


def _local(day: date, clock: time) -> datetime:
    return dt_util.as_utc(datetime.combine(day, clock.replace(tzinfo=None), dt_util.get_default_time_zone()))


def source(expression: str, fields: Mapping[str, Json]) -> str:
    """The template behind an expression."""
    if not (ref := REF.fullmatch(expression)):
        return expression
    key, attribute = ref[1], ref[2]
    if fields[key]["type"] == "entity" and not fields[key]["many"]:
        return f"{{{{ state_attr({key}, '{attribute}') }}}}" if attribute else f"{{{{ states({key}) }}}}"
    return f"{{{{ {key} }}}}"


class Gives:
    """Keeps what one extra gives up to date, for as long as it is switched on."""

    def __init__(
        self, hass: HomeAssistant, extra: str, about: Json, values: Json, language: str, tell: Callable[[], None]
    ) -> None:
        self._hass, self._extra, self._tell = hass, extra, tell
        self._values = values
        self._entries: list[tuple[str, Json, dict[str, Template]]] = []
        for kind, entries in about["gives"].items():
            for entry in entries:
                templates = {
                    key: Template(source(value[language], about["settings"]), hass)
                    for key, value in entry.items()
                    if isinstance(value, dict)
                }
                self._entries.append((kind, entry, templates))
        self._stop: CALLBACK_TYPE | None = None
        self.now: list[Given] = []
        # the last mistake in a template, for whoever builds it
        self.problem = ""

    @callback
    def start(self) -> None:
        if not self._entries:
            return
        tracked = [
            TrackTemplate(template, self._values) for _, _, templates in self._entries for template in templates.values()
        ]

        @callback
        def changed(*_: Any) -> None:
            self.look()

        try:
            # a mistake in a template is kept and shown, and does not fill the log
            info = async_track_template_result(self._hass, tracked, changed, log_fn=lambda _level, _message: None)
        except TemplateError as error:
            self._failed(error)
            return
        self._stop = info.async_remove
        self.look(quiet=True)

    @callback
    def stop(self) -> None:
        if self._stop:
            self._stop()
            self._stop = None
        self.now = []

    @callback
    def look(self, *, quiet: bool = False) -> None:
        before, self.problem = (self.now, self.problem), ""
        now = dt_util.utcnow()
        self.now = [found for entry in self._entries if (found := self._one(*entry, now))]
        if before != (self.now, self.problem) and not quiet:
            self._tell()

    def _one(self, kind: str, entry: Json, templates: Mapping[str, Template], now: datetime) -> Given | None:
        said: dict[str, str] = {}
        entities: set[str] | None = set()
        for key, template in templates.items():
            info = template.async_render_to_info(self._values, log_fn=lambda _level, _message: None)
            try:
                said[key] = str(info.result()).strip()
            except TemplateError as error:
                self._failed(error)
                return None
            if info.all_states or info.domains:
                entities = None
            elif entities is not None:
                entities |= info.entities
        wish = said.get("while" if kind == "hold" else "when")
        if wish is not None and not is_yes(wish):
            return None
        seen = None if entities is None else frozenset(entities)
        if kind == "hold":
            return Given(kind, room=said["room"], entities=seen) if said["room"] else None
        text = " ".join(said["text"].split())[:LONGEST]
        if not text:
            return None
        if kind != "next":
            return Given(kind, text, urgent=entry.get("level") == "urgent", entities=seen)
        at = moment(said["at"], now)
        return Given(kind, text, at, entities=seen) if at and now < at <= now + AHEAD else None

    def _failed(self, error: TemplateError) -> None:
        self.problem = f"gives: {error}"[:300]
