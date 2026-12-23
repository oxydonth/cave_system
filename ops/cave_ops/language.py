"""The household's language, for the messages ``cave`` sends (work package 73) and for the
dashboard it regenerates (work package 79).

``input_select.cave_message_language`` of the notification package says it. It is asked with a
short timeout, and asking never delays a command by more than ``TIMEOUT`` and never fails one.
For a message whatever goes wrong means English; for the dashboard it means "no answer", and the
dashboard keeps the language it has (``dashboard.language``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .texts import ENGLISH, GERMAN

if TYPE_CHECKING:
    from .context import Context

ENTITY = "input_select.cave_message_language"
GERMAN_OPTION = "Deutsch"
ENGLISH_OPTION = "English"
"""The setting's options."""
TIMEOUT = 3.0
"""Seconds Home Assistant has to answer."""


def message_language(ctx: Context) -> str:
    """``GERMAN`` when Home Assistant says so, else ``ENGLISH``. Never raises."""
    return answered_language(ctx) or ENGLISH


def answered_language(ctx: Context) -> str | None:
    """``GERMAN`` or ``ENGLISH`` as the setting says, else ``None``: Home Assistant does not
    answer (down, slow, a token it refuses, none yet), the setting is not there, or its state is
    none of its options (``unknown``, ``unavailable``). Never raises."""
    try:
        client = ctx.ha(timeout=TIMEOUT)
        state = client.get_state(ENTITY) if client is not None else None
        option = state.get("state") if state is not None else None
        if option == GERMAN_OPTION:
            return GERMAN
        if option == ENGLISH_OPTION:
            return ENGLISH
    except Exception:  # whatever goes wrong, there is no answer
        return None
    return None
