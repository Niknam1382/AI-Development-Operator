"""Pure text helpers: message extraction from copied page text, capacity and
allowance detection. No UI calls here, so every function is unit testable.
"""
from __future__ import annotations
import re
from typing import Iterable, Optional, Tuple

_WS = re.compile(r"\s+")


def normalize_with_map(text: str) -> Tuple[str, list[int]]:
    """Collapse whitespace and keep a map from normalized index to original."""
    out_chars: list[str] = []
    mapping: list[int] = []
    in_space = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if not in_space:
                out_chars.append(" ")
                mapping.append(i)
                in_space = True
        else:
            out_chars.append(ch)
            mapping.append(i)
            in_space = False
    return "".join(out_chars).strip(), mapping


def normalize(text: str) -> str:
    return _WS.sub(" ", (text or "")).strip()


# UI text that follows the conversation body in copied page text.
UI_TAIL_PATTERNS = [
    re.compile(r"\bBuild\s+Plan\s+Mission\s+Skills\b"),
    re.compile(r"ChatGPT can make mistakes"),
    re.compile(r"Context window full"),
    re.compile(r"Start a new chat with an automatic summary"),
    re.compile(r"Convert to PDF"),
    re.compile(r"\bRead aloud\b"),
    re.compile(r"Upgrade to continue here"),
    re.compile(r"\bAsk ChatGPT\b"),
    re.compile(r"\bType a message\b"),
    re.compile(r"\bWrite a message\b"),
    re.compile(r"\n\s*DeepSeek V4\.\d+ Flash[^\n]*\n"),
    re.compile(r"\bUpgrade to Plus\b"),
]


def _strip_ui_tail(text: str) -> str:
    cut = len(text)
    for pattern in UI_TAIL_PATTERNS:
        matches = list(pattern.finditer(text))
        if matches:
            cut = min(cut, matches[-1].start())
    return text[:cut]


def extract_last_response(page_text: str, last_user_message: str) -> str:
    """Return everything the assistant said after the last message we sent.

    The anchor is the exact text of our last sent message, so the assistant
    response that belongs to it can be cut out of the whole page transcript.
    """
    if not page_text:
        return ""
    if not last_user_message or not last_user_message.strip():
        return ""
    norm_page, mapping = normalize_with_map(page_text)
    norm_msg = normalize(last_user_message)

    anchors = []
    for size in (120, 60, 30):
        if len(norm_msg) >= size:
            anchors.append(norm_msg[:size])
    if not anchors:
        anchors.append(norm_msg)

    start_norm = -1
    used = ""
    for anchor in anchors:
        if not anchor:
            continue
        idx = norm_page.rfind(anchor)
        if idx >= 0:
            start_norm = idx + len(anchor)
            used = anchor
            break
    if start_norm < 0:
        return ""

    # Walk to the end of the displayed user message when it is only partially shown.
    tail_anchor = norm_msg[-90:] if len(norm_msg) >= 90 else norm_msg
    if tail_anchor and tail_anchor != used:
        idx2 = norm_page.find(tail_anchor, start_norm)
        if idx2 >= 0:
            start_norm = idx2 + len(tail_anchor)

    start_orig = mapping[start_norm] if start_norm < len(mapping) else len(page_text)
    body = page_text[start_orig:]
    body = _strip_ui_tail(body)
    body = re.sub(r"^[\s:：\-–—]+", "", body)
    body = re.sub(r"\s+$", "", body)
    # Drop a lone trailing status word the UI leaves behind.
    body = re.sub(r"\n\s*(Working|Thinking|Writing)\s*$", "", body)
    return body.strip()


CAPACITY_MARKERS = [
    "context window full",
    "start a new chat with an automatic summary",
    "upgrade to continue here with more context",
    "reached the maximum length",
    "maximum length for a message",
    "conversation is too long",
    "reached the limit of messages",
    "you've reached the limit",
    "context window is full",
    "start a new chat to continue",
    "continue in a new chat",
    "continue this conversation in a new chat",
    "به حداکثر طول مکالمه",
    "حداکثر طول مجاز",
    "ادامه در یک چت جدید",
    "ادامه در چت جدید",
    "مکالمه به پایان اعتبار",
]


def detect_capacity(page_text: str) -> bool:
    low = normalize(page_text).lower()
    return any(marker.lower() in low for marker in CAPACITY_MARKERS)


def parse_freebuff_allowance(page_text: str) -> Tuple[Optional[str], Optional[str]]:
    """Read 'Daily hours HH:MM' and 'Session remaining MM:SS' from the sidebar."""
    if not page_text:
        return None, None
    daily = None
    session = None
    daily_match = re.search(r"Daily hours\s+(\d{1,3}:\d{2})", page_text)
    if daily_match:
        daily = daily_match.group(1)
    session_match = re.search(r"Session remaining\s+(\d{1,3}:\d{2})", page_text)
    if session_match:
        session = session_match.group(1)
    return daily, session


def message_present(page_text: str, message: str) -> bool:
    """Was this message actually pasted into the conversation?"""
    if not page_text or not message:
        return False
    norm_page = normalize(page_text)
    norm_msg = normalize(message)
    if not norm_msg:
        return False
    probe = norm_msg[:80]
    return probe in norm_page


def head(text: str, n: int = 160) -> str:
    flat = normalize(text)
    return flat[:n] + ("..." if len(flat) > n else "")
