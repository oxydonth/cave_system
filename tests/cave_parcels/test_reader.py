"""Which messages are new (concept section 19.3, P2). No Home Assistant."""

import asyncio
import logging
from datetime import timedelta
from typing import Any

import pytest

from custom_components.cave_parcels.parser import Report
from custom_components.cave_parcels.reader import (
    HASHES_KEPT,
    Read,
    Unreachable,
    decode_part,
    read_new,
)

from . import messages as m

NOW = m.SENT + timedelta(hours=1)


def message(index: int) -> dict[str, Any]:
    """The ``index``-th message of a folder: a DHL parcel of its own."""
    mail = m.DHL_ANNOUNCED.changed(m.DHL_NUMBER, f"JJD{index:018d}")
    return {
        "sender": mail.sender,
        "subject": mail.subject,
        "text": mail.text,
        "date": (m.SENT + timedelta(minutes=index - 100)).isoformat(),
        "parts": {},
    }


class Folder:
    """Messages by their sequence number, 1 the oldest; anything may go wrong with a number."""

    def __init__(self, *indexes: int) -> None:
        self.messages = [message(index) for index in indexes]
        self.fails: dict[int, Exception] = {}
        self.before_fetch: dict[int, Any] = {}  # done once, before the fetch of that number
        self.fetched: list[int] = []
        self.known: list[str] = []
        self.first_start = True

    async def fetch(self, number: int) -> dict[str, Any]:
        self.fetched.append(number)
        if change := self.before_fetch.pop(number, None):
            change()
        if number in self.fails:
            raise self.fails[number]
        return self.messages[number - 1]

    async def fetch_part(self, number: int, part: str) -> dict[str, Any]:
        raise AssertionError("no part is asked for")

    def step(self) -> Read:
        self.fetched = []
        read = asyncio.run(
            read_new(
                len(self.messages),
                frozenset(self.known),
                self.fetch,
                self.fetch_part,
                first_start=self.first_start,
                now=NOW,
                zone=m.ZONE,
            )
        )
        self.known = [*self.known, *read.hashes][-HASHES_KEPT:]
        self.first_start = False
        return read


def numbers(reports: list[Report]) -> list[int]:
    return [int(report.number[3:]) for report in reports]


@pytest.mark.parametrize("arrive", [2, 5])
def test_messages_that_arrive_together_are_all_read_oldest_first(arrive: int) -> None:
    folder = Folder(1, 2, 3)
    folder.step()
    folder.messages += [message(index) for index in range(4, 4 + arrive)]
    assert numbers(folder.step().reports) == list(range(4, 4 + arrive))


def test_a_second_start_reads_nothing_twice() -> None:
    folder = Folder(1, 2, 3, 4, 5)
    folder.step()
    assert folder.step().reports == []
    assert folder.fetched == [5, 4, 3]  # three known ones in a row end the step


def test_the_mailbox_failing_loses_none() -> None:
    folder = Folder(1, 2, 3, 4, 5, 6)
    folder.fails[3] = Unreachable()
    with pytest.raises(Unreachable):
        folder.step()
    folder.fails = {}
    assert numbers(folder.step().reports) == [1, 2, 3, 4, 5, 6]


def test_a_malformed_message_is_left_out_alone(caplog: pytest.LogCaptureFixture) -> None:
    folder = Folder(1, 2, 3, 4, 5)
    folder.fails[3] = LookupError("unknown encoding: SECRET")
    with caplog.at_level(logging.DEBUG, logger="custom_components.cave_parcels"):
        assert numbers(folder.step().reports) == [1, 2, 4, 5]
    assert "SECRET" not in caplog.text
    assert "LookupError" in caplog.text
    # It blocks nothing: the next messages are read at the next step.
    folder.messages.append(message(6))
    assert numbers(folder.step().reports) == [6]


def test_a_message_removed_meanwhile_neither_loses_nor_repeats_one() -> None:
    folder = Folder(1, 2, 3, 4, 5)
    # After message 5 was read, the second is removed: the others move down one.
    folder.before_fetch[4] = lambda: folder.messages.pop(1)
    assert sorted(numbers(folder.step().reports)) == [1, 3, 4, 5]


def test_a_known_message_moved_back_on_top_hides_none_below_it() -> None:
    folder = Folder(1, 2, 3, 4)
    folder.step()
    moved = folder.messages.pop(1)
    folder.messages += [message(5), moved]
    assert numbers(folder.step().reports) == [5]


def test_the_first_start_reads_30_and_later_200_and_say_so() -> None:
    folder = Folder(*range(1, 41))
    read = folder.step()
    assert (numbers(read.reports), read.cut_short) == (list(range(11, 41)), True)
    folder.messages += [message(index) for index in range(41, 251)]
    read = folder.step()
    assert (numbers(read.reports), read.cut_short) == (list(range(51, 251)), True)


def test_an_empty_folder_reads_nothing() -> None:
    assert Folder().step() == Read([], [], False)


def test_hashes_do_not_depend_on_the_number() -> None:
    folder = Folder(1, 2)
    folder.step()
    folder.messages.pop(0)
    assert folder.step().reports == []


@pytest.mark.parametrize(
    "change",
    [
        {"date": None},
        {"date": "yesterday"},
        {"sender": "someone@example.org"},
        {"date": (NOW + timedelta(days=3)).isoformat()},
    ],
    ids=["no date", "no readable date", "unknown sender", "far in the future"],
)
def test_a_message_without_a_readable_date_or_of_a_stranger_is_left_alone(
    change: dict[str, Any],
) -> None:
    folder = Folder(1)
    folder.messages[0] |= change
    assert folder.step().reports == []


def test_a_date_without_a_zone_is_utc() -> None:
    folder = Folder(1)
    folder.messages[0]["date"] = "2026-04-13T23:30:00"
    (report,) = folder.step().reports
    assert report.sent.isoformat() == "2026-04-13T23:30:00+00:00"


@pytest.mark.parametrize(
    ("data", "encoding"),
    [
        ("Grüße", None),
        ("R3LDvMOfZQ==", "base64"),
        ("Gr=C3=BC=C3=9Fe", "quoted-printable"),
        ("Gr=FC=DFe", "Quoted-Printable"),
    ],
)
def test_a_part_is_decoded(data: str, encoding: str | None) -> None:
    assert decode_part({"part_data": data, "content_transfer_encoding": encoding}) == "Grüße"


def test_a_part_with_broken_base64_is_empty() -> None:
    assert decode_part({"part_data": "a", "content_transfer_encoding": "base64"}) == ""
