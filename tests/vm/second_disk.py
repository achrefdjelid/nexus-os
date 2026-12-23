#!/usr/bin/env python3
"""Install Ashref OS on an external USB drive in a computer whose internal drive already holds a system.

    tests/vm/second_disk.py [--internal DRIVE.qcow2]

This is how somebody tries Ashref OS on a computer they need: the internal drive must come out of it bit for bit as it
was, the external drive must start in this computer and in another one, and without it the computer must start its old
system. The internal drive is a copy of an installed system (by default the one that `install.py --firmware secureboot`
left behind), attached as NVMe; the external one is an empty USB drive. Secure Boot is on.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from install import Run  # noqa: E402
from vm import VM, VMError, WORK  # noqa: E402

DRIVES, SECOND = (740, 87), (740, 119)      # the list of drives on the Partitions page, and its second entry


class SecondDisk(Run):
    def __init__(self, base: Path):
        super().__init__(argparse.Namespace(firmware="secureboot", encrypt=False, autologin=False, from_icon=False, fresh_nvram=False))
        self.name, self.base = "second-disk", base
        self.vm = VM(self.name)
        self.disk, self.internal = WORK / "vm/second-disk-usb.qcow2", WORK / "vm/second-disk-internal.qcow2"
        self.internal.unlink(missing_ok=True)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", str(base.resolve()), "-F", "qcow2", str(self.internal)], check=True)

    def start(self, iso: Path | None, internal: bool = True, usb: bool = True) -> None:
        extra = []
        if internal:
            extra += ["-drive", f"file={self.internal},if=none,id=in0,format=qcow2", "-device", "nvme,drive=in0,serial=INTERNAL"]
        if usb:
            extra += ["-drive", f"file={self.disk},if=none,id=usb0,format=qcow2", "-device", "usb-storage,drive=usb0,removable=on"]
        self.vm.start(iso, None, uefi=True, secure_boot=True, extra=tuple(extra))

    def choose_drive(self) -> None:
        self.before = self.sh("sfdisk --dump /dev/nvme0n1")
        self.shot("drives-first")
        self.vm.click(*DRIVES)
        time.sleep(1)
        self.vm.click(*SECOND)
        time.sleep(2.5)
        self.shot("drives-chosen")

    def untouched(self, when: str) -> None:
        r = subprocess.run(["qemu-img", "compare", str(self.internal), str(self.base)], capture_output=True, text=True)
        self.check(f"the internal drive is bit for bit what it was {when}", r.returncode == 0, r.stdout + r.stderr)

    def root(self) -> str:
        """The drive the running system was started from."""
        return self.sh("lsblk -no PKNAME $(findmnt -no SOURCE /)").strip()

    def off(self) -> None:
        self.vm.sh("systemd-run --on-active=1 --timer-property=AccuracySec=100ms systemctl poweroff")
        self.vm.until(lambda: not self.vm.running(), 90, 1, "the system to power off")

    def steps(self) -> None:
        self.install()
        if self.failed:
            return
        self.untouched("after the installation")
        self.start(None)
        self.vm.wait(180)
        self.check("with both drives the computer starts Ashref OS from the USB drive", self.root() == "sda", self.sh("lsblk"))
        self.check("its start-up files are on the USB drive too", self.sh("lsblk -no PKNAME $(findmnt -no SOURCE /boot/efi) $(findmnt -no SOURCE /boot) | sort -u") == "sda",
                   self.sh("findmnt /boot; findmnt /boot/efi"))
        self.vm.until(self.greeter, 60, 1, "the login screen")
        self.check("the login screen appears", True)
        self.check("no failed services", self.sh("systemctl --failed --no-legend | wc -l") == "0", self.sh("systemctl --failed --no-legend"))
        self.check("nothing of the internal drive is mounted", self.sh("findmnt -rno SOURCE | grep -c nvme") == "0", self.sh("findmnt -rn | grep nvme"))
        version = self.sh("cat /usr/share/ashref/VERSION")
        self.off()
        self.untouched("after using the new system")
        firmware = self.vm.dir / "efivars.fd"
        own = firmware.rename(self.vm.dir / "efivars-own.fd")      # this computer's settings; the next one is another computer
        self.start(None, internal=False)
        self.vm.wait(180)
        self.check("the USB drive also starts a computer that has never seen it", self.root() == "sda" and self.sh("cat /usr/share/ashref/VERSION") == version)
        self.off()
        own.replace(firmware)
        self.start(None, usb=False)
        self.vm.wait(180)
        self.check("without the USB drive the computer starts its old system", self.root() == "nvme0n1", self.sh("lsblk"))
        self.off()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--internal", type=Path, default=WORK / "vm/install-secureboot.qcow2")
    run = SecondDisk(p.parse_args().internal)
    try:
        run.steps()
    except VMError as e:
        try:
            run.shot("error")
        except (OSError, VMError):
            pass
        run.check(str(e), False)
    finally:
        run.vm.stop(force=True)
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
