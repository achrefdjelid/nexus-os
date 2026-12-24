#!/usr/bin/env bash
# The assistant's library (build/requirements.txt) as the last published version has it, into .work/vendor, for a computer without its wheels.
# Checked the way apt does it: the release file against the channel's key, the package list against the release file, the package against the list.
. "$(dirname "$0")/lib.sh"
URL="${1:-https://achrefdjelid.github.io/ashref-os}"; KEY="${ASHREF_UPDATE_KEYRING:-$ROOT/out/ashref-archive-keyring.gpg}"; T="$WORK/tmp/vendor"
rm -rf "$T"; mkdir -p "$T"
curl -fsS -o "$T/InRelease" "$URL/dists/stable/InRelease"; curl -fsS -o "$T/Packages" "$URL/dists/stable/main/binary-amd64/Packages"
gpgv --keyring "$(realpath "$KEY")" --output "$T/Release" "$T/InRelease" 2>/dev/null || die "the channel's release file is not signed with its key"
grep -q "^ $(sha256sum < "$T/Packages" | cut -d' ' -f1) .* main/binary-amd64/Packages$" "$T/Release" || die "the package list does not match the release file"
read -r file sum < <(awk -v RS= '/(^|\n)Package: ashref-desktop\n/ { for (i = 1; i <= NF; i++) { if ($i == "Filename:") f = $(i + 1); if ($i == "SHA256:") s = $(i + 1) } print f, s }' "$T/Packages")
curl -fsS -o "$T/desktop.deb" "$URL/$file"
[ "$(sha256sum < "$T/desktop.deb" | cut -d' ' -f1)" = "$sum" ] || die "the package does not match the list"
dpkg-deb -x "$T/desktop.deb" "$T/x"
want="$(sed -n 's/^anthropic==//p' "$ROOT/build/requirements.txt")"
[ -d "$T/x/usr/lib/ashref/vendor/anthropic-$want.dist-info" ] || die "the published version does not have anthropic $want"
rm -rf "$WORK/vendor"; mv "$T/x/usr/lib/ashref/vendor" "$WORK/vendor"; rm -rf "$T"
echo "anthropic $want is in $WORK/vendor"
