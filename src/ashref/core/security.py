"""What protects this computer right now. Every line is read from the running system; nothing here changes anything.

The Security page in Settings and the assistant's "security status" both show these readings, so they can never say
more than the system does: a protection that is off, or that cannot be read, is reported as exactly that.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import autologin, updates

FAILLOCK_CONF = "/etc/security/ashref-faillock.conf"
GOOD, ATTENTION, INFO = "good", "attention", "info"

# Kernel settings Ashref OS ships in /etc/sysctl.d/60-ashref.conf. tests/unit checks that the file and this table agree.
HARDENING = {
    "kernel.dmesg_restrict": "1",                   # the kernel log is for administrators
    "kernel.kptr_restrict": "1",                    # no kernel addresses for ordinary programs
    "kernel.yama.ptrace_scope": "1",                # a program can inspect only the programs it started
    "kernel.kexec_load_disabled": "1",              # the running kernel cannot be swapped for another
    "kernel.unprivileged_bpf_disabled": "1",        # only administrators load kernel filters
    "kernel.perf_event_paranoid": "3",
    "kernel.randomize_va_space": "2",               # programs lie at another place in memory each time
    "kernel.sysrq": "176",                          # the emergency keys can save, unmount and restart, and nothing else
    "vm.unprivileged_userfaultfd": "0",
    "kernel.core_pattern": "|/bin/false",           # crashed programs leave no memory dump (it can hold passwords)
    "dev.tty.ldisc_autoload": "0",
    "fs.suid_dumpable": "0",
    "fs.protected_symlinks": "1",
    "fs.protected_hardlinks": "1",
    "fs.protected_fifos": "2",
    "fs.protected_regular": "2",
    "net.core.bpf_jit_harden": "2",
    "net.ipv4.tcp_syncookies": "1",
    "net.ipv4.tcp_rfc1337": "1",
    "net.ipv4.icmp_echo_ignore_broadcasts": "1",
    "net.ipv4.conf.all.rp_filter": "2",
    "net.ipv4.conf.default.rp_filter": "2",
    "net.ipv4.conf.all.accept_redirects": "0",
    "net.ipv4.conf.default.accept_redirects": "0",
    "net.ipv4.conf.all.secure_redirects": "0",
    "net.ipv4.conf.default.secure_redirects": "0",
    "net.ipv4.conf.all.send_redirects": "0",
    "net.ipv4.conf.default.send_redirects": "0",
    "net.ipv4.conf.all.accept_source_route": "0",
    "net.ipv4.conf.default.accept_source_route": "0",
    "net.ipv6.conf.all.accept_redirects": "0",
    "net.ipv6.conf.default.accept_redirects": "0",
    "net.ipv6.conf.all.accept_source_route": "0",
    "net.ipv6.conf.default.accept_source_route": "0",
    "net.ipv6.conf.default.use_tempaddr": "2",      # changing IPv6 addresses, so a device is harder to follow
}
AT_LEAST = {"kernel.kptr_restrict", "kernel.unprivileged_bpf_disabled", "kernel.perf_event_paranoid", "kernel.yama.ptrace_scope"}


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    state: str          # GOOD, ATTENTION or INFO (a fact that is neither: "not applicable", "unknown")
    text: str


def live(root: Path = Path("/")) -> bool:
    return (root / "run/live/medium").exists()


# -- single readings ---------------------------------------------------------------------------------------------
def secure_boot(root: Path = Path("/")) -> str:
    if not (root / "sys/firmware/efi").exists():
        return "Not available: this computer started in legacy BIOS mode"
    for f in (root / "sys/firmware/efi/efivars").glob("SecureBoot-*"):
        try:
            return "On" if f.read_bytes()[-1] == 1 else "Off. Turn it on in the firmware setup; Ashref OS starts with it enabled."
        except (OSError, IndexError):
            break
    return "Unknown"


def crypt_root(nodes: list, inside: bool = False) -> dict | None:
    """The encrypted device the system is on, from `lsblk -J` output, or None."""
    for n in nodes:
        here = n if n.get("type") == "crypt" else None
        if (inside or here) and "/" in (n.get("mountpoints") or []):
            return here or {}
        found = crypt_root(n.get("children") or [], inside or bool(here))
        if found is not None:
            return here or found
    return None


def encryption(root: Path = Path("/")) -> str:
    if live(root):
        return "Not applicable to the live system. The installer offers full-disk encryption."
    try:
        out = subprocess.run(["lsblk", "-J", "-o", "NAME,TYPE,MOUNTPOINTS"], capture_output=True, text=True, timeout=5).stdout
        found = crypt_root(json.loads(out)["blockdevices"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return "Unknown"
    return "On: the system drive is encrypted (LUKS)" if found is not None else "Off. Encryption is chosen during installation."


def apparmor(root: Path = Path("/")) -> tuple[bool, int]:
    """(enabled, number of loaded profiles; 0 when only an administrator may count them)."""
    try:
        on = (root / "sys/module/apparmor/parameters/enabled").read_text().strip() == "Y"
    except OSError:
        return False, 0
    try:
        return on, len((root / "sys/kernel/security/apparmor/profiles").read_text().splitlines())
    except OSError:
        return on, 0


def automatic_updates(root: Path = Path("/")) -> bool:
    try:
        return 'Unattended-Upgrade "1"' in (root / "etc/apt/apt.conf.d/20auto-upgrades").read_text()
    except OSError:
        return False


def lockout(root: Path = Path("/")) -> dict | None:
    """The rule against password guessing: {'deny': tries, 'unlock': seconds}, or None when sign-in is not protected.

    Read from the sign-in rules themselves: the line that counts failures, and the settings file that line names."""
    try:
        rules = (root / "etc/pam.d/common-auth").read_text()
    except OSError:
        return None
    line = re.search(r"^\s*auth\s.*\bpam_faillock\.so\b(.*\bauthfail\b.*)$", rules, re.M)
    if not line or not re.search(r"^\s*auth\s.*\bpam_faillock\.so\b.*\bpreauth\b", rules, re.M):
        return None                     # failures must be both counted and acted on
    rule = {"deny": 3, "unlock": 600}   # pam_faillock's own defaults
    conf = re.search(r"\bconf=(\S+)", line[1])
    try:
        text = (root / (conf[1] if conf else "/etc/security/faillock.conf").lstrip("/")).read_text()
    except OSError:
        if conf:
            return None                 # a settings file that is named but missing switches the counting off
        text = ""
    for entry in [*text.splitlines(), *line[1].split()]:      # arguments on the line itself win over the file
        m = re.fullmatch(r"\s*(deny|unlock_time)\s*=\s*(\d+)\s*", entry.split("#")[0])
        if m:
            rule["deny" if m[1] == "deny" else "unlock"] = int(m[2])
    return rule if rule["deny"] > 0 else None


def kernel(root: Path = Path("/")) -> tuple[int, int, list[str]]:
    """(settings in force, settings that could be read, names of those that differ)."""
    good, read, differ = 0, 0, []
    for key, want in HARDENING.items():
        try:
            have = (root / "proc/sys" / key.replace(".", "/")).read_text().strip()
        except OSError:
            continue        # some are readable by administrators only; they are not counted either way
        read += 1
        ok = have == want or (key in AT_LEAST and have.lstrip("-").isdigit() and int(have) >= int(want))
        good += ok
        if not ok:
            differ.append(key)
    return good, read, differ


def sysctl_file() -> str:
    """The text of /etc/sysctl.d/60-ashref.conf."""
    lines = ["# Ashref OS kernel settings. The Security page in Settings reports which of them are in force.",
             "# Memory: compressed swap in RAM is cheap, so use it early.", "vm.swappiness = 100", ""]
    # A leading "-" tells the system not to complain if the setting does not exist (IPv6 switched off).
    return "\n".join(lines + [f"{'-' if k.startswith('net.ipv6.') else ''}{k} = {v}" for k, v in HARDENING.items()]) + "\n"


# -- the whole picture -------------------------------------------------------------------------------------------
ASK_RULE = "etc/polkit-1/rules.d/39-ashref-ask.rules"      # see ashrefd, SetAskPassword
ASKED = "var/lib/ashref/ask-password"                      # says the same where everyone may read it


def asks(root: Path = Path("/")) -> bool:
    """Whether everyday changes to the system ask for the password."""
    return (root / ASKED).exists()


def checks(lock_after: int | None = None, firewall: dict | None = None, root: Path = Path("/")) -> list[Check]:
    """`lock_after` is the user's idle-lock setting in seconds; `firewall` the reading from the system service."""
    out: list[Check] = []
    add = lambda key, title, state, text: out.append(Check(key, title, state, text))   # noqa: E731
    is_live = live(root)

    if firewall is None:
        add("firewall", "Firewall", INFO, "The firewall state isn't available")
    elif firewall.get("enabled"):
        n = len(firewall.get("rules") or [])
        add("firewall", "Firewall", GOOD, "On: incoming connections are blocked" + (f", {n} rule{'' if n == 1 else 's'} of your own" if n else ""))
    else:
        add("firewall", "Firewall", ATTENTION, "Off: other computers on the network can reach programs that listen")

    auto, channel = automatic_updates(root), updates.channel(root)
    if is_live:
        add("updates", "Automatic updates", INFO, "The live system is not updated. An installed system updates itself daily.")
    else:
        add("updates", "Automatic updates", GOOD if auto else ATTENTION,
            "On: security updates are installed daily, after their signatures are checked" if auto else "Off: updates wait until you install them in the Store")
    if channel and channel.get("problem"):
        add("channel", "Ashref OS update channel", ATTENTION, channel["problem"])
    elif channel:
        add("channel", "Ashref OS update channel", GOOD, f"{channel['url']}, signed with key {updates.grouped(channel['fingerprint'])}")
    else:
        add("channel", "Ashref OS update channel", INFO, "None: this build gets Debian's updates, and new Ashref OS versions by reinstalling")

    enc = encryption(root)
    add("encryption", "Disk encryption", GOOD if enc.startswith("On") else INFO if enc.startswith(("Not", "Unknown")) else ATTENTION, enc)
    sb = secure_boot(root)
    add("secure-boot", "Secure Boot", GOOD if sb == "On" else INFO if sb.startswith(("Not", "Unknown")) else ATTENTION, sb)

    if lock_after is not None:
        add("lock", "Screen lock", GOOD if lock_after else ATTENTION,
            f"Locks after {max(1, round(lock_after / 60))} minute{'' if round(lock_after / 60) <= 1 else 's'} without use" if lock_after
            else "Never locks by itself: anyone at the keyboard has your session")
    add("ask", "Password for changes", GOOD if asks(root) else INFO, "Asked for before updates, software, firewall, network and clock change" if asks(root)
        else "Only asked for accounts, passwords and running programs as root. Whoever sits at your open session can change the rest.")
    rule = lockout(root)
    add("lockout", "Password guessing", GOOD if rule else ATTENTION,
        (f"After {rule['deny']} wrong passwords an account refuses sign-in " +
         (f"for {max(1, round(rule['unlock'] / 60))} minutes" if rule["unlock"] else "until an administrator releases it")) if rule
        else "Not limited: wrong passwords can be tried without pause")
    who = autologin.current(str(root / "etc/greetd/config.toml"))
    if is_live:
        add("account", "Account", INFO, "The live system signs in a demo account whose password is public. Installing creates your own.")
    elif who:
        add("account", "Automatic sign-in", ATTENTION, f"On for {who}: starting the computer opens the desktop without a password")
    else:
        add("account", "Automatic sign-in", GOOD, "Off: the login screen always asks for a password")

    on, profiles = apparmor(root)
    if on and is_live:
        add("apparmor", "Application confinement (AppArmor)", INFO, "The live system loads no profiles; an installed one does")
    else:
        add("apparmor", "Application confinement (AppArmor)", GOOD if on else ATTENTION, ("On" + (f", {profiles} profiles loaded" if profiles else "")) if on else "Off")
    good, read, differ = kernel(root)
    if read:
        add("kernel", "Kernel protections", GOOD if good == read else ATTENTION,
            f"{good} of {read} settings in force" + ("" if good == read else ": " + ", ".join(differ[:4]) + ("…" if len(differ) > 4 else "")))
    else:
        add("kernel", "Kernel protections", INFO, "The settings could not be read")
    return out


def summary(found: list[Check]) -> tuple[int, int]:
    """(protections in place, protections that need attention)."""
    return sum(c.state == GOOD for c in found), sum(c.state == ATTENTION for c in found)


def as_text(found: list[Check]) -> str:
    good, attention = summary(found)
    mark = {GOOD: "✓", ATTENTION: "!", INFO: "·"}
    head = f"{good} protections in place" + (f", {attention} need attention" if attention else "")
    return "\n".join([head, *(f"{mark[c.state]} {c.title}: {c.text}" for c in found)])
