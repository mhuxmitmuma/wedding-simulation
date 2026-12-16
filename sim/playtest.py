"""Automated playtests: plays many seeds with a few fixed strategies and reports profit
and happiness, to check the balance of the numbers in scenarios.py.

Run from the repo root with:  python -m sim.playtest [seeds] [ahead] [old]
  ahead  the bots queue every open task as soon as a wedding is booked (not only ready ones),
         so a task can start the moment its dependencies finish
  old    plays with SAME_WEEK_START off (dependents wait for the next week), to compare
"""
import sys
from statistics import mean

from sim.engine import (advance_week, is_ready, task_key, queue_task, choose_option, set_tier,
                        run_held_checks, decide_wedding, answer_fix, buy_risk, find_task,
                        risk_purchases, profit, happiness, due_week, offered_inquiries,
                        answer_inquiry, capacity_check, season_over, find_wedding)
from sim import engine
from sim.scenarios import build_state, TASKS

# name: option pick, tier, covers bought for each wedding, most it pays to fix a problem,
# which client offers it accepts (by the offer's capacity verdict)
STRATEGIES = {
    "cheap":    dict(option="cheap", tier="Budget", covers=[], max_fix=0,
                     accept=("fits", "tight", "over")),
    "standard": dict(option="three", tier="Standard", covers=["rain", "vendors"], max_fix=1_500,
                     accept=("fits", "tight")),
    "premium":  dict(option="nice", tier="Premium", covers="all", max_fix=10**9,
                     accept=("fits",)),
}


def pick_option(task, how):
    cheap, nice = task.options
    if how == "cheap":
        return 0
    if how == "nice":
        return 1
    return 0 if abs(cheap.stars - 3) <= abs(nice.stars - 3) else 1


def assign_ready_tasks(state):
    """Give each ready, unassigned task (earliest due first) to whoever has the least work queued."""
    def load(name):
        speed = max(state.staff[name].skills.values())
        return sum(find_task(state, k)[1].effort_left for k in state.queues[name]) / speed
    ready = [(due_week(t, w), task_key(t)) for w in state.weddings for t in w.tasks
             if is_ready(t, w) and not t.assigned]
    for _due, key in sorted(ready):
        queue_task(state, min(state.staff, key=load), key)


TASK_ORDER = {task_id: n for n, (task_id, *_rest) in enumerate(TASKS)}


def assign_all_tasks(state):
    """Queue every open, unassigned task of a planned wedding, ready or not (earliest due
    first, dependencies before the tasks that wait on them), to whoever has the least work
    queued."""
    def load(name):
        speed = max(state.staff[name].skills.values())
        return sum(find_task(state, k)[1].effort_left for k in state.queues[name]) / speed
    open_tasks = [(due_week(t, w), TASK_ORDER[t.id], task_key(t)) for w in state.weddings
                  if w.status == "planned" for t in w.tasks
                  if t.done_week is None and not t.closed and not t.assigned]
    for _due, _order, key in sorted(open_tasks):
        queue_task(state, min(state.staff, key=load), key)


def set_up_wedding(state, wedding, plan):
    """Pick the plan's tiers and buy its covers."""
    for task in wedding.tasks:
        if task.has_tiers:
            set_tier(state, task_key(task), plan["tier"])
    covers = risk_purchases(wedding) if plan["covers"] == "all" else plan["covers"]
    for rid in covers:
        if rid in risk_purchases(wedding):
            buy_risk(state, wedding.id, rid)


def answer_everything(state, plan):
    for inquiry in offered_inquiries(state):
        accept = capacity_check(state, inquiry)["verdict"] in plan["accept"]
        answer_inquiry(state, inquiry.id, accept)
        if accept:
            set_up_wedding(state, find_wedding(state, inquiry.id), plan)
    while (state.pending_choices or state.pending_tiers or state.pending_weddings
           or state.pending_fixes):
        for key in list(state.pending_choices):
            choose_option(state, key, pick_option(find_task(state, key)[1], plan["option"]))
        for key in list(state.pending_tiers):
            set_tier(state, key, plan["tier"])
        run_held_checks(state)
        for wedding_id in list(state.pending_weddings):
            decide_wedding(state, wedding_id, postpone=False)
        for wedding_id in list(state.pending_fixes):
            wedding = next(w for w in state.weddings if w.id == wedding_id)
            answer_fix(state, wedding_id, pay=wedding.day.pending.fix_cost <= plan["max_fix"])


def play(seed, plan, ahead=False):
    state = build_state(seed)
    for wedding in state.weddings:
        set_up_wedding(state, wedding, plan)
    answer_everything(state, plan)
    while not season_over(state):
        (assign_all_tasks if ahead else assign_ready_tasks)(state)
        advance_week(state)
        answer_everything(state, plan)
    return state


def report(seeds=200, ahead=False):
    rule = "same week" if engine.SAME_WEEK_START else "next week (old rule)"
    print(f"Bots queue {'every task up front' if ahead else 'only ready tasks'}; "
          f"dependents start: {rule}.")
    print(f"{seeds} seeds per strategy. Profit is a share of the fee; happiness is out of 100.")
    print("Weddings C and up are client offers: 'taken' is how often the strategy accepted it.\n")
    header = (f"{'strategy':<9} {'wed':<4} {'profit':>7} {'happy':>6} {'on time':>8} {'quality':>8} "
              f"{'look':>5} {'day':>5} {'failed':>7} {'taken':>6}  labels")
    print(header)
    for name, plan in STRATEGIES.items():
        runs = [play(seed, plan, ahead) for seed in range(1, seeds + 1)]
        ids = sorted({w.id for r in runs for w in r.weddings} | {i.id for r in runs for i in r.inquiries})
        for wid in ids:
            weddings = [w for r in runs for w in r.weddings if w.id == wid]
            if not weddings:
                print(f"{name:<9} {wid:<4} never accepted")
                continue
            scores = [happiness(w) for w in weddings]
            labels = {}
            for s in scores:
                labels[s["label"]] = labels.get(s["label"], 0) + 1
            label_text = ", ".join(f"{k} {v / len(weddings):.0%}" for k, v in labels.items())
            print(f"{name:<9} {weddings[0].id:<4} {mean(profit(w)[1] for w in weddings):>7.0%} "
                  f"{mean(s['total'] for s in scores):>6.1f} {mean(s['on_time'] for s in scores):>8.1f} "
                  f"{mean(s['quality'] for s in scores):>8.1f} {mean(s['look'] for s in scores):>5.1f} "
                  f"{mean(s['day'] for s in scores):>5.1f} "
                  f"{sum(w.status == 'failed' for w in weddings) / len(weddings):>7.0%} "
                  f"{len(weddings) / seeds:>6.0%}  {label_text}")
        weeks = mean(r.week - 1 for r in runs)
        total = mean(sum(profit(w)[0] for w in r.weddings) for r in runs)
        print(f"{name:<9} season: {weeks:.1f} weeks played, profit ${total:,.0f}\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "old" in args:
        engine.SAME_WEEK_START = False
    numbers = [a for a in args if a.isdigit()]
    report(int(numbers[0]) if numbers else 200, ahead="ahead" in args)
