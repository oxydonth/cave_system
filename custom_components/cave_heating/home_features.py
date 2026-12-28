"""The features of the whole home that implement :class:`features.Feature` (work package 57).

Each holds what ``runtime.py`` once held for it. ``runtime.py`` lists them in
``HeatingRuntime._features``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components.weather import WeatherEntityFeature
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import CoreState, State
from homeassistant.util import dt as dt_util

from .clock_step import ClockStep
from .const import DOMAIN
from .features import DeclaredEntity, Feature, named
from .logic import (
    UNAVAILABLE_STATES,
    AwayTracker,
    PresenceReadings,
    presence_of,
    restored_start,
    sensor_fresh,
    someone_home,
)
from .schema import Timing
from .source_retry import SourceRetry
from .summer import (
    DayClock,
    DayMeans,
    Outcome,
    Season,
    SummerConfig,
    SummerMode,
    forecast_means,
)
from .values import moment, number

if TYPE_CHECKING:
    from .runtime import HeatingRuntime
    from .schema import HeatingConfig

_LOGGER = logging.getLogger(__package__)

# Concept section 5.7: ``sensor.cave_outdoor_temperature`` and ``sensor.cave_season``. The first is
# also the name of its value in the diagnostics download.
OUTDOOR_TEMPERATURE: Final = "outdoor_temperature"
SEASON: Final = "season"

# The units an outdoor temperature may come in, and how each becomes °C.
_TEMPERATURE_UNITS: Final[dict[object, Callable[[float], float]]] = {
    "°C": lambda value: value,
    "°F": lambda value: (value - 32) * 5 / 9,
}


def _outdoor_celsius(source: str, state: State | None) -> float | None:
    """The outdoor temperature's source's temperature in °C, however old: a weather entity's
    attribute ``temperature``, a sensor's state; ``None`` while it is missing, unavailable, not
    a number or has no unit of temperature."""
    if state is None or state.state in UNAVAILABLE_STATES:
        return None
    if source.startswith("weather."):
        value = number(state.attributes.get("temperature"))
        unit = state.attributes.get("temperature_unit")
    else:
        value = number(state.state)
        unit = state.attributes.get("unit_of_measurement")
    if value is None or unit not in _TEMPERATURE_UNITS:
        return None
    return round(_TEMPERATURE_UNITS[unit](value), 2)


class PresenceFeature(Feature[None]):
    """Who is at home (concept section 5.5): the readings of the presence entities and since
    when nobody is home. It always exists; its two keys are in the state file's ``home``."""

    name = "the presence"
    # The home's away is worked out under the mode the summer mode sets; and guest mode counts the
    # residents from what stood before (G3 of section 5.19).
    after = ("the summer mode", "guest mode")
    home_keys = ("nobody_home_since", "presence")
    # Who is at home. Its keys of ``home`` are left out by ``TO_REDACT`` of ``diagnostics.py``.
    shows = None
    words = "failing_presence"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, home: Mapping[str, Any]) -> None:
        """``home`` is the state file's ``home`` as it was at the start."""
        super().__init__(host)
        now = dt_util.utcnow()
        self.away = AwayTracker(host.config.away_delay)
        # Restored, so that a restart neither restarts the away delay nor, while the trackers
        # are still loading, counts the home as occupied (concept section 5.5, start-up).
        # One stored by a clock that was ahead starts now (issue #169).
        nobody_since = moment(home.get("nobody_home_since"))
        self.away.nobody_home_since = (
            None
            if nobody_since is None
            else restored_start(nobody_since, now, "since when nobody is home")
        )
        grace = Timing().presence_unavailable_grace
        self.readings = host.restored_part(
            "the presence",
            lambda: PresenceReadings(grace),
            lambda presence: presence.restore(home.get("presence"), now),
        )

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        self.away.delay = config.away_delay
        self.readings.grace = config.timing.presence_unavailable_grace

    def hears(self) -> Iterable[str]:
        return self.host.config.presence

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        if state is None and not self.host.started:
            return  # not loaded yet: a restored reading stands meanwhile
        try:
            reading = presence_of(entity_id, state.state if state else None)
            self.readings.update(entity_id, reading, now)
        except Exception:  # fails warm: what it said before says nothing of now
            self.readings.forget(entity_id)
            raise

    def residents(self, now: datetime) -> bool:
        """Whether the entities of ``presence`` count as somebody at home (section 5.4)."""
        return someone_home(
            self.readings.effective(entity_id, now) for entity_id in self.host.config.presence
        )

    def read_home(self, now: datetime) -> None:
        # G2 of concept section 5.19, and the one place guest mode counts as presence. Without
        # ``presence`` somebody is home either way: the helper is never one reading beside an
        # empty list.
        try:
            home = self.host.guest_on or self.residents(now)
        except Exception:  # fails warm (section 5.4): somebody is home until it can be read
            self.away.update(True, now)
            raise
        self.away.update(home, now)

    def clock_stepped(self, step: ClockStep) -> None:
        step.starts(self.away, "nobody_home_since")
        self.readings.clock_stepped(step)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        return [self.away.next_deadline(now), self.readings.next_deadline(now)]

    def store_home(self) -> Mapping[str, Any]:
        since = self.away.nobody_home_since
        return {
            "nobody_home_since": since.isoformat() if since else None,
            "presence": self.host.part("the presence", self.readings.to_dict, "home", "presence"),
        }


