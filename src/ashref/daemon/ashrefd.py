"""ashrefd: the only Ashref OS component that runs as root.

A small D-Bus service (org.ashrefos.System1) started on demand. Every method that changes something asks polkit first,
validates its arguments, calls the standard Debian tool with an argument list (never a shell), and appends the outcome
to /var/log/ashref/audit.log. It exits after a few idle minutes.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import pwd
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi
gi.require_version("Polkit", "1.0")
from gi.repository import Gio, GLib, Polkit  # noqa: E402

from ..core import autologin, guardian, looks, makers, security, sensors, sets, snapshots, updates, validate  # noqa: E402
from ..core.config import ACCENTS  # noqa: E402
from ..core.log import setup  # noqa: E402

NAME, PATH, IFACE = "org.ashrefos.System1", "/org/ashrefos/System1", "org.ashrefos.System1"
AUDIT = Path(os.environ.get("ASHREF_AUDIT_LOG", "/var/log/ashref/audit.log"))
AUTO_UPGRADES = Path("/etc/apt/apt.conf.d/20auto-upgrades")
UPDATE_STATE = Path("/") / updates.STATE
LOGIN_LOOK = Path("/var/lib/ashref/login-look.json")      # read by the login screen
AUTO_VERSIONS = Path("/") / updates.AUTOMATIC
EVERYDAY = Path("/usr/share/polkit-1/rules.d/40-ashref-everyday.rules")   # what an administrator may do without the password
ASK = Path("/") / security.ASK_RULE                       # exists when the password is wanted for those things too
CHANNEL_ONLY = ["-o", f"Dir::Etc::sourcelist=/{updates.SOURCE}", "-o", "Dir::Etc::sourceparts=-", "-o", "APT::Get::List-Cleanup=0",
                "-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=", "-o", "APT::Update::Error-Mode=any",
                "-o", "Acquire::http::Timeout=20", "-o", "Acquire::https::Timeout=20"]
IDLE_EXIT = 180
ACTIONS = {
    "firewall": "org.ashrefos.system.firewall", "users": "org.ashrefos.system.users",
    "own-password": "org.ashrefos.system.own-password", "updates": "org.ashrefos.system.updates",
    "check-updates": "org.ashrefos.system.check-updates", "login-look": "org.ashrefos.system.login-look", "install-update": "org.ashrefos.system.install-update",
    "ask-more": "org.ashrefos.system.ask-more", "ask-less": "org.ashrefos.system.ask-less", "repair": "org.ashrefos.system.repair", "audit": "org.ashrefos.system.audit",
    "snapshots": "org.ashrefos.system.snapshots", "devices": "org.ashrefos.system.devices", "makers": "org.ashrefos.system.makers",
    "sets": "org.ashrefos.system.sets", "share": "org.ashrefos.system.share", "containers": "org.ashrefos.system.containers",
}
XML = f"""<node><interface name="{IFACE}">
  <method name="GetFirewall"><arg type="s" direction="out"/></method>
  <method name="OpenShare"/>
  <method name="CloseShare"/>
  <method name="SetFirewallEnabled"><arg type="b" direction="in"/></method>
  <method name="AddFirewallRule"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="DeleteFirewallRule"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="CreateUser"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="DeleteUser"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="SetAdministrator"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="SetPassword"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="SetAutomaticLogin"><arg type="s" direction="in"/></method>
  <method name="GetAutomaticUpdates"><arg type="b" direction="out"/></method>
  <method name="SetAutomaticUpdates"><arg type="b" direction="in"/></method>
  <method name="CheckForUpdates"/>
  <method name="SetLoginLook"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="InstallUpdate"/>
  <method name="SetAutomaticVersions"><arg type="b" direction="in"/></method>
  <method name="SetAskPassword"><arg type="b" direction="in"/></method>
  <method name="RepairPackages"><arg type="s" direction="out"/></method>
  <method name="ListSnapshots"><arg type="s" direction="out"/></method>
  <method name="SnapshotSize"><arg type="t" direction="out"/></method>
  <method name="SnapshotChanges"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="CreateSnapshot"><arg type="s" direction="in"/></method>
  <method name="DeleteSnapshot"><arg type="s" direction="in"/></method>
  <method name="RestoreSnapshot"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="CancelRestore"/>
  <method name="SetMaker"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="ChangeSets"><arg type="as" direction="in"/><arg type="b" direction="in"/></method>
  <method name="SetContainerAccess"><arg type="b" direction="in"/></method>
  <method name="SetSensor"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
  <method name="InspectSystem"><arg type="s" direction="out"/></method>
  <method name="GetSecurityEvents"><arg type="i" direction="in"/><arg type="s" direction="out"/></method>
  <method name="CheckIntegrity"><arg type="s" direction="out"/></method>
  <method name="GetAuditLog"><arg type="i" direction="in"/><arg type="s" direction="out"/></method>
