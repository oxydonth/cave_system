"""How something is told: ``script.cave_notify`` for each recipient and, when no call of it
worked, a persistent notification in the UI (concept sections 4.5 and 6).

Copied into every integration that sends through this module, since no integration imports
another; a test holds the copies identical and names the integrations that have one
(``tests/telling/test_telling.py``). It uses only ``language.py`` beside it.

The fields of a :class:`Note` are those of the script's. A field that has the script's default is
not sent. Nothing here raises, and a log line holds the type of an error and nothing else: an
error's words can repeat the message.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final

from .language import current, written

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__package__)

NOTIFY_SCRIPT: Final = "cave_notify"
CLEAR_SCRIPT: Final = "cave_notify_clear"


class Told(StrEnum):
    """How far a note came."""

    # A call of the script worked. In the last phase of a shutdown Home Assistant refuses new
    # runs without an error, so this can then mean that nothing was shown.
    SENT = "sent"
    SHOWN = "shown"  # in the UI only
    NEITHER = "neither"


@dataclass(frozen=True, slots=True)
class Note:
    """One thing to tell. ``title``, ``message`` and what an action says are written in the
    setting's language when it is sent; a plain text stays as it is."""

    title: str
    message: str
    notification_id: str
    _: KW_ONLY
    ui_message: str | None = None  # what the UI says instead of the message
    actions: Sequence[Mapping[str, str]] = ()
    copy: bool = True  # False: in the UI only
    tag: str | None = None
    tv: bool = False
    later: bool = False


async def send(
    hass: HomeAssistant,
    note: Note,
    recipients: tuple[str, ...] = (),
    *,
    limit: float | None = None,
) -> Told:
    """Call the script once for each of ``recipients``, with its ``notify_service``, or once
    without a name. ``tv`` goes with the first call only; ``limit`` is the seconds each call is
    given. A recipient that fails does not keep the note from the others. When no call worked,
    the note is shown in the UI."""
    language = current(hass)
    shown = {
        "title": written(note.title, language),
        "message": written(note.message, language),
        "notification_id": note.notification_id,
    }
    fields: dict[str, Any] = dict(shown)
    if not note.copy:
        fields["copy"] = False
    if note.ui_message is not None:
        fields["ui_message"] = shown["message"] = written(note.ui_message, language)
        fields["message"] = written(note.message, language)
    if note.actions:
        fields["actions"] = [
            {name: written(value, language) for name, value in action.items()}
            for action in note.actions
        ]
    if note.tag:
        fields["tag"] = note.tag
    if note.later:
        fields["later"] = True
    if not hass.services.has_service("script", NOTIFY_SCRIPT):
        _LOGGER.warning(
            "script.%s does not exist: the message is shown in Home Assistant only", NOTIFY_SCRIPT
        )
    sent = False
    for index, service in enumerate(recipients or (None,)):
        data = dict(fields)
        if service is not None:
            data["notify_service"] = service
        if note.tv and note.copy and not index:
            data["tv"] = True
        sent = await _script(hass, NOTIFY_SCRIPT, data, limit) or sent
    if sent:
        return Told.SENT
    try:
        await hass.services.async_call("persistent_notification", "create", shown, blocking=True)
    except Exception as err:  # said in the log only
        _LOGGER.error("The message could not be shown (%s)", type(err).__name__)
        return Told.NEITHER
    return Told.SHOWN


async def clear(
    hass: HomeAssistant,
    tag: str,
    recipients: tuple[str, ...] = (),
    *,
    notice: bool = True,
    limit: float | None = None,
) -> None:
    """Take back what was sent with ``tag``, from each recipient's phone and, with ``notice``,
    from the UI, where ``tag`` is the notification's id. When no call of the script worked, the
    UI alone is cleared."""
    sent = False
    for service in recipients or (None,):
        data = {"notification_id": tag, "tag": tag} if notice else {"tag": tag}
        if service is not None:
            data["notify_service"] = service
        sent = await _script(hass, CLEAR_SCRIPT, data, limit) or sent
    if notice and not sent:
        await dismiss(hass, tag)


async def dismiss(hass: HomeAssistant, notification_id: str) -> None:
    """Remove a notification from the UI; nothing is sent."""
    data = {"notification_id": notification_id}
    try:
        await hass.services.async_call("persistent_notification", "dismiss", data, blocking=True)
    except Exception as err:  # said in the log only
        _LOGGER.warning("A notification could not be removed (%s)", type(err).__name__)


async def _script(
    hass: HomeAssistant, script: str, data: dict[str, Any], limit: float | None
) -> bool:
    """Whether the call worked; without the script there is none."""
    try:
        if not hass.services.has_service("script", script):
            return False
        async with asyncio.timeout(limit):
            await hass.services.async_call("script", script, data, blocking=True)
    except asyncio.CancelledError:
        # A run that is stopped cancels its caller's wait; only a cancelled sender stops.
        if (task := asyncio.current_task()) is None or task.cancelling():
            raise
        _LOGGER.warning("script.%s was stopped", script)
        return False
    except Exception as err:  # a notification never stops what follows it
        _LOGGER.warning("script.%s failed (%s)", script, type(err).__name__)
        return False
    return True
