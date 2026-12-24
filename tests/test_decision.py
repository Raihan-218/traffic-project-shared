"""Tests for the decision engine, controller, coordination and simulation.

Module owner: Vaibhav Malav (Team Lead, test-case design)
"""

import random

import pytest

from decision.controller import GREEN, RED, YELLOW, JunctionController
from decision.coordinator import Coordinator
from decision.density import weighted_density
from decision.engine import Demand, Timing, choose_next, green_time
from decision.network import load_network
from decision.simulation import AMBULANCE, TrafficSimulation, survey_rates

ARMS = ("A", "B", "C", "D")
T = Timing()


def demand(**queues):
    return {a: Demand(queues.get(a, 0.0)) for a in ARMS}


def advance(controller, seconds, demands):
    history = []
    for _ in range(int(seconds)):
        controller.step(1.0, demands)
        history.append(dict(controller.signals()))
    return history


def test_density_reproduces_survey_pcu_total():
    # First row of sheet V_1 in the D1 workbook; the survey reports 42.0 PCU.
    counts = {"car": 16, "two_wheeler": 39, "lcv": 2, "bus": 1, "bicycle": 1}
    assert weighted_density(counts) == 42.0


def test_density_rejects_bad_input():
    with pytest.raises(ValueError):
        weighted_density({"spaceship": 1})
    with pytest.raises(ValueError):
        weighted_density({"car": -1})


def test_green_is_proportional_within_limits():
    assert green_time(Demand(0), T) == T.min_green
    assert green_time(Demand(10_000), T) == T.max_green
    assert green_time(Demand(20), T) < green_time(Demand(40), T)
    assert green_time(Demand(500, exit_blocked=True), T) == T.min_green


def test_busiest_approach_goes_first():
    red = dict.fromkeys(ARMS, 10.0)
    assert choose_next(demand(A=5, B=50, C=10), red, None, T).approach == "B"


def test_long_wait_beats_a_long_queue():
    red = {"A": 0.0, "B": 10.0, "C": T.max_red, "D": 10.0}
    assert choose_next(demand(A=5, B=500, C=1), red, "A", T).approach == "C"


@pytest.mark.parametrize("seed", range(5))
def test_never_two_greens_and_always_yellow_before_red(seed):
    rng = random.Random(seed)
    controller = JunctionController(ARMS)
    before = controller.signals()
    for _ in range(5000):
        if rng.random() < 0.01:
            controller.request_emergency(rng.choice(ARMS))
        if rng.random() < 0.01:
            controller.clear_emergency()
        if rng.random() < 0.005:
            controller.set_mode(rng.choice(("adaptive", "fixed")))
        controller.step(1.0, {a: Demand(rng.uniform(0, 80)) for a in ARMS}, rng.random() < 0.1)
        now = controller.signals()
        assert sum(s != RED for s in now.values()) <= 1
        for arm in ARMS:
            assert (before[arm], now[arm]) not in {(GREEN, RED), (YELLOW, GREEN), (RED, YELLOW)}
        before = now


def test_quiet_road_is_not_starved():
    controller = JunctionController(ARMS)
    waits = []
    for _ in range(7200):
        controller.step(1.0, demand(A=300, B=300, C=300, D=1))
        waits.append(controller.red_time["D"])
    limit = T.max_red + len(ARMS) * (T.max_green + T.yellow + T.all_red)
    assert max(waits) <= limit


def test_green_ends_early_when_queue_clears():
    controller = JunctionController(ARMS)
    advance(controller, 3, demand(A=200, B=5))
    assert controller.signals()["A"] == GREEN
    history = advance(controller, T.min_green + 2, demand(A=0, B=5))
    assert any(h["A"] == YELLOW for h in history)


def test_emergency_interrupts_and_then_releases():
    controller = JunctionController(ARMS)
    busy = demand(A=300, B=10)
    advance(controller, 10, busy)
    assert controller.signals()["A"] == GREEN
    assert controller.request_emergency("C")
    history = advance(controller, T.yellow + T.all_red + 3, busy)
    assert history[-1]["C"] == GREEN
    advance(controller, T.emergency_max + 2, busy)
    assert controller.emergency is None
    assert not controller.request_emergency("C")      # cool-down after full use


def test_stale_data_falls_back_to_fixed_cycle():
    controller = JunctionController(ARMS)
    order = []
    for _ in range(300):
        controller.step(1.0, demand(A=100), stale=True)
        if controller.phase == GREEN and (not order or order[-1] != controller.active):
            order.append(controller.active)
    assert controller.effective_mode == "fallback"
    assert order[:5] == ["A", "B", "C", "D", "A"]


def empty_queues(network):
    return {j.id: dict.fromkeys(j.approaches, 0.0) for j in network.junctions.values()}


def test_emergency_is_passed_to_junctions_ahead():
    network = load_network()
    coordinator = Coordinator(network)
    # From Mansarovar, straight on leads to Delhi road, then J2 and J3.
    assert coordinator.request_emergency("J1", "Mansarovar")
    seen = {}
    for second in range(120):
        coordinator.step(1.0, empty_queues(network))
        for junction in ("J2", "J3"):
            emergency = coordinator.controllers[junction].emergency
            if emergency and junction not in seen:
                seen[junction] = (second, emergency.approach)
    assert seen["J2"][1] == seen["J3"][1] == "West"
    assert seen["J2"][0] < seen["J3"][0]


def test_full_road_ahead_is_reported_and_missing_neighbour_is_ignored():
    network = load_network()
    coordinator = Coordinator(network)
    queues = empty_queues(network)
    queues["J2"]["West"] = 90.0
    queues["J1"]["Mansarovar"] = 50.0
    assert coordinator.demands("J1", queues, None, {})["Mansarovar"].exit_blocked
    assert not coordinator.demands("J1", queues, None, {"J2": True})["Mansarovar"].exit_blocked


def test_simulation_conserves_vehicles():
    network = load_network()
    simulation, coordinator = TrafficSimulation(network, seed=3), Coordinator(network)
    for _ in range(1800):
        coordinator.step(1.0, simulation.queues_pcu(), approaching=simulation.approaching())
        simulation.step(1.0, {j: c.signals() for j, c in coordinator.controllers.items()})
    for junction, stats in simulation.stats.items():
        queued = sum(len(simulation.queues[junction, a])
                     for a in network.junctions[junction].approaches)
        assert stats.arrived == stats.served + queued
        assert stats.served > 0


def test_survey_has_every_approach_and_time_slot():
    rates = survey_rates()
    assert set(rates) == {"Nindar", "Delhi", "Chomu Pulia", "Mansarovar"}
    assert all(sum(slot.values()) > 0 for day in rates.values() for slot in day)


def test_ambulance_waits_less_with_priority():
    network = load_network()

    def mean_wait(priority):
        waits = []
        for seed in range(12):
            simulation, coordinator = TrafficSimulation(network, seed, 18), Coordinator(network)
            for second in range(700):
                if second == 300:
                    simulation.add_vehicle("J1", "Mansarovar", AMBULANCE)
                    if priority:
                        coordinator.request_emergency("J1", "Mansarovar")
                coordinator.step(1.0, simulation.queues_pcu(), approaching=simulation.approaching())
                simulation.step(1.0, {j: c.signals() for j, c in coordinator.controllers.items()})
            waits += simulation.stats["J1"].ambulance_waits
        return sum(waits) / len(waits)

    assert mean_wait(True) < mean_wait(False)
