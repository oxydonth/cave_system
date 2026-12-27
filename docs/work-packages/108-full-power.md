# WP108 — Warm up at full power

**State:** built on 26 December 2026. One pull request. Not yet seen on real thermostats.

**Depends on:** 13, 38, 88, 102, 106, 107

**Reads:** 4.2, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.16, 6, 8, 12, 14.3, 14.4, 15.7; changes 5.1, 5.2, 5.9, 5.11, 5.13, 5.16 and 12

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, high, who hunts for a full target that outlives its reason: a sensor that is silent, frozen or falling, a restart, a hand change, a window, a change to eco; then for a room slower or warmer than before, and for a room without `full_warmup: true` in which anything changes. **Why this level:** The targets go higher than before, but the thermostat still regulates and the driver stays as it is

**Goal.** A room that is clearly too cold is warmed as fast as its thermostat allows, every day, and then stays at its target.

**The problem.** A thermostat measures beside the radiator, several kelvin above the room. The correction (section 5.13) makes up for it, but only by half the error every 15 minutes, and in the night's eco it goes down again. So each morning it climbs for hours while the thermostat reads its target and closes the valve.

## What is built

Per room, off unless it says `full_warmup: true` beside `sensor_correction: true`. The rules are in section 5.13, "Warm up at full power". The driver, the decision table and the hand-change rule (5.5) are untouched.

1. **The full target.** In `preheat`, `warmup`, `comfort` and `boost`, from 1.0 K to 0.2 K below its target, the room is sent its target plus its own `sensor_correction_max`. This is where today's correction would climb to by itself; the phase only goes there at once.
2. **The memory.** The correction that last held the room is kept, and a warm-up after eco, away, a holiday or mould begins with it if it is higher. So does a room whose sensor comes back after more than 30 minutes, or in which a change at the dial has ended, instead of from zero.

**Why both.** The full target alone falls back by up to 1 K when it ends, because the correction still has the night's value. For the same reason it waits until something is remembered, so the first day is as without the key. The memory alone gains little where the thermostat closes early.

**Why it ends at 0.2 K.** There the correction's dead band begins, and there the pre-heat counts a warm-up as reached. With 0.3 and 0.4 K rooms fell back and got to 0.2 K later than today after an absence.

**Why the correction goes on meanwhile.** Held still, it left a room that needs more than last time (after a cold snap, after days away) short at the end, and slower than today. By its own rules it already stands still while the room rises fast.

**No time limit.** A room that never arrives stays at its maximum, as today.

**`sensor_correction_max` may be up to 6, so far 5;** its default stays 3. It is for a room that stays short at 5: 22 °C and 6 K are the 28 °C the thermostat accepts.

**Names:** `full_warmup` per room; `sensor_correction_state` gets the value `full`. In the state file, under the room's `sensor_correction` and only with the key: `full_warmup` with `held`, `lowered`, `full_report`, `paused_until`, `identity`. An older release ignores it.

## What it brings

From a small simulation round the real `Correction` class and the simulator's radiator: comfort 22 °C from 06:00 to 22:00, eco 18.5 °C, outdoors 16 °C, `sensor_correction_max` 5, an ordinary day after some days. Minutes to 0.5 K / 0.2 K below the target. They depend on the model; the order of the columns is what counts.

| Warmth beside the radiator | Today | Memory alone | Full target alone | Both | Both, maximum 6 | Valve held open |
|---|---|---|---|---|---|---|
| 2 K | 257 / 285 | 245 / 273 | 239 / 267 | 239 / 267 | same | 236 / 264 |
| 4 K | 318 / 358 | 257 / 284 | 246 / 273 | 245 / 272 | same | 240 / 268 |
| 7 K | 509 / 742 | 426 / 658 | 426 / 658 | 427 / 658 | 283 / 359 | 242 / 269 |
| 2 K, strong radiator | 151 / 170 | 129 / 153 | 120 / 131 | 118 / 129 | same | 116 / 127 |
| 4 K, strong radiator | 210 / 240 | 168 / 200 | 123 / 134 | 124 / 135 | same | 121 / 132 |
| 7 K, strong radiator | 277 / 309 | 253 / 282 | 155 / 180 | 154 / 180 | 136 / 150 | 120 / 131 |
| 2 K, valve that opens slowly over 6 K | 430 / 548 | 354 / 472 | 351 / 469 | 352 / 470 | 280 / 331 | 249 / 276 |
| 7 K, valve that opens slowly over 3 K | never | never | never | never | 424 / 624 | 248 / 275 |

