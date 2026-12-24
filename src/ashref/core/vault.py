"""The vault: passwords and API keys, encrypted in one file on this computer. Nothing of it is ever sent anywhere.

The file holds a random key of 256 bits, itself encrypted with a key made from the vault's password (scrypt), and the entries, encrypted
with that random key (AES-256-GCM, from the "cryptography" library). Without the password there is no way in, for nobody.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import os
import secrets
import string
import time
import uuid
from pathlib import Path

from . import paths

FILE = paths.DATA / "vault.json"
KDF = {"n": 2 ** 17, "r": 8, "p": 1}             # 128 MB of memory for every guess
SHORTEST = 8
KINDS = {"login": ("Password", ("title", "user", "secret", "site", "note")), "key": ("API key", ("title", "secret", "site", "note"))}
FIELDS = ("title", "user", "secret", "site", "note")
SIGNS = "!#$%&()*+,-./:;<=>?@[]^_{}~"


class Wrong(Exception):
    """The password does not fit."""


class Damaged(Exception):
    """The file is not a vault, or somebody has changed it."""


def _b(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _seal(key: bytes, plain: bytes, about: bytes) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return {"nonce": _b(nonce), "data": _b(AESGCM(key).encrypt(nonce, plain, about))}


def _open(key: bytes, box: dict, about: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key).decrypt(base64.b64decode(box["nonce"]), base64.b64decode(box["data"]), about)


def _stretch(password: str, kdf: dict) -> bytes:
    n, r, p = int(kdf["n"]), int(kdf["r"]), int(kdf["p"])
    if not (2 ** 14 <= n <= 2 ** 20 and 1 <= r <= 16 and 1 <= p <= 4):       # a file from elsewhere must not eat the memory
        raise Damaged("The vault asks for impossible settings.")
    return hashlib.scrypt(password.encode(), salt=base64.b64decode(kdf["salt"]), n=n, r=r, p=p, dklen=32, maxmem=256 * n * r * p)


def _about(kdf: dict, what: str) -> bytes:
    """What is not secret but must not be changed either: it goes into the seal."""
    return json.dumps(["ashref-vault", 1, what, kdf], sort_keys=True).encode()


class Vault:
    """An open vault. `entries` is a list of {"id", "kind", "title", "user", "secret", "site", "note", "changed"}."""

    def __init__(self, path: Path = FILE):
        self.path, self.key, self.head, self.entries = Path(path), b"", {}, []

    # -- the file
    def exists(self) -> bool:
        return self.path.exists()

    def _read(self) -> dict:
        try:
            found = json.loads(self.path.read_text())
            if found["ashref-vault"] != 1:
                raise Damaged("This vault was made by a newer version of Ashref OS.")
            return {k: found[k] for k in ("kdf", "key", "data")}
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Damaged("The file of the vault can't be read.") from e

    def create(self, password: str) -> None:
        if self.exists():
            raise FileExistsError(self.path)
        self._lock_with(password, os.urandom(32))
        self.entries = []
        self.save()

    def _lock_with(self, password: str, key: bytes) -> None:
        if len(password) < SHORTEST:
            raise ValueError(f"The password needs at least {SHORTEST} characters.")
        kdf = KDF | {"salt": _b(os.urandom(16))}
        self.key, self.head = key, {"kdf": kdf, "key": _seal(_stretch(password, kdf), key, _about(kdf, "key"))}

    def unlock(self, password: str) -> None:
        from cryptography.exceptions import InvalidTag
        found = self._read()
        try:
            key = _open(_stretch(password, found["kdf"]), found["key"], _about(found["kdf"], "key"))
        except InvalidTag:
            raise Wrong("That isn't the password of the vault.") from None
        except (ValueError, KeyError, TypeError) as e:
            raise Damaged("The file of the vault is damaged.") from e
        self._load(found, key)

    def unlock_with(self, key: bytes) -> None:
        """With the random key itself, kept by the session's key ring until the person signs out."""
        self._load(self._read(), key)

    def _load(self, found: dict, key: bytes) -> None:
        from cryptography.exceptions import InvalidTag
        try:
            entries = json.loads(_open(key, found["data"], _about(found["kdf"], "data")))
        except (InvalidTag, ValueError, KeyError, TypeError) as e:
            raise Damaged("The entries can't be opened: the file was changed or is damaged.") from e
        self.key, self.head, self.entries = key, {"kdf": found["kdf"], "key": found["key"]}, entries

    def lock(self) -> None:
        self.key, self.head, self.entries = b"", {}, []

    @property
    def is_open(self) -> bool:
        return bool(self.key)

    def save(self) -> None:
        if not self.key:
            raise Wrong("The vault is locked.")
        body = _seal(self.key, json.dumps(self.entries, ensure_ascii=False).encode(), _about(self.head["kdf"], "data"))
        paths.atomic_write(self.path, json.dumps({"ashref-vault": 1, **self.head, "data": body}))

    def change_password(self, old: str, new: str) -> None:
        self.change_lock(self.new_lock(old, new))

    def new_lock(self, old: str, new: str) -> tuple[bytes, dict]:
        """The slow half, fit for a thread: it changes nothing here and writes nothing. Checks the old password, and makes a new random
        key as well: an old copy of the file then says nothing about the new one."""
        Vault(self.path).unlock(old)
        other = Vault(self.path)
        other._lock_with(new, os.urandom(32))
        return other.key, other.head

    def change_lock(self, lock: tuple[bytes, dict]) -> None:
        """The quick half, where the entries are: a vault that was locked in the meantime stays as it is."""
        if not self.key:
            raise Wrong("The vault was locked in the meantime.")
        before = (self.key, self.head)
        self.key, self.head = lock
        try:
            self.save()
        except Exception:
            self.key, self.head = before
            raise

    # -- the entries
    def _keep(self, entries: list[dict]) -> None:
        """Save these; what can't be saved doesn't stay in the memory either."""
        before, self.entries = self.entries, entries
        try:
            self.save()
        except Exception:
            self.entries = before
            raise

    def put(self, entry: dict) -> dict:
        """Add or change one. Returns it as it was saved."""
        if entry.get("kind") not in KINDS:
            raise ValueError("kind")
        new = {"id": entry.get("id") or uuid.uuid4().hex, "kind": entry["kind"], "changed": int(time.time())} | {f: str(entry.get(f, "")) for f in FIELDS}
        if not new["title"].strip():
            raise ValueError("Give it a name.")
        self._keep([e for e in self.entries if e["id"] != new["id"]] + [new])
        return new

    def remove(self, ident: str) -> dict | None:
        gone = next((e for e in self.entries if e["id"] == ident), None)
        if gone:
            self._keep([e for e in self.entries if e["id"] != ident])
        return gone

    def find(self, text: str = "", kind: str = "") -> list[dict]:
        words = text.casefold().split()
        return sorted((e for e in self.entries if (not kind or e["kind"] == kind) and all(w in f"{e['title']} {e['user']} {e['site']}".casefold() for w in words)),
                      key=lambda e: e["title"].casefold())

    def weak(self) -> dict[str, str]:
        """{id: why} for the passwords that should be changed. API keys are made by their services."""
        seen, out = {}, {}
        for e in self.entries:
            if e["kind"] == "login" and e["secret"]:
                seen.setdefault(e["secret"], []).append(e["id"])
                if strength(e["secret"]) < 2:
                    out[e["id"]] = "Easy to guess"
        for same in seen.values():
            if len(same) > 1:
                out |= dict.fromkeys(same, f"Used {len(same)} times")
        return out

    def take_in(self, others: list[dict]) -> int:
        """Entries from elsewhere; those that are already here, letter for letter, are left out. Returns how many came."""
        have = {tuple(e[f] for f in ("kind", *FIELDS)) for e in self.entries}
        new = []
        for o in others:
            e = {"kind": o["kind"], **{f: str(o.get(f, "")) for f in FIELDS}}
            mark = tuple(e.values())
            if e["kind"] in KINDS and e["title"].strip() and mark not in have:
                have.add(mark)
                new.append({"id": uuid.uuid4().hex, "changed": int(o.get("changed") or time.time())} | e)
        if new:
            self._keep(self.entries + new)
        return len(new)


