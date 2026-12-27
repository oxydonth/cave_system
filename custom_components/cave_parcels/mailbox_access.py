"""Home Assistant's own IMAP actions, for administrators (concept section 19.3, P11).

What is in the parcels' mailbox is read and changed by administrators and by calls without a user
(this integration, an automation) only. Every action of the domain ``imap`` is registered again
with the same handler, schema and response as Home Assistant's own administrators' action.

It is every action and not a list of names, so that one a later Home Assistant adds is for
administrators too. The registry's event tells of each registration, in the same step of the event
loop, so it does not matter which integration is set up first or registers again. The manifest
names no order (``after_dependencies``): this set-up waits for no mail server.

A failure is logged and raises a repair notice that names the action; the parcels go on.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final, cast

from homeassistant.const import ATTR_DOMAIN, ATTR_SERVICE, EVENT_SERVICE_REGISTERED
from homeassistant.core import Event, HomeAssistant, Service, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, IMAP_DOMAIN

if TYPE_CHECKING:
    from homeassistant.helpers.typing import VolSchemaType

_LOGGER = logging.getLogger(__package__)

ISSUE_ACCESS: Final = "mailbox_access"
# Stands for all actions in the notice, when not even their names could be read.
ALL: Final = "*"


class _MailboxAccess:
    """Which IMAP actions were registered again, and which could not be."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._limited: dict[str, Service] = {}
        self._under_way: set[str] = set()
        self._failed: set[str] = set()

    @callback
    def start(self) -> None:
        """Take the actions that are there, and every one that is registered from now on."""
        try:
            self._hass.bus.async_listen(
                EVENT_SERVICE_REGISTERED, self._on_registered, event_filter=self._is_imap
            )
            for service in self._hass.services.async_services_for_domain(IMAP_DOMAIN):
                self._limit(service)
        except Exception:  # said as a notice; the parcels do not depend on it
            self._report(ALL)

    @callback
    def _is_imap(self, data: Mapping[str, Any]) -> bool:
        return bool(data[ATTR_DOMAIN] == IMAP_DOMAIN)

    @callback
    def _on_registered(self, event: Event[Any]) -> None:
        self._limit(event.data[ATTR_SERVICE])

    @callback
    def _limit(self, service: str) -> None:
        # The registration below is announced as well: at once, or after the event that is
        # being handled now.
        if service in self._under_way:
            return
        self._under_way.add(service)
        try:
            found = self._hass.services.async_services_for_domain(IMAP_DOMAIN).get(service)
            if found is None or found is self._limited.get(service):
                return
            async_register_admin_service(
                self._hass,
                IMAP_DOMAIN,
                service,
                found.job.target,
                # Without a schema (``None``) it takes any field, as before.
                cast("VolSchemaType", found.schema),
                found.supports_response,
                description_placeholders=found.description_placeholders,
            )
            self._limited[service] = self._hass.services.async_services_for_domain(IMAP_DOMAIN)[
                service
            ]
        except Exception:  # said as a notice; the parcels do not depend on it
            self._report(service)
        else:
            if service in self._failed:
                self._failed.remove(service)
                self._notice()
        finally:
            self._under_way.discard(service)

    @callback
    def _report(self, service: str) -> None:
        _LOGGER.exception("%s.%s could not be limited to administrators", IMAP_DOMAIN, service)
        self._failed.add(service)
        self._notice()

    @callback
    def _notice(self) -> None:
        if not self._failed:
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_ACCESS)
            return
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            ISSUE_ACCESS,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_ACCESS,
            translation_placeholders={
                "actions": ", ".join(f"{IMAP_DOMAIN}.{name}" for name in sorted(self._failed))
            },
        )


@callback
def async_limit_mailbox_actions(hass: HomeAssistant) -> None:
    """Keep the actions of the IMAP integration for administrators, until Home Assistant stops."""
    _MailboxAccess(hass).start()
