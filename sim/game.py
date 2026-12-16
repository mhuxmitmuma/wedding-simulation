"""The one doorway into the game for any interface (web page or terminal).

    state = new_game()
    result = apply(state, {"type": "queue", "staff": "Sam", "task": "A:T1"})
    result -> {"ok": True, "error": None, "events": [...], "view": {...}}

Every player action is one command: a small dict with a "type" and its fields (see
COMMANDS). A bad command changes nothing and comes back with ok False and a plain error.
The view is plain data (dicts, lists, numbers, strings) that a screen can show as is: the
interface never redoes game math. Events say what just happened, each with a type for the
interface to react to and the sentence the terminal prints. The rules themselves stay in
engine.py; this file only routes commands, builds the view and words the events.
"""
import copy

from sim import engine
from sim.engine import (due_week, find_task, happiness, happiness_max, is_late, is_ready,
                        profit, task_key, unfinished, postpone_cost, can_postpone,
                        describe_problem, problem_title, cause_text, risk_price, risk_purchases,
                        day_readiness, SEARCH_CAP_HOURS, capacity_check, season_over,
                        offered_inquiries)
from sim.scenarios import (build_state, SEASON_WEEKS, TASK_NAMES, MAX_TRAININGS, TASKS,
                           MAX_POSTPONEMENTS, POSTPONE_HAPPINESS, SEGMENTS, AT_RISK_WEEKS,
                           RISKS, BACKUP_VENDORS, BACKUP_VENDOR_FIX_MULT, TIER_PRICES, LOOK_POINTS,
                           FIXED_PROBLEM_PENALTY, UNFIXED_PROBLEM_PENALTY, STAFF_HANDLED_PENALTY,
                           RUSH_TIME_CUT, RUSH_PAY_MULT, RUSHES_PER_TASK, REQUIRED_ON_TIME_POINTS,
                           OPTIONAL_ON_TIME_POINTS, LATE_POINTS_SHARE, BASE_HOURS,
                           RISK_RAMP_START_WEEKS, QUALITY_POINTS_PER_STAR, SEARCH_BONUS_MAX)

# Tuning numbers the screens quote in their labels, so the words follow scenarios.py.
RULES = dict(
    rush_time_cut=RUSH_TIME_CUT, rush_pay_mult=RUSH_PAY_MULT, rushes_per_task=RUSHES_PER_TASK,
    required_points=REQUIRED_ON_TIME_POINTS, optional_points=OPTIONAL_ON_TIME_POINTS,
    late_points_share=LATE_POINTS_SHARE, quality_points_per_star=QUALITY_POINTS_PER_STAR,
    tasks_per_wedding=len(TASKS), base_hours=BASE_HOURS, risk_ramp_weeks=RISK_RAMP_START_WEEKS,
    fixed_penalty=FIXED_PROBLEM_PENALTY, unfixed_penalty=UNFIXED_PROBLEM_PENALTY,
    staff_penalty=STAFF_HANDLED_PENALTY, vendor_fix_mult=BACKUP_VENDOR_FIX_MULT,
)


def new_game(seed=1, inquiries=True):
    return build_state(seed, inquiries=inquiries)


# --- Commands --------------------------------------------------------------------------

def _staff(state, cmd):
    name = cmd["staff"]
    if name not in state.staff:
        raise ValueError(f"No staff member called {name}.")
    return name


def _task(cmd):
    return str(cmd["task"]).upper()


def _on(cmd):
    if not isinstance(cmd["on"], bool):
        raise ValueError("'on' must be true or false.")
    return cmd["on"]


def _choose(state, cmd):
    if cmd["option"] not in (1, 2):
        raise ValueError("Pick option 1 or 2.")
    engine.choose_option(state, _task(cmd), cmd["option"] - 1)
    engine.run_held_checks(state)


def _decide(state, cmd):
    if cmd["choice"] not in ("postpone", "go_ahead"):
        raise ValueError("Choice must be postpone or go_ahead.")
    engine.decide_wedding(state, str(cmd["wedding"]).upper(), postpone=cmd["choice"] == "postpone")


def _fix(state, cmd):
    if not isinstance(cmd["pay"], bool):
        raise ValueError("'pay' must be true or false.")
    engine.answer_fix(state, str(cmd["wedding"]).upper(), pay=cmd["pay"])


def _buy(state, cmd):
    engine.buy_risk(state, str(cmd["wedding"]).upper(), str(cmd["risk"]).lower())


