"""Common adapter contract for the two desktop applications.

Version 1.1 changes:
- a structured :class:`CaptureResult` replaces the old ``(partial, text)`` tuple,
  so the engine can refuse an unproven capture instead of sending it;
- generation state is a closed set: GENERATING / READY / UNKNOWN.  UNKNOWN is
  never treated as ready;
- adapters must verify a message-scoped Copy control and the receipt of a sent
  message inside the conversation history, not anywhere on the page.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from ..winput import Rect, WindowInfo

# Closed set of send outcomes.  A send is not "failed" just because no proof of
# delivery was found: after Enter the destination may already hold the message.
OUTCOME_NOT_SENT = "not_sent"
OUTCOME_VERIFIED_SENT = "verified_sent"
OUTCOME_UNCERTAIN = "uncertain_after_submission"
SEND_OUTCOMES = (OUTCOME_NOT_SENT, OUTCOME_VERIFIED_SENT, OUTCOME_UNCERTAIN)


class ButtonState:
    """Closed set of generation states.  No adapter may invent new values."""

    GENERATING = "generating"
    READY = "ready"
    UNKNOWN = "unknown"

    ALL = (GENERATING, READY, UNKNOWN)


def normalize_button_state(value: str) -> str:
    """Map legacy 'stop'/'send' words to the v1.1 state names."""
    if value == "stop":
        return ButtonState.GENERATING
    if value == "send":
        return ButtonState.READY
    if value in ButtonState.ALL:
        return value
    return ButtonState.UNKNOWN


# Capture methods that the engine accepts.  Whole-page copies and page tails are
# intentionally absent: they must never be a message source.
CAPTURE_METHOD_COPY_CONTROL = "message_copy_control"
CAPTURE_METHOD_VERIFIED_SELECTION = "verified_message_selection"
ALLOWED_CAPTURE_METHODS = (CAPTURE_METHOD_COPY_CONTROL, CAPTURE_METHOD_VERIFIED_SELECTION)


@dataclass
class CaptureResult:
    """One attempted capture of the newest completed assistant message."""

    text: str = ""
    source_app: str = ""
    message_identity: str = ""
    capture_method: str = ""
    source_element_description: str = ""
    captured_at: str = ""
    sha256: str = ""
    is_partial: bool = False
    verified: bool = False
    failure_reason: str = ""
    char_count: int = 0
    # "proven" only when the copied text was compared with the accessible body
    # of this exact message.  An empty value means completeness was not proven.
    completeness: str = ""
    accessible_char_count: int = 0

    def __post_init__(self) -> None:
        if not self.captured_at:
            self.captured_at = datetime.now().isoformat(timespec="seconds")
        self.char_count = len(self.text or "")
        if self.text and not self.sha256:
            self.sha256 = hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def ok(self) -> bool:
        """True only when the engine may hand this text to the other app."""
        return bool(
            self.verified
            and not self.is_partial
            and self.text.strip()
            and self.message_identity
            and self.capture_method in ALLOWED_CAPTURE_METHODS
            and self.sha256 == hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        )

    def rejection_reason(self) -> str:
        if self.failure_reason:
            return self.failure_reason
        if not self.text.strip():
            return "the capture was empty"
        if self.is_partial:
            return "the capture is partial"
        if not self.verified:
            return "the capture could not be verified"
        if not self.message_identity:
            return "the source message identity is unknown"
        if self.capture_method not in ALLOWED_CAPTURE_METHODS:
            return f"the capture method {self.capture_method!r} is not allowed"
        if self.sha256 != hashlib.sha256(self.text.encode("utf-8")).hexdigest():
            return "the capture hash does not match the text"
        return "the capture is not acceptable"


def failed_capture(app: str, reason: str, *, method: str = "") -> CaptureResult:
    return CaptureResult(source_app=app, capture_method=method, verified=False,
                         failure_reason=reason)


@dataclass
class AppDetection:
    found: bool = False
    title: str = ""
    rect: Optional[Rect] = None
    detail: str = ""
    process: str = ""
    conversation: bool = False

    @property
    def ok(self) -> bool:
        return self.found and self.rect is not None


@dataclass
class SendResult:
    """Outcome of one delivery attempt.

    ``ok`` and ``verified`` keep their v1.1 meaning, but they are not enough to
    decide whether the message left the operator.  ``outcome`` is authoritative:

    * NOT_SENT - proven that nothing was submitted;
    * VERIFIED_SENT - a receipt was found in the destination conversation;
    * UNCERTAIN_AFTER_SUBMISSION - Enter was pressed and no receipt was proven.
    """

    ok: bool
    verified: bool
    detail: str = ""
    retries: int = 0
    composer_confirmed: bool = False
    send_attempted: bool = False
    enter_attempted: bool = False
    receipt_verified: bool = False
    outcome: str = ""

    def __post_init__(self) -> None:
        if self.outcome:
            return
        if self.ok and self.verified:
            self.outcome = OUTCOME_VERIFIED_SENT
            self.receipt_verified = True
            self.send_attempted = True
            self.enter_attempted = True
        elif self.enter_attempted or self.send_attempted or self.ok:
            # Accepted without a receipt, or submitted and unverified: the
            # destination may hold the message, so it is never "not sent".
            self.outcome = OUTCOME_UNCERTAIN
        else:
            self.outcome = OUTCOME_NOT_SENT

    @property
    def uncertain(self) -> bool:
        return self.outcome == OUTCOME_UNCERTAIN

    @property
    def definitely_not_sent(self) -> bool:
        return self.outcome == OUTCOME_NOT_SENT


class BaseAdapter:
    name = "app"

    def __init__(self, config: dict):
        self.cfg = config
        self.window: Optional[WindowInfo] = None

    # -- application detection -------------------------------------------------
    def detect(self) -> AppDetection:
        raise NotImplementedError

    def refresh(self) -> bool:
        detection = self.detect()
        return detection.ok

    # -- generation state ------------------------------------------------------
    def button_state(self) -> str:
        """Return one of :class:`ButtonState`.  UNKNOWN is a valid answer."""
        raise NotImplementedError

    def is_generating(self) -> Optional[bool]:
        state = normalize_button_state(self.button_state())
        if state == ButtonState.GENERATING:
            return True
        if state == ButtonState.READY:
            return False
        return None

    # -- capture ---------------------------------------------------------------
    def capture_latest_response(self, anchor: str = "") -> CaptureResult:
        """Capture the newest completed assistant message, message-scoped."""
        raise NotImplementedError

    def has_message_copy_control(self) -> bool:
        """True when the newest message exposes its own Copy control."""
        raise NotImplementedError

    # -- text ----------------------------------------------------------------
    # There is no whole-page text method: diagnostics read UIA nodes (capacity
    # notifications, allowance labels) and never select or copy the page.
    def receipt_present(self, text: str) -> bool:
        """Was this exact text committed to the conversation history?"""
        raise NotImplementedError

    def composer_text(self) -> str:
        return ""

    def send_message(self, text: str) -> SendResult:
        raise NotImplementedError

    def is_capacity_blocked(self) -> bool:
        return False

    def focus(self) -> bool:
        if not self.window:
            return False
        from ..winput import focus_window
        return focus_window(self.window.hwnd)