</interface></node>"""
log = logging.getLogger("ashrefd")


class Failure(Exception):
    """An expected problem whose text is safe to show to the user."""


def run(argv: list[str], stdin: str | None = None, timeout: int = 60) -> str:
    p = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, umask=0o022,
                       env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"})
    if p.returncode:
        text = (p.stderr or p.stdout).strip()
        raise Failure(text.splitlines()[-1] if text else f"{argv[0]} failed ({p.returncode})")
    return p.stdout


def note(path: Path, text: str) -> None:
    """Write a small file that every user may read, in one step."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.chmod(0o644)
    tmp.rename(path)


def audit(uid: int, action: str, detail: dict, result: str) -> None:
    try:
        who = pwd.getpwuid(uid).pw_name
    except KeyError:
        who = str(uid)
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "user": who, "action": action, "detail": detail, "result": result}
    log.info("audit: %s", json.dumps(entry))
    AUDIT.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    fd = os.open(AUDIT, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def parse_ufw(added: str) -> list[dict]:
    """Parse `ufw show added`, whose lines look like 'ufw allow 22/tcp'."""
    out = []
    for m in re.finditer(r"^ufw (allow|deny) (\d+)/(tcp|udp)$", added, re.M):
        out.append({"action": m[1], "port": int(m[2]), "proto": m[3]})
    return out


class Service:
    """The operations. Method names match the D-Bus interface; the first argument is the caller's uid."""

    # -- firewall
    def GetFirewall(self, uid):
        status = run(["ufw", "status", "verbose"])
        added = run(["ufw", "show", "added"])
        return json.dumps({"enabled": "Status: active" in status, "rules": parse_ufw(added), "phone": f"port {sets.PHONE_PORTS} " in added})

    def SetFirewallEnabled(self, uid, on):
        run(["ufw", "--force", "enable"] if on else ["ufw", "disable"])

    def AddFirewallRule(self, uid, port, proto, action):
        port, proto, action = validate.firewall_rule(port, proto, action)
        run(["ufw", action, f"{port}/{proto}"])

    def DeleteFirewallRule(self, uid, port, proto, action):
        port, proto, action = validate.firewall_rule(port, proto, action)
        run(["ufw", "--force", "delete", action, f"{port}/{proto}"])

    # -- Quick Share: one port, for the local network only, and only while its window is open
    def OpenShare(self, uid):
        """The rules go straight into ufw's own chain and into no file: whatever happens, they are gone after a restart."""
        if "Status: active" not in run(["ufw", "status"]):
            return
        self.CloseShare(uid)
        try:
            for tool, rule in sets.share_rules():
                run([tool, "-I", *rule])
        except Exception:                                # half a door is none
            self.CloseShare(uid)
            raise

    def CloseShare(self, uid):
        for tool, rule in sets.share_rules():
            subprocess.run([tool, "-D", *rule], capture_output=True, timeout=20)      # fails when there is none, which is just as well

    # -- users
    @staticmethod
    def _regular(name: str) -> pwd.struct_passwd:
        try:
            entry = pwd.getpwnam(validate.username(name))
        except KeyError:
            raise Failure(f"There is no user named “{name}”.") from None
        if not 1000 <= entry.pw_uid < 60000:
            raise Failure("System accounts can't be changed here.")
        return entry

    @staticmethod
    def _admins() -> set[str]:
        import grp
        return set(grp.getgrnam("sudo").gr_mem)

    def CreateUser(self, uid, name, full_name, password, admin):
        validate.username(name)
        full_name = validate.full_name(full_name)
        validate.password(password, name)
        try:
            pwd.getpwnam(name)
            raise Failure(f"“{name}” already exists.")
        except KeyError:
            pass
        run(["useradd", "--create-home", "--shell", "/bin/bash", "--comment", full_name, name])
        try:
            os.chmod(pwd.getpwnam(name).pw_dir, 0o700)
            run(["chpasswd"], stdin=f"{name}:{password}\n")
            groups = ["audio", "video", "plugdev", "netdev", "bluetooth"] + (["sudo"] if admin else [])
            run(["usermod", "-aG", ",".join(groups), name])
        except Exception:
            run(["userdel", "--remove", name])
            raise

    def DeleteUser(self, uid, name, remove_files):
        entry = self._regular(name)
        if entry.pw_uid == uid:
            raise Failure("You can't delete the account you're using.")
        if self._admins() == {name}:
            raise Failure("This is the only administrator.")
        if subprocess.run(["pgrep", "-u", str(entry.pw_uid)], capture_output=True).returncode == 0:
            raise Failure(f"{name} is still signed in.")
        run(["userdel", *(["--remove"] if remove_files else []), name])

    def SetAdministrator(self, uid, name, admin):
        self._regular(name)
        if not admin and self._admins() == {name}:
            raise Failure("This is the only administrator.")
        run(["gpasswd", "--add" if admin else "--delete", name, "sudo"])

    def SetPassword(self, uid, name, password):
        self._regular(name)
        validate.password(password, name)
        run(["chpasswd"], stdin=f"{name}:{password}\n")
        try:        # a pause after wrong passwords ends with the new password, so that it works at once
            run(["faillock", "--conf", security.FAILLOCK_CONF, "--user", name, "--reset"])
        except (Failure, OSError, subprocess.TimeoutExpired) as e:
            log.info("the count of wrong passwords for %s was not cleared: %s", name, e)

    def SetAutomaticLogin(self, uid, name):
        """Log `name` in without a password when the computer starts; "" always shows the login screen."""
        if name:
            self._regular(name)
        try:
            autologin.set_user(name)
        except (OSError, ValueError) as e:
            raise Failure(f"The login screen's settings couldn't be changed: {e}") from None

    # -- updates and repair
    def GetAutomaticUpdates(self, uid):
        try:
            return 'Unattended-Upgrade "1"' in AUTO_UPGRADES.read_text()
        except FileNotFoundError:
            return False

    def SetAutomaticUpdates(self, uid, on):
        n = int(on)
        tmp = AUTO_UPGRADES.with_suffix(".tmp")
        tmp.write_text(f'APT::Periodic::Update-Package-Lists "{n}";\nAPT::Periodic::Unattended-Upgrade "{n}";\n')
        tmp.chmod(0o644)
        tmp.rename(AUTO_UPGRADES)

    def CheckForUpdates(self, uid):
        """Ask the Ashref OS update channel, and only that, what it offers. APT keeps nothing whose signature is wrong."""
        if not updates.channel():
            raise Failure("This copy of Ashref OS was built without an update channel.")
        UPDATE_STATE.mkdir(parents=True, exist_ok=True)
        for wait in (3, 6, 12, 0):
            try:
                run(["apt-get", *CHANNEL_ONLY, "update"], timeout=120)
                break
            except (Failure, subprocess.TimeoutExpired) as e:
                if wait and "lock" in str(e).lower():       # another program is refreshing the package lists
                    time.sleep(wait)
                    continue
                note(UPDATE_STATE / updates.CHECK_ERROR, str(e))
                raise Failure(f"The update channel couldn't be checked: {e}") from None
        (UPDATE_STATE / updates.CHECK_ERROR).unlink(missing_ok=True)
        note(UPDATE_STATE / updates.CHECKED, "")

    def InstallUpdate(self, uid):
        """Start installing the newest Ashref OS packages. The work is done by a unit of its own, because the new packages
        restart this service halfway through."""
        if updates.live():
            raise Failure("The live system can't be updated. Install Ashref OS on a drive first.")
        (UPDATE_STATE / updates.INSTALL_ERROR).unlink(missing_ok=True)
        run(["systemctl", "start", "--no-block", updates.UNIT])

    def SetAutomaticVersions(self, uid, on):
        """Whether the daily job installs new versions of Ashref OS by itself, or leaves them for the user to start."""
        if on:
            note(AUTO_VERSIONS, '// Written by Settings > Updates: install new versions of Ashref OS without asking.\n'
                                'Unattended-Upgrade::Origins-Pattern { "origin=Ashref OS,label=Ashref OS"; };\n')
        else:
            AUTO_VERSIONS.unlink(missing_ok=True)

    def SetAskPassword(self, uid, on):
        """Whether everyday changes (updates, software, firewall, network, clock) ask for the password."""
        asked = Path("/") / security.ASKED              # the folder of the rules cannot be read by everyone
        if on:
            rule = EVERYDAY.read_text("utf-8")
            if "polkit.Result.YES" not in rule:
                raise Failure("The rule for everyday changes isn't the one that came with the system.")
            note(ASK, "// Written by Settings > Security. A copy of 40-ashref-everyday.rules that asks.\n" + rule.replace("polkit.Result.YES", "polkit.Result.AUTH_ADMIN_KEEP"))
            asked.parent.mkdir(parents=True, exist_ok=True)
            note(asked, "")
        else:
            ASK.unlink(missing_ok=True)
            asked.unlink(missing_ok=True)

    def RepairPackages(self, uid):
        out = run(["dpkg", "--configure", "-a"], timeout=1800)
        out += run(["apt-get", "--yes", "--fix-broken", "install"], timeout=1800)
        return out[-4000:]

    def SetLoginLook(self, uid, template, accent):
        """Let the login screen wear a template of the desktop. Only the names of designs that come with the system are taken."""
        if template not in looks.LOOKS or accent not in ACCENTS:
            raise Failure("There is no such design.")
        LOGIN_LOOK.parent.mkdir(parents=True, exist_ok=True)
        note(LOGIN_LOOK, json.dumps({"template": template, "accent": accent}))

    # -- snapshots of the system
    @staticmethod
    def _installed():
        if updates.live():
            raise Failure("The live system keeps no snapshots. Install Ashref OS on a drive first.")
        return snapshots.Snapshots()

    def ListSnapshots(self, uid):
        store = snapshots.Snapshots()
        return json.dumps({"all": [] if updates.live() else store.all(), "planned": (store.planned() or {}).get("id", ""), "live": updates.live()})

    def SnapshotSize(self, uid):
        return Size(self._installed().size())

    def SnapshotChanges(self, uid, ident):
        return json.dumps(self._installed().changes(ident))

    def CreateSnapshot(self, uid, title):
        self._installed().create("manual", title)

    def DeleteSnapshot(self, uid, ident):
        self._installed().delete(ident)

    def RestoreSnapshot(self, uid, ident, desktops):
        """Get ready to go back; it is done while the computer starts the next time."""
        self._installed().plan(ident, desktops)

    def CancelRestore(self, uid):
        self._installed().cancel()

    # -- programs from their makers' own archives
    def SetMaker(self, uid, name, on):
        """Add the archive of VS Code or Chrome before the Store installs it; take it away after it was removed."""
        try:
            makers.switch(name, on)
        except RuntimeError as e:
            raise Failure(str(e)) from None

    # -- optional parts: tools for developers, NVIDIA's driver, the link to a phone
    def ChangeSets(self, uid, names, on):
        """Start installing or removing sets of programs whose contents are fixed in ashref.core.sets."""
        if updates.live():
            raise Failure("The live system can't be extended. Install Ashref OS on a drive first.")
        names = sets.check(names)
        if subprocess.run(["systemctl", "is-active", "--quiet", sets.UNIT]).returncode == 0 or sets.busy() and self._starting():
            raise Failure("Something is being installed already. Wait until it is done.")
        sets.write(sets.WANTED, json.dumps({"names": names, "on": bool(on)}))
        sets.write(sets.STATE, json.dumps({"names": names, "on": bool(on), "phase": "download", "share": 0.0, "error": "", "code": "", "restart": False, "time": time.time()}))
        run(["systemctl", "start", "--no-block", sets.UNIT])

    @staticmethod
    def _starting() -> bool:
        p = subprocess.run(["systemctl", "show", "--property=ActiveState", "--value", sets.UNIT], capture_output=True, text=True)
        return p.stdout.strip() in ("activating", "reloading")

    def SetContainerAccess(self, uid, on):
        """Let the caller use Docker without sudo. Whoever may do that can become root, hence the password."""
        name = pwd.getpwuid(uid).pw_name
        self._regular(name)
        if on:
            run(["groupadd", "--system", "--force", "docker"])
        run(["gpasswd", "--add" if on else "--delete", name, "docker"])

    # -- camera and microphone
    def SetSensor(self, uid, name, on):
        """Let everybody use the camera or the microphones of this computer, or nobody."""
        sensors.switch(name, on)
        run(["udevadm", "control", "--reload"])
        for args in sensors.triggers(name):
            run(["udevadm", "trigger", "--settle", *args])
        sensors.settle(name, on)

    # -- for the Security Center; these three only read
    def InspectSystem(self, uid):
        return json.dumps(guardian.inspect())

    def GetSecurityEvents(self, uid, days):
        return json.dumps(guardian.events(max(1, min(days, 90))))

    def CheckIntegrity(self, uid):
        """Every file that came with a package, against the sums the package brought. Reads the whole system: takes a minute or more."""
        p = subprocess.run(["dpkg", "--verify"], capture_output=True, text=True, errors="replace", timeout=1800, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})
        if p.returncode not in (0, 1):                 # 1: something differs
            raise Failure("The files could not be checked")
        return json.dumps(guardian.parse_verify(p.stdout))

    def GetAuditLog(self, uid, limit):
        if not AUDIT.exists():
            return "[]"
        lines = AUDIT.read_text("utf-8", "replace").splitlines()[-max(1, min(limit, 1000)):]
        return "[" + ",".join(l for l in lines if l.startswith("{")) + "]"