def _tier(state, cmd):
    engine.set_tier(state, _task(cmd), str(cmd["tier"]).capitalize())


def _inquiry(state, cmd):
    if not isinstance(cmd["accept"], bool):
        raise ValueError("'accept' must be true or false.")
    engine.answer_inquiry(state, str(cmd["wedding"]).upper(), accept=cmd["accept"])


def _end_week(state, cmd):
    if season_over(state):
        raise ValueError("The season is over.")
    engine.advance_week(state)


# type: (fields it needs, what it does, handler)
COMMANDS = {
    "queue":    (("staff", "task"), "Add a task to the end of someone's queue.",
                 lambda s, c: engine.queue_task(s, _staff(s, c), _task(c))),
    "unqueue":  (("staff", "task"), "Take a task out of someone's queue.",
                 lambda s, c: engine.unqueue_task(s, _staff(s, c), _task(c))),
    "move":     (("staff", "task", "position"), "Move a queued task to a new spot (0 = first).",
                 lambda s, c: engine.move_task(s, _staff(s, c), _task(c), c["position"])),
    "overtime": (("staff", "on"), "Switch overtime on or off for this week.",
                 lambda s, c: engine.set_overtime(s, _staff(s, c), _on(c))),
    "train":    (("staff",), "Send someone to training this week.",
                 lambda s, c: engine.start_training(s, _staff(s, c))),
    "untrain":  (("staff",), "Cancel this week's training.",
                 lambda s, c: engine.cancel_training(s, _staff(s, c))),
    "search":   (("task", "on"), "Venue or catering: keep searching past the effort.",
                 lambda s, c: engine.set_keep_searching(s, _task(c), _on(c))),
    "rush":     (("task",), "Rush a queued task: halve its hours left, paying double the assigned "
                 "person's rate for the hours saved.",
                 lambda s, c: engine.rush_task(s, _task(c))),
    "buy_risk": (("wedding", "risk"), "Buy a backup plan: rain, dj, officiant or vendors (backup vendor list).",
                 _buy),
    "set_tier": (("task", "tier"), "Decor or music: Budget, Standard or Premium. Also answers a "
                 "tier prompt.", _tier),
    "choose_option": (("task", "option"), "Book option 1 (cheaper) or 2 (nicer).", _choose),
    "decide_wedding": (("wedding", "choice"), "Answer postpone or go ahead: postpone or go_ahead.",
                       _decide),
    "answer_fix": (("wedding", "pay"), "Answer the fix prompt: pay true or false.", _fix),
    "answer_inquiry": (("wedding", "accept"), "Answer a new client's offer: accept true or false.",
                       _inquiry),
    "end_week": ((), "Play the week.", _end_week),
}
# Commands that answer a pending decision (set_tier too, but only when its task waits on a tier)
ANSWERS = ("choose_option", "decide_wedding", "answer_fix", "answer_inquiry")


def apply(state, command):
    """Run one command. Returns ok, error, events and the new view. On an error the
    state is exactly as it was."""
    try:
        kind = command.get("type")
        if kind not in COMMANDS:
            raise ValueError(f"Unknown command {kind!r}.")
        fields, _help, handler = COMMANDS[kind]
        missing = [f for f in fields if f not in command]
        if missing:
            raise ValueError(f"{kind} needs {', '.join(missing)}.")
    except (ValueError, AttributeError) as err:
        return dict(ok=False, error=str(err), events=[], view=view(state))
    before = copy.deepcopy(state)
    try:
        handler(state, command)
    except (ValueError, TypeError) as err:
        state.__dict__.update(before.__dict__)
        return dict(ok=False, error=str(err), events=[], view=view(state))
    # Picks, postpone answers and fixes answer what the week just played turned up
    answering = kind in ANSWERS or (kind == "set_tier" and _task(command) in before.pending_tiers)
    week = before.week - 1 if answering and before.week > 1 else before.week
    events = diff_events(before, state, week)
    state.log.extend(events)
    return dict(ok=True, error=None, events=events, view=view(state))


# --- Events ----------------------------------------------------------------------------

def _event(week, kind, text, **data):
    return dict(week=week, type=kind, text=text, **data)


def _task_name(task_id):
    return TASK_NAMES.get(task_id, "") if task_id else ""


