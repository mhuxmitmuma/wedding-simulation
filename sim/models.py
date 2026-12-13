from dataclasses import dataclass, field


@dataclass
class Staff:
    name: str
    hourly_rate: float
    skills: dict[str, float]   # e.g. {"venue": 1.2, "catering": 0.8}, a speed multiplier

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
