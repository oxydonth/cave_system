"""A home with both of its switches, ``switch.cave_preheat`` and ``switch.cave_window_reminder``.

The switch platform adds them together (``add_home`` in ``switch.py``), each only while its block
is in ``heating.yaml`` (concept sections 5.9, P10, and 5.10), and a reload removes the one whose
block it drops and keeps the other as it was. The dashboard generated from the same file has one
tile of each, and of the room's pre-heat sensor one line, naming exactly the entities Home
Assistant has (issue #108). Each feature alone is tested in ``test_window_reminder_ha.py``,
``tests/fritz_home/test_preheat.py`` and ``tests/tools/``.
"""

from __future__ import annotations

import re
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FakeHome, config, room
from tools.render_dashboard import build_dashboard, check_dashboard, parse_home, render

TRV: Final = "climate.bad_heizung"
CONTACT: Final = "binary_sensor.bad_fenster_window"
SCHEDULE: Final = "schedule.bad"
PREHEAT: Final = "switch.cave_preheat"
REMINDER: Final = "switch.cave_window_reminder"
PREHEAT_SENSOR: Final = "sensor.cave_bathroom_preheat"
# The entities of the two blocks, as Home Assistant and the dashboard name them.
OWN: Final = re.compile(r"switch\.cave_\w+|sensor\.cave_\w+_preheat")
UNIQUE: Final = {PREHEAT: "home_preheat", REMINDER: "home_window_reminder"}


def heating(*, preheat: bool = True, reminder: bool = True) -> dict[str, Any]:
    """The bathroom, with its schedule and window, and the blocks asked for."""
    blocks: dict[str, Any] = {}
    if preheat:
        blocks["preheat"] = {}
    if reminder:
        blocks["window_reminder"] = {}
    bathroom = room("bathroom", TRV, name="Bad", windows=[CONTACT], schedule=SCHEDULE)
    return config(bathroom, timing={"debounce": 0}, **blocks)


def shown(hass: HomeAssistant, data: dict[str, Any]) -> set[str]:
    """The entities of the two blocks in Home Assistant, after checking that the dashboard of
    the same file names exactly these, each once."""
    dashboard = build_dashboard(parse_home(data))
    assert check_dashboard(dashboard) == []
    named = OWN.findall(render(dashboard))
    assert len(named) == len(set(named)), named
    existing = {state.entity_id for state in hass.states.async_all()}
    existing = {entity_id for entity_id in existing if OWN.fullmatch(entity_id)}
    assert set(named) == existing
    registry = er.async_get(hass)
    for entity_id, unique_id in UNIQUE.items():
        found = registry.async_get_entity_id("switch", DOMAIN, unique_id)
        assert found == (entity_id if entity_id in existing else None), entity_id
    return existing


async def turn(hass: HomeAssistant, entity_id: str, on: bool) -> None:
    service = "turn_on" if on else "turn_off"
    await hass.services.async_call("switch", service, {"entity_id": entity_id}, blocking=True)


async def test_both_switches_come_together_and_each_goes_with_its_block(
    hass: HomeAssistant, home: FakeHome
) -> None:
    home.set(CONTACT, "off")
    home.set(SCHEDULE, "off")
    await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(heating())
    assert shown(hass, heating()) == {PREHEAT, REMINDER, PREHEAT_SENSOR}
    # Each as the first time: the pre-heat off (the owner's decision 4), the reminder on.
    assert (home.state(PREHEAT).state, home.state(REMINDER).state) == ("off", "on")
    await turn(hass, PREHEAT, True)
    await turn(hass, REMINDER, False)

    await home.reload(heating(reminder=False))
    assert shown(hass, heating(reminder=False)) == {PREHEAT, PREHEAT_SENSOR}
    assert home.state(PREHEAT).state == "on"
    await home.reload(heating())
    assert shown(hass, heating()) == {PREHEAT, REMINDER, PREHEAT_SENSOR}
    assert (home.state(PREHEAT).state, home.state(REMINDER).state) == ("on", "on")

    await turn(hass, REMINDER, False)
    await home.reload(heating(preheat=False))
    assert shown(hass, heating(preheat=False)) == {REMINDER}
    assert home.state(REMINDER).state == "off"
    await home.reload(heating())
    assert shown(hass, heating()) == {PREHEAT, REMINDER, PREHEAT_SENSOR}
    # Without its block the pre-heat forgot what it had (P10): off, as the first time.
    assert (home.state(PREHEAT).state, home.state(REMINDER).state) == ("off", "off")

    await home.reload(heating(preheat=False, reminder=False))
    assert shown(hass, heating(preheat=False, reminder=False)) == set()

    # A restart keeps both, each as it was.
    await home.reload(heating())
    await turn(hass, PREHEAT, True)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert shown(hass, heating()) == {PREHEAT, REMINDER, PREHEAT_SENSOR}
    assert (home.state(PREHEAT).state, home.state(REMINDER).state) == ("on", "on")