def diff_events(before, after, week):
    """Work out what happened by comparing the state before and after a command, in the
    order it happened: the week's work, training, then each wedding's check and day.
    Every event is tagged with the week it belongs to."""
    events = []
    old_tasks = {task_key(t): t for w in before.weddings for t in w.tasks}
    old_inquiries = {i.id: i.status for i in before.inquiries}
    for inquiry in after.inquiries:
        was = old_inquiries.get(inquiry.id)
        if inquiry.status == was:
            continue
        place = "outdoor" if inquiry.outdoor else "indoor"
        if inquiry.status == "offered":
            events.append(_event(week, "inquiry_arrived",
                                 f"New client inquiry: wedding {inquiry.id} in week "
                                 f"{inquiry.wedding_week}, {inquiry.guests} guests, {place}, "
                                 f"fee ${inquiry.fee:,.0f}. Accept or decline?",
                                 wedding=inquiry.id))
        elif inquiry.status == "accepted":
            events.append(_event(week, "inquiry_accepted",
                                 f"Accepted wedding {inquiry.id} for week {inquiry.wedding_week}.",
                                 wedding=inquiry.id))
        elif inquiry.status == "declined":
            events.append(_event(week, "inquiry_declined", f"Declined wedding {inquiry.id}.",
                                 wedding=inquiry.id))
    for wedding in after.weddings:
        for task in wedding.tasks:
            key = task_key(task)
            old = old_tasks.get(key)
            if old is None:                  # a wedding just accepted: nothing has happened yet
                continue
            if old.done_week is None and task.done_week is not None:
                late = is_late(task, wedding)
                events.append(_event(week, "task_done",
                                     f"{wedding.id}: {task.id} {_task_name(task.id)} finished"
                                     + (" (late)" if late else ""),
                                     wedding=wedding.id, task=key, late=late))
            if key in after.pending_choices and key not in before.pending_choices:
                events.append(_event(week, "options_ready",
                                     f"{key} {_task_name(task.id)} has two options: "
                                     f"{engine.format_options(task)}",
                                     wedding=wedding.id, task=key))
            if key in after.pending_tiers and key not in before.pending_tiers:
                events.append(_event(week, "tier_needed",
                                     f"{key} {_task_name(task.id)} finished with no tier picked.",
                                     wedding=wedding.id, task=key))
            if task.has_tiers and old.price is None and task.price is not None:
                events.append(_event(week, "tier_booked",
                                     f"{key} {_task_name(task.id)}: {task.tier} for ${task.price:,.0f}.",
                                     wedding=wedding.id, task=key, tier=task.tier,
                                     price=task.price))
            if task.rushes > old.rushes:
                cost = task.rush_spent - old.rush_spent
                cut = old.effort_left - task.effort_left
                events.append(_event(week, "task_rushed",
                                     f"{key} {_task_name(task.id)} rushed: {cut:g}h of work cut "
                                     f"for ${cost:,.0f}.",
                                     wedding=wedding.id, task=key, hours_cut=round(cut, 2),
                                     cost=cost))
            if old.stars is None and task.stars is not None:
                events.append(_event(week, "option_booked",
                                     f"Booked {task.stars} stars for ${task.price:,.0f}.",
                                     wedding=wedding.id, task=key, stars=task.stars,
                                     price=task.price))
    for name, staff in after.staff.items():
        if staff.trainings > before.staff[name].trainings:
            events.append(_event(week, "training_done",
                                 f"{name} finished training: speed {max(staff.skills.values()):g}, "
                                 f"${staff.hourly_rate:g}/h ({staff.trainings}/{MAX_TRAININGS})",
                                 staff=name))
    old_weddings = {w.id: w for w in before.weddings}
    for wedding in after.weddings:
        if wedding.id not in old_weddings:
            continue
        events.extend(_wedding_events(week, old_weddings[wedding.id], wedding, before, after))
    if after.week != before.week:
        events.append(_event(week, "week_ended", f"Week {week} is over.",
                             next_week=after.week, season_over=season_over(after)))
    return events


