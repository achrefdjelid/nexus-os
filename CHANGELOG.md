# Changelog

The newest version comes first. What was tested, and what was not, is in [docs/STATUS.md](docs/STATUS.md).

## 4.7.4 (26 December 2026)

The maker's name is written the way the maker writes it, and the website and the film are sharp.

### Ashref OS
- "Powered by Achref" in Settings, on its first page and in About, and on the last page of Welcome. The system keeps its name, Ashref OS.

### Website
- Logos, desktops and windows are sharp on every display: all pictures were taken again in 4K.
- The film was drawn again in 4K from the new pictures.
- The film also comes upright, for phones: the page shows that one on a phone held upright.

## 4.7.3 (26 December 2026)

The system names its maker, and the website is new.

### Ashref OS
- The maker's name in Settings, on its first page and in About, and on the last page of Welcome.
- System Hub shows "Recent files" in Atelier, Liquid Glass, Onyx, Ember, Monolith and Denim again. The card was missing there since 4.4.0.

### Website
- New from the ground up: all eleven logos, a window for each of the twenty-six applications, a film of almost two minutes, and a way to write to Achref.
- Every new version announces itself there: the page reads this list and the newest release.

## 4.7.2 (25 December 2026)

Everything is sharp at every scale, Liquid Glass is clearer, and Quick Share opens on the phone without a warning.

### Display
- Sharp letters, icons and windows at 125 %, 150 %, 175 % and every other scale. The picture of a window was stretched by a part of a dot; now it lies on whole dots. Icons in the dock look the same at rest and under the pointer.
- The whole desktop follows the scale: bars, side panel, widgets, Control Center and windows take less room when the display has fewer points, and a window never opens larger than what the bars leave.
- No more rectangles with hard edges behind the dock and the widgets after the scale or the resolution was changed.
- Settings, Displays marks the scale that suits each display with "(recommended)".

### Liquid Glass
- Made anew: thin bright rims, a stronger blur behind panels, wide capsules for sound and brightness that fill with white, and what is on is solid white with a coloured sign. Switches have a white capsule that turns to glass under the finger. The mark on the chosen key is a quiet capsule, and glass only while it moves.

### Quick Share
- The page opens without "This connection is not private". It encrypts by itself, with a key that is in the QR code and never goes over the network. The six digits work as before.
- When encryption is switched, or the window is closed, a page that is still open on the phone ends at once and says so; a refresh doesn't bring it back.

### Speed and memory
- Reader: scrolling a heavy PDF moves finished pictures instead of painting them again.
- The bars, panels and widgets that were replaced after a change of scale or template stayed in memory. They are given back now.
- The assistant's model on this computer gives its memory back after two minutes without a question, not five, and System Monitor calls it by its name.

### Corrections
- Settings in Liquid Glass marked an area nobody had pointed at when it opened under the pointer.

## 4.7.1 (25 December 2026)

Taps, swipes and PDF files answer as they should, and Quick Share is encrypted.

### Corrections
- Liquid Glass: a tap on a switch, Wi-Fi for one, did nothing; only pulling it worked. The drop grew under the finger, and that was taken for a pull. Every tap turns it now, in all templates.
- The page with all applications goes down in one movement to the bottom. It vanished on the way when the computer was busy, and began with a leap. On a touchscreen three fingers down opened the workspaces at the same time; they only close the page now. Four fingers up show the workspaces.
- PDF files opened with Brave are shown by PDF.js (by Mozilla, Apache License 2.0, from Debian), which paints a page once and then only moves it. "Open in Brave's viewer" in its menu goes back. PDF files on websites still use Brave's own viewer.
- Calculator: the last row was cut in half in most templates.
- The login screen shows the logo of the template in use, not always the blue one.

### Security
- Quick Share encrypts what goes over the network (TLS 1.2 or newer). The phone warns once, because the computer makes its certificate itself; the window says what to press. It can be switched off there for a phone that refuses the page.
- Settings says what a snapshot does not contain.
- An outside review of 4.7.0 was checked point by point; what was real and what was not is in [docs/security/ASHREF_AUDIT_4.7.1.md](docs/security/ASHREF_AUDIT_4.7.1.md).

### Not solved
- The built-in speakers of some Samsung laptops stay silent. They hang on an amplifier that Linux has to be told about for each model; for some there is no driver in the kernel yet.

## 4.7.0 (25 December 2026)

A Security Center, a new installer, a quieter battery, and many things that were rough are smooth.

### Installer
- The installer has a new face after the template Haven, like the boot menu and the start screen before it: white and quiet, every step with its number or a check mark, one warm button for what comes next, a rounded window, new pictures.

