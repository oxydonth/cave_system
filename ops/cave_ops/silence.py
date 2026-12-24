"""The alarm for a home that falls silent (concept section 4.5, work package 101).

With ``CAVE_SILENCE_URL`` set, ``cave watch`` keeps a message pending on an ntfy server outside
the home: every 15 minutes it publishes it again under the same ``X-Sequence-ID``, due 75 minutes
later, which replaces the one before. While the server reports, nothing is delivered. When the
reports stop (the power or the internet gone, the server off) the message arrives.

The order of the steps is what matters. When the server finds that the alarm went out, it stores
a new ID with the old one, has a new alarm accepted under the new ID, and only then publishes
"reports again" under the old ID, which takes the old alarm's place. Whenever the process dies or
an answer is lost, some alarm is pending: at worst two arrive, or "reports again" twice.

A receiver that does not answer as ntfy does (an older server, a proxy's page) would deliver
every report, so the reports stop there and one probe goes out after an hour, then one a day. The
first message to a new address is such a probe too: a receiver that shows messages at once then
shows a sentence that is true.

Whether the alarm went out is decided on ntfy's clock alone, by the ``time`` of its answers. The
server's own clock only spaces the reports.

``CAVE_DATA/.cave/silence.json`` holds what is remembered; the address is never in it, only the
hash of ID and address. The address is a secret: it is never printed, logged or put into an
error. No snapshot or backup holds the file.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import shutil
from dataclasses import asdict, dataclass, fields
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from . import alert, nofollow
from .paths import Paths
from .records import give_to_directory_owner, write_atomic

if TYPE_CHECKING:
    from .context import Context

VARIABLE = "CAVE_SILENCE_URL"

INTERVAL = 5 * 60
"""How often ``cave-watch.timer`` runs the watch."""
TOLERANCE = INTERVAL // 2
"""The watch's ``TOLERANCE``: how early a run may find something due."""
EVERY = 15 * 60
"""How often a report goes out."""
DELAY = 75 * 60
"""How long after a report its alarm is due, on ntfy's clock."""
RETRY = 10 * 60
"""How long to wait after a try that may have arrived: each counts at ntfy."""
HOUR = 60 * 60
DAY = 24 * HOUR
FOREIGN = 3
"""Answers in a row, not ntfy's, after which an armed receiver counts as not suitable."""
PAUSE = 15
"""Seconds between the two messages of the test."""

SEQUENCE = re.compile(r"[-_A-Za-z0-9]{1,64}")

PROBE_TITLE = "silence alarm not armed"
PROBE = (
    "This message should have been replaced before it arrived. Either this receiver cannot hold "
    "messages back, or the server fell silent within minutes of switching the alarm on. "
    "`cave status` says which."
)
ALARM_TITLE = "has not reported"
ALARM = (
    "No report has come in for this alarm for about 75 minutes. Most likely the power or the "
    "internet is down, or the server is off. It also comes once after the alarm was switched off, "
    "moved or set up anew. If the server reports here again, a message usually follows."
)
OVER_TITLE = "reports again"
OVER_RAN = (
    "The server reports again after about {length}. It was running, but could not reach the "
    "message service: the internet connection was down, the router had no power, or the service "
    "could not be used."
)
OVER_OFF = (
    "The server reports again after about {length}. For most of that time it was off, not "
    "working, or could not keep its record."
)
OFF_TITLE = "the silence alarm is off"
OFF = (
    "The receiver of the silence alarm does not answer as ntfy does, so no new alarm is kept "
    "there. An alarm that is still pending may come once. The server tries again after an hour, "
    "then once a day; `cave status` says when the alarm is armed again."
)
TEST_TITLE = "silence alarm test"
TEST_FIRST = (
    "TEST, part 1: this must not arrive. If it does, the alarm cannot be used with this receiver."
)
TEST_SECOND = "TEST passed, if this is the only test message within five minutes."
NOT_NTFY = "its answer was not ntfy's"
ERROR = 200
"""Characters of a failed try's reason that are kept."""


class Unreadable(Exception):
    """The record is there and cannot be read; the argument says why."""


