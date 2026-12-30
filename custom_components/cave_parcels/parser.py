"""One carrier's message as at most one parcel report (concept section 19.3, P3 to P5).

Pure: no Home Assistant, no clock, no log. ``parse`` takes sender, subject, text and the moment
the message was sent and returns a ``Report``, or ``None`` for a sender that is not listed and
for a message that no pattern of its carrier fits. What leaves this module is a fixed vocabulary
(P4): a carrier and a status of the lists below, dates, times, a flag, and the parcel's number,
which only the store keeps (P9). No other text of a message is returned, unless the caller asks
for the contents of P11 (``contents.py``).

Every pattern works on the normalised text (``normalise``): tags, links, invisible characters
and ``*`` removed, every run of white space one blank, so that a phrase may wrap anywhere.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from html.parser import HTMLParser
from typing import Final

from .contents import Contents, extract

ANNOUNCED: Final = "announced"
OUT_FOR_DELIVERY: Final = "out_for_delivery"
READY_FOR_PICKUP: Final = "ready_for_pickup"
NOT_DELIVERED: Final = "not_delivered"
DELIVERED: Final = "delivered"
STATUSES: Final = (ANNOUNCED, OUT_FOR_DELIVERY, READY_FOR_PICKUP, NOT_DELIVERED, DELIVERED)

AMAZON: Final = "amazon"
# The carriers, as the list shows them (P4).
CARRIERS: Final = ("dhl", "hermes", "dpd", "ups", AMAZON)

# The full sender addresses that are read, and no other (P3).
SENDERS: Final = {
    "paketankuendigung@dhl.de": "dhl",
    "zustellung@dhl.de": "dhl",
    "livetracking@dhl.de": "dhl",
    "noreply@paketankuendigung.myhermes.de": "hermes",
    "noreply@service.dpd.de": "dpd",
    "pkginfo@ups.com": "ups",
    "mcinfo@ups.com": "ups",
    "versandbestaetigung@amazon.de": AMAZON,
    "shipment-tracking@amazon.de": AMAZON,
    "order-update@amazon.de": AMAZON,
}

# What is read of a message once its markup is gone, and of the markup itself.
MAX_TEXT: Final = 64 * 1024
MAX_SOURCE: Final = 2 * 1024 * 1024
MAX_SUBJECT: Final = 400
# A day further from its message than this is not a delivery's day.
MAX_DAYS_AWAY: Final = 60
# And no delivery is announced further ahead than this: a later day is not taken.
MAX_DAYS_AHEAD: Final = 21


@dataclass(frozen=True, slots=True)
class Report:
    """What one message says about one parcel."""

    carrier: str
    number: str
    status: str
    sent: datetime
    day: date | None = None
    day_latest: date | None = None
    start: time | None = None
    until: time | None = None
    moved: bool = False  # the delivery moved: the days known before are wrong (P6)
    amazon: bool = False  # a carrier's message that names Amazon as the sender (P7)
    ahead: bool = False  # dated ahead of its reading: ``sent`` is then the time of reading (P3)
    # With ``details_for`` only (P11). Kept out of ``repr``, so that no log line holds it.
    contents: Contents | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Mention:
    """A message whose words fit no pattern of its carrier, and every number in it that may be a
    parcel's (P13)."""

    carrier: str
    numbers: frozenset[str]
    sent: datetime


# --- Text --------------------------------------------------------------------------------------

_MARKUP: Final = re.compile(
    r"<\s*(?:!doctype|html|head|body|table|tbody|tr|td|div|p|br|span|style|script)\b", re.I
)
_LINK: Final = re.compile(r"<\s*(?:https?|mailto):[^<>]{0,4096}>", re.I)
_INVISIBLE: Final = dict.fromkeys(
    [0x034F, 0x00AD, 0xFEFF, *range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2060, 0x206A)]
)
_SPACE: Final = re.compile(r"\s+")


class _Strip(HTMLParser):
    """The text of an HTML page without its tags, styles and scripts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"):
            self._hidden += 1
        self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script") and self._hidden:
            self._hidden -= 1
        self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def strip_html(source: str) -> str:
    """The text of ``source``, an HTML page."""
    parser = _Strip()
    parser.feed(source)
    parser.close()
    return "".join(parser.parts)


def normalise(text: str) -> str:
    """A message's text as the patterns read it: stripped first, then cut to ``MAX_TEXT``."""
    text = text[:MAX_SOURCE]
    text = _LINK.sub(" ", text)
    if _MARKUP.search(text):
        text = strip_html(text)
    text = text.translate(_INVISIBLE).replace("*", "")
    return _SPACE.sub(" ", text).strip()[:MAX_TEXT]


