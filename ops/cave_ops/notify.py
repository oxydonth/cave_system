"""Notifications from scripts (concept section 4.5).

A call to ``script.cave_notify`` over Home Assistant's REST API; if that script does not exist
yet, ``persistent_notification.create``. Always also a line in the system journal.

``script.cave_notify`` is called with the fields ``title`` and ``message``; the script of the
notifications package must accept exactly these. Both are sent in the household's language
(``language``, ``texts``); the journal's line is English.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .errors import CaveError
from .language import message_language
from .texts import Text

if TYPE_CHECKING:
    from .context import Context

SCRIPT_DOMAIN = "script"
SCRIPT_SERVICE = "cave_notify"


@dataclass(frozen=True)
class Notification:
    """Where a notification went. ``via`` is ``script``, ``persistent_notification`` or ``None``."""

    via: str | None
    error: str | None = None

    @property
    def delivered(self) -> bool:
        return self.via is not None


def _written(text: Text, language: str) -> str:
    """``text`` in ``language``. Whatever goes wrong while writing it, and a plain string, which
    mypy refuses here, the English is sent rather than nothing."""
    try:
        return text.render(language)
    except Exception:  # the English sentence is better than no message
        return str(text)


def notify(ctx: Context, title: Text, message: Text) -> Notification:
    """Tell the owner. Never raises: a Home Assistant that is down must not break the caller.

    The journal line is written first and always. Without a script token, or when Home
    Assistant cannot be reached, only the journal gets it and ``error`` says why.
    """
    ctx.journal(f"{title}: {message}")
    try:
        client = ctx.ha()
        if client is None:
            return Notification(None, "no script token yet; only the journal has the message")
        script = client.has_service(SCRIPT_DOMAIN, SCRIPT_SERVICE)
        # Asked only once Home Assistant has answered: one that is down is not waited for twice.
        language = message_language(ctx)
        data = {"title": _written(title, language), "message": _written(message, language)}
        if script:
            client.call_service(SCRIPT_DOMAIN, SCRIPT_SERVICE, data)
            return Notification("script")
        client.call_service("persistent_notification", "create", data)
        return Notification("persistent_notification")
    except CaveError as error:
        return Notification(None, str(error))
    except Exception as error:  # the contract: whatever goes wrong, never raise
        return Notification(None, f"unexpected {type(error).__name__}: {error}")
