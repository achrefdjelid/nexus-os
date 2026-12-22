# Status of NEXUS OS 1.0.0

What was tested, how, and what was not. Nothing in this file is a promise about hardware it does not name.

The results below are for one image, built on 22 December 2026:

    nexus-os-1.0.0-amd64.iso    1 140 764 672 bytes
    SHA-256  c90b18e77e291f3e5d29902d4b64b2a82b41ffed92a2ae457960977879309243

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
| Unit tests (`tests/unit`) | Logic of search, index, file operations, archives, calculator, calendar, notes, backup, plugins, settings, theme, assistant back ends (against a mock server), login protocol, the system service's validation and refusals, packaging consistency | 83 of 83 inside the running image, against the code installed there. On the build host 78 pass and 5 are skipped, because it lacks `bsdtar` and `python3-icalendar` |
| Desktop (`tests/vm/desktop.py`) | Live session: window management, shell, every application, downloads, file chooser, Files, software installation, a second display, sign-out and sign-in | 140 of 140 checks |
| Medium (`tests/vm/medium.py`) | The image's other boot entries and the fallbacks: safe graphics, no display driver, failing compositor, load into memory, medium check, damaged medium | 35 of 35 with BIOS; safe graphics again with UEFI, 11 of 11 |
| Installation, BIOS (`tests/vm/install.py all --firmware bios --from-icon`) | Installer from the desktop icon, first start, login, system service, recovery mode, safe graphics | 68 of 68 |
| Installation, UEFI with Secure Boot | The same with Secure Boot enforced by the firmware | 74 of 74; first start repeated with emptied firmware settings (fallback boot path), 59 of 59 |
| Installation, Secure Boot and encryption | The same with the system partition encrypted | 78 of 78, on the second run (see the note below) |

Together: 465 checks in virtual machines and 83 unit tests, none failing.

About the second run: the first run of the encrypted installation stopped at the passphrase prompt of the installed
system. The test had typed the passphrase in the instant the prompt appeared, while a virtual machine left over from
the preceding suite was competing for the host's memory, and the keystrokes were lost. Typed again by hand into the
same waiting machine, the passphrase unlocked the drive and the system started. Which of the two conditions lost the
keystrokes was not established. Both belonged to the test and both are gone: it now waits two seconds before typing,
as a person would, and a suite that passes no longer leaves its machine running. The image was not changed between
the two runs.

What the suites cover, in the words of their checks:

- **Boot**: BIOS and UEFI; Secure Boot with the Debian-signed loader, enforced by the firmware, and the kernel
  locked down; themed boot menu; the passphrase prompt on the boot splash for an encrypted system; the fallback boot
  path with empty firmware settings.
- **Login and logout**: automatic login of the live session; sign-out to the login screen; wrong password refused,
  right password accepted; settings kept across sessions; lock screen (wrong and right password; killed lock screen
  comes back and the desktop stays covered); text console on Ctrl+Alt+F2.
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
- **Installed system**: partitions and file systems as chosen, encryption without a key on disk, no installer or
  live leftovers, root locked, password hashes, firewall on, compressed swap, no failed services.
- **System service** (`nexusd`): firewall on and off needs authentication, rules added and removed, invalid ports
  refused; accounts created, made administrator, demoted, password changed, deleted; the only administrator cannot
  be demoted; system accounts cannot be deleted; automatic updates switched; package repair; every action and every
  refusal in the audit log, no password in any log.
- **Recovery**: recovery mode asks for an administrator, refuses others and wrong passwords, repairs and restarts;
  the safe-graphics entry; a text console with an explanation when no display driver exists or the compositor fails
  at start; a damaged medium is rejected by the medium check.

## Measured

On the test machine described above (no 3D acceleration), with the host's NVMe storage behind the virtual disk.
Times "after the kernel starts" are the system's own clock, so they leave out the firmware and the boot menu.

| | |
|---|---|
| Image size | 1.14 GB (1.06 GiB) |
| Live session: desktop running | 7.5 s after the kernel starts; 14 s after power-on with firmware and boot menu |
| Installed system: login screen | 5.9 s (BIOS) and 6.2 s (Secure Boot) after the kernel starts; 10 s after power-on |
| The same, encrypted | 12.6 s after the kernel starts, of which the test waits 2 s and then types the passphrase; 17 s after power-on |
| Installation, from "Install" to "All done" | 69 s (BIOS), 76 s (Secure Boot), 82 s (encrypted) |
| Memory in use, live desktop idle for 20 s | 544 MB of 2.1 GB |
| Applications: time to first window | 0.9 to 1.7 s, median 1.3 s over the fifteen applications |

## Exercised by hand in a virtual machine

Clicked through in the interface, each result read back from the disk or the system. These are not part of the
automated suites, so they were done once on the build before the final one, not on the final image itself:

- **Calendar**: an event created with the form, edited, deleted; events imported from an `.ics` file through the
  file chooser; the calendar exported.
- **Notes**: a note written, pinned, deleted, listed in the wastebasket, and brought back with "Undo".
- **Calculator**: bracketed expressions, a square root, a result with a long exponent.
- **Image viewer**: rotate, "Set as wallpaper", "Save a rotated copy", delete to the wastebasket.
- **System monitor**: graphs, the process filter, "End process" on a test process.
- **Do not disturb**: an ordinary notification is listed without a banner, an urgent one still shows.
- **Settings > Displays**: a resolution change left unanswered reverts by itself; a scale of 125 % is kept.
- **Settings > Updates**: "Reset desktop settings" returns every setting to its default.
- **Settings > Users**: an account added with the form, its password changed (the old one then refused, the new one
  accepted), made administrator and back, removed together with its files; automatic login switched off and on.
- **Settings > Applications**: the default text editor changed and changed back; an application added to the
  startup list starts at the next login.
- **Login screen**: the suspend, restart and shut-down buttons (suspend as far as a virtual machine suspends).
- **Web browser**: a download lands in Downloads; "Show" opens the folder in Files.
- **Store**: search, install and remove a package with the buttons, the confirmation, the Installed and Updates tabs.

Earlier in development, on older builds: the assistant in offline mode and against a mock Claude server (streaming,
a proposed action shown for confirmation); global search; widgets and the example plugins; the backup application
(snapshot, restore to a new folder); archive creation and extraction; wallpaper, accent and font settings; the
firewall page; the installer with automatic login; the desktop on a machine with 3D acceleration (virgl).

Defects this found, all fixed before the final build: the event form's labels wrapped letter by letter; file
choosers came from a second, differently themed program with its own dock icon; the calculator cut the leading
digits of long results; windows opened larger than a scaled-down screen; a download opened an empty white tab; the
password form's label was cut off; the Store cut a long list of names mid-word; confirmations with an "Undo"
button disappeared too quickly; one hint named the wrong key for the text console; the first desktop icon was drawn
selected after login; Settings offered power modes in a machine where nothing carries them out.

## Not tested

- **Any physical computer.** Graphics drivers, firmware quirks, suspend and resume, laptop keys.
- **Any hypervisor other than QEMU/KVM.** VirtualBox, VMware, Hyper-V and GNOME Boxes were not tried; the kernel
  carries their display and disk drivers.
- **Wi-Fi and Bluetooth.** The Settings pages drive NetworkManager and BlueZ. In a VM they report "No Wi-Fi adapter
  was found" and "No Bluetooth adapter was found"; joining a network or pairing a device was never possible to try.
- **Battery and power modes.** The VM has no battery and nothing that carries out a power mode; the page says so
  in both cases ("No battery", "Power modes aren't available").
- **Night light.** virtio graphics has no colour table to change.
- **A second physical monitor.** Two displays were tested with a virtual second output only.
- **The Claude back end with a real API key.** Requests were tested against a local mock of the API. Note that the
  default model, Claude Opus 5.6, needs an Anthropic organisation with 30-day data retention, and that requests
  enable Anthropic's server-side fallback for declined requests.
- **Installing next to another operating system, and manual partitioning.** Only "Erase disk" was tested.
- **Printing, scanners, webcams, touch screens, screen readers.**
- **Upgrading between NEXUS OS releases.** There is only one release.

## Known issues

- Windows of programs that do not draw their own title bar (the installer, programs written for GTK 3 or Qt) get a
  plain one from the compositor that does not follow the NEXUS theme.
- A disk passphrase typed in the very instant its prompt appears can be lost, leaving the prompt empty; typing it
  again works. Seen once, in the automated test described above.
- "1 item copied" stays on screen longer than other confirmations.
- The firmware's boot entry and the boot menu's first row read "NEXUS OS GNU/Linux".
- The compositor logs harmless "compound-option" warnings at start.

## Limits by design

- Applications are not isolated from each other or from your files; see [ARCHITECTURE.md](ARCHITECTURE.md).
- "Safe graphics" reduces what the desktop asks of a graphics driver; it cannot replace the driver. Debian's kernel
  has no generic display driver, so a card without a driver, or the kernel option `nomodeset`, leads to the text
  console described in [RECOVERY.md](RECOVERY.md).
- Encryption uses LUKS1 for the system partition with a separate, unencrypted `/boot`. The kernel and start-up
  image on `/boot` are therefore not protected against someone with physical access; Secure Boot checks the loader
  and kernel signatures but not the start-up image.
- Secure Boot works because the Debian-signed loader is used unchanged; the loader's folder on the EFI partition is
  therefore named `debian`.
- NVIDIA cards use the open `nouveau` driver. The proprietary driver is not shipped.
- Software comes from Debian 13's signed archive. NEXUS OS has no archive of its own: its three packages are
  installed from the image and are not updated by "Updates".
