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
    lead: int = 0                # due this many weeks before the wedding week

@dataclass
class Wedding:
    id: str
    fee: float
    wedding_week: int
    tasks: list[Task]
    guests: int = 100
    spent: float = 0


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
