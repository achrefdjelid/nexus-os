#!/usr/bin/env bash
# Stage 2: turn the source tree into Debian packages in out/packages.
source "$(dirname "$0")/lib.sh"
S="$WORK/staging"; rm -rf "$S"; mkdir -p "$S" "$OUT/packages"; rm -f "$OUT"/packages/*.deb
[ -f "$ROOT/data/wallpapers/ashref-dark.jpg" ] || { python3 "$ROOT/tools/brand3d.py"; python3 "$ROOT/tools/icons.py"; python3 "$ROOT/tools/wallpapers.py"; python3 "$ROOT/tools/make_art.py"; }
[ -f "$ROOT/data/store/shots.zip" ] || python3 "$ROOT/tools/make_store.py"
[ -f "$ROOT/packaging/installer/root/etc/calamares/branding/ashref/slide1.png" ] || python3 "$ROOT/tools/make_art.py" installer
D="$S/ashref-desktop"; P="$ROOT/packaging/desktop"
mkdir -p "$D"/{DEBIAN,usr/bin,usr/sbin,usr/lib/ashref,usr/lib/systemd/{user,system},usr/share/{ashref,applications,dbus-1/{system-services,system.d},polkit-1/actions,xdg-desktop-portal,doc/ashref-desktop,plymouth/themes/ashref,icons,wayland-sessions},etc/xdg}
cp -r "$ROOT/src/ashref" "$D/usr/lib/ashref/"; find "$D" -name __pycache__ -prune -exec rm -rf {} +
if compgen -G "$WORK/wheels/*.whl" >/dev/null; then
  mkdir -p "$D/usr/lib/ashref/vendor"; for w in "$WORK"/wheels/*.whl; do unzip -qo "$w" -d "$D/usr/lib/ashref/vendor"; done
elif [ -d "$WORK/vendor/anthropic" ]; then cp -r "$WORK/vendor" "$D/usr/lib/ashref/vendor"
else die "the assistant's library is missing: put the wheels of build/requirements.txt into $WORK/wheels, or run build/vendor.sh"
fi
cp "$P"/bin/* "$D/usr/bin/"; mv "$D/usr/bin/ashref-recovery" "$D/usr/sbin/"
cp "$P"/misc/{greeter-session,recovery-gate,refresh-bootloader,no-display,faillock-tally,ashref-update,ashref-extras,brave,ashref-guard} "$D/usr/lib/ashref/"; cp "$P/misc/greetd.toml" "$D/usr/share/ashref/"
mkdir -p "$D/usr/lib/systemd/system/multi-user.target.wants"; ln -s ../ashref-oldname.service "$D/usr/lib/systemd/system/multi-user.target.wants/"
cp "$P"/systemd-user/* "$D/usr/lib/systemd/user/"; cp "$P"/systemd-system/* "$D/usr/lib/systemd/system/"
cp "$P/dbus/org.ashrefos.System1.service" "$D/usr/share/dbus-1/system-services/"; cp "$P/dbus/org.ashrefos.System1.conf" "$D/usr/share/dbus-1/system.d/"
cp "$P/polkit/org.ashrefos.system.policy" "$D/usr/share/polkit-1/actions/"; install -Dm644 "$P/polkit/40-ashref-everyday.rules" "$D/usr/share/polkit-1/rules.d/40-ashref-everyday.rules"
mkdir -p "$D/usr/share/ashref/keys"; cp "$P"/keys/*.gpg "$D/usr/share/ashref/keys/"      # of the makers whose archives the Store can add
# Signing in waits until everything of the last session has ended. Debian's document portal sometimes never does, and the next
# desktop stayed black for up to a minute and a half.
mkdir -p "$D/usr/lib/systemd/user/xdg-document-portal.service.d" "$D/etc/systemd/user.conf.d"
printf '[Service]\nTimeoutStopSec=3\n' > "$D/usr/lib/systemd/user/xdg-document-portal.service.d/60-ashref.conf"
printf '[Manager]\nDefaultTimeoutStopSec=15s\n' > "$D/etc/systemd/user.conf.d/61-ashref-stop.conf"
# The desktop comes before the programs on it: when the processor is busy the compositor, the bars and the panels get their turn first, and
# when memory runs short (8 GB and less) what they need stays in it. An idle computer notices nothing of this.
for u in system/session-.scope:Scope:400:192M system/user@.service:Service:100:256M system/user-.slice:Slice:100:448M system/user.slice:Slice:100:448M user/session.slice:Slice:400:256M; do
  IFS=: read -r unit kind weight low <<< "$u"; mkdir -p "$D/usr/lib/systemd/$unit.d"
  printf '[%s]\nCPUWeight=%s\nMemoryLow=%s\n' "$kind" "$weight" "$low" > "$D/usr/lib/systemd/$unit.d/60-ashref-first.conf"
done
# The sound server's door for programs that may play but not record (ashref.core.guard).
install -Dm644 "$P/sound/60-ashref-play-only-pulse.conf" "$D/usr/share/pipewire/pipewire-pulse.conf.d/60-ashref-play-only.conf"
install -Dm644 "$P/sound/60-ashref-play-only-wireplumber.conf" "$D/usr/share/wireplumber/wireplumber.conf.d/60-ashref-play-only.conf"
install -Dm644 "$P/sound/60-ashref-vm.conf" "$D/usr/share/wireplumber/wireplumber.conf.d/60-ashref-vm.conf"
install -Dm644 "$P/sound/play-only.lua" "$D/usr/share/wireplumber/scripts/ashref/play-only.lua"
cp "$P/misc/ashref-portals.conf" "$D/usr/share/xdg-desktop-portal/"; cp "$P/misc/mimeapps.list" "$D/usr/share/applications/ashref-mimeapps.list"
cp "$ROOT"/data/applications/*.desktop "$D/usr/share/applications/"
mkdir -p "$D/usr/share/ashref/overrides/applications"; cp "$P"/overrides/*.desktop "$D/usr/share/ashref/overrides/applications/"   # come before the entries of the same name
update-desktop-database -q "$D/usr/share/ashref/overrides/applications"         # without this list nobody is told that Brave opens PDF files
install -Dm644 "$P/misc/modprobe-rare.conf" "$D/usr/lib/modprobe.d/ashref-rare.conf"
install -Dm644 "$P/misc/modprobe-power.conf" "$D/usr/lib/modprobe.d/ashref-power.conf"
install -Dm644 "$P/misc/60-ashref-power.rules" "$D/usr/lib/udev/rules.d/60-ashref-power.rules"
install -Dm644 "$P/misc/modprobe-usb.conf" "$D/usr/lib/modprobe.d/ashref-usb.conf"
install -Dm644 "$P/misc/ashref-languages.xml" "$D/usr/share/mime/packages/ashref-languages.xml"
[ -x "$WORK/llama/llama-server" ] || "$ROOT/build/engine.sh"
cp -a "$WORK/llama" "$D/usr/lib/ashref/"        # the engine of the built-in assistant
"$ROOT/build/steady.sh"; mkdir -p "$D/usr/lib/x86_64-linux-gnu/wayfire" "$D/usr/share/wayfire/metadata"
install -m644 "$WORK"/steady/libashref-*.so "$D/usr/lib/x86_64-linux-gnu/wayfire/"; install -m755 "$WORK/steady/ashref-night" "$D/usr/lib/ashref/"; install -m644 "$ROOT"/src/wayfire/*.xml "$D/usr/share/wayfire/metadata/"
cp -r "$ROOT"/data/{css,looks,wallpapers,plugins,brand,store,styles,brave-pdf,share} "$D/usr/share/ashref/"; cp -r "$ROOT"/data/icons/{hicolor,Ashref*} "$D/usr/share/icons/"
I="$(mktemp -d)"; mv "$D"/usr/share/icons/* "$I/"      # in a short folder: the library that reads SVG does not take long paths
python3 "$ROOT/tools/icon_sizes.py" "$I"; mv "$I"/* "$D/usr/share/icons/"; rmdir "$I"
mkdir -p "$D/usr/share/ashref/icons"; cp -r "$ROOT/data/icons/hicolor" "$D/usr/share/ashref/icons/"
cp "$ROOT"/data/plymouth/* "$D/usr/share/plymouth/themes/ashref/"
install -Dm644 "$P/misc/60-ashref-fonts.conf" "$D/etc/fonts/conf.d/60-ashref-fonts.conf"; mkdir -p "$D/usr/share/themes"; cp -r "$ROOT/data/themes/Ashref-dark" "$D/usr/share/themes/"
printf '[Desktop Entry]\nName=Ashref OS\nComment=Ashref OS desktop\nExec=/usr/bin/ashref-session\nType=Application\nDesktopNames=ASHREF\n' > "$D/usr/share/wayland-sessions/ashref.desktop"
# STATUS.md is the test record of a finished image. It is written after the image exists, so the image carries a
# pointer to it and not the record itself.
for doc in "$ROOT"/docs/*.md; do
    [ "$(basename "$doc")" = STATUS.md ] || cp "$doc" "$D/usr/share/doc/ashref-desktop/"
done
printf '%s\n' "# Status of Ashref OS $VERSION" "" \
    "The record of what was tested on this image, what was not, and the known limits is written after the image is" \
    "built. It is the file docs/STATUS.md that accompanies the image and its source." \
    > "$D/usr/share/doc/ashref-desktop/STATUS.md"
echo "$VERSION" > "$D/usr/share/ashref/VERSION"
# Updates of Ashref OS itself. The daily update job may install them, and nothing but Ashref OS's own packages is ever taken
# from that origin. An image is tied to an update repository only when the build names its address and supplies the
# public half of the key that signs it (tools/release.py, docs/RELEASING.md).
mkdir -p "$D/etc/apt/apt.conf.d" "$D/etc/apt/preferences.d"
cp "$P/misc/52ashref-upgrades" "$P/misc/60ashref-snapshots" "$D/etc/apt/apt.conf.d/"; cp "$P/misc/ashref.pref" "$D/etc/apt/preferences.d/ashref"
# The Brave browser's repository. The key goes where Brave's own keyring package keeps it, but that package owns the file:
# postinst puts it there only while the package is not installed yet.
mkdir -p "$D/etc/apt/sources.list.d"; cp "$P/misc/brave-browser-release.sources" "$D/etc/apt/sources.list.d/"; cp "$P/misc/brave-browser-archive-keyring.gpg" "$D/usr/share/ashref/"
printf '/etc/apt/apt.conf.d/52ashref-upgrades\n/etc/apt/apt.conf.d/60ashref-snapshots\n/etc/apt/preferences.d/ashref\n/etc/apt/sources.list.d/brave-browser-release.sources\n/etc/systemd/user.conf.d/61-ashref-stop.conf\n' > "$D/DEBIAN/conffiles"
# Protection that is part of the system and therefore reaches installed computers with an update: kernel settings
# (one table in ashref.core.security writes the file and reads back which are in force), no memory dumps of crashed
# programs, and a pause after repeated wrong passwords (applied by pam-auth-update in the package's postinst).
mkdir -p "$D/var/lib/ashref" "$D"/etc/{sysctl.d,security/limits.d,systemd/system.conf.d,systemd/user.conf.d} "$D/usr/share/pam-configs" "$D/var/lib/faillock"
PYTHONPATH="$ROOT/src" python3 -c 'from ashref.core import security; print(security.sysctl_file(), end="")' > "$D/etc/sysctl.d/60-ashref.conf"
grep -q '^kernel.yama.ptrace_scope = 1$' "$D/etc/sysctl.d/60-ashref.conf" || die "the kernel settings file was not written"
cp "$P/misc/limits-ashref.conf" "$D/etc/security/limits.d/60-ashref.conf"; cp "$P/misc/ashref-faillock.conf" "$D/etc/security/"
cp "$P/misc/systemd-ashref.conf" "$D/etc/systemd/system.conf.d/60-ashref.conf"; cp "$P/misc/systemd-ashref.conf" "$D/etc/systemd/user.conf.d/60-ashref.conf"
cp "$P"/pam/ashref-faillock* "$D/usr/share/pam-configs/"
printf '%s\n' /etc/sysctl.d/60-ashref.conf /etc/security/limits.d/60-ashref.conf /etc/security/ashref-faillock.conf \
  /etc/systemd/system.conf.d/60-ashref.conf /etc/systemd/user.conf.d/60-ashref.conf >> "$D/DEBIAN/conffiles"
if [ -n "${ASHREF_UPDATE_URL:-}" ]; then
  [[ $ASHREF_UPDATE_URL =~ ^https?://[A-Za-z0-9._~:/%-]+$ ]] || die "ASHREF_UPDATE_URL must be a plain http:// or https:// address"
  [ -s "${ASHREF_UPDATE_KEYRING:-}" ] || die "ASHREF_UPDATE_URL also needs ASHREF_UPDATE_KEYRING: the public key file that 'tools/release.py keyring' writes"
  install -Dm644 "$ASHREF_UPDATE_KEYRING" "$D/usr/share/keyrings/ashref-archive-keyring.gpg"
  mkdir -p "$D/etc/apt/sources.list.d"
  printf 'Types: deb\nURIs: %s\nSuites: stable\nComponents: main\nArchitectures: amd64\nSigned-By: /usr/share/keyrings/ashref-archive-keyring.gpg\n' \
    "${ASHREF_UPDATE_URL%/}" > "$D/etc/apt/sources.list.d/ashref.sources"
  echo /etc/apt/sources.list.d/ashref.sources >> "$D/DEBIAN/conffiles"
  log "update channel: ${ASHREF_UPDATE_URL%/}"
else
  log "no update channel in this build (ASHREF_UPDATE_URL is not set)"
fi
deps="python3, libglib2.0-bin, python3-gi, python3-gi-cairo, python3-psutil, python3-icalendar, python3-dateutil, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-gtk4layershell-1.0, gir1.2-webkit-6.0, gir1.2-gtksource-5, gir1.2-vte-3.91, gir1.2-nm-1.0, gir1.2-packagekitglib-1.0, gir1.2-poppler-0.18, gir1.2-secret-1, gir1.2-polkit-1.0, wayfire, cage, greetd, gtklock, swayidle, wlr-randr, wl-clipboard, grim, slurp, wf-recorder, python3-cryptography, python3-nacl, libqrencode4, libjs-pdf, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, brightnessctl, ddcutil, wlsunset, pipewire-pulse, pulseaudio-utils, network-manager, bluez, upower, udisks2, eject, packagekit, ufw, polkitd, bubblewrap, xdg-dbus-proxy, flatpak, gir1.2-flatpak-1.0, wtype, wireplumber, libarchive-tools, 7zip, rsync, plymouth, fonts-quicksand, fonts-vazirmatn-variable, fonts-inter, fonts-roboto-unhinted, fonts-manrope, fonts-open-sans, fonts-jetbrains-mono, librsvg2-common, adwaita-icon-theme, xdg-desktop-portal-gtk, xdg-desktop-portal-wlr, systemd"
control() { printf 'Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: Ashref OS <packages@ashref-os.invalid>\nSection: misc\nPriority: optional\n%sDescription: %s\n' "$1" "$VERSION" "$2" "$3" "$4"; }
# What this version brings, in a sentence or two: the first paragraph under the newest heading of CHANGELOG.md. It travels
# in the signed package list, so that a computer can show it before anything is installed.
news=$(awk '/^## /{ if (seen++) exit; next } seen && NF { line = line (line ? " " : "") $0; next } seen && line { exit } END { print line }' "$ROOT/CHANGELOG.md")
[ -n "$news" ] || die "CHANGELOG.md has no opening paragraph for the newest version"
grep -m1 '^## ' "$ROOT/CHANGELOG.md" | grep -qF "## $(cat "$ROOT/VERSION") " || die "CHANGELOG.md does not start with version $(cat "$ROOT/VERSION")"
control ashref-desktop amd64 "Depends: $deps"$'\n'"Conflicts: nexus-desktop"$'\n'"Replaces: nexus-desktop"$'\n'"Ashref-News: $news"$'\n' "Ashref OS desktop shell, applications, login screen and system service" > "$D/DEBIAN/control"
cp "$ROOT/packaging/desktop.postinst" "$D/DEBIAN/postinst"; cp "$ROOT/packaging/desktop.prerm" "$D/DEBIAN/prerm"
chmod 755 "$D"/DEBIAN/{postinst,prerm}
# When an update replaces GRUB or the Secure Boot shim, write the new one to the drive (see misc/refresh-bootloader).
printf 'interest-noawait /usr/lib/grub/i386-pc\ninterest-noawait /usr/lib/grub/x86_64-efi-signed\ninterest-noawait /usr/lib/shim\n' > "$D/DEBIAN/triggers"
B="$S/ashref-branding"; mkdir -p "$B"/{DEBIAN,usr/lib/ashref-branding,usr/share/grub/themes/ashref,etc/default/grub.d}
sed "s/@VERSION@/$VERSION/g" "$ROOT/packaging/branding/os-release" > "$B/usr/lib/ashref-branding/os-release"
install -m755 "$ROOT/packaging/branding/install-boot-theme" "$B/usr/lib/ashref-branding/"
cp -r "$ROOT"/data/grub/* "$B/usr/share/grub/themes/ashref/"; cp "$ROOT/packaging/branding/theme.txt" "$B/usr/share/grub/themes/ashref/"
# The boot menu's typeface: Quicksand, converted to GRUB's bitmap format in the two sizes theme.txt names. GRUB draws
# glyphs without anti-aliasing, so the bold weight with forced hinting is used: thinner strokes drop out.
F="$WORK/fonts"; mkdir -p "$F"
[ -f "$F/Quicksand-Bold.ttf" ] || tar -xf "$WORK/base.tar" -C "$F" --strip-components=6 --wildcards './usr/share/fonts/truetype/quicksand/Quicksand-*.ttf'
command -v grub-mkfont >/dev/null || die "grub-mkfont is needed to build the boot menu fonts (package grub-common)"
for size in 15 19; do
  grub-mkfont --force-autohint -s "$size" -o "$B/usr/share/grub/themes/ashref/soft$size.pf2" "$F/Quicksand-Bold.ttf" 2>&1 | grep -v "unsupported font feature" || true
  [ -s "$B/usr/share/grub/themes/ashref/soft$size.pf2" ] || die "the boot menu font soft$size.pf2 was not built"
done
cp "$ROOT/packaging/branding/ashref.cfg" "$B/etc/default/grub.d/"; echo /etc/default/grub.d/ashref.cfg > "$B/DEBIAN/conffiles"
install -Dm755 "$ROOT/packaging/branding/25_ashref_recovery" "$B/etc/grub.d/25_ashref_recovery"; echo /etc/grub.d/25_ashref_recovery >> "$B/DEBIAN/conffiles"
control ashref-branding all "Depends: ashref-desktop"$'\n'"Conflicts: nexus-branding"$'\n'"Replaces: nexus-branding"$'\n' "Ashref OS name, boot menu theme and recovery entry" > "$B/DEBIAN/control"
cp "$ROOT/packaging/branding/postinst" "$ROOT/packaging/branding/postrm" "$B/DEBIAN/"; chmod 755 "$B"/DEBIAN/post*
I="$S/ashref-installer"; mkdir -p "$I/DEBIAN"
[ -d "$ROOT/packaging/installer/root" ] && { cp -r "$ROOT/packaging/installer/root/." "$I/"; find "$I" -name __pycache__ -prune -exec rm -rf {} +; }
for group in developer designer; do       # the installer's pages for the packs, from the same list the system uses
  PYTHONPATH="$ROOT/src" python3 -B -c 'import sys; from ashref.core import sets; sys.stdout.write(sets.installer_page(sys.argv[1]))' "$group" > "$I/etc/calamares/modules/netinstall-$group.conf"
done
control ashref-installer all "Depends: calamares, squashfs-tools, ashref-desktop"$'\n' "Ashref OS installer configuration (live system only)" > "$I/DEBIAN/control"
sed -i "s/@VERSION@/$VERSION/g" "$I/etc/calamares/branding/ashref/branding.desc"
cp "$ROOT/packaging/installer/postinst" "$ROOT/packaging/installer/postrm" "$I/DEBIAN/"; chmod 755 "$I"/DEBIAN/post* "$I"/usr/lib/ashref/{installer-target,live-setup,start-installer} "$I"/usr/lib/ashref/installer-bin/*
chmod -R u+rwX,go+rX,go-w "$S"; chmod 755 "$D"/usr/bin/* "$D"/usr/sbin/* "$D"/usr/lib/ashref/{greeter-session,recovery-gate,refresh-bootloader,no-display,faillock-tally,ashref-update,ashref-extras,brave,ashref-guard}
for d in ashref-desktop ashref-branding ashref-installer; do
  dpkg-deb --root-owner-group -Zzstd --build "$S/$d" "$OUT/packages/${d}_${VERSION}.deb" >/dev/null
done
log "packages ready"; ls -sh "$OUT/packages"
