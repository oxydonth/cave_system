"""Fixtures for the tests of cave_laundry.

As in ``tests/cave_heating/conftest.py``, two things are load-bearing for every test that uses
Home Assistant: ``custom_components.cave_laundry`` is imported at import time, and
``enable_custom_integrations`` is active, or the loader reports "Integration not found". The
tests of the pure modules (``test_logic.py``, ``test_schema.py``) do not use Home Assistant, so
the fixture is enabled only where ``hass`` is used.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

import custom_components.cave_laundry  # noqa: F401  (import-time side effect, see above)
from custom_components.cave_laundry import binary_sensor
from custom_components.cave_laundry.language import Said
from custom_components.cave_laundry.logic import Notify
from tests.from_tables import watch, watch_german, watch_problems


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


@pytest.fixture(autouse=True)
def messages_come_from_the_tables(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every message a test of this directory causes is a sentence of a table (WP73)."""
    german = watch_german(monkeypatch, Said)
    flawed = next(german)
    found: list[str] = []
    watch(monkeypatch, Notify, ("message",), found, Said)
    watch_problems(monkeypatch, binary_sensor, found, Said)
    yield
    next(german, None)
    assert not found, found
    assert not flawed, flawed
