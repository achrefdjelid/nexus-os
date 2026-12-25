#!/usr/bin/env python3
"""Run and drive an Ashref OS virtual machine with QEMU/KVM. No root privileges are needed.

Used by the developer ("boot the image and look at it") and by the tests in tests/vm, which import the VM class.

    tools/vm.py start [--uefi] [--secure-boot] [--disk FILE] [--no-iso] [--dev] [--gl] [--outputs 2]
    tools/vm.py wait | shot FILE | key super+a | type "text" | click X Y | sh 'command' | ush 'command' | stop

--dev boots the kernel directly with the `ashref.test` flag and shares this source tree with the guest, so a change
on the host is live in the guest after `tools/vm.py sync` instead of after an image rebuild.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".work"
OVMF = Path("/usr/share/OVMF")
USER_ENV = "PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games XDG_RUNTIME_DIR=/run/user/$(id -u {user}) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u {user})/bus WAYLAND_DISPLAY=wayland-1"
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0", "_": "minus", "+": "equal",
           "{": "bracket_left", "}": "bracket_right", ":": "semicolon", '"': "apostrophe", "<": "comma", ">": "dot", "?": "slash", "|": "backslash", "~": "grave_accent"}
PLAIN = {" ": "spc", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right", ";": "semicolon", "'": "apostrophe", ",": "comma",
         ".": "dot", "/": "slash", "\\": "backslash", "`": "grave_accent", "\n": "ret", "\t": "tab"}
ALIASES = {"super": "meta_l", "ctrl": "ctrl", "alt": "alt", "shift": "shift", "enter": "ret", "return": "ret", "escape": "esc", "space": "spc",
           "backspace": "backspace", "del": "delete", "pgup": "pgup", "pgdn": "pgdn", "print": "print"}


class VMError(Exception):
    pass


class VM:
    def __init__(self, name: str = "dev"):
        self.name = name
        self.dir = WORK / "vm" / name
        # Unix socket paths are limited to 107 bytes, so the sockets live in the short per-user runtime directory.
        self.run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/ashref-vm-{os.getuid()}") / "ashref-vm" / name
        self.size = (1280, 800)

    # --- lifecycle ---------------------------------------------------------------------------------------------
    def running(self) -> bool:
        try:
            pid = int((self.run / "pid").read_text())
            return Path(f"/proc/{pid}/cmdline").read_bytes().startswith(b"qemu-system")
        except (OSError, ValueError):
            return False

    def start(self, iso: Path | None, disk: Path | None = None, uefi: bool = False, secure_boot: bool = False, dev: bool = False, gl: bool = False,
              outputs: int = 1, memory: int = 2200, cpus: int = 4, append: str = "", boot_disk: bool = False, extra: tuple = ()) -> None:
        if self.running():
            raise VMError(f"VM '{self.name}' is already running")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.run.mkdir(parents=True, exist_ok=True, mode=0o700)
        for f in (self.run / "qmp.sock", self.run / "vnc.sock", self.run / "qga.sock", self.dir / "serial.log"):
            f.unlink(missing_ok=True)
        d, r = self.dir, self.run
        cmd = ["qemu-system-x86_64", "-name", f"ashref-{self.name}", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", str(cpus), "-m", str(memory),
               "-vnc", f"unix:{r}/vnc.sock",              # for watching: only a socket in the folder of this user
               "-daemonize", "-pidfile", str(r / "pid"), "-qmp", f"unix:{r}/qmp.sock,server=on,wait=off", "-serial", f"file:{d}/serial.log",
               "-chardev", f"socket,path={r}/qga.sock,server=on,wait=off,id=qga0", "-device", "virtio-serial-pci",
               "-device", "virtserialport,chardev=qga0,name=org.qemu.guest_agent.0",
               "-device", "qemu-xhci", "-device", "usb-tablet", "-device", "usb-kbd",
               "-netdev", "user,id=n0", "-device", "virtio-net-pci,netdev=n0", "-device", "intel-hda", "-device", "hda-duplex,audiodev=a0",
               "-audiodev", "none,id=a0", "-device", "virtio-rng-pci", "-rtc", "base=utc"]
        w, h = self.size
        if gl:
            cmd += ["-display", "egl-headless", "-device", f"virtio-vga-gl,xres={w},yres={h},max_outputs={outputs}"]
        else:
            cmd += ["-display", "none", "-device", f"virtio-vga,xres={w},yres={h},max_outputs={outputs}"]
        if uefi:
            code = OVMF / ("OVMF_CODE_4M.secboot.fd" if secure_boot else "OVMF_CODE_4M.fd")
            vars_ = d / "efivars.fd"
            if not vars_.exists():
                shutil.copy(OVMF / ("OVMF_VARS_4M.ms.fd" if secure_boot else "OVMF_VARS_4M.fd"), vars_)
            cmd += ["-machine", "smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on",
                    "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={code}", "-drive", f"if=pflash,format=raw,unit=1,file={vars_}"]
        if disk:
            cmd += ["-drive", f"file={disk},if=none,id=hd0,format=qcow2,discard=unmap", "-device", f"virtio-blk-pci,drive=hd0,bootindex={1 if boot_disk else 3}"]
        if iso:
            cmd += ["-drive", f"file={iso},if=none,id=cd0,media=cdrom,readonly=on,format=raw", "-device", "ide-cd,drive=cd0,bootindex=2"]
        if dev:
            kernel = WORK / "kernel"
            cmd += ["-kernel", str(kernel / "vmlinuz"), "-initrd", str(kernel / "initrd.img"),
                    "-append", f"boot=live noeject ashref.test console=ttyS0 {append}".strip(),
                    "-virtfs", f"local,path={ROOT},mount_tag=ashref-src,security_model=none,readonly=on"]
        cmd += extra                                       # further QEMU options, for instance more drives
        (d / "cmdline").write_text(" ".join(cmd))
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise VMError(f"QEMU did not start: {r.stderr.strip()}")

    def stop(self, force: bool = False) -> None:
        if not self.running():
            return
        pid = int((self.run / "pid").read_text())          # read first: QEMU removes the file when it ends
        try:
            self.qmp("quit" if force else "system_powerdown")
        except (OSError, VMError):
            force = True
        for _ in range(300 if not force else 30):
            if not Path(f"/proc/{pid}").exists():
                return
            time.sleep(0.1)
        try:
            self.qmp("quit")
        except (OSError, VMError):
            os.kill(pid, 15)

    # --- QEMU machine protocol: screen, keyboard, pointer --------------------------------------------------------
    def qmp(self, execute: str, **arguments):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(30)
            s.connect(str(self.run / "qmp.sock"))
            f = s.makefile("rw")
            f.readline()
            for msg in ({"execute": "qmp_capabilities"}, {"execute": execute, "arguments": arguments} if arguments else {"execute": execute}):
                f.write(json.dumps(msg) + "\n"); f.flush()
                while True:
                    line = f.readline()
                    if not line:
                        raise VMError("QEMU closed the connection")
                    reply = json.loads(line)
                    if "error" in reply:
                        raise VMError(reply["error"]["desc"])
                    if "return" in reply:
                        break
            return reply["return"]

    def screenshot(self, path: str | os.PathLike, head: int = 0) -> Path:
        path = Path(path).resolve()
        args = {"filename": str(path), "format": "png"}
        if head:
            args.update(device="/machine/peripheral-anon/device[7]", head=head)
        try:
            self.qmp("screendump", **args)
        except VMError as e:
            if "no surface" in str(e):   # a 3D-accelerated display has no picture the emulator can save: ask the compositor inside
                import base64
                path.write_bytes(base64.b64decode(self.ush("grim -t png /tmp/.ashref-shot.png && base64 -w0 /tmp/.ashref-shot.png", check=True)[1]))
                return path
            if not head:
                raise
            self.qmp("screendump", filename=str(path), format="png", device=self._video_device(), head=head)
        return path

    def _video_device(self) -> str:
        for item in self.qmp("qom-list", path="/machine/peripheral-anon"):
            if "virtio-vga" in item.get("type", ""):
                return "/machine/peripheral-anon/" + item["name"]
        raise VMError("no video device")

    def key(self, combo: str, hold_ms: int = 80) -> None:
        """Press a key or a combination such as 'super+a' or 'ctrl+alt+delete'."""
        names = [n for k in combo.split("+") for n in {"plus": ["shift", "equal"]}.get(k.lower(), [k])]
        keys = [{"type": "qcode", "data": ALIASES.get(k.lower(), k.lower())} for k in names]
        self.qmp("send-key", keys=keys, **{"hold-time": hold_ms})
        time.sleep(hold_ms / 1000 + 0.06)

    def type(self, text: str) -> None:
        for ch in text:
            if ch in SHIFTED:
                self.key("shift+" + SHIFTED[ch], 30)
            elif ch.isupper():
                self.key("shift+" + ch.lower(), 30)
            else:
                self.key(PLAIN.get(ch, ch), 30)

    def _events(self, *events) -> None:
        self.qmp("input-send-event", events=list(events))

    def move(self, x: int, y: int) -> None:
        w, h = self.size
        self._events({"type": "abs", "data": {"axis": "x", "value": int(x * 32767 / w)}}, {"type": "abs", "data": {"axis": "y", "value": int(y * 32767 / h)}})
        time.sleep(0.05)

    def button(self, down: bool, button: str = "left") -> None:
        self._events({"type": "btn", "data": {"down": down, "button": button}})
        time.sleep(0.05)

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        # The kernel drops absolute positions equal to the last one it saw, and a compositor started since then ignores
        # the first report it gets. Coming in from a little way off, in two steps, always ends with real motion.
        self.approach(x, y)
        for _ in range(count):
            self.button(True, button); self.button(False, button)

    def approach(self, x: int, y: int) -> None:
        w, h = self.size
        for d in (24, 6):
            self.move(x + d if x + d < w else x - d, y + d if y + d < h else y - d)
            time.sleep(0.06)
        self.move(x, y)

    def drag(self, x1: int, y1: int, x2: int, y2: int, steps: int = 12) -> None:
        self.approach(x1, y1)
        time.sleep(0.1)
        self.button(True)
        for i in range(1, steps + 1):
            self.move(x1 + (x2 - x1) * i // steps, y1 + (y2 - y1) * i // steps)
        self.button(False)

    def scroll(self, x: int, y: int, down: bool = True, ticks: int = 3) -> None:
        self.move(x, y)
        for _ in range(ticks):
            self.button(True, "wheel-down" if down else "wheel-up"); self.button(False, "wheel-down" if down else "wheel-up")

    # --- guest agent: commands inside the guest ------------------------------------------------------------------
    def qga(self, execute: str, timeout: float = 10, **arguments):
        """One guest-agent call. A guest that is starting, restarting or busy does not answer: that is a VMError,
        which wait() and until() treat as "not yet"."""
        try:
            return self._qga(execute, timeout, **arguments)
        except (OSError, ValueError) as e:
            raise VMError(f"the guest agent did not answer ({type(e).__name__})") from None

    def _qga(self, execute: str, timeout: float, **arguments):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(self.run / "qga.sock"))
            token = int(time.time() * 1000) % 2_000_000_000
            s.sendall(json.dumps({"execute": "guest-sync", "arguments": {"id": token}}).encode() + b"\n")
            f = s.makefile("r")
            while json.loads(f.readline()).get("return") != token:  # skip answers left over from an earlier, interrupted call
                pass
            s.sendall(json.dumps({"execute": execute, "arguments": arguments}).encode() + b"\n")
            reply = json.loads(f.readline())
            if "error" in reply:
                raise VMError(reply["error"]["desc"])
            return reply["return"]

    def wait(self, timeout: float = 240) -> float:
        """Wait until the guest agent answers, which means the system has booted. Returns the seconds waited."""
        start = time.time()
        while time.time() - start < timeout:
            if not self.running():
                raise VMError("the VM stopped while booting; see " + str(self.dir / "serial.log"))
            try:
                self.qga("guest-ping", timeout=3)
                return time.time() - start
            except (OSError, ValueError, VMError):
                time.sleep(1)
        raise VMError(f"no answer from the guest after {timeout:.0f} s")

    def sh(self, command: str, timeout: float = 120, check: bool = False, stdin: str | None = None) -> tuple[int, str]:
        """Run a shell command as root in the guest. Returns (exit status, combined output)."""
        args = {"path": "/bin/bash", "arg": ["-c", command + " 2>&1"], "capture-output": True}
        if stdin is not None:
            args["input-data"] = base64.b64encode(stdin.encode()).decode()
        pid = self.qga("guest-exec", **args)["pid"]
        end = time.time() + timeout
        while time.time() < end:
            st = self.qga("guest-exec-status", pid=pid)
            if st["exited"]:
                out = base64.b64decode(st.get("out-data", "")).decode(errors="replace")
                if check and st.get("exitcode"):
                    raise VMError(f"`{command}` failed ({st.get('exitcode')}): {out.strip()[-600:]}")
                return st.get("exitcode", -1), out
            time.sleep(0.15)
        raise VMError(f"`{command}` did not finish in {timeout:.0f} s")

    def ush(self, command: str, user: str = "ashref", **kw) -> tuple[int, str]:
        """Run a shell command as the desktop user, inside their graphical session."""
        env = USER_ENV.format(user=user)
        session = "eval \"$(systemctl --user show-environment 2>/dev/null | sed -nE 's/^((WAYFIRE_SOCKET|XDG_DATA_DIRS)=.*)/export \\1/p')\""
        script = f"cd ~; export {env} PYTHONPATH=/usr/lib/ashref; {session}\n{command}\n"
        return self.sh(f"runuser -u {user} -- bash -s", stdin=script, **kw)

    def app(self, name: str, *args: str) -> None:
        """Start an Ashref OS app the way the shell does: in its own scope inside the user's session."""
        import shlex
        argv = " ".join(shlex.quote(x) for x in ("ashref-app", name, *args))
        self.ush(f"setsid -f systemd-run --user --scope --quiet --collect --slice=app.slice -- {argv} > /tmp/app-{name}.log 2>&1 < /dev/null")

    def quit_apps(self, *names: str) -> None:
        pattern = "|".join(names) if names else "[a-z]+"
        self.ush(f"pkill -f '[a]shref\\.(apps\\.({pattern})|settings)' ; true")

    def shell(self, action: str = "", user: str = "ashref") -> dict:
        """Ask the desktop shell to do something, or (without an action) return its state."""
        dest = "org.ashrefos.Shell /org/ashrefos/Shell org.ashrefos.Shell"
        if action:
            self.ush(f"busctl --user call {dest} Do s {json.dumps(action)}", user=user, check=True)
            return {}
        _, out = self.ush(f"busctl --user --json=short call {dest} State", user=user, check=True)
        return json.loads(json.loads(out)["data"][0])

    def sync(self) -> None:
        """Dev mode: put the host's source tree in place of the installed copy and restart the session."""
        self.sh("mkdir -p /mnt/src && (mountpoint -q /mnt/src || mount -t 9p -o trans=virtio,ro,msize=262144 ashref-src /mnt/src)", check=True)
        self.sh("for p in /usr/lib/ashref/ashref:src/ashref /usr/share/ashref/css:data/css /usr/share/ashref/plugins:data/plugins /usr/share/ashref/icons:data/icons /usr/share/ashref/wallpapers:data/wallpapers /usr/share/ashref/brand:data/brand /usr/share/ashref/store:data/store /usr/share/ashref/styles:data/styles /usr/share/ashref/brave-pdf:data/brave-pdf /usr/share/ashref/share:data/share /usr/lib/ashref/llama:.work/llama; do "
                "mkdir -p ${p%%:*}; mountpoint -q ${p%%:*} || mount --bind /mnt/src/${p##*:} ${p%%:*}; done", check=True)
        self.sh("cp -r /mnt/src/data/icons/. /usr/share/icons/; touch /usr/share/icons/*/", check=True)       # beside what other packages have put there
        # Scripts, units and policy are plain files in the image: copy the current ones over them.
        self.sh("cd /mnt/src/packaging/desktop && for f in bin/*; do [ \"${f##*/}\" = ashref-recovery ] && install -m755 $f /usr/sbin/ || install -m755 $f /usr/bin/; done; "
                "install -m644 systemd-user/* /usr/lib/systemd/user/; install -m644 systemd-system/* /usr/lib/systemd/system/ 2>/dev/null; "
                "install -m644 polkit/*.policy /usr/share/polkit-1/actions/; install -m644 /mnt/src/data/applications/*.desktop /usr/share/applications/ 2>/dev/null; "
                "install -m755 misc/greeter-session misc/recovery-gate misc/refresh-bootloader misc/ashref-update misc/brave /usr/lib/ashref/; "
                "I=/mnt/src/packaging/installer/root; if [ -d /etc/calamares ]; then rm -rf /etc/calamares /usr/lib/ashref/calamares-modules; cp -r $I/etc/calamares /etc/; "
                "cp -r $I/usr/lib/ashref/calamares-modules /usr/lib/ashref/; install -m755 $I/usr/lib/ashref/installer-target $I/usr/lib/ashref/start-installer $I/usr/lib/ashref/live-setup /usr/lib/ashref/; "
                "install -D -m755 -t /usr/lib/ashref/installer-bin $I/usr/lib/ashref/installer-bin/*; "
                "sed -i \"s/@VERSION@/$(cat /mnt/src/VERSION)/g\" /etc/calamares/branding/ashref/branding.desc; fi; "
                "systemctl daemon-reload; for u in $(loginctl list-users --no-legend | awk '{print $2}'); do systemctl --user -M $u@ daemon-reload 2>/dev/null; done; true", check=True)

    def until(self, test, timeout: float = 20, every: float = 0.3, what: str = "condition"):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            try:
                last = test()
                if last:
                    return last
            except (VMError, KeyError, ValueError) as e:
                last = e
            time.sleep(every)
        raise VMError(f"timed out waiting for {what} (last: {last!r})")


