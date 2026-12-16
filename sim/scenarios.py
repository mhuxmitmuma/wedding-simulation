"""Every tunable number from the rules sheet, plus the staff, task and wedding lists."""
import math
import random

from sim.models import Staff, Task, Wedding, GameState, Inquiry

# =============================================================================
#  TUNING KNOBS
#  Every number you might want to tweak lives here, grouped by system. Change a
#  value, rerun the game or the tests, and nothing in engine.py needs editing.
# =============================================================================

# --- Season ------------------------------------------------------------------
SEASON_WEEKS = 12               # weeks in the season (one turn each)

# --- Staff and weekly work -----------------------------------------------------
BASE_HOURS = 40                 # normal hours per person per week
SAME_WEEK_START = True          # True: a task can start the moment its last dependency finishes,
                                # midweek, using the hours left that week. False: it waits for next week.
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

# --- Rushing a task (crashing) ------------------------------------------------------
# Rush an assigned task to cut the time it still needs. You pay for the hours it saves, at a
# premium on the assigned person's rate, charged at once. Each task can be rushed this many times.
RUSH_TIME_CUT = 0.5             # share of the remaining hours that rushing removes (0.5 = half)
RUSH_PAY_MULT = 2.0             # the hours saved are paid at this times the assigned person's rate
RUSHES_PER_TASK = 1             # how many times one task can be rushed

# --- Venue and catering choice (sheet section 3) ---------------------------------
OPTION_TASKS = ("T3", "T5")     # venue and catering searches: end in a two-option choice
SEARCH_BONUS_PER_HOUR = 0.025   # stars added per extra search progress-hour
SEARCH_BONUS_MAX = 1.0          # cap on that bonus; search stops itself once reached (40 h)
OPTION_BASE_STARS = 3.5         # centre of the nicer option's stars
OPTION_STAR_SWING = 0.5         # random swing either way on the nicer option
OPTION_STAR_GAP = (1, 2)        # the cheaper option is this many stars below (random in range)
NICE_STAR_RANGE = (2, 5)        # lowest and highest stars for the nicer option
CHEAP_STAR_RANGE = (1, 4)       # lowest and highest stars for the cheaper option
PRICE_SWING = 0.1               # prices vary up to this much either way (0.1 = +/-10%)
LATE_SEARCH_MARKUP_PER_WEEK = 0.10   # option price markup per week a venue or catering search finishes late
LATE_SEARCH_MARKUP_MAX = 0.30       # cap on that markup (not the Rush button: see RUSH_* above)
PRICE_PER_GUEST = {             # $ per guest, by stars 1 to 5, keyed by the task's skill
    "venue":    {1: 35, 2: 45, 3: 65, 4: 90, 5: 125},
    "catering": {1: 30, 2: 40, 3: 55, 4: 75, 5: 100},
}

# --- Wedding check and postponing (end of the wedding week) ---------------------------
POSTPONE_FEE_SHARE = 0.10       # cost of each postponed week, as a share of the fee
POSTPONE_HAPPINESS = -5         # happiness per postponed week, taken off the total
MAX_POSTPONEMENTS = 2           # postponements allowed per wedding; never past SEASON_WEEKS
FAILED_FEE_SHARE = 0.0          # share of the fee kept when a wedding fails (0 = no fee)

