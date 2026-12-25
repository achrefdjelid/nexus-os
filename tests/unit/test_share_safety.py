"""Quick Share when things go wrong: connections that never ask, a program that ends in the middle, wrong digits, and the door in the firewall."""
import http.client
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if (ROOT / "src").is_dir():
    sys.path.insert(0, str(ROOT / "src"))

WHY = ""
try:
    from ashref.core import share
    if (ROOT / "data" / "share").is_dir():
        share.paths.SHARE = ROOT / "data"
except ImportError as e:
    WHY = f"needs {e.name}"
try:
    from ashref.daemon import ashrefd
except (ImportError, ValueError):
    ashrefd = None


def until(what, seconds=5.0):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.02)
    return what()


@unittest.skipIf(WHY, WHY)
class Safety(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.folder, self.came = Path(self.dir.name) / "in", []
        self.s = share.Share(self.folder, came=self.came.append, secure=False)
        self.s.start("127.0.0.1", 0)
        self.addCleanup(self.s.stop)
        self.host = self.s.address.removeprefix("http://")

    def ask(self, method, path, body=None):
        c = http.client.HTTPConnection(self.host, timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, body)
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def connect(self, text=b""):
        c = socket.create_connection(self.host.split(":"), timeout=5)
        self.addCleanup(c.close)
        c.sendall(text)
        return c

    def begin_file(self, size, sent=b"half"):
        """An upload that stays in the middle."""
        before = len(self.s.moving)
        c = self.connect(f"POST /{self.s.key}/file?name=a.bin HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: {size}\r\n\r\n".encode() + sent)
        self.assertTrue(until(lambda: len(self.s.moving) > before))
        return c

    def test_there_is_an_end_to_connections(self):
        some = [self.connect(b"GET / HTTP/1.1\r\n") for _ in range(share.EACH + 4)]
        self.assertEqual(some[-1].recv(1), b"")          # closed at once
        self.assertEqual(len(self.s.server.open), share.EACH)
        for c in some:
            c.close()
        self.assertTrue(until(lambda: not self.s.server.open))
        self.assertEqual(self.ask("GET", "/")[0], 200)

    def test_a_question_that_never_ends(self):
        with mock.patch.object(share, "SLOW", 0.3):
            upload = self.begin_file(100)
            c = self.connect(b"GET / HTTP/1.1\r\nX: ")
            self.assertEqual(c.recv(1), b"")
            self.assertEqual(len(self.s.moving), 1)      # a file may take its time
            upload.sendall(b"x" * 96)
            self.assertTrue(until(lambda: self.came))
        self.assertEqual(self.came[0]["path"].stat().st_size, 100)

    def test_a_browser_that_tries_https_first(self):
        begun = time.monotonic()
        self.assertEqual(self.connect(bytes.fromhex("1603010200010001fc0303")).recv(1), b"")
        self.assertLess(time.monotonic() - begun, 2)

    def test_the_end_in_the_middle_of_a_file(self):
        c = self.begin_file(100)
        self.assertTrue(until(lambda: list(self.folder.iterdir())))
        self.s.end()
        self.assertEqual(list(self.folder.iterdir()), [])
        c.sendall(b"x" * 96)                             # the rest comes too late
        self.assertTrue(until(lambda: not self.s.moving))
        self.assertEqual((list(self.folder.iterdir()), self.came), ([], []))

    def test_halves_from_before_go(self):
        self.s.tidy()                                    # without the folder
        self.folder.mkdir()
        for name in (".0123456789abcdef.part", ".film.part", "0123456789abcdef.part", "a.txt"):
            (self.folder / name).write_text("x")
        self.s.tidy()
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), [".film.part", "0123456789abcdef.part", "a.txt"])

    def test_room_for_all_files_together(self):
        free = mock.Mock(free=share.SPARE + 1000)
        with mock.patch.object(share.shutil, "disk_usage", return_value=free):
            self.begin_file(800)
            self.assertEqual(self.ask("POST", f"/{self.s.key}/file?name=b", b"x" * 300)[0], 507)
            self.assertEqual(self.ask("POST", f"/{self.s.key}/file?name=b", b"x" * 100)[0], 200)
        self.assertEqual(len(self.s.moving), 1)

    def test_half_a_text_is_none(self):
        c = self.connect(f"POST /{self.s.key}/text HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: 100\r\n\r\npay 10".encode())
        c.shutdown(socket.SHUT_WR)
        self.assertEqual((c.recv(1), self.came), (b"", []))

    def test_digits_of_other_keyboards(self):
        for zero in ("٠", "۰"):
            typed = "".join(chr(ord(zero) + int(d)) for d in self.s.code)
            self.assertEqual(self.ask("POST", "/code", typed.encode()), (200, self.s.key.encode()))

    def test_too_many_wrong_digits(self):
        changed = mock.Mock()
        self.s.changed, self.s.wrong = changed, share.ENOUGH - 1
        self.assertEqual(self.s.digits, self.s.code)
        with mock.patch.object(share.time, "sleep"):
            self.ask("POST", "/code", b"x")
            self.assertIn(b"Too many wrong tries", self.ask("POST", "/code", self.s.code.encode())[1])
        self.assertEqual(self.s.digits, "")
        changed.assert_called()                          # the window looks again

    def test_a_name_that_is_not_utf8(self):
        out = Path(os.fsdecode(os.fsencode(self.dir.name) + b"/caf\xe9.txt"))
        try:
            out.write_text("hello")
        except OSError as e:
            self.skipTest(str(e))
        self.assertTrue(self.s.offer(out))
        o = self.s.list()[0]
        self.assertEqual(o["name"], "caf\ufffd.txt")
        self.assertEqual(self.ask("GET", f"/{self.s.key}/get/{o['id']}"), (200, b"hello"))


