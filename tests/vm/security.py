#!/usr/bin/env python3
"""The protections of Ashref OS on the image in out/, started in a virtual machine.

    tests/vm/security.py [--keep]

First it reads back what is in force: kernel settings, memory dumps, the sign-in rules. Then it tries what those
protections are meant to stop: reading another program's memory, loading a program into the kernel without privilege,
leaving a memory dump behind, and guessing a password. Guessing is tried three ways: at a test account made for this
run (the same sign-in rules the login screen uses), at the real lock screen and at the real login screen. The clock of
the virtual machine is moved forward to see the pause end by itself, and an administrator's release is tried too.

The test account's password is made inside the virtual machine and never leaves it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from desktop import USER, demo_password  # noqa: E402
from vm import VM, VMError, WORK  # noqa: E402

SHOTS = WORK / "test-shots"
T = "/run/ashref-probes"                    # in the guest: root only
CONF = "/etc/security/ashref-faillock.conf"
PROBE = "probe"
AUTH_ERR, SUCCESS = 7, 0

# A sign-in client for the guest: asks the system's own sign-in rules, as the login screen does.
PAMTRY = r'''
import ctypes, ctypes.util, sys
service, user, source = sys.argv[1:4]
secret = open(source).read().strip() if source != "--wrong" else "certainly-not-the-password"
pam = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
libc = ctypes.CDLL(None)
libc.calloc.restype, libc.calloc.argtypes = ctypes.c_void_p, [ctypes.c_size_t, ctypes.c_size_t]
libc.strdup.restype, libc.strdup.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
class Message(ctypes.Structure):
    _fields_ = [("style", ctypes.c_int), ("text", ctypes.c_char_p)]
class Response(ctypes.Structure):
    _fields_ = [("text", ctypes.c_void_p), ("code", ctypes.c_int)]
CONV = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(Message)), ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
class Conv(ctypes.Structure):
    _fields_ = [("conv", CONV), ("data", ctypes.c_void_p)]
said, asked = [], 0
def talk(n, messages, responses, _data):
    global asked
    block = libc.calloc(n, ctypes.sizeof(Response))
    answers = ctypes.cast(block, ctypes.POINTER(Response))
    for i in range(n):
        m = messages[i].contents
        if m.style in (1, 2):                       # a prompt, hidden or shown
            asked += 1
            answers[i].text = libc.strdup(secret.encode())
        else:
            said.append((m.text or b"").decode(errors="replace"))
    responses[0] = block
    return 0
conv = Conv(CONV(talk), None)
handle = ctypes.c_void_p()
pam.pam_start.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(Conv), ctypes.POINTER(ctypes.c_void_p)]
for f in (pam.pam_authenticate, pam.pam_acct_mgmt, pam.pam_end):
    f.argtypes = [ctypes.c_void_p, ctypes.c_int]
rc = pam.pam_start(service.encode(), user.encode(), ctypes.byref(conv), ctypes.byref(handle))
if rc == 0:
    rc = pam.pam_authenticate(handle, 0)
    if rc == 0:
        rc = pam.pam_acct_mgmt(handle, 0)
    pam.pam_end(handle, rc)
import json
print(json.dumps({"rc": rc, "asked": asked, "said": said}))
'''

# Things a program without privilege tries; run as the desktop user. Prints one JSON object.
PROBES = r'''
import ctypes, errno, json, os, signal, subprocess, sys, tempfile, time
libc = ctypes.CDLL(None, use_errno=True)
out = {}
other = int(sys.argv[1])                            # a program of the same user that this one did not start
try:
    open(f"/proc/{other}/mem", "rb").read(1)
    out["read_memory"] = "allowed"
except OSError as e:
    out["read_memory"] = errno.errorcode.get(e.errno, str(e.errno))
libc.ptrace.argtypes = [ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
libc.ptrace.restype = ctypes.c_long
r = libc.ptrace(16, other, None, None)              # PTRACE_ATTACH
out["attach"] = "allowed" if r == 0 else errno.errorcode.get(ctypes.get_errno(), "?")
if r == 0:
    libc.ptrace(17, other, None, None)
child = subprocess.Popen(["sleep", "30"])           # a debugger still works on what it started itself
time.sleep(0.3)
r = libc.ptrace(0x4206, child.pid, None, None)      # PTRACE_SEIZE
out["attach_own_child"] = "allowed" if r == 0 else errno.errorcode.get(ctypes.get_errno(), "?")
child.kill(); child.wait()
attr = (ctypes.c_uint32 * 12)(1, 4, 4, 1)           # BPF_MAP_CREATE: a small hash map
r = libc.syscall(321, 0, ctypes.byref(attr), ctypes.sizeof(attr))
out["bpf"] = "allowed" if r >= 0 else errno.errorcode.get(ctypes.get_errno(), "?")
done = subprocess.run(["dmesg"], capture_output=True, text=True)
out["kernel_log"] = "allowed" if done.returncode == 0 else "refused"
out["kernel_addresses"] = open("/proc/kallsyms").readline().split()[0]
where = tempfile.mkdtemp()
crash = subprocess.run(["sh", "-c", "ulimit -c unlimited 2>/dev/null; kill -SEGV $$"], cwd=where)
time.sleep(0.5)
out["crash_signal"], out["dump_files"] = -crash.returncode, os.listdir(where)
out["dump_limit"] = subprocess.run(["sh", "-c", "ulimit -Hc"], capture_output=True, text=True).stdout.strip()
print(json.dumps(out))
'''


class Security:
    def __init__(self, vm: VM):
        self.vm, self.failed, self.count = vm, [], 0
        SHOTS.mkdir(parents=True, exist_ok=True)

    # -- plumbing
    def check(self, what: str, ok, detail: object = "") -> bool:
        self.count += 1
        print(("PASS  " if ok else "FAIL  ") + what + (f"  [{str(detail).strip()[-500:]}]" if detail != "" and not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)
        return bool(ok)

    def step(self, what: str, fn, *args, **kw):
        try:
            result = fn(*args, **kw)
            self.check(what, True)
            return result
        except VMError as e:
            self.check(what, False, e)
            return None

    def sh(self, command: str, **kw) -> str:
        return self.vm.sh(command, **kw)[1].strip()

    def ush(self, command: str, **kw) -> str:
        return self.vm.ush(command, user=USER, **kw)[1].strip()

    def shot(self, tag: str) -> Path:
        return self.vm.screenshot(SHOTS / f"security-{tag}.png")

    def facts(self, code: str, user: bool = False) -> dict:
        code = "import json\nfrom ashref.core import security\n" + code + "\n"
        text = self.ush("python3 - <<'PYEOF'\n" + code + "PYEOF") if user else self.vm.sh("PYTHONPATH=/usr/lib/ashref python3 -", stdin=code)[1].strip()
        try:
            return json.loads(text.splitlines()[-1])
        except (ValueError, IndexError):
            return {"unreadable": text[-300:]}

    def attempt(self, user: str, right: bool, service: str = "greetd") -> dict:
        """One sign-in attempt through the system's own rules, as root asks them for the login screen."""
        source = f"{T}/secret-{user}" if right else "--wrong"
        text = self.sh(f"python3 {T}/pamtry.py {service} {user} {source}", timeout=60)
        try:
            return json.loads(text.splitlines()[-1])
        except (ValueError, IndexError):
            return {"rc": -1, "asked": 0, "said": [text[-300:]]}

    def tally(self, user: str) -> int:
        """How many wrong passwords the system has on record for the account."""
        out = self.sh(f"faillock --conf {CONF} --user {user}")
        return sum(1 for line in out.splitlines() if line[:4].isdigit() and line.rstrip().endswith("V"))

    def release(self, user: str) -> None:
        self.sh(f"faillock --conf {CONF} --user {user} --reset")

    # -- sections
    def in_force(self) -> None:
        print("-- what is in force", flush=True)
        k = self.facts("g, r, d = security.kernel()\nprint(json.dumps(dict(good=g, read=r, total=len(security.HARDENING), differ=d, lockout=security.lockout())))")
        self.check(f"every kernel protection is in force ({k.get('good')} of {k.get('total')})", k.get("total", 0) > 25 and k.get("good") == k.get("read") == k.get("total"), k)
        self.check("the settings file comes with the ashref-desktop package", self.sh("dpkg -S /etc/sysctl.d/60-ashref.conf").startswith("ashref-desktop:"), self.sh("dpkg -S /etc/sysctl.d/60-ashref.conf"))
        complaints = self.sh("journalctl -b -u systemd-sysctl -p warning --no-pager -q")
        self.check("applying the settings at start-up raised no complaint", complaints == "", complaints)
        self.check("the sign-in rule reads as 6 tries, then 5 minutes", k.get("lockout") == {"deny": 6, "unlock": 300}, k)
        rules = self.sh("grep -v '^#' /etc/pam.d/common-auth | grep -v '^$'")
        order = [next((w for w in ("preauth", "authfail", "authsucc", "pam_unix", "pam_deny", "pam_permit") if w in l), l.split()[2]) for l in rules.splitlines() if l.startswith("auth")]
        self.check("sign-in: the pause is checked first, then the password; a failure is counted, a success clears the count",
                   order[:5] == ["preauth", "pam_unix", "authfail", "pam_deny", "pam_permit"] and "authsucc" in order[5:], rules)
        skip = self.sh("grep pam_unix /etc/pam.d/common-auth")
        self.check("a correct password skips the failure count and nothing else", "success=2" in skip, skip)
        session = self.sh("grep -c 'pam_exec.so quiet /usr/lib/ashref/faillock-tally' /etc/pam.d/common-session /etc/pam.d/common-session-noninteractive")
        self.check("sessions people open prepare the count for the lock screen", session.splitlines() == ["/etc/pam.d/common-session:1", "/etc/pam.d/common-session-noninteractive:0"], session)
        self.check("the folder of counts belongs to root", self.sh("stat -c '%U:%G %a' /var/lib/faillock") == "root:root 755", self.sh("stat -c '%U:%G %a' /var/lib/faillock"))
        mine = self.sh(f"stat -c '%U %a' /var/lib/faillock/{USER}")
        self.check("the desktop account's count exists, owned by the account and closed to others", mine.split()[:1] == [USER] and mine.endswith("0"), mine)
        dump = self.sh("sysctl -n kernel.core_pattern fs.suid_dumpable | tr '\\n' ' '; systemctl show -p DefaultLimitCORE --value; grep 'Max core' /proc/$(pgrep -u " + USER + " -f '[a]shref[.]shell[.]main' | head -1)/limits")
        self.check("memory dumps are off for the system, its services and the desktop", dump.split()[:3] == ["|/bin/false", "0", "0"] and dump.split()[-3:-1] == ["0", "0"], dump)
        seen = self.facts("from ashref.core.config import Settings\nfound = security.checks(Settings().get('power.lock_after'), None)\n"
                          "print(json.dumps({c.key: [c.state, c.text] for c in found}))", user=True)
        self.check("the desktop user's security check reports the same", seen.get("lockout", [""])[0] == "good" and "After 6 wrong passwords" in seen.get("lockout", ["", ""])[1]
                   and seen.get("kernel", [""])[0] == "good" and seen.get("apparmor", [""])[0] == ("info" if self.sh("test -d /run/live && echo y") else "good"), seen)
        print("      " + "; ".join(f"{key}: {value[1]}" for key, value in seen.items() if isinstance(value, list)), flush=True)

    def tried(self) -> None:
        print("-- what a program without privilege can do", flush=True)
        self.sh(f"install -d -m 700 {T}")
        self.vm.sh(f"cat > {T}/probes.py; chmod 644 {T}/probes.py; chmod 711 {T}", stdin=PROBES)
        other = self.ush("setsid -f sleep 120 > /dev/null 2>&1 < /dev/null; sleep 0.3; pgrep -u $(id -u) -n -x sleep")
        text = self.ush(f"python3 {T}/probes.py {other}", timeout=60)
        try:
            r = json.loads(text.splitlines()[-1])
        except (ValueError, IndexError):
            r = {}
        self.check("the probes ran", bool(r), text[-400:])
        self.check("a program cannot read the memory of another program of the same user", r.get("read_memory") in ("EACCES", "EPERM"), r.get("read_memory"))
        self.check("nor attach to it as a debugger", r.get("attach") == "EPERM", r.get("attach"))
        self.check("a debugger still works on a program it started itself", r.get("attach_own_child") == "allowed", r.get("attach_own_child"))
        self.check("loading a program into the kernel needs privilege", r.get("bpf") == "EPERM", r.get("bpf"))
        self.check("the kernel's log is closed to ordinary users", r.get("kernel_log") == "refused", r.get("kernel_log"))
        self.check("kernel addresses are hidden from ordinary users", set(r.get("kernel_addresses", "x")) == {"0"}, r.get("kernel_addresses"))
        self.check("a crashing program leaves no memory dump, even when it asks for one",
                   r.get("crash_signal") == 11 and r.get("dump_files") == [] and r.get("dump_limit") == "0", r)
        self.check("no dump was stored elsewhere", self.sh("ls /var/lib/systemd/coredump 2>/dev/null | wc -l") == "0")
        root_bpf = self.sh("python3 -c \"import ctypes; l = ctypes.CDLL(None); a = (ctypes.c_uint32 * 12)(1, 4, 4, 1); print(l.syscall(321, 0, ctypes.byref(a), ctypes.sizeof(a)) >= 0)\"")
        self.check("an administrator can still load one (the refusal above is the protection, not a broken call)", root_bpf == "True", root_bpf)

    def guessing(self) -> None:
        print("-- guessing a password: a test account, through the login screen's own rules", flush=True)
        self.vm.sh(f"cat > {T}/pamtry.py", stdin=PAMTRY)
        made = self.vm.sh(f"useradd -m -s /bin/bash {PROBE} && (umask 077; head -c 18 /dev/urandom | base64 > {T}/secret-{PROBE}) && "
                          f"echo \"{PROBE}:$(cat {T}/secret-{PROBE})\" | chpasswd && echo made")[1]
        if not self.check("a test account was made", made.strip().endswith("made"), made):
            return
        ok = self.attempt(PROBE, True)
        self.check("the right password is accepted", ok["rc"] == SUCCESS and ok["asked"] == 1, ok)
        results = [self.attempt(PROBE, False) for _ in range(5)]
        self.check("five wrong passwords are each refused as a wrong password, and counted", [r["rc"] for r in results] == [AUTH_ERR] * 5 and self.tally(PROBE) == 5, (results[-1], self.tally(PROBE)))
        ok = self.attempt(PROBE, True)
        self.check("the right password is still accepted, and clears the count", ok["rc"] == SUCCESS and self.tally(PROBE) == 0, (ok, self.tally(PROBE)))
        results = [self.attempt(PROBE, False) for _ in range(6)]
        self.check("six wrong passwords are counted", [r["rc"] for r in results] == [AUTH_ERR] * 6 and self.tally(PROBE) == 6, self.tally(PROBE))
        locked = self.attempt(PROBE, True)
        self.check("after that the RIGHT password is refused too", locked["rc"] == AUTH_ERR, locked)
        self.check("it is refused before the password is even asked for", locked["asked"] == 0, locked)
        self.check("and the system says why and for how long", any("6 failed" in s for s in locked["said"]) and any("5 minutes left" in s for s in locked["said"]), locked["said"])
        again = self.attempt(PROBE, False)
        self.check("tries made during the pause do not lengthen it", again["rc"] == AUTH_ERR and self.tally(PROBE) == 6, self.tally(PROBE))
        admin = self.attempt(PROBE, True, service="sudo")
        self.check("the pause also covers administrator prompts (sudo's rules)", admin["rc"] == AUTH_ERR and admin["asked"] == 0, admin)
        bystander = self.vm.sh(f"faillock --conf {CONF} --user {USER} | grep -c ' V$'")[1].strip()
        self.check("other accounts are not affected", bystander == "0", bystander)
        # The pause ends by itself: move the clock instead of waiting five minutes.
        self.sh("timedatectl set-ntp false 2>/dev/null; date -s '+4 minutes' > /dev/null")
        early = self.attempt(PROBE, True)
        self.check("four minutes later the account is still paused", early["rc"] == AUTH_ERR, early)
        self.sh("date -s '+75 seconds' > /dev/null")
        late = self.attempt(PROBE, True)
        self.check("after five minutes the right password works again, and the count is cleared", late["rc"] == SUCCESS and self.tally(PROBE) == 0, (late, self.tally(PROBE)))
        self.sh(f"date -s @{int(time.time())} > /dev/null")
        # An administrator's release.
        for _ in range(6):
            self.attempt(PROBE, False)
        self.check("paused again after six more", self.attempt(PROBE, True)["rc"] == AUTH_ERR)
        self.release(PROBE)
        self.check("an administrator can release the account at once", self.attempt(PROBE, True)["rc"] == SUCCESS)
        # The settings file gone: sign-in must go on working (uncounted), and the security check must say so.
        self.sh(f"mv {CONF} {CONF}.away")
        ok, wrong = self.attempt(PROBE, True), self.attempt(PROBE, False)
        told = self.facts("print(json.dumps({'lockout': security.lockout()}))")
        self.sh(f"mv {CONF}.away {CONF}")
        self.check("without its settings file the protection is off, and nobody is locked out by that", ok["rc"] == SUCCESS and wrong["rc"] == AUTH_ERR, (ok, wrong))
        self.check("and the security check reports wrong passwords as not limited", told == {"lockout": None}, told)
        self.check("with the file back, the protection reads as before", self.facts("print(json.dumps(security.lockout()))") == {"deny": 6, "unlock": 300})
        self.release(PROBE)
        # A new password set by an administrator through the system service ends a pause.
        for _ in range(6):
            self.attempt(PROBE, False)
        paused = self.attempt(PROBE, True)["rc"]
        self.sh(f"(umask 077; head -c 18 /dev/urandom | base64 > {T}/secret-{PROBE})")
        set_it = self.sh("busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 SetPassword ss " + PROBE + f" \"$(cat {T}/secret-{PROBE})\"; echo exit=$?")
        after = self.attempt(PROBE, True)
        self.check("a new password set by an administrator works at once, even during a pause", paused == AUTH_ERR and set_it.endswith("exit=0") and after["rc"] == SUCCESS, (paused, set_it[-200:], after))
        unknown = [self.attempt("no-such-person", False)["rc"] for _ in range(2)]
        self.check("an account that does not exist is refused like any other", all(rc != SUCCESS for rc in unknown), unknown)
        self.sh(f"pkill -u {PROBE}; userdel -r {PROBE} 2>&1; rm -f /var/lib/faillock/{PROBE} {T}/secret-{PROBE}")
        self.check("the test account is gone again", self.sh(f"id {PROBE} 2>&1 | grep -c 'no such user'") == "1")

    def lock_screen(self) -> None:
        print("-- guessing at the lock screen", flush=True)
        locked = lambda: self.ush("pgrep -x gtklock") != ""  # noqa: E731
        self.release(USER)
        self.vm.key("super+l")
        if self.step("Super+L locks the screen", self.vm.until, locked, 8, 0.4, "the lock screen") is None:
            return
        time.sleep(1.5)
        counted = []
        for n in range(1, 7):
            self.vm.key("ctrl+a")
            self.vm.key("backspace")
            self.vm.type("not-the-password")
            self.vm.key("enter")
            try:
                self.vm.until(lambda: self.tally(USER) >= n, 12, 0.5, "the wrong password to be counted")
            except VMError:
                pass
            counted.append(self.tally(USER))
            time.sleep(4.5)                                # a refusal is deliberately slow; typing is ignored until it is over
        self.check("the lock screen counts each wrong password", counted == [1, 2, 3, 4, 5, 6], counted)
        self.check("six wrong passwords do not unlock", locked())
        if counted[-1] == 6:
            self.vm.key("ctrl+a")
            self.vm.key("backspace")
            self.vm.type(demo_password())
            self.vm.key("enter")
            time.sleep(4.5)
            self.shot("lock-paused")
            self.check("after six, the right password does not unlock either", locked() and self.tally(USER) == 6, self.tally(USER))
        self.release(USER)
        if locked():
            self.vm.key("ctrl+a")
            self.vm.key("backspace")
            self.vm.type(demo_password())
            self.vm.key("enter")
        self.step("once released, the right password unlocks", self.vm.until, lambda: not locked(), 12, 0.4, "the lock screen to go")
        self.check("and unlocking clears the count", self.tally(USER) == 0, self.tally(USER))

    def settings_page(self) -> None:
        print("-- Settings > Security", flush=True)
        self.ush("rm -f /tmp/app-settings.log")
        self.vm.app("settings", "--page", "security")
        time.sleep(6)
        log = self.ush("cat /tmp/app-settings.log 2>/dev/null")
        self.check("the Security page opens without errors", "Traceback" not in log and self.ush("pgrep -fc '[a]shref[.]settings[.]main'") != "0", log[-400:])
        self.shot("settings")
        self.ush("pkill -f '[a]shref[.]settings[.]main'; true")
        time.sleep(1)

    def login_screen(self) -> None:
        print("-- guessing at the login screen", flush=True)
        greeter = lambda: self.sh("pgrep -fc 'ashref[.]greeter[.]main'") != "0"  # noqa: E731
        sessions = lambda: self.sh(f"loginctl list-sessions --no-legend | grep -c ' {USER} .* user '")  # noqa: E731
        refusals = lambda: int(self.sh("journalctl -b -u greetd --no-pager | grep -c 'authentication error'") or 0)  # noqa: E731
        self.release(USER)
        self.vm.shell("logout", user=USER)
        try:
            self.vm.until(greeter, 12, 0.5, "the login screen")
        except VMError:
            self.vm.key("enter")                           # signing out asks first
        if self.step("signing out returns to the login screen", self.vm.until, greeter, 30, 0.5, "the login screen") is None:
            return
        self.vm.until(lambda: sessions() == "0", 15, 0.5, "the session to end")
        time.sleep(3)
        counted = []
        for n in range(1, 7):
            before = refusals()
            self.vm.type("not-the-password")
            self.vm.key("enter")
            try:
                self.vm.until(lambda: refusals() > before, 20, 0.5, "the refusal")
            except VMError:
                pass
            counted.append(self.tally(USER))
            time.sleep(1.5)
        self.check("the login screen counts each wrong password", counted == [1, 2, 3, 4, 5, 6], counted)
        said = self.sh("journalctl -b --no-pager | grep 'login refuse[d]: ' | tail -1")
        self.check("and calls each of them a wrong password", "That password isn't right." in said, said)
        before = refusals()
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("after six, the right password is refused at the login screen", self.vm.until, lambda: refusals() > before, 20, 0.5, "the refusal")
        time.sleep(1.5)
        self.shot("greeter-paused")
        self.check("nobody was signed in", sessions() == "0", sessions())
        said = self.sh("journalctl -b --no-pager | grep 'login refuse[d]: ' | tail -1")     # the brackets keep the search from finding itself
        self.check("the login screen explains the pause and how long is left", "Too many wrong passwords. Try again in 5 minute" in said, said)
        self.release(USER)
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("once released, the right password starts the desktop", self.vm.until, lambda: self.ush("systemctl --user is-active ashref-shell") == "active", 40, 1, "the desktop")
        self.check("signing in clears the count", self.tally(USER) == 0, self.tally(USER))
        failed = self.sh("systemctl --failed --no-legend")
        self.check("no failed services after all of this", failed == "", failed)

    def centre(self) -> None:
        print("-- Security Center", flush=True)
        call = "from ashref.core import system\nimport json\nprint(system.ashrefd(%s))"
        root = lambda what: self.vm.sh("PYTHONPATH=/usr/lib/ashref python3 -", stdin=call % what + "\n", timeout=110)[1].strip()
        refused = self.ush("PYTHONPATH=/usr/lib/ashref python3 - 2>&1 <<'PYEOF'\n" + call % "'InspectSystem'" + "\nPYEOF")
        self.check("the inspection is refused to a program outside the session at the computer", "authorized" in refused, refused[-200:])
        try:
            seen = json.loads(root("'InspectSystem'"))
        except ValueError as e:
            seen = {}
            self.check("the inspection answers", False, e)
        if seen:
            self.check("the inspection finds no empty password, second root, unsigned source, loose file or strange setuid program",
                       not any(seen[k] for k in ("empty_passwords", "unsigned_sources", "world_writable", "strange_setuid", "insecure_apt")) and seen["zero"] == ["root"] and seen["root_locked"], str(seen)[:600])
            self.check("nothing listens to the network", not [e for e in seen["listening"] if e["reach"] == "network"], seen["listening"])
            self.check("the inspection carries no password hash", "$y$" not in json.dumps(seen) and "$6$" not in json.dumps(seen))
        # a fault is planted, found and taken away again
        self.vm.sh("printf 'deb [trusted=yes] http://127.0.0.1/ x y\n' > /etc/apt/sources.list.d/planted.list; install -m 4755 /bin/true /usr/bin/planted; touch /etc/planted; chmod 666 /etc/planted")
        try:
            seen = json.loads(root("'InspectSystem'"))
            self.check("a planted unsigned source, setuid program and loose file are all found",
                       "planted.list" in str(seen["unsigned_sources"]) and "/usr/bin/planted" in str(seen["strange_setuid"]) and "/etc/planted" in str(seen["world_writable"]), str(seen)[:600])
        finally:
            self.vm.sh("rm -f /etc/apt/sources.list.d/planted.list /usr/bin/planted /etc/planted")
        self.vm.sh("cp -a /usr/share/common-licenses/BSD /root/BSD.kept && echo planted >> /usr/share/common-licenses/BSD")
        try:
            found = json.loads(root("'CheckIntegrity'"))
            self.check("a changed system file is found by its sum", any(f["path"].endswith("common-licenses/BSD") and not f["settings"] for f in found), found[:5])
        finally:
            self.vm.sh("cp -a /root/BSD.kept /usr/share/common-licenses/BSD; rm -f /root/BSD.kept")
        self.vm.sh("logger --id=$$ -t sshd 'Failed password for root from 1.2.3.4 port 5 ssh2'")
        self.vm.sh("runuser -u " + USER + " -- logger -t kernel '[UFW BLOCK] IN=eth0 SRC=6.6.6.6 PROTO=TCP DPT=22'; sleep 1")
        self.check("an ordinary program can't put an invented firewall event into the list", "6.6.6.6" not in root("'GetSecurityEvents', 'i', 1"))
        rare = self.sh("for m in dccp sctp rds tipc n-hdlc; do modprobe -n -v $m 2>&1 | grep -q /bin/false || echo $m; done")
        self.check("network protocols nobody here uses can't be loaded", rare == "", rare)
        self.ush("rm -f /tmp/app-security.log")
        for page in ("dashboard", "firewall", "permissions", "apparmor", "boot", "kernel", "encryption", "updates", "holes", "privacy", "events", "integrity", "recovery", "audit"):
            self.vm.app("security", "--page", page)
            time.sleep(1.6)
        log = self.ush("cat /tmp/app-security.log 2>/dev/null; journalctl --user -o cat --since -60s | grep -A6 'section .* failed'")
        self.check("all fourteen sections open without errors", "Traceback" not in log and "failed to build" not in log and self.ush("pgrep -fc '[a]shref[.]apps[.]security'") != "0", log[-500:])
        self.shot("centre")
        self.ush("pkill -9 -f '[a]shref[.]apps[.]security'; true")
        self.check("the protection stays when the Security Center is killed", "active" in self.sh("ufw status") and self.sh("sysctl -n kernel.yama.ptrace_scope") != "0")

    def run(self) -> int:
        for section in (self.in_force, self.tried, self.guessing, self.lock_screen, self.settings_page, self.centre, self.login_screen):
            try:
                section()
            except VMError as e:
                self.check(f"{section.__name__.replace('_', ' ')}: ran to its end", False, e)
        print(f"\n{self.count - len(self.failed)} of {self.count} checks passed" + ("" if not self.failed else "; failed: " + "; ".join(self.failed)))
        return 1 if self.failed else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--keep", action="store_true", help="leave the VM running afterwards")
    p.add_argument("--name", default="security")
    a = p.parse_args()
    isos = sorted((ROOT / "out").glob("ashref-os-*.iso"))
    if not isos:
        print("no ISO in out/: run the build first", file=sys.stderr)
        return 2
    if os.environ.get("ASHREF_VBOX"):                    # the machine tools/vbox.py speaks to: switched on from the host, freshly started with the image
        from vbox import VBox
        vm, a.keep = VBox("live"), True
    else:
        vm = VM(a.name)
        vm.stop(force=True)
        vm.start(isos[-1])
    print(f"image: {isos[-1].name}", flush=True)
    try:
        vm.wait(240)
        vm.until(lambda: vm.ush("systemctl --user is-active ashref-shell", user=USER)[1].strip() == "active", 120, 1, "the desktop")
        time.sleep(4)
        return Security(vm).run()
    except VMError as e:
        print(f"FAIL  the test ran to its end  [{e}]\n")
        return 1
    finally:
        if not a.keep:
            vm.stop(force=True)


if __name__ == "__main__":
    sys.exit(main())
