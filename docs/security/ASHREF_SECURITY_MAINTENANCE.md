# Keeping it safe

| When | What | Who |
|---|---|---|
| Daily | Debian's security updates are installed; apt compares signatures | The system |
| Daily | The channel is asked for a new Ashref OS | The system |
| Weekly | Security Center, *Audit*: is anything open? | You |
| Monthly | *System files*: is anything changed? A backup on another drive | You |
| Each version | The [checklist](ASHREF_SECURITY_RELEASE_CHECKLIST.md) | The publisher |
| Each version | Newer Brave and engine for the assistant, by the scripts in `build/` that compare checksums | The publisher |
| When Debian 13 ends (its security support is planned for about three years, then LTS) | A move to the next Debian | The publisher |

## Adding a kernel setting

One line in `HARDENING` in `src/ashref/core/security.py`; the file in `/etc/sysctl.d`, the page and the tests follow from it. Start the image,
use Wi-Fi, sound, Brave, Flatpak and a virtual machine if you have one: a setting that breaks one of them doesn't belong there.

## Adding a method to the service

A polkit action, a check of every value, arguments as a list, an entry in the tests of `tests/unit/test_security.py`. Reading methods belong in
`ROUTINE` so that they don't fill the audit log.
