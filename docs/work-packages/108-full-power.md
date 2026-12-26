# WP108 — Warm up at full power

**State:** planned on 26 December 2026. One step, one pull request; no trial on a real thermostat is needed first.

**Depends on:** 13, 38, 88, 102, 106, 107

**Reads:** 4.2, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.16, 6, 8, 12, 14.3, 14.4, 15.7; changes 4.2, 5.1, 5.2, 5.9, 5.13 and 5.16

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, high, who hunts for a full target that outlives its reason: a sensor that is silent, frozen or falling, a restart, a hand change, a window, a change to eco; then for a room slower or warmer than before, and for a home without `sensor_correction` in which anything changes. **Why this level:** The targets go higher than before, but the thermostat still regulates and the driver stays as it is

**Goal.** A room that is clearly too cold is warmed as fast as its thermostat allows, every day, and then stays at its target.

**The problem.** A thermostat measures beside the radiator, several kelvin above the room. The correction (section 5.13) makes up for it, but only by half the error every 15 minutes. In the night's eco it goes down to about nothing. So each morning it climbs again for hours, while the thermostat reads its target and closes the valve. In some rooms it ends at `sensor_correction_max` with the room still 0.5 to 1 K short, although the thermostat would accept more.

## Decisions

**Two things, both in the correction.** The driver, the decision table and the hand-change rule (5.5) stay as they are, because the controller already sends "target plus correction".

1. **The full target.** In a warm-up the room is sent its target plus 6 K, at most the thermostats' maximum (22 °C: 28 °C), and never less than target plus correction.
2. **The memory.** The correction that last held the room at comfort is kept, and comfort begins with it, not with what the night left.

**The full target applies** to the reasons `preheat`, `warmup`, `comfort` and `boost`. Not to an override: at the dial the correction gives way, and in the app it is how a person stops the full target, as are eco and the room's off. Not to eco, away, holiday and mould, where nobody waits for warmth.

- **It begins** when the room sensor is at least 1.0 K below the room's target, the same figure as the pre-heat's `min_rise` (P4).
- **It ends** at 0.4 K below. The radiator's heat brings the rest; 0.3 and 0.5 differed little.
- **Only while the sensor can be trusted:** it has reported in the last 30 minutes, and has not fallen by 0.5 K within 30 minutes (an open window without a contact).
- **At most 6 hours, then 1 hour of pause;** the pause also follows an ordinary end. After the 6 hours the correction is set to `sensor_correction_max`, where today's would have climbed by then. With 4 hours, or without this, slow rooms got slower than today.
- A window pause, off, a hold, a hand change or another reason ends it at once, without a pause.

**The correction meanwhile** holds, with a new `Hold`, so nothing winds up. At the end the target is again target plus the remembered correction.

**What is remembered** is the correction after two of its steps in a row with reason `comfort`, no full target, the room within 0.5 K of its target and the correction free to move or at its limit. It is taken up when one of the four reasons follows eco, away, holiday or mould. Until a room has one, the value from before the setback counts, which `before_setback` keeps today for away and holiday; it now covers eco and mould too.

**Why both.** The full target alone is fast, but then the room falls back by up to 1.0 K, because the correction still has the night's value. The memory alone gains little where the thermostat closes early.

**Why 6 K and not simply 28 °C.** In a room at 22 °C it is the same. In one at 18 °C, 28 °C would let it get 7.6 K too warm if the server died at the worst moment, instead of 4.2 K, and the thermostat gains little from it.

**`sensor_correction_max` may be up to 6, so far 5;** its default stays 3. A room that stays short at 5 needs it: 22 °C and 6 K are the 28 °C the thermostat accepts. The owner sets it for such a room only.

**On for every room with `sensor_correction: true`.** Who wrote that key asked for the room to be warm by its own sensor, and the present behaviour is a weakness of that, not a choice. `full_warmup: false` in the room keeps full target and memory away, and the room is sent exactly what it was before. A room without `sensor_correction` changes in nothing. There is no new switch.

## What it brings

