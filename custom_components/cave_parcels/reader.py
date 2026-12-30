"""Which messages of the folder are new, and what they say (concept section 19.3, P2).

Pure: no Home Assistant. ``read_new`` reads from the newest message back to the ones read before,
through two callables that fetch a message and one of its parts. A message is known by a hash of
its sender, date, subject and text, never by its number.

Two failures are told apart. The callables raise ``Unreachable`` when the mailbox does not
answer: it ends the step, and the caller stores nothing. Anything else that goes wrong with one
message leaves out that message alone. What a message says is worked out through a third
callable, ``run``, in another thread. When the mailbox does not answer for one message but does
for another, the step ends with ``Stuck``, which names the message, so that the caller can leave
it out after some tries.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import quopri
from collections.abc import Awaitable, Callable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any, Final, Protocol

from .parser import Mention, Report, carrier_of, mention, parse

_LOGGER = logging.getLogger(__package__)

FIRST_LIMIT: Final = 30
LATER_LIMIT: Final = 200
KNOWN_IN_A_ROW: Final = 3
HASHES_KEPT: Final = 250
# How many other messages are asked for before the mailbox counts as not answering.
PROBES: Final = 3
# A message dated further ahead than this is not read: it would hide every later one.
AHEAD: Final = timedelta(days=2)

Fetch = Callable[[int], Awaitable[Mapping[str, Any]]]
FetchPart = Callable[[int, str], Awaitable[Mapping[str, Any]]]


class Run(Protocol):
    """Calls a function that waits for nothing in another thread."""

    def __call__[*Ts, T](self, work: Callable[[*Ts], T], /, *args: *Ts) -> Awaitable[T]: ...


class Unreachable(Exception):
    """The mailbox does not answer."""


class Stuck(Unreachable):
    """The mailbox does not answer for this message, and does for another."""

    def __init__(self, number: int) -> None:
        super().__init__()
        self.number = number


@dataclass(frozen=True, slots=True)
class Read:
    """The messages of one step that were not known, oldest first."""

    hashes: list[str]
    reports: list[Report | Mention]
    cut_short: bool = False  # the limit ended the step before a known message did


def digest(message: Mapping[str, Any]) -> str:
    """What makes a message the same one again."""
    fields = [str(message.get(key)) for key in ("sender", "date", "subject", "text")]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _sent(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    # A date without a zone is UTC (P5).
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def decode_part(part: Mapping[str, Any]) -> str:
    """The text of a part as ``imap.fetch_part`` returns it: still encoded, and without its
    charset, so UTF-8 or else Latin-1's Windows superset."""
    data = str(part.get("part_data") or "")
    raw = data.encode("utf-8", "surrogateescape")
    encoding = str(part.get("content_transfer_encoding") or "").strip().lower()
    if encoding == "base64":
        try:
            raw = base64.b64decode(raw, validate=False)
        except binascii.Error:
            return ""
    elif encoding == "quoted-printable":
        raw = quopri.decodestring(raw)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _html_part(message: Mapping[str, Any]) -> str | None:
    parts = message.get("parts")
    if not isinstance(parts, Mapping):
        return None
    return next(
        (
            str(key)
            for key, part in parts.items()
            if isinstance(part, Mapping) and part.get("content_type") == "text/html"
        ),
        None,
    )


def _judge(
    message: Mapping[str, Any],
    part: Mapping[str, Any] | None,
    now: datetime,
    zone: tzinfo,
    details: bool,
) -> tuple[Report | Mention | None, str | None]:
    """What a message says, by its text or by ``part``, its HTML one; only which parcels it names
    when its words fit no pattern (P13). Without a report by its text the second value names the
    HTML part, if it has one."""
    sender = str(message.get("sender") or "")
    sent = _sent(message.get("date"))
    if carrier_of(sender) is None or sent is None or sent > now + AHEAD:
        return None, None
    subject = str(message.get("subject") or "")
    text = str(message.get("text") or "") if part is None else decode_part(part)
    report = parse(sender, subject, text, sent, zone, details=details, plain=part is None)
    # The text part may be a stub; the content is then in the HTML one only (P1).
    html = _html_part(message) if report is None and part is None else None
    if report is None:
        return mention(sender, subject, text, min(sent, now)), html
    if sent > now:
        # Its days count from the written date; its place among the messages does not (P3).
        report = replace(report, sent=now, ahead=True)
    return report, None


async def _answers(fetch: Fetch, number: int) -> bool:
    """Whether the mailbox answers for message ``number``."""
    try:
        await fetch(number)
    except Unreachable:
        return False
    except Exception:  # an answer that cannot be read is an answer
        return True
    return True


async def _another_answers(fetch: Fetch, count: int, suspects: AbstractSet[int]) -> bool:
    """Whether one of up to three other messages is answered: the newest ones and the first."""
    others = dict.fromkeys((count, count - 1, 1, count - 2, 2))
    for other in [n for n in others if 0 < n <= count and n not in suspects][:PROBES]:
        if await _answers(fetch, other):
            return True
    return False


async def read_new(
    count: int,
    known: frozenset[str],
    fetch: Fetch,
    fetch_part: FetchPart,
    run: Run,
    *,
    first_start: bool,
    now: datetime,
    zone: tzinfo,
    previous: int | None = None,
    skip: AbstractSet[int] = frozenset(),
    doubted: AbstractSet[int] = frozenset(),
    details: bool = False,
) -> Read:
    """Read from message ``count``, the newest, back to the first three known in a row.

    ``previous`` is the folder's size at the last step that succeeded. Known messages end the
    step only once as many messages were passed as the folder grew since then, so that old
    messages sent again hide none that arrived before them; after a folder shrank, how much is
    new is not known, and the step reads up to its limit. ``skip`` are messages left out, and
    ``doubted`` ones that did not answer before: they are no proof that the mailbox does not.
    With ``details`` the reports have the contents of P11.
    """
    limit = FIRST_LIMIT if first_start else LATER_LIMIT
    least = 0 if previous is None else limit if count < previous else count - previous
    found: list[tuple[str, Report | Mention | None]] = []
    seen: set[str] = set()
    in_a_row = 0
    number = count
    while number > 0 and count - number < limit:
        if in_a_row >= KNOWN_IN_A_ROW and count - number >= least:
            break
        if number in skip:
            number -= 1
            continue
        try:
            message = await fetch(number)
            key = await run(digest, message)
            if key in seen:  # the numbers shifted: a message was removed meanwhile
                number -= 1
                continue
            if key in known:
                in_a_row += 1
            else:
                in_a_row = 0
                report, html = await run(_judge, message, None, now, zone, details)
                if html is not None:
                    part = await fetch_part(number, html)
                    by_part, _ = await run(_judge, message, part, now, zone, details)
                    if isinstance(report, Mention) and isinstance(by_part, Mention):
                        by_part = replace(by_part, numbers=by_part.numbers | report.numbers)
                    report = by_part or report
                if not isinstance(report, Report):
                    _LOGGER.debug("A message was left alone")
                found.append((key, report))
            seen.add(key)
        except Unreachable as err:
            if await _another_answers(fetch, count, {number, *skip, *doubted}):
                raise Stuck(number) from err
            raise
        except Exception as err:  # this message alone; its words are never logged (P4)
            _LOGGER.debug("A message cannot be read (%s) and is left out", type(err).__name__)
        number -= 1
    found.reverse()
    return Read(
        hashes=[key for key, _ in found],
        reports=[report for _, report in found if report is not None],
        cut_short=number > 0 and (in_a_row < KNOWN_IN_A_ROW or count - number < least),
    )
