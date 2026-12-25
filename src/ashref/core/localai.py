"""The assistant's own language model: a small one that runs on this computer.

The engine is llama.cpp (MIT licence), part of the ashref-desktop package. The model itself is too large for that and is
fetched once, when the user asks for it, from a fixed address with a fixed checksum. The engine runs without access to
the network and to the home folder, answers on a socket only this user can open, and stops by itself when it is not needed.

A model this small writes well and explains well, but it knows few facts and invents the rest. So, if the user agrees,
questions of fact are looked up on Wikipedia first and the model answers from what is found there.
"""
from __future__ import annotations

import atexit
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import paths

log = logging.getLogger("ashref.localai")
ENGINE = Path("/usr/lib/ashref/llama")
FOLDER = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "ashref/models"
IDLE = 120                 # seconds without a question after which the engine gives its memory (up to 3 GB) back
AGENT = {"User-Agent": "AshrefOS-assistant/2.0"}


@dataclass(frozen=True)
class Model:
    ident: str
    title: str
    about: str
    address: str
    size: int
    sha256: str
    memory: int            # a computer with less memory than this (in bytes) is better off without it

    @property
    def path(self) -> Path:
        return FOLDER / self.address.rsplit("/", 1)[1]

    def ready(self) -> bool:
        try:
            return self.path.stat().st_size == self.size
        except OSError:
            return False


