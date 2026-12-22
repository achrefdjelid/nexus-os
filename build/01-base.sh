#!/usr/bin/env bash
# Stage 1: bootstrap the Debian base system into .work/base.tar (slow, needs the network, cached).
source "$(dirname "$0")/lib.sh"
KEYRING="$TC/usr/share/keyrings/debian-archive-keyring.gpg"
[ -f "$KEYRING" ] || die "toolchain missing: run build/00-toolchain.sh first"
pkgs="$(sed 's/#.*//' "$ROOT/build/packages.list" | tr -s ' \n' ',' | sed 's/^,//;s/,$//')"
comps="main contrib non-free-firmware"
if [ "${1:-}" = update ]; then
  # Bring an existing base up to date with packages.list without bootstrapping again:
  #   build/01-base.sh update [package-to-remove ...]
  [ -f "$WORK/base.tar" ] || die "no base to update: run build/01-base.sh without arguments"
  shift; export WORK ROOT; export DROP="$*" PKGS="${pkgs//,/ }"
  ns bash -c 'source "$ROOT/build/lib.sh"; R="$WORK/baseroot"; trap "remove_tree \"$R\"" EXIT; remove_tree "$R"; mkdir -p "$R"
    log "unpacking"; tar -xf "$WORK/base.tar" -C "$R" --numeric-owner --xattrs --xattrs-include="*" --exclude="./dev/*"
    cp /etc/resolv.conf "$R/etc/resolv.conf.host"
    in_root "$R" sh -c "cp /etc/resolv.conf.host /etc/resolv.conf 2>/dev/null; apt-get -q update >/dev/null && apt-get -qy --no-install-recommends -o APT::Sandbox::User=root -o Dpkg::Use-Pty=0 install $PKGS && { [ -z \"$DROP\" ] || apt-get -qy purge $DROP; } && apt-get -qy autoremove --purge && apt-get clean; rm -f /etc/resolv.conf.host" | grep -E "^(Setting up|Removing|Purging|E:|W:|[0-9]+ upgraded)" || true
    log "packing"; tar -cf "$WORK/base.tar.part" -C "$R" --numeric-owner --xattrs --xattrs-include="*" --exclude="./dev/*" --exclude="./proc/*" --exclude="./sys/*" --exclude="./run/*" --exclude="./tmp/*" .'
  mv "$WORK/base.tar.part" "$WORK/base.tar"; log "base updated: $(du -h "$WORK/base.tar" | cut -f1)"; exit 0
fi
log "bootstrapping $SUITE ($(tr ',' '\n' <<<"$pkgs" | wc -l) requested packages)"
mkdir -p "$WORK/aptcache"
export TMPDIR="$WORK/tmp"
ns perl "$TC/usr/bin/mmdebstrap" --mode=root --variant=minbase --format=tar --architectures=amd64 \
  --keyring="$KEYRING" --include="$pkgs" \
  --aptopt='Apt::Install-Recommends "false"' --aptopt='APT::Sandbox::User "root"' \
  --aptopt='Acquire::Retries "5"' \
  --skip=cleanup/apt/lists \
  "$SUITE" "$WORK/base.tar.part" \
  "deb $MIRROR $SUITE $comps" \
  "deb $MIRROR $SUITE-updates $comps" \
  "deb http://security.debian.org/debian-security $SUITE-security $comps"
mv "$WORK/base.tar.part" "$WORK/base.tar"
log "base ready: $(du -h "$WORK/base.tar" | cut -f1)"
