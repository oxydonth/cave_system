"""What the heating sends and shows with the setting on Deutsch (WP73): the summer mode's
notification (as every one of ``runtime.notify``), the mould guard's, and the problem sensor."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall

from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_heating.test_mould_ha import (
    HOUR,
    MIN,
    Notes,
    berlin,  # noqa: F401  (fixture)
    keep,
    notes,  # noqa: F401  (fixture)
    restart,
    started,
)
from tests.cave_heating.test_summer_mode import COLD, WARM, days
from tests.cave_heating.test_summer_mode import started as summer_started

SETTING = "input_select.cave_message_language"


async def test_the_mould_guard_warns_in_german_and_shows_it_again_so(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    await started(home)
    await keep(home, freezer, 121 * MIN)
    (first,) = notes.sent()
    assert first["title"] == "Schimmelgefahr"
    assert first["message"].startswith("Schlafzimmer: Seit 2 Std. besteht Schimmelgefahr. An der")
    assert "Lüfte kurz mit weit geöffnetem Fenster" in first["message"]
    assert ".." not in first["message"]
    assert [button["title"] for button in first["actions"]] == ["Dashboard öffnen"]
    hass.states.async_set(SETTING, "English")
    await restart(hass, freezer, 5 * MIN)
    await keep(home, freezer, HOUR)
    again = notes.sent()[-1]
    assert (again["title"], again["message"]) == (first["title"], first["message"])


async def test_the_summer_mode_tells_it_in_german(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    calls: list[dict[str, object]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    hass.states.async_set(SETTING, "Deutsch")
    await summer_started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    await home.settle()
    (call,) = calls
    assert call["title"] == "Heizung"
    message = str(call["message"])
    assert message.startswith("Sommer: Die Heizung ist ausgeschaltet (Modus „Aus (Sommer)“).")
    assert "lag 3 Tage in Folge" in message
    assert "20,0 °C" in message


async def test_the_problem_sensor_follows_the_setting_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await home.thermostat("climate.living_trv", target=21.0)
    await home.start(config(room("living_room", "climate.living_trv")))
    trv.set_available(False)
    await home.advance(freezer, 3 * HOUR)

    def messages() -> list[str]:
        return list(home.state("binary_sensor.cave_living_room_problem").attributes["messages"])

    assert messages() == ["climate.living_trv is unavailable"]
    hass.states.async_set(SETTING, "Deutsch")
    await home.settle()
    assert messages() == ["climate.living_trv ist nicht erreichbar"]