if os.environ.get("ASHREF_VBOX") and __name__ != "__main__":
    from vbox import VBox as VM  # noqa: E402,F811


def main() -> int:
    global VM
    if os.environ.get("ASHREF_VBOX"):
        sys.modules["vm"] = sys.modules["__main__"]
        from vbox import VBox as VM
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", default="dev")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--iso", type=Path); s.add_argument("--no-iso", action="store_true"); s.add_argument("--disk", type=Path)
    s.add_argument("--uefi", action="store_true"); s.add_argument("--secure-boot", action="store_true"); s.add_argument("--dev", action="store_true")
    s.add_argument("--gl", action="store_true"); s.add_argument("--outputs", type=int, default=1); s.add_argument("--memory", type=int, default=2200)
    s.add_argument("--append", default=""); s.add_argument("--boot-disk", action="store_true")
    sub.add_parser("wait"); sub.add_parser("sync"); sub.add_parser("state")
    sub.add_parser("stop").add_argument("--force", action="store_true")
    x = sub.add_parser("shot"); x.add_argument("file"); x.add_argument("--head", type=int, default=0)
    sub.add_parser("key").add_argument("combo", nargs="+")
    sub.add_parser("type").add_argument("text")
    x = sub.add_parser("click"); x.add_argument("x", type=int); x.add_argument("y", type=int); x.add_argument("--button", default="left"); x.add_argument("--count", type=int, default=1)
    x = sub.add_parser("drag"); [x.add_argument(n, type=int) for n in ("x1", "y1", "x2", "y2")]
    x = sub.add_parser("move"); x.add_argument("x", type=int); x.add_argument("y", type=int)
    x = sub.add_parser("app"); x.add_argument("app"); x.add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("quit").add_argument("apps", nargs="*")
    sub.add_parser("sh").add_argument("command"); sub.add_parser("ush").add_argument("command"); sub.add_parser("do").add_argument("action")
    a = p.parse_args()
    vm = VM(a.name)
    try:
        if a.cmd == "start":
            iso = None if a.no_iso else (a.iso or sorted((ROOT / "out").glob("ashref-os-*.iso"))[-1])
            vm.start(iso, a.disk, a.uefi or a.secure_boot, a.secure_boot, a.dev, a.gl, a.outputs, a.memory, append=a.append, boot_disk=a.boot_disk)
        elif a.cmd == "wait":
            print(f"guest is up after {vm.wait():.0f} s")
        elif a.cmd == "sync":
            vm.sync()
        elif a.cmd == "state":
            print(json.dumps(vm.shell(), indent=1))
        elif a.cmd == "stop":
            vm.stop(a.force)
        elif a.cmd == "shot":
            print(vm.screenshot(a.file, a.head))
        elif a.cmd == "key":
            for c in a.combo:
                vm.key(c)
        elif a.cmd == "type":
            vm.type(a.text)
        elif a.cmd == "click":
            vm.click(a.x, a.y, a.button, a.count)
        elif a.cmd == "drag":
            vm.drag(a.x1, a.y1, a.x2, a.y2)
        elif a.cmd == "move":
            vm.move(a.x, a.y)
        elif a.cmd == "app":
            vm.app(a.app, *a.args)
        elif a.cmd == "quit":
            vm.quit_apps(*a.apps)
        elif a.cmd == "do":
            vm.shell(a.action)
        elif a.cmd in ("sh", "ush"):
            code, out = (vm.sh if a.cmd == "sh" else vm.ush)(a.command)
            sys.stdout.write(out)
            return code
    except (VMError, OSError) as e:
        print(f"vm: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
