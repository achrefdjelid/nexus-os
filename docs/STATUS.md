# Status of Ashref OS 4.7.4

What was tested, how, and what was not. Nothing in this file is a promise about hardware it does not name.

The image of this version, built on 26 December 2026:

    ashref-os-4.7.4-amd64.iso    1646790656 bytes
    SHA-256  2f844dff4e308ba307caf7a059a4a5ae50ec8aa603d9904acab9dddba4addd98

The numbers in the table below are those of 1.2.0 unless they say otherwise. Done with 4.7.4, in VirtualBox on Windows (with a workaround for its graphics driver, see "VMware, Hyper-V and GNOME Boxes" below): 462 unit tests, 41 of them left out because the build machine has no desktop and lacks some libraries; the update of the published 4.7.3 to this version, 22 of 22 checks; Settings opened with the new version. The desktop suite was last run with 4.7.3, the security suite, the installer and the attacks on the update channel with 4.7.2.

**Not tested**: any physical computer, and with it real Wi-Fi and Bluetooth adapters, a real USB stick, a real graphics card, a battery, a
real phone, and two monitors of different sizes.

## What is new since 4.7.3

- **"Powered by Achref"**: the maker's name as the maker writes it; the three places read in the built package.
- **Website and film**: every picture taken again at 3840 × 2160 from 4.7.3, whose windows are the same but for that name; the film drawn again, wide and upright. Looked at in Chromium only.
- Nothing else in the system changed, so the desktop suite was not run again; the unit tests and the update of the published 4.7.3 were.

## What is new since 4.7.2

- **The maker's name**: seen in Settings, on its first page and in About, and on the last page of Welcome, in the test machine.
- **System Hub**: opened in all eleven templates; the fault that hid "Recent files" was seen before the repair and in none of them after it.
- **Website**: looked at in Chromium at 390, 768 and 1440 dots, light and dark, English and Arabic. **Not tested in Safari or Firefox, or on a real phone.**
- Nothing else in the system changed, so of the desktop suite only the sections that touch these windows were run again.

## What is new since 4.7.1

- **Sharpness at scales between whole numbers**: a window with stripes one dot wide, photographed from the display itself. 4.7.1 showed 96 to 100 % of its dots neither black nor white at 125, 150 and
  175 %; now it is 0 %. Measured in all templates but Denim, at one to four scales each, at 1280 × 800, 1920 × 1200 and 2560 × 1600.
- **Size of bars, panels and windows**: desktop, Control Center and Settings looked at in all eleven templates, each at one resolution and scale or more (125 to 200 %). Not every combination.
- **Quick Share**: a page in WebKit, the engine Safari is made with, sent and got files and texts unchanged through the new encryption, and ended when the secrets changed. **Not tested with an iPhone or
  any other real phone.** Who only listens in reads nothing; who can change what goes over the network could change the page itself.
- **Reader**: a heavy PDF of 40 pages at 200 % on the virtual graphics card: 1179 pictures in the time in which 4.7.1 showed 575, with 29 % of one processor core instead of 78 %. With drawing in software it is about as fast as
  before. Not measured on a real computer.
- **Memory**: 44 bars were kept in memory after many changes of scale and template, now two, the ones in use. How much 4.7.1 uses on the computer it was reported from, and for what, was not seen: the
  assistant's model on the computer (up to 3 GB) is the largest single part, and is given back after two minutes now.
- **Liquid Glass**: compared by eye with a recording. **Two displays** were not there.

## What is new since 4.7.0

- **Switches**: in Liquid Glass 8 taps out of 8 did nothing before; every tap turned one afterwards. Three taps in each of the eleven templates are part of the tests now.
- **Page with all applications**: its way down was drawn slowed, picture by picture, in Liquid Glass and Atelier. Three fingers were tried with a simulated touchpad; a touchscreen was not there.
- **PDF in Brave**: a heavy file at twice the pixel density ran at 62 to 63 pictures a second instead of 52 to 54, in a virtual machine without a graphics card. Not measured on
  a real computer. Other browsers keep their own viewers.
