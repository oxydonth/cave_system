"""The features that act in each room's evaluation and implement :class:`features.Feature`
(work package 57).

Each holds what ``runtime.py`` once held for it. ``runtime.py`` lists them in
``HeatingRuntime._features``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .clock_step import ClockStep
from .const import PREHEAT, SENSOR_CORRECTION
from .correction import CLOSED_ABOVE, Correction, Hold
from .driver import Status
from .features import LEFT_OUT, DeclaredSwitch, DialTurn, Feature, named, named_each
from .logic import UNAVAILABLE_STATES, Decision, HomeMode, Override, Preset, Reason, RoomMode
from .preheat import Basis, Observation, Preheat, Result, RoomSetup, Situation
from .values import moment

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime
    from .schema import HeatingConfig, RoomConfig

# How often the pre-heat's running day is stored at the latest (concept section 5.9, P11); what
# it has to keep at once is stored at the next evaluation. Its timer also evaluates, and so reads,
# every room at least this often in a quiet home: ``preheat.GAP_MAX`` relies on it, and counts no
# longer gap between two readings of a room (P11).
PREHEAT_CHECKPOINT: Final = timedelta(hours=1)
# Thermostat states in which a warm-up is no sample (concept section 5.9, P5, ``thermostat``).
_PREHEAT_SPOILING: Final = frozenset(
    {Status.UNRESPONSIVE, Status.BLOCKED, Status.HELD, Status.UNAVAILABLE, Status.MISSING}
)

# What holds a room's correction while its decision row is one of these (section 5.13).
_CORRECTION_HOLDS: Final = {
    Reason.BOOST: Hold.BOOST,
    Reason.PREHEAT: Hold.PREHEAT,
}
# The rows that warm a room for people, and those with a lower target (section 5.13): an override
# and the radiators off are neither.
_WARMS: Final = frozenset({Reason.COMFORT, Reason.WARMUP, Reason.PREHEAT, Reason.BOOST})
_LOWER: Final = frozenset({Reason.ECO, Reason.AWAY, Reason.HOLIDAY, Reason.MOULD})
# The rows that set a room back because nobody is home (section 5.13).
_SETBACK: Final = frozenset({Reason.AWAY, Reason.HOLIDAY})


# What the download has of each room of the pre-heat. Not today's seconds of settled comfort per
# shortfall (P4), which count only while the room's reason is ``comfort``, so only while someone is
# home, or in a room with ``follows_away: false`` while it follows its schedule; nor when a window
# was last open (windows are opened by people), since when the room is in comfort, and when the
# warm-ups that count began.
_ROOM_SHOWN: Final = frozenset(
    {
        *("identity", "warmups", "samples", "history", "running", "shortfalls", "day"),
        *("own", "other", "late_list", "late", "since_late", "run", "held_for", "doubt"),
        *("ready_told", "doubt_told", "told_end", "usual"),
    }
)
# Of a room's no-heat times, its own and the other one: the times of day, which are the boiler's.
# Not the days on which they were seen or tried.
_NO_HEAT_SHOWN: Final = frozenset({"start", "end", "long_end"})
# Of a pre-heat that runs. Not when it began.
_RUN_SHOWN: Final = frozenset({"comfort_start", "probe", "on_time", "probed"})
# With ``days_off`` in the file (concept section 5.20, DO8) neither which comfort start a running
# pre-heat serves nor which one an override holds: beside the household's usual hours they tell a
# day off, on which somebody is at home by day.
_DAY_OFF_TOLD: Final = frozenset({"held_for", "comfort_start"})
# Of each warm-up recorded (P4). Not whether it began because someone came home, nor the comfort
# start it served, which it has none of then; nor its moments, and the outdoor sums, whose seconds
# are its length. Of ``reached`` only whether it was.
_WARMUP_SHOWN: Final = frozenset(
    {
        *("t0", "comfort", "basis", "preheat", "probe", "on_time", "after_no_heat", "steps"),
        *("unknown", "flags", "reached", "result", "tracking", "full"),
    }
)
# The causes of P5 that a warm-up's ``flags`` show: those of the devices, of Home Assistant and of
# the file. The list reads as if the others had never been set.
_FLAGS_SHOWN: Final = frozenset(
    {Result.THERMOSTAT, Result.TEMPERATURE, Result.STOPPED, Result.HEAT_HOURS}
)
# The results a warm-up's ``result`` shows: those of a warm-up that counts (a sample, an outlier
# of the model, or not reached). Any other, the cause a warm-up was discarded for, is left out,
# so that it never tells which cause it was; ``None``, a warm-up that still runs, stays.
_RESULTS_SHOWN: Final = frozenset({Result.SAMPLE, Result.OUTLIER, Result.NOT_REACHED})


def _warmup_shown(data: Any) -> Any:
    """A recorded warm-up as the download has it."""
    shown = named(data, _WARMUP_SHOWN)
    if not isinstance(shown, dict):
        return shown
    if isinstance(shown.get("flags"), list):
        shown["flags"] = [flag for flag in shown["flags"] if flag in _FLAGS_SHOWN]
    if "reached" in shown:
        shown["reached"] = shown["reached"] is not None
    if shown.get("result") is not None and shown["result"] not in _RESULTS_SHOWN:
        shown["result"] = LEFT_OUT
    return shown


def _room_shown(data: Any, hidden: frozenset[str]) -> Any:
    """A room of the pre-heat as the download has it, also without ``hidden``."""
    shown = named(data, _ROOM_SHOWN - hidden)
    if not isinstance(shown, dict):
        return shown
    for key, keys in (
        ("own", _NO_HEAT_SHOWN),
        ("other", _NO_HEAT_SHOWN),
        ("run", _RUN_SHOWN - hidden),
    ):
        if key in shown:
            shown[key] = named(shown[key], keys)
    for key in ("warmups", "samples"):
        if key in shown:
            warmups = shown[key]
            shown[key] = (
                [_warmup_shown(warmup) for warmup in warmups]
                if isinstance(warmups, list)
                else named(warmups, ())
            )
    if "running" in shown:
        shown["running"] = _warmup_shown(shown["running"])
    return shown


def _basis(room: RoomRuntime) -> Basis | None:
    """The basis of the temperature the room shows (P4)."""
    if room.temperature is None:
        return None
    return Basis.ROOM_SENSOR if room.sensor_fresh else Basis.THERMOSTATS


def _identity(room: RoomConfig) -> tuple[str, ...]:
    """The room's temperature sensor and thermostats: with others, what it learnt does not fit."""
    return (room.temperature_sensor or "", *sorted(trv.entity for trv in room.trvs))


