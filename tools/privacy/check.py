#!/usr/bin/env python3
"""Privacy gate: refuse anything that could identify a real home or person.

Two layers:

1. Public rules (this file): shapes that never belong in the project, such as private
   IP addresses, e-mail addresses, device identifiers, coordinates or image metadata.
2. A private blocklist (names, places, networks, device IDs) that lives outside the
   repository. Its path comes from TARS_BLOCKLIST, default ~/.config/tars-publish/blocklist.txt.
   Without it the check fails, so nothing can be committed by accident.

The matching text is never printed, only file, line and rule: CI logs are public.

  check.py staged              what the next commit would contain
  check.py message FILE        a commit message
  check.py tree [PATH]         working tree, or a folder, file or zip such as a release
  check.py history [REV ...]   every blob, message and identity reachable from REV (default: --all)

  --public-only                skip the private blocklist (CI and contributors)
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

BLOCKLIST = Path(os.environ.get("TARS_BLOCKLIST", "~/.config/tars-publish/blocklist.txt")).expanduser()
BINARIES = "tools/privacy/binaries.txt"
MIN_TERMS = 20

# Invented people and phones that documentation, tests and the demo homes may use.
DEMO_NAMES = {"alex", "sam", "robin", "kim", "guest", "demo", "test", "example", "someone", "nobody", "phone", "tablet"}


class Finding(NamedTuple):
    where: str
    line: int
    rule: str


class Setup(Exception):
    """The gate itself is not usable. Always an error, never a pass."""


# --------------------------------------------------------------------------- public rules

L = r"[^\W\d_]"  # any letter, including umlauts

FORBIDDEN_FILES = re.compile(
    r"(^|/)(\._[^/]*|\.DS_Store|secrets\.yaml|\.storage(/.*)?|ip_bans\.yaml|known_devices\.yaml"
    # personal notes: only the usual public documents may have a name in capitals
    r"|(?!(README|LICENSE|CHANGELOG|CONTRIBUTING|SECURITY|CODE_OF_CONDUCT|AGENTS)\.md$)[A-Z][A-Z_]+(\.\w+)?\.md"
    r"|home-assistant.*\.(log|db).*|[^/]*\.(db|db-shm|db-wal|sqlite3?|gitbundle|tgz|pem|key|p12|pfx))$"
)


def _ip(m: re.Match[str]) -> bool:
    text, suffix = m.group(1), m.group(2) or ""
    parts = [int(p) for p in text.split(".")]
    if any(p > 255 for p in parts):
        return False
    a, b, c, _ = parts
    if text in {"0.0.0.0", "127.0.0.1", "255.255.255.255"}:
        return False
    # ranges reserved for documentation (RFC 5737)
    if (a, b, c) in {(192, 0, 2), (198, 51, 100), (203, 0, 113)}:
        return False
    # the private networks as a whole, needed to recognise "at home"
    return text + suffix not in {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8", "100.64.0.0/10"}


def _mail(m: re.Match[str]) -> bool:
    user, host = m.group(1).lower(), m.group(2).lower()
    if host.endswith("users.noreply.github.com") or user in {"noreply", "no-reply", "git"}:
        return False
    if re.fullmatch(r"[23]x\.png", host):  # a picture in double size, such as icon@2x.png. Nobody has a domain like that.
        return False
    return not re.search(r"(^|\.)example(\.(com|org|net))?$|\.(test|invalid|localhost)$", host)


def _uuid(m: re.Match[str]) -> bool:
    return not m.group(0).lower().startswith("00000000-0000-4000-8000-")  # marker for invented IDs


def _mac(m: re.Match[str]) -> bool:
    return not re.sub(r"[:-]", "", m.group(0)).lower().startswith("00005e0053")  # RFC 7042 documentation range


def _demo(m: re.Match[str]) -> bool:
    name = m.group(1).lower()
    # an event of Home Assistant, not a phone
    return name != "notification_action" and re.split(r"[_\d]", name)[0] not in DEMO_NAMES


RULES: list[tuple[str, re.Pattern[str], object]] = [
    ("ip-address", re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(/\d{1,2})?(?![\d.]*\d)"), _ip),
    ("e-mail", re.compile(r"([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)"), _mail),
    ("uuid", re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"), _uuid),
    ("mac-address", re.compile(r"(?i)\b[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}(?:[:-][0-9a-f]{2}){0,2}\b"), _mac),
    ("device-id", re.compile(r"(?i)\b(?:device_id|config_entry_id|entry_id)\b\W{1,6}[0-9a-z]{26,32}\b"), None),
    ("person", re.compile(r"\bperson\.([a-z][a-z0-9_]*)"), _demo),
    ("phone", re.compile(r"\bmobile_app_([a-z][a-z0-9_]*)"), _demo),
    # a folder called home inside this project is fine, one at the root belongs to somebody
    ("home-folder", re.compile(r"(?:/Users/|(?<![\w.~@)}-])/home/)(?!runner\b|vscode\b|node\b)[a-z][\w.-]*|/Volumes/\w+"), None),
    ("coordinates", re.compile(r"(?i)\b(?:lat|latitude|lon|lng|longitude)\b\W{1,5}-?\d{1,3}\.\d{3,}"), None),
    ("token", re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}"), None),
    ("ha-user-content", re.compile(r"\b[a-z0-9-]+\.(?:ui\.nabu\.casa|duckdns\.org|synology\.me|myfritz\.net)\b"), None),
]

ALLOW = re.compile(r"privacy: allow ([a-z-]+)")
ESCAPES = re.compile(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")
CAMEL = re.compile(r"(?<=[a-zäöüß0-9])(?=[A-ZÄÖÜ])")


# --------------------------------------------------------------------------- private blocklist


class Blocklist:
    """Lines of the form `kind: value`.

    word:  not surrounded by letters, any case (finds jo_phone, personJo, but not job)
    text:  substring, any case
    regex: Python regular expression, any case
    id:    a whole identifier, for long machine-made lists
    commit: substring that must not appear in commit messages and identities
    allow: exact text that is public on purpose, e.g. the GitHub account name
    """

    def __init__(self, lines: Iterable[str]) -> None:
        words, texts, regexes, allowed, commits = [], [], [], [], []
        self.ids: set[str] = set()
        for number, raw in enumerate(lines, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            kind, sep, value = line.partition(":")
            value = value.strip()
            if not sep or not value:
                raise Setup(f"blocklist line {number} is not 'kind: value'")
            if kind == "word":
                words.append(value)
            elif kind == "text":
                texts.append(value)
            elif kind == "regex":
                regexes.append(value)
            elif kind == "id":
                self.ids.add(value.casefold())
            elif kind == "commit":
                commits.append(value)
            elif kind == "allow":
                allowed.append(value)
            else:
                raise Setup(f"blocklist line {number} has an unknown kind")
        self.size = len(words) + len(texts) + len(regexes) + len(self.ids)
        parts = [rf"(?<!{L}){re.escape(w)}(?!{L})" for w in sorted(words, key=len, reverse=True)]
        parts += [re.escape(t) for t in texts] + [f"(?:{r})" for r in regexes]
        self.pattern = re.compile("|".join(parts), re.I) if parts else None
        self.allowed = re.compile("|".join(re.escape(a) for a in sorted(allowed, key=len, reverse=True))) if allowed else None
        self.commits = re.compile("|".join(re.escape(c) for c in commits), re.I) if commits else None
        for sample in words + texts:
            if not self.hit(sample):
                raise Setup("blocklist self-test failed: a term does not find itself")

    def hit(self, line: str) -> bool:
        if self.allowed:
            line = self.allowed.sub(" ", line)
        if self.pattern and (self.pattern.search(line) or self.pattern.search(CAMEL.sub(" ", line))):
            return True
        if self.ids:
            low = line.casefold()
            for tokens in (r"[\w.:-]+", r"[\w-]+", r"\w+"):
                if any(t.strip(".:-") in self.ids for t in re.findall(tokens, low)):
                    return True
        return False


def load_blocklist(path: Path = BLOCKLIST) -> Blocklist:
    if not path.is_file():
        raise Setup("the private blocklist is missing, nothing was checked")
    if path.stat().st_mode & 0o077:
        raise Setup("the private blocklist is readable for others (expected mode 600)")
    blocklist = Blocklist(path.read_text(encoding="utf-8").splitlines())
    if blocklist.size < MIN_TERMS:
        raise Setup(f"the private blocklist has fewer than {MIN_TERMS} terms")
    return blocklist


# --------------------------------------------------------------------------- scanning


def scan_line(line: str, blocklist: Blocklist | None) -> Iterator[str]:
    if "\\" in line:
        line = ESCAPES.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), line)
    allowed = set(ALLOW.findall(line))
    for name, pattern, test in RULES:
        if name in allowed:
            continue
        if any(test is None or test(m) for m in pattern.finditer(line)):  # type: ignore[operator]
            yield name
    if blocklist and blocklist.hit(line):  # no inline exception for this one
        yield "blocklist"


def scan_text(where: str, text: str, blocklist: Blocklist | None) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), 1):
        for rule in scan_line(line, blocklist):
            yield Finding(where, number, rule)


def metadata(data: bytes) -> bool:
    """Text, EXIF or XMP inside PNG and JPEG."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        pos = 8
        while pos + 8 <= len(data):
            size, kind = int.from_bytes(data[pos : pos + 4], "big"), data[pos + 4 : pos + 8]
            if kind in {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}:
                return True
            pos += 12 + size
        return False
    if data.startswith(b"\xff\xd8"):
        return b"Exif\x00" in data or b"http://ns.adobe.com/" in data or b"Photoshop 3.0" in data
    return False


