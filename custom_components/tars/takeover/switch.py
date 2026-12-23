"""Switching off what the person replaced, and bringing it back. See "Switching over, step by step" in docs/takeover.md.

The journal lies in memory under "handover", one note per finding. The phase of a note says who is in charge:

    phase       old one               TARS
    switching   being switched off    leaves the lamps alone (steps 2 to 5)
    serving     off                   is asked to take over (step 6)
    done        off                   serves: the only state in which it does
    restoring   being switched on     leaves the lamps alone, unfinished until the old one is on
    restored    on                    leaves the lamps alone

    (no note) -> switching -> serving -> done -> restoring -> restored
                     \\___________\\___ a step fails ___^

`switching` and `serving` found after a restart are unfinished: they are taken back, never continued. Flags beside the
phase: `on_again` (somebody else switched it on), `changed` (fingerprint it has now) and `gone` (it was deleted).
One that has become something else, above all an alarm, is switched on again at once.

One replacement at a time. While it is under way, another one is answered with "busy" at once instead of waiting: it may
take a backup and ten minutes of an automation coming to rest. The lock is only held while something is changed, so the
way back is never blocked, and bringing back the one under way stops it. "still_running" means it did not come to rest
in those ten minutes and was taken back.
"""

from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Awaitable, Callable, Coroutine
from datetime import datetime, timedelta
from typing import Any, Final

from homeassistant.components.automation import EVENT_AUTOMATION_RELOADED
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_RESTORED,
    EVENT_STATE_CHANGED,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import restore_state
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from ..store import Memory, SettingsStore

_LOGGER = logging.getLogger(__name__)

type Finding = dict[str, Any]
type Note = dict[str, Any]
type Result = dict[str, Any]

MAX_WAIT: Final = 600.0
ATTEMPTS: Final = 3
PAUSE: Final = 1.0
SERVICE_LIMIT: Final = 30.0
SETTLE: Final = 2.0
RETRY: Final = 300.0
# one backup covers the replacements that are confirmed one after the other
BACKUP_GOOD_FOR: Final = timedelta(hours=1)

DECIDABLE: Final = frozenset({"clash", "more", "unsure"})
UNTOUCHABLE: Final = frozenset({"safety", "hand", "other"})
DOMAINS: Final = ("automation", "switch")

# set by the first handover of a Home Assistant process: later ones come from a reload, not from a restart
_RAN_BEFORE: HassKey[bool] = HassKey(f"{DOMAIN}_handover_ran")


class _Stop(Exception):
    """The replacement under way can't go on and has to be taken back."""

    def __init__(self, problem: str) -> None:
        super().__init__(problem)
        self.problem = problem


