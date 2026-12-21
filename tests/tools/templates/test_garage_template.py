"""The garage door card's template, rendered by Home Assistant's own template engine, strictly
as the markdown card does, against the real cave_garage with a fake relay."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.template import Template

import custom_components.cave_garage  # noqa: F401  (import-time side effect, see conftest)
from tests.cave_garage.fakes import BASE, Garage
from tools.render_dashboard import render_file

GOLDEN = Path(__file__).parents[1] / "golden" / "garage_no_barrier"


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    return str(tmp_path)


def _template() -> str:
    dashboard = yaml.safe_load(render_file(GOLDEN / "heating.yaml", garage=GOLDEN / "garage.yaml"))
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    for section in more["sections"]:
        for card in section["cards"]:
            if card["type"] == "markdown" and "last_refusal" in card["content"]:
                return str(card["content"])
    raise AssertionError("no garage template")


def _render(hass: HomeAssistant) -> list[str]:
    text = Template(_template(), hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


async def test_before_the_integration_has_loaded(hass: HomeAssistant) -> None:
    assert _render(hass) == ["No problem."]


async def test_a_refusal_and_a_problem_as_a_person_reads_them(
    hass: HomeAssistant, freezer: Any
) -> None:
    garage = Garage(hass, freezer)
    await garage.async_setup()
    await garage.async_start(BASE)
    assert _render(hass) == ["No problem."]
    garage.contact(closed=False)
    with pytest.raises(ServiceValidationError):
        await garage.open()
    lines = _render(hass)
    assert lines[0] == "No problem."
    assert lines[1].startswith("**Last refused**: The contact says the door is not closed")
    garage.contact(closed=True)
    await garage.advance(1)
    await garage.open()  # the fake door does not move: the problem stands after the check
    await garage.advance(10)
    lines = _render(hass)
    assert lines[0] == "**Problem:**"
    assert lines[1].startswith("- The command to open the garage door at ")
    assert lines[2] == "Look at the door, then press “Clear problem”."
    assert garage.relay.on_commands == 1
    garage.relay.cancel_timer()