def _wedding_events(week, old, wedding, before, after):
    events = []
    wid = wedding.id
    for rid in wedding.risks_bought:
        if rid not in old.risks_bought:
            name = "backup vendor list" if rid == BACKUP_VENDORS else RISKS[rid]["cover"].lower()
            events.append(_event(week, "risk_bought", f"Wedding {wid}: bought the {name}.",
                                 wedding=wid, risk=rid))
    if wid in after.held_checks and wid not in before.held_checks:
        events.append(_event(week, "wedding_held",
                             f"Wedding {wid} is this week: it goes ahead once you make your picks.",
                             wedding=wid))
    if wedding.postponements > old.postponements:
        events.append(_event(week, "wedding_postponed",
                             f"Wedding {wid} moved to week {wedding.wedding_week}.",
                             wedding=wid, to_week=wedding.wedding_week))
    if old.status == "planned" and wedding.status == "failed":
        missing = [t.id for t in wedding.tasks if t.required and t.done_week is None]
        events.append(_event(week, "wedding_failed",
                             f"Wedding {wid} FAILED: {', '.join(missing)} not finished. "
                             f"The client cancels and pays no fee.", wedding=wid, missing=missing))
    if wid in after.pending_weddings and wid not in before.pending_weddings:
        missing = [t.id for t in unfinished(wedding, required=False)]
        events.append(_event(week, "wedding_check",
                             f"Wedding {wid} is this week, but {', '.join(missing)} aren't "
                             f"finished. Postpone or go ahead?", wedding=wid, missing=missing))
    if wedding.day is None:
        return events
    day = wedding.day
    if old.day is None:
        skipped = [t.id for t in unfinished(wedding, required=False)]
        text = (f"Wedding {wid} went ahead without {', '.join(skipped)}." if skipped
                else f"Wedding {wid} went ahead with every task done.")
        events.append(_event(week, "day_started", text, wedding=wid,
                             problems=len(day.problems),
                             decisions=sum(p.prompt for p in day.problems)))
        for hit in day.covered:
            events.append(_event(week, "risk_covered",
                                 RISKS[hit.risk_id]["covered_text"].format(hour=hit.hour),
                                 wedding=wid, risk=hit.risk_id))
        for p in day.problems:
            text = f"{p.hour}:00 {problem_title(p)}: {describe_problem(p)} {_cause_sentence(p)}"
            if not p.prompt:
                text += " Your staff handled it on site."
            events.append(_event(week, "day_problem", text, wedding=wid, task=p.task_id,
                                 risk=p.risk_id, cause_kind=p.kind, cause=p.cause, hour=p.hour,
                                 decision=p.prompt))
        answered_before, was_pending = set(), None
    else:
        answered_before = {i for i, p in enumerate(old.day.problems) if p.paid is not None}
        was_pending = old.day.problems.index(old.day.pending) if old.day.pending else None
    for i, p in enumerate(day.problems):
        if p.paid is not None and i not in answered_before:
            if p.paid:
                text = f"Paid ${p.fix_cost:,.0f}: " + ("fixed." if p.fixed else "the fix didn't work.")
            else:
                text = "Left unfixed."
            events.append(_event(week, "fix_result", text, wedding=wid, task=p.task_id,
                                 risk=p.risk_id,
                                 paid=p.paid, fixed=p.fixed, cost=p.fix_cost if p.paid else 0))
        if p is day.pending and was_pending != i:
            events.append(_event(week, "problem",
                                 f"Your call on {problem_title(p)} at {p.hour}:00: pay "
                                 f"${p.fix_cost:,.0f} to fix it?", wedding=wid, task=p.task_id,
                                 risk=p.risk_id,
                                 fix_cost=p.fix_cost, fix_chance=p.fix_chance))
    if day.done and not (old.day and old.day.done):
        score = happiness(wedding)
        events.append(_event(week, "day_over",
                             f"Wedding {wid} is over. Happiness {score['total']:g} ({score['label']}).",
                             wedding=wid, happiness=score["total"], label=score["label"]))
    return events


def _cause_sentence(p):
    """'Because Decor and florals finished 2 weeks late.'"""
    text = cause_text(p)
    return text[0].upper() + text[1:] + "." if text else ""


# --- View ------------------------------------------------------------------------------

def task_status(state, task, wedding):
    """done, late, risk, ok, wait (dependencies not done) or closed (never finished)."""
    due = due_week(task, wedding)
    if task.closed:
        return "closed"
    if task.done_week is not None:
        return "late" if task.done_week > due else "done"
    if state.week > due:
        return "late"
    if not is_ready(task, wedding):
        return "wait"
    if due - state.week < AT_RISK_WEEKS:
        return "risk"
    return "ok"


