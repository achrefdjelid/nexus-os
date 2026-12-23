"""Installer job: apply the "log in automatically" choice from the Users page to the new system.

The new system's login manager is greetd; ashref.core.autologin owns the format of its configuration, and the same
code backs the switch in Settings → Users, so the choice made here can be changed later.
"""
import os
import sys

import libcalamares

sys.path.insert(0, "/usr/lib/ashref")
from ashref.core import autologin  # noqa: E402


def pretty_name():
    return "Setting up the login screen."


def run():
    gs = libcalamares.globalstorage
    root = gs.value("rootMountPoint")
    if not root:
        return ("Configuration error", "No mount point for the new system was set.")
    user = (gs.value("autoLoginUser") or "") if gs.contains("autoLoginUser") else ""
    try:
        autologin.set_user(user, os.path.join(root, autologin.CONFIG.lstrip("/")))
    except (OSError, ValueError) as e:
        # Not fatal: the system is complete and simply shows the login screen.
        libcalamares.utils.warning("automatic login was not set up: {}".format(e))
        return None
    libcalamares.utils.debug("automatic login: {}".format(user or "off"))
    return None
