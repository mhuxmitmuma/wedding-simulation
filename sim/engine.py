from sim.models import Option, Problem, Day
from sim.scenarios import (
    rng_for, UNSKILLED_SPEED,
    BASE_HOURS, OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT,
    RUSH_TIME_CUT, RUSH_PAY_MULT, RUSHES_PER_TASK,
    TRAINING_SPEED_GAIN, TRAINING_RATE_RAISE, MAX_TRAININGS,
    SEARCH_BONUS_PER_HOUR, SEARCH_BONUS_MAX, OPTION_BASE_STARS, OPTION_STAR_SWING,
    OPTION_STAR_GAP, NICE_STAR_RANGE, CHEAP_STAR_RANGE, PRICE_SWING, RUSH_PER_WEEK_LATE, RUSH_MAX,
    PRICE_PER_GUEST, SEASON_WEEKS,
    POSTPONE_FEE_SHARE, MAX_POSTPONEMENTS, FAILED_FEE_SHARE, POSTPONE_HAPPINESS,
    SEGMENTS, PROBLEM_TEXT, PROBLEM_CHANCE_UNFINISHED, PROBLEM_CHANCE_LATE_1_WEEK,
    PROBLEM_CHANCE_LATE_2_WEEKS, PROBLEM_CHANCE_BUDGET_TIER, BUDGET_TIER,
    RUN_SHEET_TASK, RUN_SHEET_PENALTY, MAX_RANDOM_EVENTS, MAX_FIX_PROMPTS,
    STAFF_HANDLED_PENALTY, PROMPT_ORDER, FIX_COST_MIN, FIX_COST_SHARE,
    FIX_SUCCESS_FINISHED, FIX_SUCCESS_UNFINISHED,
    REQUIRED_ON_TIME_POINTS, OPTIONAL_ON_TIME_POINTS, LATE_POINTS_SHARE,
    QUALITY_POINTS_PER_STAR, LOOK_POINTS,
    RISKS, BACKUP_VENDORS, BACKUP_VENDOR_PRICE, BACKUP_VENDOR_FIX_MULT,
    RISK_RAMP_START_WEEKS, RISK_RAMP_PER_WEEK, RISK_RAMP_FROM_ORIGINAL_DATE, TIER_PRICES,
    DAY_POINTS_START, UNFIXED_PROBLEM_PENALTY, FIXED_PROBLEM_PENALTY,
    HAPPINESS_MIN, HAPPINESS_MAX, HAPPINESS_LABELS, TASK_NAMES,
    GANTT_ESTIMATE_HOURS, GANTT_ESTIMATE_SPEED, GANTT_CRITICAL_SLACK_WEEKS,
    SAME_WEEK_START, TASKS, CAPACITY_TIGHT_SHARE, CAPACITY_OVER_SHARE, build_wedding,
)
import copy
import math
SEARCH_CAP_HOURS = SEARCH_BONUS_MAX / SEARCH_BONUS_PER_HOUR   # extra search stops here (40)

def is_ready(task, wedding):
    done = {t.id for t in wedding.tasks if t.done_week is not None}
    return task.done_week is None and not task.closed and all(d in done for d in task.depends_on)

def due_week(task, wedding):
    """Due dates stay tied to the original wedding date, even after a postponement."""
    return wedding.planned_week - task.lead

def task_key(task):
    return f"{task.wedding_id}:{task.id}"

def find_task(state, key):
    """Look up 'A:T2' and return (wedding, task), or (None, None)."""
    wedding_id, _, task_id = key.partition(":")
    for wedding in state.weddings:
        if wedding.id == wedding_id:
            for task in wedding.tasks:
                if task.id == task_id:
                    return wedding, task
    return None, None

def queue_task(state, staff_name, key):
    """Add a task to the end of someone's queue. A queued task is locked to that person."""
    wedding, task = find_task(state, key)
    if task is None:
        raise ValueError(f"No task called {key}.")
    if task.done_week is not None:
        raise ValueError(f"{key} is already done.")
    if task.closed:
        raise ValueError(f"{key} was closed when its wedding passed.")
    if task.assigned and task.assigned != [staff_name]:
        raise ValueError(f"{key} is locked to {task.assigned[0]}.")
    if task.assigned == [staff_name]:
        raise ValueError(f"{key} is already in {staff_name}'s queue.")
    task.assigned = [staff_name]
    state.queues.setdefault(staff_name, []).append(key)

def unqueue_task(state, staff_name, key):
    wedding, task = find_task(state, key)
    if key not in state.queues.get(staff_name, []):
        raise ValueError(f"{key} isn't in {staff_name}'s queue.")
    state.queues[staff_name].remove(key)
    task.assigned = []

def move_task(state, staff_name, key, position):
    """Move a task already in someone's queue to a new spot (0 = worked first)."""
    queue = state.queues.get(staff_name, [])
    if key not in queue:
        raise ValueError(f"{key} isn't in {staff_name}'s queue.")
    if not 0 <= position < len(queue):
        raise ValueError(f"Pick a spot from 1 to {len(queue)}.")
    queue.remove(key)
    queue.insert(position, key)

def set_overtime(state, staff_name, on):
    """Switch overtime on or off for the coming week. It resets after each week."""
    if staff_name not in state.staff:
        raise ValueError(f"No staff member called {staff_name}.")
    if not on:
        state.overtime.discard(staff_name)
        return
    if staff_name in state.training:
        raise ValueError(f"{staff_name} is in training this week, so can't work overtime.")
    state.overtime.add(staff_name)

def start_training(state, staff_name):
    """Send someone to training for the coming week. Returns a note if it turned their overtime off."""
    staff = state.staff.get(staff_name)
    if staff is None:
        raise ValueError(f"No staff member called {staff_name}.")
    if staff_name in state.training:
        raise ValueError(f"{staff_name} is already in training this week.")
    if staff.trainings >= MAX_TRAININGS:
        raise ValueError(f"{staff_name} has already trained {MAX_TRAININGS} times.")
    state.training.add(staff_name)
    if staff_name in state.overtime:
        state.overtime.discard(staff_name)
        return f"{staff_name}'s overtime is off, since they're in training this week."
    return None

