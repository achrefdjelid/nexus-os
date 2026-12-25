# The outside review of 4.7.0, checked

25 December 2026. Somebody else reviewed 4.7.0 and named suspicions. Each was compared with the source and with a running system (VirtualBox; no
physical computer). What was real was repaired and has a test that fails without the repair. What was not is listed with the reason. The checks were made by
the assistant that wrote much of the code, so this is no independent audit, and it doesn't show that no other fault exists.

## Findings

| # | Severity | Finding | Real? | File | What was done | Checked by |
|---|---|---|---|---|---|---|
| 1 | MEDIUM | Quick Share sends files over the network unencrypted | **Yes** (the window said so) | `src/ashref/core/share.py` | TLS 1.2 or newer, on from the start; a certificate for each address, readable by its owner only | `tests/unit/test_471.py`, `tests/vm/desktop.py daily` |
| 2 | LOW | An old, properly signed state of the update channel could be played back | **Partly**: it is not taken over a newer one, and no older version is installed. But somebody who holds the connection could hide that there is a new version | update channel | Two tests added. An end date in the signed list would close the rest, but computers would refuse every update if nobody signed in time: left to the owner | `tests/vm/updates.py`, part 8 |
| 3 | LOW | A snapshot could be taken for a complete backup | **Partly**: it holds `/boot`, but no databases in `/var`; Settings named only personal files | `src/ashref/settings/privacy_pages.py` | Settings says what is missing | read on the page |
| 4 | MEDIUM | Only 6 of 127 AppArmor profiles are enforced | **True, no fault**: Debian's other profiles only name a program and allow it user namespaces | Debian's `apparmor` | None. Security Center shows both numbers. General confinement would break Debian's applications; limits for single ones are in Settings, Privacy | `aa-status` on an installed system |
| 5 | INFORMATIONAL | The live system loads no AppArmor profiles | **True, by Debian's design** | `apparmor.service` | None; Security Center says it | live and installed system |
| 6 | LOW | A limited application can be started without its limits in a terminal | **True and written there**: "not for a command in a terminal" | `src/ashref/core/guard.py` | None. A person at a terminal has the rights of the account anyway. Flatpak applications keep their limits everywhere | read in Settings, Privacy |
| 7 | HIGH, if it were so | The installer might choose the internal drive by itself | **No**: nothing is chosen at the start, and the summary names the drive | `partition.conf` (`initialPartitioningChoice: none`) | None | two installations of 4.7.0 |
| 8 | HIGH, if it were so | The service with root's rights could be led astray (shell, paths, line breaks) | **Not found**: no `shell=True`, `os.system` or `mktemp`; names and passwords are checked before use, polkit asks for every change | `src/ashref/daemon/ashrefd.py` | None | reading, `tests/vm/security.py` |
| 9 | HIGH, if it were so | Changed, unsigned or foreign updates | **No**: refused | apt with `Signed-By` | None | `tests/vm/updates.py`, parts 3 to 6 |
| 10 | HIGH, if it were so | With an encrypted drive, the key might lie in the readable `/boot`, or memory might be written to the drive unencrypted | **No**: no key is stored and the passphrase is asked for at every start; swap is in compressed memory only, unless somebody asks the installer for more | `partition.conf`, `luksbootkeyfile.conf` | None | `tests/vm/install.py`: "no unlock key is stored on the drive" |

New with this version: PDF files of the computer are read in Brave by PDF.js 2.14 from Debian. That version has a known hole (CVE-2024-4367) that needs `eval`; the page forbids it by its
content security policy and switches it off in PDF.js, too. Scripts inside PDF files are off, websites can't open the page, and it can reach no address on the network.

## Faults outside of security

| Area | Before | After | Status |
|---|---|---|---|
| Switches in Liquid Glass | 8 taps, 0 changes | 6 taps, 6 changes | Repaired, tested in all eleven templates |
| Page with all applications, going down | Taken away by the clock, once with 16 % of the way left; began with a leap | Goes on to the end, begins gently | Repaired |
| Three fingers down on a touchscreen | Also opened the workspaces | Closes the page only | Repaired; no touchscreen was there |
| PDF in Brave, heavy file, twice the pixels | 52 to 54 pictures a second, 1 in 20 later than 35 to 39 ms | 62 to 63, 1 in 20 later than 24 to 25 ms | Better, measured without a graphics card |
| Calculator | Last row cut | Whole | Repaired, tested in all eleven templates |
| Login screen | Always the blue logo | The template's logo | Repaired |
| Built-in speakers of a Samsung laptop | Silent | Silent | **Open**: needs the exact model |

## Limits

- Not tested: any physical computer, a real touchpad or touchscreen, a real phone with Quick Share (a browser may refuse to download from a page with such a certificate; then the switch helps).
- TLS with a certificate nobody vouches for keeps out who listens in, not who stands between the two devices and shows a certificate of his own.
- The desktop's own process ended four times in about an hour of tests, each time with a message of the virtual machine's graphics driver (`vmw_ioctl_command error`), which ends a program itself when the
  machine refuses a drawing command. It was back after a second. Under the same heavy load, 29 rounds each, neither the published code nor the new one did it, so what sets it off is not proven. Real graphics cards use other drivers; none was there to try.
- Findings 6 to 10 of the [audit of 4.7.0](ASHREF_SECURITY_AUDIT.md) remain as they are.
