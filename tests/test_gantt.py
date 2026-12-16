"""Gantt tab data: work history, forecast, critical path and the planned window."""
import copy

from sim import engine
from sim.game import apply, new_game as _new_game, view

from sim.engine import find_task


def new_game(seed=1):
    """These tests play the two fixed weddings only; client offers have their own tests."""
    return _new_game(seed, inquiries=False)


def queued_game(seed=1):
    state = new_game(seed)
    for i, task in enumerate(state.weddings[0].tasks):
        assert apply(state, {"type": "queue", "staff": "Sam" if i % 2 == 0 else "Pat",
                             "task": f"A:{task.id}"})["ok"]
    for task in state.weddings[1].tasks:
        assert apply(state, {"type": "queue", "staff": "Jo", "task": f"B:{task.id}"})["ok"]
    return state


def row(v, key):
    wid = key.split(":")[0]
    wedding = next(w for w in v["gantt"]["weddings"] if w["id"] == wid)
    return next(r for r in wedding["rows"] if r["key"] == key)


def test_work_is_logged_per_week_and_person():
    state = queued_game()
    apply(state, {"type": "end_week"})
    _, t1 = find_task(state, "A:T1")
    assert set(t1.work) == {1} and set(t1.work[1]) == {"Sam"}
    assert t1.work[1]["Sam"] > 0
    r = row(view(state), "A:T1")
    assert r["actual"][0]["week"] == 1 and r["actual"][0]["staff"][0]["name"] == "Sam"
    assert r["forecast"] == [] and r["done_week"] == 1


def test_forecast_never_changes_the_game():
    state = queued_game()
    before = copy.deepcopy(state)
    engine.forecast(state)
    assert state == before


def test_forecast_matches_what_actually_happens():
    """With nothing changed, the forecast finish is the week the task really finishes."""
    state = queued_game(seed=3)
    predicted = {r["key"]: r["forecast_finish"]
                 for w in view(state)["gantt"]["weddings"] for r in w["rows"]}
    for _ in range(4):
        result = apply(state, {"type": "end_week"})
        while result["view"]["pending"]:
            p = result["view"]["pending"][0]
            cmd = {"choose_option": {"type": "choose_option", "task": p.get("task"), "option": 1},
                   "set_tier": {"type": "set_tier", "task": p.get("task"), "tier": "Budget"}}[p["type"]]
            result = apply(state, cmd)
    for w in state.weddings:
        for t in w.tasks:
            if t.done_week is not None:
                assert predicted[f"{w.id}:{t.id}"] == t.done_week


def test_unqueued_tasks_have_no_forecast():
    state = new_game()
    r = row(view(state), "A:T1")
    assert r["forecast"] == [] and r["forecast_finish"] is None and not r["forecast_late"]


def test_critical_path_and_slack():
    state = new_game()
    a = state.weddings[0]
    path = engine.critical_path(state, a)
    assert path["T3"]["critical"]              # venue search: due in week 2, after the brief
    assert path["T5"]["critical"]              # catering waits on the venue and is due week 3
    assert path["T4"]["slack"] > 0              # officiant has spare weeks
    assert not path["T4"]["critical"]
    # Speed counts: the venue search done by Sam (1.5) needs fewer weeks than unassigned (1.0)
    _, t3 = find_task(state, "A:T3")
    t3.effort_left = 50
    slow = engine.critical_path(state, a)["T3"]["weeks_left"]
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T3"})
    assert engine.critical_path(state, a)["T3"]["weeks_left"] < slow


def test_finished_tasks_leave_the_critical_path():
    state = queued_game()
    apply(state, {"type": "end_week"})
    path = engine.critical_path(state, state.weddings[0])
    assert "T1" not in path
    assert row(view(state), "A:T1")["critical"] is False


def test_target_window():
    state = new_game()
    a = state.weddings[0]               # wedding week 6
    tasks = {t.id: t for t in a.tasks}
    assert engine.target_window(tasks["T1"], a) == (1, 1)
    assert engine.target_window(tasks["T4"], a) == (2, 4)   # after T1 (due 1), due 4
    assert engine.target_window(tasks["T12"], a) == (6, 6)


def test_gantt_view_shape():
    g = view(new_game())["gantt"]
    assert g["weeks"] == 12 and g["now"] == 1
    assert [s["initial"] for s in g["staff"]] == ["S", "P", "J"]
    assert [w["id"] for w in g["weddings"]] == ["A", "B"]
    assert len(g["weddings"][0]["rows"]) == 12
