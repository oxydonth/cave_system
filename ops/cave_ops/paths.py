"""Where everything is: the checkout (code) and ``CAVE_DATA`` (state).

The layout is the contract of concept sections 4.2 and 4.5. ``/config`` in the Home Assistant
container is ``CAVE_DATA/homeassistant``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

SERVER_DATA_DIR = Path("/var/lib/cave")

# Mount points inside the Home Assistant container (concept section 4.5).
CONTAINER_CONFIG = "/config"
CONTAINER_TOOLS = "/cave/tools"

# The dashboard generator and the files it reads and writes, as the container sees them. `apply`
# runs it for the home and `demo` for the demo's own state (concept sections 4.2 and 4.5).
GENERATOR = f"{CONTAINER_TOOLS}/render_dashboard.py"
APPLIED_IN_CONTAINER = f"{CONTAINER_CONFIG}/cave/.applied/heating.yaml"
COSTS_APPLIED_IN_CONTAINER = f"{CONTAINER_CONFIG}/cave/.applied/costs.yaml"
# The other applied copies are `Integration.applied_in_container` (`integrations.py`).
DASHBOARD_IN_CONTAINER = f"{CONTAINER_CONFIG}/dashboards/heating.yaml"
AUTOMATIONS_IN_CONTAINER = f"{CONTAINER_CONFIG}/cave/.automations"
# The lamps' validator, beside the generator (concept sections 4.5 and 18.4).
LAMPS_VALIDATOR = f"{CONTAINER_TOOLS}/lamps.py"
# The cameras' validator, beside the generator (concept sections 4.5 and 20.4, work package 74).
CAMERAS_VALIDATOR = f"{CONTAINER_TOOLS}/cameras.py"
# The TV's validator, beside the generator (concept sections 4.5 and 23.3, work package 82).
TV_VALIDATOR = f"{CONTAINER_TOOLS}/tv.py"
# The household's validator, beside the generator (concept sections 4.5 and 24, work package 91).
HOUSEHOLD_VALIDATOR = f"{CONTAINER_TOOLS}/household.py"
# The floor plan's validator, beside the generator (concept sections 4.5 and 6, work package 68).
PLAN_VALIDATOR = f"{CONTAINER_TOOLS}/plan.py"


def default_data_dir(root: Path, environ: Mapping[str, str]) -> Path:
    """Where ``CAVE_DATA`` points when ``.env`` does not say yet.

    The environment variable ``CAVE_DATA`` wins. Otherwise ``/var/lib/cave`` when it exists and
    can be written (a host prepared by ``scripts/provision-host.sh``), else ``data`` inside the
    checkout (development). The result is always absolute, because Compose resolves relative
    bind-mount paths against the project directory and that is easy to get wrong.
    """
    explicit = environ.get("CAVE_DATA")
    if explicit:
        return Path(explicit).expanduser().resolve()
    if SERVER_DATA_DIR.is_dir() and os.access(SERVER_DATA_DIR, os.W_OK | os.X_OK):
        return SERVER_DATA_DIR
    return (root / "data").resolve()


@dataclass(frozen=True)
class Paths:
    """Every path the commands use, derived from the checkout and the state directory."""

    root: Path
    data: Path

    # --- code: the checkout, mounted read-only into the containers
    @property
    def env_file(self) -> Path:
        return self.root / ".env"

    @property
    def compose_file(self) -> Path:
        return self.root / "compose.yaml"

    @property
    def heating_example(self) -> Path:
        return self.root / "homeassistant" / "heating.example.yaml"

    @property
    def z2m_template(self) -> Path:
        return self.root / "zigbee2mqtt" / "configuration.template.yaml"

    # --- state: Home Assistant's /config
    @property
    def ha_config(self) -> Path:
        """The host side of ``/config``."""
        return self.data / "homeassistant"

    @property
    def heating(self) -> Path:
        """``cave/heating.yaml``: the description of the home, as edited."""
        return self.ha_config / "cave" / "heating.yaml"

    @property
    def heating_applied(self) -> Path:
        """``cave/.applied/heating.yaml``: the last version that passed validation."""
        return self.ha_config / "cave" / ".applied" / "heating.yaml"

    @property
    def costs(self) -> Path:
        """``cave/costs.yaml``: the cost configuration, as edited; optional (concept 15.9)."""
        return self.ha_config / "cave" / "costs.yaml"

    @property
    def costs_applied(self) -> Path:
        """``cave/.applied/costs.yaml``: the last version that passed validation; only in a home
        with costs."""
        return self.ha_config / "cave" / ".applied" / "costs.yaml"

    @property
    def garage(self) -> Path:
        """``cave/garage.yaml``: the garage door, as edited; optional (concept 13.5)."""
        return self.ha_config / "cave" / "garage.yaml"

    @property
    def garage_applied(self) -> Path:
        """``cave/.applied/garage.yaml``: the last version that passed validation; only in a
        home with a garage door."""
        return self.ha_config / "cave" / ".applied" / "garage.yaml"

    @property
    def garage_switch(self) -> Path:
        """The stored switch for arrival opening, which ``cave backup`` leaves out (13.4)."""
        return self.ha_config / ".storage" / "cave_garage.arrival_opening"

    @property
    def config_entries(self) -> Path:
        """Home Assistant's list of its integrations' entries; it holds logins."""
        return self.ha_config / ".storage" / "core.config_entries"

    @property
    def cooling(self) -> Path:
        """``cave/cooling.yaml``: the cooled rooms, as edited; optional (concept 14.5)."""
        return self.ha_config / "cave" / "cooling.yaml"

    @property
    def cooling_applied(self) -> Path:
        """``cave/.applied/cooling.yaml``: the last version that passed validation; only in a
        home with cooling."""
        return self.ha_config / "cave" / ".applied" / "cooling.yaml"

    @property
    def lamps(self) -> Path:
        """``cave/lamps.yaml``: the lamps, as edited; optional (concept 18.4)."""
        return self.ha_config / "cave" / "lamps.yaml"

    @property
    def lamps_applied(self) -> Path:
        """``cave/.applied/lamps.yaml``: the last version that passed validation; only in a home
        with lamps."""
        return self.ha_config / "cave" / ".applied" / "lamps.yaml"

    @property
    def cameras(self) -> Path:
        """``cave/cameras.yaml``: the indoor cameras, as edited; optional (concept 20.4)."""
        return self.ha_config / "cave" / "cameras.yaml"

    @property
    def cameras_applied(self) -> Path:
        """``cave/.applied/cameras.yaml``: the last version that passed validation; only in a
        home with cameras."""
        return self.ha_config / "cave" / ".applied" / "cameras.yaml"

    @property
    def tv(self) -> Path:
        """``cave/tv.yaml``: the TV, as edited; optional (concept 23.3)."""
        return self.ha_config / "cave" / "tv.yaml"

    @property
    def tv_applied(self) -> Path:
        """``cave/.applied/tv.yaml``: the last version that passed validation; only in a home
        with a TV."""
        return self.ha_config / "cave" / ".applied" / "tv.yaml"

    @property
    def laundry(self) -> Path:
        """``cave/laundry.yaml``: the washing machine and the dryer, as edited; optional
        (concept 17.4)."""
        return self.ha_config / "cave" / "laundry.yaml"

    @property
    def laundry_applied(self) -> Path:
        """``cave/.applied/laundry.yaml``: the last version that passed validation; only in a
        home with laundry."""
        return self.ha_config / "cave" / ".applied" / "laundry.yaml"

    @property
    def parcels(self) -> Path:
        """``cave/parcels.yaml``: the mailbox of the parcels, as edited; optional (concept
        19.4)."""
        return self.ha_config / "cave" / "parcels.yaml"

    @property
    def parcels_applied(self) -> Path:
        """``cave/.applied/parcels.yaml``: the last version that passed validation; only in a
        home with parcels."""
        return self.ha_config / "cave" / ".applied" / "parcels.yaml"

    @property
    def bins(self) -> Path:
        """``cave/bins.yaml``: the bins, as edited; optional (concept 21.3)."""
        return self.ha_config / "cave" / "bins.yaml"

    @property
    def bins_applied(self) -> Path:
        """``cave/.applied/bins.yaml``: the last version that passed validation; only in a home
        with bins."""
        return self.ha_config / "cave" / ".applied" / "bins.yaml"

    @property
    def bins_calendar(self) -> Path:
        """``cave/bins.ics``: the city's calendar, which holds the home's address; read by
        ``apply`` only (concept 21.3)."""
        return self.ha_config / "cave" / "bins.ics"

    @property
    def bins_dates(self) -> Path:
        """``cave/.applied/bins-dates.json``: bin ids and dates taken from the calendar."""
        return self.ha_config / "cave" / ".applied" / "bins-dates.json"

    @property
    def batteries(self) -> Path:
        """``cave/batteries.yaml``: the battery forecast's settings, as edited; optional
        (concept 6)."""
        return self.ha_config / "cave" / "batteries.yaml"

    @property
    def batteries_applied(self) -> Path:
        """``cave/.applied/batteries.yaml``: the last version that passed validation; only in a
        home with the battery forecast."""
        return self.ha_config / "cave" / ".applied" / "batteries.yaml"

    @property
    def dwd(self) -> Path:
        """``cave/dwd.yaml``: the weather warnings' settings, as edited; optional (concept
        22.5)."""
        return self.ha_config / "cave" / "dwd.yaml"

    @property
    def dwd_applied(self) -> Path:
        """``cave/.applied/dwd.yaml``: the last version that passed validation; only in a home
        with weather warnings."""
        return self.ha_config / "cave" / ".applied" / "dwd.yaml"

    @property
    def household(self) -> Path:
        """``cave/household.yaml``: the shopping list's file, as edited; optional (concept
        24)."""
        return self.ha_config / "cave" / "household.yaml"

    @property
    def household_applied(self) -> Path:
        """``cave/.applied/household.yaml``: the last version that passed validation; only in a
        home that has the file."""
        return self.ha_config / "cave" / ".applied" / "household.yaml"

    @property
    def plan(self) -> Path:
        """``cave/plan.yaml``: the floor plan, as edited; optional (concept 4.2 and 6)."""
        return self.ha_config / "cave" / "plan.yaml"

    @property
    def plan_applied(self) -> Path:
        """``cave/.applied/plan.yaml``: the last version that passed validation; only in a home
        with a floor plan."""
        return self.ha_config / "cave" / ".applied" / "plan.yaml"

    @property
    def dashboard(self) -> Path:
        """``dashboards/heating.yaml``: generated from the applied copy."""
        return self.ha_config / "dashboards" / "heating.yaml"

    @property
    def wall_dashboard(self) -> Path:
        """``dashboards/wall.yaml``: the wall dashboard, written beside the heating dashboard."""
        return self.ha_config / "dashboards" / "wall.yaml"

    @property
    def floor_plan_dashboard(self) -> Path:
        """``dashboards/floor_plan.yaml``: the floor plan's own dashboard, written beside them."""
        return self.ha_config / "dashboards" / "floor_plan.yaml"

    @property
    def extras_dashboard(self) -> Path:
        """``dashboards/extras.yaml``: what is on and where it is set, written beside them."""
        return self.ha_config / "dashboards" / "extras.yaml"

    @property
    def month_dashboard(self) -> Path:
        """``dashboards/month.yaml``: the month in numbers, written beside them."""
        return self.ha_config / "dashboards" / "month.yaml"

    @property
    def neon_dashboard(self) -> Path:
        """``dashboards/neon.yaml``: the wall dashboard in the neon look, written beside it."""
        return self.ha_config / "dashboards" / "neon.yaml"

    @property
    def own_www(self) -> Path:
        """``www/cave``: where compose.yaml mounts the release's cards. Empty on the host; files of
        one's own there would be hidden."""
        return self.ha_config / "www" / "cave"

    @property
    def automations(self) -> Path:
        """``cave/.automations``: the automations generated from the applied ``lamps.yaml``,
        ``cameras.yaml`` and ``tv.yaml``, which only the generator writes and
        ``configuration.yaml`` includes; missing or empty in a home without any of them (concept
        18.4, 20.4 and 23.3)."""
        return self.ha_config / "cave" / ".automations"

    @property
    def token(self) -> Path:
        """The script token (concept section 4.5)."""
        return self.ha_config / ".cave" / "token"

    # --- state of the other services
    @property
    def z2m_data(self) -> Path:
        return self.data / "zigbee2mqtt"

    @property
    def z2m_config(self) -> Path:
        return self.z2m_data / "configuration.yaml"

    @property
    def mosquitto_data(self) -> Path:
        return self.data / "mosquitto"

    @property
    def mosquitto_passwd(self) -> Path:
        """The broker's password file, inside its data directory (see compose.yaml)."""
        return self.mosquitto_data / "passwd"

    @property
    def wmbusmeters(self) -> Path:
        """wmbusmeters' configuration and meter files, written by ``apply`` from the cost
        configuration when its allocators are received by radio (work package 30); mounted
        read-only into the service. The meter files hold the allocators' keys: mode 0700."""
        return self.data / "wmbusmeters"

    @property
    def mqtt_stamp(self) -> Path:
        """Records which broker login ``passwd`` was written for (see ``init``)."""
        return self.data / ".cave" / "mqtt-credentials"

    @property
    def lock_file(self) -> Path:
        return self.data / ".cave" / "lock"

    @property
    def stopped_record(self) -> Path:
        """The record of a stack stopped on purpose (``stopped.py``)."""
        return self.data / ".cave" / "stopped.json"

    @property
    def watch_record(self) -> Path:
        """What ``cave watch`` and the alerts have already said (``alert.py``)."""
        return self.data / ".cave" / "watch.json"

    @property
    def silence_record(self) -> Path:
        """What the silence alarm remembers (``silence.py``)."""
        return self.data / ".cave" / "silence.json"

    def container_path(self, host_path: Path) -> str | None:
        """The path of a file inside the Home Assistant container, if it is under ``/config``."""
        try:
            relative = host_path.resolve().relative_to(self.ha_config.resolve())
        except ValueError:
            return None
        return f"{CONTAINER_CONFIG}/{relative.as_posix()}"
