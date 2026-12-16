"""Risk purchases, day-of risks, and decor and music tiers."""
import pytest

import sim.engine as engine
from sim.engine import (advance_week, answer_fix, buy_risk, due_week, fix_cost, happiness,
                        queue_task, risk_price, risks_offered, set_tier, start_day)
from sim.scenarios import (build_state, RISKS, BACKUP_VENDOR_PRICE, BACKUP_VENDOR_FIX_MULT,
                           RISK_RAMP_PER_WEEK, DECOR_TIERS, ENTERTAINMENT_TIERS, LOOK_POINTS,
                           FIX_COST_MIN, rng_for)


def ready_wedding(seed=1, wedding_index=0, skip=()):
    """A wedding with every task finished on time except `skip`, venue and catering at 3
    stars, decor and music Standard."""
    state = build_state(seed)
    wedding = state.weddings[wedding_index]
    for task in wedding.tasks:
        if task.id in skip:
            continue
        task.done_week, task.effort_left = due_week(task, wedding), 0
        if task.has_options:
            task.stars, task.price = 3, 5_000
        if task.has_tiers:
            task.tier = "Standard"
            task.price = engine.tier_price(task, "Standard")
    return state, wedding


def seed_where(risk_id, wedding_id="A", hits=True):
    """First seed where this risk does (or doesn't) hit the wedding."""
    for seed in range(1, 500):
        roll = rng_for(seed, wedding_id, f"risk:{risk_id}").random()
        if (roll < RISKS[risk_id]["odds"]) == hits:
            return seed
    raise AssertionError("no seed found")


def finish_day(state, wedding, pay=False):
    events = []
    while state.pending_fixes:
        events += answer_fix(state, wedding.id, pay)
    return events


# --- Prices ------------------------------------------------------------------------

def test_price_is_base_until_four_weeks_out_then_ramps_to_double():
    state, wedding = ready_wedding()            # wedding A, week 6
    base = RISKS["rain"]["price"]
    prices = []
    for week in range(1, 7):
        state.week = week
        prices.append(risk_price(state, wedding, "rain"))
    step = base * RISK_RAMP_PER_WEEK
    assert prices == [base, base, base + step, base + 2 * step, base + 3 * step, 2 * base]


def test_postponing_never_lowers_the_price():
    state, wedding = ready_wedding()
    wedding.wedding_week = 7                    # postponed once; planned week stays 6
    state.week = 6
    assert risk_price(state, wedding, "rain") == 2 * RISKS["rain"]["price"]
    state.week = 7
    assert risk_price(state, wedding, "rain") == 2 * RISKS["rain"]["price"]


def test_current_date_switch_makes_postponing_cheaper(monkeypatch):
    monkeypatch.setattr(engine, "RISK_RAMP_FROM_ORIGINAL_DATE", False)
    state, wedding = ready_wedding()
    wedding.wedding_week = 7
    state.week = 6
    assert risk_price(state, wedding, "rain") < 2 * RISKS["rain"]["price"]


# --- Buying ---------------------------------------------------------------------------

def test_buying_charges_the_wedding_once():
    state, wedding = ready_wedding()
    spent = wedding.spent
    paid = buy_risk(state, "A", "rain")
    assert paid == RISKS["rain"]["price"] and wedding.spent == spent + paid
    assert wedding.risks_bought == ["rain"]
    with pytest.raises(ValueError):
        buy_risk(state, "A", "rain")


def test_rain_is_only_for_outdoor_weddings():
    state = build_state()
    a, b = state.weddings
    assert "rain" in risks_offered(a) and "rain" not in risks_offered(b)
    with pytest.raises(ValueError, match="indoors"):
        buy_risk(state, "B", "rain")


def test_backup_vendor_list_can_be_bought():
    state, wedding = ready_wedding()
    assert buy_risk(state, "A", "vendors") == BACKUP_VENDOR_PRICE


def test_cant_buy_for_a_wedding_thats_over_or_an_unknown_risk():
    state, wedding = ready_wedding()
    with pytest.raises(ValueError):
        buy_risk(state, "A", "meteor")
    wedding.status = "held"
    with pytest.raises(ValueError):
        buy_risk(state, "A", "dj")


# --- On the day -------------------------------------------------------------------------

def test_uncovered_risk_pauses_for_a_fix_at_its_hour():
    state, wedding = ready_wedding(seed_where("rain"))
    start_day(state, wedding)
    rain = [p for p in wedding.day.problems if p.risk_id == "rain"]
    assert len(rain) == 1
    assert rain[0].hour == 15 and rain[0].fix_cost == RISKS["rain"]["fix_cost"]
    assert rain[0].fix_chance == RISKS["rain"]["fix_chance"]


def test_unfixed_risk_counts_as_an_unfixed_problem():
    state, wedding = ready_wedding(seed_where("rain"))
    start_day(state, wedding)
    finish_day(state, wedding, pay=False)
    assert happiness(wedding)["day"] == max(0, 20 - 5 * len(wedding.day.problems))


