"""Fixtures for the tests of cave_laundry.

As in ``tests/cave_heating/conftest.py``, two things are load-bearing for every test that uses
Home Assistant: ``custom_components.cave_laundry`` is imported at import time, and
``enable_custom_integrations`` is active, or the loader reports "Integration not found". The
tests of the pure modules (``test_logic.py``, ``test_schema.py``) do not use Home Assistant, so
the fixture is enabled only where ``hass`` is used.
"""

from pathlib import Path

import pytest

import custom_components.cave_laundry  # noqa: F401  (import-time side effect, see above)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test, so no applied laundry.yaml leaks between tests."""
    return str(tmp_path)


from cave_sim.testing.fixtures import simulated_home  # noqa: E402, F401  (fixture)