### Security
- Security Center is a new application with fourteen sections: dashboard, firewall, what applications may reach, AppArmor, Secure Boot, kernel, encryption, security updates, known holes, privacy, events, the system's files, backup and recovery, and an audit whose report can be saved. Every line is read from the running system. It shows no score, and it says when something could not be read.
- The system service answers three more questions for it: how the system stands, what has happened, and whether its files are unchanged. They only read, and only for a person at the computer.
- Three more kernel protections, and thirteen network protocols nobody uses on a desktop can't be loaded any more.
- What was looked at, what was changed and what remains is written down in [docs/security](docs/security/).

### Battery
- On battery, a laptop's own display runs at 60 pictures a second, the assistant's index waits, and updates of applications wait for the charger. The first can be switched off in Settings, Displays. An NVIDIA chip with NVIDIA's own driver may sleep while nothing uses it.

### Settings, display and power
- Settings is sorted into eleven groups, each about one thing.
- No password after the display was off, after sleep or after a restart; each can be switched on. The computer can turn itself off after a time you choose.
- The night light has its own small program and changes the colour without a line on the display.
- The windows for restart, shutting down and updates are new.

### Sound
- In VirtualBox the system was silent from its start on, and recorded nothing. The sound system waited for a position the virtual chip gives only after its first interrupt.

### Desktop
- Shadows had square corners at the edges of lists, and in glass templates a second shape with hard corners stood behind panels, widgets, the dock and windows. Both are gone in all templates.
- Four fingers up show all workspaces also when nothing is open. Windows there have names and a button to close, a click beside them goes back, and they come back in one movement.
- Wi-Fi and Bluetooth in Control Center have an arrow that lists what is near.
- The weather widget is new, and so are the sliders of Liquid Glass.

### Files and programs
- Source code has the logo of its language as its icon.
- Open with offers only programs that suit the file; the others are one press away.
- Terminal: colours, font, size, cursor, transparency and space can be chosen, with a preview.
- Reader paints its pages beside the window, so that scrolling a heavy PDF no longer waits for them.

## 4.6.1 (25 December 2026)

Files open with the program you choose, a laptop's small display gets words of a readable size, and the start has a new face.

### Files and programs
- Open with: every program that suits a file is offered, the browser for a PDF as well as the Reader, Visual Studio Code for source code. A search field finds all others, and "Always open this type with it" keeps the choice. It is in Files, on the desktop, in a file's properties, and in Settings, Applications.
- About fifty kinds of source code, C, CSS, Python and the others, each have a type and an icon of their own, in all templates, also while the file is still empty.
- Reader: presentation over the whole screen (F5) with a timer, a black or white page and page numbers to type; two pages side by side, turning, fitting to width or page, pictures of all pages and the chapters at the side, paper in white, warm or dark, highlighting, saving, printing.

### Display
- The size of everything follows the display: on a 14-inch laptop words and windows are larger from the first start. Super + Plus and Super + Minus change it, Super + 0 goes back to the automatic size; it is also in Control Center and in Settings, Displays.
- Night light changes the colour of the whole display evenly within a second, on and off. A coloured line appeared first; it did not appear in the test machine, so please look at it on yours.

### Start
- The start screen and the boot menu are new, both after the template Haven: its arch, its lamp and its logo.
- The installer has two new pages, a Developer pack (Git, GitHub, Visual Studio Code, Code::Blocks, C and C++, Python, Node.js, Java, PHP, Go, Rust, Docker, databases) and a Designer pack (GIMP, Inkscape, Krita, Blender, Scribus, darktable, Kdenlive, FontForge). What you tick is downloaded after the first start. Both are also in the Welcome tour and in Settings.

### Corrections
- A window that was made smaller than its program allows, Visual Studio Code for one, went back and forth between two sizes for as long as its edge was pulled. It now stops at the smallest size.
- Files: a file could be dragged only when it had been selected before; otherwise a selection frame was drawn, or another file came along. Every file can be dragged at once.
- When the size of everything went back to 100 %, GTK took the display for half its size: the dock was cut off, and widgets were missing. The bars now follow every change of the display.
- Control Center: the line with the battery, or "Local account", was sometimes missing under the name.
- Super + Down while no window was in use ended the desktop. It no longer does.
- A USB stick shows up at once: the kernel waited a second before it looked at it, and the desktop waited until all of its parts were ready.

## 4.6.0 (24 December 2026)

Everything moves more easily, Settings can be read from a chair, and the screen recorder has a speed and a quality to choose.

### Lighter and smoother
- A blinking cursor in a search field made GTK draw the whole window without a pause, about 450 times a second in the test machine. In Settings, the menu and the page with all applications nothing is drawn any more while nothing moves. The cursor stands still for that.
- Day and night: Settings answered two or three tenths of a second late each time, because the pages out of sight were restyled, too. They are not any more, and the new wallpaper fades in within a third of a second.
- The menu and the page with all applications are built once and kept, not anew at every opening.
- Settings prepares the other pages of an area while nobody waits, so that going from tab to tab only shows them.
- Liquid Glass: the glass reuses its pictures, draws only what has changed, and has a shorter way where it is flat. The drop follows the pointer faster, keeps its size on the page with all applications, and goes along when a window is resized.
- The frame for selecting on the desktop is drawn by itself and no longer lays out the desktop for every movement.

