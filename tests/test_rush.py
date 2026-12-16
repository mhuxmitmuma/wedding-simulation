"""Rushing a task: halve its hours left, paying double the assigned person's rate for the hours saved."""
from sim.game import apply, new_game as _new_game

from sim.engine import find_task
from sim.scenarios import RUSH_TIME_CUT, RUSH_PAY_MULT
from sim.cli import parse


def new_game(seed=1):
    """These tests play the two fixed weddings only; client offers have their own tests."""
    return _new_game(seed, inquiries=False)


def row(result, key):
    wid = key.split(":")[0]
    w = next(w for w in result["view"]["weddings"] if w["id"] == wid)
    return next(t for t in w["tasks"] if t["key"] == key)


def test_rush_halves_hours_and_charges_double_rate():
    state = new_game(1)
    apply(state, {"type": "queue", "staff": "Pat", "task": "A:T1"})
    wedding, task = find_task(state, "A:T1")
    left, spent = task.effort_left, wedding.spent
    pat = state.staff["Pat"]
    expected = round(left * RUSH_TIME_CUT / pat.skills["planning"] * pat.hourly_rate * RUSH_PAY_MULT)
    quote = row(apply(state, {"type": "move", "staff": "Pat", "task": "A:T1", "position": 0}), "A:T1")["rush"]
    assert quote == dict(available=True, reason=None, hours_cut=round(left * RUSH_TIME_CUT, 2), cost=expected)
    result = apply(state, {"type": "rush", "task": "A:T1"})
    assert result["ok"], result["error"]
    assert task.effort_left == left * (1 - RUSH_TIME_CUT)
    assert wedding.spent == spent + expected
    [event] = [e for e in result["events"] if e["type"] == "task_rushed"]
    assert event["cost"] == expected and event["task"] == "A:T1"
    t = row(result, "A:T1")
    assert t["rushed"] and t["rush_spent"] == expected and not t["rush"]["available"]


def test_rush_once_only():
    state = new_game(1)
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    assert apply(state, {"type": "rush", "task": "A:T1"})["ok"]
    result = apply(state, {"type": "rush", "task": "A:T1"})
    assert not result["ok"] and "already been rushed" in result["error"]


def test_rush_needs_someone_assigned():
    state = new_game(1)
    spent = state.weddings[0].spent
    result = apply(state, {"type": "rush", "task": "A:T1"})
    assert not result["ok"] and "Queue A:T1" in result["error"]
    assert state.weddings[0].spent == spent
    assert row(result, "A:T1")["rush"]["available"] is False


def test_rush_refused_on_done_task():
    state = new_game(1)
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    apply(state, {"type": "end_week"})
    _, task = find_task(state, "A:T1")
    assert task.done_week == 1
    result = apply(state, {"type": "rush", "task": "A:T1"})
    assert not result["ok"] and "already done" in result["error"]


def test_rushed_task_finishes_sooner():
    def weeks_to_finish(rush):
        state = new_game(6)              # seed 6: the venue search needs 60 hours, so Jo takes 2 weeks
        apply(state, {"type": "queue", "staff": "Jo", "task": "A:T1"})
        apply(state, {"type": "queue", "staff": "Jo", "task": "A:T3"})
        apply(state, {"type": "end_week"})
        if rush:
            assert apply(state, {"type": "rush", "task": "A:T3"})["ok"]
        while find_task(state, "A:T3")[1].done_week is None:
            r = apply(state, {"type": "end_week"})
            for p in r["view"]["pending"]:
                apply(state, {"type": "choose_option", "task": p["task"], "option": 1})
        return find_task(state, "A:T3")[1].done_week
    assert weeks_to_finish(True) < weeks_to_finish(False)


def test_cli_parses_rush():
    assert parse("rush A:T3") == {"type": "rush", "task": "A:T3"}
