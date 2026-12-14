"""State machine: valid and invalid transitions, pause, stop, deadline notes."""
import pytest

from devoperator.statemachine import (ALLOWED, InvalidTransition, State,
                                      StateMachine, STATE_LABELS)


def test_every_state_has_a_label():
    for state in State:
        assert state in STATE_LABELS


def test_all_transition_targets_are_known_states():
    for source, targets in ALLOWED.items():
        for target in targets:
            assert isinstance(target, State)


def test_happy_path_transitions_are_accepted():
    sm = StateMachine(State.READY)
    for target in [
        State.WAIT_FREEBUFF, State.CAPTURE_FREEBUFF, State.VERIFY_FREEBUFF_CAPTURE,
        State.SEND_TO_CHATGPT, State.VERIFY_CHATGPT_RECEIPT, State.WAIT_CHATGPT,
        State.CAPTURE_CHATGPT, State.VERIFY_CHATGPT_CAPTURE, State.SEND_TO_FREEBUFF,
        State.VERIFY_FREEBUFF_RECEIPT, State.WAIT_FREEBUFF,
    ]:
        assert sm.transition(target) is target


def test_invalid_transition_is_rejected():
    sm = StateMachine(State.READY)
    with pytest.raises(InvalidTransition):
        sm.transition(State.CAPTURE_CHATGPT)
    assert sm.state is State.READY


def test_terminal_states_do_not_accept_work():
    sm = StateMachine(State.SAFE_STOP)
    with pytest.raises(InvalidTransition):
        sm.transition(State.WAIT_FREEBUFF)


def test_pause_and_resume_paths():
    sm = StateMachine(State.WAIT_CHATGPT)
    sm.transition(State.PAUSED)
    sm.transition(State.WAIT_CHATGPT)
    assert sm.state is State.WAIT_CHATGPT


def test_human_intervention_is_reachable_from_every_working_state():
    for state in ALLOWED:
        if state in (State.SAFE_STOP, State.DEADLINE_REACHED):
            continue
        assert State.SAFE_STOP in ALLOWED[state], state


def test_listener_sees_previous_and_new_state():
    seen = []
    sm = StateMachine(State.READY, listener=lambda a, b: seen.append((a, b)))
    sm.transition(State.WAIT_FREEBUFF)
    assert seen == [(State.READY, State.WAIT_FREEBUFF)]


def test_force_records_a_transition_even_when_it_is_normally_invalid():
    seen = []
    sm = StateMachine(State.READY, listener=lambda a, b: seen.append((a, b)))
    sm.force(State.CAPTURE_CHATGPT)
    assert sm.state is State.CAPTURE_CHATGPT
    assert seen
