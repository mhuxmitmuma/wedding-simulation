"""The end-of-wedding-week check: required tasks, failure and postponing."""
import pytest

from sim.models import Staff, Task, Wedding, GameState
from sim.engine import (advance_week, decide_wedding, queue_task, profit, due_week, is_ready)
from sim.scenarios import (POSTPONE_FEE_SHARE, MAX_POSTPONEMENTS, SEASON_WEEKS, TASKS,
                           build_state)


def wedding_state(week=1):
    """A wedding in week 1 with one required task (R) and one optional task (O)."""
    r = Task(id="R", wedding_id="w1", skill="planning", effort_range=(10, 10),
             depends_on=[], effort_left=10, required=True)
    o = Task(id="O", wedding_id="w1", skill="planning", effort_range=(100, 100),
             depends_on=[], effort_left=100, lead=0)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=week, tasks=[r, o])
    staff = {"Ana": Staff(name="Ana", hourly_rate=25, skills={"planning": 1.0})}
    state = GameState(weddings=[wedding], staff=staff, week=1, queues={"Ana": []})
    return state, wedding, r, o


def test_unfinished_required_task_fails_the_wedding():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:O")     # works on the optional task, never the required one

    events = advance_week(state)

    assert wedding.status == "failed"
    assert any("FAILED" in e for e in events)
    assert state.pending_weddings == []  # postponing can't rescue it


def test_failed_wedding_earns_no_fee_but_keeps_costs():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:O")
    advance_week(state)

    assert profit(wedding)[0] == -wedding.spent == -1_000


def test_failed_wedding_closes_its_tasks_and_clears_queues():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:O")
    advance_week(state)

    assert r.closed and o.closed
    assert state.queues["Ana"] == []
    assert not is_ready(o, wedding)
    with pytest.raises(ValueError):
        queue_task(state, "Ana", "w1:O")


def test_only_optional_unfinished_asks_to_postpone():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:R")     # 10 hours finish R; 30 go into O, not enough

    advance_week(state)

    assert wedding.status == "planned"
    assert state.pending_weddings == ["w1"]
    with pytest.raises(ValueError):
        advance_week(state)              # must decide first


def test_postponing_moves_the_wedding_and_charges_the_fee_share():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:R")
    advance_week(state)
    spent = wedding.spent

    decide_wedding(state, "w1", postpone=True)

    assert wedding.wedding_week == 2 and wedding.postponements == 1
    assert wedding.spent == spent + 10_000 * POSTPONE_FEE_SHARE
    assert due_week(o, wedding) == 1     # due dates stay on the original date


def test_going_ahead_holds_the_wedding_and_closes_the_rest():
    state, wedding, r, o = wedding_state()
    queue_task(state, "Ana", "w1:R")
    advance_week(state)

    decide_wedding(state, "w1", postpone=False)

    assert wedding.status == "held"
    assert o.closed and state.queues["Ana"] == []


def test_postponements_run_out():
    state, wedding, r, o = wedding_state()
    o.effort_left = 10_000               # never going to finish
    queue_task(state, "Ana", "w1:R")
    queue_task(state, "Ana", "w1:O")
    for _ in range(MAX_POSTPONEMENTS):
        advance_week(state)
        decide_wedding(state, "w1", postpone=True)

    events = advance_week(state)

    assert wedding.status == "held"      # no question this time: it goes ahead
    assert state.pending_weddings == []
    assert any("no postponements left" in e for e in events)


def test_cannot_postpone_past_the_last_week():
    state, wedding, r, o = wedding_state(week=SEASON_WEEKS)
    r.done_week = 0
    state.week = SEASON_WEEKS

    advance_week(state)

    assert wedding.status == "held"
    assert state.pending_weddings == []


def test_everything_done_just_holds_the_wedding():
    state, wedding, r, o = wedding_state()
    o.effort_left = 5
    queue_task(state, "Ana", "w1:R")
    queue_task(state, "Ana", "w1:O")

    advance_week(state)

    assert wedding.status == "held" and state.pending_weddings == []


def test_the_four_required_tasks():
    required = [task_id for task_id, *_rest, is_required in TASKS if is_required]
    assert required == ["T1", "T3", "T4", "T5"]
    state = build_state(1)
    assert all(len(w.tasks) == 12 for w in state.weddings)
