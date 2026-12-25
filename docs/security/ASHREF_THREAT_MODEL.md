# Threat model

## What is protected

The person's files, passwords and conversations; the camera and microphone; the integrity of the system and of its updates.

## Against whom

| Threat | What stands against it | What remains |
|---|---|---|
| Somebody on the same network | Incoming connections refused; nothing listens by default; redirects and source routes ignored | Quick Share listens while a sharing is open, with a key in its address |
| Somebody who changes data on the way | apt's signatures; HTTPS | A stolen signing key: see [incident response](ASHREF_INCIDENT_RESPONSE.md) |
| A hostile web page | Brave's and WebKit's sandboxes; daily security updates | Holes nobody knows yet |
| A hostile file | Parsers from Debian with its updates; archives can't write outside their folder | Applications from Debian open it with your rights |
| A hostile program you started | Can't read other programs' memory, can't become root without your password | **It can read and change your files.** Flatpak limits only what comes from Flathub |
| Somebody at the open session | Nothing by default: the display doesn't lock by itself | By the owner's choice; it can be switched on, and the audit names it |
| A thief of the computer | LUKS2, if it was chosen when installing | Without it the drive can be read elsewhere |
| Somebody with the switched-off computer for an hour | Secure Boot for the kernel | The initial ramdisk isn't signed: it could be exchanged. No measured boot |
| A second, ordinary account | File rights, no access to the system's service without being at the computer and having the rights | |

## Not defended against

Hostile firmware or hardware, holes in the kernel that are not published, a state with time and means, and an administrator who is deceived
into typing the password. No system is completely safe, and this one doesn't claim to be.
