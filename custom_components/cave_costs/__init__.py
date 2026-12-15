"""What heating costs, from the heat cost allocators' readings and the bill (concept section 15).

``configuration.yaml`` holds only an empty ``cave_costs:`` entry. The integration creates its
config entry itself and reads the applied copy of the cost configuration,
``cave/.applied/costs.yaml`` in the configuration directory, at start-up and on
``cave_costs.reload``. Without that file, which a home without costs does not have, it creates
nothing: no entity, no notification (concept section 15.9). An invalid file means the same plus
a repair notice; it never keeps Home Assistant from starting.

It reads the heating's contracts and writes nothing to the heating, a thermostat or any other
device (rule K1).
"""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .runtime import CostsConfigEntry, async_create_runtime
from .services import async_setup_services
from .stored import release

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CostsConfigEntry) -> bool:
    """Load the applied file and the stored readings."""
    runtime = await async_create_runtime(hass, entry)
    # Every stored part is read: a part found unreadable later is copied from the file as it is.
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CostsConfigEntry) -> bool:
    """Stop the reminders and keep the readings."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded
