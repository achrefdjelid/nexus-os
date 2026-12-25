"""Quick Share: files and text between this computer and a phone on the same network, through the phone's own browser.

A small web server runs while the window of Quick Share is open, on one address of the local network only. Who has no key gets nothing:
the key is in the QR code on the screen, or is given for the six digits beside it.

On the way everything is encrypted (TLS 1.2 or newer) with a certificate this computer makes for itself. Nobody has vouched for it, so
the phone's browser warns once. That keeps out who listens in; it doesn't keep out who can put himself between the two and shows the
phone another certificate, as the phone can't tell them apart. It can be switched off for phones that refuse such a certificate.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import html
import http.server
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import threading
import time
import urllib.parse
from pathlib import Path

from . import paths

PORT = 47115                          # the firewall opens this one, and only for NEARBY (core/sets.py)
WRONG, ENOUGH = 8, 24                 # wrong codes until there is a new one, and until the digits stop working
TEXT = 200_000                        # bytes of a text
CHUNK = 256 * 1024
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


# ------------------------------------------------------------------------------------------------------------ the certificate
def certificate(folder: Path, address: str) -> Path:
    """Key and certificate for this address, in one file only its owner may read. It is kept, so that a phone warns only once."""
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    now, path = datetime.datetime.now(datetime.timezone.utc), Path(folder) / f"share-{address}.pem"
    try:
        old = x509.load_pem_x509_certificate(path.read_bytes())
        if old.not_valid_before_utc <= now and old.not_valid_after_utc - now > datetime.timedelta(days=30):
            return path
    except (OSError, ValueError):
        pass
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Quick Share of Ashref OS")])
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=800))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False).sign(key, hashes.SHA256()))
    Path(folder).mkdir(parents=True, exist_ok=True, mode=0o700)
    paths.atomic_write(path, (key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                              + made.public_bytes(serialization.Encoding.PEM)).decode(), 0o600)
    return path


def tls(folder: Path, address: str) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.load_cert_chain(certificate(folder, address))
    return c


# ------------------------------------------------------------------------------------------------------------ the server
class Share:
    """What is on offer and what came in. The callbacks are called from the server's threads."""

    def __init__(self, folder: Path, name: str = "Ashref OS", accent: str = "#2b7cf2", changed=lambda: None, came=lambda what: None, keep: Path | None = None):
        self.folder, self.name, self.accent, self.changed, self.came = Path(folder), name, accent, changed, came
        self.key, self.code, self.wrong = secrets.token_urlsafe(18), "", 0
        self.new_code()
        self.keep = keep                             # where the certificate is; None: nothing is encrypted
        self.offers: dict[str, dict] = {}            # id -> {"name", "path", "size"} or {"name", "text"}
        self.moving: dict[str, dict] = {}            # id -> {"name", "done", "size", "in"}
        self.seen = 0.0                              # when a phone last asked
        self.lock, self.server, self.address = threading.RLock(), None, ""
        self.parts: set[Path] = set()                # files that are still coming in
        self.ended = False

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
        context = tls(self.keep, address) if self.keep else None
        self.server = Server((address, port), handler)
        self.server.tls = context
        self.address = f"{'https' if context else 'http'}://{address}:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server, self.address = None, ""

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
        return f"{self.address}/{self.key}/" if self.address else ""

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


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    tls: ssl.SSLContext | None = None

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
        secure = None
        try:
            if self.tls:                                 # agreed on in the thread of this connection: a slow one holds up nobody else
                request.settimeout(SLOW)
                secure = self.tls.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
                self.waits(secure, True)
                secure.do_handshake()
            super().process_request_thread(secure or request, address)
        except OSError:                                  # no TLS, or a phone that doesn't trust the certificate yet
            self.shutdown_request(secure or request)
        finally:
            self.forget(request)
            if secure:
                self.forget(secure)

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
        rest = self.part()
        if rest is None:
            if urllib.parse.urlsplit(self.path).path == "/":
                self.answer(200, page("code", self.share), "text/html; charset=utf-8")
            else:
                self.answer(404, "Nothing here.")
        elif rest == "":
            self.answer(200, page("main", self.share), "text/html; charset=utf-8")
        elif rest == "list":
            self.answer(200, json.dumps(self.share.list()), "application/json")
        elif rest.startswith("get/"):
            self.give(rest[4:])
        else:
            self.answer(404, "Nothing here.")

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
        s = self.share
        self.server.waits(self.connection, True)
        typed = self.rfile.read(min(size, 100)).decode("utf-8", "ignore")
        self.server.waits(self.connection, False)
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
            self.answer(200, s.key)
        else:
            time.sleep(1)
            self.answer(403, "Too many wrong tries. Use the QR code, or open Quick Share again." if over else "These aren't the digits on the screen.")

    def take(self, size: int, name: str):
        name, s = safe_name(name), self.share
        part = s.folder / f".{secrets.token_hex(8)}.part"
        ident, done, told = part.name, 0, 0.0
        try:
            s.folder.mkdir(parents=True, exist_ok=True)
            try:
                with s.lock:                             # in one step, so that two files can't both take the last room
                    if s.ended:
                        raise ConnectionError("Quick Share was closed.")
                    coming = sum(m["size"] - m["done"] for m in s.moving.values() if m["in"])
                    f = None
                    if shutil.disk_usage(s.folder).free - coming - size >= SPARE:
                        f = open(part, "xb")
                        s.parts.add(part)
                        s.move(ident, name, 0, size, True)
                if f is None:
                    self.answer(507, "The computer has no room for this file.")
                    return
                with f:
                    while done < size:
                        block = self.rfile.read1(min(CHUNK, size - done))
                        if not block:
                            raise ConnectionError("The phone went away.")
                        f.write(block)
                        done += len(block)
                        if time.monotonic() - told > 0.2:
                            told = time.monotonic()
                            s.move(ident, name, done, size, True)
                with s.lock:
                    if s.ended:                          # the part is gone already, and an empty file would stay
                        raise ConnectionError("Quick Share was closed.")
                    target = claim(s.folder, name)
                    os.replace(part, target)
            finally:
                s.move(ident, over=True)
                with s.lock:
                    s.parts.discard(part)
                part.unlink(missing_ok=True)
        except OSError as e:
            self.close_connection = True
            if not isinstance(e, ConnectionError):
                self.answer(500, "The computer couldn't save the file.")
            return
        s.came({"path": target, "size": size})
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
MAIN_JS = """const $=i=>document.getElementById(i),size=n=>{for(const u of['B','kB','MB','GB']){if(n<1000||u=='GB')return(u=='B'?n:n.toFixed(1))+' '+u;n/=1000}};
const row=(name,small)=>{const r=document.createElement('div');r.className='r';const d=document.createElement('div');d.textContent=name;const s=document.createElement('small');s.textContent=small;d.append(s);r.append(d);return[r,d,s]};
let queue=[],busy=false;function next(){if(busy||!queue.length)return;busy=true;const[f,d,s]=queue.shift(),p=document.createElement('progress'),x=new XMLHttpRequest();p.max=1;p.value=0;d.append(p);
x.upload.onprogress=e=>{p.value=e.total?e.loaded/e.total:0;s.textContent=size(e.loaded)+' of '+size(e.total)};const end=t=>{p.remove();s.textContent=t;busy=false;next()};
x.onload=()=>end(x.status==200?'Sent \\u2713':x.responseText);x.onerror=()=>end('It did not arrive. Is Quick Share still open on the computer?');x.open('POST','file?name='+encodeURIComponent(f.name));x.send(f)}
$('f').onchange=()=>{for(const f of $('f').files){const[r,d,s]=row(f.name,size(f.size));$('up').append(r);queue.push([f,d,s])}$('f').value='';next()};
$('s').onclick=async()=>{const t=$('t').value.trim();if(!t)return;try{const r=await fetch('text',{method:'POST',body:t});if(r.ok){$('t').value='';$('s').textContent='Sent \\u2713'}else $('s').textContent='Not sent'}catch(e){$('s').textContent='Not sent'}setTimeout(()=>$('s').textContent='Send',2000)};
let last='';async function look(){try{const r=await fetch('list',{cache:'no-store'}),t=await r.text();if(r.ok&&t!=last){last=t;const l=$('l');l.textContent='';for(const o of JSON.parse(t)){const[w]=row('text'in o?o.text:o.name,'text'in o?'Text':size(o.size));
if('text'in o){const b=document.createElement('button');b.className='b q';b.textContent='Copy';b.onclick=()=>{const a=document.createElement('textarea');a.value=o.text;document.body.append(a);a.select();document.execCommand('copy');a.remove();b.textContent='Copied'};w.append(b)}
else{const a=document.createElement('a');a.className='b';a.textContent='Get';a.href='get/'+o.id;w.append(a)}l.append(w)}if(!l.firstChild)l.innerHTML='<p>Nothing on offer yet.</p>'}}catch(e){}setTimeout(look,2000)}look();"""
ASK = """<h1>NAME</h1><section><h2>Enter the six digits you see on the computer</h2><input id=code type=text inputmode=numeric autocomplete=off maxlength=7><button class=b id=go>Connect</button><p id=m></p></section>"""
ASK_JS = """const $=i=>document.getElementById(i);$('go').onclick=async()=>{$('m').textContent='';const r=await fetch('/code',{method:'POST',body:$('code').value});const t=await r.text();if(r.ok)location='/'+t+'/';else $('m').textContent=t};$('code').onkeydown=e=>{if(e.key=='Enter')$('go').click()};"""


def page(what: str, share: Share) -> str:
    body, script = (MAIN, MAIN_JS) if what == "main" else (ASK, ASK_JS)
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Quick Share</title><style>" + STYLE.replace("ACCENT", share.accent)
            + "</style><main>" + body.replace("NAME", html.escape(share.name)) + "</main><script>" + script + "</script></html>")
