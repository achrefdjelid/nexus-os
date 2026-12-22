#!/usr/bin/env bash
# Fetch the Brave browser for the image from Brave's own repository, into .work/brave/debs. Every file is checked the way
# apt does it: the release file against Brave's key, the package list against the release file, the packages against the list.
source "$(dirname "$0")/lib.sh"
R=https://brave-browser-apt-release.s3.brave.com; D="$WORK/brave"; mkdir -p "$D/debs"
curl -fsSo "$D/InRelease" "$R/dists/stable/InRelease"
gpgv --keyring "$ROOT/packaging/desktop/misc/brave-browser-archive-keyring.gpg" --output "$D/Release" "$D/InRelease" 2>/dev/null || die "Brave's release file is not signed with the key in packaging/desktop/misc"
curl -fsSo "$D/Packages.gz" "$R/dists/stable/main/binary-amd64/Packages.gz"
want=$(awk '/^SHA256:/ { on = 1; next } /^[^ ]/ { on = 0 } on && $3 == "main/binary-amd64/Packages.gz" { print $1 }' "$D/Release")
[ -n "$want" ] && [ "$(sha256sum < "$D/Packages.gz" | cut -d' ' -f1)" = "$want" ] || die "Brave's package list does not match its release file"
for p in brave-keyring brave-browser; do
  read -r version file sum < <(zcat "$D/Packages.gz" | awk -v RS= -v p="$p" '$0 ~ "^Package: " p "\n" { split($0, l, "\n"); for (i in l) { split(l[i], f, ": "); v[f[1]] = f[2] } print v["Version"], v["Filename"], v["SHA256"] }' | sort -rV | head -n 1)
  out="$D/debs/$p.deb"
  [ -f "$out" ] && [ "$(sha256sum < "$out" | cut -d' ' -f1)" = "$sum" ] || { curl -fsSo "$out.part" "$R/$file"; mv "$out.part" "$out"; }
  [ "$(sha256sum < "$out" | cut -d' ' -f1)" = "$sum" ] || { rm -f "$out"; die "$p does not match Brave's package list"; }
  log "$p $version"
done
