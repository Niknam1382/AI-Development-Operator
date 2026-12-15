"""Shared Chromium adapter behaviour for Freebuff and ChatGPT.

Both applications are Chromium windows, so the *rules* for reading the page,
proving completion, capturing a message and verifying a receipt live here.
Each concrete adapter supplies detection, geometry and its own label sets.

Version 1.1.1 capture rule (hover-scoped copy):
    identify the newest assistant message by role and identity -> hover the
    exact message text body -> wait for its own toolbar -> refresh the UIA
    tree -> click its own message-level Copy control -> verify the clipboard
    -> restore the user's clipboard.

There is no whole-page Ctrl+A fallback, no page-tail capture and no
lowest-text-on-screen guess.  If any link in the chain is uncertain the
capture fails and the engine stops for human intervention.
"""
from __future__ import annotations

import hashlib
import logging
import time
import uuid
from typing import Optional

from .. import clipboard, uia, vision, winput
from ..config import get
from ..textutil import normalize
from ..winput import Rect
from . import scoping
from .base import (CAPTURE_METHOD_COPY_CONTROL, OUTCOME_NOT_SENT, OUTCOME_UNCERTAIN,
                   OUTCOME_VERIFIED_SENT, ButtonState, CaptureResult, SendResult,
                   failed_capture, normalize_button_state)

log = logging.getLogger("chromium")

STOP_LABELS = ("stop streaming", "stop generating", "stop response", "stop task")
SEND_EXACT = ("send message", "send prompt", "send", "message freebuff",
              "send message to chatgpt", "send message to freebuff")


