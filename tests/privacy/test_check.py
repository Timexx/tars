"""The privacy gate has to stop planted findings and let harmless text pass."""

from __future__ import annotations

import importlib.util
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/privacy/check.py"
spec = importlib.util.spec_from_file_location("privacy_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
sys.modules["privacy_check"] = check
spec.loader.exec_module(check)

# Planted values are put together at run time, so this file passes its own gate.
IP = ".".join(["192", "168", "77", "5"])
MAIL = "jo" + "@" + "mailhost.io"
UUID = "-".join(["1b2c3d4e", "1111", "4222", "8333", "abcdefabcdef"])
MAC = ":".join(["a4", "11", "22", "33", "44", "55"])
FILLER = [f"text: filler-term-{i}" for i in range(check.MIN_TERMS)]
LIST = ["word: tom", "text: Quietnet", "id: light.oak_corner", "regex: flat no\\.? ?\\d+", "commit: made-by-robot", "allow: tom-codes", *FILLER]


def rules(line: str, blocklist=None) -> set[str]:
    return set(check.scan_line(line, blocklist))


def png(*chunks: tuple[bytes, bytes]) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + head + b"".join(chunk(*c) for c in chunks) + chunk(b"IEND", b"")


class PublicRules(unittest.TestCase):
    def test_stops(self):
        for rule, line in {
            "ip-address": f"host: {IP}",
            "e-mail": f"contact {MAIL}",
            "uuid": f'"rid": "{UUID}"',
            "mac-address": MAC,
            "device-id": "device_id: " + "ab12" * 8,
            "person": "person." + "jonas",
            "phone": "notify.mobile_app_" + "jonas_phone",
            "home-folder": "/Users/" + "jonas/x",
            "coordinates": "latitude: 47" + ".12345",
            "token": "eyJ" + "a" * 20 + "." + "b" * 20,
            "ha-user-content": "https://abc123" + ".ui.nabu.casa",
        }.items():
            with self.subTest(rule):
                self.assertIn(rule, rules(line))

    def test_lets_pass(self):
        for line in (
            "192.0.2.10 and 192.168.0.0/16 and 127.0.0.1",
            "version 2026.12.3 or 1.2.3",
            "hello@example.com, 1+demo@users.noreply.github.com",
            "brand/icon@2x.png",
            "00000000-0000-4000-8000-000000000001",
            "person.alex notify.mobile_app_sam_phone",
            "position: 12.5, latitude of the home",
            "frontend/src/home/room.ts and ./home/device and `tars/home/tones`",
        ):
            with self.subTest(line):
                self.assertEqual(rules(line), set())

    def test_a_picture_in_double_size_hides_no_address(self):
        for line in (f"icon@2x.png {MAIL}", MAIL.partition("@")[0] + "@2x.png.org", MAIL.partition("@")[0] + "@2x.pn"):
            with self.subTest(line):
                self.assertIn("e-mail", rules(line))

    def test_inline_exception_is_per_rule(self):
        self.assertEqual(rules(f"{IP}  # privacy: allow ip-address"), set())
        self.assertEqual(rules(f"{IP} {MAIL}  # privacy: allow ip-address"), {"e-mail"})


class PrivateBlocklist(unittest.TestCase):
    def setUp(self):
        self.b = check.Blocklist(LIST)

    def test_stops(self):
        for line in ("Tom", "tom_phone", "personTom", "x-TOM-y", "at quietnet.", "light.oak_corner", "'light.oak_corner'", "Flat no 7", "T\\u006fm"):
            with self.subTest(line):
                self.assertIn("blocklist", rules(line, self.b))

    def test_lets_pass(self):
        for line in ("bottom tomorrow atom", "light.oak", "light.oak_corner_2", "github.com/tom-codes/x"):
            with self.subTest(line):
                self.assertNotIn("blocklist", rules(line, self.b))

    def test_no_inline_exception(self):
        self.assertIn("blocklist", rules("Tom  # privacy: allow blocklist", self.b))

    def test_commit_wording(self):
        self.assertEqual({f.rule for f in check.scan_message("m", "Fix\n\nMade-by-Robot: yes", self.b)}, {"commit-wording"})
        self.assertEqual(rules("made-by-robot in a file is fine", self.b), set())

    def test_broken_lists_are_errors(self):
        for lines in (["name tom"], ["what: tom"], ["word:"]):
            with self.subTest(lines), self.assertRaises(check.Setup):
                check.Blocklist(lines)


class Files(unittest.TestCase):
    def scan(self, name: str, data: bytes, known: set[str] | None = None) -> set[str]:
        return {f.rule for f in check.scan_blob(name, data, check.Blocklist(LIST), known or set())}

    def test_forbidden_names(self):
        for name in ("secrets.yaml", "a/._b.py", ".storage/auth", "x/home.db", "NOTES.md", "a/MEMORY.local.md"):
            with self.subTest(name):
                self.assertIn("forbidden-file", self.scan(name, b""))

    def test_public_documents_are_fine(self):
        for name in ("README.md", "dev/README.md", "AGENTS.md", "docs/voice.md", "LICENSE"):
            with self.subTest(name):
                self.assertNotIn("forbidden-file", self.scan(name, b""))

    def test_path_is_checked_too(self):
        self.assertIn("path-blocklist", self.scan("img/tom.svg", b"<svg/>"))

    def test_binaries(self):
        clean, dirty = png(), png((b"tEXt", b"Author\0x"))
        self.assertEqual(self.scan("a.png", clean), {"unreviewed-binary"})
        self.assertEqual(self.scan("a.png", clean, {check.hashlib.sha256(clean).hexdigest()}), set())
        self.assertIn("image-metadata", self.scan("a.png", dirty, {check.hashlib.sha256(dirty).hexdigest()}))
        self.assertIn("blocklist", self.scan("a.bin", b"\0\0" + b"by Quietnet"))

    def test_inside_zip(self):
        box = io.BytesIO()
        with zipfile.ZipFile(box, "w") as z:
            z.writestr("tars/www/panel.js", "const a='Quietnet'")
        self.assertIn("blocklist", self.scan("tars.zip", box.getvalue()))


class Repository(unittest.TestCase):
    """The real command line and hooks in a throwaway repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "repo"
        self.list = Path(self.tmp.name) / "list.txt"
        self.list.write_text("\n".join(LIST))
        self.list.chmod(0o600)
        self.env = {**os.environ, "TARS_BLOCKLIST": str(self.list), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        self.dir.mkdir()
        self.git("init", "-q", "-b", "main")
        self.identity("demo", "1+demo@users.noreply.github.com")

    def git(self, *args: str, ok: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.dir, env=self.env, capture_output=True, text=True, check=ok)

    def identity(self, name: str, mail: str):
        self.git("config", "user.name", name)
        self.git("config", "user.email", mail)

    def run_check(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], cwd=self.dir, env=self.env, capture_output=True, text=True)

    def add(self, name: str, text: str):
        (self.dir / name).write_text(text)
        self.git("add", name)

    def test_staged(self):
        self.add("ok.md", "hello\n")
        self.assertEqual(self.run_check("staged").returncode, 0)
        self.add("bad.md", "hello\nQuietnet\n")
        result = self.run_check("staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("bad.md:2: blocklist", result.stdout)
        self.assertNotIn("quietnet", (result.stdout + result.stderr).lower(), "must not repeat the finding")

    def test_staged_reads_the_index_not_the_file(self):
        self.add("a.md", "Quietnet\n")
        (self.dir / "a.md").write_text("harmless\n")
        self.assertEqual(self.run_check("staged").returncode, 1)

    def test_identity(self):
        self.add("ok.md", "hello\n")
        self.identity("demo", MAIL)
        self.assertIn("identity-is-not-noreply", self.run_check("staged").stdout)
        self.identity("Tom", "1+demo@users.noreply.github.com")
        self.assertIn("author: blocklist", self.run_check("staged").stdout)

    def test_history_remembers_deleted_files(self):
        self.add("bad.md", "Quietnet\n")
        self.git("commit", "-qm", "one")
        self.git("rm", "-q", "bad.md")
        self.git("commit", "-qm", "two")
        self.assertEqual(self.run_check("tree").returncode, 0)
        self.assertIn("bad.md:1: blocklist", self.run_check("history").stdout)

    def test_history_messages(self):
        self.add("ok.md", "hello\n")
        self.git("commit", "-qm", "for Tom")
        self.assertIn("message:1: blocklist", self.run_check("history").stdout)

    def test_missing_or_open_blocklist_is_an_error(self):
        self.add("ok.md", "hello\n")
        self.list.chmod(0o644)
        self.assertEqual(self.run_check("staged").returncode, 2)
        self.list.unlink()
        self.assertEqual(self.run_check("staged").returncode, 2)
        self.assertEqual(self.run_check("staged", "--public-only").returncode, 0)


if __name__ == "__main__":
    unittest.main()
