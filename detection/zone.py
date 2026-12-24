"""Counting inside a zone drawn on one approach.

Module owner: Nitin Kumar (Computer Vision)

Two numbers are needed. `present` is how many vehicles are in the zone now and
drives the signal decision. `total` counts each tracked vehicle once, the first
time its centre enters the zone (Algorithm 1 in Irrahman et al., 2026).
"""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Detection:
    kind: str
    confidence: float
    box: tuple[float, float, float, float]   # x1, y1, x2, y2 in pixels
    track_id: int | None = None

    @property
    def centre(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, (y1 + y2) / 2


class Zone:
    """Polygon with corners as fractions of the frame, so any resolution works."""

    def __init__(self, corners: list[tuple[float, float]]) -> None:
        if len(corners) < 3 or any(not 0 <= v <= 1 for corner in corners for v in corner):
            raise ValueError("a zone needs at least 3 corners between 0 and 1")
        self.corners = corners

    @classmethod
    def load(cls, path: Path | None) -> "Zone":
        if path is None:
            return cls([(0, 0), (1, 0), (1, 1), (0, 1)])
        return cls([tuple(c) for c in json.loads(Path(path).read_text(encoding="utf-8"))["corners"]])

    def contains(self, point: tuple[float, float], width: int, height: int) -> bool:
        x, y = point[0] / width, point[1] / height
        inside = False
        previous = self.corners[-1]
        for corner in self.corners:
            (x1, y1), (x2, y2) = previous, corner
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
            previous = corner
        return inside


class ZoneCounter:
    def __init__(self, zone: Zone) -> None:
        self.zone = zone
        self.seen: set[int] = set()
        self.total: Counter = Counter()

    def update(self, detections: list[Detection], width: int, height: int) -> tuple[dict[str, int], int]:
        """Return (vehicles present by class, newly counted vehicles)."""
        present: Counter = Counter()
        new = 0
        for item in detections:
            if not self.zone.contains(item.centre, width, height):
                continue
            present[item.kind] += 1
            if item.track_id is not None and item.track_id not in self.seen:
                self.seen.add(item.track_id)
                self.total[item.kind] += 1
                new += 1
        return dict(present), new
