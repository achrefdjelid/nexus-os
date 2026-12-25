#!/usr/bin/env python3
"""The update channel from end to end, on the image in out/ started in a virtual machine.

    tests/vm/updates.py

A throw-away signing key and a small web server on this computer stand in for the publisher. The test builds
Ashref OS's packages tied to that server, installs them in the running system (which is how a computer joins a channel),
then publishes newer versions. The desktop must announce the first one and install it from Settings when asked, with a
password; after that the daily update job is allowed to install the next ones by itself. Then the test plays
the attacker: a changed package file, a changed package list, a complete repository signed with someone else's key,
and a repository with the signature removed. None of those may be installed. Nothing outside this computer is
contacted, and the key used here is made for the test and signs nothing else.
"""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402
from vm import VM, VMError, WORK  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from desktop import demo_password  # noqa: E402

T = WORK / "update-test"
NAMES = ("ashref-desktop", "ashref-branding", "ashref-installer")
ONLY = ("-o Dir::Etc::sourcelist=/etc/apt/sources.list.d/ashref.sources -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0")


VBOX = bool(os.environ.get("ASHREF_VBOX"))        # the machine tools/vbox.py speaks to: switched on from the host, freshly started with the image
OFFER = (74, 264)       # the button in Settings > Updates, from the window's right and top edge
OFFER_IN_BAR = (840, 31)


