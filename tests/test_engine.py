# tests/test_engine.py
import random

import pytest

from sim.models import Staff, Task, Wedding, GameState
from sim.engine import (advance_week, profit, queue_task, roll_options, choose_option, set_keep_searching,
                        late_search_markup)
from sim.scenarios import PRICE_PER_GUEST, LATE_SEARCH_MARKUP_PER_WEEK, LATE_SEARCH_MARKUP_MAX
from sim.scenarios import build_state, TASKS


def make_state():
    """Smallest possible game: one planner, one wedding, task B depends on task A."""
    a = Task(id="A", wedding_id="w1", skill="planning", effort_range=(40, 40),
             depends_on=[], effort_left=40)
    b = Task(id="B", wedding_id="w1", skill="planning", effort_range=(40, 40),
             depends_on=["A"], effort_left=40)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=10, tasks=[a, b])
    staff = {"Ana": Staff(name="Ana", hourly_rate=25, skills={"planning": 1.0}),
             "Ben": Staff(name="Ben", hourly_rate=20, skills={"planning": 1.0})}
    return GameState(weddings=[wedding], staff=staff, week=1), a, b


class FixedRng:
    """Stands in for random.Random. uniform() lands at a set point in its range:
    -1 is the bottom, 0 the middle, 1 the top. randint() returns a set gap."""
    def __init__(self, value, gap=1):
        self.value = value
        self.gap = gap

    def uniform(self, lo, hi):
        return (lo + hi) / 2 + self.value * (hi - lo) / 2

    def randint(self, lo, hi):
        return self.gap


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


# --- venue and catering options ---

def search_state(effort=20):
    """One venue search (due week 6) for 80 guests, worked by Ana at speed 1.0."""
    task = Task(id="T2", wedding_id="w1", skill="venue", effort_range=(effort, effort),
                depends_on=[], effort_left=effort, lead=4, has_options=True)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=10, tasks=[task], guests=80)
    staff = {"Ana": Staff(name="Ana", hourly_rate=25, skills={"venue": 1.0})}
    return GameState(weddings=[wedding], staff=staff, week=1), task, wedding


def test_finished_search_offers_two_options_and_waits():
    state, task, wedding = search_state()
    queue_task(state, "Ana", "w1:T2")

    advance_week(state)

    assert task.done_week == 1
    assert state.pending_choices == ["w1:T2"]
    cheap, nice = task.options
    assert cheap.stars < nice.stars and cheap.price < nice.price
    with pytest.raises(ValueError):
        advance_week(state)              # can't play on until the player picks


def test_picking_charges_price_and_fixes_stars():
    state, task, wedding = search_state()
    queue_task(state, "Ana", "w1:T2")
    advance_week(state)
    spent_on_wages = wedding.spent

    option = choose_option(state, "w1:T2", 1)

    assert task.stars == option.stars and task.price == option.price
    assert wedding.spent == spent_on_wages + option.price
    assert state.pending_choices == []
    with pytest.raises(ValueError):
        choose_option(state, "w1:T2", 0)  # already picked


def test_catering_skill_alone_does_not_open_a_choice():
    state, task, wedding = search_state()
    task.skill, task.has_options = "catering", False    # like the final headcount
    queue_task(state, "Ana", "w1:T2")
    state.staff["Ana"].skills["catering"] = 1.0

    advance_week(state)

    assert task.done_week == 1 and state.pending_choices == []


def test_only_the_venue_and_catering_searches_have_options():
    state = build_state(1)
    assert [t.id for t in state.weddings[0].tasks if t.has_options] == ["T3", "T5"]


def test_other_tasks_have_no_choice():
    state, a, b = make_state()
    queue_task(state, "Ana", "w1:A")

    advance_week(state)

    assert a.done_week == 1 and a.options == [] and state.pending_choices == []


def test_keep_searching_banks_extra_hours_and_stays_open():
    state, task, wedding = search_state(effort=20)
    set_keep_searching(state, "w1:T2", True)
    queue_task(state, "Ana", "w1:T2")

    advance_week(state)

    assert task.effort_left == 0
    assert task.extra_search == 20       # 40 hours: 20 meet the effort, 20 are extra search
    assert task.done_week is None
    assert state.weddings[0].spent == 1_000   # every hour searched is paid


