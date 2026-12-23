"""Which of the heating's messages also go to the TV (concept section 23.2, F14): a reminder from a
contact with its repeats and its "Remind me in 15 min", one from the thermostat's detection and
the notice of a guess; not the message when everybody leaves, and not a reminder shown again.
"""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.cave_heating.fakes import FakeHome, room
from tests.cave_heating.test_window_guess_ha import guessed_open
from tests.cave_heating.test_window_guess_ha import heating as guessing
from tests.cave_heating.test_window_guess_ha import started as guess_started
from tests.cave_heating.test_window_reminder_ha import (
    CONTACT,
    DETECTION,
    MAIN,
    MIN,
    OTHER,
    PHONE,
    TRV,
    Notes,
    berlin,  # noqa: F401  (a fixture)
    buttons,
    heating,
    notes,  # noqa: F401  (a fixture)
    press,
    restart,
    started,
)


async def test_the_reminders_from_a_contact_go_to_the_tv(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    press(hass, buttons()[0]["action"])
    await home.settle()
    await home.advance(freezer, 100 * MIN)

    pushed = notes.sent()
    assert len(pushed) >= 3
    assert [data.get("tv") for data in pushed] == [True] * len(pushed)


async def test_one_from_the_detection_goes_to_the_tv(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    home.set(DETECTION, "off")
    rooms = [room("bathroom", TRV, name="Bad", window_detection=[DETECTION])]
    await started(home, heating(rooms=rooms, reminder={"detection": True}), closed=())
    home.set(DETECTION, "on")
    await home.advance(freezer, 25 * MIN)

    (sent,) = notes.sent()
    assert sent["tv"] is True


async def test_the_notice_of_a_guess_goes_to_the_tv(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    await guess_started(home, guessing())
    await guessed_open(home, freezer)

    (sent,) = notes.sent()
    assert sent["tv"] is True


async def test_the_message_to_those_who_leave_and_one_shown_again_do_not(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    home.set(PHONE, "home")
    await started(
        home,
        heating(reminder={"other_rooms": [OTHER]}, presence=[PHONE], away_delay="00:10:00"),
        closed=(CONTACT, MAIN),
    )
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    home.set(PHONE, "not_home")
    await home.advance(freezer, 11 * MIN)
    (leaving,) = notes.sent("cave_heating_windows_away")
    assert "tv" not in leaving

    before = len(notes.sent())
    await restart(hass, freezer, 5 * MIN)
    again = notes.sent()[before:]
    assert [data["copy"] for data in again] == [False]
    assert "tv" not in again[0]
