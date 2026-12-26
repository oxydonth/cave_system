"""Guest mode without Home Assistant (work package 103): the block of ``heating.yaml``, the
helper's reading and the residents (G3, G4), the message at leaving (G9), a waiting holiday (G6)
and what never reads guest mode (G11). Every date is synthetic, in 2030, in Europe/Berlin.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml

from custom_components.cave_heating.guest_mode import GuestConfig, GuestMode, Outcome
from custom_components.cave_heating.holiday import Holiday, HolidayConfig, Phase
from custom_components.cave_heating.schema import ConfigError, parse

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
NOON = datetime(2030, 1, 8, 12, 0, tzinfo=ZONE)
DELAY = 30 * MIN
GUEST = "input_boolean.guest_mode"
PACKAGE = Path(__file__).parents[2] / "custom_components" / "cave_heating"


def parsed(block: Any, **more: Any) -> Any:
    return parse({"version": 1, "guest_mode": block, **more})


def errors(block: Any, **more: Any) -> str:
    with pytest.raises(ConfigError) as refused:
        parsed(block, **more)
    return "\n".join(refused.value.errors)


# --- the block -----------------------------------------------------------------------------------


def test_the_block_needs_neither_presence_nor_holiday() -> None:
    assert parsed({"entity": GUEST}).guest_mode == GuestConfig(GUEST)
    assert parse({"version": 1}).guest_mode is None


def test_it_may_be_a_rooms_schedule() -> None:
    room = {"id": "guest", "name": "Guest", "schedule": GUEST, "trvs": [{"entity": "climate.g"}]}
    assert parsed({"entity": GUEST}, rooms=[room]).guest_mode == GuestConfig(GUEST)


@pytest.mark.parametrize(
    ("block", "said"),
    [
        ({}, '"guest_mode.entity": is needed'),
        ({"entity": "switch.guest"}, "domain input_boolean"),
        ({"entity": "input_boolean.cave_camera_pause"}, "the system's own"),
        ({"entity": GUEST, "until": 3}, "until"),
        ({"entity": GUEST, "remind_after": 0}, "from 1 to 14"),
        ({"entity": GUEST, "remind_after": 15}, "from 1 to 14"),
        ({"entity": GUEST, "remind_after": True}, "from 1 to 14"),
        ({"entity": GUEST, "recipients": ["light.a"]}, "guest_mode.recipients[0]"),
    ],
)
def test_what_the_block_refuses(block: dict[str, Any], said: str) -> None:
    assert said in errors(block)


def test_the_helper_may_not_stand_in_presence_too() -> None:
    found = errors({"entity": GUEST}, presence=["device_tracker.a", GUEST])
    assert "take it out there" in found


def test_the_example_in_the_readme_is_valid() -> None:
    text = (PACKAGE / "README.md").read_text(encoding="utf-8")
    blocks = [part.split("```")[0] for part in text.split("```yaml\n")[1:]]
    (example,) = [part for part in blocks if part.startswith("guest_mode:")]
    assert parsed(yaml.safe_load(example)["guest_mode"]).guest_mode is not None


# --- G12: a room's key --------------------------------------------------------------------------


ROOM = {"id": "study", "name": "Study", "trvs": [{"entity": "climate.study"}]}
PHONES = ["device_tracker.a"]


def test_a_room_follows_guest_mode_unless_it_says_otherwise() -> None:
    assert parse({"version": 1, "rooms": [ROOM]}).rooms[0].guest_mode is True
    for value in (True, False):
        rooms = [{**ROOM, "guest_mode": value}]
        found = parsed({"entity": GUEST}, presence=PHONES, rooms=rooms)
        assert found.rooms[0].guest_mode is value
    both = {**ROOM, "guest_mode": True, "follows_away": False}
    assert parsed({"entity": GUEST}, presence=PHONES, rooms=[both]).rooms[0].guest_mode is True


@pytest.mark.parametrize(
    ("room", "fields", "said"),
    [
        ({"guest_mode": False}, {"presence": PHONES}, "add the block guest_mode"),
        ({"guest_mode": False}, {"guest_mode": {"entity": GUEST}}, "false needs presence"),
        (
            {"guest_mode": False},
            {"guest_mode": {"entity": GUEST}, "presence": []},
            "false needs presence",
        ),
        (
            {"guest_mode": False, "follows_away": False},
            {"guest_mode": {"entity": GUEST}, "presence": PHONES},
            "does not go with follows_away: false",
        ),
        ({"guest_mode": "no"}, {}, "must be true or false"),
    ],
)
def test_what_a_rooms_key_refuses(room: dict[str, Any], fields: dict[str, Any], said: str) -> None:
    with pytest.raises(ConfigError) as refused:
        parse({"version": 1, "rooms": [{**ROOM, **room}], **fields})
    (error,) = refused.value.errors
    assert said in error
    assert 'room "study"' in error.lower()


# --- the reading and the residents --------------------------------------------------------------


def guest(*, on: bool = True, at: datetime = NOON, recipients: tuple[str, ...] = ()) -> GuestMode:
    mode = GuestMode(GuestConfig(GUEST, recipients=recipients), DELAY, ZONE)
    mode.hear("on" if on else "off", at)
    mode.count(True, None, at)
    return mode


def step(mode: GuestMode, now: datetime, *, home: bool = False) -> Outcome:
    mode.count(home, None, now)
    return mode.step(now, home)


@pytest.mark.parametrize("lost", [None, "unavailable", "unknown"])
def test_anything_but_on_and_off_keeps_the_reading(lost: str | None) -> None:
    mode = guest()
    mode.hear(lost, NOON + MIN)
    assert mode.on
    assert mode.since == NOON


def test_a_first_count_takes_over_since_when_the_home_had_nobody() -> None:
    mode = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    mode.count(False, NOON - timedelta(hours=2), NOON)
    assert mode.residents.nobody_home_since == NOON - timedelta(hours=2)
    assert not mode.unknown
    assert not mode.residents_home(NOON)


def test_without_a_known_start_the_absence_counts_as_complete_until_a_phone_is_home() -> None:
    mode = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    mode.hear("on", NOON)
    mode.count(False, None, NOON)
    assert mode.residents.nobody_home_since == NOON
    assert not mode.residents_home(NOON)  # not after the delay only
    assert mode.step(NOON + timedelta(hours=1), False) == Outcome()  # G9 sends nothing for it
    mode.count(True, None, NOON + 2 * MIN)
    assert mode.residents_home(NOON + 2 * MIN)
    mode.count(False, None, NOON + 3 * MIN)
    assert mode.residents_home(NOON + 4 * MIN)  # an ordinary absence, within the delay
    assert step(mode, NOON + 20 * MIN).message is not None


def test_a_stored_state_is_read_again_and_a_start_ahead_counts_as_now() -> None:
    mode = guest()
    mode.count(False, None, NOON + MIN)
    data = mode.to_dict()
    again = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    again.restore(data, NOON + 2 * MIN)
    assert (again.on, again.since, again.counted) == (True, NOON, True)
    assert again.residents.nobody_home_since == NOON + MIN
    back = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    back.restore(data, NOON - timedelta(days=1))  # the clock was set back
    assert back.since == back.residents.nobody_home_since == NOON - timedelta(days=1)
    other = GuestMode(GuestConfig("input_boolean.other"), DELAY, ZONE)
    other.restore(data, NOON + 2 * MIN)
    assert not other.on  # the reading belongs to the entity of the block


@pytest.mark.parametrize("data", [None, [], {"on": "yes", "residents": 3, "sent_to": 1}])
def test_a_damaged_state_is_left_out(data: object) -> None:
    mode = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    mode.restore(data, NOON)
    assert not mode.on
    assert not mode.counted
    assert mode.standing is None


# --- G9 ------------------------------------------------------------------------------------------


def test_ten_minutes_by_day_and_one_short_of_it() -> None:
    mode = guest()
    assert step(mode, NOON + MIN).message is None
    assert mode.next_deadline(NOON + MIN) == NOON + 11 * MIN
    assert step(mode, NOON + 11 * MIN - timedelta(seconds=1)).message is None
    message = step(mode, NOON + 11 * MIN).message
    assert message is not None
    assert message.message is not None
    assert step(mode, NOON + 20 * MIN).message is None


@pytest.mark.parametrize("hour", [22, 2, 5])
def test_at_night_after_the_away_delay(hour: int) -> None:
    start = NOON.replace(hour=hour)
    mode = guest(at=start)
    step(mode, start)
    assert step(mode, start + DELAY - MIN).message is None
    assert step(mode, start + DELAY).message is not None


def test_one_a_day_and_the_next_day_again() -> None:
    mode = guest()
    step(mode, NOON)
    assert step(mode, NOON + 15 * MIN).message is not None
    assert step(mode, NOON + 16 * MIN, home=True).clear == ()
    step(mode, NOON + 20 * MIN)
    assert step(mode, NOON + 40 * MIN).message is None
    step(mode, NOON + timedelta(days=1), home=True)
    step(mode, NOON + timedelta(days=1, minutes=1))
    assert step(mode, NOON + timedelta(days=1, minutes=20)).message is not None


def test_switched_on_after_they_left_nothing_comes() -> None:
    mode = guest(on=False)
    step(mode, NOON + MIN)
    mode.hear("on", NOON + 2 * MIN)
    assert step(mode, NOON + timedelta(hours=1)).message is None


def used_up(mode: GuestMode, at: datetime = NOON) -> datetime:
    """An errand takes the day's message; the residents leave again an hour later, for good."""
    step(mode, at)
    assert step(mode, at + 10 * MIN).message is not None
    step(mode, at + 20 * MIN, home=True)
    step(mode, at + 60 * MIN)
    assert step(mode, at + 75 * MIN).message is None
    return at.replace(hour=8, minute=0) + timedelta(days=1)


