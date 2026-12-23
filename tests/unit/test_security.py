"""Unit tests for the security readings, the files that put the protections in place, and the installer's layout check.

python3 -m unittest discover -s tests/unit"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("NEXUS_CODE") or str(ROOT / "src"))
from nexus.core import security  # noqa: E402

PACKAGING = ROOT / "packaging"
# What pam-auth-update writes from the three profiles in packaging/desktop/pam (checked on the built image by tests/vm).
COMMON_AUTH = """# comment
auth	[success=ok new_authtok_reqd=ok ignore=ignore service_err=ignore default=die]	pam_faillock.so preauth conf=/etc/security/nexus-faillock.conf
auth	[success=2 default=ignore]	pam_unix.so nullok
auth	[default=ignore]		pam_faillock.so authfail conf=/etc/security/nexus-faillock.conf
auth	requisite			pam_deny.so
auth	required			pam_permit.so
auth	optional			pam_faillock.so authsucc conf=/etc/security/nexus-faillock.conf
"""
PLAIN_AUTH = "auth	[success=1 default=ignore]	pam_unix.so nullok\nauth	requisite			pam_deny.so\nauth	required			pam_permit.so\n"
DISK = {"plain": [{"name": "vda", "type": "disk", "children": [{"name": "vda1", "type": "part", "mountpoints": ["/boot"]}, {"name": "vda2", "type": "part", "mountpoints": ["/"]}]}],
        "encrypted": [{"name": "vda", "type": "disk", "children": [{"name": "vda1", "type": "part", "mountpoints": ["/boot"]},
                      {"name": "vda2", "type": "part", "mountpoints": [None], "children": [{"name": "luks-1", "type": "crypt", "mountpoints": ["/"]}]}]}],
        "lvm-in-luks": [{"name": "sda", "type": "disk", "children": [{"name": "sda2", "type": "part", "children": [
            {"name": "c", "type": "crypt", "children": [{"name": "vg-root", "type": "lvm", "mountpoints": ["/"]}]}]}]}],
        "only-data-encrypted": [{"name": "vda", "type": "disk", "children": [{"name": "vda2", "type": "part", "mountpoints": ["/"]},
                                {"name": "vda3", "type": "part", "children": [{"name": "data", "type": "crypt", "mountpoints": ["/data"]}]}]}]}


class Tree(unittest.TestCase):
    """A made-up system to read from."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def put(self, path: str, text: str | bytes = ""):
        f = self.root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text) if isinstance(text, bytes) else f.write_text(text)

    def kernel(self, **changed):
        for key, value in security.HARDENING.items():
            self.put("proc/sys/" + key.replace(".", "/"), changed.get(key.replace(".", "_"), value) + "\n")

    def protected(self):
        """An installed system with everything in place."""
        self.kernel()
        self.put("etc/pam.d/common-auth", COMMON_AUTH)
        self.put("etc/security/nexus-faillock.conf", (PACKAGING / "desktop/misc/nexus-faillock.conf").read_text())
        self.put("etc/apt/apt.conf.d/20auto-upgrades", 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n')
        self.put("sys/module/apparmor/parameters/enabled", "Y\n")
        self.put("sys/kernel/security/apparmor/profiles", "one (enforce)\ntwo (enforce)\n")
        self.put("sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c", b"\x06\x00\x00\x00\x01")
        self.put("etc/greetd/config.toml", '[terminal]\nvt = 7\n[default_session]\ncommand = "x"\nuser = "_greetd"\n')

    def checks(self, disk="encrypted", lock_after=600, firewall={"enabled": True, "rules": []}):
        done = types.SimpleNamespace(stdout=json.dumps({"blockdevices": DISK[disk]}))
        with unittest.mock.patch.object(security.subprocess, "run", return_value=done):
            return {c.key: c for c in security.checks(lock_after, firewall, self.root)}


class KernelSettings(Tree):
    def test_the_shipped_file_is_the_table(self):
        lines = [l for l in security.sysctl_file().splitlines() if l and not l.startswith("#")]
        parsed = {k.strip().lstrip("-"): v.strip() for k, v in (l.split("=", 1) for l in lines)}
        self.assertEqual(parsed.pop("vm.swappiness"), "100")
        self.assertEqual(parsed, security.HARDENING)
        self.assertEqual(len(lines), len(set(lines)))
        for line in lines:        # a setting that does not exist without IPv6 must not stop the others
            self.assertEqual(line.startswith("-"), "net.ipv6." in line, line)
        self.assertGreater(len(security.HARDENING), 25)

    def test_an_update_from_1_0_replaces_the_file_that_version_wrote(self):
        import hashlib
        first = "vm.swappiness = 100\nkernel.dmesg_restrict = 1\nkernel.kptr_restrict = 1\nfs.protected_fifos = 2\nfs.protected_regular = 2\n"
        preinst = (PACKAGING / "desktop.preinst").read_text()
        self.assertIn(hashlib.sha256(first.encode()).hexdigest(), preinst)       # only that exact file is taken away
        self.assertIn("dpkg-query -S", preinst)                                   # and only while no package owns it
        self.assertIn('cp "$ROOT/packaging/desktop.preinst" "$D/DEBIAN/preinst"', (ROOT / "build/02-packages.sh").read_text())
        for key in ("kernel.dmesg_restrict", "kernel.kptr_restrict", "fs.protected_fifos", "fs.protected_regular"):   # nothing 1.0 set is lost
            self.assertIn(key, security.HARDENING)

    def test_user_namespaces_stay_available(self):
        # The browser's and nexus-sandbox's isolation is built on them; switching them off would remove a protection.
        self.assertNotIn("kernel.unprivileged_userns_clone", security.HARDENING)
        self.assertNotIn("user.max_user_namespaces", security.HARDENING)

    def test_what_is_in_force_is_counted(self):
        self.kernel()
        self.assertEqual(security.kernel(self.root), (len(security.HARDENING), len(security.HARDENING), []))
        self.kernel(kernel_yama_ptrace_scope="0", fs_suid_dumpable="2", kernel_core_pattern="core")
        good, read, differ = security.kernel(self.root)
        self.assertEqual((read - good, sorted(differ)), (3, ["fs.suid_dumpable", "kernel.core_pattern", "kernel.yama.ptrace_scope"]))

    def test_a_stricter_value_counts_and_an_unreadable_one_is_left_out(self):
        self.kernel(kernel_unprivileged_bpf_disabled="2", kernel_kptr_restrict="2", kernel_yama_ptrace_scope="3", kernel_perf_event_paranoid="4")
        self.assertEqual(security.kernel(self.root)[2], [])
        self.kernel(kernel_perf_event_paranoid="2", net_ipv4_tcp_syncookies="2")        # weaker, and "not what was asked for"
        self.assertEqual(sorted(security.kernel(self.root)[2]), ["kernel.perf_event_paranoid", "net.ipv4.tcp_syncookies"])
        self.kernel()
        (self.root / "proc/sys/net/core/bpf_jit_harden").unlink()                       # administrators only, on a real system
        self.assertEqual(security.kernel(self.root), (len(security.HARDENING) - 1, len(security.HARDENING) - 1, []))
        self.assertEqual(security.kernel(self.root / "nowhere"), (0, 0, []))


class SignIn(Tree):
    def test_the_shipped_rule(self):
        self.put("etc/pam.d/common-auth", COMMON_AUTH)
        self.put("etc/security/nexus-faillock.conf", (PACKAGING / "desktop/misc/nexus-faillock.conf").read_text())
        self.assertEqual(security.lockout(self.root), {"deny": 6, "unlock": 300})

    def test_no_rule_means_no_protection(self):
        self.assertIsNone(security.lockout(self.root))
        self.put("etc/pam.d/common-auth", PLAIN_AUTH)
        self.assertIsNone(security.lockout(self.root))
        self.put("etc/security/faillock.conf", "deny = 3\n")                     # settings alone do nothing
        self.assertIsNone(security.lockout(self.root))
        half = "\n".join(l for l in COMMON_AUTH.splitlines() if "preauth" not in l)   # counted, never acted on
        self.put("etc/pam.d/common-auth", half)
        self.assertIsNone(security.lockout(self.root))
        self.put("etc/pam.d/common-auth", COMMON_AUTH.replace("auth	[success=ok", "#auth	[success=ok"))
        self.assertIsNone(security.lockout(self.root))

    def test_a_missing_settings_file_means_no_protection_and_no_lockout_of_everyone(self):
        self.put("etc/pam.d/common-auth", COMMON_AUTH)              # the rules name a file that is not there
        self.assertIsNone(security.lockout(self.root))
        self.protected()
        (self.root / "etc/security/nexus-faillock.conf").unlink()
        found = self.checks()["lockout"]
        self.assertEqual((found.state, found.text), ("attention", "Not limited: wrong passwords can be tried without pause"))
        # ... and the rule that checks the pause lets sign-in go on in that case instead of refusing everybody
        rule = (PACKAGING / "desktop/pam/nexus-faillock-preauth").read_text()
        self.assertIn("service_err=ignore", rule)
        self.assertIn("default=die", rule)

    def test_other_ways_to_write_the_rule(self):
        self.put("etc/pam.d/common-auth", COMMON_AUTH.replace(" conf=/etc/security/nexus-faillock.conf", ""))
        self.assertEqual(security.lockout(self.root), {"deny": 3, "unlock": 600})              # the module's own defaults
        self.put("etc/security/faillock.conf", "# deny = 99\ndeny=4   # four\n unlock_time = 0\n")
        self.assertEqual(security.lockout(self.root), {"deny": 4, "unlock": 0})
        self.put("etc/pam.d/common-auth", COMMON_AUTH.replace("authfail conf=/etc/security/nexus-faillock.conf", "authfail deny=8 unlock_time=120"))
        self.assertEqual(security.lockout(self.root), {"deny": 8, "unlock": 120})
        self.put("etc/security/faillock.conf", "deny = 0\n")
        self.put("etc/pam.d/common-auth", COMMON_AUTH.replace(" conf=/etc/security/nexus-faillock.conf", ""))
        self.assertIsNone(security.lockout(self.root))                                          # 0 switches counting off

    def test_the_profiles_name_the_settings_file_that_is_shipped(self):
        profiles = sorted((PACKAGING / "desktop/pam").iterdir())
        self.assertEqual([p.name for p in profiles], ["nexus-faillock", "nexus-faillock-preauth", "nexus-faillock-reset", "nexus-faillock-tally"])
        tally = profiles.pop().read_text()
        self.assertIn("Session-Interactive-Only: yes", tally)
        self.assertIn("\toptional\t\t\tpam_exec.so quiet /usr/lib/nexus/faillock-tally\n", tally)
        steps = {}
        for p in profiles:
            text = p.read_text()
            fields = dict(l.split(": ", 1) for l in text.splitlines() if ": " in l and not l.startswith("\t"))
            self.assertEqual((fields["Default"], set(fields) >= {"Name", "Priority", "Auth-Type"}), ("yes", True), p.name)
            rule = [l for l in text.splitlines() if l.startswith("\t")]
            self.assertEqual(len(rule), 1, p.name)
            self.assertIn("conf=/etc/security/nexus-faillock.conf", rule[0])
            steps[rule[0].split()[-2]] = (fields["Auth-Type"], int(fields["Priority"]), rule[0].split("pam_faillock.so")[0].strip())
        # Before the password check: refuse while paused. After a failed one: count it, and leave the answer to the
        # rule that follows (pam_deny), so programs are told "wrong password" and not some other error. After a good
        # one: clear the count.
        self.assertEqual(steps, {"preauth": ("Primary", 1024, "[success=ok new_authtok_reqd=ok ignore=ignore service_err=ignore default=die]"),
                                 "authfail": ("Primary", 0, "[default=ignore]"), "authsucc": ("Additional", 0, "optional")})
        self.assertEqual(security.FAILLOCK_CONF, "/etc/security/nexus-faillock.conf")
        conf = (PACKAGING / "desktop/misc/nexus-faillock.conf").read_text()
        for line in ("dir = /var/lib/faillock", "deny = 6", "fail_interval = 900", "unlock_time = 300"):
            self.assertIn("\n" + line + "\n", conf)
        build = (ROOT / "build/02-packages.sh").read_text()
        for needed in ("/etc/security/nexus-faillock.conf", "/usr/share/pam-configs/", "/var/lib/faillock", "/etc/sysctl.d/60-nexus.conf"):
            self.assertIn(needed, build)
        self.assertIn("pam-auth-update --package", (PACKAGING / "desktop.postinst").read_text())
        self.assertIn("pam-auth-update --package --remove nexus-faillock-preauth nexus-faillock nexus-faillock-reset nexus-faillock-tally", (PACKAGING / "desktop.prerm").read_text())

    def test_the_count_file_is_made_only_for_people_and_only_by_root(self):
        """The helper that lets the lock screen count: run here without root, so it must do nothing at all."""
        script = PACKAGING / "desktop/misc/faillock-tally"
        import subprocess
        for env in ({"PAM_TYPE": "open_session", "PAM_USER": "ada"}, {"PAM_TYPE": "close_session", "PAM_USER": "ada"}, {"PAM_TYPE": "open_session", "PAM_USER": "../etc/passwd"}, {}):
            done = subprocess.run(["sh", str(script)], env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), env)
        text = script.read_text()
        for guard in ('[ "${PAM_TYPE:-}" = open_session ]', '"$(id -u)" = 0', '""|*/*|.*) exit 0', '[ "$uid" -ge 1000 ]', '[ ! -L "$file" ]'):
            self.assertIn(guard, text)


