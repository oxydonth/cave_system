"""Fixtures that let Home Assistant's test library find this repository's integration.

Two things here are load-bearing, and any test directory that uses the ``hass`` fixture needs
the same two:

* ``custom_components.cave_heating`` must be imported at import time, before any ``hass``
  fixture runs, even in test modules that never import it themselves. Otherwise Home
  Assistant's loader resolves ``custom_components`` to the test library's own directory and
  reports "Integration not found".
* ``enable_custom_integrations`` must be active for every test that uses ``hass``, so the loader
  looks in this repository's ``custom_components`` directory. The tests of the pure modules (most
  of this directory) do not use Home Assistant, and it sets one up, so it is enabled only where
  ``hass`` is used.

Each test also gets its own configuration directory, so the applied ``heating.yaml`` a test
writes never leaks into another test.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant

import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)
from custom_components.cave_heating import binary_sensor, mould, window_reminder
from custom_components.cave_heating.language import Said
from custom_components.cave_heating.summer import Notification
from custom_components.cave_heating.window_reminder import Button, Message
from tests.cave_heating.fakes import FakeHome
from tests.from_tables import watch, watch_german, watch_problems, watch_rendering


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh Home Assistant configuration directory per test."""
    return str(tmp_path)


@pytest.fixture
async def home(hass: HomeAssistant) -> FakeHome:
    """Fake thermostats, sensors and services, and helpers to set up cave_heating."""
    fake = FakeHome(hass)
    await fake.async_setup()
    return fake


@pytest.fixture(autouse=True)
def messages_come_from_the_tables(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every message a test of this directory causes is a sentence of a table (WP73)."""
    german = watch_german(monkeypatch, Said)
    flawed = next(german)
    found: list[str] = []
    rendered: set[str] = set()
    watch_rendering(monkeypatch, window_reminder, Said, rendered)
    watch_rendering(monkeypatch, mould, Said, rendered)
    watch(monkeypatch, Notification, ("title", "message"), found, Said, rendered=rendered)
    # copy=False is what is shown again, with the text it was sent with.
    watch(monkeypatch, Message, ("title", "message"), found, Said, lambda m: m.copy, rendered)
    watch(monkeypatch, Button, ("title",), found, Said)
    watch_problems(monkeypatch, binary_sensor, found, Said)
    yield
    next(german, None)
    assert not found, found
    assert not flawed, flawed