### New
- Screen Recorder: 30, 60 or, on a display that shows as many, 120 frames per second, and a quality: small file, good or best. A graphics chip with a video encoder makes the film where its driver allows it; otherwise the processor does, with less work than before.
- Weather: "Use my location" finds the town of your internet address. geojs.io is asked for it, and only when you press the button.
- Touchpad: three fingers up show all applications, four fingers up show the open windows side by side.

### Corrections
- Settings: larger words, pictures and rows; in a large window every application shows them larger still.
- The search field in the bar lights up as a whole.
- Control Center: the tiles say what is on: Light mode or Dark mode; Performance, Balanced or Power saver.
- Templates and Wallpapers: the cards of the last row are as large as the others.
- Workspace: starting and stopping the focus timer no longer builds the page anew, another length shows at once, and the list of applications to add opens at once.
- Assistant: when it is stopped while it waits for your yes, its question goes away as well. Pressing Allow there did nothing, but said "Allowed".
- Dock: it stayed as long as it was when it appeared, so the icon of an application that is not pinned was hidden behind its end. It grows and shrinks with its icons now.
- A pressed application on the page with all applications no longer shrinks. A pink square was reported there in Haven; it did not appear in the test machine, and what was drawn at that moment is gone.

## 4.5.1 (24 December 2026)

A page with all applications, and corrections to Liquid Glass after its first use on a real computer.

### All applications on one page
- Nine dots beside the A in the dock and the taskbar open a page over the whole screen: every application with a large icon, in pages, with a search field on top.
- Three or four fingers pushed up on a touchpad open it, pulled down they close it. Super + Shift + A does the same. With a mouse, a click beside the icons closes it.
- An application can be dragged from there to a bar or the desktop, as from the menu. Settings, Personal, Dock and taskbar hides the nine dots.
- On a touchscreen three fingers up now open this page as well; all windows are still on Super + Tab.

### Corrections
- Settings, Icons: in Liquid Glass the choice "Ashref OS" changed nothing, the glass icons stayed. Now it shows the icons of Ashref OS there, too.
- Liquid Glass: the buttons that close, minimise and enlarge a window, and the menu button, were circles within circles. They are small plain squares now.
- Liquid Glass: the capsule with the tabs of a Settings page was crossed by a line and cut by the page below it, and at its side in a narrow window.
- Settings, Templates: since the eleventh template each one filled the whole width. They stand in pairs again, and stay in the middle of a large window.
- Settings opened with the name of a page that doesn't exist showed an empty window; it shows the first page.

## 4.5.0 (24 December 2026)

A template made of real liquid glass, a password vault, the weather, files to and from the phone, screen recording and voice memos.

### Liquid Glass (Settings, Personal, Templates)
- An eleventh template. Panels and the dock are drawn as pieces of glass by the graphics card: they bend, magnify and brighten what lies behind them, split its colours at the rim, and carry a light that follows the pointer.
- The mark on what is chosen is a drop. It flows from icon to icon, from application to application and from tab to tab, stretches on the way and settles.
- Without 3D acceleration, or with "Transparency and blur" on Reduced, the same shapes are drawn without the bending.

### New applications
- **Vault**: passwords and API keys, encrypted on this computer (AES-256-GCM, the key made from your password with scrypt). Makes strong passwords, warns of weak and repeated ones, takes over the list a browser saves (CSV), makes encrypted copies. What you copy leaves the clipboard after 30 seconds. **Nobody can open a vault without its password, so there is no way back if you forget it.**
- **Weather**: now, the next 24 hours and the week, with a sky that shows it. Also as a widget on the desktop and in the bar. What you type in the search and the position of the town you choose go to Open-Meteo, without an account; nothing is asked before that.
- **Quick Share**: files, photos and text between this computer and a phone on the same network. The phone needs no app: point its camera at the code. The door is open only while the window is, and only for the local network. **It isn't encrypted on the way**, so use it in networks you trust.
- **Screen Recorder**: the whole screen or a part of it, with the sound of the computer, the microphone, or both. A red sign in the bar shows the time and ends it. Super + Shift + R.
- **Voice Memos**: record, listen, rename.

### Better
- An application that was installed in the Store puts its icon on the desktop by itself. It can be switched off in Settings.
- Applications can be dragged to the dock, the side panel and the top bar, from the menu, the desktop or another bar. When a bar is full, the new one takes the place of the one it is dropped on.
- The desktop needs much less of the processor when nothing happens, and windows open sooner: an invisible part of the desktop kept all panels being arranged again and again.

### Fixed
- "Install" in the Store sometimes did nothing, or didn't show that it was working.
- Progress bars and meters showed small pieces at their beginning and end, also at 0 %.
- The rectangle with lines at its four sides while an icon was dragged over a bar.
- Shadows, edges and corners in several templates.
- On a low display the last desktop widget was cut off; now the least important one is left out.
- The Welcome window could be higher than the screen, with its buttons below the edge.

