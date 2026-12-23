#!/usr/bin/env python3
"""The other entries of the live medium's boot menu, each started the way a person would: arrow keys and Enter.

    tests/vm/medium.py [--firmware bios|uefi] [safe] [nodisplay] [broken] [toram] [check] [damaged]

    safe     "Ashref OS (safe graphics)": the desktop comes up without effects and apps draw with the processor
    nodisplay  started without any display driver ("nomodeset"): an explanation and a text console, not a black screen
    broken   the desktop's compositor, then the login screen's, fail at start: text fallbacks, no restart loop
    toram    "Load Ashref OS into memory": the system runs from memory and keeps working with the medium ejected
    check    "Check this medium for errors": an intact medium passes and the computer restarts
    damaged  the same entry on a copy of the image with one byte changed: the check stops the start

Without arguments all six run, one virtual machine at a time.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from vm import VM, VMError, WORK  # noqa: E402

SHOTS = WORK / "test-shots"
ACCENT = (68, 137, 143)      # the chosen row of the boot menu (data/grub/select_c.png)
ROWS = {"safe": 1, "toram": 2, "check": 3, "damaged": 3}       # rows below "Try or install Ashref OS"


class Medium:
    def __init__(self, firmware: str):
        self.vm, self.uefi, self.failed, self.count = VM("medium"), firmware == "uefi", [], 0
        self.iso = sorted((ROOT / "out").glob("ashref-os-*.iso"))[-1]
        SHOTS.mkdir(parents=True, exist_ok=True)

    def check(self, what: str, ok: bool, detail: object = "") -> bool:
        self.count += 1
        print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"  [{detail}]" if detail and not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)
        return bool(ok)

    def shot(self, tag: str) -> Path:
        return self.vm.screenshot(SHOTS / f"medium-{tag}.png")

    def menu_shown(self) -> bool:
        from PIL import Image
        im = Image.open(self.shot("menu")).convert("RGB")
        w, h = im.size
        return any(all(abs(c - t) < 14 for c, t in zip(im.getpixel((w // 2 - 200, y)), ACCENT)) for y in range(h // 4, h * 3 // 4, 6))

    def boot(self, iso: Path, row: int, memory: int = 2200) -> None:
        self.vm.stop(force=True)
        self.vm.start(iso, uefi=self.uefi, memory=memory)
        self.vm.until(self.menu_shown, 40, 0.3, "the boot menu")
        for _ in range(row):
            self.vm.key("down")
            time.sleep(0.3)
        self.shot(f"row{row}")
        self.vm.key("enter")

    def desktop(self) -> bool:
        try:
            self.vm.wait(150)
            self.vm.until(lambda: self.vm.ush("systemctl --user is-active ashref-shell")[1].strip() == "active", 90, 1, "the desktop")
            return True
        except VMError as e:
            print(f"      {e}", flush=True)
            return False

    def alive(self) -> bool:
        try:
            self.vm.qga("guest-ping", timeout=4)
            return True
        except (VMError, OSError):
            return False

    def cmdline(self) -> str:
        return self.vm.sh("cat /proc/cmdline")[1].strip()

    # -- entries
    def safe(self) -> None:
        effects = "grep '^plugins' ~/.config/ashref/wayfire.ini | tr ' ' '\\n' | grep -cx 'animate\\|blur'"
        app_gl = "PYTHONPATH=/usr/lib/ashref python3 -c 'from ashref.core import glprobe; print(glprobe.renderer())'"
        self.boot(self.iso, ROWS["safe"])
        if not self.check("safe graphics: the desktop comes up", self.desktop()):
            return
        self.check("safe graphics: the option reached the system", "ashref.safe" in self.cmdline().split(), self.cmdline())
        self.check("safe graphics: apps are told to draw with the processor", "LIBGL_ALWAYS_SOFTWARE=1" in self.vm.ush("systemctl --user show-environment")[1])
        self.check("safe graphics: desktop effects are off", self.vm.ush(effects)[1].strip() == "0")
        time.sleep(3)
        self.shot("safe")
        self.check("safe graphics: no failed services", self.vm.sh("systemctl --failed --no-legend | wc -l")[1].strip() == "0", self.vm.sh("systemctl --failed --no-legend")[1])
        self.vm.stop(force=True)
        # The same option on a machine with a working 3D driver (virtio-gpu with host acceleration). A normal start
        # uses that driver for apps and effects; with the option apps draw with the processor and effects are off.
        for option, safe in (("", False), ("ashref.safe", True)):
            how = "safe graphics" if safe else "a normal start"
            self.vm.start(self.iso, dev=True, gl=True, append=option)
            if not self.check(f"3D driver present, {how}: the desktop comes up", self.desktop()):
                continue
            env = "env LIBGL_ALWAYS_SOFTWARE=1 " if "LIBGL_ALWAYS_SOFTWARE=1" in self.vm.ush("systemctl --user show-environment")[1] else ""
            renderer = self.vm.ush(env + app_gl)[1].strip()
            software = any(w in renderer.lower() for w in ("llvmpipe", "softpipe"))
            self.check(f"3D driver present, {how}: apps " + ("draw with the processor" if safe else "use the 3D driver"), software == safe, renderer)
            on = self.vm.ush(effects)[1].strip()
            self.check(f"3D driver present, {how}: effects are " + ("off" if safe else "on"), (on == "0") == safe, on)
            self.vm.stop(force=True)

    def nodisplay(self) -> None:
        self.vm.stop(force=True)
        self.vm.start(self.iso, dev=True, append="nomodeset")
        self.vm.wait(150)
        console = lambda: self.vm.sh("ps -o comm= -t tty7 | tr '\\n' ' '")[1].strip()   # noqa: E731
        try:
            self.vm.until(lambda: "bash" in console(), 40, 1, "a shell on the console")
        except VMError:
            pass
        self.shot("nodisplay")
        self.check("no display driver: there really is none", self.vm.sh("ls /dev/dri 2>/dev/null | wc -l")[1].strip() == "0")
        self.check("no display driver: a text console with a shell instead of a black screen", "bash" in console() and self.vm.sh("pgrep -x wayfire")[0] != 0, console())
        self.check("no display driver: the explanation is on the screen", "could not start the desktop" in self.vm.sh("cat /dev/vcs7 2>/dev/null | tr -s ' '")[1])
        self.vm.type("echo typed-$((40+2)) > /tmp/console-works")
        self.vm.key("enter")
        time.sleep(1)
        self.check("no display driver: the console takes commands", self.vm.sh("cat /tmp/console-works 2>/dev/null")[1].strip() == "typed-42")
        self.vm.type("exit")
        self.vm.key("enter")
        try:
            self.vm.until(lambda: "agreety" in console(), 20, 1, "the text login")
            ok = True
        except VMError:
            ok = False
        self.shot("nodisplay-login")
        self.check("no display driver: signing out leads to a text login", ok, console())
        if ok:
            from desktop import demo_password
            time.sleep(1)
            self.vm.type("ashref")
            self.vm.key("enter")
            time.sleep(1.5)
            self.vm.type(demo_password())
            self.vm.key("enter")
            try:
                self.vm.until(lambda: "bash" in console(), 20, 1, "a shell after the text login")
                ok = True
            except VMError:
                ok = False
            self.check("no display driver: the text login accepts the password", ok, console())

    def broken(self) -> None:
        """The program that draws the desktop, and then the one that draws the login screen, fail as soon as they start."""
        from desktop import demo_password
        self.vm.stop(force=True)
        self.vm.start(self.iso, dev=True)
        if not self.check("failing compositor: the desktop comes up first", self.desktop()):
            return
        console = lambda: self.vm.sh("ps -o comm= -t tty7 | tr '\\n' ' '")[1].strip()   # noqa: E731
        screen = lambda: " ".join(self.vm.sh("cat /dev/vcs7 2>/dev/null | tr -c '[:print:]' ' '")[1].split())   # noqa: E731
        greeter = lambda: self.vm.sh("pgrep -fc 'ashref[.]greeter[.]main'")[1].strip() != "0"   # noqa: E731

        def reached(what, probe, timeout=30) -> bool:
            try:
                self.vm.until(probe, timeout, 1, what)
                return True
            except VMError:
                return False
        # From here on the compositor exits with an error the moment it is started. The running one is not affected.
        self.vm.sh("mount --bind /bin/false /usr/bin/wayfire && loginctl terminate-user ashref")
        if not self.check("failing compositor: the login screen is still shown after signing out", reached("the login screen", greeter)):
            return
        time.sleep(3)
        self.vm.type(demo_password())
        self.vm.key("enter")
        ok = reached("a shell on the console", lambda: "bash" in console() and "could not start the desktop" in screen())
        self.shot("broken-session")
        self.check("failing compositor: logging in ends at an explanation and a shell, not a black screen", ok, console() + " | " + screen()[-200:])
        self.check("failing compositor: the text says the desktop stopped at once", "stopped as soon as it started" in screen(), screen()[-300:])
        self.check("failing compositor: the login service is not in a restart loop", self.vm.sh("systemctl show greetd -p NRestarts --value")[1].strip() == "0"
                   and self.vm.sh("systemctl is-active greetd")[1].strip() == "active", self.vm.sh("systemctl status greetd --no-pager | head -5")[1])
        # Now the login screen's own compositor fails too.
        self.vm.sh("mount --bind /bin/false /usr/bin/cage")
        self.vm.type("exit")
        self.vm.key("enter")
        ok = reached("the text login", lambda: "agreety" in console())
        self.shot("broken-greeter")
        self.check("failing login screen: the name and password are asked in text mode", ok, console() + " | " + screen()[-200:])
        self.check("failing login screen: the login service keeps running", self.vm.sh("systemctl is-active greetd")[1].strip() == "active"
                   and self.vm.sh("systemctl show greetd -p NRestarts --value")[1].strip() == "0")
        # With both programs working again the graphical login returns, and a login reaches the desktop.
        self.vm.sh("umount /usr/bin/cage /usr/bin/wayfire; systemctl restart greetd")
        if self.check("after the repair the graphical login screen is back", reached("the login screen", greeter)):
            time.sleep(3)
            self.vm.type(demo_password())
            self.vm.key("enter")
            back = reached("the desktop", lambda: self.vm.ush("systemctl --user is-active ashref-shell")[1].strip() == "active", 60)
            self.check("after the repair a login reaches the desktop", back, console())
        self.check("nothing is left failed", self.vm.sh("systemctl --failed --no-legend | wc -l")[1].strip() == "0", self.vm.sh("systemctl --failed --no-legend")[1])

    def toram(self) -> None:
        self.boot(self.iso, ROWS["toram"], memory=3400)
        if not self.check("to memory: the desktop comes up", self.desktop()):
            return
        self.check("to memory: the option was used", "toram" in self.cmdline(), self.cmdline())
        source = self.vm.sh("findmnt -no SOURCE,FSTYPE /run/live/medium")[1].strip()
        self.check("to memory: the system was copied into memory", "tmpfs" in source, source)
        self.vm.qmp("eject", device="cd0", force=True)     # pull the medium out of the virtual drive
        time.sleep(1)
        self.check("to memory: the medium is out of the drive", "No medium" in self.vm.sh("blockdev --getsize64 /dev/sr0 2>&1")[1] or self.vm.sh("blockdev --getsize64 /dev/sr0 2>&1")[1].strip() in ("0", ""),
                   self.vm.sh("blockdev --getsize64 /dev/sr0 2>&1")[1].strip())
        ok = self.vm.ush("python3 -c 'import ashref.apps.calculator, ashref.apps.files; print(1)' 2>&1 | tail -1; ls /usr/share/ashref/wallpapers | wc -l")[1].split()
        self.check("to memory: programs still load with the medium ejected", ok[:1] == ["1"] and int(ok[-1]) > 0, ok)

    def verify(self) -> None:
        self.boot(self.iso, ROWS["check"])
        time.sleep(4)
        t = time.time()
        # A medium that passes restarts the computer, which shows the boot menu again.
        try:
            self.vm.until(lambda: time.time() - t > 8 and self.menu_shown(), 150, 1.5, "the restart after the check")
            ok = True
        except VMError as e:
            ok = False
            print(f"      {e}", flush=True)
        self.shot("check-end")
        self.check("check: an intact medium passes and the computer restarts", ok)

    def damaged(self) -> None:
        bad = self.vm.dir / "damaged.iso"
        self.vm.stop(force=True)
        shutil.copyfile(self.iso, bad)
        with open(bad, "r+b") as f:                       # one byte, in the middle of the compressed system
            f.seek(bad.stat().st_size * 3 // 5)
            b = f.read(1)
            f.seek(-1, 1)
            f.write(bytes([b[0] ^ 0xFF]))
        try:
            self.boot(bad, ROWS["damaged"])
            time.sleep(4)
            t, restarted = time.time(), False
            while time.time() - t < 75 and not restarted:
                time.sleep(3)
                restarted = time.time() - t > 8 and self.menu_shown()
            self.shot("damaged-end")
            self.check("damaged: a medium with one wrong byte does not pass the check", not restarted)
            self.check("damaged: and the system does not start from it", not self.alive())
        finally:
            self.vm.stop(force=True)
            bad.unlink(missing_ok=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("entries", nargs="*", choices=["safe", "nodisplay", "broken", "toram", "check", "damaged", []])
    p.add_argument("--firmware", choices=["bios", "uefi"], default="bios")
    a = p.parse_args()
    m = Medium(a.firmware)
    try:
        for name in a.entries or ["safe", "nodisplay", "broken", "toram", "check", "damaged"]:
            t = time.time()
            try:
                {"safe": m.safe, "nodisplay": m.nodisplay, "broken": m.broken, "toram": m.toram, "check": m.verify, "damaged": m.damaged}[name]()
            except VMError as e:
                m.check(f"{name}: {e}", False)
            print(f"   {name} took {time.time() - t:.0f} s", flush=True)
    finally:
        m.vm.stop(force=True)
    print(f"\n{m.count - len(m.failed)} of {m.count} checks passed" + (f"; failed: {', '.join(m.failed)}" if m.failed else ""), flush=True)
    return 1 if m.failed else 0


if __name__ == "__main__":
    sys.exit(main())