def _task_view(state, task, wedding):
    return dict(
        key=task_key(task), wedding=wedding.id, id=task.id, name=_task_name(task.id),
        skill=task.skill, required=task.required, hours_left=round(task.effort_left, 2),
        due_week=due_week(task, wedding), done_week=task.done_week,
        status=task_status(state, task, wedding), ready=is_ready(task, wedding),
        waiting_on=[d for d in task.depends_on
                    if next(t for t in wedding.tasks if t.id == d).done_week is None]
        if not task.done_week else [],
        assigned=task.assigned[0] if task.assigned else None,
        has_options=task.has_options, stars=task.stars, price=task.price,
        keep_searching=task.keep_searching, extra_search=task.extra_search,
        search_cap=SEARCH_CAP_HOURS if task.has_options else None,
        search_stars=round(engine.search_bonus(task.extra_search), 3) if task.has_options else None,
        search_star_cap=SEARCH_BONUS_MAX if task.has_options else None,
        options=[dict(number=i, stars=o.stars, price=o.price)
                 for i, o in enumerate(task.options, 1)],
        has_tiers=task.has_tiers, tier=task.tier,
        tiers=_tiers_view(task),
        rushed=task.rushes > 0, rush_spent=task.rush_spent, rush=_rush_view(state, task),
    )


def _rush_view(state, task):
    """The Rush button: can it be pressed now, what it cuts and costs, or why not."""
    try:
        cut, cost = engine.rush_quote(state, task)
    except ValueError as err:
        return dict(available=False, reason=str(err), hours_cut=None, cost=None)
    return dict(available=True, reason=None, hours_cut=cut, cost=cost)


def _tiers_view(task):
    if not task.has_tiers:
        return []
    return [dict(tier=t, price=p, look_points=LOOK_POINTS[t]) for t, p in TIER_PRICES[task.id].items()]


def _happiness_view(wedding):
    if wedding.status == "planned" or (wedding.status == "held" and not wedding.day.done):
        return None
    score = happiness(wedding)
    return dict(score, max=happiness_max(wedding))


def _problem_view(p, day):
    if not p.prompt:
        outcome = "staff"
    elif p.paid is None:
        outcome = "waiting" if p is day.pending else "next"
    elif p.paid:
        outcome = "fixed" if p.fixed else "fix_failed"
    else:
        outcome = "unfixed"
    return dict(task=p.task_id, risk=p.risk_id, name=problem_title(p), text=describe_problem(p),
                cause_kind=p.kind, cause=p.cause, because=_cause_sentence(p), hour=p.hour,
                decision=p.prompt, outcome=outcome, now=p is day.pending,
                fix_cost=p.fix_cost, fix_chance=p.fix_chance, paid=p.paid, fixed=p.fixed)


def _day_view(state, wedding):
    """The whole day at once: every segment with its problems (each naming its planning
    cause and outcome) and covered risks, plus how many decisions are left."""
    day = wedding.day
    if day is None:
        return None
    segments = []
    for i, (hour, name, linked) in enumerate(SEGMENTS):
        problems = [_problem_view(p, day) for p in day.problems if p.segment == i]
        covered = [dict(risk=h.risk_id, text=RISKS[h.risk_id]["covered_text"].format(hour=h.hour))
                   for h in day.covered if h.segment == i]
        segments.append(dict(hour=hour, name=name, problems=problems, covered=covered,
                             smooth=not problems))
    decisions = [p for p in day.problems if p.prompt]
    spent = sum(p.fix_cost for p in day.problems if p.paid)
    return dict(done=day.done, segments=segments, fix_spent=spent,
                problems=len(day.problems), decisions=len(decisions),
                decisions_left=sum(p.paid is None for p in decisions),
                staff_handled=sum(not p.prompt for p in day.problems),
                penalties=dict(fixed=FIXED_PROBLEM_PENALTY, unfixed=UNFIXED_PROBLEM_PENALTY,
                               staff=STAFF_HANDLED_PENALTY))