## 4.4.0 (23 December 2026)

New icons for every application, the name Ashref OS everywhere, USB sticks that announce themselves, smoother panels, and Wi-Fi and Bluetooth that answer at once.

### Icons
- A new set of icons for all applications, folders and the Trash. It is the standard with every template; every template keeps its own logo.
- Settings, Personal, **Icons**: use these, or the icons each template brings, or choose the icon of a single application, also from a picture of your own.

### USB sticks and drives
- A stick or drive that is plugged in is announced with its name and free space, and "Open" leads straight to it. "Safely remove" says when it can be pulled out. Settings can switch this off.

### Smoother
- All panels open and close with one and the same movement, the one windows have.
- Minimising is slower. Settings, Personal, Animations offers its length, and whether a window goes to its icon in the dock, fades in place, or neither.
- Pages of Settings open faster.
- **Fixed**: thin crossing lines behind buttons and in the Store while the pointer moved, and a square shadow behind the round corners of the Store's large picture.

### Wi-Fi and Bluetooth
- Their pages look for networks and devices by themselves as soon as they are open, and again every 30 seconds.
- The switches in the control center and in Settings change at once and can be switched back at any time. **Fixed**: after switching Wi-Fi or Bluetooth on in the control center it could not be switched off there.

### One name
- The project, the image, the packages (`ashref-*`), the commands (`ashref-…`), the folders and the application ids are called Ashref OS as well. Earlier versions still used another name there.
- A computer with an earlier version is updated as usual. When you sign out or restart afterwards, it takes about a minute longer, once, while the packages are replaced. Files, settings, snapshots and backups are taken over.

## 4.3.1 (23 December 2026)

An optional assistant that works without internet, NVIDIA's driver with one press, a developer pack, a link to your phone, and smoother displays.

### Offline assistant (Settings, Apps, Assistant)
- With **Ollama**, on this computer. It is **off until you turn it on**, and you can switch it off or remove it completely at any time.
- The page looks at the memory and the graphics card first: under 8 GB it advises against it, from 8 GB it suggests a model of 1 to 3 billion parameters, from 16 GB one of 8 billion. What will be downloaded, engine and model, is shown before anything starts.
- After the download it works without internet. It sees nothing of your files except what you allow, and answers only on this computer.
- It can suggest a command. The whole command is shown, and **nothing runs before you press Allow**.
- Claude with your own API key, the small built-in model and plain commands without any AI stay as choices. A new system now starts with plain commands; whoever uses the built-in model keeps it.

### At the first start
- The Welcome tour offers, each with one press and each optional: the **developer pack** (Git, Visual Studio Code, Docker, Python, Node.js, C and C++), the **NVIDIA driver** where there is such a card, and the offline assistant.
- It then asks whether you would like a **short tutorial**. Every tip has a "Try it" button, and "Skip" ends it. The Welcome app shows it again.
- All of this is in Settings as well: Apps, Developer; Devices, Graphics; Apps, Assistant.

### NVIDIA driver (Settings, Devices, Graphics)
- One press installs NVIDIA's own driver: a snapshot is taken first, the driver is built for this computer, and one press brings the free one back.
- With Secure Boot on, the page shows a code and the steps for the blue screen that asks for it at the next start.
- Cards the driver no longer or not yet supports are told apart, and stay with the free driver.

### Phone link (Settings, Connections, Phone)
- **KDE Connect**: files, clipboard, battery and "make it ring", over your own network, with a guide in four steps. The firewall opens its ports to home and office networks only, and closes them when you remove it.

### Displays, windows, Settings
- **Every display now runs at the fastest rate it offers**, whatever that is. Many monitors ask for 60 Hz although they can do 75, 144 or 200, and then Brave and everything else moved at 60. A rate that doesn't work is undone, and one you chose yourself is left alone.
- **A window you take by its title bar stays under the pointer.** From the second move on it used to jump back to an older place as soon as it was dragged: the window toolkit and the compositor misunderstood each other. That is repaired for every program. Windows no longer bend either; Settings, Personal, Animations turns it on.
- The tabs and the templates in Settings use the whole width of the window.
- The boot menu waits 30 seconds before it starts Ashref OS by itself; it was 3.
- The Store waits its turn while something else is being installed, instead of giving up with an error.
- Six symbols that were missing in some places are there now.

### Laptops
- Three fingers sideways on a touchpad change the workspace and follow your hand. On a touchscreen, three fingers up show all windows and down all workspaces.
- When the battery runs low there is a message, and the power saver takes over until the charger is connected.
- A desktop computer no longer shows battery settings. Super + P opens the display settings.

## 4.3.0 (23 December 2026)

See and decide what each application may reach, go back when an update goes wrong, a clipboard with a memory, notifications in groups with a focus mode, and VS Code, Discord, Steam and many others in the Store.

