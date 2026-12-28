"""Fixtures for the rehearsal's home with options, in a Home Assistant of its own: as
``tests/cave_heating/conftest.py``. In a directory of its own, so that the other tests of
tests/server load no Home Assistant."""

from pathlib import Path

import pytest

import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    if "recorder_mock" in request.fixturenames:  # it must be set up before hass
        request.getfixturevalue("recorder_mock")
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)
