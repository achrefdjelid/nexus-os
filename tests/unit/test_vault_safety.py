"""The vault: nothing may be lost, and nothing may leave the computer unasked."""
import errno
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

try:
    from ashref.core import vault
    WHY = "" if __import__("cryptography") else "no cryptography"
except ImportError as e:
    WHY = str(e)
try:
    from ashref.core import phone
    PHONE = ""
except (ImportError, ValueError) as e:
    PHONE = str(e)
try:
    from ashref.apps import vault as app
    APP = ""
except (ImportError, ValueError, RuntimeError) as e:
    APP = str(e)

OLD, NEW = "Blue-Harbor-Kettle-71", "Another-Long-One-5"


def entry(title, **more):
    return {"kind": "login", "title": title, "user": "", "secret": "x", "site": "", "note": ""} | more


def full(*_):
    raise OSError(errno.ENOSPC, "No space left on device")


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.path = self.dir / "vault.json"


@unittest.skipIf(WHY, WHY)
class Keeping(Folder):
    def setUp(self):
        super().setUp()
        self.v = vault.Vault(self.path)
        self.v.create(OLD)
        self.v.put(entry("one"))

    def titles(self, password=OLD):
        again = vault.Vault(self.path)
        again.unlock(password)
        return [e["title"] for e in again.find()]

    def test_locking_during_a_password_change_loses_nothing(self):
        lock = self.v.new_lock(OLD, NEW)
        self.v.lock()
        self.assertRaises(vault.Wrong, self.v.change_lock, lock)
        self.assertFalse(self.v.is_open)
        self.assertEqual(self.titles(), ["one"])

    def test_an_entry_saved_during_a_password_change_stays(self):
        lock = self.v.new_lock(OLD, NEW)
        self.v.put(entry("two"))
        self.v.change_lock(lock)
        self.assertEqual(self.titles(NEW), ["one", "two"])
        self.assertRaises(vault.Wrong, self.titles, OLD)

    def test_a_failed_password_change_keeps_the_old_one(self):
        lock = self.v.new_lock(OLD, NEW)
        with mock.patch("ashref.core.paths.atomic_write", full):
            self.assertRaises(OSError, self.v.change_lock, lock)
        self.v.put(entry("two"))
        self.assertEqual(self.titles(), ["one", "two"])

    def test_what_was_not_saved_is_not_there(self):
        one = self.v.entries[0]
        with mock.patch("ashref.core.paths.atomic_write", full):
            self.assertRaises(OSError, self.v.put, entry("two"))
            self.assertRaises(OSError, self.v.put, one | {"secret": "changed"})
            self.assertRaises(OSError, self.v.remove, one["id"])
            self.assertRaises(OSError, self.v.take_in, [entry("three")])
        self.assertEqual(self.v.entries, [one])
        self.v.put(entry("two"))
        self.assertEqual(self.titles(), ["one", "two"])

    def test_a_locked_vault_takes_nothing(self):
        self.v.lock()
        self.assertRaises(vault.Wrong, self.v.take_in, [entry("two")])
        self.assertEqual((self.v.entries, self.titles()), ([], ["one"]))


@unittest.skipIf(WHY, WHY)
class Lists(unittest.TestCase):
    def test_notes_and_unknown_columns_come_too(self):
        found = vault.from_csv("folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp\r\n"
                               ",1,login,Shop,mine,,0,https://shop.example,ada,pw,SEED\r\n,,note,Recovery codes,1111 2222,,0,,,,\r\n,,note,,,,0,,,,\r\n")
        self.assertEqual([(e["title"], e["secret"], e["note"]) for e in found], [("Shop", "pw", "mine\nlogin_totp: SEED"), ("Recovery codes", "", "1111 2222")])

    def test_the_dates_of_firefox_stay_out(self):
        found = vault.from_csv('"url","username","password","httpRealm","formActionOrigin","guid","timeCreated","timeLastUsed","timePasswordChanged"\n"https://a.example","ada","pw","","https://a.example","{1}","1","2","3"\n')
        self.assertEqual([(e["title"], e["note"]) for e in found], [("a.example", "")])


@unittest.skipIf(PHONE, PHONE)
class PhoneLink(Folder):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(phone, "KEPT", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_passwords_are_not_shared_with_paired_phones(self):
        (self.dir / "trusted_devices").write_text("[abc_1]\nname=Phone\n\n[def2]\nname=[x]\n")
        chosen = self.dir / "def2/kdeconnect_clipboard/config"
        chosen.parent.mkdir(parents=True)
        chosen.write_text("[General]\nautoShare=true\nsendPassword=true\n")
        with mock.patch.object(phone.subprocess, "run") as run:
            phone.keep_secrets()
            phone.keep_secrets()
        self.assertEqual(run.call_count, 1)
        self.assertEqual((self.dir / "abc_1/kdeconnect_clipboard/config").read_text(), "[General]\nsendPassword=false\n")
        self.assertIn("sendPassword=true", chosen.read_text())

    def test_before_pairing(self):
        with mock.patch.object(phone, "_call") as call:
            phone.device("abc", "acceptPairing")
            phone.device("../abc", "unpair")
        self.assertEqual(call.call_count, 2)
        self.assertTrue((self.dir / "abc/kdeconnect_clipboard/config").exists())

    def test_without_a_phone_nothing_happens(self):
        with mock.patch.object(phone.subprocess, "run") as run:
            phone.keep_secrets()
        self.assertEqual((run.call_count, list(self.dir.iterdir())), (0, []))


@unittest.skipIf(WHY or APP, WHY or APP)
class LockingByItself(Folder):
    def setUp(self):
        super().setUp()
        self.v = vault.Vault(self.path)
        self.v.create(OLD)
        self.stay = False
        self.me = types.SimpleNamespace(vault=self.v, settings=types.SimpleNamespace(get=lambda _k: self.stay), drafts={}, aside=[], log=mock.Mock(), touched=app.now(), lock=self.v.lock)
        self.me.lock_by_itself = lambda: app.Vault.lock_by_itself(self.me)

    def test_the_first_touch_after_a_long_sleep_locks(self):
        app.Vault.touch(self.me)
        self.assertTrue(self.v.is_open)
        self.me.touched -= app.QUIET + 1
        app.Vault.touch(self.me)
        self.assertFalse(self.v.is_open)

    def test_open_until_signing_out_never_locks(self):
        self.stay = True
        self.me.touched -= app.QUIET + 1
        app.Vault.watch(self.me)
        self.assertTrue(self.v.is_open)

    def test_what_was_typed_is_kept_as_an_entry_of_its_own(self):
        self.v.put(entry("Shop", secret="valid"))
        self.me.drafts = {1: lambda: entry("Shop", secret="new"), 2: lambda: None}
        self.me.lock_by_itself()
        self.assertFalse(self.v.is_open)
        self.v.unlock(OLD)
        self.assertEqual([(e["title"], e["secret"]) for e in self.v.find()], [("Not saved: Shop", "new"), ("Shop", "valid")])
        self.assertEqual(self.me.aside, [self.v.find("not saved")[0]["id"]])

    def test_it_stays_open_when_that_fails(self):
        self.me.drafts = {1: lambda: entry("Shop")}
        with mock.patch("ashref.core.paths.atomic_write", full):
            self.me.lock_by_itself()
        self.assertTrue(self.v.is_open)
        self.assertEqual(len(self.me.drafts), 1)


if __name__ == "__main__":
    unittest.main()
