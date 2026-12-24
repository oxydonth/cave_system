# WP7 — Device integration tests

**State:** built (#14).

**Depends on:** 2, 3, 4

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** The evidence for requirement R3; needs each device's behaviour understood

**Goal.** Proof, device by device, that every recommended product works through Home Assistant with the heating logic: now against the simulators, and with one command against the real device once it is bought (requirement R3).

**Deliverables**

- `tests/devices/`: an in-process suite that runs every recommended device through Home Assistant's real MQTT and FRITZ! integrations, fed by the simulators, with `cave_heating` on top. Tests are parametrised by device model, so the test names read as a device-by-capability matrix.
  - **Every thermostat model** (TRV-ZBT, TRVZB, BTH-RA, FRITZ!Smart Thermo 302):
    - discovery gives the expected entities, entity IDs, temperature range and step;
    - heat at a target, with rounding and clamping to that model's step and range; off; back to heat;
    - a command is confirmed from the device's report, and an unanswered one is resent and then flagged;
    - a dial turned on the device becomes the room's override, and a mode changed on the device is put back;
    - the device going offline and coming back;
    - the battery level is available.
  - **Model-specific behaviour:**
    - Sonoff: the room temperature reaches the external input; the sensor selection is set once and is left alone when the device switches it by itself;
    - Bosch: the external temperature arrives at least every 30 minutes; window detection is switched off;
    - FRITZ!: both reporting behaviours; a command refused during summer mode, holiday mode or key lock makes the thermostat `blocked`; the mode is never set to `heat` on its own.
  - **Sensors:** the SNZB-02P supplies the room's temperature, humidity and the feed, including going stale; the SNZB-04P starts and ends the window pause, including going silent while open.
  - **Rooms built from each thermostat model** run the core scenarios of concept section 5.3: comfort and eco by schedule, window pause, away, boost, and an override that expires.
  - **A mixed room** with a Zigbee thermostat and a FRITZ! thermostat stays in step.
- **The matrix in the pipeline.** A small script turns the test results into a table of devices against capabilities, shown in the job summary of every pipeline run.
- **`cave device-check <thermostat entity>`** (`ops/cave_ops/commands/device_check.py`): the same questions asked of a real, paired device on the server, through Home Assistant's API with the script token. It first holds the thermostat with `cave_heating.hold`, so the controller neither reacts to the check nor passes it on to the room, and releases it at the end. It checks that the entity exists and is available, that it reports a temperature, that it accepts a target half a degree higher and reports it back, how long that took, and restores the original target; where the applied `heating.yaml` lists them, that the external temperature input accepts a value and that the settings entities exist with the configured options. It prints a pass/fail table with timings and exits non-zero on a failure. It changes nothing permanently: the original target is restored and the hold released whatever happens, and the hold ends by itself if the command is killed.
- Tests for `device-check` in `tests/ops/` with a fake Home Assistant: a device that passes, one that never confirms, one that is unavailable, and that in every case the original target is restored and the hold released.
- `docs/devices.md`: per device, what is tested, the known differences between simulator and real device, and how to run `device-check`.

**Acceptance**

- Every device of concept section 3.1 that is marked as simulated appears in the suite, and the matrix in the job summary has no gap for a capability that applies to the device.
- The suite runs as part of `make check` and takes no more than about two minutes.
- The pull request shows that breaking one simulated behaviour, such as a thermostat that ignores commands, makes the matching device tests fail.
- The `device-check` tests pass on Python 3.11 and 3.14.

**Paths:** `tests/devices/`, `ops/cave_ops/commands/device_check.py`, `tests/ops/` (device-check only), `docs/devices.md`. Shared: `ci.yml` (job summary), `pyproject.toml`, `uv.lock`.
