"""Coordination between connected junctions.

Module owner: Nitesh Sharma (build-up detection), Sheikh Raihan (priority propagation)

Each junction keeps its own controller. The coordinator only adds knowledge a
junction cannot have by itself: traffic already on its way, a full road ahead,
and an ambulance coming from the previous junction. If a neighbour has no fresh
data the junction simply works on its own counts.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from decision.controller import GREEN, JunctionController
from decision.engine import Demand, Timing
from decision.network import Network

BLOCKED_AT = 0.85        # share of link capacity that counts as a full road
LOOK_AHEAD_S = 15.0      # traffic arriving within this time is counted as demand
EMERGENCY_LEAD_S = 15.0  # start clearing the next junction this early


@dataclass
class PlannedPriority:
    at: float
    junction: str
    approach: str
    source: str


class Coordinator:
    def __init__(self, network: Network, timing: Timing = Timing(), mode: str = "adaptive",
                 linked: bool = True) -> None:
        self.network = network
        self.timing = timing
        self.linked = linked
        self.now = 0.0
        self.controllers = {
            j.id: JunctionController(j.approaches, timing, mode) for j in network.junctions.values()
        }
        self.planned: list[PlannedPriority] = []

    def request_emergency(self, junction: str, approach: str, source: str = "detector") -> bool:
        """Give priority here and warn every junction straight ahead."""
        if not self.controllers[junction].request_emergency(approach, source):
            return False
        delay, here, arm = 0.0, junction, approach
        visited = {junction}
        while link := self.network.link_ahead(here, arm):
            if link.target in visited:
                break
            visited.add(link.target)
            delay += link.travel_s
            here, arm = link.target, link.approach
            already = any(p.junction == here and p.approach == arm for p in self.planned)
            if not already:
                self.planned.append(PlannedPriority(
                    self.now + max(0.0, delay - EMERGENCY_LEAD_S), here, arm, f"from {junction}"))
        return True

    def demands(self, junction: str, queues: Mapping[str, Mapping[str, float]],
                approaching: Mapping[tuple[str, str], float] | None,
                stale: Mapping[str, bool]) -> dict[str, Demand]:
        result = {}
        for approach in self.network.junctions[junction].approaches:
            expected, blocked = 0.0, False
            if self.linked:
                into = self.network.link_into(junction, approach)
                if into and not stale.get(into.source, False):
                    expected = self._expected(into, queues, approaching)
                ahead = self.network.link_ahead(junction, approach)
                if ahead and not stale.get(ahead.target, False):
                    filled = queues[ahead.target].get(ahead.approach, 0.0)
                    blocked = filled >= BLOCKED_AT * ahead.capacity_pcu
            result[approach] = Demand(queues[junction].get(approach, 0.0), expected, blocked)
        return result

    def _expected(self, link, queues, approaching) -> float:
        if approaching is not None:
            return approaching.get((link.target, link.approach), 0.0)
        # Cameras cannot see the road between junctions, so estimate it from the
        # upstream signal: a green there sends traffic this way.
        upstream = self.controllers[link.source]
        feeder = self.network.junctions[link.source].opposite[link.exit]
        if upstream.phase == GREEN and upstream.active == feeder:
            return min(queues[link.source].get(feeder, 0.0),
                       self.timing.saturation_pcu_s * LOOK_AHEAD_S)
        return 0.0

    def step(self, dt: float, queues: Mapping[str, Mapping[str, float]],
             stale: Mapping[str, bool] | None = None,
             approaching: Mapping[tuple[str, str], float] | None = None) -> list[str]:
        """Advance every junction. Returns the ids whose lights changed."""
        self.now += dt
        stale = stale or {}
        for plan in [p for p in self.planned if p.at <= self.now]:
            self.planned.remove(plan)
            self.controllers[plan.junction].request_emergency(plan.approach, plan.source)
        # Work out all demands first so the result does not depend on junction order.
        demands = {j: self.demands(j, queues, approaching, stale) for j in self.controllers}
        return [j for j, controller in self.controllers.items()
                if controller.step(dt, demands[j], stale.get(j, False))]
