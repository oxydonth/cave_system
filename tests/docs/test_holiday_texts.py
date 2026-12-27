"""The documents quote holiday mode's notifications as cave_heating sends it (work package 42).

The texts are built here by the module itself. A text changed in the module or in a document
fails this test.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.holiday import TITLE, Holiday, HolidayConfig, Span

ROOT = Path(__file__).resolve().parents[2]
ZONE = ZoneInfo("Europe/Berlin")
DOCUMENTS = (
    "custom_components/cave_heating/README.md",
    "docs/dashboard-and-notifications.md",
    "docs/concept.md",
)


def holiday_texts() -> list[str]:
    """What the warm-up's start sends while nobody is home, and while someone is, and what the
    start of one from the calendar sends while someone is."""
    texts = [TITLE, "cave_heating_holiday"]
    for home in (False, True):
        holiday = Holiday(HolidayConfig(), ZONE)
        holiday.set_start(datetime(2030, 1, 9, 12, 0, tzinfo=ZONE))
        holiday.set_end(datetime(2030, 1, 11, 15, 0, tzinfo=ZONE))
        holiday.arm(True, datetime(2030, 1, 8, 12, 0, tzinfo=ZONE))
        notes = holiday.step(datetime(2030, 1, 11, 8, 0, tzinfo=ZONE), home)
        assert len(notes) == 1
        texts.append(notes[0].message)
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays"), ZONE)
    start = datetime(2030, 1, 9, 12, 0, tzinfo=ZONE)
    holiday.spans = (Span(start, datetime(2030, 1, 11, 15, 0, tzinfo=ZONE)),)
    (note,) = holiday.step(start, True)
    return [*texts, note.message]


@pytest.mark.parametrize("path", DOCUMENTS)
def test_the_documents_quote_the_holidays_notification_as_it_is_sent(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    missing = [quote for quote in holiday_texts() if quote not in text]
    assert not missing, f"{path} does not quote: {missing}"
