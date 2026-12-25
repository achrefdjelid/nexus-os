"""What came with 4.7.0."""
import re
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


class SettingsOrder(unittest.TestCase):
    def test_every_page_has_one_place(self):
        """Read from the source: the settings window itself needs a display."""
        from ashref.core.search import PAGES
        text = (ROOT / "src/ashref/settings/main.py").read_text()
        groups = {}
        exec(text[text.index("GROUPS = ["):text.index("TABS = {")], groups)
        placed = [p for g in groups["GROUPS"] for p in g[3]]
        self.assertEqual(sorted(placed), sorted(p[0] for p in PAGES))
        self.assertEqual(len(placed), len(set(placed)))
        self.assertTrue(set(groups["ALIASES"].values()) <= set(placed))
        made = "".join(p.read_text() for p in (ROOT / "src/ashref/settings").glob("*.py") if p.name != "main.py")
        built = set(re.findall(r'"([a-z]+)": [A-Z]', "".join(re.findall(r"^PAGES = (.*)$", made, re.M))))
        self.assertEqual(built, set(placed))


class Battery(unittest.TestCase):
    def supply(self, **devices):
        import tempfile
        root = Path(tempfile.mkdtemp())
        for name, files in devices.items():
            (root / name).mkdir()
            for k, v in files.items():
                (root / name / k).write_text(v + "\n")
        return root

    def test_on_battery(self):
        from ashref.core import system
        bat, ac = {"type": "Battery"}, {"type": "Mains", "online": "1"}
        self.assertTrue(system.on_battery(self.supply(BAT0=bat, AC=ac | {"online": "0"})))
        self.assertFalse(system.on_battery(self.supply(BAT0=bat, AC=ac)))
        self.assertFalse(system.on_battery(self.supply(BAT0=bat, AC=ac | {"online": "0"}, ucsi=ac | {"type": "USB"})))
        self.assertFalse(system.on_battery(self.supply(mouse=bat | {"scope": "Device"})))
        self.assertFalse(system.on_battery(self.supply()))

    def test_only_the_laptops_own_fast_screen_gets_quiet(self):
        from ashref.core import rates

        def out(name, now, *offers):
            return {"name": name, "enabled": True, "modes": [{"width": 1920, "height": 1080, "refresh": r, "current": r == now} for r in offers]}
        both = [out("eDP-1", 144.0, 144.0, 60.0, 48.0), out("DP-1", 144.0, 144.0, 60.0)]
        self.assertEqual(rates.calm(both, {}), {"eDP-1": "1920x1080@60000"})
        self.assertEqual(rates.calm([out("eDP-1", 60.0, 144.0, 60.0)], {}), {"eDP-1": "1920x1080@60000"})      # asked again later: the same
        self.assertEqual(rates.calm(both, {"eDP-1": {"mode": "1920x1080@144000"}}), {})
        self.assertEqual(rates.calm([out("eDP-1", 120.0, 120.0)], {}), {})

    def test_the_quiet_rate_wins_over_the_fast_one(self):
        import tempfile
        from ashref.core import config, wfconfig
        s = config.Settings(Path(tempfile.mkdtemp()) / "settings.json")
        s.set("display.fast", {"eDP-1": "1920x1080@144000"})
        self.assertIn("1920x1080@144000", wfconfig.render(s))
        s.set("display.calm", {"eDP-1": "1920x1080@60000"})
        self.assertIn("1920x1080@60000", wfconfig.render(s))
        self.assertNotIn("1920x1080@144000", wfconfig.render(s))


class CalmScreen(unittest.TestCase):
    """The shell's part, with a display and a charger that are only pretended."""
    def test_with_and_without_the_charger(self):
        try:
            from ashref.shell import main
        except (ImportError, ValueError, OSError) as e:
            self.skipTest(str(e))
        outs = [{"name": "eDP-1", "enabled": True, "modes": [{"width": 1920, "height": 1080, "refresh": r, "current": r == 144.0} for r in (144.0, 60.0)]}]
        kept = {"display.calm_on_battery": True, "display.calm": {}, "display.outputs": {}}
        me = unittest.mock.Mock()
        me.settings.get, me.settings.set = kept.get, kept.__setitem__
        with unittest.mock.patch.object(main.system, "on_battery", return_value=True) as power, unittest.mock.patch.object(main.system, "outputs", return_value=outs), \
                unittest.mock.patch.object(main.ui, "run_async", lambda work, done, *_: done(work())), unittest.mock.patch.object(main.GLib, "timeout_add") as later:
            main.Shell.calm_displays(me)
            self.assertEqual(kept["display.calm"], {"eDP-1": "1920x1080@60000"})
            power.return_value = False
            main.Shell.calm_displays(me)
            self.assertEqual(kept["display.calm"], {})
            later.assert_called_once()                # and then as fast as before


