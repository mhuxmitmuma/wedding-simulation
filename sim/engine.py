from sim.scenarios import TIER_BASE, MAX_WEEKS_EARLY, STAR_STEP, rng_for

hours = 40  # (tune)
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
    """Play one week. Each person works their 40 hours down their queue, skipping
    tasks that weren't ready at the start of the week. Only hours worked are paid."""
    events = []
    ready = {task_key(t) for w in state.weddings for t in w.tasks if is_ready(t, w)}
    for staff_name, queue in state.queues.items():
        staff = state.staff[staff_name]
        hours_left = hours
        for key in list(queue):
            if hours_left <= 0:
                break
            if key not in ready:
                continue
            wedding, task = find_task(state, key)
            speed = staff.skills.get(task.skill, 0.5)
            worked = min(hours_left, task.effort_left / speed)
            task.effort_left -= worked * speed
            wedding.spent += worked * staff.hourly_rate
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
    state.week += 1
    return events
