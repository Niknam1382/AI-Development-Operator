"""Checkpoint E: hard stop, soft checkpoint, operating window, shutdown."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

import pytest

from devoperator import engine as engine_mod
from devoperator.adapters.base import CaptureResult
from devoperator.engine import OperatorEngine
from devoperator.statemachine import State
from devoperator.storage import Storage
from devoperator.timekeeper import OutsideOperatingWindow, Timekeeper


class Clock:
    def __init__(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment


# ------------------------------------------------------------ operating window
def test_start_after_the_hard_stop_is_refused():
    tk = Timekeeper("00:00", "20:30", now_fn=Clock(datetime(2026, 1, 2, 21, 0)))
    with pytest.raises(OutsideOperatingWindow):
        tk.start_session()
    assert tk.planned_stop is None


def test_start_at_2350_never_plans_a_next_day_stop():
    tk = Timekeeper("00:00", "20:30", now_fn=Clock(datetime(2026, 1, 2, 23, 50)))
    with pytest.raises(OutsideOperatingWindow):
        tk.start_session()
    assert tk.planned_stop is None


def test_start_inside_the_window_plans_the_same_day_stop():
    tk = Timekeeper("00:00", "20:30", now_fn=Clock(datetime(2026, 1, 2, 9, 0)))
    tk.start_session()
    assert tk.planned_stop == datetime(2026, 1, 2, 20, 30)
    assert tk.soft_checkpoint == datetime(2026, 1, 2, 20, 0)


def test_before_start_is_outside_the_window():
    tk = Timekeeper("08:00", "20:30", now_fn=Clock(datetime(2026, 1, 2, 6, 0)))
    assert tk.window_state() == "before_start"
    with pytest.raises(OutsideOperatingWindow):
        tk.start_session()


def test_engine_start_outside_the_window_creates_no_session(tmp_path):
    from conftest import FakeAdapter, fast_config
    cfg = fast_config(tmp_path)
    storage = Storage(tmp_path / "state.db")
    eng = OperatorEngine(cfg, storage)
    eng.freebuff = FakeAdapter("freebuff")
    eng.chatgpt = FakeAdapter("chatgpt")
    eng.timekeeper = Timekeeper("00:00", "20:30",
                                now_fn=Clock(datetime(2026, 1, 2, 21, 0)))
    assert eng.start() is False
    assert storage.last_session() is None
    assert "closed at 20:30" in eng.get_status()["last_error"]
    storage.close()


# ------------------------------------------------------------------- hard stop
def test_no_message_is_sent_at_the_hard_stop(clock_engine):
    engine, holder = clock_engine
    holder["now"] = datetime(2026, 1, 2, 20, 30, 0)
    engine._deliver(engine.chatgpt, "a long report body that must not be sent",
                    direction="freebuff_to_chatgpt", source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT,
                    capture=CaptureResult(text="a long report body that must not be sent",
                                          source_app="freebuff", message_identity="m",
                                          capture_method="message_copy_control",
                                          verified=True))
    assert engine.chatgpt.sent == []
    assert "hard stop" in engine.get_status()["last_error"]


def test_deadline_stop_sends_nothing_and_marks_the_report_incomplete(clock_engine):
    engine, holder = clock_engine
    holder["now"] = datetime(2026, 1, 2, 20, 31)
    assert engine._deadline_stop() is True
    assert engine.sm.state is State.DEADLINE_REACHED
    assert engine.chatgpt.sent == []
    assert "incomplete" in engine.get_status()["intervention"]


def test_soft_checkpoint_before_the_stop_requests_and_saves_one_report(clock_engine, tmp_path,
                                                                      monkeypatch):
    engine, holder = clock_engine
    holder["now"] = datetime(2026, 1, 2, 20, 5)
    monkeypatch.setattr(engine_mod, "REPORT_DIR", tmp_path)
    engine._soft_checkpoint_report()
    assert len(engine.chatgpt.sent) == 1
    assert "final progress report" in engine.chatgpt.sent[0]
    assert engine._final_report_path.endswith(".md")
    assert (tmp_path / engine._final_report_path).exists()
    assert engine.freebuff.sent == []


def test_soft_checkpoint_does_not_send_after_the_hard_stop(clock_engine, tmp_path, monkeypatch):
    engine, holder = clock_engine
    holder["now"] = datetime(2026, 1, 2, 20, 31)
    monkeypatch.setattr(engine_mod, "REPORT_DIR", tmp_path)
    engine._soft_checkpoint_report()
    assert engine.chatgpt.sent == []


def test_soft_checkpoint_runs_only_once(clock_engine, tmp_path, monkeypatch):
    engine, holder = clock_engine
    holder["now"] = datetime(2026, 1, 2, 20, 5)
    monkeypatch.setattr(engine_mod, "REPORT_DIR", tmp_path)
    engine._soft_checkpoint_report()
    count = len(engine.chatgpt.sent)
    engine._soft_checkpoint_report()
    assert len(engine.chatgpt.sent) == count


# ------------------------------------------------------------------- shutdown
def test_shutdown_is_idempotent(engine):
    assert engine.shutdown() is True
    assert engine.storage.closed
    assert engine.shutdown() is True
    assert engine.storage.closed


def test_storage_is_kept_open_when_the_worker_does_not_stop(tmp_path):
    from conftest import fast_config
    cfg = fast_config(tmp_path)
    storage = Storage(tmp_path / "state.db")
    eng = OperatorEngine(cfg, storage)
    release = threading.Event()
    worker = threading.Thread(target=release.wait, daemon=True)
    worker.start()
    eng._thread = worker
    try:
        assert eng.shutdown(timeout=0.1) is False
        assert not storage.closed
        assert "did not stop" in eng.get_status()["last_error"]
    finally:
        release.set()
        worker.join(timeout=2)
        storage.close()


def test_event_write_after_close_is_ignored_not_crashing():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        storage = Storage(Path(td) / "s.db")
        storage.close()
        storage.log_event(session_id=None, state="X", level="INFO", message="late write")
        assert storage.recent_events(5) == []
