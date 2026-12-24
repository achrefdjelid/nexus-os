"""Recording the screen. wf-recorder makes the film; this looks after it: sound of the computer and the microphone mixed, a note about
what is running for the bar, and a clean end. One recording at a time.

`python3 -m ashref.core.recording '{"output": …}'` is the caretaker. It runs on its own, so that neither closing the window nor a restart
of the desktop ends the film, and stops when it gets SIGINT (`stop()`).
"""
from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import paths

NOTE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "ashref-recording.json"
LAST = NOTE.with_name("ashref-recorded.json")
SOUNDS = {"none": "No sound", "computer": "Computer", "microphone": "Microphone", "both": "Both"}
MIX = "ashref_recording"
RATES = (30, 60, 120)
QUALITY = {"small": (28, 30), "good": (22, 24), "best": (16, 18)}          # what the processor and the graphics chip are told; less is better
SPARE = 300 * 1024 * 1024                        # stop before the drive is full
PATIENCE = 90                                    # seconds to finish the film. On a still screen wf-recorder ends with the next change, and a clock changes every minute


def state() -> dict | None:
    """What is being recorded: {"pid", "since", "file"}, or None."""
    try:
        found = json.loads(NOTE.read_text())
        line = Path(f"/proc/{int(found['pid'])}/cmdline").read_bytes()
        return found if b"ashref.core.recording" in line else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def stop() -> None:
    if now := state():
        os.kill(now["pid"], signal.SIGINT)


