"""Rule B3 of concept section 18.3 through Home Assistant: all lamps off when nobody is home.

The automations are the ones ``tools/render_dashboard.py`` writes from the applied ``lamps.yaml``,
loaded through the include in the repository's ``configuration.yaml``, with the real
``cave_heating`` and an ``input_boolean`` as its presence, on simulated Shelly Plug M Gen3 that
Home Assistant's real Shelly integration reaches over the network (``tests/devices/lamp_rig.py``).
Nothing here is written by hand for the test. Time is the test's own, and every time is invented.

Each test is a row of the device matrix (``tests/devices/capabilities.py``). "Switched off once"
is counted where it arrives: the ``switch.turn_off`` calls through Home Assistant per lamp, and
the relay commands the plug received.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant, callback

from tests.devices.capabilities import devices
from tests.devices.lamp_rig import (
    GARDEN,
    GUEST,
    HOLIDAY,
    HOME_MODE,
    KEPT,
    LIVING,
    NIGHT,
    OCCUPIED,
    PRESENCE,
    PRESENCE_GRACE,
    SWITCHED,
    LampRig,
    switch,
)

HOUR = 3600


@pytest.fixture
def lamps(hass: HomeAssistant, freezer: Any, simulated_home: Any) -> LampRig:
    return LampRig(hass, freezer, simulated_home)


def offs(rig: LampRig, *slugs: str) -> list[int]:
    return [rig.offs[switch(slug)] for slug in slugs]


def commands(rig: LampRig, *slugs: str) -> list[int]:
    return [rig.plug(slug).set_commands for slug in slugs]


async def all_off(rig: LampRig, *slugs: str) -> None:
    await rig.settle(lambda: all(rig.lamp(slug) == "off" for slug in slugs), "the lamps off")


def triggers(hass: HomeAssistant, automation_id: str) -> list[str]:
    """The ids of the triggers Home Assistant loaded for the automation of that id."""
    [entity] = [e for e in hass.data[DATA_COMPONENT].entities if e.unique_id == automation_id]
    assert entity.raw_config is not None
    return [trigger["id"] for trigger in entity.raw_config["triggers"]]


async def holiday_in_effect(rig: LampRig) -> None:
    """A holiday planned on the dashboard that begins two minutes from now and lasts two days."""
    await rig.plan_holiday(timedelta(minutes=2), timedelta(days=2))
    assert rig.state(HOLIDAY) == "planned"
    await rig.advance(150)
    assert rig.state(HOLIDAY) == "holiday"


# ------------------------------------------------------------- the home becomes away
@pytest.mark.parametrize(("device", "variant"), devices("lamps_off_when_the_home_becomes_away"))
async def test_lamps_off_when_the_home_becomes_away(
    lamps: LampRig, device: str, variant: str
) -> None:
    rig = await lamps.start(holiday=variant == "holiday", on=(LIVING, GARDEN))
    assert [rig.lamp(LIVING), rig.lamp(GARDEN)] == ["on", "on"]
    assert [rig.state(OCCUPIED), rig.state(HOME_MODE)] == ["on", "auto"]

    if variant == "presence":
        await rig.nobody_home()
    elif variant == "home-mode":
        await rig.home_mode("away")  # "Leaving now"
    else:
        await holiday_in_effect(rig)
    await all_off(rig, *SWITCHED)

    assert offs(rig, *SWITCHED) == [1, 1]
    assert commands(rig, *SWITCHED) == [1, 1]
    # Once: the home stays away, and a second way of being away switches nothing more.
    await rig.advance(HOUR, step=300)
    if variant != "home-mode":
        await rig.home_mode("away")
    else:
        await rig.nobody_home()
    await rig.quiet()
    assert offs(rig, *SWITCHED) == [1, 1]
    assert commands(rig, *SWITCHED) == [1, 1]
    assert sum(rig.ons.values()) == 0
    assert sum(rig.drops.values()) == 0, "every lamp went off by the change, none by a drop"


@pytest.mark.parametrize(("device", "variant"), devices("lamps_kept_on_when_away"))
async def test_lamps_kept_on_when_away(lamps: LampRig, device: str, variant: str) -> None:
    kept = NIGHT if variant == "off-when-away-false" else GUEST
    rig = await lamps.start(on=(*KEPT, LIVING))

    await rig.home_mode("away")
    await rig.nobody_home()
    await all_off(rig, LIVING)
    # Its plug dropping and coming back while away does not switch it either.
    await rig.wifi(kept, False)
    await rig.wifi(kept, True)
    await rig.quiet()

    assert rig.lamp(kept) == "on"
    assert offs(rig, kept) == [0]
    assert commands(rig, kept) == [0]
    assert offs(rig, LIVING) == [1]


# ------------------------------------------------------- a lamp switched on while away
@pytest.mark.parametrize(("device", "variant"), devices("lamps_switched_on_while_away"))
async def test_lamps_switched_on_while_away(lamps: LampRig, device: str, variant: str) -> None:
    """The owner accepted on 15 December 2026 that such a lamp goes off once its plug drops and
    comes back: the system keeps no state of its own (B1) and cannot tell it from a lamp that
    power brought back on."""
    rig = await lamps.start()
    await rig.home_mode("away")
    await rig.nobody_home()
    await rig.press(LIVING)  # at the plug, by hand
    assert rig.lamp(LIVING) == "on"

    await rig.advance(HOUR, step=300)
    assert rig.lamp(LIVING) == "on"
    assert offs(rig, LIVING) == [0]
    if variant == "stays-on":
        await rig.switch_on(GARDEN)  # from the dashboard or the phone
        await rig.advance(HOUR, step=300)
        assert [rig.lamp(LIVING), rig.lamp(GARDEN)] == ["on", "on"]
        assert offs(rig, *SWITCHED) == [0, 0]
        assert sum(rig.drops.values()) == 0
        return

    if variant == "wifi-loss":
        await rig.wifi(LIVING, False)
        await rig.wifi(LIVING, True)
    else:
        await rig.restart_plug_entry(LIVING)
    await all_off(rig, LIVING)

    assert offs(rig, LIVING) == [1]
    assert commands(rig, LIVING) == [1]
    assert not rig.plug(LIVING).output


@pytest.mark.parametrize(("device", "variant"), devices("lamps_back_on_while_away"))
async def test_lamps_back_on_while_away(lamps: LampRig, device: str, variant: str) -> None:
    rig = await lamps.start(on=(LIVING, GARDEN))
    if variant == "unavailable-at-the-change":
        await rig.wifi(LIVING, False)
        await rig.home_mode("away")
        await all_off(rig, GARDEN)
        # The unavailable plug was not switched: Home Assistant could not have reached it.
        assert rig.lamp(LIVING) == "unavailable"
        assert rig.plug(LIVING).output
        assert commands(rig, LIVING) == [0]
        await rig.wifi(LIVING, True)
    else:
        await rig.power(LIVING, False)
        await rig.nobody_home()
        await all_off(rig, GARDEN)
        assert commands(rig, LIVING) == [0]
        await rig.power(LIVING, True)  # "restore last": the lamp comes back on
    await all_off(rig, LIVING)

    assert offs(rig, *SWITCHED) == [1, 1]
    assert commands(rig, LIVING) == [1]
    assert not rig.plug(LIVING).output


# ------------------------------------------------------------- not away: nothing
@pytest.mark.parametrize(("device", "variant"), devices("lamps_back_while_home"))
async def test_lamps_back_while_home(lamps: LampRig, device: str, variant: str) -> None:
    if variant == "warm-up":
        # Without presence the home is occupied throughout: only the holiday could make it away.
        rig = await lamps.start(presence=False, holiday=True)
        # Two minutes from now for seven and a half hours: the warm-up begins seven hours before
        # the end, half an hour after the start.
        await rig.plan_holiday(timedelta(minutes=2), timedelta(hours=7, minutes=30))
        await rig.advance(40 * 60, step=60)
        assert rig.state(HOLIDAY) == "warmup"
        assert [rig.state(OCCUPIED), rig.state(HOME_MODE)] == ["on", "auto"]
    else:
        rig = await lamps.start(on=(LIVING,))
        await rig.nobody_home()
        await all_off(rig, LIVING)
        assert offs(rig, LIVING) == [1]
        rig.offs.clear()
        # cave_heating unloaded: its occupancy sensor and home mode are unavailable.
        assert await rig.hass.config_entries.async_unload(rig.heating_entry().entry_id)
        await rig.hass.async_block_till_done()
        assert [rig.state(OCCUPIED), rig.state(HOME_MODE)] == ["unavailable", "unavailable"]
    await rig.press(LIVING)

    await rig.wifi(LIVING, False)
    await rig.wifi(LIVING, True)
    await rig.quiet()

    assert rig.lamp(LIVING) == "on"
    assert offs(rig, LIVING) == [0]


@pytest.mark.parametrize("device", devices("lamps_nothing_on_when_coming_home"))
async def test_lamps_nothing_on_when_coming_home(lamps: LampRig, device: str) -> None:
    rig = await lamps.start(on=(LIVING, GARDEN))
    await rig.home_mode("away")
    await rig.nobody_home()
    await all_off(rig, *SWITCHED)

    await rig.someone_home()
    await rig.home_mode("auto")  # "Back home"
    await rig.advance(HOUR, step=300)

    assert [rig.lamp(LIVING), rig.lamp(GARDEN)] == ["off", "off"]
    assert sum(rig.ons.values()) == 0
    assert not rig.plug(LIVING).output
    assert not rig.plug(GARDEN).output


# ------------------------------------------------------------ changes that are none
@pytest.mark.parametrize(("device", "variant"), devices("lamps_no_change_to_away"))
async def test_lamps_no_change_to_away(lamps: LampRig, device: str, variant: str) -> None:
    hass = lamps.hass
    if variant == "presence-held":
        rig = await lamps.start(on=(LIVING,))
        # The presence entity unavailable (a router that reboots, a phone's app): it counts as
        # home after the grace (section 5.4), so the home never becomes away by presence.
        hass.states.async_set(PRESENCE, "unavailable")
        await rig.advance(PRESENCE_GRACE + 2 * HOUR, step=300)
        assert rig.state(OCCUPIED) == "on"
        assert rig.lamp(LIVING) == "on"
        assert offs(rig, LIVING) == [0]
        assert rig.drops[LIVING] == 0
        return

    rig = await lamps.start(holiday=True)
    # Away by all three entities, then a lamp switched on by hand.
    await rig.nobody_home()
    await rig.home_mode("away")
    await holiday_in_effect(rig)
    await rig.press(LIVING)
    seen: dict[str, list[tuple[str | None, str | None]]] = {}
    expected: dict[str, list[tuple[str | None, str | None]]]

    @callback  # in the event loop, in order: a plain function would run in the executor
    def record(event: Any) -> None:
        if event.data["entity_id"] in (OCCUPIED, HOME_MODE, HOLIDAY):
            old, new = event.data["old_state"], event.data["new_state"]
            seen.setdefault(event.data["entity_id"], []).append(
                (old and old.state, new and new.state)
            )

    hass.bus.async_listen("state_changed", record)
    entry = rig.heating_entry()
    if variant == "reload":
        # What `./cave apply` calls: the applied copy is read again in place, and the three keep
        # their states.
        await rig.call("cave_heating", "reload")
        await rig.advance(60)
        assert seen == {}
        # The entry reloaded (Home Assistant's own reload of the integration): each goes through
        # unavailable and comes back.
        assert await hass.config_entries.async_reload(entry.entry_id)
        expected = {
            OCCUPIED: [("off", "unavailable"), ("unavailable", "off")],
            HOME_MODE: [("away", "unavailable"), ("unavailable", "away")],
            HOLIDAY: [("holiday", "unavailable"), ("unavailable", "holiday")],
        }
    else:
        # A start of Home Assistant: no state yet, then each entity's first, from what
        # cave_heating stored before.
        assert await hass.config_entries.async_unload(entry.entry_id)
        for entity in (OCCUPIED, HOME_MODE, HOLIDAY):
            hass.states.async_remove(entity)
        await hass.async_block_till_done()
        seen.clear()
        assert await hass.config_entries.async_setup(entry.entry_id)
        expected = {OCCUPIED: [(None, "off")], HOME_MODE: [(None, "away")]}
        expected[HOLIDAY] = [(None, "holiday")]
    await hass.async_block_till_done()
    await rig.advance(60)

    assert {entity: changes[:2] for entity, changes in seen.items()} == expected
    assert rig.lamp(LIVING) == "on"
    assert offs(rig, LIVING) == [0]
    assert commands(rig, LIVING) == [0]
    assert rig.drops[LIVING] == 0


@pytest.mark.parametrize(("device", "variant"), devices("lamps_without_presence_or_holiday"))
async def test_lamps_without_presence_or_holiday(lamps: LampRig, device: str, variant: str) -> None:
    if variant == "no-holiday":
        rig = await lamps.start(holiday=False, on=(LIVING,))
        assert rig.state(HOLIDAY) is None
        assert triggers(rig.hass, "cave_lamps_off_when_away") == ["presence", "home_mode"]
        await rig.nobody_home()
        await all_off(rig, LIVING)
        assert offs(rig, LIVING) == [1]
        return

    rig = await lamps.start(presence=False, holiday=True, on=(LIVING,))
    assert triggers(rig.hass, "cave_lamps_off_when_away") == ["home_mode", "holiday"]
    assert rig.state(OCCUPIED) == "on"  # a home without presence is always occupied
    await rig.home_mode("away")
    await all_off(rig, LIVING)
    assert offs(rig, LIVING) == [1]
    await rig.home_mode("auto")
    await rig.switch_on(LIVING)

    await holiday_in_effect(rig)
    await all_off(rig, LIVING)

    assert offs(rig, LIVING) == [2]