- **Calculator**: its last row is measured in all eleven templates.
- **Quick Share**: encrypted, with a command-line program in the place of the phone. **Not tested with a real phone**; its browser shows a warning the first time.
- **Speakers of Samsung laptops**: not solved, and nothing was changed for them. It needs the exact model.
- **Graphics driver of VirtualBox**: four times in about an hour of tests it ended the desktop process (vmw_ioctl_command error), which came back by itself after a second. Twice that was in the middle of the
  movement test, where the taskbar then stood still; later runs passed. The published code and the new one were put under the same load, 29 rounds each, without it happening, so its cause is not proven. Real graphics cards use other drivers; none was there.

## What is new since 4.6.1

- **Security Center**: all fourteen sections opened on the running system. A planted unsigned source, a setuid program of no package, a file anybody
  may change and a changed system file were found; an invented firewall event was not believed; the protection stayed after the window was killed. Secure Boot and a security chip
  were not there to be read. See [security](security/).
- **Installer**: seen on every page at 1280 x 800; a long summary scrolls and the window keeps its size. AppArmor on the installed system: 127 profiles loaded, 6 of them enforced; the others are Debian's, which name a program without confining it.
- **Battery**: the virtual machine has none. That 60 pictures a second are chosen, the index waits and updates wait was tested by unit tests and by reading
  the settings; **how much longer a battery lasts was not measured**.
- **PDF**: the Reader paints beside its window; a heavy document of forty pages was scrolled, enlarged and darkened without an error. **Brave's own
  viewer is still heavy**: it paints each frame with the processor (four to five seconds of processor time for ten turns of the wheel through a page
  that needs a quarter of a second as an ordinary web page), and none of its switches changes that. Use the Reader, which is the default.
- **Shadows and corners**: menu, Control Center, dock and widgets seen in all templates, some by day, some by night. The cut letters reported in the file chooser of Quick Share did
  not appear here at five sizes; there is more room above them now.
- **Overview**: with the keys, with and without windows. Four fingers were tried with a simulated touchpad only.
- **Wi-Fi list**: with a simulated adapter. **The Bluetooth list was never seen with an adapter.**
- **Turning off by itself**: the time is worked out and stored; the machine was not left until it turned off.
- **Super key**: it failed in the first run of the suite, as with 4.6.1. It counted only when it was let go within 0.3 s; that is 0.8 s now.

## What is new since 4.6.0

- **Reader**: a document of eight pages was read, shown two pages at a time, turned, darkened, highlighted, saved, and presented over the whole
  screen with its keys. Printing was tried up to its window: the image has no printer service, so it prints to a file only.
- **Open with**: a PDF offers the browser, a C and a CSS file offer Visual Studio Code; made the program for C files with the switch, it opened the
  next one by a double click.
- **Visual Studio Code**: a C file was dragged from Files into its window. Code itself then asks about files it does not trust, and its answer
  "Open in Restricted Mode" is what opens a second window. That window was pulled at all edges for minutes. Below 400 x 270 it went back and forth
  between two sizes; that is corrected. Once, right after its first start, Code reported that its own window had ended ("code 135"); it did not
  happen again in 20 starts, and the reason is not known.
- **Sizes**: stepped through 75 to 125 % and back on a display of 1280 x 800. The choice for a 14-inch laptop is worked out from figures of such
  displays; no laptop was there.
- **Night light**: it starts, changes and stops in the test machine, which has no real display: whether the yellow line is gone has to be seen on a computer.
- **Boot menu, start screen, password of the drive**: seen in VirtualBox at 1024 x 768 and 1280 x 800.
- **Packs**: an installation with Git, Python and Inkscape ticked downloaded them after the first start. The other sets were only checked against the
  archive (they can be installed together, and nothing is removed for them). Blender, Kdenlive and the like were not started.
- **USB**: a virtual stick was in Files after 1.4 s, with the old settings after 2.2 to 2.7 s. A real stick needs some time of its own on top.

## What is new since 4.5.1

- **Lighter and smoother**: measured in VirtualBox on a Windows computer with an RTX 3070, 1280x800 at 60 Hz, with `tests/vm/stalls.py`. Settings
  standing still with its search field in use: from about 450 drawings a second to none. Changing between day and night: from two halts
  of 180 to 280 ms each time to about 30 ms. In Liquid Glass, resizing, moving, scrolling a maximised window and the selection frame
  kept up with the display's 60 pictures a second. The first opening of a menu after a change of template still takes 50 to 170 ms before it moves.
  Left alone, the desktop uses about 1 % of one processor, and the whole system 950 MB of memory after its start.
