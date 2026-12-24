"""The alarm for a home that falls silent (``silence.py``, work package 101), against a played
ntfy.

``Ntfy`` keeps, replaces and delivers scheduled messages as ntfy does, on a clock of its own; the
server's clock (``ctx.wall``) is that clock plus a skew that a test may set. ``World`` runs the
alarm at five-minute marks, as ``cave-watch.timer`` does. Nothing here waits or reaches the
network.
"""

from __future__ import annotations

import contextlib
import errno
import itertools
import json
import os
import stat
import time
from dataclasses import dataclass, field

import pytest

from cave_ops import alert, silence

TOKEN = "tk_fakefakefakefakefakefakefake"
TOPIC = "example-4f9c27d1b8e3"
URL = f"https://:{TOKEN}@ntfy.example.invalid/{TOPIC}"
START = 1_800_000_000.0
RUN = 300
MINUTE = 60
ALARM = "has not reported"
OVER = "reports again"
PROBE = "silence alarm not armed"


class Die(BaseException):
    """The process dies here: no handler of the code under test catches it."""


@dataclass
class Message:
    sequence: str | None
    title: str
    text: str
    due: float
    stored: float
    priority: str | None = None

    @property
    def kind(self) -> str:
        return self.title.split(": ", 1)[-1]


@dataclass
class Request:
    time: float
    headers: dict[str, str]
    text: str

    @property
    def sequence(self) -> str:
        return self.headers["X-Sequence-ID"]

    @property
    def kind(self) -> str:
        return self.headers["Title"].split(": ", 1)[-1]


@dataclass
class Faults:
    """Counts the points at which the process can die and dies at the chosen one."""

    die_at: int | None = None
    lose_at: int | None = None
    events: list[str] = field(default_factory=list)
    posts: int = 0

    def hit(self, name: str) -> None:
        self.events.append(name)
        if self.die_at == len(self.events) - 1:
            raise Die(name)


class Ntfy:
    """``mode``: ``ok``, ``down`` (no connection), ``lose`` (taken, the answer lost), ``429``,
    ``old`` (a server before 2.16: it ignores the sequence ID), ``page`` (a proxy's HTML),
    ``json`` (another program's JSON)."""

    def __init__(self) -> None:
        self.now = START
        self.mode = "ok"
        self.pending: list[Message] = []
        self.delivered: list[Message] = []
        self.requests: list[Request] = []
        self.faults = Faults()
        self.half_way = False

    def advance(self, to: float) -> None:
        self.now = to
        for message in sorted(self.pending, key=lambda m: m.due):
            if message.due <= to:
                self.pending.remove(message)
                self.delivered.append(message)

    def post(self, url, headers, body, *, variable, read=65536):
        assert variable == silence.VARIABLE
        assert url.endswith(TOPIC)
        if self.mode == "down":
            return alert.Posted(error="the receiver could not be reached (ConnectionRefusedError)")
        self.faults.hit("before send")
        posted = self._take(dict(headers), body.decode())
        self.faults.hit("after the receiver took it")
        number, self.faults.posts = self.faults.posts, self.faults.posts + 1
        if self.mode == "lose" or self.faults.lose_at == number:
            return alert.Posted(error="no answer within 10 s", sent=True)
        return posted

    def _take(self, headers, text):
        self.requests.append(Request(self.now, headers, text))
        if self.mode == "429":
            return alert.Posted(429, b"{}", sent=True)
        if self.mode == "page":
            return alert.Posted(200, b"<html>sign in</html>", sent=True)
        if self.mode == "json":
            return alert.Posted(200, b'{"ok": true}', sent=True)
        sequence = None if self.mode == "old" else headers.get("X-Sequence-ID")
        delay = headers.get("Delay")
        due = self.now + (int(delay[:-1]) * MINUTE if delay else 0)
        message = Message(sequence, headers["Title"], text, due, self.now, headers.get("Priority"))
        if sequence is not None:
            # A row written less than a second ago is not yet in the database: it stays.
            self.pending = [
                m for m in self.pending if m.sequence != sequence or self.now - m.stored < 1
            ]
        if self.half_way:  # the old one deleted, the new one not stored, success all the same
            self.half_way = False
        elif delay:
            self.pending.append(message)
        else:
            self.delivered.append(message)
        answer = {"id": "abc", "time": int(due), "message": text}
        if sequence is not None:
            answer["sequence_id"] = sequence
        return alert.Posted(200, json.dumps(answer).encode(), sent=True)

    def kinds(self, kind: str, since: float = 0.0) -> list[Message]:
        return [m for m in self.delivered if m.kind == kind and m.due >= since]


