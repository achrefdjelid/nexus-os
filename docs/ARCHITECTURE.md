# Architecture

NEXUS OS is a Linux distribution: Debian 13 underneath, and a desktop, applications, system service, installer and
recovery tools written for it. This document describes how the parts fit together and why.

## What comes from where

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ NEXUS applications      Files  Terminal  Browser  Editor  Store  Settings … │  Python, GTK 4, libadwaita
├──────────────────────────────────────────────────────────────────────────────┤
│ NEXUS shell             panel · launcher/search · quick settings ·          │  one process, layer-shell
│                         notifications · clipboard · widgets · assistant ·   │
│                         administrator prompts          lock + login screens │
├───────────────────────────────┬──────────────────────────────────────────────┤
│ nexusd (root, on demand)      │ Wayfire compositor (configuration generated │
│ firewall · users · updates ·  │ from the user's settings)                   │
│ repair · audit log            │                                              │
├───────────────────────────────┴──────────────────────────────────────────────┤
│ Debian services: systemd · NetworkManager · BlueZ · PipeWire · UPower ·     │
│ UDisks · PackageKit/apt · polkit · greetd · ufw · AppArmor                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Linux 6.12 kernel, drivers, firmware                                        │
└──────────────────────────────────────────────────────────────────────────────┘
```

The rule that decided what to write and what to reuse: anything that needs years of hardware testing or a security
team (kernel, drivers, package signing, the browser engine, disk encryption, authentication) is used as Debian
ships it and kept updatable. Everything a person sees and operates is NEXUS's own.

## From power-on to desktop

1. **Firmware** starts the boot loader: on UEFI Debian's signed shim and GRUB (so Secure Boot stays on), on BIOS
   GRUB from the disk's first sectors.
2. **GRUB** shows the NEXUS menu: the system, advanced options (older kernels) and *NEXUS OS recovery*.
3. **Kernel and initramfs**. Plymouth draws the splash; on an encrypted computer it asks for the passphrase here
   and the kernel unlocks the system partition.
4. **systemd** starts services. Network, Bluetooth, the firewall and AppArmor come up; `nexusd` and PackageKit do
   not start until something asks for them.
5. **greetd** runs the NEXUS login screen as an unprivileged user inside a kiosk compositor (cage). The login
   screen never sees a password hash: it hands what was typed to greetd, and PAM decides.
6. **`nexus-session`** starts for the user: it probes the graphics driver, writes the compositor configuration
   from the user's settings, and starts Wayfire.
7. **Wayfire** starts `nexus-session.target` in the user's systemd instance, which brings up the shell, the idle
   and lock handler, the clipboard service and the file indexer. Applications run in their own systemd scopes, so
   one misbehaving app can be stopped without touching the rest.

## Processes and privileges

| Process | Runs as | Lifetime | Job |
|---|---|---|---|
| `nexus-shell` | the user | the session | The whole desktop interface. Restarted on a crash; reset to defaults if it keeps crashing |
| `wayfire` | the user | the session | Window management, input, drawing |
| NEXUS apps | the user | while open | One Python module each, sharing `nexus.core.ui` |
| `nexus-indexer` | the user, lowest CPU and disk priority | the session | File-name and text index for search (SQLite FTS5) |
| `nexus-clipboard` | the user | the session | Clipboard history, kept in memory-backed storage only |
| `nexusd` | root | on demand, exits when idle | The only NEXUS code that runs as root |
| greeter | `_greetd` | until login | Login screen |
| `gtklock` | the user | while locked | Lock screen, using the compositor's session-lock protocol |

### nexusd

Settings never runs as root. When a change needs administrator rights it calls `nexusd` over the system D-Bus
(`org.nexusos.System1`). For every call the service:

1. identifies the caller from the bus, not from anything the caller says;
2. asks polkit, which shows the shell's password prompt when the action requires it;
3. validates every argument again (`nexus.core.validate`, shared with the interface so both agree);
4. runs the standard Debian tool (`ufw`, `useradd`, `chpasswd`, `apt-get` …) with an argument list, never a shell;
5. appends who, what and the result to `/var/log/nexus/audit.log`. Passwords are never written.

Methods: firewall on/off and rules, create/delete users, administrator rights, passwords, automatic login,
automatic updates, package repair, reading the audit log. Polkit actions are in
`packaging/desktop/polkit/org.nexusos.system.policy`.

## Security model

What protects the system, and what does not:

- **Accounts**: `root` has no password. The first user is in the `sudo` group; further users are standard
  unless made administrators. Home folders are private (mode 0700, umask 077).
- **Authentication**: PAM for login, lock screen, `sudo` and polkit. One place decides.
- **Lock screen**: a session-lock client. If it crashes the compositor keeps the screen blank instead of
  revealing the desktop.
- **Disk encryption**: LUKS for the system partition, optional at installation. `/boot` stays unencrypted so the
  kernel can start; Secure Boot protects the boot loader and kernel, but the initramfs on `/boot` is not signed,
  which is the usual limit of this layout.
- **Firewall**: on by default, incoming connections refused, outgoing allowed (ufw/nftables).
- **Software**: packages come from Debian's archive and are verified with its keys by apt. Security updates
  install automatically by default.
- **Web content** runs in WebKit's sandbox (bubblewrap), apart from the browser's own process.
- **AppArmor** is enabled with Debian's profiles.
- **Untrusted programs** can be started with `nexus-sandbox PROGRAM`: read-only system, a private home, no D-Bus,
  no network unless asked for.
- **Secrets** (the assistant's API key) are stored in the login keyring through libsecret, not in settings files.
- **Input validation**: user names, host names, ports and similar values are checked against strict patterns
  before they reach a tool, in the interface and again in the service; archives are extracted so that a hostile
  one cannot write outside the chosen folder.

Not provided, and not claimed: ordinary applications are **not** isolated from each other or from your files.
A program you run can read what you can read, as on any conventional desktop. Plugins are the same (see
[PLUGINS.md](PLUGINS.md)). There is no antivirus and no mandatory per-app permission system.

## The assistant

Off the network by default: a built-in parser understands commands such as "open settings", "dark mode", "volume
40", calculations and file searches. Two optional back ends can be chosen in Settings > Assistant:

- **Claude** (Anthropic API, model `claude-opus-5-6`) with the user's own API key, kept in the keyring.
  Requests stream; the model may propose desktop actions (open an app, change a setting, find a file), and every
  action that changes something is shown for confirmation before it runs.
- **Ollama** running on this computer.

Nothing is sent anywhere unless the user picks a back end and asks something.

## Data

| What | Where |
|---|---|
| Desktop settings | `~/.config/nexus/settings.json` (typed, validated, written atomically, previous version kept as `.bak`) |
| Compositor configuration | `~/.config/nexus/wayfire.ini` (generated; edits are overwritten) |
| Notes, calendar, search index | `~/.local/share/nexus/` (SQLite; calendar as a standard `.ics` file) |
| User plugins | `~/.local/share/nexus/plugins/` |
| Clipboard history | `$XDG_RUNTIME_DIR` (memory; gone at logout) |
| Backups | dated folders on the drive the user chose (rsync, hard links) |
| Audit log | `/var/log/nexus/audit.log` |

## Performance choices

- The shell is one process; panels, launcher and overlays are windows of it, not separate programs.
- Privileged and heavy services start on demand and stop when idle (`nexusd`, PackageKit).
- The indexer is incremental (by modification time), runs at idle priority and has a memory ceiling.
- No GPU: the session detects software rendering, switches effects off, and uses cheaper drawing paths, so the
  desktop stays responsive in a plain virtual machine.
- The boot option `nexus.safe` ("safe graphics") forces the same reduced mode on a computer that does have a 3D
  driver, and makes applications draw with the processor. The compositor itself still hands finished windows to
  that driver: wlroots 0.18 has no switch to make it draw in software while a hardware driver answers, and Mesa's
  own switches crash it, so this is a reduced mode and not a driver-free one.
- No display driver at all (`/dev/dri` stays empty; Debian's kernel is built without the generic `simpledrm`
  driver, so `nomodeset` leads here): the session and the login screen wait eight seconds for one and then fall
  back to a text console with an explanation (`/usr/lib/nexus/no-display`, `agreety`). A compositor that dies
  before the session is up leads to the same console instead of a restart loop.
- Memory is compressed in RAM (zram) instead of swapping to disk.

Measured figures are in [STATUS.md](STATUS.md).

## Source layout

```
src/nexus/
  core/       logic without windows: settings, search, index, file operations, archives, calculator,
              calendar, notes, backup, plugins, assistant back ends, compositor client, validation, theme
  shell/      the desktop shell (panel, launcher, quick settings, notifications, tray, polkit agent, …)
  apps/       one module per application
  settings/   the Settings application and its pages
  greeter/    login screen
  session/    session start-up helpers
  daemon/     nexusd
data/         style sheets, icons, wallpapers, boot menu theme, boot splash, .desktop files, example plugins
packaging/    what turns the above into three Debian packages
  desktop/    nexus-desktop: programs, systemd units, D-Bus and polkit files, recovery tool
  branding/   nexus-branding: OS identity, boot menu theme and recovery entry
  installer/  nexus-installer: Calamares configuration, own installer steps, live-session setup
              (present on the live medium only; removed from an installed system)
build/        the four build stages
tools/        vm.py (drive a QEMU virtual machine: keys, pointer, screenshots, commands), make_art.py
tests/unit/   logic and packaging tests, no VM needed
tests/vm/     desktop.py (the running desktop), medium.py (the image's boot menu) and install.py (installation,
              first start, recovery)
```

## Build pipeline

Everything runs as an ordinary user inside user namespaces.

| Stage | Does | Time |
|---|---|---|
| `build/00-toolchain.sh` | Fetches the ISO tools from the host's signed package archive into `.work/` | seconds |
| `build/01-base.sh` | Bootstraps Debian with the packages in `build/packages.list` (signatures verified) into `.work/base.tar` | minutes, once |
| `build/02-packages.sh` | Builds the three NEXUS packages into `out/packages/` | seconds |
| `build/03-iso.sh` | Installs them into the base, squashes it, and writes a hybrid BIOS/UEFI image | about 1 min with `FAST=1`, several at full compression |

## Tests

- **Unit tests** (`tests/unit`): the logic in `core/`, the system service's validation and refusals, and checks
  that packaging, installer configuration and scripts agree with each other.
- **Desktop tests** (`tests/vm/desktop.py`): boot the ISO in QEMU and operate the real desktop with pointer and
  keyboard, checking the result through the compositor and the shell, not by screenshot comparison.
- **Medium tests** (`tests/vm/medium.py`): the image's other boot-menu entries: safe graphics (also on a machine
  with a working 3D driver, compared with a normal start), a start without any display driver, loading into
  memory, the medium check, and a deliberately damaged copy that the check has to reject.
- **Installation tests** (`tests/vm/install.py`): click through the real installer, restart from the disk, log
  in at the login screen, exercise the system service (firewall, accounts, updates, audit log, refusals), use
  recovery mode and start the safe-graphics entry. BIOS, UEFI with Secure Boot, encrypted and automatic-login
  variants.

What these cover and what they do not is listed in [STATUS.md](STATUS.md).
