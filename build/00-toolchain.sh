#!/usr/bin/env bash
# Stage 0: fetch the ISO tools from the host's own signed apt archive into .work/toolchain. No root needed.
source "$(dirname "$0")/lib.sh"
mkdir -p "$WORK/debs" "$TC"; cd "$WORK/debs"
apt-get download mmdebstrap xorriso libisoburn1t64 libburn4t64 libisofs6t64 mtools debian-archive-keyring
for d in *.deb; do dpkg-deb -x "$d" "$TC"; done
for t in unshare newuidmap mksquashfs qemu-system-x86_64 qemu-img; do
  command -v "$t" >/dev/null || die "host tool '$t' is missing (packages: uidmap squashfs-tools qemu-system-x86 qemu-utils)"
done
log "toolchain ready"
