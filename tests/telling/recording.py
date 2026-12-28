"""The record of what the integrations tell (work package 119): every kind of message through the
real notification package, written as lines of text and compared with ``record/<name>.txt``.

One line is one thing that happened, in order: a call of a script or of
``persistent_notification`` (what is shown in the UI), a call of ``cave_push.send`` (the copy for
a phone, ``named`` for a recipient that a caller names), the event that a TV takes, and every
warning or error the integration logged. Everything in it is invented.

After a change that is meant, write it anew with
``CAVE_WRITE_RECORD=1 uv run pytest tests/telling/test_record.py`` and read the difference.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeassistant.components import persistent_notification as pn
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError

from tests.packages.helpers import load_package

RECORD = Path(__file__).parent / "record"
PHONE = "notify.mobile_app_phone"
RECIPIENTS = ("notify.mobile_app_one", "notify.mobile_app_two")
SCRIPTS = ("cave_notify", "cave_notify_clear")
# The script as it is, failing for the first of two recipients, failing always, and missing. In
# this order: each step takes more away, and none has to be put back.
MODES = ("there", "failing for the first recipient", "failing", "missing")
LANGUAGES = {"en": "English", "de": "Deutsch"}


@dataclass(frozen=True)
class Kind:
    """One kind of message: ``send`` is given the recipients, none or two."""

    name: str
    send: Callable[[tuple[str, ...]], Awaitable[None]]
    takes_recipients: bool = False


def _line(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


class _Recorder(logging.Handler):
    """The lines so far; things are added only while ``on``, so that setting up and clearing
    away between two kinds is not part of the record."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: list[str] = []
        self.on = False

    def add(self, line: str) -> None:
        if self.on:
            self.lines.append(line)

    def emit(self, record: logging.LogRecord) -> None:
        self.add(f"log {record.levelname} {record.name}: {record.getMessage()}")


@contextmanager
def _recording(hass: HomeAssistant) -> Iterator[_Recorder]:
    found = _Recorder()

    @callback
    def called(event: Event[Any]) -> None:
        data = event.data
        if data["domain"] in ("script", "persistent_notification", "cave_push", "notify"):
            found.add(f"{data['domain']}.{data['service']} {_line(data['service_data'])}")

    @callback
    def copied(event: Event[Any]) -> None:
        if event.data.get("tv") is True:
            shown = {key: event.data[key] for key in ("title", "message")}
            found.add(f"TV {_line(shown)}")

    unsubs = [
        hass.bus.async_listen(EVENT_CALL_SERVICE, called),
        hass.bus.async_listen("cave_notify_copy", copied),
    ]
    logger = logging.getLogger("custom_components")
    logger.addHandler(found)
    try:
        yield found
    finally:
        logger.removeHandler(found)
        for unsub in unsubs:
            unsub()


async def _nothing(_call: ServiceCall) -> None:
    """A phone, and the queue of cave_push."""


async def add_package(hass: HomeAssistant) -> None:
    """The real notification package, a stand-in phone, and ``cave_push`` as one that collects for
    the daily summary, so that each copy says whether it can wait. Set the integration up first:
    a rig that brings its own stand-in for the script is replaced by the package's."""
    await load_package(hass, settle=False)
    for name in (PHONE, *RECIPIENTS):
        hass.services.async_register("notify", name.removeprefix("notify."), _nothing)
    hass.services.async_register("cave_push", "send", _nothing)
    hass.states.async_set("cave_push.ready", "on", {"later": True})
    hass.states.async_set("input_text.cave_notify_service", PHONE)
    await hass.async_block_till_done()


def _take_away(hass: HomeAssistant, mode: str) -> None:
    for name in SCRIPTS:
        if mode == "failing for the first recipient":
            real = hass.services.async_services_for_domain("script")[name]

            async def first_fails(call: ServiceCall, real: Any = real) -> None:
                if call.data.get("notify_service") == RECIPIENTS[0]:
                    raise HomeAssistantError("words of the error")
                await real.job.target(call)

            hass.services.async_register("script", name, first_fails, schema=real.schema)
        elif mode == "failing":

            async def fails(_call: ServiceCall) -> None:
                raise HomeAssistantError("words of the error")

            hass.services.async_register("script", name, fails)
        elif mode == "missing":
            hass.services.async_remove("script", name)


async def record(hass: HomeAssistant, name: str, kinds: list[Kind]) -> None:
    """Send every kind in every mode and language, and compare with the file."""
    with _recording(hass) as recorder:
        for mode in MODES:
            _take_away(hass, mode)
            for language, option in LANGUAGES.items():
                hass.states.async_set("input_select.cave_message_language", option)
                await hass.async_block_till_done()
                for kind in kinds:
                    for recipients in [(), RECIPIENTS] if kind.takes_recipients else [()]:
                        if mode == "failing for the first recipient" and not recipients:
                            continue
                        to = ", two recipients" if recipients else ""
                        recorder.lines.append(f"\n## {kind.name}, {language}, script {mode}{to}")
                        recorder.on = True
                        await kind.send(recipients)
                        await hass.async_block_till_done()
                        recorder.on = False
                        pn.async_dismiss_all(hass)
    _compare(name, "\n".join(recorder.lines).lstrip("\n") + "\n")


def _compare(name: str, found: str) -> None:
    path = RECORD / f"{name}.txt"
    if os.environ.get("CAVE_WRITE_RECORD"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(found, encoding="utf-8")
    assert found == path.read_text(encoding="utf-8")
