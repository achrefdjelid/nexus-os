"""The update channel: building and signing the repository (tools/release.py) and reading the channel on a system."""
import re
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import release  # noqa: E402
from ashref.core import updates  # noqa: E402

TOOLS = all(shutil.which(t) for t in ("gpg", "gpgv", "dpkg-deb"))


def package(folder: Path, name: str, version: str, arch: str = "all") -> Path:
    tree = folder / f"tree-{name}"
    (tree / "DEBIAN").mkdir(parents=True)
    (tree / "usr/share" / name).mkdir(parents=True)
    (tree / "usr/share" / name / "version").write_text(version + "\n")
    (tree / "DEBIAN/control").write_text(f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\nMaintainer: Test <t@example.invalid>\n"
                                         f"Description: test package\n made for the unit tests\n")
    out = folder / "packages"
    out.mkdir(exist_ok=True)
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(tree), str(out / f"{name}_{version}.deb")], check=True, capture_output=True)
    shutil.rmtree(tree)
    return out


@unittest.skipUnless(TOOLS, "needs gpg, gpgv and dpkg-deb")
class Repository(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="nx-rel-"))   # short: gpg's agent socket lives under the key folder
        cls.key, cls.other = cls.dir / "k", cls.dir / "o"
        cls.fpr = release.make_key(cls.key)
        release.make_key(cls.other)
        package(cls.dir, "ashref-desktop", "9.0.1", "amd64")
        cls.packages = package(cls.dir, "ashref-branding", "9.0.1")

    @classmethod
    def tearDownClass(cls):
        for home in (cls.key, cls.other):
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], capture_output=True)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def repo(self, name="repo", key=None):
        out = self.dir / name
        shutil.rmtree(out, ignore_errors=True)
        release.build_repo(key or self.key, self.packages, out)
        return out

    def test_key_is_made_once_and_kept_private(self):
        self.assertEqual(len(self.fpr), 40)
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(release.Problem):
            release.make_key(self.key)                       # never replaces an existing key
        self.assertEqual(release.fingerprint(self.key), self.fpr)
        exported = release.public_key(self.key)
        self.assertNotIn(b"PRIVATE", exported)
        listed = subprocess.run(["gpg", "--batch", "--show-keys", "--with-colons"], input=exported, capture_output=True).stdout.decode()
        self.assertIn("pub:", listed)
        self.assertNotIn("sec:", listed)

    def test_repository_layout_and_self_check(self):
        out = self.repo()
        text = (out / "dists/stable/Release").read_text()
        for line in ("Origin: Ashref OS", "Label: Ashref OS", "Suite: stable", "Architectures: amd64", "Components: main"):
            self.assertIn(line, text)
        self.assertNotIn("Valid-Until", text)
        index = (out / "dists/stable/main/binary-amd64/Packages").read_text()
        self.assertIn("Package: ashref-desktop\nVersion: 9.0.1", index)
        self.assertIn("Filename: pool/main/a/ashref-branding/ashref-branding_9.0.1_all.deb", index)
        self.assertIn(" made for the unit tests", index)      # multi-line fields survive
        self.assertTrue((out / "pool/main/a/ashref-desktop/ashref-desktop_9.0.1_amd64.deb").is_file())
        self.assertEqual(release.verify(out, out / release.KEYRING_NAME), [])
        self.assertIn(self.fpr[-4:], (out / "updates.html").read_text())
        site = Path(release.SITE)
        for name in ("index.html", "site/site.css", "site/site.js"):        # the website travels with every release
            self.assertEqual((out / name).read_bytes(), (site / name).read_bytes())
        told = json.loads((out / "site/news.json").read_text())          # and announces the version by itself
        self.assertEqual(told[0]["v"], (site.parent / "VERSION").read_text().strip())
        self.assertTrue(told[0]["line"] and told[0]["parts"][0][1] and re.fullmatch(r"\d{4}-\d\d-\d\d", told[0]["date"]))

    def test_valid_until_is_optional(self):
        out = self.dir / "dated"
        release.build_repo(self.key, self.packages, out, valid_days=14)
        self.assertIn("Valid-Until: ", (out / "dists/stable/Release").read_text())
        self.assertEqual(release.verify(out, out / release.KEYRING_NAME), [])

    def test_changed_package_is_noticed(self):
        out = self.repo("tampered")
        deb = out / "pool/main/a/ashref-desktop/ashref-desktop_9.0.1_amd64.deb"
        data = bytearray(deb.read_bytes())
        data[-20] ^= 0xff
        deb.write_bytes(bytes(data))
        problems = release.verify(out, out / release.KEYRING_NAME)
        self.assertEqual(len(problems), 1)
        self.assertIn("ashref-desktop_9.0.1_amd64.deb does not match", problems[0])

    def test_changed_index_is_noticed(self):
        out = self.repo("index")
        index = out / "dists/stable/main/binary-amd64/Packages"
        index.write_text(index.read_text().replace("9.0.1", "9.0.2"))
        self.assertTrue(any("Packages does not match the signed Release" in p for p in release.verify(out, out / release.KEYRING_NAME)))

    def test_signature_from_another_key_is_refused(self):
        trusted = self.dir / "trusted.gpg"
        trusted.write_bytes(release.public_key(self.key))
        out = self.repo("forged", key=self.other)             # a complete, self-consistent repository signed by someone else
        self.assertEqual(release.verify(out, out / release.KEYRING_NAME), [])
        problems = release.verify(out, trusted)
        self.assertEqual(len(problems), 1)
        self.assertIn("signature", problems[0])

    def test_unsigned_repository_is_refused(self):
        out = self.repo("unsigned")
        (out / "dists/stable/InRelease").unlink()
        self.assertTrue(release.verify(out, out / release.KEYRING_NAME))

    def test_foreign_architecture_is_refused(self):
        packages = package(self.dir / "arm", "ashref-desktop", "9.0.1", "arm64") if (self.dir / "arm").mkdir() is None else None
        with self.assertRaises(release.Problem):
            release.build_repo(self.key, packages, self.dir / "armrepo")

    def test_system_reads_the_same_fingerprint(self):
        self.assertEqual(updates.fingerprint(release.public_key(self.key)), self.fpr)
        self.assertEqual(updates.grouped("ABCDEF0123"), "ABCD EF01 23")


