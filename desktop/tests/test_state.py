from desktop.state import BarState, BarStateMachine


def test_valid_transitions():
    machine = BarStateMachine()
    assert machine.state == BarState.IDLE
    assert machine.transition(BarState.THINKING) == BarState.THINKING
    assert machine.transition(BarState.EXECUTING) == BarState.EXECUTING
    assert machine.transition(BarState.IDLE) == BarState.IDLE


def test_invalid_transition_raises():
    machine = BarStateMachine(BarState.THINKING)
    try:
        machine.transition(BarState.LISTENING)
    except ValueError as exc:
        assert "thinking" in str(exc) and "listening" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_listener_notified():
    seen = []
    machine = BarStateMachine()
    machine.on_change(seen.append)
    machine.transition(BarState.THINKING)
    machine.transition(BarState.ERROR)
    assert seen == [BarState.THINKING, BarState.ERROR]


def test_reset_and_can_transition():
    machine = BarStateMachine(BarState.ERROR)
    assert machine.can_transition(BarState.IDLE)
    assert not machine.can_transition(BarState.LISTENING)
    machine.reset()
    assert machine.state == BarState.IDLE