# ------------------------------------------------------------------------------------------------------------ helpers
# columns with nothing in them that anybody would miss
BOOKKEEPING = {"", "type", "favorite", "fav", "archived", "reprompt", "icon", "guid", "httprealm", "formactionorigin", "timecreated", "timelastused", "timepasswordchanged", "last modified", "created"}


def from_csv(text: str) -> list[dict]:
    """The list that Brave, Chrome, Edge, Firefox and most password managers write. Rows without a password (secure notes) come too, and
    columns that have no place here (the secret of a one-time code) go into the note: the file may be deleted afterwards."""
    rows = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    names = {(n or "").strip().lower(): n for n in rows.fieldnames or []}

    def column(*some):
        return next((names[n] for n in some if n in names), None)
    secret, user, site = column("password", "login_password"), column("username", "login_username", "user", "login"), column("url", "login_uri", "website", "uri")
    title, note = column("name", "title", "account"), column("note", "notes", "extra", "comments")
    if not secret:
        raise ValueError("There is no column “password” in this file.")
    others = [n for n in dict.fromkeys(rows.fieldnames) if n not in (secret, user, site, title, note) and (n or "").strip().lower() not in BOOKKEEPING]
    out = []
    for r in rows:
        def cell(c):
            return (r.get(c) or "").strip() if c else ""
        more = [f"{n.strip()}: {cell(n)}" for n in others if cell(n)] + [c.strip() for c in r.get(None) or [] if c.strip()]         # None: more cells than columns
        if r.get(secret) or more or any(cell(c) for c in (title, user, site, note)):
            place = cell(site)
            out.append({"kind": "login", "title": cell(title) or host(place) or cell(user) or "Without a name", "user": cell(user), "secret": r.get(secret) or "", "site": place, "note": "\n".join(filter(None, [cell(note), *more]))})
    return out