def cancel_training(state, staff_name):
    if staff_name not in state.training:
        raise ValueError(f"{staff_name} isn't in training this week.")
    state.training.discard(staff_name)

def rush_quote(state, task):
    """What rushing this task would do now: (work hours cut, cost), or raise ValueError saying
    why it can't be rushed. Work hours are the task's hours left, as the task row shows them;
    the cost is for the assigned person's time those hours would have taken (work / speed)."""
    key = task_key(task)
    if task.done_week is not None:
        raise ValueError(f"{key} is already done.")
    if task.closed:
        raise ValueError(f"{key} was closed when its wedding passed.")
    if not task.assigned:
        raise ValueError(f"Queue {key} to someone first: rushing is paid at their rate.")
    if task.rushes >= RUSHES_PER_TASK:
        raise ValueError(f"{key} has already been rushed.")
    if task.effort_left <= 1e-9:
        raise ValueError(f"{key} has no work left to rush.")
    staff = state.staff[task.assigned[0]]
    speed = staff.skills.get(task.skill, UNSKILLED_SPEED)
    work_cut = task.effort_left * RUSH_TIME_CUT
    return round(work_cut, 2), round(work_cut / speed * staff.hourly_rate * RUSH_PAY_MULT)

def rush_task(state, key):
    """Rush a queued task: cut RUSH_TIME_CUT of the hours it still needs, paying for the hours
    saved at RUSH_PAY_MULT times the assigned person's rate, charged at once. No refunds.
    Returns (work hours cut, cost)."""
    wedding, task = find_task(state, key)
    if task is None:
        raise ValueError(f"No task called {key}.")
    work_cut, cost = rush_quote(state, task)
    task.effort_left = round(task.effort_left * (1 - RUSH_TIME_CUT), 6)
    task.rushes += 1
    task.rush_spent += cost
    wedding.spent += cost
    return work_cut, cost

def profit(wedding):
    """Fee earned minus everything spent so far: (dollars, share of the fee).
    A failed wedding earns only FAILED_FEE_SHARE of its fee (none, by default)."""
    earned = wedding.fee * (FAILED_FEE_SHARE if wedding.status == "failed" else 1)
    amount = earned - wedding.spent
    return amount, amount / wedding.fee

def find_wedding(state, wedding_id):
    for wedding in state.weddings:
        if wedding.id == wedding_id:
            return wedding
    raise ValueError(f"No wedding called {wedding_id}.")

def unfinished(wedding, required):
    return [t for t in wedding.tasks if t.done_week is None and t.required == required]

def can_postpone(state, wedding):
    return wedding.postponements < MAX_POSTPONEMENTS and wedding.wedding_week + 1 <= SEASON_WEEKS

def postpone_cost(wedding):
    return round(wedding.fee * POSTPONE_FEE_SHARE)

def close_wedding(state, wedding, status):
    """Hold or fail the wedding. Its unfinished tasks close and leave every queue."""
    wedding.status = status
    for task in wedding.tasks:
        if task.done_week is None:
            task.closed = True
            task.assigned = []
    for queue in state.queues.values():
        queue[:] = [k for k in queue if not k.startswith(f"{wedding.id}:")]

def check_wedding(state, wedding):
    """End of the wedding week. Returns log lines. A missing required task fails the
    wedding; missing optional tasks ask the player to postpone or go ahead (when allowed).
    A wedding that goes ahead plays its day straight away (see start_day)."""
    missing_required = unfinished(wedding, required=True)
    missing_optional = unfinished(wedding, required=False)
    if missing_required:
        close_wedding(state, wedding, "failed")
        return [f"Wedding {wedding.id} FAILED: {', '.join(t.id for t in missing_required)} "
                f"not finished. The client cancels and pays no fee."]
    if missing_optional and can_postpone(state, wedding):
        state.pending_weddings.append(wedding.id)
        return [f"Wedding {wedding.id} is this week, but {', '.join(t.id for t in missing_optional)} "
                f"aren't finished. Postpone or go ahead?"]
    if missing_optional:
        line = (f"Wedding {wedding.id} went ahead without {', '.join(t.id for t in missing_optional)} "
                f"(no postponements left).")
    else:
        line = f"Wedding {wedding.id} went ahead with every task done."
    return [line] + start_day(state, wedding)

def decide_wedding(state, wedding_id, postpone):
    """Answer the postpone-or-go-ahead question. Returns log lines. Postponing moves the
    wedding back a week and charges POSTPONE_FEE_SHARE of the fee; due dates don't move.
    Going ahead plays the day."""
    if wedding_id not in state.pending_weddings:
        raise ValueError(f"Wedding {wedding_id} has no decision waiting.")
    wedding = find_wedding(state, wedding_id)
    state.pending_weddings.remove(wedding_id)
    if postpone:
        wedding.wedding_week += 1
        wedding.postponements += 1
        wedding.spent += postpone_cost(wedding)
        return [f"Wedding {wedding.id} moved to week {wedding.wedding_week}."]
    return [f"Wedding {wedding.id} went ahead."] + start_day(state, wedding)

# --- Wedding day ---------------------------------------------------------------------

def find_task_by_id(wedding, task_id):
    """The wedding's task with this id, or None (small test weddings skip some tasks)."""
    return next((t for t in wedding.tasks if t.id == task_id), None)

def is_late(task, wedding):
    return task.done_week is not None and task.done_week > due_week(task, wedding)

def late_chance(weeks_late):
    return PROBLEM_CHANCE_LATE_1_WEEK if weeks_late == 1 else PROBLEM_CHANCE_LATE_2_WEEKS