def _full_target(room: RoomRuntime) -> bool:
    """Whether the room's thermostats are sent the full target now (section 5.13)."""
    return room.correction is not None and room.correction.full_target


class PreheatFeature(Feature[Preheat]):
    """The learning pre-heat (concept section 5.9), kept across a reload (P11).

    As the insights, what the state file holds of it is taken at checkpoints (P11), and kept as
    stored until a valid file says whether pre-heat is wanted (P10).
    """

    name = "the pre-heat"
    key = PREHEAT
    entities = (DeclaredSwitch(key=PREHEAT, wanted=lambda config: config.preheat is not None),)
    # Not on which day and when a warm-up showed heat (P6), nor the days of the home's probes.
    shows = frozenset({"switch", "rooms"})
    words = "failing_preheat"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.saved: Mapping[str, Any] | None = self.kept
        self.checkpoint: datetime | None = None
        self.mark: tuple[Any, ...] | None = None
        self.day: date | None = None

    def is_on(self, key: str, now: datetime) -> bool:
        """Pre-heat may start early; the first time the switch appears it is off (the owner's
        decision 4)."""
        return self.instance is not None and self.instance.switch_on

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """Off ends every pre-heat that runs and starts none early; the rooms go on learning
        (P10)."""
        if self.instance is not None:
            self.instance.set_switch(on)

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        """Its figures as they are now: the state file has those of the last checkpoint."""
        return {PREHEAT: None if self.instance is None else self.instance.to_dict()}

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        shown = super().download(name, entry, config)
        if isinstance(shown, dict) and "rooms" in shown:
            hidden = _DAY_OFF_TOLD if config.days_off is not None else frozenset()
            shown["rooms"] = named_each(shown["rooms"], partial(_room_shown, hidden=hidden))
        return shown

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
                identity=_identity(room),
                full_warmup=room.full_warmup,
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
                preheat.quiet = self.host.radiator_quiet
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
        instance = self.instance

        def take() -> None:
            self.saved, self.mark = instance.to_dict(), instance.mark()

        # A hook of its own name, which the success of ``store`` does not clear.
        self.host.hook(self, "its checkpoint", take, lambda: None)
        self.checkpoint = now

    def store(self) -> Any:
        return self.saved

    def stopping(self, now: datetime) -> None:
        """Home Assistant stops: the warm-ups that run are discarded as ``stopped`` (P11)."""
        if self.instance is None:
            return
        try:
            self.instance.stop(now)
        finally:  # what was recorded is still taken
            self._take(now)

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)
        step.starts(self, "checkpoint")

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
        room on its plain schedule, by the fallback of the controller's guard."""
        preheat = self.instance
        if preheat is None or room.config.id not in preheat.rooms:
            return False
        return preheat.plan(
            room.config.id,
            now,
            Situation(
                schedule=schedule.state if schedule else None,
                next_comfort=moment(schedule.attributes.get("next_event")) if schedule else None,
                temperature=room.temperature,
                basis=_basis(room),
                comfort=room.state.comfort,
                summer=self.host.home_mode is HomeMode.OFF,
                away=held_back,
                room_off=room.state.mode is RoomMode.OFF,
                override=isinstance(room.state.hand, Override),
            ),
        )

    def begins_for(
        self, room: RoomRuntime, now: datetime, until: datetime, most: timedelta
    ) -> datetime | None:
        """When the room must begin to warm up to be at comfort at ``until``, by what it has
        learnt, at most ``most`` before it; None while it asks for nothing: also a room switched
        off, and every room while the home mode is ``off``, which the warm-up does not heat."""
        preheat = self.instance
        if (
            preheat is None
            or self.host.home_mode is HomeMode.OFF
            or room.state.mode is RoomMode.OFF
        ):
            return None
        return preheat.begins_for(
            room.config.id, now, until, room.temperature, _basis(room), room.state.comfort, most
        )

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
        schedule = host.schedule_state(room, now)
        # In the hours of ``heat_while_away`` an empty home's room warms up from the setback for
        # hours, long after its schedule turned on: no settled comfort (P4), which begins with the
        # later of the schedule and the arrival.
        in_comfort_period = (
            schedule is not None and schedule.state == "on" and not host.room_away(room, now)
        )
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
                schedule_on=in_comfort_period,
                full=_full_target(room),
            ),
        )

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Every day P8's check; what the pre-heat tells (P9); its checkpoints (P11)."""
        preheat = self.instance
        if preheat is None or not self.host.started:
            return
        today = now.astimezone(preheat.zone).date()
        if today != self.day:
            self.day = today
            preheat.day_check(now)
        for note in preheat.take_notifications():
            self.host.notify(note, later=True)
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


