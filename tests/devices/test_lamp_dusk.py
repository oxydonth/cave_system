"""Rule B9 of concept section 18.3 through Home Assistant: a lamp on at dusk while someone is home,
off at a set time.

The automation is the one ``tools/render_dashboard.py`` writes from the applied ``lamps.yaml``,
loaded through the include in the repository's ``configuration.yaml``, with the real
``cave_heating`` and an ``input_boolean`` as its presence, on simulated Shelly Plug M Gen3 that
Home Assistant's real Shelly integration reaches (``tests/devices/lamp_rig.py``). The sun is Home
Assistant's own: its ``sun`` trigger and condition compute sunset for the test configuration's
location (the test library's, not a home's), and the clock is moved across it. Every time is
invented: the day is the one after the test runs, and each moment is taken from that day's sunset.

Each test is a row of the device matrix (``tests/devices/capabilities.py``). What reached a plug
is counted where it arrives: the ``switch.turn_on`` and ``switch.turn_off`` calls through Home
Assistant per lamp, and the relay commands the plug received.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

import pytest
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_next
from homeassistant.util import dt as dt_util

from tests.devices.capabilities import devices
from tests.devices.lamp_rig import GARDEN, LAMPS, OCCUPIED, LampRig, switch

MINUTES_FROM_SUNSET = -15  # as the owner's: a quarter of an hour before sunset
DUSK_ID = f"cave_lamp_dusk_{GARDEN}"


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The automation's ``time`` trigger keeps the timer of its next moment when Home Assistant
    stops, which the test library would report as a leak of the test."""
    return True


@pytest.fixture
def lamps(hass: HomeAssistant, freezer: Any, simulated_home: Any) -> LampRig:
    return LampRig(hass, freezer, simulated_home)


def tomorrows_dusk(hass: HomeAssistant) -> datetime:
    """Sunset plus the offset on the day after today, at the test configuration's location."""
    sunset = get_astral_event_next(hass, "sunset", dt_util.utcnow() + timedelta(days=1))
    return sunset + timedelta(minutes=MINUTES_FROM_SUNSET)


def clock(moment: datetime) -> str:
    return dt_util.as_local(moment).strftime("%H:%M")


def after_midnight(dusk: datetime, hour: int, minute: int) -> datetime:
    """The local time ``hour:minute`` in the night after ``dusk``."""
    day = dt_util.as_local(dusk).date() + timedelta(days=1)
    return dt_util.start_of_local_day(day) + timedelta(hours=hour, minutes=minute)


def same_evening(dusk: datetime, hours: int) -> datetime:
    """``hours`` after dusk, to the minute: the same evening, wherever the test runs."""
    moment = (dusk + timedelta(hours=hours)).replace(second=0, microsecond=0)
    local = dt_util.as_local(moment)
    assert local.date() == dt_util.as_local(dusk).date()
    assert local.time() >= time(12), "an off time from 12:00 on is the same evening"
    return moment


def with_dusk(off_at: str, slug: str = GARDEN) -> dict[str, Any]:
    """The rig's lamps, the one of ``slug`` with ``dusk``."""
    return {
        **LAMPS,
        "lamps": [
            {**lamp, "dusk": {"minutes_from_sunset": MINUTES_FROM_SUNSET, "off_at": off_at}}
            if lamp["id"] == slug
            else lamp
            for lamp in LAMPS["lamps"]
        ],
    }


async def start(
    lamps: LampRig, off_at: str | datetime, *, presence: bool = True, before: float = 10
) -> tuple[LampRig, datetime]:
    """The home, ``before`` minutes before tomorrow's dusk, with the winter garden's lamp
    switched on at dusk and off at ``off_at``; every lamp off."""
    dusk = tomorrows_dusk(lamps.hass)
    text = clock(off_at) if isinstance(off_at, datetime) else off_at
    rig = await lamps.start(
        presence=presence, lamps=with_dusk(text), at=dusk - timedelta(minutes=before)
    )
    assert rig.lamp(GARDEN) == "off"
    return rig, dusk


async def until(rig: LampRig, moment: datetime) -> None:
    """Move the clock to ``moment``, in steps of five minutes."""
    seconds = (moment - dt_util.utcnow()).total_seconds()
    assert seconds > 0, f"{moment} is not ahead"
    await rig.advance(seconds, step=300)


def ons(rig: LampRig) -> int:
    return rig.ons[switch(GARDEN)]


def offs(rig: LampRig) -> int:
    return rig.offs[switch(GARDEN)]


def commands(rig: LampRig) -> int:
    return rig.plug(GARDEN).set_commands