def weeks_text(n):
    return f"{n} week{'s' if n != 1 else ''}"

def task_gaps(task, wedding, week=None):
    """The planning gaps of one task: a list of (kind, odds, cause). On the day (week None) an
    unfinished task is a certain problem. While planning (week = this week), an unfinished task
    already past its due week shows as late so far. A task finished on time at Standard or
    better has no gaps and never causes a problem."""
    name = TASK_NAMES.get(task.id, task.id)
    due = due_week(task, wedding)
    gaps = []
    if task.done_week is None:
        if week is None:
            gaps.append(("unfinished", PROBLEM_CHANCE_UNFINISHED, f"{name} was never finished"))
        elif week > due:
            late = week - due
            gaps.append(("late", late_chance(late),
                         f"{name} is {weeks_text(late)} past due and not finished"))
    elif task.done_week > due:
        late = task.done_week - due
        gaps.append(("late", late_chance(late), f"{name} finished {weeks_text(late)} late"))
    if task.has_tiers and task.tier == BUDGET_TIER and (task.done_week is not None or week is not None):
        gaps.append(("budget", PROBLEM_CHANCE_BUDGET_TIER, f"{name} was booked at the {BUDGET_TIER} tier"))
    return gaps

def problem_chance(task, wedding):
    """Odds that a linked task causes a problem on the day, before the run sheet penalty:
    the biggest of its gaps, or 0 with no gap."""
    return max((odds for _kind, odds, _cause in task_gaps(task, wedding)), default=0.0)

def run_sheet_trouble(wedding):
    """True if the run sheet is late or never finished: every other gap gets riskier."""
    sheet = find_task_by_id(wedding, RUN_SHEET_TASK)
    return sheet is not None and (sheet.done_week is None or is_late(sheet, wedding))

def fix_cost(task, wedding=None):
    """At least FIX_COST_MIN, or FIX_COST_SHARE of what the task's vendor cost. The backup
    vendor list then multiplies it by BACKUP_VENDOR_FIX_MULT (so it can drop below the minimum)."""
    cost = max(FIX_COST_MIN, FIX_COST_SHARE * (task.price or 0))
    if wedding is not None and BACKUP_VENDORS in wedding.risks_bought:
        cost *= BACKUP_VENDOR_FIX_MULT
    return round(cost)

def gap_problem(task, wedding, gaps, segment, hour):
    """A Problem for a task, kind and cause taken from its biggest gap."""
    kind, _odds, _cause = max(gaps, key=lambda g: g[1])
    never = kind == "unfinished"
    return Problem(task_id=task.id, segment=segment, hour=hour, fix_cost=fix_cost(task, wedding),
                   fix_chance=FIX_SUCCESS_UNFINISHED if never else FIX_SUCCESS_FINISHED,
                   unfinished=never, kind=kind, cause=" and ".join(c for _k, _o, c in gaps))

def roll_problems(state, wedding):
    """Roll each linked task that has a planning gap once, each from its own generator, so one
    roll never shifts another. Tasks with no gap never roll. Returns Problems."""
    penalty = RUN_SHEET_PENALTY if run_sheet_trouble(wedding) else 0
    problems = []
    for index, (hour, _name, linked) in enumerate(SEGMENTS):
        for task_id in linked:
            task = find_task_by_id(wedding, task_id)
            if task is None:
                continue
            gaps = task_gaps(task, wedding)
            if not gaps:
                continue
            chance = max(odds for _k, odds, _c in gaps)
            if task_id != RUN_SHEET_TASK:
                chance += penalty
            if rng_for(state.seed, wedding.id, f"day:{task_id}").random() < min(1.0, chance):
                problems.append(gap_problem(task, wedding, gaps, index, hour))
    return problems

def risk_segment(hour):
    """Index of the segment a risk at this hour falls in: the last one starting at or before it."""
    return max(i for i, (start, _name, _linked) in enumerate(SEGMENTS) if start <= hour)

def risks_offered(wedding):
    """Risk ids that can hit this wedding (rain only outdoors)."""
    return [rid for rid, risk in RISKS.items() if wedding.outdoor or not risk["outdoor_only"]]

def roll_risks(state, wedding):
    """Roll each day-of risk once, each from its own generator, so buying one cover never
    shifts another roll. Only the earliest MAX_RANDOM_EVENTS hits happen (covered or not, so
    buying a cover never lets a different event through). Returns (uncovered, covered) Problems."""
    hits = []
    for order, rid in enumerate(risks_offered(wedding)):
        risk = RISKS[rid]
        if rng_for(state.seed, wedding.id, f"risk:{rid}").random() < risk["odds"]:
            hits.append((risk["hour"], order, rid))
    uncovered, covered = [], []
    for _hour, _order, rid in sorted(hits)[:MAX_RANDOM_EVENTS]:
        risk = RISKS[rid]
        covered_now = rid in wedding.risks_bought
        problem = Problem(task_id=None, risk_id=rid, segment=risk_segment(risk["hour"]),
                          hour=risk["hour"], fix_cost=risk["fix_cost"],
                          fix_chance=risk["fix_chance"], unfinished=False, kind="risk",
                          cause=f"no {risk['cover'].lower()} was bought")
        (covered if covered_now else uncovered).append(problem)
    return uncovered, covered

def pick_prompts(problems):
    """Mark the MAX_FIX_PROMPTS most damaging problems as pay-or-leave decisions; staff handle
    the rest on site. Most damaging = earliest in PROMPT_ORDER, then the dearer fix."""
    ranked = sorted(problems, key=lambda p: (PROMPT_ORDER.index(p.kind), -p.fix_cost, p.segment))
    for rank, problem in enumerate(ranked):
        problem.prompt = rank < MAX_FIX_PROMPTS

