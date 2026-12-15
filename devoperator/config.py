"""Configuration with safe defaults, stored as JSON next to the app."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from typing import Any

from .paths import CONFIG_PATH, ensure_dirs

DEFAULTS: dict[str, Any] = {
    "schedule": {
        "start_time": "00:00",
        "stop_time": "20:30",
        "soft_report_time": "20:00",
        "request_final_report_at_checkpoint": True,
        # Deprecated in v1.1: nothing is sent at or after the hard stop.
        "request_final_report_at_deadline": False,
        "final_report_prompt": (
            "The daily operating window is closing now. Do not start new work. "
            "Write a short final progress report: what is done, what is left, "
            "and the exact next step for tomorrow."
        ),
    },
    "ui": {
        "freebuff_title_contains": "Freebuff",
        "freebuff_process": "Freebuff.exe",
        "chrome_process": "chrome.exe",
        "chatgpt_url_contains": "chatgpt.com",
        "freebuff_send_button": {"dx_from_right": 78, "dy_from_bottom": 66, "box": 46},
        "chatgpt_send_button": {"dx_from_right": 72, "dy_from_bottom": 50, "box": 46},
        "freebuff_composer": {"dx_from_left": 700, "dy_from_bottom": 128},
        "chatgpt_composer": {"dx_from_left": 400, "dy_from_bottom": 53},
        "freebuff_chat_click": {"dx_from_left": 700, "dy_from_top": 420},
        "chatgpt_chat_click": {"dx_from_left": 60, "dy_from_top": 300},
        "freebuff_chat_region": {"left": 280, "top": 60, "right_offset": 20, "bottom_offset": 300},
        "chatgpt_chat_region": {"left": 30, "top": 150, "right_offset": 20, "bottom_offset": 190},
        "chatgpt_think_button": {"dx_from_right": 216, "dy_from_bottom": 50},
        "chrome_new_chat_keys": "{Ctrl}{Shift}o",
    },
    "timeouts": {
        "poll_interval_s": 1.0,
        "stable_checks": 3,
        "stable_gap_s": 2.5,
        "idle_max_wait_s": 3600,
        "capture_retries": 3,
        "capture_retry_gap_s": 1.5,
        "capture_stability_gap_s": 1.5,
        "capture_verify_repeat": True,
        "min_capture_chars": 4,
        "min_freebuff_chars": 40,
        "min_chatgpt_chars": 20,
        "unknown_state_limit_s": 90,
        "allowance_interval_s": 900,
        "continuation_wait_s": 45,
        "new_chat_wait_s": 30,
        "send_retries": 2,
        "clipboard_timeout_s": 3.0,
        "verify_timeout_s": 20.0,
        "window_wait_s": 30.0,
        "capacity_check": True,
        "hover_toolbar_timeout_s": 2.0,
        "composer_focus_timeout_s": 1.5,
        "think_verify_timeout_s": 3.0,
    },
    "bootstrap": {
        "initial_freebuff_prompt": "",
    },
    "behavior": {
        "supervised_mode": True,
        "max_cycles": 0,
        "restore_clipboard": True,
        "allow_new_chat_fallback": True,
        "use_special_continuation": True,
        "activate_think_in_new_chat": True,
        "hover_for_copy_toolbar": True,
        "hover_delay_s": 0.35,
        "hover_reset_delay_s": 0.12,
        "scroll_to_bottom_max_steps": 12,
        "scroll_step_clicks": 6,
        "verify_capture_completeness": True,
        "require_composer_focus": True,
        "verify_continuation_context": True,
        "language": "fa",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path | None = None) -> dict:
    ensure_dirs()
    p = Path(path) if path else CONFIG_PATH
    data: dict = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    cfg = _deep_merge(DEFAULTS, data)
    if not p.exists():
        save_config(cfg, p)
    return cfg


def save_config(cfg: dict, path: Path | None = None) -> None:
    p = Path(path) if path else CONFIG_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def get(cfg: dict, dotted: str, default: Any = None) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def set_value(cfg: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = cfg
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
