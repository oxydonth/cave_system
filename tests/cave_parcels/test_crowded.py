"""A list that strangers or old messages fill, halves of pairs, and messages that are refused
(concept section 19.3, P2, P6 to P8), through the integration."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_fire_time_changed

from . import messages as m
from .rig import Home, raw, server

pytestmark = pytest.mark.usefixtures("socket_enabled")

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
TODAY = m.SENT.date()


@pytest.fixture
async def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Any:
    freezer.move_to(m.SENT + timedelta(hours=1))
    with server() as mailbox:
        yield Home(hass, mailbox)


def dhl(index: int, day: date | None, sent: datetime = m.SENT) -> bytes:
    """A DHL message of a parcel of its own, expected on ``day``."""
    mail = m.DHL_ANNOUNCED.changed(m.DHL_NUMBER, f"JJD{index:018d}")
    line = "\n*— am Dienstag, den 14.04. —*"
    said = "" if day is None else f"\n*— am {WEEKDAYS[day.weekday()]}, den {day:%d.%m.} —*"
    return raw(mail.changed(line, said), sent=sent)


def real(day: date, sent: datetime) -> bytes:
    mail = m.HERMES_TODAY.changed(
        "Montag, 13.04.2026", f"{WEEKDAYS[day.weekday()]}, {day:%d.%m.%Y}"
    )
    return raw(mail, sent=sent)


def carriers(home: Home) -> list[str]:
    return [line["carrier"] for line in home.attributes["parcels"]]


@pytest.mark.parametrize("later", [0, 1, 3])
@pytest.mark.parametrize("days", [(0, 10, 21), (None,)], ids=["with days", "without days"])
async def test_a_flood_keeps_a_real_parcel_out_for_a_day_at_most(
    home: Home, freezer: FrozenDateTimeFactory, days: tuple[int | None, ...], later: int
) -> None:
    await home.start()
    flood = [
        dhl(n, None if (ahead := days[n % len(days)]) is None else TODAY + timedelta(days=ahead))
        for n in range(150)
    ]
    if later:
        await home.arrive(*flood)
        freezer.tick(timedelta(days=later))
        flood = []
    sent = m.SENT + timedelta(days=later)
    await home.arrive(*flood, real(sent.date(), sent))
    assert "hermes" in carriers(home)


@pytest.mark.parametrize("later", [1, 5, 10])
async def test_a_flood_that_waits_in_a_shop_keeps_no_parcel_of_today_out(
    home: Home, freezer: FrozenDateTimeFactory, later: int
) -> None:
    def shop(mail: m.Mail, index: int) -> bytes:
        return raw(mail.changed(m.HERMES_NUMBER, f"H{index:019d}"))

    announced = m.HERMES_ANNOUNCED.changed("Dienstag, 14.04.2026", "Montag, 13.04.2026")
    await home.start()
    await home.arrive(*(shop(announced, n) for n in range(100)))
    await home.arrive(*(shop(m.HERMES_READY, n) for n in range(100)))
    assert home.attributes["parcels"][0]["status"] == "ready_for_pickup"
    freezer.tick(timedelta(days=later))
    await home.arrive(dhl(1, TODAY + timedelta(days=later), m.SENT + timedelta(days=later)))
    assert "dhl" in carriers(home)


async def test_old_messages_take_no_room_from_a_new_one(home: Home) -> None:
    long_ago = m.SENT - timedelta(days=100)
    home.server.folder = [dhl(n, None, long_ago) for n in range(110)]
    await home.start()
    del home.server.folder[:2]
    await home.arrive(real(TODAY + timedelta(days=5), m.SENT))
    assert carriers(home) == ["hermes"]


async def test_what_leaves_anyway_takes_no_room(home: Home) -> None:
    long_ago = m.SENT - timedelta(days=100)
    await home.start()
    old = [dhl(n, None, long_ago) for n in range(150)]
    await home.arrive(real(TODAY + timedelta(days=5), m.SENT), *old)
    assert carriers(home) == ["hermes"]


def amazon(mail: m.Mail, day: int) -> bytes:
    return raw(mail, sent=m.SENT + timedelta(days=day))


async def test_amazons_newer_message_is_shown_when_the_carriers_record_left(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = [dhl(1, None)]
    await home.start()
    await home.arrive(amazon(m.AMAZON_DISPATCHED.changed("Arriving tomorrow", "Ordered"), 0))
    freezer.tick(timedelta(days=11))
    await home.arrive(amazon(m.AMAZON_OUT, 11))
    assert carriers(home) == ["amazon"]


async def test_a_carriers_record_that_was_never_listed_hides_nothing(home: Home) -> None:
    home.server.folder = [amazon(m.AMAZON_DISPATCHED.changed("Arriving tomorrow", "Ordered"), 0)]
    await home.start()
    await home.arrive(dhl(1, TODAY - timedelta(days=20)))
    assert carriers(home) == ["amazon"]


def numbered(count: int) -> list[bytes]:
    return [dhl(n, None) for n in range(count)]


@pytest.mark.parametrize("reload", [False, True], ids=["running", "across a reload"])
async def test_three_messages_sent_again_hide_no_real_one(home: Home, reload: bool) -> None:
    home.server.folder = numbered(4)
    await home.start()
    again = [dhl(n, None) for n in (1, 2, 3)]
    if reload:
        home.server.folder += [dhl(9, None), *again]
        home.set_count()
        (entry,) = home.hass.config_entries.async_entries("cave_parcels")
        assert await home.hass.config_entries.async_reload(entry.entry_id)
        await home.settle()
    else:
        await home.arrive(dhl(9, None), *again)
    assert home.state == "5"


async def retry(home: Home, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(home.hass)
    await home.settle()


async def test_a_refusal_that_passes_loses_nothing(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(4)
    home.server.refused = {1}
    await home.start()
    home.server.refused = set()
    await retry(home, freezer)
    assert (home.state, home.attributes["mailbox"]) == ("4", "ok")


async def test_a_message_always_refused_is_left_out_after_three_steps(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(4)
    home.server.refused = {2}
    await home.start()
    for _ in range(3):
        assert home.state == "0"
        await retry(home, freezer)
    assert (home.state, home.attributes["mailbox"]) == ("3", "ok")


async def test_a_server_that_refuses_everything_is_unreachable(home: Home) -> None:
    home.server.folder = numbered(3)
    home.server.refused = {1, 2, 3}
    await home.start()
    assert home.attributes["mailbox"] == "unreachable"


async def test_two_refused_messages_the_first_among_them_block_nothing(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(4)
    home.server.refused = {1, 2}
    await home.start()
    for _ in range(7):
        await retry(home, freezer)
    assert (home.state, home.attributes["mailbox"]) == ("2", "ok")


async def test_two_refused_messages_on_top_block_nothing(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(6)
    home.server.refused = {5, 6}
    await home.start()
    for _ in range(7):
        await retry(home, freezer)
    assert (home.state, home.attributes["mailbox"]) == ("4", "ok")


async def left_out(home: Home, freezer: FrozenDateTimeFactory, number: int) -> None:
    home.server.refused = {number}
    await home.start()
    for _ in range(3):
        await retry(home, freezer)
    home.server.refused = set()


async def test_what_is_left_out_is_forgotten_when_the_folder_shrinks(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(3)
    await left_out(home, freezer, 2)
    assert home.state == "2"
    home.server.folder = [home.server.folder[0]]
    await home.arrive()
    await home.arrive(dhl(7, None))
    assert home.state == "3"


async def test_what_is_left_out_is_tried_again_after_a_day(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(3)
    await left_out(home, freezer, 2)
    freezer.tick(timedelta(days=1))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert home.state == "3"
