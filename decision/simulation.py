"""Queue simulation used when no camera is connected and for evaluation.

Module owner: Vaibhav Malav (Team Lead, simulation and test design)

Every vehicle is followed individually, so waiting times are measured and not
estimated. J1 demand comes from the D1 survey (10 Aug 2026, 15 minute counts):

* only straight and right turning movements are used, because left turns are
  assumed to be free;
* sheets V_13 and V_14 repeat the Delhi-Mansarovar pair and are assumed to be a
  separate through carriageway that does not use the signal.

J2 and J3 have no survey. Their side roads use a share of the J1 profile and
are for demonstrating coordination only.
"""

import csv
import math
import random
from collections import Counter, deque
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from decision.controller import GREEN
from decision.density import PCU
from decision.network import Network

SURVEY = (Path(__file__).resolve().parents[1]
          / "Data/traffic_pipeline/output/processed/d1_movement_15min.csv")
SIGNALLED_SHEETS = {"V_2", "V_3", "V_5", "V_6", "V_8", "V_9", "V_11", "V_12"}
SURVEY_CLASSES = {
    "car_taxi_tempo_auto_pickup": "car",
    "motorcycle_scooter": "two_wheeler",
    "tractor_lcv_minibus": "lcv",
    "three_wheeler_axle_truck_bus": "bus",
    "tractor_trailer_truck_mav": "truck",
    "cycle": "bicycle",
}
SIDE_ROAD_SHARE = 0.35   # J2/J3 side roads, assumed
STRAIGHT_SHARE = 0.7     # share of a linked approach that goes straight on, assumed
AMBULANCE = "ambulance"


@lru_cache(maxsize=1)
def survey_rates() -> dict[str, list[dict[str, float]]]:
    """Arrivals per second by approach, for each quarter hour from midnight."""
    rates: dict[str, list[dict[str, float]]] = {}
    with SURVEY.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["source_sheet"] not in SIGNALLED_SHEETS:
                continue
            origin = "Mansarovar" if row["origin"] == "Mansarover" else row["origin"]
            clock = row["interval_start"][11:16]
            slot = int(clock[:2]) * 4 + int(clock[3:]) // 15
            day = rates.setdefault(origin, [Counter() for _ in range(96)])
            for column, name in SURVEY_CLASSES.items():
                day[slot][name] += float(row[column] or 0) / 900
    return rates


@dataclass
class Vehicle:
    kind: str
    joined: float
    id: int = 0


@dataclass
class Stats:
    arrived: int = 0
    served: int = 0
    total_wait: float = 0.0
    max_wait: float = 0.0
    max_queue_pcu: float = 0.0
    ambulance_waits: list[float] | None = None

    def average_wait(self) -> float:
        return self.total_wait / self.served if self.served else 0.0