def start_day(state, wedding):
    """The wedding goes ahead: close its tasks, roll the day's problems and its one random
    event, and pick which problems need a decision. The whole day is known at once; it waits
    on the decisions (earliest first) and is over once they are answered. Returns log lines."""
    close_wedding(state, wedding, "held")
    hits, covered = roll_risks(state, wedding)
    problems = sorted(roll_problems(state, wedding) + hits, key=lambda p: p.segment)
    pick_prompts(problems)
    wedding.day = Day(problems=problems, covered=covered)
    lines = [f"Wedding {wedding.id}'s day:"]
    for hit in covered:
        lines.append("  " + RISKS[hit.risk_id]["covered_text"].format(hour=hit.hour))
    for p in problems:
        lines.append(f"  {p.hour}:00 {problem_title(p)}: {describe_problem(p)} "
                     f"({cause_text(p)})" + ("" if p.prompt else " Your staff handled it."))
    return lines + play_day(state, wedding)

def describe_problem(problem):
    if problem.risk_id:
        return RISKS[problem.risk_id]["text"]
    done_text, never_text = PROBLEM_TEXT.get(problem.task_id, ("Something went wrong.",) * 2)
    return never_text if problem.unfinished else done_text

def cause_text(problem):
    """Why it happened, as a short clause: 'because Decor and florals finished 2 weeks late',
    or for a random event 'bad luck, and no tent was bought'."""
    if problem.risk_id:
        return f"bad luck, and {problem.cause}"
    return f"because {problem.cause}" if problem.cause else ""

def problem_title(problem):
    if problem.risk_id:
        return RISKS[problem.risk_id]["name"]
    return f"{problem.task_id} {TASK_NAMES[problem.task_id]}"

def play_day(state, wedding):
    """Wait on the next unanswered decision (earliest first) in state.pending_fixes, or end
    the day once every decision is answered. Returns log lines."""
    day = wedding.day
    problem = next((p for p in day.problems if p.prompt and p.paid is None), None)
    if problem:
        day.pending = problem
        day.segment = problem.segment
        state.pending_fixes.append(wedding.id)
        return [f"  Decision: {problem_title(problem)} at {problem.hour}:00. Pay "
                f"${problem.fix_cost:,.0f} to fix it?"]
    day.segment = len(SEGMENTS)
    day.done = True
    score = happiness(wedding)
    return [f"Wedding {wedding.id} is over. Happiness {score['total']:g} ({score['label']})."]

def answer_fix(state, wedding_id, pay):
    """Answer the waiting fix prompt. Paying charges the fix cost whether or not it works.
    Then the day carries on. Returns log lines."""
    if wedding_id not in state.pending_fixes:
        raise ValueError(f"Wedding {wedding_id} has no fix prompt waiting.")
    wedding = find_wedding(state, wedding_id)
    problem = wedding.day.pending
    state.pending_fixes.remove(wedding_id)
    wedding.day.pending = None
    problem.paid = pay
    if pay:
        wedding.spent += problem.fix_cost
        rng = rng_for(state.seed, wedding.id, f"fix:{problem.risk_id or problem.task_id}")
        problem.fixed = rng.random() < problem.fix_chance
        line = (f"  Paid ${problem.fix_cost:,.0f}: "
                + ("fixed." if problem.fixed else "the fix didn't work."))
    else:
        line = "  Left unfixed."
    return [line] + play_day(state, wedding)

def day_readiness(state, wedding):
    """Before the day: every linked task with a planning gap right now, with its odds of
    causing a problem (run sheet penalty included). Unfinished tasks not yet due aren't
    listed; they become gaps only once they slip. Returns dicts for the screens."""
    penalty = RUN_SHEET_PENALTY if run_sheet_trouble_now(state, wedding) else 0
    rows = []
    for hour, segment, linked in SEGMENTS:
        for task_id in linked:
            task = find_task_by_id(wedding, task_id)
            if task is None:
                continue
            gaps = task_gaps(task, wedding, week=state.week)
            if not gaps:
                continue
            odds = max(o for _k, o, _c in gaps) + (penalty if task_id != RUN_SHEET_TASK else 0)
            rows.append(dict(task=task_id, name=TASK_NAMES.get(task_id, task_id), hour=hour,
                             segment=segment, kinds=[k for k, _o, _c in gaps],
                             cause=" and ".join(c for _k, _o, c in gaps),
                             odds=min(1.0, odds), finished=task.done_week is not None,
                             if_unfinished=PROBLEM_CHANCE_UNFINISHED))
    return rows

def run_sheet_trouble_now(state, wedding):
    """While planning: the run sheet finished late, or is unfinished and past due."""
    sheet = find_task_by_id(wedding, RUN_SHEET_TASK)
    return sheet is not None and any(kind == "late" for kind, _o, _c
                                     in task_gaps(sheet, wedding, week=state.week))

# --- Happiness -------------------------------------------------------------------------

def happiness_label(total):
    return next(label for cutoff, label in HAPPINESS_LABELS if total >= cutoff)

def happiness_max(wedding):
    """Most points each part can give this wedding, for showing '12 / 16' style scores."""
    return dict(
        on_time=sum(REQUIRED_ON_TIME_POINTS if t.required else OPTIONAL_ON_TIME_POINTS
                    for t in wedding.tasks),
        quality=sum(5 * QUALITY_POINTS_PER_STAR for t in wedding.tasks if t.has_options),
        look=sum(max(LOOK_POINTS.values()) for t in wedding.tasks if t.has_tiers),
        day=DAY_POINTS_START)

