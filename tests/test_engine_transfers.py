"""Engine transfer paths: guarded delivery and the capacity fallback."""
from __future__ import annotations

import pytest

from devoperator.adapters.base import CaptureResult
from devoperator.statemachine import State
from devoperator.storage import SENT_UNCONFIRMED, VERIFIED


def _cap(text="Report body that is long enough to be a real answer."):
    return CaptureResult(text=text, source_app="freebuff", message_identity="m-1",
                         capture_method="message_copy_control", verified=True)


def test_successful_transfer_is_verified_once(engine):
    engine._deliver(engine.chatgpt, _cap().text, direction="freebuff_to_chatgpt",
                    source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT, capture=_cap())
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == VERIFIED
    assert row["content"] == _cap().text
    assert engine.chatgpt.sent == [_cap().text]
    assert engine.sm.state is State.VERIFY_CHATGPT_RECEIPT


def test_unconfirmed_transfer_blocks_a_second_send(engine):
    engine.chatgpt.verified = False
    engine._deliver(engine.chatgpt, "first report body that is long enough", direction="freebuff_to_chatgpt",
                    source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT,
                    capture=_cap("first report body that is long enough"))
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == SENT_UNCONFIRMED
    assert engine.sm.state is State.HUMAN_INTERVENTION

    sent = list(engine.chatgpt.sent)
    engine._deliver(engine.chatgpt, "a second, different report body here",
                    direction="freebuff_to_chatgpt", source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT,
                    capture=_cap("a second, different report body here"))
    assert engine.chatgpt.sent == sent
    assert "unresolved" in engine.get_status()["last_error"]


# ------------------------------------------------------------------- capacity
def test_capacity_fallback_refuses_when_no_new_chat_is_available(engine):
    engine.chatgpt.new_chat = False
    ok = engine._handle_capacity(_cap())
    assert ok is False
    assert engine.chatgpt.sent == []
    assert engine.sm.state is State.HUMAN_INTERVENTION


def test_capacity_uses_the_special_continuation_first(engine):
    engine.chatgpt.capacity = False
    ok = engine._handle_capacity(_cap())
    assert ok is True
    assert engine.chatgpt.continuation_calls == 1
    assert engine.chatgpt.new_chat_calls == 0
    assert engine.chatgpt.think_calls == 1
    assert engine.chatgpt.sent == [_cap().text]


def test_capacity_falls_back_to_new_chat_when_continuation_fails(engine):
    engine.chatgpt.capacity = False
    engine.chatgpt.new_chat = True
    engine.chatgpt.start_special_continuation = lambda: False
    ok = engine._handle_capacity(_cap())
    assert ok is True
    assert engine.chatgpt.new_chat_calls == 1
    assert engine.chatgpt.sent == [_cap().text]


def test_think_failure_blocks_the_capacity_send(engine):
    engine.chatgpt.capacity = False
    engine.chatgpt.activate_think = lambda: False
    ok = engine._handle_capacity(_cap())
    assert ok is False
    assert engine.chatgpt.sent == []
    assert engine.sm.state is State.HUMAN_INTERVENTION
    assert "Think" in engine.get_status()["last_error"]


def test_capacity_delivery_creates_a_transfer_row(engine):
    engine.chatgpt.capacity = False
    ok = engine._handle_capacity(_cap())
    assert ok is True
    row = engine.storage.last_transfer("freebuff_to_chatgpt_new_chat")
    assert row is not None
    assert row["status"] == VERIFIED


def test_capacity_respects_an_unresolved_transfer(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="chatgpt_to_freebuff",
                                         source_app="chatgpt", target_app="freebuff",
                                         content="old instruction")
    engine.storage.set_transfer_status(tid, SENT_UNCONFIRMED)
    ok = engine._handle_capacity(_cap())
    assert ok is False
    assert engine.chatgpt.sent == []
