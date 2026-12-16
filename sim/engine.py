from sim.models import Option, Problem, Day
from sim.scenarios import (
    rng_for, UNSKILLED_SPEED,
    BASE_HOURS, OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT,
    TRAINING_SPEED_GAIN, TRAINING_RATE_RAISE, MAX_TRAININGS,
    SEARCH_BONUS_PER_HOUR, SEARCH_BONUS_MAX, OPTION_BASE_STARS, OPTION_STAR_SWING,
    OPTION_STAR_GAP, NICE_STAR_RANGE, CHEAP_STAR_RANGE, PRICE_SWING, RUSH_PER_WEEK_LATE, RUSH_MAX,
    PRICE_PER_GUEST, SEASON_WEEKS,
    POSTPONE_FEE_SHARE, MAX_POSTPONEMENTS, FAILED_FEE_SHARE, POSTPONE_HAPPINESS,
    SEGMENTS, PROBLEM_TEXT, EARLY_WEEKS, PROBLEM_CHANCE_EARLY, PROBLEM_CHANCE_ON_TIME,
    PROBLEM_CHANCE_PER_WEEK_LATE, PROBLEM_CHANCE_LATE_CAP, PROBLEM_CHANCE_UNFINISHED,
    RUN_SHEET_TASK, RUN_SHEET_PENALTY, FIX_COST_MIN, FIX_COST_SHARE,
    FIX_SUCCESS_FINISHED, FIX_SUCCESS_UNFINISHED,
    REQUIRED_ON_TIME_POINTS, OPTIONAL_ON_TIME_POINTS, LATE_POINTS_SHARE,
    QUALITY_POINTS_PER_STAR, LOOK_TASKS, LOOK_POINTS_IF_DONE,
    DAY_POINTS_START, UNFIXED_PROBLEM_PENALTY, FIXED_PROBLEM_PENALTY,
    HAPPINESS_MIN, HAPPINESS_MAX, HAPPINESS_LABELS, TASK_NAMES,
)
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

def problem_chance(task, wedding):
    """Odds that a linked task causes a problem, before the run sheet penalty."""
    if task.done_week is None:
        return PROBLEM_CHANCE_UNFINISHED
    weeks_early = due_week(task, wedding) - task.done_week
    if weeks_early >= EARLY_WEEKS:
        return PROBLEM_CHANCE_EARLY
    if weeks_early >= 0:
        return PROBLEM_CHANCE_ON_TIME
    return min(PROBLEM_CHANCE_LATE_CAP,
               PROBLEM_CHANCE_ON_TIME + PROBLEM_CHANCE_PER_WEEK_LATE * -weeks_early)

def run_sheet_trouble(wedding):
    """True if the run sheet is late or never finished: every other segment gets riskier."""
    sheet = find_task_by_id(wedding, RUN_SHEET_TASK)
    return sheet is not None and (sheet.done_week is None or is_late(sheet, wedding))

def fix_cost(task):
    """At least FIX_COST_MIN, or FIX_COST_SHARE of what the task's vendor cost."""
    return round(max(FIX_COST_MIN, FIX_COST_SHARE * (task.price or 0)))

def roll_problems(state, wedding):
    """Roll every linked task once, segment by segment, from the wedding's own day generator.
    Rolling them all up front means the player's fix answers never shift a later roll."""
    rng = rng_for(state.seed, wedding.id, "day")
    penalty = RUN_SHEET_PENALTY if run_sheet_trouble(wedding) else 0
    problems = []
    for index, (hour, _name, linked) in enumerate(SEGMENTS):
        for task_id in linked:
            task = find_task_by_id(wedding, task_id)
            if task is None:
                continue
            chance = problem_chance(task, wedding)
            if task_id != RUN_SHEET_TASK:
                chance += penalty
            if rng.random() < min(1.0, chance):
                never = task.done_week is None
                problems.append(Problem(
                    task_id=task_id, segment=index, hour=hour, fix_cost=fix_cost(task),
                    fix_chance=FIX_SUCCESS_UNFINISHED if never else FIX_SUCCESS_FINISHED,
                    unfinished=never))
    return problems

def start_day(state, wedding):
    """The wedding goes ahead: close its tasks, roll the day's problems and play until the
    first fix prompt (or the end). Returns log lines."""
    close_wedding(state, wedding, "held")
    wedding.day = Day(problems=roll_problems(state, wedding))
    return play_day(state, wedding)

def describe_problem(problem):
    done_text, never_text = PROBLEM_TEXT.get(problem.task_id, ("Something went wrong.",) * 2)
    return never_text if problem.unfinished else done_text

def play_day(state, wedding):
    """Play segments in order. At the next unanswered problem, stop and wait in
    state.pending_fixes (answer with answer_fix). Returns log lines."""
    day = wedding.day
    events = []
    while day.segment < len(SEGMENTS):
        hour, name, _linked = SEGMENTS[day.segment]
        if not day.announced:
            events.append(f"{hour}:00 {name}")
            day.announced = True
        problem = next((p for p in day.problems
                        if p.segment == day.segment and p.paid is None), None)
        if problem:
            day.pending = problem
            state.pending_fixes.append(wedding.id)
            events.append(f"  Problem with {problem.task_id} {TASK_NAMES[problem.task_id]}: "
                          f"{describe_problem(problem)}")
            return events
        day.segment += 1
        day.announced = False
    day.done = True
    score = happiness(wedding)
    events.append(f"Wedding {wedding.id} is over. Happiness {score['total']:g} ({score['label']}).")
    return events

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
        rng = rng_for(state.seed, wedding.id, f"fix:{problem.task_id}")
        problem.fixed = rng.random() < problem.fix_chance
        line = (f"  Paid ${problem.fix_cost:,.0f}: "
                + ("fixed." if problem.fixed else "the fix didn't work."))
    else:
        line = "  Left unfixed."
    return [line] + play_day(state, wedding)

