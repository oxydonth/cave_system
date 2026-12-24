"""Fixtures that let the dashboard's templates run in a real Home Assistant.

The two things below are the same as in tests/cave_heating/conftest.py, and any test directory
that uses the ``hass`` fixture needs them (see CLAUDE.md): the import of the integration package
at import time, and the autouse ``enable_custom_integrations`` fixture. The generator's own tests
in the parent directory do not use Home Assistant and have no such conftest.
"""

import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

import custom_components.cave_costs  # import-time side effect, see above
import custom_components.cave_heating  # noqa: F401  (import-time side effect, see above)

from . import german_pairs


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let every test in this directory load the integrations in this repository."""


@pytest.fixture(autouse=True)
async def the_german_templates_render_in_the_same_states(
    hass: HomeAssistant, every_row_is_in_its_table: None
) -> AsyncIterator[None]:
    """After each test of this directory: every pair of an English and a German template, in the
    states the test left behind (``german_pairs``)."""
    yield
    german_pairs.check(hass)


def stray_rows(text: str) -> list[str]:
    """The table rows that the markdown card shows as raw text: a blank line ends a table, and
    what follows it is one again only with a header and its line of dashes."""
    lines = [line.strip() for line in text.splitlines()]
    return [
        line
        for number, line in enumerate(lines)
        if line.startswith("|")
        and (number == 0 or not lines[number - 1].startswith("|"))
        and not re.fullmatch(r"\|[|:\- ]+", "".join(lines[number + 1 : number + 2]))
    ]


@pytest.fixture(autouse=True)
def every_row_is_in_its_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever a test here renders has no row outside a table."""
    original = Template.async_render

    def render(self: Template, *args: Any, **kwargs: Any) -> Any:
        result = original(self, *args, **kwargs)
        assert not stray_rows(str(result)), result
        return result

    monkeypatch.setattr(Template, "async_render", render)