OPEN = {"GetFirewall", "GetAutomaticUpdates", "ListSnapshots"}  # read-only and free of personal data
ALONGSIDE = {"InspectSystem", "GetSecurityEvents", "CheckIntegrity", "CheckForUpdates", "SnapshotSize", "SnapshotChanges"}                # waits for the network, so other calls do not wait for it
ROUTINE = {"InspectSystem", "GetSecurityEvents", "CheckIntegrity", "GetAuditLog", "CheckForUpdates", "SetLoginLook", "SnapshotSize", "SnapshotChanges"}   # changes nothing worth a line in the audit log

# Before these the system is put into a snapshot, at most one an hour.
WEIGHTY = {"SetFirewallEnabled": "the firewall", "AddFirewallRule": "the firewall", "DeleteFirewallRule": "the firewall", "SetAutomaticLogin": "the automatic sign-in",
           "SetAutomaticUpdates": "the updates", "SetAutomaticVersions": "the updates", "SetAskPassword": "when the password is asked for", "RepairPackages": "the packages (repair)"}


class Size(int):
    """A number of bytes, which can be larger than D-Bus's usual whole number."""


def keep_a_way_back(method: str) -> None:
    if method in WEIGHTY and not updates.live():
        store = snapshots.Snapshots()
        try:
            if not store.recent():
                store.create("settings", f"Before changing {WEIGHTY[method]}")
        except (snapshots.Problem, OSError, subprocess.SubprocessError) as e:
            log.warning("no snapshot before %s: %s", method, e)      # the change itself is still wanted


