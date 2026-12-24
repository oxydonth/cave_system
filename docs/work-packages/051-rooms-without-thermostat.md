# WP51 — Rooms without a thermostat

**State:** built (#138).

**Depends on:** 36, 40, 43, 45, 50

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high. **Why this level:** A new list in `heating.yaml` and an entity that are contract changes of `cave_heating`, the mould guard and "High humidity" for rooms nothing heats: no such room may ever reach a thermostat or a home-wide temperature, and a home without the list must not change

**Goal.** A room with only a temperature and humidity sensor and no thermostat, in the owner's home a bathroom and a hallway with a Bluetooth sensor each, is watched like a heated room: shown on the dashboard, warned about for humidity and mould, and never heated (concept sections 5.1, 5.2 and 5.12).

**Background.** Asked for by the owner in December 2026. A room of `heating.yaml` needs at least one thermostat, so such a room could not be named at all, and "High humidity" read only `climate.cave_<room>`. A list of its own, beside `rooms`, keeps every home-wide rule of the heating, which iterates `rooms`, unchanged by construction, as the window reminder's `other_rooms` does for window contacts.

**Waits for:** Bluetooth room sensors (36), the dashboard rework (40), the mould guard (43), the devices that matter (45), whose rules the sensors' batteries and availability follow, and the flat at a glance (50), which lists the watched rooms too.

**Deliverables**

- **The key** `watched_rooms` in the schema: per entry `id`, `name`, `temperature_sensor` (required), `humidity_sensor` and `mould` (optional, `mould` only with the guard's block); ids distinct from the heated rooms' and from each other, and allowed to equal an entry of the window reminder's `other_rooms`, which holds the same room's contacts; messages naming the room and field.
- **The runtime**: such a room has no room thermostat and nothing that heats or decides; with `mould` its sensors are judged by their freshness as a room sensor's and the guard observes it, without the protection; its notification advises warming it by other means and opens the rooms view. One device per room, model "Room without a thermostat", in the area of its name; `sensor.cave_watched_rooms` (only while the list names a room) with the attribute `rooms`, not recorded, for the package; translations, icons.
- **The notification package**: "High humidity" for each listed room from its humidity sensor, with the same thresholds, the hour's hold without a reading and the guard's exclusion (M11).
- **The dashboard**: a read-only line per room after the heated rooms (its temperature and humidity sensors), its temperature sensor after the heated rooms' in the flat at a glance (list and graph, also without heated rooms), its risk in the guard's section, no page; a golden home.
- **Documentation**: concept sections 5.1, 5.2, 5.12 and 6, the integration's README, `docs/dashboard-and-notifications.md`, the room sensor's place in `docs/bluetooth-sensors.md` and `docs/pairing.md`, this file.

**Acceptance**

- The schema accepts and refuses with tests: a duplicate id, an id of a heated room, a missing temperature sensor, an unknown key, `mould` without the block or without a humidity sensor.
- In Home Assistant: the risk sensor and the notification of a watched room, with the switch on and off, without the protection's sentence; its end; nothing sent to any thermostat; a stale sensor; a reload that adds and removes the room; a home without the key without anything new.
- The package's "High humidity" for a watched room, its end, its hold without a reading, the guard's exclusion with the switch on and off.
- The dashboard's line and the guard's tile; every golden home without the key renders as before.
- The flat at a glance: each watched room's temperature sensor after the heated rooms' in the list and the 24-hour graph, by its name, also in a home with watched rooms and no heated room.
- A breakage table in the pull request.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (`schema.py`, `mould.py`, `runtime.py`, `entity.py`, `sensor.py`, `const.py`, translations, icons, README) with `tests/cave_heating/test_watched_schema.py`, `test_watched_mould.py` and `test_watched_ha.py`; `homeassistant/packages/cave_notifications.yaml` with `tests/packages/test_watched.py`; `tools/render_dashboard.py` with `tests/tools/test_watched_cards.py` and the golden home `tests/tools/golden/watched/`. Shared: `tests/cave_heating/test_schema.py` (the list of known keys), `tests/tools/test_render_dashboard.py` (the golden homes), `tests/tools/test_glance.py` (the watched rooms at a glance), `tests/docs/test_documentation.py` (the quoted text and the examples), `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/bluetooth-sensors.md`, `docs/pairing.md`, this file.
