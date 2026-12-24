#!/usr/bin/env bash
# Compile the desktop's own Wayfire plugins (src/wayfire/*.cpp) with Debian's compiler and Wayfire's headers, in a throw-away
# copy of the base system: .work/steady/libashref-NAME.so. Done again only when a source or the base has changed.
source "$(dirname "$0")/lib.sh"
SRC="$ROOT/src/wayfire"; D="$WORK/steady"; mkdir -p "$D"
SUM="$(cat "$SRC"/*.cpp | sha256sum | cut -c1-32) $(stat -c '%s %Y' "$WORK/base.tar")"
made() { for f in "$SRC"/*.cpp; do [ -s "$D/libashref-$(basename "$f" .cpp).so" ] || return 1; done; }
made && [ "$(cat "$D/SUM" 2>/dev/null)" = "$SUM" ] && exit 0
export WORK ROOT SRC D
rm -f "$D"/*.so
log "compiling the Wayfire plugins"
ns bash -c 'source "$ROOT/build/lib.sh"; R="$WORK/steadyroot"; trap "remove_tree \"$R\"" EXIT; remove_tree "$R"; mkdir -p "$R"
  tar -xf "$WORK/base.tar" -C "$R" --numeric-owner --exclude="./dev/*"
  mkdir -p "$R/root/src"; cp "$SRC"/*.cpp "$R/root/src/"; cp /etc/resolv.conf "$R/root/resolv.conf"
  in_root "$R" sh -ec "cp /root/resolv.conf /etc/resolv.conf 2>/dev/null || { rm -f /etc/resolv.conf; cp /root/resolv.conf /etc/resolv.conf; }
    apt-get -q update >/dev/null; apt-get -qy --no-install-recommends -o APT::Sandbox::User=root -o Dpkg::Use-Pty=0 install wayfire-dev nlohmann-json3-dev g++ pkgconf >/dev/null
    cd /root; for f in src/*.cpp; do n=\$(basename \$f .cpp)
      g++ -std=c++17 -O2 -fPIC -shared -s -DWLR_USE_UNSTABLE -o libashref-\$n.so \$f \$(pkg-config --cflags wayfire); done"
  cp "$R"/root/libashref-*.so "$D/"'
made || die "a Wayfire plugin was not built"
echo "$SUM" > "$D/SUM"; log "Wayfire plugins: $(du -hc "$D"/*.so | tail -1 | cut -f1)"
