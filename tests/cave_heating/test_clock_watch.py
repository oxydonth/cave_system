"""A step of the server's clock is noticed and told (issue #259)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from custom_components import cave_heating
from custom_components.cave_heating import clock_watch
from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.link_watch import LinkWatch
from tests.cave_heating.fakes import FakeHome, config, room

NOON = datetime(2026, 1, 20, 12, tzinfo=UTC)
ONE = timedelta(minutes=1)


class Clocks:
    """The wall clock (the freezer) and the loop's monotonic clock, moved apart at will."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.steady = 1000.0

    async def pass_interval(self, step: timedelta = timedelta()) -> None:
        """A minute passes for both clocks, and the wall clock is moved by ``step``."""
        self.steady += ONE.total_seconds()
        self.freezer.tick(ONE + step)
        # Every timer, the check's interval among them: the others arm themselves again.
        async_fire_time_changed(self.hass, fire_all=True)
        await self.hass.async_block_till_done()


@pytest.fixture
def clocks(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> Clocks:
    freezer.move_to(NOON)
    found = Clocks(hass, freezer)
    monkeypatch.setattr(clock_watch, "monotonic", lambda _hass: found.steady)
    return found


async def started(hass: HomeAssistant, home: FakeHome) -> list[ServiceCall]:
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.thermostat("climate.living_trv")
    await home.start(config(room("living", "climate.living_trv")))
    return sent


def notice(hass: HomeAssistant) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, "clock_step")


def told(sent: list[ServiceCall]) -> list[str]:
    return [
        call.data["message"]
        for call in sent
        if call.data["notification_id"] == "cave_heating_clock_step"
    ]


@pytest.mark.parametrize(
    "step",
    [
        timedelta(hours=-11),
        timedelta(hours=11),  # also a server that slept: its monotonic clock stood still
        timedelta(minutes=-6),
        timedelta(minutes=6),
    ],
)
async def test_a_step_is_told_once(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, step: timedelta
) -> None:
    sent = await started(hass, home)
    await clocks.pass_interval()
    assert notice(hass) is None
    await clocks.pass_interval(step)
    found = notice(hass)
    assert found is not None
    assert not found.is_persistent  # the restart that it asks for removes it
    await clocks.pass_interval()
    await clocks.pass_interval(step)
    [message] = told(sent)
    assert "clock is right, then restart Home Assistant" in message


@pytest.mark.parametrize("step", [timedelta(minutes=-4), timedelta(minutes=4)])
async def test_small_corrections_never_add_up(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, step: timedelta
) -> None:
    sent = await started(hass, home)
    for _ in range(12):
        await clocks.pass_interval(step)
    assert notice(hass) is None
    assert told(sent) == []


@pytest.mark.parametrize(
    "change",  # the nights on which Europe/Berlin's clocks go forward and back, in UTC
    [datetime(2026, 3, 29, 1, tzinfo=UTC), datetime(2026, 10, 25, 1, tzinfo=UTC)],
)
async def test_daylight_saving_is_no_step(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, change: datetime
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    clocks.freezer.move_to(change - timedelta(minutes=12))
    sent = await started(hass, home)
    for _ in range(5):
        await clocks.pass_interval()
    assert notice(hass) is None
    assert told(sent) == []


async def test_a_clock_changed_before_the_start_is_not_told(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks
) -> None:
    clocks.freezer.move_to(NOON - timedelta(days=3))
    sent = await started(hass, home)
    await clocks.pass_interval()
    assert notice(hass) is None
    assert told(sent) == []


async def test_a_step_before_a_reload_of_the_entry_is_told(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks
) -> None:
    sent = await started(hass, home)
    await clocks.pass_interval()
    clocks.freezer.tick(timedelta(hours=11))  # no check runs before the reload
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await clocks.pass_interval()
    assert notice(hass) is not None
    assert len(told(sent)) == 1


async def test_a_step_while_the_entry_is_set_up_is_told(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first reading is taken before the entry, its schedules' listeners among it, is set up."""
    original = cave_heating.async_get_link_watch

    async def stepping(found: HomeAssistant) -> LinkWatch:
        clocks.freezer.tick(timedelta(hours=11))
        return await original(found)

    monkeypatch.setattr(cave_heating, "async_get_link_watch", stepping)
    sent = await started(hass, home)
    await clocks.pass_interval()
    assert len(told(sent)) == 1


async def test_a_reload_of_the_entry_tells_nothing_again(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks
) -> None:
    sent = await started(hass, home)
    await clocks.pass_interval(timedelta(hours=1))
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await clocks.pass_interval(timedelta(hours=1))
    assert notice(hass) is not None
    assert len(told(sent)) == 1


async def test_a_check_that_fails_is_logged_once_and_the_heating_goes_on(
    hass: HomeAssistant,
    home: FakeHome,
    clocks: Clocks,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await started(hass, home)

    def broken(_hass: HomeAssistant) -> float:
        raise RuntimeError("no clock")

    monkeypatch.setattr(clock_watch, "monotonic", broken)
    await clocks.pass_interval()
    await clocks.pass_interval()
    assert caplog.text.count("The check for a step of the server's clock failed") == 1
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_living", "temperature": 23},
        blocking=True,
    )
    await home.advance(clocks.freezer, timedelta(minutes=1))
    assert home.state("climate.living_trv").attributes["temperature"] == 23
