"""Many made-up weeks of warnings that are issued, cancelled, extended and changed, with
restarts, stops between sending and storing and a server clock that jumps (rules U4 and U6). The
weeks are seeded, so a failure repeats."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from random import Random
from zoneinfo import ZoneInfo

from custom_components.cave_dwd.events import Event, Message, pending, step, tag_of
from custom_components.cave_dwd.reader import Warn

ZONE = ZoneInfo("Europe/Berlin")
FIRST = datetime(2030, 7, 1, tzinfo=ZONE)
KINDS = ("storm", "rain")
# A step and a good read every quarter of an hour.
QUARTER = timedelta(minutes=15)
QUARTERS = 10 * 96


def change(rng: Random, world: list[Warn], now: datetime) -> list[Warn]:
    """What the service says after one more change."""
    world = [w for w in world if w.end > now]
    what = rng.randrange(6)
    if what <= 1 or not world:
        start = now + QUARTER * rng.randrange(-8, 80)
        end = max(start, now) + QUARTER * rng.randrange(1, 48)
        new = Warn(rng.choice(KINDS), rng.choice((2, 3, 3, 4)), rng.random() < 0.15, start, end)
        return [*world, new]
    index = rng.randrange(len(world))
    old = world[index]
    if what == 2:  # taken back
        del world[index]
    elif what == 3:  # longer
        world[index] = replace(old, end=old.end + QUARTER * rng.randrange(1, 24))
    elif what == 4:  # shorter, or earlier
        world[index] = replace(
            old,
            start=old.start - QUARTER * rng.randrange(0, 8),
            end=max(old.start + QUARTER, old.end - QUARTER * rng.randrange(0, 12)),
        )
    else:  # another level
        world[index] = replace(old, level=rng.choice((2, 3, 4)), advance=False)
    return world


def week(seed: int) -> int:
    """One run; returns the most messages of one kind on one day."""
    rng = Random(seed)
    world: list[Warn] = []
    events: tuple[Event, ...] = ()
    phone: dict[str, Message] = {}
    offset = timedelta()
    per_day: Counter[tuple[str, object]] = Counter()
    for number in range(QUARTERS):
        now = FIRST + QUARTER * number + offset
        if rng.random() < 0.08:
            world = change(rng, world, now)
        if rng.random() < 0.002:
            offset = timedelta(hours=rng.choice((-1, 0, 1)))
            now = FIRST + QUARTER * number + offset
        restart = rng.random() < 0.01
        if restart:  # nothing is judged before a good read
            events = tuple(Event.from_data(e.to_data()) for e in events)
            found = step(None, events, now, ZONE, good_read=False)
        else:
            found = step(world, events, now, ZONE, good_read=True)
        for tag in found.clear:
            phone.pop(tag, None)
        for message in found.send:
            phone[message.tag] = message
            per_day[message.kind, now.date()] += 1
        crashed = any(m.severe for m in found.send) and rng.random() < 0.1
        events = pending(found.events, found.send) if crashed else found.events

        shown = [tag_of(e.kind, e.slot) for e in events if e.shown]
        assert len(shown) == len(set(shown)), (seed, number, "an id twice", shown)
        assert set(phone) <= set(shown), (seed, number, "left behind", set(phone) - set(shown))
        if restart or crashed:
            continue
        for w in world:
            if w.advance or w.level < 3 or not (w.start - timedelta(hours=1) <= now < w.end):
                continue
            # In force, or an hour away at most: a severe message names that moment.
            moment = max(now, w.start)
            said = [
                m
                for m in phone.values()
                if m.kind == w.kind and m.severe and m.severe_from is not None
            ]
            assert any(m.severe_from <= moment <= m.end for m in said), (seed, number, w, phone)
            # And it does not put the warning's own level later than that.
            assert any(
                (m.from_level or m.start) <= moment <= m.end
                for m in said
                if m.level is not None and m.level <= w.level
            ) or any(m.level is not None and m.level > w.level for m in said), (
                seed,
                number,
                w,
                phone,
            )
    return max(per_day.values(), default=0)


def test_no_severe_warning_is_hidden_and_the_messages_stay_bounded() -> None:
    # What these made-up weeks reach. No bound of the rules: the ceiling is one per event and
    # answer.
    most = max(week(seed) for seed in range(80))
    assert most <= 30, most
