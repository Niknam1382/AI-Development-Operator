"""Exact clipboard transfer helpers. Never embellishes content.

Version 1.1 adds a transaction-style snapshot/restore pair so a capture or a
diagnostic read never leaves the user's clipboard overwritten.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional, TypeVar

import pyperclip

T = TypeVar("T")


class ClipboardError(RuntimeError):
    pass


def get_text(retries: int = 3, delay: float = 0.15) -> str:
    last: Optional[Exception] = None
    for _ in range(max(1, retries)):
        try:
            value = pyperclip.paste()
            return value if isinstance(value, str) else ""
        except Exception as exc:  # pragma: no cover - platform dependent
            last = exc
            time.sleep(delay)
    raise ClipboardError(f"clipboard read failed: {last}")


def set_text(text: str, verify: bool = True, retries: int = 3, delay: float = 0.15) -> None:
    last: Optional[Exception] = None
    for _ in range(max(1, retries)):
        try:
            pyperclip.copy(text)
            if not verify:
                return
            if pyperclip.paste() == text:
                return
        except Exception as exc:  # pragma: no cover
            last = exc
        time.sleep(delay)
    raise ClipboardError(f"clipboard write failed or not verified: {last}")


def with_restore(fn: Callable[[], T], restore: bool = True) -> T:
    """Run fn() and put the previous clipboard back afterwards."""
    previous = ""
    if restore:
        try:
            previous = get_text()
        except ClipboardError:
            previous = ""
    try:
        return fn()
    finally:
        if restore:
            try:
                set_text(previous)
            except ClipboardError:
                pass


@dataclass
class ClipboardSnapshot:
    """The user's clipboard content captured before a diagnostic operation."""

    text: str = ""
    available: bool = False
    restored: bool = False
    _restore_allowed: bool = field(default=True, repr=False)

    def restore(self) -> bool:
        if not (self.available and self._restore_allowed):
            return False
        try:
            set_text(self.text)
            self.restored = True
            return True
        except ClipboardError:
            return False


def snapshot() -> ClipboardSnapshot:
    try:
        return ClipboardSnapshot(text=get_text(), available=True)
    except ClipboardError:
        return ClipboardSnapshot(available=False)


def read_clipboard_after_copy(timeout: float = 3.0, poll: float = 0.1,
                              previous: str = "") -> str:
    """Read the clipboard once a UI copy action has changed it."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            value = get_text()
        except ClipboardError:
            value = ""
        if value and value != previous:
            return value
        last = value
        time.sleep(poll)
    return last or ""