@dataclass
class Record:
    """What is remembered between runs. Times ``due`` are ntfy's, the others this server's."""

    id: str
    check: str
    """SHA-256 of ID and address: a changed address is noticed without keeping the address."""
    probe: bool = True
    """The next report carries the probe's text."""
    probed: bool = False
    """The last accepted report was the probe: the next is due at once."""
    armed: bool = False
    """An alarm was accepted and the receiver held it back."""
    due: float | None = None
    """The ``time`` of the last answer, when that report's message is due."""
    sent: float | None = None
    """When a report was last accepted under ``id``."""
    last: float | None = None
    """When a report was last accepted at all."""
    tried: float | None = None
    """When a try was made that may have arrived without the server knowing."""
    tries: int = 0
    covered: float = 0.0
    """Seconds that the failed tries since ``sent`` stand for."""
    error: str = ""
    foreign: int = 0
    unsuitable: bool = False
    waiting: float = 0.0
    """How long after ``probed_at`` the next probe of an unsuitable receiver is due."""
    probed_at: float | None = None
    unarmed_at: float | None = None
    alerted: bool = False
    """``CAVE_ALERT_URL`` was told that the alarm is off."""
    old_id: str = ""
    """The ID whose alarm went out and which "reports again" still has to replace."""
    old_length: float = 0.0
    old_ran: bool = False
    old_tried: float | None = None
    private: bool = False


def configured(env: dict[str, str]) -> bool:
    return bool(env.get(VARIABLE, "").strip())


def _check(sequence: str, url: str) -> str:
    return hashlib.sha256(f"{sequence}\n{url}".encode("utf-8", "surrogateescape")).hexdigest()


def _new_id(record: Record, url: str) -> None:
    record.id = secrets.token_hex(16)
    record.check = _check(record.id, url)


