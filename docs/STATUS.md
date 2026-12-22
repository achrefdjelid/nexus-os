# Status of NEXUS OS 1.2.0

What was tested, how, and what was not. Nothing in this file is a promise about hardware it does not name.

The results below are for one image, built on 22 December 2026:

    nexus-os-1.2.0-amd64.iso    1 141 960 704 bytes
    SHA-256  b3ecbd45fb82e7f85aabef4434be1e1e97d29b2d0a5bf5e4c8d71ffade526c3c

## What is new since 1.1.0

- **Updates**: the desktop asks the update channel every hour and announces a new version (notification, button in the top
  bar, entry in the system menu); Settings > Updates and recovery installs it after asking for the password. Until now
  the daily job installed new versions without asking; a switch brings that back.
- "Repair packages" no longer runs with overly strict file permissions.
- Nothing else in the desktop, the applications or the installer changed.

## What came with 1.1.0

- **Look**: the desktop was redrawn as translucent glass: a top bar and a floating dock that magnifies under the
  pointer, new launcher, quick settings, notifications, widgets, login and lock screens, boot menu and wallpapers.
  With a 3D driver the glass blurs what is behind it and the compositor adds depth and 3D effects; without one a
  cheaper tinted material is used. See "The look" in [ARCHITECTURE.md](ARCHITECTURE.md).
- **Assistant**: commands in English, French and Arabic; 25 tools (reminders, files, notes, calendar, settings,
  system and security status, Store search); conversation memory; with Claude also web search and reading the
  screen, each only after an explicit yes.
- **Updates**: NEXUS's own packages can now be delivered through a signed channel ([RELEASING.md](RELEASING.md)).
  This image follows the channel at <https://achrefdjelid.github.io/nexus-os>, signed with the key
  `FFA2 3B07 524E 7442 A847 B69F 65C4 496E F58D 9C7D`.
- **Security**: a pause after six wrong passwords; LUKS2 with Argon2id for the encrypted system; stricter kernel
  settings; no memory dumps; a security check in Settings that reads the real state.

## Where the tests ran

Every test ran in QEMU 10.2 with KVM on one x86-64 host. The test machines have 4 virtual CPUs, 2.2 GB of memory, a
virtio disk and virtio graphics **without 3D acceleration**, so the desktop draws with the processor, on a
1280 x 800 screen. A few checks start a machine with the host's 3D acceleration (virgl). **No physical computer and
no other hypervisor was used.** Wi-Fi, Bluetooth, batteries, printers, real GPUs and real firmware are therefore
untested; see the last sections.

## Automated checks on this image

Run with `make test-release`, which keeps a log per suite. The suites operate the system the way a person does
(pointer, keyboard) and read the result back from the compositor, the shell or the disk.

| Suite | What it does | Result |
|---|---|---|
| Unit tests (`tests/unit`) | Logic of search, index, file operations, archives, calculator, calendar, notes, backup, plugins, settings, theme, the assistant (commands in three languages, tools, consent, reminders, the Claude back end against a stand-in server), the update channel and the publisher's repository tool, the security readings and sign-in rules, the installer's layout check, login protocol, the system service's validation and refusals, packaging consistency | 153 tests. On the build computer 140 run and pass and 13 are skipped because they need libraries only the image has. Inside the running image, against the code installed there, 144 run and pass, none skipped; the 9 left out there test the publisher's tool, which needs GnuPG and is not part of the image. Every test passes in at least one of the two places |
| Desktop (`tests/vm/desktop.py`) | Live session: window management, shell, every application, downloads, file chooser, Files, software installation, a second display, sign-out and sign-in | 140 of 140 checks |
| Security (`tests/vm/security.py`) | Kernel protections, what a program without privilege is refused, memory dumps, password guessing at a test account, at the lock screen and at the login screen, the Settings page | 58 of 58 |
| Updates (`tests/vm/updates.py`) | The image reads its published channel; then a running system joins a test channel, announces a new version, installs it from Settings with a password and later through its daily job, and refuses every tampered or wrongly signed copy | 48 of 48 |
| Medium (`tests/vm/medium.py`) | The image's other boot entries and the fallbacks: safe graphics, no display driver, failing compositor, load into memory, medium check, damaged medium | 35 of 35 with BIOS; safe graphics again with UEFI, 11 of 11 |
| Installation, BIOS (`tests/vm/install.py all --firmware bios --from-icon`) | Installer from the desktop icon, first start, login, system service, recovery mode, safe graphics | 75 of 75 |
| Installation, UEFI with Secure Boot | The same with Secure Boot enforced by the firmware | 81 of 81; first start repeated with emptied firmware settings (fallback boot path), 63 of 63 |
| Installation on a USB drive (`tests/vm/second_disk.py`) | A computer whose internal drive holds a system gets NEXUS OS on an external USB drive; Secure Boot on | 17 of 17 |
| Installation, Secure Boot and encryption | The same with the system partition encrypted (LUKS2) | 86 of 86 |