# --- Days and times ----------------------------------------------------------------------------

_WEEKDAYS: Final = {
    name: index
    for names in (
        "montag dienstag mittwoch donnerstag freitag samstag sonntag",
        "monday tuesday wednesday thursday friday saturday sunday",
    )
    for index, name in enumerate(names.split())
}
_WEEKDAY: Final = f"(?:{'|'.join(_WEEKDAYS)})"
_CLOCK: Final = r"(\d{1,2}):(\d{2})"
_MONTHS: Final = {
    name: index
    for names in (
        "januar februar märz april mai juni juli august september oktober november dezember",
        "january february march april may june july august september october november december",
    )
    for index, name in enumerate(names.split(), start=1)
}
_MONTH: Final = f"(?:{'|'.join(_MONTHS)})"
# "30 December", "Donnerstag, 30. Dezember", "30 December 2026".
_WRITTEN: Final = rf"(?:({_WEEKDAY}),? )?(\d{{1,2}})\.? ({_MONTH})\b(?: (\d{{4}})\b)?"
_DASHES: Final = r"\-\u2010-\u2015\u2212"
# What stands between two days: any dash, or a word.
_BETWEEN: Final = rf"(?: ?[{_DASHES}] ?| (?:to|until|through|or|and|bis|oder|und) )"
# Directly behind a day this says that it is not the whole of it: a dash, a comma, a colon, a
# bracket, a slash, a full stop before a figure; a word that joins or moves days; a weekday or a
# month; a figure, also behind one short word ("den 30.", "Apr 30"), that is not a time of day.
_GOES_ON: Final = re.compile(
    rf" ?[{_DASHES},:(/&+]|\.(?= ?\d)"
    rf"| (?:to|until|through|or|and|bis|oder|und|next|n\u00e4chste\w*|{_WEEKDAY}|{_MONTH})\b"
    r"| (?:[^\W\d]{1,9}\.? )?(?!\d{1,2}(?::\d{2})? ?(?:am|pm)\b|\d{1,2}:\d{2}\b)\d",
    re.I,
)


def _day(sent: date, day: str, month: str, year: str | None, weekday: str | None) -> date | None:
    """A date written day first. Without a year it is the one nearest to the message's date; a
    weekday beside it must agree (P5)."""
    years = [int(year)] if year else [sent.year - 1, sent.year, sent.year + 1]
    found: list[date] = []
    for candidate in years:
        try:
            found.append(date(candidate, int(month), int(day)))
        except ValueError:
            continue
    if not found:
        return None
    nearest = min(found, key=lambda value: abs((value - sent).days))
    if not -MAX_DAYS_AWAY <= (nearest - sent).days <= MAX_DAYS_AHEAD:
        return None
    if weekday and nearest.weekday() != _WEEKDAYS.get(weekday.lower()):
        return None
    return nearest


def _named_day(sent: date, parts: Sequence[str | None]) -> date | None:
    """The date that ``_WRITTEN`` found: weekday, day, month's name and year."""
    weekday, day, month, year = parts
    number = _MONTHS.get((month or "").lower())
    if day is None or number is None:
        return None
    return _day(sent, day, str(number), year, weekday)


def _next_weekday(sent: date, weekday: str) -> date | None:
    """The first day of this name after ``sent``. The name of ``sent`` itself may mean that day
    or the one a week later: unknown (P5)."""
    ahead = (_WEEKDAYS.get(weekday.lower(), sent.weekday()) - sent.weekday()) % 7
    return sent + timedelta(days=ahead) if ahead else None


def _time(hour: str, minute: str | None, half: str | None = None) -> time | None:
    hours, minutes = int(hour), int(minute or 0)
    if half:
        if not 1 <= hours <= 12:
            return None
        hours = hours % 12 + (12 if half.lower() == "pm" else 0)
    if hours > 23 or minutes > 59:
        return None
    return time(hours, minutes)