class Readings(Tree):
    def test_an_encrypted_system_is_told_from_an_encrypted_data_drive(self):
        self.assertIsNone(security.crypt_root(DISK["plain"]))
        self.assertIsNotNone(security.crypt_root(DISK["encrypted"]))
        self.assertIsNotNone(security.crypt_root(DISK["lvm-in-luks"]))
        self.assertIsNone(security.crypt_root(DISK["only-data-encrypted"]))
        self.assertIsNone(security.crypt_root([]))

    def test_secure_boot(self):
        self.assertIn("legacy BIOS", security.secure_boot(self.root))
        (self.root / "sys/firmware/efi/efivars").mkdir(parents=True)
        self.assertEqual(security.secure_boot(self.root), "Unknown")
        self.put("sys/firmware/efi/efivars/SecureBoot-x", b"\x06\x00\x00\x00\x00")
        self.assertTrue(security.secure_boot(self.root).startswith("Off"))
        self.put("sys/firmware/efi/efivars/SecureBoot-x", b"\x06\x00\x00\x00\x01")
        self.assertEqual(security.secure_boot(self.root), "On")
        self.put("sys/firmware/efi/efivars/SecureBoot-x", b"")
        self.assertEqual(security.secure_boot(self.root), "Unknown")

    def test_a_protected_system(self):
        self.protected()
        found = self.checks()
        self.assertEqual({k: c.state for k, c in found.items()}, {
            "firewall": "good", "updates": "good", "channel": "info", "encryption": "good", "secure-boot": "good", "lock": "good", "ask": "info",
            "lockout": "good", "account": "good", "apparmor": "good", "kernel": "good"})
        self.assertEqual(security.summary(list(found.values())), (9, 0))
        self.assertIn("After 6 wrong passwords an account refuses sign-in for 5 minutes", found["lockout"].text)
        self.assertIn("2 profiles", found["apparmor"].text)
        self.assertIn(f"{len(security.HARDENING)} of {len(security.HARDENING)}", found["kernel"].text)
        text = security.as_text(list(found.values()))
        self.assertTrue(text.startswith("9 protections in place\n✓ Firewall: On"), text)
        self.assertEqual(text.count("\n"), 11)

    def test_whatever_is_missing_is_said(self):
        self.protected()
        self.kernel(kernel_yama_ptrace_scope="0")
        self.put("etc/pam.d/common-auth", PLAIN_AUTH)
        self.put("etc/apt/apt.conf.d/20auto-upgrades", 'APT::Periodic::Unattended-Upgrade "0";\n')
        self.put("sys/module/apparmor/parameters/enabled", "N\n")
        self.put("sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c", b"\x06\x00\x00\x00\x00")
        self.put("etc/greetd/config.toml", '[initial_session]\ncommand = "/usr/bin/nexus-session"\nuser = "ada"\n')
        found = self.checks(disk="only-data-encrypted", lock_after=0, firewall={"enabled": False, "rules": []})
        self.assertEqual({k for k, c in found.items() if c.state == "attention"},
                         {"firewall", "updates", "encryption", "secure-boot", "lock", "lockout", "account", "apparmor", "kernel"})
        self.assertIn("kernel.yama.ptrace_scope", found["kernel"].text)
        self.assertIn("ada", found["account"].text)
        self.assertTrue(security.as_text(list(found.values())).startswith("0 protections in place, 9 need attention"))

    def test_what_cannot_be_read_is_not_called_safe(self):
        found = self.checks(firewall=None, lock_after=None)                       # an empty tree: nothing can be read
        self.assertEqual(found["firewall"].state, "info")
        self.assertEqual(found["kernel"].state, "info")
        self.assertNotIn("lock", found)
        self.assertEqual(found["apparmor"].state, "attention")
        self.assertEqual(found["lockout"].state, "attention")
        with unittest.mock.patch.object(security.subprocess, "run", side_effect=OSError("no lsblk")):
            self.assertEqual(security.encryption(self.root), "Unknown")

    def test_the_live_system_is_described_as_what_it_is(self):
        self.protected()
        (self.root / "run/live/medium").mkdir(parents=True)
        found = self.checks()
        self.assertEqual((found["updates"].state, found["encryption"].state, found["account"].state), ("info", "info", "info"))
        self.assertIn("password is public", found["account"].text)

    def test_the_update_channel_is_reported_with_its_key(self):
        self.protected()
        self.put("etc/apt/sources.list.d/nexus.sources", "Types: deb\nURIs: https://updates.example.org/nexus\nSuites: stable\nComponents: main\n")
        self.assertEqual(self.checks()["channel"].state, "attention")             # a channel without a signing key is refused
        self.assertIn("no signing key", self.checks()["channel"].text)


