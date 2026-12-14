"""Message integrity: exact characters before and after transfer."""
import hashlib

import pytest

from devoperator import clipboard
from devoperator.storage import sha256_text

PERSIAN = "گزارش مهندسی: اجرای تست، اصلاح خطا و آماده‌سازی برای فردا.\nخط دوم با «گیومه» و — خط تیره."
CODE = """Here is the patch:
```python
def handle(message: str) -> str:
    return message.replace("\\n", "\\n")
```
End of report."""
LONG = ("Phase 1: read the baseline.\nPhase 2: write a probe.\n" * 400) + "FINAL LINE"


def test_sha256_matches_hashlib():
    for text in ("", "hello", PERSIAN, LONG):
        assert sha256_text(text) == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_empty_message_round_trips():
    clipboard.set_text("", verify=False)
    assert clipboard.get_text() == ""


@pytest.mark.parametrize("text", [PERSIAN, CODE, LONG, "a\r\nb\tc  d", "  spaces  "])
def test_clipboard_round_trip_is_exact(text):
    clipboard.set_text(text)
    assert clipboard.get_text() == text


def test_with_restore_puts_the_old_clipboard_back():
    clipboard.set_text("original value")
    clipboard.with_restore(lambda: clipboard.set_text("temporary"))
    assert clipboard.get_text() == "original value"


def test_no_normalisation_happens():
    text = "line1\nline2\n\nline4\r\n"
    clipboard.set_text(text)
    assert clipboard.get_text() == text
