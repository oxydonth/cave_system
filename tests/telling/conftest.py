"""Fixtures for the tests of how the integrations tell something (``telling.py``, work package
119). As in the other directories that use Home Assistant (``tests/cave_bins/conftest.py``), the
integrations are imported at import time and ``enable_custom_integrations`` is active wherever
``hass`` is used.
"""

from pathlib import Path

import pytest

import custom_components.cave_batteries
import custom_components.cave_bins
import custom_components.cave_cooling
import custom_components.cave_dwd
import custom_components.cave_heating
import custom_components.cave_laundry  # noqa: F401  (import-time side effects, see above)
from custom_components.cave_dwd import pollen_source


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture(autouse=True)
def never_the_dwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the DWD for pollen, nor anything else: the request fails at once."""

    async def fails(*_: object) -> bytes:
        raise pollen_source.PollenError("unreachable")

    monkeypatch.setattr(pollen_source, "fetch", fails)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The package's time pattern outlives the test (see ``tests/packages/conftest.py``)."""
    return True


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)
