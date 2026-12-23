"""Unit tests for ashref.core. Standard library only: python3 -m unittest discover -s tests/unit"""
import datetime as dt
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

# ASHREF_CODE=/usr/lib/ashref runs the tests against an installed system's copy and not the source tree.
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(Path(__file__).resolve().parents[2] / "src"))
from ashref.core import archive, backup, calc, clipboard, config, fileops, index, notes, validate  # noqa: E402

try:
    from ashref.core import calendar
except ImportError:
    calendar = None


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, data="x"):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p


class Settings(Temp):
    def make(self):
        return config.Settings(self.dir / "settings.json")

    def test_defaults_are_valid(self):
        for key, opt in config.SCHEMA.items():
            opt.check(opt.default)
            self.assertIsNotNone(key)

    def test_persists_and_notifies(self):
        s, seen = self.make(), []
        s._listeners.append(lambda k, v: seen.append((k, v)))
        s.set("appearance.scheme", "dark")
        self.assertEqual(self.make().get("appearance.scheme"), "dark")
        self.assertEqual(seen, [("appearance.scheme", "dark")])

    def test_rejects_bad_values(self):
        s = self.make()
        for key, bad in (("appearance.scheme", "neon"), ("workspaces.count", 99), ("workspaces.count", True),
                         ("notifications.dnd", 1), ("panel.pinned", "x")):
            with self.assertRaises(ValueError, msg=key):
                s.set(key, bad)
        with self.assertRaises(KeyError):
            s.set("no.such.key", 1)

    def test_recovers_from_damage(self):
        s = self.make()
        s.set("workspaces.count", 6)
        s.set("workspaces.count", 7)
        s.path.write_text('{"workspaces.count": 7,')
        again = self.make()
        self.assertTrue(again.recovered)
        self.assertEqual(again.get("workspaces.count"), 6)
        again.set("workspaces.count", 5)
        self.assertEqual(self.make().get("workspaces.count"), 5)

    def test_invalid_entries_fall_back(self):
        self.write("settings.json", json.dumps({"workspaces.count": "many", "appearance.accent": "rose", "junk": 1}))
        s = self.make()
        self.assertEqual((s.get("workspaces.count"), s.get("appearance.accent")), (4, "rose"))

    def test_two_writers_do_not_lose_changes(self):
        a, b = self.make(), self.make()
        a.set("workspaces.count", 2)
        b.set("appearance.accent", "rose")
        self.assertEqual(self.make().get("workspaces.count"), 2)

    def test_defaults_cannot_be_mutated(self):
        self.make().get("panel.pinned").append("evil")
        self.assertNotIn("evil", self.make().get("panel.pinned"))


class Calculator(unittest.TestCase):
    def test_values(self):
        for text, want in {"2+3*4": "14", "(2+3)*4": "20", "2^3^2": "512", "-2^2": "-4", "10/4": "2.5", "0.1+0.2": "0.3",
                           "50%": "0.5", "5!": "120", "sqrt(16)": "4", "sin 30": "0.5", "2pi": "6.2831853071796",
                           "3(4+1)": "15", "log(1000)": "3", "1e3+1": "1001", "2×3÷4": "1.5", "cos(90)": "0",
                           "10-4-3": "3", "8/2/2": "2", "abs(-3)": "3", "((1+2": "3", "√9": "3"}.items():
            self.assertEqual(calc.pretty(calc.evaluate(text)), want, text)

    def test_radians_and_ans(self):
        self.assertEqual(calc.pretty(calc.evaluate("sin(pi/2)", degrees=False)), "1")
        self.assertEqual(calc.pretty(calc.evaluate("ans+1", ans=Decimal(41))), "42")

    def test_errors(self):
        for bad in ("", "1/0", "2+", "foo", "tan 90", "__import__('os')", "9^9^9^9", "1..2", "5000!", "sqrt(-1)",
                    "ln 0", "(" * 200 + "1", "1 2", "asin 2", "10^99999*10^999999"):
            with self.assertRaises(calc.CalcError, msg=bad):
                calc.evaluate(bad)


class Files(Temp):
    def test_copy_tree_and_conflicts(self):
        self.write("a/one.txt", "1"); self.write("a/sub/two.txt", "22")
        os.symlink("one.txt", self.dir / "a/link")
        (self.dir / "out").mkdir()
        job = fileops.Job()
        first, = fileops.copy([self.dir / "a"], self.dir / "out", job)
        second, = fileops.copy([self.dir / "a"], self.dir / "out")
        self.assertEqual((first.name, second.name), ("a", "a (2)"))
        self.assertEqual((first / "sub/two.txt").read_text(), "22")
        self.assertEqual(os.readlink(first / "link"), "one.txt")
        self.assertEqual((job.done, job.errors), (3, []))

    def test_unique_names(self):
        self.write("x.tar.gz"); self.write("n.txt"); self.write("n (2).txt")
        self.assertEqual(fileops.unique(self.dir / "x.tar.gz").name, "x (2).tar.gz")
        self.assertEqual(fileops.unique(self.dir / "n.txt").name, "n (3).txt")

    def test_move(self):
        src = self.write("f.txt", "data"); (self.dir / "d").mkdir()
        dst, = fileops.move([src], self.dir / "d")
        self.assertFalse(src.exists()); self.assertEqual(dst.read_text(), "data")

    @unittest.skipUnless(os.path.isdir("/dev/shm") and os.stat("/dev/shm").st_dev != os.stat(tempfile.gettempdir()).st_dev,
                         "needs a second filesystem")
    def test_move_across_filesystems(self):
        other = Path(tempfile.mkdtemp(dir="/dev/shm")); self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        self.write("t/a.bin", os.urandom(3 << 20))
        want = (self.dir / "t/a.bin").read_bytes()
        dst, = fileops.move([self.dir / "t"], other)
        self.assertFalse((self.dir / "t").exists()); self.assertEqual((dst / "a.bin").read_bytes(), want)

    def test_refuses_folder_into_itself(self):
        self.write("a/b/c.txt")
        for op in (fileops.copy, fileops.move):
            with self.assertRaises(ValueError):
                op([self.dir / "a"], self.dir / "a/b")
        self.assertTrue((self.dir / "a/b/c.txt").exists())

    def test_cancel_leaves_nothing_behind(self):
        self.write("big.bin", b"0" * (4 << 20)); (self.dir / "o").mkdir()
        job = fileops.Job(); job.progress = lambda *_: job.cancelled.set()
        with self.assertRaises(fileops.Cancelled):
            fileops.copy([self.dir / "big.bin"], self.dir / "o", job)
        self.assertEqual(list((self.dir / "o").iterdir()), [])

    def test_rename_never_overwrites(self):
        a = self.write("a", "A"); self.write("b", "B")
        with self.assertRaises(FileExistsError):
            fileops.rename(a, "b")
        self.assertEqual((self.dir / "b").read_text(), "B")
        for bad in ("", "..", "x/y", "a\0b", "é" * 200):
            with self.assertRaises(ValueError):
                fileops.rename(a, bad)

    def test_launchers_need_the_executable_mark(self):
        f = self.write("Desktop/tool.desktop", "[Desktop Entry]\nType=Application\nName=Tool\nExec=true\n")
        f.chmod(0o644)
        self.assertFalse(fileops.trusted_launcher(f))
        f.chmod(0o755)
        self.assertTrue(fileops.trusted_launcher(f))
        f.chmod(0o777)
        self.assertFalse(fileops.trusted_launcher(f), "others could rewrite it")
        script = self.write("Desktop/run.sh", "#!/bin/sh\n")
        script.chmod(0o755)
        self.assertFalse(fileops.trusted_launcher(script))
        self.assertFalse(fileops.trusted_launcher(self.dir / "Desktop/missing.desktop"))
        (self.dir / "Desktop/folder.desktop").mkdir()
        self.assertFalse(fileops.trusted_launcher(self.dir / "Desktop/folder.desktop"))

    def test_human_size(self):
        self.assertEqual([fileops.human_size(n) for n in (0, 999, 1500, 2_500_000, 10**12)],
                         ["0 B", "999 B", "1.5 kB", "2.5 MB", "1.0 TB"])