def _valves_closed(room: RoomRuntime) -> bool:
    """Whether every thermostat of the room that reports reads at least ``CLOSED_ABOVE`` above
    the target it has, so that its valve is shut (section 5.13)."""
    readings = [
        (driver.report.current, driver.report.target)
        for driver in room.drivers
        if driver.available and driver.report is not None
    ]
    return bool(readings) and all(
        current is not None and target is not None and current >= target + CLOSED_ABOVE
        for current, target in readings
    )


def correction_hold(room: RoomRuntime, decision: Decision, now: datetime) -> Hold | None:
    """Why the room's correction must not move now, if anything (section 5.13)."""
    if not decision.heating:
        return Hold.RADIATORS_OFF
    if (hold := _CORRECTION_HOLDS.get(decision.reason)) is not None:
        return hold
    for driver in room.drivers:
        if (
            driver.status(now) is not Status.OK
            or driver.send_due is not None
            or not driver.matches()
        ):
            return Hold.THERMOSTATS
    return None


def correction_setback(decision: Decision) -> bool | None:
    """Whether the home's being away or on holiday sets the room back; None while its radiators
    are off, which leaves that open. Every other row heats for people, a boost too."""
    if not decision.heating:
        return None
    if decision.reason is Reason.MOULD:
        # Its preset is the one of the row it raises.
        return decision.preset is Preset.AWAY
    return decision.reason in _SETBACK


def correction_warms(decision: Decision) -> bool | None:
    """Whether the row warms the room for people, False with a lower target; None in an override
    and while the radiators are off (section 5.13, the full target)."""
    if decision.heating and decision.reason in _WARMS:
        return True
    return False if decision.heating and decision.reason in _LOWER else None