- **Touchpad**: three fingers and four fingers, up and down, with a simulated touchpad.
- **Screen Recorder**: films asked for with 30, 60 and 120 frames per second hold 30.2, 60.2 and 120.2, made by the processor. The virtual machine's graphics chip has no
  video encoder: that way was tried only up to its refusal, after which the processor took over as intended.
- **Weather, "Use my location"**: asked geojs.io from the test machine and got a town.
- **All templates**: menu, Control Center and all applications by day, Settings by night, seen in pictures.
- **Not tested**: a real touchpad, a display above 60 Hz, video encoding by a real Intel or AMD chip, and the pink square reported in Haven, which did not appear here.

## What is new since 4.5.0

- **All applications on one page**: opened with its button, the keys and a simulated touchpad with three and four fingers, searched, an application
  started by mouse and by keyboard; seen in all eleven templates. Not tested: a real touchpad or touchscreen.
- **Corrections to Liquid Glass**: the icon sets, the buttons of windows, the tabs of Settings and the pairs of templates were seen in QEMU.
- **Updates**: an installed 4.5.0 was updated to this version with its own updater.

## What is new since 4.4.0

- **Liquid Glass**: seen by night and by day in QEMU with 3D acceleration, with the usual applications, panels, both arrangements of
  the bars, and while the mark flows. Not tested: a real graphics card, so how fluid it is on one isn't known from a measurement.
- **Vault**: made, filled, locked, opened again, refused with a wrong password; the file holds none of the words that were put in. The
  encryption comes from a well-known library (python3-cryptography); the vault itself was not checked by anybody independent.
- **Quick Share**: a file, a link and a list went both ways with a browser and a command-line program in the place of the phone; wrong keys,
  other websites and addresses from outside are refused; the firewall closes again when the application is killed. Not tested: a real phone.
- **Recording**: the whole screen with the sound of the computer and the microphone, for half a minute; the film was read back. Not tested:
  long recordings, several displays, the encoder's speed on a real computer.
- **Voice memos**: recorded and played with a tone in the place of a voice. Not tested: a real microphone.
- **Weather**: asked for one town. The service (Open-Meteo) is run by others and may be out of reach.
- **Updates**: an installed 4.4.0 and an installed 4.3.1 were each updated to this version with their own updaters.

## What is new since 4.3.1

- **The name**: an installed 4.3.1 was updated through a copy of its channel with its own updater. After signing out the packages were
  replaced; files, settings, the scheduled backup and snapshots were there afterwards. Going back to a snapshot of 4.3.1 worked as well.
  Not tested: a power cut in the minute while the packages are replaced.
- **Icons**: standard set, sets of the templates, single choices.
- **USB**: a virtual stick was plugged in, opened, removed safely and pulled out.
- **Wi-Fi and Bluetooth**: switched on and off quickly several times with simulated adapters.
- **Crossing lines**: 96 shapes were drawn with 3D acceleration and measured. 95 had a visible line before, none has one now.

## What is new since 4.3.0

- **Offline assistant**: Ollama and a model of 1.7 billion parameters were downloaded through Settings' own code in a machine with 2.5 GB
  of memory. It answered with the network switched off, asked before it ran a command, ran it after "Allow" only, and left nothing behind when it was
  removed. The 3 and 8 billion models were not downloaded. Answers on a graphics card: not tested.
- **NVIDIA driver**: installed, built for the running kernel, started with, and removed again in a machine without such a card. The key for
  Secure Boot was enrolled on the firmware's own screens. Not tested: a real NVIDIA card.
- **Developer pack**: every part was installed; C and C++ were removed again as well.
- **Phone link**: paired in both directions with a program that speaks KDE Connect's protocol; a file, the clipboard and "ring" arrived. Not
  tested: a real phone.
- **Windows**: a window dragged several times in a row stays exactly under the pointer; before, it jumped from the second time on.
- **Fastest rate of a display, low battery**: the rules are covered by unit tests; no such display or battery was there.
- **Sleep**: suspended and woken in a machine with a simple graphics card. With QEMU's virtio card the picture does not come back;
  the system goes on, and its display hangs. Not tested: a real computer.

## What is new since 4.2.1

