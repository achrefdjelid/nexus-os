#!/usr/bin/env bash
# Stage 3: base + Ashref OS packages -> squashfs -> hybrid ISO (BIOS and UEFI, Secure Boot capable). FAST=1 trades size for speed.
source "$(dirname "$0")/lib.sh"
[ -f "$WORK/base.tar" ] || die "run build/01-base.sh first"
compgen -G "$OUT/packages/ashref-desktop_*.deb" >/dev/null || die "run build/02-packages.sh first"
if [ "${1:-}" != inside ]; then export WORK OUT; exec unshare --map-root-user --map-auto --mount --pid --fork --kill-child bash "$0" inside; fi
R="$WORK/root"; T="$WORK/iso"; ISO="$OUT/ashref-os-$VERSION-amd64.iso"
trap 'remove_tree "$R"; rm -rf "$T"' EXIT
remove_tree "$R"; rm -rf "$T"; mkdir -p "$R" "$T"/{live,boot/grub/{fonts,i386-pc,x86_64-efi},EFI/boot,.disk}
[ -f "$WORK/brave/debs/brave-browser.deb" ] || die "run build/brave.sh first"
log "unpacking the base system"; tar -xf "$WORK/base.tar" -C "$R" --numeric-owner --exclude='./dev/*'
mkdir "$R/packages"; cp "$OUT"/packages/*.deb "$WORK"/brave/debs/*.deb "$R/packages/"; cp "$ROOT/build/configure-root.sh" "$R/packages/configure.sh"
log "installing Ashref OS"; in_root "$R" bash /packages/configure.sh
log "building the boot images"
in_root "$R" grub-mkimage -O i386-pc-eltorito -p /boot/grub -o /boot/eltorito.img biosdisk iso9660
mv "$R/boot/eltorito.img" "$T/boot/grub/"; cp "$R"/usr/lib/grub/i386-pc/*.{mod,lst} "$T/boot/grub/i386-pc/"
cp "$R/usr/lib/grub/i386-pc/boot_hybrid.img" "$WORK/boot_hybrid.img"
cp -r "$R"/usr/share/grub/themes/ashref/* -t "$T/boot/grub/fonts/" 2>/dev/null; mkdir -p "$T/boot/grub/theme"; mv "$T"/boot/grub/fonts/* "$T/boot/grub/theme/"
cp "$R/usr/share/grub/unicode.pf2" "$T/boot/grub/fonts/"
cp "$R"/boot/vmlinuz-* "$T/live/vmlinuz"; cp "$R"/boot/initrd.img-* "$T/live/initrd.img"
mkdir -p "$WORK/kernel"; cp "$T/live/vmlinuz" "$T/live/initrd.img" "$WORK/kernel/"  # for tools/vm.py --dev
cat > "$T/boot/grub/grub.cfg" <<'G'
search --no-floppy --file --set=root /.disk/ashref
set prefix=($root)/boot/grub
if loadfont $prefix/fonts/unicode.pf2; then
  set gfxmode=1920x1080,1280x800,1280x720,1024x768,auto; insmod all_video; insmod gfxterm; terminal_output gfxterm
  insmod png; insmod gfxmenu
  for f in soft15 soft19; do loadfont $prefix/theme/$f.pf2; done
  set theme=$prefix/theme/theme.txt; export theme
fi
set default=0; set timeout=6
set live="boot=live noeject"
menuentry "Try or install Ashref OS" --class ashref { linux /live/vmlinuz $live quiet splash; initrd /live/initrd.img }
# Safe graphics keeps the display driver (the desktop cannot draw without one; "nomodeset" would leave none on this
# kernel), switches the open NVIDIA driver's acceleration off, and tells the session to run without effects and to
# let applications draw with the processor (ashref/session/prepare.py).
menuentry "Ashref OS (safe graphics)" --class ashref { linux /live/vmlinuz $live ashref.safe nouveau.noaccel=1; initrd /live/initrd.img }
menuentry "Load Ashref OS into memory" --class os { linux /live/vmlinuz $live toram quiet splash; initrd /live/initrd.img }
menuentry "Check this medium for errors" --class recovery { linux /live/vmlinuz $live verify-checksums; initrd /live/initrd.img }
if [ "$grub_platform" = efi ]; then menuentry "Firmware settings" --class uefi { fwsetup }; fi
G
echo "Ashref OS $VERSION" > "$T/.disk/info"; touch "$T/.disk/ashref"
S="$R/usr/lib/grub/x86_64-efi-signed"
cp "$R/usr/lib/shim/shimx64.efi.signed" "$T/EFI/boot/bootx64.efi"; cp "$S/gcdx64.efi.signed" "$T/EFI/boot/grubx64.efi"; cp "$R/usr/lib/shim/mmx64.efi.signed" "$T/EFI/boot/mmx64.efi"
printf 'search --no-floppy --file --set=root /.disk/ashref\nset prefix=($root)/boot/grub\nsource $prefix/grub.cfg\n' > "$WORK/stub.cfg"
E="$T/boot/grub/efi.img"; truncate -s 8M "$E"; mformat -i "$E" -T 16384 -h 64 -s 32 ::
mmd -i "$E" ::/EFI ::/EFI/boot ::/EFI/debian ::/boot ::/boot/grub; mcopy -i "$E" "$T"/EFI/boot/*.efi ::/EFI/boot/
mcopy -i "$E" "$WORK/stub.cfg" ::/EFI/debian/grub.cfg; mcopy -i "$E" "$WORK/stub.cfg" ::/boot/grub/grub.cfg
log "compressing the system"
rm -f "$R"/boot/initrd.img-*  # rebuilt during installation; the live copy is already on the medium
[ "${FAST:-0}" = 1 ] && comp=(-comp zstd -Xcompression-level 3) || comp=(-comp zstd -Xcompression-level 19 -b 1M)
mksquashfs "$R" "$T/live/filesystem.squashfs" "${comp[@]}" -noappend -quiet -no-progress -mem 1500M -wildcards -e 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*'
in_root "$R" dpkg-query -W > "$T/live/filesystem.packages"; du -sx --block-size=1 "$R" | cut -f1 > "$T/live/filesystem.size"
(cd "$T"; find . -type f ! -name sha256sum.txt ! -path './boot/grub/eltorito.img' -print0 | sort -z | xargs -0 sha256sum > sha256sum.txt)
log "writing the ISO"
xorriso -as mkisofs -quiet -r -J -joliet-long -V ASHREF_OS -o "$ISO" --grub2-mbr "$WORK/boot_hybrid.img" --protective-msdos-label -partition_cyl_align off -partition_offset 0 \
  -b boot/grub/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info --efi-boot boot/grub/efi.img -efi-boot-part --efi-boot-image "$T" 2>&1 | grep -v '^$' | tail -3
(cd "$OUT" && sha256sum "$(basename "$ISO")" > "$(basename "$ISO").sha256")
log "done: $ISO ($(du -h "$ISO" | cut -f1))"