def test_the_message_of_a_used_day_comes_at_8_the_next_morning_once() -> None:
    mode = guest()
    morning = used_up(mode)
    assert mode.next_deadline(NOON + 95 * MIN) == morning
    assert step(mode, morning - timedelta(seconds=1)).message is None
    assert step(mode, morning).message is not None
    assert step(mode, morning + 5 * MIN).message is None
    assert step(mode, morning + timedelta(days=1)).message is None


@pytest.mark.parametrize("hour", [2, 7, 22, 23])
def test_the_postponed_message_never_comes_at_night(hour: int) -> None:
    mode = guest()
    morning = used_up(mode)
    late = morning.replace(hour=hour) + timedelta(days=1 if hour < 8 else 0)
    assert step(mode, late).message is None
    following = morning + timedelta(days=1)
    assert mode.next_deadline(late) == following
    assert step(mode, following).message is not None


@pytest.mark.parametrize("cancel", ["a phone", "a resident by section 5.4", "off"])
def test_the_postponed_message_is_cancelled(cancel: str) -> None:
    mode = guest()
    used_up(mode)
    now = NOON + timedelta(hours=2)
    if cancel == "a phone":
        step(mode, now, home=True)
    elif cancel == "off":
        mode.hear("off", now)
        step(mode, now)
    else:
        mode.count(True, None, now)  # counts as home, though no phone says so itself
        mode.step(now, False)
    assert mode.later is None


