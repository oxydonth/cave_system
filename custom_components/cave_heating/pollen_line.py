"""The line a high day of pollen adds to "Airing" and to the evening summer hint (concept
section 22.7, rule U18).

It reads ``sensor.cave_pollen`` of ``cave_dwd`` at the moment a message is made. Without the
entity, a known level or a high day there is no line; a failure in reading costs the line, never
the message. Nothing else of the heating reads it (U19).
"""

from __future__ import annotations

from typing import Final

from homeassistant.core import HomeAssistant

from .language import Said
from .texts import say

POLLEN: Final = "sensor.cave_pollen"
AIRING: Final = "pollen_airing"
EVENING: Final = "pollen_evening"
# The levels a high day can have, and their word; a high day starts at 1 at the lowest.
_LEVELS: Final = {
    1.0: "pollen_low",
    1.5: "pollen_low_to_medium",
    2.0: "pollen_medium",
    2.5: "pollen_medium_to_high",
    3.0: "pollen_high",
}


def pollen_line(hass: HomeAssistant, key: str) -> Said | str:
    """The sentence of ``key`` with today's level on a high day, else ``""``."""
    try:
        state = hass.states.get(POLLEN)
        if state is None or state.attributes.get("high_today") is not True:
            return ""
        word = _LEVELS.get(float(state.state))
        return "" if word is None else say(key, level=say(word))
    except Exception:  # the message goes out without the line, whatever the entity holds
        return ""


def with_line(text: Said, line: object) -> Said:
    """``text`` with the line after it; ``text`` as it is without one."""
    return say("with_pollen", text=text, pollen=line) if line else text
