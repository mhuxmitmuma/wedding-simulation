"""The wedding day (problems from planning gaps, fix decisions) and client happiness."""
import pytest

from sim.engine import (advance_week, answer_fix, due_week, fix_cost, happiness,
                        happiness_label, problem_chance, roll_problems, roll_risks,
                        run_sheet_trouble, start_day, day_readiness, task_gaps)
from sim.scenarios import (build_state, PROBLEM_CHANCE_LATE_1_WEEK, PROBLEM_CHANCE_LATE_2_WEEKS,
                           PROBLEM_CHANCE_BUDGET_TIER, PROBLEM_CHANCE_UNFINISHED,
                           POSTPONE_HAPPINESS, DAY_POINTS_START, UNFIXED_PROBLEM_PENALTY,
                           FIXED_PROBLEM_PENALTY, STAFF_HANDLED_PENALTY, FIX_COST_MIN,
                           FIX_COST_SHARE, MAX_FIX_PROMPTS, MAX_RANDOM_EVENTS, RISKS)


def wedding_a(seed=1, finish=lambda task, due: due, skip=(), tier="Premium"):
    """Wedding A with every task finished in the week `finish` gives (on time by default),
    except the ids in `skip`. Venue and catering are booked at 5 stars, decor and music at `tier`."""
    state = build_state(seed)
    wedding = state.weddings[0]
    for task in wedding.tasks:
        if task.has_tiers:
            task.tier = tier
        if task.id in skip:
            continue
        task.done_week = finish(task, due_week(task, wedding))
        task.effort_left = 0
        if task.has_options:
            task.stars, task.price = 5, 10_000
    return state, wedding


def answer_all(state, wedding, pay):
    while state.pending_fixes:
        answer_fix(state, wedding.id, pay)


def task(wedding, task_id):
    return next(t for t in wedding.tasks if t.id == task_id)


# --- Problem odds come only from planning gaps -------------------------------------

@pytest.mark.parametrize("weeks_late, chance", [
    (-3, 0), (-1, 0), (0, 0), (1, PROBLEM_CHANCE_LATE_1_WEEK),
    (2, PROBLEM_CHANCE_LATE_2_WEEKS), (5, PROBLEM_CHANCE_LATE_2_WEEKS)])
def test_problem_chance_follows_lateness_and_on_time_is_safe(weeks_late, chance):
    state, wedding = wedding_a(finish=lambda t, due: due + weeks_late)
    assert problem_chance(task(wedding, "T2"), wedding) == pytest.approx(chance)


def test_budget_tier_is_a_gap_and_standard_is_not():
    _, wedding = wedding_a(tier="Budget")
    assert problem_chance(task(wedding, "T7"), wedding) == PROBLEM_CHANCE_BUDGET_TIER
    assert "Budget tier" in task_gaps(task(wedding, "T7"), wedding)[0][2]
    _, wedding = wedding_a(tier="Standard")
    assert problem_chance(task(wedding, "T7"), wedding) == 0


def test_late_and_budget_take_the_bigger_odds_and_name_both_causes():
    late = lambda t, due: due + 1 if t.id == "T8" else due
    state, wedding = wedding_a(finish=late, tier="Budget")
    assert problem_chance(task(wedding, "T8"), wedding) == PROBLEM_CHANCE_LATE_1_WEEK
    assert len(task_gaps(task(wedding, "T8"), wedding)) == 2


def test_a_perfectly_planned_wedding_has_no_task_problems():
    for seed in range(1, 40):
        state, wedding = wedding_a(seed)
        assert roll_problems(state, wedding) == []


def test_unfinished_task_always_causes_a_problem_with_its_cause():
    state, wedding = wedding_a(skip=("T7", "T9"))
    found = {p.task_id: p for p in roll_problems(state, wedding)}
    assert {"T7", "T9"} <= set(found)
    assert found["T7"].kind == "unfinished" and "never finished" in found["T7"].cause
    assert PROBLEM_CHANCE_UNFINISHED == 1.0


def test_run_sheet_trouble_when_late_or_missing():
    assert not run_sheet_trouble(wedding_a()[1])
    assert run_sheet_trouble(wedding_a(skip=("T11",))[1])
    late = lambda t, due: due + 1 if t.id == "T11" else due
    assert run_sheet_trouble(wedding_a(finish=late)[1])


def test_late_run_sheet_never_touches_tasks_with_no_gap():
    for seed in range(1, 40):
        state, wedding = wedding_a(seed, skip=("T11",))
        assert {p.task_id for p in roll_problems(state, wedding)} <= {"T11"}