#: What the download has of each day the summer mode judged (concept section 5.7, S8).
_DAY_SHOWN: Final = frozenset({"start", "label", "hours", "length_hours", "mean"})


class SummerFeature(Feature[None]):
    """The summer mode (concept section 5.7): its season and who set the home mode. It always
    exists; the outdoor temperature's days are judged by it (:class:`OutdoorFeature`). Its part
    of the state file is ``summer``, and ``set_by`` and the hold are keys of ``home``.
    """

    name = "the summer mode"
    # It judges the outdoor temperature's days.
    after = ("the outdoor temperature",)
    key = "summer"
    home_keys = ("set_by", "held", "held_season")
    entities = (
        DeclaredEntity(
            platform=Platform.SENSOR, key=SEASON, wanted=lambda config: config.summer is not None
        ),
    )
    # The weather's, and nobody's: who set the home mode and its hold are keys of ``home``.
    shows = frozenset(
        {
            *("season", "since", "last_known", "warm", "cold", "missing", "days"),
            "weather_missing",
        }
    )
    words = "failing_summer"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: object, home: Mapping[str, Any]) -> None:
        super().__init__(host)

        def first() -> SummerMode:
            mode = SummerMode()
            mode.restore_owner(host.home_mode, {})
            return mode

        def fill(mode: SummerMode) -> None:
            mode.restore(stored)
            mode.restore_owner(host.home_mode, home)

        self.mode = host.restored_part("the summer mode", first, fill)

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        shown = super().download(name, entry, config)
        if isinstance(shown, dict) and "days" in shown:
            days = shown["days"]
            shown["days"] = (
                [named(day, _DAY_SHOWN) for day in days]
                if isinstance(days, list)
                else named(days, ())
            )
        return shown

    def store(self) -> Any:
        return self.mode.to_dict()

    def store_home(self) -> Mapping[str, Any]:
        return self.mode.owner_to_dict()

    def unconfigured(self) -> None:
        """The file has no ``summer:`` block: the summer mode's own ``off`` returns to
        ``auto``."""
        self._apply(self.mode.unconfigured(self.host.home_mode))

    def take(self, items: list[Any], now: datetime) -> None:
        """Days of the outdoor temperature have ended: judge them, or without a ``summer:``
        block only record them."""
        host = self.host
        summer = host.config.summer
        if summer is None:
            self.mode.record(items)
            return
        before = self.mode.season
        self._apply(self.mode.judge(items, host.home_mode, summer, now))
        self._ask_forecast(summer, before)

    def _ask_forecast(self, summer: SummerConfig, before: Season) -> None:
        """S10: after a judgement that found summer and left it, ask for the hourly forecast.

        A judgement runs once a day, when a day has ended, so the forecast is asked at most once
        a day. Only while ``forecast_days`` is at least 1, the source has a value (S1) and the
        days are calendar days, and only when this judgement changed nothing of the season, so
        that the home mode changes at most once a day (S5). Whether the source has an hourly
        forecast at all is ``_forecast_hours``'s to find out. The answer is judged when it comes
        (``_judge_forecast``).
        """
        host = self.host
        source = host.config.outdoor_temperature
        days = host.days
        if (
            summer.forecast_days < 1
            or source is None
            or days is None
            or not days.clock.calendar
            or before is not Season.SUMMER
            or self.mode.season is not Season.SUMMER
            or host.outdoor is None
        ):
            return
        host.entry.async_create_task(
            host.hass,
            self._judge_forecast(source, days.day_start),
            f"{DOMAIN} forecast",
            eager_start=False,
        )

    async def _judge_forecast(self, source: str, day_start: datetime) -> None:
        """S10: the forecast's means of the running day and the next; cold enough, it ends
        summer. Nothing is done when the answer is empty, or when the configuration, the
        running day or the season changed while it was asked for."""
        host = self.host
        hours = await self._forecast_hours(source)
        summer = host.config.summer
        days = host.days
        if (
            not hours
            or not host.running
            or summer is None
            or days is None
            or days.day_start != day_start
            or host.config.outdoor_temperature != source
        ):
            return
        forecast = forecast_means(
            hours, days.clock, day_start, summer.forecast_days, summer.min_coverage
        )
        _LOGGER.debug(
            "The forecast for the summer mode: %s",
            ", ".join(f"{day.label} {day.mean} ({day.hours:g} h)" for day in forecast),
        )
        outcome = self.mode.forecast(forecast, host.home_mode, summer, dt_util.utcnow())
        if self.mode.season is Season.SUMMER:
            return
        _LOGGER.info("The forecast ends summer: the season is %s", self.mode.season)
        self._apply(outcome)
        host.evaluate()

    async def _forecast_hours(self, source: str) -> list[tuple[datetime, float]]:
        """The weather entity's hourly forecast as times and °C, through the action
        ``weather.get_forecasts``; empty when it has none (a sensor, or a weather entity without
        an hourly forecast) or the answer fails (S10).

        Met.no's entity answers from the forecast it fetched with its last request: nothing is
        sent for it (R1).
        """
        state = self.host.hass.states.get(source)
        if state is None:
            return []
        features = state.attributes.get("supported_features")
        convert = _TEMPERATURE_UNITS.get(state.attributes.get("temperature_unit"))
        if (
            not isinstance(features, int)
            or not features & WeatherEntityFeature.FORECAST_HOURLY
            or convert is None
        ):
            return []
        try:
            async with asyncio.timeout(self.host.forecast_timeout):
                response = await self.host.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {ATTR_ENTITY_ID: source, "type": "hourly"},
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # the measured days decide alone; nothing is told
            _LOGGER.debug("The forecast of %s is not available: %r", source, err)
            return []
        answer = response.get(source) if isinstance(response, Mapping) else None
        entries = answer.get("forecast") if isinstance(answer, Mapping) else None
        hours: list[tuple[datetime, float]] = []
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, Mapping):
                continue
            at = entry.get("datetime")
            when = dt_util.parse_datetime(at) if isinstance(at, str) else None
            value = number(entry.get("temperature"))
            if when is not None and when.tzinfo is not None and value is not None:
                hours.append((when, convert(value)))
        return hours

    def _apply(self, outcome: Outcome) -> None:
        """Set the home mode the summer mode asks for, and send what it tells (S5, S9)."""
        if outcome.mode is not None:
            _LOGGER.info(
                "The summer mode sets the home mode to %s (season %s)",
                outcome.mode,
                self.mode.season,
            )
            self.host.change_home_mode(outcome.mode)
        for note in outcome.notifications:
            self.host.notify(note)


