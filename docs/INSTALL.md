# Installing NEXUS OS

## What you need

| | Minimum | Comfortable |
|---|---|---|
| Processor | 64-bit x86 (Intel or AMD), 2 cores | 4 cores |
| Memory | 2 GB | 4 GB or more |
| Disk | 12 GB | 32 GB or more |
| Graphics | anything Linux can show a picture on | Intel, AMD or another GPU with an open driver |
| Firmware | BIOS or UEFI; Secure Boot may stay on | |

Without a usable GPU the desktop draws with the processor. It notices this by itself, switches blur and animations
off and stays usable; Settings > Appearance > Effects says which mode is active.

Not supported: 32-bit and ARM computers. NVIDIA cards run on the open `nouveau` driver; the proprietary driver is not
included.

## 1. Try it without installing

Booting the image starts a live system that runs from memory and logs in as **Live user** (account `nexus`,
password `live`). Everything in the menu works. Changes are lost at shutdown, and no disk is touched.

The boot menu has three more entries:

- *NEXUS OS (safe graphics)*: for a garbled or frozen desktop. Desktop effects stay off, applications draw with
  the processor instead of the graphics card, and acceleration of the open NVIDIA driver is switched off. The
  display driver itself stays in use, because the desktop cannot draw without one.
- *Load NEXUS OS into memory*: the stick can be removed afterwards. Needs 4 GB of memory.
- *Check this medium for errors*: verifies every file on the stick against its checksum. An intact stick restarts
  the computer; a damaged one stops with a message and does not start the system.

