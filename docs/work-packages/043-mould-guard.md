# WP43 — Mould guard

**State:** built (#124).

**Depends on:** 39, 40, 41, 42; 19 for its tests; 32 optional

**Implementer:** Opus 5.5, extra-high. **Reviewer:** Fable 5.2, high. **Why this level:** Building physics with published sources, a notification that must neither flap nor cry wolf at every shower, and a new row of the decision table that changes what rooms heat to: a contract change of `cave_heating`

**Goal.** Each room with a temperature and a humidity sensor shows how close the coldest spot of its outer walls is to mould, the owner's phone is told when that stays high and what helps, and, only when the owner switches it on, such a room is not set back below a protection temperature (concept section 5.12, rules M1 to M12, and row 4a of section 5.3).

**Background.** Asked for by the owner in December 2026. Until now the only humidity message was the notification package's "High humidity": a room's air above 70 %, whatever its temperature and the weather, which tells a warm room too often and a cool one too late. The guard estimates the surface's humidity from the room's temperature and humidity and the outdoor temperature with DIN 4108-2's temperature factor and the WMO's Magnus formula, with the Umweltbundesamt's thresholds; the bathrooms have windows and short spikes are normal, so it tells only what lasts.

**Waits for:** holiday mode (42), whose rows it orders itself against. A room sensor of work package 19 (a FRITZ!Smart Control 440) or 36 (Bluetooth) gives a room both readings; the outdoor temperature of 32 is used where configured, and assumed otherwise.

**Deliverables**

- **The pure module** `custom_components/cave_heating/mould.py`: the physics (M4), the assumed outdoor temperature (M3), the levels with their hysteresis (M5), and per room the hold without readings (M6), the notification and its end (M7, M8), the need of protection (M9) and what the state file keeps (M12).
- **Row 4a** in `logic.py` (`mould_row`, the reason `mould`), applied after rows 4 to 8 and before rows 1 to 3, so that boost and override win and the radiators stay off where they were off.
- **The keys** `mould` (`surface_factor`, `high_for`) and the room key `mould` in the schema, with messages naming each field.
- **The runtime**: the guarded rooms' humidity sensors subscribed and judged by the room sensor's freshness; the guard observed at each evaluation, its notifications through `script.cave_notify` with "Open dashboard" to the room's page, its state in the state file, nothing read or sent before Home Assistant has started; diagnostics.
- **The entities** `sensor.cave_<room>_mould_risk`, `switch.cave_mould_protection` (off at first, attribute `rooms`) and `number.cave_mould_protection_temperature` (16 °C at first), in English and German, removed with the block.
- **The notification package**: "High humidity" leaves out the rooms of the switch's attribute `rooms` while the switch is on or off.
- **The costs**: the reason `mould` counts as heating wanted, as `eco` does.
- **The dashboard**: a section of its own after the home's (each guarded room's risk, the switch, the number), and on a guarded room's page its risk, the humidity at the coldest wall and the dew point, as the built-in attribute rows of an entities card; each in a function of its own with one call.
- **Documentation**: concept sections 5.1, 5.2, 5.3 (row 4a and its order, the holiday's rows relabelled 4b and 4c), 5.4, 5.11 (the guard beside the holiday), 5.12, 6, 12, 15.7 and 16; the integration's README; `docs/dashboard-and-notifications.md`; this file.

**Acceptance**

- The physics against a published table: the dew points of DIN 4108's Tabelle 1 within 0.1 K at every point, and DIN's design point (20 °C, 50 %, -5 °C) at 12.5 °C and 80 to 81 %.
- The levels and their hysteresis; a reading that wavers around 80 % sends no second notification and no end; a shower's spike of less than `high_for` sends nothing; the notification after `high_for` and once, its end once, pushed; the hold without readings for `sensor_stale` and its lapse.
- Row 4a: every combination of the table's inputs with no protection temperature decides as before; with one, rows 4b to 8 below it are raised with their preset kept, boost and override are not, and rows 1 to 3 keep the radiators off; the holiday's 8 °C is raised and its 26 °C warm-up is not.
- In Home Assistant: a home without the block has no new entity, no new state key and decides as before; stale, unavailable and missing sensors; the thermostat's own reading never used; the protection on and off, from `high_for` of `high` until low; the window pause, the home mode `off` and a boost win; a restart that holds the protection and shows the notification again without a push; a reload that removes the block or a room; an unreadable file. On the FRITZ! home with a 440: a humid day told and ended, the protection raising eco and the window pause winning.
- The package: "High humidity" leaves out a covered room with the switch on or off, and tells every room with it unavailable or missing; with the real integration the guard takes its place.
- The dashboard: each golden home without the block renders as before; the guarded home's section and room page; the allow-list widened by the built-in row `attribute` only, with a test.
- The documents quote the guard's texts as it sends them, and the concept's example passes the validator.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (`mould.py`, `logic.py`, `schema.py`, `runtime.py`, `sensor.py`, `switch.py`, `number.py`, `window_reminder.py` for the button's `uri`, translations, icons, README) with `tests/cave_heating/test_mould.py`, `test_mould_schema.py` and `test_mould_ha.py`; `homeassistant/packages/cave_notifications.yaml` with `tests/packages/test_mould.py`; `tools/render_dashboard.py` with `tests/tools/test_mould_cards.py` and the golden home `tests/tools/golden/mould/`; `tests/fritz_home/test_mould.py`. Shared: `custom_components/cave_costs/counters.py` and its test (the reason), `tests/cave_heating/test_setup.py` and `test_schema.py` (the reason and the keys), `tests/tools/test_render_dashboard.py` (the allow-list), the row labels in `custom_components/cave_heating/holiday.py` and `tests/cave_heating/test_holiday.py`, `docs/concept.md`, `docs/dashboard-and-notifications.md`, `tests/docs/test_documentation.py` (the quoted texts), this file.
