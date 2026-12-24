"""Signal state machine for one junction.

Module owner: Vaibhav Malav (Team Lead, signal switching)

The controller is advanced in small time steps and never sleeps, so an
emergency request can interrupt a green phase. Whatever the reason for a
change, the order is always GREEN -> YELLOW -> all red -> next GREEN, and only
one approach can be non-red.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from decision.engine import Decision, Demand, Timing, choose_next

GREEN, YELLOW, RED = "GREEN", "YELLOW", "RED"
MODES = ("adaptive", "fixed")


@dataclass
class Emergency:
    approach: str
    source: str
    waiting_since: float
    green_since: float | None = None


class JunctionController:
    def __init__(self, approaches: tuple[str, ...], timing: Timing = Timing(),
                 mode: str = "adaptive", fixed_plan: Mapping[str, float] | None = None) -> None:
        self.approaches = approaches
        self.timing = timing
        self.now = 0.0
        self.fixed_plan = dict(fixed_plan or {a: timing.fixed_green for a in approaches})
        self.set_mode(mode)
        self.stale = False
        self.phase = RED               # start with an all-red interval
        self.active: str | None = None
        self.phase_elapsed = 0.0
        self.decision: Decision | None = None
        self.red_time = {a: 0.0 for a in approaches}
        self.emergency: Emergency | None = None
        self._cooldown_until: dict[str, float] = {}

    # ----- operator and coordinator inputs -----
    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.mode = mode

    def request_emergency(self, approach: str, source: str = "detector") -> bool:
        """Ask for priority. Returns False if it is refused."""
        if approach not in self.approaches:
            raise ValueError(f"unknown approach: {approach!r}")
        if self.emergency is not None:
            return self.emergency.approach == approach
        if self.now < self._cooldown_until.get(approach, 0.0):
            return False
        self.emergency = Emergency(approach, source, self.now)
        return True

    def clear_emergency(self, approach: str | None = None) -> None:
        if self.emergency and approach in (None, self.emergency.approach):
            self._cooldown_until[self.emergency.approach] = (
                self.now + self.timing.emergency_cooldown)
            self.emergency = None

    # ----- state -----
    @property
    def effective_mode(self) -> str:
        if self.emergency:
            return "emergency"
        return "fallback" if self.stale and self.mode == "adaptive" else self.mode

    def signals(self) -> dict[str, str]:
        return {a: self.phase if a == self.active else RED for a in self.approaches}

    def remaining(self) -> float:
        if self.phase == GREEN:
            if self.emergency and self.emergency.green_since is not None:
                total = self.phase_elapsed + self.timing.emergency_max - (
                    self.now - self.emergency.green_since)
            else:
                total = self.decision.green if self.decision else 0.0
        else:
            total = self.timing.yellow if self.phase == YELLOW else self.timing.all_red
        return max(0.0, round(total - self.phase_elapsed, 1))

    # ----- time -----
    def step(self, dt: float, demands: Mapping[str, Demand], stale: bool = False) -> bool:
        """Advance by dt seconds. Returns True if any light changed."""
        self.now += dt
        self.phase_elapsed += dt
        self.stale = stale
        for approach in self.approaches:
            if approach == self.active and self.phase == GREEN:
                self.red_time[approach] = 0.0
            else:
                self.red_time[approach] += dt

        if self.emergency and self.emergency.green_since is not None:
            if self.now - self.emergency.green_since >= self.timing.emergency_max:
                self.clear_emergency()   # stops one request starving other roads

        if self.phase == GREEN:
            if not self._green_should_end(demands):
                return False
            self._enter(YELLOW)
        elif self.phase == YELLOW:
            if self.phase_elapsed < self.timing.yellow:
                return False
            self._enter(RED)
        else:
            if self.phase_elapsed < self.timing.all_red:
                return False
            self._start_green(demands)
        return True

    def _enter(self, phase: str) -> None:
        self.phase = phase
        self.phase_elapsed = 0.0

    def _green_should_end(self, demands: Mapping[str, Demand]) -> bool:
        if self.emergency:
            if self.emergency.approach == self.active:
                if self.emergency.green_since is None:
                    self.emergency.green_since = self.now
                return False
            return self.phase_elapsed >= self.timing.emergency_min_green
        if self.phase_elapsed >= self.decision.green:
            return not self._extend(demands)
        if self.effective_mode != "adaptive" or self.phase_elapsed < self.timing.min_green:
            return False
        # The queue has cleared early: give the time to someone who is waiting.
        someone_waiting = any(d.queue_pcu > 0 for a, d in demands.items() if a != self.active)
        return someone_waiting and demands[self.active].total < 1.0

    def _extend(self, demands: Mapping[str, Demand]) -> bool:
        """Lengthen a green whose queue has not cleared yet.

        Cameras miss vehicles, so the first estimate is often too short.
        Looking again at the end of the green corrects it. An extension never
        passes MAX_GREEN and is refused when another road has waited too long.
        """
        own = demands[self.active]
        if self.effective_mode != "adaptive" or own.exit_blocked:
            return False
        if own.queue_pcu < self.timing.extend_above_pcu:
            return False
        if any(d.queue_pcu > 0 and self.red_time[a] >= self.timing.max_red
               for a, d in demands.items() if a != self.active):
            return False
        green = min(self.timing.max_green,
                    self.phase_elapsed + max(1.0, own.queue_pcu / self.timing.saturation_pcu_s))
        if green <= self.phase_elapsed:
            return False
        self.decision = Decision(self.active, round(green, 1), "extended, queue not cleared")
        return True

    def _start_green(self, demands: Mapping[str, Demand]) -> None:
        previous = self.active
        if self.emergency:
            chosen = self.emergency.approach
            self.emergency.green_since = self.now
            self.decision = Decision(chosen, self.timing.min_green, "emergency vehicle")
        elif self.effective_mode == "adaptive":
            self.decision = choose_next(demands, self.red_time, previous, self.timing)
        else:
            index = self.approaches.index(previous) + 1 if previous else 0
            chosen = self.approaches[index % len(self.approaches)]
            reason = "fixed cycle" if self.mode == "fixed" else "no recent data, fixed cycle"
            self.decision = Decision(chosen, self.fixed_plan[chosen], reason)
        self.active = self.decision.approach
        self._enter(GREEN)