def _window(start: time | None, until: time | None) -> tuple[time | None, time | None]:
    """A window whose two ends are both read and in order; else none."""
    if start is None or until is None or start >= until:
        return None, None
    return start, until


def _full_clock(found: re.Match[str], text: str) -> tuple[time | None, time | None]:
    """The window ``found`` in ``text``, four figures of the 24-hour clock. Figures up to 12 with
    "am" or "pm" behind them are the 12-hour clock; behind later ones "am" is a German word."""
    if int(found[3]) <= 12 and re.match(r" ?(?:am|pm)\b", text[found.end() :], re.I):
        return None, None
    return _window(_time(found[1], found[2]), _time(found[3], found[4]))


def _workdays(sent: date, count: int) -> date:
    """``count`` days of Monday to Saturday after ``sent`` (P5)."""
    day = sent
    while count:
        day += timedelta(days=1)
        if day.weekday() != 6:
            count -= 1
    return day


# --- The carriers ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Found:
    status: str
    day: date | None = None
    day_latest: date | None = None
    start: time | None = None
    until: time | None = None
    moved: bool = False


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def _first_match(text: str, *patterns: str) -> re.Match[str] | None:
    """The match of the first pattern that has one: a delay's new day before any other day."""
    return next((found for each in patterns if (found := re.search(each, text, re.I))), None)


def _first_status(subject: str, rules: Iterable[tuple[str, str]]) -> str | None:
    return next((status for pattern, status in rules if _has(pattern, subject)), None)


_MOVED: Final = r"verschoben|verschiebt|verzögert|verzögerung|verspätet sich|delayed|rescheduled"


# Where DHL left a parcel, as its subject names it. Only these places: a branch still keeps the
# parcel, "wird" is not yet, and a parcel wrongly called delivered leaves the list for good.
_DHL_PLACE: Final = (
    r"(?:(?:im|in Ihrem|in Ihren) Briefkasten"
    r"|(?:bei|an) (?:Ihrem|Ihren|einem|einen) Nachbarn"
    r"|(?:an|vor) (?:der|Ihrer) (?:Haus|Wohnungs)tür"
    r"|am (?:gewünschten )?Ablageort) "
)


def _dhl(subject: str, text: str, sent: date) -> _Found | None:
    status = _first_status(
        subject,
        (
            (rf"nicht (?:{_DHL_PLACE})?zugestellt", NOT_DELIVERED),
            (r"zur Abholung bereit|liegt zur Abholung", READY_FOR_PICKUP),
            (
                rf"liegt am gewünschten Ablageort|(?:wurde|ist) (?:{_DHL_PLACE})?zugestellt",
                DELIVERED,
            ),
            (r"kommt heute|wird gleich zugestellt", OUT_FOR_DELIVERY),
            (r"ist unterwegs|in eine Filiale|verspätet sich", ANNOUNCED),
        ),
    )
    if status in (None, ANNOUNCED) and _has(
        r"wird Ihnen heute\b(?!(?: (?!zugestellt)\w+){0,3} nicht\b)", text
    ):
        status = OUT_FOR_DELIVERY
    if status is None:
        return None
    if status == OUT_FOR_DELIVERY:
        window = re.search(
            rf"\bheute zwischen {_CLOCK} ?(?:[{_DASHES}]|und|bis) ?{_CLOCK} Uhr\b", text, re.I
        )
        if window is None:
            return _Found(status, day=sent)
        start, until = _window(_time(window[1], window[2]), _time(window[3], window[4]))
        return _Found(status, day=sent, start=start, until=until)
    if status != ANNOUNCED:
        return _Found(status)
    written = rf"({_WEEKDAY}),? de[nr] (\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}})?"
    match = _first_match(
        text,
        rf"neuer voraussichtlicher Zustelltag ist {written}",
        rf"voraussichtlich\W{{0,12}}am {written}",
    )
    day = _day(sent, match[2], match[3], match[4], match[1]) if match else None
    return _Found(status, day=day)


