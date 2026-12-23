"""Plays a phone with KDE Connect's app, for testing the phone link: announces itself, pairs, receives a file, is rung.

usage (on another machine of the network, or in a network namespace): fake_phone.py COMPUTER-ADDRESS FOLDER
What happens is written to FOLDER/log, one line each; a line "pair" or "unpair" or "file" in FOLDER/do makes it act.
"""
import json
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

computer, folder = sys.argv[1], Path(sys.argv[2])
folder.mkdir(parents=True, exist_ok=True)
ID, PORT = "0123456789abcdef0123456789abcdef", 1739
KINDS = ["kdeconnect.ping", "kdeconnect.share.request", "kdeconnect.findmyphone.request", "kdeconnect.clipboard", "kdeconnect.clipboard.connect", "kdeconnect.battery"]
key, cert = folder / "key.pem", folder / "cert.pem"
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", key, "-out", cert, "-days", "3650",
                "-subj", f"/O=KDE/OU=KDE Connect/CN={ID}"], check=True, capture_output=True)


def tell(*words):
    with open(folder / "log", "a") as f:
        print(*words, file=f, flush=True)


def packet(kind: str, **body) -> bytes:
    return json.dumps({"id": int(time.time() * 1000), "type": kind, "body": body}).encode() + b"\n"


def tls(server: bool) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    c.load_cert_chain(cert, key)
    return c


ME = dict(deviceId=ID, deviceName="Test Phone", protocolVersion=8, deviceType="phone", incomingCapabilities=KINDS, outgoingCapabilities=KINDS)
listener = socket.create_server(("", PORT))
announce = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
connected = threading.Event()


def announcing():
    while True:
        if not connected.is_set():
            announce.sendto(packet("kdeconnect.identity", **ME, tcpPort=PORT), (computer, 1716))
        time.sleep(1.5)


def acting(s):
    while connected.is_set():
        try:
            todo = (folder / "do").read_text().split()
            (folder / "do").unlink()
        except OSError:
            todo = []
        for what in todo:
            s.sendall(packet("kdeconnect.pair", pair=what == "pair", **({"timestamp": int(time.time())} if what == "pair" else {})))
            tell("sent", what)
        time.sleep(0.3)


def fetch(p):
    raw = socket.create_connection((computer, p["payloadTransferInfo"]["port"]), 10)
    with tls(False).wrap_socket(raw) as s:
        data = b""
        while len(data) < p["payloadSize"] and (part := s.recv(65536)):
            data += part
    tell("file", p["body"].get("filename"), data.decode(errors="replace").strip())


threading.Thread(target=announcing, daemon=True).start()
while True:
    conn, _ = listener.accept()
    first = b""
    while not first.endswith(b"\n"):                 # who is calling, in the open; everything after it is encrypted
        first += conn.recv(1)
    tell("computer", json.loads(first)["body"]["deviceName"])
    try:
        s = tls(False).wrap_socket(conn)
        connected.set()
        time.sleep(0.3)
        s.sendall(packet("kdeconnect.identity", **ME))
        threading.Thread(target=acting, args=(s,), daemon=True).start()
        for line in s.makefile("rb"):
            p = json.loads(line)
            tell("got", p["type"], json.dumps(p["body"])[:200] if p["type"] != "kdeconnect.identity" else "")
            if p["type"] == "kdeconnect.share.request" and p.get("payloadSize"):
                threading.Thread(target=fetch, args=(p,), daemon=True).start()
    except (OSError, ValueError) as e:
        tell("lost", repr(e))
    connected.clear()
