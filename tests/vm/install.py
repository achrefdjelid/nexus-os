#!/usr/bin/env python3
"""Install Ashref OS from the ISO onto an empty virtual drive, then start the installed system and check it.

    tests/vm/install.py install [--firmware bios|uefi|secureboot] [--encrypt] [--autologin]
    tests/vm/install.py verify  [--firmware ...] [--encrypt] [--autologin] [--fresh-nvram]
    tests/vm/install.py recovery [--firmware ...] [--encrypt]
    tests/vm/install.py safe     [--firmware ...] [--encrypt] [--autologin]
    tests/vm/install.py all     ...

`install` boots the ISO the way a computer would (firmware, boot menu, live session), opens the installer (from the
Welcome window, or from the desktop icon with --from-icon) and operates the real window with pointer and keyboard. `verify` boots the drive without the ISO,
checks the system from the inside, logs in at the login screen and checks the session. `recovery` starts the
"Ashref OS recovery" entry of the boot menu and uses the recovery tool; `safe` starts the "safe graphics" entry. The stages are separate commands so that each
stays short; `all` runs them in order.

The account used is a throw-away one for these virtual machines only (tests/vm/test-account.env, created on first
use and never printed).
"""
from __future__ import annotations

import argparse
import json
import re
import secrets
import string
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from vm import VM, VMError, WORK  # noqa: E402

ACCOUNT = Path(__file__).with_name("test-account.env")
SHOTS = WORK / "test-shots"
LIT = (247, 176, 60)         # the chosen row of the boot menu (data/grub/select_c.png)


