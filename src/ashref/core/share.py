"""Quick Share: files and text between this computer and a phone on the same network, through the phone's own browser.

A small web server runs while the window of Quick Share is open, on one address of the local network only. Who has no key gets nothing:
the key is in the QR code on the screen, or is given for the six digits beside it.

What is sent is encrypted inside the page: the browser on the phone and this computer share a key that is in the QR code, behind the "#"
of the link, which a browser never sends. With the six digits the two agree on a key first (X25519). The cipher is XSalsa20-Poly1305
(NaCl). The page itself comes over plain HTTP. A certificate this computer makes for itself would not change that for the better: the
phone warns of it, and can't tell it from one that somebody else has made. So who listens in on the network reads nothing. Who can
change what is on its way could give the phone another page: this is for networks one trusts, and the window says so.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.util
import hashlib
import html
import http.server
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.parse
from pathlib import Path

from . import paths

PORT = 47115                          # the firewall opens this one, and only for NEARBY (core/sets.py)
WRONG, ENOUGH = 8, 24                 # wrong codes until there is a new one, and until the digits stop working
TEXT = 200_000                        # bytes of a text
CHUNK = 256 * 1024
PIECE = 512 * 1024                    # bytes of a file that are encrypted at a time
IDLE = 60                             # seconds without a new piece until a file counts as given up
SPARE = 200 * 1024 * 1024             # bytes that stay free on the drive
MANY, EACH, SLOW = 32, 8, 30          # connections at a time, those of one address, and the seconds a question may take to arrive
NOT_REAL = ("lo", "docker", "br-", "veth", "virbr", "tun", "tap", "wg", "zt", "tailscale", "lxc", "vnet")


# ------------------------------------------------------------------------------------------------------------ the network
def addresses(found: dict | None = None, first: str | None = None) -> list[str]:
    """This computer's addresses on local networks, the one other devices most likely reach first."""
    import psutil
    found = psutil.net_if_addrs() if found is None else found
    out = []
    for name, some in found.items():
        if name.startswith(NOT_REAL):
            continue
        for a in some:
            if a.family == socket.AF_INET and near(a.address) and not a.address.startswith("127."):
                out.append(a.address)
    first = way_out() if first is None else first
    return sorted(out, key=lambda a: a != first)


