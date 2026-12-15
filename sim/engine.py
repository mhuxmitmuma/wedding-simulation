from sim.scenarios import (TIER_BASE, MAX_WEEKS_EARLY, STAR_STEP, rng_for,
                           BASE_HOURS, OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT,
                           TRAINING_SPEED_GAIN, TRAINING_RATE_RAISE, MAX_TRAININGS)
QUALITY_SKILLS = ("venue", "catering")   # only these tasks get stars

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

def round_half_up(x):
    return int(x + 0.5)

def roll_stars(task, wedding, rng):
    """1 to 5 stars: tier sets the base, finishing early helps, finishing late hurts."""
    due = wedding.wedding_week - task.lead
    weeks_early = min(MAX_WEEKS_EARLY, max(0, due - task.done_week))
    weeks_late = max(0, task.done_week - due)
    expected = TIER_BASE[task.tier] + STAR_STEP * weeks_early - STAR_STEP * weeks_late
    expected = min(5, max(1, expected))
    return min(5, max(1, round_half_up(expected + rng.uniform(-1, 1))))

def advance_week(state, rng=None):
    """Play one week. Each person works their hours (40, or up to 50 on overtime) down
    their queue, skipping tasks that weren't ready at the start of the week. Only hours
    worked are paid, and hours past 40 cost 1.5x. People in training do no work, draw
    no pay, and come back faster (and pricier). Overtime and training reset afterwards."""
    events = []
    ready = {task_key(t) for w in state.weddings for t in w.tasks if is_ready(t, w)}
    for staff_name, queue in state.queues.items():
        staff = state.staff[staff_name]
        if staff_name in state.training:
            continue
        hours_left = OVERTIME_MAX_HOURS if staff_name in state.overtime else BASE_HOURS
        hours_used = 0
        for key in list(queue):
            if hours_left <= 0:
                break
            if key not in ready:
                continue
            wedding, task = find_task(state, key)
            speed = staff.skills.get(task.skill, 0.5)
            worked = min(hours_left, task.effort_left / speed)
            task.effort_left -= worked * speed
            regular = max(0, min(worked, BASE_HOURS - hours_used))
            wedding.spent += (regular + (worked - regular) * OVERTIME_PAY_MULT) * staff.hourly_rate
            hours_used += worked
            hours_left -= worked
            if task.effort_left <= 1e-9:
                task.effort_left = 0
                task.done_week = state.week
                task.assigned = []
                queue.remove(key)
                msg = f"{wedding.id}: {task.id} finished in week {state.week}"
                if task.skill in QUALITY_SKILLS:
                    task.stars = roll_stars(task, wedding, rng_for(state.seed, wedding.id, f"stars:{task.id}"))
                    msg += f", {task.stars} stars"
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
