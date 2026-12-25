"""Prepare a login session: detect the graphics driver, write the compositor configuration, print shell variables."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from ..core import glprobe, oldname, paths, sizes, wfconfig
from ..core.config import Settings


def system_keyboard() -> tuple[str, str]:
    """The layout chosen during installation, used as the default for new users."""
    try:
        text = Path("/etc/default/keyboard").read_text()
    except OSError:
        return "us", ""
    def val(k):
        m = re.search(rf'^{k}="?([a-z0-9_,-]*)"?', text, re.M)
        return m.group(1) if m else ""
    return val("XKBLAYOUT") or "us", val("XKBVARIANT")


def safe_graphics() -> bool:
    """Whether the system was started with the boot option ashref.safe ("safe graphics" in the boot menu)."""
    try:
        return "ashref.safe" in Path("/proc/cmdline").read_text().split()
    except OSError:
        return False


def web_defaults() -> None:
    """Version 2.0: web pages open in Brave. Accounts from before that have the system's earlier list copied into their home
    folder; there the old entry becomes the new one, once. Somebody who has chosen another browser keeps it."""
    mark, path = paths.STATE / "web-defaults-2.0", Path.home() / ".config/mimeapps.list"
    if mark.exists() or not Path("/usr/share/applications/brave-browser.desktop").exists():
        return
    try:
        text = path.read_text()
        new = re.sub(r"(?m)^((?:text/html|application/xhtml\+xml|x-scheme-handler/https?)=)org\.ashrefos\.Browser\.desktop;?$",
                     r"\1brave-browser.desktop;org.ashrefos.Browser.desktop", text)
        if new != text:
            paths.atomic_write(path, new, 0o644)
    except OSError:
        pass
    paths.ensure(mark.parent)
    mark.touch()


def keep_model(s: Settings) -> None:
    """Version 4.3.1: the assistant is without a language model until somebody turns one on. Who has fetched the built-in model
    before that, when it was the default, goes on using it."""
    mark = paths.STATE / "assistant-4.3.1"
    if mark.exists():
        return
    try:
        chosen = "ai.provider" in json.loads(s.path.read_text())
    except (OSError, ValueError, TypeError):
        chosen = False
    from ..core import localai
    if not chosen and any(m.ready() for m in localai.MODELS.values()):
        s.set("ai.provider", "builtin")
    paths.ensure(mark.parent)
    mark.touch()


def main() -> int:
    safe = safe_graphics()
    software = glprobe.is_software(glprobe.renderer())
    if software or safe:
        # GTK's OpenGL renderer on a software driver is slower than its CPU renderer.
        print("export GSK_RENDERER=cairo")
    if software:
        # Mesa's software renderer draws on worker threads and returns from glFlush before they finish. Display
        # drivers that copy the frame when it is shown (virtio-gpu, and the firmware framebuffer drivers) then
        # show half-drawn frames: windows keep stale areas for seconds. Without worker threads the compositor's
        # frame is complete before it is shown. Only the compositor gets this; apps keep their threads.
        print("export ASHREF_COMPOSITOR_ENV=LP_NUM_THREADS=0")
    if safe:
        # "Safe graphics" keeps as much as possible away from the graphics card's 3D driver: applications draw with
        # the processor (ashref-session-start and ashref-app set LIBGL_ALWAYS_SOFTWARE for them) and the compositor
        # runs without effects, so all it asks of the driver is to put finished windows on the screen. It cannot
        # be made to draw in software itself while a 3D driver answers: this compositor has no switch for that,
        # and Mesa's own switches make it crash. Where the driver's 3D part is off or broken (the boot entry turns
        # it off for the open NVIDIA driver), Mesa falls back to the processor by itself.
        print("export ASHREF_SAFE_GRAPHICS=1")
    if "--env-only" in sys.argv:
        return 0
    if oldname.home(Path.home()):
        subprocess.run(["systemctl", "--user", "daemon-reload"], stdout=subprocess.DEVNULL, check=False)
        subprocess.run(["systemctl", "--user", "start", "--no-block", "timers.target"], stdout=subprocess.DEVNULL, check=False)
    web_defaults()
    s = Settings()
    if not s.path.exists():
        layout, variant = system_keyboard()
        s.update({"input.kb_layout": layout, "input.kb_variant": variant})
    keep_model(s)
    if (fits := s.get("display.size") | sizes.plan(sizes.connected(), s.get("display.outputs"))) != s.get("display.size"):
        s.set("display.size", fits)              # before the first picture, so that nothing changes its size in front of the user
    mark = wfconfig.glass_mark()                 # the compositor that starts now knows the glass plugin, if it is there
    try:
        mark.touch() if wfconfig.GLASS.is_file() else mark.unlink(missing_ok=True)
    except OSError:
        pass
    wfconfig.write(s, software or safe, testing=paths.testing())
    return 0


if __name__ == "__main__":
    sys.exit(main())