def way_out() -> str:
    """The address packets to other places would leave from. Nothing is sent for this."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def near(address: str) -> bool:
    from .sets import NEARBY
    try:
        a = ipaddress.ip_address(address.split("%")[0])
        a = getattr(a, "ipv4_mapped", None) or a
    except ValueError:
        return False
    return a.is_loopback or any(a.version == n.version and a in n for n in map(ipaddress.ip_network, NEARBY))


# ------------------------------------------------------------------------------------------------------------ names
def safe_name(name: str) -> str:
    """A file name from outside, without anything that could lead out of the folder or hide the file."""
    name = re.sub(r"[\x00-\x1f\x7f/\\\u202a-\u202e\u2066-\u2069]", "_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip().lstrip(".").strip()
    if len(name.encode()) > 200:
        stem, dot, end = name.rpartition(".")
        end = dot + end if dot and len(end) < 12 else ""
        name = (stem if end else name).encode()[:200 - len(end.encode())].decode("utf-8", "ignore") + end
    return name or "File"


def claim(folder: Path, name: str) -> Path:
    """Reserve a name nobody uses yet: "Photo.jpg", "Photo (2).jpg", …"""
    stem, end = os.path.splitext(name)
    for i in range(1, 10000):
        path = folder / (name if i == 1 else f"{stem} ({i}){end}")
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return path
        except FileExistsError:
            continue
    raise OSError("There are too many files of that name.")


# ------------------------------------------------------------------------------------------------------------ the QR code
class _Code(ctypes.Structure):
    _fields_ = [("version", ctypes.c_int), ("width", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def qr(text: str) -> list[list[bool]]:
    """The squares of the code, from libqrencode. [] without that library."""
    try:
        lib = ctypes.CDLL(ctypes.util.find_library("qrencode") or "libqrencode.so.4")
    except OSError:
        return []
    lib.QRcode_encodeString8bit.restype = ctypes.POINTER(_Code)
    lib.QRcode_encodeString8bit.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    lib.QRcode_free.argtypes = [ctypes.POINTER(_Code)]
    code = lib.QRcode_encodeString8bit(text.encode(), 0, 1)
    if not code:
        return []
    try:
        n = code.contents.width
        return [[bool(code.contents.data[y * n + x] & 1) for x in range(n)] for y in range(n)]
    finally:
        lib.QRcode_free(code)


# ------------------------------------------------------------------------------------------------------------ secrets
def text64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def data64(text: str) -> bytes:
    return base64.urlsafe_b64decode(str(text) + "=" * (-len(str(text)) % 4))


def seal(data: bytes, key: bytes, nonce: bytes | None = None) -> bytes:
    """Encrypted, and protected against changes. Without a nonce a random one goes in front."""
    from nacl.secret import SecretBox
    own = nonce or secrets.token_bytes(24)
    return (b"" if nonce else own) + SecretBox(key).encrypt(data, own).ciphertext


def unseal(data: bytes, key: bytes, nonce: bytes | None = None) -> bytes:
    """ValueError when it was made with another key, or changed on the way."""
    from nacl.exceptions import CryptoError
    from nacl.secret import SecretBox
    own, rest = (nonce, data) if nonce else (data[:24], data[24:])
    try:
        return SecretBox(key).decrypt(rest, own)
    except (CryptoError, TypeError) as e:
        raise ValueError("not ours") from e


def number(i: int) -> bytes:
    """The nonce of the i-th piece of a file; every file has a key of its own."""
    return i.to_bytes(24, "little")


# ------------------------------------------------------------------------------------------------------------ the server
class Share:
    """What is on offer and what came in. The callbacks are called from the server's threads."""

    def __init__(self, folder: Path, name: str = "Ashref OS", accent: str = "#2b7cf2", changed=lambda: None, came=lambda what: None, secure: bool = True):
        self.folder, self.name, self.accent, self.changed, self.came = Path(folder), name, accent, changed, came
        self.secure = secure
        self.fresh()
        self.offers: dict[str, dict] = {}            # id -> {"name", "path", "size"} or {"name", "text"}
        self.moving: dict[str, dict] = {}            # id -> {"name", "done", "size", "in"}
        self.seen = 0.0                              # when a phone last asked
        self.lock, self.server, self.address = threading.RLock(), None, ""
        self.parts: set[Path] = set()                # files that are still coming in
        self.ended = False
        self.files: dict[str, dict] = {}             # encrypted files on their way, piece by piece

    def fresh(self):
        """New secrets: what was opened on a phone before doesn't work any more."""
        self.key, self.code, self.wrong = secrets.token_urlsafe(18), "", 0
        self.secret, self.door = secrets.token_bytes(32), secrets.token_bytes(32)        # for the encrypted way: the shared key, and ours for the six digits
        self.heard: dict[str, set[int]] = {}         # page -> the numbers of its latest questions, so that none counts twice
        self.new_code()

    def new_code(self):
        self.code = f"{secrets.randbelow(10 ** 6):06d}"

    @property
    def digits(self) -> str:
        """The six digits, or "" when they stopped working."""
        return self.code if self.wrong < ENOUGH else ""

    # -- on and off
    def start(self, address: str, port: int = PORT) -> None:
        self.stop()
        handler = type("Handler", (Handler,), {"share": self})
        self.server = Server((address, port), handler)
        self.address = f"http://{address}:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server.hang_up()
            self.server, self.address = None, ""
        self.give_up()

    def end(self) -> None:
        """The program ends, and its threads with it: what came in only half goes away."""
        with self.lock:
            self.ended = True
            for part in self.parts:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
        self.stop()

    def give_up(self, idle: float = 0) -> None:
        """Encrypted files nobody goes on with, or all of them."""
        with self.lock:
            old = [i for i, f in self.files.items() if time.monotonic() - f["at"] >= idle]
            gone = [(i, self.files.pop(i)) for i in old]
        for i, f in gone:
            if "in" in f:
                f["in"].drop()
            else:
                self.move(i, over=True)

    def tidy(self) -> None:
        """Take away the halves an earlier Quick Share left when it ended all of a sudden. Only while nothing is coming in."""
        try:
            for f in self.folder.iterdir():
                if re.fullmatch(r"\.[0-9a-f]{16}\.part", f.name) and f.is_file() and not f.is_symlink():
                    f.unlink(missing_ok=True)
        except OSError:
            pass

    @property
    def link(self) -> str:
        if not self.address:
            return ""
        return f"{self.address}/#{text64(self.secret)}" if self.secure else f"{self.address}/{self.key}/"

    # -- on offer
    def offer(self, path: Path) -> bool:
        path = Path(path)
        if not path.is_file() or any(o.get("path") == path for o in self.offers.values()):
            return False
        with self.lock:
            # a name that isn't valid UTF-8 can't be shown or sent as it is
            self.offers[secrets.token_urlsafe(9)] = {"name": os.fsencode(path.name).decode("utf-8", "replace"), "path": path, "size": path.stat().st_size}
        self.changed()
        return True

    def offer_text(self, text: str) -> None:
        with self.lock:
            self.offers[secrets.token_urlsafe(9)] = {"name": "Text", "text": text[:TEXT]}
        self.changed()

    def withdraw(self, ident: str) -> None:
        with self.lock:
            self.offers.pop(ident, None)
        self.changed()

    def list(self) -> list[dict]:
        with self.lock:
            return [{"id": i, "name": o["name"], **({"text": o["text"]} if "text" in o else {"size": o["size"]})} for i, o in self.offers.items()]

    def move(self, ident: str, name: str = "", done: int = 0, size: int = 0, inward: bool = False, over: bool = False) -> None:
        with self.lock:
            if over:
                self.moving.pop(ident, None)
            else:
                self.moving[ident] = {"name": name, "done": done, "size": size, "in": inward}
        self.changed()


