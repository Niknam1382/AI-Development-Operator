"""Explicit, persisted state machine. Invalid transitions raise and are logged."""
from __future__ import annotations
from enum import Enum
from typing import Callable, Optional


class State(str, Enum):
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    WAIT_FREEBUFF = "WAIT_FREEBUFF"
    CAPTURE_FREEBUFF = "CAPTURE_FREEBUFF"
    VERIFY_FREEBUFF_CAPTURE = "VERIFY_FREEBUFF_CAPTURE"
    SEND_TO_CHATGPT = "SEND_TO_CHATGPT"
    VERIFY_CHATGPT_RECEIPT = "VERIFY_CHATGPT_RECEIPT"
    WAIT_CHATGPT = "WAIT_CHATGPT"
    CAPTURE_CHATGPT = "CAPTURE_CHATGPT"
    VERIFY_CHATGPT_CAPTURE = "VERIFY_CHATGPT_CAPTURE"
    SEND_TO_FREEBUFF = "SEND_TO_FREEBUFF"
    VERIFY_FREEBUFF_RECEIPT = "VERIFY_FREEBUFF_RECEIPT"
    HANDLE_CHATGPT_CAPACITY = "HANDLE_CHATGPT_CAPACITY"
    PAUSED = "PAUSED"
    HUMAN_INTERVENTION = "HUMAN_INTERVENTION"
    SAFE_STOP = "SAFE_STOP"
    DEADLINE_REACHED = "DEADLINE_REACHED"


STATE_LABELS = {
    State.INITIALIZING: "READY",
    State.READY: "READY",
    State.WAIT_FREEBUFF: "WAITING FOR FREEBUFF",
    State.CAPTURE_FREEBUFF: "FREEBUFF GENERATING",
    State.VERIFY_FREEBUFF_CAPTURE: "CAPTURING FREEBUFF RESPONSE",
    State.SEND_TO_CHATGPT: "SENDING TO CHATGPT",
    State.VERIFY_CHATGPT_RECEIPT: "VERIFYING TRANSFER",
    State.WAIT_CHATGPT: "WAITING FOR CHATGPT",
    State.CAPTURE_CHATGPT: "CHATGPT GENERATING",
    State.VERIFY_CHATGPT_CAPTURE: "CAPTURING CHATGPT RESPONSE",
    State.SEND_TO_FREEBUFF: "SENDING TO FREEBUFF",
    State.VERIFY_FREEBUFF_RECEIPT: "VERIFYING TRANSFER",
    State.HANDLE_CHATGPT_CAPACITY: "CHATGPT CAPACITY - CONTINUING CHAT",
    State.PAUSED: "PAUSED",
    State.HUMAN_INTERVENTION: "HUMAN INTERVENTION REQUIRED",
    State.SAFE_STOP: "SAFE STOP",
    State.DEADLINE_REACHED: "DEADLINE REACHED",
}

TERMINAL = {State.SAFE_STOP, State.DEADLINE_REACHED}

ALLOWED = {
    State.INITIALIZING: {State.READY, State.HUMAN_INTERVENTION, State.SAFE_STOP},
    State.READY: {State.WAIT_FREEBUFF, State.PAUSED, State.SAFE_STOP,
                  State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.WAIT_FREEBUFF: {State.CAPTURE_FREEBUFF, State.PAUSED, State.SAFE_STOP,
                          State.HUMAN_INTERVENTION, State.DEADLINE_REACHED, State.WAIT_FREEBUFF},
    State.CAPTURE_FREEBUFF: {State.VERIFY_FREEBUFF_CAPTURE, State.WAIT_FREEBUFF, State.PAUSED,
                             State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.VERIFY_FREEBUFF_CAPTURE: {State.SEND_TO_CHATGPT, State.CAPTURE_FREEBUFF, State.PAUSED,
                                    State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED,
                                    State.HANDLE_CHATGPT_CAPACITY},
    State.SEND_TO_CHATGPT: {State.VERIFY_CHATGPT_RECEIPT, State.PAUSED, State.SAFE_STOP,
                            State.HUMAN_INTERVENTION, State.HANDLE_CHATGPT_CAPACITY,
                            State.DEADLINE_REACHED},
    State.VERIFY_CHATGPT_RECEIPT: {State.WAIT_CHATGPT, State.SEND_TO_CHATGPT, State.PAUSED,
                                   State.SAFE_STOP, State.HUMAN_INTERVENTION,
                                   State.HANDLE_CHATGPT_CAPACITY, State.DEADLINE_REACHED},
    State.WAIT_CHATGPT: {State.CAPTURE_CHATGPT, State.PAUSED, State.SAFE_STOP,
                         State.HUMAN_INTERVENTION, State.HANDLE_CHATGPT_CAPACITY,
                         State.DEADLINE_REACHED, State.SEND_TO_CHATGPT},
    State.CAPTURE_CHATGPT: {State.VERIFY_CHATGPT_CAPTURE, State.WAIT_CHATGPT, State.PAUSED,
                            State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.VERIFY_CHATGPT_CAPTURE: {State.SEND_TO_FREEBUFF, State.CAPTURE_CHATGPT, State.PAUSED,
                                   State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.SEND_TO_FREEBUFF: {State.VERIFY_FREEBUFF_RECEIPT, State.PAUSED, State.SAFE_STOP,
                             State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.VERIFY_FREEBUFF_RECEIPT: {State.WAIT_FREEBUFF, State.SEND_TO_FREEBUFF, State.PAUSED,
                                    State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.HANDLE_CHATGPT_CAPACITY: {State.SEND_TO_CHATGPT, State.WAIT_CHATGPT, State.PAUSED,
                                    State.SAFE_STOP, State.HUMAN_INTERVENTION, State.DEADLINE_REACHED},
    State.PAUSED: {State.WAIT_FREEBUFF, State.WAIT_CHATGPT, State.READY, State.SAFE_STOP,
                   State.HUMAN_INTERVENTION, State.DEADLINE_REACHED, State.PAUSED},
    State.HUMAN_INTERVENTION: {State.PAUSED, State.SAFE_STOP, State.WAIT_FREEBUFF,
                               State.WAIT_CHATGPT, State.DEADLINE_REACHED,
                               State.HUMAN_INTERVENTION, State.READY},
    State.SAFE_STOP: {State.READY},
    State.DEADLINE_REACHED: {State.READY, State.SAFE_STOP},
}


class InvalidTransition(RuntimeError):
    pass


class StateMachine:
    """Holds the current state; notifies a listener on every accepted transition."""

    def __init__(self, initial: State = State.INITIALIZING,
                 listener: Optional[Callable[[State, State], None]] = None):
        self._state = initial
        self.listener = listener

    @property
    def state(self) -> State:
        return self._state

    def can(self, target: State) -> bool:
        return target in ALLOWED.get(self._state, set())

    def transition(self, target: State) -> State:
        if target == self._state:
            return self._state
        if not self.can(target):
            raise InvalidTransition(f"Invalid transition {self._state.value} -> {target.value}")
        previous = self._state
        self._state = target
        if self.listener:
            self.listener(previous, target)
        return self._state

    def force(self, target: State) -> State:
        """Recovery override. The caller must record why."""
        previous = self._state
        self._state = target
        if self.listener and previous != target:
            self.listener(previous, target)
        return self._state
