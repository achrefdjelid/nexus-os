# Releasing Ashref OS: sharing the image and shipping updates

Two things can be published: the **installation image** (one `.iso` file with its checksum) and the **update
repository** (a folder of static files). One thing must never be published: the **signing key**.

This page is for the person who builds Ashref OS. People who use it do nothing: their computers look for updates by
themselves.

The published images follow this channel:

| | |
|---|---|
| Address | <https://achrefdjelid.github.io/ashref-os> (the `gh-pages` branch of this repository) |
| Signing key | `FFA2 3B07 524E 7442 A847 B69F 65C4 496E F58D 9C7D` |
| Images | [Releases](https://github.com/achrefdjelid/ashref-os/releases) |

If you build your own edition, use your own address and key: updates signed with another key are refused.

## How an update reaches a computer

1. You build new packages with a higher version number and run `tools/release.py repo`. That writes a small APT
   repository and signs its index with your key.
2. You upload that folder to the web address the image was built with.
3. While someone is signed in, the desktop asks that address every hour, a few seconds after the computer comes online,
   and when "Check now" is pressed in Settings > Updates and recovery. It downloads the signed index and checks the
   signature against the public key that is part of the system.
4. A newer version is announced: a notification, a button in the taskbar, an entry in the system menu, and in Settings
   the version with what it brings. That text is the first paragraph under the newest heading of `CHANGELOG.md`; the
   build puts it into the package (`Ashref-News`), so the index that you sign carries it.
5. **Install** in Settings (which asks for the password only if Settings, Security says so) downloads the packages, checks them against the index and installs
   them (`ashref-update.service`). The desktop then asks for a sign-out or restart; until then the old version keeps
   running. With "Install new versions automatically" on, the daily update job does this step by itself.

Computers with 1.1.0 still work the old way until they have this version: they look once a day, install in the background
and show a notification afterwards.

A file that was changed on the way, an index signed with another key, and an index without a signature are all
refused; `tests/vm/updates.py` tries each of these against a running system. The repository can only deliver the
packages named `ashref-*`: a pin in `/etc/apt/preferences.d/ashref` keeps it from replacing anything that belongs to
Debian, even if it offered a package with a higher version.

Debian's own packages (kernel, browser engine, libraries) do not come from you at all. They arrive from Debian's
security archive, signed by Debian, on the same daily schedule.

## Coming from a version before 4.4

(History: this way was open until 24 December 2026, when the repository took its present name.) Until 4.3.1 the packages and folders had another name, and an installed computer takes only packages of that name from its
channel. `tools/bridge.py --from OLD_PACKAGES --out DIR` therefore makes one more package under the earlier name. It is the
published 4.3.1 plus the new packages and a job (`packaging/earlier`) that puts them in its place once nobody is signed in, or
at the next start. `tools/release.py repo --packages DIR --origin "THE EARLIER NAME" --out DIR` signs it for the earlier address.
`ashref.core.oldname` then moves what the system and every account have stored, and moves it back when somebody returns to a
snapshot of such a version.

## Once: the key and the address

Decide where the repository will live. Any static web host works; the address is built into the image, so choose one
you will keep. Then:

```bash
tools/release.py key
```

```bash
tools/release.py keyring --out out/ashref-archive-keyring.gpg
```

The first command creates the signing key in `~/.config/ashref-release` (or the folder in `$ASHREF_RELEASE_KEY`, or
`--key DIR`). The second writes the public half, the only part that goes into images.

About the key folder:

- Whoever has a copy can publish updates that every computer running your images will install. Do not upload it, do
  not put it in a repository, do not send it to anyone.
- It has no passphrase, so the folder itself is the secret. Keep it on a drive you trust.
- If it is lost, no update can be published for the images built with it; people would have to install a new image.
  Keep a second copy offline (a USB stick in a drawer).

## Building an image that follows the channel

```bash
ASHREF_UPDATE_URL=https://achrefdjelid.github.io/ashref-os ASHREF_UPDATE_KEYRING=out/ashref-archive-keyring.gpg make iso
```

Without those two variables the image has no channel: it still gets Debian's updates, and a new Ashref OS version means
installing a new image. Settings > Updates and Settings > Security show which is the case, with the key's
fingerprint.

A computer installed from an image without a channel can join one later: install the three `ashref-*.deb` packages of a
build that has the channel (`sudo apt install ./ashref-*.deb`). That is also how the test joins.

## Each release

1. Raise the number in `VERSION` (and `__version__` in `src/ashref/__init__.py`). Versions must only go up: computers
   ignore a version that is not newer than what they have. Add the version to `CHANGELOG.md`, starting with a short
   paragraph that says what it brings: that is what people read before they install it.
2. Build and test:

   ```bash
   ASHREF_UPDATE_URL=https://achrefdjelid.github.io/ashref-os ASHREF_UPDATE_KEYRING=out/ashref-archive-keyring.gpg make iso
   ```

   The two variables are needed every time: packages built without them carry no channel, and computers that install
   them would stop receiving updates.

   ```bash
   make test-release
   ```

3. Write and sign the repository, with the image next to it:

   ```bash
   tools/release.py repo --out out/repo --iso out/ashref-os-$(cat VERSION)-amd64.iso
   ```

   Leave `--iso` out when the image is hosted elsewhere. The command checks its own result; you can check any copy
   again, for instance after uploading and downloading it:

   ```bash
   tools/release.py verify --repo out/repo --keyring out/ashref-archive-keyring.gpg
   ```

4. Upload the contents of `out/repo` to the address, replacing the previous contents. The folder holds `dists/`
   (the signed index), `pool/` (the packages), the public key, a small front page and, with `--iso`, the image and
   its checksum.

`--valid-days N` makes computers refuse the index N days after it was signed. That protects against someone serving
an old copy of your repository to hold a computer back, but it obliges you to run the `repo` command and upload again
at least that often, even when nothing changed.

### Uploading to GitHub

The repository goes to the `gh-pages` branch, the image to a release. In a clone of this repository, with the new
`out/repo` next to it:

```bash
git switch gh-pages
```

Replace the branch's files with the contents of `out/repo`, commit and push. GitHub Pages publishes them within a few
minutes, and may serve the previous copy for ten minutes more. Download the published copy and run
`tools/release.py verify` on it. Then create the release, for example:

```bash
gh release create v3.1.0 --title "Ashref OS 3.1.0" out/ashref-os-3.1.0-amd64.iso out/ashref-os-3.1.0-amd64.iso.sha256
```

## Where to host

- **Any web server or object storage** that serves files over HTTPS.
- **GitHub Pages** for the repository: commit the contents of `out/repo` to the branch Pages serves (the tool writes
  the `.nojekyll` file Pages needs). GitHub refuses files over 100 MB in a repository, so do not use `--iso` there.
- **GitHub Releases** (or any file host) for the image: attach `ashref-os-…-amd64.iso` and its `.sha256` file to a
  release. Images do not have to live at the update address.

## Giving the image to someone

Send both files, `ashref-os-…-amd64.iso` and `ashref-os-…-amd64.iso.sha256`, or a link to them. `docs/INSTALL.md`
tells the recipient how to check the download, write it to a USB stick and install.

## What was tested, and what was not

`tests/vm/updates.py` runs the whole path on one computer: it creates a throw-away key, serves a repository from a
local web server, joins a running Ashref OS to it, publishes a newer version, sees the desktop announce it, installs it
from Settings with a password, lets the daily job install a later one, and then offers a changed package, a changed index, a repository signed with another key and one with no
signature. Results are in `docs/STATUS.md`.

[STATUS.md](STATUS.md) also says what was tried against the published channel on GitHub Pages.

Not tested: a channel followed for weeks; the `--valid-days` expiry on a running system (the unit tests check that the
date is written).
