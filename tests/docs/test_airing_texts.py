"""The documents quote the airing reminder's notification as cave_heating sends it (WP71).

The text is built here by the module itself from the documents' example: two rooms, "Room A" at
78 % and "Room B" at 72 %, an outdoor dew point of 1.2 °C and 9.8 °C inside at most. A text changed
in the module or in a document fails this test.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from custom_components.cave_heating.airing import (
    KEY,
    TITLE,
    AiringConfig,
    Candidate,
    Inputs,
    judge,
    message,
)

ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = (
    "custom_components/cave_heating/README.md",
    "docs/dashboard-and-notifications.md",
    "docs/concept.md",
)


def airing_texts() -> list[str]:
    """The documents' example, as the module words it, and how it counts rooms not named."""
    a = Candidate("room_a", "Room A", True, 78.2, 9.8, False)
    b = Candidate("room_b", "Room B", True, 71.6, 7.0, False)
    c = Candidate("room_c", "Room C", True, 70.5, 6.0, False)
    d = Candidate("room_d", "Room D", True, 70.1, 6.0, False)
    example = judge(AiringConfig(), Inputs(1.2, (a, b)))
    counted = judge(AiringConfig(max_rooms=2), Inputs(1.2, (a, b, c, d)))
    assert example is not None
    assert counted is not None
    text, counting = message(example).message, message(counted).message
    assert text is not None
    assert counting is not None
    assert "2 more rooms are damp too." in counting
    return [TITLE, f"cave_heating_{KEY}", text, "2 more rooms are damp too."]


@pytest.mark.parametrize("path", DOCUMENTS)
def test_the_documents_quote_the_airing_reminders_notification_as_it_is_sent(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split()).replace("> ", "")
    missing = [quote for quote in airing_texts() if quote not in text]
    assert not missing, f"{path} does not quote: {missing}"
