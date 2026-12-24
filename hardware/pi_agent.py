"""Raspberry Pi agent: shows the server's decisions on real LEDs.

Module owner: Nitesh Sharma (Hardware), Nitin Kumar (server-hardware link)

    export DEVICE_KEY=...            (same value as on the server)
    python -m hardware.pi_agent --server http://SERVER_IP:8000 --junction J1

Without GPIO it prints the lights instead, so it can be tested on a laptop.
One Pi drives one junction. If the server cannot be reached for FALLBACK_AFTER
seconds the Pi runs its own fixed cycle, so the junction is never left dark.
Only the standard library is needed, apart from gpiozero on the Pi.
"""

import argparse
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.request

from config import GPIO_MAPPING

FALLBACK_AFTER = 5.0
FALLBACK_GREEN, FALLBACK_YELLOW, FALLBACK_ALL_RED = 30.0, 3.0, 2.0
SIGNALS = ("RED", "YELLOW", "GREEN")


class LightPanel:
    """Applies light states safely, whatever it is asked to show."""

    def __init__(self, driver, approaches) -> None:
        self.driver = driver
        self.approaches = tuple(approaches)
        self.shown: dict[str, str] = {}
        self.show(dict.fromkeys(self.approaches, "RED"))

    def show(self, states: dict[str, str]) -> None:
        if set(states) != set(self.approaches) or not set(states.values()) <= set(SIGNALS):
            raise ValueError("incomplete or unknown light states")
        if sum(s != "RED" for s in states.values()) > 1:
            raise ValueError("more than one approach would be moving")
        if states == self.shown:
            return
        # Turn approaches red first, so two greens never overlap even briefly.
        for approach in sorted(states, key=lambda a: states[a] != "RED"):
            if self.shown.get(approach) == states[approach]:
                continue
            for signal in SIGNALS:
                self.driver.set_light(approach, signal, signal == states[approach])
        self.shown = dict(states)


class LocalCycle:
    """Fixed cycle used while the server is unreachable."""

    def __init__(self, approaches) -> None:
        self.approaches = tuple(approaches)
        self.phase_length = FALLBACK_GREEN + FALLBACK_YELLOW + FALLBACK_ALL_RED

    def states(self, elapsed: float, shown: dict[str, str]) -> dict[str, str]:
        states = dict.fromkeys(self.approaches, "RED")
        # Close whatever was moving with a proper yellow and all-red first.
        if elapsed < FALLBACK_YELLOW:
            for approach, state in shown.items():
                if state != "RED":
                    states[approach] = "YELLOW"
            return states
        elapsed -= FALLBACK_YELLOW + FALLBACK_ALL_RED
        if elapsed < 0:
            return states
        index = int(elapsed // self.phase_length) % len(self.approaches)
        position = elapsed % self.phase_length
        if position < FALLBACK_GREEN:
            states[self.approaches[index]] = "GREEN"
        elif position < FALLBACK_GREEN + FALLBACK_YELLOW:
            states[self.approaches[index]] = "YELLOW"
        return states


class Server:
    def __init__(self, url: str, junction: str, key: str) -> None:
        self.base = f"{url.rstrip('/')}/api/hardware/{junction}"
        self.junction, self.key = junction, key

    def _call(self, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.base + path, None if body is None else json.dumps(body).encode(),
            {"X-Device-Key": self.key, "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=2) as response:
            return json.load(response)

    def lights(self) -> dict[str, str]:
        nonce = secrets.token_hex(8)
        reply = self._call(f"?nonce={nonce}")
        signature = reply.pop("signature", "")
        text = json.dumps(reply, sort_keys=True, separators=(",", ":"))
        expected = hmac.new(self.key.encode(), text.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("command signature is wrong")
        if reply["nonce"] != nonce or reply["junction"] != self.junction:
            raise ValueError("reply does not match the request")
        return reply["signals"]

    def acknowledge(self, shown: dict[str, str], state: str) -> None:
        self._call("/ack", {"signals": shown, "state": state})


class Agent:
    def __init__(self, server, panel: LightPanel, clock=time.monotonic) -> None:
        self.server, self.panel, self.clock = server, panel, clock
        self.cycle = LocalCycle(panel.approaches)
        self.last_contact = clock()
        self.fallback_since: float | None = None
        self.shown_at_failure: dict[str, str] = {}
        self.rejoining_since: float | None = None

    def step(self) -> str:
        now = self.clock()
        try:
            wanted = self.server.lights()
            self._follow(wanted, now)
            self.last_contact = now
            self.server.acknowledge(self.panel.shown, "applied")
            return "applied"
        except (OSError, ValueError, KeyError) as error:
            if now - self.last_contact < FALLBACK_AFTER:
                return f"retrying ({type(error).__name__})"
            if self.fallback_since is None:
                self.fallback_since = now
                self.shown_at_failure = dict(self.panel.shown)
            self.panel.show(self.cycle.states(now - self.fallback_since, self.shown_at_failure))
            return "fallback"

    def _follow(self, wanted: dict[str, str], now: float) -> None:
        """Take the server's lights, but never jump from green straight to red."""
        self.fallback_since = None
        cut_off = [a for a, s in self.panel.shown.items() if s == "GREEN" and wanted.get(a) == "RED"]
        if cut_off or self.rejoining_since is not None:
            if self.rejoining_since is None:
                self.rejoining_since = now
                states = dict.fromkeys(self.panel.approaches, "RED")
                states[cut_off[0]] = "YELLOW"
                self.panel.show(states)
            waited = now - self.rejoining_since
            if waited < FALLBACK_YELLOW:
                return
            if waited < FALLBACK_YELLOW + FALLBACK_ALL_RED:
                self.panel.show(dict.fromkeys(self.panel.approaches, "RED"))
                return
            self.rejoining_since = None
        self.panel.show(wanted)


class ConsoleDriver:
    """Stands in for GPIO on a laptop: keeps states without printing each pin."""

    def set_light(self, approach: str, signal: str, is_on: bool) -> None:
        pass

    def all_lights_off(self) -> None:
        pass

    def close(self) -> None:
        pass


def pin_map(junction: str) -> dict[str, dict[str, int]]:
    """J1 uses the names in config.py; other junctions reuse the same 12 pins."""
    if junction == "J1":
        return GPIO_MAPPING
    return dict(zip(("North", "East", "South", "West"), GPIO_MAPPING.values()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    parser.add_argument("--junction", default="J1")
    parser.add_argument("--console", action="store_true", help="show lights as text, no GPIO")
    parser.add_argument("--seconds", type=float, help="stop after this many seconds")
    args = parser.parse_args()
    key = os.environ.get("DEVICE_KEY")
    if not key:
        raise SystemExit("Set DEVICE_KEY to the same value as on the server.")

    pins = pin_map(args.junction)
    if args.console:
        driver = ConsoleDriver()
    else:
        from gpio_driver import GPIODriver
        driver = GPIODriver(pins)
    panel = LightPanel(driver, pins)
    agent = Agent(Server(args.server, args.junction, key), panel)
    started, last_line = time.monotonic(), ""
    try:
        while args.seconds is None or time.monotonic() - started < args.seconds:
            status = agent.step()
            line = " | ".join(f"{a}: {s}" for a, s in panel.shown.items()) + f"  [{status}]"
            if line != last_line:
                print(time.strftime("%H:%M:%S"), line, flush=True)
                last_line = line
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Stopping")
    finally:
        driver.all_lights_off()
        driver.close()


if __name__ == "__main__":
    main()