class Guardian(unittest.TestCase):
    """What the Security Center reads."""
    CLEAN = {"live": False, "empty_passwords": [], "root_locked": True, "zero": ["root"], "nopasswd": [], "unsigned_sources": [], "shadow_mode": "0o640", "world_writable": [], "strange_setuid": [],
             "reboot": False, "listening": [], "profiles": [], "insecure_apt": False}
    START = {"secure_boot": "On", "unsigned_modules": False}

    def audit(self, checks=(), packages=(), old=1.0, start=None, **seen):
        from ashref.core import guardian
        return {f.key: f for f in guardian.audit(self.CLEAN | seen, list(checks), start or self.START, list(packages), old)}

    def test_a_clean_system_has_no_open_finding(self):
        self.assertEqual([k for k, f in self.audit().items() if f.status != "passed"], [])

    def test_each_fault_is_found_with_its_severity(self):
        for fault, key, severity in (({"empty_passwords": ["guest"]}, "empty-passwords", "CRITICAL"), ({"zero": ["root", "toor"]}, "second-root", "CRITICAL"), ({"unsigned_sources": ["x.list: deb [trusted=yes]"]}, "unsigned-sources", "CRITICAL"),
                                     ({"insecure_apt": True}, "unsigned-sources", "CRITICAL"), ({"nopasswd": ["etc/sudoers: a ALL=NOPASSWD: ALL"]}, "sudo", "HIGH"), ({"strange_setuid": ["/usr/bin/x"]}, "setuid", "HIGH"),
                                     ({"world_writable": ["/etc/x"]}, "writable", "HIGH"), ({"shadow_mode": "0o644"}, "shadow", "HIGH"), ({"reboot": True}, "restart", "MEDIUM"), ({"root_locked": False}, "root", "LOW"),
                                     ({"packages": [{"name": "openssl", "security": True}]}, "holes", "HIGH"), ({"old": 24 * 30}, "lists", "MEDIUM"), ({"start": {"secure_boot": "Off. Turn it on", "unsigned_modules": False}}, "secure-boot", "MEDIUM")):
            found = self.audit(**fault)
            self.assertEqual([(k, f.severity) for k, f in found.items() if f.status == "open"], [(key, severity)])
            self.assertTrue(found[key].impact and found[key].remedy and found[key].evidence)

    def test_what_the_person_chose_is_not_called_a_fault_and_not_hidden(self):
        from ashref.core import security
        f = self.audit([security.Check("account", "Automatic sign-in", security.ATTENTION, "On for a")])["autologin"]
        self.assertEqual((f.status, f.severity), ("by choice", "LOW"))

    def test_facts_from_files(self):
        import tempfile
        from ashref.core import guardian
        r = Path(tempfile.mkdtemp())
        for d in ("etc/sudoers.d", "etc/apt/sources.list.d", "usr/bin", "opt"):
            (r / d).mkdir(parents=True)
        (r / "etc/shadow").write_text("root:!:1::::::\nann:$y$secrethash:1::::::\nopen::1::::::\n")
        (r / "etc/passwd").write_text("root:x:0:0::/root:/bin/bash\ntoor:x:0:0::/:/bin/sh\nann:x:1000:1000::/home/ann:/bin/bash\n")
        (r / "etc/sudoers").write_text("# ann NOPASSWD: ALL\n%sudo ALL=(ALL) ALL\n")
        (r / "etc/sudoers.d/x").write_text("ann ALL=(ALL) NOPASSWD: ALL\n")
        (r / "etc/apt/sources.list.d/a.sources").write_text("Types: deb\nTrusted: yes\n")
        (r / "etc/apt/sources.list.d/b.list").write_text("deb [trusted=yes] http://x y z\n")
        (r / "usr/bin/loose").write_text("")
        (r / "usr/bin/loose").chmod(0o666)
        f = guardian.facts(r)
        self.assertEqual((f["empty_passwords"], f["zero"], f["root_locked"], len(f["nopasswd"]), len(f["unsigned_sources"])), (["open"], ["root", "toor"], True, 1, 2))
        self.assertEqual([Path(p).name for p in f["world_writable"]], ["loose"])
        self.assertNotIn("secrethash", repr(f))

    def test_listening(self):
        from ashref.core.guardian import parse_listening
        got = parse_listening('tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))\ntcp LISTEN 0 5 127.0.0.1:631 0.0.0.0:*\nudp UNCONN 0 0 [::]:5353 [::]:*\ntcp LISTEN 0 5 [::1]:631 [::]:*\nudp UNCONN 0 0 127.0.0.53%lo:53 0.0.0.0:*\n')
        self.assertEqual([(e["program"], e["port"], e["reach"]) for e in got], [("sshd", "22", "network"), ("", "5353", "network"), ("", "53", "this computer"), ("", "631", "this computer"), ("", "631", "this computer")])

    def test_events_are_believed_only_from_the_system(self):
        import json
        from ashref.core.guardian import event, gather
        wrong = {"MESSAGE": "pam_unix(sudo:auth): authentication failure; user=ann", "SYSLOG_IDENTIFIER": "sudo", "__REALTIME_TIMESTAMP": "7200000000", "_UID": "1000"}
        self.assertEqual(event(wrong)["kind"], "sign-in")
        self.assertIsNone(event(wrong | {"SYSLOG_IDENTIFIER": "evil"}))
        self.assertIsNone(event({"MESSAGE": "[UFW BLOCK] SRC=1.2.3.4 DPT=22", "SYSLOG_IDENTIFIER": "kernel", "_UID": "1000", "_TRANSPORT": "syslog"}))
        self.assertIsNone(event({"MESSAGE": [1, 2], "_UID": "0"}))
        block = {"MESSAGE": "[UFW BLOCK] IN=eth0 SRC=1.2.3.4 PROTO=TCP DPT=22", "_TRANSPORT": "kernel", "__REALTIME_TIMESTAMP": "7200000000"}
        found = gather([json.dumps(block), json.dumps(block), "no json", "[]", json.dumps(wrong)])
        self.assertEqual(sorted(e["count"] for e in found), [1, 2])
        sudo = {"SYSLOG_IDENTIFIER": "sudo", "_UID": "0"}
        self.assertIsNone(event(sudo | {"MESSAGE": "root : PWD=/ ; USER=ann ; COMMAND=/bin/ls"}))
        self.assertEqual(event(sudo | {"MESSAGE": "ann : TTY=pts/0 ; PWD=/ ; USER=root ; COMMAND=/bin/ls /root"})["text"], "ann ran as root: /bin/ls /root")

    def test_waiting_updates_and_verify(self):
        from ashref.core.guardian import parse_profiles, parse_verify, parse_waiting
        got = parse_waiting("Inst vim [1] (2 Debian:13/stable [amd64])\nInst openssl [3.0] (3.1 Debian-Security:13/stable-security [amd64])\nConf vim (2 Debian:13/stable [amd64])\n")
        self.assertEqual([(p["name"], p["security"]) for p in got], [("openssl", True), ("vim", False)])
        self.assertEqual([(f["kind"], f["settings"]) for f in parse_verify("??5?????? c /etc/a\nmissing     /usr/b\n?????????   /usr/c\n")], [("changed", True), ("missing", False)])
        self.assertEqual([p["mode"] for p in parse_profiles("/usr/bin/man (enforce)\nbrave (unconfined)\nx y (complain)\n")], ["complain", "enforce", "unconfined"])

    def test_the_service_only_reads_and_still_asks(self):
        source = (ROOT / "src/ashref/daemon/ashrefd.py").read_text()
        self.assertIn('if method in ("GetAuditLog", "InspectSystem", "GetSecurityEvents", "CheckIntegrity"):\n        return ACTIONS["audit"]', source)
        self.assertNotIn("InspectSystem", source[source.index("OPEN = {"):source.index("ALONGSIDE = {")])


