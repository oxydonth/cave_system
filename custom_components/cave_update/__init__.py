"""The update in Home Assistant (concept section 4.6).

``configuration.yaml`` holds only an empty ``cave_update:`` entry; the integration then creates
its config entry itself. It reads the release file and the last request that the server writes
into ``/cave/update/status`` and leaves its requests in ``/cave/update/request`` (both mounted by
``compose.yaml``). It is not part of "Healthy": the home works without it, and the nightly update
and ``sudo ./cave update`` do not need it.

At its setup it also puts a placeholder where the floor plan's dashboard has no file yet (concept
section 4.5, ``_placeholder``).
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, REQUEST_DIR, STATUS_DIR
from .runtime import CaveUpdateConfigEntry, UpdateRuntime

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.BUTTON, Platform.UPDATE]

PLAN_DASHBOARD = "dashboards/floor_plan.yaml"
"""``configuration.yaml``'s file of the dashboard ``cave-plan``, in the configuration directory."""
PLAN_PLACEHOLDER = """\
# Placeholder until `./cave apply` generates the floor plan's dashboard.
title: Plan
views:
  - title: Plan
    cards:
      - type: markdown
        content: >-
          No floor plan yet. Describe it in `cave/plan.yaml` (version 2) and run `./cave apply`.
"""


def _placeholder(target: Path) -> None:
    """Write the placeholder where nothing is, so that the sidebar's entry never leads to a
    missing file.

    An update from a release without the file is run by that release's ``cave``, which makes the
    file only after this release has started, and not at all if the generator fails. It never
    touches what is there, a link included. A failure only leaves the entry without its sentence.
    """
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(PLAN_PLACEHOLDER)
    except OSError:
        return


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Create the config entry on first start, and the floor plan's placeholder."""
    await hass.async_add_executor_job(_placeholder, Path(hass.config.path(PLAN_DASHBOARD)))
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveUpdateConfigEntry) -> bool:
    """Remove a request older than 10 minutes, read the files, add the entities."""
    runtime = UpdateRuntime(hass, entry, STATUS_DIR, REQUEST_DIR)
    await runtime.async_start()
    entry.runtime_data = runtime
    entry.async_on_unload(runtime.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveUpdateConfigEntry) -> bool:
    """Remove the entities; the runtime stops through ``async_on_unload``."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
