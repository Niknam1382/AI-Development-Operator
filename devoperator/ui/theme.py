"""Dark control-room theme for the operator window.

Colour is never the only signal: every state also carries a text label and a
glyph, so the window stays readable for colour-blind users.
"""
from __future__ import annotations

BACKGROUND = "#11141b"
SURFACE = "#171c26"
SURFACE_ALT = "#1d2431"
BORDER = "#2a3344"
TEXT = "#e6eaf2"
MUTED = "#93a0b8"
ACCENT = "#6ea8ff"
OK = "#4cc38a"
WARN = "#e6b450"
DANGER = "#ef6b7b"
INFO = "#8fb8ff"
PAUSED = "#b48cf2"

STATE_STYLES = {
    "ready": (OK, "OK"),
    "idle": (OK, "OK"),
    "generating": (WARN, "WORK"),
    "waiting": (INFO, "WAIT"),
    "unknown": (WARN, "?"),
    "paused": (PAUSED, "II"),
    "intervention": (DANGER, "!"),
    "deadline": (DANGER, "STOP"),
    "not checked": (MUTED, "-"),
    "not found": (DANGER, "X"),
    "verified": (OK, "OK"),
    "sent_unconfirmed": (WARN, "?"),
    "pending": (INFO, "..."),
    "prepared": (INFO, "..."),
    "sending": (INFO, ">"),
    "abandoned_after_human_review": (MUTED, "X"),
    "failed_before_send": (DANGER, "X"),
}

FONT_STACK = '"Vazirmatn", "Segoe UI", "Tahoma", "Noto Sans Arabic", sans-serif'
MONO_STACK = '"Cascadia Mono", "Consolas", "Courier New", monospace'


def state_style(key: str) -> tuple[str, str]:
    return STATE_STYLES.get((key or "").strip().lower(), (MUTED, "-"))


def qss(rtl: bool = False) -> str:
    return f"""
    QWidget {{
        background: {BACKGROUND};
        color: {TEXT};
        font-family: {FONT_STACK};
        font-size: 13px;
    }}
    QMainWindow, QDialog {{ background: {BACKGROUND}; }}
    QFrame#header {{
        background: {SURFACE};
        border: 1px solid {BORDER};
        border-radius: 10px;
    }}
    QFrame#card {{
        background: {SURFACE};
        border: 1px solid {BORDER};
        border-radius: 10px;
    }}
    QFrame#bottom {{
        background: {SURFACE};
        border: 1px solid {BORDER};
        border-radius: 10px;
    }}
    QLabel {{ background: transparent; }}
    QLabel#title {{ font-size: 20px; font-weight: 700; color: {TEXT}; }}
    QLabel#subtitle {{ color: {MUTED}; font-size: 12px; }}
    QLabel#cardtitle {{
        color: {MUTED};
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 1px;
        text-transform: uppercase;
    }}
    QLabel#fieldname {{ color: {MUTED}; font-size: 12px; }}
    QLabel#fieldvalue {{ color: {TEXT}; font-size: 13px; font-weight: 600; }}
    QLabel#mono {{ font-family: {MONO_STACK}; font-size: 12px; }}
    QLabel#clock {{
        font-family: {MONO_STACK};
        font-size: 24px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }}
    QLabel#statechip {{
        font-size: 13px;
        font-weight: 700;
        border-radius: 12px;
        padding: 5px 12px;
    }}
    QLabel#operation {{ font-size: 15px; font-weight: 600; }}
    QLabel#error {{ color: {DANGER}; font-weight: 600; }}
    QPushButton {{
        background: {SURFACE_ALT};
        border: 1px solid {BORDER};
        border-radius: 7px;
        padding: 8px 14px;
        color: {TEXT};
    }}
    QPushButton:hover {{ background: #253044; }}
    QPushButton:disabled {{ color: #5d6a80; border-color: #232b39; }}
    QPushButton#primary {{ background: #24457a; border-color: {ACCENT}; font-weight: 600; }}
    QPushButton#primary:hover {{ background: #2b528f; }}
    QPushButton#danger {{ background: #5c2230; border-color: {DANGER}; color: #ffffff; font-weight: 700; }}
    QPushButton#danger:hover {{ background: #75293a; }}
    QPushButton#link {{ background: transparent; border: none; color: {ACCENT}; padding: 2px; }}
    QTextEdit, QLineEdit, QComboBox, QListWidget, QTableWidget {{
        background: {SURFACE_ALT};
        border: 1px solid {BORDER};
        border-radius: 7px;
        padding: 6px;
        selection-background-color: #2f4f86;
    }}
    QHeaderView::section {{
        background: {SURFACE};
        color: {MUTED};
        border: none;
        padding: 4px;
        font-size: 11px;
    }}
    QTableWidget {{ gridline-color: {BORDER}; }}
    QCheckBox {{ color: {TEXT}; }}
    QToolTip {{ background: {SURFACE_ALT}; color: {TEXT}; border: 1px solid {BORDER}; }}
    """
