# WP49 — Thermostat link losses

**State:** built (#134).

**Depends on:** 4, 18, 40, 45

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high. **Why this level:** A counter that must neither count a restart, a reload or a box that restarts against a thermostat nor lose a loss across a restart, with new entities only: nothing a room heats to may change. Built in December 2026

**Goal.** Each room shows how often its thermostats lost their radio link in the last 7 days, so that the owner can see whether a thermostat keeps dropping out and decide whether it needs a repeater (concept section 5.2).

**Background.** The owner asked in December 2026 for a counter of each thermostat's link losses: his bedroom FRITZ! thermostat lost DECT to the FRITZ!Box twice in three days, once for 3 minutes and once for 12. A FRITZ! thermostat talks DECT to the box, and Home Assistant's FRITZ!SmartHome integration polls the box and marks a thermostat `unavailable` while the box reports it not connected; it exposes no signal strength. When the whole box is unreachable (a restart, the server's Wi-Fi) every FRITZ! entity goes unavailable at once, which is not the thermostat's radio, and every restart of Home Assistant makes entities unavailable or unknown for a moment.

**Deliverables**

- **A sensor per room**, on the room's device: `sensor.cave_<room>_link_losses` ("Link losses", "Verbindungsabbrüche"), the losses of the room's thermostats in the last 7 days. Attributes: the 30 days, the hub's losses of 7 days (`hub_losses`), the minutes of the 7 days' losses, the last loss's start and length; with several thermostats each one's figures (`thermostats`).
- **What a loss is**: a thermostat goes from available to `unavailable` while Home Assistant runs and its integration is loaded, for at least 45 seconds (30 until #140). A loss is the hub's, counted apart, when at least two thermostats of the same config entry dropped together, each within one minute of the drop before, and every other one was down already at the first of these drops (since #140; before, all within one minute of each other). Kept across restarts in the integration's storage; a loss that spans a restart counts once. A restart counts nothing.
- **The maintenance view** shows each room's link losses of the last 7 days, with built-in cards only (the generator's allow-list).
- **No notification**, and no new configuration.
- **Documentation**: the heating README (entities and a section of its own), `docs/dashboard-and-notifications.md`, concept section 5.2 (contract), this file (the package's row and section).

**Acceptance**

- Tests that fail when the rule is broken: a single loss counted with its length; one under 30 seconds not counted (45 since #140); a restart of Home Assistant not counted; all thermostats of one hub dropping together counted as the hub's; the 7- and 30-day windows; the losses kept across a restart; a loss that spans a restart counted once. Invented dates.
- A breakage table in the pull request.
- New entities only: nothing a room heats to changes, and the dashboard gains a section. The owner's history is not imported; the counting starts at the installation.

**Paths:** `custom_components/cave_heating/` (`links.py`, `link_watch.py`, `sensor.py`, `__init__.py`, `runtime.py` for the watch's attribute, `icons.json`, the translations, README), `tests/cave_heating/test_links.py`, `test_link_losses_ha.py` and `test_setup.py` (the entity list), `tests/fritz_home/test_link_losses.py`, `tests/packages/test_real_integration.py` (the dashboard's entities), `tools/render_dashboard.py` (the maintenance view) with `tests/tools/test_render_dashboard.py`, `tests/tools/templates/test_maintenance_templates.py` and the golden dashboards. Shared: `docs/concept.md` (section 5.2), `docs/dashboard-and-notifications.md`, this file (the package's row and section).
