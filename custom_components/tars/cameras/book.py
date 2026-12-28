"""The reports: what happened where, and what each camera has of it. Pure, without Home Assistant.

Times are seconds since 1970. A line with place and time is never deleted by itself: deleting takes photo and video, and
only a test disappears completely. Everything is kept in plain dicts, so that what is saved is what TARS works with.
"""

from __future__ import annotations

import re
import secrets
from bisect import bisect_left, bisect_right, insort
from calendar import monthrange
from collections.abc import Iterable
from datetime import datetime, tzinfo
from typing import Any, Final

type Json = dict[str, Any]

WHATS: Final = ("motion", "door", "window")
WHYS: Final = ("watch", "empty", "asked", "test")
# reports for these reasons can grow together. What somebody asked for or tried out always stands on its own.
MERGING: Final = ("watch", "empty")
STATES: Final = ("waiting", "there", "missing", "deleted")
SOURCES: Final = (None, "own", "recorder")
# why a video that was filmed is not kept: its sound could not be taken out
LOST: Final = (None, "sound")
# what becomes part of a file name. Nothing else may, or saved data could lead out of the folder.
REPORT_ID: Final = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")
TAKE_KEY: Final = re.compile(r"[0-9a-f]{16}")

# all in seconds
SAME: Final = 5 * 60
# a video begins this long before the movement and ends this long after the last one, and is never longer
BEFORE: Final = 10
AFTER: Final = 25
LONGEST: Final = 5 * 60
# what a camera films by itself in one go: the seconds before can be up to two segments of a stream more than asked for
ONE_GO: Final = LONGEST - 20
# how long somebody takes to come through a door or window
CONTACT: Final = 35
# what a recorder needs until the end of a recording can be asked for
READY: Final = 20
# between tries, the last one again and again
RETRY: Final = (60, 300, 1800, 7200, 21600)
GIVE_UP: Final = 3 * 86400
# "nothing recorded at that time" is believed this long after the end
FINAL: Final = 10 * 60

MOST: Final = 20_000
MOST_PHOTOS: Final = 5

MONTHS: Final = (1, 3, 6, 12, 0)
MONTH: Final = 30.44 * 86400
# the outlook for "keep everything" looks this far
AHEAD: Final = 730 * 86400
# what is assumed while there is little experience: reports a day, bytes of a report with a recording
ASSUMED_A_DAY: Final = 1.0
ASSUMED_SIZE: Final = 10_000_000
# the assumption counts like this many days and recordings, what is measured displaces it
ASSUMED_DAYS: Final = 14
ASSUMED_RECORDINGS: Final = 5
# no date after this year 5000, so that every saved time can be shown
LATEST_TIME: Final = 1e11


def months_back(moment: float, months: int, zone: tzinfo | None = None) -> float:
    """Same day and time so many months before; at the end of a month the last day there is."""
    then = datetime.fromtimestamp(moment, zone)
    year, month = divmod(then.year * 12 + then.month - 1 - months, 12)
    day = min(then.day, monthrange(year, month + 1)[1])
    return then.replace(year=year, month=month + 1, day=day).timestamp()


def _at(report: Json) -> float:
    return report["at"]


def _size(take: Json) -> int:
    return take["video"] + sum(take["photos"])


def _has_files(report: Json) -> bool:
    return any(take["video"] or any(take["photos"]) for take in report["takes"])


def _is_wanted(report: Json) -> bool:
    """There is a recording, or one is still to come."""
    return _has_files(report) or any(take["state"] == "waiting" for take in report["takes"])


def _spot(report_room: str | None, device: str) -> tuple[str, str]:
    """What counts as the same place."""
    return ("room", report_room) if report_room else ("device", device)


def _settle(take: Json) -> None:
    """No more tries: what there is stays."""
    take["state"] = "there" if take["video"] else "missing"


def _is_time(value: Any) -> bool:
    return type(value) in (int, float) and 0 <= value < LATEST_TIME


