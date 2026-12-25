"""What the Security Center knows about this computer beyond core/security.py: programs that wait for the network, confined programs, what
has happened, whether the system's files are as they were delivered, and an audit with a severity for each finding.

Nothing here changes anything. The functions that need an administrator's eyes are called by ashrefd; those that take text are plain
functions, so that the tests can hand them any case.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import security

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL")
OPEN, PASSED, ACCEPTED = "open", "passed", "by choice"


@dataclass(frozen=True)
class Finding:
    key: str
    severity: str           # how bad it is while it is open
    title: str
    component: str
    evidence: str           # what was read
    impact: str = ""
    remedy: str = ""
    status: str = OPEN      # PASSED: looked at and in order; ACCEPTED: the person at the computer has chosen it


def run(argv: list[str], timeout: int = 60) -> str:
    """The output of a standard tool, whatever its exit code says; "" when it is missing or too slow."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# -- programs that wait for connections --------------------------------------------------------------------------
def parse_listening(text: str) -> list[dict]:
    """From `ss -tulnpH`: {"proto", "address", "port", "program", "reach"}; reach is "this computer" or "network"."""
    out = []
    for line in text.splitlines():
        part = line.split(None, 6)
        if len(part) < 6:
            continue
        address, _, port = part[4].rpartition(":")
        address = address.strip("[]").split("%")[0]
        name = re.search(r'\(\("([^"]+)"', part[6]) if len(part) > 6 else None
        own = address.startswith("127.") or address in ("::1", "::ffff:127.0.0.1")
        entry = {"proto": part[0], "address": address, "port": port, "program": name[1] if name else "", "reach": "this computer" if own else "network"}
        if entry not in out:
            out.append(entry)
    return sorted(out, key=lambda e: (e["reach"] != "network", int(e["port"]) if e["port"].isdigit() else 0, e["proto"]))


# -- AppArmor ----------------------------------------------------------------------------------------------------
def parse_profiles(text: str) -> list[dict]:
    """The kernel's list, whose lines look like "/usr/bin/man (enforce)"."""
    return sorted(({"name": m[1], "mode": m[2]} for m in re.finditer(r"^(.+) \((enforce|complain|kill|unconfined|prompt)\)$", text, re.M)), key=lambda p: (p["mode"], p["name"]))


def profiles(root: Path = Path("/")) -> list[dict] | None:
    try:
        return parse_profiles((root / "sys/kernel/security/apparmor/profiles").read_text())
    except OSError:
        return None


# -- the files of the system -------------------------------------------------------------------------------------
def parse_verify(text: str) -> list[dict]:
    """From `dpkg --verify`: files that differ from what their package brought. Settings files are there to be changed and are marked."""
    out = []
    for line in text.splitlines():
        if m := re.match(r"^(missing|[?.0-9A-Za-z]{9})\s+(c\s+)?(/.*?)(?: \((.+)\))?$", line):
            if m[1] == "missing" or m[1][2] == "5":
                out.append({"path": m[3], "kind": "missing" if m[1] == "missing" else "changed", "settings": bool(m[2])})
    return out


# -- what has happened -------------------------------------------------------------------------------------------
WANTED = r"authentication failure|Consecutive login failures|COMMAND=|Executing command|apparmor=.DENIED|\[UFW BLOCK\]|New USB device found|new user: name|password changed for|not signed|BAD signature|NO_PUBKEY"


