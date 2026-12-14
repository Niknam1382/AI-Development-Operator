"""Thin UI Automation helpers.

Chromium exposes the page tree only after an accessibility client asks for it.
The first call in this module wakes that tree up, so every later lookup is cheap.

Version 1.1 adds:
- a converted :class:`scoping.Node` tree so message scoping is pure and testable;
- a short-lived tree cache so a status poll does not walk the whole tree every
  second (invalidated by TTL, window change or an explicit refresh).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import uiautomation as auto

from .adapters.scoping import Node
from .winput import Rect

log = logging.getLogger("uia")

BUTTON = "ButtonControl"
EDIT = "EditControl"
TEXT = "TextControl"
LINK = "LinkControl"
DOC = "DocumentControl"
GROUP = "GroupControl"

_MAX_DEPTH = 40
_MAX_NODES = 4000

_TREE_TTL = 0.4
_tree_cache: dict[int, tuple[float, Node]] = {}


@dataclass
class Element:
    name: str
    control_type: str
    rect: Rect
    control: object

    def click(self) -> bool:
        try:
            center_x = (self.rect.left + self.rect.right) // 2
            center_y = (self.rect.top + self.rect.bottom) // 2
            auto.Click(center_x, center_y, waitTime=0.05)
            return True
        except Exception as exc:
            log.debug("click failed on %r: %s", self.name, exc)
            return False

    def click_control(self) -> bool:
        """Prefer the control's own invoke pattern over a screen click."""
        for pattern in ("GetInvokePattern", "GetLegacyIAccessiblePattern"):
            try:
                getattr(self.control, pattern)().Invoke()
                return True
            except Exception:
                continue
        return self.click()


def root(hwnd: int):
    try:
        return auto.ControlFromHandle(hwnd)
    except Exception:
        return None


def _to_rect(box) -> Rect:
    return Rect(int(box.left), int(box.top), int(box.right), int(box.bottom))


def _convert(control, depth: int = 0, counter: Optional[list[int]] = None) -> Optional[Node]:
    if counter is None:
        counter = [0]
    if depth > _MAX_DEPTH or counter[0] > _MAX_NODES:
        return None
    try:
        counter[0] += 1
        box = control.BoundingRectangle
        rect = _to_rect(box)
        runtime = ""
        try:
            runtime = str(control.GetRuntimeId())
        except Exception:
            runtime = ""
        automation_id = ""
        try:
            automation_id = str(control.AutomationId or "")
        except Exception:
            automation_id = ""
        node = Node(name=(control.Name or "").strip(),
                    control_type=control.ControlTypeName or "",
                    rect=rect,
                    runtime_id=runtime,
                    automation_id=automation_id,
                    control=control)
        for child in control.GetChildren():
            sub = _convert(child, depth + 1, counter)
            if sub is not None:
                node.attach(sub)
        return node
    except Exception:
        return None


def node_tree(hwnd: int, ttl: float = _TREE_TTL) -> Optional[Node]:
    """Converted accessibility tree, cached for `ttl` seconds."""
    now = time.time()
    cached = _tree_cache.get(hwnd)
    if cached and now - cached[0] < ttl:
        return cached[1]
    node = root(hwnd)
    if node is None:
        return None
    converted = _convert(node)
    if converted is None:
        return None
    _tree_cache[hwnd] = (now, converted)
    return converted


def invalidate_cache(hwnd: Optional[int] = None) -> None:
    if hwnd is None:
        _tree_cache.clear()
    else:
        _tree_cache.pop(hwnd, None)


# --------------------------------------------------------------- legacy helpers
def _collect(control, out: list[Element], types: set[str], depth: int = 0) -> None:
    if depth > _MAX_DEPTH or len(out) > _MAX_NODES:
        return
    try:
        control_type = control.ControlTypeName
        name = control.Name or ""
        if control_type in types and name:
            r = control.BoundingRectangle
            if r.right - r.left >= 2 and r.bottom - r.top >= 2:
                out.append(Element(name, control_type, _to_rect(r), control))
        for child in control.GetChildren():
            _collect(child, out, types, depth + 1)
    except Exception:
        return


def elements(hwnd: int, types: Iterable[str] = (BUTTON,)) -> list[Element]:
    node = root(hwnd)
    if node is None:
        return []
    out: list[Element] = []
    _collect(node, out, set(types))
    return out


def find(hwnd: int, substrings: Iterable[str], types: Iterable[str] = (BUTTON,),
         exact: bool = False) -> list[Element]:
    needles = [s.lower() for s in substrings]
    result = []
    for element in elements(hwnd, types):
        name = element.name.lower()
        if exact:
            if name in needles:
                result.append(element)
        elif any(needle in name for needle in needles):
            result.append(element)
    return result


def first(hwnd: int, substrings: Iterable[str], types: Iterable[str] = (BUTTON,),
          exact: bool = False) -> Optional[Element]:
    found = find(hwnd, substrings, types, exact=exact)
    return found[0] if found else None


def wait_for(hwnd: int, substrings: Iterable[str], timeout: float = 10.0,
             types: Iterable[str] = (BUTTON,), cancel=None) -> Optional[Element]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cancel is not None and cancel():
            return None
        found = first(hwnd, substrings, types)
        if found is not None:
            return found
        time.sleep(0.5)
    return None


def set_edit_text(element: Element, text: str) -> bool:
    """Put text into an edit control through the value pattern, then verify."""
    try:
        element.control.GetValuePattern().SetValue(text)
        value = element.control.GetValuePattern().Value
        if value == text:
            return True
    except Exception as exc:
        log.debug("SetValue failed: %s", exc)
    return False


def edit_text(element: Element) -> str:
    try:
        return element.control.GetValuePattern().Value or ""
    except Exception:
        return ""


def button_names(hwnd: int) -> list[str]:
    return [e.name for e in elements(hwnd, (BUTTON,))]


def edit_nodes(tree: Optional[Node], region: Optional[Rect]) -> list[Node]:
    """Edit/Document nodes whose centre is inside `region`."""
    if tree is None:
        return []
    out = []
    for node in tree.walk():
        if node.control_type not in (EDIT, DOC):
            continue
        if region is not None:
            cx = (node.rect.left + node.rect.right) // 2
            cy = (node.rect.top + node.rect.bottom) // 2
            if not region.contains(cx, cy):
                continue
        out.append(node)
    return out