def test_covered_risk_never_fires_but_the_log_says_so():
    state, wedding = ready_wedding(seed_where("rain"))
    buy_risk(state, "A", "rain")
    events = start_day(state, wedding) + finish_day(state, wedding)
    assert not any(p.risk_id == "rain" for p in wedding.day.problems)
    assert any("tent kept everyone dry" in e for e in events)


def test_buying_one_cover_doesnt_change_other_rolls():
    seed = seed_where("rain")
    s1, w1 = ready_wedding(seed)
    s2, w2 = ready_wedding(seed)
    buy_risk(s2, "A", "dj")
    start_day(s1, w1)
    start_day(s2, w2)
    keep = lambda w: [(p.task_id, p.risk_id) for p in w.day.problems if p.risk_id != "dj"]
    assert keep(w1) == keep(w2)


def test_indoor_wedding_never_gets_rain():
    for seed in range(1, 30):
        state, wedding = ready_wedding(seed, wedding_index=1)
        start_day(state, wedding)
        assert not any(p.risk_id == "rain" for p in wedding.day.problems + wedding.day.covered)


def test_backup_vendors_halve_task_fixes_but_not_risk_fixes():
    state, wedding = ready_wedding(seed_where("rain"), skip=("T9",))
    venue = next(t for t in wedding.tasks if t.id == "T3")
    full = fix_cost(venue, wedding)
    buy_risk(state, "A", "vendors")
    assert fix_cost(venue, wedding) == round(full * BACKUP_VENDOR_FIX_MULT)
    photographer = next(t for t in wedding.tasks if t.id == "T9")
    assert fix_cost(photographer, wedding) == round(FIX_COST_MIN * BACKUP_VENDOR_FIX_MULT)
    start_day(state, wedding)
    rain = next(p for p in wedding.day.problems if p.risk_id == "rain")
    assert rain.fix_cost == RISKS["rain"]["fix_cost"]


# --- Decor and music tiers ---------------------------------------------------------------

def one_task_left(task_id, wedding_week=6, week=4):
    """Wedding A with everything done but one task (1 hour of work), queued to Sam."""
    state, wedding = ready_wedding(skip=(task_id,))
    task = next(t for t in wedding.tasks if t.id == task_id)
    task.effort_left = 1
    task.tier = None
    wedding.wedding_week = wedding_week
    state.week = week
    queue_task(state, "Sam", f"A:{task_id}")
    return state, wedding, task


def test_tier_is_charged_when_the_task_finishes():
    state, wedding, task = one_task_left("T7")
    set_tier(state, "A:T7", "Budget")
    set_tier(state, "A:T7", "Premium")          # free to change before it finishes
    spent = wedding.spent
    advance_week(state)
    assert task.price == DECOR_TIERS["Premium"]
    assert wedding.spent == pytest.approx(spent + DECOR_TIERS["Premium"] + 1 / 1.5 * 60)
    with pytest.raises(ValueError):
        set_tier(state, "A:T7", "Budget")       # fixed once finished


def test_no_tier_forces_a_pick_before_the_next_week():
    state, wedding, task = one_task_left("T8")
    events = advance_week(state)
    assert state.pending_tiers == ["A:T8"]
    assert any("No tier picked" in e for e in events)
    with pytest.raises(ValueError, match="tier"):
        advance_week(state)
    spent = wedding.spent
    set_tier(state, "A:T8", "Budget")
    assert wedding.spent == spent + ENTERTAINMENT_TIERS["Budget"]
    assert state.pending_tiers == []


def test_bad_tier_or_task_is_refused():
    state, wedding, task = one_task_left("T7")
    with pytest.raises(ValueError):
        set_tier(state, "A:T7", "Gold")
    with pytest.raises(ValueError):
        set_tier(state, "A:T9", "Budget")


def test_wedding_check_waits_for_a_tier_finished_in_the_wedding_week():
    state, wedding, task = one_task_left("T8", wedding_week=4, week=4)
    events = advance_week(state)
    assert wedding.status == "planned" and state.held_checks == ["A"]
    assert any("goes ahead once you make your picks" in e for e in events)
    events = set_tier(state, "A:T8", "Premium")
    assert wedding.status == "held" and state.held_checks == []
    finish_day(state, wedding)
    assert happiness(wedding)["look"] == LOOK_POINTS["Standard"] + LOOK_POINTS["Premium"]


def test_look_points_follow_tiers():
    state, wedding = ready_wedding()
    for task in wedding.tasks:
        if task.has_tiers:
            task.tier = "Budget"
    assert happiness(wedding)["look"] == 2 * LOOK_POINTS["Budget"]
    next(t for t in wedding.tasks if t.id == "T7").tier = "Premium"
    assert happiness(wedding)["look"] == LOOK_POINTS["Premium"] + LOOK_POINTS["Budget"]