def _hermes(subject: str, text: str, sent: date) -> _Found | None:
    status = _first_status(
        subject,
        (
            (r"Erneuter Zustellversuch|nicht zugestellt", NOT_DELIVERED),
            (r"liegt bei deinem Nachbarn", DELIVERED),
            (r"zur Abholung bereit", READY_FOR_PICKUP),
            (
                r"wurde zugestellt|ist zugestellt|erfolgreich zugestellt"
                r"|Erfolgreiche Haustürzustellung",
                DELIVERED,
            ),
            (r"kommt heute", OUT_FOR_DELIVERY),
            (r"ist auf dem Weg|wird in Kürze im PaketShop hinterlegt", ANNOUNCED),
        ),
    )
    # The subject of a delay says no more than "important information"; its text does.
    moved = status is None and _has(r"Neuer Zustelltermin am|dauert etwas länger", text)
    if moved:
        status = ANNOUNCED
    if status in (None, ANNOUNCED) and _has(r"wird dir heute zugestellt", text):
        status = OUT_FOR_DELIVERY
    if status is None:
        return None
    if status not in (ANNOUNCED, OUT_FOR_DELIVERY):
        return _Found(status)
    written = rf"(?:({_WEEKDAY}),? )?(\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}})"
    # A delay's day is the new one alone: "Zustellung am" beside it is the day it missed.
    known = rf"(?:abholbereit am|Zustellung am) {written}"
    match = _first_match(text, rf"Neuer Zustelltermin am {written}", *(() if moved else (known,)))
    day = _day(sent, match[2], match[3], match[4], match[1]) if match else None
    if status == OUT_FOR_DELIVERY and day is None:
        day = sent  # "heute" is clear, whatever stands beside it
    start, until = None, None
    # Only the delivery's own window: a shop's opening hours are written without "zwischen".
    between = rf"zwischen {_CLOCK} und {_CLOCK} Uhr"
    if moved:  # beside the new day only: a window before it is the one that was missed
        window = re.match(rf".{{0,10}}?{between}", text[match.end() :], re.I) if match else None
    else:
        window = re.search(
            rf"(?:abholbereit am|Zustellung am|heute).{{0,60}}?{between}", text, re.I
        )
    if window and day is not None:
        start, until = _window(_time(window[1], window[2]), _time(window[3], window[4]))
    return _Found(status, day=day, start=start, until=until, moved=moved)


def _dpd(subject: str, text: str, sent: date) -> _Found | None:
    status = _first_status(
        subject,
        (
            (r"nicht zugestellt", NOT_DELIVERED),
            (r"zur Abholung bereit|abholbereit|Paketshop wartet", READY_FOR_PICKUP),
            (r"Paket ist da\b|wurde zugestellt", DELIVERED),
            (r"kommt heute|Uhr kommt Ihr", OUT_FOR_DELIVERY),
            (r"Bald ist Ihr|Werktag(?:en)? stellen wir Ihr", ANNOUNCED),
        ),
    )
    if status is None:
        return None
    if status == ANNOUNCED:
        # The day stands in the text ("stellen wir in 1-2 Werktagen zu") or opens the subject.
        days = r"(\d)(?: ?- ?(\d))? Werktag"
        match = re.search(rf"stellen wir in {days}", text, re.I) or re.match(
            rf"In {days}", subject, re.I
        )
        if not match:
            next_day = _has(r"stellen wir am nächsten Werktag\b", text)
            return _Found(status, day=_workdays(sent, 1) if next_day else None)
        first = _workdays(sent, int(match[1]))
        last = _workdays(sent, int(match[2])) if match[2] else None
        if last is not None and last <= first:
            return _Found(status)
        return _Found(status, day=first, day_latest=last)
    if status != OUT_FOR_DELIVERY or not _has(r"kommt heute\b", f"{subject} {text}"):
        return _Found(status)
    start, until = None, None
    window = re.search(rf"kommt heute zwischen {_CLOCK} und {_CLOCK} Uhr", text, re.I)
    if window:
        start, until = _window(_time(window[1], window[2]), _time(window[3], window[4]))
    return _Found(status, day=sent, start=start, until=until)