def test_the_postponed_message_is_kept_across_a_restart() -> None:
    mode = guest()
    morning = used_up(mode)
    again = GuestMode(GuestConfig(GUEST), DELAY, ZONE)
    again.restore(mode.to_dict(), NOON + timedelta(hours=2))
    assert step(again, morning).message is not None


def test_off_removes_what_stands_from_each_recipient() -> None:
    mode = guest(recipients=("notify.a", "notify.b"))
    step(mode, NOON)
    step(mode, NOON + 15 * MIN)
    mode.hear("off", NOON + 16 * MIN)
    assert step(mode, NOON + 16 * MIN).clear == ("notify.a", "notify.b")
    assert step(mode, NOON + 17 * MIN).clear is None


# --- G10 -----------------------------------------------------------------------------------------

DAY = timedelta(days=1)
EVENING = NOON.replace(hour=18)


def reminder(mode: GuestMode, now: datetime) -> str | None:
    found = step(mode, now, home=True).message
    return None if found is None else str(found.message)


def test_after_three_days_from_18_to_21_and_again_after_as_many() -> None:
    mode = guest()
    assert reminder(mode, EVENING + 2 * DAY) is None
    assert mode.next_deadline(EVENING + 2 * DAY) == EVENING + 3 * DAY
    assert reminder(mode, EVENING + 3 * DAY - MIN) is None
    assert "3 days" in str(reminder(mode, EVENING + 3 * DAY))
    assert reminder(mode, EVENING + 4 * DAY) is None
    assert reminder(mode, EVENING + 5 * DAY + timedelta(hours=1)) is None
    assert "6 days" in str(reminder(mode, EVENING + 6 * DAY))


