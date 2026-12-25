# Security architecture

How the parts that protect Ashref OS fit together. What was found is in [ASHREF_SECURITY_AUDIT.md](ASHREF_SECURITY_AUDIT.md), what was
changed in [ASHREF_HARDENING_REPORT.md](ASHREF_HARDENING_REPORT.md).

## Layers

| Layer | What does the work | What Ashref OS adds |
|---|---|---|
| Firmware and start | Debian's signed shim, GRUB and kernel, when Secure Boot is on | Reads and shows the state. Never changes keys, firmware or loader by itself |
| Kernel | Debian's kernel, its signed modules, lockdown together with Secure Boot | 35 settings from one table (`ashref.core.security.HARDENING`), compared with what is in force; rare protocols can't be loaded |
| Accounts | PAM, sudo, polkit; root is locked | A pause after wrong passwords; a prompt of its own for administrator rights |
| Privileged work | `ashrefd`, a small service on the system bus | The only part of the desktop that runs as root |
| Applications | AppArmor (Debian's profiles), Flatpak's sandbox, WebKit's and Brave's sandboxes | `ashref-sandbox`, switches for camera, microphone and location |
| Network | ufw on nftables, incoming refused | Rules in Settings and the Security Center |
| Software | apt with signatures, automatic security updates | A signed channel that can only bring packages named `ashref-*` |
| Data | LUKS2, chosen in the installer; swap only in compressed memory | Vault (AES-256-GCM, scrypt), backups, snapshots before updates |

## The privileged service

Windows never run as root. They send a request to `ashrefd` (`org.ashrefos.System1`). For every method the service

1. looks up the polkit action of the method; three harmless questions need none, an unknown method is refused,
2. asks polkit about the *sender*, which answers for a person at the computer and refuses others,
3. checks every value again, whatever the window checked,
4. starts tools with a list of arguments, never through a shell,
5. writes who asked, for what, and the answer into the audit log, except for methods that only read.

## Security Center

`ashref-app security` is an ordinary window without rights of its own. It holds no protection: killing it changes nothing. It reads

| Section | Source |
|---|---|
| Dashboard | `ashref.core.security.checks` |
| Firewall | ufw through `ashrefd`; programs that listen from `ss` |
| App permissions | `flatpak info --show-permissions` |
| AppArmor | `/sys/kernel/security/apparmor/profiles` |
| Secure Boot | the firmware's variable, `/sys/kernel/security/lockdown`, `/sys/class/tpm`, `/proc/sys/kernel/tainted` |
| Kernel | `/proc/sys` against the table |
| Encryption | the block devices under `/` |
| Security updates | the updates page of Settings |
| Vulnerabilities | a simulated `apt-get` run, and the age of apt's lists |
| Privacy | the privacy page of Settings |
| Events | the system's journal, only entries whose sender the journal itself vouches for |
| System files | `dpkg --verify` |
| Backup and recovery | snapshots kept by `ashrefd` |
| Audit | all of the above and `InspectSystem` |

`InspectSystem`, `GetSecurityEvents` and `CheckIntegrity` are the three methods made for it. They read only. They return names, never a
password hash. A reading that fails is shown as failed, not as good.