def _is_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _read_take(raw: Any) -> Json | None:
    """A saved take as a copy, None if anything about it is wrong."""
    photos = raw["photos"]
    if not (
        isinstance(raw["camera"], str)
        and isinstance(raw["name"], str)
        and TAKE_KEY.fullmatch(raw["key"])
        and isinstance(photos, list)
        and len(photos) <= MOST_PHOTOS
        and all(map(_is_count, photos))
        and _is_count(raw["video"])
        and raw["source"] in SOURCES
        and raw["state"] in STATES
        and raw["lost"] in LOST
        and (raw["upto"] is None or _is_time(raw["upto"]))
        and _is_count(raw["tries"])
        and _is_time(raw["next"])
    ):
        return None
    return {**raw, "photos": list(photos)}


def _read(raw: Any) -> Json | None:
    """A saved report as a copy, None if anything about it is wrong or missing."""
    try:
        if not (
            REPORT_ID.fullmatch(raw["id"])
            and raw["what"] in WHATS
            and raw["why"] in WHYS
            and all(isinstance(raw[key], str) for key in ("device", "entity", "place"))
            and all(raw[key] is None or isinstance(raw[key], str) for key in ("room", "by"))
            and _is_time(raw["at"])
            and all(raw[key] is None or _is_time(raw[key]) for key in ("until", "done"))
            and isinstance(raw["takes"], list)
        ):
            return None
        takes = [_read_take(take) for take in raw["takes"]]
    except (KeyError, TypeError):
        return None
    if None in takes:
        return None
    report = {**raw, "takes": takes}
    # only a door or window can still be open
    if report["what"] == "motion" and report["until"] is None:
        report["until"] = report["at"]
    return report