def scan_message(where: str, text: str, blocklist: Blocklist | None) -> Iterator[Finding]:
    yield from scan_text(where, text, blocklist)
    if blocklist and blocklist.commits:
        for number, line in enumerate(text.splitlines(), 1):
            if blocklist.commits.search(line):
                yield Finding(where, number, "commit-wording")


def scan_blob(where: str, data: bytes, blocklist: Blocklist | None, known: set[str]) -> Iterator[Finding]:
    if FORBIDDEN_FILES.search(where):
        yield Finding(where, 0, "forbidden-file")
    yield from (Finding(where, 0, f"path-{r}") for r in scan_line(where, blocklist))
    if where.endswith(".zip") or data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if not name.endswith("/"):
                    yield from scan_blob(f"{where}!{name}", archive.read(name), blocklist, known)
        return
    try:
        if b"\x00" in data[:8192]:
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "binary")
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        if hashlib.sha256(data).hexdigest() not in known:
            yield Finding(where, 0, "unreviewed-binary")
        if metadata(data):
            yield Finding(where, 0, "image-metadata")
        for chunk in re.findall(rb"[\x20-\x7e\xc0-\xff]{6,}", data):
            if blocklist and blocklist.pattern and blocklist.pattern.search(chunk.decode("latin-1")):
                yield Finding(where, 0, "blocklist")
                break
        return
    yield from scan_text(where, text, blocklist)


