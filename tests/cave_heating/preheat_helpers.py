"""Warm-ups made to measure, and what the state file keeps of a room that has learnt them.

A room needs ``min_samples`` (8) warm-ups before the pre-heat acts (concept section 5.9, P7);
a test of what it then does starts from a state file that already holds them, as the owner's
home will after two weeks. The warm-ups are made with the pure module's own classes, so that the
state file has exactly the form ``preheat.py`` writes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any, Final

from custom_components.cave_heating.preheat import (
    REACH_BELOW,
    STEP,
    Basis,
    Preheat,
    PreheatConfig,
    Result,
    RoomSetup,
    Warmup,
)

COMFORT: Final = 21.0
DEAD: Final = 15.0  # dead_time's default, in minutes


def made(
    start: datetime,
    rate: float,
    *,
    basis: Basis = Basis.ROOM_SENSOR,
    t0: float = 17.5,
    comfort: float = COMFORT,
    comfort_start: datetime | None = None,
    dead: float = DEAD,
    preheat: bool = False,
    first_rise: float | None = None,
    result: str = Result.SAMPLE,
) -> Warmup:
    """A warm-up begun at ``start`` that rose ``rate`` minutes per kelvin after ``dead`` minutes,
    up to the comfort temperature less 0.2 K; its first rise ``first_rise`` minutes after the
    thermostats confirmed at its start (by default when its rise of 0.5 K came)."""
    warmup = Warmup(
        start=start,
        comfort_start=comfort_start if comfort_start is not None else start,
        t0=t0,
        comfort=comfort,
        basis=basis,
        preheat=preheat,
        came_home=False,
    )
    top = round((comfort - REACH_BELOW - t0) / STEP)
    for step in range(1, top + 1):
        warmup.steps[step] = (dead + rate * step * STEP) * 60
    warmup.confirmed = start
    rise = first_rise if first_rise is not None else dead + rate * 0.5
    warmup.first_rise = start + timedelta(minutes=rise)
    warmup.ended = start + timedelta(seconds=warmup.steps[top])
    warmup.reached = warmup.ended
    warmup.result = result
    warmup.tracking = False
    return warmup


@dataclass(frozen=True)
class Learnt:
    """A room that has learnt: its setup and its samples, and whether the owner was told that
    it is ready (P9)."""

    setup: RoomSetup
    rates: Sequence[float]
    t0: float = 17.5
    told: bool = True


def learnt_state(
    rooms: Mapping[str, Learnt],
    now: datetime,
    zone: tzinfo,
    *,
    switch: bool = True,
    config: PreheatConfig | None = None,
) -> dict[str, Any]:
    """What the state file's ``preheat`` holds for rooms that each learnt their ``rates``, one
    warm-up a day at the same time of day as ``now``, the last yesterday."""
    config = config or PreheatConfig()
    preheat = Preheat(config, zone)
    preheat.configure(config, {room_id: item.setup for room_id, item in rooms.items()})
    preheat.set_switch(switch)
    for room_id, item in rooms.items():
        room = preheat.rooms[room_id]
        count = len(item.rates)
        for index, rate in enumerate(item.rates):
            start = now - timedelta(days=count - index)
            warmup = made(start, rate, basis=item.setup.basis, t0=item.t0)
            room.samples.append(warmup)
            room.warmups.append(warmup)
            room.history.append(Result.SAMPLE)
        room.warmups = room.warmups[-14:]
        room.history = room.history[-12:]
        room.ready_told = item.told
    return preheat.to_dict()
