# Recovery

What to do when Ashref OS does not start or behave as it should, from the mildest problem to the worst.

## The desktop looks broken or will not appear after login

The desktop shell is restarted automatically when it crashes. If it crashes repeatedly, your desktop settings are
set aside (`~/.config/ashref/settings.json.broken`) and it starts once more with defaults; if that fails too, you
are returned to the login screen.

To reset the desktop yourself: Settings > Updates > *Reset desktop settings*, or from a terminal
`mv ~/.config/ashref ~/.config/ashref.old` and sign in again. Your files are not involved.

A text console is available with Ctrl+Alt+F2; Ctrl+Alt+F7 returns to the desktop.

## A black, garbled or frozen screen instead of the desktop

Restart and pick **Ashref OS (safe graphics)** in the boot menu (the fourth row on an installed system, the second
on the USB stick). It starts the same system with three changes: desktop effects are off, applications draw with
the processor instead of the graphics card's 3D driver, and acceleration of the open NVIDIA driver is switched off.
Nothing is stored; the next normal start is a normal start again.

What safe graphics cannot do is replace the display driver. The desktop draws through the kernel's driver for the
graphics card, and this kernel has no generic stand-in for it. When no such driver is active (an unsupported card,
or the kernel option `nomodeset`), Ashref OS does not leave you with a black screen:

- at login it asks for your name and password in text mode;
- after login it explains the situation on a text console and gives you a shell there. `nmtui` sets up the
  network, `sudo ashref-recovery` opens the repair tool, `exit` signs out.

The same text explanation appears if the program that draws the desktop stops the moment it starts;
`journalctl -b -t wayfire` then shows what it reported.

## The lock screen is gone but the screen stays covered

If the lock screen program dies, the desktop is not revealed: the screen stays covered and takes no input, and the
lock screen is started again within a couple of seconds. Should it keep failing, switch to a text console
(Ctrl+Alt+F2), log in and run `ashref-lock`. As a last resort `loginctl terminate-user "$USER"` ends the session;
unsaved work is lost.

## Recovery mode

Pick **Ashref OS recovery** in the boot menu (the third row). The menu is shown for three seconds at every start;
pressing an arrow key stops the countdown.

Recovery mode starts only the base system and a text tool. It first asks for the name and password of an
administrator account, so the boot menu is not a way around the login password. The tool offers:

| Item | What it does |
|---|---|
| Repair packages | Finishes interrupted installs and fixes broken dependencies (`dpkg --configure -a`, `apt --fix-broken`) |
| Reset desktop settings | Moves one user's `~/.config/ashref` aside (a dated copy is kept) |
| Set a password | Sets a new password for a user |
| Restore the login screen | Reconfigures and restarts the login manager |
| Rebuild boot files | Regenerates the start-up image and the boot menu |
| Disks | Shows drives, free space and file systems |
| Logs | Shows errors from the current and the previous start |
| Root shell | For everything else |
| Restart | Restarts into the normal system |

On an encrypted computer, recovery mode asks for the drive's passphrase first, like a normal start.

## "Too many wrong passwords"

After six wrong passwords within fifteen minutes an account refuses every sign-in for five minutes, the right
password included. This covers the login screen, the lock screen, administrator prompts, `sudo` and the question
recovery mode asks. The login screen says how long is left; the count survives a restart.

- **Wait five minutes**, then type the right password. Trying during the pause does not make it longer.
- **Another administrator** can release the account at once, in a terminal:

  ```
  sudo faillock --conf /etc/security/ashref-faillock.conf --user yourname --reset
  ```

  The same command without `--reset` lists the recorded attempts with their times. Setting a new password for the
  account in Settings > Users or in recovery mode ends the pause too.
- The numbers are in `/etc/security/ashref-faillock.conf`.

## A forgotten password

- **Another administrator exists**: they change it in Settings > Users, or in recovery mode.
- **You are the only administrator**: recovery mode cannot be entered without a password. Start the computer from
  the Ashref OS USB stick, open a terminal and run the following, with your system partition in place of `sdXN`
  (`lsblk` lists them; on an encrypted drive first `sudo cryptsetup open /dev/sdXN ashref` and use
  `/dev/mapper/ashref`):

  ```
  sudo mount /dev/sdXN /mnt
  sudo chroot /mnt passwd yourname
  sudo umount /mnt
  ```

  This works because anyone holding an unencrypted computer can read its disk. Encryption is what prevents it.
- **The drive's encryption passphrase** cannot be reset or recovered by anyone. Keep it somewhere safe, and keep
  backups.

## The computer does not reach the boot menu

Start from the USB stick and reinstall the boot loader (UEFI example; `sdX2` is `/boot`, `sdX1` the EFI partition,
`sdX3` the system):

```
sudo mount /dev/sdX3 /mnt && sudo mount /dev/sdX2 /mnt/boot && sudo mount /dev/sdX1 /mnt/boot/efi
for d in dev proc sys run; do sudo mount --rbind /$d /mnt/$d; done
sudo chroot /mnt /usr/lib/ashref/refresh-bootloader
```

On a BIOS computer skip the EFI partition. The last command reinstalls GRUB the way the installer set it up
(recorded in `/etc/ashref/bootloader.conf`) and rebuilds the menu.

## Updates went wrong

- Interrupted update: Settings > Updates > *Repair packages*, or the same item in recovery mode.
- A new kernel does not start: the boot menu keeps the previous kernel under *Advanced options*.
- Automatic security updates can be switched off in Settings > Updates.

## Going back to a snapshot

If the system misbehaves since an update or a change of settings, go back to the snapshot that was made before it:

- The desktop works: Settings, System, Snapshots, **Go back…**. The computer does it at its next start.
- It does not: choose "Ashref OS recovery" in the boot menu, then "Go back to a snapshot of the system".

Programs and system settings become those of that day; files in your home folder stay as they are. A snapshot of the state before is made
first, so you can return. If the power fails meanwhile, the computer tries again at the next start. In a terminal: `sudo ashref-snapshot
list` and `sudo ashref-snapshot restore ID`.

If the computer can't start at all, start the installation medium, open a terminal, find the partitions with `lsblk -f` and mount the
system and its `/boot` before going back:

```bash
sudo mount /dev/ROOT /mnt && sudo mount /dev/BOOT /mnt/boot && sudo ashref-snapshot --root /mnt list
```

```bash
sudo ashref-snapshot --root /mnt restore ID
```

## Backups and restoring files

The **Backup** app keeps dated snapshots of your home folder on another drive. Each snapshot is a complete,
ordinary folder (unchanged files share their storage with the previous snapshot), so a single file can be copied
back with any file manager on any Linux system, with or without Ashref OS. In the app, *Restore* on a snapshot
offers two ways: *To a new folder* copies the files next to your current ones and replaces nothing; *Over my home
folder* puts every file back in its place and keeps files that differ under their name with `.before-restore`
added.

Backups can run by themselves once a day when their drive is connected. A backup that is interrupted leaves the
previous snapshots intact and is not counted.

## Logs worth knowing

| What | Where |
|---|---|
| Everything since start | `journalctl -b` (add `-p err` for errors only) |
| The desktop shell | `journalctl --user -u ashref-shell` |
| Administrative changes made through Settings | Settings > Security > *Recent entries*, or `/var/log/ashref/audit.log` |
| The installation | `/var/log/ashref/install.log` |

## Starting over

Reinstalling from the USB stick with *Erase disk* gives a clean system. Copy your home folder to another drive
first, or restore it from a Backup snapshot afterwards. Removing Ashref OS altogether is described in
[INSTALL.md](INSTALL.md#6-removing-ashref-os).