class Idle(unittest.TestCase):
    def line(self, **values):
        """What ashref-idle hands to swayidle for these settings."""
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "ashref"
            conf.mkdir()
            (conf / "settings.json").write_text(json.dumps({f"power.{k}": v for k, v in values.items()}))
            (Path(tmp) / "swayidle").write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            (Path(tmp) / "swayidle").chmod(0o755)
            script = (ROOT / "packaging/desktop/bin/ashref-idle").read_text().replace("/usr/lib/ashref", str(ROOT / "src"))
            env = dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}", XDG_CONFIG_HOME=tmp)
            return subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, check=True).stdout

    def test_nothing_happens_by_itself_unless_chosen(self):
        self.assertEqual(self.line().split(), ["-w", "lock", "ashref-lock"])

    def test_shutting_down_gives_a_minute(self):
        out = self.line(off_after=1800)
        first, last = out.index("1800\n"), out.index("1860\n")
        self.assertIn("in one minute", out[first:last])
        self.assertNotIn("poweroff", out[first:last])
        self.assertIn("systemctl poweroff", out[last:])


class TerminalColours(unittest.TestCase):
    DESK = {"fg": "#111111", "view": "#eeeeee", "accent": "#3366cc"}

    def setUp(self):
        import tempfile
        from ashref.core.config import Settings
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Settings(Path(self.tmp.name) / "settings.json")

    def test_every_theme_is_whole_and_readable(self):
        from ashref.core import termstyle

        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            parts = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
        for ident in termstyle.THEMES:
            c = termstyle.of(self.s.get, self.DESK, ident)
            self.assertEqual(len(c["sixteen"]), 16, ident)
            for value in (c["text"], c["back"], c["cursor"], *c["sixteen"]):
                self.assertRegex(value, r"^#[0-9a-f]{6}$", ident)
            a, b = sorted((light(c["text"]), light(c["back"])), reverse=True)
            self.assertGreaterEqual((a + 0.05) / (b + 0.05), 4.5, ident)

    def test_own_colours_go_over_the_theme_and_damaged_ones_do_not(self):
        from ashref.core import termstyle
        self.assertEqual(termstyle.of(self.s.get, self.DESK)["back"], "#eeeeee")
        self.s.set("terminal.theme", "nord")
        self.s.set("terminal.text", "#ff0000")
        self.s.set("terminal.background", "red; }")
        self.s.set("terminal.palette", {"1": "#00ff00", "99": "#000000", "2": 5})
        c, nord = termstyle.of(self.s.get, self.DESK), termstyle.THEMES["nord"]
        self.assertEqual((c["text"], c["back"], c["sixteen"][1], c["sixteen"][2]), ("#ff0000", nord[2], "#00ff00", nord[4][2]))
        self.assertEqual(termstyle.of(self.s.get, self.DESK, "nord")["text"], nord[1])
        self.assertNotEqual(nord[4][1], "#00ff00")                # the theme itself stays as it is


