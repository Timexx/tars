"""What really happened: who changed which lamp, according to Home Assistant's own history. Only reads."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.json import json_loads

from ..const import DOMAIN, EVENT_SWITCHED

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

_LOGGER = logging.getLogger(__name__)

DAYS: Final = 10
DAY: Final = 86400
LIMIT: Final = 50_000
TIMEOUT: Final = 20
CHUNK: Final = 900
"""Values in one IN (...), below what the oldest supported database takes."""
DEPTH: Final = 16
"""Nothing calls itself this deep. A longer chain of contexts is a circle."""
AUTOMATION_RUN: Final = "automation_triggered"
SCRIPT_RUN: Final = "script_started"
SWITCHED: Final = ("on", "off")
RUNS: Final = (AUTOMATION_RUN, SCRIPT_RUN, EVENT_SWITCHED)


class _Unknown(Exception):
    """Home Assistant can't tell. The message goes to the log, so it never names anything."""


async def async_past(hass: HomeAssistant, lamps: Iterable[str]) -> list[dict[str, Any]] | None:
    """Who changed which lamp in the last ten days. None if Home Assistant doesn't know.

    Oldest first, at most the newest 50,000. A lamp the recorder knows nothing about, because it is set to leave it
    out, is missing from the result while the others are reported. None only if that holds for all of them.
    If an automation or script is left out of the recorder, changes without a known origin are dropped: they can't
    be told apart from what that one did.
    """
    wanted = list(dict.fromkeys(lamps))
    if not wanted:
        return []
    try:
        instance = _recorder(hass)
        if {AUTOMATION_RUN, SCRIPT_RUN} & set(instance.exclude_event_types):
            raise _Unknown("the recorder leaves out runs of automations or scripts")
        keeps = instance.entity_filter or (lambda _: True)
        recorded = [lamp for lamp in wanted if keeps(lamp)]
        blind = EVENT_SWITCHED in instance.exclude_event_types or not all(
            keeps(entity_id) for entity_id in hass.states.async_entity_ids(("automation", "script"))
        )
        deadline = time.monotonic() + TIMEOUT
        async with asyncio.timeout(TIMEOUT):
            return await instance.async_add_executor_job(
                _in_session, hass, lambda session: _read(session, recorded, blind, deadline)
            )
    except Exception as err:  # noqa: BLE001, a look into the past must never break anything
        _LOGGER.warning("Could not look into the past: %s", _why(err))
        return None


async def async_past_days(hass: HomeAssistant) -> float | None:
    """How many days back the recorder really reaches, at most 10. None if Home Assistant doesn't know."""
    try:
        instance = _recorder(hass)
        async with asyncio.timeout(TIMEOUT):
            return await instance.async_add_executor_job(_in_session, hass, _reach)
    except Exception as err:  # noqa: BLE001, as above
        _LOGGER.debug("Could not tell how far the past reaches: %s", _why(err))
        return None


def _why(err: Exception) -> str:
    # the text of a database error carries the statement and with it the entity ids, so only its kind is told
    return str(err) if isinstance(err, _Unknown) else type(err).__name__


def _recorder(hass: HomeAssistant) -> Any:
    """The recorder, if it can be asked right now. Never waits for it, so that a start isn't held up."""
    if "recorder" not in hass.config.components:
        raise _Unknown("the recorder is not set up")
    from homeassistant.helpers.recorder import get_instance  # noqa: PLC0415

    instance = get_instance(hass)
    if not instance.async_db_ready.done() or not instance.async_db_ready.result():
        raise _Unknown("the database is not ready")
    if instance.migration_in_progress:
        raise _Unknown("the database is being migrated")
    return instance


def _in_session[T](hass: HomeAssistant, job: Callable[[Session], T]) -> T:
    from homeassistant.helpers.recorder import session_scope  # noqa: PLC0415

    problem: Exception
    with session_scope(hass=hass, read_only=True) as session:
        try:
            return job(session)
        except Exception as err:  # noqa: BLE001
            # raised only outside: Home Assistant would log the failed statement with the names in it
            problem = err
    raise problem


