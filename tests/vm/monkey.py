#!/usr/bin/python3
"""Uses the desktop at random, fast, inside a test machine and as root: opens programs, drags their windows by every edge, presses the
desktop's keys in the middle of it, changes the scale. Says what fell over. The same seed gives the same choices.

    monkey.py SEED SECONDS        prints one line of JSON: steps, the last of them, and "fell" (the compositor or the shell was started again)"""
import json, os, random, re, subprocess, sys, time

text = open("/opt/ashref-test/agent.py").read()
exec(text[:text.index("def serve(")])                      # its keyboard and its pointer
seed, secs = int(sys.argv[1]), float(sys.argv[2])
rnd = random.Random(seed)
KEYSETS = """super+m super+left super+right super+up super+down super+down super+tab super+w super+d super+h super+1 super+2 super+3 super+shift+1 super+shift+2
 super+f11 alt+tab ctrl+super+left ctrl+super+right super+q esc esc super super+a super+n super+shift+a f11 super+spc super+v super+slash super+e super+o""".split()
APPS = [["ashref-app", a] for a in "files settings editor terminal reader calculator store monitor images clock".split()] + [["/usr/lib/ashref/brave", "about:blank"]]
if os.path.exists("/usr/share/code/code"):
    APPS += [["/usr/share/code/code", "--new-window", "/etc/hosts"], ["/usr/share/code/code", "/home/ashref"]] * 2
NAMES = {"super": "meta_l"}


def pid(what):
    return subprocess.run(["pgrep", "-o", *what], capture_output=True, text=True).stdout.strip()


def watched():
    return pid(["-x", "wayfire"]), pid(["-f", "ashref[.]shell[.]main"])


first = watched()
env = {k: v for k, v in (x.split("=", 1) for x in open(f"/proc/{first[1]}/environ").read().split("\0") if "=" in x)}
sys.path.insert(0, "/usr/lib/ashref")
from ashref.core.wayfire import Wayfire  # noqa: E402
wf = Wayfire(env["WAYFIRE_SOCKET"])
user = ["runuser", "-u", "ashref", "--", "env", "-i", *(f"{k}={v}" for k, v in env.items())]


def press(combo, hold=0.02):
    codes = [KEYS[NAMES.get(k, k)] for k in combo.split("+")]
    for c in codes:
        send(board, (1, c, 1))
    time.sleep(hold)
    for c in reversed(codes):
        send(board, (1, c, 0))


def to(x, y):
    send(tablet, (3, 0, int(max(0, min(W - 1, x)) * 32767 / W)), (3, 1, int(max(0, min(H - 1, y)) * 32767 / H)))


def button(name, down):
    send(tablet, (1, BUTTONS[name], int(down)))


def windows():
    return [v for v in wf.call("window-rules/list-views") if v.get("role") == "toplevel" and v.get("mapped") and v["geometry"]["width"] > 20]


def start(cmd):
    subprocess.Popen([*user, *cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


o = wf.call("window-rules/list-outputs")[0]
scale = float(re.search(r"^scale = ([\d.]+)", open("/home/ashref/.config/ashref/wayfire.ini").read() + "\nscale = 1", re.M)[1])
W, H = o["geometry"]["width"] * scale, o["geometry"]["height"] * scale
log, end, jumps = [], time.time() + secs, []
for a in rnd.sample(APPS, 3):
    start(a)
time.sleep(5)
try:
    while time.time() < end:
        r = rnd.random()
        v = windows()
        if r < 0.30:
            a = ["key", rnd.choice(KEYSETS)]
            press(a[1])
        elif r < 0.36 and len(v) < 7 or not v:
            a = ["app", *rnd.choice(APPS)]
            start(a[1:])
            time.sleep(0.8)
        else:
            w = rnd.choice(v)
            g = w["geometry"]
            x, y, ww, hh = (g[k] * scale for k in ("x", "y", "width", "height"))
            what = rnd.choice(("right", "corner", "left", "top", "title", "title-top", "title-side", "super-right", "super-left", "double"))
            src = {"right": (x + ww + 3, y + hh / 2), "corner": (x + ww + 3, y + hh + 3), "left": (x - 3, y + hh / 2), "top": (x + ww / 2, y - 3)}.get(what, (x + ww / 3, y + 16))
            dst = {"title-top": (src[0], 0), "title-side": (rnd.choice((0, W - 1)), H / 2)}.get(what, (rnd.randrange(int(W)), rnd.randrange(int(H))))
            mid = rnd.choice(KEYSETS) if rnd.random() < 0.2 else None
            a = [what, w["app-id"], mid]
            to(*src)
            time.sleep(0.03)
            if what == "double":
                for down in (1, 0, 1, 0):
                    button("left", down)
                    time.sleep(0.02)
            else:
                b, sup = "right" if what == "super-right" else "left", what.startswith("super")
                if sup:
                    send(board, (1, KEYS["meta_l"], 1))
                button(b, True)
                n = rnd.randint(5, 40)
                for i in range(1, n + 1):
                    to(src[0] + (dst[0] - src[0]) * i / n, src[1] + (dst[1] - src[1]) * i / n)
                    time.sleep(0.008)
                    if mid and i == n // 2:
                        press(mid)
                button(b, False)
                if sup:
                    send(board, (1, KEYS["meta_l"], 0))
                if rnd.random() < 0.25:                      # left alone, a window has to come to rest
                    time.sleep(0.8)
                    sizes = set()
                    for _ in range(12):
                        sizes |= {tuple(q["geometry"].values()) for q in windows() if q["id"] == w["id"]}
                        time.sleep(0.03)
                    if len(sizes) > 1:
                        jumps.append([len(log), a, sorted(sizes)[:4]])
        log.append(a)
        time.sleep(rnd.random() * 0.25)
        if watched() != first:
            break
except Exception as e:                                         # the compositor no longer answers
    log.append(repr(e))
time.sleep(1.5)
now = watched()
print(json.dumps({"seed": seed, "steps": len(log), "last": log[-6:], "fell": [n for n, a, b in zip(("compositor", "shell"), first, now) if a != b], "restless": jumps[:5]}))
