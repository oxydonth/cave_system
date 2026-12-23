"""Fixtures that let the dashboard's templates run in a real Home Assistant.

The two things below are the same as in tests/cave_heating/conftest.py, and any test directory
that uses the ``hass`` fixture needs them (see CLAUDE.md): the import of the integration package
at import time, and the autouse ``enable_custom_integrations`` fixture. The generator's own tests
in the parent directory do not use Home Assistant and have no such conftest.
"""

from collections.abc import AsyncIterator

import pytest
from homeassistant.core import HomeAssistant

import custom_components.cave_costs  # import-time side effect, see above
import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)

from . import german_pairs


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let every test in this directory load the integrations in this repository."""


@pytest.fixture(autouse=True)
async def the_german_templates_render_in_the_same_states(
    hass: HomeAssistant,
) -> AsyncIterator[None]:
    """After each test of this directory: every pair of an English and a German template, in the
    states the test left behind (``german_pairs``)."""
    yield
    german_pairs.check(hass)