- **What applications may reach**: a program that tries to open the camera, record, read documents, keys and settings and reach the network is started
  with each limit in turn, with a virtual camera and sound card; Brave and VS Code are opened with limits. Not tested: the camera of a real computer.
- **Snapshots**: on an installed system one is made, a package is added, program files are deleted and settings changed; going back repairs it at the
  next start, and once more from recovery mode. Not tested: a power cut in the middle of going back.
- **Clipboard, notifications, focus**: copied, pasted, grouped, silenced and ended with real programs in the desktop suite.
- **Store**: VS Code from Microsoft's archive and one application from Flathub are installed, opened, limited and removed. The other
  applications on the list were not installed one by one.

## What is new since 4.1.0

- **Workspace**: the desktop suite makes a space with the keyboard, opens it, checks its desktop, its windows, the quiet, the focus timer and
  the minutes counted, and closes it.
- **Web Browser**: the suite tries to open and read the browser's first page from a web site (refused), opens an address from it, and changes
  the template while two tabs are open.
- **Ten templates**: Orbit, Velvet and Skyline are gone and Atelier is the first choice. The update test starts from a computer that used Velvet.

## What is new since 4.0.0

- **Five templates**: Atelier, Denim, Haven, Monolith and Onyx, thirteen in all. The desktop suite opens the applications menu and the
  control center in every one of them. Live blur, which needs a 3D driver, was not looked at with the new ones.
- **Brave** no longer asks to unlock the keyring when it is started from a copied icon or as an installed web application.

## What is new since 3.1.0

- **Every template is built differently**: icons, applications menu, control center, windows, System Hub, Store, clocks and gauges.
- **Desktop icons** can be moved, renamed and sized; the top bar can be arranged.
- **Everyday changes need no password** from an administrator who sits at the computer; accounts, `sudo`, drives and unsigned packages do.
  Settings, Security brings the question back. Anyone at an unlocked computer can make those changes while it is off.
- **No locking and no sleep** by themselves unless a time is chosen in Settings, Power.

## What is new since 3.0.0

- **Seven templates** beside the design of 3.0: Clear Glass, Aurora, Clay, Ember, Skyline, Orbit and Velvet, each with a night and a day.
  The unit tests measure the contrast of the text in each, with every accent colour. The desktop suite switches through all of them
  with a window open and looks for errors in the log.
- The lock screen, the login screen and the text editor follow the template. Live blur, which needs a 3D driver, was not looked at with
  the new templates.

## What is new since 2.1.0

- **A new design** of everything, by day and by night: wallpapers, icons, windows, login, lock screen, boot menu, start-up picture and installer.
- **Studio layout**: a bar at the top, a side panel and a dock. The single taskbar of version 2 is still there as a setting.
- **System Hub**: storage, memory, uptime, network rate, recent files, updates, and the time at the computer, counted locally.
- **Animations**, **Inter Display**, the selection frame and the Store in even rows came with 2.1.0.

## Where the tests ran

Every test ran in QEMU 10.2 with KVM on one x86-64 host. The test machines have 4 virtual CPUs, 2.2 GB of memory, a
virtio disk and virtio graphics **without 3D acceleration**, so the desktop draws with the processor, on a
1280 x 800 screen. A few checks start a machine with the host's 3D acceleration (virgl). **No physical computer and
no other hypervisor was used.** Wi-Fi, Bluetooth, batteries, printers, real GPUs and real firmware are therefore
untested; see the last sections.

## Automated checks on this image

Run with `make test-release`, which keeps a log per suite. The suites operate the system the way a person does
(pointer, keyboard) and read the result back from the compositor, the shell or the disk.