def happiness(wedding):
    """Client happiness out of 100, in four parts plus postponing. A failed wedding scores 0.
    Returns a dict: on_time, quality, look, day, postponed, total, label."""
    if wedding.status == "failed":
        parts = dict(on_time=0, quality=0, look=0, day=0, postponed=0)
        return {**parts, "total": 0, "label": happiness_label(0)}
    on_time = 0
    for task in wedding.tasks:
        points = REQUIRED_ON_TIME_POINTS if task.required else OPTIONAL_ON_TIME_POINTS
        if task.done_week is None:
            continue
        on_time += points * LATE_POINTS_SHARE if is_late(task, wedding) else points
    quality = sum((t.stars or 0) * QUALITY_POINTS_PER_STAR for t in wedding.tasks if t.has_options)
    look = sum(LOOK_POINTS.get(t.tier, 0) for t in wedding.tasks
               if t.has_tiers and t.done_week is not None)
    problems = wedding.day.problems if wedding.day else []
    answered = [p for p in problems if p.prompt and p.paid is not None]
    fixed = sum(1 for p in answered if p.fixed)
    unfixed = len(answered) - fixed
    handled = sum(1 for p in problems if not p.prompt)
    day = max(0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * unfixed
              - FIXED_PROBLEM_PENALTY * fixed - STAFF_HANDLED_PENALTY * handled)
    postponed = POSTPONE_HAPPINESS * wedding.postponements
    total = clamp(on_time + quality + look + day + postponed, HAPPINESS_MIN, HAPPINESS_MAX)
    return dict(on_time=on_time, quality=quality, look=look, day=day, postponed=postponed,
                total=total, label=happiness_label(total))

def round_half_up(x):
    return int(x + 0.5)

def clamp(x, lo, hi):
    return min(hi, max(lo, x))

# --- Risk purchases --------------------------------------------------------------------

def risk_base_price(risk_id):
    if risk_id == BACKUP_VENDORS:
        return BACKUP_VENDOR_PRICE
    if risk_id not in RISKS:
        raise ValueError(f"No risk called {risk_id}.")
    return RISKS[risk_id]["price"]

def risk_price(state, wedding, risk_id):
    """Base price until RISK_RAMP_START_WEEKS before the wedding, then RISK_RAMP_PER_WEEK of the
    base more each week, reaching 2x in the wedding week and never more. Weeks are counted to the
    original date when RISK_RAMP_FROM_ORIGINAL_DATE is on, so postponing never lowers a price."""
    date = wedding.planned_week if RISK_RAMP_FROM_ORIGINAL_DATE else wedding.wedding_week
    weeks_in = min(RISK_RAMP_START_WEEKS, max(0, RISK_RAMP_START_WEEKS - (date - state.week)))
    return round(risk_base_price(risk_id) * (1 + RISK_RAMP_PER_WEEK * weeks_in))

def risk_purchases(wedding):
    """Everything this wedding can buy: its risks plus the backup vendor list."""
    return risks_offered(wedding) + [BACKUP_VENDORS]

def buy_risk(state, wedding_id, risk_id):
    """Buy cover for a day-of risk (or the backup vendor list) at this week's price. No refunds.
    Returns the price paid."""
    wedding = find_wedding(state, wedding_id)
    if wedding.status != "planned":
        raise ValueError(f"Wedding {wedding_id} is already over.")
    if risk_id not in risk_purchases(wedding):
        if risk_id in RISKS:
            raise ValueError(f"Wedding {wedding_id} is indoors, so it can't get {RISKS[risk_id]['name'].lower()}.")
        raise ValueError(f"No risk called {risk_id}.")
    if risk_id in wedding.risks_bought:
        raise ValueError(f"Wedding {wedding_id} already has that.")
    price = risk_price(state, wedding, risk_id)
    wedding.risks_bought.append(risk_id)
    wedding.spent += price
    return price

# --- Decor and music tiers ----------------------------------------------------------------

def tier_price(task, tier):
    return TIER_PRICES[task.id][tier]

def set_tier(state, key, tier):
    """Pick Budget, Standard or Premium for decor or music. Before the task finishes it can be
    changed freely and nothing is charged. If the task finished with no tier, this answers the
    waiting prompt: the price is charged at once, and any wedding check held for it runs.
    Returns log lines."""
    wedding, task = find_task(state, key)
    if task is None:
        raise ValueError(f"No task called {key}.")
    if not task.has_tiers:
        raise ValueError("Only decor and music have tiers.")
    if tier not in TIER_PRICES[task.id]:
        raise ValueError(f"Pick one of {', '.join(TIER_PRICES[task.id])}.")
    if key in state.pending_tiers:
        task.tier = tier
        charge_tier(wedding, task)
        state.pending_tiers.remove(key)
        return [f"{key} booked {tier} for ${task.price:,.0f}."] + run_held_checks(state)
    if task.done_week is not None or task.closed:
        raise ValueError(f"{key} is already over, so its tier is fixed.")
    task.tier = tier
    return []

def charge_tier(wedding, task):
    task.price = tier_price(task, task.tier)
    wedding.spent += task.price

# --- Held wedding checks ----------------------------------------------------------------

def waiting_picks(state, wedding):
    """Option or tier picks this wedding still owes."""
    prefix = f"{wedding.id}:"
    return [k for k in state.pending_choices + state.pending_tiers if k.startswith(prefix)]

def run_held_checks(state):
    """Run the check for every held wedding whose picks are all made. Returns log lines.
    A wedding falling in the week a pick is owed waits, so its day is played with the pick."""
    events = []
    for wedding_id in list(state.held_checks):
        wedding = find_wedding(state, wedding_id)
        if not waiting_picks(state, wedding):
            state.held_checks.remove(wedding_id)
            events.extend(check_wedding(state, wedding))
    return events

def set_keep_searching(state, key, on):
    """Venue and catering only. While on, the search stays open after its effort is met and
    extra hours improve the options. Switched off, it ends the next week it's worked."""
    wedding, task = find_task(state, key)
    if task is None:
        raise ValueError(f"No task called {key}.")
    if not task.has_options:
        raise ValueError("Only venue and catering searches can keep searching.")
    if task.done_week is not None:
        raise ValueError(f"{key} is already done.")
    task.keep_searching = on

