"""Terminal version of the game: show the week, take queue changes, advance.

Run from the repo root with:  python -m sim.cli
"""
from sim.engine import advance_week, is_ready, find_task, queue_task, unqueue_task, QUALITY_SKILLS
from sim.scenarios import build_state, SEASON_WEEKS, TASK_NAMES, TIER_BASE


def print_status(state):
    if state.week > SEASON_WEEKS:
        print("\n=== Season over ===")
    else:
        print(f"\n=== Week {state.week} of {SEASON_WEEKS} ===")
    for wedding in state.weddings:
        print(f"Wedding {wedding.id}: week {wedding.wedding_week}, "
              f"fee ${wedding.fee:,.0f}, spent ${wedding.spent:,.0f}")
        for task in wedding.tasks:
            due = wedding.wedding_week - task.lead
            if task.done_week is not None:
                status = f"done week {task.done_week}"
                if task.done_week > due:
                    status += " (late)"
            elif is_ready(task, wedding):
                status = f"{task.effort_left:g}h left"
                if state.week > due:
                    status += " (late)"
            else:
                status = f"waiting on {', '.join(task.depends_on)}"
            extra = ""
            if task.skill in QUALITY_SKILLS:
                extra = f"  {task.tier}" + (f", {task.stars} stars" if task.stars else "")
            who = ", ".join(task.assigned) or "-"
            print(f"  {wedding.id}:{task.id:<3} {TASK_NAMES[task.id]:<25} due wk {due:<3}"
                  f"{status:<24} {who:<4}{extra}")
    for name, staff in state.staff.items():
        speed = max(staff.skills.values())
        queue = " > ".join(state.queues.get(name, [])) or "(empty)"
        print(f"  {name} (speed {speed:g}, ${staff.hourly_rate:g}/h): {queue}")


HELP = """Commands:
  queue <staff> <task>    add a task to the end of someone's queue, e.g. queue Sam A:T1
  unqueue <staff> <task>  take it out of their queue
  tier <task> <tier>      set venue or catering spend: Budget, Standard or Premium
  next                    play the week
  quit                    stop"""


def handle(state, line):
    """Run one command. Returns False when the player wants to quit."""
    parts = line.split()
    if not parts:
        return True
    cmd = parts[0].lower()
    if cmd == "quit":
        return False
    if cmd == "next":
        for event in advance_week(state) or ["Nothing finished this week."]:
            print(" *", event)
        return True
    if cmd in ("queue", "unqueue") and len(parts) == 3:
        name, key = parts[1], parts[2].upper()
        if name not in state.staff:
            print(f"No staff member called {name}.")
            return True
        try:
            (queue_task if cmd == "queue" else unqueue_task)(state, name, key)
        except ValueError as err:
            print(err)
        return True
    if cmd == "tier" and len(parts) == 3:
        key, tier = parts[1].upper(), parts[2].capitalize()
        wedding, task = find_task(state, key)
        if task is None:
            print(f"No task called {key}.")
        elif task.skill not in QUALITY_SKILLS:
            print("Only venue and catering have a spend tier.")
        elif tier not in TIER_BASE:
            print(f"Tier must be one of {', '.join(TIER_BASE)}.")
        elif task.done_week is not None:
            print(f"{key} is already done, so its tier is fixed.")
        else:
            task.tier = tier
        return True
    print(HELP)
    return True


def main():
    state = build_state()
    print(HELP)
    while state.week <= SEASON_WEEKS:
        print_status(state)
        try:
            line = input("> ")
        except EOFError:
            break
        if not handle(state, line):
            break
    else:
        print_status(state)


if __name__ == "__main__":
    main()
