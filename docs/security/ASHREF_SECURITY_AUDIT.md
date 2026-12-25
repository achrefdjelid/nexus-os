# Security audit of Ashref OS 4.7.0

25 December 2026. The running system was read first, without changing it; then the code of the privileged service, the update channel and the image's
build. The computer was a virtual machine (VirtualBox, legacy BIOS, no security chip). It was not an independent audit: the same assistant that wrote much of the code
made it. No attack was made on any other system.

## Findings

| # | Severity | Finding | Component | Impact | Remedy | Status | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | MEDIUM | Rare network protocols (DCCP, SCTP, RDS, TIPC and nine more) could be loaded by any program | Kernel | Little-used code has had holes that give root | Loading refused | **Corrected** | `modprobe -n -v` answers `/bin/false`; `tests/vm/security.py` |
| 2 | LOW | Page faults could be handed to ordinary programs (`userfaultfd`) | Kernel | Makes known kinds of kernel attacks easier | `vm.unprivileged_userfaultfd=0` | **Corrected** | `sysctl`, compared at each opening of the Security Center |
| 3 | LOW | The emergency keys allowed more than a desktop needs | Kernel | Somebody at the keyboard could dump memory or end programs | `kernel.sysrq=176`: save, unmount, restart | **Corrected** | as above |
| 4 | LOW | The memory layout was random by default, but nothing noticed if that was switched off | Kernel | A quiet loss of protection | Set and compared | **Corrected** | as above |
| 5 | LOW | The Security page called AppArmor "on" in the live system, where Debian loads no profile | Dashboard | A protection was shown that did nothing there | It says so now | **Corrected** | AppArmor section in the live system |
| 6 | MEDIUM | Ordinary applications can read all files of their user | Applications | A hostile program can copy or change them | Flatpak or `ashref-sandbox`; a general confinement would break applications from Debian | **Remains** | By design of a conventional desktop |
| 7 | MEDIUM | The initial ramdisk is not signed or measured | Start | Somebody with the switched-off computer can exchange it, also with Secure Boot | Signed unified kernel images; changes the start, so it needs the owner's consent | **Remains** | `boot/` of an installed system |
| 8 | MEDIUM | A drive that wasn't encrypted when installing can't be encrypted later | Data | A thief can read it | Offered in the installer; converting a drive in use can lose data | **Remains** | Encryption section |
| 9 | LOW | `ashrefd` runs as root with few limits of systemd (`systemd-analyze security`: 7.6) | Service | A fault in it is a fault in root's name | Tighter limits would break apt and dpkg, which it starts; its methods stay few and checked | **Accepted** | `systemd-analyze security ashrefd` |
| 10 | LOW | The display does not lock by itself, and sleep asks for no password | Accounts | Who sits down at the open session can use it | A choice in Settings, Password and lock | **Accepted by the owner** | Audit section, "By your choice" |
| 11 | INFORMATIONAL | The live system has administrator rights without a password | Live medium | None for an installed system | The installer leaves the rule out | **By design** | `/etc/sudoers.d/ashref-live` is absent after installing |

No CRITICAL or HIGH finding was open.

## Looked at and found in order

No account without a password, one account with number 0, root locked. Every software source has `Signed-By`; apt accepts no unsigned archive.
No program with setuid that belongs to no package. No system file anybody may change. Nothing listens to the network. ufw on, incoming refused.
`/etc/shadow` 0640. The service starts no tool through a shell, and refuses callers that aren't at the computer.

## Tools that were considered and left out

| Tool | Why not |
|---|---|
| fail2ban | Nothing listens that could be guessed at over the network |
| auditd | The journal already has the events shown; auditd costs power and memory for a desktop |
| AIDE | `dpkg --verify` answers the same question for the system's files without a database to keep |
| debsecan | Lists many holes without a repair; the waiting security updates are what can be acted on |
| Lynis | Made for servers; its questions that fit a desktop are in the audit |
| A virus scanner | Little use against Linux programs, and itself a large parser with high rights |
