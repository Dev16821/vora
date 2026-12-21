"""Explicit state machine for the floating bar."""

from __future__ import annotations

from enum import Enum


class BarState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    EXECUTING = "executing"
    ERROR = "error"


_TRANSITIONS: dict[BarState, set[BarState]] = {
    BarState.IDLE: {BarState.LISTENING, BarState.THINKING, BarState.EXECUTING, BarState.ERROR},
    BarState.LISTENING: {BarState.IDLE, BarState.THINKING, BarState.ERROR},
    BarState.THINKING: {BarState.EXECUTING, BarState.IDLE, BarState.ERROR},
    BarState.EXECUTING: {BarState.THINKING, BarState.IDLE, BarState.ERROR},
    BarState.ERROR: {BarState.IDLE, BarState.THINKING, BarState.EXECUTING},
}


class BarStateMachine:
    """Small, testable state holder with guarded transitions."""

    def __init__(self, state: BarState = BarState.IDLE) -> None:
        self._state = BarState(state)
        self._listeners: list = []

    @property
    def state(self) -> BarState:
        return self._state

    def on_change(self, callback) -> None:
        self._listeners.append(callback)

    def can_transition(self, target: BarState) -> bool:
        target = BarState(target)
        return target == self._state or target in _TRANSITIONS[self._state]

    def transition(self, target: BarState) -> BarState:
        target = BarState(target)
        if target == self._state:
            return self._state
        if target not in _TRANSITIONS[self._state]:
            raise ValueError(f"Cannot go from {self._state.value} to {target.value}")
        self._state = target
        for listener in list(self._listeners):
            listener(target)
        return self._state

    def reset(self) -> BarState:
        if self._state != BarState.IDLE:
            self.transition(BarState.IDLE)
        return self._state