@unittest.skipUnless(shutil.which("bsdtar"), "bsdtar is not installed here")
class Archives(Temp):
    def test_round_trip(self):
        self.write("src/a.txt", "A"); self.write("src/dir/b c.txt", "B")
        formats = [f for f in archive.FORMATS if f != ".7z" or shutil.which("7z")]
        for f in formats:
            made = archive.create(self.dir / f"t{f}", [self.dir / "src/a.txt", self.dir / "src/dir"])
            self.assertIn("dir/b c.txt", [e.name for e in archive.listing(made)], f)
            out = self.dir / f"out{f}"; out.mkdir()
            got = archive.extract(made, out)
            self.assertEqual((got / "dir/b c.txt").read_text(), "B", f)

    def _tar(self, *members):
        p = self.dir / "evil.tar"
        with tarfile.open(p, "w") as t:
            for info, data in members:
                info.size = len(data); t.addfile(info, io.BytesIO(data))
        return p

    def test_cannot_escape_destination(self):
        out = self.dir / "deep/out"; out.mkdir(parents=True)
        link = tarfile.TarInfo("ln"); link.type = tarfile.SYMTYPE; link.linkname = "../../.."
        for bad in (self._tar((tarfile.TarInfo("../../pwned"), b"x")),
                    self._tar((link, b""), (tarfile.TarInfo("ln/pwned"), b"x"))):
            try:
                archive.extract(bad, out)
            except archive.ArchiveError:
                pass
            self.assertFalse(list(self.dir.rglob("pwned")))
            self.assertFalse([p for p in out.rglob("*") if p.is_symlink()])
            self.assertFalse(list(out.glob(".ashref-extract-*")))

    def test_damaged(self):
        with self.assertRaises(archive.ArchiveError):
            archive.listing(self.write("bad.zip", b"not an archive"))


class SearchIndex(Temp):
    def test_incremental(self):
        home = self.dir / "h"; home.mkdir()
        self.write("h/Rapport final.txt", "budget électrique"); self.write("h/.secret/k.txt", "budget")
        self.write("h/pic.png", b"\x89PNG\0budget")
        ix = index.Index(self.dir / "i.db"); self.addCleanup(ix.close)
        self.assertEqual(ix.scan(home)["added"], 2)
        self.assertEqual([Path(p).name for p in ix.search("rapp")], ["Rapport final.txt"])
        self.assertEqual(len(ix.search("budget electrique")), 1)
        self.assertEqual(ix.scan(home)["added"], 0)
        (home / "Rapport final.txt").unlink()
        self.assertEqual(ix.search("rapport"), [])
        self.assertEqual(ix.scan(home)["removed"], 1)
        self.assertEqual(ix.search('" OR * NEAR('), [])

    def test_rebuilds_when_damaged(self):
        self.write("i.db", b"garbage" * 1000)
        ix = index.Index(self.dir / "i.db"); self.addCleanup(ix.close)
        self.assertEqual(ix.search("x"), [])

    def test_names_rank_above_content(self):
        home = self.dir / "h"; home.mkdir()
        self.write("h/notes.txt", "invoice " * 3); self.write("h/invoice.txt", "nothing")
        ix = index.Index(self.dir / "i.db"); self.addCleanup(ix.close); ix.scan(home)
        self.assertEqual(Path(ix.search("invoice")[0]).name, "invoice.txt")


@unittest.skipUnless(shutil.which("rsync"), "rsync is not installed here")
class Backups(Temp):
    def test_snapshots(self):
        self.write("home/doc.txt", "v1"); self.write("home/keep.txt", "same"); self.write("home/.cache/junk", "j")
        (self.dir / "disk").mkdir()
        b = backup.Backup(self.dir / "disk", self.dir / "home")
        one = b.create()
        self.write("home/doc.txt", "version2"); os.rename(one.path, one.path.with_name("2020-01-01_000000"))
        two = b.create()
        first, last = b.snapshots()
        self.assertEqual(((first.path / "doc.txt").read_text(), (last.path / "doc.txt").read_text()), ("v1", "version2"))
        self.assertEqual((first.path / "keep.txt").stat().st_ino, (two.path / "keep.txt").stat().st_ino)
        self.assertFalse((two.path / ".cache").exists())
        got = b.restore(first, "doc.txt")
        self.assertEqual((got / "doc.txt").read_text(), "v1")
        b.restore(first, into=self.dir / "home")
        self.assertEqual((self.dir / "home/doc.txt.before-restore").read_text(), "version2")
        with self.assertRaises(backup.BackupError):
            b.restore(first, "../../..")
        os.rename(two.path, two.path.with_name("2020-01-02_000000"))
        b.create(keep=1)
        self.assertEqual(len(b.snapshots()), 1)

    def test_bad_targets(self):
        (self.dir / "home/in").mkdir(parents=True)
        for t in ("missing", "home", "home/in"):
            with self.assertRaises(backup.BackupError):
                backup.Backup(self.dir / t, self.dir / "home").create()


