"""Live state of every junction and the one-second control loop.

Module owner: Sheikh Raihan (Backend architecture, multi-junction interface)

A junction is fed either by the simulation or by camera counts. It switches to
camera mode when the first counts arrive, and an operator can switch it back.
"""

import asyncio
import logging
import time

from backend.database import Database
from backend.models import EmergencyEvent, SignalEvent, TrafficCount
from backend.safety import SafetyMonitor
from backend.settings import Settings
from decision.controller import GREEN
from decision.coordinator import Coordinator
from decision.density import PCU, weighted_density
from decision.network import Network
from decision.simulation import AMBULANCE, TrafficSimulation

log = logging.getLogger("traffic")


class Runtime:
    def __init__(self, network: Network, database: Database, settings: Settings) -> None:
        self.network, self.database, self.settings = network, database, settings
        self.coordinator = Coordinator(network)
        self.simulation = TrafficSimulation(
            network, start_hour=settings.start_hour, demand_scale=settings.demand_scale)
        self.safety = SafetyMonitor()
        self.source = dict.fromkeys(network.junctions, "simulation")
        self.camera: dict[tuple[str, str], tuple[float, dict[str, int]]] = {}
        self.passed = {(j.id, a): 0 for j in network.junctions.values() for a in j.approaches}
        self._saved_passed = dict(self.passed)
        self.hardware_seen: dict[str, dict] = {}
        self.lights = {j: c.signals() for j, c in self.coordinator.controllers.items()}
        self.pending: list = []
        self.seconds = 0
        self.error: str | None = None

    # ----- inputs -----
    def receive_counts(self, junction: str, approach: str, counts: dict[str, int],
                       passed: int) -> None:
        if self.source[junction] != "camera":
            self.source[junction] = "camera"
        self.camera[junction, approach] = (time.monotonic(), counts)
        self.passed[junction, approach] += passed

    def request_emergency(self, junction: str, approach: str, source: str) -> bool:
        controller = self.coordinator.controllers[junction]
        repeated = controller.emergency is not None and controller.emergency.approach == approach
        accepted = self.coordinator.request_emergency(junction, approach, source)
        if not repeated:    # a camera reports the same ambulance many times
            self.pending.append(EmergencyEvent(
                junction_id=junction, approach=approach, source=source[:60], accepted=accepted))
        return accepted

    def add_simulated_ambulance(self, junction: str, approach: str, source: str) -> bool:
        if self.source[junction] != "simulation":
            raise ValueError("junction is using a camera")
        accepted = self.request_emergency(junction, approach, source)
        if accepted:
            self.simulation.add_vehicle(junction, approach, AMBULANCE)
        return accepted

    # ----- observations -----
    def counts(self, junction: str) -> dict[str, dict[str, int]]:
        if self.source[junction] == "simulation":
            return self.simulation.counts(junction)
        return {a: self.camera.get((junction, a), (0.0, {}))[1]
                for a in self.network.junctions[junction].approaches}

    def is_stale(self, junction: str) -> bool:
        """True if any approach of a camera junction has no recent counts."""
        if self.source[junction] == "simulation":
            return False
        limit = time.monotonic() - self.settings.stale_after_s
        return any(self.camera.get((junction, a), (float("-inf"), {}))[0] < limit
                   for a in self.network.junctions[junction].approaches)

    def queues(self) -> dict[str, dict[str, float]]:
        simulated = self.simulation.queues_pcu()
        return {j: simulated[j] if self.source[j] == "simulation" else
                {a: weighted_density(c) for a, c in self.counts(j).items()}
                for j in self.network.junctions}

    # ----- loop -----
    def tick(self) -> None:
        """Advance the whole network by one second."""
        self.seconds += 1
        stale = {j: self.is_stale(j) for j in self.network.junctions}
        approaching = self.simulation.approaching()
        for link in self.network.links:
            if self.source[link.source] != "simulation":
                approaching.pop((link.target, link.approach), None)
        changed = self.coordinator.step(1.0, self.queues(), stale, approaching)
        self.lights = {j: self.safety.check(j, c.signals())
                       for j, c in self.coordinator.controllers.items()}
        before = {key: sum(c.values()) for key, c in self.simulation.passed.items()}
        self.simulation.step(1.0, self.lights)
        for key, counter in self.simulation.passed.items():
            if self.source[key[0]] == "simulation":
                self.passed[key] += sum(counter.values()) - before[key]
        for junction, approach in self.simulation.ambulance_left:
            self.coordinator.controllers[junction].clear_emergency(approach)

        for junction in changed:
            controller = self.coordinator.controllers[junction]
            if controller.phase == GREEN:
                self.pending.append(SignalEvent(
                    junction_id=junction, approach=controller.active,
                    planned_green_s=controller.decision.green, mode=controller.effective_mode,
                    reason=controller.decision.reason))
        if self.seconds % int(self.settings.count_interval_s) == 0:
            self._queue_counts()

    def _queue_counts(self) -> None:
        for junction in self.network.junctions:
            for approach, counts in self.counts(junction).items():
                key = (junction, approach)
                known = {k: v for k, v in counts.items() if k in PCU}
                self.pending.append(TrafficCount(
                    junction_id=junction, approach=approach, source=self.source[junction],
                    density_pcu=weighted_density(known),
                    passed=self.passed[key] - self._saved_passed[key], **known))
                self._saved_passed[key] = self.passed[key]

    def flush(self) -> None:
        rows, self.pending = self.pending, []
        if not rows:
            return
        try:
            self.database.save(rows)
            self.error = None
        except Exception as error:
            # Signals must keep running if the database is down.
            self.error = "database unavailable, history is not being saved"
            self.pending = (rows + self.pending)[-5000:]
            log.error("could not save %d rows: %s", len(rows), type(error).__name__)

    async def run(self) -> None:
        next_at = time.monotonic()
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("control loop error")
                self.error = "control loop error"
            await asyncio.to_thread(self.flush)
            next_at = max(next_at + 1.0, time.monotonic())
            await asyncio.sleep(next_at - time.monotonic())

    # ----- output -----
    def snapshot(self) -> dict:
        clock = int(self.simulation.clock) % 86400
        return {
            "simulated_time": f"{clock // 3600:02d}:{clock % 3600 // 60:02d}:{clock % 60:02d}",
            "uptime_s": self.seconds,
            "warning": self.error,
            "safety_faults": self.safety.faults[-5:],
            "junctions": [self._junction(j) for j in self.network.junctions],
        }

    def _junction(self, junction: str) -> dict:
        controller = self.coordinator.controllers[junction]
        info = self.network.junctions[junction]
        counts, queues = self.counts(junction), self.queues()[junction]
        seen = self.hardware_seen.get(junction)
        return {
            "id": junction, "name": info.name, "source": self.source[junction],
            "mode": controller.effective_mode, "selected_mode": controller.mode,
            "stale": controller.stale, "phase": controller.phase, "active": controller.active,
            "remaining_s": controller.remaining(),
            "reason": controller.decision.reason if controller.decision else "starting",
            "emergency": controller.emergency.approach if controller.emergency else None,
            "hardware_online": bool(seen and time.monotonic() - seen["at"] < 5),
            "approaches": [{
                "name": a, "signal": self.lights[junction][a],
                "vehicles": sum(counts[a].values()), "counts": counts[a],
                "density_pcu": round(queues[a], 1),
                "red_for_s": round(controller.red_time[a]),
                "passed": self.passed[junction, a],
            } for a in info.approaches],
        }