def _ups(subject: str, text: str, sent: date) -> _Found | None:
    status = _first_status(
        subject,
        (
            (r"nicht zugestellt|could not be delivered|delivery attempt", NOT_DELIVERED),
            (r"was delivered|wurde zugestellt|ist zugestellt", DELIVERED),
            (r"out for delivery|delivery today|arriving today|in Zustellung", OUT_FOR_DELIVERY),
            (
                r"Versandbenachrichtigung|Scheduled for Delivery|Ship Notification|on the way",
                ANNOUNCED,
            ),
        ),
    )
    moved = status is None and (
        _has(
            r"New Scheduled Delivery Date|rescheduled|Aktualisierung der geplanten Zustellung",
            subject,
        )
        or (
            _has(r"Delivery Status Update", subject)
            and _has(r"Your delivery (?:is being|has been) rescheduled", text)
        )
    )
    if moved:
        status = ANNOUNCED
    if status is None:
        return None
    if status not in (ANNOUNCED, OUT_FOR_DELIVERY):
        return _Found(status)
    day = None
    start, until = None, None
    written = rf" ?:? ?(?:({_WEEKDAY}),? )?(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})"
    match = _first_match(
        text,
        rf"(?:Rescheduled Delivery(?: Date)?|New Scheduled Delivery Date){written}",
        r"(?:(?:Geplantes|Voraussichtliches) Zustelldatum|Scheduled Delivery Date"
        rf"|Estimated Delivery){written}",
    )
    if match:
        day = _day(sent, match[2], match[3], match[4], match[1])
        after = text[match.end() : match.end() + 120]
        window = re.search(
            rf"(?:between |zwischen |^ ?){_CLOCK} (?:-|and|und) {_CLOCK}",
            after,
            re.I,
        )
        latest = re.search(rf"(?:Commit Time|Festlegungszeit) ?: ?{_CLOCK}", after, re.I)
        if day is not None and window:
            start, until = _full_clock(window, after)
        elif day is not None and latest:
            until = _time(latest[1], latest[2])
    elif _has(r"arriving tomorrow", text):
        day = sent + timedelta(days=1)
    elif _has(r"arriving today", text):
        day = sent
    return _Found(status, day=day, start=start, until=until, moved=moved)


# The first of these in Amazon's text: "today", one or two dates, or a weekday alone.
_ARRIVING: Final = re.compile(
    r"\b(?:Arriving|Zustellung ?:?|Ankunft ?:?) (?:(?P<near>today|tomorrow|heute|morgen)\b"
    rf"|{_WRITTEN}(?:{_BETWEEN}{_WRITTEN})?|(?P<weekday>{_WEEKDAY})\b)",
    re.I,
)


def _amazon_days(match: re.Match[str], text: str, sent: date) -> tuple[date | None, date | None]:
    """The day of ``_ARRIVING``, or the first and the last of two; unknown when more follows."""
    if match["near"]:
        return sent + timedelta(days=0 if match["near"].lower() in ("today", "heute") else 1), None
    if _GOES_ON.match(text, match.end()):
        return None, None
    if match["weekday"]:
        return _next_weekday(sent, match["weekday"]), None
    first, last = match.group(2, 3, 4, 5), match.group(6, 7, 8, 9)
    day = _named_day(sent, first)
    if last[1] is None:
        return day, None
    latest = _named_day(sent, last)
    if day is None or latest is None or latest <= day:
        return None, None
    return day, latest


def _amazon(subject: str, text: str, sent: date) -> _Found | None:
    # The status comes from the subject: every text holds all the words of the progress bar.
    status = _first_status(
        subject,
        (
            (r"^\s*(?:Dispatched|Versendet)\s*:", ANNOUNCED),
            (r"^\s*(?:Out for delivery|In Zustellung)\s*:", OUT_FOR_DELIVERY),
            (r"^\s*(?:Delivered|Geliefert|Zugestellt)\s*:", DELIVERED),
        ),
    )
    if status is None:
        return None
    if status == DELIVERED:
        return _Found(status)
    match = _ARRIVING.search(text)
    if not match:
        return _Found(status)
    day, latest = _amazon_days(match, text, sent)
    if day is None or latest is not None:
        return _Found(status, day=day, day_latest=latest)
    after = text[match.end() : match.end() + 30]
    start, until = None, None
    twelve = re.match(
        r" ?(\d{1,2})(?::(\d{2}))? ?(am|pm) ?- ?(\d{1,2})(?::(\d{2}))? ?(am|pm)\b", after, re.I
    )
    if twelve:
        start, until = _window(
            _time(twelve[1], twelve[2], twelve[3]), _time(twelve[4], twelve[5], twelve[6])
        )
    elif full := re.match(rf" ?{_CLOCK} ?- ?{_CLOCK}", after, re.I):
        start, until = _full_clock(full, after)
    return _Found(status, day=day, start=start, until=until)


