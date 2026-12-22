# Changelog

The newest version comes first. What was tested, and what was not, is in [docs/STATUS.md](docs/STATUS.md).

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
