"""Where this system gets new versions of NEXUS OS itself from, read out of APT's own configuration.

Debian's packages come from the Debian archive. The packages that make up NEXUS (the desktop, its apps, the boot
theme) come from a separate, much smaller repository, the update channel. An image built without one has no channel:
its NEXUS packages change only when someone installs newer ones by hand."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

SOURCE = "etc/apt/sources.list.d/nexus.sources"
VERSION = "usr/share/nexus/VERSION"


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


def installed_version(root: Path = Path("/")) -> str:
    try:
        return (root / VERSION).read_text().strip()
    except OSError:
        return ""


def grouped(fpr: str) -> str:
    return " ".join(fpr[i:i + 4] for i in range(0, len(fpr), 4))
