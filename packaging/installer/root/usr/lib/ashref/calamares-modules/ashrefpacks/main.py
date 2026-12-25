"""Installer job: leave the choice from the pages "Developer pack" and "Designer pack" to the new system.

The medium does not carry these programs. The new system fetches them after its first start, as soon as there is a network
(ashref-firstsets.timer, ashref.core.sets.first).
"""
import json
import os
import sys
from pathlib import Path

import libcalamares

sys.path.insert(0, "/usr/lib/ashref")
from ashref.core import sets  # noqa: E402


def pretty_name():
    return "Noting the programs you chose."


def run():
    gs = libcalamares.globalstorage
    root = gs.value("rootMountPoint")
    if not root:
        return ("Configuration error", "No mount point for the new system was set.")
    names = sets.chosen(gs.value("packageOperations") if gs.contains("packageOperations") else [])
    libcalamares.utils.debug("programs to fetch later: {}".format(", ".join(names) or "none"))
    if names:
        try:
            sets.write(Path(os.path.join(root, str(sets.FOLDER / sets.FIRST).lstrip("/"))), json.dumps({"names": names}))
        except OSError as e:
            # Not fatal: the same programs are one press away in Settings.
            libcalamares.utils.warning("the choice of programs was not kept: {}".format(e))
    return None