If the kernel has no display driver at all for the computer's graphics card, there is nothing the desktop can draw
on. NEXUS OS then says so on a text console and leaves a working shell there instead of a black screen; see
[RECOVERY.md](RECOVERY.md#a-black-garbled-or-frozen-screen-instead-of-the-desktop).

## 2. A virtual machine

Give the machine 2 CPUs, 3 GB of memory and a 16 GB disk or larger, and attach the ISO as its CD/DVD drive. All
testing was done in QEMU with KVM; see [STATUS.md](STATUS.md).

QEMU with KVM, BIOS:

```bash
qemu-img create -f qcow2 nexus.qcow2 24G
```

```bash
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom nexus-os-1.1.0-amd64.iso -drive file=nexus.qcow2,if=virtio -device virtio-vga -boot d
```

Run both in the folder that holds the image. `-machine q35 -cpu host` is what the tests used; on a host with less
than 8 GB of memory use `-m 2200`.

UEFI: add `-bios /usr/share/ovmf/OVMF.fd` (the path differs between distributions).

**The look depends on 3D acceleration.** With the command above the desktop is drawn by the processor: the glass
surfaces are tinted instead of blurred, animations are short, and the 3D effects (wobbly windows, the workspace
cube, the rotating window switcher) are off. To see all of it, give the machine 3D acceleration by replacing
`-device virtio-vga` with `-device virtio-vga-gl -display gtk,gl=on`. A real computer with a working graphics driver
gets the full look by itself.

Other hypervisors were **not tested**. The image is a standard hybrid BIOS/UEFI ISO and the kernel carries the
VirtualBox, VMware and Hyper-V display and disk drivers, so they are expected to work: in VirtualBox choose type
*Linux / Debian (64-bit)* and graphics controller *VMSVGA*. If the desktop does not appear, use the boot menu's
*safe graphics* entry.

After installing, remove the ISO from the virtual drive (or start with `-boot c`) so the machine starts from its disk.

## 3. A real computer

**Back up first.** The installer's automatic mode erases the whole disk you pick.

1. Check the download: `sha256sum -c nexus-os-1.1.0-amd64.iso.sha256`
2. Write it to a USB stick of 2 GB or more. Everything on the stick is replaced.
   - Linux or macOS: find the stick's device name (`lsblk` on Linux, `diskutil list` on macOS), then
     `sudo dd if=nexus-os-1.1.0-amd64.iso of=/dev/sdX bs=4M conv=fsync status=progress` with the stick's name in
     place of `sdX`. A wrong name destroys that disk instead, so read it twice.
   - Windows: Rufus (choose *DD image* mode when asked) or balenaEtcher.
3. Start the computer from the stick. The key for the boot menu is usually F12, F9, Esc or F2, shown briefly at
   power-on. Secure Boot does not need to be switched off: the image starts through Debian's signed boot loader.

## 4. The installer

Start **Install NEXUS OS** from the desktop. It needs no internet connection.

1. **Welcome**: language. It does not continue with less than 10 GB of disk space or 1.5 GB of memory.
2. **Location**: region and time zone.
3. **Keyboard**: layout, with a field to try it. The choice applies to the running session at once.
4. **Partitions**
   - *Erase disk* uses the whole disk: an EFI partition on UEFI computers, a 1 GB `/boot` and the rest for the system.
   - *Encrypt system* (with *Erase disk*) encrypts everything except `/boot` (LUKS2; the passphrase is stretched
     with Argon2id, which makes every guess expensive). You are asked for the passphrase on the boot splash at every
     start. There is no way around a forgotten passphrase.
   - *Manual partitioning* lets you choose partitions yourself. The file system is ext4. Give the system 12 GB or
     more; on UEFI also an EFI system partition (FAT32, 300 MB, flag `boot`) mounted at `/boot/efi`. If you encrypt
     the system partition yourself, also make an **unencrypted** ext4 partition of 1 GiB mounted at `/boot`: the
     boot loader cannot open the encrypted one. The installer stops right after partitioning, before copying
     anything, when that partition is missing, and says so.
   - Swap: memory is compressed in RAM (zram), so no swap partition is made unless you ask for a small one.
5. **Users**: your name, a login name, the computer's name and a password. This account can administer the computer.
   The `root` account has no password and cannot log in. *Log in automatically* skips the login screen at start-up
   only; it can be changed later in Settings > Users.
6. **Summary**, then **Install**. Nothing is written before you confirm. Copying takes one to five minutes.
7. **Restart**, and remove the stick when the screen goes dark.

The installed system has no live account and no installer. The installer's log is kept in
`/var/log/nexus/install.log` (readable by root).

### Next to another operating system

The installer does not shrink or move existing partitions. To keep another system, make free space with that
system's own tools first, then use *Manual partitioning* to create the NEXUS partitions in that space and leave the
others alone. The boot menu is built with `os-prober` switched on, which normally adds other systems it finds; if
yours is missing, pick it from the firmware's boot menu or run `sudo update-grub` once it is mounted. Installing
next to another system was not tested; see [STATUS.md](STATUS.md).

## 5. After installing

- **Updates**: Settings > Updates, or the Store's Updates page. Security updates install by themselves unless you
  switch that off.
- **Software**: the Store installs from Debian's signed archive.
- **Drivers**: the image carries the open drivers and the firmware Debian may distribute (Intel, AMD, Realtek,
  Atheros, Broadcom and MediaTek network and Bluetooth chips, sound firmware, processor microcode). Hardware that needs something else shows up as
  missing in Settings > About or in `sudo dmesg | grep -i firmware`.
- **Backups**: the Backup app keeps dated copies of your home folder on another drive.

## 6. Removing NEXUS OS

NEXUS OS does not change other disks or the firmware beyond its own boot entry, so removing it means reusing its
disk and deleting that entry.

- **In a virtual machine**: delete the machine or its disk file.
- **The whole disk was NEXUS OS**: install another system over it, or wipe it from any live system with
  `sudo wipefs -a /dev/sdX` (this destroys everything on that disk).
- **It shares a disk with another system**: from the other system, delete the NEXUS partitions (the ext4 `/boot`
  and system partitions; on an encrypted install the system partition shows as "LUKS") and grow or reuse the space.
  Leave the EFI system partition in place when the other system uses it too; you may delete the folder
  `EFI/debian` on it, which holds the NEXUS boot loader.
- **The firmware's boot entry** (UEFI): from Linux, `sudo efibootmgr` lists the entries and
  `sudo efibootmgr -b 0003 -B` deletes entry `0003`; use the number shown next to "NEXUS OS". From Windows,
  `bcdedit /enum firmware` and `bcdedit /delete {identifier}`. Most firmware setup screens can delete it too.
- **A BIOS computer that no longer starts the other system** after NEXUS was removed needs that system's boot
  loader written back (Windows: start its installation medium, *Repair*, then `bootrec /fixmbr`).

Your files are in `/home/<name>`. Copy what you need to another drive before removing anything; the Backup app's
snapshots are ordinary folders that any system can read.
