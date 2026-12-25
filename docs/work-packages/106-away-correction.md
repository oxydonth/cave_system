# WP106 — The sensor correction while away and on holiday

**State:** built on 25 December 2026. One pull request. Not yet seen on real thermostats.

**Depends on:** 13, 42

**Reads:** 5.3, 5.5, 5.9, 5.11, 5.12, 5.13

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a way a room gets colder than its lower target, for a way the return starts without what was learnt, and for a way the remembered value outlives what it belongs to. **Why this level:** It changes what every corrected room is sent while nobody watches it

**Goal.** A room with `sensor_correction: true` cools to its away or holiday temperature. Until now the correction learnt at comfort, up to 5 K, was kept as it was, and the valves opened that much above the lower target.

**Decided by the owner on 25 December 2026:** the correction shrinks while the home is away or on holiday.

**Decisions** (with what was rejected):

- Away and on holiday the correction follows the rules of any evening after the change to eco. Rejected: zero at once, which without the room sensor's word would leave a room below its lower target where the thermostat really reads too warm; and a smaller bound, a number to guess.
- What was learnt before is remembered and taken up again at once. Rejected: learning it anew, at most 0.5 K a quarter of an hour, which would make every return slower.
- A boost while away heats for people, so it is sent with what was learnt. The mould protection counts as the row it raises. Radiators switched off neither begin nor end a setback.

**Rules:** "Away and on holiday" in concept section 5.13.

**Acceptance**

- In the simulated home (the FRITZ!Box home's room model) a room with a learnt correction cools to within 0.5 K of the away temperature, not further, and the return sends at once what was sent before.
- A restart while away keeps the correction and what is remembered; a state file of an earlier release is read.
- A turned dial and a stale room sensor forget both.
- The diagnostics download does not contain what is remembered, because it tells that the home is away.
- A home without `sensor_correction` sends exactly what it sent before.

**Paths:** `custom_components/cave_heating/correction.py`, `room_features.py`, `diagnostics.py`, `README.md`, their tests, `tests/fritz_home/test_sensor_correction.py`; shared: `docs/concept.md`, `docs/hardware-acceptance.md`, this file.
