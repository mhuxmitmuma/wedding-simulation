"""The interface layer: commands in, plain-data view and typed events out."""
import json

import pytest

from sim import engine
from sim.game import apply, view, COMMANDS, new_game as _new_game
from sim.cli import parse


def new_game(seed=1):
    """These tests play the two fixed weddings only; client offers have their own tests."""
    return _new_game(seed, inquiries=False)


def queue_everything(state):
    """Sam and Pat take wedding A, Jo takes wedding B, in task order."""
    for i, task in enumerate(state.weddings[0].tasks):
        assert apply(state, {"type": "queue", "staff": "Sam" if i % 2 == 0 else "Pat",
                             "task": f"A:{task.id}"})["ok"]
    for task in state.weddings[1].tasks:
        assert apply(state, {"type": "queue", "staff": "Jo", "task": f"B:{task.id}"})["ok"]


def answer(state, result, pay=True):
    """Answer every pending decision: nicer option, Standard tier, go ahead, pay (or not) to fix."""
    events = []
    while result["view"]["pending"]:
        p = result["view"]["pending"][0]
        cmd = {"choose_option": {"type": "choose_option", "task": p.get("task"), "option": 2},
               "decide_wedding": {"type": "decide_wedding", "wedding": p["wedding"],
                                  "choice": "go_ahead"},
               "answer_fix": {"type": "answer_fix", "wedding": p["wedding"], "pay": pay},
               "set_tier": {"type": "set_tier", "task": p.get("task"), "tier": "Standard"}}[p["type"]]
        result = apply(state, cmd)
        assert result["ok"], result["error"]
        events += result["events"]
    return result, events


def play_season(seed=1, pay=True):
    state = new_game(seed)
    queue_everything(state)
    events = []
    while not view(state)["season_over"]:
        result = apply(state, {"type": "end_week"})
        assert result["ok"], result["error"]
        events += result["events"]
        _, more = answer(state, result, pay)
        events += more
    return state, events


# --- Commands ------------------------------------------------------------------

def test_queue_command_changes_state_and_view():
    state = new_game()
    result = apply(state, {"type": "queue", "staff": "Sam", "task": "a:t1"})
    assert result["ok"] and result["error"] is None
    assert state.queues["Sam"] == ["A:T1"]
    assert result["view"]["staff"][0]["queue"] == ["A:T1"]


@pytest.mark.parametrize("command, error", [
    ({"type": "dance"}, "Unknown command 'dance'."),
    ({}, "Unknown command None."),
    ({"type": "queue", "staff": "Sam"}, "queue needs task."),
    ({"type": "queue", "staff": "Bob", "task": "A:T1"}, "No staff member called Bob."),
    ({"type": "queue", "staff": "Sam", "task": "A:T99"}, "No task called A:T99."),
    ({"type": "overtime", "staff": "Sam", "on": "yes"}, "'on' must be true or false."),
    ({"type": "choose_option", "task": "A:T3", "option": 3}, "Pick option 1 or 2."),
    ({"type": "decide_wedding", "wedding": "A", "choice": "maybe"}, "Choice must be postpone or go_ahead."),
    ({"type": "answer_fix", "wedding": "A", "pay": True}, "Wedding A has no fix prompt waiting."),
])
def test_bad_commands_give_an_error_and_change_nothing(command, error):
    state = new_game()
    before = json.dumps(view(state))
    result = apply(state, command)
    assert not result["ok"]
    assert result["error"] == error
    assert result["events"] == []
    assert json.dumps(view(state)) == before


def test_failed_command_rolls_back_partial_changes():
    state = new_game()
    engine.find_task(state, "A:T3")[1].effort_left = 30   # brief and venue fit in Sam's week
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T3"})
    apply(state, {"type": "end_week"})       # brief, then the venue search the same week: options wait
    assert state.pending_choices
    result = apply(state, {"type": "end_week"})
    assert not result["ok"] and "Pick an option" in result["error"]
    assert state.week == 2


def test_move_reorders_a_queue():
    state = new_game()
    for key in ("A:T1", "A:T2", "A:T3"):
        apply(state, {"type": "queue", "staff": "Sam", "task": key})
    assert apply(state, {"type": "move", "staff": "Sam", "task": "A:T3", "position": 0})["ok"]
    assert state.queues["Sam"] == ["A:T3", "A:T1", "A:T2"]
    bad = apply(state, {"type": "move", "staff": "Sam", "task": "A:T3", "position": 5})
    assert bad["error"] == "Pick a spot from 1 to 3."


