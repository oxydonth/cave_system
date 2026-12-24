"""Fixtures for the tests of cave_batteries.

As in ``tests/cave_bins/conftest.py``: ``custom_components.cave_batteries`` is imported at import
time and ``enable_custom_integrations`` is active wherever ``hass`` is used, or the loader reports
"Integration not found". The tests of the pure modules do not use Home Assistant.
"""

from pathlib import Path

import pytest

import custom_components.cave_batteries  # noqa: F401  (import-time side effect, see above)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)