async def lamp_on(rig: LampRig) -> None:
    await rig.settle(lambda: rig.lamp(GARDEN) == "on", "the winter garden's lamp on")


async def lamp_off(rig: LampRig) -> None:
    await rig.settle(lambda: rig.lamp(GARDEN) == "off", "the winter garden's lamp off")


def trigger_ids(hass: HomeAssistant) -> list[str]:
    [entity] = [e for e in hass.data[DATA_COMPONENT].entities if e.unique_id == DUSK_ID]
    assert entity.raw_config is not None
    return [trigger["id"] for trigger in entity.raw_config["triggers"]]


# --------------------------------------------------------------------------- on at dusk
@pytest.mark.parametrize(("device", "variant"), devices("lamps_on_at_dusk"))
async def test_lamps_on_at_dusk(lamps: LampRig, device: str, variant: str) -> None:
    hass = lamps.hass
    rig, dusk = await start(lamps, "23:30", presence=variant != "no-presence")
    if variant == "no-presence":
        # Always occupied: there is no arrival, and dusk acts unless the home is sent away.
        assert rig.state(OCCUPIED) == "on"
        assert trigger_ids(hass) == ["dusk", "off_at"]
    else:
        assert trigger_ids(hass) == ["dusk", "arrival", "off_at"]
    if variant == "away":
        await rig.nobody_home()
    elif variant == "sent-away":
        await rig.home_mode("away")  # "Leaving now", with the phones still at home
        assert rig.state(OCCUPIED) == "on"
    elif variant == "unavailable":
        await rig.wifi(GARDEN, False)

    await until(rig, dusk - timedelta(minutes=1))
    assert rig.lamp(GARDEN) in ("off", "unavailable")
    assert ons(rig) == 0
    await until(rig, dusk + timedelta(minutes=5))
    if variant in ("home", "no-presence"):
        await lamp_on(rig)
        # Once: the evening goes on, and nothing switches it again.
        await rig.advance(3600, step=300)
        assert rig.lamp(GARDEN) == "on"
        assert (ons(rig), commands(rig)) == (1, 1)
        assert sum(rig.ons.values()) == 1, "only the lamp with dusk"
        return

    await rig.quiet()
    if variant == "unavailable":
        assert rig.lamp(GARDEN) == "unavailable"
        # Back later: no edge, so it stays off.
        await rig.wifi(GARDEN, True)
        await rig.advance(1800, step=300)
    assert rig.lamp(GARDEN) == "off"
    assert not rig.plug(GARDEN).output
    assert (ons(rig), commands(rig)) == (0, 0)


# -------------------------------------------------------------- on when someone comes home
@pytest.mark.parametrize(("device", "variant"), devices("lamps_on_when_coming_home"))
async def test_lamps_on_when_coming_home(lamps: LampRig, device: str, variant: str) -> None:
    hass = lamps.hass
    if variant == "before-dusk":
        rig, dusk = await start(lamps, "23:30", before=30)
        await rig.nobody_home()
        await rig.someone_home()  # twenty minutes before dusk
        await rig.quiet()
        assert (rig.lamp(GARDEN), ons(rig)) == ("off", 0)
        await until(rig, dusk + timedelta(minutes=5))
        await lamp_on(rig)
        assert (ons(rig), commands(rig)) == (1, 1)
        return

    off_at: str | datetime
    if variant == "after-dusk":
        off_at = "23:30"
    elif variant == "after-the-off-time":
        off_at = same_evening(tomorrows_dusk(hass), 2)
    else:  # after midnight, before an off time that is after midnight too
        off_at = "00:30"
    rig, dusk = await start(lamps, off_at)
    await rig.nobody_home()
    await until(rig, dusk + timedelta(minutes=5))
    assert (rig.lamp(GARDEN), ons(rig)) == ("off", 0)

    if variant == "after-dusk":
        await rig.advance(1800, step=300)
    elif variant == "after-the-off-time":
        assert isinstance(off_at, datetime)
        await until(rig, off_at + timedelta(minutes=10))
    else:
        await until(rig, after_midnight(dusk, 0, 10))
    await rig.someone_home()

    if variant == "after-the-off-time":
        await rig.advance(1800, step=300)
        assert rig.lamp(GARDEN) == "off"
        assert (ons(rig), commands(rig)) == (0, 0)
        return
    await lamp_on(rig)
    assert (ons(rig), commands(rig)) == (1, 1)
    if variant == "after-midnight":
        # And off at its time, half past midnight.
        await until(rig, after_midnight(dusk, 0, 35))
        await lamp_off(rig)
        assert (offs(rig), commands(rig)) == (1, 2)


