"""Constants of the cave_parcels integration (concept section 19)."""

from typing import Final

DOMAIN: Final = "cave_parcels"

# The applied copy of parcels.yaml, relative to Home Assistant's configuration directory (concept
# sections 4.2 and 4.5). The edited file next to it is never read here.
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "parcels.yaml")

# What outlasts a restart (concept section 19.3, P9): the parcels' records, numbers included, and
# the hashes of the messages read.
STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

# The entity of concept section 19.4.
SENSOR_ENTITY: Final = "sensor.cave_parcels"
SERVICE_RELOAD: Final = "reload"
SERVICE_DETAILS: Final = "details"
SERVICE_DONE: Final = "done"

# Home Assistant's IMAP integration: its event, and the only two actions called here (P1).
IMAP_DOMAIN: Final = "imap"
IMAP_EVENT: Final = "imap_content"
IMAP_FETCH: Final = "fetch"
IMAP_FETCH_PART: Final = "fetch_part"