class Coming:
    """A file that is coming in. It has its real name only once it is complete."""

    def __init__(self, share: Share, name: str, size: int):
        self.share, self.name, self.size = share, safe_name(name), size
        self.part = share.folder / f".{secrets.token_hex(8)}.part"
        self.done, self.told, self.f = 0, 0.0, None
        share.folder.mkdir(parents=True, exist_ok=True)
        with share.lock:                                 # in one step, so that two files can't both take the last room
            if share.ended:
                raise ConnectionError("Quick Share was closed.")
            coming = sum(m["size"] - m["done"] for m in share.moving.values() if m["in"])
            if shutil.disk_usage(share.folder).free - coming - size < SPARE:
                raise NoRoom("The computer has no room for this file.")
            self.f = open(self.part, "xb")
            share.parts.add(self.part)
            share.move(self.part.name, self.name, 0, size, True)

    def write(self, block: bytes) -> None:
        self.f.write(block)
        self.done += len(block)
        if time.monotonic() - self.told > 0.2:
            self.told = time.monotonic()
            self.share.move(self.part.name, self.name, self.done, self.size, True)

    def finish(self) -> None:
        self.f.close()
        with self.share.lock:
            if self.share.ended:                         # the part is gone already, and an empty file would stay
                raise ConnectionError("Quick Share was closed.")
            target = claim(self.share.folder, self.name)
            os.replace(self.part, target)
        self.drop()
        self.share.came({"path": target, "size": self.size})

    def drop(self) -> None:
        if self.f:
            self.f.close()
        self.share.move(self.part.name, over=True)
        with self.share.lock:
            self.share.parts.discard(self.part)
        self.part.unlink(missing_ok=True)


class NoRoom(OSError):
    pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    @property
    def share(self) -> Share:
        return self.RequestHandlerClass.share

    def __init__(self, *args):
        self.lock = threading.Lock()
        self.open: dict[socket.socket, str] = {}         # connection -> the address it comes from
        self.reading: dict[socket.socket, float] = {}    # connection whose question isn't complete -> since when
        super().__init__(*args)

    def process_request(self, request, address):
        """Everybody on the network can connect, with or without the key, so there is an end to it."""
        with self.lock:
            full = len(self.open) >= MANY or list(self.open.values()).count(address[0]) >= EACH
            if not full:
                self.open[request] = address[0]
        if full:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:                                # no thread for it
            self.forget(request)
            raise

    def process_request_thread(self, request, address):
        try:
            self.waits(request, True)
            if request.recv(1, socket.MSG_PEEK) == b"\x16":      # a browser that tries HTTPS first: told so at once, it goes on without
                self.shutdown_request(request)
            else:
                super().process_request_thread(request, address)
        except OSError:
            self.shutdown_request(request)
        finally:
            self.forget(request)

    def hang_up(self):
        """End the connections that are still open. A browser keeps one for its next question, and would go on being answered on it."""
        with self.lock:
            left = list(self.open)
        for r in left:
            try:
                r.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def forget(self, request):
        with self.lock:
            self.open.pop(request, None)
            self.reading.pop(request, None)

    def waits(self, request, on: bool):
        """Whether the question of this connection is still on its way."""
        with self.lock:
            if on:
                self.reading[request] = time.monotonic()
            else:
                self.reading.pop(request, None)

    def service_actions(self):
        """Called several times a second. The time limit of a connection is for each read, so a byte now and then would keep it for ever."""
        with self.lock:
            slow = [r for r, since in self.reading.items() if time.monotonic() - since > SLOW]
            for r in slow:
                del self.reading[r]
        for r in slow:
            try:
                r.shutdown(socket.SHUT_RDWR)             # its thread wakes up and ends
            except OSError:
                pass
        self.share.give_up(IDLE)

    def handle_error(self, request, address):
        pass                                             # a phone that went away in the middle is nothing to report


