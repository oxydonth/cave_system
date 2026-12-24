"""As in ``tests/cave_heating/conftest.py``: what a directory with ``hass`` tests needs."""

from __future__ import annotations

import pytest

import custom_components.cave_heating  # noqa: F401  (import-time side effect, see there)


@pytest.fixture(autouse=True)
def _custom_integrations(request: pytest.FixtureRequest) -> None:
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")
