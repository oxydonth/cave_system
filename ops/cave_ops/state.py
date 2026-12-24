"""What a state directory holds before Home Assistant first starts (concept section 4.2).

Shared by ``init`` (the home's state) and ``demo`` (the demo's), so the two cannot drift apart.
"""

from __future__ import annotations

from pathlib import Path

from .paths import Paths

SECRETS_YAML = "# Home Assistant secrets, for `!secret` in the configuration. Empty on purpose.\n"
PLACEHOLDER_DASHBOARD = """\
# Placeholder until `./cave apply` generates the heating dashboard from cave/heating.yaml.
title: Heizung
views:
  - title: Heizung
    cards:
      - type: markdown
        content: >-
          No rooms yet. Describe them in `cave/heating.yaml` and run `./cave apply`.
"""

PLACEHOLDER_WALL = """\
# Placeholder until `./cave apply` generates the wall dashboard from cave/heating.yaml.
title: Dashboard
views:
  - title: Dashboard
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
"""

PLACEHOLDER_FLOOR_PLAN = """\
# Placeholder until `./cave apply` generates the floor plan's dashboard.
title: Plan
views:
  - title: Plan
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With `cave/plan.yaml` (version 2), `./cave apply` makes it.
"""

PLACEHOLDER_NEON = """\
# Placeholder until `./cave apply` generates the neon dashboard from cave/heating.yaml.
title: Neon
views:
  - title: Neon
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
"""

PLACEHOLDER_MONTH = """\
# Placeholder until `./cave apply` generates the month's dashboard from cave/heating.yaml.
title: Trends
views:
  - title: Trends
    cards:
      - type: markdown
        content: >-
          This page is not made yet. With rooms in `cave/heating.yaml`, `./cave apply` makes it.
"""

PLACEHOLDER_EXTRAS = """\
# Placeholder until `./cave apply` generates the page "Extras" from the applied files.
title: Extras
views:
  - title: Extras
    cards:
      - type: markdown
        content: >-
          This page is not made yet. `./cave apply` makes it.
"""

# Files Home Assistant includes but does not create (concept section 4.2).
HA_FILES = {
    "secrets.yaml": SECRETS_YAML,
    "automations.yaml": "[]\n",
    "scripts.yaml": "{}\n",
    "scenes.yaml": "[]\n",
}

# Mount points of the read-only code mounts (compose.yaml). Created by `cave` so that they belong
# to the user who runs it rather than to root, which Docker would otherwise create them as.
MOUNT_DIRS = (
    "packages",
    "www/cave",
    "custom_components/cave_heating",
    "custom_components/cave_costs",
    "custom_components/cave_garage",
    "custom_components/cave_cooling",
    "custom_components/cave_laundry",
    "custom_components/cave_parcels",
    "custom_components/cave_bins",
    "custom_components/cave_dwd",
    "custom_components/cave_batteries",
    "custom_components/cave_update",
    "custom_components/cave_push",
)


def home_assistant_directories(paths: Paths) -> tuple[Path, ...]:
    """Home Assistant's directories in a state directory, in the order they are created."""
    return (
        paths.ha_config,
        paths.ha_config / "cave",
        paths.ha_config / "cave" / ".applied",
        paths.ha_config / "dashboards",
    )