def test_switching_search_off_ends_it_the_next_week():
    state, task, wedding = search_state(effort=20)
    set_keep_searching(state, "w1:T2", True)
    queue_task(state, "Ana", "w1:T2")
    advance_week(state)

    set_keep_searching(state, "w1:T2", False)
    advance_week(state)

    assert task.done_week == 2
    assert task.extra_search == 20
    assert state.pending_choices == ["w1:T2"]
    assert wedding.spent == 1_000        # ending the search costs no extra hours


def test_search_stops_by_itself_at_forty_extra_hours():
    state, task, wedding = search_state(effort=20)
    set_keep_searching(state, "w1:T2", True)
    queue_task(state, "Ana", "w1:T2")
    advance_week(state)                  # 20 extra
    advance_week(state)                  # 20 more, hits the cap

    assert task.extra_search == 40
    assert task.done_week == 2
    assert wedding.spent == 1_500        # week 2 only needed 20 hours


def test_leftover_hours_after_capped_search_flow_on():
    state, task, wedding = search_state(effort=20)
    task.extra_search = 30
    task.effort_left = 0
    task.keep_searching = True
    other = Task(id="T9", wedding_id="w1", skill="venue", effort_range=(50, 50),
                 depends_on=[], effort_left=50)
    wedding.tasks.append(other)
    queue_task(state, "Ana", "w1:T2")
    queue_task(state, "Ana", "w1:T9")

    advance_week(state)

    assert task.done_week == 1           # 10 hours reach the cap
    assert other.effort_left == 20       # the other 30 hours move on


def test_ordinary_tasks_bank_no_extra_search_hours():
    state, a, b = make_state()
    state.staff["Ana"].skills["planning"] = 1.7     # 7 / 1.7 * 1.7 leaves float residue
    a.effort_left = 7
    queue_task(state, "Ana", "w1:A")

    advance_week(state)

    assert a.done_week == 1
    assert a.extra_search == 0


def test_only_venue_and_catering_can_keep_searching():
    state, a, b = make_state()
    with pytest.raises(ValueError):
        set_keep_searching(state, "w1:A", True)


def test_extra_search_lifts_the_nicer_option():
    state, task, wedding = search_state()
    task.done_week = 6                   # on time
    assert roll_options(task, wedding, FixedRng(0))[1].stars == 4       # 3.5 rounds up
    task.extra_search = 40               # +1 star
    assert roll_options(task, wedding, FixedRng(0))[1].stars == 5


def test_option_stars_stay_in_range():
    state, task, wedding = search_state()
    task.done_week = 6
    cheap, nice = roll_options(task, wedding, FixedRng(-1, gap=2))      # worst luck
    assert (cheap.stars, nice.stars) == (1, 3)
    task.extra_search = 40
    cheap, nice = roll_options(task, wedding, FixedRng(1, gap=1))       # best luck
    assert (cheap.stars, nice.stars) == (4, 5)


def test_price_is_per_guest_by_stars():
    state, task, wedding = search_state()
    task.done_week = 6
    cheap, nice = roll_options(task, wedding, FixedRng(0, gap=2))       # no price swing
    assert nice.price == PRICE_PER_GUEST["venue"][4] * 80               # $7,200
    assert cheap.price == PRICE_PER_GUEST["venue"][2] * 80              # $3,600


def test_late_search_costs_more_but_keeps_stars():
    state, task, wedding = search_state()
    task.done_week = 6
    on_time = roll_options(task, wedding, FixedRng(0))
    task.done_week = 7                   # 1 week late
    late = roll_options(task, wedding, FixedRng(0))

    assert [o.stars for o in late] == [o.stars for o in on_time]
    assert late[1].price == round(on_time[1].price * (1 + LATE_SEARCH_MARKUP_PER_WEEK))


