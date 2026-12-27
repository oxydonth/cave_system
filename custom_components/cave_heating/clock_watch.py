"""Notice a step of the server's clock, and say so (issue #259).

Home Assistant's timers, those of its ``schedule`` helpers among them, wait for a moment of the
wall clock. After the clock was changed, or the server slept, they switch at the wrong time until
Home Assistant is restarted, and nothing else tells the owner.

Every ``INTERVAL`` the time that the wall clock moved is compared with the time that the event
loop's monotonic clock moved. The interval is one of that monotonic clock, so it keeps running
whatever the wall clock does. Each check compares with the check before, never with the start:
against the start, many small corrections or steps would add up over weeks to a step that
never happened. Both clocks are of UTC, so daylight saving time is no step. On Linux the
monotonic clock stops while the server sleeps, so waking counts, rightly: the timers are late
then too.

The first reading is taken as early as the integration can, in ``async_setup``; a schedule may arm
its timer shortly before. The last one is kept in ``hass.data``, so a reload of the config entry
loses no step.

What stays unseen: two steps that cancel out between two checks, and a change made of parts that
are each no more than ``STEP``. The timers of the time between are wrong all the same.

Whatever the owner does, the controller is told at once (``HeatingRuntime.clock_stepped``): the
moments it keeps in memory move with a clock that was set back (``clock_step.py``). The
repair notice is not persistent, so the restart it asks for removes it. A failure here reaches no
other part of the heating.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .clock_step import ClockStep
from .const import DOMAIN
from .summer import Notification
from .texts import say

if TYPE_CHECKING:
    from .runtime import HeatingRuntime

_LOGGER = logging.getLogger(__name__)

INTERVAL: Final = timedelta(minutes=1)
STEP: Final = timedelta(minutes=5)
"""More than this between the two clocks from one check to the next is a step."""
ISSUE: Final = "clock_step"
READING: Final[HassKey[tuple[float, float]]] = HassKey(f"{DOMAIN}_clock_reading")
"""Where both clocks stood at the last check: wall, monotonic."""


def monotonic(hass: HomeAssistant) -> float:
    """The clock the event loop's timers count with."""
    return hass.loop.time()


@callback
def async_read_clocks(hass: HomeAssistant) -> tuple[float, float] | None:
    """Keep where both clocks stand now; returns where they stood before, if anywhere."""
    before = hass.data.get(READING)
    hass.data[READING] = (dt_util.utcnow().timestamp(), monotonic(hass))
    return before


@callback
def measured(hass: HomeAssistant) -> ClockStep | None:
    """How far the wall clock was changed since the last check; None when it was not."""
    if (before := hass.data.get(READING)) is None:
        return None
    now = dt_util.utcnow()
    wall, steady = now.timestamp() - before[0], monotonic(hass) - before[1]
    if abs(wall - steady) <= STEP.total_seconds():
        return None
    back = max(timedelta(seconds=steady - wall), timedelta(0))
    return ClockStep(now, back, timedelta(seconds=steady))


@callback
def stepped(hass: HomeAssistant) -> bool:
    """Whether the wall clock was changed since the last check."""
    return measured(hass) is not None


@callback
def async_watch_clock(hass: HomeAssistant, runtime: HeatingRuntime) -> CALLBACK_TYPE:
    """Check every ``INTERVAL`` from now on; returns the function that stops it."""
    failed = False

    @callback
    def check(_now: datetime) -> None:
        nonlocal failed
        try:
            step = measured(hass)
            async_read_clocks(hass)
            if step is not None:
                try:
                    _tell(hass, runtime)
                finally:
                    runtime.clock_stepped(step)
        except Exception:  # never disturbs the heating; logged once
            if not failed:
                failed = True
                _LOGGER.exception("The check for a step of the server's clock failed")

    return async_track_time_interval(hass, check, INTERVAL, cancel_on_shutdown=True)


@callback
def _tell(hass: HomeAssistant, runtime: HeatingRuntime) -> None:
    """The repair notice and one message, once until Home Assistant starts again."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    # Active means raised since this start of Home Assistant, also before a reload of the entry.
    if issue is not None and issue.active:
        return
    _LOGGER.warning(
        "The server's clock was changed or the server slept; "
        "check that the clock is right, then restart Home Assistant"
    )
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE,
    )
    runtime.notify(Notification(ISSUE, say("clock_title"), say("clock_step")))
