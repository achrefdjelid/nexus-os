"""Automatic login: the [initial_session] block of the login manager's configuration.

greetd starts that session once, when the computer starts, without showing the login screen. Signing out, locking the
screen and administrator prompts still ask for the password. The file is only ever rewritten by root: by the installer
for the choice made there, and by ashrefd for the switch in Settings.
"""
from __future__ import annotations

import os
import re
import tomllib

CONFIG = "/etc/greetd/config.toml"
SESSION = "/usr/bin/ashref-session"
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}")


def current(path: str = CONFIG) -> str:
    """The account that is logged in automatically, or "" when the login screen is always shown."""
    try:
        with open(path, "rb") as f:
            block = tomllib.load(f).get("initial_session")
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    user = block.get("user") if isinstance(block, dict) else None
    return user if isinstance(user, str) and USER.fullmatch(user) else ""


def set_user(user: str, path: str = CONFIG) -> None:
    """Log `user` in automatically from the next start; "" switches automatic login off."""
    if user and not USER.fullmatch(user):
        raise ValueError("That is not a valid account name.")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    kept, skipping = [], False
    for line in text.splitlines():
        if line.strip().startswith("["):
            skipping = line.strip() == "[initial_session]"
        if not skipping:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    if user:
        kept += ["", "[initial_session]", f'command = "{SESSION}"', f'user = "{user}"']
    new = "\n".join(kept) + "\n"
    tomllib.loads(new)  # never leave the login manager with a file it can't read
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
