"""ChatGPT adapter for the authenticated Chrome window.

The active tab is verified through UI Automation (no cookies, no profile files,
no network).  Version 1.1:
- a conversation is required; a bare ``chatgpt.com`` tab is not accepted;
- a new chat is only accepted when the continuation controller created it;
- the special continuation control is a single deliberate action;
- New Chat uses the real UIA control, not ``Ctrl+Shift+O``;
- Think must be verified, otherwise the caller must pause.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from .. import uia, vision, winput
from ..config import get
from ..winput import Rect
from .base import AppDetection, BaseAdapter
from .chromium import ChromiumAdapter

log = logging.getLogger("chatgpt")

SPECIAL_CONTINUATION_LABELS = (
    "start a new chat with an automatic summary",
    "continue in a new chat",
    "continue this conversation in a new chat",
    "new chat with summary",
)
NEW_CHAT_LABELS = ("new chat", "new conversation")


class ChatGptAdapter(ChromiumAdapter, BaseAdapter):
    name = "chatgpt"

    def __init__(self, config: dict):
        super().__init__(config)
        self._new_conversation_expected = False

    # ---------------- detection ----------------
    def current_url(self) -> str:
        if not self.window:
            return ""
        try:
            import uiautomation as auto
            root = auto.ControlFromHandle(self.window.hwnd)
            if root is None:
                return ""
            edit = root.EditControl(searchDepth=14, ClassName="OmniboxViewViews")
            if edit.Exists(0.5):
                return edit.GetValuePattern().Value or ""
        except Exception as exc:
            log.debug("omnibox read failed: %s", exc)
        return ""

    def expect_new_conversation(self, expected: bool) -> None:
        """Set by the engine after a deliberate continuation or New Chat click."""
        self._new_conversation_expected = expected

    def is_conversation_url(self) -> bool:
        url = self.current_url()
        return get(self.cfg, "ui.chatgpt_url_contains", "chatgpt.com").lower() in url.lower() \
            and "/c/" in url

    def detect(self) -> AppDetection:
        marker = get(self.cfg, "ui.chatgpt_url_contains", "chatgpt.com")
        proc = get(self.cfg, "ui.chrome_process", "chrome.exe")
        candidates = [w for w in winput.list_windows()
                      if w.process.lower() == proc.lower() and "Google Chrome" in w.title]
        if not candidates:
            self.window = None
            return AppDetection(found=False, detail="Chrome window not found")

        chosen = None
        detail = "the ChatGPT tab is not active in any Chrome window"
        conversation = False
        for window in candidates:
            keep = self.window
            self.window = window
            url = self.current_url()
            if marker.lower() not in url.lower():
                self.window = keep
                continue
            if "/c/" in url:
                chosen = winput.align_window(window)
                conversation = True
                break
            if self._new_conversation_expected:
                chosen = winput.align_window(window)
                conversation = False
                detail = f"new conversation expected: {url}"
                break
            detail = (f"Chrome shows {url} but no ChatGPT conversation is open "
                      f"(a conversation URL contains /c/)")
        if chosen is None:
            self.window = None
            return AppDetection(found=False, detail=detail)
        self.window = chosen
        return AppDetection(found=True, title=chosen.title, rect=chosen.rect,
                            detail=f"{self.current_url()}", process=chosen.process,
                            conversation=conversation)

    def _require(self) -> bool:
        return self.window is not None or self.detect().ok

    # ---------------- geometry ----------------
    def button_rect(self) -> Optional[Rect]:
        if not self._require():
            return None
        box = int(get(self.cfg, "ui.chatgpt_send_button.box", 46))
        dx = int(get(self.cfg, "ui.chatgpt_send_button.dx_from_right", 72))
        dy = int(get(self.cfg, "ui.chatgpt_send_button.dy_from_bottom", 50))
        r = self.window.rect
        cx, cy = r.right - dx, r.bottom - dy
        return Rect(cx - box // 2, cy - box // 2, cx + box // 2, cy + box // 2)

    def composer_point(self) -> tuple[int, int]:
        r = self.window.rect
        return (r.left + int(get(self.cfg, "ui.chatgpt_composer.dx_from_left", 400)),
                r.bottom - int(get(self.cfg, "ui.chatgpt_composer.dy_from_bottom", 53)))

    def chat_point(self) -> tuple[int, int]:
        r = self.window.rect
        return (r.left + int(get(self.cfg, "ui.chatgpt_chat_click.dx_from_left", 60)),
                r.top + int(get(self.cfg, "ui.chatgpt_chat_click.dy_from_top", 300)))

    def chat_region(self) -> Optional[Rect]:
        if not self.window:
            return None
        r = self.window.rect
        c = get(self.cfg, "ui.chatgpt_chat_region", {})
        return Rect(r.left + int(c.get("left", 30)), r.top + int(c.get("top", 150)),
                    r.right - int(c.get("right_offset", 20)), r.bottom - int(c.get("bottom_offset", 190)))

    def composer_region(self) -> Optional[Rect]:
        if not self.window:
            return None
        r = self.window.rect
        return Rect(r.left + 40, r.bottom - 120, r.right - 90, r.bottom - 15)

    def think_rect(self) -> Optional[Rect]:
        if not self.window:
            return None
        dx = int(get(self.cfg, "ui.chatgpt_think_button.dx_from_right", 216))
        dy = int(get(self.cfg, "ui.chatgpt_think_button.dy_from_bottom", 50))
        r = self.window.rect
        cx, cy = r.right - dx, r.bottom - dy
        return Rect(cx - 45, cy - 20, cx + 45, cy + 20)

    # ---------------- capacity ----------------
    def composer_ready(self) -> bool:
        tree = self._tree(fresh=True)
        if tree is None:
            return False
        return bool(uia.edit_nodes(tree, self.composer_region()))

    def disable_capacity_ui(self) -> None:
        """Close the capacity banner if it blocks the composer."""
        try:
            tree = self._tree()
            if tree is None:
                return
            for node in tree.walk():
                if node.control_type == "ButtonControl" and node.name.strip().lower() in (
                        "close", "dismiss", "dismiss banner"):
                    if self.chat_region() and self.chat_region().contains(
                            (node.rect.left + node.rect.right) // 2,
                            (node.rect.top + node.rect.bottom) // 2):
                        self._click_copy_control(node)
                        time.sleep(0.5)
                        return
        except Exception:
            pass

    # ---------------- continuation ----------------
    def _find_control(self, labels) -> Optional[uia.Element]:
        if not self._require():
            return None
        try:
            for label in labels:
                found = uia.first(self.window.hwnd, [label])
                if found is not None:
                    return found
        except Exception:
            pass
        return None

    def start_special_continuation(self) -> bool:
        """One deliberate click on the continuation control, then verify."""
        special = self._find_control(SPECIAL_CONTINUATION_LABELS)
        if special is None:
            log.info("ChatGPT has no special continuation control")
            return False
        log.warning("Using the special continuation control: %r", special.name)
        try:
            special.click_control()
        except Exception as exc:
            log.warning("continuation click failed: %s", exc)
            return False
        self.expect_new_conversation(True)
        deadline = time.time() + float(get(self.cfg, "timeouts.continuation_wait_s", 45))
        while time.time() < deadline:
            time.sleep(1.0)
            if self.detect().ok and self.composer_ready():
                time.sleep(1.0)
                log.info("Continuation produced a usable conversation at %s", self.current_url())
                return True
        log.warning("The special continuation did not produce a usable conversation")
        self.expect_new_conversation(False)
        return False

    def open_new_chat(self) -> bool:
        """Ordinary New Chat through the real UI control (never a shortcut)."""
        control = self._find_control(NEW_CHAT_LABELS)
        if control is None:
            log.warning("The ChatGPT New Chat control was not found in the UI tree")
            return False
        try:
            control.click_control()
        except Exception as exc:
            log.warning("New Chat click failed: %s", exc)
            return False
        self.expect_new_conversation(True)
        deadline = time.time() + float(get(self.cfg, "timeouts.new_chat_wait_s", 30))
        while time.time() < deadline:
            time.sleep(0.8)
            url = self.current_url()
            if "/c/" not in url and get(self.cfg, "ui.chatgpt_url_contains", "chatgpt.com") in url:
                if self.composer_ready():
                    time.sleep(0.6)
                    return True
        self.expect_new_conversation(False)
        return False

    def activate_think(self) -> bool:
        """Click the Think control and prove the selected state changed."""
        if not self._require():
            return False
        before_toggle = self._think_toggle_state()
        rect = self.think_rect()
        if rect is None:
            return False
        before = vision.grab(rect) if rect else None
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        winput.click(cx, cy, settle=0.7)
        uia.invalidate_cache(self.window.hwnd)
        after_toggle = self._think_toggle_state()
        if after_toggle is not None and before_toggle is not None and after_toggle != before_toggle:
            log.info("Think toggle state changed: %s -> %s", before_toggle, after_toggle)
            return True
        if after_toggle is True:
            log.info("Think reports the selected state")
            return True
        if before is not None:
            after = vision.grab(rect)
            changed = vision.diff_ratio(before, after, tolerance=16) > 0.01
            log.info("Think control clicked, visual change=%s", changed)
            return changed
        return False

    def _think_toggle_state(self) -> Optional[bool]:
        try:
            tree = self._tree()
            if tree is None:
                return None
            for node in tree.walk():
                label = node.name.strip().lower()
                if label.startswith("think") and node.control_type in (
                        "ButtonControl", "CheckBoxControl", "RadioButtonControl"):
                    try:
                        if hasattr(node.control, "GetTogglePattern"):
                            return bool(node.control.GetTogglePattern().ToggleState == 1)
                    except Exception:
                        return None
            return None
        except Exception:
            return None
