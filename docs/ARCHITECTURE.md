# Architecture

Ashref OS is a Linux distribution: Debian 13 underneath, and a desktop, applications, system service, installer and
recovery tools written for it. This document describes how the parts fit together and why.

## What comes from where

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Ashref OS applications      Files  Terminal  Browser  Editor  Store  Settings … │  Python, GTK 4, libadwaita
├──────────────────────────────────────────────────────────────────────────────┤
│ Ashref OS shell             bars · side panel · menu/search · desktop · quick  │  one process, layer-shell
│                         notifications · clipboard · widgets · assistant ·   │
│                         administrator prompts          lock + login screens │
├───────────────────────────────┬──────────────────────────────────────────────┤
│ ashrefd (root, on demand)      │ Wayfire compositor (configuration generated │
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
ships it and kept updatable. Everything a person sees and operates is Ashref OS's own.

## From power-on to desktop

1. **Firmware** starts the boot loader: on UEFI Debian's signed shim and GRUB (so Secure Boot stays on), on BIOS
   GRUB from the disk's first sectors.
2. **GRUB** shows the Ashref OS menu: the system, advanced options (older kernels) and *Ashref OS recovery*.
3. **Kernel and initramfs**. Plymouth draws the splash; on an encrypted computer it asks for the passphrase here
   and the kernel unlocks the system partition.
4. **systemd** starts services. Network, Bluetooth, the firewall and AppArmor come up; `ashrefd` and PackageKit do
   not start until something asks for them.
5. **greetd** runs the Ashref OS login screen as an unprivileged user inside a kiosk compositor (cage). The login
   screen never sees a password hash: it hands what was typed to greetd, and PAM decides.
6. **`ashref-session`** starts for the user: it probes the graphics driver, writes the compositor configuration
   from the user's settings, and starts Wayfire.
7. **Wayfire** starts `ashref-session.target` in the user's systemd instance, which brings up the shell, the idle
   and lock handler, the clipboard service and the file indexer. Applications run in their own systemd scopes, so
   one misbehaving app can be stopped without touching the rest.

Three plugins of our own are loaded into Wayfire. The first is `src/wayfire/steady.cpp`, about fifty lines of C++. GTK 4.18 asks to leave full screen
right before every move of a window, and Wayfire 0.9 answered that by putting the window back to an older place, so it
jumped away from the pointer. The plugin says "done" when there is no full screen to leave. `build/steady.sh` compiles it with
Debian's compiler in a throw-away copy of the base system.
The second, `src/wayfire/glass.cpp`, belongs to the template Liquid Glass and works only with 3D acceleration: a shader that bends
and lights what lies behind a panel, along the panel's own outline. In the other templates it is the frosted glass, in place of Wayfire's
own blur, which stretched the windows under it by a fraction of a dot.
The third, `src/wayfire/sharp.cpp`, lays every picture onto whole dots of the display at scales such as 125 % or 150 %, where Wayfire 0.9
stretches it over a box that ends between two dots. Wayfire has no place to step in there, so the plugin leads one entry of the table of
`wlr_surface_node_t` to a function of its own. It looks first whether the entry is the one it knows, and changes nothing otherwise.

## Processes and privileges

| Process | Runs as | Lifetime | Job |
|---|---|---|---|
| `ashref-shell` | the user | the session | The whole desktop interface. Restarted on a crash; reset to defaults if it keeps crashing |
| `wayfire` | the user | the session | Window management, input, drawing |
| Ashref OS apps | the user | while open | One Python module each, sharing `ashref.core.ui` |
| `ashref-indexer` | the user, lowest CPU and disk priority | the session | File-name and text index for search (SQLite FTS5) |
| `ashref-clipboard` | the user | the session | Tells the shell what was copied. The history is kept in memory-backed storage; pinned entries on the drive |
| `ashrefd` | root | on demand, exits when idle | The only Ashref OS code that runs as root |
| `ashref-sets` | root | while it works | Installs or removes an optional part whose packages are fixed in `ashref.core.sets`; started by `ashrefd` |
| `ashref-ollama` | the user, in a container | if turned on | The offline assistant's engine (Ollama), on 127.0.0.1 only |
| `ashref-phone` | the user | if installed and on | KDE Connect, the link to a phone |
| greeter | `_greetd` | until login | Login screen |
| `gtklock` | the user | while locked | Lock screen, using the compositor's session-lock protocol |

### ashrefd

Settings never runs as root. When a change needs administrator rights it calls `ashrefd` over the system D-Bus
(`org.ashrefos.System1`). For every call the service:

1. identifies the caller from the bus, not from anything the caller says;
2. asks polkit, which shows the shell's password prompt when the action requires it. `40-ashref-everyday.rules` answers yes for
   everyday actions of an administrator who sits at the computer; `SetAskPassword` puts a copy before it that asks;
3. validates every argument again (`ashref.core.validate`, shared with the interface so both agree);
4. runs the standard Debian tool (`ufw`, `useradd`, `chpasswd`, `apt-get` …) with an argument list, never a shell;
5. appends who, what and the result to `/var/log/ashref/audit.log`. Passwords are never written.

Methods: firewall on/off and rules, create/delete users, administrator rights, passwords, automatic login,
automatic updates, checking for and installing a new Ashref OS version, package repair, reading the audit log. Polkit actions are in
`packaging/desktop/polkit/org.ashrefos.system.policy`.

## The look

The desktop has two arrangements (`bar.layout`): *studio*, with a bar at the top, a side panel and a dock, and *taskbar*, with one bar.
`shell/taskbar.py` builds the bars of both, `shell/side.py` the panel. The minutes that System Hub draws as a chart are counted by
`core/usage.py` in `~/.local/share/ashref/usage.json` and never leave the computer.

Every surface of the shell (bars, side panel, applications menu, control center, notifications, assistant, widgets) and every card
and button of the applications has the same outline: one plain rounded corner and a light edge. How the surfaces are filled depends on what the computer can do, decided
once per session by `ashref-session` and written to `$XDG_RUNTIME_DIR/ashref-look`:

| Material | When | What is drawn |
|---|---|---|
| **blur** | a 3D driver is present | The compositor blurs what lies behind each surface; it adds elastic windows, the 3D workspace cube and the rotating window switcher |
| **mica** | drawn by the processor (most virtual machines) | No live blur: surfaces are tinted with a softened copy of the wallpaper |
| **solid** | high contrast is switched on | Opaque surfaces with strong borders |

Movement does not depend on the material. Every kind of it is a setting (`motion.*`), read by `ashref.core.motion` for the shell and the
applications and by `ashref.core.wfconfig` for the compositor; lengths are times, never numbers of frames. `ashref.shell.hints` tells the
compositor where the taskbar icons are, so a minimised window can fly into its own. `ashref.core.fonts` holds the typefaces.

**Templates.** `ashref.core.looks` holds the ten designs: for each a table of colours by night and by day, corner sizes, the
material of keys and cards, icons, wallpapers and the arrangement it starts with. `data/css/looks/NAME.css` adds the rules a table
cannot express. The settings a template decides (`looks.KEYS`) are starting values: `Settings.choose()` puts what the person changed
aside with the old template and brings back what was changed in the new one. The login screen runs as another user, so the shell
tells it through `ashrefd` (`SetLoginLook`), which takes only names of designs and colours that come with the system.
`ashref.core.forms` says how each design is built: which kind of navigation, menu, control center, clock, gauge and card it has.
`ashref.core.frame` builds the windows with places to go to, `ashref.core.gauges` draws the gauges, `data/css/forms.css` holds what the
forms share. `tools/looks_art.py` draws the wallpapers, `tools/materials.py` the icons of all designs but the first and `tools/styles.py` writes the colours of the text
editor. The unit tests measure the contrast of every template with every accent colour.

`tools/brand3d.py` renders the logo, `tools/clay.py` and `tools/terrace.py` the wallpaper of the first design (a small ray marcher in numpy), `tools/icons.py` draws the application, folder and file icons as SVG, `tools/wallpapers.py` paints the
wallpapers and `tools/make_art.py` makes the rest. The style sheets are in `data/css/`;
`ashref.core.theme` turns the user's settings into the variables they use.

## Workspaces

`ashref.core.spaces` is the model: a space has a name, a desktop, applications, files, web addresses, tasks and notes, kept in
`~/.local/share/ashref/spaces.json`; the minutes of each day are in `spaces-time.json`. It reads a damaged file as an empty one. The shell's
`ashref.shell.spaces` does what needs the desktop: it opens and closes a space, notices which one the person is in, counts the time,
runs the focus timer and keeps notifications quiet. `ashref.apps.workspace` is the window; it asks the shell through D-Bus.

## The browser's first page

`ashref.apps.browser` is the system's own browser (WebKitGTK). `ashref.core.startpage` writes its first page as one document
without anything from the network, with a content security policy that allows nothing but its own style and script. It has an address
scheme of its own (`ashref:`), which web sites can neither open, frame nor read; the commands on the page work only from that page and
only after a click or key. `ashref.core.forms` says which of the ten arrangements of tabs and address bar a template has.

## What an application may reach

`ashref.core.guard` holds the rules (`privacy.apps` in the settings) and enforces them. For an application with a limit, the shell and
every launcher find a copy of its menu entry in `~/.local/share/applications` that starts it through `/usr/lib/ashref/ashref-guard`. That
builds a container with bubblewrap: its own process list, its own `/dev` without the blocked devices, a message bus filtered by
`xdg-dbus-proxy`, no system bus, a home folder in which blocked folders are empty, and a network that leads nowhere if the internet is
off. SSH and GnuPG keys and the desktop's own settings are never inside. With the microphone off, the program gets a second door of the
sound server (`packaging/desktop/sound`): `play-only.lua`, a script of the session manager, hides the microphones from everybody who comes
in there. If the container can't be built, the application does not start. Before that, the guard looks through the door itself; if a microphone can be seen there, the program gets no sound at
all. Flatpak applications have a container of their own: `flatpak override` changes it, and with any limit it also takes away the right to start
programs outside the container. The sound server knows their names for certain, so the script keeps the microphones from those on its list.

Limits: a command typed in a terminal is not limited; an application without a limit has all the rights of its user; the container is no
wall against a program written to break out (it shares the kernel and the display).

`ashref.core.sensors` switches the camera and the microphones off for everybody with a rule for udev (through `ashrefd`, method `SetSensor`)
that takes all rights from the device files. A program that already had the device open keeps it until it closes it. `ashref.shell.privacy`
notices who uses them: inotify on `/dev/video*`, the sound server's list of recordings.

## Snapshots of the system

`ashref.core.snapshots` keeps `/usr`, `/opt`, `/etc`, `/boot` and the package database in `/var/lib/ashref-snapshots`. The drive is ext4, so a
snapshot is made of hard links where that is safe: package files are replaced by new ones, never changed in place. Files that belong to
no package, or that dpkg may change in place, are copied. Before an update (`/etc/apt/apt.conf.d/60ashref-snapshots`), before weighty changes
through `ashrefd` (at most one an hour) and on request. Going back happens at the next start in systemd's `system-update.target`, before
anything else runs, or from the recovery tool. A snapshot of the present state is made first. The result is told by the desktop.

Limits: home folders, databases of services in `/var` and the drive's boot code are not part of it; a program that writes into its files in
`/usr` changes the snapshot as well; it needs free space (at least 3 GB stay free) and does not replace a backup.

## The Store's catalogue

`tools/make_store.py` reads Debian's signed AppStream data during the build and writes the names, descriptions, icons and
some pictures of about 1,800 applications to `data/store/`, which is part of `ashref-desktop`. `words.tsv` beside them is written by hand: names
and descriptions of the most wanted applications, in the order the Store shows them. Three more sources exist besides Debian and Brave: VS Code
and Google Chrome (`ashref.core.makers`: the maker's signed apt archive, added by `ashrefd` for the time the program is installed, pinned to
that one package) and a chosen list from Flathub (`ashref.core.flathub`: into the user's home, no administrator involved). The Store therefore opens at
once and without a network; more pictures are fetched from Debian's server when an application's page is opened.
Installing and removing goes through PackageKit, which verifies Debian's signatures.

## Optional parts

`ashref.core.sets` holds fixed lists of packages: the developer pack, NVIDIA's driver and the phone link. `ashrefd` (`ChangeSets`)
accepts their names only and starts `ashref-sets.service`, which goes on when the window is closed and writes what it is doing to
`/var/lib/ashref/sets/state.json`. It simulates every change first and refuses one that would take a part of Ashref OS away.

- **NVIDIA**: Debian's `non-free` section is added in a file of its own, the driver is built by DKMS, and only when it was built for
  the kernel is it put in charge (`modeset=1`, start-up files); otherwise everything is undone. With Secure Boot on, DKMS signs it with a
  key made on this computer and `mokutil` registers that key; the firmware asks for a one-time code at the next start. The code
  is in the state file until then. It is worth nothing without sitting at the computer during that start.
- **Phone link**: twelve firewall rules open ports 1714 to 1764 to private addresses only.
- **Docker without sudo** is a separate switch with a password, because it amounts to administrator rights.

`ashref.core.rates` picks the fastest rate every display offers at the size it already has. The shell checks after three seconds that the
display runs with it, goes back if not, and remembers that.

## The assistant's own language model

`ashref.core.localai` runs [llama.cpp](https://github.com/ggml-org/llama.cpp) (`/usr/lib/ashref/llama`) with a model that is downloaded once, when
the user asks for it, and checked against a SHA-256 sum in the source. The engine runs in a sandbox (`bwrap`) without
network and without the user's files, answers over a socket only the user can open, and ends after five minutes
without a question. Commands are recognised before the model is asked, by rules, so the model never acts on the
computer. If the user agreed, the subject of a question of fact is looked up on Wikipedia and the beginning of the
articles is given to the model; the answer names them.

## Brave

New images contain it. A computer updated from 1.x gets it from `ashref-extras.timer`, which installs it once from Brave's
signed repository (`/etc/apt/sources.list.d/brave-browser-release.sources`); `/etc/apt/preferences.d/ashref` allows only Brave's own
packages from there. It cannot be a dependency of `ashref-desktop`: Debian does not have it, and an update must not fail
because another publisher's server is away.

## Security model

What protects the system, and what does not:

- **Accounts**: `root` has no password. The first user is in the `sudo` group; further users are standard
  unless made administrators. Home folders are private (mode 0700, umask 077).
- **Authentication**: PAM for login, lock screen, `sudo` and polkit. One place decides.
- **Password guessing**: after 6 wrong passwords within 15 minutes an account refuses every sign-in for 5 minutes,
  the right password included (`pam_faillock`, settings in `/etc/security/ashref-faillock.conf`). It covers the
  login screen, the lock screen and administrator prompts; the count is kept on the drive, so a restart does not
  clear it, and an administrator can release an account at once. The login screen says how long is left.
- **Lock screen**: a session-lock client. If it crashes the compositor keeps the screen blank instead of
  revealing the desktop.
- **Disk encryption**: LUKS2 for the system partition, optional at installation. The passphrase is stretched with
  Argon2id, which needs a large amount of memory for every guess. `/boot` stays unencrypted so the kernel can
  start; Secure Boot protects the boot loader and kernel, but the initramfs on `/boot` is not signed, which is the
  usual limit of this layout. The boot loader cannot open such a partition, so the installer stops a manual layout
  that puts `/boot` inside it (the `ashrefcheck` step, right after partitioning and before anything is copied).
- **Kernel settings** (`/etc/sysctl.d/60-ashref.conf`, generated from one table in `ashref.core.security`): a program
  may not read or debug another program's memory unless it started it; the kernel log and kernel addresses are
  closed to ordinary users; loading programs into the kernel (eBPF) and replacing the running kernel (kexec) need
  privilege or are off; redirects and source-routed packets are ignored, reverse-path filtering is on, and IPv6
  uses temporary addresses.
- **No memory dumps**: a crashing program leaves no copy of its memory, which could hold passwords and keys.
- **Firewall**: on by default, incoming connections refused, outgoing allowed (ufw/nftables).
- **Software**: packages come from Debian's archive and are verified with its keys by apt. Security updates
  install automatically by default.
- **Ashref OS updates**: an image built with an update channel carries the publisher's public key. apt accepts Ashref OS
  packages only when the channel's index is signed with that key, and a pin keeps the channel from replacing
  anything but `ashref-*` packages. The shell (`shell/updates.py`) asks `ashrefd` to check the channel, which any person
  at the computer may do; installing needs an administrator who sits at the computer, and runs in a unit of its own
  (`ashref-update.service`), because the new packages restart `ashrefd` halfway. See [RELEASING.md](RELEASING.md).
- **Web content** runs in WebKit's sandbox (bubblewrap), apart from the browser's own process.
- **AppArmor** is enabled with Debian's profiles on an installed system; the live system loads none.
- **Security Center** (`ashref.apps.security`, `ashref.core.guardian`) shows all of this, the events, and an audit. See [security](security/).
- **Untrusted programs** can be started with `ashref-sandbox PROGRAM`: read-only system, a private home, no D-Bus,
  no network unless asked for.
- **Secrets** (the assistant's API key) are stored in the login keyring through libsecret, not in settings files.
- **Input validation**: user names, host names, ports and similar values are checked against strict patterns
  before they reach a tool, in the interface and again in the service; archives are extracted so that a hostile
  one cannot write outside the chosen folder.
- **Security check**: Settings > Security reads the state of all of the above from the running system each time it
  opens (`ashref.core.security.checks`) and marks what is missing. The assistant's "security status" gives the same
  readings. Nothing on that page is a fixed label.

Not provided, and not claimed: ordinary applications are **not** isolated from your files. A program you run can
read what you can read, as on any conventional desktop; what it can no longer do is read another running program's
memory. Plugins are the same (see [PLUGINS.md](PLUGINS.md)). There is no antivirus and no mandatory per-app
permission system. The pause after wrong passwords slows guessing at the keyboard; it does nothing against someone
who takes the drive out, which is what disk encryption is for.

## Vault, sharing, recording, weather

- **Vault** (`ashref.core.vault`): one file, `~/.local/share/ashref/vault.json`, mode 0600. A random key encrypts the entries with
  AES-256-GCM; scrypt (N = 2^17) makes the key that encrypts this key from the password. With "Stay open until I sign out" the key lies in
  the session's keyring, in memory only: a program running as you could then ask for it. Off, the vault asks every time and locks itself
  after five quiet minutes.
- **Quick Share** (`ashref.core.share`): a small HTTP server on port 47115 that lives as long as its window. An address holds a random key,
  or six digits are typed, which change after eight wrong tries. Requests from outside the local network, or sent by another website, are
  refused. `ashrefd` opens the firewall for local addresses only, and closes it when the application leaves the bus, also after a crash.
  Everything after the page itself is encrypted with NaCl (libsodium here, TweetNaCl in the page), with a key that stands behind the `#` of
  the address in the QR code and so never goes over the network; with the six digits, both sides agree on one with X25519. The page itself
  comes over plain HTTP: who only listens in reads nothing, but who can **change** what goes over the network could change the page. A
  certificate made by the computer itself wouldn't keep that person out either, and made browsers warn. Closing the window or switching
  encryption changes all secrets and hangs up on every open connection.
- **Recording** (`ashref.core.recording`): a caretaker process runs `wf-recorder`, first with the video encoder of the graphics chip (VA-API) and, when that ends at once, with the processor; the shell shows it for as long as it runs.
- **Weather** (`ashref.core.weather`): asks api.open-meteo.com for the position of the chosen town, at most every half hour. No town, no forecast request; the search sends what is typed to geocoding-api.open-meteo.com. "Use my location" asks get.geojs.io for the town of the internet address, only when it is pressed.

## The assistant

Off the network by default. The built-in part understands typed commands in English, French and Arabic ("open
settings", "mode sombre", "ذكرني بعد 10 دقائق"), does sums, sets reminders, and uses 25 desktop tools: opening
apps and Settings pages, theme and accent, volume, brightness, night light, do not disturb, screenshots, locking,
workspaces, reminders, searching and reading the user's own files, notes, calendar, system and security status,
finding software in the Store. "What can you do?" lists them.

A new system starts with these commands alone. Optional back ends are chosen in Settings > Assistant:

- **Claude** (Anthropic API, model `claude-opus-5-6`) with the user's own API key, kept in the login keyring.
  Answers stream and are shown with light formatting. The model can call the same tools, and three more that only a
  model can use well: writing a new file, adding a calendar event, and looking at the screen. Web search by the
  service is a separate switch, off by default; answers that used it list their sources.
- **Offline assistant**: Ollama, set up by `ashref.core.ollama` for one user and without administrator rights. The engine is a fixed
  version from its makers' release page, checked against a SHA-256 sum in the source; Ollama checks the models itself. It
  runs in a container (`ashref-ollama`) that shows it the system read-only, its own folder and the graphics card, but not the
  user's files, and it listens on 127.0.0.1 only. It has the network, because it fetches models. The model gets nine tools, among
  them `run_command`: the shell shows the exact command, with invisible characters spelled out, and runs it after "Allow", as
  the user, without a terminal, for two minutes at most.
- **An Ollama server of one's own**, by address, with the same tools and the same questions.
- **The small built-in model** (see above), which has no tools at all.

What keeps it in bounds:

- Nothing is sent anywhere unless the user picks a back end and asks something.
- **Every tool call a model asks for is shown first** with what it would do and what it would share, and runs only
  after "Allow". That includes read-only ones: reading a file means sending its text to the model. A declined call
  is final for that request. The screen is captured only after such a yes.
- File tools stay inside the user's home folder, refuse hidden files and folders (keys, configuration), follow
  symbolic links before deciding, read text only, and never replace an existing file.
- Tool arguments are checked against each tool's schema; a truncated or malformed call is not run.
- The conversation is kept in `~/.local/state/ashref/assistant.json`, readable by the user only; "New conversation"
  erases it, and "Remember the conversation" can be switched off.

## Icons, drives and radios

- **Icons**: `Ashref-apps` holds the standard icons of the applications, folders and the Trash; `Ashref-apps-NAME` are the same on top of
  a template's own set, so whatever the standard set does not have, the logo above all, comes from the template. `tools/appicons.py` draws
  them, `tools/icon_sizes.py` adds the usual sizes as finished pictures while the package is built (an SVG with shadows takes 25 ms to
  open, a picture under 1 ms). Icons chosen for single applications become a small theme in the home folder (`ashref.core.iconset`).
- **Drives**: `ashref.shell.drives` listens to GVfs, mounts what is plugged in, announces it, and withdraws the message when it is gone.
- **Radios**: `ashref.core.radios` keeps what a switch was asked for until the adapter has followed, for up to twelve seconds.
- **Straight edges**: GTK's shader draws a shadow in slices whose seams show as thin lines on some graphics drivers.
  `ashref.core.shaders` hands GTK a corrected copy of that one program, and only if it recognises the original.

## Data

| What | Where |
|---|---|
| Desktop settings | `~/.config/ashref/settings.json` (typed, validated, written atomically, previous version kept as `.bak`) |
| Compositor configuration | `~/.config/ashref/wayfire.ini` (generated; edits are overwritten) |
| Notes, calendar, search index | `~/.local/share/ashref/` (SQLite; calendar as a standard `.ics` file) |
| User plugins | `~/.local/share/ashref/plugins/` |
| Clipboard history | `$XDG_RUNTIME_DIR` (memory; gone at logout). What is pinned: `~/.local/share/ashref/clipboard` |
| Snapshots of the system | `/var/lib/ashref-snapshots` (root only) |
| Who used the camera and the microphone | `~/.local/state/ashref/privacy.json` (two weeks, readable by its owner only) |
| Assistant conversation, reminders | `~/.local/state/ashref/` (`assistant.json`, `reminders.json`; mode 0600) |
| Count of wrong passwords | `/var/lib/faillock/` (one small file per account) |
| Backups | dated folders on the drive the user chose (rsync, hard links) |
| Audit log | `/var/log/ashref/audit.log` |

## Performance choices

- The shell is one process; the taskbar, the menu and the overlays are windows of it, not separate programs.
- Privileged and heavy services start on demand and stop when idle (`ashrefd`, PackageKit).
- The indexer is incremental (by modification time), runs at idle priority and has a memory ceiling.
- No GPU: the session detects software rendering, uses the mica material instead of live blur, switches the 3D
  effects off and shortens animations, so the desktop stays responsive in a plain virtual machine.
- The boot option `ashref.safe` ("safe graphics") forces the same reduced mode on a computer that does have a 3D
  driver, and makes applications draw with the processor. The compositor itself still hands finished windows to
  that driver: wlroots 0.18 has no switch to make it draw in software while a hardware driver answers, and Mesa's
  own switches crash it, so this is a reduced mode and not a driver-free one.
- No display driver at all (`/dev/dri` stays empty; Debian's kernel is built without the generic `simpledrm`
  driver, so `nomodeset` leads here): the session and the login screen wait eight seconds for one and then fall
  back to a text console with an explanation (`/usr/lib/ashref/no-display`, `agreety`). A compositor that dies
  before the session is up leads to the same console instead of a restart loop.
- Memory is compressed in RAM (zram) instead of swapping to disk.

Measured figures are in [STATUS.md](STATUS.md).

## Source layout

```
src/ashref/
  core/       logic without windows: settings, search, index, file operations, archives, calculator,
              calendar, notes, backup, plugins, assistant back ends, reminders, security readings, update
              channel, compositor client, validation, theme
  shell/      the desktop shell (top bar, side panel, dock or taskbar, applications menu, control center, notifications, tray,
              assistant, polkit agent, …)
  apps/       one module per application
  settings/   the Settings application and its pages
  greeter/    login screen
  session/    session start-up helpers
  daemon/     ashrefd
data/         style sheets, icons, wallpapers, boot menu theme, boot splash, .desktop files, example plugins
packaging/    what turns the above into three Debian packages
  desktop/    ashref-desktop: programs, systemd units, D-Bus and polkit files, recovery tool
  branding/   ashref-branding: OS identity, boot menu theme and recovery entry
  installer/  ashref-installer: Calamares configuration, own installer steps, live-session setup
              (present on the live medium only; removed from an installed system)
build/        the four build stages
tools/        vm.py (drive a QEMU virtual machine: keys, pointer, screenshots, commands), make_art.py
              (wallpapers and artwork), release.py (sign and check the update repository)
tests/unit/   logic and packaging tests, no VM needed
tests/vm/     desktop.py (the running desktop), medium.py (the image's boot menu), install.py (installation,
              first start, recovery), second_disk.py (installation on a USB drive), security.py (the protections, tried out) and updates.py (the update
              channel, including forged updates)
```

## Build pipeline

Everything runs as an ordinary user inside user namespaces.

| Stage | Does | Time |
|---|---|---|
| `build/00-toolchain.sh` | Fetches the ISO tools from the host's signed package archive into `.work/` | seconds |
| `build/01-base.sh` | Bootstraps Debian with the packages in `build/packages.list` (signatures verified) into `.work/base.tar` | minutes, once |
| `build/02-packages.sh` | Builds the three Ashref OS packages into `out/packages/` | seconds |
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
- **Second drive** (`tests/vm/second_disk.py`): install on a USB drive in a computer whose internal drive holds a
  system, compare the internal drive bit for bit, and start the computer with either and both.
- **Security tests** (`tests/vm/security.py`): read back what is in force, then try what it should stop: reading
  another program's memory, loading a kernel program without privilege, leaving a memory dump, and guessing a
  password at a test account, at the lock screen and at the login screen, including the pause ending by itself.
- **Update tests** (`tests/vm/updates.py`): a throw-away key and a local web server stand in for the publisher; a
  running system joins the channel, announces a new version, installs it from Settings and later through its daily
  job, and refuses changed files, a foreign signature and a missing signature.

What these cover and what they do not is listed in [STATUS.md](STATUS.md).