| Suite | What it does | Result |
|---|---|---|
| Unit tests (`tests/unit`) | Logic of search, index, file operations, archives, calculator, calendar, notes, backup, plugins, settings, theme, the assistant (commands in three languages, tools, consent, reminders, the Claude back end against a stand-in server), the update channel and the publisher's repository tool, the security readings and sign-in rules, the installer's layout check, login protocol, the system service's validation and refusals, packaging consistency | 153 tests. On the build computer 140 run and pass and 13 are skipped because they need libraries only the image has. Inside the running image, against the code installed there, 144 run and pass, none skipped; the 9 left out there test the publisher's tool, which needs GnuPG and is not part of the image. Every test passes in at least one of the two places |
| Desktop (`tests/vm/desktop.py`) | Live session: window management, shell, every application, downloads, file chooser, Files, software installation, a second display, sign-out and sign-in | 140 of 140 checks |
| Security (`tests/vm/security.py`) | Kernel protections, what a program without privilege is refused, memory dumps, password guessing at a test account, at the lock screen and at the login screen, the Settings page | 58 of 58 |
| Updates (`tests/vm/updates.py`) | The image reads its published channel; then a running system joins a test channel, announces a new version, installs it from Settings with a password and later through its daily job, and refuses every tampered or wrongly signed copy | 48 of 48 |
| Medium (`tests/vm/medium.py`) | The image's other boot entries and the fallbacks: safe graphics, no display driver, failing compositor, load into memory, medium check, damaged medium | 35 of 35 with BIOS; safe graphics again with UEFI, 11 of 11 |
| Installation, BIOS (`tests/vm/install.py all --firmware bios --from-icon`) | Installer from the desktop icon, first start, login, system service, recovery mode, safe graphics | 75 of 75 |
| Installation, UEFI with Secure Boot | The same with Secure Boot enforced by the firmware | 81 of 81; first start repeated with emptied firmware settings (fallback boot path), 63 of 63 |
| Installation on a USB drive (`tests/vm/second_disk.py`) | A computer whose internal drive holds a system gets Ashref OS on an external USB drive; Secure Boot on | 17 of 17 |
| Installation, Secure Boot and encryption | The same with the system partition encrypted (LUKS2) | 86 of 86 |

Together: 614 checks in virtual machines and 153 unit tests, none failed on this image in the end. The
USB-drive suite needed a second full run: its last step had failed because the test itself had erased the virtual
computer's firmware settings, and the firmware then tried the network before the drive. The test now keeps them.

**A slow power-off, seen once with 1.1.0 and not explained.** In one run of the BIOS installation suite the installed system
had not switched off 30 seconds after the power button, right after signing out. The test then cut the power, and the
last messages were lost with it, so the cause is not known. The same steps were repeated on that image 28 times
with the shut-down messages recorded (two of those rounds from a fresh installation) and it switched off within 1.7
seconds each time; the unchanged suite then passed, as it did for 1.2.0. If a computer hangs while switching off, please report it.

What the suites cover, in the words of their checks:

- **Boot**: BIOS and UEFI; Secure Boot with the Debian-signed loader, enforced by the firmware, and the kernel
  locked down; themed boot menu; the passphrase prompt on the boot splash for an encrypted system; the fallback boot
  path with empty firmware settings.
- **Login and logout**: automatic login of the live session; sign-out to the login screen; wrong password refused,
  right password accepted; settings kept across sessions; lock screen (wrong and right password; killed lock screen
  comes back and the desktop stays covered); text console on Ctrl+Alt+F2.
