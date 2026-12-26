# Ashref OS

![Python 92.8%](https://img.shields.io/badge/Python-92.8%25-3572A5)
![Shell 4.3%](https://img.shields.io/badge/Shell-4.3%25-89e051)
![CSS 2.7%](https://img.shields.io/badge/CSS-2.7%25-663399)
![Makefile 0.3%](https://img.shields.io/badge/Makefile-0.3%25-427819)

**[Website, film and download](https://achrefdjelid.github.io/ashref-os)**

A Linux-based operating system with its own desktop, applications, installer and recovery tools. It boots from an
ISO image as a live system, installs to a disk (BIOS or UEFI, Secure Boot, optional disk encryption) and is then a
normal, updatable system.

It is a real operating system, not a simulation of one in a browser. It is also not written from the kernel up: the
kernel, drivers, package manager and compositor come from Debian 13 "trixie". What Ashref OS adds is everything the
person sitting in front of it touches, plus the parts that tie the system together:

| Layer | What it is |
|---|---|
| Kernel, drivers, firmware, package archive | Debian 13 (Linux 6.12), signed packages, security updates |
| Compositor | Wayfire (Wayland), configured entirely by Ashref OS |
| Desktop shell | Ashref OS: a top bar, side panel and dock (or one taskbar on any edge), applications menu and search, control center, notifications with a focus mode, clipboard history, desktop widgets, lock and login screens, administrator prompts, assistant |
| Applications | Ashref OS: System Hub, Workspace, Files, Terminal, Web Browser, Text Editor, Calculator, Calendar, Clock, Notes, Reader, Screenshot, Image Viewer, Media Player, System Monitor, Store, Archive Manager, Backup, Vault, Weather, Quick Share, Screen Recorder, Voice Memos, Settings, Welcome. The Brave browser is included and opens web pages |
| System service | Ashref OS `ashrefd`: firewall, users, updates, repairs and the audit log, each change authorised through polkit |
| Installer, boot, recovery | Calamares with Ashref OS configuration and steps; themed boot menu and splash; a recovery mode |
| Privacy and safety | Per-application limits for camera, microphone, files and internet, enforced by a container; snapshots of the system before every update |
| Updates | Debian's signed security updates daily; new Ashref OS versions through a signed channel, announced on the desktop and installed when you say so ([docs/RELEASING.md](docs/RELEASING.md)) |

Version 2.0 gave the system its own logo and look, a taskbar and
applications menu in place of the bar and the dock, a Store with pictures, Brave, new applications, an arrangement for several
displays, and an AI that answers questions on the computer itself. Version 3.0 redesigned all of it, version 3.1 added seven more designs, version 4.0 made each of them a system of its own, with other icons, menus and windows, version 4.1 added five more, and version 4.2 brought workspaces for work and study and a new browser, kept the ten best designs, and version 4.3 added control over what applications may reach, snapshots of the system, a clipboard with a memory, a focus mode and many more applications; 4.3.1 added an optional offline assistant (Ollama), NVIDIA's driver with one press, a developer pack and a link to the phone. With 4.4 the name Ashref OS is used everywhere: the project's address, the packages, the commands
and the image. A computer on 4.4.0 or newer goes on with its normal updates; one on 4.3.1 or earlier needs a new installation, because its update address closed with the old name.

![Workspace in Atelier, the browser in Aurora, a study space in Onyx and the browser in Ember by night](docs/screenshots/overview.jpg)

![The clipboard's history, what applications may reach, the Store, and notifications with a focus](docs/screenshots/new-4.3.jpg)

New in 4.3: everything you copied (Super + V), what each application may reach, VS Code and many others in the Store, and a focus mode.

![The new installer, Security Center, the overview of all workspaces, and the menu of the template Haven](docs/screenshots/new-4.7.jpg)

New in 4.7: a Security Center that reads the real state of the system, a calmer battery, clean shadows in every template, sorted Settings, a terminal you can dress, and a Reader that scrolls heavy documents.

![The boot menu, the start screen, icons for source code, and the programs offered for a C file](docs/screenshots/new-4.6.1.jpg)

New in 4.6.1: the programs you choose open your files, everything has a readable size on a small laptop, the PDF reader can present, the start has a new face, and the installer offers packs for developers and designers.

New in 4.6: lighter and smoother everywhere, larger Settings, a screen recorder with a choice of speed and quality, and the weather of the place you are at.

![Liquid Glass by day, the password vault, Quick Share with a phone, and Voice Memos](docs/screenshots/new-4.5.jpg)

New in 4.5: a template of real liquid glass, a password vault, the weather, files to and from the phone, screen recording and voice memos.

![The new icons in Atelier and in Onyx, the apps menu, and the Store](docs/screenshots/new-4.4.jpg)

New in 4.4: one set of icons for every template, which you can change as a whole or one by one, USB sticks that announce themselves and open, Wi-Fi and Bluetooth pages that search by themselves, and calmer movements. [Everything that changed](CHANGELOG.md).

![The offline assistant asking before it runs a command, developer tools, the first questions, and the phone link](docs/screenshots/new-4.3.1.jpg)

New in 4.3.1: an optional assistant that works without internet and never runs a command without your yes, developer tools with one press, a short tour, and a link to the phone. [Everything that changed](CHANGELOG.md).

**Eleven templates**, each with its own icons, menus, windows and arrangement, by night and by day: Settings, Personal, Templates.

![The templates by night and by day](docs/screenshots/templates.jpg)

Taken in a virtual machine ([more pictures](docs/screenshots/overview-more.jpg)).

## Try it

Download `ashref-os-4.7.2-amd64.iso` (1.6 GB) and `ashref-os-4.7.2-amd64.iso.sha256` from the
[4.7.2 release](https://github.com/achrefdjelid/ashref-os/releases/tag/v4.7.2), or [build the image yourself](#build-it-yourself). Check the download
in the folder that holds both files:

```bash
sha256sum -c ashref-os-4.7.2-amd64.iso.sha256
```

In a virtual machine with 2 CPUs, 3 GB of memory or more and a 16 GB disk or larger. QEMU/KVM is shown because it is
where every test ran; the image is an ordinary BIOS/UEFI ISO, VirtualBox needs the *safe graphics* entry of the boot menu, VMware and others were not tried.
Run the commands in the folder that holds the image. On a host with less than 8 GB of
memory use `-m 2200`, which is what the tests ran with:

```bash
qemu-img create -f qcow2 ashref.qcow2 24G
```

```bash
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom ashref-os-4.7.2-amd64.iso -drive file=ashref.qcow2,if=virtio -device virtio-vga -boot d
```

That command draws the desktop with the processor, without live blur and with short, light motion. For the blurred
surfaces and the 3D workspace cube, give the machine 3D acceleration (QEMU with virgl; `make run-gl`
does the same):

```bash
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom ashref-os-4.7.2-amd64.iso -drive file=ashref.qcow2,if=virtio -device virtio-vga-gl -display gtk,gl=on -boot d
```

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
- [docs/PLUGINS.md](docs/PLUGINS.md): writing a desktop widget, search provider or quick-settings switch
- [docs/RELEASING.md](docs/RELEASING.md): sharing the image, hosting the update channel, the signing key
- [docs/security](docs/security/): the audit, the threat model, what was hardened, and what to do when something is wrong
- [docs/STATUS.md](docs/STATUS.md): what was tested and how, what was not, and known limits

## Written in

| Language | Share of the code | Used for |
|---|---|---|
| Python (GTK 4) | 91.6% | desktop shell, applications, assistant, system service, installer steps, tests |
| Shell | 5.2% | building the image, start-up, installation, recovery |
| CSS | 2.8% | the look of the desktop, applications and installer |
| Makefile | 0.4% | build and test commands |

Counted by file size for version 1.1.0.

## Build it yourself

Needs an x86-64 Linux host with `unshare`, `newuidmap`, `mksquashfs`, `grub-mkfont`, QEMU and Python 3 with Pillow
(Debian/Ubuntu packages `uidmap squashfs-tools grub-common qemu-system-x86 qemu-utils python3-pil`). No root access is
used: the system is assembled inside user namespaces. The first build downloads about 1 GB of Debian packages.

```bash
make iso
```

```bash
make test
```

`make iso` runs the four stages in `build/` and leaves the image in `out/`. `make test` runs the unit tests, then the
desktop tests and an installation test in a virtual machine (about ten minutes; needs KVM). `make help` lists the
other targets.

## Licence and credits

Copyright (C) 2026 achrefdjelid.

Ashref OS's own code and artwork, which are in this repository, are free software under the
[GNU General Public License, version 3](LICENSE). You may use, study, change and share them; if you distribute a
changed version, you must provide its source code under the same licence. There is no warranty.

The system it is built on is Debian, and the image contains
Debian's packages under their respective licences, among them the Linux kernel, systemd, Wayfire, GTK and libadwaita,
WebKitGTK, GStreamer, PackageKit, Calamares and the Quicksand, Vazirmatn and JetBrains Mono typefaces. Those packages are Debian's own
builds, unmodified; their source code is available from Debian (<https://deb.debian.org/debian>, and every past version
at <https://snapshot.debian.org>). The file `live/filesystem.packages` in the image lists each package with its version.

Quick Share's page encrypts with [TweetNaCl.js](https://github.com/dchest/tweetnacl-js) (public domain), taken unchanged from Debian; its file is in `data/share`.

The icons of source files show the logos of the programming languages, which belong to their projects. Twenty-one of them are
taken from the [Papirus icon theme](https://github.com/PapirusDevelopmentTeam/papirus-icon-theme) (GPL-3.0), listed in
`tools/logos.json`; the others were drawn for Ashref OS.

Two parts do not come from Debian. **Brave** (`brave-browser`, `brave-keyring`) is Brave Software's own build, unmodified, from
its signed repository, which also updates it; its source is at <https://github.com/brave/brave-browser>. **llama.cpp** (MIT
licence, <https://github.com/ggml-org/llama.cpp>) runs the assistant's language model. The models, Qwen3.5 2B and 4B
(Apache 2.0), are not in the image: they are downloaded when you ask for it. The names, descriptions, icons and pictures of
applications in the Store come from the AppStream data of Debian and Flathub and belong to the projects they show.

Ashref OS is not affiliated with or endorsed by the Debian project, Brave Software or the authors of the language models.
Program names and logos belong to their owners.