class ChromiumAdapter:
    """Mixin: requires `name`, `window`, `_require`, and geometry methods."""

    name = "chromium"

    # ------------------------------------------------------------- tree helpers
    def _tree(self, fresh: bool = False):
        if not self._require():
            return None
        if fresh:
            uia.invalidate_cache(self.window.hwnd)
        return uia.node_tree(self.window.hwnd)

    def _conversation_region(self) -> Optional[Rect]:
        return self.chat_region()

    def _composer_region(self) -> Optional[Rect]:
        return self.composer_region()

    # ------------------------------------------------------------ state / ready
    def _named_stop(self, tree) -> bool:
        for node in tree.walk():
            if node.control_type != "ButtonControl":
                continue
            label = node.name.strip().lower()
            if label in STOP_LABELS:
                return True
        return False

    def _named_send(self, tree) -> bool:
        for node in tree.walk():
            if node.control_type != "ButtonControl":
                continue
            label = node.name.strip().lower()
            if label in SEND_EXACT:
                return True
        return False

    def button_state(self) -> str:
        """GENERATING on positive stop evidence, READY on positive send
        evidence, otherwise UNKNOWN.  Unknown is never converted to ready."""
        if not self._require():
            return ButtonState.UNKNOWN
        tree = self._tree()
        if tree is not None:
            if self._named_stop(tree):
                return ButtonState.GENERATING
            if self._named_send(tree):
                return ButtonState.READY
        rect = self.button_rect()
        if rect is None:
            return ButtonState.UNKNOWN
        try:
            glyph = vision.classify_button(vision.grab(rect))
        except Exception:
            return ButtonState.UNKNOWN
        if glyph == "stop":
            return ButtonState.GENERATING
        if glyph == "send":
            # A visible non-square glyph is a send arrow; the engine still needs
            # transcript stability and a scoped Copy control before it accepts
            # completion.
            return ButtonState.READY
        return ButtonState.UNKNOWN

    def is_generating(self) -> Optional[bool]:
        state = normalize_button_state(self.button_state())
        if state == ButtonState.GENERATING:
            return True
        if state == ButtonState.READY:
            return False
        return None

    # ------------------------------------------------------- hover-scoped copy
    def _neutral_point(self) -> tuple[int, int]:
        """A point on the window frame, outside the conversation and composer."""
        r = self.window.rect
        return (r.left + 8, r.top + 8)

    def _hover_message(self, message: scoping.Message) -> bool:
        """Hover the exact message text body so its own toolbar appears.

        The pointer is first moved to a neutral frame point so a toolbar left
        over from an earlier hover cannot be reused.  Nothing is clicked.
        """
        if not self._require() or message.hover_point is None:
            return False
        nx, ny = self._neutral_point()
        winput.move(nx, ny)
        time.sleep(float(get(self.cfg, "behavior.hover_reset_delay_s", 0.12)))
        hx, hy = message.hover_point
        winput.move(hx, hy)
        time.sleep(float(get(self.cfg, "behavior.hover_delay_s", 0.35)))
        uia.invalidate_cache(self.window.hwnd)
        return True

    def _scroll_conversation_to_bottom(self) -> bool:
        """Bounded wheel scroll inside the conversation, then re-identify."""
        region = self._conversation_region()
        if region is None:
            return False
        x = (region.left + region.right) // 2
        y = (region.top + region.bottom) // 2
        steps = int(get(self.cfg, "behavior.scroll_to_bottom_max_steps", 12))
        clicks = int(get(self.cfg, "behavior.scroll_step_clicks", 6))
        for _ in range(max(1, steps)):
            winput.scroll(x, y, -abs(clicks), settle=0.15)
            tree = self._tree(fresh=True)
            if tree is None:
                continue
            message, _reason = scoping.newest_assistant_message(
                tree, self.window.rect, self._conversation_region(),
                self._composer_region())
            if message is not None and scoping.message_visible(
                    message, self._conversation_region(), self.window.rect):
                return True
        return False

    def _hover_and_find_copy(self):
        """Return (copy_node, message, reason) after a deliberate hover.

        This never clicks.  It proves that the found Copy control belongs to
        the exact assistant message that was hovered.
        """
        conversation = self._conversation_region()
        composer = self._composer_region()
        tree = self._tree(fresh=True)
        if tree is None:
            return None, None, "the accessibility tree is not available"
        message, reason = scoping.newest_assistant_message(
            tree, self.window.rect, conversation, composer)
        if message is None:
            return None, None, reason

        if not scoping.message_visible(message, conversation, self.window.rect):
            log.info("%s newest assistant message is off-screen; scrolling", self.name)
            if not self._scroll_conversation_to_bottom():
                return None, None, ("the newest assistant message is not visible and "
                                    "could not be scrolled into view")
            tree = self._tree(fresh=True)
            if tree is None:
                return None, None, "the accessibility tree is not available"
            message, reason = scoping.newest_assistant_message(
                tree, self.window.rect, conversation, composer)
            if message is None:
                return None, None, reason
            if not scoping.message_visible(message, conversation, self.window.rect):
                return None, None, "the newest assistant message is still not visible"

        if not get(self.cfg, "behavior.hover_for_copy_toolbar", True):
            copy_node, why = scoping.message_copy_control_for(
                tree, message, conversation, composer)
            return (copy_node, message, "") if copy_node is not None else (None, None, why)

        timeout = float(get(self.cfg, "timeouts.hover_toolbar_timeout_s", 2.0))
        last_reason = "the message toolbar did not appear after the hover"
        rehovered = False
        while True:
            if message.hover_point is None:
                return None, None, "the newest assistant message has no text body to hover"
            if not self._hover_message(message):
                return None, None, "the newest assistant message could not be hovered"
            deadline = time.time() + max(0.0, timeout)
            while True:
                tree = self._tree(fresh=True)
                if tree is None:
                    return None, None, "the accessibility tree is not available"
                current, why = scoping.newest_assistant_message(
                    tree, self.window.rect, conversation, composer)
                if current is None:
                    return None, None, why or ("the newest assistant message disappeared "
                                               "after the hover")
                if current.identity != message.identity:
                    if rehovered:
                        return None, None, ("the hovered message identity changed after "
                                            "the UIA refresh")
                    # Re-resolve the newest message and hover that one; never
                    # reuse a control from the stale message.
                    log.info("%s message changed during hover; re-resolving", self.name)
                    message = current
                    rehovered = True
                    break
                copy_node, why = scoping.message_copy_control_for(
                    tree, current, conversation, composer)
                if copy_node is not None:
                    return copy_node, current, ""
                last_reason = why
                if time.time() >= deadline:
                    return None, None, ("the message toolbar did not appear after the "
                                        f"hover ({last_reason})")
                time.sleep(0.1)

    def has_message_copy_control(self) -> bool:
        """True only when the newest assistant message owns a Copy control."""
        copy_node, message, _reason = self._hover_and_find_copy()
        return copy_node is not None and message is not None

    # ---------------------------------------------------------------- capture
    def _click_copy_control(self, node: scoping.Node) -> bool:
        control = node.control
        if control is not None:
            for pattern in ("GetInvokePattern", "GetLegacyIAccessiblePattern"):
                try:
                    getattr(control, pattern)().Invoke()
                    return True
                except Exception:
                    continue
        if node.rect.width <= 0 or node.rect.height <= 0:
            return False
        cx = (node.rect.left + node.rect.right) // 2
        cy = (node.rect.top + node.rect.bottom) // 2
        try:
            winput.click(cx, cy, settle=0.15)
            return True
        except Exception as exc:
            log.debug("copy click failed: %s", exc)
            return False

    @staticmethod
    def _pointer_over(pointer: Optional[tuple[int, int]], message: scoping.Message,
                      copy_node: scoping.Node) -> bool:
        if pointer is None:
            return False
        x, y = pointer
        for rect in (message.text_rect, message.container.rect, copy_node.rect):
            if rect.width > 0 and rect.height > 0 and rect.contains(x, y):
                return True
        r = copy_node.rect
        return Rect(r.left - 4, r.top - 4, r.right + 4, r.bottom + 4).contains(x, y)

    def _validate_capture_text(self, tree, text: str, anchor: str,
                               message: scoping.Message) -> str:
        """Return '' when the text is a complete assistant message, else a reason."""
        conversation = self._conversation_region()
        composer = self._composer_region()
        if scoping.looks_like_page_transcript(text):
            return "the capture looks like a whole-page transcript"
        if anchor and normalize(text) == normalize(anchor):
            return "the capture is our own prompt, not a response"
        norm_text = normalize(text)
        for other in scoping.collect_messages(tree, conversation, composer):
            if other.role != "user":
                continue
            body = scoping.message_body_text(other.container, conversation, composer)
            if not body:
                continue
            if normalize(body) == norm_text:
                return "the capture is a user prompt, not an assistant response"
        for code in scoping.code_block_texts(message.container, conversation, composer):
            if code.strip() and normalize(code) == norm_text:
                return "the capture is only a code block, not the whole message"
        if get(self.cfg, "behavior.verify_capture_completeness", True):
            accessible = scoping.message_primary_text(message.container, conversation,
                                                      composer)
            return scoping.capture_completeness_problem(text, accessible)
        return ""

    def capture_latest_response(self, anchor: str = "") -> CaptureResult:
        """Capture the newest completed assistant message, message-scoped."""
        if not self._require():
            return failed_capture(self.name, "the application window is not available")

        copy_node, message, reason = self._hover_and_find_copy()
        if copy_node is None or message is None:
            log.warning("%s capture refused: %s", self.name, reason)
            return failed_capture(self.name, reason)

        identity = message.identity
        control_key = scoping.node_key(copy_node)
        description = (f"{copy_node.name!r} at {copy_node.rect.as_tuple()} "
                       f"in {message.container.control_type} "
                       f"{message.container.rect.as_tuple()}")

        # The pointer must still be over the hovered message or its toolbar.
        try:
            pointer = winput.cursor_pos()
        except Exception:
            pointer = None
        if not self._pointer_over(pointer, message, copy_node):
            return failed_capture(self.name,
                                  "the pointer is no longer over the hovered message")

        # Re-read the tree once more: the same message must still own the same
        # Copy control, otherwise the click would use a stale control.
        tree = self._tree(fresh=True)
        if tree is None:
            return failed_capture(self.name, "the accessibility tree is not available")
        current, why = scoping.newest_assistant_message(
            tree, self.window.rect, self._conversation_region(), self._composer_region())
        if current is None or current.identity != identity:
            return failed_capture(self.name,
                                  why or "the newest assistant message changed before the click")
        current_copy, why = scoping.message_copy_control_for(
            tree, current, self._conversation_region(), self._composer_region())
        if current_copy is None or scoping.node_key(current_copy) != control_key:
            return failed_capture(self.name,
                                  why or "the message Copy control changed before the click")

        restore = bool(get(self.cfg, "behavior.restore_clipboard", True))
        saved = clipboard.snapshot()
        probe = f"__operator_probe_{uuid.uuid4().hex}__"
        try:
            try:
                clipboard.set_text(probe)
            except clipboard.ClipboardError as exc:
                return failed_capture(self.name, f"the clipboard could not be written: {exc}")
            if not self._click_copy_control(current_copy):
                return failed_capture(self.name, "the message Copy control did not respond")
            text = clipboard.read_clipboard_after_copy(
                timeout=float(get(self.cfg, "timeouts.clipboard_timeout_s", 3.0)),
                previous=probe)
        finally:
            if restore:
                saved.restore()

        if not text:
            return failed_capture(self.name, "the clipboard stayed empty after the Copy click")
        if text == probe:
            return failed_capture(self.name, "the Copy control did not change the clipboard")
        if len(text.strip()) < int(get(self.cfg, "timeouts.min_capture_chars", 4)):
            return failed_capture(self.name, "the captured text is too short to be a response")

        # Final identity check after the copy operation.
        after = self._tree(fresh=True)
        if after is None:
            return failed_capture(self.name, "the accessibility tree is not available")
        still, why = scoping.newest_assistant_message(
            after, self.window.rect, self._conversation_region(), self._composer_region())
        if still is None or still.identity != identity:
            return failed_capture(self.name,
                                  why or "the message identity changed during the copy")

        invalid = self._validate_capture_text(after, text, anchor, still)
        if invalid:
            return failed_capture(self.name, invalid)

        accessible = scoping.message_primary_text(
            still.container, self._conversation_region(), self._composer_region())
        log.info("%s captured %s chars via the hovered message Copy control (identity %s)",
                 self.name, len(text), identity[:12])
        return CaptureResult(text=text, source_app=self.name, message_identity=identity,
                             capture_method=CAPTURE_METHOD_COPY_CONTROL,
                             source_element_description=description,
                             verified=True, completeness="proven",
                             accessible_char_count=len(accessible))

    # --------------------------------------------------------------- receipt
    def composer_text(self) -> str:
        tree = self._tree()
        if tree is None:
            return ""
        nodes = uia.edit_nodes(tree, self._composer_region())
        return nodes[-1].name if nodes else ""

    def receipt_present(self, text: str) -> bool:
        tree = self._tree(fresh=True)
        if tree is None:
            return False
        return scoping.receipt_outside_composer(
            tree, text, self._conversation_region(), self._composer_region())

    # ------------------------------------------------------------- diagnostics
    def is_capacity_blocked(self) -> bool:
        """Capacity detection from UIA text nodes only; no page-wide copy."""
        try:
            tree = self._tree(fresh=True)
            if tree is None:
                return False
            return scoping.tree_has_capacity_marker(
                tree, self._conversation_region(), self._composer_region())
        except Exception:
            return False

    # ------------------------------------------------------------------ send
    # ------------------------------------------------------ composer prepare
    def _composer_edit_node(self) -> Optional[scoping.Node]:
        """The largest edit control whose centre is inside the composer region."""
        tree = self._tree(fresh=True)
        if tree is None:
            return None
        nodes = uia.edit_nodes(tree, self._composer_region())
        if not nodes:
            return None
        node = max(nodes, key=lambda n: n.rect.width * n.rect.height)
        if node.rect.width < 40 or node.rect.height < 10:
            return None
        return node

    @staticmethod
    def _keyboard_focus(node: scoping.Node) -> Optional[bool]:
        """True/False from the control itself, or None when it cannot be read."""
        control = node.control
        if control is None:
            return None
        try:
            return bool(control.HasKeyboardFocus)
        except Exception:
            pass
        try:
            # UIA_HasKeyboardFocusPropertyId
            return bool(control.GetCurrentPropertyValue(30001))
        except Exception:
            return None

    def _focus_and_verify(self, node: scoping.Node) -> Optional[bool]:
        """Ask the composer edit control for focus; return its reported state."""
        control = node.control
        if control is not None:
            try:
                control.SetFocus()
            except Exception as exc:
                log.debug("%s composer SetFocus failed: %s", self.name, exc)
        state = self._keyboard_focus(node)
        if state is True:
            return True
        region = self._composer_region()
        cx = (node.rect.left + node.rect.right) // 2
        cy = (node.rect.top + node.rect.bottom) // 2
        if region is not None and not region.contains(cx, cy):
            log.warning("%s composer edit control is outside the composer region", self.name)
            return False
        # A click only places the caret; it never proves ownership by itself.
        winput.click(cx, cy, settle=0.15)
        return self._keyboard_focus(node)

    def _composer_focus(self, timeout: float = 1.5) -> tuple[Optional[scoping.Node], bool, str]:
        """Return (composer edit node, focus proven, failure reason)."""
        deadline = time.time() + max(0.0, timeout)
        reason = "the message composer was not found in the accessibility tree"
        while True:
            node = self._composer_edit_node()
            if node is not None:
                state = self._focus_and_verify(node)
                if state is True:
                    return node, True, ""
                if state is None:
                    # Focus cannot be read; the caller must prove the ownership
                    # by the pasted text before Enter is allowed.
                    return node, False, "the composer focus state cannot be read"
                reason = "the message composer did not take the keyboard focus"
            if time.time() >= deadline:
                return None, False, reason
            time.sleep(0.1)

    def _prepare_composer(self, text: str) -> tuple[bool, str, bool]:
        """Focus the composer, replace its text and confirm the payload.

        Returns (prepared, reason, composer_confirmed).  Nothing is submitted.
        """
        node, proven, reason = self._composer_focus(
            float(get(self.cfg, "timeouts.composer_focus_timeout_s", 1.5)))
        if node is None:
            return False, reason, False
        c_rect = self._composer_region()
        before = vision.grab(c_rect) if c_rect else None

        # Composer-scoped replacement only, after the composer owns the focus.
        winput.select_all_and_delete(settle=0.2)
        clipboard.set_text(text)
        winput.paste(settle=0.5)
        time.sleep(0.35)

        uia.invalidate_cache(self.window.hwnd)
        visible = self.composer_text()
        if visible.strip():
            if normalize(text)[:80] not in normalize(visible):
                return False, "the composer does not contain the intended message", False
            return True, "", True

        # No readable composer text: a pixel change is only accepted when the
        # focus itself was proven and the text is not confirmed.  The engine
        # still needs the receipt after Enter.
        after = vision.grab(c_rect) if c_rect else None
        if not proven:
            return False, ("the composer text could not be read and its focus was not "
                           "proven; nothing was submitted"), False
        confirmed = bool(before is not None and after is not None
                         and vision.diff_ratio(before, after) > 0.01)
        if not confirmed:
            return False, "the pasted text is not visible in the composer", False
        return True, "", False

    def _receipt_within(self, text: str, timeout: float) -> bool:
        """Observe the conversation for the receipt; never resubmits."""
        deadline = time.time() + max(0.0, timeout)
        while True:
            if self.receipt_present(text):
                return True
            remaining = deadline - time.time()
            if remaining <= 0:
                return False
            time.sleep(min(1.2, max(0.05, remaining)))

    # ------------------------------------------------------ uncertain guard
    def _uncertain_sends(self) -> set[str]:
        store = getattr(self, "_uncertain_send_digests", None)
        if store is None:
            store = set()
            self._uncertain_send_digests = store
        return store

    def clear_uncertain_sends(self) -> None:
        """Called after a human resolved the transfer in the intervention panel."""
        self._uncertain_sends().clear()

    def send_message(self, text: str) -> SendResult:
        """Prepare the composer safely, submit once, then verify the receipt.

        Irreversible-send boundary: every retry happens *before* Enter.  After
        Enter this method may observe and verify, but it never presses Enter or
        pastes the same payload again.  A missing receipt is UNCERTAIN, not a
        failure to send.
        """
        if not text:
            return SendResult(False, False, "empty message refused",
                              outcome=OUTCOME_NOT_SENT)
        if not self._require():
            return SendResult(False, False, f"{self.name} window is not available",
                              outcome=OUTCOME_NOT_SENT)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if digest in self._uncertain_sends():
            return SendResult(
                False, False,
                "an earlier submission of this exact message is unconfirmed; "
                "inspect the destination and resolve the transfer before any resend",
                send_attempted=True, enter_attempted=True,
                outcome=OUTCOME_UNCERTAIN)

        self.focus()
        restore = bool(get(self.cfg, "behavior.restore_clipboard", True))
        prepare_retries = int(get(self.cfg, "timeouts.send_retries", 2))
        verify_timeout = float(get(self.cfg, "timeouts.verify_timeout_s", 20))
        saved = clipboard.snapshot()
        last = "not attempted"
        confirmed = False
        attempt = 0
        try:
            prepared = False
            for attempt in range(prepare_retries + 1):
                try:
                    prepared, last, confirmed = self._prepare_composer(text)
                except clipboard.ClipboardError as exc:
                    prepared, last = False, f"clipboard error: {exc}"
                except Exception as exc:
                    prepared, last = False, f"{type(exc).__name__}: {exc}"
                    log.exception("%s send preparation failed", self.name)
                if prepared:
                    break
                log.warning("%s send preparation %s failed: %s",
                            self.name, attempt + 1, last)
            if not prepared:
                return SendResult(False, False, last, attempt,
                                  outcome=OUTCOME_NOT_SENT)

            # ---- irreversible boundary: from here the payload may be live ----
            try:
                winput.press_enter(settle=0.6)
            except Exception as exc:
                self._uncertain_sends().add(digest)
                log.error("%s Enter call failed after it may have been accepted: %s",
                          self.name, exc)
                return SendResult(
                    False, False,
                    f"Enter may have been accepted, then the input call failed: {exc}",
                    attempt, confirmed, send_attempted=True, enter_attempted=True,
                    outcome=OUTCOME_UNCERTAIN)

            try:
                delivered = self._receipt_within(text, verify_timeout)
            except Exception as exc:
                delivered = False
                last = f"receipt check failed: {type(exc).__name__}: {exc}"
                log.exception("%s receipt check raised", self.name)
            if delivered:
                return SendResult(True, True, f"message committed in {self.name}",
                                  attempt, confirmed, send_attempted=True,
                                  enter_attempted=True, receipt_verified=True,
                                  outcome=OUTCOME_VERIFIED_SENT)
            self._uncertain_sends().add(digest)
            reason = (
                "Enter was pressed but the message was not found in the "
                f"{self.name} conversation within {int(verify_timeout)} seconds")
            if last and last != "not attempted":
                reason = f"{reason} ({last})"
            log.warning("%s %s", self.name, reason)
            return SendResult(False, False, reason, attempt, confirmed,
                              send_attempted=True, enter_attempted=True,
                              outcome=OUTCOME_UNCERTAIN)
        finally:
            if restore:
                saved.restore()