Together: 614 checks in virtual machines and 153 unit tests, none failed on this image in the end. The
USB-drive suite needed a second full run: its last step had failed because the test itself had erased the virtual
computer's firmware settings, and the firmware then tried the network before the drive. The test now keeps them.

**A slow power-off, seen once with 1.1.0 and not explained.** In one run of the BIOS installation suite the installed system
had not switched off 30 seconds after the power button, right after signing out. The test then cut the power, and the
last messages were lost with it, so the cause is not known. The same steps were repeated on that image 28 times
with the shut-down messages recorded (two of those rounds from a fresh installation) and it switched off within 1.7
seconds each time; the unchanged suite then passed, as it did for 1.2.0. If a computer hangs while switching off, please report it.

What the suites cover, in the words of their checks:

- **Boot**: BIOS and UEFI; Secure Boot with the Debian-signed loader, enforced by the firmware, and the kernel
  locked down; themed boot menu; the passphrase prompt on the boot splash for an encrypted system; the fallback boot
  path with empty firmware settings.
- **Login and logout**: automatic login of the live session; sign-out to the login screen; wrong password refused,
  right password accepted; settings kept across sessions; lock screen (wrong and right password; killed lock screen
  comes back and the desktop stays covered); text console on Ctrl+Alt+F2.
