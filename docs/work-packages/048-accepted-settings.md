# WP48 — Only settings the devices accept

**State:** built (#132).

**Depends on:** 4, 25, 42, 43

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high. **Why this level:** Every temperature of `cave_heating` and `cave_cooling` and a contract change of both: the stored values are corrected in the owner's home, so it must be shown that no room heats to anything else than before; built in December 2026, planned in the same pull request

**Goal.** Every temperature a user can set in `cave_heating` and `cave_cooling` offers only values the room's devices accept, their range and their step, taken from what the devices report and not fixed per brand (concept sections 5.2 and 14.5).

**Background.** The owner asked in December 2026 for only settings the physical devices accept. His FRITZ! thermostats report 8 to 28 °C and no step (Home Assistant then uses 0.5 K), while the room climates, the comfort, eco, away, holiday and mould protection numbers and the boost service offered 5 to 30 °C. A room at his away temperature of 6 °C showed 6 while its thermostats showed 8, because the driver clamps every target to what the thermostat reports (concept section 5.5): accepted by the system, and silently not what the radiator did. The cooling's room target offered 16 to 30 °C in half degrees whatever the unit reported.

**Deliverables**

- **A room's range** (`cave_heating`'s new `limits.py`, without Home Assistant): the intersection of its thermostats' reported `min_temp` to `max_temp`, in the coarsest reported `target_temp_step` (0.5 K without one, or the precision where that is coarser, as the driver rounds to it). The away and holiday temperatures use the intersection over every room, the mould protection temperature over the rooms the guard covers. An empty intersection uses the widest single range, with a warning in the log once and `limits_conflict` in the room's diagnostics, and never stops the setup.
- **Until a thermostat has reported**, the range it reported last, kept in the state file (`thermostat_ranges`); one never seen is left out, and only where none was seen 5 to 30 °C in 0.5 K steps. A thermostat the file names anew is read when the file is applied. A range learnt later changes the entities' `min_temp`, `max_temp` and `target_temp_step` (the numbers' `min`, `max`, `step`) without a restart.
- **Input outside the range**: the entities do not offer it, Home Assistant's own services refuse it, and `cave_heating.boost` refuses it with a `ServiceValidationError` that names the range (`temperature_out_of_range`, in English and German); the controller refuses it also when called directly. A value within is rounded to the step, half up.
- **Stored or configured values outside**: once every thermostat a value reaches has reported its range (never against 5 to 30 °C), the nearest accepted value, which is what the thermostat already did; stored, and logged once at info level. A boost temperature of the file beyond a room's range is shown as what the room gets. The file's own check keeps 5 to 30 °C.
- **Cooling**: the same against the unit's reported range, in half degrees whatever its step, since the room's target is never sent as it is (16 to 30 °C until it has reported), the last range kept with the room's state (`unit_range`).
- **Documentation**: concept sections 5.2 and 14.5 (contract), the sentences of 5.11 and 5.12 that repeat the ranges, both integrations' READMEs, `docs/dashboard-and-notifications.md`, this file (the package's row and section).

**Acceptance**

- Home Assistant tests in `tests/cave_heating/` and `tests/cave_cooling/` that fail when the rule is broken: entity min, max and step follow the devices; the intersection of two thermostats with different ranges; an empty intersection; no report yet, then a report narrows; the range kept across a restart; a service refused with the range in the message; the stored away 6.0 becomes 8.0 and the target sent stays 8.0, compared with what was sent before for the owner's case and for values in range; the holiday, mould protection and schedule values limited; the cooling the same.
- The fake FRITZ!Box and device tests and the end-to-end demo stay green (the demo's Zigbee thermostats report 4 to 35 and 5 to 30 °C, its FRITZ! ones 8 to 28).
- A breakage table in the pull request.
- No room heats to anything else than before where the thermostats a setting reaches share one range, as in a home of FRITZ! thermostats only: they already clamped. Where they differ, a home-wide setting becomes what every room accepts, on purpose.

**Paths:** `custom_components/cave_heating/` (`limits.py`, `runtime.py`, `climate.py`, `number.py`, `services.py`, `services.yaml`, `holiday.py` and `mould.py` for what they restore, the translations, README), `custom_components/cave_cooling/` (`logic.py`, `runtime.py`, `climate.py`, the translations, README), `tests/cave_heating/test_device_limits.py`, `test_limits.py`, and the tests whose expectations the rule changes (`test_thermostats.py`, `test_holiday_ha.py`, `test_review_findings.py`), `tests/cave_cooling/test_device_limits.py` and `test_integration.py`, and the device test of clamping (`tests/devices/test_thermostats.py`, its capability text in `tests/devices/capabilities.py` and `docs/devices.md`). Shared: `docs/concept.md` (sections 5.2, 5.11, 5.12 and 14.5), `docs/dashboard-and-notifications.md`, this file (the package's row and section).