class TrafficSimulation:
    def __init__(self, network: Network, seed: int = 18, start_hour: float = 8.0,
                 demand_scale: float = 0.5, saturation_pcu_s: float = 525 * 10.5 / 3600) -> None:
        self.network = network
        self.random = random.Random(seed)
        self.clock = start_hour * 3600
        self.now = 0.0
        self.scale = demand_scale
        self.saturation = saturation_pcu_s
        self.queues = {(j.id, a): deque() for j in network.junctions.values() for a in j.approaches}
        self.queue_pcu = {key: 0.0 for key in self.queues}
        self.credit = {key: 0.0 for key in self.queues}
        self.green_age = {key: 0.0 for key in self.queues}
        self.on_link: dict[tuple[str, str], deque] = {
            (k.target, k.approach): deque() for k in network.links}
        self.stats = {j: Stats(ambulance_waits=[]) for j in network.junctions}
        self.passed = {key: Counter() for key in self.queues}
        self.ambulance_left: list[tuple[str, str]] = []

    # ----- demand -----
    def _rates(self, junction: str, approach: str) -> tuple[dict[str, float], float]:
        slot = int(self.clock % 86400 // 900)
        survey = survey_rates()
        if approach in survey:
            share = 1.0
            if (junction, approach) in self.on_link:
                share = 1 - STRAIGHT_SHARE   # the rest arrives from the neighbour
            return survey[approach][slot], share
        if (junction, approach) in self.on_link:
            return {}, 0.0
        names = list(survey)
        index = self.network.junctions[junction].approaches.index(approach)
        return survey[names[index % len(names)]][slot], SIDE_ROAD_SHARE

    def _poisson(self, mean: float) -> int:
        if mean <= 0:
            return 0
        limit, k, p = math.exp(-mean), 0, self.random.random()
        while p > limit:
            k += 1
            p *= self.random.random()
        return k

    def add_vehicle(self, junction: str, approach: str, kind: str) -> None:
        if kind == AMBULANCE:
            # Other drivers make way as far as they can, but the head stays blocked.
            position = len(self.queues[junction, approach]) // 2
            self.queues[junction, approach].insert(position, Vehicle(kind, self.now))
        else:
            self.queues[junction, approach].append(Vehicle(kind, self.now))
        self.queue_pcu[junction, approach] += PCU.get(kind, 1.5)
        stats = self.stats[junction]
        stats.arrived += 1
        stats.max_queue_pcu = max(stats.max_queue_pcu, self.queue_pcu[junction, approach])

    # ----- time -----
    def step(self, dt: float, signals: Mapping[str, Mapping[str, str]]) -> None:
        self.now += dt
        self.clock += dt
        self.ambulance_left = []
        for key, travelling in self.on_link.items():
            while travelling and travelling[0][0] <= self.now:
                self.add_vehicle(*key, travelling.popleft()[1])
        for junction, approach in self.queues:
            rates, share = self._rates(junction, approach)
            for kind, rate in rates.items():
                for _ in range(self._poisson(rate * share * self.scale * dt)):
                    self.add_vehicle(junction, approach, kind)
        for key in self.queues:
            self._discharge(key, signals[key[0]][key[1]] == GREEN, dt)

    def _discharge(self, key: tuple[str, str], is_green: bool, dt: float) -> None:
        if not is_green:
            self.credit[key] = self.green_age[key] = 0.0
            return
        self.green_age[key] += dt
        if self.green_age[key] <= 2.0:     # drivers take time to start moving
            return
        junction, approach = key
        queue = self.queues[key]
        self.credit[key] += self.saturation * dt
        link = self.network.link_ahead(junction, approach)
        while queue:
            vehicle = queue[0]
            size = PCU.get(vehicle.kind, 1.5)
            if self.credit[key] < size:
                return
            if link and self._link_load(link) + size > link.capacity_pcu:
                self.credit[key] = 0.0     # road ahead is full: spill-back
                return
            queue.popleft()
            self.credit[key] -= size
            self.queue_pcu[key] = max(0.0, self.queue_pcu[key] - size) if queue else 0.0
            self._record(key, vehicle)
            straight = vehicle.kind == AMBULANCE or self.random.random() < STRAIGHT_SHARE
            if link and straight:
                self.on_link[link.target, link.approach].append(
                    (self.now + link.travel_s, vehicle.kind))
        self.credit[key] = 0.0             # unused capacity cannot be saved up

    def _link_load(self, link) -> float:
        key = (link.target, link.approach)
        return self.queue_pcu[key] + sum(PCU.get(kind, 1.5) for _, kind in self.on_link[key])

    def _record(self, key: tuple[str, str], vehicle: Vehicle) -> None:
        stats, wait = self.stats[key[0]], self.now - vehicle.joined
        stats.served += 1
        stats.total_wait += wait
        stats.max_wait = max(stats.max_wait, wait)
        self.passed[key][vehicle.kind] += 1
        if vehicle.kind == AMBULANCE:
            stats.ambulance_waits.append(wait)
            self.ambulance_left.append(key)

    # ----- observations -----
    def counts(self, junction: str) -> dict[str, dict[str, int]]:
        return {a: dict(Counter(v.kind for v in self.queues[junction, a]))
                for a in self.network.junctions[junction].approaches}

    def queues_pcu(self) -> dict[str, dict[str, float]]:
        return {j.id: {a: self.queue_pcu[j.id, a] for a in j.approaches}
                for j in self.network.junctions.values()}

    def approaching(self, within_s: float = 15.0) -> dict[tuple[str, str], float]:
        return {key: sum(PCU.get(kind, 1.5) for at, kind in travelling if at <= self.now + within_s)
                for key, travelling in self.on_link.items()}

    def waiting_now(self, junction: str) -> float:
        """Total time already spent by vehicles that have not been served yet."""
        return sum(self.now - v.joined for a in self.network.junctions[junction].approaches
                   for v in self.queues[junction, a])