def length(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def rates(display: float) -> list[int]:
    """What a screen with that many pictures a second can be filmed with."""
    return [r for r in RATES if r <= 60 or r <= display + 1]


def chip() -> str:
    """The graphics chip that can make the film itself, so that the processor stays free; "" without one."""
    return next((str(p) for p in sorted(Path("/dev/dri").glob("renderD*")) if os.access(p, os.R_OK | os.W_OK)), "")


def even(area: str) -> str:
    """"x,y wxh" with an even width and height, which H.264 wants."""
    try:
        at, size = area.split()
        w, h = (max(2, int(v) // 2 * 2) for v in size.split("x"))
    except ValueError:
        return area
    return f"{at} {w}x{h}"


def command(asked: dict, target: Path, device: str, card: str = "") -> list[str]:
    """`asked`: {"output": connector or "", "area": "x,y wxh" or "", "sound", "rate", "quality"}; `card` makes the film when it is given."""
    rate = asked.get("rate") if asked.get("rate") in RATES else 30
    crf, qp = QUALITY.get(asked.get("quality"), QUALITY["good"])
    argv = ["wf-recorder", "-f", str(target), "-r", str(rate)]
    if card:                                         # the picture never leaves the graphics memory
        argv += ["-c", "h264_vaapi", "-d", card, "-p", f"qp={qp}"]
    else:
        argv += ["-c", "libx264", "-x", "yuv420p", "-p", f"preset={'superfast' if rate <= 60 else 'ultrafast'}", "-p", f"crf={crf}", "-F", "crop=trunc(iw/2)*2:trunc(ih/2)*2"]
    if asked.get("area"):
        argv += ["-g", even(asked["area"])]
    elif asked.get("output"):
        argv += ["-o", asked["output"]]
    if device:
        argv += [f"--audio={device}", "-C", "aac"]
    return argv


def _pactl(*args: str, wait: float = 10) -> str:
    return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=wait, check=True).stdout.strip()


def sound(kind: str) -> tuple[str, list[str]]:
    """(the source to record from, sound modules to unload afterwards)"""
    if kind not in ("computer", "microphone", "both"):
        return "", []
    speaker, microphone = _pactl("get-default-sink") + ".monitor", _pactl("get-default-source")
    if kind == "computer":
        return speaker, []
    if kind == "microphone":
        return microphone, []
    loaded = []
    try:
        loaded.append(_pactl("load-module", "module-null-sink", f"sink_name={MIX}", "sink_properties=device.description=Recording"))
        for source in (speaker, microphone):
            loaded.append(_pactl("load-module", "module-loopback", f"source={source}", f"sink={MIX}", "latency_msec=40"))
    except subprocess.SubprocessError:
        tidy(loaded)
        raise
    return f"{MIX}.monitor", loaded


def tidy(modules: list[str]) -> None:
    for m in reversed(modules):
        try:
            subprocess.run(["pactl", "unload-module", m], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass                                     # how the recording went is still to be told


def start(asked: dict) -> None:
    """Begin, in a process of its own."""
    if state():
        raise RuntimeError("The screen is being recorded already.")
    LAST.unlink(missing_ok=True)
    subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", sys.executable, "-m", "ashref.core.recording", json.dumps(asked)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(asked: dict) -> int:
    with open(NOTE.with_name("ashref-recording.lock"), "w") as gate:
        try:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:                      # another one records, or is about to: its notes are not touched
            return 1
        return record(asked)


def roll(asked: dict, target: Path, device: str, card: str) -> subprocess.Popen:
    film = subprocess.Popen(command(asked, target, device, card), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    os.set_blocking(film.stderr.fileno(), False)
    return film


def record(asked: dict) -> int:
    folder = Path(asked.get("folder") or Path.home() / "Videos")
    ended, modules, film, target, problem = [], [], None, folder / time.strftime("Recording %Y-%m-%d %H.%M.%S.mp4"), ""
    cut, speaker, moved, look = False, "", "", 0.0
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: ended.append(1))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        device, modules = sound(asked.get("sound", "none"))
        film = roll(asked, target, device, card := chip())
        said = b""
        begun = time.time()
        paths.atomic_write(NOTE, json.dumps({"pid": os.getpid(), "since": begun, "file": str(target)}))
        while not ended:
            if film.poll() is not None:
                if not card or time.time() - begun > 4:
                    break
                card, said = "", b""                                  # this graphics chip can't do it: the processor does
                target.unlink(missing_ok=True)
                film = roll(asked, target, device, card)
            time.sleep(0.2)
            said = (said + (film.stderr.read() or b""))[-3000:]        # read all the time, or the pipe fills up and the film stops
            space = os.statvfs(folder)
            if space.f_bavail * space.f_frsize < SPARE:
                problem = "The drive is nearly full, so the recording was ended."
                break
            if asked.get("sound") in ("computer", "both") and not moved and time.monotonic() > look:
                look = time.monotonic() + 5
                try:
                    now = _pactl("get-default-sink", wait=2)
                except (OSError, subprocess.SubprocessError):
                    continue
                speaker = speaker or now
                if now not in (speaker, MIX):
                    moved = "The sound went to another device on the way, so the sound of the computer is missing from there on."
        if film.poll() is None:
            film.send_signal(signal.SIGINT)
            waited = time.monotonic() + PATIENCE                      # it writes the index of the film
            while film.poll() is None and time.monotonic() < waited:
                film.stderr.read()
                time.sleep(0.1)
            if film.poll() is None:
                film.kill()
                cut = True
        elif not problem:
            said += film.stderr.read() or b""
            problem = (said.decode(errors="replace").strip().splitlines() or ["The recorder ended by itself."])[-1]
    except subprocess.SubprocessError:                # only sound() asks another program
        problem = "The sound can't be recorded: the sound service doesn't answer."
    except OSError as e:
        problem = str(e)
    finally:
        if film and film.poll() is None:
            film.kill()
            cut = True
        elif film and film.returncode < 0:           # it crashed, or something else ended it by force: the film has no index then either
            cut = True
        tidy(modules)
        good = target.exists() and target.stat().st_size > 1000
        if cut:
            problem = f"{problem} The recorder didn't finish{', so the film may not play' if good else ''}.".strip()
        if not good:
            target.unlink(missing_ok=True)
        paths.atomic_write(LAST, json.dumps({"file": str(target) if good else "", "problem": f"{problem} {moved}".strip(), "whole": not cut}))
        NOTE.unlink(missing_ok=True)
    return 0 if good and not cut else 1


if __name__ == "__main__":
    sys.exit(main(json.loads(sys.argv[1])))
