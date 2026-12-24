"""Compare adaptive control with fixed-time control on the D1 survey demand.

Module owner: Vaibhav Malav (Team Lead, evaluation)

    python -m decision.compare --out docs/results

All controllers see exactly the same arrivals (same random seed):
  fixed_equal   30 s for every approach, the usual fixed-time plan
  fixed_tuned   fixed greens split in proportion to each approach's daily demand
  adaptive      this project's algorithm with perfect vehicle counts
  adaptive_30pct_missed
                the same algorithm when the camera misses 30 % of vehicles at
                random, similar to the night-time counting accuracy of 67-74 %
                reported by Irrahman et al. (2026)

Vehicles still queueing at the end are included in the average delay, so a
controller cannot look good by leaving people stuck.
"""

import argparse
import csv
import json
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from decision.controller import JunctionController
from decision.density import PCU
from decision.engine import Demand, Timing
from decision.network import Network, load_network
from decision.simulation import TrafficSimulation, survey_rates

CONTROLLERS = ("fixed_equal", "fixed_tuned", "adaptive", "adaptive_30pct_missed")
HOURS = {"morning peak": 9.0, "midday": 13.0, "evening peak": 18.0, "night": 23.0}
DURATION = 3600


def single_junction() -> Network:
    return replace(load_network(), junctions={"J1": load_network().junctions["J1"]}, links=())


def tuned_plan(approaches: tuple[str, ...], timing: Timing) -> dict[str, float]:
    rates = survey_rates()
    load = {a: sum(PCU[k] * r for slot in rates[a] for k, r in slot.items()) for a in approaches}
    total = sum(load.values())
    budget = timing.fixed_green * len(approaches)
    return {a: max(timing.min_green, round(budget * load[a] / total)) for a in approaches}


def run(job: tuple[str, str, float, int]) -> dict:
    controller_name, period, scale, seed = job
    network, timing = single_junction(), Timing()
    approaches = network.junctions["J1"].approaches
    plan = tuned_plan(approaches, timing) if controller_name == "fixed_tuned" else None
    controller = JunctionController(
        approaches, timing, "adaptive" if controller_name.startswith("adaptive") else "fixed", plan)
    simulation = TrafficSimulation(network, seed, HOURS[period], scale)
    camera = random.Random(seed + 1000)
    for _ in range(DURATION):
        if controller_name == "adaptive_30pct_missed":
            demands = {a: Demand(sum(PCU[k] for k, n in counts.items() for _ in range(n)
                                     if camera.random() >= 0.3))
                       for a, counts in simulation.counts("J1").items()}
        else:
            demands = {a: Demand(q) for a, q in simulation.queues_pcu()["J1"].items()}
        controller.step(1.0, demands)
        simulation.step(1.0, {"J1": controller.signals()})
    stats = simulation.stats["J1"]
    delay = (stats.total_wait + simulation.waiting_now("J1")) / stats.arrived
    return {"controller": controller_name, "period": period, "demand_scale": scale, "seed": seed,
            "arrived": stats.arrived, "served": stats.served, "average_delay_s": round(delay, 2),
            "max_wait_s": stats.max_wait, "max_queue_pcu": stats.max_queue_pcu}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/results"))
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--scales", type=float, nargs="+", default=[0.25, 0.5, 0.75, 1.0])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    jobs = [(c, p, s, seed) for c in CONTROLLERS for p in HOURS for s in args.scales
            for seed in range(1, args.seeds + 1)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(run, jobs, chunksize=4))

    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "signal_comparison_runs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    summary = []
    for period in HOURS:
        for scale in args.scales:
            entry = {"period": period, "demand_scale": scale}
            for name in CONTROLLERS:
                values = [r["average_delay_s"] for r in rows
                          if (r["controller"], r["period"], r["demand_scale"]) == (name, period, scale)]
                entry[name] = round(statistics.mean(values), 1)
                entry[f"{name}_sd"] = round(statistics.stdev(values), 1) if len(values) > 1 else 0.0
            for base in ("fixed_equal", "fixed_tuned"):
                entry[f"change_vs_{base}_pct"] = round(100 * (entry["adaptive"] / entry[base] - 1), 1)
            summary.append(entry)
    (args.out / "signal_comparison.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{'period':14}{'demand':>7}{'equal':>9}{'tuned':>9}{'adaptive':>10}{'30% missed':>12}{'vs equal':>10}{'vs tuned':>10}")
    for e in summary:
        print(f"{e['period']:14}{e['demand_scale']:>7}{e['fixed_equal']:>9}{e['fixed_tuned']:>9}"
              f"{e['adaptive']:>10}{e['adaptive_30pct_missed']:>12}{e['change_vs_fixed_equal_pct']:>9}%{e['change_vs_fixed_tuned_pct']:>9}%")


if __name__ == "__main__":
    main()
