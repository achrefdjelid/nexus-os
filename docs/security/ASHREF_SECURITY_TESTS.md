# Security tests

All run on the finished image in VirtualBox, never against another computer. The numbers of the last run are in [STATUS.md](../STATUS.md).

| Suite | What it does |
|---|---|
| `tests/unit/test_security.py` | Rules of the privileged service: every method has a polkit action or is one of three harmless questions, values are refused, no shell |
| `tests/unit/test_470.py`, class `Guardian` | Each kind of fault is planted in an invented system and must be found with its severity; a clean system must give no open finding; password hashes never appear; events forged by an ordinary program are not believed |
| `tests/unit/test_*_safety.py` | Vault, sharing, recording, weather, pinned programs: hostile input |
| `tests/vm/security.py` | On the running system: settings in force, real tries (reading another program's memory, replacing the kernel, a forbidden file), guessing passwords, killing the lock screen, the login screen, the Security Center |
| `tests/vm/updates.py` | A web server with attacks: a changed package, an old index, a wrong key, no signature |

## Security Center on the running system

| Check | How |
|---|---|
| Refused to a program outside the session at the computer | Asked from the test's own account |
| Finds a planted unsigned source, a setuid program of no package, a file anybody may change | Planted, inspected, removed |
| Finds a changed system file | A line added to a licence text, `CheckIntegrity`, file put back |
| Doesn't believe an invented firewall event | `logger` as an ordinary user |
| Rare protocols can't be loaded | `modprobe -n -v` |
| All fourteen sections open without an error | Opened one after the other |
| Protection stays when the window is killed | `kill -9`, then ufw and kernel settings are read |

## By hand

    python3 -m unittest tests/unit/test_security.py tests/unit/test_470.py
    python3 tests/vm/security.py
    python3 tests/vm/updates.py

## Not tested

A real computer's Secure Boot and security chip; attacks by an independent person; fuzzing of the service's D-Bus interface.