class OutdoorFeature(Feature[None]):
    """The outdoor temperature (concept section 5.7, S1 and S8): the source's reading and its
    days, which the summer mode judges. It always exists and has days while the file names a
    source. Its part of the state file is the running day, ``summer_day``, taken at checkpoints
    (``DayMeans.kept``).
    """

    name = "the outdoor temperature"
    key = "summer_day"
    entities = (
        DeclaredEntity(
            platform=Platform.SENSOR,
            key=OUTDOOR_TEMPERATURE,
            wanted=lambda config: config.outdoor_temperature is not None,
        ),
    )
    shows = frozenset({"day_start", "weighted", "covered", "at"})
    words = "failing_outdoor"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored_day: object) -> None:
        super().__init__(host)
        #: ``sensor.cave_outdoor_temperature``, as the last evaluation read it.
        self.value: float | None = None
        self.days: DayMeans | None = None
        #: The running day as stored, kept until a valid file names a source.
        self.stored_day = stored_day
        # While the source has no temperature, it is asked to update every five minutes.
        self.retry = SourceRetry(host.hass, host.entry, self._to_ask)

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        """The present value beside its part, the running day."""
        return {OUTDOOR_TEMPERATURE: self.value, **super().reports(stored)}

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        """The value is a number, and is shown."""
        if name == OUTDOOR_TEMPERATURE:
            return entry
        return super().download(name, entry, config)

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        """The outdoor temperature's days (concept section 5.7, S1), kept across a reload.

        The running day is kept while the length of a day and the time zone stay; otherwise it
        is begun anew. The first time, it is the running day stored before a restart (S8).
        """
        if config.outdoor_temperature is None:
            self.days = None
            self.value = None
            return
        clock = DayClock(config.timing.summer_day, dt_util.get_default_time_zone())
        coverage = (config.summer or SummerConfig()).min_coverage
        old = self.days
        if old is None or old.clock.length != clock.length or old.clock.zone != clock.zone:
            stored = self.stored_day
            self.stored_day = None

            def new() -> DayMeans:
                return DayMeans(clock, coverage, now)

            self.days = (
                new()
                if stored is None
                else self.host.restored_part(
                    "the outdoor day", new, lambda days: days.restore(stored)
                )
            )
        else:
            old.min_coverage = coverage

    def sensors(self) -> Iterable[str]:
        source = self.host.config.outdoor_temperature
        return () if source is None else (source,)

    def read_home(self, now: datetime) -> None:
        try:
            self._step(now)
        except Exception as err:  # the controller's guard logs it and goes on
            self.value = None
            err.add_note("Counting the outdoor temperature failed; it counts as missing")
            raise

    def clock_stepped(self, step: ClockStep) -> None:
        if self.days is not None:
            self.days.clock_stepped(step)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        host = self.host
        if self.days is None or not host.started:
            return []
        moments = [self.days.next_boundary()]
        if self.value is not None and host.config.outdoor_temperature is not None:
            last = host.sensor_last_report(host.config.outdoor_temperature)
            if last is not None:
                moments.append(last + host.config.timing.outdoor_stale)
        return moments

    def store(self) -> Any:
        """The running day as of its last checkpoint (S8)."""
        if self.days is None:
            return self.stored_day
        return self.host.part("the outdoor day", self.days.kept, "summer_day")

    def stopping(self, now: datetime) -> None:
        """Count the running day up to now: the time until the next start counts as without a
        value (S1, S8)."""
        if self.days is not None:
            self.days.stop(now)

    def _read(self, now: datetime) -> tuple[float | None, datetime | None]:
        """The source's temperature in °C, or ``None``, and until when it is valid: its newest
        report plus ``outdoor_stale``.

        ``None`` while the source is missing, unavailable or not a number, has no unit of
        temperature, or its newest report is older than ``outdoor_stale``. The newest report is
        judged as a room sensor's (section 5.4): a weather entity renews it at every poll, a
        Zigbee2MQTT device by its ``last_seen``.
        """
        host = self.host
        source = host.config.outdoor_temperature
        if source is None:
            return None, None
        state = host.hass.states.get(source)
        celsius = _outdoor_celsius(source, state)
        if celsius is None:
            return None, None
        last = host.sensor_last_report(source)
        stale = host.config.timing.outdoor_stale
        if last is None or not sensor_fresh(last, now, stale):
            return None, None
        return celsius, last + stale

    def _to_ask(self) -> str | None:
        """The source, when it is to be asked to update (``source_retry.py``): Home Assistant
        is running (started, not stopping) and the source has no temperature (unavailable,
        unknown, not a number or no unit of temperature). Not when it only has not reported for
        ``outdoor_stale``: asking a sensor that does not poll writes its last value again, which
        would renew its report without a new reading."""
        host = self.host
        source = host.config.outdoor_temperature
        if (
            source is None
            or not host.running
            or not host.started
            or host.hass.state is not CoreState.running
        ):
            return None
        state = host.hass.states.get(source)
        if state is None or _outdoor_celsius(source, state) is not None:
            return None
        return source

    def _step(self, now: datetime) -> None:
        """Count the outdoor temperature into its day; judge each day that has ended (S1, S4).

        Nothing is counted or switched before Home Assistant has finished starting (S8): the
        time until then counts as without a value, as the time it was stopped does. A value is
        counted until its newest report plus ``outdoor_stale`` at the latest, even when no
        evaluation runs at that moment. Without a ``summer:`` block in a file that was read the
        summer mode's own ``off`` returns to ``auto``; while no file could be read at all (the
        applied copy missing or invalid at a start), nothing of the summer mode is changed.
        """
        host = self.host
        self.value, valid_until = self._read(now)
        self.retry.follow()
        if not host.started:
            return
        if host.config.summer is None and host.loaded:
            host.summer_feature.unconfigured()
        if self.days is None:
            return
        items = self.days.observe(now, self.value, valid_until)
        if items:
            host.summer_feature.take(items, now)
