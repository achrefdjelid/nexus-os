# Changelog

The newest version comes first. What was tested, and what was not, is in [docs/STATUS.md](docs/STATUS.md).

## 1.2.0 (22 December 2026)

The desktop now tells you when a new version of NEXUS OS is out, shows what it brings, and installs it when you say so.

### Updates
- A new version is announced with a notification, a button in the top bar and an entry in the system menu.
- Settings > Updates and recovery shows the new version and what it brings, with Install, the progress, and a reminder to
  sign out or restart afterwards. "Check now" asks the update channel at once.
- The desktop asks the channel every hour, and a few seconds after the computer comes online. Until now this happened once
  a day.
- New versions wait for you. 1.1.0 installed them in the background without asking; the switch "Install new versions
  automatically" brings that back. Debian's security updates are still installed daily.
- Started from a USB stick or disc, NEXUS OS also says when a newer version exists. It cannot install it there, because
  the live system forgets everything when it is switched off.
- If an installation fails, the reason is shown and you can try again.

### Fixed
- "Repair packages" ran with overly strict file permissions, which could have left repaired files unreadable to programs.

## 1.1.0 (22 December 2026)

A new look, updates that reach installed computers by themselves, a more capable assistant and stronger security.

### Design
- The whole desktop is redrawn as translucent glass: a top bar and a floating dock that magnifies under the pointer, new
  launcher, quick settings, notifications, widgets, login and lock screens, boot menu, icons and wallpapers.
- With 3D acceleration: live blur behind the glass, depth, elastic windows, a workspace cube and a rotating window
  switcher. Without it, a lighter tinted material that needs no graphics card.

### Updates
- NEXUS OS's own packages now come through a signed update channel. The system checks it daily, verifies the signature,
  installs the new version and shows a notification. Changed or wrongly signed packages are refused, and the channel
  cannot replace Debian's packages.
- `tools/release.py` creates the signing key and writes, signs and verifies the repository.

### Assistant
- Offline commands in English, French and Arabic, with 25 tools: reminders, files, notes, calendar, settings, system and
  security status, Store search. Conversations are remembered.
- With Claude (your own API key): optional web search and reading the screen. Every action asks first.

### Security
- Six wrong passwords pause an account for five minutes at the login screen, the lock screen and administrator prompts.
- Disk encryption uses LUKS2 with Argon2id.
- 32 kernel settings are enforced; a program cannot read another program's memory; crashes leave no memory dump.
- Settings > Security shows the state read from the running system.
- The installer stops a manual partition layout that could not start.

### Coming from 1.0.0
1.0.0 has no update channel, so it does not find this version by itself. Download `nexus-branding_1.1.0.deb` and
`nexus-desktop_1.1.0.deb` from the 1.1.0 release and install them once; from then on updates arrive automatically:

```bash
sudo apt install ./nexus-branding_1.1.0.deb ./nexus-desktop_1.1.0.deb
```

## 1.0.0 (22 December 2026)

The first version: an installable desktop operating system on Debian 13.

- **Desktop**: panel, launcher with search, windows with snapping, four workspaces, notifications, quick settings,
  clipboard history, desktop widgets, light and dark themes, keyboard shortcuts, accessibility settings.
- **Fifteen applications**: Files, Terminal, Web Browser, Text Editor, Calculator, Calendar, Notes, Image Viewer, Media
  Player, System Monitor, Store, Archive Manager, Backup, Settings, Welcome.
- **Installer** for BIOS and UEFI, with Secure Boot and optional disk encryption.
- **Security**: firewall on by default, AppArmor, administrator prompts, an audit log, automatic Debian security updates.
- **Assistant** that works offline, or with Claude or Ollama when set up.
- **Recovery**: a recovery mode, safe graphics, memory-resident start and a medium check.

This repository was created after 1.0.0 was built, so the 1.0.0 commit was put back together afterwards: the system's
files come from the 1.0.0 image, the build and test scripts from the record of their changes. Packages built from that
commit contain the same files as the ones in the image.
