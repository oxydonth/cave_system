"""The household's language for the messages ``cave`` sends (work package 73).

``input_select.cave_message_language`` of the notification package says it. It is asked when a
message is sent, with a short timeout, and whatever goes wrong means English: asking never delays
a command by more than ``TIMEOUT`` and never fails one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .texts import ENGLISH, GERMAN

if TYPE_CHECKING:
    from .context import Context

ENTITY = "input_select.cave_message_language"
GERMAN_OPTION = "Deutsch"
"""The setting's option for German; its other option is ``English``."""
TIMEOUT = 3.0
"""Seconds Home Assistant has to answer, after it has just answered for the same message."""


def message_language(ctx: Context) -> str:
    """``GERMAN`` when Home Assistant says so, else ``ENGLISH``. Never raises."""
    try:
        client = ctx.ha(timeout=TIMEOUT)
        state = client.get_state(ENTITY) if client is not None else None
        if state is not None and state.get("state") == GERMAN_OPTION:
            return GERMAN
    except Exception:  # whatever goes wrong, the message is sent, in English
        return ENGLISH
    return ENGLISH
