#!/usr/bin/env bash
# Every suite behind docs/STATUS.md, one after the other (one virtual machine at a time), each with its own log in
# .work/release-qa/. Prints one line per suite and exits non-zero if any of them reported a problem.
#   tests/release.sh            everything (about 55 minutes)
#   tests/release.sh desktop    only the suites whose name contains the given word
set -u
cd "$(dirname "$0")/.."
LOGS=.work/release-qa; mkdir -p "$LOGS"
suites=(
  "unit|python3 -m unittest discover -s tests/unit"
  "unit-in-image|tests/vm/unit-in-image.sh"
  "desktop|tests/vm/desktop.py"
  "security|tests/vm/security.py"
  "updates|tests/vm/updates.py"
  "medium-bios|tests/vm/medium.py"
  "medium-uefi-safe|tests/vm/medium.py --firmware uefi safe"
  "install-bios|tests/vm/install.py all --firmware bios --from-icon"
  "install-secureboot|tests/vm/install.py all --firmware secureboot"
  "verify-fallback-boot|tests/vm/install.py verify --firmware secureboot --fresh-nvram"
  "second-disk|tests/vm/second_disk.py"
  "install-secureboot-encrypted|tests/vm/install.py all --firmware secureboot --encrypt"
)
failed=0
for entry in "${suites[@]}"; do
  name=${entry%%|*}; command=${entry#*|}
  [ $# -eq 0 ] || [[ $name == *"$1"* ]] || continue
  started=$(date +%s)
  $command > "$LOGS/$name.log" 2>&1; status=$?
  passed=$(grep -c '^PASS' "$LOGS/$name.log"); problems=$(grep -c '^FAIL' "$LOGS/$name.log")
  [[ $name == unit* ]] && passed=$(grep -o '^Ran [0-9]* tests' "$LOGS/$name.log" | grep -o '[0-9]*')
  printf '%-30s exit %d  %4s passed  %2s failed  %4d s\n' "$name" "$status" "${passed:-0}" "$problems" $(( $(date +%s) - started ))
  [ "$status" -eq 0 ] && [ "$problems" -eq 0 ] || failed=1
done
exit $failed
