hours = 40  # (tune)

def is_ready(task, wedding):
    done = {t.id for t in wedding.tasks if t.done_week is not None}
    return task.done_week is None and all(d in done for d in task.depends_on)

def advance_week(state, rng):
    events = []
    for wedding in state.weddings:
        ready = [t for t in wedding.tasks if is_ready(t, wedding)]  # decided before any work this week
        for task in ready:
            if not task.assigned:
                continue
            for staff_name in task.assigned:
                staff = state.staff[staff_name]
                speed = staff.skills.get(task.skill, 0.5)
                task.effort_left -= hours * speed
                wedding.spent += hours * staff.hourly_rate
            if task.effort_left <= 0:
                task.done_week = state.week
                task.assigned = []
                events.append(f"{wedding.id}: {task.id} finished in week {state.week}")
    state.week += 1
    return events