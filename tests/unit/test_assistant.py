"""Unit tests for the assistant: the offline commands, reminders, the saved conversation, what files it may touch,
how answers are shown, and the Claude back end against a local stand-in for the API (never the real service).

python3 -m unittest discover -s tests/unit"""
import base64
import http.server
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
from ashref.core import ai, config, reminders  # noqa: E402

if ai.VENDOR.is_dir() and str(ai.VENDOR) not in sys.path:
    sys.path.append(str(ai.VENDOR))
try:
    import anthropic  # noqa: F401
except ImportError:      # the SDK is built for the image's Python; on a build machine these tests run inside the image
    anthropic = None
try:
    import gi
    gi.require_version("Pango", "1.0")
    from gi.repository import Pango
except (ImportError, ValueError):
    Pango = None


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)


def tools(log, extra=()):
    def tool(name, params, confirm=True, **more):
        return ai.Tool(name, name, params, lambda **kw: log.append((name, kw)) or f"{name} done", confirm, **more)
    text, number, flag = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
    made = [tool("open_app", {"name": text}, False), tool("open_settings", {"page": {"type": "string", "enum": ["display", "sound", "network"]}}, False),
            tool("find_software", {"name": text}, False), tool("set_theme", {"scheme": {"type": "string", "enum": ["dark", "light"]}}),
            tool("set_accent", {"color": {"type": "string", "enum": ["cobalt", "rose"]}}), tool("set_night_light", {"on": flag}),
            tool("set_do_not_disturb", {"on": flag}), tool("set_volume", {"percent": number}), tool("set_mute", {"on": flag}),
            tool("set_brightness", {"percent": number}), tool("step_volume", {"up": flag}), tool("step_brightness", {"up": flag}), tool("take_screenshot", {}), tool("lock_screen", {}),
            tool("switch_workspace", {"number": number}), tool("set_reminder", {"seconds": number, "text": text}),
            tool("search_files", {"query": text}, False), tool("read_file", {"path": text}), tool("list_folder", {"path": text}),
            tool("create_note", {"text": text}), tool("find_notes", {"query": text}), tool("list_events", {"days": number}),
            tool("system_status", {}, False), tool("security_status", {}, False),
            tool("write_file", {"path": text, "text": text}, model_only=True), *extra]
    return {t.name: t for t in made}


