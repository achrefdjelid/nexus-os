#!/usr/bin/env bash
# Compile the desktop's own Wayfire plugin (src/wayfire/steady.cpp) with Debian's compiler and Wayfire's headers, in a throw-away
# copy of the base system: .work/steady/libashref-steady.so. Done again only when the source or the base has changed.
source "$(dirname "$0")/lib.sh"
SRC="$ROOT/src/wayfire/steady.cpp"; D="$WORK/steady"; mkdir -p "$D"
SUM="$(sha256sum < "$SRC" | cut -c1-32) $(stat -c '%s %Y' "$WORK/base.tar")"
[ -s "$D/libashref-steady.so" ] && [ "$(cat "$D/SUM" 2>/dev/null)" = "$SUM" ] && exit 0
export WORK ROOT SRC D
log "compiling the Wayfire plugin"
ns bash -c 'source "$ROOT/build/lib.sh"; R="$WORK/steadyroot"; trap "remove_tree \"$R\"" EXIT; remove_tree "$R"; mkdir -p "$R"
  tar -xf "$WORK/base.tar" -C "$R" --numeric-owner --exclude="./dev/*"
  cp "$SRC" "$R/root/steady.cpp"; cp /etc/resolv.conf "$R/root/resolv.conf"
  in_root "$R" sh -ec "cp /root/resolv.conf /etc/resolv.conf 2>/dev/null || { rm -f /etc/resolv.conf; cp /root/resolv.conf /etc/resolv.conf; }
    apt-get -q update >/dev/null; apt-get -qy --no-install-recommends -o APT::Sandbox::User=root -o Dpkg::Use-Pty=0 install wayfire-dev g++ pkgconf >/dev/null
    cd /root; g++ -std=c++17 -O2 -fPIC -shared -s -DWLR_USE_UNSTABLE -o libashref-steady.so steady.cpp \$(pkg-config --cflags wayfire)"
  cp "$R/root/libashref-steady.so" "$D/"'
[ -s "$D/libashref-steady.so" ] || die "the Wayfire plugin was not built"
echo "$SUM" > "$D/SUM"; log "Wayfire plugin: $(du -h "$D/libashref-steady.so" | cut -f1)"