class Networks(unittest.TestCase):
    def test_each_network_once_and_the_one_in_use_first(self):
        try:
            from ashref.core import nets
        except (ImportError, ValueError):
            self.skipTest("libnm isn't here")

        class Point:
            def __init__(self, name, strength):
                self.name, self.strength = name, strength
            get_path = lambda self: f"/{id(self)}"  # noqa: E731
            get_strength = lambda self: self.strength  # noqa: E731
        points = [Point("home", 40), Point("home", 80), Point("cafe", 60), Point("", 99)]

        class Device:
            get_access_points = lambda self: points  # noqa: E731
            get_active_access_point = lambda self: points[0]  # noqa: E731
        with unittest.mock.patch.object(nets, "ssid", lambda p: p.name):
            self.assertEqual([(n, p.strength, here) for n, p, here in nets.in_reach(Device())], [("home", 40, True), ("cafe", 60, False)])


class UpdateThenRestart(unittest.TestCase):
    """Update and restart: the computer goes down once the new version is in place, and only then."""

    def setUp(self):
        try:
            from ashref.shell import updates
        except (ImportError, ValueError):
            self.skipTest("GTK isn't here")
        self.module, self.calls = updates, []
        me = self.me = updates.Updates.__new__(updates.Updates)
        updates.GObject.Object.__init__(me)
        me.shell, me.running, me.told, me.then, me.poll, me.note, me.pending, me.percent = unittest.mock.MagicMock(), "1.0", "1.0", "Reboot", 1, 0, 0, None
        me.shell.settings.get.return_value = "1.1"
        me.now = self.state()
        for name, fake in (("run_async", lambda work, *_: work()), ("system", unittest.mock.MagicMock())):
            patch = unittest.mock.patch.object(updates, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        updates.system.login1.side_effect = self.calls.append
        me.soon = lambda: None

    def state(self, **more):
        return {"installed": "1.0", "available": "1.1", "news": "", "live": False, "installing": False, "failed_at": 0.0, "install_error": "", "checked": 0.0} | more

    def test_not_while_it_is_being_installed(self):
        self.me.loaded(self.state(installing=True, installed="1.1"))
        self.assertEqual(self.calls, [])
        self.me.loaded(self.state(installed="1.1", available=""))
        self.assertEqual(self.calls, ["Reboot"])
        self.me.loaded(self.state(installed="1.1", available=""))
        self.assertEqual(self.calls, ["Reboot"])               # once

    def test_a_failed_update_leaves_the_computer_on(self):
        self.me.loaded(self.state(failed_at=5.0, install_error="no room"))
        self.me.loaded(self.state(failed_at=5.0, installed="1.1", available=""))
        self.assertEqual((self.calls, self.me.then), ([], ""))


if __name__ == "__main__":
    unittest.main()