def test_one_short_of_the_days_and_an_outage_at_18() -> None:
    mode = guest(at=EVENING + timedelta(hours=1))
    assert reminder(mode, EVENING + 3 * DAY + timedelta(minutes=59)) is None
    assert reminder(mode, EVENING + 3 * DAY + timedelta(hours=3)) is None  # 21:00 is past
    assert mode.next_deadline(EVENING + 3 * DAY + timedelta(hours=3)) == EVENING + 4 * DAY
    assert "4 days" in str(reminder(mode, EVENING + 4 * DAY + timedelta(hours=2)))


def test_one_day_reads_as_a_day() -> None:
    mode = GuestMode(GuestConfig(GUEST, remind_after=1), DELAY, ZONE)
    mode.hear("on", NOON)
    assert "for a day" in str(reminder(mode, EVENING + DAY))


def test_a_clock_set_back_counts_from_now_and_off_forgets_it() -> None:
    mode = guest()
    assert reminder(mode, EVENING + 3 * DAY)
    assert reminder(mode, NOON - DAY) is None
    assert mode.since == mode.reminded == NOON - DAY
    mode.hear("off", NOON)
    assert mode.step(NOON, False).clear == ()
    assert mode.reminded is None
    assert mode.since is None


def test_a_phone_back_leaves_the_reminder() -> None:
    mode = guest()
    assert reminder(mode, EVENING + 3 * DAY)
    assert step(mode, EVENING + 3 * DAY + MIN, home=True).clear is None


def test_the_reminder_waits_for_the_other_message_of_the_moment() -> None:
    mode = guest()
    now = EVENING + 3 * DAY
    step(mode, now - 10 * MIN)
    first = step(mode, now).message
    assert first is not None
    assert "keeps running" in str(first.message)
    assert mode.next_deadline(now) == now + MIN
    assert "3 days" in str(step(mode, now + MIN).message)


# --- G6 with the real holiday -------------------------------------------------------------------


def holiday() -> Holiday:
    found = Holiday(HolidayConfig(), ZONE)
    found.start, found.end = NOON, NOON + timedelta(days=3)
    found.armed = True
    return found


def test_a_waiting_holiday_is_in_effect_for_nothing_and_shown_as_planned() -> None:
    found = holiday()
    found.waiting = True
    for moment in (NOON, NOON + timedelta(days=2, hours=23)):
        assert found.current(moment) is None
        assert found.target(moment) is None
        assert found.step(moment, False) == []
        shown = found.shown(moment)
        assert shown is not None
        assert shown.phase is Phase.PLANNED
        assert shown.span.start == NOON
    found.waiting = False
    assert found.step(NOON + timedelta(days=2, hours=23), False)  # H7, now that it warms up


def test_the_end_passes_while_it_waits() -> None:
    found = holiday()
    found.waiting = True
    found.step(NOON + timedelta(days=4), False)
    assert not found.armed


# --- G11 ----------------------------------------------------------------------------------------


def test_no_safety_rule_reads_guest_mode() -> None:
    """Only the modules named here know of it: the window pause, the mould guard, frost, the
    problem sensors and the thermostats' driver do not."""
    knows = {
        path.name
        for path in PACKAGE.glob("*.py")
        if any(word in path.read_text(encoding="utf-8") for word in ("guest_mode", "guest_on"))
    }
    assert knows == {
        "builtin_features.py",
        "guest_devices.py",  # step 3: it asks about a new device, and only reads guest mode
        "guest_mode.py",
        "home_features.py",
        "runtime.py",
        "schema.py",
    }
