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

from .. import uia, winput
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

# Labels that can carry a Think / reasoning mode.
THINK_LABELS = ("think", "deep think", "extended thinking", "reasoning")
THINK_CONTROL_TYPES = ("ButtonControl", "CheckBoxControl", "RadioButtonControl",
                       "MenuItemControl", "ListItemControl")
SELECTED_WORDS = ("selected", "checked", "active", "✓", "✔")

# Accessible text that can prove a continuation carried a summary of the old
# conversation.  Only what the UI exposes can be checked.
CONTINUATION_CONTEXT_MARKERS = (
    "automatic summary",
    "here is a summary",
    "summary of the previous",
    "summary of our",
    "continued from",
    "resumed from",
    "previous conversation",
    "previous chat",
    "summary:",
)


class ChatGptAdapter(ChromiumAdapter, BaseAdapter):
    name = "chatgpt"

    def __init__(self, config: dict):
        super().__init__(config)
        self._new_conversation_expected = False
        self._continuation_clicks = 0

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

    def continuation_was_attempted(self) -> bool:
        """True once the special continuation control was clicked."""
        return self._continuation_clicks > 0

    def _continuation_context_present(self) -> bool:
        """Visible accessible evidence that the summary/context was supplied."""
        tree = self._tree(fresh=True)
        if tree is None:
            return False
        for node in tree.walk():
            if node.control_type not in ("TextControl", "DocumentControl",
                                         "GroupControl", "HeadingControl"):
                continue
            label = " ".join((node.name or "").lower().split())
            if len(label) < 12:
                continue
            if self._composer_region() is not None and self._composer_region().contains(
                    (node.rect.left + node.rect.right) // 2,
                    (node.rect.top + node.rect.bottom) // 2):
                continue
            if any(marker in label for marker in CONTINUATION_CONTEXT_MARKERS):
                return True
        return False

    def start_special_continuation(self) -> bool:
        """One deliberate click on the continuation control, then verify.

        Verification requires a *different* conversation URL, a usable composer
        and, when configured, visible accessible evidence of the summary.  The
        control is never clicked a second time by this process.
        """
        if self._continuation_clicks > 0:
            log.warning("The special continuation was already activated; not clicking twice")
            return False
        special = self._find_control(SPECIAL_CONTINUATION_LABELS)
        if special is None:
            log.info("ChatGPT has no special continuation control")
            return False
        before_url = self.current_url()
        log.warning("Using the special continuation control: %r", special.name)
        try:
            special.click_control()
        except Exception as exc:
            log.warning("continuation click failed: %s", exc)
            return False
        self._continuation_clicks += 1
        self.expect_new_conversation(True)
        check_context = bool(get(self.cfg, "behavior.verify_continuation_context", True))
        deadline = time.time() + float(get(self.cfg, "timeouts.continuation_wait_s", 45))
        while time.time() < deadline:
            time.sleep(1.0)
            detection = self.detect()
            url = self.current_url()
            if not detection.ok or not detection.conversation:
                continue
            if before_url and url == before_url:
                continue
            if not self.composer_ready():
                continue
            if check_context and not self._continuation_context_present():
                continue
            time.sleep(0.5)
            log.info("Continuation verified: new conversation at %s (summary evidence "
                     "%s)", url, "required and present" if check_context else "not required")
            return True
        log.warning("The special continuation did not produce a verified new conversation "
                    "with visible summary evidence")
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

    @staticmethod
    def _node_selected_state(node) -> Optional[bool]:
        """True/False from an accessibility pattern, or None when unreadable."""
        control = getattr(node, "control", None)
        if control is None:
            label = (getattr(node, "name", "") or "").strip().lower()
            if any(word in label for word in SELECTED_WORDS):
                return True
            return None
        try:
            state = int(control.GetTogglePattern().ToggleState)
            if state in (0, 1):
                return state == 1
            # 2 = indeterminate: not a reliable selected signal.
        except Exception:
            pass
        try:
            return bool(control.GetSelectionItemPattern().IsSelected)
        except Exception:
            pass
        try:
            legacy = control.GetLegacyIAccessiblePattern()
            return bool(int(legacy.State) & 0x4)  # STATE_SYSTEM_SELECTED
        except Exception:
            pass
        label = (getattr(node, "name", "") or "").strip().lower()
        if any(word in label for word in SELECTED_WORDS):
            return True
        return None

    def _think_control(self):
        """The Think button/toggle itself."""
        tree = self._tree(fresh=True)
        if tree is None:
            return None
        for node in tree.walk():
            label = (node.name or "").strip().lower()
            if not label or node.control_type not in THINK_CONTROL_TYPES:
                continue
            if not any(hint in label for hint in THINK_LABELS):
                continue
            return node
        return None

    def _inside_composer(self, node) -> bool:
        region = self._composer_region()
        if region is None:
            return False
        cx = (node.rect.left + node.rect.right) // 2
        cy = (node.rect.top + node.rect.bottom) // 2
        return region.contains(cx, cy)

    def _think_selected_state(self) -> Optional[bool]:
        """Selected state of the Think control (None = no reliable signal)."""
        try:
            node = self._think_control()
            if node is None:
                return None
            return self._node_selected_state(node)
        except Exception:
            return None

    def _think_menu_selected(self) -> Optional[bool]:
        """True only when an open Think menu shows a positively selected mode."""
        tree = self._tree(fresh=True)
        if tree is None:
            return None
        seen = False
        for node in tree.walk():
            if node.control_type not in THINK_CONTROL_TYPES:
                continue
            label = (node.name or "").strip().lower()
            if not label:
                continue
            if not any(hint in label for hint in THINK_LABELS):
                continue
            if self._inside_composer(node):
                continue
            seen = True
            if self._node_selected_state(node) is True:
                return True
        return False if seen else None

    def _activate_node(self, node) -> bool:
        control = getattr(node, "control", None)
        if control is not None:
            for pattern in ("GetInvokePattern", "GetLegacyIAccessiblePattern"):
                try:
                    getattr(control, pattern)().Invoke()
                    return True
                except Exception:
                    continue
        cx = (node.rect.left + node.rect.right) // 2
        cy = (node.rect.top + node.rect.bottom) // 2
        try:
            winput.click(cx, cy, settle=0.5)
            return True
        except Exception as exc:
            log.warning("Think control click failed: %s", exc)
            return False

    def activate_think(self) -> bool:
        """Select Think and prove it through the accessibility tree.

        A pixel change or the appearance of a menu is not proof.  When no
        selected state can be read, this returns False and the engine stops.
        """
        if not self._require():
            return False
        try:
            if self._think_selected_state() is True:
                log.info("Think already reports the selected state")
                return True
        except Exception:
            pass

        node = self._think_control()
        if node is not None:
            if not self._activate_node(node):
                return False
        else:
            rect = self.think_rect()
            if rect is None:
                return False
            cx = (rect.left + rect.right) // 2
            cy = (rect.top + rect.bottom) // 2
            try:
                winput.click(cx, cy, settle=0.7)
            except Exception as exc:
                log.warning("Think click failed: %s", exc)
                return False
        uia.invalidate_cache(self.window.hwnd)

        timeout = float(get(self.cfg, "timeouts.think_verify_timeout_s", 3.0))
        deadline = time.time() + max(0.0, timeout)
        while True:
            if self._think_selected_state() is True:
                log.info("Think selected state verified")
                return True
            if self._think_menu_selected() is True:
                log.info("Think mode verified through the open menu")
                return True
            if time.time() >= deadline:
                break
            time.sleep(0.2)
        log.warning("Think could not be verified; no pixel change is accepted as proof")
        try:
            winput.press("{Esc}")
        except Exception:
            pass
        return False
