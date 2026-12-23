# Plugins

A plugin adds one or more of three things to the desktop shell:

| Kind | Where it appears | The function you write |
|---|---|---|
| `widget` | on the desktop, with the clock and the system meters | `widget() -> Gtk.Widget` |
| `search` | in the launcher's results as the user types | `search(text: str) -> list[dict]` |
| `toggle` | as a switch in quick settings | `toggle() -> dict` |

Two examples ship with the system in `/usr/share/ashref/plugins` (in this repository: `data/plugins`):
`org.ashrefos.uptime` (a widget) and `org.ashrefos.convert` (launcher results such as "12 km to mi").

## Read this first: what a plugin is allowed to do

Everything you are. A plugin is Python code loaded into the shell process, so it runs with the user's full
permissions, exactly like a program they start. There is no sandbox, and none is pretended:

- Nothing is loaded until the user switches the plugin on in Settings > Plugins.
- A plugin that raises an exception is switched off for the rest of the session; the shell keeps running.
- Plugins cannot perform administrative actions. Those go through the system service, which decides whether the password is needed.

Install only plugins whose code you trust.

## Layout

```
~/.local/share/ashref/plugins/
└── org.example.hello/
    ├── manifest.json
    └── plugin.py
```

`manifest.json`:

```json
{
  "id": "org.example.hello",
  "name": "Hello",
  "description": "Shown in Settings > Plugins.",
  "version": "1.0",
  "module": "plugin.py",
  "provides": ["widget", "search"]
}
```

- `id` must look like a reversed domain name (`org.example.hello`): letters, digits, `-` and `_`, with at least one dot.
- `module` is a `.py` file in the same folder (default `plugin.py`).
- `provides` lists at least one of `widget`, `search`, `toggle`. Only functions named there are called.

A plugin in your own folder with the same `id` as a system plugin is ignored; the system one wins.

## The three functions

### `widget()`

Return a new GTK 4 widget each time it is called (the desktop is rebuilt when settings or monitors change). Stop
your timers once the widget has left the screen:

```python
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk


def widget() -> Gtk.Widget:
    label = Gtk.Label(xalign=0, css_classes=["title-3"])

    def tick() -> bool:
        if label.get_root() is None and tick.started:
            return False                      # removed from the desktop: end the timer
        tick.started = True
        label.set_label(GLib.DateTime.new_now_local().format("%H:%M:%S"))
        return True
    tick.started = False
    tick()
    GLib.timeout_add_seconds(1, tick)
    return label
```

Useful style classes: `title-1` to `title-4`, `heading`, `dim`, `small`, `mono`. The shell puts your widget in a
card that matches the theme.

### `search(text)`

Called on each change of the launcher's text. Return quickly (well under 50 ms) and return `[]` when the text is
not for you:

```python
def search(text: str) -> list[dict]:
    if not text.startswith("hello "):
        return []
    name = text[6:].strip()
    return [{"title": f"Hello, {name}!", "subtitle": "Press Enter to copy",
             "icon": "face-smile-symbolic", "command": ["wl-copy", f"Hello, {name}!"]}]
```

`command` is a program and its arguments, started without a shell when the user picks the result. The launcher
shows at most four results from each plugin.

### `toggle()`

Return a description of one switch:

```python
import subprocess

def toggle() -> dict:
    def get() -> bool:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", "syncthing"]).returncode == 0
    def set(on: bool) -> None:
        subprocess.run(["systemctl", "--user", "start" if on else "stop", "syncthing"])
    return {"title": "Syncthing", "icon": "emblem-synchronizing-symbolic", "get": get, "set": set}
```

## Rules of the house

- Your code runs on the shell's main loop. Never block: no network requests, long loops or `time.sleep` in these
  functions. Use `GLib.timeout_add`, `Gio` asynchronous calls or a thread that hands results back with
  `GLib.idle_add`.
- Import what Debian's Python and GTK provide. `ashref.core` modules are importable, but they are not a stable
  interface and may change between versions.
- Keep state in `~/.local/share/<your id>/` or `~/.config/<your id>/`, not in the plugin folder.

## Trying it

1. Put the folder in `~/.local/share/ashref/plugins/` (Settings > Plugins > *Open folder* creates and opens it).
2. Reopen Settings > Plugins and switch the plugin on. Widgets appear at once; search and toggles on next use.
3. After editing the code, switch it off and on again, or restart the shell:
   `systemctl --user restart ashref-shell`
4. Errors are in the shell's log: `journalctl --user -u ashref-shell -e`. A plugin that failed stays off until the
   shell restarts or you switch it off and on again.
