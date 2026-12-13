"""Terminal version of the game: show the week, take assignments, advance.

Run from the repo root with:  python -m sim.cli
"""
import random

from sim.models import Staff, Task, Wedding, GameState
from sim.engine import advance_week, is_ready


def demo_state(seed=1):
    """A tiny game to play with: two staff, one wedding, five tasks."""
    rng = random.Random(seed)
    tasks = [
        Task(id="venue", wedding_id="w1", skill="venue", effort_range=(40, 80), depends_on=[]),
        Task(id="catering", wedding_id="w1", skill="catering", effort_range=(40, 60), depends_on=["venue"]),
        Task(id="invites", wedding_id="w1", skill="design", effort_range=(20, 40), depends_on=[]),
        Task(id="flowers", wedding_id="w1", skill="design", effort_range=(20, 40), depends_on=["venue"]),
        Task(id="seating", wedding_id="w1", skill="design", effort_range=(10, 20), depends_on=["catering", "invites"]),
    ]
    for task in tasks:
        task.effort_left = rng.randint(*task.effort_range)
    wedding = Wedding(id="w1", fee=10_000, wedding_week=8, tasks=tasks)
    staff = {
        "Ana": Staff(name="Ana", hourly_rate=25, skills={"venue": 1.2, "catering": 0.8}),
        "Ben": Staff(name="Ben", hourly_rate=20, skills={"design": 1.0}),
    }
    return GameState(weddings=[wedding], staff=staff, week=1, seed=seed)


def find_task(state, task_id):
    for wedding in state.weddings:
        for task in wedding.tasks:
            if task.id == task_id:
                return wedding, task
    return None, None


def current_task(state, name):
    """The unfinished task this staff member is on, or None."""
    for wedding in state.weddings:
        for task in wedding.tasks:
            if task.done_week is None and name in task.assigned:
                return task
    return None


def print_status(state):
    print(f"\n=== Week {state.week} ===")
    for wedding in state.weddings:
        print(f"{wedding.id}: wedding in week {wedding.wedding_week}, "
              f"fee ${wedding.fee:,.0f}, spent ${wedding.spent:,.0f}")
        for task in wedding.tasks:
            if task.done_week is not None:
                status = f"done (week {task.done_week})"
            elif is_ready(task, wedding):
                status = f"{task.effort_left:g} effort left"
            else:
                status = f"waiting on {', '.join(task.depends_on)}"
            who = ", ".join(task.assigned) or "-"
            print(f"  {task.id:<10} {task.skill:<9} {status:<30} staff: {who}")
    print("Staff:", ", ".join(
        f"{s.name} (${s.hourly_rate:g}/h, {s.skills})" for s in state.staff.values()))


HELP = """Commands:
  assign <staff> <task>    put a staff member on a task
  unassign <staff> <task>  take them off it
  next                     play the week
  quit                     stop"""


def handle(state, line):
    """Run one command. Returns False when the player wants to quit."""
    parts = line.split()
    if not parts:
        return True
    cmd = parts[0].lower()
    if cmd == "quit":
        return False
    if cmd == "next":
        events = advance_week(state, random.Random(state.seed + state.week))
        for event in events or ["Nothing finished this week."]:
            print(" *", event)
        return True
    if cmd in ("assign", "unassign") and len(parts) == 3:
        name, task_id = parts[1], parts[2]
        wedding, task = find_task(state, task_id)
        if name not in state.staff:
            print(f"No staff member called {name}.")
        elif task is None:
            print(f"No task called {task_id}.")
        elif cmd == "assign":
            if task.done_week is not None:
                print(f"{task_id} is already done.")
            elif name in task.assigned:
                print(f"{name} is already on {task_id}.")
            elif task.assigned:
                print(f"{task_id} already has {task.assigned[0]}. One person per task.")
            elif current_task(state, name):
                print(f"{name} is already on {current_task(state, name).id}. "
                      f"Unassign them first.")
            else:
                task.assigned.append(name)
                if not is_ready(task, wedding):
                    print(f"Note: {task_id} is still waiting on earlier tasks, "
                          f"so {name} won't make progress yet.")
        elif name in task.assigned:
            task.assigned.remove(name)
        else:
            print(f"{name} isn't on {task_id}.")
        return True
    print(HELP)
    return True


def main():
    state = demo_state()
    print(HELP)
    while True:
        print_status(state)
        try:
            line = input("> ")
        except EOFError:
            break
        if not handle(state, line):
            break


if __name__ == "__main__":
    main()