# --------------------------------------------------------------------------- git


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def known_binaries(text: str) -> set[str]:
    return {line.split()[0] for line in text.splitlines() if line.strip() and not line.startswith("#")}


def read_known(root: Path) -> set[str]:
    path = root / BINARIES
    return known_binaries(path.read_text(encoding="utf-8")) if path.is_file() else set()


def staged(blocklist: Blocklist | None, root: Path) -> Iterator[Finding]:
    names = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMRT").decode().split("\0")
    for name in filter(None, names):
        yield from scan_blob(name, git("show", f":{name}"), blocklist, read_known(root))
    yield from identity(git("var", "GIT_AUTHOR_IDENT").decode(), "author", blocklist)
    yield from identity(git("var", "GIT_COMMITTER_IDENT").decode(), "committer", blocklist)


def identity(text: str, where: str, blocklist: Blocklist | None) -> Iterator[Finding]:
    m = re.match(r"(.*?)\s*<([^>]*)>", text)
    if not m or not (m.group(2).endswith("@users.noreply.github.com") or m.group(2) == "noreply@github.com"):
        yield Finding(where, 0, "identity-is-not-noreply")
    if blocklist and blocklist.hit(text):
        yield Finding(where, 0, "blocklist")
    if blocklist and blocklist.commits and blocklist.commits.search(text):
        yield Finding(where, 0, "commit-wording")


