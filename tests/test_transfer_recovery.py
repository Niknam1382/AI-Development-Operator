"""Checkpoint C: durability, duplicate guard, recovery and receipt scoping."""
from __future__ import annotations

import pytest

from devoperator.adapters import scoping
from devoperator.adapters.scoping import Node
from devoperator.adapters.base import CaptureResult
from devoperator.engine import OperatorEngine
from devoperator.statemachine import State
from devoperator.storage import (ABANDONED, PREPARED, SENT_UNCONFIRMED, VERIFIED,
                                 Storage, sha256_text)
from devoperator.winput import Rect


def _cap(text="Report body that is long enough to be a real answer."):
    return CaptureResult(text=text, source_app="freebuff", message_identity="m-1",
                         capture_method="message_copy_control", verified=True)


def _deliver(engine, text="Report body that is long enough to be a real answer.",
             direction="freebuff_to_chatgpt", capture=None):
    engine._deliver(engine.chatgpt, text, direction=direction, source="freebuff",
                    target="chatgpt", next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT,
                    capture=capture if capture is not None else _cap(text))


# ------------------------------------------------------------------ durability
def test_durable_row_exists_before_the_send(engine):
    seen = {}

    def hook():
        rows = engine.storage.unconfirmed_transfers()
        seen["statuses"] = [row["status"] for row in rows]

    engine.chatgpt.send_hook = hook
    _deliver(engine)
    assert seen["statuses"] == ["sending"]
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == VERIFIED


def test_capture_metadata_is_stored(engine):
    _deliver(engine)
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["capture_method"] == "message_copy_control"
    assert row["message_identity"] == "m-1"


def test_same_message_twice_is_blocked(engine):
    _deliver(engine)
    sent_before = list(engine.chatgpt.sent)
    _deliver(engine)
    assert engine.chatgpt.sent == sent_before
    assert "already delivered" in engine.get_status()["last_error"]


def test_same_text_from_a_new_turn_is_allowed(engine):
    _deliver(engine, capture=_cap())
    new_cap = CaptureResult(text=_cap().text, source_app="freebuff",
                            message_identity="m-2", capture_method="message_copy_control",
                            verified=True)
    _deliver(engine, capture=new_cap)
    assert engine.chatgpt.sent.count(_cap().text) == 2


def test_an_unresolved_transfer_blocks_every_new_send(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="chatgpt_to_freebuff",
                                         source_app="chatgpt", target_app="freebuff",
                                         content="old instruction")
    engine.storage.set_transfer_status(tid, SENT_UNCONFIRMED, note="not visible")
    _deliver(engine)
    assert engine.chatgpt.sent == []
    assert engine.sm.state is State.HUMAN_INTERVENTION


def test_explicit_failure_is_recorded_as_not_sent(engine):
    engine.chatgpt.send_ok = False
    _deliver(engine)
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == "failed_before_send"
    assert not engine.storage.has_unresolved_transfers()
    assert "NOT sent" in engine.get_status()["last_error"]


def test_a_send_exception_is_treated_as_uncertain(engine):
    def boom(text):
        raise RuntimeError("window vanished")
    engine.chatgpt.send_message = boom
    _deliver(engine)
    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == SENT_UNCONFIRMED
    assert engine.storage.has_unresolved_transfers()


def test_empty_message_is_never_sent(engine):
    _deliver(engine, text="   ")
    assert engine.chatgpt.sent == []


# ------------------------------------------------------------------- recovery
def test_resolve_as_delivered_records_an_event(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="freebuff_to_chatgpt",
                                         source_app="freebuff", target_app="chatgpt",
                                         content="payload")
    engine.storage.set_transfer_status(tid, SENT_UNCONFIRMED)
    assert engine.resolve_transfer(tid, delivered=True, note="seen in the conversation")
    row = engine.storage.get_transfer(tid)
    assert row["status"] == VERIFIED
    assert row["resolved_by"] == "operator"
    messages = [e["message"] for e in engine.storage.recent_events(10)]
    assert any("resolved as verified" in m for m in messages)