class Commands(unittest.TestCase):
    """What can be typed without any model. Each line is a sentence and the action it must become."""
    CASES = {
        # English
        "open files": ("open_app", {"name": "files"}), "Launch the Terminal.": ("open_app", {"name": "Terminal"}),
        "settings display": ("open_settings", {"page": "display"}), "open the sound settings": ("open_settings", {"page": "sound"}),
        "install vlc": ("find_software", {"name": "vlc"}),
        "dark mode": ("set_theme", {"scheme": "dark"}), "switch to light theme": ("set_theme", {"scheme": "light"}),
        "accent rose": ("set_accent", {"color": "rose"}), "set the accent colour to cobalt": ("set_accent", {"color": "cobalt"}),
        "night light on": ("set_night_light", {"on": True}), "night light off": ("set_night_light", {"on": False}),
        "do not disturb on": ("set_do_not_disturb", {"on": True}), "dnd off": ("set_do_not_disturb", {"on": False}),
        "volume 40": ("set_volume", {"percent": 40}), "set the volume to 250%": ("set_volume", {"percent": 100}),
        "louder": ("step_volume", {"up": True}), "نقص الصوت شوية": ("step_volume", {"up": False}), "زيد الضو": ("step_brightness", {"up": True}),
        "طفي الصوت": ("set_mute", {"on": True}), "mute": ("set_mute", {"on": True}), "unmute": ("set_mute", {"on": False}), "brightness 60": ("set_brightness", {"percent": 60}),
        "screenshot": ("take_screenshot", {}), "take a screenshot": ("take_screenshot", {}), "lock": ("lock_screen", {}), "lock the screen": ("lock_screen", {}),
        "workspace 2": ("switch_workspace", {"number": 2}), "go to workspace 3": ("switch_workspace", {"number": 3}),
        "remind me in 10 minutes to stretch": ("set_reminder", {"seconds": 600, "text": "stretch"}),
        "timer 90 seconds": ("set_reminder", {"seconds": 90, "text": "Timer"}), "remind me in 2 hours that the oven is on": ("set_reminder", {"seconds": 7200, "text": "the oven is on"}),
        "find budget report": ("search_files", {"query": "budget report"}), "read notes.txt": ("read_file", {"path": "notes.txt"}),
        "list Documents": ("list_folder", {"path": "Documents"}), "what's in my Downloads folder": ("list_folder", {"path": "Downloads"}),
        "note: buy milk": ("create_note", {"text": "buy milk"}), "notes about milk": ("find_notes", {"query": "milk"}),
        "events today": ("list_events", {"days": 1}), "what's on this week": ("list_events", {"days": 7}),
        "system status": ("system_status", {}), "security status": ("security_status", {}), "is my computer safe?": ("security_status", {}),
        # French
        "ouvre fichiers": ("open_app", {"name": "Files"}), "lance le navigateur": ("open_app", {"name": "Web Browser"}),
        "mode sombre": ("set_theme", {"scheme": "dark"}), "clair": ("set_theme", {"scheme": "light"}), "volume à 30": ("set_volume", {"percent": 30}),
        "rappelle-moi dans 5 minutes de sortir le pain": ("set_reminder", {"seconds": 300, "text": "sortir le pain"}),
        "capture d'écran": ("take_screenshot", {}), "verrouille l'écran": ("lock_screen", {}), "cherche facture": ("search_files", {"query": "facture"}),
        # Arabic, as people type it: with or without hamza and tāʾ marbūṭa, with Arabic digits
        "افتح الملفات": ("open_app", {"name": "Files"}), "شغل المتصفح": ("open_app", {"name": "Web Browser"}), "افتح الإعدادات": ("open_app", {"name": "Settings"}),
        "الوضع الليلي": ("set_theme", {"scheme": "dark"}), "الوضع الفاتح": ("set_theme", {"scheme": "light"}), "الصوت ٤٠": ("set_volume", {"percent": 40}),
        "ذكرني بعد 5 دقائق باش نشرب الماء": ("set_reminder", {"seconds": 300, "text": "نشرب الماء"}), "ذكّرني بعد ساعة": None,
        "لقطة شاشة": ("take_screenshot", {}), "اقفل الشاشة": ("lock_screen", {}), "ابحث عن الفاتورة": ("search_files", {"query": "الفاتوره"}),
        "حالة الأمان": ("security_status", {}), "حالة النظام": ("system_status", {}),
    }

    def test_sentences_become_actions(self):
        offline = ai.Offline(tools([]))
        for text, expected in self.CASES.items():
            self.assertEqual(offline.parse(text), expected, text)

    def test_other_sentences_are_not_guessed_at(self):
        offline = ai.Offline(tools([]))
        for text in ("what is the meaning of life", "", "darkness falls", "delete everything", "format the disk", "open", "volume loud",
                     "accent pink", "settings banana", "remind me later", "rm -rf ~", "sudo reboot"):
            self.assertIsNone(offline.parse(text), text)

    def test_a_command_runs_once_and_answers(self):
        log, said = [], []
        offline = ai.Offline(tools(log))
        offline.ask("volume 30", said.append, lambda *a: self.fail("a typed command is not confirmed again"), lambda: False)
        self.assertEqual((log, said), ([("set_volume", {"percent": 30})], ["set_volume done"]))
        offline.ask("12% * 80 =", said.append, None, None)
        self.assertEqual(said[-1], "9.6")
        offline.ask("what time is it?", said.append, None, None)
        self.assertRegex(said[-1], r"^It's \w+, \d{1,2} \w+ \d{4}, \d\d:\d\d\.$")
        offline.ask("tell me a story", said.append, None, None)
        self.assertIn(ai.Offline.HELP, said[-1])
        self.assertEqual(len(log), 1)

    def test_every_example_in_the_help_text_works(self):
        offline, said = ai.Offline(tools([])), []
        examples = [e.strip() for line in ai.Offline.HELP.splitlines() if line.startswith("•") for e in line.split("•") if e.strip()]
        self.assertGreater(len(examples), 15)
        for example in examples:
            if offline.parse(example) is None:      # not an action: then it must be answered (the time, a sum)
                offline.ask(example, said.append, None, None)
                self.assertNotEqual(said[-1], ai.Offline.HELP, example)

    def test_tools_for_models_only_are_not_offered_offline(self):
        settings = config.Settings(Path(tempfile.mkdtemp()) / "settings.json")
        settings.set("ai.provider", "builtin")
        self.assertIsInstance(ai.create(settings, list(tools([]).values())), ai.BuiltIn)
        self.assertNotIn("write_file", ai.create(settings, list(tools([]).values())).offline.tools)
        settings.set("ai.provider", "local-commands")
        offline = ai.create(settings, list(tools([]).values()))
        self.assertIsInstance(offline, ai.Offline)
        self.assertNotIn("write_file", offline.tools)
        self.assertIn("read_file", offline.tools)

    def test_reminder_lengths(self):
        self.assertEqual(ai.Offline._seconds("3", "h"), 10800)
        self.assertEqual(ai.Offline._seconds("9999", "hours"), 366 * 86400)
        self.assertEqual(ai.Offline._seconds("0", "min"), 1)
        self.assertEqual(reminders.spoken(90), "1 minute 30 seconds")
        self.assertEqual(reminders.spoken(7200), "2 hours")
        self.assertEqual(reminders.spoken(90061), "1 day 1 hour")