class InstallerLayoutCheck(unittest.TestCase):
    """packaging/installer/.../nexuscheck: an encrypted system must keep /boot outside the encrypted partition."""

    @classmethod
    def setUpClass(cls):
        fake = types.ModuleType("libcalamares")
        fake.globalstorage, fake.utils = types.SimpleNamespace(), types.SimpleNamespace(debug=lambda *_a: None)
        path = PACKAGING / "installer/root/usr/lib/nexus/calamares-modules/nexuscheck/main.py"
        with unittest.mock.patch.dict(sys.modules, {"libcalamares": fake}):
            spec = importlib.util.spec_from_file_location("nexuscheck", path)
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)
        cls.fake = fake

    PLAIN = {"mountPoint": "/", "fs": "ext4", "fsName": "ext4"}
    LOCKED = {"mountPoint": "/", "fs": "ext4", "fsName": "luks2", "luksMapperName": "luks-1234", "luksPassphrase": "not-a-real-passphrase"}
    BOOT = {"mountPoint": "/boot", "fs": "ext4", "fsName": "ext4"}
    EFI = {"mountPoint": "/boot/efi", "fs": "fat32", "fsName": "fat32"}

    def test_layouts_that_start(self):
        for layout in ([self.PLAIN], [self.BOOT, self.PLAIN], [self.EFI, self.BOOT, self.LOCKED], [self.BOOT, self.LOCKED, {"mountPoint": "", "fs": "unformatted"}]):
            self.assertIsNone(self.module.problem(layout), layout)

    def test_layouts_that_would_not(self):
        old_format = {"mountPoint": "/", "fs": "ext4", "fsName": "luks"}
        cases = {"needs a separate /boot": [self.EFI, self.LOCKED], "needs a separate /boot ": [old_format],
                 "must not be encrypted": [dict(self.BOOT, luksMapperName="luks-b"), self.LOCKED]}
        for expected, layout in cases.items():
            found = self.module.problem(layout)
            self.assertIsNotNone(found, layout)
            self.assertIn(expected.strip(), found[0])
            self.assertEqual(len(found), 2)
            self.assertIn("nothing has been installed", found[1])     # and says what did happen to the drive
            self.assertIn("have been formatted", found[1])

    def test_only_a_layout_known_to_fail_is_refused(self):
        for layout in (None, [], [self.BOOT], ["text"], [{"fs": "ext4"}]):       # nothing to judge: the installer's own steps decide
            self.assertIsNone(self.module.problem(layout), layout)

    def test_the_job_reports_without_the_passphrase(self):
        said = []
        self.fake.utils.debug = said.append
        self.fake.globalstorage.contains = lambda key: key == "partitions"
        self.fake.globalstorage.value = lambda key: [self.EFI, self.BOOT, self.LOCKED]
        with unittest.mock.patch.dict(self.module.__dict__, {"libcalamares": self.fake}):
            self.assertIsNone(self.module.run())
            self.fake.globalstorage.value = lambda key: [self.LOCKED]
            self.assertIn("separate /boot", self.module.run()[0])
            self.fake.globalstorage.contains = lambda key: False
            self.assertIsNone(self.module.run())
        self.assertIn("nexuscheck: the layout can start", said)
        layout = json.loads(said[0].split("nexuscheck: layout ", 1)[1])
        self.assertEqual(layout["/"], {"fs": "ext4", "fsName": "luks2", "luksMapperName": "luks-1234", "luksPassphrase": "set"})
        self.assertEqual(layout["/boot"], {"fs": "ext4", "fsName": "ext4"})
        self.assertFalse(any("not-a-real-passphrase" in line for line in said), said)

    def test_it_runs_once_the_layout_is_known_and_the_installer_makes_luks2(self):
        conf = PACKAGING / "installer/root/etc/calamares"
        steps = [l.split("#")[0].strip() for l in (conf / "settings.conf").read_text().split("- exec:")[1].split("- show:")[0].splitlines() if l.strip().startswith("- ")]
        # the installer fills in the layout while it partitions; nothing may be copied before the check
        self.assertEqual(steps[:4], ["- partition", "- nexuscheck", "- mount", "- unpackfs"])
        partition = (conf / "modules/partition.conf").read_text()
        self.assertRegex(partition, r"(?m)^luksGeneration:\s+luks2$")
        self.assertRegex(partition, r'(?s)name:\s+"boot".*?noEncrypt:\s+true.*?mountPoint:\s+"/boot"')


if __name__ == "__main__":
    unittest.main()
