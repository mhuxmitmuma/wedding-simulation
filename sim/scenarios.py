"""Every tunable number from the rules sheet, plus the staff, task and wedding lists."""
import random

from sim.models import Staff, Task, Wedding, GameState

# =============================================================================
#  TUNING KNOBS
#  Every number you might want to tweak lives here, grouped by system. Change a
#  value, rerun the game or the tests, and nothing in engine.py needs editing.
# =============================================================================

# --- Season ------------------------------------------------------------------
SEASON_WEEKS = 12               # weeks in the season (one turn each)

# --- Staff and weekly work -----------------------------------------------------
BASE_HOURS = 40                 # normal hours per person per week
UNSKILLED_SPEED = 0.5           # speed on a task whose skill a person doesn't have
SKILLS = ["planning", "venue", "catering", "design", "entertainment"]

# name, speed, rate ($/h). Speed is the same for every skill, as on the sheet.
STAFF = [
    ("Sam", 1.5, 60),           # senior planner
    ("Pat", 1.2, 45),           # planner
    ("Jo", 1.0, 30),            # junior planner
]

# --- Overtime ------------------------------------------------------------------
OVERTIME_MAX_HOURS = 50         # hours per week with overtime switched on
OVERTIME_PAY_MULT = 1.5         # hours over BASE_HOURS cost this times the rate

# --- Training ------------------------------------------------------------------
TRAINING_SPEED_GAIN = 0.1       # speed added to every skill per training
TRAINING_RATE_RAISE = 5         # $/h added to the rate per training
MAX_TRAININGS = 2               # trainings allowed per person

# --- Venue and catering choice (sheet section 3) ---------------------------------
QUALITY_SKILLS = ("venue", "catering")   # tasks that end in a two-option choice
SEARCH_BONUS_PER_HOUR = 0.025   # stars added per extra search progress-hour
SEARCH_BONUS_MAX = 1.0          # cap on that bonus; search stops itself once reached (40 h)
OPTION_BASE_STARS = 3.5         # centre of the nicer option's stars
OPTION_STAR_SWING = 0.5         # random swing either way on the nicer option
OPTION_STAR_GAP = (1, 2)        # the cheaper option is this many stars below (random in range)
NICE_STAR_RANGE = (2, 5)        # lowest and highest stars for the nicer option
CHEAP_STAR_RANGE = (1, 4)       # lowest and highest stars for the cheaper option
PRICE_SWING = 0.1               # prices vary up to this much either way (0.1 = +/-10%)
RUSH_PER_WEEK_LATE = 0.10       # price markup per week the search finishes late
RUSH_MAX = 0.30                 # cap on that markup
PRICE_PER_GUEST = {             # $ per guest, by stars 1 to 5
    "venue":    {1: 35, 2: 45, 3: 65, 4: 90, 5: 125},
    "catering": {1: 30, 2: 40, 3: 55, 4: 75, 5: 100},
}

# --- Tasks -----------------------------------------------------------------------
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

# --- Weddings ---------------------------------------------------------------------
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
        weddings.append(Wedding(id=wedding_id, fee=fee, wedding_week=week, tasks=tasks,
                                guests=guests))
    return GameState(weddings=weddings, staff=staff, week=1, seed=seed,
                     queues={name: [] for name in staff})


TASK_NAMES = {task_id: name for task_id, name, *_ in TASKS}
