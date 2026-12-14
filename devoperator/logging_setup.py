"""Logging: operator.log, transfers.log, errors.log. Secrets are redacted."""
from __future__ import annotations
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .paths import LOG_DIR, ensure_dirs

REDACTIONS = [
    (re.compile(r"(?i)(sk-[A-Za-z0-9_\-]{12,})"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:password|passwd|pwd|token|api[_-]?key|cookie|secret)\s*[=:]\s*)\S+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:access_token|token|key|apikey)=)[^&\s]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(Authorization:\s*)\S+"), r"\1[REDACTED]"),
]


def redact(text: str) -> str:
    """Remove obvious secrets before anything is written to disk."""
    if not text:
        return ""
    out = text
    for pattern, repl in REDACTIONS:
        out = pattern.sub(repl, out)
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        record.msg = redact(message)
        record.args = ()
        return True


def _handler(path: Path, level: int, formatter: logging.Formatter) -> logging.Handler:
    h = RotatingFileHandler(path, maxBytes=4_000_000, backupCount=3, encoding="utf-8")
    h.setLevel(level)
    h.setFormatter(formatter)
    h.addFilter(RedactingFilter())
    return h


def setup_logging() -> None:
    ensure_dirs()
    root = logging.getLogger()
    if getattr(root, "_operator_ready", False):
        return
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s")

    root.addHandler(_handler(LOG_DIR / "operator.log", logging.INFO, fmt))
    root.addHandler(_handler(LOG_DIR / "errors.log", logging.ERROR, fmt))

    transfer = logging.getLogger("transfer")
    transfer.setLevel(logging.INFO)
    transfer.propagate = True
    th = _handler(LOG_DIR / "transfers.log", logging.INFO, fmt)
    transfer.addHandler(th)

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(fmt)
    root.addHandler(console)
    root._operator_ready = True  # type: ignore[attr-defined]
