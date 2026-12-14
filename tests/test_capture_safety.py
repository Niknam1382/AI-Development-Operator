"""Checkpoint A: capture safety.  A bad capture must block every send."""
from __future__ import annotations

import hashlib

import pytest

from devoperator.adapters import scoping
from devoperator.adapters.base import CAPTURE_METHOD_COPY_CONTROL, CaptureResult
from devoperator.adapters.scoping import Node
from devoperator.winput import Rect

WINDOW = Rect(0, 0, 1200, 900)


def btn(name, top, left=700, height=28, width=90, runtime="", control_type="ButtonControl"):
    return Node(name=name, control_type=control_type,
                rect=Rect(left, top, left + width, top + height), runtime_id=runtime)


def message_tree(*extra_buttons):
    """A page with an older message and a newer assistant message."""
    root = Node(control_type="PaneControl", rect=WINDOW)
    old = root.attach(Node(name="Assistant message", control_type="GroupControl",
                           rect=Rect(100, 200, 900, 380),
                           runtime_id="msg-old", automation_id="assistant"))
    old.attach(btn("Copy message", 350, runtime="copy-old"))
    old.attach(Node(name="Old answer text", control_type="TextControl",
                    rect=Rect(120, 210, 880, 340)))
    new = root.attach(Node(name="Assistant message", control_type="GroupControl",
                           rect=Rect(100, 400, 900, 640),
                           runtime_id="msg-new", automation_id="assistant"))
    new.attach(Node(name="Newest answer body", control_type="TextControl",
                    rect=Rect(120, 410, 880, 600)))
    new.attach(btn("Copy message", 610, runtime="copy-new"))
    code = new.attach(Node(control_type="GroupControl", rect=Rect(120, 460, 700, 560)))
    code.attach(btn("Copy code", 520, left=700, runtime="copy-code"))
    for name, runtime in extra_buttons:
        root.attach(btn(name, 660, runtime=runtime))
    return root


# --------------------------------------------------------------- scoping rules
def test_copy_code_is_never_a_message_copy_control():
    tree = message_tree()
    labels = [node.name for node in scoping.message_copy_controls(tree)]
    assert "Copy code" not in labels


@pytest.mark.parametrize("label", ["Copy table", "Copy link", "Copy prompt", "Copy image"])
def test_other_copy_controls_are_excluded(label):
    tree = Node(control_type="PaneControl", rect=WINDOW)
    tree.attach(btn(label, 300, runtime="x"))
    assert scoping.message_copy_controls(tree) == []


def test_newest_message_copy_control_is_selected():
    tree = message_tree()
    chosen, container, reason = scoping.resolve_message_scope(tree, WINDOW)
    assert reason == ""
    assert chosen.name == "Copy message"
    assert chosen.runtime_id == "copy-new"
    assert container.runtime_id == "msg-new"


def test_message_identity_differs_per_turn_even_with_the_same_text():
    tree_a = message_tree()
    tree_b = message_tree()
    _n, container_a, _ = scoping.resolve_message_scope(tree_a, WINDOW)
    _n, container_b, _ = scoping.resolve_message_scope(tree_b, WINDOW)
    identity_a = scoping.message_identity(container_a)
    identity_b = scoping.message_identity(container_b)
    container_b.runtime_id = "msg-newer"
    identity_b2 = scoping.message_identity(container_b)
    assert identity_a == identity_b          # same tree shape, same identity
    assert identity_b2 != identity_a         # a new container is a new turn


def test_no_copy_control_means_no_capture_source():
    tree = Node(control_type="PaneControl", rect=WINDOW)
    tree.attach(Node(name="answer", control_type="TextControl", rect=Rect(10, 10, 500, 200)))
    chosen, container, reason = scoping.resolve_message_scope(tree, WINDOW)
    assert chosen is None and container is None
    assert "assistant message" in reason