### Privacy (Settings, Privacy)
- One page shows which applications may use the camera, the microphone, your files and the internet, and which used the camera or the microphone in the last two weeks.
- Each of the four can be switched off for each application. Files have a middle way: only the Downloads folder. The limit is real: the application then runs in a container that does not have the thing. It counts from the next start of the application, when it is started from the desktop.
- The camera and the microphone can be switched off for the whole computer.
- A red sign in the bar says when something uses the camera or a microphone, and what.

### Snapshots (Settings, System, Snapshots)
- Before every update and before important changes the system keeps a snapshot of its programs and settings, at most one an hour. You can make one yourself, see what going back would change, and go back: the computer does it at the next start.
- It also works when the desktop does not start any more: "Ashref OS recovery" in the boot menu, "Go back to a snapshot".
- Your own files are never touched. Those are what the Backup application is for.

### Clipboard (Super + V)
- Everything you copied is listed: text, links, pictures and files, with a search. Choosing one pastes it where you were writing.
- What you pin stays, also after a restart. Everything else is forgotten when you sign out, and passwords marked as such by their program are never kept.

### Notifications and focus (Super + N)
- Messages are grouped by application; the same message twice is counted, not repeated.
- Focus: Do not disturb, Work, Study and Play, each with the applications that may still interrupt and those that wait until you are done. For a while, until you end it, or by a timetable. Afterwards one message says what you missed.
- For each application: normal, silent or off. Nothing pops up over a film or a game in full screen.

### Store
- **Visual Studio Code** and **Google Chrome**, straight from their makers' own signed archives. The archive is added when you install the program and goes when you remove it.
- More than sixty applications from Flathub: Discord, Telegram, WhatsApp (ZapZap), Spotify, Steam, Heroic, Prism Launcher, ONLYOFFICE, Obsidian, Zoom, PyCharm, IntelliJ IDEA, Android Studio, Postman, DBeaver, Godot, Zed and others. Each page says whether its maker or volunteers packaged it. They are installed for you alone and updated daily.
- New shelves "Popular in 2026" and "Programming".

### Repaired
- Signing in soon after signing out could show a black screen for up to a minute and a half, when a service of the last session did not end. It now gets 3 to 15 seconds.

## 4.2.1 (23 December 2026)

- Things that appear in the bar, such as the key "Update", could be seen but not pressed for up to a minute, in templates whose bar is made of pieces or has no background (Atelier and others). They can be pressed at once now. Earlier versions had this fault too.

## 4.2.0 (23 December 2026)

A place for your work and your studies, a new design for the system's own browser in every template, and a clean-up of the templates.

### Workspace, a new application
- Make a space for work, study, a project or home. Each has its own desktop, and **Open** starts everything that belongs to it: applications, files, folders and web pages. Close puts it all away again.
- Every space has a list of tasks, notes, a focus timer with breaks, and shows how much time you spent in it on each day of the week. If you wish, notifications keep quiet while you are in it.
- The bar shows the space you are in and the minutes left on the timer. The search and the assistant open spaces too ("open study workspace").
- Everything stays on this computer.

### Web Browser
- The system's own browser is designed anew, and differently in each template: tabs at the side, in a tray, as chips, slabs, lenses, one capsule, bubbles, blocks, or at the foot of the window.
- A first page of its own, with a search field, your bookmarks and most visited sites, and your workspaces. No web site can open it or read it.
- Tabs can be dragged into another order, duplicated, moved to a new window, and closed with the middle button.
- Brave is still the browser that opens links.

### Templates
- **Orbit, Velvet and Skyline are gone.** Whoever used one of them gets Atelier; all other settings stay.
- **Atelier is the design a new system starts with**, and comes right after Ashref. Whoever never chose a template gets it too; Settings, Personal, Templates brings any other back.

### Corrected
- Square corners and cut-off shadows behind small fields and round keys, for example "Show numbers" under Displays and the keys at the top in Onyx.
- The keys in the bar (assistant, sound, network and others) have a plate only while they are pressed or their panel is open.
- After a change of template the keyboard stays with the window you are using.

## 4.1.0 (23 December 2026)

Five new templates, so there are thirteen now. Each is a system of its own like those of 4.0: its own icons, applications menu, control center, windows, System Hub, Store, side panel, clock, gauge, chart and wallpapers, by night and by day. The eight older ones have not changed.

### Templates
- **Atelier**: plaster in the light of a window, only greys and black. Raised cards and sunken trays, a clock with Roman figures, round signs that lie over the end of a pill, standing sliders in wells.
- **Denim**: everything pressed out of one pale sheet, with a single denim blue. Round keys instead of lists, a blue tray with the date in a thick frame, thick capsules for sound and brightness.
- **Haven**: the calm white panel of a house. A large title, rooms as chips, a card with a small switch for every device, one warm amber light, and a taskbar at the foot.
- **Monolith**: thick white slabs before midnight blue, one of them black, with electric blue. The applications menu is a stack of slabs with tabs that stick out at its side.
- **Onyx**: clear glass with bright rims before a blue haze, and round lenses of white frost and polished black.
- Control centers can have standing sliders: thick columns for sound, every display and the microphone.
- On a small screen the applications menu is never higher than the room there is for it.