# --- Wedding day (sheet section 5) -------------------------------------------------
# Problems on the day come only from planning gaps: a linked task that was never finished,
# finished late, or booked at the Budget tier. A task finished on time at Standard or better
# never causes a problem. On top of that, at most one random event (rain, DJ, officiant) can
# happen per wedding. The day shows as one summary; only the worst problems ask you to pay.
DAY_START_HOUR = 12             # first hour of the day (24-hour clock)
DAY_END_HOUR = 23               # last hour of the day
SEGMENTS = [                    # hour, segment, linked tasks
    (12, "Setup", ["T7", "T12"]),
    (14, "Guests arrive", ["T2", "T6"]),
    (15, "Ceremony", ["T3", "T4", "T9"]),
    (17, "Dinner", ["T5", "T10"]),
    (19, "Speeches and toasts", ["T11"]),
    (20, "Dancing", ["T8"]),
    (23, "Wrap-up", []),
]
PROBLEM_TEXT = {                # task: (what goes wrong if it was done, if it was never done)
    "T2":  ("Some guests on the list never got a seat card.", "Nobody is sure who was invited."),
    "T3":  ("The venue double-booked the ceremony room.", "The venue isn't ready."),
    "T4":  ("The officiant has the wrong license paperwork.", "There's no officiant."),
    "T5":  ("The caterer is short on staff.", "The caterer isn't ready."),
    "T6":  ("Invitations went out with the wrong time.", "Invitations never went out."),
    "T7":  ("The florist delivered half the order.", "There are no decorations."),
    "T8":  ("The band's sound system won't work.", "There's no music."),
    "T9":  ("The photographer went to the wrong venue.", "There's no photographer."),
    "T10": ("The caterer prepared for the wrong number of guests.", "The caterer never got a headcount."),
    "T11": ("The run sheet has the speeches in the wrong order.", "There's no run sheet."),
    "T12": ("A vendor never got the final confirmation.", "No vendor was confirmed."),
}
PROBLEM_CHANCE_UNFINISHED = 1.0 # odds for a linked task never finished
PROBLEM_CHANCE_LATE_1_WEEK = 0.35   # odds for a task finished 1 week late
PROBLEM_CHANCE_LATE_2_WEEKS = 0.70  # odds for a task finished 2 or more weeks late
PROBLEM_CHANCE_BUDGET_TIER = 0.25   # odds for decor or music booked at this tier
BUDGET_TIER = "Budget"          # the tier that counts as a planning gap
RUN_SHEET_TASK = "T11"          # if this is late or unfinished, other gaps get riskier
RUN_SHEET_PENALTY = 0.10        # added to the odds of every OTHER task that already has a gap
MAX_RANDOM_EVENTS = 1           # random events (risks) per wedding, covered or not; the earliest hit counts
MAX_FIX_PROMPTS = 2             # pay-to-fix decisions per wedding, for the most damaging problems
STAFF_HANDLED_PENALTY = 3       # day points lost per problem past MAX_FIX_PROMPTS (staff handle it on site)
PROMPT_ORDER = ["unfinished", "risk", "late", "budget"]   # most damaging first; ties go to the dearer fix
FIX_COST_MIN = 500              # lowest fix cost for a task problem
FIX_COST_SHARE = 0.5            # fix cost as a share of the task's vendor cost
FIX_SUCCESS_FINISHED = 0.8      # chance a fix works if the task was finished (late or not)
FIX_SUCCESS_UNFINISHED = 0.4    # chance a fix works if the task was never finished

# --- Risk purchases (sheet section 5) ----------------------------------------------
# Day-of risks roll once each when the day starts, from their own generator. A bought cover
# stops the risk: if it would have hit, the log says the cover paid off. An uncovered hit
# uses the same fix prompt as a task problem and counts the same in happiness.
# id: name, cover bought, odds, hour, fix cost, fix success, base price, outdoor only, text
RISKS = {
    "rain": dict(name="Rain", cover="Tent", odds=0.40, hour=15, fix_cost=3_000,
                 fix_chance=0.70, price=800, outdoor_only=True,
                 text="Rain starts as the ceremony begins.",
                 covered_text="Rain at {hour}:00. The tent kept everyone dry."),
    "dj": dict(name="DJ cancels", cover="Backup DJ", odds=0.10, hour=20, fix_cost=1_500,
               fix_chance=0.50, price=300, outdoor_only=False,
               text="The DJ cancelled an hour before dancing.",
               covered_text="The DJ cancelled at {hour}:00. The backup DJ stepped in."),
    "officiant": dict(name="Officiant runs late", cover="Backup officiant", odds=0.10, hour=15,
                      fix_cost=500, fix_chance=0.60, price=150, outdoor_only=False,
                      text="The officiant is stuck in traffic.",
                      covered_text="The officiant ran late at {hour}:00. The backup officiant took over."),
    # Power cut (8%, 18:00, fix $2,000 at 60%, generator $400) is on the sheet but left out for now.
}
BACKUP_VENDORS = "vendors"      # id of the backup vendor list purchase
BACKUP_VENDOR_PRICE = 400       # base price of the backup vendor list
BACKUP_VENDOR_FIX_MULT = 0.5    # task-problem fix costs are multiplied by this once bought (not risk fixes)
RISK_RAMP_START_WEEKS = 4       # cover costs its base price until this many weeks before the wedding
RISK_RAMP_PER_WEEK = 0.25       # then rises this share of the base price per week (2x in the wedding week)
RISK_RAMP_FROM_ORIGINAL_DATE = True   # True: count weeks to the original date, so postponing never lowers prices

# --- Decor and music tiers (sheet section 4) ----------------------------------------
# Pick a tier any time before the task finishes. Its price is charged when the task finishes,
# and it is the task's vendor cost for fix costs. With no tier picked, the game stops and asks.
DECOR_TIERS = {"Budget": 1_000, "Standard": 2_500, "Premium": 5_000}         # decor and florals, flat
ENTERTAINMENT_TIERS = {"Budget": 800, "Standard": 1_800, "Premium": 3_500}   # music and entertainment, flat
TIER_PRICES = {"T7": DECOR_TIERS, "T8": ENTERTAINMENT_TIERS}                 # task id -> its tier prices

