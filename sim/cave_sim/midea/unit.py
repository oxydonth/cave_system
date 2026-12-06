"""The simulated Midea PortaSplit: the unit, its own regulation, and its messages.

The messages are transcribed from ``midea-local`` 15.2.1, the client of Home Assistant 2026.11.3's
Midea integration (``devices/ac/message.py``; the offsets below name their parsers), and are what
the client sends and parses: the appliance query, the status query and its ``C0`` reply, the
group queries and their ``C1`` replies (among them the power query), the capability queries and
their ``B5`` replies, the new-protocol query and set (``B1``, ``B0``) with the outdoor unit's
silent mode, the general set (``0x40``) and the pushed ``A0`` report. What a real PortaSplit
answers is known only from the client's source and from reports; ``sim/README.md`` ("The
simulated PortaSplit") says, for each behaviour here, what is taken from documentation, what from
reports and what is assumed.

The unit model: in cool the compressor runs while the unit's own reading is above its target and
stops below it, with the fan running throughout; after a stop it does not start again for
``protection_delay`` (three minutes, the manual's figure); ECO raises a cooling target below 24 °C
to 24 °C and sleep shifts it hour by hour; a full water tank stops it. Its cooling and heating act
on the room it stands in (:class:`cave_sim.room.Room`), and its own reading, near the floor, may
differ from the room's.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, Final, Literal, get_args

from cave_sim.clock import Clock, Timer, TimerHandle
from cave_sim.midea.protocol import (
    MESSAGE_NOTIFY2,
    MESSAGE_QUERY,
    MESSAGE_QUERY_APPLIANCE,
    MESSAGE_SET,
    ApplianceMessage,
    response_body,
)
from cave_sim.room import Room

# The protocol's mode numbers (devices/ac/__init__.py, DeviceHVACMode); 0 is never sent as a mode.
MODES: Final = {"auto": 1, "cool": 2, "dry": 3, "heat": 4, "fan_only": 5}
MODE_NAMES: Final = {number: name for name, number in MODES.items()}
# The fan speeds the client sends (devices/ac/message.py, ACFanSpeed).
FAN_SPEEDS: Final = {"silent": 20, "low": 40, "medium": 60, "high": 80, "full": 100, "auto": 102}
PRESETS: Final = ("none", "comfort", "eco", "boost", "sleep", "away")
SWINGS: Final = {
    "off": (False, False),
    "vertical": (True, False),
    "horizontal": (False, True),
    "both": (True, True),
}
GROUPS: Final = (0, 1, 2, 3, 4, 5, 7)
"""The group queries the client sends (``MessageGroupZeroQuery`` to ``MessageGroupSevenQuery``,
the power query being group 4 and the humidity query group 5)."""

# The B5 capability value of each set of the modes auto, cool, dry and heat
# (devices/ac/message.py, B5_HEAT_MODE_VALUES and the three beside it). Off and fan only are
# always offered.
_B5_MODE_VALUES: Final = {
    frozenset({"cool", "dry", "auto"}): 0,
    frozenset({"heat", "cool", "dry", "auto"}): 1,
    frozenset({"heat", "auto"}): 2,
    frozenset({"cool"}): 3,
    frozenset({"heat", "cool"}): 4,
    frozenset({"cool", "dry"}): 5,
    frozenset({"heat", "cool", "dry"}): 6,
    frozenset({"heat", "cool", "auto"}): 7,
    frozenset({"cool", "auto"}): 8,
    frozenset({"heat"}): 10,
}
VARIANT_MODES: Final = {
    # Reported for a PortaSplit (concept section 14.1): heat, cool, dry, fan and auto.
    "portasplit": ("auto", "cool", "dry", "heat"),
    # The PortaSplit Cool: everything but heat. Assumed; its manual was not read.
    "portasplit_cool": ("auto", "cool", "dry"),
}

# devices/ac/message.py, NewProtocolTags.
TAG_SCREEN_DISPLAY: Final = 0x0017
TAG_PROMPT_TONE: Final = 0x001A
TAG_OUT_SILENT: Final = 0x00CD
TAG_B5_WIND_SPEED: Final = 0x0210
TAG_B5_ECO: Final = 0x0212
TAG_B5_MODE: Final = 0x0214
TAG_B5_WIND_SWING: Final = 0x0215
TAG_B5_STRONG_WIND: Final = 0x021A
TAG_B5_TEMPERATURE: Final = 0x0225
TAG_B5_ELECTRICITY: Final = 0x0216
OUT_SILENT_ON: Final = 0x03

ECO_COOL_MINIMUM: Final = 24.0
# Sleep in cool raises the target by one degree after the first hour and by another after the
# second, then holds it; in heat it lowers it the same way. Assumed: the common Midea sleep curve.
SLEEP_STEPS: Final = ((3600.0, 1.0), (7200.0, 2.0))
APPLIANCE_PROTOCOL_VERSION: Final = 3

type TargetHandling = Literal["keep", "round_up", "clamp"]
type TankReport = Literal["off", "unchanged"]
type AfterPower = Literal["off", "restore"]
type PowerFormat = Literal["bcd", "binary", "bcd_energy_binary_power"]
type Network = Literal["online", "silent", "refused"]
TARGET_HANDLINGS: Final = get_args(TargetHandling.__value__)
TANK_REPORTS: Final = get_args(TankReport.__value__)
AFTER_POWER: Final = get_args(AfterPower.__value__)
POWER_FORMATS: Final = get_args(PowerFormat.__value__)
NETWORKS: Final = get_args(Network.__value__)


def b5_mode_value(modes: Iterable[str]) -> int:
    """The ``B5`` mode capability that offers exactly ``modes`` (of auto, cool, dry and heat)."""
    wanted = frozenset(modes) - {"off", "fan_only"}
    try:
        return _B5_MODE_VALUES[wanted]
    except KeyError:
        raise ValueError(f"no capability value offers exactly {sorted(wanted)}") from None


@dataclass(frozen=True)
class UnitSettings:
    """How the simulated unit behaves; every behaviour that is not known is a setting."""

    modes: tuple[str, ...] = VARIANT_MODES["portasplit"]
    """The modes besides off and fan only that it has."""
    capability_modes: tuple[str, ...] | None = None
    """The modes its capabilities offer, when they omit some it has (Midea AC LAN issue 1008);
    ``None``: exactly :attr:`modes`."""
    half_degree: bool = True
    """Whether its capabilities say it takes half degrees (the client's step then is 0.5 K)."""
    target_range: tuple[float, float] = (16.0, 30.0)
    target_handling: TargetHandling = "keep"
    """What it does with a target it is sent: kept, rounded up to a whole degree (core issue
    194444), or clamped to ``target_range``."""
    out_silent: bool = True
    """Whether it has the outdoor unit's silent mode."""
    after_power: AfterPower = "off"
    """What it does when power returns: off, or as before."""
    tank_full_report: TankReport = "off"
    """What it reports once its tank is full and it has stopped: off, or as before."""
    pushes: bool = True
    """Whether it pushes a change made at the remote, the panel or the app."""
    lose_quick_commands: bool = False
    """Whether a command that follows another within ``quick_window`` seconds is lost
    (core issue 195799)."""
    quick_window: float = 2.0
    protection_delay: float = 180.0
    hysteresis: float = 1.0
    """The band around its target within which the compressor neither starts nor stops."""
    cooling_per_hour: float = 3.0
    """K/h the room loses while the compressor cools (half of it in dry)."""
    heating_per_hour: float = 3.0
    reading_offset: float = 0.0
    """How much its own reading, near the floor, differs from the room's."""
    reading_offset_cooling: float = -1.0
    """How much more it differs while the compressor cools: cold air sinks."""
    power_cooling: float = 900.0
    """W drawn while the compressor runs."""
    power_fan: float = 30.0
    power_format: PowerFormat = "binary"
    """How the power query's reply encodes energy and power, as ``midea-local``'s
    ``PowerFormats`` names them: ``bcd`` (format 1), ``binary`` (format 12, ``BINARY1``) or
    ``bcd_energy_binary_power`` (format 101). Which one the client reads is its own choice
    (``devices/ac/__init__.py``, ``_active_power_analysis_method``): at 15.2.1 format 12 for the
    models 00000Q16, Q1B and Q1F, format 1 for every other, unless the capabilities report
    energy statistics (``electricity_capability``), whose BCD flag then wins."""
    electricity_capability: int | None = None
    """The value of the ``B5`` capability ``0x0216`` (electricity), or ``None`` to leave it out
    as the PortaSplit is assumed to: 0 none, 2 and 3 energy statistics in BCD, 4 and 5 in binary
    (``B5_ENERGY_STATS_VALUES``, ``B5_ENERGY_BCD_VALUES``)."""
    groups: tuple[int, ...] = GROUPS
    """The group queries it answers. One it does not answer costs the client two timeouts of
    5 s at every connection, and then it stops asking."""
    hourly_drop: bool = False
    """Whether it drops off the Wi-Fi every ``drop_interval`` for ``drop_duration``, as a unit
    whose internet access is blocked is reported to."""
    drop_interval: float = 3600.0
    drop_duration: float = 60.0

    def __post_init__(self) -> None:
        b5_mode_value(self.modes)
        if self.capability_modes is not None:
            b5_mode_value(self.capability_modes)
        low, high = self.target_range
        if not 16.0 <= low <= high <= 31.5:
            raise ValueError("target_range must lie within 16 to 31.5 °C, low before high")
        for name, value, allowed in (
            ("target_handling", self.target_handling, TARGET_HANDLINGS),
            ("tank_full_report", self.tank_full_report, TANK_REPORTS),
            ("after_power", self.after_power, AFTER_POWER),
            ("power_format", self.power_format, POWER_FORMATS),
        ):
            if value not in allowed:
                raise ValueError(f"{name} must be one of {', '.join(allowed)}")
        if self.electricity_capability is not None and not 0 <= self.electricity_capability <= 255:
            raise ValueError("electricity_capability must be a byte, 0 to 255, or null")
        if not set(self.groups) <= set(GROUPS):
            raise ValueError(f"groups must be among {GROUPS}")
        for name in ("quick_window", "protection_delay", "hysteresis", "drop_duration"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must not be negative")
        if self.drop_interval <= self.drop_duration:
            raise ValueError("drop_interval must be longer than drop_duration")


@dataclass
class UnitState:
    """What the unit reports: its power, mode, target, fan and the rest."""

    power: bool = False
    mode: int = MODES["cool"]
    target: float = 24.0
    """The target the person or the system set; what it reports may differ (ECO, sleep)."""
    fan_speed: int = FAN_SPEEDS["auto"]
    swing_vertical: bool = False
    swing_horizontal: bool = False
    eco: bool = False
    sleep: bool = False
    boost: bool = False
    comfort: bool = False
    frost_protect: bool = False
    power_saving: bool = False
    out_silent: bool = False
    screen_display: bool = True
    prompt_tone: bool = True


@dataclass
class Command:
    """A set command the unit received, as a test counts it."""

    time: float
    kind: Literal["set", "new_protocol_set", "toggle_display"]
    fields: dict[str, Any]
    lost: bool = False


class Connection:
    """One client connection, as the unit sees it: where to send a message and how to drop it."""

    def __init__(self, send: Callable[[ApplianceMessage], None], close: Callable[[], None]) -> None:
        self.send = send
        self.close = close


@dataclass
class _Pending:
    stop: float | None = None


class PortaSplit:
    """A simulated PortaSplit in a room."""

    def __init__(
        self,
        clock: Clock,
        room: Room,
        *,
        outdoor_temperature: Callable[[], float],
        settings: UnitSettings | None = None,
        state: UnitState | None = None,
    ) -> None:
        self.clock = clock
        self.room = room
        self.settings = settings or UnitSettings()
        self.state = state or UnitState()
        self._outdoor_temperature = outdoor_temperature
        self.compressor = False
        """Whether the compressor runs now: cooling, or heating in heat mode."""
        self.compressor_mode: int | None = None
        self.last_stop: float | None = None
        """When the compressor last stopped; it starts again only ``protection_delay`` later."""
        self.tank_full = False
        self.powered = True
        self.network: Network = "online"
        self.connections: list[Connection] = []
        self.commands: list[Command] = []
        self.energy_kwh = 0.0
        """What the unit really drew since the simulation started."""
        self.counter_offset = 0.0
        """What its counter reports beyond :attr:`energy_kwh`: a reset makes it negative."""
        self.glitch_kwh = 0.0
        """A passing error of the reported counter (a dip, a misdecoded drop or a spike)."""
        self.counter_silent = False
        """Whether it leaves the power query unanswered (the client keeps its last value)."""
        self._glitch_timer = Timer(clock, self._end_glitch)
        self._silent_timer = Timer(clock, self._end_silence)
        self.sleep_since: float | None = None
        self.on_network_change: Callable[[], None] = lambda: None
        self._last_command_at: float | None = None
        self._energy_at = clock.now()
        self._powered_since = clock.now()
        self._running_since: float | None = None
        self._protection_timer = Timer(clock, self.regulate)
        self._drop_handle: TimerHandle | None = None
        self._refuse_timer = Timer(clock, lambda: self.set_network("online"))
        room.extra_inputs.append(self.room_input)
        self._schedule_drop()
        self.regulate()

    # --- what it reports ------------------------------------------------------------------------

    @property
    def mode_name(self) -> str:
        """The mode by name; ``off`` while it is off."""
        if not self.reported_power:
            return "off"
        return MODE_NAMES.get(self.state.mode, "unknown")

    @property
    def reported_power(self) -> bool:
        """Whether it reports itself on (a full tank may make it report off)."""
        return self.state.power

    @property
    def reported_target(self) -> float:
        """The target it reports: its own functions may have changed the one that was set."""
        target = self.state.target
        if self.state.eco and self.state.mode == MODES["cool"]:
            target = max(target, ECO_COOL_MINIMUM)
        if self.state.sleep and self.sleep_since is not None:
            elapsed = self.clock.now() - self.sleep_since
            shift = 0.0
            for after, step in SLEEP_STEPS:
                if elapsed >= after:
                    shift = step
            if self.state.mode == MODES["cool"]:
                target += shift
            elif self.state.mode == MODES["heat"]:
                target -= shift
        return min(max(target, 16.0), 31.5)

    def reading(self) -> float:
        """Its own temperature reading, near the floor."""
        offset = self.settings.reading_offset
        if self.compressor and self.compressor_mode in (MODES["cool"], MODES["dry"]):
            offset += self.settings.reading_offset_cooling
        return self.room.temperature + offset

    @property
    def running(self) -> bool:
        """Whether it does anything at all: on, powered, and not stopped by a full tank."""
        return self.powered and self.state.power and not self.tank_full

    def power_draw(self) -> float:
        """W drawn now."""
        if not self.running:
            return 0.0
        return self.settings.power_fan + (self.settings.power_cooling if self.compressor else 0.0)

    @property
    def offered_modes(self) -> tuple[str, ...]:
        """The modes its capability reply offers."""
        if self.settings.capability_modes is not None:
            return self.settings.capability_modes
        return self.settings.modes

    @property
    def reachable(self) -> bool:
        """Whether it answers on the network."""
        return self.powered and self.network == "online"

    # --- its own regulation ---------------------------------------------------------------------

    def room_input(self) -> float:
        """K/h the unit adds to its room: negative while it cools."""
        if not self.compressor or not self.running:
            return 0.0
        if self.compressor_mode == MODES["cool"]:
            return -self.settings.cooling_per_hour
        if self.compressor_mode == MODES["dry"]:
            return -self.settings.cooling_per_hour / 2
        if self.compressor_mode == MODES["heat"]:
            return self.settings.heating_per_hour
        return 0.0

    def _wanted(self) -> int | None:
        """The compressor mode its regulation wants now, or ``None`` for no compressor."""
        if not self.running:
            return None
        mode = self.state.mode
        reading, target = self.reading(), self.reported_target
        half = self.settings.hysteresis / 2
        running = self.compressor
        if mode == MODES["auto"]:
            if reading >= target + half or (
                running and self.compressor_mode == MODES["cool"] and reading > target - half
            ):
                return MODES["cool"]
            if "heat" in self.settings.modes and (
                reading <= target - half
                or (running and self.compressor_mode == MODES["heat"] and reading < target + half)
            ):
                return MODES["heat"]
            return None
        if mode in (MODES["cool"], MODES["dry"]):
            on = reading > target - half if running else reading >= target + half
            return mode if on else None
        if mode == MODES["heat"]:
            on = reading < target + half if running else reading <= target - half
            return mode if on else None
        return None

    def regulate(self) -> None:
        """Start or stop the compressor as its own regulation wants, protection permitting."""
        self.account_energy()
        wanted = self._wanted()
        now = self.clock.now()
        if wanted is None:
            if self.compressor:
                self._stop_compressor(now)
            return
        if self.compressor:
            self.compressor_mode = wanted
            return
        ready = (self.last_stop or -math.inf) + self.settings.protection_delay
        if now < ready:
            self._protection_timer.start(ready - now)
            return
        self.compressor = True
        self.compressor_mode = wanted
        self._running_since = now

    def _stop_compressor(self, now: float) -> None:
        self.account_energy()
        self.compressor = False
        self.compressor_mode = None
        self.last_stop = now
        self._running_since = None

    def account_energy(self) -> None:
        """Add the energy drawn since the last call to the counter."""
        now = self.clock.now()
        self.energy_kwh += self.power_draw() * max(now - self._energy_at, 0.0) / 3_600_000
        self._energy_at = now

    def tick(self) -> None:
        """One step of the room model: regulate on the new reading."""
        self.regulate()

    # --- its energy counter ---------------------------------------------------------------------

    @property
    def counter_kwh(self) -> float:
        """What the power query reports as the total energy: never below zero."""
        self.account_energy()
        return max(self.energy_kwh + self.counter_offset + self.glitch_kwh, 0.0)

    def reset_counter(self, value: float = 0.0) -> None:
        """The counter starts again from ``value``, as after a reset of the unit's memory."""
        if value < 0:
            raise ValueError("a counter cannot be reset below zero")
        self.account_energy()
        self.counter_offset = value - self.energy_kwh

    def glitch_counter(self, kwh: float, seconds: float) -> None:
        """The reported counter is off by ``kwh`` for ``seconds``, then right again: negative for a
        dip or a misdecoded drop, positive for a spike. The energy drawn meanwhile still counts."""
        if seconds <= 0:
            raise ValueError("seconds must be positive")
        self.glitch_kwh = kwh
        self._glitch_timer.start(seconds)

    def silence_counter(self, seconds: float) -> None:
        """Leave the power query unanswered for ``seconds``; the energy drawn meanwhile shows when
        it answers again."""
        if seconds <= 0:
            raise ValueError("seconds must be positive")
        self.counter_silent = True
        self._silent_timer.start(seconds)

    def _end_glitch(self) -> None:
        self.glitch_kwh = 0.0

    def _end_silence(self) -> None:
        self.counter_silent = False

    # --- what a person does ---------------------------------------------------------------------

    def person(
        self,
        *,
        power: bool | None = None,
        mode: str | None = None,
        target: float | None = None,
        fan: str | None = None,
        swing: str | None = None,
        preset: str | None = None,
        out_silent: bool | None = None,
    ) -> None:
        """A change made at the remote, the panel or the app: the system sees it only as a pushed
        report (and in the next status reply)."""
        state = self.state
        if mode is not None:
            if mode == "off":
                power = False
            elif mode not in MODES or (
                mode in ("auto", "cool", "dry", "heat") and mode not in self.settings.modes
            ):
                raise ValueError(f"this unit has no mode {mode!r}")
            else:
                state.mode = MODES[mode]
                if power is None:
                    power = True
        if target is not None:
            state.target = self._accept_target(float(target))
        if fan is not None:
            if fan not in FAN_SPEEDS:
                raise ValueError(f"fan must be one of {', '.join(FAN_SPEEDS)}")
            state.fan_speed = FAN_SPEEDS[fan]
        if swing is not None:
            if swing not in SWINGS:
                raise ValueError(f"swing must be one of {', '.join(SWINGS)}")
            state.swing_vertical, state.swing_horizontal = SWINGS[swing]
        if preset is not None:
            if preset not in PRESETS:
                raise ValueError(f"preset must be one of {', '.join(PRESETS)}")
            self._set_presets(
                eco=preset == "eco",
                sleep=preset == "sleep",
                boost=preset == "boost",
                comfort=preset == "comfort",
                frost_protect=preset == "away",
            )
        if out_silent is not None:
            if not self.settings.out_silent:
                raise ValueError("this unit has no outdoor silent mode")
            state.out_silent = out_silent
        if power is not None:
            self._set_power(power)
        self.regulate()
        self.push()

    def _set_power(self, power: bool) -> None:
        if power and self.tank_full and self.settings.tank_full_report == "off":
            return
        self.state.power = power

    def _set_presets(self, **presets: bool) -> None:
        state = self.state
        if presets.get("sleep") and not state.sleep:
            self.sleep_since = self.clock.now()
        for name, value in presets.items():
            setattr(state, name, value)
        if not state.sleep:
            self.sleep_since = None

    def _accept_target(self, target: float) -> float:
        handling = self.settings.target_handling
        if handling == "round_up":
            target = float(math.ceil(target))
        elif handling == "clamp":
            low, high = self.settings.target_range
            target = min(max(target, low), high)
        return min(max(target, 16.0), 31.5)

    # --- what can go wrong ----------------------------------------------------------------------

    def set_tank_full(self, full: bool) -> None:
        """Fill the water tank (the unit stops) or empty it."""
        if full == self.tank_full:
            return
        self.account_energy()
        self.tank_full = full
        if full:
            if self.compressor:
                self._stop_compressor(self.clock.now())
            if self.settings.tank_full_report == "off" and self.state.power:
                self.state.power = False
                self.push()
        self.regulate()

    def set_powered(self, powered: bool) -> None:
        """Cut the unit's mains, or bring it back.

        Without power it answers nothing; its connections are left open, as by a unit that
        vanished. When power returns it is off or as before (``after_power``), and its old
        connections are gone: the client's next message on one is answered with a reset.
        """
        if powered == self.powered:
            return
        self.account_energy()
        if not powered:
            if self.compressor:
                self._stop_compressor(self.clock.now())
            self.powered = False
        else:
            self.powered = True
            self._powered_since = self.clock.now()
            if self.settings.after_power == "off":
                self.state.power = False
            self._drop_connections()
            self.regulate()
        self.on_network_change()

    def set_network(self, network: Network) -> None:
        """Its Wi-Fi: ``online``; ``silent``, gone without closing anything, so a client notices
        only by its own timeouts; or ``refused``, every connection closed and new ones refused.

        Back ``online`` from ``silent``, its old connections are gone as after a power cut.
        """
        if network not in NETWORKS:
            raise ValueError(f"network must be one of {', '.join(NETWORKS)}")
        previous, self.network = self.network, network
        if network == "refused" or (network == "online" and previous == "silent"):
            self._drop_connections()
        if network != "refused":
            self._refuse_timer.cancel()
        self.on_network_change()

    def refuse_for(self, seconds: float) -> None:
        """Close every connection and refuse new ones for ``seconds``, then take them again, as
        Midea Smart AC's README describes."""
        if seconds <= 0:
            raise ValueError("seconds must be positive")
        self.set_network("refused")
        self._refuse_timer.start(seconds)

    def configure(self, settings: UnitSettings) -> None:
        """Change the unit's behaviour, also its capabilities (the client reads them again with
        every status query)."""
        hourly = settings.hourly_drop != self.settings.hourly_drop or (
            settings.drop_interval != self.settings.drop_interval
        )
        self.settings = settings
        if not self.settings.out_silent:
            self.state.out_silent = False
        if hourly:
            self._schedule_drop()
        self.regulate()

    def _schedule_drop(self) -> None:
        if self._drop_handle is not None:
            self._drop_handle.cancel()
            self._drop_handle = None
        if self.settings.hourly_drop:
            self._drop_handle = self.clock.call_later(self.settings.drop_interval, self._drop)

    def _drop(self) -> None:
        self._drop_handle = self.clock.call_later(self.settings.drop_interval, self._drop)
        if self.network == "online":
            self.set_network("silent")
            self.clock.call_later(self.settings.drop_duration, self._back_from_drop)

    def _back_from_drop(self) -> None:
        if self.network == "silent":
            self.set_network("online")

    def _drop_connections(self) -> None:
        for connection in list(self.connections):
            connection.close()
        self.connections.clear()

    def stop(self) -> None:
        """Cancel its timers."""
        self._protection_timer.cancel()
        self._refuse_timer.cancel()
        self._glitch_timer.cancel()
        self._silent_timer.cancel()
        if self._drop_handle is not None:
            self._drop_handle.cancel()
            self._drop_handle = None

    # --- connections ----------------------------------------------------------------------------

    def connect(self, connection: Connection) -> None:
        """A client has completed the handshake."""
        self.connections.append(connection)

    def disconnect(self, connection: Connection) -> None:
        """A connection has ended."""
        if connection in self.connections:
            self.connections.remove(connection)

    def push(self) -> None:
        """Send every client the unit's state, as after a change made at the unit."""
        if not self.settings.pushes or not self.reachable:
            return
        message = ApplianceMessage(
            MESSAGE_NOTIFY2, self.a0_body(), protocol_version=APPLIANCE_PROTOCOL_VERSION
        )
        for connection in list(self.connections):
            connection.send(message)

    # --- messages -------------------------------------------------------------------------------

    def handle(self, message: ApplianceMessage) -> list[ApplianceMessage]:
        """The replies to one message from the client; an empty list for no reply."""
        body = message.body

        def reply(message_type: int, payload: bytes) -> list[ApplianceMessage]:
            return [
                ApplianceMessage(message_type, payload, protocol_version=APPLIANCE_PROTOCOL_VERSION)
            ]

        if message.message_type == MESSAGE_QUERY_APPLIANCE:
            # MessageQueryAppliance; the reply's header carries the message protocol version
            # (MessageApplianceResponse). Its body is not read.
            return reply(MESSAGE_QUERY_APPLIANCE, bytes([0x00]) + bytes(18))
        if not body:
            return []
        if message.message_type == MESSAGE_QUERY and body[0] == 0x41 and len(body) > 3:
            if body[1] == 0x81:  # MessageQuery
                return reply(MESSAGE_QUERY, self.c0_body())
            if body[1] == 0x21 and body[2] == 0x01:  # MessageGroupDataQuery
                group = body[3] & 0x0F
                if group not in self.settings.groups or (group == 4 and self.counter_silent):
                    return []
                return reply(MESSAGE_QUERY, self.c1_body(group))
            if body[1] & 0x02 and len(body) > 4 and body[4] == 0x02:  # MessageToggleDisplay
                if not self._accept_command("toggle_display", {}):
                    return []
                self.state.screen_display = not self.state.screen_display
                return reply(MESSAGE_QUERY, self.c0_body())
            return []
        if message.message_type == MESSAGE_QUERY and body[0] == 0xB5:
            if body[1:3] == b"\x01\x00":  # MessageCapabilitiesQuery
                return reply(MESSAGE_QUERY, self.b5_body())
            if body[1:4] == b"\x01\x01\x01":  # MessageCapabilitiesAdditionalQuery
                return reply(MESSAGE_QUERY, response_body(0xB5, bytes([0x00])))
            return []
        if message.message_type == MESSAGE_QUERY and body[0] == 0xB1:  # MessageNewProtocolQuery
            count = body[1]
            tags = [body[2 + 2 * i] | body[3 + 2 * i] << 8 for i in range(count)]
            return reply(MESSAGE_QUERY, self.b1_body(tags))
        if message.message_type == MESSAGE_SET and body[0] == 0x40:  # MessageGeneralSet
            fields = self._parse_general_set(body)
            if not self._accept_command("set", fields):
                return []
            self._apply_general_set(fields)
            return reply(MESSAGE_SET, self.c0_body())
        if message.message_type == MESSAGE_SET and body[0] == 0xB0:  # MessageNewProtocolSet
            params = _parse_new_protocol_set(body)
            fields = {f"tag_{tag:04x}": value.hex() for tag, value in params.items()}
            if not self._accept_command("new_protocol_set", fields):
                return []
            applied = self._apply_new_protocol_set(params)
            return reply(MESSAGE_SET, self.b0_body(applied))
        return []

    def _accept_command(
        self, kind: Literal["set", "new_protocol_set", "toggle_display"], fields: dict[str, Any]
    ) -> bool:
        """Record a command; ``False`` when it is lost because it followed another too soon."""
        now = self.clock.now()
        lost = (
            self.settings.lose_quick_commands
            and self._last_command_at is not None
            and now - self._last_command_at < self.settings.quick_window
        )
        self._last_command_at = now
        self.commands.append(Command(now, kind, fields, lost))
        return not lost

    def _parse_general_set(self, body: bytes) -> dict[str, Any]:
        """``MessageGeneralSet._body``, read back: body[n] is its ``_body[n - 1]``."""
        b = body + bytes(max(0, 24 - len(body)))
        return {
            "power": bool(b[1] & 0x01),
            "prompt_tone": bool(b[1] & 0x40),
            "mode": b[2] >> 5,
            "target": (b[2] & 0x0F) + 16.0 + (0.5 if b[2] & 0x10 else 0.0),
            "fan_speed": b[3] & 0x7F,
            "swing_vertical": b[7] & 0x0C == 0x0C,
            "swing_horizontal": b[7] & 0x03 == 0x03,
            "boost": bool(b[8] & 0x20 or b[10] & 0x02),
            "power_saving": bool(b[8] & 0x08),
            "eco": bool(b[9] & 0x80),
            "sleep": bool(b[10] & 0x01),
            "frost_protect": bool(b[21] & 0x80),
            "comfort": bool(b[22] & 0x01),
        }

    def _apply_general_set(self, fields: dict[str, Any]) -> None:
        state = self.state
        mode_name = MODE_NAMES.get(fields["mode"])
        if mode_name is not None and (mode_name == "fan_only" or mode_name in self.settings.modes):
            state.mode = fields["mode"]
        state.target = self._accept_target(fields["target"])
        if fields["fan_speed"] in FAN_SPEEDS.values():
            state.fan_speed = fields["fan_speed"]
        state.swing_vertical = fields["swing_vertical"]
        state.swing_horizontal = fields["swing_horizontal"]
        state.prompt_tone = fields["prompt_tone"]
        state.power_saving = fields["power_saving"]
        self._set_presets(
            eco=fields["eco"],
            sleep=fields["sleep"],
            boost=fields["boost"],
            comfort=fields["comfort"],
            frost_protect=fields["frost_protect"],
        )
        self._set_power(fields["power"])
        self.regulate()

    def _apply_new_protocol_set(self, params: dict[int, bytes]) -> dict[int, bytes]:
        applied: dict[int, bytes] = {}
        for tag, value in params.items():
            if tag == TAG_OUT_SILENT and self.settings.out_silent and value:
                self.state.out_silent = value[0] == OUT_SILENT_ON
                applied[tag] = bytes([OUT_SILENT_ON if self.state.out_silent else 0x00])
            elif tag == TAG_SCREEN_DISPLAY and value:
                self.state.screen_display = value[0] > 0
                applied[tag] = bytes([0x64 if self.state.screen_display else 0x00])
            elif tag == TAG_PROMPT_TONE and value:
                self.state.prompt_tone = value[0] > 0
        return applied

    # --- message bodies -------------------------------------------------------------------------

    def _target_bits(self) -> tuple[int, bool]:
        target = self.reported_target
        whole = math.floor(target)
        return whole, target - whole >= 0.5

    def c0_body(self) -> bytes:
        """The status reply (``XC0MessageBody``)."""
        s = self.state
        b = bytearray(27)
        whole, half = self._target_bits()
        b[0] = 0x01 if self.reported_power else 0x00
        b[1] = (s.mode << 5) | ((whole - 16) & 0x0F) | (0x10 if half else 0x00)
        b[2] = s.fan_speed & 0x7F
        b[6] = 0x30 | (0x0C if s.swing_vertical else 0) | (0x03 if s.swing_horizontal else 0)
        b[7] = (0x20 if s.boost else 0) | (0x08 if s.power_saving else 0)
        b[8] = 0x10 if s.eco else 0
        b[9] = (0x01 if s.sleep else 0) | (0x02 if s.boost else 0)
        indoor = _temperature_bytes(self.reading())
        outdoor = _temperature_bytes(self._outdoor_temperature())
        b[10] = indoor[0]
        b[11] = outdoor[0]
        b[13] = 0x00 if s.screen_display else 0x70
        b[14] = outdoor[1] << 4 | indoor[1]
        b[20] = 0x80 if s.frost_protect else 0
        b[21] = 0x01 if s.comfort else 0
        return response_body(0xC0, bytes(b))

    def a0_body(self) -> bytes:
        """The pushed report (``XA0MessageBody``)."""
        s = self.state
        b = bytearray(27)
        whole, half = self._target_bits()
        b[0] = (
            (0x01 if self.reported_power else 0x00)
            | ((whole - 12) & 0x1F) << 1
            | (0x40 if half else 0x00)
        )
        b[1] = s.mode << 5
        b[2] = s.fan_speed & 0x7F
        b[6] = 0x30 | (0x0C if s.swing_vertical else 0) | (0x03 if s.swing_horizontal else 0)
        b[7] = (0x20 if s.boost else 0) | (0x08 if s.power_saving else 0)
        b[8] = 0x10 if s.eco else 0
        b[9] = (0x01 if s.sleep else 0) | (0x02 if s.boost else 0)
        b[13] = (0x00 if s.screen_display else 0x70) | (0x01 if s.comfort else 0)
        b[20] = 0x80 if s.frost_protect else 0
        return response_body(0xA0, bytes(b))

    def c1_body(self, group: int) -> bytes:
        """The reply to group query ``group`` (``XC1MessageBody`` and its sub-bodies)."""
        data = bytearray(16)
        now = self.clock.now()
        running = self.compressor and self.running
        if group == 0:  # XC140: times since power, of operation, of this run
            for offset, seconds in (
                (0, now - self._powered_since),
                (5, now - self._powered_since),
                (10, now - self._running_since if self._running_since is not None else 0.0),
            ):
                data[offset : offset + 5] = _duration_bytes(seconds)
        elif group == 1:  # XC141: the compressor and the refrigerant circuit
            data[0] = 58 if running else 0
            data[1] = 58 if running else 0
            data[3] = 4 if running else 0
            data[4] = 230 if self.powered else 0
            data[6] = _clamp_byte(round(self.reading() * 2) + 30)
            coil = self.reading() - (12.0 if running else 0.0)
            data[7] = _clamp_byte(round(coil * 2) + 30)
            outdoor = self._outdoor_temperature()
            data[8] = _clamp_byte(round((outdoor + (15.0 if running else 0.0)) * 2) + 50)
            data[9] = _clamp_byte(round(outdoor * 2) + 50)
            data[10] = _clamp_byte(round(outdoor + (45.0 if running else 0.0)))
        elif group == 2:  # XC142: the indoor fan
            speed = 0 if not self.running else 90 + self.state.fan_speed
            data[0] = data[1] = speed
        elif group == 3:  # XC143: the outdoor fan
            data[6] = 75 if running else 0
        elif group == 4:  # XC144: energy and power (the power query)
            power_format = self.settings.power_format
            energy_bcd = power_format != "binary"
            total = _counter_bytes(round(self.counter_kwh * 100), 4, bcd=energy_bcd)
            data[0:4] = total
            data[4:8] = total
            data[8:12] = total
            data[12:15] = _counter_bytes(
                round(self.power_draw() * 10), 3, bcd=power_format == "bcd"
            )
        elif group == 5:  # XC145: the indoor humidity; 0xFF: no sensor (assumed)
            data[0] = 0xFF
        elif group == 7:  # XC147: the compressor's power
            data[6:8] = int(self.settings.power_cooling if running else 0).to_bytes(2, "little")
        return response_body(0xC1, bytes([0x21, 0x01, 0x40 | group]) + bytes(data))

    def b5_body(self) -> bytes:
        """The capability reply (``XB5MessageBody``): parameters packed as tag, length, value."""
        low, high = self.settings.target_range
        params: list[tuple[int, bytes]] = [
            (TAG_B5_MODE, bytes([b5_mode_value(self.offered_modes)])),
            # 0: vertical swing only (B5_SWING_HORIZONTAL_VALUES, B5_LOW_VALUE_MAX).
            (TAG_B5_WIND_SWING, bytes([0x00])),
            # 6: silent, low, medium, high and auto (B5_FAN_SILENT_VALUES and the rest).
            (TAG_B5_WIND_SPEED, bytes([0x06])),
            (TAG_B5_ECO, bytes([0x01])),
            *(
                [(TAG_B5_ELECTRICITY, bytes([self.settings.electricity_capability]))]
                if self.settings.electricity_capability is not None
                else []
            ),
            (TAG_B5_STRONG_WIND, bytes([0x00])),
            (
                TAG_B5_TEMPERATURE,
                bytes(
                    [int(low * 2), int(high * 2)] * 3 + [0x01 if self.settings.half_degree else 0]
                ),
            ),
        ]
        payload = bytearray([len(params)])
        for tag, value in params:
            payload += bytes([tag & 0xFF, tag >> 8, len(value)]) + value
        return response_body(0xB5, bytes(payload))

    def b1_body(self, tags: Iterable[int]) -> bytes:
        """The new-protocol reply (``XBXMessageBody``): only the tags the unit has, each packed
        as tag, a zero, length, value. The PortaSplit's screen display is answered here and not
        in its capabilities, as ``devices/ac/__init__.py`` reports for the models 00000Q11, Q16
        and Q18."""
        return response_body(0xB1, _pack_new_protocol(self._new_protocol_values(tags)))

    def b0_body(self, applied: dict[int, bytes]) -> bytes:
        """The reply to a new-protocol set: what was set, packed as in :meth:`b1_body`."""
        return response_body(0xB0, _pack_new_protocol(applied))

    def _new_protocol_values(self, tags: Iterable[int]) -> dict[int, bytes]:
        values: dict[int, bytes] = {}
        for tag in tags:
            if tag == TAG_OUT_SILENT and self.settings.out_silent:
                values[tag] = bytes([OUT_SILENT_ON if self.state.out_silent else 0x00])
            elif tag == TAG_SCREEN_DISPLAY:
                values[tag] = bytes([0x64 if self.state.screen_display else 0x00])
        return values

    # --- for the control API --------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """The unit as the control API shows it."""
        s = self.state
        preset = next(
            (
                name
                for name, on in (
                    ("eco", s.eco),
                    ("sleep", s.sleep),
                    ("boost", s.boost),
                    ("comfort", s.comfort),
                    ("away", s.frost_protect),
                )
                if on
            ),
            "none",
        )
        self.account_energy()
        return {
            "room": self.room.room_id,
            "power": s.power,
            "mode": self.mode_name,
            "set_mode": MODE_NAMES.get(s.mode, "unknown"),
            "target": s.target,
            "reported_target": self.reported_target,
            "fan": next((n for n, v in FAN_SPEEDS.items() if v == s.fan_speed), s.fan_speed),
            "swing": next(
                n for n, v in SWINGS.items() if v == (s.swing_vertical, s.swing_horizontal)
            ),
            "preset": preset,
            "out_silent": s.out_silent,
            "screen_display": s.screen_display,
            "reading": round(self.reading(), 2),
            "compressor": self.compressor,
            "compressor_mode": MODE_NAMES.get(self.compressor_mode or 0),
            "last_stop": self.last_stop,
            "tank_full": self.tank_full,
            "powered": self.powered,
            "network": self.network,
            "connections": len(self.connections),
            "energy_kwh": round(self.energy_kwh, 4),
            "counter_kwh": round(self.counter_kwh, 4),
            "counter_silent": self.counter_silent,
            "power_w": self.power_draw(),
            "commands": [
                {"time": c.time, "kind": c.kind, "fields": c.fields, "lost": c.lost}
                for c in self.commands
            ],
            "settings": settings_to_dict(self.settings),
        }


def settings_to_dict(settings: UnitSettings) -> dict[str, Any]:
    """The settings as the control API and ``home.yaml`` write them."""
    return {
        "modes": list(settings.modes),
        "capability_modes": (
            list(settings.capability_modes) if settings.capability_modes is not None else None
        ),
        "half_degree": settings.half_degree,
        "target_range": list(settings.target_range),
        "target_handling": settings.target_handling,
        "out_silent": settings.out_silent,
        "after_power": settings.after_power,
        "tank_full_report": settings.tank_full_report,
        "pushes": settings.pushes,
        "lose_quick_commands": settings.lose_quick_commands,
        "quick_window": settings.quick_window,
        "protection_delay": settings.protection_delay,
        "hysteresis": settings.hysteresis,
        "cooling_per_hour": settings.cooling_per_hour,
        "heating_per_hour": settings.heating_per_hour,
        "reading_offset": settings.reading_offset,
        "reading_offset_cooling": settings.reading_offset_cooling,
        "power_cooling": settings.power_cooling,
        "power_fan": settings.power_fan,
        "power_format": settings.power_format,
        "electricity_capability": settings.electricity_capability,
        "groups": list(settings.groups),
        "hourly_drop": settings.hourly_drop,
        "drop_interval": settings.drop_interval,
        "drop_duration": settings.drop_duration,
    }


_FLOAT_SETTINGS: Final = (
    "quick_window",
    "protection_delay",
    "hysteresis",
    "cooling_per_hour",
    "heating_per_hour",
    "reading_offset",
    "reading_offset_cooling",
    "power_cooling",
    "power_fan",
    "drop_interval",
    "drop_duration",
)
_BOOL_SETTINGS: Final = (
    "half_degree",
    "out_silent",
    "pushes",
    "lose_quick_commands",
    "hourly_drop",
)
_CHOICE_SETTINGS: Final = ("target_handling", "after_power", "tank_full_report", "power_format")


def settings_from_dict(raw: dict[str, Any], base: UnitSettings | None = None) -> UnitSettings:
    """Settings from a mapping (``home.yaml``, the control API); a key left out keeps ``base``'s
    value. Raises ``ValueError`` naming the key at fault."""
    base = base or UnitSettings()
    known = set(settings_to_dict(base)) | {"variant"}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ValueError(f"unknown setting {unknown[0]!r}")
    changes: dict[str, Any] = {}
    if "variant" in raw:
        if raw["variant"] not in VARIANT_MODES:
            raise ValueError(f"variant must be one of {', '.join(VARIANT_MODES)}")
        changes["modes"] = VARIANT_MODES[raw["variant"]]
    if "modes" in raw:
        modes = raw["modes"]
        if not isinstance(modes, list) or not all(isinstance(m, str) for m in modes):
            raise ValueError("modes must be a list of mode names")
        changes["modes"] = tuple(modes)
    if "capability_modes" in raw:
        modes = raw["capability_modes"]
        if modes is not None and (
            not isinstance(modes, list) or not all(isinstance(m, str) for m in modes)
        ):
            raise ValueError("capability_modes must be a list of mode names, or null")
        changes["capability_modes"] = tuple(modes) if modes is not None else None
    for key in _FLOAT_SETTINGS:
        if key in raw:
            value = raw[key]
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"{key} must be a number")
            changes[key] = float(value)
    for key in _BOOL_SETTINGS:
        if key in raw:
            if not isinstance(raw[key], bool):
                raise ValueError(f"{key} must be true or false")
            changes[key] = raw[key]
    for key in _CHOICE_SETTINGS:
        if key in raw:
            changes[key] = raw[key]
    if "target_range" in raw:
        value = raw["target_range"]
        if not (
            isinstance(value, list)
            and len(value) == 2
            and all(isinstance(v, int | float) and not isinstance(v, bool) for v in value)
        ):
            raise ValueError("target_range must be [low, high]")
        changes["target_range"] = (float(value[0]), float(value[1]))
    if "electricity_capability" in raw:
        value = raw["electricity_capability"]
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise ValueError("electricity_capability must be a whole number, or null")
        changes["electricity_capability"] = value
    if "groups" in raw:
        value = raw["groups"]
        if not isinstance(value, list) or not all(
            isinstance(v, int) and not isinstance(v, bool) for v in value
        ):
            raise ValueError("groups must be a list of group numbers")
        changes["groups"] = tuple(value)
    return replace(base, **changes)


# --- encodings ----------------------------------------------------------------------------------


def _temperature_bytes(temperature: float) -> tuple[int, int]:
    """A temperature as ``XMessageBody.parse_temperature`` reads it: ``(integer, decimal)``,
    the integer being twice the temperature plus 50 (truncated) and the decimal its tenths."""
    tenths = round(temperature * 10)
    integer = _clamp_byte(int(tenths / 5) + 50, top=0xFE)
    return integer, abs(tenths) % 10


def _clamp_byte(value: int, top: int = 0xFF) -> int:
    return min(max(value, 0), top)


def _duration_bytes(seconds: float) -> bytes:
    """Days (two bytes, most significant first), hours, minutes and seconds."""
    whole = max(int(seconds), 0)
    days, rest = divmod(whole, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    return min(days, 0xFFFF).to_bytes(2, "big") + bytes([hours, minutes, secs])


def _counter_bytes(value: int, length: int, *, bcd: bool) -> bytes:
    """``value`` in ``length`` bytes, most significant first: binary, or two BCD digits a byte
    (``XC144MessageBody.power_analysis_methods``)."""
    value = max(value, 0)
    if not bcd:
        top: int = 256**length - 1
        return min(value, top).to_bytes(length, "big")
    digits = f"{min(value, 10 ** (2 * length) - 1):0{2 * length}d}"
    return bytes(int(digits[i]) << 4 | int(digits[i + 1]) for i in range(0, 2 * length, 2))


def _pack_new_protocol(values: dict[int, bytes]) -> bytes:
    """Parameters as a reply packs them (``NewProtocolMessageBody.parse`` with five bytes of
    header each: tag, a zero, length)."""
    payload = bytearray([len(values)])
    for tag, value in values.items():
        payload += bytes([tag & 0xFF, tag >> 8, 0x00, len(value)]) + value
    return bytes(payload)


def _parse_new_protocol_set(body: bytes) -> dict[int, bytes]:
    """A new-protocol set's parameters (``MessageNewProtocolSet._body``: tag, length, value)."""
    params: dict[int, bytes] = {}
    count = body[1] if len(body) > 1 else 0
    pos = 2
    for _ in range(count):
        if pos + 3 > len(body):
            break
        tag = body[pos] | body[pos + 1] << 8
        length = body[pos + 2]
        params[tag] = bytes(body[pos + 3 : pos + 3 + length])
        pos += 3 + length
    return params


__all__ = [
    "AFTER_POWER",
    "FAN_SPEEDS",
    "GROUPS",
    "MODES",
    "NETWORKS",
    "POWER_FORMATS",
    "PRESETS",
    "SWINGS",
    "TANK_REPORTS",
    "TARGET_HANDLINGS",
    "VARIANT_MODES",
    "Command",
    "Connection",
    "PortaSplit",
    "UnitSettings",
    "UnitState",
    "b5_mode_value",
    "settings_from_dict",
    "settings_to_dict",
]