class Small(Temp):
    def test_clipboard(self):
        keep = self.dir / "keep"
        h = clipboard.History(self.dir / "c/items.json", limit=2, keep=keep)
        for t in ("a", "b"):
            h.add(t)
        first = next(i for i in h.items if i["text"] == "a")["id"]
        h.toggle_pin(first)
        for t in ("c", "https://example.org/x", "  "):
            h.add(t)
        self.assertEqual({i["text"] for i in h.items}, {"a", "c", "https://example.org/x"})
        self.assertEqual({i["text"]: i["kind"] for i in h.items}["https://example.org/x"], "link")
        self.assertEqual(os.stat(self.dir / "c/items.json").st_mode & 0o777, 0o600)
        self.assertEqual([i["text"] for i in h.search("exam")], ["https://example.org/x"])
        # What is pinned outlives the session, the rest does not.
        again = clipboard.History(self.dir / "other/items.json", limit=2, keep=keep)
        self.assertEqual([i["text"] for i in again.items], ["a"])
        again.clear()
        self.assertEqual([i["text"] for i in again.items], ["a"])
        again.remove(again.items[0]["id"])
        self.assertEqual(clipboard.History(self.dir / "third/items.json", limit=2, keep=keep).items, [])

    def test_clipboard_pictures_and_files(self):
        h = clipboard.History(self.dir / "c/items.json", limit=5, keep=self.dir / "keep")
        png = b"\x89PNG\r\n\x1a\n" + bytes(300)
        self.assertEqual(clipboard.choose(["text/html", "image/png"]), "image/png")
        h.take("image/png", png)
        h.take("text/uri-list", b"file:///home/a/One%20file.txt\r\n")
        kinds = {i["kind"]: i for i in h.items}
        self.assertEqual(set(kinds), {"image", "files"})
        self.assertEqual(h.content(kinds["image"])[1], png)

    def test_notes(self):
        n = notes.Notes(self.dir / "n.db"); self.addCleanup(n.db.close)
        a, b = n.add("# Shopping\nmilk 100%"), n.add("Work")
        n.pin(a, True)
        self.assertEqual([r["id"] for r in n.list()], [a, b])
        self.assertEqual([r["id"] for r in n.list("100%")], [a])
        self.assertEqual(n.title(n.get(a)["body"]), "Shopping")
        n.delete(a); self.assertEqual([r["id"] for r in n.list()], [b])
        n.restore(a); self.assertEqual(len(n.list()), 2)

    def test_validators(self):
        self.assertEqual(validate.username("sara_1"), "sara_1")
        for bad in ("Root", "root", "1a", "a b", "a;rm", "", "a" * 40, "a\n"):
            with self.assertRaises(ValueError):
                validate.username(bad)
        for bad in ("short", "aaaaaaaaaa", "with\nnewline1", "username1"):
            with self.assertRaises(ValueError):
                validate.password(bad, "username1")
        for bad in ((0, "tcp", "allow"), (True, "tcp", "allow"), (80, "icmp", "allow"), (80, "tcp", "x")):
            with self.assertRaises(ValueError):
                validate.firewall_rule(*bad)
        with self.assertRaises(ValueError):
            validate.full_name("a:b")


@unittest.skipIf(calendar is None, "python3-icalendar is not installed here")
class CalendarStore(Temp):
    def test_store(self):
        c = calendar.Calendar(self.dir / "c.ics")
        d = dt.datetime
        c.put("Stand-up", d(2026, 1, 5, 9), d(2026, 1, 5, 9, 15), repeat="WEEKLY")
        e = c.put("Trip", d(2026, 1, 10), d(2026, 1, 12), all_day=True, notes="ünï")
        again = calendar.Calendar(self.dir / "c.ics")
        got = again.between(d(2026, 1, 1), d(2026, 2, 1))
        self.assertEqual([x[1].title for x in got], ["Stand-up", "Trip", "Stand-up", "Stand-up", "Stand-up"])
        self.assertEqual(again.events[e.uid].notes, "ünï")
        self.assertEqual(len(again.between(d(2026, 1, 11), d(2026, 1, 12))), 1)
        with self.assertRaises(ValueError):
            c.put("x", d(2026, 1, 1, 10), d(2026, 1, 1, 9))
        again.remove(e.uid); self.assertEqual(len(calendar.Calendar(self.dir / "c.ics").events), 1)

    def test_damaged_file_is_kept(self):
        self.write("c.ics", b"BEGIN:VCALENDAR\nnonsense")
        c = calendar.Calendar(self.dir / "c.ics")
        self.assertTrue(c.error); self.assertTrue(list(self.dir.glob("*.damaged-*")))


if __name__ == "__main__":
    unittest.main()