def _reach(session: Session) -> float:
    from homeassistant.components.recorder.db_schema import States  # noqa: PLC0415
    from sqlalchemy import select  # noqa: PLC0415

    oldest = session.execute(
        select(States.last_updated_ts).where(States.last_updated_ts > 0).order_by(States.last_updated_ts).limit(1)
    ).scalar()
    if oldest is None:
        return 0.0
    return min(float(DAYS), max(0.0, (dt_util.utcnow().timestamp() - oldest) / DAY))


def _chunks[T](items: Sequence[T]) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), CHUNK):
        yield items[start : start + CHUNK]


def _in_time(deadline: float) -> None:
    """The caller stops waiting at the deadline, but only this stops the thread."""
    if time.monotonic() > deadline:
        raise _Unknown("it takes too long")


def _read(session: Session, lamps: list[str], blind: bool, deadline: float) -> list[dict[str, Any]]:
    from homeassistant.components.recorder.db_schema import States, StatesMeta  # noqa: PLC0415
    from sqlalchemy import exists, select  # noqa: PLC0415
    from sqlalchemy.orm import aliased  # noqa: PLC0415

    # the recorder renames here when an entity is renamed, so the old rows come along
    names: dict[int, str] = {}
    for part in _chunks(lamps):
        names.update(
            session.execute(
                select(StatesMeta.metadata_id, StatesMeta.entity_id).where(
                    StatesMeta.entity_id.in_(part),
                    exists().where(States.metadata_id == StatesMeta.metadata_id),
                )
            )
            .tuples()
            .all()
        )
    if not names:
        raise _Unknown("the recorder knows none of the lamps")

    old = aliased(States)
    changes = (
        select(
            States.last_updated_ts,
            States.state_id,
            States.metadata_id,
            States.state,
            old.state,
            States.context_id_bin,
            States.context_parent_id_bin,
            States.context_user_id_bin,
        )
        # a first state, also the one after a restart, has no old one and drops out here
        .join(old, old.state_id == States.old_state_id)
        .where(States.state.in_(SWITCHED), old.state.in_(SWITCHED))
    )
    origins = _Origins(session, deadline)
    now = dt_util.utcnow().timestamp()
    found: list[dict[str, Any]] = []
    # one day after the other from today backwards, so that a full list ends the reading
    for day in range(DAYS):
        within = [States.last_updated_ts >= now - (day + 1) * DAY]
        if day:
            within.append(States.last_updated_ts < now - day * DAY)
        rows: list[Any] = []
        for part in _chunks(list(names)):
            _in_time(deadline)
            rows += session.execute(changes.where(States.metadata_id.in_(part), *within)).all()
        rows.sort(key=lambda row: (row[0], row[1]), reverse=True)
        for row in rows:
            origins.note(row[5], row[6], row[7])
        origins.follow({row[5] for row in rows if row[5]})
        for at, _, metadata_id, state, before, context_id, _, own_user in rows:
            by, user = origins.of(context_id)
            # lamps report brightness and colour by themselves, so such a change means something only after a run
            if state == before and not by:
                continue
            # an unrecorded automation that a person set off leaves only the person above the change, not on it
            if blind and not by and not own_user:
                continue
            found.append(
                {
                    "lamp": names[metadata_id],
                    "by": by,
                    "at": dt_util.utc_from_timestamp(at).isoformat(),
                    "on": state == "on",
                    "user": user,
                }
            )
        if len(found) >= LIMIT:
            break
    del found[LIMIT:]
    found.reverse()
    return found


@dataclass(slots=True)
class _Context:
    automation: str | None = None
    script: str | None = None
    script_at: tuple[float, int] | None = None
    parent: bytes | None = None
    user: bool = False


