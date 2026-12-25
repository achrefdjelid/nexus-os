# What was hardened in 4.7.0

| Change | File | Risk that was weighed | Way back |
|---|---|---|---|
| `kernel.randomize_va_space=2`, `kernel.sysrq=176`, `vm.unprivileged_userfaultfd=0` | `src/ashref/core/security.py`, `/etc/sysctl.d/60-ashref.conf` | Some debuggers and virtual machine monitors use userfaultfd as an ordinary user; QEMU's normal use doesn't | Another file in `/etc/sysctl.d` with a later name |
| Thirteen protocols refused | `/usr/lib/modprobe.d/ashref-rare.conf` | Telephone exchanges (SCTP) and amateur radio (AX.25) need some | An empty file of the same name in `/etc/modprobe.d` |
| Security Center | `src/ashref/apps/security.py`, `src/ashref/core/guardian.py` | It has no rights of its own | Not opening it |
| Three reading methods | `src/ashref/daemon/ashrefd.py` | They tell about the system: only for a person at the computer | |
| A long check of files has its own lock | the same | Otherwise other questions would wait behind it | |

## Evaluated and not done

- **Kernel lockdown by force, `module.sig_enforce`, `init_on_free` and the like on the kernel's command line**: they change the start and can break NVIDIA's
  driver. Secure Boot switches lockdown on with Debian's kernel. They need the owner's consent.
- **io_uring off**: Brave and databases use it.
- **`/tmp` and `/home` without execution**: breaks installers, development and Flatpak builds.
- **DNS over TLS for everybody**: breaks sign-in pages in hotels; it can be chosen in Brave.
- **Tighter systemd limits for greetd and udisks2**: they start sessions and mount drives.
- **Secure Boot keys, partitions, encryption**: never changed by the system itself.

## State

| | |
|---|---|
| **A. Implemented and verified** | Kernel settings, refused protocols, firewall, locked root, pause after wrong passwords, signed sources and channel, the Security Center with its fourteen sections, planted faults are found |
| **B. Implemented, not fully verified** | Secure Boot and security chip readings on a real computer; Wi-Fi, Bluetooth and suspend with the new kernel settings; permissions of installed Flatpak applications (parsing is tested) |
| **C. Not implemented** | Signed or measured initial ramdisk, unlocking by the security chip, encrypting an existing drive, a list of parts (SBOM), confinement of Debian's applications |
| **D. Not supported** | Changing the firmware or its keys, a virus scanner |
| **E. Remaining risks** | Findings 6 to 10 of the [audit](ASHREF_SECURITY_AUDIT.md), unknown holes, a stolen signing key |
