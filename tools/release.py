#!/usr/bin/env python3
"""Make, sign and check the Ashref OS update repository.

Computers that run Ashref OS get new versions of its own packages from a small APT repository: a folder of static files
that any web host can serve. Every file in it is covered by one signature, made with a key that only the publisher
holds; the matching public key is built into the image, and APT refuses anything that key did not sign.

    release.py key      [--key DIR]                          create the signing key (once, then keep it safe)
    release.py keyring  [--key DIR] --out FILE               write the public key that images are built with
    release.py repo     [--key DIR] [--packages DIR] [--out DIR] [--iso FILE] [--valid-days N]
                                                             build the repository from the packages and sign it
    release.py verify   --repo DIR --keyring FILE            check a repository the way a computer will

The signing key lives in DIR (default: $ASHREF_RELEASE_KEY, or ~/.config/ashref-release). Whoever has a copy of that
folder can publish updates that every installed Ashref OS accepts, so it must never be uploaded or shared, and losing
it means no update can be published for the images built with it. Keep a copy somewhere offline.
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import gzip
import hashlib
import html
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "Ashref OS updates <updates@ashref-os.invalid>"
ORIGIN, SUITE, COMPONENT, ARCH = "Ashref OS", "stable", "main", "amd64"
KEYRING_NAME = "ashref-archive-keyring.gpg"
SITE = Path(__file__).resolve().parent.parent / "site"


class Problem(Exception):
    pass


def default_key() -> Path:
    return Path(os.environ.get("ASHREF_RELEASE_KEY") or Path.home() / ".config/ashref-release")


def gpg(home: Path, *args: str, data: bytes | None = None) -> bytes:
    done = subprocess.run(["gpg", "--homedir", str(home), "--batch", "--no-tty", "--quiet", *args], input=data, capture_output=True)
    if done.returncode:
        raise Problem(f"gpg {' '.join(args[:2])}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def fingerprint(home: Path) -> str:
    if not (home / "pubring.kbx").exists() and not (home / "pubring.gpg").exists():
        raise Problem(f"there is no signing key in {home}: run 'release.py key' first")
    out = gpg(home, "--list-secret-keys", "--with-colons").decode()
    found = [line.split(":")[9] for line in out.splitlines() if line.startswith("fpr:")]
    if not found:
        raise Problem(f"there is no signing key in {home}: run 'release.py key' first")
    return found[0]


def make_key(home: Path) -> str:
    home.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)
    try:
        existing = fingerprint(home)
    except Problem:
        existing = ""
    if existing:
        raise Problem(f"{home} already holds a signing key ({existing}); it was left as it is")
    # Ed25519, for signing only, without an expiry date: an expired key would stop every installed system from
    # updating, including to the update that carries its replacement.
    gpg(home, "--passphrase", "", "--quick-generate-key", NAME, "ed25519", "sign", "never")
    return fingerprint(home)


def public_key(home: Path) -> bytes:
    return gpg(home, "--export", fingerprint(home))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def control_of(deb: Path) -> dict[str, str]:
    done = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True)
    if done.returncode:
        raise Problem(f"{deb.name} is not a readable package: {done.stderr.strip()}")
    fields, last = {}, None
    for line in done.stdout.splitlines():
        if line[:1] in " \t" and last:
            fields[last] += "\n" + line
        elif ":" in line:
            last, value = line.split(":", 1)
            fields[last] = value.strip()
    return fields


def build_repo(home: Path, packages: Path, out: Path, iso: Path | None = None, valid_days: int = 0, origin: str = ORIGIN) -> dict:
    """Write the repository into `out`, replacing what a previous run left there. Returns what was published."""
    debs = sorted(packages.glob("*.deb"))
    if not debs:
        raise Problem(f"no packages in {packages}: build them first (make packages)")
    fpr = fingerprint(home)
    for old in ("dists", "pool"):
        shutil.rmtree(out / old, ignore_errors=True)
    index_dir = out / "dists" / SUITE / COMPONENT / f"binary-{ARCH}"
    index_dir.mkdir(parents=True)
    stanzas, listed = [], []
    for deb in debs:
        c = control_of(deb)
        name, version, arch = c["Package"], c["Version"], c["Architecture"]
        if arch not in (ARCH, "all"):
            raise Problem(f"{deb.name} is built for {arch}, this repository serves {ARCH}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name):
            raise Problem(f"{deb.name} has an unusable package name")
        where = Path("pool") / COMPONENT / name[0] / name / f"{name}_{version}_{arch}.deb"
        (out / where).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(deb, out / where)
        data = (out / where).read_bytes()
        c |= {"Filename": where.as_posix(), "Size": str(len(data)), "SHA256": hashlib.sha256(data).hexdigest(),
              "SHA512": hashlib.sha512(data).hexdigest()}
        stanzas.append("\n".join(f"{k}: {v}" for k, v in c.items()))
        listed.append((name, version))
    text = ("\n\n".join(stanzas) + "\n").encode()
    (index_dir / "Packages").write_bytes(text)
    (index_dir / "Packages.gz").write_bytes(gzip.compress(text, mtime=0))
    (index_dir / "Packages.xz").write_bytes(lzma.compress(text))
    suite_dir = out / "dists" / SUITE
    now = email.utils.formatdate(usegmt=True)
    release = [f"Origin: {origin}", f"Label: {origin}", f"Suite: {SUITE}", f"Codename: {SUITE}", f"Date: {now}"]
    if valid_days:
        release.append("Valid-Until: " + email.utils.formatdate(email.utils.mktime_tz(email.utils.parsedate_tz(now)) + valid_days * 86400, usegmt=True))
    release += [f"Architectures: {ARCH}", f"Components: {COMPONENT}", "Description: Updates for Ashref OS", "SHA256:"]
    for f in sorted(p for p in suite_dir.rglob("*") if p.is_file()):
        release.append(f" {sha256(f)} {f.stat().st_size} {f.relative_to(suite_dir).as_posix()}")
    (suite_dir / "Release").write_text("\n".join(release) + "\n")
    for name in ("InRelease", "Release.gpg"):
        (suite_dir / name).unlink(missing_ok=True)
    sign = ("--local-user", fpr, "--digest-algo", "SHA512", "--passphrase", "", "--pinentry-mode", "loopback")
    gpg(home, *sign, "--clearsign", "--output", str(suite_dir / "InRelease"), str(suite_dir / "Release"))
    gpg(home, *sign, "--armor", "--detach-sign", "--output", str(suite_dir / "Release.gpg"), str(suite_dir / "Release"))
    (out / KEYRING_NAME).write_bytes(public_key(home))
    published = {"fingerprint": fpr, "packages": listed, "iso": None}
    if iso:
        if not iso.is_file():
            raise Problem(f"{iso} does not exist")
        (out / "iso").mkdir(exist_ok=True)
        for old in (out / "iso").iterdir():
            old.unlink()
        shutil.copyfile(iso, out / "iso" / iso.name)
        digest = sha256(out / "iso" / iso.name)
        (out / "iso" / (iso.name + ".sha256")).write_text(f"{digest}  {iso.name}\n")
        published["iso"] = (iso.name, digest, iso.stat().st_size)
    # the website comes first, this list of packages is one click away; without the website it is the front page itself
    (out / "updates.html").write_text(front_page(published))
    if (SITE / "index.html").is_file():
        shutil.copytree(SITE, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("README.md"))
        write_news(out)
    else:
        shutil.copyfile(out / "updates.html", out / "index.html")
    (out / ".nojekyll").write_text("")      # GitHub Pages: serve the folders as they are
    return published


def news(changelog: str) -> list[dict]:
    """The changelog as the website shows it: every version with its date, the sentence about it, and its parts."""
    out = []
    for v, date, body in re.findall(r"^## (\d+\.\d+(?:\.\d+)?) \((\d+ \w+ \d{4})\)\n(.*?)(?=^## |\Z)", changelog, re.S | re.M):
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body).replace("`", "").replace("**", "")
        lead, *parts = re.split(r"^### ", plain, flags=re.M)
        found = []
        for part in parts:
            title, _, rest = part.partition("\n")
            items = [" ".join(i.split()) for i in re.split(r"^- ", rest, flags=re.M)[1:]]
            if items:
                found.append([title.strip(), items])
        out.append({"v": v, "date": dt.datetime.strptime(date, "%d %B %Y").date().isoformat(), "line": " ".join(lead.split("\n- ")[0].split()), "parts": found})
    return out


def write_news(out: Path) -> None:
    """The website announces a version by itself: this file comes from the changelog whenever the site is published."""
    (out / "site").mkdir(parents=True, exist_ok=True)
    (out / "site" / "news.json").write_text(json.dumps(news((SITE.parent / "CHANGELOG.md").read_text("utf-8")), ensure_ascii=False, separators=(",", ":")), "utf-8")


def front_page(p: dict) -> str:
    rows = "".join(f"<tr><td>{html.escape(n)}</td><td>{html.escape(v)}</td></tr>" for n, v in p["packages"])
    fpr = " ".join(p["fingerprint"][i:i + 4] for i in range(0, len(p["fingerprint"]), 4))
    iso = ""
    if p["iso"]:
        name, digest, size = p["iso"]
        iso = (f'<h2>Install</h2><p><a class="get" href="iso/{html.escape(name)}">Download {html.escape(name)}</a> '
               f'({size / 1e9:.2f} GB)</p><p>SHA-256: <code>{digest}</code></p>'
               "<p>Write it to a USB stick of 2 GB or more, start the computer from the stick, and choose Install Ashref OS.</p>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ashref OS</title><style>
body{{font:16px/1.55 Quicksand,Nunito,system-ui,sans-serif;max-width:46rem;margin:3rem auto;padding:0 1.2rem;background:#11141a;color:#f3f5f9}}
h1{{font-size:2rem;letter-spacing:-.02em}} h2{{margin-top:2.2rem;font-size:1.15rem}} code{{font-size:.86em;word-break:break-all;color:#a9b1bf}}
a{{color:#7fb0ff}} .get{{display:inline-block;padding:.6rem 1.1rem;border-radius:.8rem;background:linear-gradient(135deg,#3b82f6,#8b5cf6);color:#fff;text-decoration:none;font-weight:600}}
table{{border-collapse:collapse}} td{{padding:.2rem 1.4rem .2rem 0;color:#a9b1bf}}</style>
<h1><a href="./">Ashref OS</a></h1><p>This address serves Ashref OS and its updates. Installed systems check it by themselves and install what
is signed with the key below; nothing has to be done by hand.</p>{iso}
<h2>Packages in this repository</h2><table>{rows}</table>
<h2>Signing key</h2><p><code>{fpr}</code></p><p><a href="{KEYRING_NAME}">{KEYRING_NAME}</a></p></html>
"""