class _Origins:
    """Follows changes back through their contexts to whoever started them."""

    def __init__(self, session: Session, deadline: float) -> None:
        from homeassistant.components.recorder.db_schema import EventTypes  # noqa: PLC0415
        from sqlalchemy import select  # noqa: PLC0415

        self._session = session
        self._deadline = deadline
        self._known: dict[bytes, _Context] = {}
        self._asked: set[bytes] = set()
        self._runs: dict[int, str] = dict(
            session.execute(
                select(EventTypes.event_type_id, EventTypes.event_type).where(EventTypes.event_type.in_(RUNS))
            )
            .tuples()
            .all()
        )

    def note(self, context_id: bytes | None, parent: bytes | None, user: bytes | None) -> None:
        if not context_id:
            return
        context = self._known.get(context_id)
        if context is None:
            context = self._known[context_id] = _Context()
        context.parent = context.parent or parent
        context.user = context.user or bool(user)

    def follow(self, context_ids: set[bytes]) -> None:
        """Find out about these and everything that led to them."""
        todo = context_ids - self._asked
        for level in range(DEPTH):
            if not todo:
                return
            self._events(list(todo))
            if level:
                # what led to a change may only be a state, such as a person setting a helper
                self._states(list(todo))
            self._asked |= todo
            todo = {
                context.parent for key in todo if (context := self._known.get(key)) and context.parent
            } - self._asked

    def of(self, context_id: bytes | None) -> tuple[str | None, bool]:
        """The automation, else the outermost script, and whether a person did it."""
        script: str | None = None
        user = False
        for _ in range(DEPTH):
            if not context_id or (context := self._known.get(context_id)) is None:
                break
            if context.automation:
                return context.automation, False
            script = context.script or script
            user = user or context.user
            context_id = context.parent
        return script, user

    def _events(self, context_ids: list[bytes]) -> None:
        from homeassistant.components.recorder.db_schema import EventData, Events  # noqa: PLC0415
        from sqlalchemy import select  # noqa: PLC0415

        runs: list[tuple[bytes, int, float, int, int]] = []
        for part in _chunks(context_ids):
            _in_time(self._deadline)
            # by context only: with the event type in the query a database may pick that index and read far more
            for context_id, parent, user, kind, data_id, at, event_id in self._session.execute(
                select(
                    Events.context_id_bin,
                    Events.context_parent_id_bin,
                    Events.context_user_id_bin,
                    Events.event_type_id,
                    Events.data_id,
                    Events.time_fired_ts,
                    Events.event_id,
                ).where(Events.context_id_bin.in_(part))
            ):
                self.note(context_id, parent, user)
                if self._runs.get(kind) == EVENT_SWITCHED:
                    self._known[context_id].automation = DOMAIN  # it was TARS itself, not "something else"
                elif kind in self._runs and data_id is not None:
                    runs.append((context_id, kind, at or 0.0, event_id, data_id))
        entities: dict[int, str] = {}
        for part in _chunks(list({run[4] for run in runs})):
            _in_time(self._deadline)
            for data_id, shared in self._session.execute(
                select(EventData.data_id, EventData.shared_data).where(EventData.data_id.in_(part))
            ):
                data = json_loads(shared) if shared else None
                if isinstance(data, dict) and isinstance(entity_id := data.get("entity_id"), str):
                    entities[data_id] = entity_id
        for context_id, kind, at, event_id, data_id in runs:
            if not (entity_id := entities.get(data_id)):
                continue
            context = self._known[context_id]
            if self._runs[kind] == AUTOMATION_RUN:
                context.automation = entity_id
            # scripts calling scripts share one context, and the one that started first called the others
            elif context.script_at is None or (at, event_id) < context.script_at:
                context.script, context.script_at = entity_id, (at, event_id)

    def _states(self, context_ids: list[bytes]) -> None:
        from homeassistant.components.recorder.db_schema import States  # noqa: PLC0415
        from sqlalchemy import select  # noqa: PLC0415

        for part in _chunks(context_ids):
            _in_time(self._deadline)
            for context_id, parent, user in self._session.execute(
                select(States.context_id_bin, States.context_parent_id_bin, States.context_user_id_bin).where(
                    States.context_id_bin.in_(part)
                )
            ):
                self.note(context_id, parent, user)
