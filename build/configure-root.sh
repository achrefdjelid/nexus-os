#!/bin/bash
# Runs inside the new root filesystem: installs the Ashref OS packages and sets system defaults.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
cat > /etc/apt/sources.list.d/debian.sources <<'S'
Types: deb
URIs: http://deb.debian.org/debian
Suites: trixie trixie-updates
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://security.debian.org/debian-security
Suites: trixie-security
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
S
rm -f /etc/apt/sources.list
printf 'en_US.UTF-8 UTF-8\nen_GB.UTF-8 UTF-8\nfr_FR.UTF-8 UTF-8\nar_DZ.UTF-8 UTF-8\nde_DE.UTF-8 UTF-8\nes_ES.UTF-8 UTF-8\n' > /etc/locale.gen
locale-gen >/dev/null; echo 'LANG=en_US.UTF-8' > /etc/default/locale
echo ashref > /etc/hostname; printf '127.0.0.1\tlocalhost\n127.0.1.1\tashref\n::1\tlocalhost ip6-localhost ip6-loopback\n' > /etc/hosts
dpkg --unpack /packages/ashref-desktop_*.deb /packages/ashref-branding_*.deb /packages/ashref-installer_*.deb
dpkg --configure -a
# The Brave browser, fetched and checked by build/brave.sh. Its key has to be there before its keyring package is set up.
dpkg --unpack /packages/brave-keyring.deb && dpkg --configure brave-keyring
dpkg --unpack /packages/brave-browser.deb && dpkg --configure brave-browser
mkdir -p /var/lib/ashref; touch /var/lib/ashref/extras-2.0
dpkg --audit
# Services
systemctl enable greetd NetworkManager bluetooth ashref-live ufw apparmor systemd-timesyncd >/dev/null 2>&1
systemctl set-default graphical.target >/dev/null
systemctl disable NetworkManager-wait-online speech-dispatcherd 2>/dev/null || true
systemctl mask systemd-networkd-wait-online >/dev/null 2>&1 || true
# Firewall: on, refusing incoming connections. UFW reads this file at boot.
sed -i 's/^ENABLED=.*/ENABLED=yes/' /etc/ufw/ufw.conf
# Compressed swap in memory: keeps machines with little RAM responsive
printf '[zram0]\nzram-size = min(ram / 2, 4096)\ncompression-algorithm = zstd\n' > /etc/systemd/zram-generator.conf
# Kernel settings: /etc/sysctl.d/60-ashref.conf comes with the ashref-desktop package, so updates can change it.
mkdir -p /etc/systemd/journald.conf.d; printf '[Journal]\nSystemMaxUse=200M\n' > /etc/systemd/journald.conf.d/ashref.conf
sed -i 's/^#\?\s*UMASK\s.*/UMASK 077/' /etc/login.defs; echo 'DIR_MODE=0700' >> /etc/adduser.conf
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
mkdir -p /etc/skel/.config
cp /usr/share/applications/ashref-mimeapps.list /etc/skel/.config/mimeapps.list
echo 'FRAMEBUFFER=y' > /etc/initramfs-tools/conf.d/splash
echo 'COMPRESS=zstd' > /etc/initramfs-tools/conf.d/compress
appstreamcli refresh-cache --force >/dev/null 2>&1 || true
update-initramfs -u -k all 2>&1 | tail -1
truncate -s 0 /etc/machine-id; rm -f /var/lib/dbus/machine-id /etc/ssh/ssh_host_* /var/lib/systemd/random-seed
rm -rf /packages /var/cache/apt/archives/*.deb /var/cache/apt/*.bin /var/log/*.log /var/log/apt/* /tmp/* /root/.cache
