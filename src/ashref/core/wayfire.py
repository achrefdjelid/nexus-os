"""Client for the Wayfire compositor's JSON IPC socket (length-prefixed JSON messages)."""
from __future__ import annotations

import json
import logging
import os
import socket
import struct
from typing import Any, Callable

log = logging.getLogger("ashref.wayfire")


class WayfireError(RuntimeError):
    pass


def _read_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise WayfireError("compositor closed the connection")
        buf += chunk
    return buf


class Wayfire:
    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("WAYFIRE_SOCKET", "")
        self._sock: socket.socket | None = None

    def _connect(self) -> socket.socket:
        if not self.path:
            raise WayfireError("WAYFIRE_SOCKET is not set")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(2)
        try:
            s.connect(self.path)
        except OSError as e:
            s.close()
            raise WayfireError(f"cannot reach the compositor: {e}") from e
        return s

    @staticmethod
    def _send(sock: socket.socket, method: str, data: dict) -> None:
        payload = json.dumps({"method": method, "data": data}).encode()
        sock.sendall(struct.pack("<I", len(payload)) + payload)

    @staticmethod
    def _recv(sock: socket.socket) -> Any:
        (size,) = struct.unpack("<I", _read_exact(sock, 4))
        return json.loads(_read_exact(sock, size))

    def call(self, method: str, **data) -> Any:
        for attempt in (0, 1):
            try:
                if self._sock is None:
                    self._sock = self._connect()
                self._send(self._sock, method, data)
                reply = self._recv(self._sock)
                break
            except (OSError, WayfireError) as e:
                self.close()
                if attempt:
                    raise WayfireError(str(e)) from e
        if isinstance(reply, dict) and "error" in reply:
            raise WayfireError(f"{method}: {reply['error']}")
        return reply

    def close(self) -> None:
        if self._sock:
            self._sock.close()
            self._sock = None

    # -- windows
    def views(self) -> list[dict]:
        return [v for v in self.call("window-rules/list-views")
                if v.get("role") == "toplevel" and v.get("mapped") and v.get("app-id") not in ("", "nil", None)]

    def focus(self, view: int) -> None:
        self.call("window-rules/focus-view", id=view)

    def close_view(self, view: int) -> None:
        self.call("window-rules/close-view", id=view)

    def minimize(self, view: int, state: bool) -> None:
        self.call("wm-actions/set-minimized", view_id=view, state=state)

    def fullscreen(self, view: int, state: bool) -> None:
        self.call("wm-actions/set-fullscreen", view_id=view, state=state)

    def place(self, view: int, x: int, y: int, width: int, height: int) -> None:
        self.call("window-rules/configure-view", id=view, geometry={"x": x, "y": y, "width": width, "height": height})

    # -- outputs and workspaces
    def outputs(self) -> list[dict]:
        return self.call("window-rules/list-outputs")

    def set_workspace(self, x: int, y: int, output_id: int, view: int | None = None) -> None:
        extra = {"view-id": view} if view is not None else {}
        self.call("vswitch/set-workspace", x=x, y=y, **{"output-id": output_id}, **extra)

    # -- events
    def watch(self, on_event: Callable[[dict], None], on_lost: Callable[[], None]) -> None:
        """Subscribe to window events on the GLib main loop using a dedicated connection."""
        from gi.repository import GLib
        sock = self._connect()
        self._send(sock, "window-rules/events/watch", {})
        self._recv(sock)
        sock.setblocking(False)
        buf = bytearray()

        def ready(_fd, cond):
            try:
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        raise WayfireError("closed")
                    buf.extend(chunk)
            except BlockingIOError:
                pass
            except (OSError, WayfireError):
                sock.close()
                on_lost()
                return GLib.SOURCE_REMOVE
            while len(buf) >= 4:
                (size,) = struct.unpack_from("<I", buf)
                if len(buf) < 4 + size:
                    break
                message = json.loads(bytes(buf[4:4 + size]))
                del buf[:4 + size]
                try:
                    on_event(message)
                except Exception:
                    log.exception("event handler failed")
            return GLib.SOURCE_CONTINUE

        GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, sock.fileno(),
                              GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR, ready)
