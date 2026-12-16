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
    """Something that went wrong on the wedding day, waiting on or past its fix prompt."""
    task_id: str
    segment: int                 # index into SEGMENTS
    hour: int
    fix_cost: float
    fix_chance: float
    unfinished: bool             # the task was never finished
    paid: bool | None = None     # None until the player answers the fix prompt
    fixed: bool = False


@dataclass
class Day:
    """A wedding day in progress. Problems are rolled when the day starts and played in order."""
    problems: list[Problem]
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

    def __post_init__(self):
        if self.planned_week is None:
            self.planned_week = self.wedding_week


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
    log: list[dict] = field(default_factory=list)            # every event so far, oldest first (see sim/game.py)
