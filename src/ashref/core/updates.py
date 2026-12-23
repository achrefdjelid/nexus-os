"""Where this system gets new versions of Ashref OS itself from, read out of APT's own configuration.

Debian's packages come from the Debian archive. The packages that make up Ashref OS (the desktop, its apps, the boot
theme) come from a separate, much smaller repository, the update channel. An image built without one has no channel:
its Ashref OS packages change only when someone installs newer ones by hand."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SOURCE = "etc/apt/sources.list.d/ashref.sources"
VERSION = "usr/share/ashref/VERSION"
PACKAGE = "ashref-desktop"
STATE = "var/lib/ashref"                                  # written by ashrefd and ashref-update, readable by everyone:
CHECKED, CHECK_ERROR, INSTALL_ERROR = "update-checked", "update-check-error", "update-install-error"
AUTOMATIC = "etc/apt/apt.conf.d/53ashref-automatic"       # exists when new versions install without asking
UNIT = "ashref-update.service"
PROGRESS = "update-progress"
DOWNLOAD = 0.6                                           # the part of the bar that downloading fills; installing fills the rest


def fingerprint(key: bytes) -> str:
    """The fingerprint of the first key in a binary OpenPGP keyring (version 4 keys, which is what GnuPG makes)."""
    if len(key) < 6 or not key[0] & 0x80:
        raise ValueError("not a binary OpenPGP key")
    if key[0] & 0x40:                                   # new packet format
        tag, first = key[0] & 0x3f, key[1]
        if first < 192:
            start, size = 2, first
        elif first < 224:
            start, size = 3, ((first - 192) << 8) + key[2] + 192
        elif first == 255:
            start, size = 6, int.from_bytes(key[2:6], "big")
        else:
            raise ValueError("partial packet lengths are not used for keys")
    else:                                               # old packet format
        tag, kind = (key[0] >> 2) & 0x0f, key[0] & 3
        if kind == 3:
            raise ValueError("a key packet needs a length")
        width = (1, 2, 4)[kind]
        start, size = 1 + width, int.from_bytes(key[1:1 + width], "big")
    body = key[start:start + size]
    if tag != 6 or len(body) != size or body[:1] != b"\x04":
        raise ValueError("the keyring does not start with a version 4 public key")
    return hashlib.sha1(b"\x99" + size.to_bytes(2, "big") + body).hexdigest().upper()


def channel(root: Path = Path("/")) -> dict | None:
    """The update channel: {'url', 'keyring', 'fingerprint', 'problem'}; None if this system has none."""
    try:
        text = (root / SOURCE).read_text()
    except OSError:
        return None
    fields = {}
    for line in text.splitlines():
        m = re.match(r"([A-Za-z-]+):\s*(.*)$", line)
        if m and not line.startswith("#"):
            fields.setdefault(m[1].lower(), m[2].strip())
    if not fields.get("uris") or fields.get("enabled", "yes").lower() == "no":
        return None
    found = {"url": fields["uris"].split()[0], "keyring": fields.get("signed-by", ""), "fingerprint": "", "problem": ""}
    if not found["keyring"].startswith("/"):
        found["problem"] = "The channel names no signing key, so its updates are refused."
        return found
    try:
        found["fingerprint"] = fingerprint((root / found["keyring"].lstrip("/")).read_bytes())
    except (OSError, ValueError) as e:
        found["problem"] = f"The signing key can't be read ({e}), so updates from the channel are refused."
    return found


def only_channel(message: str, root: Path = Path("/")) -> bool:
    """Whether everything APT complains about is this channel. Debian's lists are fresh then, and software can still be installed."""
    errors, url = re.findall(r"\bE: (.+)", message), (channel(root) or {}).get("url")
    return bool(url and errors) and all(url in e for e in errors)


def refresh(task, progress) -> None:
    """Fetch the package lists through PackageKit. The channel not answering is no reason to stop: it has its own check."""
    from gi.repository import GLib
    try:
        task.refresh_cache_sync(True, None, progress, None)
    except GLib.Error as e:
        if not only_channel(e.message):
            raise


def installed_version(root: Path = Path("/")) -> str:
    try:
        return (root / VERSION).read_text().strip()
    except OSError:
        return ""


def live(root: Path = Path("/")) -> bool:
    return (root / "run/live/medium").exists()


def _output(*argv: str) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=60, env=os.environ | {"LC_ALL": "C.UTF-8"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def candidate(policy: str) -> str:
    """The version that `apt-cache policy` would install over the present one, or "" if there is none."""
    found = dict(re.findall(r"^\s+(Installed|Candidate): (\S+)$", policy, re.M))
    new = found.get("Candidate", "(none)")
    return "" if new in ("(none)", found.get("Installed")) or found.get("Installed", "(none)") == "(none)" else new


def news(record: str) -> str:
    """What a version brings, from the Ashref-News field its publisher put into the (signed) package list."""
    m = re.search(r"^Ashref-News: *(.*(?:\n[ \t].*)*)", record, re.M)
    return " ".join(m[1].split())[:600] if m else ""


def _text(path: Path) -> str:
    try:
        return path.read_text("utf-8", "replace").strip()
    except OSError:
        return ""


def _time(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def status(root: Path = Path("/")) -> dict:
    """Everything the desktop shows about new versions of Ashref OS. Reads only what is on this computer: no network."""
    new = candidate(_output("apt-cache", "policy", PACKAGE))
    state = root / STATE
    return {"installed": installed_version(root), "available": new, "news": news(_output("apt-cache", "show", f"{PACKAGE}={new}")) if new else "",
            "installing": _output("systemctl", "is-active", UNIT).strip() in ("activating", "active"), "live": live(root),
            "checked": _time(state / CHECKED), "failed_at": _time(state / INSTALL_ERROR), "check_error": _text(state / CHECK_ERROR), "install_error": _text(state / INSTALL_ERROR),
            "automatic": (root / AUTOMATIC).exists(), "channel": channel(root) is not None}


def grouped(fpr: str) -> str:
    return " ".join(fpr[i:i + 4] for i in range(0, len(fpr), 4))


# -- how far an installation is
def measure(line: str) -> dict | None:
    """One line of APT's status channel ("dlstatus:1:42.5:text" or "pmstatus:package:80.0:text") as a place on one bar."""
    kind, _, rest = line.strip().partition(":")
    parts = rest.split(":", 2)
    if kind not in ("dlstatus", "pmstatus") or len(parts) < 3:
        return None
    try:
        part = min(100.0, max(0.0, float(parts[1])))
    except ValueError:
        return None
    if kind == "dlstatus":
        return {"stage": "download", "part": round(part, 1), "percent": round(part * DOWNLOAD, 1)}
    return {"stage": "install", "part": round(part, 1), "percent": round(100 * DOWNLOAD + part * (1 - DOWNLOAD), 1)}


def follow(lines, target: Path) -> None:
    """Keep a small file up to date with how far the installation is. It never goes back."""
    best = -1.0
    for line in lines:
        found = measure(line)
        if found and found["percent"] > best:
            best = found["percent"]
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(found))
            tmp.chmod(0o644)
            tmp.rename(target)


def progress(root: Path = Path("/")) -> dict | None:
    """{'stage': 'download' or 'install', 'part', 'percent'} while an installation reports, else None."""
    try:
        found = json.loads((root / STATE / PROGRESS).read_text())
        return found if isinstance(found.get("percent"), (int, float)) else None
    except (OSError, ValueError, AttributeError):
        return None


if __name__ == "__main__" and sys.argv[1:] == ["follow"]:
    follow(iter(sys.stdin.readline, ""), Path("/") / STATE / PROGRESS)
