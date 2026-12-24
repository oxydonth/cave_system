# WP10 — Sensor freshness and controller follow-ups

**State:** built (#29).

**Depends on:** 4, 7, 9

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** The control logic and the simulators' fidelity again, in a small area

**Goal.** A room sensor that is alive is never treated as stale, and the open items from the controller's reviews are closed (issues #21 and #13).

**Background.** Concept section 5.4 calls a room sensor stale when no entity of its device has reported for `sensor_stale`. Home Assistant's MQTT entities record no report when a message repeats a value, so a sensor whose temperature, humidity and battery level all stay exactly the same goes stale although it sends a message every hour. The room then falls back to the thermostat's own reading and the temperature feed stops, until a value changes. The device tests pin this as finding F4, a strict expected failure.

**Deliverables**

- Freshness that follows the messages a device sends, not the values that changed. Zigbee2MQTT already adds `last_seen` to every device's state (`advanced.last_seen: ISO_8601` has been in the configuration template since WP2), and the stand-in already publishes it and its discovery entry as Zigbee2MQTT 2.14.3 does. What is missing: Home Assistant's `last_seen` sensor is disabled by default (`enabled_by_default: false` in the discovery entry), so it has no state and the controller cannot see it. Once it is enabled, the existing rule, which takes the newest report of any entity of the sensor's device, counts every message. The expected design is that Zigbee2MQTT's discovery enables it, through `device_options`, `homeassistant`, `last_seen`, `enabled_by_default: true`, set from `compose.yaml` with Zigbee2MQTT's `ZIGBEE2MQTT_CONFIG_*` environment override so that no state file is edited. The stand-in transcribes the `device_options` merge and the per-entity override of Zigbee2MQTT's Home Assistant extension at 2.14.3, with the source cited as `sim/README.md` does for everything else. Read the source at the pinned version before building, including whether `device_options` can be set through the environment; if it shows that this cannot work, choose the mechanism it does support (for example Zigbee2MQTT's availability with a shorter timeout for room sensors, which issue #21 names) and give the reason in the pull request.
- Prefer the value of `last_seen` over the time Home Assistant recorded a report, if the rule can take it: a restart of Home Assistant, and Zigbee2MQTT's republish after it, write every entity again, so a sensor that died looks fresh for `sensor_stale` after every restart. That is today's behaviour too; say what you decided and why.
- A sensor entity that Home Assistant registered as disabled before this change stays disabled, because `enabled_by_default` applies only when an entity is first registered. Say how such an entity gets enabled without the owner doing it by hand (for example by `./cave apply`), and handle what follows from it: enabling an entity makes Home Assistant reload the MQTT integration about half a minute later, and during that reload every MQTT entity is unavailable, which window contacts, `window_unavailable_grace` and the problem sensors see. The change must not touch the Zigbee network key, the paired devices or anything else in Zigbee2MQTT's state. Test it.
- A sensor that stops sending still goes stale after `sensor_stale`, exactly as before. A thermostat's own entities, and FRITZ! devices, are not affected; say why.
- The strict expected failure for F4 is removed from the device tests, the case passes, and the device matrix shows no finding.
- From issue #13:
  - a window contact that is open and whose entity is then removed holds the pause for `window_unavailable_grace`, as an open contact that goes silent already does;
  - the three duplicate-command sequences listed there are either removed or shown, with the reason, to be unavoidable; each is covered by a test that asserts the exact commands sent;
  - a test for each of the three rules the issue lists as untested, each failing when its rule is broken.
- Concept section 5.4, `docs/devices.md`, `docs/pairing.md` and the matching point of `docs/hardware-acceptance.md` say what is now true. Issue #21's own suggestion to turn `last_seen` on in the template is out of date, as described above.

**Acceptance**

- A simulated SNZB-02P that sends identical values every hour for twelve hours keeps its room on the sensor's reading, and the feed continues. Without the change the same test fails.
- A simulated sensor that stops sending goes stale after `sensor_stale`.
- Breaking each new or newly tested rule fails a test; the pull request lists the breakages tried.
- The pipeline is green, including the device matrix without a finding and the end-to-end job.

**Paths:** `custom_components/cave_heating/`, `sim/`, `zigbee2mqtt/`, `compose.yaml`, `tests/cave_heating/`, `tests/sim/`, `tests/devices/`. Shared: `docs/concept.md` (section 5.4), `docs/devices.md` (the device tests and the SNZB-02P), `docs/pairing.md`, `docs/hardware-acceptance.md` (the point about a sensor in a steady room), and, only if enabling existing entities needs it, `ops/cave_ops/commands/apply.py` with its tests in `tests/ops/test_apply.py`.