def test_every_command_has_help_and_fields():
    for kind, (fields, help_text, handler) in COMMANDS.items():
        assert help_text and callable(handler)


# --- Events --------------------------------------------------------------------

def test_a_season_plays_through_commands_alone():
    state, events = play_season()
    kinds = {e["type"] for e in events}
    assert {"task_done", "options_ready", "option_booked", "day_started",
            "day_over", "week_ended"} <= kinds
    assert all(w.status == "held" for w in state.weddings)
    assert state.log == events


def test_every_event_has_week_type_and_text():
    _, events = play_season()
    for e in events:
        assert isinstance(e["week"], int) and e["type"] and e["text"]


def test_answers_count_toward_the_week_just_played():
    state = new_game()
    engine.find_task(state, "A:T3")[1].effort_left = 30   # brief and venue fit in Sam's week
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T3"})
    apply(state, {"type": "end_week"})       # the venue search finishes in week 1, after the brief
    result = apply(state, {"type": "choose_option", "task": "A:T3", "option": 1})
    assert result["events"][0]["type"] == "option_booked"
    assert result["events"][0]["week"] == 1
    assert [e["type"] for e in result["view"]["last_week"]][-1] == "option_booked"


def test_day_events_list_every_problem_then_each_decision_and_its_answer():
    _, events = play_season()
    day_a = [e for e in events if e.get("wedding") == "A" and e["type"] in
             ("day_started", "day_problem", "problem", "fix_result", "day_over")]
    assert day_a[0]["type"] == "day_started" and day_a[-1]["type"] == "day_over"
    listed = [e for e in day_a if e["type"] == "day_problem"]
    assert [e["hour"] for e in listed] == sorted(e["hour"] for e in listed)
    assert all(e["cause"] for e in listed)          # every problem names its planning cause
    prompts = [i for i, e in enumerate(day_a) if e["type"] == "problem"]
    assert len(prompts) == sum(e["decision"] for e in listed)
    for i in prompts:                        # each decision's answer comes right after it
        assert day_a[i + 1]["type"] == "fix_result"


def test_failed_wedding_event():
    state = new_game()
    for _ in range(6):
        result = apply(state, {"type": "end_week"})
    failed = [e for e in result["events"] if e["type"] == "wedding_failed"]
    assert failed and failed[0]["wedding"] == "A"
    assert "T1" in failed[0]["missing"]


# --- View ----------------------------------------------------------------------

def test_view_is_plain_json():
    state, _ = play_season()
    json.dumps(view(new_game()))
    json.dumps(view(state))


def test_view_pending_lists_the_decision():
    state = new_game()
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T3"})
    apply(state, {"type": "end_week"})
    v = apply(state, {"type": "end_week"})["view"]
    assert not v["can_end_week"]
    p = v["pending"][0]
    assert p["type"] == "choose_option" and p["task"] == "A:T3"
    assert [o["number"] for o in p["options"]] == [1, 2]


def test_view_task_statuses():
    state = new_game()
    tasks = {t["key"]: t for t in view(state)["weddings"][0]["tasks"]}
    assert tasks["A:T1"]["status"] == "risk"        # due this week
    assert tasks["A:T3"]["status"] == "wait"
    state.week = 3
    tasks = {t["key"]: t for t in view(state)["weddings"][0]["tasks"]}
    assert tasks["A:T1"]["status"] == "late"
    assert tasks["A:T2"]["status"] == "late"        # past due beats waiting
    assert tasks["A:T2"]["waiting_on"] == ["T1"]


def test_view_totals_and_happiness_after_a_season():
    state, _ = play_season()
    v = view(state)
    assert v["season_over"] and v["totals"]["weddings_held"] == 2
    for w in v["weddings"]:
        assert w["happiness"]["total"] == sum(w["happiness"][k] for k in
                                              ("on_time", "quality", "look", "day", "postponed"))
        assert w["day"]["done"] and w["day"]["decisions_left"] == 0


# --- Terminal parsing ------------------------------------------------------------

