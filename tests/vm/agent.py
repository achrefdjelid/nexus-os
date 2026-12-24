#!/usr/bin/python3
"""Runs as root inside a test machine that is no QEMU guest (see tools/vbox.py): commands, keys, pointer and pictures for the tests.
It is on no released medium; tools/vbox.py puts it on a test medium of its own. It asks outwards, to the host's own loopback address only."""
import fcntl, json, os, socket, struct, subprocess, threading, time
HOST, LINES = ("10.0.2.2", 9001), 8
KEYS = {"esc": 1, "sysrq": 99, "minus": 12, "equal": 13, "backspace": 14, "tab": 15, "bracket_left": 26, "bracket_right": 27, "ret": 28, "ctrl": 29, "semicolon": 39,
        "apostrophe": 40, "grave_accent": 41, "shift": 42, "backslash": 43, "comma": 51, "dot": 52, "slash": 53, "alt": 56, "spc": 57, "caps_lock": 58, "home": 102, "up": 103,
        "pgup": 104, "left": 105, "right": 106, "end": 107, "down": 108, "pgdn": 109, "insert": 110, "delete": 111, "meta_l": 125, "print": 99, "f11": 87, "f12": 88}
KEYS |= {str(n): n + 1 for n in range(1, 10)} | {"0": 11} | {f"f{n}": 58 + n for n in range(1, 11)}
KEYS |= {c: first + i for first, row in ((16, "qwertyuiop"), (30, "asdfghjkl"), (44, "zxcvbnm")) for i, c in enumerate(row)}
BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}


def device(name, keys, absolute):
    f = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    put = lambda nr, v: fcntl.ioctl(f, 0x40045500 | nr, v)
    put(100, 1)
    for k in keys:
        put(101, k)
    if absolute:
        put(100, 3), put(100, 2), put(102, 8)
        for code in (0, 1):
            put(103, code)
            fcntl.ioctl(f, 0x401c5504, struct.pack("H2x6i", code, 0, 0, 32767, 0, 0, 0))
    fcntl.ioctl(f, 0x405c5503, struct.pack("4H80sI", 3, 0x1234, 0x5679 + absolute, 1, name, 0))
    fcntl.ioctl(f, 0x5501)
    return f


subprocess.run(["modprobe", "uinput"])
board, tablet, lock = device(b"Test keyboard", KEYS.values(), False), device(b"Test tablet", BUTTONS.values(), True), threading.Lock()


def send(f, *events):
    os.write(f, b"".join(struct.pack("llHHi", 0, 0, *e) for e in (*events, (0, 0, 0))))


def event(e):
    d = e["data"]
    if e["type"] == "abs":
        return tablet, (3, 0 if d["axis"] == "x" else 1, d["value"])
    if e["type"] == "key":
        return board, (1, KEYS[d["key"]["data"]], int(d["down"]))
    if d["button"].startswith("wheel"):
        return tablet, (2, 8, (-1 if d["button"] == "wheel-down" else 1) * int(d["down"]))
    return tablet, (1, BUTTONS[d["button"]], int(d["down"]))


def serve(q):
    if q["do"] == "sh":
        p = subprocess.Popen(["/bin/bash", "-c", q["command"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        # What a command leaves running in the background may keep its output open: only the command itself is waited for.
        out = bytearray()
        def read():
            while part := os.read(p.stdout.fileno(), 65536):
                out.extend(part)
        t = threading.Thread(target=read, daemon=True)
        t.start()
        try:
            if q.get("stdin") is not None:
                p.stdin.write(q["stdin"].encode())
            p.stdin.close()
        except BrokenPipeError:
            pass
        try:
            code = p.wait(q["timeout"])
        except subprocess.TimeoutExpired:
            return {"late": True}
        size = -1
        while t.is_alive() and size != len(out):         # as long as more comes
            size = len(out)
            t.join(0.3)
        return {"code": code, "out": bytes(out).decode(errors="replace")}
    with lock:
        if q["do"] == "events":
            for f, e in map(event, q["events"]):
                send(f, e)
        elif q["do"] == "keys":
            codes = [KEYS[k] for k in q["keys"]]
            for c in codes:
                send(board, (1, c, 1))
            time.sleep(q["hold"] / 1000)
            for c in reversed(codes):
                send(board, (1, c, 0))
    return {}


def line():
    while True:
        try:
            with socket.create_connection(HOST, 5) as s:
                s.settimeout(None)
                f = s.makefile("rw")
                if q := f.readline():
                    try:
                        a = serve(json.loads(q))
                    except Exception as e:
                        a = {"error": repr(e)}
                    f.write(json.dumps(a) + "\n")
                    f.flush()
                else:
                    time.sleep(0.2)
        except OSError:
            time.sleep(0.5)


for _ in range(LINES):
    threading.Thread(target=line).start()