class Handler(http.server.BaseHTTPRequestHandler):
    share: Share
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "AshrefShare", ""
    timeout = 60

    def log_message(self, *_):
        pass

    # -- a question has to arrive in good time; files may take as long as they need
    def handle_one_request(self):
        self.server.waits(self.connection, True)
        try:
            super().handle_one_request()
        finally:
            self.server.waits(self.connection, False)

    def parse_request(self) -> bool:
        good = super().parse_request()
        self.server.waits(self.connection, False)
        return good

    # -- who asks
    def allowed(self) -> bool:
        """From the local network, and by the address on the screen: another website can't make the phone's browser ask in its name."""
        if near(self.client_address[0]) and self.headers.get("Host", "") == self.share.address.partition("://")[2]:
            origin = self.headers.get("Origin")
            if origin in (None, self.share.address):
                return True
        self.answer(403, "Not from here.")
        return False

    def part(self) -> str | None:
        """What is asked for behind the key; None without the right key."""
        key, _, rest = urllib.parse.urlsplit(self.path).path.lstrip("/").partition("/")
        if secrets.compare_digest(key.encode(), self.share.key.encode()):
            self.share.seen = time.time()
            return rest
        return None

    def answer(self, status: int, body: str | bytes, kind: str = "text/plain; charset=utf-8", **more):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; base-uri 'none'"}.items():
            self.send_header(k, v)
        for k, v in more.items():
            self.send_header(k, v)
        if status >= 400:
            self.close_connection = True                 # what was not read of the question must not be taken for the next one
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # -- questions
    def do_GET(self):
        if not self.allowed():
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":                                  # with encryption this is the only page: the key never comes here
            self.answer(200, page("safe" if self.share.secure else "code", self.share), "text/html; charset=utf-8")
            return
        if self.share.secure:
            if path.startswith("/d/"):
                self.piece_out(path)
            else:                                        # also what was open without encryption before
                self.answer(404, page("old", self.share), "text/html; charset=utf-8")
            return
        rest = self.part()
        if rest is None:
            self.answer(404, page("old", self.share), "text/html; charset=utf-8")
        elif rest == "":
            self.answer(200, page("main", self.share), "text/html; charset=utf-8")
        elif rest == "list":
            self.answer(200, json.dumps(self.share.list()), "application/json")
        elif rest.startswith("get/"):
            self.give(rest[4:])
        else:
            self.answer(404, "Nothing here.")

    # -- the encrypted way
    def body(self, size: int) -> bytes:
        """What was sent, which has to arrive in good time."""
        self.server.waits(self.connection, True)
        try:
            data = self.rfile.read(size)
        finally:
            self.server.waits(self.connection, False)
        if len(data) < size:
            self.close_connection = True
            raise ConnectionError("The phone went away.")
        return data

    def question(self, size: int):
        """{"c": page, "n": number, "do": …}, encrypted; so is the answer, which names the question it belongs to."""
        s = self.share
        raw = self.body(size)
        try:
            q = json.loads(unseal(raw, s.secret))
            who, n = str(q["c"]), int(q["n"])
            with s.lock:
                heard = s.heard.setdefault(who, set())
                if n in heard or heard and n < max(heard) - 64:
                    raise ValueError("heard before")
                heard.add(n)
                s.heard[who] = {x for x in heard if x >= max(heard) - 64}
        except (ValueError, KeyError, TypeError):
            self.answer(403, "Not for this computer.")
            return
        s.seen = time.time()
        try:
            a = self.act(q)
        except (OSError, ValueError, KeyError, TypeError) as e:
            a = {"err": str(e) if isinstance(e, NoRoom) else "The computer couldn't do that."}
        self.answer(200, seal(json.dumps({"re": raw[:24].hex(), **a}).encode(), s.secret), "application/octet-stream")

    def act(self, q: dict) -> dict:
        s, do = self.share, q["do"]
        if do == "list":
            return {"list": s.list()}
        if do == "text":
            if text := str(q["text"])[:TEXT].strip():
                s.came({"text": text})
            return {}
        ident, key = secrets.token_urlsafe(12), secrets.token_bytes(32)
        if do == "put":
            size = int(q["size"])
            if size < 0:
                raise ValueError
            coming = Coming(s, str(q["name"]), size)
            if not size:
                coming.finish()
                return {}
            f = {"in": coming, "next": 0}
        elif do == "get":
            o = s.offers.get(str(q["id"]))
            if not o or "path" not in o:
                return {"err": "This file isn't offered any more."}
            size = o["path"].stat().st_size
            f = {"path": o["path"], "name": o["name"], "size": size}
        else:
            raise ValueError
        with s.lock:
            s.files[ident] = f | {"key": key, "at": time.monotonic(), "lock": threading.Lock()}
        return {"id": ident, "key": text64(key), "piece": PIECE, "size": size}

    def piece(self, path: str) -> tuple[str, dict, int]:
        """/u/FILE/NUMBER or /d/FILE/NUMBER"""
        try:
            _, way, ident, i = path.split("/")
            f = self.share.files[ident]
            if (way == "u") != ("in" in f) or not i.isascii() or not i.isdigit() or len(i) > 12:
                raise KeyError
        except (ValueError, KeyError):
            self.answer(404, "This file isn't on its way any more.")
            return "", {}, 0
        f["at"] = time.monotonic()
        self.share.seen = time.time()
        return ident, f, int(i)

    def piece_in(self, path: str, size: int):
        ident, f, i = self.piece(path)
        if not f:
            return
        c = f["in"]
        if size > PIECE + 16:
            self.answer(413, "Too much at a time.")
            return
        try:
            data = self.rfile.read(size)
            if len(data) < size:
                raise ConnectionError
            data = unseal(data, f["key"], number(i))
        except ValueError:
            self.answer(400, "That was changed on the way.")
            return
        except OSError:
            self.close_connection = True                 # the phone tries this piece again
            return
        try:
            with f["lock"]:
                if i == f["next"] - 1:                   # its answer was lost: it is here already
                    self.answer(200, "")
                    return
                if i != f["next"] or c.done + len(data) > c.size or len(data) != min(PIECE, c.size - c.done):
                    self.answer(409, "Not the next piece.")
                    return
                c.write(data)
                f["next"], f["at"] = i + 1, time.monotonic()
                if c.done == c.size:
                    c.finish()
            self.answer(200, "")
        except (OSError, ValueError):                    # the drive is full, or Quick Share was closed
            with self.share.lock:
                self.share.files.pop(ident, None)
            c.drop()
            self.answer(500, "The computer couldn't save the file.")

    def piece_out(self, path: str):
        ident, f, i = self.piece(path)
        if not f:
            return
        try:
            with open(f["path"], "rb") as file:
                if os.fstat(file.fileno()).st_size != f["size"] or i * PIECE >= max(1, f["size"]):
                    raise OSError
                file.seek(i * PIECE)
                data = file.read(PIECE)
        except OSError:
            self.answer(404, "This file isn't offered any more.")
            return
        done = min(f["size"], (i + 1) * PIECE)
        self.answer(200, seal(data, f["key"], number(i)), "application/octet-stream")
        f["at"] = time.monotonic()
        if done < f["size"]:
            self.share.move(ident, f["name"], done, f["size"])
        else:
            self.share.move(ident, over=True)

    def give(self, ident: str):
        o = self.share.offers.get(ident)
        try:
            f = open(o["path"], "rb") if o and "path" in o else None
        except OSError:
            f = None
        if f is None:
            self.answer(404, "This file isn't offered any more.")
            return
        with f:
            size, first = os.fstat(f.fileno()).st_size, 0
            m = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))
            if m and int(m[1]) < size:                   # an interrupted download goes on
                first = int(m[1])
                f.seek(first)
            self.send_response(206 if first else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(size - first))
            self.send_header("Accept-Ranges", "bytes")
            if first:
                self.send_header("Content-Range", f"bytes {first}-{size - 1}/{size}")
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(o['name'], safe='')}")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            ident, done, told = secrets.token_hex(6), first, 0.0
            try:
                while done < size and (block := f.read(min(CHUNK, size - done))):
                    self.wfile.write(block)
                    done += len(block)
                    if time.monotonic() - told > 0.2:
                        told = time.monotonic()
                        self.share.move(ident, o["name"], done, size)
            except OSError:
                self.close_connection = True
            finally:
                self.share.move(ident, over=True)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if size < 0:
            self.answer(411, "How long is it?")
            return
        asked = urllib.parse.urlsplit(self.path)
        if asked.path == "/code":
            self.code(size)
            return
        if self.share.secure:                            # nothing is taken that isn't encrypted
            try:
                if asked.path == "/q" and size <= 8 * TEXT:
                    self.question(size)
                elif asked.path.startswith("/u/"):
                    self.piece_in(asked.path, size)
                else:
                    self.answer(404, "That doesn't work.")
            except ConnectionError:
                self.close_connection = True
            return
        rest = self.part()
        if rest == "text" and size <= TEXT:
            data = self.rfile.read(size)
            if len(data) < size:                         # the phone went away: half a text is none
                self.close_connection = True
                return
            text = data.decode("utf-8", "replace").strip()
            if text:
                self.share.came({"text": text})
            self.answer(200, "Sent")
        elif rest == "file":
            self.take(size, urllib.parse.parse_qs(asked.query).get("name", [""])[0])
        else:
            self.answer(404 if rest is None else 400, "That doesn't work.")

    def code(self, size: int):
        """Six digits instead of the QR code. After a few wrong ones there are new digits, so guessing leads nowhere."""
        s, shared = self.share, None
        try:
            raw = self.body(min(size, 1000))
            if s.secure:                                 # the phone's public key, then the digits, encrypted for this computer
                from nacl.bindings import crypto_box_beforenm
                shared = crypto_box_beforenm(raw[:32], s.door)
                raw = unseal(raw[32:], shared)
            typed = raw[:100].decode("utf-8", "ignore")
        except ConnectionError:
            return
        except Exception:                                # nothing a phone with our page would send
            self.answer(400, "That doesn't work.")
            return
        given = "".join(str(int(c)) for c in typed if c.isdecimal()).encode()      # some keyboards type ٠١٢٣ or ۰۱۲۳
        with s.lock:
            right = s.wrong < ENOUGH and secrets.compare_digest(given, s.code.encode())
            if not right:
                s.wrong += 1
                if s.wrong % WRONG == 0:
                    s.new_code()
                    s.changed()
            over = s.wrong >= ENOUGH
        if right:
            self.answer(200, text64(seal(text64(s.secret).encode(), shared)) if shared else s.key)
        else:
            time.sleep(1)
            self.answer(403, "Too many wrong tries. Use the QR code, or open Quick Share again." if over else "These aren't the digits on the screen.")

    def take(self, size: int, name: str):
        c = None
        try:
            c = Coming(self.share, name, size)
            while c.done < size:
                block = self.rfile.read1(min(CHUNK, size - c.done))
                if not block:
                    raise ConnectionError("The phone went away.")
                c.write(block)
            c.finish()
        except OSError as e:
            if c:
                c.drop()
            self.close_connection = True
            if not isinstance(e, ConnectionError):
                self.answer(507 if isinstance(e, NoRoom) else 500, str(e) if isinstance(e, NoRoom) else "The computer couldn't save the file.")
            return
        self.answer(200, "Sent")