class Reminders(Temp):
    def test_due_reminders_are_handed_out_once(self):
        r = reminders.Reminders(self.dir / "state" / "reminders.json")
        a = r.add(60, "  tea \n is ready ", now=1000)
        b = r.add(10, "", now=1000)
        self.assertEqual((a["text"], b["text"], a["id"], b["id"]), ("tea is ready", "Reminder", 1, 2))
        self.assertEqual(r.next_due(), 1010)
        self.assertEqual(r.take_due(now=1005), [])
        self.assertEqual([x["id"] for x in r.take_due(now=1010)], [2])
        self.assertEqual(r.take_due(now=1010), [])
        self.assertEqual(r.next_due(), 1060)

    def test_they_survive_a_restart_and_stay_private(self):
        path = self.dir / "reminders.json"
        reminders.Reminders(path).add(5, "call back", now=50)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        again = reminders.Reminders(path)
        self.assertEqual([x["text"] for x in again.take_due(now=1e12)], ["call back"])     # long overdue: still delivered
        self.assertTrue(again.add(5, "x")["id"] >= 1)

    def test_removal_and_limits(self):
        r = reminders.Reminders(self.dir / "r.json")
        item = r.add(100, "a")
        self.assertTrue(r.remove(item["id"]))
        self.assertFalse(r.remove(item["id"]))
        for bad in (0, -5, reminders.LONGEST + 1):
            with self.assertRaises(ValueError):
                r.add(bad, "x")
        self.assertEqual(len(r.add(5, "y" * 5000)["text"]), 300)

    def test_a_damaged_file_is_an_empty_list(self):
        path = self.dir / "r.json"
        for junk in ("{", "[1, 2]", '{"a": 1}', '[{"id": "x", "due": 1, "text": "t"}]', ""):
            path.write_text(junk)
            self.assertEqual(reminders.Reminders(path).load(), [], junk)
        self.assertEqual(reminders.Reminders(path).add(5, "ok")["id"], 1)


