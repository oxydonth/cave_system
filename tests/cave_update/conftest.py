"""Fixtures for the tests of cave_update.

As in ``tests/cave_heating/conftest.py``, two things are load-bearing for every test that uses
Home Assistant: ``custom_components.cave_update`` is imported at import time, and
``enable_custom_integrations`` is active, or the loader reports "Integration not found". The
tests of the pure module (``test_model.py``) do not use Home Assistant, so the fixture is enabled
only where ``hass`` is used.

``server`` stands in for the server: the two directories in a temporary directory instead of
``/cave/update``, the files it writes, and the taking of a request. ``clock`` is the time the
integration goes by, which a test moves on instead of waiting.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util

import custom_components.cave_update  # import-time side effect, see above
from custom_components.cave_update import runtime as runtime_module
from custom_components.cave_update.runtime import UpdateRuntime
from tests.cave_update.fakes import FakeServer


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    config = tmp_path / "config"
    config.mkdir()
    return str(config)


class Clock:
    """The time the integration goes by; starts at the real time."""

    def __init__(self) -> None:
        self.now = dt_util.utcnow().replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    found = Clock()
    monkeypatch.setattr(UpdateRuntime, "now", staticmethod(found))
    return found


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: Clock) -> FakeServer:
    """The two directories, with nothing in them, where the integration looks for them; and
    Install's 60 seconds, and its 150 more while the server runs a check, shortened to fractions of
    a second."""
    fake = FakeServer(tmp_path / "update", clock)
    monkeypatch.setattr(custom_components.cave_update, "STATUS_DIR", fake.status)
    monkeypatch.setattr(custom_components.cave_update, "REQUEST_DIR", fake.request)
    monkeypatch.setattr(runtime_module, "TAKE_TIMEOUT", 0.3)
    monkeypatch.setattr(runtime_module, "TAKE_POLL", 0.02)
    monkeypatch.setattr(runtime_module, "CHECK_TAKE_WAIT", 0.6)
    return fake
