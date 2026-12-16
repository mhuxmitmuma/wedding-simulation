from dataclasses import dataclass, field


@dataclass
class Staff:
    name: str
    hourly_rate: float
    skills: dict[str, float]   # e.g. {"venue": 1.2, "catering": 0.8}, a speed multiplier
    trainings: int = 0         # trainings completed so far

@dataclass
class Option:
    stars: int
    price: float


@dataclass
class Problem:
    """Something that went wrong on the wedding day, waiting on or past its fix prompt.
    A task problem has a task_id; a day-of risk has a risk_id and task_id None."""
    task_id: str | None
    segment: int                 # index into SEGMENTS
    hour: int
    fix_cost: float
    fix_chance: float
    unfinished: bool             # the task was never finished
    paid: bool | None = None     # None until the player answers the fix prompt
    fixed: bool = False
    risk_id: str | None = None
    kind: str = "late"           # what caused it: unfinished, late, budget or risk
    cause: str = ""              # the planning gap behind it, as a sentence ending ("Decor finished 2 weeks late")
    prompt: bool = True          # True: the player decides whether to pay; False: staff handled it on site


@dataclass
class Day:
    """A wedding day. Problems are rolled when the day starts and shown all at once; the
    ones with prompt True wait, earliest first, for a pay-or-leave answer."""
    problems: list[Problem]
    covered: list[Problem] = field(default_factory=list)   # risks that hit but were covered
    segment: int = 0             # next segment to play
    announced: bool = False      # this segment's hour is already in the log
    pending: Problem | None = None
    done: bool = False


@dataclass
class Task:
    id: str
    wedding_id: str
    skill: str
    effort_range: tuple[int, int]
    depends_on: list[str]
    effort_left: float = 0
    assigned: list[str] = field(default_factory=list)
    done_week: int | None = None
    stars: int | None = None     # venue and catering: stars of the option picked
    price: float | None = None   # venue and catering: price of the option picked
    keep_searching: bool = False # venue and catering: stay open after effort is met
    extra_search: float = 0      # progress-hours searched past the effort
    options: list[Option] = field(default_factory=list)   # the two offers, cheaper first
    lead: int = 0                # due this many weeks before the wedding week (as first planned)
    has_options: bool = False    # venue and catering searches: end in a two-option choice
    required: bool = False       # if unfinished at the wedding, the wedding fails
    closed: bool = False         # never finished: closed when its wedding was held or failed
    has_tiers: bool = False      # decor and music: priced by a Budget/Standard/Premium tier
    tier: str | None = None      # decor and music: the tier picked (charged when the task finishes)
    rushes: int = 0              # times this task was rushed
    rush_spent: float = 0        # dollars paid to rush it
    work: dict[int, dict[str, float]] = field(default_factory=dict)   # week -> staff -> hours worked (Gantt)

@dataclass
class Wedding:
    id: str
    fee: float
    wedding_week: int
    tasks: list[Task]
    guests: int = 100
    spent: float = 0
    planned_week: int | None = None   # the original date; due dates stay tied to it
    status: str = "planned"           # planned, held or failed
    postponements: int = 0
    day: Day | None = None            # set once the wedding goes ahead
    outdoor: bool = False             # rain only hits outdoor weddings
    risks_bought: list[str] = field(default_factory=list)   # risk ids covered, plus "vendors"

    def __post_init__(self):
        if self.planned_week is None:
            self.planned_week = self.wedding_week


@dataclass
class Inquiry:
    """A new client asking for a wedding mid-season. Accepting adds it as a wedding."""
    id: str                      # the wedding id it would get (C, D, ...)
    arrive_week: int             # the week the offer shows up (at the start of the week)
    wedding_week: int
    guests: int
    fee: float
    outdoor: bool
    status: str = "upcoming"     # upcoming, offered, accepted or declined


@dataclass
class GameState:
    weddings: list[Wedding]
    staff: dict[str, Staff]
    week: int = 1
    seed: int = 0
    queues: dict[str, list[str]] = field(default_factory=dict)  # staff name -> task keys, in work order
    overtime: set[str] = field(default_factory=set)   # staff on overtime this week; cleared each week
    training: set[str] = field(default_factory=set)   # staff in training this week; cleared each week
    pending_choices: list[str] = field(default_factory=list)  # task keys waiting for the player to pick an option
    pending_weddings: list[str] = field(default_factory=list) # wedding ids waiting on postpone or go ahead
    pending_fixes: list[str] = field(default_factory=list)    # wedding ids whose day waits on a fix prompt
    pending_tiers: list[str] = field(default_factory=list)    # task keys finished with no tier picked
    held_checks: list[str] = field(default_factory=list)      # wedding ids whose check waits on a pick
    inquiries: list[Inquiry] = field(default_factory=list)  # the season's client offers, in arrival order
    log: list[dict] = field(default_factory=list)            # every event so far, oldest first (see sim/game.py)