From a small simulation round the real `Correction` class and the simulator's radiator: comfort 22 °C from 06:00 to 22:00, eco 18.5 °C, `sensor_correction_max` 5. The minutes depend on the model; the order of the columns is what counts. "Falls" is how far the room later drops below its target.

| Warmth beside the radiator | Minutes to 0.5 K below: today | Memory alone | Full target alone (falls) | Both (falls) | Valve held open |
|---|---|---|---|---|---|
| 2 K | 257 | 245 | 245 (0.5 K) | 240 (0.2 K) | 237 |
| 4 K | 318 | 257 | 240 (0.7 K) | 245 (0.3 K) | 242 |
| 7 K | 509 | 426 | 291 (1.0 K) | 289 (0.4 K) | 245 |
| 7 K, strong radiator | 277 | 253 | 138 (0.6 K) | 138 (0.2 K) | 120 |
| 2 K, valve that opens slowly over 6 K | 430 | 354 | 278 (1.0 K) | 277 (0.3 K) | 251 |
| 7 K, valve that opens slowly over 3 K | never | never | 847 (0.5 K) | 847 (0.5 K); 424 with a maximum of 6 | 251 |

- With both, the room rises at most 0.3 K above its target (today 0.6 K) and gets 2 commands in a day instead of 4 to 14.
- After ten days at 16 °C no room is slower than today: 392 to 376, 398 to 373, 534 to 280 minutes. The 7 K room, which never arrived, does so after 563. The 2 K room rises 0.9 K above its target (today 0.6 K).
- **What it cannot do:** a room whose thermostat reads several kelvin below its target for hours and hardly rises is limited by its radiator or water. A higher target helps there only as far as the thermostat opens its valve further.

## When something fails

The thermostat always regulates by itself. A failure leaves a target that is too high, never an open valve.

| What | What happens |
|---|---|
| Server or Home Assistant dies in a phase | The last target stays, as today, until the server is back or someone turns the dial: at most 6 K above the room's target, today at most `sensor_correction_max`. Worst minute in the simulation: the room gets 2.0 to 4.2 K too warm (today at most 1.3 K), 0.4 K where the radiator limits. The limits of 6 hours and 1 hour do not help here |
| The sensor falls silent or unavailable | The full target ends 30 minutes after its last report; then as today |
| The sensor freezes but goes on reporting | 6 hours, 1 hour of pause, and again. 4.2 K too warm, today 3.3 K; at a maximum of 3 up to 3 K more is sent than today |
| The sensor reads 3 K too low | 3.3 K too warm beside 2 K of warmth, as today; 2.1 instead of 1.6 K beside 7 K |
| A window without a contact | No full target while the reading falls; otherwise as today, whose correction climbs too |
| Home Assistant restarts | Begin, pause and the sensor's last report are in the state file. With a report in the last 30 minutes the phase goes on and nothing is sent |

## What else it touches

- **Hand changes:** as in 5.5. A dial turned to exactly the target sent is not seen, as today.
- **Pre-heat (5.9) and holiday (H3):** each warm-up is marked with whether the full target ran in it. A room with it uses all samples, so at first it begins too early, never too late. With `full_warmup: false` it uses only those without the mark, so that it does not begin too late. The latest beginning stays.
- **Weak radiator check (5.16):** compares only warm-ups with the same mark (Q3).
- **Insights, costs, dashboard:** count and show the room's target, never the one sent. The air conditioner's rule C1 (14.3) sees reasons and "off", which stay.
- **Names:** per room `full_warmup` (default true, only with `sensor_correction: true`); `sensor_correction_state` gets the value `full`, and `sensor_correction` shows the kelvins added. In the state file, beside `offset`: `held`, and the phase's begin, pause and last report. A file of the release before is read as "nothing remembered", and an older release ignores the new keys.

## Not now: the FRITZ!Box's own timed boost

The box can open a valve fully for a set time, started by one of its templates, which Home Assistant offers as a button. It adds little: "both" is within 45 minutes of a valve held open in all rooms but the last. And it is the one way in which the thermostat no longer closes by itself. It is worth another look only for a room that stays short at 28 °C while its thermostat reads its target. It would have to meet:

