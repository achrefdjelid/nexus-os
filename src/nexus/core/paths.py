"""Well-known locations. Every module asks here instead of building paths itself."""
import os
from pathlib import Path

HOME = Path(os.environ.get("HOME", "/"))
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "nexus"
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "nexus"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "nexus"
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "nexus"
SHARE = Path(os.environ.get("NEXUS_SHARE", "/usr/share/nexus"))


def ensure(path: Path) -> Path:
    """Create a private directory (0700) if needed and return it."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def atomic_write(path: Path, data: bytes | str, mode: int = 0o600) -> None:
    """Replace a file so that readers see either the old or the new content, never a partial one."""
    path = Path(path)
    ensure(path.parent)
    if isinstance(data, str):
        data = data.encode()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def testing() -> bool:
    """True in an automated test run (kernel option `nexus.test`, or NEXUS_TEST=1): enables the compositor's input-injection plugin."""
    return os.environ.get("NEXUS_TEST") == "1" or Path("/run/nexus-test").exists()
