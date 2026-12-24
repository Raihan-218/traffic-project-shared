"""Measure junction coordination and ambulance priority on the 3-junction network.

Module owner: Nitesh Sharma (coordinated multi-junction testing)

    python -m decision.compare_network --out docs/results

Coordination: the same traffic with and without information shared between
junctions. Ambulance: one ambulance crosses J1, J2 and J3, with and without
priority; its total time standing in queues is compared.
J2 and J3 use assumed side-road demand, so these results describe the
algorithm, not a real corridor.
"""

import argparse
import json
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from decision.coordinator import Coordinator
from decision.network import load_network
from decision.simulation import AMBULANCE, TrafficSimulation


def simulate(seed: int, scale: float, linked: bool, seconds: int, ambulance_at: int | None = None,
             priority: bool = False, hour: float = 18.0) -> TrafficSimulation:
    network = load_network()
    coordinator = Coordinator(network, linked=linked)
    simulation = TrafficSimulation(network, seed, hour, scale)
    for second in range(seconds):
        if second == ambulance_at:
            simulation.add_vehicle("J1", "Mansarovar", AMBULANCE)
            if priority:
                coordinator.request_emergency("J1", "Mansarovar")
        coordinator.step(1.0, simulation.queues_pcu(), approaching=simulation.approaching())
        simulation.step(1.0, {j: c.signals() for j, c in coordinator.controllers.items()})
        for junction, approach in simulation.ambulance_left:
            coordinator.controllers[junction].clear_emergency(approach)
    return simulation


def network_delay(job) -> float:
    seed, scale, linked = job
    simulation = simulate(seed, scale, linked, 3600)
    waited = sum(s.total_wait + simulation.waiting_now(j) for j, s in simulation.stats.items())
    return waited / sum(s.arrived for s in simulation.stats.values())


def ambulance_delay(job) -> tuple[float, bool]:
    seed, scale, priority = job
    simulation = simulate(seed, scale, True, 1500, 600, priority)
    waits = [w for s in simulation.stats.values() for w in s.ambulance_waits]
    return sum(waits), len(waits) == 3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/results"))
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--first-seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    seeds, scales = range(args.first_seed, args.first_seed + args.seeds), (0.25, 0.5, 0.75)
    report = {"coordination": [], "ambulance": []}
    with ProcessPoolExecutor(args.workers) as pool:
        for scale in scales:
            alone = list(pool.map(network_delay, [(s, scale, False) for s in seeds]))
            linked = list(pool.map(network_delay, [(s, scale, True) for s in seeds]))
            report["coordination"].append({
                "demand_scale": scale, "independent_s": round(statistics.mean(alone), 1),
                "coordinated_s": round(statistics.mean(linked), 1),
                "runs_where_coordination_was_better": sum(b < a for a, b in zip(alone, linked)),
                "runs": len(alone)})
        for scale in scales:
            without = list(pool.map(ambulance_delay, [(s, scale, False) for s in seeds]))
            with_priority = list(pool.map(ambulance_delay, [(s, scale, True) for s in seeds]))
            pairs = [(a[0], b[0]) for a, b in zip(without, with_priority) if a[1] and b[1]]
            report["ambulance"].append({
                "demand_scale": scale, "runs": len(pairs),
                "without_priority_s": round(statistics.mean(a for a, _ in pairs), 1),
                "with_priority_s": round(statistics.mean(b for _, b in pairs), 1),
                "worst_with_priority_s": max(b for _, b in pairs)})
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "network_comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
