"""greetd IPC: length-prefixed JSON over the socket in $GREETD_SOCK."""
from __future__ import annotations

import json
import os
import re
import socket
import struct


class AuthError(Exception):
    pass


class Greetd:
    def __init__(self, path: str | None = None):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path or os.environ["GREETD_SOCK"])

    def request(self, **message) -> dict:
        data = json.dumps(message).encode()
        self.sock.sendall(struct.pack("=I", len(data)) + data)
        size = struct.unpack("=I", self._read(4))[0]
        return json.loads(self._read(size))

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("greetd closed the connection")
            buf += chunk
        return buf

    def login(self, user: str, password: str, command: list[str]) -> None:
        """Authenticate through PAM and start the session. Raises AuthError with a message for the user."""
        reply = self.request(type="create_session", username=user)
        answered, said = False, []
        for _ in range(10):
            if reply["type"] == "success":
                reply = self.request(type="start_session", cmd=command, env=[])
                if reply["type"] != "success":
                    self._cancel()
                    raise AuthError(reply.get("description", "The session could not start."))
                return
            if reply["type"] == "error":
                self._cancel()
                wrong = reply.get("error_type") == "auth_error"
                if wrong and not answered and any(t.strip() for t in said):
                    # Refused before the password was even asked for. After too many wrong passwords the system
                    # says so and how long is left ("(5 minutes left to unlock)"); otherwise its own words explain.
                    text = " ".join(t.strip() for t in said if t.strip())
                    left = re.search(r"\((\d+)\s", text)
                    raise AuthError(f"Too many wrong passwords. Try again in {left[1]} minute{'' if left[1] == '1' else 's'}." if left else text[:200])
                raise AuthError("That password isn't right." if wrong else reply.get("description", "Login failed."))
            kind = reply.get("auth_message_type")
            if kind == "secret" and not answered:
                reply, answered = self.request(type="post_auth_message_response", response=password), True
            elif kind in ("info", "error"):
                said.append(str(reply.get("auth_message") or ""))
                reply = self.request(type="post_auth_message_response")
            else:
                self._cancel()
                raise AuthError(reply.get("auth_message") or "This account needs another login method.")
        self._cancel()
        raise AuthError("Login failed.")

    def _cancel(self) -> None:
        try:
            self.request(type="cancel_session")
        except (OSError, ValueError):
            pass