def splash_asks(im, w: int, h: int) -> bool:
    """The white key with the logo stands in the arch, and the dark field for the passphrase below it (data/plymouth/ashref.script)."""
    logo = any(min(im.getpixel((x, int(h * 0.58)))) > 215 for x in range(w // 2 - h // 10, w // 2 + h // 10, 3))
    field, below = im.getpixel((w // 2 + 100, int(h * 0.824))), im.getpixel((w // 2 + 100, int(h * 0.91)))
    return logo and sum(below) - sum(field) > 24


# The installer window: sidebar rows and the controls the test uses, as they are when the window has the place and size in WINDOW.
# Where it opens depends on the template of the desktop, so find_window() measures it and tap() moves the points along.
WINDOW = (164, 62, 1026, 664)
CHOSEN = (59, 133, 140)      # the row of the sidebar that is lit
PAGES = {"welcome": 189, "location": 226, "keyboard": 263, "partitions": 300, "users": 337, "developer": 374, "designer": 411, "summary": 448, "install": 485, "finish": 522}
NEXT, ERASE, ENCRYPT = (1046, 701), (470, 153), (362, 467)
ENCRYPT_UEFI = (362, 506)
NAME, LOGIN, HOST, PASSWORD, PASSWORD_AGAIN, AUTOLOGIN = (453, 145), (453, 215), (453, 285), (453, 355), (659, 355), (362, 394)
INSTALL_NOW = (732, 442)
WELCOME_INSTALL = (676, 522)
LOG = "/root/.cache/calamares/session.log"


def account() -> dict[str, str]:
    if not ACCOUNT.exists():
        pw = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(12))
        ACCOUNT.write_text("# Account created by the installation tests inside throw-away virtual machines. Never used anywhere else.\n"
                           f"TEST_FULL_NAME='Ada Tester'\nTEST_LOGIN='ada'\nTEST_PASSWORD='{pw}'\n")
        ACCOUNT.chmod(0o600)
    values = {}
    for line in ACCOUNT.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            values[k] = v.strip("'")
    return values


class Run:
    def __init__(self, a):
        self.a = a
        self.name = f"install-{a.firmware}" + ("-enc" if a.encrypt else "") + ("-auto" if a.autologin else "")
        self.vm = VM(self.name)
        self.disk = WORK / "vm" / f"{self.name}.qcow2"
        self.uefi = a.firmware != "bios"
        self.acct = account()
        self.failed: list[str] = []
        SHOTS.mkdir(parents=True, exist_ok=True)

    # -- helpers
    def shot(self, tag: str) -> Path:
        return self.vm.screenshot(SHOTS / f"{self.name}-{tag}.png")

    def find_window(self) -> None:
        out = self.vm.ush("PYTHONPATH=/usr/lib/ashref python3 -c 'import json; from ashref.core.wayfire import Wayfire; print(json.dumps([v[\"geometry\"] for v in Wayfire().views() if \"calamares\" in v[\"app-id\"]]))'")[1]
        g = json.loads(out.splitlines()[-1])[0]
        self.moved = g["x"] - WINDOW[0], g["y"] - WINDOW[1], g["y"] + g["height"] - WINDOW[1] - WINDOW[3]

    def tap(self, at: tuple[int, int]) -> None:
        """Click a control of the installer: those near the lower edge keep their distance to it, the question in the middle half of it."""
        dx, top, bottom = self.moved
        self.vm.click(at[0] + dx, at[1] + (bottom if at in (NEXT, ENCRYPT, ENCRYPT_UEFI) else (top + bottom) // 2 if at == INSTALL_NOW else top))

    def page(self) -> str:
        from PIL import Image
        im = Image.open(self.shot("page")).convert("RGB")
        for name, y in PAGES.items():
            if all(abs(c - t) < 12 for c, t in zip(im.getpixel((175 + self.moved[0], y + self.moved[1])), CHOSEN)):
                return name
        return ""

    def goto(self, page: str, click: tuple[int, int] = NEXT, timeout: float = 15) -> None:
        self.tap(click)
        try:
            self.vm.until(lambda: self.page() == page, timeout, 0.7, f"installer page '{page}'")
        except VMError:
            self.shot(f"stuck-before-{page}")
            raise

    def field(self, at: tuple[int, int], text: str) -> None:
        self.tap(at)
        self.vm.key("ctrl+a")
        self.vm.type(text)
        time.sleep(0.2)

    def check(self, what: str, ok: bool, detail: str = "") -> bool:
        print(("PASS  " if ok else "FAIL  ") + what + (f"  [{detail.strip()[:300]}]" if detail and not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)
        return ok

    def greeter(self) -> bool:
        """Whether the login screen is running. The brackets keep the probe from matching its own command line."""
        return self.sh("pgrep -fc 'ashref[.]greeter[.]main'") != "0"

    def session(self) -> bool:
        return self.vm.ush("systemctl --user is-active ashref-shell", user=self.acct["TEST_LOGIN"])[1].strip() == "active"

    def console(self) -> str:
        """The text on the first virtual console, for the text-mode recovery tool."""
        return " ".join(self.sh("cat /dev/vcs1 | tr -c '[:print:]' ' '").split())

    def sh(self, command: str, **kw) -> str:
        return self.vm.sh(command, **kw)[1].strip()

    def unlock(self, tag: str, splash: bool = True) -> bool:
        """Type the drive's passphrase at the prompt shown while the system starts.

        A normal start asks on the boot splash; this waits for the splash's mark and its entry field and returns
        whether both were drawn. Recovery asks in plain text on the console, which a screenshot cannot be matched
        against, so there the passphrase is typed after a fixed wait.
        """
        from PIL import Image
        drawn = False
        if splash:
            def prompt():
                im = Image.open(self.shot(tag)).convert("RGB")
                w, h = im.size
                return splash_asks(im, w, h)
            try:
                self.vm.until(prompt, 45, 0.5, "the passphrase prompt on the boot splash")
                drawn = True
            except VMError:
                pass                                       # typed anyway: the caller reports the missing prompt
            # Nobody types in the instant a prompt appears. Keys sent that early can arrive before the starting system
            # reads its keyboard and are then lost, which this test did see on a busy host.
            time.sleep(2)
        else:
            time.sleep(20)
            self.shot(tag)
        self.vm.type(self.acct["TEST_PASSWORD"])
        self.vm.key("enter")
        return drawn

    def start(self, iso: Path | None) -> None:
        self.vm.start(iso, self.disk, uefi=self.uefi, secure_boot=self.a.firmware == "secureboot", boot_disk=iso is None)

    def choose_drive(self) -> None:
        """Pick the drive on the installer's Partitions page. With a single drive there is nothing to pick."""

    # -- stage 1
    def install(self) -> None:
        iso = sorted((ROOT / "out").glob("ashref-os-*.iso"))[-1]
        self.vm.stop(force=True)
        self.disk.unlink(missing_ok=True)
        (self.vm.dir / "efivars.fd").unlink(missing_ok=True)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(self.disk), "24G"], check=True)
        t = time.time()
        self.start(iso)
        print(f"live session reachable after {self.vm.wait():.0f} s", flush=True)
        self.vm.until(lambda: self.vm.ush("systemctl --user is-active ashref-shell")[1].strip() == "active", 60, 1, "the desktop")
        self.check("live system has no failed services", self.sh("systemctl --failed --no-legend | wc -l") == "0", self.sh("systemctl --failed --no-legend"))
        if self.uefi:
            state = self.sh("od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-* 2>/dev/null")
            self.check("live system started through UEFI", self.sh("test -d /sys/firmware/efi && echo y") == "y")
            if self.a.firmware == "secureboot":
                self.check("Secure Boot is enforcing in the live session", state == "1", state)
        # The live session opens the Welcome app, whose first page offers the installer; the desktop icon is the other way in.
        welcome = lambda: any(w["app"] == "org.ashrefos.Welcome" for w in self.vm.shell()["windows"])  # noqa: E731
        self.vm.until(welcome, 30, 1, "the Welcome window")
        time.sleep(2)
        if self.a.from_icon:
            self.vm.quit_apps("welcome")
            time.sleep(1)
            x, y, w, h = next(r for k, r in self.vm.shell()["icons"].items() if "nstall" in k)      # the "Install Ashref OS" icon on the desktop
            self.vm.click(round(x + w / 2), round(y + h / 3), count=2)
        else:
            self.vm.click(*WELCOME_INSTALL)
        self.vm.until(lambda: "requirements have been checked" in self.sh(f"cat {LOG} 2>/dev/null"), 40, 1, "the installer window")
        time.sleep(1.5)
        self.find_window()
        self.vm.until(lambda: self.page() == "welcome", 20, 0.7, "the installer's first page")
        for page in ("location", "keyboard", "partitions"):
            self.goto(page)
        time.sleep(1.5)
        self.choose_drive()
        self.tap(ERASE)
        time.sleep(1.5)
        if self.a.encrypt:
            # The checkbox sits lower on UEFI machines, where the page has no boot-loader location row. Its two
            # passphrase boxes appear beside it and are reached with Tab.
            self.tap(ENCRYPT_UEFI if self.uefi else ENCRYPT)
            time.sleep(0.8)
            for _ in range(2):
                self.vm.key("tab")
                self.vm.type(self.acct["TEST_PASSWORD"])
                time.sleep(0.3)
            time.sleep(1)
        self.shot("partitions")
        self.goto("users")
        self.field(NAME, self.acct["TEST_FULL_NAME"])
        self.field(LOGIN, self.acct["TEST_LOGIN"])
        self.field(HOST, "ashref-test")
        self.field(PASSWORD, self.acct["TEST_PASSWORD"])
        self.field(PASSWORD_AGAIN, self.acct["TEST_PASSWORD"])
        if self.a.autologin:
            self.tap(AUTOLOGIN)
        self.shot("users")
        for page in ("developer", "designer"):
            self.goto(page)
            time.sleep(0.5)
            self.shot(page)
        self.goto("summary")
        self.shot("summary")
        self.tap(NEXT)                               # the same button now reads "Install"
        time.sleep(1.5)
        self.shot("confirm")
        self.tap(INSTALL_NOW)
        started = time.time()

        def finished():
            log = self.sh(f"tail -n 400 {LOG}")
            return "failed" if "Installation failed" in log else ("done" if self.page() == "finish" else "")
        result = self.vm.until(finished, 900, 3, "the installation to finish")
        self.shot("finished")
        log = self.sh(f"cat {LOG}")
        self.check(f"installation completed ({time.time() - started:.0f} s)", result == "done",
                   "\n".join(l for l in log.splitlines() if "ERROR" in l or "failed" in l)[-600:])
        seen = [l for l in log.splitlines() if "ashrefcheck: " in l]
        try:
            # the installer's log puts the line in quotes and escapes the ones inside
            layout = json.loads(next(l for l in seen if "ashrefcheck: layout " in l).split("ashrefcheck: layout ", 1)[1].rstrip().rstrip('"').replace('\\"', '"'))
        except (StopIteration, ValueError):
            layout = {}
        self.check("the installer's layout check ran and let this layout through", any("the layout can start" in l for l in seen) and bool(layout), "\n".join(seen)[-400:])
        self.check("the layout check " + ("saw an encrypted system and an open /boot" if self.a.encrypt else "saw an unencrypted system and /boot"),
                   ("luksMapperName" in layout.get("/", {})) == bool(self.a.encrypt) and layout.get("/boot", {"fsName": "?"}).get("fsName") == "ext4"
                   and "luksMapperName" not in layout.get("/boot", {}), layout)
        self.check("the passphrase is not in the installer's log", self.acct["TEST_PASSWORD"] not in log)
        if self.a.encrypt:
            self.check("the new system is on an encrypted partition", "crypto_LUKS" in self.sh("lsblk -no FSTYPE /dev/vda"), self.sh("lsblk -f /dev/vda"))
            part = self.sh("lsblk -rno PATH,FSTYPE /dev/vda | awk '$2==\"crypto_LUKS\"{print $1}'")
            dump = self.sh(f"cryptsetup luksDump {part}")
            self.check("it is LUKS2 with an Argon2id passphrase", "Version:" in dump and dump.split("Version:")[1].split()[0] == "2" and "PBKDF:      argon2id" in dump,
                       "\n".join(l for l in dump.splitlines() if "Version" in l or "PBKDF" in l or "Memory" in l or "cipher" in l.lower()))
        self.check("nothing is left mounted from the new system", self.sh("findmnt -rn | grep -c calamares-root") == "0")
        self.vm.sh("systemd-run --on-active=1 --timer-property=AccuracySec=100ms systemctl poweroff")   # delayed, so the agent can still answer this call
        self.vm.until(lambda: not self.vm.running(), 60, 1, "the live system to power off")
        print(f"install stage took {time.time() - t:.0f} s", flush=True)

    # -- stage 2
    def verify(self) -> None:
        a, user, t = self.a, self.acct["TEST_LOGIN"], time.time()
        self.vm.stop(force=True)
        if a.fresh_nvram:
            (self.vm.dir / "efivars.fd").unlink(missing_ok=True)   # firmware forgets its boot entries: only the fallback path is left
        self.start(None)
        started = time.time()
        try:
            self.boot_menu(0)
            themed = True
        except VMError:
            themed = False                                 # a plain text menu starts the first entry by itself
        self.check("the boot menu is drawn with the Ashref OS theme", themed)
        if a.encrypt:
            self.check("the boot splash asks for the drive's passphrase", self.unlock("unlock-prompt"))
        self.vm.wait(180)
        print(f"installed system reachable {time.time() - started:.0f} s after power-on", flush=True)
        root = self.sh("findmnt -no SOURCE /")
        self.check("root file system is on the drive", root.startswith("/dev/mapper/" if a.encrypt else "/dev/vda"), root)
        self.check("/boot is a partition of its own", self.sh("findmnt -no SOURCE /boot").startswith("/dev/vda"), self.sh("findmnt -no SOURCE /boot"))
        if a.encrypt:
            self.check("the system partition is LUKS-encrypted", "crypto_LUKS" in self.sh("lsblk -no FSTYPE /dev/vda"), self.sh("lsblk -f"))
            self.check("no unlock key is stored on the drive", self.sh("test -e /crypto_keyfile.bin && echo present") == ""
                       and " none" in self.sh("grep -v '^#' /etc/crypttab"), self.sh("grep -v '^#' /etc/crypttab"))
        left = self.sh("dpkg-query -W -f='${Package} ${db:Status-Status}\\n' | grep -E '^(calamares|ashref-installer|live-boot|live-config|live-tools)' | grep ' installed$'")
        self.check("installer and live-medium packages are gone", left == "", left)
        self.check("no live-session leftovers", self.sh("for f in /etc/sudoers.d/ashref-live /etc/polkit-1/rules.d/10-ashref-live.rules /etc/calamares /run/ashref-test; do [ -e $f ] && echo $f; done") == "")
        self.check("the live demo account does not exist", self.sh("id ashref 2>&1 | grep -c 'no such user'") == "1")
        self.check("root has no password", self.sh("passwd -S root | cut -d' ' -f2") == "L")
        # Protection that came with the system: read back from the running kernel and the sign-in rules.
        report = self.sh("PYTHONPATH=/usr/lib/ashref python3 -c 'import json; from ashref.core import security as s; g, r, d = s.kernel(); "
                         "print(json.dumps(dict(good=g, read=r, total=len(s.HARDENING), differ=d, lockout=s.lockout())))'")
        try:
            facts = json.loads(report)
        except ValueError:
            facts = {}
        self.check("every kernel protection is in force", facts.get("total", 0) > 25 and facts.get("good") == facts.get("read") == facts.get("total"), report)
        self.check("wrong passwords are limited (6 tries, then 5 minutes)", facts.get("lockout") == {"deny": 6, "unlock": 300}, report)
        rules = self.sh("grep -v '^#' /etc/pam.d/common-auth | grep -v '^$'")
        order = [next((w for w in ("preauth", "authfail", "authsucc", "pam_unix", "pam_deny", "pam_permit") if w in l), "?") for l in rules.splitlines() if l.startswith("auth")]
        self.check("the sign-in rules check the pause, then the password, then count a failure or clear the count",
                   order[:5] == ["preauth", "pam_unix", "authfail", "pam_deny", "pam_permit"] and "authsucc" in order[5:], rules)
        self.check("crashed programs leave no memory dump", self.sh("sysctl -n kernel.core_pattern fs.suid_dumpable | tr '\n' ' '").strip() == "|/bin/false 0"
                   and self.sh("systemctl show -p DefaultLimitCORE --value") == "0", self.sh("sysctl kernel.core_pattern fs.suid_dumpable; systemctl show -p DefaultLimitCORE"))
        self.check("the account's password is a yescrypt hash", self.sh(f"getent shadow {user} | cut -d: -f2 | cut -c1-3") == "$y$")
        self.vm.until(lambda: self.sh("systemctl is-system-running") in ("running", "degraded"), 60, 2, "start-up to finish")
        self.check("no failed services", self.sh("systemctl --failed --no-legend | wc -l") == "0", self.sh("systemctl --failed --no-legend"))
        self.check("firewall is on", "Status: active" in self.sh("ufw status"))
        self.check("compressed memory swap is active", "zram" in self.sh("swapon --show --noheadings"))
        self.check("the installer's log was kept, readable by root only", self.sh("stat -c '%a %U' /var/log/ashref/install.log") == "600 root")
        conf = self.sh("cat /etc/ashref/bootloader.conf")
        self.check("boot loader location is recorded", ("MODE=efi" if self.uefi else "MODE=bios") in conf, conf)
        self.check("boot menu has the recovery entry", self.sh("grep -c \"menuentry 'Ashref OS recovery'\" /boot/grub/grub.cfg") == "1")
        code, out = self.vm.sh("echo before > /etc/ashref-test-marker; ashref-snapshot create Made by the test && echo after > /etc/ashref-test-marker", timeout=300)
        self.check("a snapshot of the system can be made", code == 0, out)
        code, out = self.vm.sh("/usr/lib/ashref/refresh-bootloader", timeout=120)
        self.check("the boot loader can be refreshed after an update", code == 0, out)
        if self.uefi:
            entries = self.sh("efibootmgr")
            self.check("firmware has an Ashref OS boot entry", "Ashref OS" in entries, entries)
            self.check("fallback boot path exists on the EFI partition", self.sh("ls /boot/efi/EFI/BOOT/ | tr 'a-z' 'A-Z' | grep -c BOOTX64.EFI") == "1")
            if a.firmware == "secureboot":
                self.check("Secure Boot is enforcing", self.sh("od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-*") == "1")
                self.check("the kernel is locked down", "[integrity]" in self.sh("cat /sys/kernel/security/lockdown") or "[confidentiality]" in self.sh("cat /sys/kernel/security/lockdown"))
        self.check("keyboard layout chosen in the installer was saved", 'XKBLAYOUT="' in self.sh("cat /etc/default/keyboard"))
        # The switch in Settings > Users uses this service method; root may call it without the administrator prompt.
        call = "busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 SetAutomaticLogin s "
        auto = lambda: self.sh("python3 -c 'import sys; sys.path.insert(0, \"/usr/lib/ashref\"); from ashref.core import autologin; print(autologin.current())'")  # noqa: E731
        self.check("the installer's automatic-login choice was applied", auto() == (user if a.autologin else ""), auto())
        self.sh(call + ("''" if a.autologin else user))
        self.check("automatic login can be switched " + ("off" if a.autologin else "on"), auto() == ("" if a.autologin else user), auto())
        refused = self.sh(call + "root")
        self.check("automatic login is refused for an account that is not a person's", "failed" in refused and auto() == ("" if a.autologin else user), refused)
        self.sh(call + (user if a.autologin else "''"))
        self.check("automatic login can be switched back", auto() == (user if a.autologin else ""), auto())
        self.check("the login manager's settings are still valid", self.sh("python3 -c 'import tomllib; d = tomllib.load(open(\"/etc/greetd/config.toml\", \"rb\")); print(d[\"default_session\"][\"user\"])'") == "_greetd")
        self.system_service(user)

        active = self.session
        if a.autologin:
            self.vm.until(active, 60, 1, "the automatic login")
            self.check("the account was logged in automatically", True)
        else:
            self.vm.until(self.greeter, 60, 1, "the login screen")
            up = float(self.sh("systemctl show greetd -p ActiveEnterTimestampMonotonic --value") or 0) / 1e6
            print(f"login screen started {up:.1f} s after the kernel started", flush=True)
            time.sleep(4)
            self.shot("greeter")
            self.check("nobody is logged in before the password is entered", self.sh(f"loginctl list-sessions --no-legend | grep -c ' {user} '") == "0")
            self.vm.type("wrong-" + self.acct["TEST_PASSWORD"][:3])
            self.vm.key("enter")
            time.sleep(4)
            self.shot("greeter-wrong")
            self.check("a wrong password is refused", self.sh(f"loginctl list-sessions --no-legend | grep -c ' {user} '") == "0")
            self.vm.type(self.acct["TEST_PASSWORD"])
            self.vm.key("enter")
            self.vm.until(active, 60, 1, "the desktop after login")
            self.check("login with the right password starts the desktop", True)
        time.sleep(5)
        self.shot("desktop")
        failed = self.vm.ush("systemctl --user --failed --no-legend", user=user)[1].strip()
        self.check("no failed services in the session", failed == "", failed)
        self.check("the desktop has no installer icon", self.sh(f"ls /home/{user}/Desktop 2>/dev/null | grep -c Installer") == "0")
        self.check("sudo asks for the password", "password is required" in self.vm.ush("sudo -n true", user=user)[1])
        denied = self.vm.ush("pkcheck --action-id org.ashrefos.system.users --process $$ 2>&1; echo rc=$?", user=user)[1]
        self.check("administrative changes need authentication", "rc=0" not in denied, denied)
        self.check("the session uses the chosen keyboard layout", self.vm.ush("grep -c xkb_layout ~/.config/ashref/wayfire.ini", user=user)[1].strip() == "1")
        # Signing out returns to the login screen.
        self.vm.sh(f"loginctl terminate-user {user}")
        self.vm.until(self.greeter, 40, 1, "the login screen after signing out")
        self.check("signing out returns to the login screen", True)
        self.check("nobody is logged in after signing out", self.sh(f"loginctl list-sessions --no-legend | grep -c ' {user} .* user '") == "0", self.sh("loginctl list-sessions --no-legend"))
        time.sleep(2)
        self.shot("after-logout")
        self.vm.stop()
        self.check("the system powers off cleanly", not self.vm.running())
        print(f"verify stage took {time.time() - t:.0f} s", flush=True)


    # -- stage 3
    def boot_menu(self, downs: int) -> None:
        """Wait for the installed system's boot menu and start the entry `downs` rows below the first."""
        from PIL import Image

        def shown():
            im = Image.open(self.shot("bootmenu")).convert("RGB")
            w, h = im.size
            return any(all(abs(c - t) < 14 for c, t in zip(im.getpixel((w // 2 - 200, y)), LIT)) for y in range(h // 4, h * 3 // 4, 6))
        self.vm.until(shown, 40, 0.4, "the boot menu")
        for _ in range(downs):
            self.vm.key("down")
            time.sleep(0.3)
        self.shot("bootmenu-chosen")
        self.vm.key("enter")

    def system_service(self, user: str) -> None:
        """The operations behind Settings > Security, Users and Updates, asked of the real service on the installed system."""
        bus = "busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 "
        firewall = lambda: self.sh(bus + "GetFirewall")                                    # noqa: E731
        status = self.sh("ufw status verbose")
        self.check("the firewall is on and refuses incoming connections", "Status: active" in status and "deny (incoming)" in status and 'enabled\\": true' in firewall(), status[:200])
        self.check("its rules are loaded in the kernel", int(self.sh("nft list ruleset 2>/dev/null | grep -c ufw") or 0) > 10)
        self.sh(bus + "AddFirewallRule iss 8080 tcp allow")
        self.check("a rule added through the service is in force", "8080/tcp" in self.sh("ufw status") and "8080" in firewall(), self.sh("ufw status"))
        self.sh(bus + "DeleteFirewallRule iss 8080 tcp allow")
        self.check("and gone after it is deleted", "8080/tcp" not in self.sh("ufw status"))
        bad = self.sh(bus + "AddFirewallRule iss 99999 tcp allow")
        self.check("a port that does not exist is refused", "failed" in bad, bad)
        denied = self.sh(f"runuser -u {user} -- {bus}SetFirewallEnabled b false")
        self.check("a user who has not authenticated cannot switch the firewall off", "failed" in denied and "Status: active" in self.sh("ufw status"), denied)
        # Accounts. The passwords are made inside the virtual machine and never leave it.
        self.sh("umask 077; for n in 1 2; do head -c 18 /dev/urandom | base64 > /run/qa-pw$n; done")
        # su prints its prompt without a line end, so the command's own output follows it on the same line.
        accepts = lambda n: self.sh(f"runuser -u nobody -- su qaguest -c 'echo accepted' < /run/qa-pw{n} 2>&1 | tail -1").endswith("accepted")   # noqa: E731
        made = self.sh(bus + 'CreateUser sssb qaguest "QA Guest" "$(cat /run/qa-pw1)" false')
        self.check("a user can be created", self.sh("id -u qaguest 2>/dev/null") != "" and "sudo" not in self.sh("id -nG qaguest").split(), made)
        self.check("the new home folder is private", self.sh("stat -c %a /home/qaguest") == "700")
        self.check("the new user's password is accepted", accepts(1))
        self.sh(bus + "SetAdministrator sb qaguest true")
        self.check("a user can be made an administrator", "sudo" in self.sh("id -nG qaguest").split())
        self.sh(bus + "SetAdministrator sb qaguest false")
        self.check("and a standard user again", "sudo" not in self.sh("id -nG qaguest").split())
        only = self.sh(bus + f"SetAdministrator sb {user} false")
        self.check("the only administrator cannot be demoted", "failed" in only and "sudo" in self.sh(f"id -nG {user}").split(), only)
        self.sh(bus + 'SetPassword ss qaguest "$(cat /run/qa-pw2)"')
        self.check("a changed password replaces the old one", accepts(2) and not accepts(1))
        weak = self.sh(bus + "SetPassword ss qaguest qaguest")
        self.check("a password that is too short is refused", "failed" in weak and accepts(2), weak)
        system = self.sh(bus + "DeleteUser sb daemon true")
        self.check("system accounts cannot be deleted", "failed" in system and self.sh("id -u daemon") == "1", system)
        # The password checks above logged the account in for a moment, and its user manager lingers a few seconds.
        self.sh("setsid -f runuser -u qaguest -- sleep 600 >/dev/null 2>&1 </dev/null; sleep 0.5")
        busy = self.sh(bus + "DeleteUser sb qaguest true")
        self.check("an account with running programs is not deleted", "still signed in" in busy and self.sh("id -u qaguest 2>/dev/null") != "", busy)
        self.sh("loginctl terminate-user qaguest 2>/dev/null; pkill -KILL -u qaguest; true")
        self.vm.until(lambda: self.sh("pgrep -u qaguest | wc -l") == "0", 20, 0.5, "the account's programs to end")
        self.sh(bus + "DeleteUser sb qaguest true")
        self.check("a user can be deleted with their files", self.sh("id -u qaguest 2>&1 | grep -c 'no such user'") == "1" and self.sh("test -e /home/qaguest && echo there") == "")
        # Updates and repair.
        self.check("automatic security updates are on", self.sh(bus + "GetAutomaticUpdates") == "b true" and self.sh("systemctl is-enabled apt-daily-upgrade.timer") == "enabled")
        self.sh(bus + "SetAutomaticUpdates b false")
        off = self.sh(bus + "GetAutomaticUpdates") == "b false" and 'Unattended-Upgrade "0"' in self.sh("cat /etc/apt/apt.conf.d/20auto-upgrades")
        self.sh(bus + "SetAutomaticUpdates b true")
        self.check("they can be switched off and on", off and self.sh(bus + "GetAutomaticUpdates") == "b true")
        repair = self.sh(bus + "RepairPackages", timeout=180)
        self.check("the package repair runs on a healthy system and changes nothing", repair.startswith("s ") and "0 upgraded, 0 newly installed, 0 to remove" in repair, repair[-300:])
        log = self.sh("cat /var/log/ashref/audit.log")
        self.check("these changes are in the audit log, refusals included", all(w in log for w in ("AddFirewallRule", "CreateUser", "DeleteUser", "SetPassword", "denied")), log[-400:])
        self.check("passwords are not", self.sh("grep -cF -f /run/qa-pw1 -f /run/qa-pw2 /var/log/ashref/audit.log; journalctl -b -u ashrefd --no-pager | grep -cF -f /run/qa-pw1 -f /run/qa-pw2").split() == ["0", "0"])
        self.check("the audit log is not readable by other users", self.sh("stat -c %a /var/log/ashref/audit.log") in ("640", "600"), self.sh("stat -c '%a %U:%G' /var/log/ashref/audit.log"))
        self.sh("rm -f /run/qa-pw1 /run/qa-pw2")

    def safe(self) -> None:
        """The boot menu's "Ashref OS (safe graphics)" entry of the installed system."""
        t = time.time()
        self.vm.stop(force=True)
        self.start(None)
        self.boot_menu(3)                                  # "Ashref OS", "Advanced options", "Ashref OS recovery", "Ashref OS (safe graphics)"
        if self.a.encrypt:
            self.unlock("safe-unlock", splash=False)
        self.vm.wait(180)
        self.check("safe graphics: the entry starts the system with its option", "ashref.safe" in self.sh("cat /proc/cmdline").split(), self.sh("cat /proc/cmdline"))

        def reached(what, probe) -> bool:
            try:
                self.vm.until(probe, 60, 1, what)
                return True
            except VMError:
                return False
        if self.a.autologin:
            if self.check("safe graphics: the desktop comes up", reached("the desktop", self.session)):
                env = self.vm.ush("systemctl --user show-environment", user=self.acct["TEST_LOGIN"])[1]
                self.check("safe graphics: apps are told to draw with the processor", "LIBGL_ALWAYS_SOFTWARE=1" in env)
        else:
            self.check("safe graphics: the login screen comes up", reached("the login screen", self.greeter))
        time.sleep(2)
        self.shot("safe")
        self.vm.until(lambda: self.sh("systemctl is-system-running") in ("running", "degraded"), 60, 2, "start-up to finish")
        self.check("safe graphics: no failed services", self.sh("systemctl --failed --no-legend | wc -l") == "0", self.sh("systemctl --failed --no-legend"))
        self.vm.stop()
        print(f"safe-graphics stage took {time.time() - t:.0f} s", flush=True)

    def recovery(self) -> None:
        user, t = self.acct["TEST_LOGIN"], time.time()
        self.vm.stop(force=True)
        self.start(None)
        self.boot_menu(2)                                  # "Ashref OS", "Advanced options", "Ashref OS recovery"
        if self.a.encrypt:
            self.unlock("recovery-unlock", splash=False)
        self.vm.wait(180)
        self.vm.until(lambda: self.sh("systemctl is-active ashref-recovery.service") == "active", 60, 1, "recovery mode")
        self.check("recovery mode starts instead of the desktop", self.sh("systemctl is-active greetd") != "active" and "ashref-recovery.target" in self.sh("cat /proc/cmdline"))
        tool = lambda: self.sh("pgrep -fc '^/bin/bash /usr/sbin/ashref-recovery'") != "0"  # noqa: E731
        asks = lambda: "User name:" in self.console() and "Not an administrator" not in self.console()  # noqa: E731
        self.vm.until(asks, 20, 0.5, "the recovery sign-in prompt")
        self.shot("recovery-gate")
        self.vm.type("daemon\n")
        self.vm.until(lambda: "Not an administrator" in self.console(), 10, 0.3, "the refusal")
        self.check("an account that is not an administrator is turned away", not tool())
        self.vm.until(asks, 20, 0.5, "the recovery sign-in prompt to return")
        time.sleep(0.5)
        self.vm.type(user + "\n")
        self.vm.until(lambda: "Password for" in self.console(), 10, 0.3, "the password prompt")
        self.vm.type("wrong-password\n")
        # sudo discards anything typed before its next prompt is up, so wait for the second prompt itself
        self.vm.until(lambda: "try again" in self.console() and self.console().count("Password for") >= 2, 15, 0.3, "the wrong password to be refused")
        self.check("a wrong password does not open the recovery tool", not tool())
        time.sleep(0.5)
        self.vm.type(self.acct["TEST_PASSWORD"] + "\n")
        self.vm.until(tool, 20, 0.5, "the recovery tool")
        self.check("an administrator's password opens the recovery tool", True)
        time.sleep(1)
        self.shot("recovery-menu")
        for _ in range(6):                                 # to "Show disks…"
            self.vm.key("down")
        self.vm.key("enter")
        time.sleep(1.5)
        self.shot("recovery-disks")
        self.check("recovery shows the disks", "vda" in self.console() and "Q returns" in self.console(), self.console()[-300:])
        self.vm.key("q")
        time.sleep(0.8)
        self.vm.key("up")                                  # the menu reopens on the same row: one up is "Rebuild the boot files…"
        self.vm.key("enter")
        self.vm.until(lambda: "Finished with status" in self.console(), 240, 2, "the boot files to be rebuilt")
        self.shot("recovery-boot")
        self.check("recovery can rebuild the boot files", "Finished with status 0" in self.console(), self.console()[-400:])
        self.vm.key("enter")
        time.sleep(0.8)
        for _ in range(5):                                 # up to "Go back to a snapshot…"; verify() made one, and changed a file after it
            self.vm.key("up")
        self.vm.key("enter")
        self.vm.until(lambda: "Made by the test" in self.console(), 20, 0.5, "the list of snapshots")
        self.shot("recovery-snapshots")
        rows = re.findall(r"20\d{6}-\d{6}", self.console())    # the system may have made others since, newest first
        ident = self.sh("ashref-snapshot list | grep 'Made by the test' | cut -d' ' -f1")
        for _ in range(rows.index(ident)):
            self.vm.key("down")
        self.vm.key("enter")
        self.vm.until(lambda: "Go back to this snapshot now" in self.console(), 10, 0.5, "the question")
        self.vm.key("enter")
        self.vm.until(lambda: "Press Enter" in self.console() and "Going back" in self.console(), 600, 2, "the snapshot to be put back")
        self.shot("recovery-back")
        self.check("recovery goes back to a snapshot", "Done. Press Enter to restart." in self.console() and self.sh("cat /etc/ashref-test-marker") == "before", self.console()[-400:])
        self.vm.key("enter")
        time.sleep(8)                                      # leave the guest alone while it goes down and comes back up
        if self.a.encrypt:
            self.unlock("unlock-after-recovery")
        self.vm.wait(180)
        # A normal start: the login screen, or the desktop where the account logs in automatically.
        up = self.session if self.a.autologin else self.greeter
        self.vm.until(lambda: "ashref-recovery" not in self.sh("cat /proc/cmdline") and up(), 90, 2, "a normal start after recovery")
        self.check("restarting from recovery returns to " + ("the desktop" if self.a.autologin else "the login screen"), True)
        self.vm.stop()
        print(f"recovery stage took {time.time() - t:.0f} s", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("install", "verify", "recovery", "safe", "all"))
    p.add_argument("--firmware", choices=("bios", "uefi", "secureboot"), default="bios")
    p.add_argument("--encrypt", action="store_true", help="encrypt the system drive")
    p.add_argument("--autologin", action="store_true", help="tick 'log in automatically' in the installer")
    p.add_argument("--from-icon", action="store_true", help="install: start the installer from the desktop icon instead of the Welcome window")
    p.add_argument("--fresh-nvram", action="store_true", help="verify: start with empty firmware settings (tests the fallback boot path)")
    a = p.parse_args()
    run = Run(a)
    try:
        if a.stage in ("install", "all"):
            run.install()
        if a.stage in ("verify", "all") and not run.failed:
            run.verify()
        if a.stage in ("recovery", "all") and not run.failed:
            run.recovery()
        if a.stage in ("safe", "all") and not run.failed:
            run.safe()
    except VMError as e:
        try:
            run.shot("error")
        except (OSError, VMError):
            pass                                           # the machine is already off
        print(f"FAIL  {e}", flush=True)
        run.failed.append(str(e))
    finally:
        if run.failed:
            print(f"\n{len(run.failed)} problem(s); screenshots are in {SHOTS}. The VM '{run.name}' is left "
                  f"{'running' if run.vm.running() else 'stopped'} for inspection.", flush=True)
        elif a.stage != "install" and run.vm.running():
            run.vm.stop(force=True)                        # a passed run leaves no machine behind for the next suite to share memory with
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
