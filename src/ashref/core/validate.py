"""Input validation shared by the interface and the privileged daemon. The daemon never trusts its callers."""
import re

USERNAME = re.compile(r"[a-z_][a-z0-9_-]{0,30}")
HOSTNAME = re.compile(r"(?!-)[a-zA-Z0-9-]{1,63}(?<!-)")
RESERVED = {"root", "daemon", "bin", "sys", "sync", "mail", "www-data", "nobody", "greeter", "_greetd", "systemd",
            "messagebus", "polkitd", "sudo", "adm", "admin"}


def username(value: str) -> str:
    if not USERNAME.fullmatch(value or ""):
        raise ValueError("User names start with a lowercase letter and use only a–z, 0–9, '-' and '_'.")
    if value in RESERVED:
        raise ValueError(f"“{value}” is reserved by the system.")
    return value


def full_name(value: str) -> str:
    value = (value or "").strip()
    if len(value) > 100 or any(c in value for c in ":,\n\r\0") or not value.isprintable():
        raise ValueError("The full name contains characters that are not allowed.")
    return value


def password(value: str, user: str = "") -> str:
    if len(value) < 8:
        raise ValueError("Use at least 8 characters.")
    if len(value) > 512 or any(c in value for c in "\n\r\0"):
        raise ValueError("The password contains characters that are not allowed.")
    if user and value.lower() == user.lower():
        raise ValueError("The password must differ from the user name.")
    if len(set(value)) < 4:
        raise ValueError("This password is too repetitive.")
    return value


def hostname(value: str) -> str:
    if not HOSTNAME.fullmatch(value or ""):
        raise ValueError("Device names use letters, digits and '-', up to 63 characters.")
    return value


def firewall_rule(port: int, proto: str, action: str) -> tuple[int, str, str]:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Ports range from 1 to 65535.")
    if proto not in ("tcp", "udp"):
        raise ValueError("The protocol must be tcp or udp.")
    if action not in ("allow", "deny"):
        raise ValueError("The action must be allow or deny.")
    return port, proto, action


def filename(value: str) -> str:
    if not value or value in (".", "..") or "/" in value or "\0" in value or len(value.encode()) > 255:
        raise ValueError("This name can't be used for a file.")
    return value