def search_bonus(extra_search):
    return min(SEARCH_BONUS_MAX, SEARCH_BONUS_PER_HOUR * extra_search)

def rush_markup(task, wedding):
    """1.0 on time; +10% for each week the search finished late, up to +30%."""
    weeks_late = max(0, task.done_week - due_week(task, wedding))
    return 1 + min(RUSH_MAX, RUSH_PER_WEEK_LATE * weeks_late)

def roll_options(task, wedding, rng):
    """Two offers, cheaper first. Extra search hours lift the nicer one's stars."""
    nice = clamp(round_half_up(OPTION_BASE_STARS + search_bonus(task.extra_search)
                               + rng.uniform(-OPTION_STAR_SWING, OPTION_STAR_SWING)), *NICE_STAR_RANGE)
    cheap = clamp(nice - rng.randint(*OPTION_STAR_GAP), *CHEAP_STAR_RANGE)
    rush = rush_markup(task, wedding)
    def price(stars):
        base = PRICE_PER_GUEST[task.skill][stars] * wedding.guests
        return round(base * rng.uniform(1 - PRICE_SWING, 1 + PRICE_SWING) * rush)
    return [Option(cheap, price(cheap)), Option(nice, price(nice))]

def choose_option(state, key, index):
    """Pick option 0 (cheaper) or 1 (nicer). Its price is charged and its stars are fixed."""
    if key not in state.pending_choices:
        raise ValueError(f"{key} has no choice waiting.")
    wedding, task = find_task(state, key)
    if index not in range(len(task.options)):
        raise ValueError(f"Pick 1 or 2.")
    option = task.options[index]
    task.stars, task.price = option.stars, option.price
    wedding.spent += option.price
    state.pending_choices.remove(key)
    return option

def format_options(task):
    return "  ".join(f"{i}) {o.stars} stars ${o.price:,.0f}" for i, o in enumerate(task.options, 1))

def work_week(state):
    """Play the week's hours for everyone at once, hour by hour in effect. Each person works
    the top task in their queue that is ready right now (40 hours, or up to 50 on overtime).
    With SAME_WEEK_START on, a task unlocks the moment its last dependency finishes, whoever
    finished it, and a person switches to a task higher in their queue as soon as it unlocks
    (the half-done one keeps its progress). With it off, only tasks ready at the start of
    the week are worked. Someone with nothing ready waits, unpaid, until something unlocks.
    Logs the hours on each task (task.work, for the Gantt chart). advance_week and the Gantt
    forecast both use this."""
    events = []
    week = state.week
    finished_at = {}                 # task key -> hour of this week it finished
    tasks = {task_key(t): (w, t) for w in state.weddings for t in w.tasks}

    def ready_at(key, now):
        wedding, task = tasks[key]
        if task.done_week is not None or task.closed:
            return False
        for dep in task.depends_on:
            dep_key = f"{wedding.id}:{dep}"
            dep_task = tasks[dep_key][1]
            if dep_task.done_week is None:
                return False
            if dep_task.done_week == week and dep_key in finished_at:
                if not SAME_WEEK_START or finished_at[dep_key] > now + 1e-9:
                    return False
        return True

    def need(task):
        hours = task.effort_left
        if task.keep_searching:
            hours += SEARCH_CAP_HOURS - task.extra_search
        return hours

    def finish(staff_name, key, now):
        wedding, task = tasks[key]
        task.effort_left = 0
        task.keep_searching = False
        task.done_week = week
        task.assigned = []
        state.queues[staff_name].remove(key)
        finished_at[key] = now
        msg = f"{wedding.id}: {task.id} finished in week {week}"
        if task.has_options:
            task.options = roll_options(task, wedding,
                                        rng_for(state.seed, wedding.id, f"options:{task.id}"))
            state.pending_choices.append(key)
            if task.extra_search:
                msg += f" after {task.extra_search:g} extra search hours"
            msg += f". Options: {format_options(task)}"
        if task.has_tiers:
            if task.tier:
                charge_tier(wedding, task)
                msg += f" ({task.tier}, ${task.price:,.0f})"
            else:
                state.pending_tiers.append(key)
                msg += ". No tier picked yet: pick Budget, Standard or Premium"
        events.append(msg)

    def end_empty_tasks(now):
        """A stopped search with nothing left ends as soon as it's ready, hours or not."""
        for staff_name in workers:
            for key in list(state.queues[staff_name]):
                if need(tasks[key][1]) <= 1e-9 and ready_at(key, now):
                    finish(staff_name, key, now)

    workers = [name for name in state.queues if name not in state.training]
    end_hour = {name: OVERTIME_MAX_HOURS if name in state.overtime else BASE_HOURS
                for name in workers}
    hours_used = {name: 0 for name in workers}
    now = 0.0
    while True:
        end_empty_tasks(now)
        current = {}                 # staff -> (key, hours they can put in before stopping)
        for staff_name in workers:
            if end_hour[staff_name] - now <= 1e-9:
                continue
            for key in state.queues[staff_name]:
                if ready_at(key, now):
                    task = tasks[key][1]
                    speed = state.staff[staff_name].skills.get(task.skill, UNSKILLED_SPEED)
                    current[staff_name] = (key, speed,
                                           min(end_hour[staff_name] - now, need(task) / speed))
                    break
        if not current:
            break
        step = min(hours for _key, _speed, hours in current.values())
        for staff_name, (key, speed, hours) in current.items():
            wedding, task = tasks[key]
            staff = state.staff[staff_name]
            worked = step
            progress = worked * speed
            into_effort = min(progress, task.effort_left)
            task.effort_left -= into_effort
            if task.keep_searching:      # only a search that's switched on banks extra hours
                task.extra_search = min(SEARCH_CAP_HOURS,
                                        round(task.extra_search + progress - into_effort, 6))
            regular = max(0, min(worked, BASE_HOURS - hours_used[staff_name]))
            wedding.spent += (regular + (worked - regular) * OVERTIME_PAY_MULT) * staff.hourly_rate
            hours_used[staff_name] += worked
            if worked > 1e-9:
                log = task.work.setdefault(week, {})
                log[staff_name] = round(log.get(staff_name, 0) + worked, 6)
        now += step
        for staff_name, (key, speed, hours) in current.items():
            task = tasks[key][1]
            searching = task.keep_searching and task.extra_search < SEARCH_CAP_HOURS - 1e-9
            if task.effort_left <= 1e-9 and not searching:
                finish(staff_name, key, now)
    end_empty_tasks(now)
    return events