def _wedding_view(state, wedding):
    amount, share = profit(wedding)
    tasks = [_task_view(state, t, wedding) for t in wedding.tasks]
    statuses = {t["status"] for t in tasks}
    if wedding.status != "planned":
        badge = wedding.status
    elif "late" in statuses:
        badge = "late"
    elif "risk" in statuses:
        badge = "risk"
    else:
        badge = "ok"
    booked = {t.skill: dict(stars=t.stars, price=t.price) for t in wedding.tasks
              if t.has_options and t.stars is not None}
    return dict(
        id=wedding.id, status=wedding.status, badge=badge, wedding_week=wedding.wedding_week,
        planned_week=wedding.planned_week, weeks_to_go=wedding.wedding_week - state.week,
        guests=wedding.guests, fee=wedding.fee, fee_earned=engine.fee_earned(wedding),
        spent=round(wedding.spent, 2),
        profit=round(amount, 2), profit_share=share, postponements=wedding.postponements,
        postponements_left=MAX_POSTPONEMENTS - wedding.postponements,
        tasks_done=sum(t.done_week is not None for t in wedding.tasks),
        tasks_total=len(wedding.tasks), booked=booked, tasks=tasks,
        happiness=_happiness_view(wedding), day=_day_view(state, wedding),
        outdoor=wedding.outdoor, risks=_risks_view(state, wedding),
        readiness=day_readiness(state, wedding) if wedding.status == "planned" else [],
    )


def _risks_view(state, wedding):
    """Every cover this wedding can buy, with this week's price (None once the wedding is over)."""
    rows = []
    for rid in risk_purchases(wedding):
        if rid == BACKUP_VENDORS:
            row = dict(risk=rid, name="Backup vendor list", cover="Backup vendor list", odds=None,
                       hour=None)
        else:
            r = RISKS[rid]
            row = dict(risk=rid, name=r["name"], cover=r["cover"], odds=r["odds"], hour=r["hour"],
                       fix_cost=r["fix_cost"], fix_chance=r["fix_chance"])
        row.update(bought=rid in wedding.risks_bought,
                   price=risk_price(state, wedding, rid) if wedding.status == "planned" else None)
        rows.append(row)
    return rows


def _pending_view(state):
    """Every decision the player owes before the next week, in the order to ask them."""
    pending = []
    for key in state.pending_choices:
        wedding, task = find_task(state, key)
        pending.append(dict(type="choose_option", wedding=wedding.id, task=key,
                            name=_task_name(task.id),
                            options=[dict(number=i, stars=o.stars, price=o.price)
                                     for i, o in enumerate(task.options, 1)]))
    for key in state.pending_tiers:
        wedding, task = find_task(state, key)
        pending.append(dict(type="set_tier", wedding=wedding.id, task=key,
                            name=_task_name(task.id), tiers=_tiers_view(task)))
    for wid in state.pending_weddings:
        wedding = engine.find_wedding(state, wid)
        pending.append(dict(type="decide_wedding", wedding=wid,
                            missing=[dict(task=t.id, name=_task_name(t.id),
                                          hours_left=round(t.effort_left, 2))
                                     for t in unfinished(wedding, required=False)],
                            postpone_cost=postpone_cost(wedding),
                            postpone_happiness=POSTPONE_HAPPINESS,
                            postpone_to_week=wedding.wedding_week + 1,
                            postponements_left=MAX_POSTPONEMENTS - wedding.postponements))
    for wid in state.pending_fixes:
        wedding = engine.find_wedding(state, wid)
        p = wedding.day.pending
        decisions = [q for q in wedding.day.problems if q.prompt]
        pending.append(dict(type="answer_fix", wedding=wid, task=p.task_id, risk=p.risk_id,
                            name=problem_title(p), text=describe_problem(p),
                            cause_kind=p.kind, cause=p.cause, because=_cause_sentence(p),
                            hour=p.hour, fix_cost=p.fix_cost, fix_chance=p.fix_chance,
                            decision_number=decisions.index(p) + 1,
                            decisions=len(decisions)))
    for inquiry in offered_inquiries(state):
        pending.append(dict(type="answer_inquiry", wedding=inquiry.id,
                            wedding_week=inquiry.wedding_week,
                            weeks_to_go=inquiry.wedding_week - state.week,
                            guests=inquiry.guests, fee=inquiry.fee, outdoor=inquiry.outdoor,
                            first_due_week=inquiry.wedding_week - max(t[5] for t in TASKS),
                            capacity=capacity_check(state, inquiry)))
    return pending