def test_late_search_markup_is_capped():
    state, task, wedding = search_state()
    task.done_week = 20                  # 14 weeks late
    assert late_search_markup(task, wedding) == pytest.approx(1 + LATE_SEARCH_MARKUP_MAX)


def test_same_seed_gives_same_options():
    def options(seed):
        state = build_state(seed)
        wedding = state.weddings[0]
        task = next(t for t in wedding.tasks if t.id == "T3")   # the venue search
        task.done_week = 2
        from sim.scenarios import rng_for
        return roll_options(task, wedding, rng_for(seed, wedding.id, "options:T3"))
    assert options(3) == options(3)


# --- money ---

def test_profit_is_fee_minus_spent():
    state, a, b = make_state()
    state.weddings[0].spent = 2_500
    assert profit(state.weddings[0]) == (7_500, 0.75)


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


# --- Midweek starts (SAME_WEEK_START) ---------------------------------------------------

import pytest
from sim import engine as _engine
from sim.scenarios import build_state as _build_state
from sim.engine import work_week as _work_week, queue_task as _queue, find_task as _find


def _fresh(effort):
    state = _build_state(1, inquiries=False)
    for key, hours in effort.items():
        _find(state, key)[1].effort_left = hours
    return state


def test_own_finish_unlocks_the_next_task_the_same_week():
    state = _fresh({"A:T1": 12, "A:T3": 60})
    _queue(state, "Jo", "A:T1")
    _queue(state, "Jo", "A:T3")                 # waits on T1
    _work_week(state)
    t1, t3 = _find(state, "A:T1")[1], _find(state, "A:T3")[1]
    assert t1.done_week == 1
    assert t3.work[1] == {"Jo": 28}             # the 28 hours left after the brief
    assert t3.effort_left == 32


def test_someone_elses_finish_unlocks_from_that_hour():
    state = _fresh({"A:T1": 15, "A:T3": 30, "A:T5": 100})
    _queue(state, "Sam", "A:T1")                # 15 / 1.5 = 10 hours
    _queue(state, "Pat", "A:T3")                # waits on T1: starts at hour 10
    _queue(state, "Jo", "A:T5")                 # waits on T3: 30 / 1.2 = 25 hours, ends hour 35
    _work_week(state)
    assert _find(state, "A:T3")[1].work[1] == {"Pat": 25}
    assert _find(state, "A:T5")[1].work[1] == {"Jo": 5}


def test_idle_hours_waiting_for_a_task_are_unpaid():
    state = _fresh({"A:T1": 15, "A:T3": 30, "A:T5": 100})
    _queue(state, "Sam", "A:T1")
    _queue(state, "Pat", "A:T3")
    _queue(state, "Jo", "A:T5")
    spent = state.weddings[0].spent
    _work_week(state)
    assert state.weddings[0].spent - spent == pytest.approx(10 * 60 + 25 * 45 + 5 * 30)


def test_higher_task_in_queue_takes_over_when_it_unlocks():
    state = _fresh({"A:T1": 15, "A:T3": 30, "A:T4": 100})
    _queue(state, "Sam", "A:T1")                # done at hour 10
    _queue(state, "Jo", "A:T3")                 # top of Jo's queue, waits on T1
    _queue(state, "Jo", "B:T1")                 # ready now: Jo works it until T3 unlocks
    b_t1 = _find(state, "B:T1")[1]
    before = b_t1.effort_left
    _work_week(state)
    assert b_t1.work[1] == {"Jo": 10}
    assert b_t1.effort_left == before - 10      # keeps its progress
    t3 = _find(state, "A:T3")[1]
    assert t3.done_week == 1 and t3.work[1] == {"Jo": 30}


def test_old_rule_when_switched_off(monkeypatch):
    monkeypatch.setattr(_engine, "SAME_WEEK_START", False)
    state = _fresh({"A:T1": 12, "A:T3": 60})
    _queue(state, "Jo", "A:T1")
    _queue(state, "Jo", "A:T3")
    _work_week(state)
    assert _find(state, "A:T1")[1].done_week == 1
    assert 1 not in _find(state, "A:T3")[1].work