- The full target alone (measured without the wait for a memory) is as fast as both, but the 4 K room and the strong ones then fall 0.5 to 0.6 K below their target.
- With both, in steady weather a room rises at most 0.4 K above its target (today 0.6 K) and is sent 1 to 5 targets in a day instead of 4 to 14.
- With the default maximum of 3 the gain is smaller where much is read beside the radiator: 257 to 243, 369 to 324, 322 to 264 minutes for 2 K, 4 K and 7 K strong. The 7 K room arrives with neither.
- After ten days at 16 °C, outdoors 12 °C, the strong rooms reach 0.2 K below 47 to 145 minutes earlier; the others arrive with neither. None rises higher than today.
- On the first day of a cold snap (outdoors 16 to 10 °C) a 4 K room with a middling radiator reached 0.2 K below 10 minutes later than today; no other room was later.
- **The price: warmer after a change.** On the first mild day after cold ones (outdoors 10 to 16 °C or 8 to 14 °C) strong rooms rise 0.5 to 0.8 K above their target instead of 0.3 to 0.45 K, for up to 93 minutes more than 0.5 K, and about 1 K with a very strong radiator. The day after an evening without hot water it was 1.2 K instead of 0.5 K. The remembered correction is too high then; it corrects itself within hours while the sensor reports. With a sensor gone for 35 minutes and back for 20, over and over, it did not: a strong room stayed 1.5 to 2.6 K too warm on average. It takes both faults at once, and the bound is `sensor_correction_max`.
- **What it cannot do:** a room whose thermostat reads several kelvin below its target for hours and hardly rises is limited by its radiator or water.

## When something fails

The thermostat always regulates by itself. A failure leaves a target that is too high, never an open valve.

| What | What happens |
|---|---|
| Server or Home Assistant dies in a phase | The last target stays, as today, until the server is back or someone turns the dial: at most `sensor_correction_max` above the room's. Worst minute in the simulation: 3.3 K too warm at a maximum of 5 and 1.8 K at 3 (today 1.3 and 0.7 K); if it gets 6 K milder outdoors at that moment, 4.3 and 2.6 K (today 3.3 and 2.3 K) |
| The sensor falls silent or unavailable | The full target ends 30 minutes after its last report. When the sensor is back, the remembered correction is too. With reports every 35 to 50 minutes the full target goes on and off with them, within the command budget; a pause there cost up to 20 minutes after a short outage |
| The sensor freezes but goes on reporting, or reads 3 K too low | As today, whose correction climbs to the same maximum: up to 3.3 K too warm |
| A window without a contact | It ends once the reading has fallen by 0.5 K within 30 minutes; otherwise as today, whose correction climbs too |
| Home Assistant restarts | With a report in the last 30 minutes the phase goes on and nothing is sent |

## What else it touches

- **Hand changes:** as in 5.5. A dial turned to exactly the target sent is not seen, as today.
- **Pre-heat (5.9) and holiday (H3):** each warm-up is marked with whether the full target ran in it. A room with the key uses all samples, so at first it begins too early, never too late. With the key taken out it uses the unmarked ones once it has `min_samples` of them, until then all.
- **Weak radiator check (5.16):** compares only warm-ups with the same mark (Q3), so it says nothing for such a room until enough marked ones exist.
- **Insights, costs, dashboard:** count and show the room's target, never the one sent. The air conditioner's rule C1 (14.3) sees reasons and "off", which stay.
- **Diagnostics:** what would tell that or since when a room is warmed for people is redacted, also what the correction adds now.
- **Going back to an older release:** its pre-heat counts the marked warm-ups too and begins too late until it has learnt slower ones. Hiding them from it was not done: in a room with the key for two months or more it would have none left and not pre-heat at all.

