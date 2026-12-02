"""Shared fixtures for the whole test suite.

Keep this file free of Home Assistant: it is loaded for every test, including the ones that
must run without it (the Python 3.11 tests of the planned ops/ package, and the
Home Assistant-free unit tests). Home Assistant's fixtures are set up in the conftest.py of
each directory that needs them, for example tests/cave_heating/conftest.py.
"""

from pathlib import Path

import pytest


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """Home Assistant's configuration directory: a fresh, empty one for every test.

    Overrides the fixture of the test library ``pytest-homeassistant``, which would otherwise use
    ``tests/testing_config`` in this repository and let every test write into it (the automation
    and script integrations copy their example blueprints there). A test directory may override it
    again. Only a test that uses the ``hass`` fixture asks for it, so nothing of Home Assistant is
    loaded here.
    """
    return str(tmp_path)