@unittest.skipIf(WHY, WHY)
class Encrypted(Safety):
    """What the page on the phone does, done here: tests/vm/desktop.py lets a real browser do it."""

    def setUp(self):
        try:
            import nacl  # noqa: F401
        except ImportError as e:
            self.skipTest(f"needs {e.name}")
        super().setUp()
        self.s.stop()
        self.s.secure = True
        self.s.start("127.0.0.1", 0)
        self.host, self.n = self.s.address.removeprefix("http://"), 0

    def q(self, **what):
        self.n += 1
        self.sent = share.seal(json.dumps({"c": "page", "n": self.n, **what}).encode(), self.s.secret)
        status, raw = self.ask("POST", "/q", self.sent)
        self.assertEqual(status, 200)
        a = json.loads(share.unseal(raw, self.s.secret))
        self.assertEqual(a["re"], self.sent[:24].hex())
        return a

    def put(self, name, data):
        a = self.q(do="put", name=name, size=len(data))
        key = share.data64(a["key"])
        return a["id"], [share.seal(data[i:i + share.PIECE], key, share.number(i // share.PIECE)) for i in range(0, len(data), share.PIECE)]

    def begin_file(self, size, sent=b""):
        self.up, self.pieces = self.put("a.bin", b"x" * size)

    def test_a_question_that_never_ends(self):
        with mock.patch.object(share, "SLOW", 0.3):
            self.assertEqual(self.connect(f"POST /q HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: 100\r\n\r\nx".encode()).recv(1), b"")

    def test_the_end_in_the_middle_of_a_file(self):
        self.begin_file(share.PIECE + 5)
        self.assertEqual(self.ask("POST", f"/u/{self.up}/0", self.pieces[0])[0], 200)
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        self.s.end()
        self.assertEqual((list(self.folder.iterdir()), self.came, self.s.moving), ([], [], {}))

    def test_room_for_all_files_together(self):
        with mock.patch.object(share.shutil, "disk_usage", return_value=mock.Mock(free=share.SPARE + 1000)):
            self.begin_file(800)
            self.assertIn("no room", self.q(do="put", name="b", size=300)["err"])
            self.assertIn("id", self.q(do="put", name="b", size=100))

    def test_half_a_text_is_none(self):
        c = self.connect(f"POST /q HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: 100\r\n\r\npay 10".encode())
        c.shutdown(socket.SHUT_WR)
        self.assertEqual((c.recv(1), self.came), (b"", []))

    def digits(self, typed: str):
        """(status, what the phone understands)"""
        from nacl.bindings import crypto_box_beforenm, crypto_scalarmult_base
        door = share.data64(re.search(r'DOOR="([^"]+)"', self.ask("GET", "/")[1].decode())[1])
        mine = os.urandom(32)
        both = crypto_box_beforenm(door, mine)
        status, raw = self.ask("POST", "/code", crypto_scalarmult_base(mine) + share.seal(typed.encode(), both))
        self.assertNotIn(share.text64(self.s.secret).encode(), raw)
        return status, share.unseal(share.data64(raw.decode()), both).decode() if status == 200 else raw.decode()

    def test_digits_of_other_keyboards(self):
        for zero in "0٠۰":
            typed = "".join(chr(ord(zero) + int(d)) for d in self.s.code)
            self.assertEqual(self.digits(typed), (200, share.text64(self.s.secret)))
        self.assertEqual(self.ask("POST", "/code", self.s.code.encode())[0], 400)          # in the open they are not taken

    def test_too_many_wrong_digits(self):
        self.s.wrong = share.ENOUGH - 1
        with mock.patch.object(share.time, "sleep"):
            self.assertEqual(self.digits("1")[0], 403)
            self.assertIn("Too many wrong tries", self.digits(self.s.code)[1])

    def test_a_name_that_is_not_utf8(self):
        pass

    def test_the_link(self):
        self.assertEqual(self.s.link, f"{self.s.address}/#{share.text64(self.s.secret)}")
        page = self.ask("GET", "/")[1].decode()
        self.assertNotIn(share.text64(self.s.secret), page)
        self.assertIn("nacl", page)

    def test_text_and_files_there_and_back(self):
        self.q(do="text", text=" héllo ")
        self.assertEqual(self.came.pop(), {"text": "héllo"})
        data = os.urandom(share.PIECE * 2 + 77)
        ident, pieces = self.put("../x/Photo.jpg", data)
        self.assertEqual(self.ask("POST", f"/u/{ident}/1", pieces[1])[0], 409)             # not out of turn
        self.assertEqual(self.ask("POST", f"/u/{ident}/0", pieces[1])[0], 400)             # nor in another's place
        for i, piece in enumerate(pieces):
            for _ in range(2):                                                             # an answer that was lost: once more
                self.assertEqual(self.ask("POST", f"/u/{ident}/{i}", piece)[0], 200)
        path = self.came.pop()["path"]
        self.assertEqual((path, path.read_bytes() == data, len(list(self.folder.iterdir()))), (self.folder / "Photo.jpg", True, 1))
        self.q(do="put", name="empty", size=0)
        self.assertEqual(self.came.pop()["path"].stat().st_size, 0)
        self.s.offer(path)
        o = self.q(do="list")["list"][0]
        a = self.q(do="get", id=o["id"])
        got = b"".join(share.unseal(self.ask("GET", f"/d/{a['id']}/{i}")[1], share.data64(a["key"]), share.number(i)) for i in range(3))
        self.assertTrue(got == data)
        self.assertEqual(self.ask("GET", f"/d/{a['id']}/3")[0], 404)
        self.assertEqual(self.s.moving, {})

    def test_nothing_without_encryption_and_nothing_twice(self):
        self.assertEqual([self.ask("GET", f"/{self.s.key}/{x}")[0] for x in ("", "list")], [404, 404])
        self.assertEqual([self.ask("POST", f"/{self.s.key}/{x}", b"hello")[0] for x in ("text", "file?name=a")], [404, 404])
        self.assertEqual(self.ask("POST", "/q", b"x" * 80)[0], 403)
        self.q(do="text", text="pay 10")
        self.assertEqual(self.ask("POST", "/q", self.sent)[0], 403)
        changed = bytearray(share.seal(json.dumps({"c": "page", "n": 99, "do": "text", "text": "x"}).encode(), self.s.secret))
        changed[-1] ^= 1
        self.assertEqual(self.ask("POST", "/q", bytes(changed))[0], 403)
        self.assertEqual(len(self.came), 1)

    def test_a_file_nobody_goes_on_with(self):
        with mock.patch.object(share, "IDLE", 0.2):
            self.begin_file(50)
            self.assertTrue(until(lambda: not self.s.moving))
        self.assertEqual((list(self.folder.iterdir()), self.s.files), ([], {}))
        self.assertEqual(self.ask("POST", f"/u/{self.up}/0", self.pieces[0])[0], 404)


@unittest.skipIf(WHY, WHY)
class Switched(unittest.TestCase):
    def test_a_page_from_before_is_over(self):
        """Encryption is switched on while a phone has the page open and its connection too: opening it again must not work."""
        with tempfile.TemporaryDirectory() as d:
            s = share.Share(Path(d), secure=False)
            s.start("127.0.0.1", 0)
            self.addCleanup(lambda: s.stop())
            port, path = s.server.server_port, f"/{s.key}/"
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", path)
            self.assertIn(b"Send to the computer", c.getresponse().read())
            s.stop()
            s.secure = True
            s.fresh()
            s.start("127.0.0.1", port)
            with self.assertRaises((ConnectionError, http.client.HTTPException)):          # the open connection has ended
                c.request("GET", path)
                c.getresponse()
            c.close()
            c.request("GET", path)
            r = c.getresponse()
            self.assertEqual(r.status, 404)
            self.assertIn(b"doesn't work any more", r.read())
            c.close()


@unittest.skipUnless(ashrefd, "needs PyGObject")
class Door(unittest.TestCase):
    def setUp(self):
        self.d = d = object.__new__(ashrefd.Daemon)
        d.service, d.conn, d.sharing, d.last = mock.Mock(), None, {}, 0
        d.lock, d.checking, d.door = threading.Lock(), threading.Lock(), threading.Lock()
        for name in ("bus_watch_name_on_connection", "bus_unwatch_name"):
            p = mock.patch.object(ashrefd.Gio, name, return_value=7)
            p.start()
            self.addCleanup(p.stop)

    def test_open_as_long_as_somebody_needs_it(self):
        self.d.perform(":1.1", "OpenShare", 1000, ())
        self.d.perform(":1.2", "CloseShare", 1001, ())   # never had it open
        self.d.service.CloseShare.assert_not_called()
        self.d.perform(":1.2", "OpenShare", 1001, ())
        self.d.perform(":1.1", "CloseShare", 1000, ())
        self.d.service.CloseShare.assert_not_called()
        self.d.share_left(None, ":1.2")
        self.assertTrue(until(lambda: self.d.service.CloseShare.called))
        self.assertEqual(self.d.sharing, {})

    def test_no_waiting_for_a_repair(self):
        with self.d.lock:
            t = threading.Thread(target=self.d.perform, args=(":1.1", "OpenShare", 1000, ()), daemon=True)
            t.start()
            t.join(5)
            self.assertFalse(t.is_alive())
        self.d.service.OpenShare.assert_called_once_with(1000)

    def test_firewall_changes_and_the_door_take_turns(self):
        held = []
        self.d.service.AddFirewallRule = lambda *_: held.append(self.d.door.locked())
        self.d.service.CreateUser = lambda *_: held.append(self.d.door.locked())
        with mock.patch.object(ashrefd, "keep_a_way_back", lambda _m: held.append(self.d.door.locked())):
            self.d.perform(":1.1", "AddFirewallRule", 1000, (22, "tcp", "allow"))
            self.d.perform(":1.1", "CreateUser", 1000, ())
        self.assertEqual(held, [False, True, False, False])

    def test_half_a_door_is_none(self):
        s = ashrefd.Service()
        with mock.patch.object(ashrefd, "run", side_effect=["Status: active", "", ashrefd.Failure("no")]), mock.patch.object(s, "CloseShare") as close:
            with self.assertRaises(ashrefd.Failure):
                s.OpenShare(1000)
        self.assertEqual(close.call_count, 2)            # before, and after it went wrong


if __name__ == "__main__":
    unittest.main()
