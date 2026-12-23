"""Logging. Output goes to stderr, which systemd forwards to the journal."""
import logging
import sys
import threading


def setup(name: str, level: int = logging.INFO) -> logging.Logger:
    logging.basicConfig(level=level, stream=sys.stderr, format="%(name)s: %(levelname)s: %(message)s")
    log = logging.getLogger(name)

    def hook(kind, value, tb):
        if issubclass(kind, KeyboardInterrupt):
            return
        log.error("unhandled exception", exc_info=(kind, value, tb))

    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    return log
