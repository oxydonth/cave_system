"""Notice a step of the server's clock, and say so (issue #259).

Home Assistant's timers, those of its ``schedule`` helpers among them, wait for a moment of the
wall clock. After the clock was changed, or the server slept, they switch at the wrong time until
Home Assistant is restarted, and nothing else tells the owner.

Every ``INTERVAL`` the time that the wall clock moved is compared with the time that the event
loop's monotonic clock moved. The interval is one of that monotonic clock, so it keeps running
whatever the wall clock does. Each check compares with the check before, never with the start:
the small corrections of time synchronisation (at most 0.2 seconds in five minutes) would add up
over weeks to a step that never happened. Both clocks are of UTC, so daylight saving time is no
step. On Linux the monotonic clock stops while the server sleeps, so waking counts, rightly: the
timers are late then too.

Nothing is stored and nothing is switched. The repair notice is not persistent, so the restart it
asks for removes it. A failure here reaches no other part of the heating.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .summer import Notification
from .texts import say

if TYPE_CHECKING:
    from .runtime import HeatingRuntime

_LOGGER = logging.getLogger(__name__)

INTERVAL: Final = timedelta(minutes=5)
STEP: Final = timedelta(minutes=5)
"""More than this between the two clocks within one interval is a step."""
ISSUE: Final = "clock_step"


def monotonic(hass: HomeAssistant) -> float:
    """The clock the event loop's timers count with."""
    return hass.loop.time()


@callback
def async_watch_clock(hass: HomeAssistant, runtime: HeatingRuntime) -> CALLBACK_TYPE:
    """Check from now on; returns the function that stops it."""

    def read() -> tuple[float, float]:
        return dt_util.utcnow().timestamp(), monotonic(hass)

    before: tuple[float, float] | None = None
    failed = False

    @callback
    def check(_now: datetime | None = None) -> None:
        nonlocal before, failed
        try:
            wall, steady = read()
            last, before = before, (wall, steady)
            if last is None:
                return
            if abs((wall - last[0]) - (steady - last[1])) > STEP.total_seconds():
                _tell(hass, runtime)
        except Exception:  # never disturbs the heating; logged once
            if not failed:
                failed = True
                _LOGGER.exception("The check for a step of the server's clock failed")

    check()  # where both clocks stand now
    return async_track_time_interval(hass, check, INTERVAL, cancel_on_shutdown=True)


@callback
def _tell(hass: HomeAssistant, runtime: HeatingRuntime) -> None:
    """The repair notice and one message, once until Home Assistant starts again."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    # Active means raised since this start of Home Assistant, also before a reload of the entry.
    if issue is not None and issue.active:
        return
    _LOGGER.warning("The server's clock was changed or the server slept; restart Home Assistant")
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE,
    )
    runtime.notify(Notification(ISSUE, say("clock_title"), say("clock_step")))
