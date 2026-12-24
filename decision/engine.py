"""Signal decision algorithm: which approach goes next, and for how long.

Module owner: Vaibhav Malav (Team Lead, decision algorithm)

Choice of approach
    The approach with the highest score gets the next green, where
    score = queue in PCU x (1 + time on red / MAX_RED).
    An approach that has waited longer than MAX_RED goes first regardless of
    its score, so a quiet road can never be starved by a busy one.

Length of green
    green = start-up loss + demand / saturation flow, kept within
    MIN_GREEN..MAX_GREEN. This is proportional to density, as FR-004 requires.
    The controller checks the queue again when the green is about to end.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Timing:
    min_green: float = 10.0
    max_green: float = 60.0
    yellow: float = 3.0
    all_red: float = 2.0
    max_red: float = 120.0
    fixed_green: float = 30.0
    startup_loss: float = 2.0
    extend_above_pcu: float = 3.0   # queue that justifies a longer green
    # IRC method: 525 PCU per hour per metre of approach width, for 10.5 m.
    saturation_pcu_s: float = 525 * 10.5 / 3600
    # Emergency priority
    emergency_min_green: float = 5.0
    emergency_max: float = 45.0
    emergency_cooldown: float = 60.0


@dataclass(frozen=True)
class Demand:
    """What is known about one approach at decision time."""

    queue_pcu: float = 0.0
    expected_pcu: float = 0.0   # on the way from a neighbouring junction
    exit_blocked: bool = False  # the road ahead is full

    @property
    def total(self) -> float:
        return self.queue_pcu + self.expected_pcu


@dataclass(frozen=True)
class Decision:
    approach: str
    green: float
    reason: str


def green_time(demand: Demand, timing: Timing) -> float:
    if demand.exit_blocked:
        return timing.min_green
    wanted = timing.startup_loss + demand.total / timing.saturation_pcu_s
    return round(min(max(wanted, timing.min_green), timing.max_green), 1)


def choose_next(
    demands: Mapping[str, Demand],
    red_time: Mapping[str, float],
    current: str | None,
    timing: Timing,
) -> Decision:
    """Pick the next approach. `current` is the one whose green just ended."""
    overdue = [a for a, d in demands.items()
               if a != current and d.queue_pcu > 0 and red_time[a] >= timing.max_red]
    if overdue:
        chosen = max(overdue, key=lambda a: red_time[a])
        return Decision(chosen, green_time(demands[chosen], timing), "maximum wait reached")

    def score(approach: str) -> float:
        demand = demands[approach]
        # Only vehicles already waiting count here. Traffic still on its way makes
        # the green longer, but must not take a green from people who are waiting.
        value = demand.queue_pcu * (1 + red_time[approach] / timing.max_red)
        return value * 0.3 if demand.exit_blocked else value

    others = [a for a in demands if a != current]
    chosen = max(others, key=score)
    if score(chosen) == 0:
        if current is not None and demands[current].total > 0:
            chosen = current
        else:
            # Empty junction: rest on the approach that has been red longest.
            chosen = max(others, key=lambda a: red_time[a])
            return Decision(chosen, timing.min_green, "no demand")
    return Decision(chosen, green_time(demands[chosen], timing), "highest weighted density")