# ------------------------------------------------------------------------------------------------------------ the page on the phone
STYLE = """:root{color-scheme:light dark;--a:ACCENT}*{box-sizing:border-box}body{margin:0;font:16px/1.45 system-ui,sans-serif;background:light-dark(#eef1f6,#10131a);color:light-dark(#1a1f29,#eef1f6);
-webkit-tap-highlight-color:transparent}main{max-width:560px;margin:auto;padding:22px 18px 60px}h1{font-size:22px;margin:6px 0 2px}p{margin:4px 0;opacity:.72}section{background:light-dark(#fff,#1b202b);border-radius:22px;padding:18px;margin:16px 0;
box-shadow:0 6px 24px rgba(20,30,60,.08)}h2{font-size:15px;margin:0 0 12px}.b{display:block;width:100%;border:0;border-radius:99px;padding:15px;font:600 16px system-ui;background:var(--a);color:#fff;text-align:center;cursor:pointer}
.b:active{opacity:.8}.q{background:light-dark(#e6eaf2,#2a3140);color:inherit}textarea,input[type=text]{width:100%;border:0;border-radius:14px;padding:13px;font:16px system-ui;background:light-dark(#eef1f6,#10131a);color:inherit;margin-bottom:10px;resize:vertical}
.r{display:flex;align-items:center;gap:12px;padding:11px 0;border-top:1px solid light-dark(#e8ebf1,#2a3140)}.r:first-child{border:0}.r div{flex:1;min-width:0;overflow-wrap:anywhere}.r small{opacity:.6;display:block}.r a,.r button{flex:none;width:auto;padding:9px 16px;font-size:14px;text-decoration:none}
progress{width:100%;height:7px;accent-color:var(--a);margin-top:5px}#code{text-align:center;font-size:30px;letter-spacing:10px}"""
MAIN = """<h1>NAME</h1><p>On the same network as this phone.</p>
<section><h2>Send to the computer</h2><label class=b for=f>Choose photos or files</label><input id=f type=file multiple hidden><div id=up></div></section>
<section><h2>Send a text or a link</h2><textarea id=t rows=3 maxlength=60000></textarea><button class="b q" id=s>Send</button></section>
<section><h2>From the computer</h2><div id=l><p>Nothing on offer yet.</p></div></section>"""
OLD = """<h1>NAME</h1><section><h2>This page doesn't work any more</h2><p>Quick Share was closed on the computer, or something was changed there. Point the camera at the code on its screen again.</p></section>"""
MAIN_JS = """const $=i=>document.getElementById(i),size=n=>{for(const u of['B','kB','MB','GB']){if(n<1000||u=='GB')return(u=='B'?n:n.toFixed(1))+' '+u;n/=1000}};
const row=(name,small)=>{const r=document.createElement('div');r.className='r';const d=document.createElement('div');d.textContent=name;const s=document.createElement('small');s.textContent=small;d.append(s);r.append(d);return[r,d,s]};
let over=false;const old=()=>{over=true;document.querySelector('main').innerHTML=OLD};
const bar=d=>{const p=document.createElement('progress');p.max=1;p.value=0;d.append(p);return p};
let queue=[],busy=false;async function next(){if(busy||!queue.length)return;busy=true;const[f,d,s]=queue.shift(),p=bar(d);let t;
try{t=await wire.put(f,(a,b)=>{p.value=b?a/b:0;s.textContent=size(a)+' of '+size(b)})||'Sent \\u2713'}catch(e){t=e.say||'It did not arrive. Is Quick Share still open on the computer?'}p.remove();s.textContent=t;busy=false;next()}
function main(){
$('f').onchange=()=>{for(const f of $('f').files){const[r,d,s]=row(f.name,size(f.size));$('up').append(r);queue.push([f,d,s])}$('f').value='';next()};
$('s').onclick=async()=>{const t=$('t').value.trim();if(!t)return;try{await wire.text(t);$('t').value='';$('s').textContent='Sent \\u2713'}catch(e){$('s').textContent='Not sent'}setTimeout(()=>$('s').textContent='Send',2000)};look()}
let last='';async function look(){try{const list=await wire.list(),t=JSON.stringify(list);if(t!=last){last=t;const l=$('l');l.textContent='';for(const o of list){const[w,d,m]=row('text'in o?o.text:o.name,'text'in o?'Text':size(o.size));
if('text'in o){const b=document.createElement('button');b.className='b q';b.textContent='Copy';b.onclick=()=>{const a=document.createElement('textarea');a.value=o.text;document.body.append(a);a.select();document.execCommand('copy');a.remove();b.textContent='Copied'};w.append(b)}
else w.append(wire.get(o,d,m));l.append(w)}if(!l.firstChild)l.innerHTML='<p>Nothing on offer yet.</p>'}}catch(e){if(e.old)return old()}if(!over)setTimeout(look,2000)}
"""
# without encryption: the key is part of the address
OPEN_JS = """const good=async r=>{if(r.status==404)throw{old:1};if(!r.ok)throw{say:await r.text()};return r};
const wire={list:async()=>(await good(await fetch('list',{cache:'no-store'}))).json(),text:async t=>good(await fetch('text',{method:'POST',body:t})),
put:(f,on)=>new Promise((ok,no)=>{const x=new XMLHttpRequest();x.upload.onprogress=e=>on(e.loaded,e.total);x.onload=()=>x.status==200?ok():no({say:x.responseText});x.onerror=()=>no({});x.open('POST','file?name='+encodeURIComponent(f.name));x.send(f)}),
get:o=>{const a=document.createElement('a');a.className='b';a.textContent='Get';a.href='get/'+o.id;return a}};main();"""
# with it: the key is behind the "#", and every question, answer and piece of a file is encrypted before it leaves the phone
SAFE_JS = """const un=t=>Uint8Array.from(atob(t.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0)),hex=a=>Array.from(a,b=>b.toString(16).padStart(2,'0')).join('');
const join=(...p)=>{const r=new Uint8Array(p.reduce((n,a)=>n+a.length,0));let i=0;for(const a of p){r.set(a,i);i+=a.length}return r},nth=i=>{const n=new Uint8Array(24);for(let k=0;i>0;k++){n[k]=i%256;i=Math.floor(i/256)}return n};
const seal=(d,k)=>{const n=nacl.randomBytes(24);return join(n,nacl.secretbox(d,n,k))},unseal=(d,k)=>nacl.secretbox.open(d.subarray(24),d.subarray(0,24),k);
const enc=new TextEncoder(),dec=new TextDecoder(),me=hex(nacl.randomBytes(8));let K,count=0;
async function ask(q){const m=seal(enc.encode(JSON.stringify({...q,c:me,n:++count})),K),r=await fetch('/q',{method:'POST',body:m,cache:'no-store'});if(r.status==403||r.status==404)throw{old:1};if(!r.ok)throw{};
const d=unseal(new Uint8Array(await r.arrayBuffer()),K);if(!d)throw{old:1};const a=JSON.parse(dec.decode(d));if(a.re!=hex(m.subarray(0,24)))throw{};if(a.err)throw{say:a.err};return a}
async function again(url,o){for(let i=0;;i++){let r;try{r=await fetch(url,{cache:'no-store',...o})}catch(e){if(i>4)throw{};await new Promise(f=>setTimeout(f,400*2**i));continue}if(!r.ok)throw{say:await r.text()};return new Uint8Array(await r.arrayBuffer())}}
const bytes=b=>new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(new Uint8Array(r.result));r.onerror=()=>no({say:'The phone could not read the file.'});r.readAsArrayBuffer(b)});
const wire={list:async()=>(await ask({do:'list'})).list,text:t=>ask({do:'text',text:t}),
put:async(f,on)=>{const a=await ask({do:'put',name:f.name,size:f.size});if(!a.id)return;const k=un(a.key);for(let i=0;i*a.piece<f.size;i++){on(i*a.piece,f.size);await again('/u/'+a.id+'/'+i,{method:'POST',body:nacl.secretbox(await bytes(f.slice(i*a.piece,(i+1)*a.piece)),nth(i),k)})}},
get:(o,d,m)=>{const b=document.createElement('button');b.className='b';b.textContent='Get';b.onclick=async()=>{b.disabled=true;const p=bar(d);try{const a=await ask({do:'get',id:o.id}),k=un(a.key),all=[];
for(let i=0;i*a.piece<a.size;i++){const c=nacl.secretbox.open(await again('/d/'+a.id+'/'+i),nth(i),k);if(!c)throw{say:'It was changed on the way.'};all.push(new Blob([c]));p.value=(i+1)*a.piece/a.size;m.textContent=size(Math.min(a.size,(i+1)*a.piece))+' of '+size(a.size)}
const l=document.createElement('a');l.className='b';l.textContent='Save';l.download=o.name;l.href=URL.createObjectURL(new Blob(all,{type:'application/octet-stream'}));m.textContent=size(a.size);b.replaceWith(l);l.click()}catch(e){m.textContent=e.say||'It did not arrive.';b.disabled=false}p.remove()};return b}};
const page=document.querySelector('main');function begin(){let k;try{k=un(location.hash.slice(1))}catch(e){}if(k&&k.length==32){K=k;over=false;last='';page.innerHTML=MAIN;main();return}
page.innerHTML=ASK;const go=async()=>{$('m').textContent='';try{const mine=nacl.box.keyPair(),s=nacl.box.before(un(DOOR),mine.secretKey),r=await fetch('/code',{method:'POST',body:join(mine.publicKey,seal(enc.encode($('code').value),s))}),t=await r.text();
if(!r.ok){$('m').textContent=t;return}const d=unseal(un(t),s);if(!d)throw 0;location.hash=dec.decode(d)}catch(e){$('m').textContent='The computer did not answer.'}};$('go').onclick=go;$('code').onkeydown=e=>{if(e.key=='Enter')go()}}
addEventListener('hashchange',()=>location.reload());begin();"""
ASK = """<h1>NAME</h1><section><h2>Enter the six digits you see on the computer</h2><input id=code type=text inputmode=numeric autocomplete=off maxlength=7><button class=b id=go>Connect</button><p id=m></p></section>"""
ASK_JS = """const $=i=>document.getElementById(i);$('go').onclick=async()=>{$('m').textContent='';const r=await fetch('/code',{method:'POST',body:$('code').value});const t=await r.text();if(r.ok)location='/'+t+'/';else $('m').textContent=t};$('code').onkeydown=e=>{if(e.key=='Enter')$('go').click()};"""
NACL = "23a1f1dd3a8ed754afd504954a64858084e2dc94b5d3eab3ba16c4c71f3ea247"         # data/share/nacl-fast.min.js