class Channel(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def write(self, text):
        f = self.root / updates.SOURCE
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)

    def test_no_channel(self):
        self.assertIsNone(updates.channel(self.root))
        self.assertEqual(updates.installed_version(self.root), "")
        self.write("Types: deb\nURIs: https://example.invalid/ashref\nEnabled: no\n")
        self.assertIsNone(updates.channel(self.root))

    def test_channel_without_a_usable_key_says_so(self):
        self.write("Types: deb\nURIs: https://example.invalid/ashref\nSuites: stable\nComponents: main\n")
        self.assertIn("no signing key", updates.channel(self.root)["problem"])
        self.write("Types: deb\nURIs: https://example.invalid/ashref\nSigned-By: /usr/share/keyrings/missing.gpg\n")
        found = updates.channel(self.root)
        self.assertEqual(found["url"], "https://example.invalid/ashref")
        self.assertIn("can't be read", found["problem"])
        (self.root / "usr/share/keyrings").mkdir(parents=True)
        (self.root / "usr/share/keyrings/missing.gpg").write_bytes(b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n")
        self.assertIn("can't be read", updates.channel(self.root)["problem"])

    def test_fingerprint_rejects_other_data(self):
        for junk in (b"", b"hello world", bytes([0x99, 0, 3, 3, 0, 0]), bytes([0xc6, 250, 4])):
            with self.assertRaises(ValueError):
                updates.fingerprint(junk)

    def test_what_apt_offers(self):
        policy = "ashref-desktop:\n  Installed: {}\n  Candidate: {}\n  Version table:\n *** 1.2.0 500\n"
        self.assertEqual(updates.candidate(policy.format("1.2.0", "1.3.0")), "1.3.0")
        self.assertEqual(updates.candidate(policy.format("1.2.0", "1.2.0")), "")
        self.assertEqual(updates.candidate(policy.format("(none)", "1.3.0")), "")
        self.assertEqual(updates.candidate(policy.format("1.2.0", "(none)")), "")
        self.assertEqual(updates.candidate(""), "")

    def test_news(self):
        self.assertEqual(updates.news("Package: ashref-desktop\nAshref-News: Faster,\n  and quieter.\nVersion: 2\n"), "Faster, and quieter.")
        self.assertEqual(updates.news("Package: ashref-desktop\nVersion: 2\n"), "")

    def test_version_file(self):
        (self.root / "usr/share/ashref").mkdir(parents=True)
        (self.root / updates.VERSION).write_text("1.1.0\n")
        self.assertEqual(updates.installed_version(self.root), "1.1.0")


# The repository is made on the publisher's computer. Inside the image, which has no GnuPG, those tests have nothing to
# run against and are left out; what the image does with a repository is tested by tests/vm/updates.py.
if (os.environ.get("ASHREF_CODE") or os.environ.get("ASHREF_IN_IMAGE")) and not TOOLS:
    del Repository


if __name__ == "__main__":
    unittest.main()
