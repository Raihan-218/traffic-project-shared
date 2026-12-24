"""Raspberry Pi agent tests with a fake server and fake lights.

Module owner: Nitesh Sharma (Hardware)
"""

import pytest

from hardware.pi_agent import Agent, LightPanel

ARMS = ("A", "B")


class FakeDriver:
    def __init__(self):
        self.on = set()

    def set_light(self, approach, signal, is_on):
        (self.on.add if is_on else self.on.discard)((approach, signal))
        assert sum(signal == "GREEN" for _, signal in self.on) <= 1


class FakeServer:
    def __init__(self):
        self.states, self.up, self.acks = {"A": "GREEN", "B": "RED"}, True, 0

    def lights(self):
        if not self.up:
            raise OSError("offline")
        return dict(self.states)

    def acknowledge(self, shown, state):
        self.acks += 1


@pytest.fixture
def rig():
    clock = [0.0]
    server = FakeServer()
    agent = Agent(server, LightPanel(FakeDriver(), ARMS), lambda: clock[0])

    def advance(seconds):
        history = []
        for _ in range(int(seconds * 2)):
            clock[0] += 0.5
            agent.step()
            history.append(dict(agent.panel.shown))
        return history
    return server, agent, advance


def assert_yellow_between_green_and_red(history):
    for before, after in zip(history, history[1:]):
        for arm in ARMS:
            assert (before[arm], after[arm]) != ("GREEN", "RED")


def test_follows_server_and_acknowledges(rig):
    server, agent, advance = rig
    assert advance(1)[-1] == {"A": "GREEN", "B": "RED"}
    assert server.acks == 2


def test_unsafe_command_is_never_shown(rig):
    server, agent, advance = rig
    server.states = {"A": "GREEN", "B": "GREEN"}
    assert all(sum(s != "RED" for s in h.values()) <= 1 for h in advance(200))


def test_fallback_cycle_and_return(rig):
    server, agent, advance = rig
    history = advance(2)
    server.up = False
    history += advance(120)
    assert {a for h in history for a in ARMS if h[a] == "GREEN"} == set(ARMS)
    server.up, server.states = True, {"A": "RED", "B": "RED"}
    history += advance(10)
    assert history[-1] == {"A": "RED", "B": "RED"}
    assert_yellow_between_green_and_red(history)
