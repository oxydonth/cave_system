"""The German dashboard's templates in a real Home Assistant (work package 79, rule N13): numbers,
dates, durations and periods as a German household writes them, and every template of every input
of the guard renders."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.dashboard_inputs import inputs, render_home
from tools import render_dashboard as generator

from .test_marked_templates import _markdown


def german(hass: HomeAssistant, body: str) -> str:
    with generator.speaking("de"):
        source = generator._with_helpers(body)
    return str(Template(source, hass).async_render(parse_result=False)).strip()


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("cave_number(20.5)", "20,5"),
        ("cave_number('-3.25')", "-3,25"),
        ("cave_number(12)", "12"),
        ("cave_number('1.2.3')", "1.2.3"),
        ("cave_number('unavailable')", "nicht verfügbar"),
        ("cave_number('unknown')", "unbekannt"),
        ("cave_date(as_datetime('2030-01-07T06:05:00'), 'clock')", "06:05"),
        ("cave_date(as_datetime('2030-01-07T06:05:00'), 'long')", "07.01.2030, 06:05"),
        ("cave_date(as_datetime('2030-03-05T06:05:00'), 'day_month')", "5. März"),
        ("cave_date(as_datetime('2030-01-07T06:05:00'), 'weekday')", "Mo 07.01."),
        ("cave_date(200, 'duration')", "3 Std. 20 Min."),
        ("cave_date(60, 'duration')", "1 Std. 0 Min."),
        ("cave_date(5, 'duration')", "5 Min."),
        ("cave_date('unknown', 'duration')", "unbekannt"),
        ("cave_date('2030-01-07')", "07.01.2030"),
        ("cave_date('2030-12')", "Dezember 2030"),
        ("cave_date('12-31')", "31.12."),
        ("cave_date('2030-01-01 to 2030-12-31')", "01.01.2030 bis 31.12.2030"),
        ("cave_date('the winter')", "the winter"),
        ("cave_date('unavailable')", "nicht verfügbar"),
    ],
)
async def test_numbers_and_dates_are_written_the_german_way(
    hass: HomeAssistant, body: str, expected: str
) -> None:
    assert german(hass, f"{{{{ {body} }}}}") == expected


async def test_every_german_template_of_every_input_renders(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    templates = {
        content
        for name, home in inputs().items()
        for text in render_home(home, tmp_path / name, "de")
        for content in _markdown(yaml.safe_load(text))
    }

    assert len(templates) > 20
    for template in templates:  # a template that cannot be read or fails raises here
        Template(template, hass).async_render(parse_result=False)
