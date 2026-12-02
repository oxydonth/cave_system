"""Fixtures for the tests of the cost integration.

The same two load-bearing things as in ``tests/cave_heating/conftest.py`` (see CLAUDE.md):
``custom_components.cave_heating`` and ``custom_components.cave_costs`` are imported at import
time, before any ``hass`` fixture runs, and ``enable_custom_integrations`` is active for every
test, or Home Assistant's loader reports "Integration not found". The pure modules' tests ignore
both.
"""

from pathlib import Path

import pytest

import custom_components.cave_costs  # import-time side effect, see above
import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let every test in this directory load the integrations in this repository."""


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh Home Assistant configuration directory per test."""
    return str(tmp_path)
