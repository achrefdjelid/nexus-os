# Build it yourself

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