@pytest.mark.parametrize("line, command", [
    ("queue Sam A:T1", {"type": "queue", "staff": "Sam", "task": "A:T1"}),
    ("move Sam A:T1 2", {"type": "move", "staff": "Sam", "task": "A:T1", "position": 1}),
    ("overtime Pat on", {"type": "overtime", "staff": "Pat", "on": True}),
    ("search A:T3 off", {"type": "search", "task": "A:T3", "on": False}),
    ("next", {"type": "end_week"}),
    ("quit", "quit"),
    ("dance", None),
])
def test_cli_parses_lines_into_commands(line, command):
    assert parse(line) == command


# --- Risks and tiers through commands --------------------------------------------------

def test_buy_risk_and_set_tier_commands():
    state = new_game()
    result = apply(state, {"type": "buy_risk", "wedding": "a", "risk": "Rain"})
    assert result["ok"] and [e["type"] for e in result["events"]] == ["risk_bought"]
    rain = next(r for r in result["view"]["weddings"][0]["risks"] if r["risk"] == "rain")
    assert rain["bought"]
    assert not apply(state, {"type": "buy_risk", "wedding": "B", "risk": "rain"})["ok"]
    result = apply(state, {"type": "set_tier", "task": "A:T7", "tier": "premium"})
    assert result["ok"]
    decor = next(t for t in result["view"]["weddings"][0]["tasks"] if t["id"] == "T7")
    assert decor["tier"] == "Premium" and [t["tier"] for t in decor["tiers"]] == [
        "Budget", "Standard", "Premium"]


def test_tier_prompt_shows_in_pending_and_set_tier_answers_it():
    state, events = play_season()
    assert any(e["type"] == "tier_needed" for e in events)
    assert any(e["type"] == "tier_booked" for e in events)
    assert all(t.tier == "Standard" for w in state.weddings for t in w.tasks
               if t.has_tiers and t.done_week is not None)


def test_risk_problems_and_covers_have_readable_text():
    for seed in range(1, 40):
        state, events = play_season(seed)
        texts = [e["text"] for e in events if e["type"] == "problem"]
        assert not any("None" in t for t in texts)
    state = new_game(3)
    for rid in ("rain", "dj", "officiant"):
        apply(state, {"type": "buy_risk", "wedding": "A", "risk": rid})
    queue_everything(state)
    json.dumps(view(state))


def test_season_totals_count_only_fees_earned():
    """A failed wedding pays no fee, so the season's earned fees and profit share leave it out."""
    state = new_game()
    for _ in range(6):                 # nobody works: wedding A fails in week 6
        result = apply(state, {"type": "end_week"})
    t = result["view"]["totals"]
    a = next(w for w in result["view"]["weddings"] if w["id"] == "A")
    assert a["status"] == "failed" and a["fee_earned"] == 0
    assert t["fees"] == sum(w.fee for w in state.weddings)
    assert t["fees_earned"] == sum(w["fee_earned"] for w in result["view"]["weddings"])
    assert t["fees_earned"] == t["fees"] - a["fee"]
    assert t["profit_share"] == pytest.approx(t["profit"] / t["fees_earned"])


def test_view_quotes_the_tuning_numbers_its_labels_use():
    from sim import scenarios
    rules = view(new_game())["rules"]
    assert rules["rush_time_cut"] == scenarios.RUSH_TIME_CUT
    assert rules["rush_pay_mult"] == scenarios.RUSH_PAY_MULT
    assert rules["tasks_per_wedding"] == len(scenarios.TASKS)
    assert rules["late_points_share"] == scenarios.LATE_POINTS_SHARE
    assert rules["base_hours"] == scenarios.BASE_HOURS


def test_task_view_shows_what_searching_longer_has_gained():
    from sim.scenarios import SEARCH_BONUS_MAX, SEARCH_BONUS_PER_HOUR
    state = new_game()
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    apply(state, {"type": "queue", "staff": "Sam", "task": "A:T3"})
    apply(state, {"type": "search", "task": "A:T3", "on": True})
    t3 = next(t for t in apply(state, {"type": "end_week"})["view"]["weddings"][0]["tasks"]
              if t["id"] == "T3")
    assert t3["keep_searching"] and t3["search_star_cap"] == SEARCH_BONUS_MAX
    assert t3["search_stars"] == pytest.approx(min(SEARCH_BONUS_MAX, t3["extra_search"] * SEARCH_BONUS_PER_HOUR))