def action_for(method: str, uid: int, args: tuple) -> str | None:
    if method in OPEN:
        return None
    if method == "SetPassword":
        try:
            own = pwd.getpwnam(args[0]).pw_uid == uid
        except KeyError:
            own = False
        return ACTIONS["own-password" if own else "users"]
    if method == "SetAskPassword":                       # more protection is free, less of it is not
        return ACTIONS["ask-more" if args[0] else "ask-less"]
    if "Snapshot" in method or method == "CancelRestore":
        return ACTIONS["snapshots"]
    if method == "SetSensor":
        return ACTIONS["devices"]
    if method == "ChangeSets":
        return ACTIONS["sets"]
    if method == "SetContainerAccess":
        return ACTIONS["containers"]
    if method == "SetMaker":
        return ACTIONS["makers"]
    if method in ("OpenShare", "CloseShare"):
        return ACTIONS["share"]
    if "Firewall" in method:
        return ACTIONS["firewall"]
    if method in ("GetAuditLog", "InspectSystem", "GetSecurityEvents", "CheckIntegrity"):
        return ACTIONS["audit"]
    return ACTIONS[{"SetAutomaticUpdates": "updates", "SetAutomaticVersions": "updates", "CheckForUpdates": "check-updates", "SetLoginLook": "login-look",
                    "InstallUpdate": "install-update", "RepairPackages": "repair"}.get(method, "users")]


