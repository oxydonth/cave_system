"""Per-room heating control for the cave_system home (concept section 5).

``configuration.yaml`` holds only an empty ``cave_heating:`` entry. The integration then creates
its config entry itself and reads the applied copy of the home description,
``cave/.applied/heating.yaml`` in the configuration directory, at start-up and on
``cave_heating.reload``. A missing or invalid file means no rooms and a repair notice; it never
keeps Home Assistant from starting.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .builtin_features import BOOK_KEY, BOOK_VERSION
from .clock_watch import async_read_clocks, async_watch_clock
from .const import DOMAIN, STORAGE_KEY, STORAGE_VERSION
from .hiding import async_get_hider, async_unhide_all
from .link_watch import async_get_link_watch
from .runtime import CaveHeatingConfigEntry, HeatingRuntime, applied_file_path, read_applied_file
from .services import async_setup_services
from .stored import async_load, release

_LOGGER: Final = logging.getLogger(__name__)

# Nothing is configured in configuration.yaml: rooms come from the applied heating.yaml. Content
# under the key is logged as an error and otherwise ignored, so it cannot stop Home Assistant.
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and create the config entry on first start."""
    async_setup_services(hass)
    # Where the clocks stand, as early as the integration can read them (#259, ``clock_watch.py``).
    try:
        async_read_clocks(hass)
    except Exception:  # the check of the clock never stops the heating
        _LOGGER.exception("The server's clocks could not be read")
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveHeatingConfigEntry) -> bool:
    """Load the applied file and start the controller."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    # A state file that cannot be read is a first start, reported (``stored.py``, issue #166).
    stored = await async_load(hass, DOMAIN, store)
    book = await async_load(hass, DOMAIN, Store[dict[str, Any]](hass, BOOK_VERSION, BOOK_KEY))
    result = await hass.async_add_executor_job(read_applied_file, applied_file_path(hass))
    hider = await async_get_hider(hass, DOMAIN)
    runtime = HeatingRuntime(hass, entry, store, stored, hider, book)
    # The thermostats' link losses (work package 49, ``link_watch.py``).
    links = await async_get_link_watch(hass)
    runtime.links = links
    runtime.set_file_problem(result)
    if result.config is not None:
        runtime.apply_config(result.config)
    # Every stored part is read: a part found unreadable later is copied from the file as it is.
    release(hass, DOMAIN)
    # From here on, a thermostat that appears in the registry, or is renamed to one the file
    # names, is hidden at once (``hiding.py``).
    entry.async_on_unload(hider.listen())
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if runtime.loaded:
        runtime.update_devices()
    runtime.async_start()
    try:
        links.start(runtime)
    except Exception:  # counting link losses never stops the heating (work package 113)
        _LOGGER.exception("The link losses could not be started; the heating goes on")
    # A step of the server's clock is noticed and told (issue #259, ``clock_watch.py``).
    entry.async_on_unload(async_watch_clock(hass, runtime))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveHeatingConfigEntry) -> bool:
    """Stop the controller and keep its state."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        # The controller first: its state file is written even if the link watch's stop fails.
        await entry.runtime_data.async_stop()
        if (links := entry.runtime_data.links) is not None:
            await links.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CaveHeatingConfigEntry) -> None:
    """Show the rooms' thermostats in Home Assistant's own dashboards again (``hiding.py``)."""
    await async_unhide_all(hass, DOMAIN)
