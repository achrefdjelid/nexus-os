# Ashref OS

![Python 92.8%](https://img.shields.io/badge/Python-92.8%25-3572A5)
![Shell 4.3%](https://img.shields.io/badge/Shell-4.3%25-89e051)
![CSS 2.7%](https://img.shields.io/badge/CSS-2.7%25-663399)
![Makefile 0.3%](https://img.shields.io/badge/Makefile-0.3%25-427819)

**[Website, film and download](https://achrefdjelid.github.io/ashref-os)**

Powered by Achref

An operating system with its own desktop, applications, installer and recovery tools. Try it from a USB stick without
changing anything on your computer, and install it when you like it.

| Layer | What it is |
|---|---|
| Desktop shell | Ashref OS: a top bar, side panel and dock (or one taskbar on any edge), applications menu and search, control center, notifications with a focus mode, clipboard history, desktop widgets, lock and login screens, administrator prompts, assistant |
| Applications | Ashref OS: System Hub, Workspace, Files, Terminal, Web Browser, Text Editor, Calculator, Calendar, Clock, Notes, Reader, Screenshot, Image Viewer, Media Player, System Monitor, Store, Archive Manager, Backup, Vault, Weather, Quick Share, Screen Recorder, Voice Memos, Settings, Welcome. The Brave browser is included and opens web pages |
| Installer, boot, recovery | Calamares with Ashref OS configuration and steps; themed boot menu and splash; a recovery mode |
| Privacy and safety | Per-application limits for camera, microphone, files and internet, enforced by a container; snapshots of the system before every update |
| Updates | Signed updates, announced on the desktop and installed when you say so |

![Workspace in Atelier, the browser in Aurora, a study space in Onyx and the browser in Ember by night](docs/screenshots/overview.jpg)

![The clipboard's history, what applications may reach, the Store, and notifications with a focus](docs/screenshots/new-4.3.jpg)

![The new installer, Security Center, the overview of all workspaces, and the menu of the template Haven](docs/screenshots/new-4.7.jpg)

![The boot menu, the start screen, icons for source code, and the programs offered for a C file](docs/screenshots/new-4.6.1.jpg)

![Liquid Glass by day, the password vault, Quick Share with a phone, and Voice Memos](docs/screenshots/new-4.5.jpg)

![The new icons in Atelier and in Onyx, the apps menu, and the Store](docs/screenshots/new-4.4.jpg)

![The offline assistant asking before it runs a command, developer tools, the first questions, and the phone link](docs/screenshots/new-4.3.1.jpg)

**Eleven templates**, each with its own icons, menus, windows and arrangement, by night and by day: Settings, Personal, Templates.

![The templates by night and by day](docs/screenshots/templates.jpg)

[More pictures](docs/screenshots/overview-more.jpg)

## Try it

Download `ashref-os-4.7.5-amd64.iso` (1.4 GB) and `ashref-os-4.7.5-amd64.iso.sha256` from the
[4.7.5 release](https://github.com/achrefdjelid/ashref-os/releases/tag/v4.7.5), or [build the image yourself](docs/BUILDING.md). Check the download
in the folder that holds both files:

```bash
sha256sum -c ashref-os-4.7.5-amd64.iso.sha256
```

In a virtual machine: 2 processors, 4 GB of memory, a 32 GB disk; in VirtualBox pick *safe graphics* in the boot menu.

The live session logs in by itself as **Live user**. Its account is `ashref` and its password is `live` (asked for by
the lock screen, by administrator prompts and after signing out; six wrong tries pause the account for five
minutes). Nothing is written to a disk until you run
**Install Ashref OS** from the desktop or the Welcome window.

On a real computer, write the image to a USB stick and boot from it: see [docs/INSTALL.md](docs/INSTALL.md), which
also covers encryption, dual-boot limits and how to remove Ashref OS again.

## Documentation

- [CHANGELOG.md](CHANGELOG.md): what changed in each version
- [docs/INSTALL.md](docs/INSTALL.md): requirements, virtual machines, USB sticks, the installer, uninstalling
- [docs/RECOVERY.md](docs/RECOVERY.md): recovery mode, a desktop that will not start, lost passwords, boot repair, backups
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the system is put together, security model, source layout
- [docs/BUILDING.md](docs/BUILDING.md): building the image from the source
- [docs/PLUGINS.md](docs/PLUGINS.md): writing a desktop widget, search provider or quick-settings switch
- [docs/RELEASING.md](docs/RELEASING.md): sharing the image, hosting the update channel, the signing key
- [docs/STATUS.md](docs/STATUS.md): what was tested, what was not, and known limits

## Licence

Copyright (C) 2026 Achref (achrefdjelid). Free software under the [GNU General Public License, version 3](LICENSE).
The licences of everything inside are in [docs/LICENCES.md](docs/LICENCES.md).