def test_fix_cost_is_half_the_vendor_cost_with_a_minimum():
    state, wedding = wedding_a()
    assert fix_cost(task(wedding, "T3")) == FIX_COST_SHARE * 10_000
    assert fix_cost(task(wedding, "T2")) == FIX_COST_MIN    # guest list: no vendor cost


# --- One random event at most ----------------------------------------------------

def test_at_most_one_random_event_per_wedding():
    for rid in RISKS:
        RISKS[rid]["odds_saved"] = RISKS[rid]["odds"]
        RISKS[rid]["odds"] = 1.0
    try:
        state, wedding = wedding_a()
        uncovered, covered = roll_risks(state, wedding)
        assert len(uncovered) + len(covered) == MAX_RANDOM_EVENTS == 1
        first = uncovered[0]
        wedding.risks_bought.append(first.risk_id)       # covering it doesn't let another through
        uncovered, covered = roll_risks(state, wedding)
        assert uncovered == [] and covered[0].risk_id == first.risk_id
    finally:
        for rid in RISKS:
            RISKS[rid]["odds"] = RISKS[rid].pop("odds_saved")


# --- Playing the day -----------------------------------------------------------

def test_day_waits_for_each_decision_and_blocks_the_next_week():
    state, wedding = wedding_a(skip=("T7", "T8"))
    start_day(state, wedding)
    assert state.pending_fixes == ["A"]
    with pytest.raises(ValueError):
        advance_week(state)
    answer_all(state, wedding, pay=False)
    assert wedding.day.done and state.pending_fixes == []


def test_only_the_worst_problems_need_a_decision():
    state, wedding = wedding_a(skip=("T7", "T8", "T9", "T6", "T2"))
    start_day(state, wedding)
    problems = wedding.day.problems
    decisions = [p for p in problems if p.prompt]
    assert len(problems) >= 5 and len(decisions) == MAX_FIX_PROMPTS
    asked = 0
    while state.pending_fixes:
        asked += 1
        answer_fix(state, wedding.id, False)
    assert asked == MAX_FIX_PROMPTS


def test_paying_charges_the_fix_whether_or_not_it_works():
    state, wedding = wedding_a(skip=("T7", "T8", "T9", "T6", "T2"))
    start_day(state, wedding)
    spent = wedding.spent
    answer_all(state, wedding, pay=True)
    assert wedding.spent == spent + sum(p.fix_cost for p in wedding.day.problems if p.prompt)


def test_problems_dont_depend_on_fix_answers():
    a_state, a = wedding_a(skip=("T7",))
    b_state, b = wedding_a(skip=("T7",))
    start_day(a_state, a)
    start_day(b_state, b)
    answer_all(a_state, a, pay=True)
    answer_all(b_state, b, pay=False)
    assert [p.task_id for p in a.day.problems] == [p.task_id for p in b.day.problems]


def test_day_points_for_unfixed_fixed_and_staff_handled_problems():
    state, wedding = wedding_a(skip=("T7", "T8", "T9", "T6"))
    start_day(state, wedding)
    answer_all(state, wedding, pay=False)
    problems = wedding.day.problems
    staff = sum(not p.prompt for p in problems)
    unfixed = len(problems) - staff
    assert staff >= 1
    assert happiness(wedding)["day"] == max(0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * unfixed
                                            - STAFF_HANDLED_PENALTY * staff)

    state, wedding = wedding_a(skip=("T7", "T8", "T9", "T6"))
    start_day(state, wedding)
    answer_all(state, wedding, pay=True)
    asked = [p for p in wedding.day.problems if p.prompt]
    fixed = sum(p.fixed for p in asked)
    staff = len(wedding.day.problems) - len(asked)
    assert happiness(wedding)["day"] == max(
        0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * (len(asked) - fixed)
        - FIXED_PROBLEM_PENALTY * fixed - STAFF_HANDLED_PENALTY * staff)


# --- Day readiness (before the day) -------------------------------------------------

def test_readiness_lists_gaps_with_odds_while_planning():
    state = build_state(1)
    wedding = state.weddings[0]
    assert day_readiness(state, wedding) == []                 # nothing due yet
    t2 = task(wedding, "T2")
    state.week = due_week(t2, wedding) + 2                     # guest list 2 weeks past due
    rows = {r["task"]: r for r in day_readiness(state, wedding)}
    assert rows["T2"]["odds"] == PROBLEM_CHANCE_LATE_2_WEEKS and not rows["T2"]["finished"]
    task(wedding, "T7").tier = "Budget"
    rows = {r["task"]: r for r in day_readiness(state, wedding)}
    assert rows["T7"]["kinds"] == ["budget"]


# --- Happiness -------------------------------------------------------------------

def test_perfect_wedding_scores_every_part():
    state, wedding = wedding_a(finish=lambda t, due: due - 5)   # early: no gaps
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
