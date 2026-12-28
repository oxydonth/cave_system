"""Notifications from scripts (concept section 4.5).

A call to ``script.cave_notify`` over Home Assistant's REST API; if that script does not exist
yet, ``persistent_notification.create``. Always also a line in the system journal. A call of the
script that Home Assistant answers with an error is shown in the UI by
``persistent_notification.create`` too, and counts as not delivered, so that a caller that tries
again does. A call without an answer is not: the script may have run.

``script.cave_notify`` is called with the fields ``title`` and ``message``, and the optional ones
of concept section 4.5. The texts are sent in the household's language (``language``, ``texts``);
the journal's line is English.

A message quotes names and the output of commands. In the UI, which reads Markdown, and on a phone,
which may read HTML, they are shown as plain text by the rules of ``shown.py`` (concept section 6):
``message`` is what a phone gets, and ``ui_message`` says the same for the UI where the two differ.
The journal has them as they are.

A plain success of the night may wait for the daily summary (concept section 6): ``later``
goes to the script, which ignores a field it does not know (an earlier release's, after a
rollback), and never to ``persistent_notification.create``, which refuses one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .errors import CaveError
from .ha import HAError
from .language import message_language
from .shown import cleaned, for_phone, markdown_stranger
from .texts import UNKNOWN, Quote, Text, as_it_is

if TYPE_CHECKING:
    from .context import Context

SCRIPT_DOMAIN = "script"
SCRIPT_SERVICE = "cave_notify"

# Closed lists: a message with any other key is a warning, a remark or in doubt, and comes at once.
BACKUP_WAITS = frozenset(
    {"backup.written", "backup.pruned", "backup.copied", "backup.same_directory"}
)
INSTALLED_WAITS = frozenset(
    {
        "installed.head",
        "installed.snapshot",
        "installed.nothing_restarted",
        "installed.some_restarted",
    }
)


@dataclass(frozen=True)
class Notification:
    """Where a notification went. ``via`` is ``script``, ``persistent_notification`` or ``None``."""

    via: str | None
    error: str | None = None

    @property
    def delivered(self) -> bool:
        return self.via is not None


def _by_line(text: str, rule: Callable[[str], str]) -> str:
    """``rule`` on each line of ``text``. A blank at either end keeps it apart from the words
    beside it and stays."""
    if not text.strip():
        return text
    shown = "\n".join(rule(cleaned(line)) for line in text.split("\n"))
    return " " * text[0].isspace() + shown + " " * text[-1].isspace()


def on_phone(text: str, code: bool) -> str:
    """What a message quotes, for a phone."""
    return _by_line(text, for_phone)


def in_ui(text: str, code: bool) -> str:
    """What a message quotes, where Markdown is read. Between backticks a backslash would be
    seen; there only another backtick means something."""
    return _by_line(text, (lambda line: line.replace("`", "")) if code else markdown_stranger)


def _written(text: Text, language: str, quote: Quote) -> str:
    """``text`` in ``language``. Whatever goes wrong while writing it, and a plain string, which
    mypy refuses here, the English is sent rather than nothing."""
    try:
        return text.render(language, quote)
    except Exception:  # the English sentence is better than no message
        return quote(str(text), False)


def can_wait(message: Text, waits: frozenset[str]) -> bool:
    """Whether every key ``message`` is made of is one of ``waits``. A plain string, which mypy
    refuses here, has no keys and comes at once: the report of a failure must never break."""
    keys: frozenset[str] = getattr(message, "keys", UNKNOWN)
    return keys <= waits


def notify(
    ctx: Context,
    title: Text,
    message: Text,
    *,
    later: bool = False,
    notification_id: str | None = None,
) -> Notification:
    """Tell the owner. Never raises: a Home Assistant that is down must not break the caller.

    The journal line is written first and always. Without a script token, or when Home
    Assistant cannot be reached, only the journal gets it and ``error`` says why. A caller that
    tries again gives a ``notification_id``, so that its tries replace each other in the UI.
    """
    ctx.journal(f"{title}: {message}")
    try:
        client = ctx.ha()
        if client is None:
            return Notification(None, "no script token yet; only the journal has the message")
        script = client.has_service(SCRIPT_DOMAIN, SCRIPT_SERVICE)
        # Asked only once Home Assistant has answered: one that is down is not waited for twice.
        language = message_language(ctx)
        said, shown = _written(message, language, on_phone), _written(message, language, in_ui)
        data = {"title": _written(title, language, as_it_is), "message": shown}
        if notification_id is not None:
            data["notification_id"] = notification_id
        if script:
            sent: dict[str, object] = {**data, "message": said}
            if shown != said:
                sent["ui_message"] = shown
            if later:
                sent["later"] = True
            try:
                client.call_service(SCRIPT_DOMAIN, SCRIPT_SERVICE, sent)
            except HAError as error:
                ctx.journal(f"{SCRIPT_DOMAIN}.{SCRIPT_SERVICE} failed: {error}")
                client.call_service("persistent_notification", "create", data)
                return Notification(None, f"{error}; shown in the Home Assistant UI only")
            return Notification("script")
        client.call_service("persistent_notification", "create", data)
        return Notification("persistent_notification")
    except CaveError as error:
        return Notification(None, str(error))
    except Exception as error:  # the contract: whatever goes wrong, never raise
        return Notification(None, f"unexpected {type(error).__name__}: {error}")
