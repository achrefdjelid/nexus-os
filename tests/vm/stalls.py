"""Where the desktop and its applications halt. Loaded into every Ashref OS program of a test machine while /run/ashref-probe exists:

    install:  stalls.py install     (as root in the machine; then start the desktop and the applications again)
    read:     stalls.py report      what was written since the last report: halts of the main loop with the place in the code, and frame times
"""
import glob, json, os, sys, threading, time, traceback
DIR = "/run/ashref-probe"


def watch(name: str) -> None:
    import gi
    from gi.repository import GLib
    main, out = threading.main_thread().ident, open(f"{DIR}/{name}-{os.getpid()}.log", "a", buffering=1)
    LIMIT, state, clocks = 0.022, {"back": 0.0}, {}

    def frames(clock):
        now = time.monotonic()
        last, clocks[clock] = clocks.get(clock, 0), now
        if now - last < 0.25:
            out.write(json.dumps({"frame": round((now - last) * 1000, 1), "at": now}) + "\n")

    def windows():
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        for w in Gtk.Window.list_toplevels():
            c = w.get_frame_clock() if w.get_realized() else None
            if c is not None and c not in clocks:
                clocks[c] = 0
                c.connect("after-paint", frames)
        return True
    GLib.timeout_add(500, windows)

    def orders():
        """DIR/NAME.py is run once in the program itself, to look at something there."""
        p = f"{DIR}/{name}.py"
        if os.path.exists(p):
            code = open(p).read()
            os.remove(p)
            try:
                exec(compile(code, p, "exec"), {"out": lambda *a: out.write("# " + " ".join(map(str, a)) + "\n")})
            except Exception:
                out.write("# " + traceback.format_exc().replace("\n", "\n# ") + "\n")
        return True
    GLib.timeout_add(300, orders)

    def ping():
        state["back"] = time.monotonic()
        return False
    while True:
        time.sleep(0.004)
        asked, stack = time.monotonic(), None
        GLib.idle_add(ping, priority=GLib.PRIORITY_HIGH)
        while state["back"] < asked:
            time.sleep(0.003)
            if stack is None and time.monotonic() - asked > LIMIT * 0.6:
                f = sys._current_frames().get(main)
                stack = [f"{s.filename.rsplit('/', 1)[-1]}:{s.lineno} {s.name}" for s in traceback.extract_stack(f)][-7:]
        took = state["back"] - asked
        if took > LIMIT:
            out.write(json.dumps({"halt": round(took * 1000), "at": asked, "stack": stack or []}) + "\n")


def report() -> None:
    for path in sorted(glob.glob(f"{DIR}/*.log")):
        text = open(path).readlines()
        lines = [json.loads(x) for x in text if x.startswith("{") and x.endswith("}\n")]
        print("".join(x for x in text if x.startswith("#")), end="")
        open(path, "w").close()
        if not lines:
            continue
        f, halts = sorted(x["frame"] for x in lines if "frame" in x), sorted((x for x in lines if "halt" in x), key=lambda x: -x["halt"])
        at = lambda p: f[min(len(f) - 1, int(len(f) * p))] if f else 0
        print(f"{path.rsplit('/', 1)[-1]}: {len(f)} frames, half within {at(.5)} ms, 95% {at(.95)} ms, worst {at(1)} ms; {len(halts)} halts, {sum(h['halt'] for h in halts)} ms")
        for h in halts[:int(os.environ.get("TOP", "5"))]:
            print("   ", h["halt"], "ms", " < ".join(reversed(h["stack"][-5:])))


if __name__ == "__main__":
    if sys.argv[1:] == ["install"]:
        os.makedirs(DIR, exist_ok=True)
        os.chmod(DIR, 0o1777)
        here = "/usr/lib/python3/dist-packages"
        open(f"{here}/ashref_stalls.py", "w").write(open(__file__).read())
        open(f"{here}/ashref_stalls.pth", "w").write("import os, sys; os.path.isdir('/run/ashref-probe') and any('ashref.' in a for a in sys.orig_argv) and __import__('ashref_stalls').begin()\n")
    else:
        report()


def begin() -> None:
    a = next((x for x in sys.orig_argv if x.startswith("ashref.")), "")
    if a.startswith(("ashref.shell.main", "ashref.apps.", "ashref.settings")):
        threading.Thread(target=lambda: (time.sleep(1.5), watch(a.removeprefix("ashref."))), daemon=True).start()