class Book:
    """All reports, the oldest first."""

    def __init__(self, saved: Json | None = None, zone: tzinfo | None = None) -> None:
        # the zone of the home, not the one of the computer
        self._zone = zone
        self._by_id: dict[str, Json] = {}
        # the newest movement of each place, the only one that can grow
        self._latest: dict[tuple[str, str], Json] = {}
        # doors and windows nobody has seen shut yet
        self._ajar: dict[str, Json] = {}
        # deleted, but their files may still be on the disk: key of the take -> its report
        self._litter: dict[str, str] = {}
        # so many of the oldest reports are known to have files, and can't be dropped
        self._kept = 0
        raws = saved.get("reports") if isinstance(saved, dict) else None
        litter = saved.get("litter") if isinstance(saved, dict) else None
        for key, report in litter.items() if isinstance(litter, dict) else ():
            strings = isinstance(key, str) and isinstance(report, str)
            if strings and TAKE_KEY.fullmatch(key) and REPORT_ID.fullmatch(report):
                self._litter[key] = report
        for raw in raws if isinstance(raws, list) else []:
            if (report := _read(raw)) is not None:
                self._by_id.setdefault(report["id"], report)
        self._reports: list[Json] = sorted(self._by_id.values(), key=_at)
        for report in self._reports:
            self._remember(report)

    # ------------------------------------------------------------------ reading

    def data(self) -> Json:
        """What is saved."""
        return {"reports": list(self._reports)} | ({"litter": dict(self._litter)} if self._litter else {})

    def get(self, report: str) -> Json | None:
        return self._by_id.get(report)

    def take(self, report: str, camera: str) -> Json | None:
        found = self._by_id.get(report)
        return next((take for take in found["takes"] if take["camera"] == camera), None) if found else None

    def open(self) -> list[Json]:
        """Not ticked off, the newest first."""
        return [report for report in reversed(self._reports) if report["done"] is None]

    def ajar(self) -> list[Json]:
        """Doors and windows nobody has seen shut yet, also those that have been ticked off."""
        return list(self._ajar.values())

    @property
    def count(self) -> int:
        return len(self._reports)

    def page(
        self, before: float | None, count: int, only_open: bool = False, since: float | None = None
    ) -> tuple[list[Json], bool]:
        """The newest first, from `before` further back. The second value says whether there are more."""
        end = len(self._reports) if before is None else bisect_left(self._reports, before, key=_at)
        start = 0 if since is None else bisect_left(self._reports, since, key=_at)
        found: list[Json] = []
        for index in range(end - 1, start - 1, -1):
            report = self._reports[index]
            if only_open and report["done"] is not None:
                continue
            if len(found) >= count:
                return found, True
            found.append(report)
        return found, False

    def between(self, since: float, until: float) -> list[Json]:
        """What there was in this time, the oldest first."""
        end = bisect_right(self._reports, until, key=_at)
        return [report for report in self._reports[:end] if (report["until"] or report["at"]) >= since]

    def span(self, report: Json) -> tuple[float, float]:
        """From when to when the video goes."""
        at = report["at"]
        last = max(at, report["until"] or at) if report["what"] == "motion" else at + CONTACT
        return at - BEFORE, min(last + AFTER, at - BEFORE + LONGEST)

    # ------------------------------------------------------------------ what happens

    def note(
        self,
        what: str,
        place: str,
        room: str | None,
        device: str,
        entity: str,
        why: str,
        now: float,
        cameras: list[tuple[str, str]],
    ) -> tuple[Json, bool]:
        """A new report, or the movement at the same place goes on. True: a new one.

        What has been ticked off never grows: new movement is a new report. The same goes for one whose recording has
        been deleted, because nothing would be recorded for it any more.
        """
        if what not in WHATS or why not in WHYS:
            raise ValueError("Unknown kind of report")
        if what == "motion" and why in MERGING:
            report = self._latest.get(_spot(room, device))
            deleted = report and any(take["state"] == "deleted" for take in report["takes"])
            if report and report["done"] is None and not deleted and 0 <= now - report["until"] <= SAME:
                self._longer(report, now, cameras)
                return report, False
        if what != "motion":
            # it opens again, so it has been shut since, even if nobody has seen it
            self.closed(device, now)
        stamp = datetime.fromtimestamp(now, self._zone).strftime("%Y%m%d-%H%M%S")
        while (new_id := f"{stamp}-{secrets.token_hex(3)}") in self._by_id:
            pass
        report = {
            "id": new_id,
            "what": what,
            "device": device,
            "entity": entity,
            "room": room,
            "place": place,
            "why": why,
            "at": now,
            "until": now if what == "motion" else None,
            "done": None,
            "by": None,
            "takes": [],
        }
        self._add_takes(report, cameras)
        self._by_id[new_id] = report
        # the clock may have gone back
        if self._reports and self._reports[-1]["at"] > now:
            self._kept = 0
        insort(self._reports, report, key=_at)
        self._remember(report)
        self._trim(report)
        return report, True

    def closed(self, device: str, now: float) -> Json | None:
        """A door or window is shut again: its last report gets its end."""
        report = next((report for report in self._ajar.values() if report["device"] == device), None)
        if report:
            report["until"] = max(report["at"], now)
            del self._ajar[report["id"]]
        return report

    def _remember(self, report: Json) -> None:
        if report["what"] == "motion" and report["why"] in MERGING:
            self._latest[_spot(report["room"], report["device"])] = report
        elif report["what"] != "motion" and report["until"] is None:
            self._ajar[report["id"]] = report

    def _add_takes(self, report: Json, cameras: Iterable[tuple[str, str]]) -> None:
        """One take for each camera that has none yet."""
        known = {take["camera"] for take in report["takes"]}
        end = self.span(report)[1]
        for camera, name in cameras:
            if camera in known:
                continue
            known.add(camera)
            report["takes"].append(
                {
                    "camera": camera,
                    "name": name,
                    "key": secrets.token_hex(8),
                    "photos": [],
                    "video": 0,
                    "source": None,
                    "state": "waiting",
                    "lost": None,
                    "upto": None,
                    "tries": 0,
                    "next": end + READY,
                }
            )

    def _longer(self, report: Json, now: float, cameras: list[tuple[str, str]]) -> None:
        """The movement goes on: a video that now ends too early is due again."""
        before = self.span(report)[1]
        report["until"] = max(report["until"], now)
        end = self.span(report)[1]
        if end > before:
            for take in report["takes"]:
                # photos without a video don't get longer
                photos_only = take["state"] == "there" and not take["video"]
                covered = take["upto"] is not None and take["upto"] >= end
                if take["state"] != "deleted" and not photos_only and not covered:
                    take.update(state="waiting", tries=0, next=end + READY)
        self._add_takes(report, cameras)

    def _trim(self, newest: Json) -> None:
        """At most so many lines. The oldest without a recording go, one with files or waiting for them never does."""
        while len(self._reports) > MOST:
            index = self._kept
            while index < len(self._reports) and _has_files(self._reports[index]):
                index += 1
            self._kept = index
            while index < len(self._reports) and (
                self._reports[index] is newest or _is_wanted(self._reports[index])
            ):
                index += 1
            if index >= len(self._reports):
                return
            self._forget(index)

    def _forget(self, index: int) -> None:
        report = self._reports.pop(index)
        del self._by_id[report["id"]]
        self._ajar.pop(report["id"], None)
        # whoever is just fetching for it sees that it is not wanted any more
        for take in report["takes"]:
            take["state"] = "deleted"
        spot = _spot(report["room"], report["device"])
        if self._latest.get(spot) is report:
            del self._latest[spot]

    # ------------------------------------------------------------------ recordings

    def photo(self, take: Json, n: int, size: int) -> None:
        """The size of photo number `n` of a take."""
        if not 0 <= n < MOST_PHOTOS:
            raise ValueError("No such photo")
        if take["state"] == "deleted":
            return
        photos = take["photos"]
        photos.extend([0] * (n + 1 - len(photos)))
        photos[n] = size
        # it came after everybody had given up on a video
        if take["state"] == "missing":
            take["state"] = "there"

    def filmed(self, report: Json, take: Json, size: int, upto: float, source: str, more: bool) -> None:
        """A video that goes up to `upto` is on the shelf. `more`: a recorder is still to be asked.

        Size 0: no video came. Without `more` the take is then settled with the photos it has.
        """
        if take["state"] == "deleted":
            return
        if size:
            take.update(video=size, source=source, upto=upto, lost=None)
        take["tries"] = 0
        # it may have grown while the video was being made
        if more or self.span(report)[1] > upto:
            take["state"] = "waiting"
        else:
            take["state"] = "there" if _size(take) else "missing"

    def lost(self, take: Json) -> None:
        """There was a video, and TARS did not keep it because it could not take the sound out."""
        if take["state"] != "deleted":
            take["lost"] = "sound"

    def losing(self) -> set[str]:
        """The cameras whose latest video was lost that way."""
        latest: dict[str, bool] = {}
        for report in reversed(self._reports):
            for take in report["takes"]:
                if take["lost"] or take["video"]:
                    latest.setdefault(take["camera"], bool(take["lost"]))
        return {camera for camera, lost in latest.items() if lost}

    def due(self, now: float) -> list[tuple[Json, Json]]:
        """The videos that are to be fetched now, the oldest report first."""
        return [
            (report, take)
            for report in self._reports
            for take in report["takes"]
            if take["state"] == "waiting" and take["next"] <= now
        ]

    def missed(self, report: Json, take: Json, now: float) -> None:
        """Camera or recorder can't be reached: later again, and given up after three days."""
        if take["state"] != "waiting":
            return
        take["next"] = now + RETRY[min(take["tries"], len(RETRY) - 1)]
        take["tries"] += 1
        if now - report["at"] > GIVE_UP and take["tries"] > 3:
            _settle(take)

    def nothing(self, report: Json, take: Json, now: float) -> None:
        """The recorder has nothing for that time. It may still be writing, so this is only believed a while later."""
        if take["state"] != "waiting":
            return
        if now - self.span(report)[1] > FINAL:
            _settle(take)
        else:
            self.missed(report, take, now)

    def again(self, report: str, now: float) -> bool:
        """Try once more to get what is missing. False: nothing is."""
        found = self._by_id.get(report)
        missing = [take for take in found["takes"] if take["state"] == "missing"] if found else []
        for take in missing:
            take.update(state="waiting", tries=0, next=now)
        return bool(missing)

    # ------------------------------------------------------------------ tick off and delete

    def done(self, reports: list[str] | None, on: bool, by: str, now: float) -> list[str]:
        """Tick off, or take the tick away. Without reports: all open ones. Returns what changed, for undo."""
        if reports is None:
            found = self.open()
        else:
            found = [report for each in dict.fromkeys(reports) if (report := self._by_id.get(each))]
        changed = [report for report in found if (report["done"] is None) == on]
        for report in changed:
            report.update(done=now if on else None, by=by if on else None)
        return [report["id"] for report in changed]

    def delete(self, reports: list[str], now: float) -> list[tuple[Json, list[Json]]]:
        """Note that photos and videos are gone. Their files are `litter` until the caller has removed them."""
        gone: list[tuple[Json, list[Json]]] = []
        for each in dict.fromkeys(reports):
            if not (report := self._by_id.get(each)):
                continue
            takes = [take for take in report["takes"] if take["state"] != "deleted"]
            for take in takes:
                take.update(state="deleted", photos=[], video=0, source=None, upto=None)
                self.discard(report, take)
            if report["why"] == "test":
                self._forget(self._index(report))
            elif not takes:
                continue
            gone.append((report, takes))
        if gone:
            self._kept = 0
        return gone

    def discard(self, report: Json, take: Json) -> None:
        """Files of this take may be on the disk, and nobody may see them any more."""
        self._litter[take["key"]] = report["id"]

    def litter(self) -> list[tuple[str, str]]:
        """Report and key of the takes whose files are still to be removed. It is saved, so that a restart or a disk
        that refuses changes nothing: what somebody has deleted goes.
        """
        return [(report, key) for key, report in self._litter.items()]

    def swept(self, keys: Iterable[str]) -> None:
        """Their files are gone."""
        for key in keys:
            self._litter.pop(key, None)

    def _index(self, report: Json) -> int:
        index = bisect_left(self._reports, report["at"], key=_at)
        # several may be from the same moment
        while self._reports[index] is not report:
            index += 1
        return index

    def older(self, now: float, months: int) -> list[str]:
        """The reports whose recordings are older than so many months. 0 months: none."""
        if months <= 0:
            return []
        end = bisect_left(self._reports, months_back(now, months, self._zone), key=_at)
        return [
            report["id"]
            for report in self._reports[:end]
            if _is_wanted(report)
        ]

    # ------------------------------------------------------------------ space

    def used(self) -> tuple[int, int]:
        """How many recordings there are, and their bytes."""
        sizes = [size for report in self._reports for take in report["takes"] if (size := _size(take))]
        return len(sizes), sum(sizes)

    def forecast(self, now: float, free: int, keep: int) -> Json:
        """What the disk looks like for each choice if it goes on like the last 90 days.

        Lines are counted, not files, so deleting does not change how often something happens. What else Home Assistant
        collects is not part of it.
        """
        # only what a camera records takes space, and trying out says nothing about how often something happens
        filmed = [report for report in self._reports if report["takes"] and report["why"] != "test"]
        recent = sum(1 for report in filmed if now - 90 * 86400 < report["at"] <= now)
        days = min(90.0, max(0.0, (now - filmed[0]["at"]) / 86400)) if filmed else 0.0
        sizes: list[int] = []
        for report in reversed(self._reports):
            if len(sizes) == 200:
                break
            # while the video is still to come, a report is far smaller than it will be
            if any(take["video"] or take["state"] == "there" for take in report["takes"]) and _has_files(report):
                sizes.append(sum(map(_size, report["takes"])))
        a_day = (ASSUMED_A_DAY * ASSUMED_DAYS + recent) / (ASSUMED_DAYS + days)
        size = (ASSUMED_SIZE * ASSUMED_RECORDINGS + sum(sizes)) / (ASSUMED_RECORDINGS + len(sizes))
        rate, used = a_day * size / 86400, self.used()[1]
        steps = []
        for months in MONTHS:
            takes = rate * months * MONTH if months else used + rate * AHEAD
            left = free + used - takes
            full = left < keep
            # below this no more videos are kept, so it does not get fuller than that
            left = max(left, min(free, keep))
            steps.append(
                {
                    "months": months,
                    "takes": round(max(0, free + used - left)),
                    "free": round(left),
                    "full": now + max(0, free - keep) / rate if full else None,
                }
            )
        return {"week": round(a_day * 7, 1), "size": round(size), "rough": days < 30 or len(sizes) < 10, "steps": steps}
