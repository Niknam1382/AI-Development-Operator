"""Checkpoint B: completion detection.  Unknown is never ready."""
from __future__ import annotations

import pytest

from devoperator.adapters.base import ButtonState
from devoperator.engine import IDLE, STATE_UNKNOWN, TIMEOUT


def _wait(engine, adapter, label="Freebuff"):
    return engine._wait_for_idle(adapter, label)


def test_unknown_state_is_never_treated_as_complete(engine):
    engine.freebuff.state = ButtonState.UNKNOWN
    outcome = _wait(engine, engine.freebuff)
    assert outcome == STATE_UNKNOWN
    assert outcome != IDLE
    assert "known completion state" in engine.get_status()["last_error"]


def test_generating_state_times_out_and_is_not_complete(engine):
    engine.freebuff.state = ButtonState.GENERATING
    engine.cfg["timeouts"]["idle_max_wait_s"] = 0.15
    outcome = _wait(engine, engine.freebuff)
    assert outcome == TIMEOUT


def test_ready_but_no_copy_control_is_not_complete(engine):
    engine.freebuff.state = ButtonState.READY
    engine.freebuff.copy_control = False
    engine.cfg["timeouts"]["idle_max_wait_s"] = 0.15
    assert _wait(engine, engine.freebuff) == TIMEOUT


def test_ready_with_stable_transcript_and_copy_control_is_complete(engine):
    engine.freebuff.state = ButtonState.READY
    engine.freebuff.copy_control = True
    assert _wait(engine, engine.freebuff) == IDLE


def test_contradictory_signals_keep_waiting(engine):
    engine.freebuff.state = ButtonState.READY
    engine.freebuff.copy_control = False
    engine.cfg["timeouts"]["idle_max_wait_s"] = 0.1
    assert _wait(engine, engine.freebuff) != IDLE


def test_legacy_stop_and_send_words_are_normalised():
    from devoperator.adapters.base import normalize_button_state
    assert normalize_button_state("stop") == ButtonState.GENERATING
    assert normalize_button_state("send") == ButtonState.READY
    assert normalize_button_state("banana") == ButtonState.UNKNOWN


def test_engine_state_word_is_never_invented(engine):
    assert engine._state_word(ButtonState.GENERATING) == "generating"
    assert engine._state_word(ButtonState.READY) == "ready"
    assert engine._state_word(ButtonState.UNKNOWN) == "unknown"