def event(entry: dict) -> dict | None:
    """One line of the journal as an event: {"time", "kind", "severity", "text", "count"}, or None when it is none."""
    text, ident = entry.get("MESSAGE"), entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or ""
    if not isinstance(text, str):
        return None
    try:
        when = int(entry.get("__REALTIME_TIMESTAMP", 0)) // 1_000_000
    except ValueError:
        when = 0
    kernel = entry.get("_TRANSPORT") in ("kernel", "audit")          # only the kernel can say what the kernel says
    trusted = kernel or entry.get("_UID") == "0" or ident in ("sudo", "su", "unix_chkpwd")

    def made(kind, severity, words):
        return {"time": when, "kind": kind, "severity": severity, "text": words[:300], "count": 1}
    if kernel and 'apparmor="DENIED"' in text:
        who, what, name = (re.search(rf'{k}="([^"]*)"', text) for k in ("profile", "operation", "name"))
        return made("confined", "LOW", f"{who[1] if who else 'A program'} was refused {what[1] if what else 'something'}{' on ' + name[1] if name else ''}")
    if kernel and "[UFW BLOCK]" in text:
        src, port, proto = (re.search(rf"{k}=(\S+)", text) for k in ("SRC", "DPT", "PROTO"))
        return made("firewall", "INFORMATIONAL", f"Refused {proto[1] if proto else 'a connection'}{' to port ' + port[1] if port else ''} from {src[1] if src else 'an unknown address'}")
    if kernel and "New USB device found" in text:
        maker, model = re.search(r"idVendor=(\w+)", text), re.search(r"idProduct=(\w+)", text)
        return made("usb", "INFORMATIONAL", f"USB device {maker[1] if maker else '?'}:{model[1] if model else '?'} was connected")
    if not trusted:
        return None                                     # any program can write such words into the journal
    if "Consecutive login failures" in text:
        return made("sign-in", "MEDIUM", "An account was paused after too many wrong passwords")
    if "authentication failure" in text:
        user = re.search(r"\buser=(\S+)", text)
        return made("sign-in", "LOW", f"Wrong password{' for ' + user[1] if user else ''} ({ident or 'sign-in'})")
    if ident == "sudo" and "COMMAND=" in text:
        who, target = text.split(" : ")[0].strip(), (re.search(r"\bUSER=(\S+)", text) or [0, "root"])[1]
        if who == "root":                               # root that gives up its rights is nothing to tell
            return None
        return made("administrator", "INFORMATIONAL", f"{who} ran as {target}: {text.split('COMMAND=', 1)[1]}")
    if ident == "pkexec" and "Executing command" in text:
        command = re.search(r"COMMAND=([^\]]*)", text)
        return made("administrator", "INFORMATIONAL", f"{text.split(':')[0]} ran as an administrator: {command[1] if command else ''}")
    if "new user: name" in text:
        return made("accounts", "MEDIUM", f"An account was made: {text.split('name=', 1)[1].split(',')[0]}")
    if "password changed for" in text:
        return made("accounts", "LOW", text[text.index("password changed"):].capitalize())
    if re.search(r"BAD signature|NO_PUBKEY|not signed", text) and ident.startswith(("apt", "unattended", "packagekit", "PackageKit", "ashref")):
        return made("updates", "HIGH", f"Software was refused, its signature isn't right: {text}")
    return None