class _Job:
    """The one replacement under way."""

    def __init__(self, finding_id: str) -> None:
        self.id = finding_id
        self.problem: str | None = None
        self.switched_on = False
        self.stopped = asyncio.Event()
        self.ended = asyncio.Event()

    def stop(self, problem: str) -> None:
        if not self.stopped.is_set():
            self.problem = problem
            self.stopped.set()

    def check(self) -> None:
        if self.problem is not None:
            raise _Stop(self.problem)

    async def run[T](self, work: Coroutine[Any, Any, T], failed: str) -> T:
        """Wait for `work`, unless something stops the replacement first."""
        if self.problem is not None:
            work.close()
            self.check()
        loop = asyncio.get_running_loop()
        task, stop = loop.create_task(work), loop.create_task(self.stopped.wait())
        try:
            await asyncio.wait({task, stop}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            task.cancel()
            stop.cancel()
            await asyncio.wait({task, stop})
        self.check()
        if task.cancelled():
            raise _Stop(failed)
        if (error := task.exception()) is not None:
            _LOGGER.warning("A step of a replacement failed: %s", type(error).__name__)
            raise _Stop(failed)
        return task.result()


class Handover:
    """Replaces one automation at a time and keeps the way back open."""

    def __init__(
        self,
        hass: HomeAssistant,
        store: SettingsStore,
        memory: Memory,
        read: Callable[[], list[Finding]],
        serve: Callable[[Finding], Awaitable[bool]],
        tell: Callable[[str, dict[str, Any]], None],
        backup: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.hass = hass
        self.store = store
        self.memory = memory
        self._read = read
        self._serve = serve
        self._tell = tell
        self._make_backup = backup or self._call_backup
        self._lock = asyncio.Lock()
        self._job: _Job | None = None
        self._ready = False
        self._closed = False
        self._restoring_all = 0
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._timers: dict[float, CALLBACK_TYPE] = {}
        self._load()

    # ------------------------------------------------------------------ what others see

    @property
    def notes(self) -> dict[str, Note]:
        """A copy of the journal."""
        return copy.deepcopy(self._notes)

    def lamps_given_back(self) -> set[str]:
        """Lamps of replacements that TARS must not switch by itself, because the old one is or may be in charge."""
        return {lamp for note in self._notes.values() if self._is_given_back(note) for lamp in note["lamps"]}

    def _is_given_back(self, note: Note) -> bool:
        value = self._value(note["entity_id"])
        match note["phase"]:
            case "switching":
                return True
            case "restoring":
                return not note["gone"]
            case "serving" | "done":
                return value == STATE_ON or note["on_again"]
            case _:
                return value not in (None, STATE_OFF)

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        self._load()
        self._closed = False
        if self.hass.state is CoreState.running:
            await self._recover()
        else:
            self._unsubscribe.append(async_at_started(self.hass, self._at_started))

    async def async_stop(self) -> None:
        self._closed, self._ready = True, False
        if (job := self._job) is not None:
            await self._end(job, "busy")
        for unsubscribe in [*self._unsubscribe, *self._timers.values()]:
            unsubscribe()
        self._unsubscribe.clear()
        self._timers.clear()
        async with self._lock:  # let a comparison under way finish
            pass

    async def _at_started(self, hass: HomeAssistant) -> None:
        await self._recover()

    async def _recover(self) -> None:
        """Take back what was interrupted, then compare with the notes."""
        if self._closed:
            return
        restarted = not self.hass.data.get(_RAN_BEFORE)
        self.hass.data[_RAN_BEFORE] = True
        self._listen()
        async with self._lock:
            unfinished = [key for key, note in self._notes.items() if note["phase"] in ("switching", "serving")]
            for finding_id in unfinished:
                self._notes[finding_id].update(phase="restoring", why="rollback")
                await self._saved(finding_id)
                self._say("failed", finding_id, problem=None)
        await self._compare(restarted)
        self._ready = True
        _LOGGER.debug("Compared %d notes, %d were unfinished", len(self._notes), len(unfinished))

    # ------------------------------------------------------------------ replace

    async def async_replace(self, finding_id: str, seen: str, user_id: str) -> Result:
        """Replace exactly this one. `seen` is the fingerprint the person saw."""
        if not user_id:
            return _result("not_allowed")
        if self._job is not None or not self._ready or self._restoring_all or self.hass.is_stopping:
            return _result("busy")
        job = self._job = _Job(finding_id)
        task = self.hass.async_create_background_task(self._replace(job, seen, user_id), f"{DOMAIN} handover")
        task.add_done_callback(lambda _: self._forget(job))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            job.stop("refused")
            while not job.ended.is_set():  # cancelled again: the way back still comes first
                try:
                    await job.ended.wait()
                except asyncio.CancelledError:
                    continue
            raise

    async def _replace(self, job: _Job, seen: str, user_id: str) -> Result:
        try:
            return _result(await self._switch_over(job, seen, user_id))
        finally:
            self._forget(job)

    def _forget(self, job: _Job) -> None:
        if self._job is job:
            self._job = None
        job.ended.set()

    async def _end(self, job: _Job, problem: str) -> None:
        job.stop(problem)
        await job.ended.wait()

    async def _switch_over(self, job: _Job, seen: str, user_id: str) -> str | None:
        async with self._lock:
            # 1. check again
            finding = self._finding(job.id)
            previous = self._notes.get(job.id)
            if problem := self._refusal(finding, previous, seen):
                return problem
            assert finding is not None
            if self._is_replaced(previous, finding):
                return None
            # 2. write down first
            self._notes[job.id] = self._new_note(finding, user_id)
            if not await self._saved(job.id):
                self._put_back(job.id, previous)
                return "refused"
        try:
            await self._steps(job, finding)
        except _Stop as stop:
            await self._take_back(job, stop.problem)
            return stop.problem
        except BaseException as error:
            await self._take_back(job, "refused")
            if not isinstance(error, Exception):
                raise
            _LOGGER.warning("A replacement failed: %s", type(error).__name__)
            return "refused"
        self._say("replaced", job.id)
        return None

    def _refusal(self, finding: Finding | None, previous: Note | None, seen: str) -> str | None:
        if finding is None:
            return "gone"
        ours = previous is not None and previous["phase"] == "done"
        # what TARS switched off itself reads as "off": it may be confirmed again, as long as it is unchanged
        unchanged_and_ours = ours and previous is not None and previous["fingerprint"] == finding["fingerprint"]
        verdict = finding["verdict"]
        if verdict not in DECIDABLE and not (verdict == "off" and unchanged_and_ours):
            return "not_allowed"
        if finding["fingerprint"] != seen:
            return "changed"
        entity_id = finding["entity_id"]
        if entity_id.partition(".")[0] not in DOMAINS:
            return "not_allowed"
        entry = er.async_get(self.hass).async_get(finding["id"])
        if entry is not None and entry.entity_id != entity_id:
            return "changed"
        value = self._value(entity_id)
        if value is None:
            return "gone"
        if value in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return "refused"
        if value == STATE_OFF and not ours:
            return "not_allowed"
        return None

    def _is_replaced(self, previous: Note | None, finding: Finding) -> bool:
        return (
            previous is not None
            and previous["phase"] == "done"
            and not previous["on_again"]
            and previous["fingerprint"] == finding["fingerprint"]
            and self._value(finding["entity_id"]) == STATE_OFF
        )

    def _new_note(self, finding: Finding, user_id: str) -> Note:
        state = self.hass.states.get(finding["entity_id"])
        last_run = state.attributes.get("last_triggered") if state else None
        settings = self.store.settings
        chosen = settings["others"].get(finding["id"], {}).get("lamps", []) if settings else []
        return {
            "phase": "switching",
            "why": None,
            "entity_id": finding["entity_id"],
            "name": finding["name"],
            "fingerprint": finding["fingerprint"],
            "was_on": True,
            "last_run": last_run.isoformat() if isinstance(last_run, datetime) else last_run,
            "lamps": sorted({*finding["lamps"], *chosen}),
            "date": dt_util.utcnow().isoformat(),
            "by": user_id,
            "on_again": False,
            "changed": None,
            "gone": False,
        }

    async def _steps(self, job: _Job, finding: Finding) -> None:
        """Steps 3 to 6. Whatever raises here is taken back."""
        entity_id = finding["entity_id"]
        if self._wants_backup():
            await job.run(self._backup(), "refused")
        # 4 and 5. new triggers are ignored from here on, what already runs goes on
        async with self._lock:
            job.check()
            self._check_unchanged(finding)
            if not await self._switch(entity_id, on=False):
                raise _Stop("refused")
        if entity_id.startswith("automation."):
            try:
                async with asyncio.timeout(MAX_WAIT):
                    await job.run(self._at_rest(entity_id), "refused")
            except TimeoutError:
                raise _Stop("still_running") from None
        await self._enter(job, finding, "serving")
        # 6. TARS takes over
        if await job.run(self._ask(finding), "not_served") is not True:
            raise _Stop("not_served")
        await self._enter(job, finding, "done")

    async def _enter(self, job: _Job, finding: Finding, phase: str) -> None:
        """Go on to the next phase, if the old one is still off and still the same."""
        async with self._lock:
            job.check()
            self._check_unchanged(finding)
            if (value := self._value(finding["entity_id"])) != STATE_OFF:
                raise _Stop("changed" if value == STATE_ON else "refused")
            self._notes[job.id]["phase"] = phase
            if not await self._saved(job.id):
                raise _Stop("refused")
            if phase == "done":
                await self._remember_states()

    def _check_unchanged(self, finding: Finding) -> None:
        now = self._finding(finding["id"])
        if now is None or self._value(finding["entity_id"]) is None:
            raise _Stop("gone")
        if now["fingerprint"] != finding["fingerprint"] or now["verdict"] in UNTOUCHABLE:
            raise _Stop("changed")

    async def _ask(self, finding: Finding) -> bool:
        return await self._serve(copy.deepcopy(finding))

    async def _at_rest(self, entity_id: str) -> None:
        moved = asyncio.Event()

        @callback
        def changed(event: Event[Any]) -> None:
            moved.set()

        unsubscribe = async_track_state_change_event(self.hass, [entity_id], changed)
        try:
            while (state := self.hass.states.get(entity_id)) and state.attributes.get("current", 0) > 0:
                await moved.wait()
                moved.clear()
        finally:
            unsubscribe()

    def _wants_backup(self) -> bool:
        if not (settings := self.store.settings) or not settings["backup"]:
            return False
        last = dt_util.parse_datetime(self._backup_at) if self._backup_at else None
        return last is None or dt_util.utcnow() - last > BACKUP_GOOD_FOR

    async def _backup(self) -> None:
        # stopping the replacement must not cut a backup in half
        await asyncio.shield(self._make_backup())
        self.note_backup()

    @callback
    def note_backup(self) -> None:
        """There is a fresh backup, whoever made it."""
        self._backup_at = dt_util.utcnow().isoformat()
        self._write()

    async def _call_backup(self) -> None:
        for service in ("create", "create_automatic"):
            if self.hass.services.has_service("backup", service):
                await self.hass.services.async_call("backup", service, blocking=True)
                return
        raise HomeAssistantError("Home Assistant offers no backup")

    async def _take_back(self, job: _Job, problem: str) -> None:
        """Step 7, in reverse order: TARS lets go of the lamps first, then the old one comes back."""
        if self.hass.is_stopping:
            return  # the note stays unfinished, the next start takes it back
        async with self._lock:
            note = self._notes[job.id]
            note.update(phase="restoring", why="rollback", on_again=job.switched_on)
            await self._saved(job.id)  # on disk it is unfinished either way
            if job.switched_on:
                self._say("back_on", job.id)
            else:
                self._say("failed", job.id, problem=problem)
            if await self._bring_back(job.id) == "gone":
                note["gone"] = True  # kept: what comes back from a mended configuration is still off
                self._write()

    # ------------------------------------------------------------------ restore

    async def async_restore(self, finding_id: str) -> Result:
        """Bring back what TARS switched off, if it is still the same."""
        if (job := self._job) is not None and job.id == finding_id:
            await self._end(job, "changed")
        async with self._lock:
            return _result(await self._restore(finding_id))

    async def async_restore_all(self) -> dict[str, Result]:
        """Everything TARS switched off, also when it is removed. What can't be brought back is in the answer."""
        self._restoring_all += 1
        try:
            if (job := self._job) is not None:
                await self._end(job, "changed")
            replaced = [key for key, note in self._notes.items() if note["phase"] != "restored"]
            return {finding_id: await self.async_restore(finding_id) for finding_id in replaced}
        finally:
            self._restoring_all -= 1

    async def _restore(self, finding_id: str) -> str | None:
        if (note := self._notes.get(finding_id)) is None:
            return "gone"
        if note["phase"] == "restored":
            return None
        self._follow_rename(finding_id)
        if self._is_gone(note):
            note["gone"] = True
            self._write()
            return "gone"
        if note["phase"] == "done" and self._value(note["entity_id"]) not in (None, STATE_UNAVAILABLE):
            finding = self._finding(finding_id)
            if finding is None or finding["fingerprint"] != note["fingerprint"]:
                note["changed"] = finding["fingerprint"] if finding else ""
                self._write()
                return "changed"
        if note["phase"] != "restoring":
            note.update(phase="restoring", why="restore")
        # unlike a replacement, the way back stays open when the disk is full
        await self._saved(finding_id)
        if (problem := await self._bring_back(finding_id)) is None:
            self._say("restored", finding_id)
        return problem

    async def _bring_back(self, finding_id: str) -> str | None:
        note = self._notes[finding_id]
        if self._is_gone(note):
            return "gone"
        if not await self._switch(note["entity_id"], on=True):
            self._later(RETRY)
            return "refused"
        await self._remember_states()
        note.update(phase="restored", why=None)
        await self._saved(finding_id)
        return None

    # ------------------------------------------------------------------ comparing with the notes

    def _listen(self) -> None:
        bus = self.hass.bus
        self._unsubscribe += [
            bus.async_listen(EVENT_STATE_CHANGED, self._state_changed, event_filter=self._is_noted),
            bus.async_listen(EVENT_AUTOMATION_RELOADED, self._reloaded),
            bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed),
        ]

    @callback
    def _is_noted(self, data: Any) -> bool:
        return any(note["entity_id"] == data["entity_id"] for note in self._notes.values())

    @callback
    def _state_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state == new.state:
            return
        switched_on = old is not None and new is not None and old.state == STATE_OFF and new.state == STATE_ON
        for finding_id, note in list(self._notes.items()):
            if note["entity_id"] != event.data["entity_id"]:
                continue
            job = self._job if self._job is not None and self._job.id == finding_id else None
            if job is not None and note["phase"] in ("switching", "serving"):
                if switched_on:
                    job.switched_on = True
                    job.stop("changed")
            elif switched_on and note["phase"] == "done":
                self._switched_on_again(finding_id)
            else:
                self._later(SETTLE)

    def _switched_on_again(self, finding_id: str) -> None:
        """Somebody else decided. TARS does not fight it, it says so once."""
        if self._notes[finding_id]["on_again"]:
            return
        self._notes[finding_id]["on_again"] = True
        self._write()
        self.hass.async_create_background_task(self.memory.async_flush(), f"{DOMAIN} handover")
        self._say("back_on", finding_id)

    @callback
    def _reloaded(self, event: Event[Any]) -> None:
        self._later(SETTLE)

    @callback
    def compare_soon(self) -> None:
        """Something that automations use has changed."""
        if self._ready:
            self._later(SETTLE)

    @callback
    def _registry_changed(self, event: Event[Any]) -> None:
        entity_id = event.data["entity_id"]
        if event.data["action"] == "update" and (old := event.data.get("old_entity_id")):
            for note in self._notes.values():
                if note["entity_id"] == old:
                    note["entity_id"] = entity_id
                    self._write()
        if entity_id.partition(".")[0] in DOMAINS:
            self._later(SETTLE)

    def _later(self, seconds: float) -> None:
        """Compare again after this long. Asking again starts the waiting anew."""
        if cancel := self._timers.pop(seconds, None):
            cancel()
        if self._closed:
            return

        @callback
        def due(now: datetime) -> None:
            self._timers.pop(seconds, None)
            self.hass.async_create_background_task(self._compare(restarted=False), f"{DOMAIN} handover")

        self._timers[seconds] = async_call_later(self.hass, seconds, due)

    async def _compare(self, restarted: bool) -> None:
        async with self._lock:
            if self._closed or (findings := self._findings()) is None:
                return
            for finding_id in list(self._notes):
                if self._job is not None and self._job.id == finding_id:
                    continue
                self._follow_rename(finding_id)
                match self._notes[finding_id]["phase"]:
                    case "restoring":
                        await self._retry(finding_id, findings.get(finding_id))
                    case "done":
                        await self._check_replaced(finding_id, findings.get(finding_id), restarted)
                    case "restored" if self._is_gone(self._notes[finding_id]):
                        del self._notes[finding_id]
            self._notice_new(findings)
            self._write()

    async def _retry(self, finding_id: str, finding: Finding | None) -> None:
        note = self._notes[finding_id]
        if self._is_gone(note):
            self._mark_gone(finding_id)
            return
        note["gone"] = False
        if self._value(note["entity_id"]) in (None, STATE_UNAVAILABLE):
            return
        asked_for = note["why"] == "restore"
        if asked_for and (finding is None or finding["fingerprint"] != note["fingerprint"]):
            note.update(phase="done", why=None, changed=finding["fingerprint"] if finding else "")
            self._say("changed", finding_id)
        elif await self._bring_back(finding_id) is None and asked_for:
            self._say("restored", finding_id)

    async def _check_replaced(self, finding_id: str, finding: Finding | None, restarted: bool) -> None:
        note = self._notes[finding_id]
        if self._is_gone(note):
            self._mark_gone(finding_id)
            return
        if (value := self._value(note["entity_id"])) in (None, STATE_UNAVAILABLE):
            return  # nothing to compare with until it is back
        note["gone"] = False
        now = finding["fingerprint"] if finding else ""
        if finding is None or finding["verdict"] in UNTOUCHABLE:
            # Somebody has made something else of it: an alarm, a button, or nothing to do with light at all.
            # That must not stay off because of TARS.
            note.update(phase="restoring", why="rollback", changed=now)
            await self._saved(finding_id)
            self._say("needed", finding_id)
            await self._bring_back(finding_id)
            return
        if now != note["fingerprint"]:
            # not what the person confirmed: it stays as it is, on or off
            if note["changed"] != now:
                note["changed"] = now
                self._say("changed", finding_id)
            return
        note["changed"] = None
        if value != STATE_ON or note["on_again"]:
            return
        if not (restarted or finding.get("returns")):
            self._switched_on_again(finding_id)
        elif not await self._switch(note["entity_id"], on=False):
            note["on_again"] = True
            self._say("failed", finding_id, problem="refused")

    def _mark_gone(self, finding_id: str) -> None:
        if not self._notes[finding_id]["gone"]:
            self._notes[finding_id]["gone"] = True
            self._say("changed", finding_id)

    def _follow_rename(self, finding_id: str) -> None:
        """The id of a finding stays, its entity id may have been changed, also while TARS was not loaded."""
        if entry := er.async_get(self.hass).async_get(finding_id):
            self._notes[finding_id]["entity_id"] = entry.entity_id

    def _notice_new(self, findings: dict[str, Finding]) -> None:
        if self._known is None:
            self._known = sorted(findings)
            return
        for finding_id in sorted(findings.keys() - set(self._known)):
            self._known.append(finding_id)
            if findings[finding_id]["verdict"] != "off":
                self._say("new", finding_id)

    # ------------------------------------------------------------------ Home Assistant

    async def _switch(self, entity_id: str, *, on: bool) -> bool:
        """Switch and read back. False after three attempts."""
        domain = entity_id.partition(".")[0]
        data: dict[str, Any] = {ATTR_ENTITY_ID: entity_id}
        if domain == "automation" and not on:
            data["stop_actions"] = False
        service, target = (SERVICE_TURN_ON, STATE_ON) if on else (SERVICE_TURN_OFF, STATE_OFF)
        for attempt in range(ATTEMPTS):
            if self._value(entity_id) == target:
                return True
            if attempt:
                await asyncio.sleep(PAUSE)
            try:
                async with asyncio.timeout(SERVICE_LIMIT):
                    await self.hass.services.async_call(domain, service, data, blocking=True)
            except Exception as error:
                _LOGGER.warning("Switching failed: %s", type(error).__name__)
        return self._value(entity_id) == target

    async def _remember_states(self) -> None:
        """Home Assistant saves on and off only now and then. A crash must not undo what was just switched."""
        if not self.hass.is_stopping:
            await restore_state.async_get(self.hass).async_dump_states()

    def _value(self, entity_id: str) -> str | None:
        state = self.hass.states.get(entity_id)
        return state.state if state else None

    def _is_gone(self, note: Note) -> bool:
        entity_id = note["entity_id"]
        if (state := self.hass.states.get(entity_id)) is None:
            return er.async_get(self.hass).async_get(entity_id) is None
        # an automation that left the configuration stays behind as a "restored" placeholder
        return entity_id.startswith("automation.") and state.attributes.get(ATTR_RESTORED) is True

    def _findings(self) -> dict[str, Finding] | None:
        try:
            return {finding["id"]: finding for finding in self._read()}
        except Exception as error:
            _LOGGER.warning("Reading what switches the light failed: %s", type(error).__name__)
            return None

    def _finding(self, finding_id: str) -> Finding | None:
        return (self._findings() or {}).get(finding_id)

    def _say(self, event: str, finding_id: str, **more: Any) -> None:
        _LOGGER.debug("Handover: %s", event)
        try:
            self._tell(event, {"id": finding_id, **more})
        except Exception as error:
            _LOGGER.warning("Telling about a replacement failed: %s", type(error).__name__)

    # ------------------------------------------------------------------ the journal

    def _load(self) -> None:
        journal = self.memory.get("handover") or {}
        self._notes: dict[str, Note] = journal.get("notes", {})
        self._known: list[str] | None = journal.get("known")
        self._backup_at: str | None = journal.get("backup_at")

    def _write(self) -> None:
        journal = {"notes": self._notes, "known": self._known, "backup_at": self._backup_at}
        self.memory.async_set("handover", journal)

    async def _saved(self, finding_id: str) -> bool:
        """Write the journal now and say whether this note really is on disk."""
        self._write()
        wanted = copy.deepcopy(self._notes.get(finding_id))
        try:
            await self.memory.async_flush()
            # saving only logs a failed write, so nothing but reading the file tells whether it worked
            disk = await Store[dict[str, Any]](self.hass, 1, f"{DOMAIN}.state", private=True).async_load()
            return disk is not None and disk["handover"]["notes"].get(finding_id) == wanted
        except Exception as error:
            _LOGGER.warning("Writing the journal failed: %s", type(error).__name__)
            return False

    def _put_back(self, finding_id: str, previous: Note | None) -> None:
        if previous is None:
            self._notes.pop(finding_id, None)
        else:
            self._notes[finding_id] = previous
        self._write()


def _result(problem: str | None) -> Result:
    return {"ok": problem is None, "problem": problem}
