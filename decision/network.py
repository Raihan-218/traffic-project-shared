"""Road network: junctions, their approaches and the links between them.

Module owner: Nitin Kumar (multi-junction architecture)

A junction is one intersection. An approach is one arm of it, named after the
place traffic comes from. A link carries traffic that leaves one junction
towards an exit arm and later arrives on an approach of the next junction.
"""

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FILE = Path(__file__).with_name("network.json")


@dataclass(frozen=True)
class Junction:
    id: str
    name: str
    approaches: tuple[str, ...]
    opposite: dict[str, str]


@dataclass(frozen=True)
class Link:
    source: str
    exit: str
    target: str
    approach: str
    travel_s: float
    capacity_pcu: float


@dataclass(frozen=True)
class Network:
    junctions: dict[str, Junction]
    links: tuple[Link, ...]

    def link_ahead(self, junction: str, approach: str) -> Link | None:
        """Link used by traffic going straight on from this approach."""
        exit_arm = self.junctions[junction].opposite[approach]
        return next((k for k in self.links if (k.source, k.exit) == (junction, exit_arm)), None)

    def link_into(self, junction: str, approach: str) -> Link | None:
        return next((k for k in self.links if (k.target, k.approach) == (junction, approach)), None)


def load_network(path: Path = DEFAULT_FILE) -> Network:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    junctions = {
        j["id"]: Junction(j["id"], j["name"], tuple(j["approaches"]), dict(j["opposite"]))
        for j in raw["junctions"]
    }
    links = tuple(
        Link(k["from"], k["exit"], k["to"], k["approach"], k["travel_s"], k["capacity_pcu"])
        for k in raw["links"]
    )
    for link in links:
        if link.exit not in junctions[link.source].approaches:
            raise ValueError(f"link leaves {link.source} by unknown arm {link.exit!r}")
        if link.approach not in junctions[link.target].approaches:
            raise ValueError(f"link enters {link.target} by unknown arm {link.approach!r}")
    return Network(junctions, links)
