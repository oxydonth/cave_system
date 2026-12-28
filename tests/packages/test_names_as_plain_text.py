"""A device's name in the package's own notifications is shown as plain text (concept section 6):
escaped in the UI, which reads Markdown, and without the signs of HTML on a phone. That the
template follows ``shown.py`` for any text is asked in
``tests/tools/templates/test_shown_rules.py``.
"""

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import async_mock_service

from tests.packages.helpers import advance, load_package
from tests.packages.test_restarts_and_limits import BATTERY, add_device, restart, use_phone

NAME = "*Hall* [x](y)\n<b>one</b> \N{RIGHT-TO-LEFT OVERRIDE}two"
IN_UI = r"\*Hall\* \[x\]\(y\) \<b\>one\<\/b\> two"
ON_PHONE = "*Hall* [x](y) bone/b two"
SENSOR = "sensor.hall_contact_battery"


@pytest.fixture
def phone(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "test_phone")


async def test_a_low_batterys_name_is_plain_text(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    shown = await load_package(hass, freezer)
    await use_phone(hass)

    hass.states.async_set(SENSOR, "9", {**BATTERY, "friendly_name": NAME})
    await advance(hass, freezer, 1)

    assert shown.written == {f"cave_battery_{SENSOR}": rf"{IN_UI} is at 9 \%"}
    assert [call.data["message"] for call in phone] == [f"{ON_PHONE} is at 9 %"]


async def test_an_unavailable_devices_name_is_plain_text(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    shown = await load_package(hass, freezer)
    await use_phone(hass)

    add_device(hass, NAME, {"sensor.one": "unavailable"})
    await advance(hass, freezer, 61)

    said = "has been unavailable for more than 60 minutes"
    assert list(shown.written.values()) == [f"{IN_UI} {said}"]
    assert [call.data["message"] for call in phone] == [f"{ON_PHONE} {said}"]


async def test_the_names_in_a_summary_are_plain_text(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    await load_package(hass, freezer)
    await use_phone(hass)

    for number in range(4):
        name = f"<b>{number}</b>"
        hass.states.async_set(f"sensor.b{number}", "9", {**BATTERY, "friendly_name": name})
    await advance(hass, freezer, 1)

    said = "; ".join(f"b{number}/b is at 9 %" for number in range(4))
    assert [call.data["message"] for call in phone] == [f"4 new: {said}"]


async def test_a_name_shown_again_after_a_restart_is_plain_text(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    """Also one that an earlier release reported, which stored the sentence as it was."""
    hass.states.async_set(SENSOR, "9", {**BATTERY, "friendly_name": NAME})
    sentence = f"{NAME} is at 9 %"
    sent = {"battery": {"sent": {SENSOR: ["Low battery", sentence]}}}
    shown = await restart(hass, {"battery": {SENSOR: sentence}}, sent)

    assert shown.written == {f"cave_battery_{SENSOR}": rf"{IN_UI} is at 9 \%"}
    assert phone == []


@pytest.mark.parametrize(
    "name", ["Käse & Brot", "Tür (Flur) 2", "Wi-Fi R&D", "Bad: Heizung/Licht, 1.0", "Zoë's Uhr"]
)
async def test_an_ordinary_name_reads_as_it_is(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall], name: str
) -> None:
    shown = await load_package(hass, freezer)
    await use_phone(hass)

    hass.states.async_set(SENSOR, "9", {**BATTERY, "friendly_name": name})
    await advance(hass, freezer, 1)

    assert shown.messages == [f"{name} is at 9 %"]
    # An "&" in front of a letter could begin an HTML entity, and a phone may read one.
    assert [call.data["message"] for call in phone] == [f"{name.replace('&D', 'D')} is at 9 %"]
