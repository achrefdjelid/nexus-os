#!/usr/bin/env bash
# Stage 2: turn the source tree into Debian packages in out/packages.
source "$(dirname "$0")/lib.sh"
S="$WORK/staging"; rm -rf "$S"; mkdir -p "$S" "$OUT/packages"; rm -f "$OUT"/packages/*.deb
[ -f "$ROOT/data/wallpapers/strata-dark.jpg" ] || python3 "$ROOT/tools/make_art.py"
[ -f "$ROOT/packaging/installer/root/etc/calamares/branding/nexus/slide1.png" ] || python3 "$ROOT/tools/make_art.py" installer
D="$S/nexus-desktop"; P="$ROOT/packaging/desktop"
mkdir -p "$D"/{DEBIAN,usr/bin,usr/sbin,usr/lib/nexus,usr/lib/systemd/{user,system},usr/share/{nexus,applications,dbus-1/{system-services,system.d},polkit-1/actions,xdg-desktop-portal,doc/nexus-desktop,plymouth/themes/nexus,icons,wayland-sessions},etc/xdg}
cp -r "$ROOT/src/nexus" "$D/usr/lib/nexus/"; find "$D" -name __pycache__ -prune -exec rm -rf {} +
if compgen -G "$WORK/wheels/*.whl" >/dev/null; then
  mkdir -p "$D/usr/lib/nexus/vendor"; for w in "$WORK"/wheels/*.whl; do unzip -qo "$w" -d "$D/usr/lib/nexus/vendor"; done
fi
cp "$P"/bin/* "$D/usr/bin/"; mv "$D/usr/bin/nexus-recovery" "$D/usr/sbin/"
cp "$P"/misc/{greeter-session,recovery-gate,refresh-bootloader,no-display} "$D/usr/lib/nexus/"; cp "$P/misc/greetd.toml" "$D/usr/share/nexus/"
cp "$P"/systemd-user/* "$D/usr/lib/systemd/user/"; cp "$P"/systemd-system/* "$D/usr/lib/systemd/system/"
cp "$P/dbus/org.nexusos.System1.service" "$D/usr/share/dbus-1/system-services/"; cp "$P/dbus/org.nexusos.System1.conf" "$D/usr/share/dbus-1/system.d/"
cp "$P/polkit/org.nexusos.system.policy" "$D/usr/share/polkit-1/actions/"
cp "$P/misc/nexus-portals.conf" "$D/usr/share/xdg-desktop-portal/"; cp "$P/misc/mimeapps.list" "$D/usr/share/applications/nexus-mimeapps.list"
cp "$ROOT"/data/applications/*.desktop "$D/usr/share/applications/"
cp -r "$ROOT"/data/{css,wallpapers,plugins} "$D/usr/share/nexus/"; cp -r "$ROOT/data/icons/hicolor" "$D/usr/share/icons/"
mkdir -p "$D/usr/share/nexus/icons"; cp -r "$ROOT/data/icons/hicolor" "$D/usr/share/nexus/icons/"
cp "$ROOT"/data/plymouth/* "$D/usr/share/plymouth/themes/nexus/"
mkdir -p "$D/usr/share/themes"; cp -r "$ROOT/data/themes/Nexus-dark" "$D/usr/share/themes/"
printf '[Desktop Entry]\nName=NEXUS\nComment=NEXUS desktop\nExec=/usr/bin/nexus-session\nType=Application\nDesktopNames=NEXUS\n' > "$D/usr/share/wayland-sessions/nexus.desktop"
# STATUS.md is the test record of a finished image. It is written after the image exists, so the image carries a
# pointer to it and not the record itself.
for doc in "$ROOT"/docs/*.md; do
    [ "$(basename "$doc")" = STATUS.md ] || cp "$doc" "$D/usr/share/doc/nexus-desktop/"
done
printf '%s\n' "# Status of NEXUS OS $VERSION" "" \
    "The record of what was tested on this image, what was not, and the known limits is written after the image is" \
    "built. It is the file docs/STATUS.md that accompanies the image and its source." \
    > "$D/usr/share/doc/nexus-desktop/STATUS.md"
deps="python3, python3-gi, python3-gi-cairo, python3-psutil, python3-icalendar, python3-dateutil, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-gtk4layershell-1.0, gir1.2-webkit-6.0, gir1.2-gtksource-5, gir1.2-vte-3.91, gir1.2-nm-1.0, gir1.2-packagekitglib-1.0, gir1.2-appstream-1.0, gir1.2-secret-1, gir1.2-polkit-1.0, wayfire, cage, greetd, gtklock, swayidle, wlr-randr, wl-clipboard, grim, slurp, brightnessctl, wlsunset, pipewire-pulse, pulseaudio-utils, network-manager, bluez, upower, udisks2, packagekit, ufw, polkitd, bubblewrap, libarchive-tools, 7zip, rsync, plymouth, fonts-inter, fonts-jetbrains-mono, adwaita-icon-theme, xdg-desktop-portal-gtk, xdg-desktop-portal-wlr, systemd"
control() { printf 'Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: NEXUS OS <packages@nexus-os.invalid>\nSection: misc\nPriority: optional\n%sDescription: %s\n' "$1" "$VERSION" "$2" "$3" "$4"; }
control nexus-desktop amd64 "Depends: $deps"$'\n' "NEXUS desktop shell, applications, login screen and system service" > "$D/DEBIAN/control"
cp "$ROOT/packaging/desktop.postinst" "$D/DEBIAN/postinst"; cp "$ROOT/packaging/desktop.prerm" "$D/DEBIAN/prerm"; chmod 755 "$D"/DEBIAN/{postinst,prerm}
# When an update replaces GRUB or the Secure Boot shim, write the new one to the drive (see misc/refresh-bootloader).
printf 'interest-noawait /usr/lib/grub/i386-pc\ninterest-noawait /usr/lib/grub/x86_64-efi-signed\ninterest-noawait /usr/lib/shim\n' > "$D/DEBIAN/triggers"
B="$S/nexus-branding"; mkdir -p "$B"/{DEBIAN,usr/lib/nexus-branding,usr/share/grub/themes/nexus,etc/default/grub.d}
sed "s/@VERSION@/$VERSION/g" "$ROOT/packaging/branding/os-release" > "$B/usr/lib/nexus-branding/os-release"
install -m755 "$ROOT/packaging/branding/install-boot-theme" "$B/usr/lib/nexus-branding/"
cp "$ROOT"/data/grub/* "$B/usr/share/grub/themes/nexus/"; cp "$ROOT/packaging/branding/theme.txt" "$B/usr/share/grub/themes/nexus/"
# The boot menu's typeface: Inter, converted to GRUB's bitmap format in the three sizes theme.txt names. GRUB draws
# glyphs without anti-aliasing, so the semibold weight with forced hinting is used: thinner strokes drop out.
F="$WORK/fonts"; mkdir -p "$F"
[ -f "$F/Inter-SemiBold.otf" ] || tar -xf "$WORK/base.tar" -C "$F" --strip-components=6 --wildcards './usr/share/fonts/opentype/inter/Inter-*.otf'
command -v grub-mkfont >/dev/null || die "grub-mkfont is needed to build the boot menu fonts (package grub-common)"
for size in 15 19 28; do
  grub-mkfont --force-autohint -s "$size" -o "$B/usr/share/grub/themes/nexus/inter$size.pf2" "$F/Inter-SemiBold.otf" 2>&1 | grep -v "unsupported font feature" || true
  [ -s "$B/usr/share/grub/themes/nexus/inter$size.pf2" ] || die "the boot menu font inter$size.pf2 was not built"
done
cp "$ROOT/packaging/branding/nexus.cfg" "$B/etc/default/grub.d/"; echo /etc/default/grub.d/nexus.cfg > "$B/DEBIAN/conffiles"
install -Dm755 "$ROOT/packaging/branding/25_nexus_recovery" "$B/etc/grub.d/25_nexus_recovery"; echo /etc/grub.d/25_nexus_recovery >> "$B/DEBIAN/conffiles"
control nexus-branding all "Depends: nexus-desktop"$'\n' "NEXUS OS name, boot menu theme and recovery entry" > "$B/DEBIAN/control"
cp "$ROOT/packaging/branding/postinst" "$ROOT/packaging/branding/postrm" "$B/DEBIAN/"; chmod 755 "$B"/DEBIAN/post*
I="$S/nexus-installer"; mkdir -p "$I/DEBIAN"
[ -d "$ROOT/packaging/installer/root" ] && cp -r "$ROOT/packaging/installer/root/." "$I/"
control nexus-installer all "Depends: calamares, squashfs-tools, nexus-desktop"$'\n' "NEXUS OS installer configuration (live system only)" > "$I/DEBIAN/control"
sed -i "s/@VERSION@/$VERSION/g" "$I/etc/calamares/branding/nexus/branding.desc"
cp "$ROOT/packaging/installer/postinst" "$ROOT/packaging/installer/postrm" "$I/DEBIAN/"; chmod 755 "$I"/DEBIAN/post* "$I"/usr/lib/nexus/{installer-target,live-setup,start-installer} "$I"/usr/lib/nexus/installer-bin/*
chmod -R u+rwX,go+rX,go-w "$S"; chmod 755 "$D"/usr/bin/* "$D"/usr/sbin/* "$D"/usr/lib/nexus/{greeter-session,recovery-gate,refresh-bootloader,no-display}
for d in nexus-desktop nexus-branding nexus-installer; do
  dpkg-deb --root-owner-group -Zzstd --build "$S/$d" "$OUT/packages/${d}_${VERSION}.deb" >/dev/null
done
log "packages ready"; ls -sh "$OUT/packages"
