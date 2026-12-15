# tests/test_staff_options.py: overtime and training
import random

import pytest

from sim.engine import advance_week, queue_task, set_overtime, start_training, cancel_training
from sim.scenarios import (BASE_HOURS, OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT,
                           TRAINING_SPEED_GAIN, TRAINING_RATE_RAISE, MAX_TRAININGS)
from test_engine import make_state


# --- overtime ---

def test_overtime_adds_hours_at_time_and_a_half():
    state, a, b = make_state()
    a.effort_left = 100
    queue_task(state, "Ana", "w1:A")
    set_overtime(state, "Ana", True)

    advance_week(state, random.Random(0))

    extra = OVERTIME_MAX_HOURS - BASE_HOURS
    assert a.effort_left == 100 - OVERTIME_MAX_HOURS          # 50 hours at speed 1.0
    assert state.weddings[0].spent == 25 * (BASE_HOURS + extra * OVERTIME_PAY_MULT)  # 1000 + 375


def test_overtime_hours_with_no_work_are_not_paid():
    state, a, b = make_state()
    a.effort_left = 44                   # only 4 overtime hours of work
    queue_task(state, "Ana", "w1:A")
    set_overtime(state, "Ana", True)

    advance_week(state, random.Random(0))

    assert a.done_week == 1
    assert state.weddings[0].spent == 25 * (40 + 4 * 1.5)


def test_overtime_resets_after_the_week():
    state, a, b = make_state()
    a.effort_left = 200
    queue_task(state, "Ana", "w1:A")
    set_overtime(state, "Ana", True)

    advance_week(state, random.Random(0))
    assert state.overtime == set()
    advance_week(state, random.Random(0))

    assert a.effort_left == 200 - 50 - 40   # second week back to 40 hours


def test_overtime_can_be_switched_off():
    state, a, b = make_state()
    set_overtime(state, "Ana", True)
    set_overtime(state, "Ana", False)
    assert "Ana" not in state.overtime


# --- training ---

def test_training_person_does_no_work_and_is_not_paid():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:A")
    start_training(state, "Ana")

    advance_week(state, random.Random(0))

    assert a.effort_left == 40
    assert state.weddings[0].spent == 0
    assert state.queues["Ana"] == ["w1:A"]   # queue kept
    assert a.assigned == ["Ana"]             # still locked to Ana


def test_training_raises_speed_and_rate_afterwards():
    state, a, b = make_state()
    start_training(state, "Ana")

    events = advance_week(state, random.Random(0))

    ana = state.staff["Ana"]
    assert ana.skills["planning"] == pytest.approx(1.0 + TRAINING_SPEED_GAIN)
    assert ana.hourly_rate == 25 + TRAINING_RATE_RAISE
    assert ana.trainings == 1
    assert state.training == set()
    assert any("Ana finished training" in e for e in events)


def test_faster_after_training():
    state, a, b = make_state()
    start_training(state, "Ana")
    advance_week(state, random.Random(0))
    queue_task(state, "Ana", "w1:A")

    advance_week(state, random.Random(0))

    assert a.done_week == 2                                          # 40 effort at speed 1.1
    assert state.weddings[0].spent == pytest.approx(40 / 1.1 * 30)  # ~36.4 hours at the new $30/h


def test_several_people_can_train_at_once():
    state, a, b = make_state()
    start_training(state, "Ana")
    start_training(state, "Ben")
    advance_week(state, random.Random(0))
    assert state.staff["Ana"].trainings == 1
    assert state.staff["Ben"].trainings == 1


def test_training_is_capped():
    state, a, b = make_state()
    for _ in range(MAX_TRAININGS):
        start_training(state, "Ana")
        advance_week(state, random.Random(0))
    with pytest.raises(ValueError):
        start_training(state, "Ana")


def test_training_can_be_cancelled():
    state, a, b = make_state()
    start_training(state, "Ana")
    cancel_training(state, "Ana")
    advance_week(state, random.Random(0))
    assert state.staff["Ana"].trainings == 0


# --- overtime and training together ---

def test_training_turns_overtime_off_and_says_so():
    state, a, b = make_state()
    set_overtime(state, "Ana", True)

    note = start_training(state, "Ana")

    assert "Ana" not in state.overtime
    assert "overtime is off" in note


def test_overtime_refused_while_training():
    state, a, b = make_state()
    start_training(state, "Ana")
    with pytest.raises(ValueError):
        set_overtime(state, "Ana", True)