### Brave
- The window that sometimes asked for a password or key when Brave opened ("Unlock Keyring") came from this system, not from you: after an automatic sign-in the keyring is still locked. 4.0.0 ended it for the menu, the dock and links; now it no longer comes either from a Brave icon copied to the desktop or from web sites that Brave installed as applications.

## 4.0.0 (23 December 2026)

Every template is now a system of its own: other icons, another applications menu, another control center, other windows, clocks and cards, not only other colours. Desktop icons can be moved, renamed and sized, and everyday changes no longer ask for the password.

### Templates
- Seven new sets of icons, each drawn in the material of its template: clear glass, pastel bubbles, moulded clay, smoked amber, small landscapes, neon edges, black and mauve.
- Settings, the Store and Files are built differently in each: a list at the side, one capsule of words, floating bubbles, standing blocks, a bar of round keys at the foot, tabs above the page, a rail with names, a list that fades out.
- Each has its own applications menu, control center, System Hub, side panel, application cards, clock, storage gauge and chart, and its own arrangement: Skyline has its bar at the top and no dock, Clay a full bar at the bottom, Clear Glass a dock and separate glass pieces.
- The design "Ashref" stays as it was.

### Desktop
- Icons can be **moved** freely and stay where you put them. Settings, or a right click on the desktop: Large, Medium or Small icons. The frame round an icon follows its size, and icons begin close to the edge.
- Files and folders can be **renamed** on the desktop with F2 or a right click. A new folder or file asks for its name at once.
- The **top bar** can be one bar, separate boxes, or have no background; logo, name, search, bell and clock can each be chosen, and the bar can hide by itself or be switched off. Right click on it, or Settings, Personal, Dock and taskbar.
- The bubble with the name no longer appears over the dock and the taskbar.
- Your own logo stands where the picture of the face and the plants were.
- One typeface for the whole system, from the boot menu to the applications: Quicksand, wide and round, with Vazirmatn for Arabic.
- The mouse wheel moves pages smoothly in all windows of the system.

### Passwords, locking and sleep
- Updates, software from the Store, the firewall, network and clock no longer ask for the password when an administrator of the computer changes them at the computer itself. **Anyone who sits at your unlocked computer can then change them too.** Settings, System, Security, "Ask for the password before changes" brings the question back.
- Still asked for: accounts and passwords, commands run with `sudo`, formatting drives, and software whose signature is unknown.
- The screen no longer locks by itself. Sleep and screen-off are choices in Settings, Devices, Power: 5, 10, 15, 30 minutes and more, or Never. Never is the default for sleep.

### Brave
- Draws directly on the desktop's display protocol and, with a known graphics driver, on the graphics card.
- No longer asks for the password of the keyring. If your keyring was locked, Brave starts to keep its own key: you may have to sign in to web sites once more, and passwords it had saved under the old key may not be shown.

### Updates
- A progress bar with the percentage while an update is downloaded and installed. It works from the update after this one on, because the present one is still installed by the old version.

## 3.1.0 (23 December 2026)

Seven new templates beside the design of 3.0. A template is a whole design: colours, glass, icons, wallpaper, corners, typeface and the arrangement of the desktop. Choose one in Settings, Personal, Templates; it changes at once, without signing out.

### Templates
- **Ashref**, the design of 3.0, stays as it is and stays the default.
- **Clear Glass**: transparent glass with bright rims on pale grey, and one quiet blue.
- **Aurora**: milky glass with mint, lilac and peach glowing through its edges.
- **Clay**: matt moulded blocks in sage, slate and lilac, with keys that go down when you press them.
- **Ember**: smoked amber glass in front of a warm lamp, with white pills and orange switches.
- **Skyline**: frosted grey glass over a small town in the evening, with white keys and sky blue.
- **Orbit**: deep navy glass with a line of blue light along every edge.
- **Velvet**: black cards on mauve smoke, with outlined keys and a soft purple light.
- Every template has a night and a day, a wallpaper for each, and a set of icons in its own colours.
- What you change in a template (colour, wallpaper, typeface, dock) stays with that template. "Reset" puts it back.

### Around it
- The lock screen and the login screen follow the template, and so do the text editor, the terminal and the charts.
- The first-run tour begins with the choice of a design.
- The assistant changes it too: "template orbit", "قالب ember".
- Seven new accent colours, one for each template.

## 3.0.0 (23 December 2026)

A new design from the wallpaper to the last icon: soft slate, teal and lilac, raised cards, a bar at the top, a side panel and a dock. New: System Hub, which shows how your computer is doing at a glance.

