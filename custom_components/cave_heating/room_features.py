"""The features that act in each room's evaluation and implement :class:`features.Feature`
(work package 57).

Each holds what ``runtime.py`` once held for it. ``runtime.py`` lists them in
``HeatingRuntime._features``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .driver import Status
from .features import Feature
from .logic import Decision, HomeMode, Override, RoomMode
from .preheat import Basis, Observation, Preheat, RoomSetup, Situation
from .values import moment

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime
    from .schema import HeatingConfig

# How often the pre-heat's running day is stored at the latest (concept section 5.9, P11); what
# it has to keep at once is stored at the next evaluation. Its timer also evaluates, and so reads,
# every room at least this often in a quiet home: ``preheat.GAP_MAX`` relies on it, and counts no
# longer gap between two readings of a room (P11).
PREHEAT_CHECKPOINT: Final = timedelta(hours=1)
# Thermostat states in which a warm-up is no sample (concept section 5.9, P5, ``thermostat``).
_PREHEAT_SPOILING: Final = frozenset(
    {Status.UNRESPONSIVE, Status.BLOCKED, Status.HELD, Status.UNAVAILABLE, Status.MISSING}
)

_LOGGER = logging.getLogger(__package__)


def _basis(room: RoomRuntime) -> Basis | None:
    """The basis of the temperature the room shows (P4)."""
    if room.temperature is None:
        return None
    return Basis.ROOM_SENSOR if room.sensor_fresh else Basis.THERMOSTATS


class PreheatFeature(Feature[Preheat]):
    """The learning pre-heat (concept section 5.9), kept across a reload (P11).

    As the insights, what the state file holds of it is taken at checkpoints (P11), and kept as
    stored until a valid file says whether pre-heat is wanted (P10).
    """

    name = "the pre-heat"
    key = "preheat"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.saved: Mapping[str, Any] | None = self.kept
        self.checkpoint: datetime | None = None
        self.mark: tuple[Any, ...] | None = None
        self.day: date | None = None

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        """Without ``preheat`` nothing of it exists and what was stored is forgotten (P10). A
        room takes part unless it has ``preheat: false`` or no ``schedule`` entity; one whose
        temperature sensor or thermostats changed starts learning anew. The first time, what was
        stored before a restart is continued."""
        if config.preheat is None:
            self.instance = None
            self.saved = None
            self.kept = None
            self.checkpoint = None
            self.mark = None
            return
        setups = {
            room.id: RoomSetup(
                name=room.name,
                basis=Basis.ROOM_SENSOR if room.temperature_sensor else Basis.THERMOSTATS,
                acts=bool(room.temperature_sensor) or room.preheat is True,
                identity=(room.temperature_sensor or "", *sorted(trv.entity for trv in room.trvs)),
            )
            for room in config.rooms
            if room.takes_part
        }
        zone = dt_util.get_default_time_zone()
        check = config.timing.preheat_check
        if self.instance is None:
            wanted, stored = config.preheat, self.kept
            self.kept = None

            def new() -> Preheat:
                preheat = Preheat(wanted, zone, check)
                preheat.configure(wanted, setups)
                return preheat

            # A part that cannot be read: the heating starts, and the rooms learn again.
            self.instance = (
                new()
                if stored is None
                else self.host.restored_part(
                    self.name, new, lambda preheat: preheat.restore(stored, now)
                )
            )
        else:
            self.instance.zone = zone
            self.instance.configure(config.preheat, setups, check)
        self._take(now)

    def _take(self, now: datetime) -> None:
        """Take the pre-heat's state for the state file (P11). When that fails, the state file
        keeps what it had and the next try is at the next checkpoint."""
        if self.instance is None:
            return
        try:
            saved, mark = self.instance.to_dict(), self.instance.mark()
        except Exception:  # the heating goes on
            _LOGGER.exception("Taking the pre-heat's state for the state file failed")
        else:
            self.saved = saved
            self.mark = mark
        self.checkpoint = now

    def store(self) -> Any:
        return self.saved

    def stopping(self, now: datetime) -> None:
        """Home Assistant stops: the warm-ups that run are discarded as ``stopped`` (P11)."""
        if self.instance is None:
            return
        try:
            self.instance.stop(now)
        except Exception:  # what was recorded is still taken
            _LOGGER.exception("Stopping the pre-heat failed")
        self._take(now)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        preheat = self.instance
        if preheat is None or not self.host.started:
            return []
        moments = [preheat.next_deadline(now)]
        if self.checkpoint is not None:
            moments.append(self.checkpoint + PREHEAT_CHECKPOINT)
        return moments

    def before_rooms(self, now: datetime, away: bool) -> None:
        if self.instance is not None:
            self.instance.started = self.host.started

    def room_preheat(
        self, room: RoomRuntime, now: datetime, held_back: bool, schedule: State | None
    ) -> bool:
        """Whether pre-heat runs for the room now (P2, P3): the schedule's state and its
        ``next_event`` as they are now, never from the recorder. A failing pre-heat leaves the
        room on its plain schedule."""
        preheat = self.instance
        if preheat is None or room.config.id not in preheat.rooms:
            return False
        try:
            return preheat.plan(
                room.config.id,
                now,
                Situation(
                    schedule=schedule.state if schedule else None,
                    next_comfort=moment(schedule.attributes.get("next_event"))
                    if schedule
                    else None,
                    temperature=room.temperature,
                    basis=_basis(room),
                    comfort=room.state.comfort,
                    summer=self.host.home_mode is HomeMode.OFF,
                    away=held_back,
                    room_off=room.state.mode is RoomMode.OFF,
                    override=isinstance(room.state.hand, Override),
                ),
            )
        except Exception:  # the room runs its plain schedule
            _LOGGER.exception("The pre-heat of room %s failed", room.config.id)
            return False

    def room_decided(self, room: RoomRuntime, now: datetime, decision: Decision) -> None:
        """Feed what the room does after its decision to its warm-ups (P4, P5). Nothing is
        recorded before Home Assistant has finished starting."""
        preheat, host = self.instance, self.host
        if preheat is None or room.config.id not in preheat.rooms or not host.started:
            return
        sources = room.config.windows + room.config.window_detection
        window_open = room.windows.paused or any(
            (state := host.hass.states.get(entity_id)) is not None and state.state == "on"
            for entity_id in sources
        )
        statuses = [driver.status(now) for driver in room.drivers]
        schedule = host.hass.states.get(room.config.schedule) if room.config.schedule else None
        try:
            preheat.observe(
                room.config.id,
                now,
                Observation(
                    reason=decision.reason.value,
                    temperature=room.temperature,
                    basis=_basis(room),
                    comfort=room.state.comfort,
                    window_open=window_open,
                    thermostats_ok=not any(status in _PREHEAT_SPOILING for status in statuses),
                    confirmed=decision.heating
                    and all(
                        status is Status.OK and driver.matches()
                        for status, driver in zip(statuses, room.drivers, strict=True)
                    ),
                    home_mode=host.home_mode.value,
                    outdoor=host.outdoor,
                    schedule_on=schedule is not None and schedule.state == "on",
                ),
            )
        except Exception:  # the heating goes on
            _LOGGER.exception("Recording the pre-heat of room %s failed", room.config.id)

    def after_rooms(self, now: datetime, away: bool) -> None:
        try:
            self._step(now)
        except Exception:  # the pre-heat must not stop the heating
            _LOGGER.exception("The pre-heat failed")

    def _step(self, now: datetime) -> None:
        """Every day P8's check; what the pre-heat tells (P9); its checkpoints (P11)."""
        preheat = self.instance
        if preheat is None or not self.host.started:
            return
        today = now.astimezone(preheat.zone).date()
        if today != self.day:
            self.day = today
            preheat.day_check(now)
        for note in preheat.take_notifications():
            self.host.notify(note)
        checkpoint = self.checkpoint
        # A checkpoint after now is a clock stepped back: taken again now, so that the next one,
        # and with it the next reading of every room, is an hour from now, not an hour after a
        # time the clock reaches again only later (P11).
        if (
            checkpoint is None
            or now < checkpoint
            or now >= checkpoint + PREHEAT_CHECKPOINT
            or preheat.mark() != self.mark
        ):
            self._take(now)
