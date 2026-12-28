"""The words of a message (rule U8), in both languages, without Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_dwd.events import Message
from custom_components.cave_dwd.language import ENGLISH, GERMAN, written
from custom_components.cave_dwd.messages import Windows, body, windows_of
from custom_components.cave_dwd.texts import TEXTS

ZONE = ZoneInfo("Europe/Berlin")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2030, 7, day, hour, minute, tzinfo=ZONE).astimezone(UTC)


def say(message: Message, windows: Windows = ([], []), now: datetime | None = None) -> list[str]:
    said = body(message, now or at(1, 12), ZONE, windows)
    return [written(said, ENGLISH), written(said, GERMAN)]


STORM = Message("storm", 3, at(1, 18), at(1, 23))


@pytest.mark.parametrize(
    ("windows", "english", "deutsch"),
    [
        (
            (["Room A"], ["Room B"]),
            "Close the window in Room A. A window in Room B may be open.",
            "Schließe das Fenster: Room A. Vielleicht ist ein Fenster offen: Room B.",
        ),
        (
            (["A", "B", "C"], []),
            "Close the windows in A, B and C.",
            "Schließe die Fenster: A, B und C.",
        ),
        (
            ([], ["A", "B"]),
            "Windows in A and B may be open.",
            "Vielleicht sind Fenster offen: A und B.",
        ),
        (([], []), "No open window is known.", "Es ist kein offenes Fenster bekannt."),
        (None, "Check the windows.", "Prüfe die Fenster."),
    ],
)
def test_the_windows_of_a_storm(windows: Windows, english: str, deutsch: str) -> None:
    assert say(STORM, windows) == [
        f"Storm, severe weather, today 18:00 to 23:00. {english}",
        f"Sturm, Unwetter, heute 18:00 bis 23:00 Uhr. {deutsch}",
    ]


@pytest.mark.parametrize("kind", ["thunderstorm", "rain"])
def test_thunderstorms_and_rain_name_the_windows_too(kind: str) -> None:
    message = Message(kind, 2, at(1, 18), at(1, 23))
    assert say(message, (["A"], []))[0].endswith("Close the window in A.")


@pytest.mark.parametrize("kind", ["ice", "frost", "heat", "snow", "thaw", "other"])
def test_the_others_have_a_fixed_hint_and_no_window(kind: str) -> None:
    english, deutsch = say(Message(kind, 2, at(1, 18), at(1, 23)), (["Room A"], []))
    assert english.endswith(TEXTS[f"hint_{kind}"]["en"])
    assert deutsch.endswith(TEXTS[f"hint_{kind}"]["de"])
    assert "Room A" not in english


@pytest.mark.parametrize(
    ("message", "english", "deutsch"),
    [
        (
            Message("heat", None, at(2, 11), at(2, 19)),
            "Heat, advance information, tomorrow 11:00 to 19:00.",
            "Hitze, Vorabinformation, morgen 11:00 bis 19:00 Uhr.",
        ),
        (
            Message("frost", 2, at(1, 22), at(2, 6)),
            "Severe frost, marked weather, today 22:00 to tomorrow 06:00.",
            "Strenger Frost, markantes Wetter, heute 22:00 Uhr bis morgen 06:00 Uhr.",
        ),
        (
            Message("thaw", 4, at(4, 4), at(4, 6)),
            "Thaw, extreme weather, Thursday 04:00 to 06:00.",
            "Tauwetter, extremes Unwetter, Donnerstag 04:00 bis 06:00 Uhr.",
        ),
        (
            Message("snow", 3, at(1, 13), at(1, 20), at(1, 16)),
            "Snow, severe weather, today 13:00 to 20:00, severe weather from 16:00.",
            "Schneefall, Unwetter, heute 13:00 bis 20:00 Uhr, Unwetter ab 16:00 Uhr.",
        ),
    ],
)
def test_the_times(message: Message, english: str, deutsch: str) -> None:
    said = say(message, None)
    assert said[0].startswith(english), said[0]
    assert said[1].startswith(deutsch), said[1]


def test_a_day_that_is_not_near_has_its_date() -> None:
    message = Message("frost", 2, at(9, 4), at(9, 6))
    assert say(message)[0].startswith("Severe frost, marked weather, Tuesday 09.07. 04:00")


@pytest.mark.parametrize(
    ("state", "rooms"),
    [(None, []), ("unknown", []), ("unavailable", []), ("0", None), ("1", ["kitchen"])],
)
def test_windows_that_cannot_be_told(state: str | None, rooms: object) -> None:
    assert windows_of(state, rooms) is None


def test_contacts_are_closed_and_the_rest_may_be_open() -> None:
    rooms = [
        {"id": "a", "name": "A", "source": "contact"},
        {"id": "b", "name": "B", "source": "guess"},
        {"id": "c", "name": "C\n  d", "source": "detection"},
    ]
    assert windows_of("3", rooms) == (["A"], ["B", "C d"])


def test_a_room_name_is_folded_before_it_is_cut_and_not_escaped() -> None:
    room = {"name": "a" + " " * 60 + "b_c", "source": "contact"}
    assert windows_of("1", [room]) == (["a b_c"], [])


def test_a_long_room_name_ends_in_a_sign_that_says_so() -> None:
    rooms = [{"name": "r" * 60, "source": "contact"}, {"name": "r" * 61, "source": "guess"}]
    assert windows_of("2", rooms) == (["r" * 60], ["r" * 59 + "\N{HORIZONTAL ELLIPSIS}"])