# --- Happiness -------------------------------------------------------------------------

def happiness_label(total):
    return next(label for cutoff, label in HAPPINESS_LABELS if total >= cutoff)

def happiness_max(wedding):
    """Most points each part can give this wedding, for showing '12 / 16' style scores."""
    return dict(
        on_time=sum(REQUIRED_ON_TIME_POINTS if t.required else OPTIONAL_ON_TIME_POINTS
                    for t in wedding.tasks),
        quality=sum(5 * QUALITY_POINTS_PER_STAR for t in wedding.tasks if t.has_options),
        look=sum(LOOK_POINTS_IF_DONE for t in wedding.tasks if t.id in LOOK_TASKS),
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
    look = sum(LOOK_POINTS_IF_DONE for t in wedding.tasks
               if t.id in LOOK_TASKS and t.done_week is not None)
    problems = wedding.day.problems if wedding.day else []
    answered = [p for p in problems if p.paid is not None]
    fixed = sum(1 for p in answered if p.fixed)
    unfixed = len(answered) - fixed
    day = max(0, DAY_POINTS_START - UNFIXED_PROBLEM_PENALTY * unfixed
              - FIXED_PROBLEM_PENALTY * fixed)
    postponed = POSTPONE_HAPPINESS * wedding.postponements
    total = clamp(on_time + quality + look + day + postponed, HAPPINESS_MIN, HAPPINESS_MAX)
    return dict(on_time=on_time, quality=quality, look=look, day=day, postponed=postponed,
                total=total, label=happiness_label(total))

def round_half_up(x):
    return int(x + 0.5)

def clamp(x, lo, hi):
    return min(hi, max(lo, x))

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

def advance_week(state, rng=None):
    """Play one week. Each person works their hours (40, or up to 50 on overtime) down
    their queue, skipping tasks that weren't ready at the start of the week. Only hours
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
    events = []
    ready = {task_key(t) for w in state.weddings for t in w.tasks if is_ready(t, w)}
    for staff_name, queue in state.queues.items():
        staff = state.staff[staff_name]
        if staff_name in state.training:
            continue
        hours_left = OVERTIME_MAX_HOURS if staff_name in state.overtime else BASE_HOURS
        hours_used = 0
        for key in list(queue):
            if key not in ready:
                continue
            wedding, task = find_task(state, key)
            need = task.effort_left
            if task.keep_searching:
                need += SEARCH_CAP_HOURS - task.extra_search
            if need > 1e-9 and hours_left <= 0:
                continue                 # a stopped search with nothing left still ends below
            speed = staff.skills.get(task.skill, UNSKILLED_SPEED)
            worked = min(hours_left, need / speed)
            progress = worked * speed
            into_effort = min(progress, task.effort_left)
            task.effort_left -= into_effort
            if task.keep_searching:      # only a search that's switched on banks extra hours
                task.extra_search = min(SEARCH_CAP_HOURS,
                                        round(task.extra_search + progress - into_effort, 6))
            regular = max(0, min(worked, BASE_HOURS - hours_used))
            wedding.spent += (regular + (worked - regular) * OVERTIME_PAY_MULT) * staff.hourly_rate
            hours_used += worked
            hours_left -= worked
            searching = task.keep_searching and task.extra_search < SEARCH_CAP_HOURS - 1e-9
            if task.effort_left <= 1e-9 and not searching:
                task.effort_left = 0
                task.keep_searching = False
                task.done_week = state.week
                task.assigned = []
                queue.remove(key)
                msg = f"{wedding.id}: {task.id} finished in week {state.week}"
                if task.has_options:
                    task.options = roll_options(task, wedding,
                                                rng_for(state.seed, wedding.id, f"options:{task.id}"))
                    state.pending_choices.append(key)
                    if task.extra_search:
                        msg += f" after {task.extra_search:g} extra search hours"
                    msg += f". Options: {format_options(task)}"
                events.append(msg)
    for staff_name in sorted(state.training):
        staff = state.staff[staff_name]
        for skill in staff.skills:
            staff.skills[skill] = round(staff.skills[skill] + TRAINING_SPEED_GAIN, 6)
        staff.hourly_rate += TRAINING_RATE_RAISE
        staff.trainings += 1
        events.append(f"{staff_name} finished training: speed {max(staff.skills.values()):g}, "
                      f"${staff.hourly_rate:g}/h ({staff.trainings}/{MAX_TRAININGS} trainings)")
    for wedding in state.weddings:
        if wedding.status == "planned" and wedding.wedding_week == state.week:
            events.extend(check_wedding(state, wedding))
    state.overtime.clear()
    state.training.clear()
    state.week += 1
    return events