class World:
    def __init__(self, ctx, ntfy: Ntfy) -> None:
        self.ctx = ctx
        self.ntfy = ntfy
        self.skew = 0.0
        ctx.wall = lambda: ntfy.now + self.skew
        pause = ctx.sleep

        def sleep(seconds: float) -> None:
            pause(seconds)
            ntfy.now += seconds

        ctx.sleep = sleep
        ctx.env["CAVE_SILENCE_URL"] = URL

    def tick(self, *, on: bool = True) -> None:
        """Five minutes on; with the server ``on``, one run of the alarm."""
        self.ntfy.advance(self.ntfy.now + RUN)
        if on:
            with contextlib.suppress(Die):
                silence.run(self.ctx)

    def run(self, seconds: float, *, on: bool = True, after=None) -> None:
        for _ in range(int(seconds // RUN)):
            self.tick(on=on)
            if after is not None:
                after()

    def quiet(self, start_offset: float, length: float, how: str) -> float:
        """Silence from ``start_offset`` seconds after now for ``length`` seconds: the server
        ``off``, or the ``network`` to ntfy down. Then the clock stands at the first mark after
        it, and runs have gone on."""
        begin = self.ntfy.now + start_offset
        end = begin + length
        while self.ntfy.now + RUN < end:
            silent = self.ntfy.now + RUN >= begin
            if silent and how == "network":
                self.ntfy.mode = "down"
                self.tick()
                self.ntfy.mode = "ok"
            else:
                self.tick(on=not silent)
        return begin

    def record(self) -> silence.Record:
        record = silence.load(self.ctx.paths)
        assert record is not None
        return record


@pytest.fixture
def ntfy(monkeypatch) -> Ntfy:
    played = Ntfy()
    monkeypatch.setattr(alert, "post", played.post)
    write = silence.write_atomic

    def watched(*args, **kwargs):
        played.faults.hit("before write")
        write(*args, **kwargs)
        played.faults.hit("after write")

    monkeypatch.setattr(silence, "write_atomic", watched)
    return played


@pytest.fixture
def alerts(monkeypatch) -> list[tuple[str, str]]:
    """What goes to ``CAVE_ALERT_URL``."""
    sent: list[tuple[str, str]] = []

    def send(ctx, title, body):
        sent.append((title, body))
        return alert.Sent(True)

    monkeypatch.setattr(alert, "send", send)
    return sent


@pytest.fixture
def world(ctx, ntfy) -> World:
    (ctx.paths.data / ".cave").mkdir(parents=True)
    return World(ctx, ntfy)


@pytest.fixture
def armed(world) -> World:
    """A home whose alarm has been armed for a while, one run after a report."""
    world.run(60 * MINUTE)
    assert world.record().armed
    return world


def one_pending_alarm(ntfy: Ntfy) -> bool:
    return [m.kind for m in ntfy.pending] == [ALARM]


# ------------------------------------------------------------------------------ the ordinary day
def test_the_first_message_is_the_probe_and_the_next_run_arms_the_alarm(world, ntfy, journal):
    world.tick()

    assert [r.kind for r in ntfy.requests] == [PROBE]
    assert not world.record().armed

    world.tick()

    assert [r.kind for r in ntfy.requests] == [PROBE, ALARM]
    assert one_pending_alarm(ntfy)
    assert world.record().armed
    assert journal == ["Silence alarm: armed."]
    assert ntfy.delivered == []


def test_a_report_is_a_delayed_message_of_high_priority_under_one_random_id(armed, ntfy):
    last = ntfy.requests[-1]

    assert last.headers["Delay"] == "75m"
    assert last.headers["Priority"] == "high"
    assert last.headers["Content-Type"] == "text/plain; charset=utf-8"
    assert last.headers["Title"].endswith(": has not reported")
    assert last.text.startswith("No report has come in for this alarm for about 75 minutes.")
    assert silence.SEQUENCE.fullmatch(last.sequence)
    assert len(last.sequence) == 32
    assert {r.sequence for r in ntfy.requests} == {last.sequence}


def test_a_day_of_runs_reports_every_15_minutes_and_delivers_nothing(world, ntfy, journal):
    def pending_at_every_moment():
        assert len(ntfy.pending) == 1

    world.run(24 * 60 * MINUTE, after=pending_at_every_moment)

    assert 90 <= len(ntfy.requests) <= 98
    assert ntfy.delivered == []
    gaps = {b.time - a.time for a, b in itertools.pairwise(ntfy.requests[1:])}
    assert gaps == {15 * MINUTE}
    assert journal == ["Silence alarm: armed."], "a report that worked is not journalled"
    assert world.ctx.out.getvalue().count("Silence alarm: reported.\n") == len(ntfy.requests)


def test_the_tolerance_is_the_watch_s():
    from cave_ops.commands import watch

    assert (silence.TOLERANCE, silence.INTERVAL) == (watch.TOLERANCE, watch.INTERVAL)
    assert (silence.EVERY, silence.DELAY, silence.RETRY) == (900, 4500, 600)


# ------------------------------------------------------------------------------------- silences
OFFSETS = range(0, 15 * MINUTE, MINUTE)


@pytest.mark.parametrize("how", ["off", "network"])
@pytest.mark.parametrize("offset", OFFSETS)
def test_a_silence_of_50_minutes_delivers_nothing(armed, ntfy, how, offset):
    armed.quiet(offset, 50 * MINUTE, how)
    armed.run(120 * MINUTE)

    assert ntfy.delivered == []


@pytest.mark.parametrize("how", ["off", "network"])
@pytest.mark.parametrize("offset", OFFSETS)
def test_a_silence_of_76_minutes_delivers_one_alarm_and_one_reports_again(armed, ntfy, how, offset):
    old = armed.record().id

    armed.quiet(offset, 76 * MINUTE, how)
    armed.run(120 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM, OVER]
    over = ntfy.delivered[1]
    assert (over.sequence, over.priority) == (old, None)
    new = armed.record().id
    assert new != old
    assert [(m.sequence, m.kind) for m in ntfy.pending] == [(new, ALARM)]
    # The new alarm is accepted before the old one is replaced, never after.
    first_new = next(i for i, r in enumerate(ntfy.requests) if r.sequence == new)
    over_at = next(i for i, r in enumerate(ntfy.requests) if r.kind == OVER)
    assert first_new < over_at
    assert ntfy.requests[first_new].time == ntfy.requests[over_at].time


@pytest.mark.parametrize(
    ("how", "said"),
    [
        ("network", "It was running, but could not reach the message service"),
        ("off", "For most of that time it was off, not working, or could not keep its record."),
    ],
)
def test_reports_again_says_how_long_and_whether_the_server_ran(armed, ntfy, how, said):
    armed.quiet(0, 130 * MINUTE, how)
    armed.run(30 * MINUTE)

    (over,) = ntfy.kinds(OVER)
    assert said in over.text
    # From the last report before the silence to the first after it.
    assert "after about 2 h 1" in over.text


def test_a_few_failed_tries_at_the_end_do_not_make_it_a_server_that_ran(armed, ntfy):
    """Off for two hours, then the network still missing for two runs."""
    armed.run(120 * MINUTE, on=False)
    ntfy.mode = "down"
    armed.run(10 * MINUTE)
    ntfy.mode = "ok"
    armed.run(30 * MINUTE)

    (over,) = ntfy.kinds(OVER)
    assert "For most of that time it was off" in over.text


@pytest.mark.parametrize("skew", [-5 * 365 * 86400.0, 5 * 365 * 86400.0])
def test_a_wrong_clock_at_home_changes_nothing(world, ntfy, skew):
    world.skew = skew
    world.run(60 * MINUTE)

    world.quiet(0, 76 * MINUTE, "off")
    world.run(60 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM, OVER]
    assert "after about 1 h" in ntfy.delivered[1].text


@pytest.mark.parametrize("jump", [-3 * 86400.0, -600.0, 3 * 86400.0])
def test_a_clock_that_jumps_during_the_silence_changes_nothing(armed, ntfy, jump):
    armed.run(30 * MINUTE, on=False)
    armed.skew = jump
    armed.run(60 * MINUTE, on=False)
    armed.run(60 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM, OVER]
    assert len(ntfy.pending) == 1


@pytest.mark.parametrize("jump", [-3 * 86400.0, 3 * 86400.0])
def test_a_clock_that_jumps_gives_at_most_one_report_more(armed, ntfy, jump):
    before = len(ntfy.requests)
    armed.skew = jump
    armed.run(60 * MINUTE)

    assert len(ntfy.requests) - before <= 5
    assert ntfy.delivered == []


# ------------------------------------------------------------------------------- the service
@pytest.mark.parametrize("mode", ["down", "429"])
def test_a_service_away_for_40_minutes_delivers_nothing(armed, ntfy, mode):
    ntfy.mode = mode
    armed.run(40 * MINUTE)
    ntfy.mode = "ok"
    armed.run(120 * MINUTE)

    assert ntfy.delivered == []


@pytest.mark.parametrize("mode", ["down", "429"])
def test_a_service_away_for_90_minutes_gives_one_false_alarm_and_says_so(armed, ntfy, mode):
    before = len(ntfy.requests)
    ntfy.mode = mode
    armed.run(90 * MINUTE)
    tries = len(ntfy.requests) - before
    ntfy.mode = "ok"
    armed.run(60 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM, OVER]
    assert "It was running, but could not reach the message service" in ntfy.delivered[1].text
    assert tries <= 18, "one try a run at most"


def test_at_least_five_tries_are_made_before_the_alarm_goes_out(armed, ntfy):
    ntfy.mode = "lose"
    start = len(ntfy.requests)
    last = armed.record().sent
    armed.run(80 * MINUTE)

    assert len([r for r in ntfy.requests[start:] if r.time < last + 75 * MINUTE]) >= 5


def test_every_answer_lost_for_a_day_stays_within_the_daily_limit(armed, ntfy):
    before = len(ntfy.requests)
    ntfy.mode = "lose"
    armed.run(24 * 60 * MINUTE)

    tries = ntfy.requests[before:]
    assert len(tries) <= 150
    assert min(b.time - a.time for a, b in itertools.pairwise(tries)) >= 10 * MINUTE
    assert ntfy.delivered == [], "the reports arrive"


@pytest.mark.parametrize(
    ("posted", "waits"),
    [
        (alert.Posted(error="refused"), False),
        (alert.Posted(error="broken", sent=True), True),
        (alert.Posted(503, sent=True), True),
        (alert.Posted(429, sent=True), False),
        (alert.Posted(302, sent=True), True),
    ],
)
def test_only_a_try_that_may_have_arrived_waits_ten_minutes(armed, monkeypatch, posted, waits):
    seen = []

    def post(*args, **kwargs):
        seen.append(armed.ntfy.now)
        return posted

    monkeypatch.setattr(alert, "post", post)
    armed.run(40 * MINUTE)

    assert seen[1] - seen[0] == (10 * MINUTE if waits else 5 * MINUTE)


def test_a_report_that_the_service_lost_half_way_is_repaired_by_the_next(armed, ntfy):
    ntfy.half_way = True
    armed.run(15 * MINUTE)
    assert ntfy.pending == []

    armed.run(15 * MINUTE)

    assert one_pending_alarm(ntfy)
    assert ntfy.delivered == []


def test_only_the_first_failure_in_a_row_is_journalled(armed, ntfy, journal):
    ntfy.mode = "down"
    armed.run(60 * MINUTE)
    ntfy.mode = "ok"
    armed.run(30 * MINUTE)
    ntfy.mode = "429"
    armed.run(40 * MINUTE)

    assert [line.split(":")[1].strip() for line in journal] == [
        "armed.",
        "a report failed",
        "a report failed",
    ]


def test_three_foreign_answers_count_only_in_a_row(armed, ntfy, monkeypatch):
    answers = ["page", "page", "429", "page", "page", "ok"]
    real = ntfy.post

    def post(*args, **kwargs):
        ntfy.mode = answers.pop(0) if answers else "ok"
        return real(*args, **kwargs)

    monkeypatch.setattr(alert, "post", post)

    armed.run(60 * MINUTE)

    assert answers == []
    assert armed.record().armed
    assert not armed.record().unsuitable


# -------------------------------------------------------------------------- dying and losing
def steady(world: World) -> None:
    """A run that is due: the next tick reports."""
    world.run(60 * MINUTE)
    world.run(5 * MINUTE)


def detecting(world: World) -> None:
    """The next run is the first after a silence: it finds that the alarm went out."""
    world.run(60 * MINUTE)
    world.run(90 * MINUTE, on=False)


def replacing(world: World) -> None:
    """The next run is the one that arms the new ID and says "reports again"."""
    detecting(world)
    world.tick()


def retrying(world: World) -> None:
    """The next run tries "reports again" alone, after a first try that failed."""
    detecting(world)
    world.tick()
    world.ntfy.faults.lose_at = world.ntfy.faults.posts + 1
    world.tick()
    world.ntfy.faults.lose_at = None
    assert world.record().old_id
    world.run(5 * MINUTE)


SITUATIONS = [steady, detecting, replacing, retrying]


def fresh_world(ctx, ntfy, situation) -> World:
    ctx.paths.silence_record.unlink(missing_ok=True)
    ctx.sleep = time.sleep  # ``World`` wraps it anew
    ntfy.__init__()
    world = World(ctx, ntfy)
    situation(world)
    ntfy.faults = Faults()
    return world


def events_of_one_run(ctx, ntfy, situation) -> list[str]:
    world = fresh_world(ctx, ntfy, situation)
    world.tick()
    assert ntfy.faults.events, "the situation's run does something"
    return ntfy.faults.events


def alarm_after_a_silence(world: World, ntfy: Ntfy) -> int:
    """A silence of 90 minutes right now, the server off: how many alarms tell of it, and that
    no alarm follows while the server reports again. An alarm tells of it when it is due after
    the server's last report: a server that died before it reported again was silent all the
    time since, and the alarm that went out then is this silence's."""
    reported = ntfy.requests[-1].time
    world.run(90 * MINUTE, on=False)
    delivered = len(ntfy.kinds(ALARM, since=reported + 1))
    end = ntfy.now + 1
    world.run(6 * 60 * MINUTE)
    assert ntfy.kinds(ALARM, since=end) == [], "no alarm without a silence"
    assert len(ntfy.pending) == 1
    return delivered


@pytest.mark.parametrize("situation", SITUATIONS)
def test_whenever_the_process_dies_the_next_silence_is_told(world, ctx, ntfy, situation):
    events = events_of_one_run(ctx, ntfy, situation)

    for index, name in enumerate(events):
        here = fresh_world(ctx, ntfy, situation)
        ntfy.faults.die_at = index
        here.tick()
        assert len(ntfy.faults.events) == index + 1, "it died there"
        ntfy.faults = Faults()

        told = alarm_after_a_silence(here, ntfy)

        assert 1 <= told <= 2, f"died at {index}, {name}"
        assert len(ntfy.kinds(OVER)) <= 4, f"died at {index}, {name}"


@pytest.mark.parametrize("situation", SITUATIONS)
def test_whenever_an_answer_is_lost_the_next_silence_is_told(world, ctx, ntfy, situation):
    fresh_world(ctx, ntfy, situation).tick()
    posts = ntfy.faults.posts
    assert posts

    for number in range(posts):
        here = fresh_world(ctx, ntfy, situation)
        ntfy.faults.lose_at = number
        here.tick()
        ntfy.faults = Faults()

        told = alarm_after_a_silence(here, ntfy)

        assert 1 <= told <= 2, f"answer {number} lost"


@pytest.mark.parametrize("situation", SITUATIONS)
def test_dying_without_a_silence_after_it_gives_no_alarm(world, ctx, ntfy, situation):
    for index in range(len(events_of_one_run(ctx, ntfy, situation))):
        here = fresh_world(ctx, ntfy, situation)
        before = len(ntfy.kinds(ALARM))
        overs = len(ntfy.kinds(OVER))
        ntfy.faults.die_at = index
        here.tick()
        ntfy.faults = Faults()
        here.run(6 * 60 * MINUTE)

        assert len(ntfy.kinds(ALARM)) == before
        assert len(ntfy.kinds(OVER)) - overs <= 2, "at worst reports again twice"


def test_until_the_first_report_after_a_probe_the_probe_s_text_comes_instead(world, ctx, ntfy):
    """The named exception: nothing but the probe is pending yet."""
    world.tick()  # the probe is accepted
    ntfy.faults = Faults(die_at=2)  # the next run dies before it sends the alarm
    world.tick()
    assert [r.kind for r in ntfy.requests] == [PROBE]

    world.run(90 * MINUTE, on=False)

    assert [m.kind for m in ntfy.delivered] == [PROBE]


def test_a_second_silence_before_the_new_id_is_accepted_repeats_the_old_alarm(armed, ntfy):
    armed.run(90 * MINUTE, on=False)
    armed.tick()  # finds the silence; nothing is pending under the new ID yet
    old = armed.record().old_id

    armed.run(120 * MINUTE, on=False)
    armed.run(60 * MINUTE)

    assert [m.sequence for m in ntfy.kinds(ALARM)] == [old, old]
    (over,) = ntfy.kinds(OVER)
    assert "after about 2 h" in over.text, "the last silence, not a sum"


def test_a_second_silence_after_the_new_id_is_accepted_gives_its_own_alarm(armed, ntfy):
    armed.run(90 * MINUTE, on=False)
    armed.run(10 * MINUTE)
    armed.run(100 * MINUTE, on=False)
    armed.run(60 * MINUTE)

    first, second = ntfy.kinds(ALARM)
    assert first.sequence != second.sequence, "a second alarm under its own ID makes a sound"
    _, two = ntfy.kinds(OVER)
    assert "after about 1 h 4" in two.text or "after about 1 h 5" in two.text


def test_a_second_silence_while_reports_again_still_waits_drops_the_older_one(armed, ntfy):
    armed.run(90 * MINUTE, on=False)
    armed.tick()
    ntfy.faults.lose_at = ntfy.faults.posts + 1  # "reports again" is never confirmed
    armed.tick()
    first = armed.record().old_id
    ntfy.faults.lose_at = None

    armed.run(100 * MINUTE, on=False)
    armed.tick()

    assert armed.record().old_id != first
    armed.run(60 * MINUTE)
    assert armed.record().old_id == ""
    assert one_pending_alarm(ntfy)


# ------------------------------------------------------------------------- receivers not ntfy
def probes_after(ntfy: Ntfy, start: float) -> list[Request]:
    return [r for r in ntfy.requests if r.time > start and r.kind == PROBE]


@pytest.mark.parametrize("mode", ["page", "json", "old"])
def test_a_new_receiver_that_is_not_ntfy_gets_one_message(world, ntfy, alerts, mode):
    world.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"
    ntfy.mode = mode
    world.tick()

    assert len(ntfy.requests) == 1
    assert world.record().unsuitable
    assert [title.split(": ", 1)[1] for title, _ in alerts] == ["the silence alarm is off"]
    assert "does not answer as ntfy does" in alerts[0][1]
    assert "NOT ARMED: this receiver does not answer as ntfy does" in silence.describe(world.ctx)


def test_an_armed_receiver_gets_three_then_one_after_an_hour_and_one_a_day(armed, ntfy, alerts):
    armed.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"
    ids = {r.sequence for r in ntfy.requests}
    before = len(ntfy.requests)
    ntfy.mode = "old"
    armed.run(20 * MINUTE)

    reports = ntfy.requests[before:]
    assert [r.kind for r in reports] == [ALARM] * 3
    assert armed.record().unsuitable
    unsuitable_since = reports[-1].time

    armed.run(3 * 24 * 60 * MINUTE)

    probes = probes_after(ntfy, unsuitable_since)
    times = [r.time - unsuitable_since for r in probes]
    assert times == [60 * MINUTE, 25 * 60 * MINUTE, 49 * 60 * MINUTE]
    assert len({r.sequence for r in probes} | ids) == 1 + len(probes), "each under a new ID"
    assert len(alerts) == 1
    assert len(ntfy.requests) == before + 3 + len(probes)


def test_a_suitable_receiver_again_is_armed_by_the_next_probe_and_says_nothing(armed, ntfy):
    ntfy.mode = "page"
    armed.run(20 * MINUTE)
    ntfy.mode = "ok"
    delivered = len(ntfy.delivered)

    armed.run(90 * MINUTE)

    assert (armed.record().armed, armed.record().unsuitable) == (True, False)
    assert [m.kind for m in ntfy.pending].count(ALARM) == 1
    assert [m.kind for m in ntfy.delivered[delivered:]] == [ALARM], "the old one comes once"
    assert (ntfy.kinds(OVER), armed.record().old_id) == ([], "")


def test_a_page_that_comes_and_goes_gets_one_early_probe_in_24_hours(armed, ntfy, alerts):
    armed.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"
    early = []
    for _ in range(6):  # about two and a half hours each
        ntfy.mode = "page"
        start = ntfy.now
        armed.run(30 * MINUTE)
        ntfy.mode = "ok"
        armed.run(120 * MINUTE)
        early += probes_after(ntfy, start + 30 * MINUTE)

    assert len(early) == 1
    assert len(alerts) <= 2


@pytest.mark.parametrize("mode", ["down", "429"])
def test_a_probe_that_fails_is_tried_again_at_once_not_after_a_day(armed, ntfy, mode):
    ntfy.mode = "page"
    armed.run(20 * MINUTE)
    ntfy.mode = mode
    armed.run(60 * MINUTE)
    ntfy.mode = "ok"

    armed.run(15 * MINUTE)

    assert not armed.record().unsuitable


def test_an_alert_that_could_not_be_sent_is_tried_again(world, ntfy, monkeypatch):
    world.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"
    outcomes = [False, True]
    sent = []

    def send(ctx, title, body):
        sent.append(title)
        return alert.Sent(outcomes.pop(0))

    monkeypatch.setattr(alert, "send", send)
    ntfy.mode = "page"

    world.run(30 * MINUTE)

    assert len(sent) == 2
    assert world.record().alerted


def test_another_address_starts_with_the_probe_at_once(armed, ntfy):
    old = armed.record().id
    armed.ctx.env["CAVE_SILENCE_URL"] = f"https://other.example.invalid/{TOPIC}"
    before = len(ntfy.requests)

    armed.tick()

    assert [r.kind for r in ntfy.requests[before:]] == [PROBE]
    assert armed.record().id != old
    assert not armed.record().armed


# ------------------------------------------------------------------------------------- the file
def test_the_file_is_private_and_holds_no_address(armed):
    path = armed.ctx.paths.silence_record

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = path.read_text()
    for secret in (TOPIC, TOKEN, "ntfy.example"):
        assert secret not in text


def test_a_run_as_root_leaves_the_file_to_the_service_user(world, monkeypatch):
    owner = (world.ctx.paths.silence_record.parent.stat().st_uid, os.getgid())
    changed = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "lchown", lambda path, uid, gid: changed.append((path, uid)))

    world.tick()

    assert set(changed) == {(world.ctx.paths.silence_record, owner[0])}
    assert stat.S_IMODE(world.ctx.paths.silence_record.stat().st_mode) == 0o600


def test_a_file_that_cannot_be_read_is_neither_replaced_nor_followed_by_a_probe(world, ntfy):
    path = world.ctx.paths.silence_record
    path.mkdir()  # there, and nothing that can be read as a file

    world.run(30 * MINUTE)

    assert ntfy.requests == []
    assert path.is_dir()
    assert "its record cannot be read" in world.ctx.err.getvalue()
    assert "cannot be read" in silence.describe(world.ctx)


@pytest.mark.parametrize(
    "content",
    [
        b"{ not json",
        b"[]",
        b"{}",
        b'{"id": "x y"}',
        b"",
        b"[" * 100000,
    ],
)
def test_a_damaged_file_counts_as_none_and_is_probed_anew(armed, ntfy, content):
    armed.ctx.paths.silence_record.write_bytes(content)
    before = len(ntfy.requests)

    armed.run(10 * MINUTE)

    assert [r.kind for r in ntfy.requests[before:]] == [PROBE, ALARM]
    armed.run(120 * MINUTE)
    assert [m.kind for m in ntfy.delivered] == [ALARM], "once, from the lost ID"


def test_a_number_too_large_to_be_a_time_makes_the_file_count_as_none(armed):
    path = armed.ctx.paths.silence_record
    data = json.loads(path.read_text())
    data["due"] = 10**400
    path.write_text(json.dumps(data))

    assert silence.load(armed.ctx.paths) is None


@pytest.mark.parametrize("name", ["due", "covered", "armed", "tries", "error", "old_id"])
def test_a_field_of_the_wrong_kind_makes_the_file_count_as_none(armed, name):
    path = armed.ctx.paths.silence_record
    data = json.loads(path.read_text())
    data[name] = [1]
    path.write_text(json.dumps(data))

    assert silence.load(armed.ctx.paths) is None


def test_a_long_reason_does_not_make_the_file_count_as_damaged(armed, monkeypatch):
    monkeypatch.setattr(alert, "post", lambda *a, **k: alert.Posted(error="x\n" * 500))

    armed.run(30 * MINUTE)

    assert silence.load(armed.ctx.paths).tries > 0


def full_disk(monkeypatch) -> None:
    def refuse(*args, **kwargs):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(silence, "write_atomic", refuse)


def test_with_a_full_disk_the_reports_go_on_at_each_quarter(armed, ntfy, monkeypatch):
    full_disk(monkeypatch)
    before = len(ntfy.requests)

    armed.run(24 * 60 * MINUTE)

    assert 94 <= len(ntfy.requests) - before <= 98
    assert ntfy.delivered == []
    assert one_pending_alarm(ntfy)


def test_with_a_full_disk_a_silence_brings_the_alarm_and_no_repeated_message(
    armed, ntfy, monkeypatch
):
    full_disk(monkeypatch)
    armed.run(120 * MINUTE, on=False)
    armed.run(6 * 60 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM]


def test_reports_again_comes_once_the_disk_has_room(armed, ntfy, monkeypatch):
    with monkeypatch.context() as full:
        full_disk(full)
        armed.run(120 * MINUTE, on=False)
        armed.run(60 * MINUTE)

    armed.run(60 * MINUTE)

    assert [m.kind for m in ntfy.delivered] == [ALARM, OVER]
    assert "could not keep its record" in ntfy.delivered[1].text


def test_a_disk_that_fills_between_the_silence_and_reports_again_repeats_nothing(
    armed, ntfy, monkeypatch
):
    armed.run(90 * MINUTE, on=False)
    armed.tick()
    full_disk(monkeypatch)

    armed.run(24 * 60 * MINUTE)

    assert ntfy.kinds(OVER) == []
    # The old ID's alarm, pending again since the run that found the silence, comes once more.
    assert len(ntfy.kinds(ALARM)) == 2


def test_with_a_full_disk_and_no_stored_id_nothing_is_sent(world, ntfy, monkeypatch):
    full_disk(monkeypatch)

    world.run(60 * MINUTE)

    assert ntfy.requests == []
    assert "cannot be written" in world.ctx.err.getvalue()


def test_with_a_full_disk_an_unproven_or_unsuitable_receiver_gets_nothing(world, ntfy, monkeypatch):
    ntfy.mode = "down"
    world.tick()  # the probe's ID is stored, the probe never taken
    ntfy.mode = "ok"
    with monkeypatch.context() as full:
        full_disk(full)
        world.run(60 * MINUTE)
    assert ntfy.requests == []

    ntfy.mode = "ok"
    world.run(30 * MINUTE)
    ntfy.mode = "old"
    world.run(30 * MINUTE)
    assert world.record().unsuitable
    sent = len(ntfy.requests)
    full_disk(monkeypatch)
    world.run(24 * 60 * MINUTE)
    assert len(ntfy.requests) == sent


# ------------------------------------------------------------------------------- switched off
@pytest.mark.parametrize("value", [None, "", "  "])
def test_without_the_variable_no_request_and_no_file(world, ntfy, value):
    del world.ctx.env["CAVE_SILENCE_URL"]
    if value is not None:
        world.ctx.env["CAVE_SILENCE_URL"] = value

    world.run(60 * MINUTE)

    assert ntfy.requests == []
    assert not world.ctx.paths.silence_record.exists()
    assert world.ctx.out.getvalue() == world.ctx.err.getvalue() == ""
    assert silence.describe(world.ctx) is None


def test_emptied_the_variable_ends_the_requests_and_removes_the_file(armed, ntfy):
    armed.ctx.env["CAVE_SILENCE_URL"] = ""
    before = len(ntfy.requests)

    armed.run(30 * MINUTE)

    assert len(ntfy.requests) == before
    assert not armed.ctx.paths.silence_record.exists()


# ------------------------------------------------------------------------------------- status
def test_status_says_armed_and_since_when(armed):
    assert silence.describe(armed.ctx) in (
        "armed; last report 0 min ago",
        "armed; last report 5 min ago",
        "armed; last report 10 min ago",
    )


def test_status_says_how_many_tries_failed_and_why(armed, ntfy):
    ntfy.mode = "429"
    armed.run(40 * MINUTE)

    said = silence.describe(armed.ctx)

    assert said.startswith("armed; last report 4")
    assert "tries failed since (the receiver answered 429)" in said


def test_status_says_not_armed_once_the_alarm_has_gone_out(armed, ntfy):
    ntfy.mode = "down"
    armed.run(90 * MINUTE)

    assert "NOT ARMED: no report recorded for 1 h" in silence.describe(armed.ctx)


def test_status_says_not_armed_while_nothing_has_worked(world, ntfy):
    assert silence.describe(world.ctx) == "NOT ARMED: no report has worked yet"
    ntfy.mode = "down"
    world.tick()
    assert "NOT ARMED: no report has worked yet (the receiver could not" in silence.describe(
        world.ctx
    )
    ntfy.mode = "ok"
    world.tick()
    assert "the next report arms it" in silence.describe(world.ctx)


def test_status_says_that_a_changed_address_is_not_armed_yet(armed):
    armed.ctx.env["CAVE_SILENCE_URL"] = f"https://other.example.invalid/{TOPIC}"

    assert "the address changed" in silence.describe(armed.ctx)


def test_status_says_that_a_receiver_in_the_home_falls_silent_with_it(world, monkeypatch, ntfy):
    real = ntfy.post
    monkeypatch.setattr(
        alert, "post", lambda *a, **k: alert.Posted(**{**vars(real(*a, **k)), "private": True})
    )
    world.run(30 * MINUTE)

    assert "private address: in this home it falls silent with it" in silence.describe(world.ctx)


def test_status_says_when_the_record_cannot_be_written(world, monkeypatch):
    monkeypatch.setattr(os, "access", lambda *a, **k: False)

    assert "cannot be written" in silence.describe(world.ctx)


# --------------------------------------------------------------------------------------- the test
def test_the_test_replaces_a_message_and_says_what_has_to_arrive(world, ntfy, clock):
    assert silence.test(world.ctx) == 0

    first, second = ntfy.requests
    assert first.sequence == second.sequence
    assert (first.headers["Delay"], second.headers["Delay"]) == ("3m", "1m")
    assert "Priority" not in first.headers
    assert first.text.startswith("TEST, part 1: this must not arrive.")
    assert second.text.startswith("TEST passed, if this is the only test message")
    assert clock.sleeps == [15]
    assert [m.text for m in ntfy.pending] == [second.text]
    assert "exactly one message" in world.ctx.out.getvalue()
    assert world.ctx.err.getvalue() == ""
    assert not world.ctx.paths.silence_record.exists()


def test_the_test_leaves_the_record_alone(armed):
    before = armed.ctx.paths.silence_record.read_bytes()
    armed.ctx.paths.silence_record.write_bytes(b"not even json")

    assert silence.test(armed.ctx) == 0

    assert armed.ctx.paths.silence_record.read_bytes() == b"not even json" != before


@pytest.mark.parametrize("mode", ["down", "429", "page", "json", "old"])
def test_the_test_fails_for_a_receiver_that_does_not_answer_as_ntfy_does(world, ntfy, mode):
    ntfy.mode = mode

    assert silence.test(world.ctx) == 1
    assert len(ntfy.requests) <= 1
    assert "TEST failed at part 1" in world.ctx.err.getvalue()


def test_the_test_fails_at_the_second_part_too(world, ntfy):
    ntfy.faults.lose_at = 1

    assert silence.test(world.ctx) == 1
    assert "TEST failed at part 2" in world.ctx.err.getvalue()


def test_the_test_fails_without_the_variable(world, ntfy):
    del world.ctx.env["CAVE_SILENCE_URL"]

    assert silence.test(world.ctx) == 1
    assert "CAVE_SILENCE_URL is not set" in world.ctx.err.getvalue()
    assert ntfy.requests == []


def test_the_test_warns_of_plain_http_and_of_a_receiver_at_home(world, monkeypatch, ntfy):
    real = ntfy.post
    monkeypatch.setattr(
        alert, "post", lambda *a, **k: alert.Posted(**{**vars(real(*a, **k)), "private": True})
    )
    world.ctx.env["CAVE_SILENCE_URL"] = f"http://ntfy.example.invalid/{TOPIC}"

    assert silence.test(world.ctx) == 0

    assert "http, not https" in world.ctx.err.getvalue()
    assert "private address" in world.ctx.err.getvalue()


# ------------------------------------------------------------------------------------ secrecy
def said_and_stored(ctx, journal) -> str:
    path = ctx.paths.silence_record
    stored = path.read_text() if path.is_file() else ""
    return "\n".join(
        [ctx.out.getvalue(), ctx.err.getvalue(), *journal, stored, silence.describe(ctx) or ""]
    )


@pytest.mark.parametrize(
    "url",
    [
        f"ftp://ntfy.example.invalid/{TOPIC}?auth={TOKEN}",
        f"https://:{TOKEN}@[::1/{TOPIC}",
        f"https://:{TOKEN}@ntfy.example.invalid:port/{TOPIC}",
        f"{TOPIC} {TOKEN}",
        f"https://:{TOKEN}@ntfy.example.invalid/{TOPIC}\n\tx",
        f"https://:{TOKEN}@xn--{'a' * 80}.invalid/{TOPIC}",
    ],
)
def test_a_malformed_address_appears_nowhere(world, journal, monkeypatch, url):
    # The real ``post``: it must not reach the network, and no name of these resolves.
    monkeypatch.undo()
    monkeypatch.setattr(alert.socket, "getaddrinfo", no_such_name)
    world.ctx.env["CAVE_SILENCE_URL"] = url

    silence.run(world.ctx)
    silence.test(world.ctx)

    printed = said_and_stored(world.ctx, journal)
    assert "Silence alarm" in printed
    assert TOPIC not in printed
    assert TOKEN not in printed


def no_such_name(*args, **kwargs):
    raise OSError(-2, "Name or service not known")


@pytest.mark.parametrize(
    "error",
    [
        ValueError(f"bad url {URL}"),
        OSError(1, "Operation not permitted", URL),
        RuntimeError(URL),
        UnicodeError(URL),
    ],
)
def test_an_exception_that_quotes_the_address_appears_nowhere(world, journal, monkeypatch, error):
    monkeypatch.undo()

    def explode(*args, **kwargs):
        raise error

    monkeypatch.setattr(alert, "_exchange", explode)

    silence.run(world.ctx)
    silence.test(world.ctx)

    printed = said_and_stored(world.ctx, journal)
    assert type(error).__name__ in printed or "not a usable" in printed
    assert TOPIC not in printed
    assert TOKEN not in printed


def test_nothing_of_an_answer_is_printed_or_stored(world, journal, monkeypatch):
    def post(*args, **kwargs):
        return alert.Posted(200, b'{"sequence_id": "poison", "time": "poison"}', sent=True)

    monkeypatch.setattr(alert, "post", post)

    world.run(30 * MINUTE)

    assert "poison" not in said_and_stored(world.ctx, journal)


@pytest.mark.parametrize(
    "answer",
    [
        {"time": 5},
        {"sequence_id": "SEQ"},
        {"sequence_id": "SEQ", "time": "5"},
        {"sequence_id": "SEQ", "time": True},
        {"sequence_id": "SEQ", "time": -1},
        {"sequence_id": "SEQ", "time": 1e12},
        {"sequence_id": "other", "time": 5},
    ],
)
def test_only_our_id_with_a_time_counts_as_taken(answer):
    body = json.dumps(answer).replace("SEQ", "mine").encode()

    assert silence._answer(alert.Posted(200, body), "mine") is None
    good = alert.Posted(200, b'{"sequence_id": "mine", "time": 5}')
    assert silence._answer(good, "mine") == 5.0


# ------------------------------------------------------------------------------- in the watch
@pytest.fixture
def initialised(world):
    world.ctx.paths.env_file.write_text("")
    return world


def test_the_watch_reports_while_a_command_holds_the_lock(initialised, ntfy, run_cave):
    initialised.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"

    with initialised.ctx.lock("update"):
        for _ in range(36):  # three hours
            ntfy.advance(ntfy.now + RUN)
            result = run_cave("watch")
            assert result.code == 0, result.err
            assert "is at work" in result.out

    assert len(ntfy.requests) >= 12
    assert ntfy.delivered == []


def test_the_watch_reports_after_cave_down(initialised, ntfy, run_cave, fake_runner):
    initialised.ctx.env["CAVE_ALERT_URL"] = ""
    fake_runner.on(["docker", "compose", "down"])
    assert run_cave("down").code == 0

    for _ in range(12):
        ntfy.advance(ntfy.now + RUN)
        assert run_cave("watch").code == 0

    assert len(ntfy.requests) >= 4
    assert ntfy.delivered == []


def test_the_watch_reports_without_the_alert_url_and_says_so(initialised, ntfy, run_cave):
    result = run_cave("watch")

    assert result.code == 0
    assert result.out == (
        "Silence alarm: reported.\nCAVE_ALERT_URL is not set: only the silence alarm reports; "
        "nothing else is watched.\n"
    )
    assert len(ntfy.requests) == 1


def test_the_watch_without_either_variable_says_what_it_always_did(initialised, ntfy, run_cave):
    del initialised.ctx.env["CAVE_SILENCE_URL"]

    result = run_cave("watch")

    assert (result.code, result.out, result.err) == (
        0,
        "CAVE_ALERT_URL is not set: nothing is watched, and nothing leaves the server.\n",
        "",
    )
    assert ntfy.requests == []
    assert not initialised.ctx.paths.silence_record.exists()


@pytest.mark.parametrize("command_error", [RuntimeError(URL), ValueError(URL), KeyError(URL)])
def test_whatever_goes_wrong_in_the_alarm_the_watch_goes_on(
    initialised, run_cave, monkeypatch, journal, command_error
):
    def explode(ctx):
        raise command_error

    monkeypatch.setattr(silence, "run", explode)

    result = run_cave("watch")

    assert result.code == 0
    assert "CAVE_ALERT_URL is not set" in result.out
    assert f"Silence alarm: unexpected {type(command_error).__name__}." in result.err
    assert TOKEN not in result.out + result.err + "\n".join(journal)


def test_the_watch_with_the_test_option_does_nothing_else(initialised, ntfy, run_cave):
    initialised.ctx.env["CAVE_ALERT_URL"] = "http://ntfy.invalid/alerts"

    result = run_cave("watch", "--silence-test")

    assert result.code == 0, result.err
    assert [r.kind for r in ntfy.requests] == ["silence alarm test"] * 2
    assert not initialised.ctx.paths.silence_record.exists()
    assert not initialised.ctx.paths.watch_record.exists()


@pytest.mark.parametrize(
    ("situation", "sends"),
    [(steady, [ALARM]), (detecting, [ALARM]), (replacing, [ALARM, OVER]), (retrying, [OVER])],
)
def test_the_situations_in_which_it_dies_are_what_they_say(world, ctx, ntfy, situation, sends):
    here = fresh_world(ctx, ntfy, situation)
    before = len(ntfy.requests)
    here.tick()

    assert [r.kind for r in ntfy.requests[before:]] == sends
