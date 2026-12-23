"""The services of concept section 5.2, registered once when the integration is set up."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

import probatio as vol
from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids
from homeassistant.util import dt as dt_util

from .book import Book
from .const import (
    ATTR_DURATION,
    DOMAIN,
    HOLD_DEFAULT_DURATION,
    HOLD_MAX_DURATION,
    SERVICE_BOOST,
    SERVICE_HOLD,
    SERVICE_MONTH,
    SERVICE_RELEASE,
    SERVICE_RELOAD,
    SERVICE_RESUME_SCHEDULE,
)
from .month import Room, answer
from .month_days import MONTH_PATTERN, Range, default_month, midnight, month_of, ranges
from .open_windows import sources as window_sources

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime


def _longer_than_zero(value: timedelta) -> timedelta:
    if value <= timedelta(0):
        raise vol.Invalid("must last longer than zero")
    return value


def _hold_duration(value: timedelta) -> timedelta:
    value = _longer_than_zero(value)
    if value > HOLD_MAX_DURATION:
        raise vol.Invalid(f"a hold lasts at most {HOLD_MAX_DURATION}")
    return value


HOLD_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_domain(CLIMATE_DOMAIN),
        vol.Optional(ATTR_DURATION, default=HOLD_DEFAULT_DURATION): vol.All(
            cv.positive_time_period, _hold_duration
        ),
    }
)
RELEASE_SCHEMA = vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_domain(CLIMATE_DOMAIN)})
BOOST_SCHEMA = cv.make_entity_service_schema(
    {
        vol.Optional(ATTR_DURATION): vol.All(cv.positive_time_period, _longer_than_zero),
        # What a room's thermostats accept is checked per room, with the range in the message.
        vol.Optional(ATTR_TEMPERATURE): vol.Coerce(float),
    }
)
RESUME_SCHEMA = cv.make_entity_service_schema({})
ATTR_MONTH = "month"
MONTH_SCHEMA = vol.Schema({vol.Optional(ATTR_MONTH): vol.Match(MONTH_PATTERN)})
# How long one range's statistics may take before the month is answered without them.
STATISTICS_TIMEOUT = 60

_LOGGER = logging.getLogger(__name__)

# How many calls of ``month`` may wait while one is answered: one more is refused.
MONTH_WAITING = 8


class Turns:
    """One month at a time, and no queue without end (Y15)."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._asked = 0

    async def __aenter__(self) -> None:
        if self._asked > MONTH_WAITING:  # one is answered and MONTH_WAITING wait
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="month_busy")
        self._asked += 1
        try:
            await self._lock.acquire()
        except BaseException:
            self._asked -= 1
            raise

    async def __aexit__(self, *_: object) -> None:
        self._asked -= 1
        self._lock.release()


def _runtime(hass: HomeAssistant) -> HeatingRuntime:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    runtime: HeatingRuntime = entries[0].runtime_data
    return runtime


def _target_rooms(
    hass: HomeAssistant, runtime: HeatingRuntime, call: ServiceCall
) -> list[RoomRuntime]:
    """The rooms a call targets, by their thermostats ``climate.cave_<room>``.

    An entity named directly that is not a room thermostat is refused, and so is a target that
    reaches no room thermostat at all, so that a mistaken call never passes silently.
    """
    selected = async_extract_referenced_entity_ids(hass, TargetSelection(call.data))
    rooms: dict[str, RoomRuntime] = {}
    for entity_id in sorted(selected.referenced):
        room = runtime.room_for_climate(entity_id)
        if room is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_a_room",
                translation_placeholders={"entity": entity_id},
            )
        rooms[room.config.id] = room
    for entity_id in sorted(selected.indirectly_referenced):
        if (room := runtime.room_for_climate(entity_id)) is not None:
            rooms[room.config.id] = room
    if not rooms:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_room")
    return list(rooms.values())


def month_rooms(runtime: HeatingRuntime) -> list[Room]:
    """The rooms of the applied file, as the month reads them."""
    config = runtime.config
    watched_windows = {room.id for room in window_sources(config)}
    found = [
        Room(
            room.id,
            room.name,
            heated=True,
            temperature=room.temperature_sensor or f"sensor.cave_{room.id}_temperature",
            thermostat=room.temperature_sensor is None,
            humidity=room.humidity_sensor,
            mould=config.mould is not None and room.mould_guarded,
            windows=room.id in watched_windows,
        )
        for room in config.rooms
    ]
    found += [
        Room(
            watched.id,
            watched.name,
            heated=False,
            temperature=watched.temperature_sensor,
            humidity=watched.humidity_sensor,
            mould=config.mould is not None and watched.mould_guarded,
            windows=watched.id in watched_windows,
        )
        for watched in config.watched_rooms
    ]
    return found


