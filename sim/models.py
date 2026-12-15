from dataclasses import dataclass, field


@dataclass
class Staff:
    name: str
    hourly_rate: float
    skills: dict[str, float]   # e.g. {"venue": 1.2, "catering": 0.8}, a speed multiplier
    trainings: int = 0         # trainings completed so far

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
    stars: int | None = None     # only venue and catering use this
    tier: str = "Standard"       # spend tier: Budget, Standard or Premium
    lead: int = 0                # due this many weeks before the wedding week

@dataclass
class Wedding:
    id: str
    fee: float
    wedding_week: int
    tasks: list[Task]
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