- A start template made as plain "on" has no end and looks the same to Home Assistant (preset `boost`, no target). One set to more than the time assumed is as bad. Both must be found before a boost is trusted.
- A start template that also holds another room's thermostat heats that room blind: refused or ended.
- Proof on a real thermostat that a boost ends by itself, also with the box off, and that the ordinary target comes back.
- A rule against frozen sensors that does not lock out healthy rooms, a pause also after a normal end, and a way for a person to stop it.
- Pre-heat samples marked by use, and rule C1 (14.3) told of it.

**An offset of -2 K in the FRITZ!Box** is no substitute. The correction absorbs it, and it adds reach only once 28 °C is sent. Its price: dial and display are 2 K off, the room is up to 2 K too warm when its sensor is silent, and so is any room without the correction. It is worth a try only for that same room that stays short at 28 °C.

## Acceptance

Each with the real controller against the simulator, unless it says otherwise:

- The simulator's room gets a configurable warmth beside the radiator, `radiator_bias`; without it 2 K as today, and the existing tests do not change.
- **An ordinary morning after a night of eco**, 7 K beside a strong radiator: 21.5 °C at least 90 minutes earlier than with `full_warmup: false`. From then until 22:00 the room stays within 0.5 K of its target, with at most 3 commands.
- **Both parts are needed:** without the memory that test fails by the fall-back, without the full target by the time.
- **A long absence:** for each room of the table no later than with `full_warmup: false`, and at most 1.0 K above its target. A phase reaches its 6 hours in one of them.
- **Never wound up:** after a phase the correction is the remembered one; after the 6 hours the maximum.
- Each condition alone prevents or ends a phase: a sensor silent for 30 minutes, unavailable, falling by 0.5 K; window, eco, away, holiday, off, hold, override, hand change. A room 0.9 K below its target begins none.
- **A frozen sensor that goes on reporting:** never longer than 6 hours, at least 1 hour between, and never sent more than 6 K above the room's target.
- **The server stopped at every minute of a phase** (pure model), at 22 °C and 18 °C: the target left is at most 6 K above the room's, the thermostat closes at it, and no room of the table gets more than 4.5 K above its target.
- **A restart at every tenth minute of a phase** sends nothing; with a sensor silent since before it, the phase ends 30 minutes after the last report. A state file of the release before is read.
- A room without `sensor_correction`, and one with `full_warmup: false`, gets the same commands at the same times as with the code before, over a simulated week.
- Pre-heat: ready on the first morning after the update, and after `full_warmup: false`. The radiator check compares no marked warm-up with an unmarked one.
- Insights and costs of a day with a phase count 22 °C, not 28 °C. `sensor_correction_max: 6` is accepted, 6.5 refused.

**Paths:** `custom_components/cave_heating/` (`correction.py`, `room_features.py`, `runtime.py`, `schema.py`, `preheat.py`, `radiator_check.py`, `climate.py`, `diagnostics.py`, `const.py`, `translations/`, `README.md`), `sim/cave_sim/` (`room.py`, `fritz/box.py`, `zigbee/devices.py`, `season.py`, `home.py`, `runtime.py`, `control_api.py`), `sim/README.md`, `homeassistant/heating.example.yaml`, `docs/bluetooth-sensors.md`, `docs/pairing.md`, `tools/features.py`, `tools/dashboard_texts.py` and the rendered dashboards, `tests/cave_heating/`, `tests/fritz_home/`, `tests/sim/`, `tests/tools/`; shared: `docs/concept.md`, `docs/hardware-acceptance.md` (points 8.8), this file.

## For the owner

1. **On for all rooms with `sensor_correction`?** Recommended: yes, with `full_warmup: false` as the way out. The price is the first row of "When something fails".
2. **`sensor_correction_max: 6` for a room that stays short at 5?** Recommended: yes, for that room only, once this is built. A room that is not short would rise further above its target after an absence.
