"""Which applications can open a file, and which of them opens it from now on.

An application says in its menu entry which types it takes, and many say too little: Visual Studio Code names only its own workspace
files. So an application that calls itself a text editor or a development tool is offered for every source and text file as well, and
everything else that takes files stays one step away."""
from __future__ import annotations

from pathlib import Path

from gi.repository import Gio, GLib

from . import fileops

# Every type of source file that Ashref OS gives an icon of its own; they change their application together in Settings
CODE = ("text/x-csrc text/x-chdr text/x-c++src text/x-c++hdr text/x-csharp text/x-python text/x-python3 text/x-java text/javascript application/javascript text/x-typescript text/x-jsx text/css text/x-scss "
        "text/x-sass text/x-less text/x-go text/rust text/x-rust application/x-ruby application/x-php text/x-kotlin text/x-swift text/x-lua application/x-perl application/sql application/yaml application/x-yaml application/toml "
        "application/vnd.dart text/x-scala text/x-haskell text/julia text/x-r text/x-objcsrc text/x-objc++src text/x-asm text/x-vue application/x-ipynb+json text/x-cmake text/x-makefile text/x-dockerfile "
        "text/x-gradle text/x-groovy application/x-powershell application/x-bat application/x-shellscript application/json application/xml text/x-elixir text/x-erlang text/x-vb text/x-pascal text/x-fortran "
        "text/x-ocaml text/x-nim text/x-verilog text/x-vhdl text/x-tex text/x-patch text/x-zig text/x-ini").split()
WRITERS = {"TextEditor", "IDE"}                   # the categories of programs that open any text
VIEWED = ("text/html", "application/xhtml+xml", "image/svg+xml")          # text to the eye of a programmer, a picture or a page to anybody else


def is_text(mime: str) -> bool:
    return mime in CODE or mime in VIEWED or mime.startswith("text/") or Gio.content_type_is_a(mime, "text/plain")


def categories(app) -> set[str]:
    return set((app.get_categories() or "").split(";")) if hasattr(app, "get_categories") else set()


def takes_files(app) -> bool:
    line = app.get_commandline() or ""
    return any(f"%{c}" in line for c in "fFuU")


def everything() -> list:
    """All programs of the menu that a file can be handed to."""
    return sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and takes_files(a)), key=lambda a: a.get_display_name().casefold())


def suitable(mime: str) -> list:
    """The programs to offer for a type: the one that opens it now, those that name this very type, and for text every editor. Programs that
    only take some wider kind of file (whatever is text, whatever is an archive) are left for the whole list, unless there is nothing better."""
    now = Gio.AppInfo.get_default_for_type(mime, False)
    found = ([now] if now else []) + list(Gio.AppInfo.get_recommended_for_type(mime))
    if is_text(mime):
        found += [a for a in everything() if categories(a) & WRITERS]
    found = found or list(Gio.AppInfo.get_all_for_type(mime))
    out, seen = [], set()
    for a in found:
        if a.get_id() not in seen and (a.should_show() or now is not None and a.get_id() == now.get_id()):       # Brave has a second, hidden entry
            seen.add(a.get_id())
            out.append(a)
    return out


def always(app, *mimes: str) -> None:
    """From now on `app` opens these types."""
    for m in mimes:
        app.set_as_default_for_type(m)


EMPTY = "application/x-zerosize"


def named(info: Gio.FileInfo) -> Gio.FileInfo:
    """A new file has nothing in it yet, and GIO calls it just that. Its name says what it is going to be: main.c is a C file from the start."""
    if info.get_content_type() == EMPTY:
        mime = Gio.content_type_guess(info.get_name() or info.get_display_name(), None)[0]
        mime = "text/plain" if mime in (None, EMPTY, "application/octet-stream") else mime
        info.set_content_type(mime)
        info.set_icon(Gio.content_type_get_icon(mime))
    return info


IS_APPLICATION = "ashref::application"


def application(info: Gio.FileInfo, path: str | None) -> bool:
    """Whether this file starts an application when it is opened. If so it gets the name and the picture of the application, as on the desktop.

    Only a launcher that may be started (see fileops.trusted_launcher): any other file could call itself what it likes, and stays a file."""
    if not info.has_attribute(IS_APPLICATION):
        own = None
        if path and path.endswith(".desktop") and hasattr(Gio, "DesktopAppInfo") and fileops.trusted_launcher(Path(path)):
            try:
                own = Gio.DesktopAppInfo.new_from_filename(path)
            except TypeError:                             # an entry without a program, or for another desktop
                own = None
        if own:
            info.set_display_name(own.get_display_name() or info.get_display_name())
            if own.get_icon():
                info.set_icon(own.get_icon())
        info.set_attribute_boolean(IS_APPLICATION, own is not None)
    return info.get_attribute_boolean(IS_APPLICATION)


def type_of(file: Gio.File) -> str:
    try:
        return named(file.query_info("standard::name,standard::display-name,standard::content-type", Gio.FileQueryInfoFlags.NONE, None)).get_content_type() or "application/octet-stream"
    except GLib.Error:
        return "application/octet-stream"


def launch(file: Gio.File, context=None) -> None:
    """Open a file with the program for its type. GLib.Error when there is none, or it does not start."""
    app = Gio.AppInfo.get_default_for_type(type_of(file), False) if file.is_native() else None
    if app is not None:
        app.launch([file], context)
    else:
        Gio.AppInfo.launch_default_for_uri(file.get_uri(), context)