- **Password guessing** (`security.py`): at a test account through the login screen's own rules, at the real lock
  screen and at the real login screen. Five wrong tries are counted and a right one clears them; after six the right
  password is refused too, before it is even asked for, with the reason and the time left shown; administrator
  prompts are covered; other accounts are not affected; the pause ends by itself after five minutes (the virtual
  machine's clock was moved forward); an administrator's release and a new password set by an administrator end it
  at once; with the settings file removed sign-in keeps working and the security check says "not limited".
- **Kernel protections and memory dumps** (`security.py`): every setting of the table is in force, on the live
  system and on each installed one; a program cannot read or attach to another program's memory but can debug one
  it started; loading a kernel program, reading the kernel log and seeing kernel addresses are refused without
  privilege; a crashing program that asks for a dump leaves none.
- **Updates** (`updates.py`): the image reads its published channel on GitHub Pages and accepts its
  signature; then a running system joins a channel signed with a test key. The desktop's own check finds a newer version and
  announces it; a click on the button in the bar opens Settings; with the password question switched on, Install asks for it, refuses a wrong one,
  installs with the right one, and the desktop asks for a restart. The daily job leaves new versions alone until the
  switch allows it, then installs them. A live system refuses to install and says why. A changed package, a changed index, a repository signed with
  another key and one without signature are all refused; the channel cannot replace a Debian package.
- **Installation on a USB drive** (`second_disk.py`): the internal drive is bit for bit the same after installing and after
  using the new system; the computer starts Ashref OS from the USB drive, another computer starts from it too, and
  without it the first computer starts its old system. The installer **proposes the internal drive first**; the
  external one has to be picked from the list.
- **Windows**: move, resize, maximise, snap to halves, full screen, minimise and restore, switch, workspaces, close,
  move between two displays by shortcut and by dragging, windows return when a display is unplugged.
- **Shell**: applications menu search and start, control center, notifications, clipboard history, light and dark theme,
  volume, screenshot, restart after a crash.
- **Applications**: each of the eighteen opens a window without errors and closes; the browser shows a page and
  saves a download, the terminal runs a typed command, the editor saves typed text and opens the built-in file
  chooser, the media player produces sound, the image viewer and archive manager open the file they are given;
  every Settings page builds; Brave opens a window with its
  sandbox on and is the default for web pages.
- **Files**: create, rename, move to the wastebasket, restore, delete for good.
- **Software**: refresh package lists, search, install, run and remove a package from the signed Debian archive
  through PackageKit (needs internet in the VM).
- **Installed system**: partitions and file systems as chosen, encryption without a key on disk (LUKS2, Argon2id,
  read back with `cryptsetup luksDump`), the installer's layout check in its log without the passphrase, no installer
  or live leftovers, root locked, password hashes, firewall on, kernel protections in force, wrong passwords
  limited, compressed swap, no failed services.
- **System service** (`ashrefd`): firewall on and off needs authentication, rules added and removed, invalid ports
  refused; accounts created, made administrator, demoted, password changed, deleted; the only administrator cannot
  be demoted; system accounts cannot be deleted; automatic updates switched; package repair; every action and every
  refusal in the audit log, no password in any log.
- **Recovery**: recovery mode asks for an administrator, refuses others and wrong passwords, repairs and restarts;
  the safe-graphics entry; a text console with an explanation when no display driver exists or the compositor fails
  at start; a damaged medium is rejected by the medium check.

## Measured

Not measured again for this version.

## Exercised by hand in a virtual machine

Operated in the interface or with a one-off script, each result read back from the system or from a screenshot. These are not
part of the automated suites; most were done on development builds of 2.1.0 and 3.0.0.

- **The update from 1.1.0 and from 1.2.0** to 2.0.0 on an installed system with Secure Boot, from a copy of the signed channel.
- **The taskbar** on all four edges, in its three styles; **Settings > Displays** with two virtual displays, dragged to
  the left, right and above, and the automatic return after 15 seconds.
- **The Store**: Discover, an application's page with pictures fetched live, search, and installing a game with the mouse and a
  password.
- **Screenshot** (choices, area, drawing), **Clock** (its pages), **Reader** (finding text, chapters).
- **The assistant's model**, on the build computer (13th-generation Core i5, 16 threads), not in a virtual machine: both models answered
  in Arabic, French and English through the sandboxed engine. The first words came after 5 to 12 seconds with the small
  model and 3 to 28 with the large one. Facts taken from Wikipedia were right and named their article; without it the small model
  made mistakes about facts, and it is weaker in Algerian Arabic than in the other languages.

The by-hand checks of 1.0.0 and 1.1.0 were not repeated.

## Not tested

- **Any physical computer.** None of these checks ran on one. Graphics drivers, firmware quirks, suspend and resume, laptop keys.
- **VMware, Hyper-V and GNOME Boxes** were not tried. In VirtualBox the released medium shows its desktop with *safe graphics* only; the ordinary
  entry leaves an empty screen. The tests from 4.6.0 on ran in VirtualBox with a workaround for its graphics driver that is not in the image.
- **Wi-Fi and Bluetooth.** The Settings pages drive NetworkManager and BlueZ. In a VM they report "No Wi-Fi adapter
  was found" and "No Bluetooth adapter was found"; joining a network or pairing a device was never possible to try.
- **Battery and power modes.** The VM has no battery and nothing that carries out a power mode; the page says so
  in both cases ("No battery", "Power modes aren't available").
- **Night light.** virtio graphics has no colour table to change.
- **A second physical monitor.** Two displays were tested with a virtual second output only.
- **Brightness of real monitors.** The slider speaks to monitors through DDC/CI or to a laptop's backlight; a virtual screen
  has neither, so only the fallback, dimming the picture, was seen working.
- **The assistant's download inside the system.** The model's address and checksum were checked, and downloading, resuming and refusing a wrong file
  are unit-tested against a local server. A virtual machine with enough memory for the model did not fit on the build computer.
- **The Claude back end with a real API key.** Requests, tool calls, consent, web-search results with sources, the
  screen picture and error messages were tested against a local stand-in for the API, never against the real
  service. Note that the default model, Claude Opus 5.6, needs an Anthropic organisation with 30-day data
  retention, and that requests enable Anthropic's server-side fallback for declined requests. **Ollama** was not
  run either.
- **Arabic and French commands typed into the panel.** The command parser is unit-tested with about eighty
  sentences in the three languages; how right-to-left text looks in the panel was not checked.
- **A channel followed over weeks** and the `--valid-days` expiry.
- **The 3D look on a physical graphics card.** Only QEMU's virgl was used.
- **Installing next to another operating system on the same drive, and manual partitioning.** Only "Erase disk" was tested; the
  installer's "Install alongside" and "Replace a partition" were not. The
  installer's refusal of a manual layout with an encrypted system and no separate `/boot` is unit-tested as a
  decision (which layouts it stops), and its accepting path ran in every test installation, but the refusal was
  never driven through the installer's manual partitioning page.
- **Printing, scanners, webcams, touch screens, screen readers.**
- **Upgrading an installed 1.0.0 through a channel.** 1.0.0 images have no channel. The packages were installed
  by hand over a running live 1.0.0 (see above), not over an installed, encrypted or long-used system.

## Known issues

- Switching off took more than 30 seconds once with 1.1.0, for a reason that was not found (see the note above).
- Windows of programs that do not draw their own title bar (the installer, programs written for GTK 3 or Qt) get a
  plain one from the compositor that does not follow the Ashref OS theme.
- A disk passphrase typed in the very instant its prompt appears can be lost, leaving the prompt empty; typing it
  again works. Seen once, in the automated test described above.
- "1 item copied" stays on screen longer than other confirmations.
- The boot menu's first row reads "Ashref OS GNU/Linux".
- After the update from 1.x the old desktop keeps running, with its old name, until you sign out.
- Names inside the system that programs rely on still say `ashref`: packages, commands, folders, and the live account.
- The compositor logs harmless "compound-option" warnings at start.
- Applications that are open while an update installs keep the old look until they are opened again; the shell
  itself changes at the next sign-in.
- While an account is paused, the lock screen shows the system's own two lines ("The account is locked due to 6
  failed logins.", "(5 minutes left to unlock)") and "Login failed"; only the login screen has Ashref OS's wording.
- When the installer stops a manual layout it cannot start, the partitions that were marked for formatting have
  already been formatted; the installer publishes the layout only while partitioning.

## Limits by design

- Applications are not isolated from your files: a program you run can read what you can read. Since 1.1
  it cannot read another running program's memory. See [ARCHITECTURE.md](ARCHITECTURE.md).
- "Safe graphics" reduces what the desktop asks of a graphics driver; it cannot replace the driver. Debian's kernel
  has no generic display driver, so a card without a driver, or the kernel option `nomodeset`, leads to the text
  console described in [RECOVERY.md](RECOVERY.md).
- Encryption uses LUKS2 (Argon2id) for the system partition with a separate, unencrypted `/boot`. The kernel and
  start-up image on `/boot` are therefore not protected against someone with physical access; Secure Boot checks the
  loader and kernel signatures but not the start-up image.
- The pause after wrong passwords belongs to the account, not to the person typing: someone at the keyboard can
  keep an account paused by typing wrong passwords, five minutes at a time. It slows guessing; it does not stop
  someone who removes the drive, which is what encryption is for.
- With Secure Boot on, the boot loader refuses font files, so the entries of the boot menu appear in its own small lettering.
  The name and the logo are pictures and look the same everywhere.
- Secure Boot works because the Debian-signed loader is used unchanged; the loader's folder on the EFI partition is
  therefore named `debian`.
- NVIDIA cards use the open `nouveau` driver. The proprietary driver is not shipped.
- Software comes from Debian 13's signed archive, Brave from Brave's own. Ashref OS's own packages come from its update channel. 1.0.0 has no
  channel: it needs the two 1.1.0 packages installed by hand once. If the signing key is lost, no update can be published
  for the images that trust it.
