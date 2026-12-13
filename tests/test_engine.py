# tests/test_engine.py
import random

import pytest

from sim.models import Staff, Task, Wedding, GameState
from sim.engine import advance_week, queue_task, roll_stars
from sim.scenarios import build_state, TASKS


def make_state():
    """Smallest possible game: one planner, one wedding, task B depends on task A."""
    a = Task(id="A", wedding_id="w1", skill="venue", effort_range=(40, 40),
             depends_on=[], effort_left=40)
    b = Task(id="B", wedding_id="w1", skill="venue", effort_range=(40, 40),
             depends_on=["A"], effort_left=40)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=10, tasks=[a, b])
    staff = {"Ana": Staff(name="Ana", hourly_rate=25, skills={"venue": 1.0}),
             "Ben": Staff(name="Ben", hourly_rate=20, skills={"venue": 1.0})}
    return GameState(weddings=[wedding], staff=staff, week=1), a, b


class FixedRng:
    """Stands in for random.Random so the star roll adds a known amount."""
    def __init__(self, value):
        self.value = value

    def uniform(self, lo, hi):
        return self.value


# --- weekly progress ---

def test_task_waits_for_dependency():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:B")     # work on B only; A is unfinished

    advance_week(state, random.Random(0))

    assert b.effort_left == 40           # B didn't move
    assert b.done_week is None


def test_task_proceeds_once_dependency_done():
    state, a, b = make_state()
    a.done_week = 0                      # pretend A finished earlier
    queue_task(state, "Ana", "w1:B")

    advance_week(state, random.Random(0))

    assert b.done_week == 1              # 40 hours x 1.0 speed covers 40 effort


def test_unskilled_staff_work_at_half_speed():
    state, a, b = make_state()
    a.skill = "catering"                 # Ana has no catering skill, so 0.5 speed
    queue_task(state, "Ana", "w1:A")

    advance_week(state, random.Random(0))

    assert a.effort_left == 20           # 40 hours x 0.5 speed = 20 effort done
    assert a.done_week is None


def test_pay_is_added_to_spent():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:A")

    advance_week(state, random.Random(0))

    assert state.weddings[0].spent == 1_000   # 40 hours x $25


def test_task_unlocked_mid_week_waits_until_next_week():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:A")     # A finishes this week
    queue_task(state, "Ben", "w1:B")     # B is waiting on A

    advance_week(state, random.Random(0))

    assert a.done_week == 1
    assert b.effort_left == 40           # B only starts next week
    assert state.weddings[0].spent == 1_000   # only Ana was paid


# --- queues ---

def test_leftover_hours_flow_to_next_ready_task():
    state, a, b = make_state()
    a.effort_left = 10
    b.depends_on = []                    # both ready at the start of the week
    queue_task(state, "Ana", "w1:A")
    queue_task(state, "Ana", "w1:B")

    advance_week(state, random.Random(0))

    assert a.done_week == 1              # 10 hours finish A
    assert b.effort_left == 10           # the other 30 hours go into B
    assert state.weddings[0].spent == 1_000   # still 40 hours paid in total


def test_blocked_task_in_queue_is_skipped():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:B")     # first in line, but waiting on A
    queue_task(state, "Ana", "w1:A")

    advance_week(state, random.Random(0))

    assert b.effort_left == 40
    assert a.done_week == 1              # Ana's hours went to A instead


def test_idle_hours_are_not_paid():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:B")     # nothing Ana can work on yet

    advance_week(state, random.Random(0))

    assert state.weddings[0].spent == 0


def test_queued_task_is_locked_to_one_person():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:A")

    with pytest.raises(ValueError):
        queue_task(state, "Ben", "w1:A")


# --- stars ---

def star_task(tier, done_week):
    task = Task(id="T2", wedding_id="w1", skill="venue", effort_range=(1, 1),
                depends_on=[], tier=tier, lead=4, done_week=done_week)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=10, tasks=[task])
    return task, wedding                 # due week is 10 - 4 = 6


def test_standard_on_time_with_no_luck_is_three_stars():
    task, wedding = star_task("Standard", 6)
    assert roll_stars(task, wedding, FixedRng(0)) == 3


def test_early_bonus_is_capped_at_two_weeks():
    task, wedding = star_task("Standard", 1)     # 5 weeks early, counts as 2
    assert roll_stars(task, wedding, FixedRng(0)) == 4


def test_half_stars_round_up():
    task, wedding = star_task("Standard", 5)     # 1 week early: 3.5
    assert roll_stars(task, wedding, FixedRng(0)) == 4


def test_stars_stay_between_one_and_five():
    late, w1 = star_task("Budget", 12)           # 6 weeks late
    early, w2 = star_task("Premium", 2)          # 4 weeks early
    assert roll_stars(late, w1, FixedRng(-1)) == 1
    assert roll_stars(early, w2, FixedRng(1)) == 5


def test_finishing_venue_rolls_stars_but_other_tasks_do_not():
    state, a, b = make_state()
    a.skill = "venue"
    b.skill = "planning"
    b.depends_on = []
    state.staff["Ben"].skills["planning"] = 1.0
    queue_task(state, "Ana", "w1:A")
    queue_task(state, "Ben", "w1:B")

    advance_week(state)

    assert 1 <= a.stars <= 5
    assert b.stars is None


# --- scenario ---

def test_same_seed_gives_same_game():
    efforts = lambda s: [t.effort_left for w in s.weddings for t in w.tasks]
    assert efforts(build_state(7)) == efforts(build_state(7))
    assert efforts(build_state(7)) != efforts(build_state(8))


def test_scenario_efforts_are_within_ranges():
    state = build_state(1)
    assert [w.id for w in state.weddings] == ["A", "B"]
    for wedding in state.weddings:
        assert len(wedding.tasks) == len(TASKS)
        for task in wedding.tasks:
            lo, hi = task.effort_range
            assert lo <= task.effort_left <= hi