def test_resolve_as_not_delivered_uses_the_abandoned_status(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="freebuff_to_chatgpt",
                                         source_app="freebuff", target_app="chatgpt",
                                         content="payload")
    assert engine.resolve_transfer(tid, delivered=False)
    assert engine.storage.get_transfer(tid)["status"] == ABANDONED


def test_transfer_details_never_hide_uncertainty(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="freebuff_to_chatgpt",
                                         source_app="freebuff", target_app="chatgpt",
                                         content="payload text")
    details = engine.storage.get_transfer_details(tid)
    assert details["status"] == PREPARED
    assert details["char_count"] == len("payload text")
    assert details["hash_prefix"] == sha256_text("payload text")[:16]
    assert details["payload_preserved"] is True


def test_resume_is_refused_while_a_transfer_is_unresolved(engine):
    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="freebuff_to_chatgpt",
                                         source_app="freebuff", target_app="chatgpt",
                                         content="payload")
    engine.storage.set_transfer_status(tid, SENT_UNCONFIRMED)
    engine.sm.force(State.HUMAN_INTERVENTION)
    engine._set(intervention="check the destination")
    assert engine.resume() is False
    assert engine.get_status()["intervention"] != ""
    assert "unresolved" in engine.get_status()["last_error"]
    assert engine.storage.get_transfer(tid)["status"] == SENT_UNCONFIRMED


def test_resume_after_resolution_clears_intervention(engine):
    class LiveThread:
        def is_alive(self):
            return True

    tid = engine.storage.create_transfer(cycle_id=engine._cycle_id,
                                         session_id=engine._session_id,
                                         direction="freebuff_to_chatgpt",
                                         source_app="freebuff", target_app="chatgpt",
                                         content="payload")
    engine._thread = LiveThread()
    engine.sm.force(State.HUMAN_INTERVENTION)
    engine.resolve_transfer(tid, delivered=True)
    assert engine.resume() is True
    assert engine.get_status()["intervention"] == ""
    assert not engine.storage.has_unresolved_transfers()


def test_dead_worker_is_restarted_from_a_validated_state(engine, monkeypatch):
    from datetime import datetime, timedelta
    engine._thread = None
    engine.timekeeper.restore(datetime.now() - timedelta(hours=1),
                              datetime.now() + timedelta(hours=1))
    started = {"value": False}

    def fake_thread(target, name, daemon):
        class T:
            def start(self):
                started["value"] = True

            def is_alive(self):
                return False

        return T()

    monkeypatch.setattr("threading.Thread", fake_thread)
    assert engine.resume() is True
    assert started["value"] is True
    assert engine.sm.state is State.WAIT_FREEBUFF


def test_dead_worker_is_not_restarted_past_the_deadline(engine):
    from datetime import datetime, timedelta
    engine._thread = None
    engine.timekeeper.restore(datetime.now() - timedelta(hours=21),
                              datetime.now() - timedelta(minutes=1))
    assert engine.resume() is False
    assert "window has closed" in engine.get_status()["last_error"]


# --------------------------------------------------------------------- receipt
CONV = Rect(0, 0, 1200, 500)
COMP = Rect(0, 520, 1200, 600)


def _receipt_tree(composer_text=""):
    root = Node(control_type="PaneControl", rect=Rect(0, 0, 1200, 640))
    conv = root.attach(Node(control_type="GroupControl", rect=CONV))
    conv.attach(Node(name="Please run the tests and report back.", control_type="TextControl",
                     rect=Rect(10, 100, 800, 140)))
    comp = root.attach(Node(control_type="GroupControl", rect=COMP))
    comp.attach(Node(name=composer_text, control_type="EditControl", rect=COMP))
    return root


def test_receipt_in_history_is_accepted():
    tree = _receipt_tree()
    assert scoping.receipt_outside_composer(
        tree, "Please run the tests and report back.", CONV, COMP)


def test_text_only_in_the_composer_is_not_a_receipt():
    tree = _receipt_tree(composer_text="Please run the tests and report back.")
    assert not scoping.receipt_outside_composer(
        tree, "Please run the tests and report back.", CONV, COMP)


def test_absent_text_is_not_a_receipt():
    tree = _receipt_tree()
    assert not scoping.receipt_outside_composer(tree, "a message that never arrived", CONV, COMP)