_CARRIER: Final[dict[str, Callable[[str, str, date], _Found | None]]] = {
    "dhl": _dhl,
    "hermes": _hermes,
    "dpd": _dpd,
    "ups": _ups,
    AMAZON: _amazon,
}

_NUMBERS: Final = {
    "dhl": r"Sendungsnummer ?:? ?\b([A-Z]{0,4}\d{10,34})\b",
    "hermes": r"Sendungsnummer ?:? ?\b([A-Z]{0,2}\d{13,20})\b",
    "dpd": r"Paketnummer ?:? ?.{0,200}?\b(\d{14})\b",
    "ups": r"\b(1Z[0-9A-Z]{16})\b",
    AMAZON: r"\b(\d{3}-\d{7}-\d{7})\b",
}

# The same numbers without the word before them, which a carrier may change as well. Only for a
# ``Mention``: a number that is no listed parcel's does nothing there (P13).
_BARE_NUMBERS: Final = {
    **_NUMBERS,
    "dhl": r"\b([A-Z]{0,4}\d{10,34})\b",
    "hermes": r"\b([A-Z]{0,2}\d{13,20})\b",
    "dpd": r"\b(\d{14})\b",
}

_FROM_AMAZON: Final = re.compile(
    r"\b(?:(?:Ihre|deine) Amazon(?:\.de)? Sendung|Sendung von Amazon"
    r"|Versender & Paketnummer: ?Amazon|From Amazon|Von Amazon)\b",
    re.I,
)


def carrier_of(sender: str) -> str | None:
    """The carrier of a sender's full address, or ``None`` for a sender that is not read."""
    return SENDERS.get(sender.strip().lower())


def mention(sender: str, subject: str, text: str, sent: datetime) -> Mention | None:
    """Which parcels a message may be about that ``parse`` makes nothing of, or ``None`` (P13)."""
    carrier = carrier_of(sender)
    if carrier is None:
        return None
    said = f"{normalise(subject[:MAX_SUBJECT])} {normalise(text)}".upper()
    numbers = frozenset(re.findall(_BARE_NUMBERS[carrier], said))
    return Mention(carrier, numbers, sent) if numbers else None


def parse(
    sender: str,
    subject: str,
    text: str,
    sent: datetime,
    zone: tzinfo,
    *,
    details: bool = False,
    plain: bool = True,
) -> Report | None:
    """The report of one message, or ``None`` (P3). ``sent`` is the message's date, with an
    offset; its days count in ``zone`` (P5). With ``details`` the report has the contents of
    P11; ``plain`` says that ``text`` is the plain-text part, not the HTML one."""
    carrier = carrier_of(sender)
    if carrier is None:
        return None
    lined = text[:MAX_SOURCE]  # with its lines, which the joined text no longer has
    if not plain or _MARKUP.search(lined):
        lined = ""
    subject = normalise(subject[:MAX_SUBJECT])
    text = normalise(text)
    number = re.search(_NUMBERS[carrier], text, re.I) or re.search(_NUMBERS[carrier], subject, re.I)
    if number is None:
        return None
    day = sent.astimezone(zone).date()
    found = _CARRIER[carrier](subject, text, day)
    moved = carrier != AMAZON and (_has(_MOVED, subject) or (found is not None and found.moved))
    if moved:
        # A day the message itself names stands; else the parcel only moved.
        found = found or _Found(ANNOUNCED)
    if found is None:
        return None
    amazon = carrier != AMAZON and _FROM_AMAZON.search(f"{subject} {text}") is not None
    contents = None
    if details and not amazon:  # a carrier's parcel of Amazon says "Amazon", from the code
        # A link goes, the line ends inside it stay: no two lines become one.
        lined = _LINK.sub(lambda link: " " + "\n" * link[0].count("\n"), lined)
        lined = lined.translate(_INVISIBLE).replace("*", "")
        contents = extract(carrier, subject, number[1], lined)
    return Report(
        carrier=carrier,
        number=number[1].upper(),
        status=found.status,
        sent=sent,
        day=found.day,
        day_latest=found.day_latest,
        start=found.start,
        until=found.until,
        moved=moved,
        amazon=amazon,
        contents=contents,
    )