# ------------------------------------------------------------------------------- the record
def _finite(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _sensible(name: str, kind: str, value: Any) -> bool:
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if kind == "float":
        return _finite(value)
    if kind == "float | None":
        return value is None or _finite(value)
    if not isinstance(value, str):
        return False
    if name == "id":
        return SEQUENCE.fullmatch(value) is not None
    if name == "old_id":
        return value == "" or SEQUENCE.fullmatch(value) is not None
    return len(value) <= ERROR and value.isprintable()


def load(paths: Paths) -> Record | None:
    """The record; ``None`` when there is none or it makes no sense. ``Unreadable`` when there is
    something that cannot be read."""
    try:
        raw = nofollow.read_bytes(paths.silence_record, paths.data)
    except FileNotFoundError:
        return None
    except nofollow.NotRegularFile as error:
        raise Unreadable("it is no regular file") from error
    except OSError as error:
        raise Unreadable(_system(error)) from error
    try:
        data = json.loads(raw)
        values = {
            field.name: data[field.name]
            for field in fields(Record)
            if _sensible(field.name, str(field.type), data[field.name])
        }
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return None
    if len(values) != len(fields(Record)):
        return None
    return Record(**values)


def _system(error: OSError) -> str:
    """Of an exception only its type and the system's words: its text could quote anything."""
    detail = f": {error.strerror}" if error.strerror else ""
    return f"{type(error).__name__}{detail}"


def _save(ctx: Context, record: Record) -> str | None:
    """Write the record; what went wrong, or ``None``."""
    path = ctx.paths.silence_record
    try:
        data = (json.dumps(asdict(record)) + "\n").encode()
        write_atomic(path, data, 0o600, writer=str(os.getpid()))
        give_to_directory_owner(path)
    except OSError as error:
        return _system(error)
    return None


def _keep(ctx: Context, record: Record) -> None:
    error = _save(ctx, record)
    if error is not None:
        ctx.warn(f"Silence alarm: its record could not be written ({error}).")


# --------------------------------------------------------------------------------- sending
def _send(
    url: str, sequence: str, title: str, text: str, delay: str | None, *, high: bool = False
) -> alert.Posted:
    headers = {
        "Title": f"{alert.server_name()}: {title}".encode("ascii", "replace").decode("ascii"),
        "Content-Type": "text/plain; charset=utf-8",
        "X-Sequence-ID": sequence,
    }
    if delay is not None:
        headers["Delay"] = delay
    if high:
        headers["Priority"] = "high"
    return alert.post(url, headers, text.encode(), variable=VARIABLE)


def _answer(posted: alert.Posted, sequence: str) -> float | None:
    """The ``time`` of an answer that shows that the message was taken under ``sequence``, or
    ``None``. Nothing else of the answer is used."""
    try:
        data = json.loads(posted.body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("sequence_id") != sequence:
        return None
    time = data.get("time")
    if not isinstance(time, int | float) or isinstance(time, bool) or not 0 < time < 1e11:
        return None
    return float(time)


def _refused(posted: alert.Posted) -> str | None:
    """Why there is no answer that could be ntfy's, or ``None``."""
    if posted.error is not None:
        return posted.error
    if posted.status is None or not 200 <= posted.status < 300:
        return f"the receiver answered {posted.status}"
    return None


def _may_have_arrived(posted: alert.Posted) -> bool:
    refusal = posted.status is not None and 400 <= posted.status < 500
    return posted.sent and not refusal


def _recent(when: float | None, now: float, wait: float) -> bool:
    """Whether ``when`` is less than ``wait`` ago; never for a time ahead of the clock."""
    return when is not None and 0 <= now - when < wait - TOLERANCE


def _due(record: Record, now: float) -> bool:
    if _recent(record.tried, now, RETRY):
        return False
    if record.unsuitable:
        return not _recent(record.probed_at, now, record.waiting)
    return record.sent is None or record.probed or not _recent(record.sent, now, EVERY)


def _failed(ctx: Context, record: Record, why: str, covers: float) -> None:
    if record.tries == 0:
        ctx.journal(f"Silence alarm: a report failed: {why}.")
    record.tries += 1
    record.covered += covers
    # Short and printable, or the record that holds it would count as damaged.
    record.error = "".join(letter for letter in why if letter.isprintable())[:ERROR]
    ctx.warn(f"Silence alarm: no report: {why}.")


def _unsuitable(ctx: Context, record: Record, url: str, now: float) -> None:
    """No new alarm is kept at this receiver. The first probe after an hour, unless the alarm
    was already unarmed once within a day."""
    early = record.unarmed_at is None or not 0 <= now - record.unarmed_at < DAY
    record.waiting = HOUR if early else DAY
    record.probed_at = record.unarmed_at = now
    record.unsuitable = record.probe = True
    record.armed = record.probed = False
    record.due = record.sent = record.old_tried = None
    record.old_id = ""
    record.foreign = 0
    _new_id(record, url)
    ctx.journal(f"Silence alarm: NOT ARMED: the receiver is not suitable ({NOT_NTFY}).")


def _foreign(ctx: Context, record: Record, url: str, now: float) -> None:
    """A successful answer that is not ntfy's."""
    _failed(ctx, record, NOT_NTFY, INTERVAL)
    record.tried = None
    if record.unsuitable:  # this probe's answer: wait a day for the next
        record.probed_at, record.waiting = now, DAY
        _new_id(record, url)
    elif record.probe:
        _unsuitable(ctx, record, url, now)
    else:
        record.foreign += 1
        if record.foreign >= FOREIGN:
            _unsuitable(ctx, record, url, now)


def _accepted(ctx: Context, record: Record, url: str, time: float, now: float) -> None:
    """A report was accepted under ``record.id``; ``time`` is when its message is due."""
    covered = record.covered
    record.sent = record.last = now
    record.tried = None
    record.tries, record.covered, record.error, record.foreign = 0, 0.0, "", 0
    if record.probe or record.unsuitable:
        if record.unsuitable:  # armed again: what went out meanwhile gets no "reports again"
            record.unsuitable = record.alerted = False
            record.old_id, record.old_tried = "", None
            ctx.journal("Silence alarm: the receiver holds messages back again.")
        record.probe, record.probed, record.due = False, True, time
        return
    record.probed = False
    if record.due is not None and time - record.due >= DELAY:
        # The alarm went out. A new ID, stored with the old one in one write, before anything
        # else: the next run has the new alarm accepted and only then replaces the old one. An
        # older ID still waiting is dropped, its alarm has gone out.
        record.old_id, record.old_length = record.id, time - record.due
        record.old_ran = covered >= record.old_length / 2
        record.old_tried = None
        _new_id(record, url)
        record.sent = None
    elif not record.armed:
        ctx.journal("Silence alarm: armed.")
    record.due, record.armed = time, True


def _report(ctx: Context, record: Record, url: str, now: float) -> bool:
    """Send one report and take its answer into ``record``. Whether it was accepted or answered
    by something that is not ntfy (after which no second send is owed to the network)."""
    probe = record.probe or record.unsuitable
    title, text = (PROBE_TITLE, PROBE) if probe else (ALARM_TITLE, ALARM)
    sequence = record.id
    posted = _send(url, sequence, title, text, f"{DELAY // 60}m", high=True)
    why = _refused(posted)
    if why is not None:
        arrived = _may_have_arrived(posted)
        _failed(ctx, record, why, RETRY if arrived else INTERVAL)
        record.tried = now if arrived else None
        record.foreign = 0
        return False
    time = _answer(posted, sequence)
    if time is None:
        _foreign(ctx, record, url, now)
        return False
    record.private = posted.private
    _accepted(ctx, record, url, time, now)
    ctx.say("Silence alarm: reported.")
    return True


def _length(seconds: float) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _over(ctx: Context, record: Record, url: str, now: float) -> None:
    """Publish "reports again" under the old ID, without a delay: it takes the old alarm's place
    on the phone and removes what is pending under that ID."""
    text = (OVER_RAN if record.old_ran else OVER_OFF).format(length=_length(record.old_length))
    posted = _send(url, record.old_id, OVER_TITLE, text, None)
    why = _refused(posted)
    if why is None and _answer(posted, record.old_id) is None:
        why = NOT_NTFY
    if why is not None:
        record.old_tried = now if _may_have_arrived(posted) else None
        ctx.warn(f'Silence alarm: "reports again" was not sent: {why}. It is tried again.')
        return
    record.old_id, record.old_tried = "", None
    ctx.journal('Silence alarm: "reports again" sent.')
    ctx.say('Silence alarm: "reports again" sent.')


def _tell_the_owner(ctx: Context, record: Record) -> None:
    """Once until the alarm is armed again, through ``CAVE_ALERT_URL``."""
    if not record.unsuitable or record.alerted or not alert.configured(ctx):
        return
    if alert.send(ctx, f"{alert.server_name()}: {OFF_TITLE}", OFF).delivered:
        record.alerted = True
        _keep(ctx, record)


def _forget(ctx: Context) -> None:
    """The alarm is switched off: the record goes. A home that never had it is not touched."""
    path = ctx.paths.silence_record
    if not os.path.lexists(path):
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        ctx.warn(f"Silence alarm: its record could not be removed ({_system(error)}).")


def _without_writing(ctx: Context, record: Record | None, url: str, now: float, why: str) -> None:
    """The record cannot be written (a full disk). With an armed, stored ID the reports go on,
    at the first run of each quarter of an hour, since the time of the last one cannot be kept;
    no "reports again", which would repeat. Otherwise nothing is sent."""
    if record is None or record.unsuitable or record.due is None:
        ctx.warn(
            f"Silence alarm: NOT ARMED: its record cannot be written ({why}), and nothing is "
            "sent without one."
        )
        return
    ctx.warn(f"Silence alarm: its record cannot be written ({why}); reports go on without it.")
    if now % EVERY < INTERVAL:
        _report(ctx, record, url, now)


def run(ctx: Context) -> None:
    """The part of a run of ``cave watch``: at most one report, after it "reports again" if one is
    owed, and the alert that the alarm is off. At most two sends; a report that could not be sent
    is followed by none."""
    url = ctx.env.get(VARIABLE, "").strip()
    if not url:
        _forget(ctx)
        return
    now = ctx.wall()
    try:
        record = load(ctx.paths)
    except Unreadable as error:
        ctx.warn(
            f"Silence alarm: NOT ARMED: its record cannot be read ({error}); nothing is sent "
            "until it can."
        )
        return
    if record is not None and record.check != _check(record.id, url):
        record = None  # another address: it gets an ID of its own, and a probe first
    fresh = record is None
    if record is None:
        sequence = secrets.token_hex(16)
        record = Record(sequence, _check(sequence, url))
    # Written before anything is sent, so that the ID under which a message pends is known. It
    # also finds out whether the record can be written at all.
    unwritable = _save(ctx, record)
    if unwritable is not None:
        _without_writing(ctx, None if fresh else record, url, now, unwritable)
        return
    if _due(record, now):
        accepted = _report(ctx, record, url, now)
        _keep(ctx, record)
        if not accepted:
            if record.error == NOT_NTFY:
                _tell_the_owner(ctx, record)
            return
    # Only once the new ID has an accepted report is the old one's alarm replaced.
    if (
        record.old_id
        and record.sent is not None
        and not record.unsuitable
        and not _recent(record.old_tried, now, RETRY)
    ):
        _over(ctx, record, url, now)
        _keep(ctx, record)
    _tell_the_owner(ctx, record)


# ------------------------------------------------------------------------------ the status
def _writable(paths: Paths) -> bool:
    directory = paths.silence_record.parent
    try:
        return os.access(directory, os.W_OK) and shutil.disk_usage(directory).free > 0
    except OSError:
        return False


def describe(ctx: Context) -> str | None:
    """The line of ``cave status``, or ``None`` without the variable. Never the address."""
    url = ctx.env.get(VARIABLE, "").strip()
    if not url:
        return None
    try:
        record = load(ctx.paths)
    except Unreadable as error:
        return f"NOT ARMED: its record cannot be read ({error}); nothing is sent until it can"
    known = record is not None and record.check == _check(record.id, url)
    if not known and not _writable(ctx.paths):
        return "NOT ARMED: its record cannot be written, and nothing is sent without one"
    if record is None:
        return "NOT ARMED: no report has worked yet"
    if not known:
        return "NOT ARMED: the address changed since the last report; the next run sets it up"
    if record.unsuitable:
        return (
            "NOT ARMED: this receiver does not answer as ntfy does, so no new alarm is kept "
            "there; tried again after an hour, then once a day"
        )
    why = f" ({record.error})" if record.error else ""
    if not record.armed:
        if record.sent is not None:
            return "NOT ARMED: the first message went through; the next report arms it"
        return f"NOT ARMED: no report has worked yet{why}"
    age = max(ctx.wall() - (record.last or 0), 0)
    failed = f", {record.tries} tries failed since{why}" if record.tries else ""
    if age >= DELAY:
        return (
            f"NOT ARMED: no report recorded for {_length(age)}, so its alarm has gone out{failed}"
        )
    if record.private:
        return (
            "armed, but its receiver has a private address: in this home it falls silent with "
            f"it; last report {_length(age)} ago{failed}"
        )
    return f"armed; last report {_length(age)} ago{failed}"


# -------------------------------------------------------------------------------- the test
def test(ctx: Context) -> int:
    """``cave watch --silence-test``: a message due in 3 minutes, replaced after 15 seconds by
    one due in 1 minute. Exit status 0 when the receiver answered both as ntfy does. It uses an
    ID of its own and neither reads nor writes the record."""
    url = ctx.env.get(VARIABLE, "").strip()
    if not url:
        ctx.warn(f"{VARIABLE} is not set: there is nothing to test.")
        return 1
    sequence = secrets.token_hex(16)
    for part, (text, delay) in enumerate(((TEST_FIRST, "3m"), (TEST_SECOND, "1m")), start=1):
        if part == 2:
            ctx.sleep(PAUSE)
        posted = _send(url, sequence, TEST_TITLE, text, delay)
        why = _refused(posted)
        if why is None and _answer(posted, sequence) is None:
            why = f"{NOT_NTFY}: it cannot be used for the alarm"
        if why is not None:
            ctx.warn(f"TEST failed at part {part}: {why}.")
            return 1
        ctx.say(f"TEST: part {part} of 2 accepted.")
    ctx.say(
        "TEST: the receiver answered both as ntfy does. It passed only if exactly one message, "
        '"TEST passed", arrives within five minutes.'
    )
    if urlsplit(url).scheme != "https":
        ctx.warn("The address is http, not https: what is sent can be read and changed on the way.")
    if posted.private:
        ctx.warn(
            "The receiver has a private address: on the home network it falls silent with the home."
        )
    return 0
