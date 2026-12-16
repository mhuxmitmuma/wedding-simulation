"""New client inquiries: random offers mid-season that the player accepts or declines."""
import json

import pytest

from sim import scenarios
from sim.game import apply, new_game, view
from sim.engine import capacity_check, season_over
from sim.scenarios import (build_state, min_weeks_needed, INQUIRY_COUNT, INQUIRY_ARRIVE_WEEKS,
                           INQUIRY_GUESTS, SEASON_WEEKS, TASKS, WEDDINGS)


def play_to_offer(state):
    """End weeks (doing no work) until an offer is waiting. Returns the last result."""
    while True:
        result = apply(state, {"type": "end_week"})
        assert result["ok"], result["error"]
        if any(p["type"] == "answer_inquiry" for p in result["view"]["pending"]):
            return result
        for p in result["view"]["pending"]:      # nothing else can come up with no work done
            assert p["type"] == "answer_inquiry"


@pytest.mark.parametrize("seed", range(1, 101))
def test_offers_are_random_but_never_impossible(seed):
    state = build_state(seed)
    need = min_weeks_needed(state.staff)
    weeks = [i.arrive_week for i in state.inquiries]
    assert len(state.inquiries) == INQUIRY_COUNT
    assert len(set(weeks)) == len(weeks) and weeks == sorted(weeks)
    for n, inquiry in enumerate(state.inquiries):
        assert inquiry.id == chr(ord("A") + len(WEDDINGS) + n)
        assert INQUIRY_ARRIVE_WEEKS[0] <= inquiry.arrive_week <= INQUIRY_ARRIVE_WEEKS[1]
        assert inquiry.wedding_week - inquiry.arrive_week + 1 >= need   # enough weeks of work
        assert inquiry.wedding_week <= SEASON_WEEKS
        assert INQUIRY_GUESTS[0] <= inquiry.guests <= INQUIRY_GUESTS[1]
        assert inquiry.status == "upcoming"


def test_offers_follow_the_seed():
    a, b, c = build_state(5), build_state(5), build_state(6)
    assert a.inquiries == b.inquiries
    assert a.inquiries != c.inquiries


def test_min_weeks_counts_the_dependency_chain(monkeypatch):
    # T1 > T3 > T5 > T10 > T11 > T12 at most effort for Sam (60 work hours a week):
    # 20 + 81 + 61 + 12 + 28 + 16 = 218 hours, so 4 weeks when each task starts the moment
    # the last one finishes, and 8 when each waits for the next week (T3 and T5 take 2 each).
    assert min_weeks_needed(build_state().staff) == 4
    monkeypatch.setattr(scenarios, "SAME_WEEK_START", False)
    assert min_weeks_needed(build_state().staff) == 8


def test_offer_blocks_the_week_until_answered():
    state = new_game(1)
    result = play_to_offer(state)
    inquiry = state.inquiries[0]
    assert state.week == inquiry.arrive_week
    arrived = [e for e in result["events"] if e["type"] == "inquiry_arrived"]
    assert arrived and arrived[0]["wedding"] == inquiry.id
    p = result["view"]["pending"][0]
    assert p["wedding_week"] == inquiry.wedding_week and p["fee"] == inquiry.fee
    assert p["capacity"]["verdict"] in ("fits", "tight", "over")
    assert not result["view"]["can_end_week"]
    blocked = apply(state, {"type": "end_week"})
    assert not blocked["ok"] and "Accept or decline" in blocked["error"]
    json.dumps(result["view"])


def test_accepting_adds_a_wedding_with_every_task():
    state = new_game(1)
    play_to_offer(state)
    inquiry = state.inquiries[0]
    result = apply(state, {"type": "answer_inquiry", "wedding": inquiry.id, "accept": True})
    assert result["ok"]
    assert [e["type"] for e in result["events"]] == ["inquiry_accepted"]
    wedding = state.weddings[-1]
    assert wedding.id == inquiry.id and wedding.wedding_week == inquiry.wedding_week
    assert wedding.fee == inquiry.fee and wedding.guests == inquiry.guests
    assert len(wedding.tasks) == len(TASKS)
    card = next(w for w in result["view"]["weddings"] if w["id"] == inquiry.id)
    assert card["tasks"][0]["due_week"] == inquiry.wedding_week - 5
    assert apply(state, {"type": "queue", "staff": "Sam", "task": f"{inquiry.id}:T1"})["ok"]
    assert apply(state, {"type": "end_week"})["ok"]


