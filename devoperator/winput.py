"""Low-level Windows input primitives (DPI aware) plus window discovery.

No hardcoded screen coordinates are used: every position is derived from the
live window rectangle. Windows are matched by process name, class and title.
"""
from __future__ import annotations
import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass
from typing import Iterable, Optional

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

VK_SHIFT = 0x10
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


def set_dpi_awareness() -> None:
    """Make every coordinate physical pixels, matching screenshots."""
    try:
        # PER_MONITOR_AWARE_V2
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    process: str
    rect: Rect

    def point(self, dx: int = 0, dy: int = 0) -> tuple[int, int]:
        return (self.rect.left + dx, self.rect.top + dy)


def _process_name(pid: int) -> str:
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.split("\\")[-1]
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _window_rect(hwnd: int) -> Rect:
    # DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS) gives the visible frame.
    try:
        r = wt.RECT()
        dwm = ctypes.windll.dwmapi
        if dwm.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
            return Rect(r.left, r.top, r.right, r.bottom)
    except Exception:
        pass
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return Rect(r.left, r.top, r.right, r.bottom)


def uia_rect(hwnd: int) -> Optional[Rect]:
    """Accessibility-tree bounds. These match screenshot pixels exactly."""
    try:
        import uiautomation as auto
        control = auto.ControlFromHandle(hwnd)
        if control is None:
            return None
        r = control.BoundingRectangle
        if r.right - r.left < 50 or r.bottom - r.top < 50:
            return None
        return Rect(r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


def align_window(window: WindowInfo) -> WindowInfo:
    """Prefer accessibility bounds so screen coordinates match screenshots."""
    r = uia_rect(window.hwnd)
    if r is None:
        return window
    return WindowInfo(window.hwnd, window.title, window.class_name, window.process, r)


def list_windows() -> list[WindowInfo]:
    result: list[WindowInfo] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = _window_rect(hwnd)
        if rect.width <= 50 or rect.height <= 50:
            return True
        result.append(WindowInfo(int(hwnd), title.value, cls.value,
                                 _process_name(pid.value), rect))
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return result


def find_window(title_contains: str, process: str = "", class_name: str = "") -> Optional[WindowInfo]:
    best = None
    for w in list_windows():
        if title_contains.lower() not in w.title.lower():
            continue
        if process and w.process.lower() != process.lower():
            continue
        if class_name and w.class_name != class_name:
            continue
        if best is None or w.rect.width * w.rect.height > best.rect.width * best.rect.height:
            best = w
    return align_window(best) if best else None


def get_foreground_title() -> str:
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def focus_window(hwnd: int, settle: float = 0.35) -> bool:
    """Bring a window to the front. Returns True when it is foreground."""
    if user32.GetForegroundWindow() == hwnd:
        return True
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if user32.GetForegroundWindow() != hwnd:
        # AttachThreadInput trick, allowed for foreground changes only.
        fg = user32.GetForegroundWindow()
        t_fg = user32.GetWindowThreadProcessId(fg, None)
        t_me = kernel32.GetCurrentThreadId()
        try:
            user32.AttachThreadInput(t_me, t_fg, True)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(t_me, t_fg, False)
        except Exception:
            pass
    time.sleep(settle)
    return user32.GetForegroundWindow() == hwnd


def _send_mouse(x: int, y: int, down: bool) -> None:
    user32.SetCursorPos(int(x), int(y))
    if down:
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    else:
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def click(x: int, y: int, settle: float = 0.25) -> None:
    _send_mouse(x, y, True)
    time.sleep(0.03)
    _send_mouse(x, y, False)
    time.sleep(settle)


def move(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))


def cursor_pos() -> Optional[tuple[int, int]]:
    """Current pointer position in physical pixels, or None when unavailable."""
    try:
        point = wt.POINT()
        if user32.GetCursorPos(ctypes.byref(point)):
            return (int(point.x), int(point.y))
    except Exception:
        pass
    return None


def shift_click(x: int, y: int, settle: float = 0.3) -> None:
    user32.keybd_event(VK_SHIFT, 0, 0, 0)
    time.sleep(0.05)
    try:
        click(x, y, settle=0.15)
    finally:
        user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(settle)


def _sendkeys(keys: str) -> None:
    import uiautomation as auto
    auto.SendKeys(keys, waitTime=0.05)


def press(*keys: str, settle: float = 0.25) -> None:
    for key in keys:
        _sendkeys(key)
        time.sleep(0.05)
    time.sleep(settle)


def ctrl(key: str, settle: float = 0.25) -> None:
    _sendkeys("{Ctrl}" + key)
    time.sleep(settle)


def paste(settle: float = 0.4) -> None:
    _sendkeys("{Ctrl}v")
    time.sleep(settle)


def select_all_and_delete(settle: float = 0.2) -> None:
    _sendkeys("{Ctrl}a")
    time.sleep(0.08)
    _sendkeys("{Delete}")
    time.sleep(settle)


def press_enter(settle: float = 0.4) -> None:
    _sendkeys("{Enter}")
    time.sleep(settle)


def scroll(x: int, y: int, clicks: int, settle: float = 0.2) -> None:
    MOUSEEVENTF_WHEEL = 0x0800
    user32.SetCursorPos(int(x), int(y))
    delta = 120 if clicks > 0 else -120
    for _ in range(abs(int(clicks))):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
        time.sleep(0.03)
    time.sleep(settle)


def wait_until(predicate, timeout: float, interval: float = 0.5, cancel=None) -> bool:
    import time as _t
    deadline = _t.monotonic() + timeout
    while _t.monotonic() < deadline:
        if cancel is not None and cancel():
            return False
        try:
            if predicate():
                return True
        except Exception:
            pass
        _t.sleep(interval)
    return False