class Updates:
    def __init__(self):
        if VBOX:
            from vbox import VBox
            self.vm = VBox("live")
        else:
            self.vm = VM("updates")
        self.failed, self.count, self.requests = [], 0, []
        self.iso = sorted((ROOT / "out").glob("ashref-os-*.iso"))[-1]
        self.base = (ROOT / "VERSION").read_text().strip()
        self.site, self.key, self.other = T / "site", T / "key", T / "other-key"

    def check(self, what: str, ok, detail: object = "") -> bool:
        self.count += 1
        print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"  [{str(detail).strip()[-700:]}]" if detail and not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)
        return bool(ok)

    # -- the publisher's side
    def prepare(self) -> None:
        shutil.rmtree(self.site, ignore_errors=True)
        for d in (T / "build", T / "next"):
            shutil.rmtree(d, ignore_errors=True)
        (self.site / "join").mkdir(parents=True)
        for home in (self.key, self.other):
            if not (home / "pubring.kbx").exists():
                release.make_key(home)
        (T / "keyring.gpg").write_bytes(release.public_key(self.key))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 9002 if VBOX else 0))
            self.port = s.getsockname()[1]
        self.url = f"http://10.0.2.2:{self.port}/repo"       # 10.0.2.2 is this computer as the virtual machine sees it
        env = os.environ | {"ASHREF_OUT": str(T / "build"), "ASHREF_VERSION": self.v(1), "ASHREF_UPDATE_URL": self.url,
                            "ASHREF_UPDATE_KEYRING": str(T / "keyring.gpg")}
        (T / "build").mkdir()
        done = subprocess.run([str(ROOT / "build/02-packages.sh")], env=env, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit("the packages could not be built:\n" + done.stdout[-2000:] + done.stderr[-2000:])
        self.built = {n: next((T / "build/packages").glob(f"{n}_*.deb")) for n in NAMES}
        for deb in self.built.values():
            shutil.copy(deb, self.site / "join")
        site = str(self.site)
        log = self.requests

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **kw):
                super().__init__(*a, directory=site, **kw)

            def log_message(self, fmt, *args):
                log.append(fmt % args)

        self.server = http.server.ThreadingHTTPServer(("0.0.0.0" if VBOX else "127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def v(self, n: int) -> str:
        return f"{self.base}+test{n}"

    def repack(self, deb: Path, version: str, out: Path) -> None:
        """The same package under a newer version number, as a later release would be."""
        tree = T / "repack"
        shutil.rmtree(tree, ignore_errors=True)
        subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        control.write_text(re.sub(r"^Version: .*$", f"Version: {version}", control.read_text(), flags=re.M))
        if (tree / "usr/share/ashref/VERSION").exists():
            (tree / "usr/share/ashref/VERSION").write_text(version + "\n")
        name = re.search(r"^Package: (.*)$", control.read_text(), re.M)[1]
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", str(tree), str(out / f"{name}_{version}.deb")], check=True, capture_output=True)
        shutil.rmtree(tree)

    def publish(self, n: int, key: Path | None = None, extra: bool = False) -> None:
        nxt = T / "next"
        shutil.rmtree(nxt, ignore_errors=True)
        nxt.mkdir()
        for deb in self.built.values():
            self.repack(deb, self.v(n), nxt)
        if extra:   # something that is not part of Ashref OS, offered by the same repository
            tree = T / "other"
            (tree / "DEBIAN").mkdir(parents=True)
            (tree / "DEBIAN/control").write_text("Package: zz-other\nVersion: 99\nArchitecture: all\nMaintainer: Test <t@example.invalid>\nDescription: not an Ashref OS package\n")
            subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(tree), str(nxt / "zz-other_99.deb")], check=True, capture_output=True)
            shutil.rmtree(tree)
        release.build_repo(key or self.key, nxt, self.site / "repo")
        # A signature is refused while it lies in the future. The virtual machine sets its clock from an emulated
        # chip that counts whole seconds, so it can be a moment behind this computer: let it pass the signing time.
        signed = time.time()
        self.vm.until(lambda: int(self.sh("date +%s")[1]) > signed + 1, 60, 0.5, "the virtual machine's clock to pass the signing time")

    # -- the computer's side
    def sh(self, command: str, timeout: float = 240) -> tuple[int, str]:
        return self.vm.sh(command, timeout=timeout)

    def versions(self) -> list[str]:
        return [self.sh(f"dpkg-query -W -f '${{Version}}' {n}")[1].strip() for n in NAMES]

    def candidate(self) -> str:
        m = re.search(r"Candidate: (\S+)", self.sh("apt-cache policy ashref-desktop")[1])
        return m[1] if m else ""

    def refresh(self) -> tuple[int, str]:
        """Fetch the channel's package list. APT exits with 0 even when a repository was refused, so the output counts too."""
        self.requests.clear()
        return self.sh(f"apt-get {ONLY} update")

    def daily_job(self) -> tuple[int, str]:
        """The system's own daily upgrade job, as its timer starts it. The stamp is removed so it runs again 'the next day'."""
        self.sh("rm -f /var/lib/apt/periodic/upgrade-stamp /var/lib/apt/periodic/unattended-upgrades-stamp")
        rc, out = self.sh("systemctl start apt-daily-upgrade.service", timeout=420)
        return rc, out + self.sh("tail -n 25 /var/log/unattended-upgrades/unattended-upgrades.log 2>/dev/null")[1]

    def channel(self) -> str:
        return self.vm.ush("python3 -c 'from ashref.core import updates; print(updates.channel())'")[1].strip()

    @staticmethod
    def image_channel() -> tuple[str, str] | None:
        """Address and key fingerprint of the channel the packages in out/ (and so the image) were built for, if any."""
        deb = sorted((ROOT / "out/packages").glob("ashref-desktop_*.deb"))[-1]
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["dpkg-deb", "-x", str(deb), tmp], check=True)
            source, keyring = Path(tmp) / "etc/apt/sources.list.d/ashref.sources", Path(tmp) / "usr/share/keyrings/ashref-archive-keyring.gpg"
            if not source.is_file():
                return None
            url = re.search(r"^URIs: (\S+)$", source.read_text(), re.M)[1]
            shown = subprocess.run(["gpg", "--show-keys", "--with-colons", str(keyring)], capture_output=True, text=True, check=True).stdout
            return url, re.search(r"^fpr:+([0-9A-F]{40}):", shown, re.M)[1]

    def notified(self, version: str, what: str) -> bool:
        return any(version in t and what in t for t in self.vm.shell()["notifications"])

    def wait_for(self, what: str, test, timeout: float = 30, detail=lambda: "") -> bool:
        try:
            self.vm.until(test, timeout, 1, what)
            return self.check(what, True)
        except VMError:
            return self.check(what, False, detail())

    def update(self) -> dict:
        return self.vm.shell()["update"]

    def daemon(self, call: str) -> tuple[int, str]:
        return self.sh(f"busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 {call}")

    def settings(self) -> tuple[int, int, int, int] | None:
        """Where the Settings window is."""
        out = self.vm.ush("python3 -c 'from ashref.core.wayfire import Wayfire; import json; print(json.dumps(Wayfire().views()))'")[1]
        for v in json.loads(out.strip().splitlines()[-1]):
            if v.get("mapped") and v.get("role") == "toplevel" and "settings" in v["app-id"].lower():
                g = v["geometry"]
                return g["x"], g["y"], g["width"], g["height"]
        return None

    def press_offer(self) -> None:
        """Click the button of the row about the new version, at the right end of the first row of the page."""
        x, y, w, _h = self.settings()
        self.vm.click(x + w - OFFER[0], y + OFFER[1])

    def shot(self, name: str) -> None:
        (WORK / "shots").mkdir(exist_ok=True)
        self.vm.screenshot(WORK / "shots" / f"update-{name}.png")

    def run(self) -> int:
        print(f"image: {self.iso.name}; packages under test: {self.base}", flush=True)
        self.prepare()
        fpr = release.fingerprint(self.key)
        if not VBOX:
            self.vm.stop(force=True)
            self.vm.start(self.iso, memory=2200)
        try:
            self.vm.wait(240)
            self.vm.until(lambda: self.vm.ush("systemctl --user is-active ashref-shell")[1].strip() == "active", 120, 1, "the desktop")
            self.steps(fpr)
        except VMError as e:
            self.check("the test ran to its end", False, e)
        finally:
            if not VBOX:
                self.vm.stop(force=True)
            self.server.shutdown()
            for home in (self.key, self.other):
                subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], capture_output=True)
        print(f"\n{self.count - len(self.failed)} of {self.count} checks passed" + ("" if not self.failed else "; failed: " + "; ".join(self.failed)))
        return 1 if self.failed else 0

    def steps(self, fpr: str) -> None:
        before = self.versions()
        print(f"      clock of the virtual machine against this computer: {int(self.sh('date +%s')[1]) - time.time():+.1f} s", flush=True)
        had_module = self.sh("test -f /usr/lib/ashref/ashref/core/updates.py")[0] == 0
        if had_module:
            own = self.image_channel()
            if own is None:
                self.check("the image as built follows no update channel", self.channel() == "None", self.channel())
            else:       # an image built for a channel: that channel is the real one, on the internet
                seen = self.channel()
                self.check(f"the image as built follows its channel, {own[0]}",
                           f"'url': '{own[0]}'" in seen and f"'fingerprint': '{own[1]}'" in seen and "'problem': ''" in seen, seen)
                rc, out = self.sh(f"apt-get {ONLY} update")
                self.check("that channel answers and its signed package list is accepted without warnings",
                           rc == 0 and not re.search(r"^[WE]:", out, re.M) and own[0].split("/")[2] in out, out)
                self.check("it offers exactly the version the image has, so nothing is pending", self.candidate() == before[0], (self.candidate(), before))
        # 1. Joining: install packages that were built for this channel.
        rc, out = self.sh("mkdir -p /tmp/join && cd /tmp/join && for f in " + " ".join(d.name for d in self.built.values()) +
                          f"; do curl -fsS -O http://10.0.2.2:{self.port}/join/$f || exit 9; done")
        self.check("the packages built for the channel can be fetched", rc == 0, out)
        rc, out = self.sh("cd /tmp/join && DEBIAN_FRONTEND=noninteractive dpkg -i --force-confnew *.deb", timeout=400)
        self.check(f"installing them over {before[0]} works", rc == 0 and self.versions() == [self.v(1)] * 3, out)
        seen = self.channel()
        self.check("the system now names the channel's address", f"'url': '{self.url}'" in seen, seen)
        self.check("the system names the channel's signing key and no problem", f"'fingerprint': '{fpr}'" in seen and "'problem': ''" in seen, seen)
        conf = self.sh("apt-config dump | grep -i 'Origins-Pattern'")[1]
        self.check("the daily job installs Debian's security updates, and new Ashref OS versions only when it is told to",
                   "origin=Ashref OS" not in conf and "label=Debian-Security" in conf, conf)
        self.sh("runuser -u ashref -- env XDG_RUNTIME_DIR=/run/user/$(id -u ashref) systemctl --user restart ashref-shell; sleep 6")   # as after signing in again
        self.check("the desktop runs from the new packages", "bars" in self.vm.shell(), "")
        # 2. A release is published. The computer finds and installs it by itself.
        self.publish(2, extra=True)
        rc, out = self.refresh()
        self.check("the channel's package list is fetched without warnings", rc == 0 and not re.search(r"^[WE]:", out, re.M), out)
        self.check("it really came from the channel's address", any("/repo/dists/stable/InRelease" in r for r in self.requests), self.requests[-5:])
        self.check("the newer version is offered", self.candidate() == self.v(2), self.candidate())
        other = self.sh("apt-cache policy zz-other")[1]
        rc, out = self.sh(f"apt-get {ONLY} install -y zz-other")
        self.check("a package that is not part of Ashref OS is never taken from the channel",
                   "Candidate: (none)" in other and rc != 0 and self.sh("dpkg -s zz-other")[0] != 0, other + out)
        rc, out = self.daily_job()
        self.check("the daily update job leaves the new version for the user to install", rc == 0 and self.versions() == [self.v(1)] * 3, out)
        # The desktop asks the channel itself, from the user's session and without a password.
        self.sh("rm -f /var/lib/ashref/update-checked")
        self.requests.clear()
        self.vm.shell("check-updates")
        self.wait_for("the desktop's own check reaches the channel", lambda: self.sh("test -f /var/lib/ashref/update-checked")[0] == 0, 40)
        self.check("it asked the channel and nothing else", any("/repo/dists/stable/InRelease" in r for r in self.requests), self.requests)
        self.wait_for("the desktop announces the new version with a notification", lambda: self.notified(self.v(2), "available"), 20, lambda: self.vm.shell()["notifications"])
        self.check("the taskbar offers it", self.update()["offer"] == self.v(2) and not self.update()["waiting"], self.update())
        self.shot("announced")
        self.vm.shell("restart")
        self.wait_for("restarting while an update waits asks first", lambda: "power-menu" in self.vm.shell()["open"], 10, lambda: self.vm.shell()["open"])
        self.shot("restart-question")
        self.vm.key("esc")
        rc, out = self.daemon("InstallUpdate")
        self.check("a live system refuses to install it and says why", rc != 0 and "live system" in out, out)
        # From here on the system takes itself for an installed one, and asks for passwords as an installed one does.
        self.sh("mount -t tmpfs none /run/live; rm -f /etc/polkit-1/rules.d/10-ashref-live.rules /etc/sudoers.d/ashref-live; sleep 2")
        # A snapshot links the files of /usr, but on the live system's overlay every link is a copy in memory. Too little room for one, then.
        self.sh("free=$(df --output=avail -k /var | tail -1); [ $free -gt 2900000 ] && fallocate -l $((free - 2900000))K /var/tmp/qa-room; true")
        self.vm.click(*OFFER_IN_BAR)
        self.wait_for("a click on the button in the bar opens Settings", self.settings, 30)
        self.check("and takes the notification away", not self.notified(self.v(2), "available"), self.vm.shell()["notifications"])
        time.sleep(5)
        self.shot("settings")
        rc, out = self.daemon("SetAskPassword b true")       # Settings > Security: ask before changes
        self.check("asking for the password can be switched on", rc == 0 and self.sh("test -s /etc/polkit-1/rules.d/39-ashref-ask.rules")[0] == 0, out)
        time.sleep(2)
        self.press_offer()
        time.sleep(4)
        self.shot("password")
        self.check("installing waits for the password", self.versions() == [self.v(1)] * 3)
        self.vm.type("not-the-password\n")
        time.sleep(5)
        self.check("a wrong password installs nothing", self.versions() == [self.v(1)] * 3 and not self.update()["installing"])
        self.sh("systemd-run -q --unit=qa-progress sh -c 'while sleep 0.1; do cat /var/lib/ashref/update-progress 2>/dev/null && echo; done > /tmp/progress.log'")
        self.vm.type(demo_password() + "\n")
        self.wait_for("the right password starts the installation", lambda: self.update()["installing"] or self.versions()[0] == self.v(2), 20)
        self.shot("installing")
        self.wait_for("the taskbar says that it is being installed", lambda: self.update()["installing"], 10)
        self.wait_for("all three packages are updated", lambda: self.versions() == [self.v(2)] * 3 and not self.update()["installing"], 180,
                      lambda: self.sh("journalctl -u ashref-update --no-pager | tail -n 20")[1])
        self.sh("systemctl stop qa-progress")
        seen = [json.loads(line) for line in self.sh("cat /tmp/progress.log")[1].splitlines() if line.startswith("{") and line.endswith("}")]
        parts = [s["percent"] for s in seen]
        self.check("the progress bar was fed all the way, and never went back", len(set(parts)) > 5 and parts == sorted(parts) and parts[-1] > 90, parts[::10])
        self.check("the update finished without an error", self.sh("systemctl show -p Result --value ashref-update")[1].strip() == "success"
                   and self.sh("test -e /var/lib/ashref/update-install-error")[0] != 0)
        self.check("the version on record is the new one", self.sh("cat /usr/share/ashref/VERSION")[1].strip() == self.v(2))
        self.wait_for("the desktop says that a new version was installed", lambda: self.notified(self.v(2), "installed"), 20, lambda: self.vm.shell()["notifications"])
        self.check("the taskbar asks for a restart", self.update() == {"offer": "", "waiting": True, "installing": False}, self.update())
        time.sleep(2)
        self.shot("installed")
        self.press_offer()
        self.wait_for("the button now asks whether to restart or shut down", lambda: "power-menu" in self.vm.shell()["open"], 10, lambda: self.vm.shell()["open"])
        self.vm.key("esc")
        self.vm.quit_apps()
        self.sh("runuser -u ashref -- env XDG_RUNTIME_DIR=/run/user/$(id -u ashref) systemctl --user restart ashref-shell; sleep 6")
        self.check("the desktop starts again on the updated system", self.vm.ush("systemctl --user is-active ashref-shell")[1].strip() == "active" and "bars" in self.vm.shell())
        self.check("nothing is offered any more", self.update() == {"offer": "", "waiting": False, "installing": False}, self.update())
        failed = self.sh("systemctl --failed --no-legend")[1].strip()
        self.check("no service failed during the update", failed == "", failed)
        rc, out = self.daemon("SetAutomaticVersions b true")
        conf = self.sh("apt-config dump | grep -i 'Origins-Pattern'")[1]
        self.check("the switch in Settings hands new versions to the daily job", rc == 0 and "origin=Ashref OS,label=Ashref OS" in conf, out + conf)
        old = T / "old-state"                              # a good, properly signed state that will be out of date
        shutil.rmtree(old, ignore_errors=True)
        shutil.copytree(self.site / "repo", old)
        # 3. A package file is changed on the server after it was signed.
        self.publish(3)
        deb = next((self.site / "repo/pool").rglob("ashref-desktop_*.deb"))
        data = bytearray(deb.read_bytes())
        data[len(data) // 2] ^= 0xff
        deb.write_bytes(bytes(data))
        self.refresh()
        rc, out = self.sh(f"apt-get {ONLY} install -y --only-upgrade ashref-desktop")
        self.check("a package changed after signing is refused when asked for by hand", rc != 0 and "Hash Sum mismatch" in out and self.versions()[0] == self.v(2), out)
        rc, out = self.daily_job()
        self.check("and the daily job does not install it either", self.versions()[0] == self.v(2), out)
        self.daemon("InstallUpdate")
        self.wait_for("the update started from Settings refuses it and keeps the reason", lambda: self.sh("grep . /var/lib/ashref/update-install-error")[0] == 0, 90)
        self.wait_for("the desktop reports it", lambda: any("wasn't installed" in t for t in self.vm.shell()["notifications"]), 15, lambda: self.vm.shell()["notifications"])
        self.check("the old version is still in place", self.versions() == [self.v(2)] * 3)
        self.sh("systemctl reset-failed ashref-update")
        # 4. The package list is changed without a new signature.
        self.publish(4)
        for f in (self.site / "repo/dists/stable/main/binary-amd64").iterdir():
            raw = bytearray(f.read_bytes())
            raw[len(raw) // 2] ^= 0xff
            f.write_bytes(bytes(raw))
        rc, out = self.refresh()
        self.check("a changed package list is refused", re.search(r"^[WE]:", out, re.M) and self.candidate() != self.v(4), out)
        # 5. A complete, consistent repository signed by somebody else.
        self.publish(5, key=self.other)
        rc, out = self.refresh()
        rc, said = self.daemon("CheckForUpdates")
        self.check("the desktop's check fails on it too and says so", rc != 0 and self.sh("grep . /var/lib/ashref/update-check-error")[0] == 0, said)
        self.check("a repository signed with another key is refused", re.search(r"^[WE]:.*(NO_PUBKEY|not signed|Missing key|signature)", out, re.M | re.I)
                   and self.candidate() != self.v(5), out)
        rc, job = self.daily_job()
        self.check("nothing from it is installed", self.versions() == [self.v(2)] * 3, job)
        # 6. The signature is taken away.
        self.publish(6)
        for name in ("InRelease", "Release.gpg"):
            (self.site / "repo/dists/stable" / name).unlink()
        rc, out = self.refresh()
        self.check("a repository without a signature is refused", re.search(r"^[WE]:", out, re.M) and self.candidate() != self.v(6), out)
        rc, job = self.daily_job()
        self.check("nothing from it is installed", self.versions() == [self.v(2)] * 3, job)
        # 7. The publisher puts a good release back: updates carry on.
        self.publish(7)
        rc, out = self.refresh()
        self.check("a properly signed release is accepted again afterwards", rc == 0 and not re.search(r"^[WE]:", out, re.M) and self.candidate() == self.v(7), out)
        rc, out = self.daily_job()
        self.check("and installed by the daily job, now that it may", rc == 0 and self.versions() == [self.v(7)] * 3, out)
        # 8. Somebody between the computer and the server plays back an old state, whose signature is good.
        shutil.rmtree(self.site / "repo")
        shutil.copytree(old, self.site / "repo")
        rc, out = self.refresh()
        self.check("an old state played back doesn't replace the newer one", self.candidate() == self.v(7), out)
        self.sh("rm -rf /var/lib/apt/lists/*")
        rc, out = self.refresh()
        rc, job = self.daily_job()
        self.check("and never brings an older version, even to a computer that forgot the newer list", self.versions() == [self.v(7)] * 3 and self.candidate() == self.v(7), out + job)


if __name__ == "__main__":
    sys.exit(Updates().run())
