# Licence and credits

Copyright (C) 2026 Achref (achrefdjelid).

Ashref OS's own code and artwork, which are in this repository, are free software under the
[GNU General Public License, version 3](../LICENSE). You may use, study, change and share them; if you distribute a
changed version, you must provide its source code under the same licence. There is no warranty.

The system it is built on is Debian, and the image contains
Debian's packages under their respective licences, among them the Linux kernel, systemd, Wayfire, GTK and libadwaita,
WebKitGTK, GStreamer, PackageKit, Calamares and the Quicksand, Vazirmatn and JetBrains Mono typefaces. Those packages are Debian's own
builds, unmodified; their source code is available from Debian (<https://deb.debian.org/debian>, and every past version
at <https://snapshot.debian.org>). The file `live/filesystem.packages` in the image lists each package with its version.

Quick Share's page encrypts with [TweetNaCl.js](https://github.com/dchest/tweetnacl-js) (public domain), taken unchanged from Debian; its file is in `data/share`.

The icons of source files show the logos of the programming languages, which belong to their projects. Twenty-one of them are
taken from the [Papirus icon theme](https://github.com/PapirusDevelopmentTeam/papirus-icon-theme) (GPL-3.0), listed in
`tools/logos.json`; the others were drawn for Ashref OS.

Two parts do not come from Debian. **Brave** (`brave-browser`, `brave-keyring`) is Brave Software's own build, unmodified, from
its signed repository, which also updates it; its source is at <https://github.com/brave/brave-browser>. **llama.cpp** (MIT
licence, <https://github.com/ggml-org/llama.cpp>) runs the assistant's language model. The models, Qwen3.5 2B and 4B
(Apache 2.0), are not in the image: they are downloaded when you ask for it. The names, descriptions, icons and pictures of
applications in the Store come from the AppStream data of Debian and Flathub and belong to the projects they show.

Ashref OS is not affiliated with or endorsed by the Debian project, Brave Software or the authors of the language models.
Program names and logos belong to their owners.