class Conversation(Temp):
    def test_it_is_kept_in_order_and_private(self):
        t = ai.Transcript(self.dir / "s" / "assistant.json")
        self.assertEqual(t.load(), [])
        t.add("me", "hello"); t.add("bot", " hi there \n"); t.add("did", "ignored"); t.add("me", "   ")
        self.assertEqual(t.load(), [("me", "hello"), ("bot", "hi there")])
        self.assertEqual(stat.S_IMODE(t.path.stat().st_mode), 0o600)
        self.assertEqual(ai.Transcript(t.path).load(), t.load())
        t.clear(); t.clear()
        self.assertFalse(t.path.exists())

    def test_only_the_newest_part_is_kept(self):
        t = ai.Transcript(self.dir / "a.json", limit=6)
        for i in range(10):
            t.add("me" if i % 2 == 0 else "bot", f"line {i}")
        self.assertEqual([text for _who, text in t.load()], [f"line {i}" for i in range(4, 10)])

    def test_what_a_model_is_given_starts_with_the_user_and_alternates(self):
        t = ai.Transcript(self.dir / "a.json")
        for who, text in (("bot", "greeting"), ("me", "one"), ("me", "two"), ("bot", "answer"), ("me", "left unanswered")):
            t.add(who, text)
        self.assertEqual(t.context(), [{"role": "user", "content": "one\n\ntwo"}, {"role": "assistant", "content": "answer"}])
        for i in range(40):
            t.add("me", f"q{i}"); t.add("bot", f"a{i}")
        recent = t.context(turns=3)
        self.assertEqual([m["content"] for m in recent], ["q37", "a37", "q38", "a38", "q39", "a39"])
        self.assertEqual(recent[0]["role"], "user")

    def test_a_damaged_file_is_an_empty_conversation(self):
        t = ai.Transcript(self.dir / "a.json")
        for junk in ("nonsense", '{"a": 1}', '[["me"], ["x", "y"], ["bot", 5], 7]'):
            t.path.write_text(junk)
            self.assertEqual(t.load(), [], junk)
            self.assertEqual(t.context(), [])


