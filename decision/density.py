"""Weighted traffic density.

Module owner: Vaibhav Malav (Team Lead, decision algorithm)

A bus needs far more green time than a scooter, so vehicles are converted to
passenger car units (PCU). The factors for car, two-wheeler, LCV, bus and cycle
are the ones used in the team's own survey workbook (its PCU totals can be
reproduced with them). The survey groups autos with cars, so an auto is 1.0.
"""

from collections.abc import Mapping

PCU = {
    "car": 1.0,
    "two_wheeler": 0.5,
    "auto": 1.0,
    "lcv": 1.5,
    "bus": 3.0,
    "truck": 3.0,
    "bicycle": 0.5,
}


def weighted_density(counts: Mapping[str, int]) -> float:
    """Return the PCU total for per-class vehicle counts."""
    total = 0.0
    for name, count in counts.items():
        if name not in PCU:
            raise ValueError(f"unknown vehicle class: {name!r}")
        if count < 0:
            raise ValueError(f"negative count for {name!r}")
        total += PCU[name] * count
    return total
