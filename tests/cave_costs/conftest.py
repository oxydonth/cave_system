"""Fixtures for the tests of the cost integration.

The same two load-bearing things as in ``tests/cave_heating/conftest.py`` (see CLAUDE.md):
``custom_components.cave_heating`` and ``custom_components.cave_costs`` are imported at import
time, before any ``hass`` fixture runs, and ``enable_custom_integrations`` is active for every
test that uses ``hass``, or Home Assistant's loader reports "Integration not found". The pure
modules' tests use no Home Assistant, so none is set up for them.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

import custom_components.cave_costs  # import-time side effect, see above
import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)
from custom_components.cave_costs import binary_sensor
from custom_components.cave_costs.language import Said
from custom_components.cave_costs.runtime import CostsRuntime
from tests.from_tables import watch_german, watch_problems


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Let every test that uses Home Assistant load the integrations in this repository."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A fresh Home Assistant configuration directory per test."""
    return str(tmp_path)


@pytest.fixture(autouse=True)
def messages_come_from_the_tables(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every message a test of this directory causes is a sentence of a table (WP73)."""
    german = watch_german(monkeypatch, Said)
    flawed = next(german)
    found: list[str] = []
    original = CostsRuntime._say

    def say(runtime: CostsRuntime, sentence: str) -> str:
        # "clear_notification" is the phone app's command, not a text anyone reads.
        if not isinstance(sentence, Said) and sentence != "clear_notification":
            found.append(sentence)
        return original(runtime, sentence)

    monkeypatch.setattr(CostsRuntime, "_say", say)
    watch_problems(monkeypatch, binary_sensor, found, Said)
    yield
    next(german, None)
    assert not found, found
    assert not flawed, flawed