## Not now

**The FRITZ!Box's own timed boost** can hold a valve open for a set time, started by one of its templates. "Both" is within 5 minutes of a valve held open in half of the rooms, and it is the one way in which the thermostat no longer closes by itself. It is worth another look only for a room that stays short at 28 °C while its thermostat reads its target. It would need: a template without an end, or one that also holds another room's thermostat, found and refused; proof on a real thermostat that a boost ends by itself; the same rules for the sensor and the pause as above; a way for a person to stop it; rule C1 told of it.

**An offset of -2 K in the FRITZ!Box** is no substitute. The correction absorbs it; dial and display are 2 K off, and the room is up to 2 K too warm when its sensor is silent.

## Acceptance

In `tests/cave_heating/test_full_warmup.py` with the real `Correction` against the simulator's radiator, in `test_full_warmup_ha.py` with Home Assistant, unless it says otherwise:

- The simulator's room has a configurable warmth beside the radiator, `radiator_bias`; without it 2 K as before.
- **No ordinary morning is slower or warmer:** each room of the table is at 0.2 K below no later than without the key, and at most 0.5 K above its target, or as far as without the key.
- **A strong radiator with 7 K beside it, maximum 5:** 21.5 °C at least 90 minutes earlier than without the key. After that the room stays within 0.5 K of its target until 22:00. From 06:00 to 22:00, the target of 06:00 included, it is sent at most 4 targets; without the key more than 10.
- **Both parts are needed:** without the memory that test fails by the fall-back, without the full target by the time.
- **The first day** is no slower than without the key; **after ten days away** neither slower nor warmer.
- Each condition alone prevents or ends a phase: a sensor silent for 30 minutes, unavailable, falling by 0.5 K; window, eco, away, holiday, mould, off, override, hand change. A room 0.9 K below its target begins none.
- **A sensor gone** for more than 30 minutes, across the start of comfort or within it, a change at the dial that has ended and a long stop of the server: the remembered correction is taken up, and the room does not fall back by more than 0.5 K.
- **A frozen sensor and one that reads 3 K low** leave the room no warmer than without the key.
- **The server stopped at every minute of the day,** at a maximum of 3 and 5, also on a day milder than those before: the target left is at most the maximum above the room's, and the room never gets warmer than that.
- **A restart at every tenth minute** sends nothing; with a sensor silent since before it, the phase ends 30 minutes after the last report. A state file of the release before, a broken one and times ahead of the clock are read.
- A room without the key gets the same targets at the same times as with the code before, over a simulated week, and its state file is as before.
- Pre-heat: ready on the first morning after the update, and after the key is taken out. The radiator check compares no marked warm-up with an unmarked one.
- `sensor_correction_max: 6` is accepted, 6.5 refused; `full_warmup: true` without `sensor_correction: true` is refused.
- Against the fake FRITZ!Box with a thermostat that reads high: one target of 26 °C at once, and the room within 0.5 K at least an hour earlier.

**Paths:** `custom_components/cave_heating/` (`full_warmup.py`, `correction.py`, `room_features.py`, `runtime.py`, `schema.py`, `preheat.py`, `radiator_check.py`, `diagnostics.py`, `translations/`, `README.md`), `sim/cave_sim/` (`room.py`, `fritz/box.py`, `zigbee/devices.py`, `home.py`, `runtime.py`), `sim/README.md`, `homeassistant/heating.example.yaml`, `docs/bluetooth-sensors.md`, `docs/pairing.md`, `docs/messages.md`, `tools/features.py`, `tools/dashboard_texts.py` and the rendered page Extras, `tests/cave_heating/`, `tests/fritz_home/`, `tests/sim/`, `tests/tools/`; shared: `docs/concept.md`, `docs/hardware-acceptance.md` (point 8.8), this file.

## For the owner

1. **In which rooms `full_warmup: true`?** Recommended: in every room with `sensor_correction: true` that is slow in the morning. The price is the first row of "When something fails".
2. **`sensor_correction_max: 6` for a room that stays short at 5?** Recommended: yes, for that room only, after some days with the key. The maximum is also the bound when the server stops.
