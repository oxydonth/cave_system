"""The pure part of the daily summary: ``custom_components/cave_push/later.py`` (concept
section 6)."""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from custom_components.cave_push import later


def waiting(number: int, message: str = "m", title: str = "T", **values: object) -> later.Waiting:
    given: dict[str, object] = {
        "recipient": "",
        "actions": (),
        "tag": f"t{number}",
        "notification_id": "",
        "came": datetime(2026, 1, 14, tzinfo=UTC),
        **values,
    }
    return later.Waiting(number=number, title=title, message=message, **given)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("06:00", time(6)),
        ("21:59", time(21, 59)),
        ("05:59", None),
        ("22:00", None),
        ("", None),
        ("unknown", None),
        ("8:30", None),
        ("08:60", None),
    ],
)
def test_the_chosen_time(value: str, expected: time | None) -> None:
    assert later.chosen_time(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("notify.mobile_app_a", "notify.mobile_app_a"),
        (" mobile_app_a ", "notify.mobile_app_a"),
        ("notify.other", None),
        ("", None),
        ("unknown", None),
    ],
)
def test_the_phone_the_helper_names(value: str, expected: str | None) -> None:
    assert later.phone_action(value) == expected


def test_a_line_of_3000_bytes_fits_and_one_of_3001_does_not() -> None:
    assert later.fits("T", "x" * 2997)
    assert not later.fits("T", "x" * 2998)
    assert not later.fits("T", "ä" * 1499)


def test_a_summary_holds_the_messages_in_their_order_with_one_button_and_its_date() -> None:
    entries = [waiting(1, "one"), waiting(2, "two", title="U")]
    data, numbers = later.summary(entries, "en", date(2030, 1, 7))
    assert numbers == [1, 2]
    assert data == {
        "title": "Daily summary, 2030-01-07",
        "message": "T: one\nU: two",
        "data": {
            "actions": [{"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/rooms"}],
            "tag": "cave_push_summary",
        },
    }
    german = later.summary(entries, "de", date(2030, 1, 7))[0]
    assert german["title"] == "Tagesübersicht, 07.01.2030"
    assert german["data"]["actions"][0]["title"] == "Dashboard öffnen"


@pytest.mark.parametrize("language", ["en", "de"])
def test_lines_that_do_not_fit_stay_and_are_counted(language: str) -> None:
    entries = [waiting(n, "ü" * 700) for n in range(1, 5)]
    data, numbers = later.summary(entries, language, date(2030, 1, 7))
    assert numbers == [1, 2]
    *lines, more = data["message"].split("\n")
    assert len("\n".join(lines).encode()) <= later.MAX_BYTES
    assert more == ("and 2 more to come" if language == "en" else "und 2 weitere folgen")
    one = later.summary(entries[:3], language, date(2030, 1, 7))[0]["message"]
    assert one.endswith("and 1 more to come" if language == "en" else "und 1 weitere folgt")


def test_a_line_of_3000_bytes_goes_with_the_others_behind_it() -> None:
    entries = [waiting(1, "x" * 2997), waiting(2), waiting(3)]
    data, numbers = later.summary(entries, "en", date(2030, 1, 7))
    assert numbers == [1]
    assert data["message"].endswith("\nand 2 more to come")
    assert later.summary(entries[1:], "en", date(2030, 1, 7))[1] == [2, 3]


def test_what_replaces_what() -> None:
    old = waiting(1, "low", tag="a", notification_id="cave_x", title="T")

    def replaced(recipient: str = "", **new: object) -> bool:
        values = {"tag": "", "notification_id": "", "title": "T", "message": "low", **new}
        return later.replaced(old, recipient, **values)  # type: ignore[arg-type]

    assert replaced(tag="a", message="clear_notification")
    assert replaced(notification_id="cave_x")
    assert not replaced(notification_id="cave_x", message="another room")
    assert not replaced(tag="b")
    assert not replaced("notify.mobile_app_b", tag="a")


def test_older_than_seven_days_is_expired() -> None:
    entry = waiting(1)
    assert not later.expired(entry, entry.came + timedelta(days=7))
    assert later.expired(entry, entry.came + timedelta(days=7, seconds=1))


def test_the_list_comes_back_as_it_was_written() -> None:
    entries = [waiting(3, actions=({"action": "URI", "title": "t", "uri": "/x"},))]
    assert later.from_data(later.to_data(entries)) == entries


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"version": 2, "waiting": []},
        {"version": 1},
        {"version": 1, "waiting": [{}]},
        {"version": 1, "waiting": 3},
        {"version": 1, "waiting": [{**later.to_data([waiting(1)])["waiting"][0], "came": "x"}]},
        {"version": 1, "waiting": [{**later.to_data([waiting(1)])["waiting"][0], "number": "1"}]},
        {"version": 1, "waiting": [{**later.to_data([waiting(1)])["waiting"][0], "in_ui": 1}]},
    ],
)
def test_a_list_of_another_shape_is_refused(data: object) -> None:
    with pytest.raises(ValueError, match=r"another|an entry|isoformat"):
        later.from_data(data)