def host(address: str) -> str:
    return address.split("://", 1)[-1].split("/", 1)[0].split("@")[-1].removeprefix("www.")


def make(length: int = 20, signs: bool = True) -> str:
    """A random password with at least one of every kind of character."""
    kinds = [string.ascii_lowercase, string.ascii_uppercase, string.digits] + ([SIGNS] if signs else [])
    if not len(kinds) <= length <= 128:
        raise ValueError("length")
    while True:
        out = "".join(secrets.choice("".join(kinds)) for _ in range(length))
        if all(any(c in k for c in out) for k in kinds):
            return out


COMMON = ("password", "qwerty", "azerty", "letmein", "welcome", "admin", "iloveyou", "123456", "abc123", "111111", "000000")


def strength(password: str) -> int:
    """0 very weak, 1 weak, 2 fair, 3 good, 4 strong: a careful estimate from length and variety, no promise."""
    low = password.lower()
    if len(password) < 6 or low in COMMON:
        return 0
    pool = sum(n for n, has in ((26, str.islower), (26, str.isupper), (10, str.isdigit)) if any(has(c) for c in password)) + (30 if any(not c.isalnum() for c in password) else 0)
    different = len(set(password))
    steps = sum(abs(ord(a) - ord(b)) <= 1 for a, b in zip(password, password[1:]))          # aaaa, 1234
    length = min(len(password), different * 2) - steps * 0.8 - sum(len(c) - 1 for c in COMMON if c in low)
    bits = max(length, 1) * math.log2(max(pool, 2))
    return sum(bits >= limit for limit in (28, 45, 65, 90))


WORDS = ("Very weak", "Weak", "Fair", "Good", "Strong")
