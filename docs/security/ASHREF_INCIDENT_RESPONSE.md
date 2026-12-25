# When something is wrong

## On your computer

1. **Cut the network**: Control Center, Wi-Fi off, or pull the cable. Don't switch the computer off yet if you want to know what happened.
2. **Look**: Security Center, *Events* (signing in, administrator commands, new accounts), *System files* (changed files), *Audit*. Save the
   report to a USB stick.
3. **Change passwords from another device**, the mailbox first.
4. **Go back or start anew**. A snapshot (Settings, Snapshots) takes back an update or a setting. It is no remedy once somebody was root: then
   copy your files, install again from an image whose checksum you compared, and change every password.
5. If the start menu is all that works: *Ashref OS recovery*, see [RECOVERY.md](../RECOVERY.md).

| Sign | Likely meaning | First step |
|---|---|---|
| Many wrong passwords in Events | Somebody guesses at the keyboard | Lock the display by itself, a longer password |
| An administrator command you didn't give | Your password is known | Steps 1 to 4 |
| A changed file under System files that isn't a settings file | A broken drive, or a changed system | Reinstall its package; if it comes back, step 4 |
| An account you don't know | Somebody was root | Step 4 |

## A hole in Ashref OS

Report it through GitHub's private "Report a vulnerability" if it is offered there, otherwise as an issue *without* the details. A correction
goes out as an ordinary signed update with its description in the changelog.

## The signing key is lost or stolen

- **Lost**: installed systems can't be updated through the channel any more. A new key means a new installation. Debian's security updates go on.
- **Stolen**: somebody could sign updates, but must also control the address they come from. Take the channel offline, publish a warning on the
  project's page, make a new key, and deliver its public half in an update signed with the old one while that is still possible.

The key lies encrypted, is never in the repository, and is needed only for publishing.