def test_declining_costs_nothing_and_cannot_be_answered_twice():
    state = new_game(1)
    play_to_offer(state)
    inquiry = state.inquiries[0]
    spent = sum(w.spent for w in state.weddings)
    result = apply(state, {"type": "answer_inquiry", "wedding": inquiry.id, "accept": False})
    assert result["ok"] and inquiry.status == "declined"
    assert len(state.weddings) == len(WEDDINGS)
    assert sum(w.spent for w in state.weddings) == spent
    again = apply(state, {"type": "answer_inquiry", "wedding": inquiry.id, "accept": True})
    assert not again["ok"] and "no offer waiting" in again["error"]
    assert {"wedding": inquiry.id, "status": "declined"}.items() <= result["view"]["offers"][0].items()


def test_bad_answers_change_nothing():
    state = new_game(1)
    play_to_offer(state)
    assert not apply(state, {"type": "answer_inquiry", "wedding": "Z", "accept": True})["ok"]
    assert not apply(state, {"type": "answer_inquiry", "wedding": "C", "accept": "yes"})["ok"]
    assert state.inquiries[0].status == "offered"


def test_capacity_check_counts_work_due_by_each_week():
    state = build_state(1)
    inquiry = state.inquiries[0]
    state.week = inquiry.arrive_week
    check = capacity_check(state, inquiry)
    busiest = check["busiest"]
    assert inquiry.arrive_week <= busiest["week"] <= inquiry.wedding_week
    assert busiest["capacity"] == check["team_per_week"] * (busiest["week"] - state.week + 1)
    assert busiest["share"] == pytest.approx((busiest["current"] + busiest["added"])
                                             / busiest["capacity"], abs=0.01)
    assert busiest["share"] > busiest["share_without"]
    # with A and B already done, the same offer has more room
    for wedding in state.weddings:
        for task in wedding.tasks:
            task.effort_left = 0
            task.done_week = 1
    assert capacity_check(state, inquiry)["busiest"]["share"] < busiest["share"]


def run_season(seed, accept):
    """Queue each ready task to whoever has least queued, answer everything, return state."""
    from sim.playtest import assign_ready_tasks
    state = new_game(seed)
    while not view(state)["season_over"]:
        assign_ready_tasks(state)
        result = apply(state, {"type": "end_week"})
        assert result["ok"], result["error"]
        while result["view"]["pending"]:
            p = result["view"]["pending"][0]
            cmd = {"choose_option": dict(type="choose_option", task=p.get("task"), option=1),
                   "set_tier": dict(type="set_tier", task=p.get("task"), tier="Budget"),
                   "decide_wedding": dict(type="decide_wedding", wedding=p["wedding"],
                                          choice="go_ahead"),
                   "answer_fix": dict(type="answer_fix", wedding=p["wedding"], pay=False),
                   "answer_inquiry": dict(type="answer_inquiry", wedding=p["wedding"],
                                          accept=accept)}[p["type"]]
            result = apply(state, cmd)
            assert result["ok"], result["error"]
    return state


def test_season_ends_after_the_last_wedding_when_offers_are_declined():
    state = run_season(1, accept=False)
    last = max(w.wedding_week for w in state.weddings)
    assert state.week == last + 1 < SEASON_WEEKS
    assert season_over(state) and view(state)["weeks_played"] == last
    assert not apply(state, {"type": "end_week"})["ok"]


def test_season_runs_until_accepted_weddings_are_done():
    state = run_season(1, accept=True)
    assert len(state.weddings) == len(WEDDINGS) + INQUIRY_COUNT
    assert all(w.status != "planned" for w in state.weddings)
    assert state.week == max(w.wedding_week for w in state.weddings) + 1