def finish_training(state):
    """Everyone in training this week comes back faster and pricier."""
    events = []
    for staff_name in sorted(state.training):
        staff = state.staff[staff_name]
        for skill in staff.skills:
            staff.skills[skill] = round(staff.skills[skill] + TRAINING_SPEED_GAIN, 6)
        staff.hourly_rate += TRAINING_RATE_RAISE
        staff.trainings += 1
        events.append(f"{staff_name} finished training: speed {max(staff.skills.values()):g}, "
                      f"${staff.hourly_rate:g}/h ({staff.trainings}/{MAX_TRAININGS} trainings)")
    return events


def advance_week(state, rng=None):
    """Play one week. Each person works their hours (40, or up to 50 on overtime) on the
    top ready task in their queue (see work_week for when a task unlocks). Only hours
    worked are paid, and hours past 40 cost 1.5x. Weddings falling this week are checked
    after the work (check_wedding). People in training do no work, draw
    no pay, and come back faster (and pricier). Overtime and training reset afterwards.
    A venue or catering search set to keep searching stays open past its effort, banking
    extra search hours (up to 40). When a search ends, its two options wait in
    state.pending_choices, and the next week can't be played until they're picked."""
    if state.pending_choices:
        raise ValueError(f"Pick an option for {', '.join(state.pending_choices)} first.")
    if state.pending_weddings:
        raise ValueError(f"Decide whether to postpone wedding {', '.join(state.pending_weddings)} first.")
    if state.pending_fixes:
        raise ValueError(f"Answer the fix prompt for wedding {', '.join(state.pending_fixes)} first.")
    if state.pending_tiers:
        raise ValueError(f"Pick a tier for {', '.join(state.pending_tiers)} first.")
    if offered_inquiries(state):
        raise ValueError(f"Accept or decline the offer for wedding "
                         f"{', '.join(i.id for i in offered_inquiries(state))} first.")
    events = work_week(state)
    events += finish_training(state)
    for wedding in state.weddings:
        if wedding.status == "planned" and wedding.wedding_week == state.week:
            if waiting_picks(state, wedding):
                state.held_checks.append(wedding.id)
                events.append(f"Wedding {wedding.id} is this week: it goes ahead once you make your picks.")
            else:
                events.extend(check_wedding(state, wedding))
    state.overtime.clear()
    state.training.clear()
    state.week += 1
    events.extend(open_inquiries(state))
    return events


# --- Gantt chart ------------------------------------------------------------------------

def forecast(state):
    """Where every queued task lands if the queues play out unchanged from this week on:
    this week's overtime and training count, later weeks are plain 40-hour weeks, and a
    wedding's unfinished tasks drop out after its wedding week. Runs on a copy, so the
    game itself never changes. Returns task key -> dict(work={week: {staff: hours}},
    finish=week or None)."""
    sim = copy.deepcopy(state)
    sim.pending_choices, sim.pending_tiers = [], []
    start = state.week
    for week in range(start, SEASON_WEEKS + 1):
        if not any(sim.queues.values()):
            break
        sim.week = week
        work_week(sim)
        finish_training(sim)
        sim.overtime.clear()
        sim.training.clear()
        for wedding in sim.weddings:
            if wedding.status == "planned" and wedding.wedding_week == week:
                for task in wedding.tasks:
                    if task.done_week is None:
                        task.closed = True
                        for queue in sim.queues.values():
                            if task_key(task) in queue:
                                queue.remove(task_key(task))
    out = {}
    for wedding in sim.weddings:
        for task in wedding.tasks:
            out[task_key(task)] = dict(
                work={w: h for w, h in task.work.items() if w >= start},
                finish=task.done_week if task.done_week is not None and task.done_week >= start
                else None)
    return out


def weeks_left_estimate(state, task):
    """Whole weeks the task still needs, at the assigned person's speed (or the default)."""
    if task.done_week is not None:
        return 0
    if task.assigned:
        speed = state.staff[task.assigned[0]].skills.get(task.skill, UNSKILLED_SPEED)
    else:
        speed = GANTT_ESTIMATE_SPEED
    hours = task.effort_left
    if task.keep_searching:
        hours += SEARCH_CAP_HOURS - task.extra_search
    return max(1, math.ceil(hours / (GANTT_ESTIMATE_HOURS * speed) - 1e-9))


def weeks_of_work(state, task):
    """Weeks of work the task still needs, as a fraction, at the assigned person's speed
    (or the default)."""
    if task.assigned:
        speed = state.staff[task.assigned[0]].skills.get(task.skill, UNSKILLED_SPEED)
    else:
        speed = GANTT_ESTIMATE_SPEED
    hours = task.effort_left
    if task.keep_searching:
        hours += SEARCH_CAP_HOURS - task.extra_search
    return max(hours / (GANTT_ESTIMATE_HOURS * speed), 1e-6)


