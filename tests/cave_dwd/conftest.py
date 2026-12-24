"""Fixtures for the tests of cave_dwd.

As in ``tests/cave_bins/conftest.py``: ``custom_components.cave_dwd`` is imported at import time
and ``enable_custom_integrations`` is active wherever ``hass`` is used, or the loader reports
"Integration not found". The tests of the pure modules do not use Home Assistant.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

import custom_components.cave_dwd  # noqa: F401  (import-time side effect, see above)
from custom_components.cave_dwd import pollen_source
from tests.cave_dwd import pollen_rig


@pytest.fixture(autouse=True)
def never_the_dwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the DWD for pollen: the address is one of this computer that answers nothing."""
    monkeypatch.setattr(pollen_source, "URL", "http://127.0.0.1:9/")


@pytest.fixture
def dwd_server(
    socket_enabled: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[pollen_rig.Server]:
    """A local server in the DWD's place."""
    server = pollen_rig.Server()
    monkeypatch.setattr(pollen_source, "URL", server.url)
    yield server
    server.stop()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)
