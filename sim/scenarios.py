"""Every tunable number from the rules sheet, plus the wedding list."""
import random

from sim.models import Staff, Task, Wedding, GameState

SEASON_WEEKS = 12            # (tune)
TIER_BASE = {"Budget": 2, "Standard": 3, "Premium": 4}   # (tune)
MAX_WEEKS_EARLY = 2          # (tune) cap on the star bonus for finishing early
STAR_STEP = 0.5              # (tune) stars gained per week early, lost per week late

BASE_HOURS = 40             # (tune) normal hours per person per week
OVERTIME_MAX_HOURS = 50     # (tune) hours per week with overtime switched on
OVERTIME_PAY_MULT = 1.5     # (tune) hours over BASE_HOURS cost this times the rate
TRAINING_SPEED_GAIN = 0.1   # (tune) speed added to every skill per training
TRAINING_RATE_RAISE = 5     # (tune) $/h added to the rate per training
MAX_TRAININGS = 2           # (tune) trainings allowed per person

SKILLS = ["planning", "venue", "catering", "design", "entertainment"]

# name, speed, rate ($/h). Speed is the same for every skill, as on the sheet.
STAFF = [
    ("Sam", 1.5, 60),        # senior planner
    ("Pat", 1.2, 45),        # planner
    ("Jo", 1.0, 30),         # junior planner
]

# id, name, skill, effort range, depends on, lead weeks
TASKS = [
    ("T1", "Client brief", "planning", (6, 10), [], 5),
    ("T2", "Venue search and booking", "venue", (20, 40), ["T1"], 4),
    ("T3", "Catering and tasting", "catering", (15, 30), ["T2"], 3),
    ("T4", "Invitations", "design", (8, 16), ["T2"], 3),
    ("T5", "Decor and florals", "design", (10, 20), ["T2"], 2),
    ("T6", "Music and entertainment", "entertainment", (6, 12), ["T2"], 2),
    ("T7", "Day-of run sheet", "planning", (8, 14), ["T3", "T5", "T6"], 1),
    ("T8", "Final confirmations", "planning", (4, 8), ["T7"], 0),
]

# id, wedding week, guests, fee
WEDDINGS = [
    ("A", 6, 80, 24_000),
    ("B", 9, 150, 36_000),
]


def rng_for(seed, wedding_id, purpose):
    """A separate generator for each wedding and purpose, so one roll never shifts another."""
    return random.Random(f"{seed}:{wedding_id}:{purpose}")


def build_state(seed=1):
    """Both sheet weddings sharing one staff list, with effort rolled from the seed."""
    staff = {name: Staff(name=name, hourly_rate=rate, skills={s: speed for s in SKILLS})
             for name, speed, rate in STAFF}
    weddings = []
    for wedding_id, week, guests, fee in WEDDINGS:
        rng = rng_for(seed, wedding_id, "effort")
        tasks = []
        for task_id, _name, skill, effort, needs, lead in TASKS:
            tasks.append(Task(id=task_id, wedding_id=wedding_id, skill=skill,
                              effort_range=effort, depends_on=list(needs),
                              effort_left=rng.randint(*effort), lead=lead))
        weddings.append(Wedding(id=wedding_id, fee=fee, wedding_week=week, tasks=tasks))
    return GameState(weddings=weddings, staff=staff, week=1, seed=seed,
                     queues={name: [] for name in staff})


TASK_NAMES = {task_id: name for task_id, name, *_ in TASKS}