def verify(repo: Path, keyring: Path) -> list[str]:
    """Check signature and checksums like APT does. Returns the list of problems (empty when the repository is good)."""
    suite_dir, problems = repo / "dists" / SUITE, []
    if not (suite_dir / "InRelease").is_file():
        return [f"{suite_dir / 'InRelease'} is missing"]
    done = subprocess.run(["gpgv", "--keyring", str(keyring.resolve()), "--output", "-", str(suite_dir / "InRelease")], capture_output=True)
    if done.returncode:
        return ["the signature on InRelease is not from the key in " + keyring.name + ": " + done.stderr.decode(errors="replace").strip().splitlines()[-1]]
    signed = done.stdout.decode()
    sums = {m[3]: (m[1], int(m[2])) for m in re.finditer(r"^ ([0-9a-f]{64}) (\d+) (\S+)$", signed, re.M)}
    packages = f"{COMPONENT}/binary-{ARCH}/Packages"
    if packages not in sums:
        return ["the signed Release does not list " + packages]
    for rel, (digest, size) in sums.items():
        f = suite_dir / rel
        if not f.is_file() or f.stat().st_size != size or sha256(f) != digest:
            problems.append(f"{rel} does not match the signed Release")
    if problems:
        return problems
    for stanza in (suite_dir / packages).read_text().strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in stanza.splitlines() if ": " in line and line[:1] not in " \t")
        f = repo / fields["Filename"]
        if not f.is_file() or sha256(f) != fields["SHA256"]:
            problems.append(f"{fields['Filename']} does not match the signed package list")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("key", "keyring", "repo"):
        p = sub.add_parser(name)
        p.add_argument("--key", type=Path, default=default_key())
        if name == "keyring":
            p.add_argument("--out", type=Path, required=True)
        if name == "repo":
            p.add_argument("--packages", type=Path, default=ROOT / "out/packages")
            p.add_argument("--out", type=Path, default=ROOT / "out/repo")
            p.add_argument("--iso", type=Path)
            p.add_argument("--origin", default=ORIGIN, help="the name computers know the repository by; for a copy at an earlier address")
            p.add_argument("--valid-days", type=int, default=0,
                           help="make computers refuse this copy of the repository after N days (protects against an old copy "
                                "being served in its place; the repository must then be signed again at least that often)")
    sub.add_parser("news", help="write only the website's news from the changelog").add_argument("--out", type=Path, required=True)
    p = sub.add_parser("verify")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--keyring", type=Path, required=True)
    a = ap.parse_args()
    try:
        if a.command == "key":
            fpr = make_key(a.key)
            print(f"signing key created in {a.key}\nfingerprint {fpr}\n"
                  "Keep this folder private and keep a copy of it offline: it is the only thing that can sign updates.")
        elif a.command == "keyring":
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_bytes(public_key(a.key))
            print(f"public key {fingerprint(a.key)} written to {a.out}")
        elif a.command == "news":
            write_news(a.out)
        elif a.command == "repo":
            p = build_repo(a.key, a.packages, a.out, a.iso, a.valid_days, a.origin)
            print(f"repository ready in {a.out}, signed by {p['fingerprint']}")
            for name, version in p["packages"]:
                print(f"  {name} {version}")
            bad = verify(a.out, a.out / KEYRING_NAME)
            if bad:
                raise Problem("the new repository fails its own check: " + "; ".join(bad))
        else:
            bad = verify(a.repo, a.keyring)
            for line in bad:
                print("PROBLEM  " + line)
            if bad:
                return 1
            print("the signature and every checksum are good")
    except Problem as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