# --- Client happiness (sheet section 6) -------------------------------------------
REQUIRED_ON_TIME_POINTS = 4     # on-time points for a required task (4 x 4 = 16)
OPTIONAL_ON_TIME_POINTS = 3     # on-time points for an optional task (8 x 3 = 24)
LATE_POINTS_SHARE = 0.5         # a late task earns this share of its points; never finished earns 0
QUALITY_POINTS_PER_STAR = 3     # per venue star and per catering star (30 at 5 + 5 stars)
LOOK_POINTS = {"Budget": 0, "Standard": 3, "Premium": 5}   # per tier task (decor, music) finished
DAY_POINTS_START = 20           # points for the day itself before problems
UNFIXED_PROBLEM_PENALTY = 5     # day points lost per problem left unfixed
FIXED_PROBLEM_PENALTY = 1       # day points lost per problem fixed
HAPPINESS_MIN, HAPPINESS_MAX = 0, 100   # total happiness is kept inside this range
HAPPINESS_LABELS = [            # lowest score for each label, highest first
    (85, "Delighted"),
    (70, "Happy"),
    (50, "Mixed"),
    (0, "Disappointed"),
]

# --- Screens (what the web page and terminal show) ----------------------------------
AT_RISK_WEEKS = 1               # unfinished and due within this many weeks shows "At risk" (1 = due this week)

# --- Gantt tab ---------------------------------------------------------------------
# Critical path: each unfinished task's weeks left are estimated as hours left / (hours a
# week x speed), rounded up. Speed is the assigned person's, or the default for an
# unassigned task. Slack = weeks between the earliest it can finish and its due week
# (after leaving room for the tasks that depend on it). Critical = slack at or below the cutoff.
GANTT_ESTIMATE_HOURS = 40       # hours a week assumed for the estimate (BASE_HOURS by default)
GANTT_ESTIMATE_SPEED = 1.0      # speed assumed for a task nobody is assigned to
GANTT_CRITICAL_SLACK_WEEKS = 0  # a task with this many spare weeks or fewer is critical

# --- Tasks -----------------------------------------------------------------------
# id, name, skill, effort range, depends on, lead weeks, required
# Effort ranges were raised 1.5x in the Dec 2026 rebalance so tasks stretch staff past one week,
# then 1.35x more when tasks could start midweek (SAME_WEEK_START), with fees up 10%.
# Required tasks must be finished by the wedding or it fails. Lead = due this many weeks
# before the planned wedding week.
TASKS = [
    ("T1", "Client brief", "planning", (12, 20), [], 5, True),
    ("T2", "Guest list", "planning", (8, 16), ["T1"], 4, False),
    ("T3", "Venue search and booking", "venue", (40, 81), ["T1"], 4, True),
    ("T4", "Officiant and license", "planning", (8, 16), ["T1"], 2, True),
    ("T5", "Catering and tasting", "catering", (30, 61), ["T3"], 3, True),
    ("T6", "Invitations", "design", (16, 32), ["T2", "T3"], 3, False),
    ("T7", "Decor and florals", "design", (20, 40), ["T3"], 2, False),
    ("T8", "Music and entertainment", "entertainment", (12, 24), ["T3"], 2, False),
    ("T9", "Photographer", "entertainment", (8, 16), ["T3"], 2, False),
    ("T10", "Final headcount", "catering", (5, 12), ["T5", "T6"], 1, False),
    ("T11", "Day-of run sheet", "planning", (16, 28), ["T7", "T8", "T9", "T10"], 1, False),
    ("T12", "Final confirmations", "planning", (8, 16), ["T4", "T11"], 0, False),
]

# --- Weddings ---------------------------------------------------------------------
# id, wedding week, guests, fee, outdoor (rain only hits outdoor weddings)
WEDDINGS = [
    ("A", 6, 80, 29_500, True),
    ("B", 7, 150, 42_500, False),
]


# --- New client inquiries (offers that arrive mid-season) ---------------------------------
# Offers are rolled from the seed when the season starts, so a seed always brings the same
# offers. Each arrives at the start of its week and must be accepted or declined before the
# week can end. Declining costs nothing. An accepted offer becomes a wedding like A and B.
# An offer is never impossible: its date is pushed back until every task could be finished
# by the wedding if the whole team worked on it alone (see engine.min_weeks_needed).
INQUIRY_COUNT = 2               # offers per season, named C, D, ... in the order they arrive
INQUIRY_ARRIVE_WEEKS = (2, 6)   # earliest and latest week an offer can arrive (never two in one week)
INQUIRY_NOTICE_WEEKS = (5, 8)   # weeks from the offer to its wedding (random in range)
INQUIRY_GUESTS = (50, 160)      # fewest and most guests
INQUIRY_FEE_BASE = 15_400       # fee = base + per guest (A and B sit close to this line)
INQUIRY_FEE_PER_GUEST = 182
INQUIRY_FEE_SWING = 0.10        # fee varies up to this much either way
INQUIRY_FEE_ROUND = 500         # fees are rounded to this
INQUIRY_OUTDOOR_CHANCE = 0.5    # chance an offer is an outdoor wedding
# Capacity check on the offer: for each week up to the new wedding, the work due by then
# (open tasks plus the new wedding's average effort) against the team's hours until then.
CAPACITY_TIGHT_SHARE = 0.75     # the busiest week at or above this share of capacity reads "Tight"
CAPACITY_OVER_SHARE = 1.0       # above this share reads "Over capacity"