def cipher() -> str:
    """TweetNaCl for the browser, as it came (see data/share/README)."""
    text = (paths.SHARE / "share" / "nacl-fast.min.js").read_text()
    if hashlib.sha256(text.encode()).hexdigest() != NACL:
        raise OSError("nacl-fast.min.js isn't the file it should be")
    return text


def page(what: str, share: Share) -> str:
    """"main" and "code" are the pages without encryption, "safe" is both of them with it, "old" is for a link that has had its time."""
    named = lambda t: t.replace("NAME", html.escape(share.name))
    js = lambda t: json.dumps(named(t)).replace("</", "<\\/")
    pieces = f"const OLD={js(OLD)};"
    if what == "safe":
        from nacl.bindings import crypto_scalarmult_base
        body, script = "", f"{cipher()}</script><script>{pieces}const MAIN={js(MAIN)},ASK={js(ASK)},DOOR={json.dumps(text64(crypto_scalarmult_base(share.door)))};{MAIN_JS}{SAFE_JS}"
    else:
        body, script = {"main": (MAIN, pieces + MAIN_JS + OPEN_JS), "code": (ASK, ASK_JS), "old": (OLD, "")}[what]
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Quick Share</title><style>" + STYLE.replace("ACCENT", share.accent)
            + "</style><main>" + named(body) + "</main><script>" + script + "</script></html>")
