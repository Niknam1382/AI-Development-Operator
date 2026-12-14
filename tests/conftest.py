"""Shared fakes for the v1.1 engine tests.  No live window is ever touched."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devoperator import config as cfg_mod  # noqa: E402
from devoperator.adapters.base import AppDetection, CaptureResult, SendResult  # noqa: E402
from devoperator.engine import OperatorEngine  # noqa: E402
from devoperator.storage import Storage  # noqa: E402
from devoperator.winput import Rect  # noqa: E402

LONG_TEXT = "Freebuff finished the readiness probe and all checks pass. " * 3
ANSWER_TEXT = "Write the isolated readiness monitor module and run the tests. " * 2


class FakeAdapter:
    """A scriptable stand-in for one desktop application."""

    def __init__(self, name="fake", *, text=LONG_TEXT, state="ready",
                 send_ok=True, verified=True, capacity=False, new_chat=True,
                 copy_control=True, receipt=True, identity=None,
                 capture_ok=True, capture_reason=""):
        self.name = name
        self.text = text
        self.state = state
        self.send_ok = send_ok
        self.verified = verified
        self.capacity = capacity
        self.new_chat = new_chat
        self.copy_control = copy_control
        self.receipt = receipt
        self.identity = identity or f"id-{name}-1"
        self.capture_ok = capture_ok
        self.capture_reason = capture_reason
        self.sent: list[str] = []
        self.think_calls = 0
        self.continuation_calls = 0
        self.new_chat_calls = 0
        self.capture_calls = 0
        self.send_hook = None

    # detection
    def detect(self):
        return AppDetection(found=True, title=self.name, rect=Rect(0, 0, 960, 1020),
                            detail="fake", process=f"{self.name}.exe")

    def button_state(self):
        return self.state

    def is_generating(self):
        return self.state == "generating"

    def transcript_images(self, count, gap):
        from PIL import Image
        frame = Image.new("RGB", (60, 40), (5, 5, 5))
        return [frame.copy() for _ in range(count)]

    def has_message_copy_control(self):
        return self.copy_control

    def capture_latest_response(self, anchor=""):
        self.capture_calls += 1
        if not self.capture_ok:
            return CaptureResult(source_app=self.name, verified=False,
                                 failure_reason=self.capture_reason or "no copy control")
        return CaptureResult(text=self.text, source_app=self.name,
                             message_identity=self.identity,
                             capture_method="message_copy_control",
                             source_element_description="fake copy button",
                             verified=True)

    def receipt_present(self, text):
        return self.receipt

    def composer_text(self):
        return ""

    def read_page_text(self):
        return self.text

    def send_message(self, text):
        if self.send_hook is not None:
            self.send_hook()
        self.sent.append(text)
        return SendResult(self.send_ok, self.verified, "fake result", 0)

    def is_capacity_blocked(self):
        return self.capacity

    def start_special_continuation(self):
        self.continuation_calls += 1
        return self.new_chat

    def open_new_chat(self):
        self.new_chat_calls += 1
        return self.new_chat

    def expect_new_conversation(self, expected):
        pass

    def activate_think(self):
        self.think_calls += 1
        return True


def fast_config(tmp_path):
    cfg = cfg_mod.load_config(tmp_path / "cfg.json")
    cfg.setdefault("timeouts", {}).update({
        "poll_interval_s": 0.01,
        "stable_gap_s": 0.0,
        "stable_checks": 2,
        "idle_max_wait_s": 0.5,
        "unknown_state_limit_s": 0.08,
        "capture_retry_gap_s": 0.0,
        "capture_stability_gap_s": 0.0,
        "send_retries": 0,
        "allowance_interval_s": 0.0,
        "continuation_wait_s": 0.2,
        "new_chat_wait_s": 0.2,
    })
    cfg.setdefault("behavior", {})["supervised_mode"] = False
    return cfg


@pytest.fixture()
def engine(tmp_path):
    cfg = fast_config(tmp_path)
    storage = Storage(tmp_path / "state.db")
    eng = OperatorEngine(cfg, storage)
    eng.freebuff = FakeAdapter("freebuff", text=LONG_TEXT, identity="fb-1")
    eng.chatgpt = FakeAdapter("chatgpt", text=ANSWER_TEXT, identity="gpt-1")
    eng._session_id = storage.start_session(datetime.now() + timedelta(hours=8))
    eng._cycle_id = storage.open_cycle(eng._session_id, 1)
    yield eng
    storage.close()


@pytest.fixture()
def clock_engine(tmp_path):
    """Engine whose clock can be moved by the test."""
    holder = {"now": datetime(2026, 1, 2, 19, 55)}

    def now_fn():
        return holder["now"]

    cfg = fast_config(tmp_path)
    storage = Storage(tmp_path / "state.db")
    eng = OperatorEngine(cfg, storage)
    eng.freebuff = FakeAdapter("freebuff", text=LONG_TEXT, identity="fb-1")
    eng.chatgpt = FakeAdapter("chatgpt", text=ANSWER_TEXT, identity="gpt-1")
    from devoperator.timekeeper import Timekeeper
    eng.timekeeper = Timekeeper("00:00", "20:30", now_fn=now_fn, soft_checkpoint="20:00")
    eng.timekeeper.start_session()
    eng._session_id = storage.start_session(eng.timekeeper.planned_stop)
    eng._cycle_id = storage.open_cycle(eng._session_id, 1)
    yield eng, holder
    storage.close()
