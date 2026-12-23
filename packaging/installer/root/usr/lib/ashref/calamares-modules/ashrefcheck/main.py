"""Installer job, right after partitioning: stop when the chosen disk layout could not start.

An encrypted system is LUKS2 with Argon2id. The Linux kernel opens it; the GRUB boot loader cannot. So the kernel and
its start-up image must be readable without the passphrase: on a separate /boot partition that is not encrypted.
"Erase disk" always makes one. Manual partitioning can leave it out, and that system would stop at a GRUB prompt after
ten minutes of copying. The installer only publishes the final layout while it partitions, so this is the first moment
the check can run: the partitions marked for formatting are formatted by then, and nothing has been copied yet.
"""
import json

import libcalamares

SHOWN = ("fsName", "fs", "luksMapperName", "luksPassphrase")


def pretty_name():
    return "Checking the disk layout."


def mounted(partitions):
    return {p.get("mountPoint"): p for p in partitions or [] if isinstance(p, dict) and p.get("mountPoint")}


def encrypted(partition):
    return bool(partition.get("luksMapperName") or partition.get("luksPassphrase") or str(partition.get("fsName") or "").lower().startswith("luks"))


def facts(partitions):
    """What the log may say about the layout: never the passphrase itself."""
    return {where: {k: ("set" if k == "luksPassphrase" else str(p[k])) for k in SHOWN if p.get(k)} for where, p in mounted(partitions).items()}


def problem(partitions):
    """None if the layout can start, else (title, explanation). `partitions` is the installer's own list.

    Only a layout that is known to fail is refused; when the list is missing, the installer's own steps decide."""
    at = mounted(partitions)
    root, boot = at.get("/"), at.get("/boot")
    if root is None or not encrypted(root):
        return None
    rest = ("\n\nThe partitions you marked for formatting have been formatted; nothing has been installed and no other "
            "partition was changed. Start the installer again and ")
    if boot is None:
        return ("An encrypted system needs a separate /boot partition",
                "The system partition is encrypted and nothing is mounted at /boot. The boot loader cannot open the "
                "encrypted partition, so this computer would not start." + rest + "either choose \u201cErase disk\u201d "
                "with encryption, or add an unencrypted ext4 partition of 1 GiB mounted at /boot.")
    if encrypted(boot):
        return ("The /boot partition must not be encrypted",
                "The partition mounted at /boot is encrypted. The boot loader cannot open it, so this computer would "
                "not start." + rest + "leave the /boot partition unencrypted; everything else stays encrypted.")
    return None


def run():
    gs = libcalamares.globalstorage
    partitions = gs.value("partitions") if gs.contains("partitions") else []
    libcalamares.utils.debug("ashrefcheck: layout " + json.dumps(facts(partitions), sort_keys=True))
    found = problem(partitions)
    libcalamares.utils.debug("ashrefcheck: " + ("refused: " + found[0] if found else "the layout can start"))
    return found
