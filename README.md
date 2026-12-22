# NEXUS OS

![Python 91.6%](https://img.shields.io/badge/Python-91.6%25-3572A5)
![Shell 5.2%](https://img.shields.io/badge/Shell-5.2%25-89e051)
![CSS 2.8%](https://img.shields.io/badge/CSS-2.8%25-663399)
![Makefile 0.4%](https://img.shields.io/badge/Makefile-0.4%25-427819)

A Linux-based operating system with its own desktop, applications, installer and recovery tools. It boots from an
ISO image as a live system, installs to a disk (BIOS or UEFI, Secure Boot, optional disk encryption) and is then a
normal, updatable system.

It is a real operating system, not a simulation of one in a browser. It is also not written from the kernel up: the
kernel, drivers, package manager and compositor come from Debian 13 "trixie". What NEXUS adds is everything the
person sitting in front of it touches, plus the parts that tie the system together:

| Layer | What it is |
|---|---|
| Kernel, drivers, firmware, package archive | Debian 13 (Linux 6.12), signed packages, security updates |
| Compositor | Wayfire (Wayland), configured entirely by NEXUS |
| Desktop shell | NEXUS: glass top bar and floating dock, launcher and search, quick settings, notifications, clipboard history, desktop widgets, lock and login screens, administrator prompts, assistant |
| Applications | NEXUS: Files, Terminal, Web Browser, Text Editor, Calculator, Calendar, Notes, Image Viewer, Media Player, System Monitor, Store, Archive Manager, Backup, Settings, Welcome |
| System service | NEXUS `nexusd`: firewall, users, updates, repairs and the audit log, each change authorised through polkit |
| Installer, boot, recovery | Calamares with NEXUS configuration and steps; themed boot menu and splash; a recovery mode |
| Updates | Debian's signed security updates daily; new NEXUS versions through a signed channel, announced on the desktop and installed when you say so ([docs/RELEASING.md](docs/RELEASING.md)) |

Version 1.1 redrew the desktop as translucent glass with depth and motion, extended the assistant (commands in
English, French and Arabic, reminders, file and calendar tools, optional web search and screen reading with
Claude), added the signed update channel, and tightened security (a pause after wrong passwords, LUKS2 with
Argon2id, stricter kernel settings, no memory dumps, a live security check in Settings). Version 1.2 tells you when a
new version is out and installs it from Settings.

![The desktop, launcher, assistant, quick settings, security check and lock screen with 3D acceleration](docs/screenshots/overview-3d.jpg)

Taken from the 1.1.0 image in a virtual machine with 3D acceleration. Without it the same desktop uses a tinted
material instead of blur ([more pictures](docs/screenshots/overview-more.jpg)).

## Try it

Download `nexus-os-1.2.0-amd64.iso` (1.14 GB) and `nexus-os-1.2.0-amd64.iso.sha256` from the
[1.2.0 release](https://github.com/achrefdjelid/nexus-os/releases/tag/v1.2.0), or [build the image yourself](#build-it-yourself). Check the download
in the folder that holds both files:

```bash
sha256sum -c nexus-os-1.2.0-amd64.iso.sha256
```

In a virtual machine with 2 CPUs, 3 GB of memory or more and a 16 GB disk or larger. QEMU/KVM is shown because it is
where every test ran; the image is an ordinary BIOS/UEFI ISO, but VirtualBox, VMware and others were not tried.
Run the commands in the folder that holds the image. On a host with less than 8 GB of
memory use `-m 2200`, which is what the tests ran with:

```bash
qemu-img create -f qcow2 nexus.qcow2 24G
```

```bash
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom nexus-os-1.2.0-amd64.iso -drive file=nexus.qcow2,if=virtio -device virtio-vga -boot d
```

That command draws the desktop with the processor, which shows the glass look without live blur. For the blurred
glass, the depth effects and the 3D workspace cube, give the machine 3D acceleration (QEMU with virgl; `make run-gl`
does the same):

```bash
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom nexus-os-1.2.0-amd64.iso -drive file=nexus.qcow2,if=virtio -device virtio-vga-gl -display gtk,gl=on -boot d
```

The live session logs in by itself as **Live user**. Its account is `nexus` and its password is `live` (asked for by
the lock screen, by administrator prompts and after signing out; six wrong tries pause the account for five
minutes). Nothing is written to a disk until you run
**Install NEXUS OS** from the desktop or the Welcome window.

On a real computer, write the image to a USB stick and boot from it: see [docs/INSTALL.md](docs/INSTALL.md), which
also covers encryption, dual-boot limits and how to remove NEXUS OS again.

## Documentation

- [CHANGELOG.md](CHANGELOG.md): what changed in each version
- [docs/INSTALL.md](docs/INSTALL.md): requirements, virtual machines, USB sticks, the installer, uninstalling
- [docs/RECOVERY.md](docs/RECOVERY.md): recovery mode, a desktop that will not start, lost passwords, boot repair, backups
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the system is put together, security model, source layout
- [docs/PLUGINS.md](docs/PLUGINS.md): writing a desktop widget, search provider or quick-settings switch
- [docs/RELEASING.md](docs/RELEASING.md): sharing the image, hosting the update channel, the signing key
- [docs/STATUS.md](docs/STATUS.md): what was tested and how, what was not, and known limits

## Written in

| Language | Share of the code | Used for |
|---|---|---|
| Python (GTK 4) | 91.6% | desktop shell, applications, assistant, system service, installer steps, tests |
| Shell | 5.2% | building the image, start-up, installation, recovery |
| CSS | 2.8% | the glass look of the desktop, applications and installer |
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

NEXUS OS's own code and artwork, which are in this repository, are free software under the
[GNU General Public License, version 3](LICENSE). You may use, study, change and share them; if you distribute a
changed version, you must provide its source code under the same licence. There is no warranty.

The system it is built on is Debian, and the image contains
Debian's packages under their respective licences, among them the Linux kernel, systemd, Wayfire, GTK and libadwaita,
WebKitGTK, GStreamer, PackageKit, Calamares and the Inter and JetBrains Mono typefaces. Those packages are Debian's own
builds, unmodified; their source code is available from Debian (<https://deb.debian.org/debian>, and every past version
at <https://snapshot.debian.org>). The file `live/filesystem.packages` in the image lists each package with its version.

NEXUS OS is not affiliated with or endorsed by the Debian project.
