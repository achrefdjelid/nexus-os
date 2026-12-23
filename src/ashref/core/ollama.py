"""The optional offline assistant: Ollama, installed for one user, with a model that suits the computer.

Nothing of it is there until the user turns it on. Then the engine comes from its makers' release page (a fixed version with a fixed
checksum) and the model from their library. Both live in the user's home folder; no administrator is involved. The engine runs in a
container that shows it neither the user's files nor anything else it doesn't need, and answers only on this computer. After the
download it works without a network. Taking it away removes every file of it."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import paths, sets

log = logging.getLogger("ashref.ollama")
VERSION = "0.40.25"
ADDRESS = f"https://github.com/ollama/ollama/releases/download/v{VERSION}/ollama-linux-amd64.tar.zst"
SIZE, SHA256 = 1_756_992_961, "48dae470e2cf4a5d42d36dcf8a9364facef4bd277bf2a7a5e7518a9991d4ef99"
HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "ashref/ollama"
STATE = paths.STATE / "ollama.json"
UNIT, JOB = "ashref-ollama.service", "ashref-ollama-get.service"
URL = "http://127.0.0.1:11434"
GB = 1_000_000_000
AGENT = {"User-Agent": "AshrefOS-assistant/4.3"}


@dataclass(frozen=True)
class Model:
    name: str
    title: str
    about: str
    size: int                # to download, in bytes
    memory: int              # of the whole computer, in GB, from which on it is a good choice


MODELS = [
    Model("qwen3:1.7b", "Small · 1.7B", "Quick, for short questions and simple commands", 1_359_293_444, 8),
    Model("llama3.2:3b", "Medium · 3B", "Better answers, still quick on most computers", 2_019_393_189, 8),
    Model("qwen3:8b", "Large · 8B", "The best answers of the three. Slow without a strong graphics card", 5_225_388_164, 16),
]


def model(name: str) -> Model | None:
    return next((m for m in MODELS if m.name == name), None)


# ------------------------------------------------------------------------------------------- what suits this computer
def graphics() -> dict:
    """{"name", "memory" in GB, "used": whether Ollama can calculate on it now}. Memory is only known with NVIDIA's own driver."""
    from . import system
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout.strip():
            name, _, mib = out.stdout.strip().splitlines()[0].rpartition(",")
            return {"name": name.strip(), "memory": round(int(mib) / 1024), "used": True}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"name": (system.gpu_names() or [""])[0], "memory": 0, "used": False}


def advice(memory: int, gpu: dict) -> dict:
    """What to tell the user about a computer with so much memory (bytes): {"level": no | small | full, "title", "text", "model"}.

    A computer sold with 8 GB reports a little less, because the firmware and the graphics keep some; 7 and 14.5 stand for 8 and 16."""
    have = memory / 1024 ** 3
    if have < 7:
        return {"level": "no", "title": "Not recommended on this computer", "model": MODELS[0].name,
                "text": f"It has {have:.1f} GB of memory; a language model needs 8 GB. It would be very slow, and other programs could be closed for lack of memory."}
    if have < 14.5:
        return {"level": "small", "title": "A small model suits this computer", "model": MODELS[1].name,
                "text": f"With {have:.0f} GB of memory, models of 1 to 3 billion parameters run well."}
    text = f"With {have:.0f} GB of memory, a model of 7 to 8 billion parameters fits."
    if not (gpu.get("used") and gpu.get("memory", 0) >= 6):
        text += " Without a graphics card it can use, answers come slowly; the medium model is quicker."
    return {"level": "full", "title": "This computer can run the large model", "model": MODELS[2].name, "text": text}


def here() -> dict:
    gpu = graphics()
    return advice(psutil.virtual_memory().total, gpu) | {"gpu": gpu, "memory": psutil.virtual_memory().total}


# ----------------------------------------------------------------------------------------------------- what is there
def engine() -> Path:
    return HOME / "engine/bin/ollama"


def installed() -> bool:
    return engine().is_file()


