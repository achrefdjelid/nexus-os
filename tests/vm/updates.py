#!/usr/bin/env python3
"""The update channel from end to end, on the image in out/ started in a virtual machine.

    tests/vm/updates.py

A throw-away signing key and a small web server on this computer stand in for the publisher. The test builds
NEXUS's packages tied to that server, installs them in the running system (which is how a computer joins a channel),
then publishes newer versions and lets the system's own daily update job fetch and install them. After that it plays
the attacker: a changed package file, a changed package list, a complete repository signed with someone else's key,
and a repository with the signature removed. None of those may be installed. Nothing outside this computer is
contacted, and the key used here is made for the test and signs nothing else.
"""
from __future__ import annotations

import http.server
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

T = WORK / "update-test"
NAMES = ("nexus-desktop", "nexus-branding", "nexus-installer")
ONLY = ("-o Dir::Etc::sourcelist=/etc/apt/sources.list.d/nexus.sources -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0")


class Updates:
    def __init__(self):
        self.vm, self.failed, self.count, self.requests = VM("updates"), [], 0, []
        self.iso = sorted((ROOT / "out").glob("nexus-os-*.iso"))[-1]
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
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://10.0.2.2:{self.port}/repo"       # 10.0.2.2 is this computer as the virtual machine sees it
        env = os.environ | {"NEXUS_OUT": str(T / "build"), "NEXUS_VERSION": self.v(1), "NEXUS_UPDATE_URL": self.url,
                            "NEXUS_UPDATE_KEYRING": str(T / "keyring.gpg")}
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

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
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
        if (tree / "usr/share/nexus/VERSION").exists():
            (tree / "usr/share/nexus/VERSION").write_text(version + "\n")
        name = re.search(r"^Package: (.*)$", control.read_text(), re.M)[1]
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", str(tree), str(out / f"{name}_{version}.deb")], check=True, capture_output=True)
        shutil.rmtree(tree)

    def publish(self, n: int, key: Path | None = None, extra: bool = False) -> None:
        nxt = T / "next"
        shutil.rmtree(nxt, ignore_errors=True)
        nxt.mkdir()
        for deb in self.built.values():
            self.repack(deb, self.v(n), nxt)
        if extra:   # something that is not part of NEXUS, offered by the same repository
            tree = T / "other"
            (tree / "DEBIAN").mkdir(parents=True)
            (tree / "DEBIAN/control").write_text("Package: zz-other\nVersion: 99\nArchitecture: all\nMaintainer: Test <t@example.invalid>\nDescription: not a NEXUS package\n")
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
        m = re.search(r"Candidate: (\S+)", self.sh("apt-cache policy nexus-desktop")[1])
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
        return self.vm.ush("python3 -c 'from nexus.core import updates; print(updates.channel())'")[1].strip()

    @staticmethod
    def image_channel() -> tuple[str, str] | None:
        """Address and key fingerprint of the channel the packages in out/ (and so the image) were built for, if any."""
        deb = sorted((ROOT / "out/packages").glob("nexus-desktop_*.deb"))[-1]
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["dpkg-deb", "-x", str(deb), tmp], check=True)
            source, keyring = Path(tmp) / "etc/apt/sources.list.d/nexus.sources", Path(tmp) / "usr/share/keyrings/nexus-archive-keyring.gpg"
            if not source.is_file():
                return None
            url = re.search(r"^URIs: (\S+)$", source.read_text(), re.M)[1]
            shown = subprocess.run(["gpg", "--show-keys", "--with-colons", str(keyring)], capture_output=True, text=True, check=True).stdout
            return url, re.search(r"^fpr:+([0-9A-F]{40}):", shown, re.M)[1]

    def notified(self, version: str) -> bool:
        return any(version in t for t in self.vm.shell()["notifications"])

    def run(self) -> int:
        print(f"image: {self.iso.name}; packages under test: {self.base}", flush=True)
        self.prepare()
        fpr = release.fingerprint(self.key)
        self.vm.stop(force=True)
        self.vm.start(self.iso, memory=2200)
        try:
            self.vm.wait(240)
            self.vm.until(lambda: self.vm.ush("systemctl --user is-active nexus-shell")[1].strip() == "active", 120, 1, "the desktop")
            self.steps(fpr)
        except VMError as e:
            self.check("the test ran to its end", False, e)
        finally:
            self.vm.stop(force=True)
            self.server.shutdown()
            for home in (self.key, self.other):
                subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], capture_output=True)
        print(f"\n{self.count - len(self.failed)} of {self.count} checks passed" + ("" if not self.failed else "; failed: " + "; ".join(self.failed)))
        return 1 if self.failed else 0

    def steps(self, fpr: str) -> None:
        before = self.versions()
        print(f"      clock of the virtual machine against this computer: {int(self.sh('date +%s')[1]) - time.time():+.1f} s", flush=True)
        had_module = self.sh("test -f /usr/lib/nexus/nexus/core/updates.py")[0] == 0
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
        self.check("the daily job may install NEXUS's packages, and Debian's security updates as before",
                   "origin=NEXUS OS,label=NEXUS OS" in conf and "label=Debian-Security" in conf, conf)
        self.sh("runuser -u nexus -- env XDG_RUNTIME_DIR=/run/user/$(id -u nexus) systemctl --user restart nexus-shell; sleep 6")   # as after signing in again
        self.check("the desktop runs from the new packages", "docks" in self.vm.shell(), "")
        # 2. A release is published. The computer finds and installs it by itself.
        self.publish(2, extra=True)
        rc, out = self.refresh()
        self.check("the channel's package list is fetched without warnings", rc == 0 and not re.search(r"^[WE]:", out, re.M), out)
        self.check("it really came from the channel's address", any("/repo/dists/stable/InRelease" in r for r in self.requests), self.requests[-5:])
        self.check("the newer version is offered", self.candidate() == self.v(2), self.candidate())
        other = self.sh("apt-cache policy zz-other")[1]
        rc, out = self.sh(f"apt-get {ONLY} install -y zz-other")
        self.check("a package that is not part of NEXUS is never taken from the channel",
                   "Candidate: (none)" in other and rc != 0 and self.sh("dpkg -s zz-other")[0] != 0, other + out)
        rc, out = self.daily_job()
        self.check("the daily update job installs the new version of all three packages", rc == 0 and self.versions() == [self.v(2)] * 3, out)
        self.check("the version on record is the new one", self.sh("cat /usr/share/nexus/VERSION")[1].strip() == self.v(2))
        try:
            self.vm.until(lambda: self.notified(self.v(2)), 15, 1, "the notification")
            said = True
        except VMError:
            said = False
        self.check("the desktop says that a new version was installed", said, self.vm.shell()["notifications"])
        self.sh("runuser -u nexus -- env XDG_RUNTIME_DIR=/run/user/$(id -u nexus) systemctl --user restart nexus-shell; sleep 6")
        self.check("the desktop starts again on the updated system", self.vm.ush("systemctl --user is-active nexus-shell")[1].strip() == "active" and "docks" in self.vm.shell())
        failed = self.sh("systemctl --failed --no-legend")[1].strip()
        self.check("no service failed during the update", failed == "", failed)
        # 3. A package file is changed on the server after it was signed.
        self.publish(3)
        deb = next((self.site / "repo/pool").rglob("nexus-desktop_*.deb"))
        data = bytearray(deb.read_bytes())
        data[len(data) // 2] ^= 0xff
        deb.write_bytes(bytes(data))
        self.refresh()
        rc, out = self.sh(f"apt-get {ONLY} install -y --only-upgrade nexus-desktop")
        self.check("a package changed after signing is refused when asked for by hand", rc != 0 and "Hash Sum mismatch" in out and self.versions()[0] == self.v(2), out)
        rc, out = self.daily_job()
        self.check("and the daily job does not install it either", self.versions()[0] == self.v(2), out)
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
        self.check("and installed by the daily job", rc == 0 and self.versions() == [self.v(7)] * 3, out)


if __name__ == "__main__":
    sys.exit(Updates().run())
