"""The mould guard of a watched room, one without a thermostat (concept sections 5.1 and 5.12,
work package 51): the same levels and notifications as a heated room's, never the protection, and
a text that advises warming the room by other means. No Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.cave_heating.mould import MouldConfig, MouldGuard, Risk
from custom_components.cave_heating.window_reminder import Button, Message
from tools.render_dashboard import DASHBOARD_URL, ROOMS_PATH

T0 = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
HOLD = timedelta(hours=3)
TITLE = "Mould risk"
ROOMS = {"bedroom": "Schlafzimmer", "bathroom": "Bathroom"}
OPEN_ROOMS = Button("URI", "Open dashboard", "/cave-heating/rooms")
WATCHED_TEXT = (
    "Bathroom: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity is "
    "about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room "
    "briefly with the window wide open, and warm it to at least 16 °C by other means: the heating "
    "has no thermostat in it."
)


def risk(surface: float) -> Risk:
    return Risk(
        temperature=17.5,
        humidity=64.0,
        outdoor=2.0,
        outdoor_assumed=False,
        dew_point=10.61,
        surface_temperature=12.85,
        surface_humidity=surface,
    )


def guard() -> MouldGuard:
    return MouldGuard(MouldConfig(), ROOMS, HOLD, unheated={"bathroom"})


def feed(mould: MouldGuard, surface: float, count: int, start: datetime = T0) -> list[Message]:
    """Both rooms at ``surface``, every 10 minutes, ``count`` times; every message sent."""
    sent: list[Message] = []
    for index in range(count):
        now = start + index * 10 * MIN
        for room_id in ROOMS:
            mould.observe(room_id, risk(surface), now)
        sent += mould.step(now)
    return sent


def test_a_watched_room_is_told_without_the_protection_sentence() -> None:
    for switch in (False, True):
        mould = guard()
        mould.switch_on = switch
        sent = {message.key: message for message in feed(mould, 86.3, 13)}
        assert sent["mould_bathroom"] == Message(
            "mould_bathroom", TITLE, WATCHED_TEXT, buttons=(OPEN_ROOMS,)
        ), switch
        assert "mould protection" not in (sent["mould_bathroom"].message or "")
        heated = sent["mould_bedroom"].message or ""
        assert ("the mould protection heats it" in heated) is switch, "the heated room as before"


def test_the_button_opens_the_rooms_view_the_dashboard_has() -> None:
    assert OPEN_ROOMS.uri == f"{DASHBOARD_URL}/{ROOMS_PATH}"


def test_a_watched_room_is_never_protected() -> None:
    mould = guard()
    mould.switch_on = True
    feed(mould, 90.0, 13)
    at = T0 + 2 * HOUR
    assert mould.floor("bedroom", at) == 16.0, "the heated room needs protection"
    assert mould.floor("bathroom", at) is None
    shown = mould.shown("bathroom")
    assert shown is not None
    assert shown[0] == "high"
    assert shown[1]["protection"] is False
    assert mould.covered() == ["bedroom", "bathroom"], "both rooms are the guard's (M11)"


def test_the_end_is_told_as_for_a_heated_room() -> None:
    mould = guard()
    feed(mould, 86.3, 13)
    sent = feed(mould, 70.0, 1, T0 + 3 * HOUR)
    assert [message.key for message in sent] == ["mould_bedroom", "mould_bathroom"]
    assert sent[1].message == (
        "Bathroom: the risk of mould is over. On the coldest spot of its outer walls the humidity "
        "is about 70 % now."
    )


def test_a_stored_need_of_protection_is_not_taken_for_a_watched_room() -> None:
    mould = guard()
    mould.switch_on = True
    feed(mould, 90.0, 13)
    stored = mould.to_dict()
    stored["rooms"]["bathroom"]["needs_protection"] = True
    again = guard()
    again.restore(stored, T0 + 2 * HOUR + MIN)
    assert again.rooms["bathroom"].needs_protection is False
    assert again.rooms["bedroom"].needs_protection is True


def test_a_heated_room_that_becomes_a_watched_room_loses_its_protection() -> None:
    mould = MouldGuard(MouldConfig(), ROOMS, HOLD)
    mould.switch_on = True
    feed(mould, 90.0, 13)
    assert mould.floor("bathroom", T0 + 2 * HOUR) == 16.0
    mould.configure(MouldConfig(), ROOMS, HOLD, unheated={"bathroom"})
    assert mould.floor("bathroom", T0 + 2 * HOUR) is None
    assert mould.rooms["bathroom"].level is not None, "its level is kept"
