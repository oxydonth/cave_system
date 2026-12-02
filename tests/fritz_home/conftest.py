"""Fixtures for the tests of a home with FRITZ! thermostats only (work package 18).

These are tests of a home, not of a device, so they live here and not in the device matrix of
``tests/devices``; they use the same rig. As in ``tests/cave_heating/conftest.py``, two things are
load-bearing: ``custom_components.cave_heating`` (and ``cave_costs``, which ``test_costs.py`` sets
up beside it) is imported at import time, and
``enable_custom_integrations`` is active for every test, or Home Assistant's loader reports
"Integration not found".
"""

from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

import custom_components.cave_costs  # import-time side effect, see above
import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)
from cave_sim.testing.fixtures import simulated_home  # noqa: F401  (fixture)
from tests.fritz_home.rig import FritzHome


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let every test load the integrations in this repository."""


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test, so no applied heating.yaml leaks between tests."""
    return str(tmp_path)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Schedule helpers keep a timer for their next change, and a FRITZ!SmartHome entry that is
    waiting to be set up again (the box restarting) its retry; both may outlive the test."""
    return True


@pytest.fixture
def home(hass: HomeAssistant, freezer: Any, request: pytest.FixtureRequest) -> FritzHome:
    """The home of ``home.yaml`` with ``heating.yaml`` on top; ``await home.start()`` builds it."""
    return FritzHome(hass, freezer, request.getfixturevalue("simulated_home"))