def gather(lines, most: int = 200) -> list[dict]:
    """The newest first; the same thing within an hour is one event with a count."""
    out: list[dict] = []
    seen: dict[tuple, dict] = {}
    for line in lines:
        try:
            e = event(json.loads(line))
        except (ValueError, AttributeError):
            continue
        if e is None:
            continue
        key = (e["kind"], e["text"], e["time"] // 3600)
        if key in seen:
            seen[key]["count"] += 1
            seen[key]["time"] = max(seen[key]["time"], e["time"])
        else:
            seen[key] = e
            out.append(e)
    return sorted(out, key=lambda e: -e["time"])[:most]


def events(days: int = 7) -> list[dict]:
    text = run(["journalctl", "--no-pager", "-q", "-o", "json", f"--since=-{days}d", "-n", "6000", "-g", WANTED,
                "--output-fields=MESSAGE,SYSLOG_IDENTIFIER,_COMM,_TRANSPORT,_UID"], 90)
    return gather(text.splitlines())


# -- the start of the computer -----------------------------------------------------------------------------------
def boot(root: Path = Path("/")) -> dict:
    """How this computer has started. "" where it cannot be read."""
    def read(path):
        try:
            return (root / path).read_text().strip()
        except OSError:
            return ""
    lock = re.search(r"\[(\w+)\]", read("sys/kernel/security/lockdown"))
    taint = read("proc/sys/kernel/tainted")
    return {"firmware": "UEFI" if (root / "sys/firmware/efi").exists() else "Legacy BIOS", "secure_boot": security.secure_boot(root), "lockdown": lock[1] if lock else "",
            "tpm": read("sys/class/tpm/tpm0/tpm_version_major"), "unsigned_modules": bool(int(taint) & (1 << 13)) if taint.isdigit() else None,
            "kernel": read("proc/sys/kernel/osrelease")}


# -- updates that close holes ------------------------------------------------------------------------------------
def parse_waiting(text: str) -> list[dict]:
    """From a simulated `apt-get upgrade`: what waits, and whether it comes from Debian's security archive."""
    out = []
    for m in re.finditer(r"^Inst (\S+)(?: \[([^\]]*)\])? \((\S+) (.*?)\)", text, re.M):
        out.append({"name": m[1], "now": m[2] or "", "new": m[3], "security": "Debian-Security" in m[4]})
    return sorted(out, key=lambda p: (not p["security"], p["name"]))


def waiting() -> list[dict]:
    """From the lists fetched last; this asks nobody on the network."""
    return parse_waiting(run(["apt-get", "-s", "-o", "Debug::NoLocking=true", "dist-upgrade"], 60))


def lists_age(root: Path = Path("/")) -> float | None:
    """Hours since the lists of the archives were fetched."""
    times = [f.stat().st_mtime for f in (root / "var/lib/apt/lists").glob("*Release") if f.is_file()]
    return max(0.0, (time.time() - max(times)) / 3600) if times else None


# -- the audit ---------------------------------------------------------------------------------------------------
def facts(root: Path = Path("/")) -> dict:
    """What only an administrator can read, for `audit`. No password, not even its hash, leaves this function."""
    def lines(path):
        try:
            return [l for l in (root / path).read_text(errors="replace").splitlines() if l.strip() and not l.lstrip().startswith("#")]
        except OSError:
            return []
    out: dict = {"live": security.live(root)}
    shadow = [l.split(":") for l in lines("etc/shadow")]
    out["empty_passwords"] = [s[0] for s in shadow if len(s) > 1 and s[1] == ""]
    out["root_locked"] = any(s[0] == "root" and s[1][:1] in "!*" for s in shadow if len(s) > 1 and s[1])
    out["zero"] = [l.split(":")[0] for l in lines("etc/passwd") if l.split(":")[2:3] == ["0"]]
    rules = ["etc/sudoers", *(str(f.relative_to(root)) for f in sorted((root / "etc/sudoers.d").glob("*")) if "." not in f.name and f.is_file())]
    out["nopasswd"] = [f"{f}: {l.strip()}" for f in rules for l in lines(f) if "NOPASSWD" in l]
    trusted = []
    for f in [root / "etc/apt/sources.list", *sorted((root / "etc/apt/sources.list.d").glob("*"))]:
        for l in lines(str(f.relative_to(root))) if f.is_file() else []:
            if re.search(r"trusted\s*[=:]\s*yes|allow-insecure\s*[=:]\s*yes", l, re.I):
                trusted.append(f"{f.name}: {l.strip()}")
    out["unsigned_sources"] = trusted
    out["shadow_mode"] = oct((root / "etc/shadow").stat().st_mode & 0o777) if (root / "etc/shadow").exists() else ""
    loose, raised = [], []
    for top in ("etc", "usr", "opt"):
        for folder, _dirs, files in os.walk(root / top):
            for name in files:
                p = os.path.join(folder, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if (st.st_mode & 0o170000) != 0o100000:
                    continue
                if st.st_mode & 0o002:
                    loose.append(p)
                if st.st_mode & 0o4000 and st.st_uid == 0:
                    raised.append(p)
    out["world_writable"], out["setuid"] = loose[:50], raised
    out["reboot"] = (root / "run/reboot-required").exists()
    return out


def owned(paths: list[str]) -> set[str]:
    """Those of these files that belong to an installed package."""
    text = run(["dpkg-query", "-S", *paths], 30) if paths else ""
    found = {l.split(": ", 1)[1] for l in text.splitlines() if ": " in l}
    return {p for p in paths if p in found or p.removeprefix("/usr") in found}


def inspect() -> dict:
    """Everything `audit` needs that ashrefd reads."""
    found = facts()
    mine = owned(found["setuid"])
    found["strange_setuid"] = [p for p in found.pop("setuid") if p not in mine]
    return found | {"listening": parse_listening(run(["ss", "-tulnpH"], 15)), "profiles": profiles(), "insecure_apt": bool(re.search(
        r'(AllowInsecureRepositories|AllowDowngradeToInsecureRepositories|AllowUnauthenticated) "(1|true|yes)"', run(["apt-config", "dump"], 15), re.I))}


def audit(seen: dict, checks: list[security.Check], start: dict, packages: list[dict], old: float | None = None) -> list[Finding]:
    """Every question with its answer, open ones first and the worst on top."""
    out: list[Finding] = []

    def ask(key, severity, bad, title, component, evidence, impact, remedy, status=OPEN):
        out.append(Finding(key, severity, title, component, evidence, impact, remedy, status if bad else PASSED))
    is_live = seen.get("live")
    state = {c.key: c for c in checks}

    def line(key):
        return state[key].text if key in state else "Not read"

    def off(key):
        return key in state and state[key].state == security.ATTENTION
    listed = lambda names: ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")    # noqa: E731
    ask("empty-passwords", "CRITICAL", seen["empty_passwords"], "Accounts without any password", "Accounts", listed(seen["empty_passwords"]) or "No account has an empty password",
        "Anybody can sign in to them.", "Give them a password in Settings, Users.")
    others = [n for n in seen["zero"] if n != "root"]
    ask("second-root", "CRITICAL", others, "Accounts with the rights of root", "Accounts", listed(others) or "Only root has them", "They may do everything, unseen.", "Remove them, unless you made them yourself.")
    ask("unsigned-sources", "CRITICAL", seen["unsigned_sources"] or seen["insecure_apt"], "Software sources whose signature isn't checked", "Updates",
        listed(seen["unsigned_sources"]) or ("APT is set to accept unsigned archives" if seen["insecure_apt"] else "Every source must be signed"), "Somebody on the way can put their own programs into an update.",
        "Take the exception out of the source's file.")
    ask("firewall", "HIGH", off("firewall"), "Firewall", "Network", line("firewall"), "Programs that listen can be reached from the network.", "Turn it on in the Firewall section.")
    ask("updates", "HIGH", off("updates"), "Automatic updates", "Updates", line("updates"), "Known holes stay open longer.", "Turn them on in Settings, Updates.")
    ask("channel", "HIGH", off("channel"), "Ashref OS update channel", "Updates", line("channel"), "New versions may not arrive.", "See Settings, Updates.")
    waiting_now = [p["name"] for p in packages if p["security"]]
    ask("holes", "HIGH", waiting_now, "Security updates that wait", "Updates", listed(waiting_now) or "None, by the lists fetched last", "The holes they close are publicly known.", "Install the updates.")
    if old is not None and not is_live:
        ask("lists", "MEDIUM", old > 24 * 7, "How fresh the lists of updates are", "Updates", f"Fetched {old / 24:.0f} days ago" if old >= 48 else f"Fetched {old:.0f} hours ago", "New security updates are not known here yet.", "Connect to the internet and check for updates.")
    ask("sudo", "HIGH", seen["nopasswd"], "Administrator rights without a password", "Accounts", listed(seen["nopasswd"]) or "sudo always asks", "Any program you start can become root.", "Take NOPASSWD out of the rule.",
        ACCEPTED if is_live else OPEN)
    ask("setuid", "HIGH", seen["strange_setuid"], "Programs with root's rights from no package", "Files", listed(seen["strange_setuid"]) or "Every one belongs to an installed package", "Such a file can be a back door.", "Find out where it comes from; remove it if you don't know it.")
    ask("writable", "HIGH", seen["world_writable"], "System files that anybody may change", "Files", listed(seen["world_writable"]) or "None", "Any program can change what others run.", "Take the right away with chmod o-w.")
    ask("shadow", "HIGH", seen["shadow_mode"] not in ("0o640", "0o600", "0o0", ""), "The file with the passwords", "Accounts", f"Rights {seen['shadow_mode'][2:] or 'not read'}", "Others could try to guess passwords from it.", "chmod 640 /etc/shadow")
    ask("lockout", "MEDIUM", off("lockout"), "Password guessing", "Accounts", line("lockout"), "Passwords can be tried without end.", "Reinstall the package ashref-desktop.")
    ask("kernel", "MEDIUM", off("kernel"), "Kernel protections", "Kernel", line("kernel"), "Attacks on the kernel are easier.", "Restart; if it stays, look for files in /etc/sysctl.d that change them.")
    ask("apparmor", "MEDIUM", off("apparmor"), "Confinement by AppArmor", "Apps", line("apparmor"), "A program that was broken into may do everything you may.", "Restart with the usual entry of the start menu.")
    ask("secure-boot", "MEDIUM", start["secure_boot"].startswith("Off"), "Secure Boot", "Start", start["secure_boot"], "Something changed before the start isn't noticed.", "Turn it on in the firmware's setup. Ashref OS never changes it by itself.")
    ask("encryption", "MEDIUM", off("encryption"), "Encryption of the drive", "Data", line("encryption"), "Who has the drive can read it.", "It can only be chosen when installing. Make a backup before.")
    reached = [f"{e['program'] or 'a program'} ({e['proto']} {e['port']})" for e in seen["listening"] if e["reach"] == "network"]
    ask("listening", "MEDIUM", reached and off("firewall"), "Programs that wait for the network", "Network", listed(reached) or "None", "They can be reached while the firewall is off.", "Turn the firewall on, or close the programs.")
    ask("restart", "MEDIUM", seen["reboot"], "A restart is due", "Updates", "An update waits for it" if seen["reboot"] else "None", "The old, faulty version keeps running until then.", "Restart when it suits you.")
    ask("autologin", "LOW", off("account"), "Signing in without a password", "Accounts", line("account"), "Who starts the computer has your session.", "Turn automatic sign-in off in Settings, Password and lock.", ACCEPTED)
    ask("lock", "LOW", off("lock"), "Screen lock", "Accounts", line("lock"), "Who sits down at your open session can use it.", "Choose a time in Settings, Password and lock.", ACCEPTED)
    ask("root", "LOW", not seen["root_locked"], "Signing in as root", "Accounts", "Locked" if seen["root_locked"] else "Possible", "A well-known name to guess the password of.", "sudo passwd -l root")
    if start["unsigned_modules"] is not None:
        ask("modules", "INFORMATIONAL", start["unsigned_modules"], "Drivers without a signature", "Kernel", "At least one is loaded" if start["unsigned_modules"] else "None is loaded",
            "Usually a driver built on this computer, such as NVIDIA's.", "Nothing to do if you installed one.", ACCEPTED)
    order = {OPEN: 0, ACCEPTED: 1, PASSED: 2}
    return sorted(out, key=lambda f: (order[f.status], SEVERITIES.index(f.severity)))


def report(found: list[Finding], when: str, version: str) -> str:
    """The audit as a text file."""
    count = {s: sum(f.status == OPEN and f.severity == s for f in found) for s in SEVERITIES}
    out = ["# Security audit", "", f"Ashref OS {version}, {when}. Read from the running system. No computer is completely safe; this says what was looked at and what was found.", "",
           "Open: " + (", ".join(f"{n} {s}" for s, n in count.items() if n) or "none"), ""]
    for f in found:
        out += [f"## [{f.severity}] {f.title}", f"- Status: {f.status}", f"- Component: {f.component}", f"- Evidence: {f.evidence}"]
        if f.status != PASSED:
            out += [f"- Impact: {f.impact}", f"- Remedy: {f.remedy}"]
        out.append("")
    return "\n".join(out)


def as_dicts(found: list[Finding]) -> list[dict]:
    return [asdict(f) for f in found]
