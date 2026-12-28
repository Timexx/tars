"""The zip for the police: a report to print, photos, videos, a table and checksums. Pure, runs in the executor.

It says no more than it knows, and nothing that somebody has named something can become markup or a formula in it.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import unicodedata
import zipfile
from collections.abc import Mapping, Sequence
from datetime import datetime, tzinfo
from html import escape
from pathlib import Path
from typing import Final, NamedTuple

from .book import Json


class Files(NamedTuple):
    """What there is of one take on the disk."""

    photos: Sequence[Path] = ()
    video: Path | None = None


class Part(NamedTuple):
    """One part of a stretch of time that was asked for as a video: from when to when it goes, and its file."""

    start: float
    end: float
    path: Path


# key: (English, German). docs/voice.md applies.
TEXTS: Final[dict[str, tuple[str, str]]] = {
    "title": ("Report of the cameras", "Bericht der Kameras"),
    "report_file": ("report.html", "Bericht.html"),
    "table_file": ("reports.csv", "Meldungen.csv"),
    "sums_file": ("checksums-SHA256.txt", "Pruefsummen-SHA256.txt"),
    "photo_folder": ("photos", "Fotos"),
    "video_folder": ("videos", "Videos"),
    "stretch_folder": ("recording", "Aufzeichnung"),
    "a_report": ("Report", "Meldung"),
    "a_camera": ("Camera", "Kamera"),
    "cameras": ("Cameras", "Kameras"),
    "one": ("1 report.", "1 Meldung."),
    "many": ("{count} reports.", "{count} Meldungen."),
    "created": ("Created on {time} by {by}.", "Erstellt am {time} von {by}."),
    "clock": (
        "All times are local time ({zone}) by the clock of Home Assistant. A clock in the picture is the one of the "
        "camera, and the two can differ.",
        "Alle Zeiten sind Ortszeit ({zone}) nach der Uhr von Home Assistant. Eine Uhr im Bild ist die der Kamera, "
        "beide können voneinander abweichen.",
    ),
    "given": (
        "The videos are as the camera or recorder gave them. Each camera shows only what is in front of it.",
        "Die Videos sind so, wie die Kamera oder der Rekorder sie geliefert hat. "
        "Jede Kamera zeigt nur, was vor ihr ist.",
    ),
    "silent": (
        "They have no sound: where there was any, TARS has taken it out.",
        "Sie haben keinen Ton: Wo es welchen gab, hat TARS ihn entfernt.",
    ),
    "proof": (
        "With {file} anybody can check that the files have not been changed since this export. "
        "It proves nothing about the time before.",
        "Mit {file} lässt sich prüfen, dass die Dateien seit diesem Export nicht verändert wurden. "
        "Über die Zeit davor sagt das nichts.",
    ),
    "motion": ("Movement", "Bewegung"),
    "door": ("Door opened", "Tür geöffnet"),
    "window": ("Window opened", "Fenster geöffnet"),
    "recording": ("Recording", "Aufnahme"),
    "watch": ("TARS was watching", "TARS hat aufgepasst"),
    "empty": ("Nobody was at home", "Niemand war zu Hause"),
    "asked": ("An automation asked for it", "Eine Automation wollte die Aufnahme"),
    "test": ("A test", "Ein Test"),
    "number": ("No", "Nr"),
    "kind": ("Kind", "Art"),
    "place": ("Place", "Ort"),
    "start": ("Start", "Beginn"),
    "end": ("End", "Ende"),
    "reason": ("Reason", "Anlass"),
    "sensor": ("Sensor", "Melder"),
    "camera": ("Camera", "Kamera"),
    "photos": ("Photos", "Fotos"),
    "video": ("Video", "Video"),
    "still": ("still open", "noch offen"),
    "no_camera": ("No camera recorded this.", "Keine Kamera hat das aufgenommen."),
    "no_photo": ("No photo.", "Kein Foto."),
    "waiting": ("No video yet.", "Noch kein Video."),
    "there": ("No video.", "Kein Video."),
    "missing": ("No video: nothing was recorded.", "Kein Video: Es wurde nichts aufgezeichnet."),
    "deleted": ("Photos and video have been deleted.", "Fotos und Video wurden gelöscht."),
    "photo_of": ("Photo of report {number}", "Foto zu Meldung {number}"),
    "stretch": ("Recording from {start} to {end}", "Aufzeichnung von {start} bis {end}"),
    "span": ("{start} to {end}", "{start} bis {end}"),
    "gap": ("No recording: {start} to {end}", "Keine Aufzeichnung: {start} bis {end}"),
}

STYLE: Final = (
    "body{font:15px/1.5 -apple-system,Segoe UI,Arial,sans-serif;color:#111;margin:32px auto;max-width:900px;"
    "padding:0 20px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:0 0 6px}"
    "h3{font-size:15px;margin:14px 0 0}"
    "p{margin:4px 0}.grey{color:#555}section{border-top:1px solid #ccc;padding:18px 0}figure{margin:10px 0 0}"
    "img{max-width:100%;height:auto;border-radius:6px;break-inside:avoid}h2,h3{break-after:avoid}"
    "td{padding:2px 16px 2px 0;vertical-align:top}code{font-size:13px}"
)
GERMAN: Final = ("ae", "oe", "ue", "Ae", "Oe", "Ue", "ss", "SS")
UMLAUTS: Final = str.maketrans(dict(zip("äöüÄÖÜßẞ", GERMAN, strict=True)))
# a spreadsheet takes a cell that begins like this for a formula
FORMULA: Final = ("=", "+", "-", "@", "\t", "\r", "\n")
# a part of a file name is never longer
LONGEST_NAME: Final = 40
CHUNK: Final = 1 << 20


def file_name(text: str, fallback: str) -> str:
    """A part of a file name that every computer can handle: ASCII, not too long, never empty."""
    plain = unicodedata.normalize("NFKD", unicodedata.normalize("NFC", text).translate(UMLAUTS))
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:LONGEST_NAME].rstrip("-") or fallback


def _cell(value: str) -> str:
    return f"'{value}" if value.startswith(FORMULA) else value


class _Archive:
    """The zip and the checksum of everything that goes into it."""

    def __init__(self, archive: zipfile.ZipFile, made: datetime) -> None:
        self._archive, self._stamp = archive, made.timetuple()[:6]
        self.sums: list[str] = []
        self._names: set[str] = set()

    def free(self, stem: str) -> str:
        """The stem, with a number if another file has it: two cameras may be called the same."""
        name, number = stem, 1
        while name in self._names:
            number += 1
            name = f"{stem}_{number}"
        self._names.add(name)
        return name

    def _entry(self, name: str, size: int) -> zipfile.ZipInfo:
        entry = zipfile.ZipInfo(name, self._stamp)
        entry.file_size, entry.external_attr = size, 0o644 << 16
        return entry

    def file(self, path: Path, name: str) -> str:
        """Copy it in piece by piece. Empty if it is not there (any more).

        The checksum is made of the very bytes that go in, so it fits even if the file is replaced meanwhile.
        """
        try:
            source = path.open("rb")
        except FileNotFoundError:
            return ""
        digest = hashlib.sha256()
        with source, self._archive.open(self._entry(name, os.fstat(source.fileno()).st_size), "w") as target:
            while chunk := source.read(CHUNK):
                digest.update(chunk)
                target.write(chunk)
        self.sums.append(f"{digest.hexdigest()}  {name}")
        return name

    def text(self, name: str, content: str) -> None:
        data = content.encode("utf-8")
        self._archive.writestr(self._entry(name, len(data)), data)
        self.sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")

    def checksums(self, name: str) -> None:
        """The last one: the sums of everything before it."""
        data = ("\n".join(self.sums) + "\n").encode("utf-8")
        self._archive.writestr(self._entry(name, len(data)), data)


def pack(
    target: Path,
    reports: Sequence[Json],
    files: Mapping[str, Files],
    parts: Sequence[Part],
    gaps: Sequence[tuple[float, float]],
    stretch: tuple[float, float] | None,
    by: str,
    camera: str,
    zone: tzinfo,
    language: str | None,
    sound: bool,
) -> int:
    """Write the zip and return its size.

    `reports`: as the book keeps them, copies, in any order. `files`: what there is of each take, under its key.
    `stretch`: the time that was asked for as one video of `camera`, `parts` what there is of it and `gaps` what there
    is not. `by`: who exports. `sound`: whether videos are kept with sound.
    """
    german = language == "de"

    def say(key: str, **values: object) -> str:
        return TEXTS[key][german].format(**values)

    def when(moment: float) -> str:
        # with the offset, because an hour comes twice when the clock goes back
        return datetime.fromtimestamp(moment, zone).strftime(
            "%d.%m.%Y, %H:%M:%S (UTC%:z)" if german else "%Y-%m-%d, %H:%M:%S (UTC%:z)"
        )

    def stamp(moment: float) -> str:
        return datetime.fromtimestamp(moment, zone).strftime("%Y-%m-%d_%H-%M-%S")

    made = datetime.now(zone)
    reports = sorted(reports, key=lambda report: report["at"])
    names = dict.fromkeys(take["name"] for report in reports for take in report["takes"])
    if stretch and camera:
        names[camera] = None
    head = [f"{say('cameras' if len(names) > 1 else 'camera')}: {', '.join(names)}."] if names else []
    if reports:
        head.append(say("one") if len(reports) == 1 else say("many", count=len(reports)))
    notes = [say("clock", zone=zone), say("given"), *([] if sound else [say("silent")])]
    notes.append(say("proof", file=say("sums_file")))
    page = [
        f'<!doctype html><html lang="{"de" if german else "en"}"><meta charset="utf-8">',
        f"<title>{say('title')}</title><style>{STYLE}</style><h1>{say('title')}</h1>",
        f"<p>{escape(' '.join(head))}</p>",
        f'<p class="grey">{escape(say("created", time=when(made.timestamp()), by=by))}</p>',
        f'<p class="grey">{escape(" ".join(notes))}</p>',
    ]
    table = io.StringIO()
    rows = csv.writer(table, delimiter=";")
    columns = ("number", "kind", "place", "start", "end", "reason", "sensor", "camera", "photos", "video")
    rows.writerow([say(column) for column in columns])

    part_path = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(part_path, "w", zipfile.ZIP_STORED, allowZip64=True) as zipped:
            archive = _Archive(zipped, made)
            for number, report in enumerate(reports, 1):
                # what an automation or a test asked for is no movement
                kind = say(report["what"] if report["entity"] else "recording")
                start = when(report["at"])
                end = when(report["until"]) if report["until"] is not None else say("still")
                reason = say(report["why"])
                lines = [(say("start"), start), (say("end"), end), (say("reason"), reason)]
                if report["entity"]:
                    lines.append((say("sensor"), report["entity"]))
                page.append(f"<section><h2>{number}. {kind}: {escape(report['place'])}</h2><table>")
                page += [f'<tr><td class="grey">{label}</td><td>{escape(value)}</td></tr>' for label, value in lines]
                page.append("</table>")
                row = [str(number), kind, report["place"], start, end, reason, report["entity"]]
                for take in report["takes"]:
                    found = files.get(take["key"], Files()) if take["state"] != "deleted" else Files()
                    stem = archive.free(
                        f"{number:03d}_{stamp(report['at'])}_{file_name(report['place'], say('a_report'))}"
                        f"_{file_name(take['name'], say('a_camera'))}"
                    )
                    photos: list[str] = []
                    for path in found.photos:
                        # not just "_2": that is what a second camera of the same name gets
                        more = f"_p{len(photos) + 1}" if photos else ""
                        if name := archive.file(path, f"{say('photo_folder')}/{stem}{more}.jpg"):
                            photos.append(name)
                    video = archive.file(found.video, f"{say('video_folder')}/{stem}.mp4") if found.video else ""
                    rows.writerow(map(_cell, [*row, take["name"], ", ".join(photos), video]))
                    page.append(f"<h3>{escape(take['name'])}</h3>")
                    if video:
                        page.append(f'<p>{say("video")}: <a href="{video}">{video}</a></p>')
                    else:
                        page.append(f'<p class="grey">{say(take["state"])}</p>')
                    page += [
                        f'<figure><img src="{name}" alt="{say("photo_of", number=number)}"></figure>' for name in photos
                    ]
                    if not photos and take["state"] != "deleted":
                        page.append(f'<p class="grey">{say("no_photo")}</p>')
                if not report["takes"]:
                    rows.writerow(map(_cell, [*row, "", "", ""]))
                    page.append(f'<p class="grey">{say("no_camera")}</p>')
                page.append("</section>")
            if stretch:
                found_parts: list[tuple[float, str]] = []
                holes = list(gaps)
                for index, piece in enumerate(sorted(parts, key=lambda piece: piece.start), 1):
                    name = f"{index:02d}_{stamp(piece.start)}_{file_name(camera, say('a_camera'))}.mp4"
                    if name := archive.file(piece.path, f"{say('stretch_folder')}/{name}"):
                        span = say("span", start=when(piece.start), end=when(piece.end))
                        found_parts.append((piece.start, f'<li><a href="{name}">{name}</a> ({span})</li>'))
                    else:
                        holes.append((piece.start, piece.end))
                found_parts += [
                    (first, f'<li class="grey">{say("gap", start=when(first), end=when(last))}</li>')
                    for first, last in holes
                ]
                heading = say("stretch", start=when(stretch[0]), end=when(stretch[1]))
                if camera:
                    heading = f"{camera}: {heading}"
                page.append(f"<section><h2>{escape(heading)}</h2><ul>")
                page += [line for _, line in sorted(found_parts)]
                page.append("</ul></section>")
            page.append("</html>")
            archive.text(say("report_file"), "".join(page))
            # the mark at the start tells a spreadsheet that it is UTF-8
            archive.text(say("table_file"), "\ufeff" + table.getvalue())
            archive.checksums(say("sums_file"))
        part_path.replace(target)
    finally:
        part_path.unlink(missing_ok=True)
    return target.stat().st_size
