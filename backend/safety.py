"""Independent check on signal states before they leave the server.

Module owner: Sheikh Raihan (safety logic)

The controller is designed never to show two greens. This monitor does not rely
on that: it checks every output, and a violation turns the junction all red.
"""

from collections.abc import Mapping

STATES = {"RED", "YELLOW", "GREEN"}


class SafetyMonitor:
    def __init__(self) -> None:
        self.previous: dict[str, dict[str, str]] = {}
        self.faults: list[str] = []

    def check(self, junction: str, signals: Mapping[str, str]) -> dict[str, str]:
        problem = self._problem(self.previous.get(junction), signals)
        if problem:
            self.faults.append(f"{junction}: {problem}")
            del self.faults[:-50]
            safe = dict.fromkeys(signals, "RED")
        else:
            safe = dict(signals)
        self.previous[junction] = safe
        return safe

    @staticmethod
    def _problem(before: Mapping[str, str] | None, now: Mapping[str, str]) -> str | None:
        if any(state not in STATES for state in now.values()):
            return "unknown signal state"
        moving = [a for a, state in now.items() if state != "RED"]
        if len(moving) > 1:
            return f"conflicting signals {sorted(moving)}"
        if before:
            for approach, state in now.items():
                if before.get(approach) == "GREEN" and state == "RED":
                    return f"{approach} changed from green to red without yellow"
        return None
