"""The test link itself (``tests/devices/midea_link.py``), with the unit's traffic late.

Not rows of the device matrix (no parameters, no capability's name): they say nothing about the
unit, only that the other tests' clock stands still until the unit's traffic has arrived.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from tests.devices.capabilities import PORTASPLIT
from tests.devices.midea_late import LateLink, late_link
from tests.devices.midea_link import ConnectionAttempts
from tests.devices.test_portasplit import CLIMATE, OUT_SILENT, Rig

# Longer than the milliseconds at which tests failed without the link's waiting (3 and 10).
DELAY = 0.030


@pytest.fixture
def late() -> Iterator[LateLink]:
    with late_link(DELAY) as link:
        yield link


@pytest.fixture
def midea_attempts(monkeypatch: pytest.MonkeyPatch, late: LateLink) -> ConnectionAttempts:
    """The link's waiting (``conftest.py``), with every arrival held back."""
    late.hold_client(monkeypatch)
    attempts = ConnectionAttempts(monkeypatch)
    late.hold_server(monkeypatch)
    return attempts


async def test_time_stands_still_until_late_traffic_has_arrived(
    hass: HomeAssistant,
    freezer: Any,
    simulated_home: Any,
    midea_attempts: ConnectionAttempts,
    late: LateLink,
) -> None:
    rig = await Rig(hass, freezer, simulated_home, midea_attempts).start(
        PORTASPLIT, power=True, target=24.0
    )
    await rig.serve()
    now = dt_util.utcnow()
    held = late.held

    # A command there, its reply back.
    await rig.call("switch", "turn_on", {"entity_id": OUT_SILENT})
    await rig.serve()
    assert rig.unit.state.out_silent
    assert rig.state(OUT_SILENT) == "on"

    # A push.
    assert midea_attempts.settled()
    rig.unit.person(target=26, mode="dry")
    assert not midea_attempts.settled()
    await rig.serve()
    assert midea_attempts.settled()
    assert rig.attribute("temperature") == 26.0

    # A close the unit learns of: the old connection is gone, a new one is there.
    entry = rig.sim.midea_entry
    assert entry is not None
    first = rig.unit.connections[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await rig.serve()
    assert len(rig.unit.connections) == 1
    assert rig.unit.connections[0] is not first
    assert rig.state(CLIMATE) == "dry"

    # A close the client learns of.
    rig.unit.refuse_for(300)
    await rig.serve()
    assert rig.state() == STATE_UNAVAILABLE

    assert dt_util.utcnow() == now
    assert late.held > held
