from sim.models import Option
from sim.scenarios import (
    rng_for, UNSKILLED_SPEED,
    BASE_HOURS, OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT,
    TRAINING_SPEED_GAIN, TRAINING_RATE_RAISE, MAX_TRAININGS,
    QUALITY_SKILLS, SEARCH_BONUS_PER_HOUR, SEARCH_BONUS_MAX, OPTION_BASE_STARS, OPTION_STAR_SWING,
    OPTION_STAR_GAP, NICE_STAR_RANGE, CHEAP_STAR_RANGE, PRICE_SWING, RUSH_PER_WEEK_LATE, RUSH_MAX,
    PRICE_PER_GUEST,
)
SEARCH_CAP_HOURS = SEARCH_BONUS_MAX / SEARCH_BONUS_PER_HOUR   # extra search stops here (40)

def is_ready(task, wedding):
    done = {t.id for t in wedding.tasks if t.done_week is not None}
    return task.done_week is None and all(d in done for d in task.depends_on)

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
    """Fee minus everything spent on the wedding so far: (dollars, share of the fee)."""
    amount = wedding.fee - wedding.spent
    return amount, amount / wedding.fee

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
    if task.skill not in QUALITY_SKILLS:
        raise ValueError("Only venue and catering searches can keep searching.")
    if task.done_week is not None:
        raise ValueError(f"{key} is already done.")
    task.keep_searching = on

def search_bonus(extra_search):
    return min(SEARCH_BONUS_MAX, SEARCH_BONUS_PER_HOUR * extra_search)

def rush_markup(task, wedding):
    """1.0 on time; +10% for each week the search finished late, up to +30%."""
    weeks_late = max(0, task.done_week - (wedding.wedding_week - task.lead))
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
    worked are paid, and hours past 40 cost 1.5x. People in training do no work, draw
    no pay, and come back faster (and pricier). Overtime and training reset afterwards.
    A venue or catering search set to keep searching stays open past its effort, banking
    extra search hours (up to 40). When a search ends, its two options wait in
    state.pending_choices, and the next week can't be played until they're picked."""
    if state.pending_choices:
        raise ValueError(f"Pick an option for {', '.join(state.pending_choices)} first.")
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
                if task.skill in QUALITY_SKILLS:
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
    state.overtime.clear()
    state.training.clear()
    state.week += 1
    return events
