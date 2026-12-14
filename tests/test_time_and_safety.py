"""Daily schedule and safety rules."""
from datetime import datetime, timedelta

import pytest

from devoperator.logging_setup import redact
from devoperator.statemachine import State
from devoperator.timekeeper import Timekeeper


class Clock:
    def __init__(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment


def test_planned_stop_is_2030_same_day():
    clock = Clock(datetime(2026, 1, 2, 0, 0))
    tk = Timekeeper("00:00", "20:30", now_fn=clock)
    tk.start_session()
    assert tk.planned_stop == datetime(2026, 1, 2, 20, 30)


def test_start_after_the_stop_time_is_refused_instead_of_rolling_over():
    """v1.1: a 21:00 start must not plan a 23-hour session."""
    from devoperator.timekeeper import OutsideOperatingWindow
    clock = Clock(datetime(2026, 1, 2, 21, 0))
    tk = Timekeeper("00:00", "20:30", now_fn=clock)
    with pytest.raises(OutsideOperatingWindow):
        tk.start_session()
    assert tk.planned_stop is None


def test_remaining_time_counts_down():
    now = datetime(2026, 1, 2, 19, 30)
    clock = Clock(now)
    tk = Timekeeper("00:00", "20:30", now_fn=clock)
    tk.start_session()
    assert tk.remaining_hms() == "01:00:00"
    clock.moment = now + timedelta(minutes=30)
    assert tk.remaining_hms() == "00:30:00"


def test_deadline_is_enforced_exactly_at_stop_time():
    clock = Clock(datetime(2026, 1, 2, 20, 29, 59))
    tk = Timekeeper("00:00", "20:30", now_fn=clock)
    tk.start_session()
    assert not tk.deadline_reached()
    clock.moment = datetime(2026, 1, 2, 20, 30, 0)
    assert tk.deadline_reached()
    assert tk.remaining_seconds() == 0


def test_custom_schedule_is_supported():
    tk = Timekeeper("08:00", "12:00", now_fn=Clock(datetime(2026, 1, 2, 8, 0)))
    tk.start_session()
    assert tk.planned_stop.hour == 12


def test_deadline_triggered_engine_stops_without_sending(tmp_path):
    from devoperator import config as cfg_mod
    from devoperator.engine import OperatorEngine
    from devoperator.storage import Storage

    cfg = cfg_mod.load_config(tmp_path / "cfg.json")
    storage = Storage(tmp_path / "state.db")
    engine = OperatorEngine(cfg, storage)
    now = datetime(2026, 1, 2, 20, 31)
    engine.timekeeper = Timekeeper("00:00", "20:30", now_fn=Clock(now))
    engine.timekeeper.restore(now - timedelta(hours=20), now - timedelta(minutes=1))
    assert engine._deadline_stop_if_needed() is True
    assert engine.sm.state is State.DEADLINE_REACHED
    storage.close()


@pytest.mark.parametrize("text,secret_part", [
    ("Authorization: Bearer abcdef1234567890abcdef", "abcdef1234567890abcdef"),
    ("api_key=super-secret-value", "super-secret-value"),
    ("sk-1234567890abcdefXYZ", "sk-1234567890abcdefXYZ"),
    ("GET /x?access_token=abcdef123456&y=1", "abcdef123456"),
])
def test_secrets_are_redacted(text, secret_part):
    cleaned = redact(text)
    assert secret_part not in cleaned


def test_normal_report_text_is_not_changed():
    text = "Fixed the readiness probe and reran the tests."
    assert redact(text) == text