def rng_for(seed, wedding_id, purpose):
    """A separate generator for each wedding and purpose, so one roll never shifts another."""
    return random.Random(f"{seed}:{wedding_id}:{purpose}")


def build_wedding(seed, wedding_id, week, guests, fee, outdoor):
    """One wedding with all the tasks, effort rolled from the seed."""
    rng = rng_for(seed, wedding_id, "effort")
    tasks = []
    for task_id, _name, skill, effort, needs, lead, required in TASKS:
        tasks.append(Task(id=task_id, wedding_id=wedding_id, skill=skill,
                          effort_range=effort, depends_on=list(needs),
                          effort_left=rng.randint(*effort), lead=lead, required=required,
                          has_options=task_id in OPTION_TASKS,
                          has_tiers=task_id in TIER_PRICES))
    return Wedding(id=wedding_id, fee=fee, wedding_week=week, tasks=tasks,
                   guests=guests, outdoor=outdoor)


def min_weeks_needed(staff):
    """Fewest weeks of work (counting the week the work starts) to finish every task of a
    wedding, if the fastest person takes each task at its most effort. With SAME_WEEK_START
    on, a task starts the moment the tasks it depends on finish; off, only the week after."""
    speed = max(max(s.skills.values()) for s in staff.values())
    per_week = speed * BASE_HOURS
    finish = {}
    for task_id, _name, _skill, (_low, high), needs, _lead, _required in TASKS:
        start = max((finish[d] for d in needs), default=0)
        if SAME_WEEK_START:
            finish[task_id] = start + high / per_week
        else:
            finish[task_id] = start + -(-high // per_week)
    return math.ceil(max(finish.values()) - 1e-9)


def roll_inquiries(seed, staff):
    """The season's offers, rolled from the seed. Each one leaves enough weeks to finish
    every task, and none falls past the last week of the season."""
    rng = rng_for(seed, "season", "inquiries")
    need = min_weeks_needed(staff) - 1          # the arrival week counts as a work week
    first, last = INQUIRY_ARRIVE_WEEKS
    last = min(last, SEASON_WEEKS - need)
    weeks = sorted(rng.sample(range(first, last + 1), min(INQUIRY_COUNT, last - first + 1)))
    inquiries = []
    for n, arrive in enumerate(weeks):
        notice = max(need, rng.randint(*INQUIRY_NOTICE_WEEKS))
        guests = rng.randint(*INQUIRY_GUESTS)
        fee = (INQUIRY_FEE_BASE + INQUIRY_FEE_PER_GUEST * guests) * rng.uniform(
            1 - INQUIRY_FEE_SWING, 1 + INQUIRY_FEE_SWING)
        inquiries.append(Inquiry(id=chr(ord("A") + len(WEDDINGS) + n), arrive_week=arrive,
                                 wedding_week=min(SEASON_WEEKS, arrive + notice), guests=guests,
                                 fee=round(fee / INQUIRY_FEE_ROUND) * INQUIRY_FEE_ROUND,
                                 outdoor=rng.random() < INQUIRY_OUTDOOR_CHANCE))
    return inquiries


def build_state(seed=1, inquiries=True):
    """The sheet weddings sharing one staff list, with effort rolled from the seed, plus the
    season's client offers (inquiries=False leaves them out, for tests)."""
    staff = {name: Staff(name=name, hourly_rate=rate, skills={s: speed for s in SKILLS})
             for name, speed, rate in STAFF}
    weddings = [build_wedding(seed, *row) for row in WEDDINGS]
    state = GameState(weddings=weddings, staff=staff, week=1, seed=seed,
                      queues={name: [] for name in staff},
                      inquiries=roll_inquiries(seed, staff) if inquiries else [])
    for inquiry in state.inquiries:              # an offer set for week 1 is waiting already
        if inquiry.arrive_week <= state.week:
            inquiry.status = "offered"
    return state


TASK_NAMES = {task_id: name for task_id, name, *_ in TASKS}
