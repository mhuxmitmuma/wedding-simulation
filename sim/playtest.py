"""Automated playtests: plays many seeds with a few fixed strategies and reports profit
and happiness, to check the balance of the numbers in scenarios.py.

Run from the repo root with:  python -m sim.playtest [seeds]
"""
import sys
from statistics import mean

from sim.engine import (advance_week, is_ready, task_key, queue_task, choose_option, set_tier,
                        run_held_checks, decide_wedding, answer_fix, buy_risk, find_task,
                        risk_purchases, profit, happiness, due_week)
from sim.scenarios import build_state, SEASON_WEEKS, UNSKILLED_SPEED

# name: option pick, tier, covers bought in week 1, most it pays to fix a problem
STRATEGIES = {
    "cheap":    dict(option="cheap", tier="Budget", covers=[], max_fix=0),
    "standard": dict(option="three", tier="Standard", covers=["rain", "vendors"], max_fix=1_500),
    "premium":  dict(option="nice", tier="Premium", covers="all", max_fix=10**9),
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


def answer_everything(state, plan):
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


def play(seed, plan):
    state = build_state(seed)
    for wedding in state.weddings:
        for task in wedding.tasks:
            if task.has_tiers:
                set_tier(state, task_key(task), plan["tier"])
        covers = risk_purchases(wedding) if plan["covers"] == "all" else plan["covers"]
        for rid in covers:
            if rid in risk_purchases(wedding):
                buy_risk(state, wedding.id, rid)
    while state.week <= SEASON_WEEKS:
        assign_ready_tasks(state)
        advance_week(state)
        answer_everything(state, plan)
    return state


def report(seeds=200):
    print(f"{seeds} seeds per strategy. Profit is a share of the fee; happiness is out of 100.\n")
    header = (f"{'strategy':<9} {'wed':<4} {'profit':>7} {'happy':>6} {'on time':>8} {'quality':>8} "
              f"{'look':>5} {'day':>5} {'failed':>7}  labels")
    print(header)
    for name, plan in STRATEGIES.items():
        runs = [play(seed, plan) for seed in range(1, seeds + 1)]
        for index in range(len(runs[0].weddings)):
            weddings = [r.weddings[index] for r in runs]
            scores = [happiness(w) for w in weddings]
            labels = {}
            for s in scores:
                labels[s["label"]] = labels.get(s["label"], 0) + 1
            label_text = ", ".join(f"{k} {v / seeds:.0%}" for k, v in labels.items())
            print(f"{name:<9} {weddings[0].id:<4} {mean(profit(w)[1] for w in weddings):>7.0%} "
                  f"{mean(s['total'] for s in scores):>6.1f} {mean(s['on_time'] for s in scores):>8.1f} "
                  f"{mean(s['quality'] for s in scores):>8.1f} {mean(s['look'] for s in scores):>5.1f} "
                  f"{mean(s['day'] for s in scores):>5.1f} "
                  f"{sum(w.status == 'failed' for w in weddings) / seeds:>7.0%}  {label_text}")


if __name__ == "__main__":
    report(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
