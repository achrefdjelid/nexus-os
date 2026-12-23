# Shared helpers for the Ashref OS build scripts. Source this file; do not execute it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$ROOT/.work"; OUT="${ASHREF_OUT:-$ROOT/out}"; TC="$WORK/toolchain"
SUITE=trixie; MIRROR="${ASHREF_MIRROR:-http://deb.debian.org/debian}"
VERSION="${ASHREF_VERSION:-$(cat "$ROOT/VERSION")}"
export PATH="$TC/usr/bin:$PATH:/usr/sbin:/sbin"
export LD_LIBRARY_PATH="$TC/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
mkdir -p "$WORK/tmp" "$OUT"
log() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }
# Run a command as root of a fresh user+mount+pid namespace. No real root privileges are involved:
# uid 0 maps to the calling user and other ids map to the ranges in /etc/subuid and /etc/subgid.
ns() { unshare --map-root-user --map-auto --mount --pid --fork --kill-child "$@"; }
# Run a command inside a root filesystem tree (must itself be called from within ns).
in_root() {
  local r="$1"; shift
  mount --rbind /dev "$r/dev"; mount -t proc proc "$r/proc"; mount --rbind /sys "$r/sys"
  mount -t tmpfs tmpfs "$r/run"; mount -t tmpfs tmpfs "$r/tmp"
  local status=0
  env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive \
    chroot "$r" "$@" || status=$?
  leave_root "$r"; return "$status"
}
leave_root() { local d; for d in tmp run sys proc dev; do umount -l "$1/$d" 2>/dev/null || true; done; }
# Delete a build tree. If a step failed, host directories may still be mounted inside it, so detach them
# first, refuse to continue if any mount remains, and never cross into another file system.
remove_tree() {
  [ -d "$1" ] || return 0
  leave_root "$1"
  if grep -qF " $1/" /proc/self/mountinfo; then die "something is still mounted under $1; not deleting it"; fi
  rm -rf --one-file-system "$1"
}