_HOST = "https://huggingface.co/unsloth"
MODELS = {m.ident: m for m in (
    Model("small", "Small", "Quick on most computers", f"{_HOST}/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf",
          1_280_835_840, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223", 3_500_000_000),
    Model("large", "Larger", "Better answers, about half as fast. For 8 GB of memory or more",
          f"{_HOST}/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf",
          2_740_937_888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4", 7_000_000_000))}


class LocalError(RuntimeError):
    pass


def available() -> bool:
    return (ENGINE / "llama-server").is_file()


def fits(model: Model) -> bool:
    return psutil.virtual_memory().total >= model.memory


def download(model: Model, progress, cancelled) -> None:
    """Fetch a model, going on where an earlier attempt stopped. `progress` gets the share that is done, 0 to 1."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    part = model.path.with_suffix(".part")
    have = part.stat().st_size if part.exists() else 0
    if have > model.size:
        part.unlink()
        have = 0
    if shutil.disk_usage(FOLDER).free < model.size - have + 1_000_000_000:
        raise LocalError(f"There isn't enough free space. It needs {(model.size - have) / 1e9 + 1:.1f} GB.")
    digest = hashlib.sha256()
    if have:
        with open(part, "rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
                if cancelled():
                    return
    failures = 0
    while have < model.size:
        try:
            request = urllib.request.Request(model.address, headers={**AGENT, "Range": f"bytes={have}-"})
            with urllib.request.urlopen(request, timeout=30) as r, open(part, "ab") as f:
                if have and r.status != 206:
                    raise LocalError("The server can't continue the download. Try again later.")
                while chunk := r.read(1 << 18):
                    if cancelled():
                        return
                    f.write(chunk)
                    digest.update(chunk)
                    have += len(chunk)
                    failures = 0
                    progress(min(1.0, have / model.size))
                    if have > model.size:
                        break
        except OSError as e:
            failures += 1
            log.info("download interrupted: %s", e)
            if failures > 5:
                raise LocalError("The download stopped. What has arrived is kept: start it again to go on.") from e
            for _ in range(10 * failures):
                if cancelled():
                    return
                time.sleep(0.3)
    if digest.hexdigest() != model.sha256:
        part.unlink(missing_ok=True)
        raise LocalError("The file that arrived isn't the expected one, so it was thrown away. Try again.")
    os.replace(part, model.path)


def remove(model: Model) -> None:
    for p in (model.path, model.path.with_suffix(".part")):
        p.unlink(missing_ok=True)


# -- the engine ------------------------------------------------------------------------------------------------
class _Local(http.client.HTTPConnection):
    """HTTP over a socket file."""

    def __init__(self, path: Path, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self.file = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.file)


class Engine:
    """One llama-server process, started when it is needed and stopped when it has been idle for a while."""

    def __init__(self):
        self.lock = threading.RLock()
        self.process: subprocess.Popen | None = None
        self.model: Model | None = None
        self.used = 0.0
        self.busy = 0
        self.folder = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "ashref-ai"

    def command(self, model: Model) -> list[str]:
        cores = max(1, min(8, (psutil.cpu_count(logical=False) or 2)))
        # The sandbox must end with its parent, and "parent" means the thread that started it: a small shell stands in
        # between, because the desktop starts the engine from a thread that is gone a moment later.
        return ["sh", "-c", '"$@" & p=$!; trap "kill $p" TERM INT; wait $p', "engine", "nice", "-n", "5",
                "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                "--symlink", "usr/bin", "/bin", "--proc", "/proc", "--dev", "/dev", "--ro-bind", "/sys/devices/system/cpu", "/sys/devices/system/cpu", "--tmpfs", "/tmp",
                "--ro-bind", str(ENGINE), "/engine", "--ro-bind", str(model.path), "/model.gguf", "--bind", str(self.folder), "/run/ai",
                "--clearenv", "--setenv", "LD_LIBRARY_PATH", "/engine", "--chdir", "/engine",
                "/engine/llama-server", "--model", "/model.gguf", "--host", "/run/ai/engine.sock", "--ctx-size", "8192", "--parallel", "1",
                "--threads", str(cores), "--no-webui", "--reasoning-budget", "0"]

    def start(self, model: Model, cancelled=lambda: False) -> None:
        with self.lock:
            if self.process and self.process.poll() is None and self.model is model:
                return
            self.stop()
            if not available():
                raise LocalError("The assistant's engine is missing. Repair the system under Settings › Updates.")
            if not model.ready():
                raise LocalError("The assistant's model hasn't been downloaded yet.")
            self.folder.mkdir(mode=0o700, exist_ok=True)
            sock = self.folder / "engine.sock"
            sock.unlink(missing_ok=True)
            with open(self.folder / "engine.log", "wb") as out:
                self.process = subprocess.Popen(self.command(model), stdout=out, stderr=out, stdin=subprocess.DEVNULL)
            self.model, self.used = model, time.monotonic()
            end = time.monotonic() + 120
            while time.monotonic() < end:
                if cancelled():
                    self.stop()
                    raise LocalError("Stopped.")
                if self.process.poll() is not None:
                    tail = (self.folder / "engine.log").read_text(errors="replace")[-400:]
                    log.error("the engine ended: %s", tail)
                    raise LocalError("The assistant's engine couldn't start. This computer may have too little free memory.")
                try:
                    c = _Local(sock, 2)
                    c.request("GET", "/health")
                    if c.getresponse().status == 200:
                        threading.Thread(target=self._watch, args=(self.process,), daemon=True).start()
                        return
                except OSError:
                    pass
                time.sleep(0.15)
            self.stop()
            raise LocalError("The assistant's engine took too long to start.")

    def _watch(self, process: subprocess.Popen) -> None:
        while process.poll() is None:
            time.sleep(5)
            with self.lock:
                if self.process is process and not self.busy and time.monotonic() - self.used > IDLE:
                    self.stop()

    def stop(self) -> None:
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process = self.model = None

    def chat(self, messages: list[dict], on_text, cancelled, limit: int = 900) -> str:
        """Ask, and hand over the answer piece by piece. Returns the whole of it."""
        body = json.dumps({"messages": messages, "stream": True, "max_tokens": limit, "temperature": 0.4, "top_p": 0.9, "repeat_penalty": 1.05,
                           "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}})
        c = _Local(self.folder / "engine.sock", 180)
        parts = []
        self.busy += 1
        try:
            c.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
            r = c.getresponse()
            if r.status != 200:
                log.error("engine: %s %s", r.status, r.read(400))
                raise LocalError("The model couldn't answer this. Try a shorter question, or start a new conversation.")
            for line in r:
                if cancelled():
                    raise LocalError("Stopped.")
                if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                    continue
                piece = (json.loads(line[6:]).get("choices") or [{}])[0].get("delta", {}).get("content") or ""
                if piece:
                    parts.append(piece)
                    on_text(piece)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise LocalError("The assistant's engine stopped while it was answering.") from e
        finally:
            c.close()                       # the engine notices and stops writing
            self.busy -= 1
            self.used = time.monotonic()
        return "".join(parts)


ENGINE_PROCESS = Engine()
atexit.register(ENGINE_PROCESS.stop)

# -- looking things up -------------------------------------------------------------------------------------------
_ASK = re.compile(r"\?|؟|^(?:who|what|when|where|why|which|how (?:many|much|old|tall|far|big|long)|is|are|was|did|tell me about|explain|define"
                  r"|qui|que|quoi|quel|quelle|quels|quelles|quand|où|pourquoi|combien|c'est quoi|qu'est|parle|explique"
                  r"|من|ما|ماهي|ماهو|متى|اين|أين|كم|لماذا|هل|شكون|واش|وقتاش|وين|علاش|شحال|احكيلي|حدثني|عرف|اشرح)\b", re.I)
_MAKE = re.compile(r"\b(?:write|draft|translate|rewrite|summari[sz]e|code|program|script|function|poem|story|email|letter|fix|correct"
                   r"|écris|ecris|rédige|traduis|traduire|résume|corrige|programme|poème|lettre"
                   r"|اكتب|اكتبلي|كتبلي|ترجم|ترجملي|لخص|لخصلي|صحح|صححلي|برنامج|كود|قصيدة|قصة|رسالة)\b", re.I)
_SMALL = set("""a an the is are was were be do does did of in on at to for and or with about from by as it its this that these those i you he she we they my your me us can could would please
who whom whose what when where why which how many much old tall far big long tell explain define mean means meaning difference between
le la les l un une des de du d et ou en au aux est sont était c ce cette qui que quoi quel quelle quels quelles quand où pourquoi combien comment moi parle explique sur pour dans par qu y a t il elle
من ما ماهي ماهو هي هو متى اين أين كم لماذا هل كيف كيفاش شكون واش وقتاش وين علاش شحال احكيلي حدثني عرف اشرح لي في على عن الى إلى و او أو ان أن هذا هذه تاع نتاع متاع حق اللي لي راه راهو راهي كاين بين عدد""".split())


def language(text: str) -> str:
    if re.search(r"[\u0600-\u06ff]", text):
        return "ar"
    words = set(re.findall(r"[a-zà-ÿ]+", text.casefold()))
    french = {"le", "la", "les", "des", "une", "est", "que", "qui", "quoi", "quel", "quelle", "pourquoi", "combien", "comment", "où", "quand", "c", "dans", "du", "et"}
    return "fr" if len(words & french) >= 2 or re.search(r"[éèêçàùœ]", text.casefold()) else "en"


def wants_facts(text: str) -> bool:
    """A question whose answer stands in an encyclopedia, as far as its wording tells. Writing tasks and small talk are not."""
    if re.match(r"\s*(?:واش راك|واش راكم|كيراك|كيف حالك|لاباس|ça va|comment (?:ça va|vas)|how are you|what'?s up|hello|hi|hey|salut|bonjour|سلام|السلام|صباح|مساء)", text, re.I):
        return False
    return len(text) < 300 and bool(_ASK.search(text.strip())) and not _MAKE.search(text) and len(keywords(text)) >= 1 and not re.search(
        r"\b(?:you|your|yourself|my|toi|tu|mon|ma|mes|انت|أنت|نتا|نتي|حاسوبي|جهازي)\b", text, re.I)


def keywords(text: str) -> str:
    """What is sent to Wikipedia: the words that carry the subject, nothing else of the message."""
    kept = []
    for w in (w.strip("'’.-") for w in re.findall(r"[\w'’.+#-]+", text)):
        low = w.casefold()
        if low and low not in _SMALL and not (low[0] in "وف" and low[1:] in _SMALL):
            w = re.sub(r"^(?:qu|[ldcjnstm])['’]", "", w, flags=re.I)
            kept.append(re.sub(r"^([\u0621-\u064a]{4,})(?:ها|هم|هما)$", r"\1", w))      # "its provinces": the encyclopedia says "provinces"
    return " ".join(kept)[:120]


def _bare(text: str) -> str:
    """Comparable text: no vowel marks, one form of each letter, no Arabic article."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return re.sub(r"\bو?ال", "", text.replace("ة", "ه").replace("ى", "ي"))


def fits_question(words: str, title: str, text: str) -> bool:
    """Whether an article is about what was asked: most of the words of the question appear in how it begins."""
    asked = [w for w in _bare(words).split() if len(w) > 1]
    there = _bare(title + " " + text)
    return bool(asked) and sum(w[:max(4, len(w) - 2)] in there for w in asked) * 2 > len(asked)


def look_up(text: str, timeout: float = 6) -> list[tuple[str, str, str]]:
    """(title, beginning of the article, address) of the two articles that fit best. Empty when nothing is found or offline."""
    lang = language(text)
    query = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrsearch": keywords(text), "gsrlimit": 3, "prop": "extracts|info",
                                    "inprop": "url", "exintro": 1, "explaintext": 1, "exlimit": 3, "redirects": 1})
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{query}", headers=AGENT), timeout=timeout) as r:
            pages = json.load(r).get("query", {}).get("pages", {}).values()
    except (OSError, ValueError, AttributeError) as e:
        log.info("Wikipedia: %s", e)
        return []
    found = [(p["title"], " ".join(p["extract"].split())[:900], p["fullurl"]) for p in sorted(pages, key=lambda p: p.get("index", 9)) if p.get("extract")]
    return [f for f in found if fits_question(keywords(text), f[0], f[1])][:2]