def view(state):
    """Everything the screens show, as plain data."""
    weddings = [_wedding_view(state, w) for w in state.weddings]
    pending = _pending_view(state)
    over = season_over(state)
    fees = sum(w.fee for w in state.weddings)
    earned = sum(engine.fee_earned(w) for w in state.weddings)
    total_profit = sum(w["profit"] for w in weddings)
    scores = [w["happiness"]["total"] for w in weddings if w["happiness"]]
    staff = []
    for name, s in state.staff.items():
        staff.append(dict(name=name, speed=max(s.skills.values()), rate=s.hourly_rate,
                          trainings=s.trainings, max_trainings=MAX_TRAININGS,
                          overtime=name in state.overtime, training=name in state.training,
                          queue=list(state.queues.get(name, []))))
    return dict(
        week=state.week, season_weeks=SEASON_WEEKS, season_over=over, seed=state.seed,
        weeks_played=min(state.week - 1, SEASON_WEEKS),
        offers=[dict(wedding=i.id, status=i.status, arrive_week=i.arrive_week,
                     wedding_week=i.wedding_week, guests=i.guests, fee=i.fee, outdoor=i.outdoor)
                for i in state.inquiries if i.status != "upcoming"],
        weeks=[dict(week=n, past=n < state.week, now=n == state.week,
                    weddings=[w.id for w in state.weddings if w.wedding_week == n])
               for n in range(1, SEASON_WEEKS + 1)],
        totals=dict(spent=round(sum(w.spent for w in state.weddings), 2), fees=fees,
                    fees_earned=earned, profit=round(total_profit, 2),
                    profit_share=total_profit / earned if earned else 0,
                    weddings_held=sum(w.status == "held" for w in state.weddings),
                    weddings_failed=sum(w.status == "failed" for w in state.weddings),
                    weddings_total=len(state.weddings),
                    postponements=sum(w.postponements for w in state.weddings),
                    average_happiness=sum(scores) / len(scores) if scores else None),
        weddings=weddings, staff=staff, pending=pending,
        can_end_week=not pending and not over,
        last_week=[e for e in state.log if e["week"] == state.week - 1],
        gantt=gantt_view(state),
        rules=RULES,
    )


# --- Gantt tab -------------------------------------------------------------------------

def _initials(names):
    """Shortest start of each name that no one else shares (Sam, Pat, Jo -> S, P, J)."""
    out = {}
    for name in names:
        n = 1
        while n < len(name) and any(o != name and o[:n] == name[:n] for o in names):
            n += 1
        out[name] = name[:n]
    return out


def _blocks(work):
    """{week: {staff: hours}} -> one block per week, most hours first."""
    return [dict(week=w, hours=round(sum(h.values()), 2),
                 staff=[dict(name=n, hours=round(x, 2))
                        for n, x in sorted(h.items(), key=lambda kv: -kv[1])])
            for w, h in sorted(work.items())]


def gantt_view(state):
    """Rows for the Gantt tab: one per task, grouped by wedding. Each row has its target
    window (planned), the weeks actually worked, the forecast if queues play out unchanged,
    its due week, and slack and critical from the critical path."""
    ahead = engine.forecast(state)
    initials = _initials(list(state.staff))
    weddings = []
    for wedding in state.weddings:
        path = engine.critical_path(state, wedding)
        rows = []
        for task in wedding.tasks:
            key = task_key(task)
            cp = path.get(task.id)
            start, end = engine.target_window(task, wedding)
            done_past = task.done_week is not None
            fc = ahead[key]
            rows.append(dict(
                key=key, id=task.id, name=_task_name(task.id), required=task.required,
                status=task_status(state, task, wedding), due_week=due_week(task, wedding),
                window=dict(start=start, end=end), done_week=task.done_week,
                hours_left=round(task.effort_left, 2),
                assigned=task.assigned[0] if task.assigned else None,
                depends_on=list(task.depends_on),
                actual=_blocks({w: h for w, h in task.work.items() if w < state.week}),
                forecast=[] if done_past else _blocks(fc["work"]),
                forecast_finish=None if done_past else fc["finish"],
                forecast_late=(not done_past and task.assigned != []
                               and (fc["finish"] is None or fc["finish"] > due_week(task, wedding))),
                weeks_left=cp["weeks_left"] if cp else 0,
                slack=cp["slack"] if cp else None,
                critical=bool(cp and cp["critical"]),
            ))
        weddings.append(dict(id=wedding.id, status=wedding.status, wedding_week=wedding.wedding_week,
                             planned_week=wedding.planned_week, rows=rows))
    return dict(
        weeks=SEASON_WEEKS, now=state.week,
        staff=[dict(name=n, initial=initials[n], color=i) for i, n in enumerate(state.staff)],
        weddings=weddings,
    )
