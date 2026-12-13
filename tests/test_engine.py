# tests/test_engine.py
import random
from sim.models import Staff, Task, Wedding, GameState
from sim.engine import advance_week


def make_state():
    """Smallest possible game: one planner, one wedding, task B depends on task A."""
    a = Task(id="A", wedding_id="w1", skill="venue", effort_range=(40, 40),
             depends_on=[], effort_left=40)
    b = Task(id="B", wedding_id="w1", skill="venue", effort_range=(40, 40),
             depends_on=["A"], effort_left=40)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=10, tasks=[a, b])
    staff = {"Ana": Staff(name="Ana", hourly_rate=25, skills={"venue": 1.0})}
    return GameState(weddings=[wedding], staff=staff, week=1), a, b


def test_task_waits_for_dependency():
    state, a, b = make_state()
    b.assigned = ["Ana"]                 # work on B only; A is unfinished

    advance_week(state, random.Random(0))

    assert b.effort_left == 40           # B didn't move
    assert b.done_week is None


def test_task_proceeds_once_dependency_done():
    state, a, b = make_state()
    a.done_week = 0                      # pretend A finished earlier
    b.assigned = ["Ana"]

    advance_week(state, random.Random(0))

    assert b.done_week == 1              # 40 hours x 1.0 speed covers 40 effort


def test_unskilled_staff_work_at_half_speed():
    state, a, b = make_state()
    a.skill = "catering"                 # Ana has no catering skill, so 0.5 speed
    a.assigned = ["Ana"]

    advance_week(state, random.Random(0))

    assert a.effort_left == 20           # 40 hours x 0.5 speed = 20 effort done
    assert a.done_week is None


def test_pay_is_added_to_spent():
    state, a, b = make_state()
    a.assigned = ["Ana"]

    advance_week(state, random.Random(0))

    assert state.weddings[0].spent == 1_000   # 40 hours x $25


def test_task_unlocked_mid_week_waits_until_next_week():
    state, a, b = make_state()
    state.staff["Ben"] = Staff(name="Ben", hourly_rate=20, skills={"venue": 1.0})
    a.assigned = ["Ana"]                 # A finishes this week
    b.assigned = ["Ben"]                 # B is waiting on A

    advance_week(state, random.Random(0))

    assert a.done_week == 1
    assert b.effort_left == 40           # B only starts next week
    assert state.weddings[0].spent == 1_000   # only Ana was paid
