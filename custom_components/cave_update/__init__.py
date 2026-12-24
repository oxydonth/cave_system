"""The update in Home Assistant (concept section 4.6).

``configuration.yaml`` holds only an empty ``cave_update:`` entry; the integration then creates
its config entry itself. It reads the release file and the last request that the server writes
into ``/cave/update/status`` and leaves its requests in ``/cave/update/request`` (both mounted by
``compose.yaml``). It is not part of "Healthy": the home works without it, and the nightly update
and ``sudo ./cave update`` do not need it.

At its setup it also puts a placeholder where a generated dashboard has no file yet (concept
section 4.5, ``_write_placeholders``).
"""

from __future__ import annotations

import os
from contextlib import suppress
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

PLACEHOLDERS = {
    "dashboards/extras.yaml": """\
# Placeholder until `./cave apply` generates the page "Extras" from the applied files.
title: Extras
views:
  - title: Extras
    cards:
      - type: markdown
        content: >-
          This page is not made yet. `./cave apply` makes it.
""",
    "dashboards/month.yaml": """\
# Placeholder until `./cave apply` generates the month's dashboard from cave/heating.yaml.
title: Trends
views:
  - title: Trends
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
""",
    "dashboards/floor_plan.yaml": """\
# Placeholder until `./cave apply` generates the floor plan's dashboard.
title: Plan
views:
  - title: Plan
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With `cave/plan.yaml` (version 2), `./cave apply` makes it.
""",
    "dashboards/wall.yaml": """\
# Placeholder until `./cave apply` generates the wall dashboard from cave/heating.yaml.
title: Dashboard
views:
  - title: Dashboard
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
""",
    "dashboards/neon.yaml": """\
# Placeholder until `./cave apply` generates the neon dashboard from cave/heating.yaml.
title: Neon
views:
  - title: Neon
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
""",
}
"""The files of ``configuration.yaml``'s generated dashboards that this integration fills in where
there are none, by their path in the configuration directory."""


def _write_placeholders(directory: Path) -> None:
    """Write each placeholder where nothing is, so that no dashboard leads to a missing file.

    An update from a release without such a file is run by that release's ``cave``, which makes
    the file only after this release has started, and not at all if the generator fails. A file
    that is there, or a link in its place, is never touched (a linked ``dashboards`` directory is
    followed, as the generator follows it). A failure only leaves that dashboard without its
    file, and does not keep the next from being written.
    """
    for name, text in PLACEHOLDERS.items():
        _write_new(directory / name, text)


def _write_new(target: Path, text: str) -> None:
    """Create ``target`` with ``text``, or nothing: a file that could not be written through is
    removed again, since half of one is an error page. Not if the generator replaced it since."""
    try:
        stream = target.open("x", encoding="utf-8")
    except OSError:
        return  # something is there, or nothing can be made there
    made = os.fstat(stream.fileno())
    try:
        with stream:
            stream.write(text)
    except OSError:
        with suppress(OSError):
            if os.path.samestat(made, target.lstat()):
                target.unlink()


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Create the config entry on first start, and the dashboards' missing placeholders."""
    await hass.async_add_executor_job(_write_placeholders, Path(hass.config.config_dir))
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
