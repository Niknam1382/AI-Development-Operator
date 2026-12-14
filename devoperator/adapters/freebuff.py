"""Freebuff Desktop adapter.

Freebuff is an Electron window.  Version 1.1 requires a verified process
identity: a plain Chromium window is never accepted as Freebuff (the audit found
that the old class-name fallback could select Chrome).
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from .. import vision, winput
from ..config import get
from ..winput import Rect
from . import scoping
from .base import AppDetection, BaseAdapter
from .chromium import ChromiumAdapter

log = logging.getLogger("freebuff")


class FreebuffAdapter(ChromiumAdapter, BaseAdapter):
    name = "freebuff"

    # ---------------- detection ----------------
    def detect(self) -> AppDetection:
        cfg = self.cfg
        title = get(cfg, "ui.freebuff_title_contains", "Freebuff")
        proc = get(cfg, "ui.freebuff_process", "Freebuff.exe")
        window = winput.find_window(title, process=proc)
        if window is None:
            self.window = None
            closest = winput.find_window(title)
            detail = ("Freebuff window not found"
                      if closest is None
                      else f"a window titled {closest.title!r} exists but its process "
                           f"{closest.process!r} is not {proc!r}")
            return AppDetection(found=False, detail=detail)
        if not window.process or window.process.lower() != proc.lower():
            self.window = None
            return AppDetection(found=False, detail=f"process identity mismatch: {window.process!r}")
        self.window = window
        if window.rect.width < 600 or window.rect.height < 400:
            return AppDetection(found=False, title=window.title, rect=window.rect,
                                detail="Freebuff window is too small")
        return AppDetection(found=True, title=window.title, rect=window.rect,
                            detail=f"pid={window.hwnd} {window.rect.width}x{window.rect.height}",
                            process=window.process)

    def _require(self) -> bool:
        return self.window is not None or self.detect().ok

    # ---------------- geometry ----------------
    def button_rect(self) -> Optional[Rect]:
        if not self._require():
            return None
        cfg = self.cfg
        box = int(get(cfg, "ui.freebuff_send_button.box", 46))
        dx = int(get(cfg, "ui.freebuff_send_button.dx_from_right", 78))
        dy = int(get(cfg, "ui.freebuff_send_button.dy_from_bottom", 66))
        r = self.window.rect
        cx = r.right - dx
        cy = r.bottom - dy
        return Rect(cx - box // 2, cy - box // 2, cx + box // 2, cy + box // 2)

    def composer_point(self) -> tuple[int, int]:
        r = self.window.rect
        return (r.left + int(get(self.cfg, "ui.freebuff_composer.dx_from_left", 700)),
                r.bottom - int(get(self.cfg, "ui.freebuff_composer.dy_from_bottom", 128)))

    def chat_point(self) -> tuple[int, int]:
        r = self.window.rect
        return (r.left + int(get(self.cfg, "ui.freebuff_chat_click.dx_from_left", 700)),
                r.top + int(get(self.cfg, "ui.freebuff_chat_click.dy_from_top", 420)))

    def chat_region(self) -> Optional[Rect]:
        if not self.window:
            return None
        r = self.window.rect
        c = get(self.cfg, "ui.freebuff_chat_region", {})
        return Rect(r.left + int(c.get("left", 280)), r.top + int(c.get("top", 60)),
                    r.right - int(c.get("right_offset", 20)), r.bottom - int(c.get("bottom_offset", 300)))

    def composer_region(self) -> Optional[Rect]:
        if not self.window:
            return None
        r = self.window.rect
        return Rect(r.left + 460, r.bottom - 220, r.right - 30, r.bottom - 70)

    # ---------------- allowance ----------------
    def allowance(self) -> tuple[Optional[str], Optional[str]]:
        """Read the sidebar allowance labels from UIA text nodes only.

        Low frequency and read-only: no page selection, no clipboard change.
        """
        if not self._require():
            return None, None
        try:
            tree = self._tree(fresh=True)
        except Exception:
            return None, None
        if tree is None:
            return None, None
        try:
            return scoping.allowance_from_tree(tree)
        except Exception:
            return None, None

    def transcript_images(self, count: int, gap: float) -> list:
        rect = self.chat_region()
        if rect is None:
            return []
        images = []
        for i in range(count):
            images.append(vision.grab(rect))
            if i < count - 1:
                time.sleep(gap)
        return images
