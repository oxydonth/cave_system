"""Fixtures for the tests of cave_parcels.

As in ``tests/cave_laundry/conftest.py``: ``custom_components.cave_parcels`` is imported at import
time and ``enable_custom_integrations`` is active wherever ``hass`` is used, or the loader reports
"Integration not found". The tests of the pure modules do not use Home Assistant.
"""

from pathlib import Path

import pytest

import custom_components.cave_parcels  # noqa: F401  (import-time side effect, see above)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "recorder_mock" in request.fixturenames:  # it must be set up before hass
        request.getfixturevalue("recorder_mock")
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)