class CorrectionFeature(Feature[None]):
    """The room-sensor correction (concept section 5.13). It always exists and has no figures of
    its own: each room with ``sensor_correction: true`` carries its ``Correction``, stored in the
    room's entry of the state file."""

    name = "the sensor correction"
    room_keys = (SENSOR_CORRECTION,)
    # It has no part of its own. What is seen in the rooms' entries ``diagnostics.py`` says.
    shows = None
    words = "failing_correction"
    host: HeatingRuntime

    def room_configured(
        self, room: RoomRuntime, previous: RoomRuntime | None, now: datetime
    ) -> None:
        if not room.config.sensor_correction:
            return
        room.correction = self._of(room.config, previous)
        hand = room.state.hand
        if previous is None and isinstance(hand, Override):
            # An override cut at the restore keeps what a turn at the dial left until its new
            # end (issue #188, concept section 5.13).
            stored = self.host.stored_room(room.config.id)
            kept = stored.get("hand") if stored is not None else None
            until = kept.get("until") if isinstance(kept, Mapping) else None
            room.correction.follow_cut(moment(until), hand.until)

    def _of(self, config: RoomConfig, previous: RoomRuntime | None) -> Correction:
        """A room's sensor correction (section 5.13): kept across a reload that keeps its room
        sensor, taken from the state file at the start, else from zero."""
        timing = self.host.config.timing
        kept = previous.correction if previous is not None else None
        if (
            kept is not None
            and previous is not None
            and previous.config.temperature_sensor == config.temperature_sensor
        ):
            kept.bound(config.sensor_correction_max)
            kept.interval = timing.sensor_correction_interval
            kept.set_full_warmup(config.full_warmup, _identity(config))
            return kept

        def new() -> Correction:
            made = Correction(config.sensor_correction_max, timing.sensor_correction_interval)
            made.set_full_warmup(config.full_warmup, _identity(config))
            return made

        stored = self.host.stored_room(config.id)
        if previous is None and stored is not None:
            now, data = dt_util.utcnow(), stored.get(SENSOR_CORRECTION)
            return self.host.restored_part(
                f"room {config.id}: the sensor correction",
                new,
                lambda correction: correction.restore(data, now, timing.sensor_stale),
            )
        return new()

    def room_target_offset(
        self, room: RoomRuntime, decision: Decision, sensor: float | None, now: datetime
    ) -> float:
        """What the room's sensor correction adds to the target sent to its thermostats.

        A failure adds nothing and shows as the state ``failed`` while it lasts: the room's
        heating goes on without it, and the controller's guard logs it once."""
        correction, host = room.correction, self.host
        if correction is None:
            return 0.0
        try:
            hand = room.state.hand
            entity = room.config.temperature_sensor
            state = host.hass.states.get(entity) if entity else None
            applied = correction.update(
                now,
                temperature=sensor,
                target=decision.target,
                override_until=hand.until if isinstance(hand, Override) else None,
                hold=correction_hold(room, decision, now),
                setback=correction_setback(decision),
                warms=correction_warms(decision),
                starting=not host.started,
                limits=room.limits,
                closed=_valves_closed(room),
                reported=host.sensor_last_report(entity) if entity and sensor is not None else None,
                unavailable=state is None or state.state in UNAVAILABLE_STATES,
            )
        except Exception as err:  # the controller's guard logs it, and nothing is added
            room.correction_failed = True
            err.add_note(f"The sensor correction of {room.config.id} failed")
            raise
        room.correction_failed = False
        return applied

    def room_hand_settled(self, room: RoomRuntime, until: datetime, turned: DialTurn) -> None:
        """The correction goes on, and the display stays where it was turned to (5.13)."""
        hand = room.state.hand
        if room.correction is not None and isinstance(hand, Override) and hand.target is not None:
            room.correction.turned(
                until,
                dial=turned.dial,
                meant=turned.meant,
                target=hand.target,
                before=turned.before,
                distance=turned.distance,
                limits=room.limits,
            )

    def clock_stepped(self, step: ClockStep) -> None:
        for room in self.host.rooms.values():
            if room.correction is not None:
                room.correction.clock_stepped(step)

    def room_moments(self, room: RoomRuntime, now: datetime) -> Iterable[datetime | None]:
        return () if room.correction is None else (room.correction.next_deadline(),)

    def room_store(self, room: RoomRuntime) -> Mapping[str, Any]:
        where = ("rooms", room.config.id, SENSOR_CORRECTION)
        if (correction := room.correction) is not None:
            name = f"room {room.config.id}: the sensor correction"
            return {SENSOR_CORRECTION: self.host.part(name, correction.to_dict, *where)}
        if room.config.sensor_correction:
            # It could not be made: what the file held of it is kept for the next start.
            return {SENSOR_CORRECTION: self.host.last_part(*where)}
        return {}