def answers(url: str = URL, timeout: float = 2) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/version", timeout=timeout) as r:
            return "version" in json.load(r)
    except (OSError, ValueError):
        return False


def on_disk() -> list[str]:
    """The models of our list that are complete on the drive; the engine need not run for this."""
    at = HOME / "models/manifests/registry.ollama.ai/library"
    return [m.name for m in MODELS if (at / m.name.replace(":", "/")).is_file()]


def models(url: str = URL) -> list[dict]:
    with urllib.request.urlopen(f"{url}/api/tags", timeout=5) as r:
        return [{"name": m["name"], "size": m.get("size", 0)} for m in json.load(r)["models"]]


def state() -> dict:
    try:
        found = json.loads(STATE.read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def busy() -> bool:
    now = state()
    return now.get("phase") in ("download", "unpack", "model") and time.time() - now.get("time", 0) < 90


def needed(name: str) -> int:
    """Bytes still to download for this model, the engine included."""
    m = model(name)
    return (0 if installed() else SIZE) + (m.size if m else 0)


# ------------------------------------------------------------------------------------------------------- on and off
def _ctl(*args: str) -> bool:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, timeout=60).returncode == 0


def start(name: str) -> None:
    """Fetch what is missing for this model and turn it on; goes on when the window is closed."""
    if busy():
        return
    _tell(phase="download", share=0.0, model=name, error="", done=0, total=needed(name))
    _ctl("reset-failed", JOB)
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={JOB}", "-E", "PYTHONPATH=" + os.environ.get("PYTHONPATH", "/usr/lib/ashref"),
                    "python3", "-m", "ashref.core.ollama", "get", name], check=True, capture_output=True, timeout=30)


def cancel() -> None:
    _ctl("stop", JOB)
    _tell(phase="stopped", error="")


def switch(on: bool) -> None:
    """Turned off, the files stay and nothing of it runs."""
    if not _ctl(*(("enable", "--now") if on else ("disable", "--now")), UNIT):
        raise RuntimeError("The assistant's engine didn't start." if on else "The assistant's engine didn't stop.")
    for _ in range(60 if on else 0):
        if answers():
            return
        time.sleep(0.25)
    if on:
        raise RuntimeError("The assistant's engine started, but doesn't answer.")


def running() -> bool:
    return _ctl("is-active", "--quiet", UNIT)


def remove() -> None:
    """Take away the engine, its models and what was half downloaded."""
    _ctl("stop", JOB)
    _ctl("disable", "--now", UNIT)
    shutil.rmtree(HOME, ignore_errors=True)
    STATE.unlink(missing_ok=True)


def drop(name: str, url: str = URL) -> None:
    request = urllib.request.Request(f"{url}/api/delete", json.dumps({"model": name}).encode(), {"Content-Type": "application/json"}, method="DELETE")
    urllib.request.urlopen(request, timeout=30).close()


def space() -> int:
    return sum(f.lstat().st_size for f in HOME.rglob("*") if f.is_file() and not f.is_symlink()) if HOME.is_dir() else 0


# --------------------------------------------------------------------------------------------------- the job itself
class Problem(Exception):
    """In words for the user."""


def _tell(**news) -> None:
    now = state() | news | {"time": time.time()}
    paths.ensure(STATE.parent)
    paths.atomic_write(STATE, json.dumps(now), 0o600)


def fetch(address: str, target: Path, size: int, sha256: str, tell) -> None:
    """Download a file, going on where an earlier attempt stopped, and accept it only with the right checksum."""
    part = target.with_suffix(".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    digest, failures = hashlib.sha256(), 0
    if have:
        with open(part, "rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
    while have < size:
        try:
            with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT | {"Range": f"bytes={have}-"}), timeout=30) as r, open(part, "ab") as f:
                if have and r.status != 206:
                    raise Problem("The server can't continue the download. Try again later.")
                while chunk := r.read(1 << 18):
                    f.write(chunk)
                    digest.update(chunk)
                    have += len(chunk)
                    failures = 0
                    tell(have)
                    if have > size:
                        break
        except OSError as e:
            failures += 1
            log.info("download interrupted: %s", e)
            if failures > 5:
                raise Problem("The download stopped. What has arrived is kept: start it again to go on.") from e
            time.sleep(2 * failures)
    if digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise Problem("The file that arrived isn't the expected one, so it was thrown away. Try again.")
    os.replace(part, target)


