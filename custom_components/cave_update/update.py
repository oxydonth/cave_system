"""``update.cave_system``: the release installed against the one an update would install.

Features install, progress and release notes, and no others (concept section 4.6). Home
Assistant lets only administrators install, skip and read the full release notes. The entity
does not poll; its ``async_update``, which ``homeassistant.update_entity`` and so the frontend's
"Check for updates" call, asks the server for a check and never raises.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import model
from .const import UPDATE_ENTITY
from .entity import CaveUpdateEntity
from .runtime import CaveUpdateConfigEntry, UpdateRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveUpdateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the entity."""
    async_add_entities([CaveSystemUpdate(entry.runtime_data)])


class CaveSystemUpdate(CaveUpdateEntity, UpdateEntity):
    """The entry under Settings, Updates."""

    _attr_name = None
    _attr_translation_key = "cave_system"
    _attr_title = "cave_system"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, runtime: UpdateRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, UPDATE_ENTITY, "cave_system")

    @property
    def available(self) -> bool:
        """Unavailable while the release file cannot be read or is not one of a known format."""
        return self.runtime.available

    @property
    def installed_version(self) -> str | None:
        release = self.runtime.files.release
        return release.installed if release is not None else None

    @property
    def latest_version(self) -> str | None:
        release = self.runtime.files.release
        return release.latest if release is not None else None

    @property
    def in_progress(self) -> bool:
        """``False``, not ``None``, when nothing runs: Home Assistant refuses Install otherwise."""
        runtime = self.runtime
        return model.in_progress(runtime.files, runtime.memory, runtime.now())

    @property
    def update_percentage(self) -> int | None:
        runtime = self.runtime
        return model.percentage(runtime.files, runtime.memory, runtime.now())

    @property
    def release_summary(self) -> str | None:
        return self.runtime.summary()

    @property
    def release_url(self) -> str | None:
        release = self.runtime.files.release
        return release.notes_url or None if release is not None else None

    @property
    def auto_update(self) -> bool:
        """While updates are automatic Home Assistant offers no Skip."""
        release = self.runtime.files.release
        return release.auto_update if release is not None else False

    @property
    def entity_picture(self) -> str | None:
        """None: a custom integration has no picture at Home Assistant's brands service."""
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The stage: of the run, ``waiting`` for an install that waits, ``checking``."""
        runtime = self.runtime
        return {"stage": model.stage(runtime.files, runtime.memory, runtime.now())}

    async def async_release_notes(self) -> str | None:
        """The notes from the release file; Home Assistant fetches nothing."""
        return model.release_notes(self.runtime.files.release)

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """Leave an install request and wait until the server has taken it."""
        await self.runtime.async_install(self._user())

    async def async_update(self) -> None:
        """``homeassistant.update_entity``: ask for a check; never raises (concept 4.6)."""
        await self.runtime.async_check_quietly()
