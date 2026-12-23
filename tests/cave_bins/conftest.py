"""Fixtures for the tests of cave_bins.

As in ``tests/cave_laundry/conftest.py``: ``custom_components.cave_bins`` is imported at import
time and ``enable_custom_integrations`` is active wherever ``hass`` is used, or the loader reports
"Integration not found". The tests of the pure modules do not use Home Assistant.
"""

import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import custom_components.cave_bins  # noqa: F401  (import-time side effect, see above)

from . import city


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh configuration directory per test."""
    return str(tmp_path)


@pytest.fixture(scope="session")
def authority(tmp_path_factory: pytest.TempPathFactory) -> city.Authority:
    return city.authority(tmp_path_factory.mktemp("authority"))


@pytest.fixture
def serve(
    socket_enabled: None, monkeypatch: pytest.MonkeyPatch, authority: city.Authority
) -> Iterator[Callable[[city.City], city.City]]:
    """Start an invented form on this machine."""
    monkeypatch.setattr(socket, "getaddrinfo", city.resolve)
    stops: list[Callable[[], None]] = []

    def start(found: city.City) -> city.City:
        stops.append(city.serve(found, authority.server))
        return found

    yield start
    for stop in stops:
        stop()
