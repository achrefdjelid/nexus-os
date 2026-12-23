"""Programs that come from their makers' own signed archives, not from Debian: VS Code and Google Chrome.

Their archive is added when somebody installs the program in the Store, and goes when it is removed: a computer without them
never contacts it. The keys are part of the system (/usr/share/ashref/keys), and /etc/apt/preferences.d/ashref lets nothing but the
program itself come from there. File names are those the programs' own packages use, so that apt never sees an archive twice.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

MAKERS = {   # name in the catalogue -> package, maker, archive, file in sources.list.d, key
    "vscode": ("code", "Microsoft", "https://packages.microsoft.com/repos/code", "vscode.sources", "microsoft.gpg"),
    "chrome": ("google-chrome-stable", "Google", "https://dl.google.com/linux/chrome-stable/deb/", "google-chrome.sources", "google-chrome.gpg"),
}


def source(name: str) -> str:
    _pkg, maker, address, _file, key = MAKERS[name]
    return f"# {maker}'s own archive, added by the Store.\nTypes: deb\nURIs: {address}\nSuites: stable\nComponents: main\nArchitectures: amd64\nSigned-By: /usr/share/keyrings/{key}\n"


def switch(name: str, on: bool, root: Path = Path("/"), refresh: bool = True) -> None:
    """Add a maker's archive and read its list, or take it away again. As root."""
    if name not in MAKERS:
        raise ValueError("The Store doesn't know this maker.")
    _pkg, maker, _address, file, key = MAKERS[name]
    lists, ring = root / "etc/apt/sources.list.d" / file, root / "usr/share/keyrings" / key
    if not on:
        lists.unlink(missing_ok=True)
        return
    if not ring.is_file() or not ring.stat().st_size:
        ring.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / "usr/share/ashref/keys" / key, ring)
        ring.chmod(0o644)
    if not lists.is_file():
        lists.parent.mkdir(parents=True, exist_ok=True)
        tmp = lists.with_suffix(".tmp")
        tmp.write_text(source(name))
        tmp.chmod(0o644)
        tmp.rename(lists)
    if refresh:
        p = subprocess.run(["apt-get", "update", "-q", "-o", f"Dir::Etc::sourcelist={lists}", "-o", "Dir::Etc::sourceparts=-", "-o", "APT::Get::List-Cleanup=0", "-o", "DPkg::Lock::Timeout=120",
                            "-o", "APT::Update::Error-Mode=any"], capture_output=True, text=True, timeout=300, env={**os.environ, "LC_ALL": "C.UTF-8"})
        if p.returncode:
            lists.unlink(missing_ok=True)
            raise RuntimeError(f"{maker}'s archive can't be reached: " + (p.stderr.strip().splitlines() or ["no answer"])[-1])