class Files(Temp):
    """The assistant reads and writes only inside the home folder, and never in hidden places such as ~/.ssh."""

    def setUp(self):
        super().setUp()
        self.home = self.dir / "home"
        for d in ("Documents", "Downloads", ".ssh", ".config/app", "Projects/site"):
            (self.home / d).mkdir(parents=True)
        (self.home / "notes.txt").write_text("at the top")
        (self.home / "Documents/plan.md").write_text("the plan")
        (self.home / ".ssh/id_ed25519").write_text("PRIVATE")
        (self.home / ".config/app/token").write_text("SECRET")
        (self.dir / "outside.txt").write_text("not yours")

    def test_files_are_found_where_people_keep_them(self):
        self.assertEqual(ai.user_path("notes.txt", self.home), self.home / "notes.txt")
        self.assertEqual(ai.user_path("plan.md", self.home), self.home / "Documents/plan.md")
        self.assertEqual(ai.user_path(' "Documents/plan.md" ', self.home), self.home / "Documents/plan.md")
        self.assertEqual(ai.user_path(str(self.home / "Projects/site"), self.home), self.home / "Projects/site")
        with unittest.mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assertEqual(ai.user_path("~/notes.txt", self.home), self.home / "notes.txt")
        with self.assertRaisesRegex(ValueError, "not found"):
            ai.user_path("missing.txt", self.home)

    def test_everything_else_is_refused(self):
        os.symlink(self.dir / "outside.txt", self.home / "link.txt")
        os.symlink(self.home / ".ssh", self.home / "keys")
        os.symlink("/etc", self.home / "system")
        refused = {"/etc/passwd": "home folder", str(self.dir / "outside.txt"): "home folder", "../outside.txt": "home folder", "Documents/../../outside.txt": "home folder",
                   "link.txt": "home folder", "system/passwd": "home folder", "/": "home folder", "..": "home folder",
                   ".ssh/id_ed25519": "hidden", "keys/id_ed25519": "hidden", ".config/app/token": "hidden", str(self.home / ".ssh"): "hidden",
                   "": "no file", "   ": "no file", "a\x00b": "no file"}
        for raw, why in refused.items():
            with self.assertRaisesRegex(ValueError, why, msg=repr(raw)):
                ai.user_path(raw, self.home)
        for raw in ("../new.txt", ".bashrc", ".config/autostart/x.desktop", "/tmp/x", "keys/authorized_keys"):      # places a new file may not go
            with self.assertRaises(ValueError, msg=raw):
                ai.user_path(raw, self.home, must_exist=False)
        self.assertEqual(ai.user_path("Documents/new.txt", self.home, must_exist=False), self.home / "Documents/new.txt")

    def test_only_text_is_read_and_not_too_much_of_it(self):
        self.assertEqual(ai.read_text(self.home / "notes.txt"), "at the top")
        (self.home / "long.txt").write_text("é" * 30_000)
        text = ai.read_text(self.home / "long.txt")
        self.assertTrue(text.startswith("é" * 20_000) and text.endswith("of a longer file)") and len(text) < 20_100)
        (self.home / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0" + bytes(range(256)))
        (self.home / "latin1.txt").write_bytes("caf\xe9 au lait".encode("latin-1"))
        for name, why in (("photo.jpg", "not a text file"), ("latin1.txt", "not a text file"), ("Documents", "not a file")):
            with self.assertRaisesRegex(ValueError, why):
                ai.read_text(self.home / name)


class Display(unittest.TestCase):
    def test_light_markdown_becomes_markup(self):
        cases = {"**bold** and *soft*": "<b>bold</b> and <i>soft</i>", "run `apt update` now": "run <tt>apt update</tt> now",
                 "# Title\ntext": "<b>Title</b>\ntext", "## **Both**": "<b>Both</b>", "- one\n* two\n  - three": "• one\n• two\n  • three",
                 "2 * 3 * 4 = 24": "2 * 3 * 4 = 24", "a < b && c > d": "a &lt; b &amp;&amp; c &gt; d", "<b>not markup</b>": "&lt;b&gt;not markup&lt;/b&gt;",
                 "`**kept**`": "<tt>**kept**</tt>", "```sh\nls -l *\n```": "<tt>ls -l *</tt>",
                 "[Debian](https://www.debian.org/?a=1&b=2)": '<a href="https://www.debian.org/?a=1&amp;b=2">Debian</a>',
                 "[x](javascript:alert(1))": "[x](javascript:alert(1))", "[x](file:///etc/passwd)": "[x](file:///etc/passwd)"}
        for text, expected in cases.items():
            self.assertEqual(ai.markup(text), expected, text)

    @unittest.skipUnless(Pango, "needs Pango")
    def test_whatever_a_model_writes_is_valid_markup_or_shown_plain(self):
        awkward = ["**unclosed", "*a **b* c**", "<<>>&&", "```\ncode without end", "[a](https://e.org/\"><b>x)", "# **a** *b* `c`", "\x00\x01 odd", "** **", "*", "****",
                   "- [t](https://e.org) **b**\n- `c`", "&amp; already", "a\n\n\nb", "x" * 5000, "<a href=\"https://evil.example\">click</a>"]
        for text in awkward:
            try:
                Pango.parse_markup(ai.without_links(ai.markup(text)), -1, "\0")
            except Exception as e:      # the panel then shows the text as typed; it must be rare, not the rule
                self.assertIn(text, ("*a **b* c**",), f"{text!r}: {e}")
        self.assertNotIn("<a ", ai.markup('<a href="https://evil.example">click</a>'))

    def test_cited_pages_are_listed_once(self):
        class C:
            def __init__(self, url, title=None):
                self.url, self.title = url, title
        class B:
            def __init__(self, *c):
                self.citations = list(c)
        content = [B(C("https://a.example/1", " One ")), object(), B(), B(C("https://b.example"), C("https://a.example/1", "again"), C("javascript:x", "bad"), C(None))]
        self.assertEqual(ai.sources(content), [("One", "https://a.example/1"), ("https://b.example", "https://b.example")])


class Consent(unittest.TestCase):
    def test_tool_arguments_are_checked(self):
        t = tools([])["set_theme"]
        self.assertEqual(t.validate({"scheme": "dark"}), {"scheme": "dark"})
        for bad in ({"scheme": "pink"}, {"scheme": 1}, {}, {"scheme": "dark", "extra": 1}, ["dark"], None, {"scheme": "d" * 10_001}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                t.validate(bad)
        with self.assertRaises(ValueError):
            tools([])["set_volume"].validate({"percent": True})       # a boolean is not a number here
        with self.assertRaises(ValueError):
            tools([])["set_mute"].validate({"on": 1})                 # and a number is not a yes or no
        self.assertEqual(t.schema()["additionalProperties"], False)

    def test_a_model_acts_only_after_a_yes(self):
        log, asked = [], []
        table = tools(log)
        with unittest.mock.patch.object(ai.log, "warning"):
            declined = ai.run_tool(table, "read_file", {"path": "notes.txt"}, lambda tool, args: asked.append(tool.name) or False)
            self.assertTrue(declined["is_error"])
            self.assertEqual((log, asked), ([], ["read_file"]))
            ok = ai.run_tool(table, "read_file", {"path": "notes.txt"}, lambda tool, args: True)
            self.assertEqual((ok, log), ({"content": "read_file done"}, [("read_file", {"path": "notes.txt"})]))
            ai.run_tool(table, "system_status", {}, lambda *a: self.fail("asked for a read-only tool"))
            self.assertTrue(ai.run_tool(table, "format_disk", {}, lambda *a: True)["is_error"])
            self.assertTrue(ai.run_tool(table, "set_volume", {"percent": "loud"}, lambda *a: True)["is_error"])
        self.assertEqual(len(log), 2)

    def test_a_picture_goes_to_the_model_as_an_image(self):
        shot = ai.Tool("look_at_screen", "look", {}, lambda: ai.Picture(b"\xff\xd8pixels", "The screen.", "image/jpeg"))
        result = ai.run_tool({"look_at_screen": shot}, "look_at_screen", {}, lambda tool, args: True)
        self.assertEqual(result["content"][0], {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(b"\xff\xd8pixels").decode()}})
        self.assertEqual(result["content"][1], {"type": "text", "text": "The screen."})
        self.assertTrue(ai.run_tool({"look_at_screen": shot}, "look_at_screen", {}, lambda tool, args: False)["is_error"])


# ----------------------------------------------------------------------------------------- a stand-in for the API
def sse(blocks, stop):
    """One streamed reply in the Messages API's event format."""
    def event(kind, **data):
        return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"
    out = event("message_start", message={"id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
                                          "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}})
    for i, block in enumerate(blocks):
        if block["type"] == "text":
            start = {"type": "text", "text": ""} | ({"citations": []} if block.get("citations") else {})
            out += event("content_block_start", index=i, content_block=start)
            for c in block.get("citations", []):
                out += event("content_block_delta", index=i, delta={"type": "citations_delta", "citation": c})
            half = len(block["text"]) // 2
            for piece in (block["text"][:half], block["text"][half:]):
                out += event("content_block_delta", index=i, delta={"type": "text_delta", "text": piece})
        elif block["type"] == "tool_use":
            out += event("content_block_start", index=i, content_block={"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}})
            out += event("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": block.get("raw", json.dumps(block["input"]))})
        else:
            out += event("content_block_start", index=i, content_block=block)
        out += event("content_block_stop", index=i)
    out += event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 20})
    return out + event("message_stop")


class FakeAPI(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, script):
        self.script, self.seen = list(script), []
        super().__init__(("127.0.0.1", 0), self.Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.seen.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
            status, reply = self.server.script.pop(0) if self.server.script else (500, "{}")
            data = reply.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if status == 200 else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


@unittest.skipUnless(anthropic, "the Claude SDK is installed in the image; these run there")
class ClaudeBackend(unittest.TestCase):
    KEY = "test-key-for-the-stand-in-server"

    def backend(self, script, log=None, extra=()):
        self.api = FakeAPI(script)
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)
        self.log = [] if log is None else log
        claude = ai.Claude(tools(self.log, extra), "claude-opus-5-6", self.KEY, base_url=f"http://127.0.0.1:{self.api.server_address[1]}")
        self.addCleanup(claude.client.close)
        return claude

    def ask(self, claude, text, confirm=lambda tool, args: True):
        said = []
        with unittest.mock.patch.object(ai.log, "warning"):
            claude.ask(text, said.append, confirm, lambda: False)
        return "".join(said)

    def test_a_question_is_sent_the_way_the_api_expects(self):
        claude = self.backend([(200, sse([{"type": "text", "text": "Hello from the stand-in."}], "end_turn"))])
        self.assertEqual(self.ask(claude, "hi"), "Hello from the stand-in.")
        seen = self.api.seen[0]
        self.assertTrue(seen["path"].startswith("/v1/messages"), seen["path"])
        self.assertEqual(seen["headers"]["authorization"], f"Bearer {self.KEY}")     # how this SDK version presents a key
        self.assertIn("server-side-fallback-2026-07-01", seen["headers"]["anthropic-beta"])
        body = seen["body"]
        self.assertEqual((body["model"], body["fallbacks"], body["thinking"], body["output_config"], body["stream"]),
                         ("claude-opus-5-6", "default", {"type": "adaptive"}, {"effort": "medium"}, True))
        self.assertIn("Ashref OS", body["system"] if isinstance(body["system"], str) else json.dumps(body["system"]))
        self.assertEqual(body["messages"], [{"role": "user", "content": "hi"}])
        names = [t["name"] for t in body["tools"]]
        self.assertEqual(names, list(tools([])))
        self.assertNotIn("web_search", names)                          # only when the user switched it on
        for t in body["tools"]:
            self.assertEqual((t["input_schema"]["additionalProperties"], t["eager_input_streaming"]), (False, True), t["name"])
        self.assertEqual(len(claude.messages), 2)

    def test_web_search_is_asked_for_only_when_switched_on_and_sources_are_listed(self):
        cite = {"type": "web_search_result_location", "url": "https://www.debian.org/releases/trixie/", "title": "Debian 13 release notes",
                "encrypted_index": "abc", "cited_text": "Debian 13 was released"}
        found = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "debian 13 release"}},
                 {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                     {"type": "web_search_result", "url": cite["url"], "title": cite["title"], "encrypted_content": "xyz", "page_age": None}]},
                 {"type": "text", "text": "Debian 13 is out.", "citations": [cite]}]
        claude = self.backend([(200, sse(found, "end_turn")), (200, sse([{"type": "text", "text": "Yes."}], "end_turn"))])
        claude.web_search = True
        answer = self.ask(claude, "is debian 13 out?")
        self.assertEqual(answer, "Debian 13 is out.\n\nSources:\n- [Debian 13 release notes](https://www.debian.org/releases/trixie/)")
        self.assertIn('<a href="https://www.debian.org/releases/trixie/">Debian 13 release notes</a>', ai.markup(answer))
        self.assertEqual(self.api.seen[0]["body"]["tools"][-1], {"type": "web_search_20260318", "name": "web_search", "max_uses": 5, "allowed_callers": ["direct"]})
        # the next question carries the search results back unchanged, as the API requires
        self.ask(claude, "sure?")
        earlier = self.api.seen[1]["body"]["messages"][1]["content"]
        self.assertEqual([b["type"] for b in earlier], ["server_tool_use", "web_search_tool_result", "text"])
        self.assertEqual(earlier[1]["content"][0]["encrypted_content"], "xyz")
        self.assertEqual(earlier[2]["citations"][0]["encrypted_index"], "abc")

    def test_an_action_waits_for_a_yes(self):
        call = {"type": "tool_use", "id": "toolu_1", "name": "set_theme", "input": {"scheme": "dark"}}
        script = [(200, sse([{"type": "text", "text": "Switching."}, call], "tool_use")), (200, sse([{"type": "text", "text": "Left as it was."}], "end_turn")),
                  (200, sse([call], "tool_use")), (200, sse([{"type": "text", "text": "Done."}], "end_turn"))]
        claude, asked = self.backend(script), []
        answer = self.ask(claude, "go dark", lambda tool, args: asked.append((tool.name, args)) or False)
        self.assertEqual((self.log, asked), ([], [("set_theme", {"scheme": "dark"})]))
        self.assertTrue(answer.startswith("Switching.") and answer.endswith("Left as it was."))
        back = self.api.seen[1]["body"]["messages"][-1]
        self.assertEqual(back["role"], "user")
        self.assertEqual(back["content"], [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "The user declined this action.", "is_error": True}])
        self.ask(claude, "please do")
        self.assertEqual(self.log, [("set_theme", {"scheme": "dark"})])
        self.assertEqual(self.api.seen[3]["body"]["messages"][-1]["content"], [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "set_theme done"}])

    def test_cut_off_or_invented_actions_never_run(self):
        script = [(200, sse([{"type": "tool_use", "id": "toolu_1", "name": "write_file", "input": {}, "raw": '{"path": "a.txt"'},
                             {"type": "tool_use", "id": "toolu_2", "name": "set_theme", "input": {"scheme": "neon"}},
                             {"type": "tool_use", "id": "toolu_3", "name": "erase_disk", "input": {}}], "tool_use")),
                  (200, sse([{"type": "text", "text": "Nothing was changed."}], "end_turn"))]
        claude = self.backend(script)
        self.ask(claude, "do things", lambda tool, args: self.fail(f"asked to confirm {tool.name} {args}"))
        self.assertEqual(self.log, [])
        results = self.api.seen[1]["body"]["messages"][-1]["content"]
        self.assertEqual([(r["tool_use_id"], r["is_error"]) for r in results], [("toolu_1", True), ("toolu_2", True), ("toolu_3", True)])

    def test_the_screen_is_sent_as_a_picture_only_after_a_yes(self):
        look = ai.Tool("look_at_screen", "look", {}, lambda: ai.Picture(b"\xff\xd8pixels", "The screen.", "image/jpeg"), model_only=True)
        script = [(200, sse([{"type": "tool_use", "id": "toolu_1", "name": "look_at_screen", "input": {}}], "tool_use")),
                  (200, sse([{"type": "text", "text": "I see a terminal."}], "end_turn"))]
        claude, asked = self.backend(script, extra=(look,)), []
        self.assertEqual(self.ask(claude, "what is on my screen?", lambda tool, args: asked.append(tool.name) or True).strip(), "I see a terminal.")
        self.assertEqual(asked, ["look_at_screen"])
        sent = self.api.seen[1]["body"]["messages"][-1]["content"][0]["content"]
        self.assertEqual(sent[0]["source"], {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(b"\xff\xd8pixels").decode()})
        self.assertNotIn("pixels", json.dumps(self.api.seen[0]["body"]))            # nothing of the screen in the first request

    def test_an_earlier_conversation_is_carried_on(self):
        with tempfile.TemporaryDirectory() as d:
            saved = ai.Transcript(Path(d) / "assistant.json")
            saved.add("me", "my cat is called Miso"); saved.add("bot", "A good name.")
            claude = self.backend([(200, sse([{"type": "text", "text": "Miso."}], "end_turn"))])
            claude.messages = saved.context()
            self.assertEqual(self.ask(claude, "what is my cat called?"), "Miso.")
        self.assertEqual(self.api.seen[0]["body"]["messages"], [{"role": "user", "content": "my cat is called Miso"}, {"role": "assistant", "content": "A good name."},
                                                                {"role": "user", "content": "what is my cat called?"}])

    def test_failures_are_explained_and_leave_no_half_turn(self):
        error = lambda kind, text: json.dumps({"type": "error", "error": {"type": kind, "message": text}})   # noqa: E731
        for status, kind, expected in ((401, "authentication_error", "rejected the API key"), (403, "permission_error", "isn't allowed"),
                                       (404, "not_found_error", "isn't available"), (400, "invalid_request_error", "returned an error: .*bad request")):
            claude = self.backend([(status, error(kind, "bad request"))])
            with self.assertRaisesRegex(ai.AIError, expected):
                self.ask(claude, "hi")
            self.assertEqual(claude.messages, [], status)
        claude = self.backend([(200, sse([{"type": "text", "text": "I can't help with that."}], "refusal"))])
        with self.assertRaisesRegex(ai.AIError, "declined"):
            self.ask(claude, "hi")
        self.assertEqual(claude.messages, [])

    def test_stopping_ends_the_answer(self):
        claude, said = self.backend([(200, sse([{"type": "text", "text": "A long answer that is stopped."}], "end_turn"))]), []
        with self.assertRaisesRegex(ai.AIError, "Stopped"):
            claude.ask("hi", said.append, None, lambda: True)
        self.assertEqual((said, claude.messages), ([], []))


if __name__ == "__main__":
    unittest.main()
