"""GUI demo mode: renders the window with fake data.

This module never imports an adapter, never lists windows and never touches
Freebuff or Chrome.  It exists so the interface can be inspected safely.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta

from ..config import load_config


class DemoStorage:
    def __init__(self):
        now = datetime.now()
        self._transfers = [
            {"created_at": (now - timedelta(minutes=4)).isoformat(timespec="seconds"),
             "source_app": "freebuff", "target_app": "chatgpt",
             "content": "x" * 4210, "status": "verified"},
            {"created_at": (now - timedelta(minutes=9)).isoformat(timespec="seconds"),
             "source_app": "chatgpt", "target_app": "freebuff",
             "content": "y" * 980, "status": "verified"},
            {"created_at": (now - timedelta(minutes=15)).isoformat(timespec="seconds"),
             "source_app": "freebuff", "target_app": "chatgpt",
             "content": "z" * 3000, "status": "sent_unconfirmed"},
        ]
        self._events = [
            {"ts": now.isoformat(timespec="seconds"), "level": "INFO",
             "message": "WAIT_CHATGPT -> CAPTURE_CHATGPT"},
            {"ts": (now - timedelta(minutes=1)).isoformat(timespec="seconds"),
             "level": "INFO", "message": "ChatGPT capture accepted (4210 chars)"},
            {"ts": (now - timedelta(minutes=3)).isoformat(timespec="seconds"),
             "level": "WARNING", "message": "Freebuff still generating after 900 s"},
        ]

    def recent_transfers(self, limit=6):
        return self._transfers[:limit]

    def recent_events(self, limit=4):
        return self._events[:limit]


class DemoEngine:
    """A tiny state machine that walks the six steps for the demo window."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.last_capture_preview = (
            "DEMO MESSAGE\n\nThis is a fake captured assistant response. "
            "It is shown so the inspector can be checked. No application was read.\n\n"
            "1. Add the readiness probe.\n2. Run the tests.\n3. Report the result.")
        self._steps = itertools.cycle(
            ["WAIT_FREEBUFF", "CAPTURE_FREEBUFF", "SEND_TO_CHATGPT", "WAIT_CHATGPT",
             "CAPTURE_CHATGPT", "SEND_TO_FREEBUFF"])
        self._phase = next(self._steps)
        self._running = False
        self._paused = False
        self._unresolved = True
        self._started = datetime.now()

    def start(self):
        self._running = True
        return True

    def pause(self, reason=""):
        self._paused = True

    def resume(self):
        self._paused = False
        return True

    def stop(self, emergency=False):
        self._running = False

    def shutdown(self):
        return True

    def resolve_transfer(self, transfer_id, delivered, actor="operator", note=""):
        self._unresolved = False
        return True

    def unresolved_transfers(self):
        if not self._unresolved:
            return []
        return [{"id": "demo-transfer-1", "source_app": "freebuff", "target_app": "chatgpt",
                 "created_at": datetime.now().isoformat(timespec="seconds"),
                 "char_count": 3000, "hash_prefix": "9f2a1c0d8e7b6a54",
                 "status": "sent_unconfirmed", "payload_preserved": True}]

    def get_status(self):
        if self._running and not self._paused:
            self._phase = next(self._steps)
        stop = datetime.now().replace(hour=20, minute=30, second=0, microsecond=0)
        remaining = max(0, int((stop - datetime.now()).total_seconds()))
        hours, rem = divmod(remaining, 3600)
        minutes, seconds = divmod(rem, 60)
        labels = {
            "WAIT_FREEBUFF": "WAITING FOR FREEBUFF",
            "CAPTURE_FREEBUFF": "CAPTURING FREEBUFF RESPONSE",
            "SEND_TO_CHATGPT": "SENDING TO CHATGPT",
            "WAIT_CHATGPT": "WAITING FOR CHATGPT",
            "CAPTURE_CHATGPT": "CAPTURING CHATGPT RESPONSE",
            "SEND_TO_FREEBUFF": "SENDING TO FREEBUFF",
        }
        operations = {
            "WAIT_FREEBUFF": "Step 1 of 6: waiting for Freebuff",
            "CAPTURE_FREEBUFF": "Step 2 of 6: capturing the Freebuff message",
            "SEND_TO_CHATGPT": "Step 3 of 6: sending to ChatGPT",
            "WAIT_CHATGPT": "Step 4 of 6: waiting for ChatGPT",
            "CAPTURE_CHATGPT": "Step 5 of 6: capturing the ChatGPT message",
            "SEND_TO_FREEBUFF": "Step 6 of 6: sending to Freebuff",
        }
        return {
            "mode": "SUPERVISED",
            "phase": self._phase,
            "phase_label": labels[self._phase],
            "freebuff": "generating" if self._phase == "WAIT_FREEBUFF" else "ready",
            "chatgpt": "generating" if self._phase == "WAIT_CHATGPT" else "ready",
            "freebuff_process": "Freebuff.exe",
            "chatgpt_process": "chrome.exe",
            "cycle": "7",
            "cycles_done": 6,
            "last_transfer": "Freebuff -> ChatGPT (4210 chars)",
            "last_error": "" if self._unresolved else "",
            "session_start": (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
            "planned_stop": stop.strftime("%Y-%m-%d %H:%M:%S"),
            "remaining": f"{hours:02d}:{minutes:02d}:{seconds:02d}",
            "allowance_daily": "2:17",
            "allowance_session": "28:17",
            "checkpoint": "20:00 / 20:30",
            "running": self._running,
            "paused": self._paused,
            "intervention": ("Transfer from freebuff to chatgpt is uncertain. "
                             "Confirm delivery before you resume." if self._unresolved else ""),
            "capture_source": "ChatGPT",
            "capture_method": "message_copy_control",
            "capture_time": datetime.now().isoformat(timespec="seconds"),
            "capture_chars": "4210",
            "capture_hash": "9f2a1c0d8e7b6a54",
            "capture_identity": "3c7d9e2f1b4a6c80",
            "capture_verified": "yes",
            "capture_partial": "no",
            "unresolved": 1 if self._unresolved else 0,
            "deadline_reached": False,
            "worker_alive": self._running,
            "final_report": "-",
            "operation": operations[self._phase],
            "operation_since": datetime.now().strftime("%H:%M:%S"),
        }


def demo_engine() -> tuple[DemoEngine, dict, DemoStorage]:
    cfg = load_config()
    return DemoEngine(cfg), cfg, DemoStorage()