### The desktop
- **Studio layout.** A floating bar at the top (menu, workspaces, search, notifications, status, clock), a side panel with your picture
  and the places you go to most, and a dock with your applications. The side panel is wide on large displays and a rail of icons
  on small ones.
- The layout of version 2 is still there: Settings, Personal, Dock and taskbar, Desktop: Taskbar. The side panel can be at the left or
  right, wide, icons only or hidden; the dock at the bottom, left or right.
- Maximised windows keep the same margin on every side and their round corners.
- New look by day (the default) and by night, new accent colour "lagoon". If you chose a style, a colour or a wallpaper of your own,
  it stays as you chose it.

### System Hub
- A new application: storage, memory, uptime and network rate, the memory by what uses it, your recent files, the state of
  updates, and how long you were at the computer on each day of the week.
- The time at the computer is counted in minutes, on this computer only. Settings, Personal, Desktop switches it off and deletes it.

### Pictures
- Every icon is drawn anew as a soft moulded object in the colours of the system: applications, folders, files and drives.
- Four new wallpapers: a wall of rounded shapes with plants, by day, by night, at dusk and in mist. The earlier ones are still there.
- A figure with headphones stands in for you until you choose a picture of your own in Settings, Personal, Account.

### Windows
- Settings, Files, Store and Notes have a deep blue list at the side. Buttons, fields, cards and switches are softer and larger.
- The login and lock screens, the start-up picture and the installer follow the new look.

## 2.1.0 (22 December 2026)

Everything moves now, and every movement has its own switch in Settings. New typeface, new icons, new wallpapers, a Store in even rows, a new Settings window, and a selection frame on the desktop.

### Animations
- Windows grow and shrink when they open and close, fly into their taskbar icon when minimised and come back out of it, and
  glide when they are maximised or put to a side. Menus, the Control Center and notifications slide in and out.
- A taskbar that hides itself slides away and back instead of disappearing. Its icons arrive and leave with a movement.
- New page: Settings, Personal, Animations. One switch for everything, one speed for everything, and a switch for each kind of
  movement: opening and closing (zoom, fade, fire or none), minimising, maximising, elastic windows, workspaces, the overview, the
  window switcher, the taskbar, menus, notifications, the desktop, the wallpaper, buttons and pages.
- Movements take the same time on every display and no longer need a 3D driver. Only blur, elastic windows and the cube do.

### Look
- The interface is set in Inter Display, the letters of the Ashref OS identity, a little heavier than before. Typeface, size, weight and
  sharpness can be chosen in Settings, Personal, Appearance.
- All icons are drawn anew: plain, flat and recognisable, sharp at every size. Folders look like folders, and files show their kind
  (PDF, DOC, XLS, ZIP, C, PY and so on).
- Six new wallpapers of mountains and plain colours. The earlier ones are still there.
- One simple rounded corner everywhere, and no more glow around things.

### Desktop
- Dragging over an empty place draws a frame that selects files, as in Files. Selected files can be opened, moved, dragged or
  thrown away together; Ctrl+A, Delete and Escape work.
- Pictures on the desktop show themselves instead of a general icon.

### Store
- Every application has the same card with a wide Install button, four in a row, in every category and on the first page.
- New short descriptions, written for this Store, for the 179 most wanted applications, which also come first.

### Settings
- A new window: six areas at the side, their pages as tabs above the content, and a search that lists what it finds.

## 2.0.0 (22 December 2026)

The system is now called Ashref OS: a new name, logo and look of its own, a new Store full of pictures, the Brave browser, an AI that answers questions on your own computer, and Settings with an arrangement for two displays.

It is the same system and the same project. A computer with version 1.x becomes Ashref OS through the normal update; files,
accounts and settings stay. Sign out or restart afterwards. The address of the project and of the updates has not changed.

### Look
- New name, logo, colours, wallpapers, start-up screen, sign-in and lock screens, and three-dimensional icons for all applications.
- One shape throughout: panels, buttons and cards with two round and two sharp corners.
- Text is sharp: nothing that carries text is tilted or scaled any more. Motion is shorter, and without 3D acceleration
  there are now light fades instead of none.

### Desktop
- A taskbar in place of the top bar and the dock. It goes on any edge of the screen and can be full, floating or in
  islands; size, alignment, names, hiding, displays and contents can be chosen. Right-click it for the most used choices.
- A new applications menu, a Control Center with sound, brightness, network, Bluetooth, dark mode and your account, and
  the Trash on the desktop.
- Brightness for desktop monitors: through the monitor's own controls (DDC/CI) where it has them, otherwise by dimming the picture.

### Settings
- New from the start, in sections, with an overview and an account page.
- Displays: drag your monitors to where they stand, choose the main one, and see which is which. A wrong choice undoes
  itself after 15 seconds.
- Keyboard and Mouse have their own pages, with more choices. New: Taskbar, Desktop, Home, Account.

