"""Installer job: record where the boot loader belongs and install it.

The work itself is done by /usr/lib/ashref/refresh-bootloader inside the new system. The same script runs later
whenever a software update brings a new GRUB or Secure Boot shim, which is why the choice made here is written to
/etc/ashref/bootloader.conf instead of being passed along once.
"""
import os

import libcalamares


def pretty_name():
    return "Installing the boot loader."


def stable_name(device):
    """A /dev/disk/by-id name for the drive if it has one: /dev/sdX can change between starts."""
    folder = "/dev/disk/by-id"
    try:
        real = os.path.realpath(device)
        names = sorted(n for n in os.listdir(folder) if os.path.realpath(os.path.join(folder, n)) == real)
    except OSError:
        return device
    for prefix in ("nvme-eui.", "ata-", "nvme-", "scsi-", "virtio-", "usb-", "mmc-", ""):
        for n in names:
            if n.startswith(prefix) and not n.startswith("wwn-"):
                return os.path.join(folder, n)
    return device


def run():
    gs = libcalamares.globalstorage
    root = gs.value("rootMountPoint")
    if not root:
        return ("Configuration error", "No mount point for the new system was set.")
    lines = ["# Where the Ashref OS boot loader is installed. Written by the installer, read by /usr/lib/ashref/refresh-bootloader."]
    if gs.value("firmwareType") == "efi":
        lines += ["MODE=efi", "ESP='{}'".format(gs.value("efiSystemPartition") or "/boot/efi")]
    else:
        device = (gs.value("bootLoader") or {}).get("installPath")
        if not device:
            libcalamares.utils.warning("no boot loader location was chosen; leaving the drive's boot record alone")
            return None
        lines += ["MODE=bios", "DEVICE='{}'".format(stable_name(device))]
    os.makedirs(os.path.join(root, "etc/ashref"), mode=0o755, exist_ok=True)
    with open(os.path.join(root, "etc/ashref/bootloader.conf"), "w") as f:
        f.write("\n".join(lines) + "\n")
    libcalamares.utils.debug("bootloader.conf: " + "; ".join(lines[1:]))
    try:
        out = libcalamares.utils.target_env_process_output(["/usr/lib/ashref/refresh-bootloader", "--install"])
        libcalamares.utils.debug(str(out))
    except Exception as e:  # CalledProcessError carries the script's output
        detail = getattr(e, "output", None) or str(e)
        libcalamares.utils.warning("refresh-bootloader failed: {}".format(detail))
        return ("The boot loader could not be installed",
                "The system was copied, but it will not start on its own.\n\n{}".format(str(detail)[-1500:]))
    return None