async def _statistics(
    hass: HomeAssistant, spans: dict[str, Range], wanted: set[str]
) -> dict[str, Any] | None:
    """Y15: the hourly statistics of the three ranges and of these sensors only, one query at a
    time. ``None`` when they cannot be read."""
    # An empty set would ask the recorder for every statistic there is.
    if not wanted:
        return {key: {} for key in spans}
    found: dict[str, Any] = {}
    try:
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period

        instance = get_instance(hass)
        zone = dt_util.get_default_time_zone()
        for key, span in spans.items():
            if not len(span):
                found[key] = {}
                continue
            async with asyncio.timeout(STATISTICS_TIMEOUT):
                found[key] = await instance.async_add_executor_job(
                    statistics_during_period,
                    hass,
                    midnight(span.first, zone),
                    midnight(span.last + timedelta(days=1), zone),
                    wanted,
                    "hour",
                    {"temperature": "°C"},
                    {"mean", "min", "max"},
                )
    except Exception:  # whatever the recorder does, the month answers
        _LOGGER.warning("The statistics for the month could not be read", exc_info=True)
        return None
    return found


async def async_month(
    hass: HomeAssistant, runtime: HeatingRuntime, month: str | None, turns: Turns
) -> dict[str, Any]:
    """The answer of ``cave_heating.month``."""
    book = runtime.book
    if runtime.config.insights is None or book is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="month_off")
    today: date = dt_util.now().date()
    month = month or default_month(today)
    if month > month_of(today):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="month_future")
    first = min(book.days, default=today.isoformat())[:7]
    if month < first:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="month_before")
    spans = ranges(month, today)
    rooms = month_rooms(runtime)
    outdoor = (
        "sensor.cave_outdoor_temperature"
        if runtime.config.outdoor_temperature is not None
        else None
    )
    wanted = {
        statistic
        for room in rooms
        for statistic in (room.temperature, room.humidity)
        if statistic is not None
    }
    if outdoor is not None:
        wanted.add(outdoor)
    reminder = runtime.config.window_reminder
    async with turns:
        statistics = await _statistics(hass, spans, wanted)
        # Off the event loop, on a copy: the book gets its next day while this runs.
        seen = Book()
        seen.names, seen.days = dict(book.names), dict(book.days)
        return await hass.async_add_executor_job(
            partial(
                answer,
                seen,
                spans,
                dt_util.get_default_time_zone(),
                today=today,
                rooms=rooms,
                groups=reminder.guess_shared if reminder is not None else (),
                outdoor=outdoor,
                statistics=statistics,
            )
        )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload``, ``hold``, ``release``, ``boost``, ``resume_schedule`` and ``month``.

    ``boost`` and ``resume_schedule`` target room thermostats (``climate.cave_<room>``), so a
    room can be chosen by its entity, its device or its area.

    ``reload`` changes the applied configuration and requires an administrator: it is registered
    as an admin service, so a call made by a user who is not an administrator is refused, while a
    call with no user (``cave apply`` with the script token, or an internal call) is allowed, as
    Home Assistant allows for its own admin services. ``month`` changes nothing, answers and is
    open to any logged-in user. The comfort controls (``hold``, ``release``,
    ``boost`` and ``resume_schedule``) stay open to any logged-in user.
    """

    async def reload(call: ServiceCall) -> None:
        # An invalid file fails the call, so `cave apply` can tell the user the new
        # configuration was not taken. As a validation error it reaches a REST caller as a 400
        # with this message, and Home Assistant does not log it as an error.
        result = await _runtime(hass).async_reload()
        if result.config is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )

    async def hold(call: ServiceCall) -> None:
        _runtime(hass).hold(call.data[ATTR_ENTITY_ID], call.data[ATTR_DURATION])

    async def release(call: ServiceCall) -> None:
        _runtime(hass).release(call.data[ATTR_ENTITY_ID])

    async def boost(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        rooms = _target_rooms(hass, runtime, call)
        temperature = call.data.get(ATTR_TEMPERATURE)
        for room in rooms:  # all or none: refused before any room is boosted
            runtime.refuse_if_off(room)
            if temperature is not None:
                runtime.accepted(room.limits, temperature)
        for room in rooms:
            runtime.boost(room, call.data.get(ATTR_DURATION), call.data.get(ATTR_TEMPERATURE))

    turns = Turns()

    async def month(call: ServiceCall) -> ServiceResponse:
        return await async_month(hass, _runtime(hass), call.data.get(ATTR_MONTH), turns)

    async def resume_schedule(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        for room in _target_rooms(hass, runtime, call):
            runtime.resume_schedule(room)

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
    hass.services.async_register(DOMAIN, SERVICE_HOLD, hold, schema=HOLD_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_RELEASE, release, schema=RELEASE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_BOOST, boost, schema=BOOST_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_RESUME_SCHEDULE, resume_schedule, schema=RESUME_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_MONTH,
        month,
        schema=MONTH_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