# ------------------------------------------------------------------------ off at the off time
@pytest.mark.parametrize(("device", "variant"), devices("lamps_off_at_the_off_time"))
async def test_lamps_off_at_the_off_time(lamps: LampRig, device: str, variant: str) -> None:
    hass = lamps.hass
    off_at = same_evening(tomorrows_dusk(hass), 2) if variant == "same-evening" else None
    rig, dusk = await start(lamps, off_at or "00:30")
    await until(rig, dusk + timedelta(minutes=5))
    await lamp_on(rig)
    if off_at is None:
        # The evening goes on past midnight: still on at ten past, off at half past.
        off_at = after_midnight(dusk, 0, 30)
        await until(rig, after_midnight(dusk, 0, 10))
        assert rig.lamp(GARDEN) == "on"
        assert offs(rig) == 0

    await until(rig, off_at - timedelta(minutes=1))
    assert rig.lamp(GARDEN) == "on"
    await until(rig, off_at + timedelta(minutes=5))
    await lamp_off(rig)
    assert (ons(rig), offs(rig), commands(rig)) == (1, 1, 2)
    # Once, and the other lamps are left alone.
    await rig.advance(3600, step=300)
    assert (ons(rig), offs(rig), commands(rig)) == (1, 1, 2)
    assert sum(rig.offs.values()) == 1


# --------------------------------------------------------------------- hand changes hold
@pytest.mark.parametrize(("device", "variant"), devices("lamps_dusk_respects_hand_changes"))
async def test_lamps_dusk_respects_hand_changes(lamps: LampRig, device: str, variant: str) -> None:
    hass = lamps.hass
    off_at = same_evening(tomorrows_dusk(hass), 2)
    rig, dusk = await start(lamps, off_at)
    await until(rig, dusk + timedelta(minutes=5))
    await lamp_on(rig)

    if variant == "off-after-dusk":
        await rig.press(GARDEN)  # at the plug, by hand
        assert rig.lamp(GARDEN) == "off"
        # It stays off for the rest of the evening, past the off time.
        await until(rig, off_at + timedelta(minutes=30))
        assert rig.lamp(GARDEN) == "off"
        assert (ons(rig), offs(rig), commands(rig)) == (1, 0, 1)
        return

    await until(rig, off_at + timedelta(minutes=5))
    await lamp_off(rig)
    await rig.switch_on(GARDEN)  # from the dashboard, after the off time
    assert ons(rig) == 2
    # It stays on through the night, until the next day's edges.
    await until(rig, after_midnight(dusk, 3, 0))
    assert rig.lamp(GARDEN) == "on"
    assert (ons(rig), offs(rig), commands(rig)) == (2, 1, 3)


# --------------------------------------------------------------------- nothing acts later
@pytest.mark.parametrize(("device", "variant"), devices("lamps_dusk_never_acts_later"))
async def test_lamps_dusk_never_acts_later(lamps: LampRig, device: str, variant: str) -> None:
    """Between dusk and the off time, with the lamp switched off by hand: nothing restored at a
    start, no change from unavailable and no reload of the automations is an edge."""
    hass = lamps.hass
    off_at = same_evening(tomorrows_dusk(hass), 2)
    rig, dusk = await start(lamps, off_at)
    await until(rig, dusk + timedelta(minutes=5))
    await lamp_on(rig)
    await rig.press(GARDEN)
    assert rig.lamp(GARDEN) == "off"

    if variant == "automation-reload":
        # What `./cave apply` and the update do after writing the automations.
        await rig.call("automation", "reload")
    elif variant == "from-unavailable":
        # The occupancy sensor unavailable for a moment and back, while the home mode is not:
        # a change from unavailable, which is no arrival.
        hass.states.async_set(OCCUPIED, "unavailable")
        await hass.async_block_till_done()
        hass.states.async_set(OCCUPIED, "on")
        await hass.async_block_till_done()
    else:
        # A start of Home Assistant: the home's entities get their first state from what
        # cave_heating stored, the plug's entry loads after the automations, and the
        # automations are loaded afresh.
        entry = rig.heating_entry()
        assert await hass.config_entries.async_unload(entry.entry_id)
        hass.states.async_remove(OCCUPIED)
        await hass.async_block_till_done()
        await rig.call("automation", "reload")
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert rig.state(OCCUPIED) == "on"
        await rig.restart_plug_entry(GARDEN)
    await rig.advance(1800, step=300)

    assert rig.lamp(GARDEN) == "off"
    assert (ons(rig), offs(rig), commands(rig)) == (1, 0, 1)
    # The edges still act: someone leaves and comes back while it is evening.
    await rig.nobody_home()
    await rig.someone_home()
    await lamp_on(rig)
    assert (ons(rig), commands(rig)) == (2, 2)