### Applications
- **Store**: rebuilt. 1,800 applications with icons and descriptions, also without a network; pictures for hundreds of them.
- **Brave** is included and opens web pages. An updated computer downloads it from Brave's own signed repository a few
  minutes after the update (about 160 MB), once: if you remove it, it stays removed. The Web Browser app is still there.
- **Screenshot**: the screen, a display, a window or an area, with a delay; then draw, highlight or hide parts of it.
- **Clock**: other cities, alarms, timer and stopwatch. **Reader**: PDF documents with search, chapters and night reading.

### Assistant
- An AI that runs on your own computer answers questions, explains, writes and translates. Its model is downloaded once,
  when you ask for it (1.3 GB, or 2.7 GB for better answers). It works without the internet; if you agree, it looks facts
  up on Wikipedia. It is a small model and can be wrong.
- Commands are carried out at once, as before, with a few new ones (“louder”, “زيد الصوت”).

### Fixed
- Games installed from the Store now appear in the applications menu; in all earlier versions they did not.
- A new application gets its icon in the taskbar at once.

## 1.2.0 (22 December 2026)

The desktop now tells you when a new version of Ashref OS is out, shows what it brings, and installs it when you say so.

### Updates
- A new version is announced with a notification, a button in the top bar and an entry in the system menu.
- Settings > Updates and recovery shows the new version and what it brings, with Install, the progress, and a reminder to
  sign out or restart afterwards. "Check now" asks the update channel at once.
- The desktop asks the channel every hour, and a few seconds after the computer comes online. Until now this happened once
  a day.
- New versions wait for you. 1.1.0 installed them in the background without asking; the switch "Install new versions
  automatically" brings that back. Debian's security updates are still installed daily.
- Started from a USB stick or disc, Ashref OS also says when a newer version exists. It cannot install it there, because
  the live system forgets everything when it is switched off.
- If an installation fails, the reason is shown and you can try again.

### Fixed
- "Repair packages" ran with overly strict file permissions, which could have left repaired files unreadable to programs.

## 1.1.0 (22 December 2026)

A new look, updates that reach installed computers by themselves, a more capable assistant and stronger security.

### Design
- The whole desktop is redrawn as translucent glass: a top bar and a floating dock that magnifies under the pointer, new
  launcher, quick settings, notifications, widgets, login and lock screens, boot menu, icons and wallpapers.
- With 3D acceleration: live blur behind the glass, depth, elastic windows, a workspace cube and a rotating window
  switcher. Without it, a lighter tinted material that needs no graphics card.

### Updates
- Ashref OS's own packages now come through a signed update channel. The system checks it daily, verifies the signature,
  installs the new version and shows a notification. Changed or wrongly signed packages are refused, and the channel
  cannot replace Debian's packages.
- `tools/release.py` creates the signing key and writes, signs and verifies the repository.

### Assistant
- Offline commands in English, French and Arabic, with 25 tools: reminders, files, notes, calendar, settings, system and
  security status, Store search. Conversations are remembered.
- With Claude (your own API key): optional web search and reading the screen. Every action asks first.

### Security
- Six wrong passwords pause an account for five minutes at the login screen, the lock screen and administrator prompts.
- Disk encryption uses LUKS2 with Argon2id.
- 32 kernel settings are enforced; a program cannot read another program's memory; crashes leave no memory dump.
- Settings > Security shows the state read from the running system.
- The installer stops a manual partition layout that could not start.

### Coming from 1.0.0
1.0.0 has no update channel, so it does not find this version by itself. Download `ashref-branding_1.1.0.deb` and
`ashref-desktop_1.1.0.deb` from the 1.1.0 release and install them once; from then on updates arrive automatically:

```bash
sudo apt install ./ashref-branding_1.1.0.deb ./ashref-desktop_1.1.0.deb
```

## 1.0.0 (22 December 2026)

The first version: an installable desktop operating system on Debian 13.

- **Desktop**: panel, launcher with search, windows with snapping, four workspaces, notifications, quick settings,
  clipboard history, desktop widgets, light and dark themes, keyboard shortcuts, accessibility settings.
- **Fifteen applications**: Files, Terminal, Web Browser, Text Editor, Calculator, Calendar, Notes, Image Viewer, Media
  Player, System Monitor, Store, Archive Manager, Backup, Settings, Welcome.
- **Installer** for BIOS and UEFI, with Secure Boot and optional disk encryption.
- **Security**: firewall on by default, AppArmor, administrator prompts, an audit log, automatic Debian security updates.
- **Assistant** that works offline, or with Claude or Ollama when set up.
- **Recovery**: a recovery mode, safe graphics, memory-resident start and a medium check.

This repository was created after 1.0.0 was built, so the 1.0.0 commit was put back together afterwards: the system's
files come from the 1.0.0 image, the build and test scripts from the record of their changes. Packages built from that
commit contain the same files as the ones in the image.
