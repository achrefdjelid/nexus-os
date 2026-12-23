#!/usr/bin/env bash
# The unit tests once more, inside the live image and against the code installed there. The image has every
# dependency, so nothing is skipped. Exits non-zero unless the run ends with "OK".
set -u
cd "$(dirname "$0")/../.."
V="tools/vm.py --name unit"
$V start --dev >/dev/null && $V wait || exit 2
$V sh "mkdir -p /mnt/src && (mountpoint -q /mnt/src || mount -t 9p -o trans=virtio,ro,version=9p2000.L ashref-src /mnt/src)"
out=$($V sh "cd /tmp && runuser -u ashref -- env ASHREF_CODE=/usr/lib/ashref PYTHONPATH=/usr/lib/ashref/vendor python3 -m unittest discover -s /mnt/src/tests/unit 2>&1")
$V stop --force >/dev/null
printf '%s\n' "$out"
printf '%s\n' "$out" | tail -1 | grep -q '^OK$'
