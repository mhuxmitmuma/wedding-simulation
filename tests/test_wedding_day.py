"""The wedding day (problems and fix prompts) and client happiness."""
import pytest

from sim.engine import (advance_week, answer_fix, decide_wedding, due_week, fix_cost,
                        happiness, happiness_label, problem_chance, roll_problems,
                        run_sheet_trouble, start_day)
from sim.scenarios import (build_state, PROBLEM_CHANCE_EARLY, PROBLEM_CHANCE_ON_TIME,
                           PROBLEM_CHANCE_PER_WEEK_LATE, PROBLEM_CHANCE_LATE_CAP,
                           POSTPONE_HAPPINESS, DAY_POINTS_START, UNFIXED_PROBLEM_PENALTY,
                           FIXED_PROBLEM_PENALTY, FIX_COST_MIN, FIX_COST_SHARE)


def wedding_a(seed=1, finish=lambda task, due: due, skip=()):
    """Wedding A with every task finished in the week `finish` gives (on time by default),
    except the ids in `skip`. Venue and catering are booked at 5 stars, decor and music Premium."""
    state = build_state(seed)
    wedding = state.weddings[0]
    for task in wedding.tasks:
        if task.id in skip:
            continue
        task.done_week = finish(task, due_week(task, wedding))
        task.effort_left = 0
        if task.has_options:
            task.stars, task.price = 5, 10_000
        if task.has_tiers:
            task.tier = "Premium"
    return state, wedding


def answer_all(state, wedding, pay):
    while state.pending_fixes:
        answer_fix(state, wedding.id, pay)


# --- Problem odds ------------------------------------------------------------

@pytest.mark.parametrize("weeks_late, chance", [
    (-3, PROBLEM_CHANCE_EARLY), (-2, PROBLEM_CHANCE_EARLY), (-1, PROBLEM_CHANCE_ON_TIME),
    (0, PROBLEM_CHANCE_ON_TIME), (1, PROBLEM_CHANCE_ON_TIME + PROBLEM_CHANCE_PER_WEEK_LATE),
    (2, PROBLEM_CHANCE_ON_TIME + 2 * PROBLEM_CHANCE_PER_WEEK_LATE), (5, PROBLEM_CHANCE_LATE_CAP)])
def test_problem_chance_follows_lateness(weeks_late, chance):
    state, wedding = wedding_a(finish=lambda t, due: due + weeks_late)
    assert problem_chance(wedding.tasks[1], wedding) == pytest.approx(chance)


def test_unfinished_task_always_causes_a_problem():
    state, wedding = wedding_a(skip=("T7", "T9"))
    found = {p.task_id for p in roll_problems(state, wedding)}
    assert {"T7", "T9"} <= found


def test_run_sheet_trouble_when_late_or_missing():
    assert not run_sheet_trouble(wedding_a()[1])
    assert run_sheet_trouble(wedding_a(skip=("T11",))[1])
    late = lambda t, due: due + 1 if t.id == "T11" else due
    assert run_sheet_trouble(wedding_a(finish=late)[1])


def test_fix_cost_is_half_the_vendor_cost_with_a_minimum():
    state, wedding = wedding_a()
    venue = wedding.tasks[2]
    assert fix_cost(venue) == FIX_COST_SHARE * 10_000
    assert fix_cost(wedding.tasks[1]) == FIX_COST_MIN    # guest list: no vendor cost


# --- Playing the day -----------------------------------------------------------

def test_day_waits_for_each_fix_and_blocks_the_next_week():
    state, wedding = wedding_a(skip=("T7", "T8"))
    start_day(state, wedding)
    assert state.pending_fixes == ["A"]
    with pytest.raises(ValueError):
        advance_week(state)
    answer_all(state, wedding, pay=False)
    assert wedding.day.done and state.pending_fixes == []


def test_paying_charges_the_fix_whether_or_not_it_works():
    state, wedding = wedding_a(skip=("T7", "T8", "T9", "T6", "T2"))
    start_day(state, wedding)
    spent = wedding.spent
    count = len(wedding.day.problems)
    answer_all(state, wedding, pay=True)
    assert wedding.spent == spent + sum(p.fix_cost for p in wedding.day.problems)
    assert count >= 5


def test_problems_dont_depend_on_fix_answers():
    a_state, a = wedding_a(skip=("T7",))
    b_state, b = wedding_a(skip=("T7",))
    start_day(a_state, a)
    start_day(b_state, b)
    answer_all(a_state, a, pay=True)
    answer_all(b_state, b, pay=False)
    assert [p.task_id for p in a.day.problems] == [p.task_id for p in b.day.problems]


def test_day_points_lose_more_for_unfixed_problems():
    state, wedding = wedding_a(skip=("T7", "T8", "T9"))
    start_day(state, wedding)
    answer_all(state, wedding, pay=False)
    unfixed = len(wedding.day.problems)
    assert happiness(wedding)["day"] == max(0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * unfixed)

    state, wedding = wedding_a(skip=("T7", "T8", "T9"))
    start_day(state, wedding)
    answer_all(state, wedding, pay=True)
    fixed = sum(p.fixed for p in wedding.day.problems)
    unfixed = len(wedding.day.problems) - fixed
    assert happiness(wedding)["day"] == max(
        0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * unfixed - FIXED_PROBLEM_PENALTY * fixed)


# --- Happiness -------------------------------------------------------------------

def test_perfect_wedding_scores_every_part():
    state, wedding = wedding_a(finish=lambda t, due: due - 5)   # early: 2% odds each
    wedding.day = None
    score = happiness(wedding)
    assert (score["on_time"], score["quality"], score["look"], score["day"]) == (40, 30, 10, 20)


def test_late_tasks_earn_half_and_unfinished_none():
    late = lambda t, due: due + 1 if t.id in ("T1", "T2") else due   # required 4 -> 2, optional 3 -> 1.5
    assert happiness(wedding_a(finish=late)[1])["on_time"] == 40 - 2 - 1.5
    assert happiness(wedding_a(skip=("T9",))[1])["on_time"] == 40 - 3


def test_look_points_need_decor_and_music_finished():
    assert happiness(wedding_a(skip=("T7",))[1])["look"] == 5


def test_postponing_comes_off_the_total():
    state, wedding = wedding_a()
    before = happiness(wedding)["total"]
    wedding.postponements = 2
    assert happiness(wedding)["total"] == before + 2 * POSTPONE_HAPPINESS


def test_failed_wedding_scores_zero():
    state, wedding = wedding_a()
    wedding.status = "failed"
    assert happiness(wedding)["total"] == 0


def test_happiness_labels():
    assert [happiness_label(x) for x in (100, 85, 84, 70, 69, 50, 49, 0)] == [
        "Delighted", "Delighted", "Happy", "Happy", "Mixed", "Mixed",
        "Disappointed", "Disappointed"]