def test_copy_control_outside_the_window_is_rejected():
    tree = Node(control_type="PaneControl", rect=WINDOW)
    far = tree.attach(Node(name="Assistant message", control_type="GroupControl",
                           rect=Rect(0, 2000, 900, 2400),
                           runtime_id="offscreen", automation_id="assistant"))
    far.attach(btn("Copy message", 2350, runtime="copy-far"))
    far.attach(Node(name="Off-screen answer body", control_type="TextControl",
                    rect=Rect(100, 2010, 880, 2300)))
    chosen, _c, _r = scoping.resolve_message_scope(tree, WINDOW)
    assert chosen is None


# ------------------------------------------------------------ capture contract
def test_capture_result_rejects_partial_text():
    cap = CaptureResult(text="some page tail", source_app="freebuff",
                        message_identity="id", capture_method=CAPTURE_METHOD_COPY_CONTROL,
                        verified=True, is_partial=True)
    assert not cap.ok
    assert "partial" in cap.rejection_reason()


def test_capture_result_rejects_missing_identity():
    cap = CaptureResult(text="a complete answer", source_app="chatgpt",
                        capture_method=CAPTURE_METHOD_COPY_CONTROL, verified=True)
    assert not cap.ok
    assert "identity" in cap.rejection_reason()


def test_capture_result_rejects_a_forbidden_method():
    cap = CaptureResult(text="a complete answer", source_app="chatgpt",
                        message_identity="id", capture_method="page_text", verified=True)
    assert not cap.ok
    assert "not allowed" in cap.rejection_reason()


def test_capture_result_rejects_a_hash_mismatch():
    cap = CaptureResult(text="a complete answer", source_app="chatgpt",
                        message_identity="id", capture_method=CAPTURE_METHOD_COPY_CONTROL,
                        verified=True, sha256="0" * 64)
    assert not cap.ok
    assert "hash" in cap.rejection_reason()


def test_capture_result_accepts_a_verified_message_scope():
    text = "The final answer with all technical details."
    cap = CaptureResult(text=text, source_app="chatgpt", message_identity="id",
                        capture_method=CAPTURE_METHOD_COPY_CONTROL, verified=True)
    assert cap.ok
    assert cap.sha256 == hashlib.sha256(text.encode()).hexdigest()


# --------------------------------------------------------------- engine refusal
def test_engine_refuses_a_failed_capture(engine):
    engine.freebuff.capture_ok = False
    engine.freebuff.capture_reason = "no message-level Copy control"
    result = engine._capture(engine.freebuff, "", "Freebuff")
    assert not result.ok
    assert "Copy control" in result.rejection_reason()
    assert engine.chatgpt.sent == []


def test_engine_refuses_a_too_short_capture(engine):
    engine.freebuff.text = "ok"
    result = engine._capture(engine.freebuff, "", "Freebuff")
    assert not result.ok
    assert engine.chatgpt.sent == []


def test_engine_refuses_our_own_prompt_as_the_answer(engine):
    engine.freebuff.text = "Please fix the probe " * 4
    result = engine._capture(engine.freebuff, engine.freebuff.text, "Freebuff")
    assert not result.ok
    assert "prompt" in result.rejection_reason()


def test_engine_accepts_a_fresh_capture(engine):
    result = engine._capture(engine.freebuff, "", "Freebuff")
    assert result.ok
    assert engine.last_capture is result


def test_engine_rejects_a_stale_capture_of_the_same_message(engine):
    first = engine._capture(engine.freebuff, "", "Freebuff")
    assert first.ok
    second = engine._capture(engine.freebuff, "", "Freebuff")
    assert not second.ok
    assert "already processed" in second.rejection_reason()


def test_engine_allows_identical_text_in_a_new_turn(engine):
    first = engine._capture(engine.freebuff, "", "Freebuff")
    assert first.ok
    engine.freebuff.identity = "fb-2"  # a genuinely new message container
    second = engine._capture(engine.freebuff, "", "Freebuff")
    assert second.ok
    assert second.sha256 == first.sha256


def test_capture_failure_in_the_cycle_sends_nothing(engine):
    engine.freebuff.capture_ok = False
    engine._run_cycle()
    assert engine.chatgpt.sent == []
    assert engine.sm.state.value == "HUMAN_INTERVENTION"
    assert "could not be captured" in engine.get_status()["last_error"]