- **Password guessing** (`security.py`): at a test account through the login screen's own rules, at the real lock
  screen and at the real login screen. Five wrong tries are counted and a right one clears them; after six the right
  password is refused too, before it is even asked for, with the reason and the time left shown; administrator
  prompts are covered; other accounts are not affected; the pause ends by itself after five minutes (the virtual
  machine's clock was moved forward); an administrator's release and a new password set by an administrator end it
  at once; with the settings file removed sign-in keeps working and the security check says "not limited".
- **Kernel protections and memory dumps** (`security.py`): every setting of the table is in force, on the live
  system and on each installed one; a program cannot read or attach to another program's memory but can debug one
  it started; loading a kernel program, reading the kernel log and seeing kernel addresses are refused without
  privilege; a crashing program that asks for a dump leaves none.
- **Updates** (`updates.py`): the image reads its published channel on GitHub Pages and accepts its
  signature; then a running system joins a channel signed with a test key. The desktop's own check finds a newer version and
  announces it; a click on the button in the bar opens Settings; Install asks for the password, refuses a wrong one,
  installs with the right one, and the desktop asks for a restart. The daily job leaves new versions alone until the
  switch allows it, then installs them. A live system refuses to install and says why. A changed package, a changed index, a repository signed with
  another key and one without signature are all refused; the channel cannot replace a Debian package.
- **Installation on a USB drive** (`second_disk.py`): the internal drive is bit for bit the same after installing and after
  using the new system; the computer starts NEXUS OS from the USB drive, another computer starts from it too, and
  without it the first computer starts its old system. The installer **proposes the internal drive first**; the
  external one has to be picked from the list.
- **Windows**: move, resize, maximise, snap to halves, full screen, minimise and restore, switch, workspaces, close,
  move between two displays by shortcut and by dragging, windows return when a display is unplugged.
- **Shell**: launcher search and start, quick settings, notifications, clipboard history, light and dark theme,
  volume, screenshot, restart after a crash.
- **Applications**: each of the fifteen opens a window without errors and closes; the browser shows a page and
  saves a download, the terminal runs a typed command, the editor saves typed text and opens the built-in file
  chooser, the media player produces sound, the image viewer and archive manager open the file they are given;
  every Settings page builds.
- **Files**: create, rename, move to the wastebasket, restore, delete for good.
- **Software**: refresh package lists, search, install, run and remove a package from the signed Debian archive
  through PackageKit (needs internet in the VM).
- **Installed system**: partitions and file systems as chosen, encryption without a key on disk (LUKS2, Argon2id,
  read back with `cryptsetup luksDump`), the installer's layout check in its log without the passphrase, no installer
  or live leftovers, root locked, password hashes, firewall on, kernel protections in force, wrong passwords
  limited, compressed swap, no failed services.
- **System service** (`nexusd`): firewall on and off needs authentication, rules added and removed, invalid ports
  refused; accounts created, made administrator, demoted, password changed, deleted; the only administrator cannot
  be demoted; system accounts cannot be deleted; automatic updates switched; package repair; every action and every
  refusal in the audit log, no password in any log.
- **Recovery**: recovery mode asks for an administrator, refuses others and wrong passwords, repairs and restarts;
  the safe-graphics entry; a text console with an explanation when no display driver exists or the compositor fails
  at start; a damaged medium is rejected by the medium check.

## Measured

Measured on the 1.1.0 image and not repeated for 1.2.0. On the test machine described above (no 3D acceleration), with the host's NVMe storage behind the virtual disk.
Times "after the kernel starts" are the system's own clock, so they leave out the firmware and the boot menu.

| | |
|---|---|
| Image size | 1.14 GB (1.06 GiB) |
| Live session: desktop running | 8.7 s after the kernel starts |
| Installed system: login screen | 5.4 s (BIOS) and 7.7 s (Secure Boot) after the kernel starts |
| The same, encrypted | 14.7 s after the kernel starts, of which the test waits 2 s and then types the passphrase; unlocking takes a few seconds by design (Argon2id) |
| Installation, from "Install" to "All done" | 74 s (BIOS), 88 s (Secure Boot), 147 s (encrypted); measured on the build named below, before the channel was added |
| Memory in use, live desktop idle for 20 s | 539 MB of 2.1 GB |

How long each application takes to open was measured for 1.0.0 (about a second) and not again for 1.1.

## Exercised by hand in a virtual machine

- **Update from 1.1.0 through the published channel** (for 1.2.0): an installed 1.1.0 found 1.2.0 on GitHub Pages and installed
  it the way the Store does; no question asked, no failed service, the new desktop in use after signing in again, and
  its own check reached the channel (9 of 9 checks of a one-off script).

The rest of this section was done for 1.1.0 and not repeated.

Operated in the interface or with a one-off script, each result read back from the system or from a screenshot.
These are not part of the automated suites. They were done on development builds of 1.1 (the same code, before the
final image was built), except where the final image is named.

- **The look with 3D acceleration** (QEMU with virgl): blurred glass on the bar, dock, launcher, quick settings and
  notifications; the dock magnifying under the pointer; perspective tilt; wobbly windows; the workspace cube; the
  rotating window switcher. And without acceleration: the tinted material, short animations, no 3D effects.
- **The look of the final code**: the build before this one, which differs only in carrying no update channel, was started once with 3D acceleration and once without, and the desktop,
  open windows, launcher, quick settings, the assistant answering "security status", Settings > Security and the
  lock screen were captured and looked at (the pictures are in `docs/screenshots/`; `gl-` means with acceleration,
  `soft-` without). From the screenshots the automated suites take: boot menu, passphrase prompt, login screen (also
  with the "Too many wrong passwords" message), lock screen while paused, installer pages.
- **Assistant panel**, offline: the greeting and suggestion chips; "security status" (real readings); "remind me in
  12 seconds …" (a notification appeared after 12 s and the reminder was gone from its file); "what can you do?";
  "12% * 80"; "accent rose" (the accent changed at once); "install vlc" (the Store opened with results and installed
  nothing); the conversation was still there after the shell restarted; its file is readable by the user only.
- **Assistant tools**, called inside a running session: reading a text file; `/etc/shadow` and a hidden file
  refused; listing a folder; writing a new file once and refusing to replace it; notes; calendar; system status; a
  screen capture (a 1280 x 800 JPEG).
- **Update from 1.0.0**: `nexus-branding` and `nexus-desktop` 1.1.0 installed over a running 1.0.0 image:
  no question asked, the old kernel-settings file replaced, all protections in force at once, wrong passwords
  limited, the automatic sign-in choice kept, no failed service, the published channel followed and its signature accepted, the
  desktop on the new code after a shell restart (13 of 13 checks of a one-off script, with the published packages).

The by-hand checks of 1.0.0 (calendar, notes, calculator, image viewer, system monitor, displays, users, default
applications, the Store's buttons) were **not repeated** for 1.1. Their code did not change apart from the new
style sheets; the automated suite opens every application and every Settings page on the published image.

Defects found on the way to 1.1 and fixed before the final build: an update would have reset the automatic sign-in
choice; the first sign-in rule made a wrong password come back as "permission denied" instead of "wrong password";
that rule would have refused every sign-in if its settings file were deleted (it now lets sign-in go on and the
security check reports the protection as off); the installer's layout check was first placed where the installer
has not published the layout yet; the assistant's list did not follow the newest message; wallpaper names of the
old design were still referenced by the lock screen.

## Not tested

- **Any physical computer.** None of these checks ran on one. Graphics drivers, firmware quirks, suspend and resume, laptop keys.
- **Any hypervisor other than QEMU/KVM.** VirtualBox, VMware, Hyper-V and GNOME Boxes were not tried; the kernel
  carries their display and disk drivers.
- **Wi-Fi and Bluetooth.** The Settings pages drive NetworkManager and BlueZ. In a VM they report "No Wi-Fi adapter
  was found" and "No Bluetooth adapter was found"; joining a network or pairing a device was never possible to try.
- **Battery and power modes.** The VM has no battery and nothing that carries out a power mode; the page says so
  in both cases ("No battery", "Power modes aren't available").
- **Night light.** virtio graphics has no colour table to change.
- **A second physical monitor.** Two displays were tested with a virtual second output only.
- **The Claude back end with a real API key.** Requests, tool calls, consent, web-search results with sources, the
  screen picture and error messages were tested against a local stand-in for the API, never against the real
  service. Note that the default model, Claude Opus 5.6, needs an Anthropic organisation with 30-day data
  retention, and that requests enable Anthropic's server-side fallback for declined requests. **Ollama** was not
  run either.
- **Arabic and French commands typed into the panel.** The command parser is unit-tested with about seventy
  sentences in the three languages; how right-to-left text looks in the panel was not checked.
- **A new version announced from the published channel.** 1.1.0 installed 1.2.0 from it, but the announcement and the Install
  button first exist in 1.2.0, and nothing newer is published yet. Both were tested with a repository served by the test
  computer. A channel followed over weeks and the `--valid-days` expiry were not tested.
- **The 3D look on a physical graphics card.** Only QEMU's virgl was used.
- **Installing next to another operating system on the same drive, and manual partitioning.** Only "Erase disk" was tested; the
  installer's "Install alongside" and "Replace a partition" were not. The
  installer's refusal of a manual layout with an encrypted system and no separate `/boot` is unit-tested as a
  decision (which layouts it stops), and its accepting path ran in every test installation, but the refusal was
  never driven through the installer's manual partitioning page.
- **Printing, scanners, webcams, touch screens, screen readers.**
- **Upgrading an installed 1.0.0 through a channel.** 1.0.0 images have no channel. The packages were installed
  by hand over a running live 1.0.0 (see above), not over an installed, encrypted or long-used system.

## Known issues

- Switching off took more than 30 seconds once with 1.1.0, for a reason that was not found (see the note above).
- Windows of programs that do not draw their own title bar (the installer, programs written for GTK 3 or Qt) get a
  plain one from the compositor that does not follow the NEXUS theme.
- A disk passphrase typed in the very instant its prompt appears can be lost, leaving the prompt empty; typing it
  again works. Seen once, in the automated test described above.
- "1 item copied" stays on screen longer than other confirmations.
- The firmware's boot entry and the boot menu's first row read "NEXUS OS GNU/Linux".
- The compositor logs harmless "compound-option" warnings at start.
- Applications that are open while an update installs keep the old look until they are opened again; the shell
  itself changes at the next sign-in.
- While an account is paused, the lock screen shows the system's own two lines ("The account is locked due to 6
  failed logins.", "(5 minutes left to unlock)") and "Login failed"; only the login screen has NEXUS's wording.
- When the installer stops a manual layout it cannot start, the partitions that were marked for formatting have
  already been formatted; the installer publishes the layout only while partitioning.

## Limits by design

- Applications are not isolated from your files: a program you run can read what you can read. What 1.1 adds is
  that it cannot read another running program's memory. See [ARCHITECTURE.md](ARCHITECTURE.md).
- "Safe graphics" reduces what the desktop asks of a graphics driver; it cannot replace the driver. Debian's kernel
  has no generic display driver, so a card without a driver, or the kernel option `nomodeset`, leads to the text
  console described in [RECOVERY.md](RECOVERY.md).
- Encryption uses LUKS2 (Argon2id) for the system partition with a separate, unencrypted `/boot`. The kernel and
  start-up image on `/boot` are therefore not protected against someone with physical access; Secure Boot checks the
  loader and kernel signatures but not the start-up image.
- The pause after wrong passwords belongs to the account, not to the person typing: someone at the keyboard can
  keep an account paused by typing wrong passwords, five minutes at a time. It slows guessing; it does not stop
  someone who removes the drive, which is what encryption is for.
- Secure Boot works because the Debian-signed loader is used unchanged; the loader's folder on the EFI partition is
  therefore named `debian`.
- NVIDIA cards use the open `nouveau` driver. The proprietary driver is not shipped.
- Software comes from Debian 13's signed archive. NEXUS OS's own packages come from its update channel. 1.0.0 has no
  channel: it needs the two 1.1.0 packages installed by hand once. If the signing key is lost, no update can be published
  for the images that trust it.