def critical_path(state, wedding):
    """Slack in weeks for each unfinished task of a planned wedding: from the earliest week it
    can finish (dependencies first, starting this week) to the latest it may finish (its due
    week, and early enough for the tasks waiting on it). Time is counted in fractions of a
    week: with SAME_WEEK_START on, a task can start the moment its dependencies finish;
    with it off, only at the start of the next week. Returns task id
    -> dict(weeks_left, early_finish, slack, critical)."""
    if wedding.status != "planned":
        return {}
    tasks = {t.id: t for t in wedding.tasks}
    open_ids = [t.id for t in wedding.tasks if t.done_week is None and not t.closed]
    dur = {tid: weeks_of_work(state, tasks[tid]) for tid in open_ids}
    # A point in time is weeks since the season began: week w runs from w - 1 to w.
    early = {}

    def early_finish(tid):
        task = tasks[tid]
        if task.done_week is not None:
            return task.done_week
        if tid not in early:
            starts = [state.week - 1]
            for d in task.depends_on:
                ready = early_finish(d)
                starts.append(ready if SAME_WEEK_START else math.ceil(ready - 1e-9))
            early[tid] = max(starts) + dur[tid]
        return early[tid]

    late = {}

    def late_finish(tid):
        if tid not in late:
            limits = [due_week(tasks[tid], wedding)]
            for other in open_ids:
                if tid in tasks[other].depends_on:
                    latest_start = late_finish(other) - dur[other]
                    limits.append(latest_start if SAME_WEEK_START
                                  else math.floor(latest_start + 1e-9))
            late[tid] = min(limits)
        return late[tid]

    out = {}
    for tid in open_ids:
        finish_week = math.ceil(early_finish(tid) - 1e-9)
        slack = math.floor(late_finish(tid) - early_finish(tid) + 1e-9)
        out[tid] = dict(weeks_left=weeks_left_estimate(state, tasks[tid]),
                        early_finish=finish_week, slack=slack,
                        critical=slack <= GANTT_CRITICAL_SLACK_WEEKS)
    return out


def target_window(task, wedding):
    """The planned window: from the week after its last dependency is due to its own due week."""
    tasks = {t.id: t for t in wedding.tasks}
    due = due_week(task, wedding)
    start = max([1] + [due_week(tasks[d], wedding) + 1 for d in task.depends_on])
    return min(start, due), due
# --- New client inquiries ----------------------------------------------------------------

def open_inquiries(state):
    """Offers whose week has come show up, waiting for an answer. Returns log lines."""
    lines = []
    for inquiry in state.inquiries:
        if inquiry.status == "upcoming" and inquiry.arrive_week <= state.week:
            inquiry.status = "offered"
            lines.append(f"New client inquiry: wedding {inquiry.id} in week {inquiry.wedding_week}.")
    return lines

def find_inquiry(state, inquiry_id):
    for inquiry in state.inquiries:
        if inquiry.id == inquiry_id:
            return inquiry
    raise ValueError(f"No client inquiry called {inquiry_id}.")

def offered_inquiries(state):
    return [i for i in state.inquiries if i.status == "offered"]

def answer_inquiry(state, inquiry_id, accept):
    """Accept (the offer becomes a wedding with all its tasks) or decline (no penalty)."""
    inquiry = find_inquiry(state, inquiry_id)
    if inquiry.status != "offered":
        raise ValueError(f"Wedding {inquiry_id} has no offer waiting.")
    inquiry.status = "accepted" if accept else "declined"
    if accept:
        state.weddings.append(build_wedding(state.seed, inquiry.id, inquiry.wedding_week,
                                            inquiry.guests, inquiry.fee, inquiry.outdoor))
        return [f"Accepted wedding {inquiry.id} for week {inquiry.wedding_week}."]
    return [f"Declined wedding {inquiry.id}."]

def team_hours_per_week(state):
    """Work hours the whole team gets through in a normal week (speed x 40 each)."""
    return sum(max(s.skills.values()) * BASE_HOURS for s in state.staff.values())

def capacity_check(state, inquiry):
    """How the offer would load the team. For each week from now to the new wedding, the
    work due by then (open tasks of planned weddings, plus the new wedding's average
    effort) is set against the team's normal hours until then. Only weeks where the new
    wedding has work due count, so work already overdue elsewhere doesn't decide it alone.
    The busiest of those weeks decides the verdict: fits, tight or over."""
    per_week = team_hours_per_week(state)
    current = [(max(state.week, due_week(t, w)), t.effort_left) for w in state.weddings
               if w.status == "planned" for t in w.tasks if t.done_week is None]
    new = [(max(state.week, inquiry.wedding_week - lead), (low + high) / 2)
           for _id, _name, _skill, (low, high), _needs, lead, _req in TASKS]
    busiest = None
    for week in range(state.week, inquiry.wedding_week + 1):
        capacity = per_week * (week - state.week + 1)
        now = sum(e for due, e in current if due <= week)
        added = sum(e for due, e in new if due <= week)
        if not added:
            continue
        share = (now + added) / capacity
        if busiest is None or share > busiest["share"]:
            busiest = dict(week=week, capacity=round(capacity), current=round(now),
                           added=round(added), share=round(share, 3),
                           share_without=round(now / capacity, 3))
    if busiest["share"] > CAPACITY_OVER_SHARE:
        verdict = "over"
    elif busiest["share"] >= CAPACITY_TIGHT_SHARE:
        verdict = "tight"
    else:
        verdict = "fits"
    low = sum(effort[0] for _id, _name, _skill, effort, *_rest in TASKS)
    high = sum(effort[1] for _id, _name, _skill, effort, *_rest in TASKS)
    return dict(verdict=verdict, hours_low=low, hours_high=high, team_per_week=round(per_week),
                busiest=busiest)

def season_over(state):
    """Over after the last week, or sooner once every wedding is done, no offer is still to
    come or waiting, and no decision is open."""
    if state.week > SEASON_WEEKS:
        return True
    if any(w.status == "planned" for w in state.weddings):
        return False
    if any(i.status in ("upcoming", "offered") for i in state.inquiries):
        return False
    return not (state.pending_choices or state.pending_weddings or state.pending_fixes
                or state.pending_tiers or state.held_checks)