def unpack(archive: Path, card: bool) -> None:
    """Put the engine in place. The parts for NVIDIA cards are by far the largest; a computer without such a card goes without them."""
    fresh = HOME / "engine.new"
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    leave = [] if card else ["--wildcards", "--exclude=*/cuda_*", "--exclude=*/mlx_*"]
    p = subprocess.run(["tar", "--zstd", "-xf", str(archive), "-C", str(fresh), "--no-same-owner", *leave], capture_output=True, text=True)
    if p.returncode or not (fresh / "bin/ollama").is_file():
        shutil.rmtree(fresh, ignore_errors=True)
        raise Problem("The engine could not be unpacked. Is there enough free space?")
    shutil.rmtree(HOME / "engine", ignore_errors=True)
    fresh.rename(HOME / "engine")
    archive.unlink()


def pull(name: str, tell, url: str = URL) -> None:
    """Ask the engine to fetch a model; it checks every part of it against its checksum."""
    request = urllib.request.Request(f"{url}/api/pull", json.dumps({"model": name, "stream": True}).encode(), {"Content-Type": "application/json"})
    parts: dict[str, int] = {}
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=120) as r:
                for line in r:
                    news = json.loads(line)
                    if "error" in news:
                        raise Problem(f"The model could not be fetched: {news['error']}")
                    if news.get("digest") and "completed" in news:
                        parts[news["digest"]] = news["completed"]
                        tell(sum(parts.values()))
                    if news.get("status") == "success":
                        return
        except (OSError, ValueError) as e:
            log.info("fetching the model was interrupted: %s", e)
            time.sleep(2 * (attempt + 1))
    raise Problem("The download stopped. What has arrived is kept: start it again to go on.")


def get(name: str) -> None:
    m = model(name)
    if m is None:
        raise Problem("There is no such model.")
    total, before, last = needed(name), 0, [0.0]
    HOME.mkdir(parents=True, exist_ok=True)
    room = total + (3 * GB if not installed() else GB)
    if shutil.disk_usage(HOME).free < room:
        raise Problem(f"There isn't enough free space. It needs {room / GB:.0f} GB while it is set up.")

    def tell(phase):
        def step(have):
            if time.time() - last[0] > 0.4:
                last[0] = time.time()
                _tell(phase=phase, done=before + have, total=total, share=min(1.0, (before + have) / total))
        return step
    if not installed():
        archive = HOME / "engine.tar.zst"
        if not (archive.exists() and archive.stat().st_size == SIZE):
            fetch(ADDRESS, archive, SIZE, SHA256, tell("download"))
        before = SIZE
        _tell(phase="unpack", share=before / total, done=before)
        unpack(archive, sets.nvidia_card() is not None)
    switch(True)
    pull(name, tell("model"))
    from .config import Settings
    s = Settings()
    s.update({"ai.provider": "ollama", "ai.ollama_url": URL, "ai.ollama_model": name})


def main() -> int:
    if sys.argv[1:2] != ["get"] or len(sys.argv) != 3 or not re.fullmatch(r"[a-z0-9.:-]+", sys.argv[2]):
        print("usage: python3 -m ashref.core.ollama get MODEL", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO)
    try:
        get(sys.argv[2])
    except (Problem, RuntimeError, OSError) as e:
        log.error("%s", e)
        _tell(phase="failed", error=str(e) if isinstance(e, (Problem, RuntimeError)) else "Something unexpected went wrong. Details are in the journal.")
        return 1
    _tell(phase="done", share=1.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