def redact(method: str, args: tuple) -> dict:
    """Arguments for the audit log. Passwords are never logged."""
    if method == "SetPassword":
        return {"user": args[0]}
    if method == "CreateUser":
        return {"user": args[0], "administrator": args[3]}
    return {"args": list(args)}


class Daemon:
    def __init__(self, bus_type=Gio.BusType.SYSTEM):
        self.service, self.loop, self.last, self.busy = Service(), GLib.MainLoop(), time.monotonic(), 0
        self.lock, self.checking, self.reading = threading.Lock(), threading.Lock(), threading.Lock()
        self.door = threading.Lock()                       # for the firewall's rules and self.sharing; taken after self.lock, never before
        self.sharing: dict[str, int] = {}                  # who has the door of Quick Share open -> the watch on their connection
        try:                                               # a door from before a restart, which nobody watches any more
            self.service.CloseShare(0)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("the door of Quick Share was not checked: %s", e)
        self.owner = Gio.bus_own_name(bus_type, NAME, Gio.BusNameOwnerFlags.NONE, self.acquired, None,
                                      lambda *_: self.loop.quit())
        GLib.timeout_add_seconds(30, self.idle)

    def idle(self):
        if not self.busy and not self.sharing and time.monotonic() - self.last > IDLE_EXIT:
            self.loop.quit()
        return True

    def acquired(self, conn, _name):
        self.conn = conn
        self.authority = Polkit.Authority.get_sync(None)
        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        conn.register_object(PATH, info, self.called, None, None)

    def called(self, _conn, sender, _path, _iface, method, params, invocation):
        self.last = time.monotonic()
        self.busy += 1
        threading.Thread(target=self.handle, args=(sender, method, params.unpack(), invocation), daemon=True).start()

    def open_share(self, sender: str, uid: int) -> None:
        """The door closes when the program that opened it ends, however it ends."""
        with self.door:
            self.service.OpenShare(uid)
            if sender not in self.sharing:
                self.sharing[sender] = Gio.bus_watch_name_on_connection(self.conn, sender, Gio.BusNameWatcherFlags.NONE, None, self.share_left)

    def close_share(self, sender: str, uid: int) -> None:
        """The door stays open as long as somebody else needs it."""
        with self.door:
            if watch := self.sharing.pop(sender, 0):
                Gio.bus_unwatch_name(watch)
            if not self.sharing:
                self.service.CloseShare(uid)

    def share_left(self, _conn, sender):
        self.last = time.monotonic()
        threading.Thread(target=self.close_share, args=(sender, 0), daemon=True).start()     # may have to wait for the firewall

    def perform(self, sender: str, method: str, uid: int, args: tuple):
        """Do it, one thing after the other. Quick Share doesn't wait for a snapshot or a repair, which can take many minutes."""
        if method == "OpenShare":
            return self.open_share(sender, uid)
        if method == "CloseShare":
            return self.close_share(sender, uid)
        with self.reading if method == "CheckIntegrity" else self.checking if method in ALONGSIDE else self.lock:
            keep_a_way_back(method)
            with self.door if method in WEIGHTY and "Firewall" in method else contextlib.nullcontext():      # ufw writes the chains anew that the door is in
                return getattr(self.service, method)(uid, *args)

    def caller_uid(self, sender: str) -> int:
        return self.conn.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "GetConnectionUnixUser",
                                   GLib.Variant("(s)", (sender,)), None, 0, 5000, None).unpack()[0]

    def handle(self, sender, method, args, invocation):
        uid, changed = -1, method not in OPEN | ROUTINE
        try:
            uid = self.caller_uid(sender)
            if action := action_for(method, uid, args):
                result = self.authority.check_authorization_sync(
                    Polkit.SystemBusName.new(sender), action, None, Polkit.CheckAuthorizationFlags.ALLOW_USER_INTERACTION, None)
                if not result.get_is_authorized():
                    audit(uid, method, redact(method, args), "denied")
                    return self.fail(invocation, "NotAuthorized", "This action wasn't authorized.")
            value = self.perform(sender, method, uid, args)
            if changed:
                audit(uid, method, redact(method, args), "ok")
            kind = {str: "(s)", bool: "(b)", Size: "(t)"}.get(type(value))
            GLib.idle_add(invocation.return_value, GLib.Variant(kind, (value,)) if kind else None)
        except (Failure, snapshots.Problem, ValueError) as e:
            if changed:
                audit(uid, method, redact(method, args), f"failed: {e}")
            self.fail(invocation, "Failed", str(e))
        except Exception as e:
            log.exception("%s failed", method)
            if changed:
                audit(uid, method, redact(method, args), f"error: {type(e).__name__}")
            self.fail(invocation, "Failed", "The system service ran into an unexpected problem. Details are in the journal.")
        finally:
            self.last = time.monotonic()
            self.busy -= 1

    @staticmethod
    def fail(invocation, kind, text):
        GLib.idle_add(invocation.return_dbus_error, f"{NAME}.Error.{kind}", text)


def main() -> int:
    setup("ashrefd")
    if os.geteuid() != 0:
        print("ashrefd must run as root; systemd starts it on demand", file=sys.stderr)
        return 1
    os.umask(0o077)
    Daemon().loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