def tree(blocklist: Blocklist | None, root: Path, path: str | None) -> Iterator[Finding]:
    known = read_known(root)
    if path:
        start = Path(path)
        files = [start] if start.is_file() else sorted(p for p in start.rglob("*") if p.is_file() and not p.is_symlink())
        base = start.parent if start.is_file() else start
    else:
        names = git("-C", str(root), "ls-files", "-coz", "--exclude-standard").decode().split("\0")
        files, base = [root / n for n in names if n and (root / n).is_file()], root
    for file in files:
        yield from scan_blob(str(file.relative_to(base)), file.read_bytes(), blocklist, known)


def history(blocklist: Blocklist | None, root: Path, revisions: list[str]) -> Iterator[Finding]:
    revisions = revisions or ["--all"]
    commits = git("rev-list", *revisions).decode().split()
    known = read_known(root)
    for commit in commits:
        shown = git("show", "-s", "--format=%an <%ae>%x00%cn <%ce>%x00%B", commit).decode("utf-8", "replace")
        author, committer, message = shown.split("\0", 2)
        yield from identity(author, f"{commit[:10]} author", blocklist)
        yield from identity(committer, f"{commit[:10]} committer", blocklist)
        yield from scan_message(f"{commit[:10]} message", message, blocklist)
    objects = [line.partition(" ") for line in git("rev-list", "--objects", *revisions).decode().splitlines()]
    named = {oid: name for oid, _, name in objects if name}
    if not named:
        return
    kinds = git("cat-file", "--batch-check=%(objectname) %(objecttype)", data="\n".join(named).encode()).decode().split("\n")
    blobs = [line.split()[0] for line in kinds if line.endswith(" blob")]
    raw = io.BytesIO(git("cat-file", "--batch", data="\n".join(blobs).encode()))
    for _ in blobs:
        oid, _kind, size = raw.readline().split()
        data = raw.read(int(size))
        raw.read(1)
        yield from scan_blob(named[oid.decode()], data, blocklist, known)


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Privacy gate, see the head of this file.")
    parser.add_argument("mode", choices=["staged", "message", "tree", "history"])
    parser.add_argument("target", nargs="*")
    parser.add_argument("--public-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        root = Path(git("rev-parse", "--show-toplevel").decode().strip())
        blocklist = None if args.public_only else load_blocklist()
        if args.mode == "staged":
            found = staged(blocklist, root)
        elif args.mode == "message":
            found = scan_message("commit message", Path(args.target[0]).read_text(encoding="utf-8"), blocklist)
        elif args.mode == "tree":
            found = tree(blocklist, root, args.target[0] if args.target else None)
        else:
            found = history(blocklist, root, args.target)
        findings = sorted(set(found))
    except (Setup, subprocess.CalledProcessError, OSError, zipfile.BadZipFile) as error:
        print(f"privacy check could not run: {error}", file=sys.stderr)
        return 2
    for f in findings:
        print(f"{f.where}:{f.line}: {f.rule}" if f.line else f"{f.where}: {f.rule}")
    if findings:
        print(f"privacy check: {len(findings)} finding(s), nothing may leave this computer", file=sys.stderr)
        return 1
    print(f"privacy check: clean ({'public rules' if blocklist is None else 'public rules and blocklist'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
