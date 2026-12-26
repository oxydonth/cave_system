# WP108 — Warm up at full power

**State:** planned on 26 December 2026. Two steps, one pull request each; a trial on a real thermostat lies between them and decides whether step 2 is built.

**Depends on:** 13, 38, 88, 102, 106, 107

**Reads:** 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.16, 6, 8, 12, 15.7; step 2 changes 5.1, 5.2, 5.5, 5.9, 5.13, 5.16 and 12 and adds a section of its own to 5

**Implementer:** Opus 5.6, medium (step 1); Opus 5.6, high (step 2). **Reviewer:** Opus 5.6, high, who hunts for a valve that stays open: a moment at which the server, Home Assistant, the box or a sensor stops and the heat goes on for longer than one boost, an end that is not sent, a renewal without a fresh reading, a boost begun in another room; then for a boost taken for a hand change, and for a home without the key in which anything changes. **Why this level:** For the first time the system opens a valve that the thermostat no longer closes by itself

**Goal.** In a warm-up the valve is fully open until the room's own sensor is nearly at the target. Nothing that fails can keep it open for longer than the box's own timer, 30 minutes unless the owner sets more.

**The problem.** A FRITZ!Smart Thermo 302 measures beside the radiator. In a long warm-up it reads several kelvin above the room. The correction (section 5.13) raises the target it is sent, but by at most `sensor_correction_max`, and never above 28 °C, the most the integration takes. Example: comfort 22 °C, sent 27 °C, the thermostat reads 27 °C, the room has 20.5 °C. The valve is nearly shut and the room stays there for hours. The bound limits the warm-up, not the radiator.

## What was read, and where

- **The box has a boost with an end.** `sethkrboost` takes an end time, at most 24 hours ahead; 0 ends it (FRITZ! [AHA-HTTP-Interface](https://fritz.support/resources/AHA-HTTP-Interface.pdf), 5 August 2025). `pyfritzhome` 0.6.21 has it as `set_boost_mode`, but always adds the time now, so its 0 seconds is not the box's 0.
- **Home Assistant 2026.12.2 offers no action for it.** Its preset `boost` sends the thermostat "on" (`PRESET_API_HKR_STATE_MAPPING`, `fritzbox/climate.py`), which has no end. An action for "window open" was merged into its development version on 7 December 2026 ([core #167125](https://github.com/home-assistant/core/pull/167125)); none for the boost.
- **A template of the box can start the timed boost, and Home Assistant can apply a template.** A template for thermostats has the modes `boost`, with a time of 1 second to 4 hours, and `disableSpecialMode` (FRITZ! [Smart Home REST API](https://fritz.support/resources/SmarthomeRestApiFRITZOS82.html), `IF_template_thermostat`; `<timer_control>` in the AHA document). Users describe it in the box's pages as "Zeitlich begrenzte Einstellungen", "Boost-Funktion", 5 to 120 minutes, with a second template that ends it ([forum, 2023](https://www.ip-phone-forum.de/threads/fritz-dect-301-sehr-lange-aufheizphase-da-regler-das-ventil-nicht-voll-%C3%B6ffnet.312159/page-4)). The integration makes a `button` entity of each template (`fritzbox/button.py`). One template can hold all thermostats of a room.
- **The boost lies over the target and does not change it.** A 302's diagnostics during a boost show `boost_active` with the target as before ([core #163316](https://github.com/home-assistant/core/issues/163316)). The climate entity then shows the preset `boost`.
- **The time counts from the command at the box.** The thermostat fetches it up to about 4 minutes later and shows "Boost bis 18:29", so it seems to know the end itself (same forum thread).
- **Not in any source:** which target applies after a boost; whether a new target, an "off" or the dial ends one; whether applying the template again moves the end; what a restart of the box does to it. The trial answers these.

## Decisions

**The way: the box's own timed boost, through two templates and `button.press`.** The owner makes two templates per room in the FRITZ!Box: one starts a boost of 30 minutes, one ends it. `cave_heating` presses their buttons. The target sent as ever stays under the boost, so whatever ends it leaves the thermostat regulating on the ordinary target. The timer runs in the box, not in the server. The controller already writes `number`, `select` and `switch` entities of thermostats (section 5.5), so a `button` is no new kind of coupling.

Rejected:

- **The preset `boost`.** Without the server the room heats without bound. A timetable in the box that ends it every hour would bound it, but would be a second scheduler (section 5.6) and change the target every hour of the day.
- **`set_boost_mode` through the loaded entry's `runtime_data.fritz`.** It needs no templates and takes any length. But it reaches into the internals of another integration, which a contributor is moving to the box's new interface (core #167125). It is the second choice if the trial shows that templates do not do it.
- **A login of our own to the box.** A second copy of the password and a second client, for the same command.
- **28 °C instead of comfort plus correction.** Safe, but gains only the last kelvin, and nothing in a room whose thermostat reads higher.
- **A higher `sensor_correction_max`.** 28 °C is the end of it.
- **Waiting for an action in Home Assistant.** Worth proposing there. When it comes, it can replace the templates.

**Where it applies.** In rows 4 (a boost only), 4c, 6 and 7 of section 5.3: reasons `boost`, `warmup`, `preheat`, `comfort`. Not for an override (one from the dial is not meant on the room sensor; whoever wants heat fast has the boost), nor for `eco`, `away`, `holiday` and `mould`, where nobody waits for warmth. The rows, reasons and targets stay as they are.

**It begins** when all of this has held for 10 minutes:

- The room sensor reads at least 1.0 K below the room's target. That is `min_rise` of the pre-heat (P4); a room 0.3 K cold is left to the correction.
- A thermostat of the room reads at most 3 K below the target it has, and at least 2 K above the room sensor. Then the radiator is hot and the valve about to close, so full power helps. So it never begins while the boiler gives no heat, and a second thermometer has seen the heat. The trial confirms both numbers.
- The room sensor is fresh and has reported within the last 20 minutes. Never on the thermostats' own reading.
- No window is open: no pause, no `window_detection` or guess, and 30 minutes since the last one closed.
- Every thermostat of the room is `ok`, confirmed at its target, not held, and no change at a thermostat is being collected.

**It ends**, with the end template at once, when one of these comes:

- The room is 0.5 K below its target, or as far below as it rose in the last 15 minutes, if that is more. The radiator's heat and up to 4 minutes of radio bring the rest.
- The target or the reason changes to one it does not apply to; the switch, the room or the home goes off; a window opens.
- The room sensor is silent for 20 minutes, unavailable, or falls 0.3 K below its highest reading of this phase (an open window that nothing reports).
- The room has not risen 0.3 K in 45 minutes. Then none begins until the sensor has risen 0.5 K from there, or for 6 hours: a frozen reading gets one try.
- A thermostat is not `ok`, or its target was changed by hand. The hand change becomes the override as in section 5.5.
- 2 hours are over. Then it pauses for 1 hour, in which the thermostats regulate as today.

At most 6 hours in 24 per room, for the sensor that reads too low without being frozen. No system without a second room sensor can tell that one.

**Renewing.** The start template is pressed again after two thirds of its time, only while nothing of "It ends" applies: every 20 minutes, so at most 4 presses in an hour. Presses count in the command budget. The end is never held back by it: a used-up budget must not keep a valve open.

**The proof before the trust.** The first phase of a room is not renewed. Only when a boost has been seen to end by itself, within 5 minutes of `minutes`, are later ones renewed; until then each phase is one boost long. This is kept in the state file and forgotten when the room's entry changes. So a template with a wrong time is found before it matters.

**Seen, not assumed.** A press of a button that is unavailable does nothing and reports no error. So a start counts once every FRITZ! thermostat of the room shows the preset `boost`. If not within 5 minutes, it is pressed once more, then ended, and the room's problem sensor says so; no new try before the next day or a reload. An end counts when the preset is gone. It is repeated every 5 minutes, three times, then the problem sensor says so, and the box ends it.

**A boost the system did not begin**, from the device or the box's app, is left alone, as today.

**The correction** holds while full power runs (a new `Hold`) and for one interval after it. Nothing is wound up, and what was learnt is sent as before. A target that reads as none during a boost (firmware that reports "on") counts as the wanted one while ours runs. For `confirm_timeout` after the end no report is a hand change, as after a hold.

**The pre-heat** marks each warm-up with whether full power was switched on for the room. The model uses those of the way in effect once it has `min_samples` of them, else all: too early at first after switching on, never too late. The newest `min_samples` of the other way are kept beside the 60, so switching off finds its old model again. The holiday's reckoning (H3) follows from the model; its latest beginning stays.

**The weak radiator check** compares only warm-ups of the same way (Q3), because an open valve warms the thermostat too and would read as `covered`.

**Nothing else changes.** The costs count the target, which stays. The insights judge a FRITZ! room by its temperature, as before.

## When something fails

| What | What happens |
|---|---|
| Server or Home Assistant dies | The box ends the boost at most 30 minutes after the last press; the ordinary target is already in the thermostat |
| Home Assistant restarts | A phase from before is over: ended once if the preset is still `boost`, and begun again only by the rules. The hours used are kept |
| The box restarts | The thermostats are unavailable, so the phase is over; ended once when they return with `boost`. Whether the thermostat ends it alone: trial |
| The end is lost or refused | Repeated, then told; the box's timer ends it |
| An open window while the end is lost | "Off" is sent after the end (row 3); whether it wins over a boost: trial. At most 30 minutes |
| Summer or holiday mode or key lock in the box | The thermostat is `blocked`, so none begins and a running one ends |
| Thermostats of another make in the room | They get nothing and regulate as today; only the FRITZ! ones have to show `boost` |
| The server's clock jumps | The box counts its own 30 minutes; a phase whose times do not fit the clock is ended |

A radiator at full heat is as hot as today at 28 °C in a cold room.

## Names

| Key or entity | Meaning |
|---|---|
| Per room, `full_power` | Optional; without it nothing changes. `start` and `end`: `button` entities, each only once in the file. `minutes`: 30, from 30 to 60, the time set in the start template and so the longest that a failure can last. Needs `temperature_sensor`; refused with an `external_temperature` |
| `switch.cave_full_power` | Exists while a room has the key; off the first time it appears; kept. Off ends all at once |
| `climate.cave_<room>` | For such a room `full_power` (`on`, `waiting`, `paused`, `off`) and `full_power_because` |
| State file, per room | `full_power`: begun, last press, the hours used, the pause, the proof |

The switch and the room's state stand in the dashboard, with a row on the page "Extras". The guide says how to make the templates.

## Without building anything

The FRITZ!Box can shift a thermostat's reading (an offset, `docs/bluetooth-sensors.md`, part 6; so far the guides say 0 beside the correction). With -2 K the thermostat closes 2 K later, and the 28 °C reach 2 K further. The thermostat still regulates by itself, so no failure leaves a valve open.
The price: beside a cold radiator it reads 2 K too low. So a room heats on for a while after the change to eco, until the correction has gone down, and is up to 2 K too warm when its sensor is silent.
It is worth a week's try before step 2.

## Steps

**Step 1: the simulator and the trial.** The fake FRITZ!Box gets templates (`gettemplatelistinfos` with `<timer_control>`, `applytemplate`), a thermostat that keeps the boost's end itself while the box is down, and options for what no source says: the target during a boost, what ends one, whether a second start moves the end, the target after it. The room model gets a configurable warmth beside the radiator, 7 K, so that it shows the problem. `docs/hardware-acceptance.md` gets point 8.11, the trial, done by hand with the two buttons, the thermostat kept from the controller by `cave_heating.hold`:

- Do both templates exist in the box, and do they appear as buttons? For how long at most?
- With the start pressed: when does the valve open, what do the target and the preset show, and does the boost end by itself on time? Which target applies then?
- Does a second start move the end? Does the end template end it, and after how long?
- During a boost: a new target, "off", the dial, the thermostat's own window detection. What does each do?
- With the box unplugged during a boost: does the thermostat close on time?
- In a warm-up: how many kelvin below its target does the thermostat begin to close, how fast does the room rise with it open, and how far does it rise after the end? Does the valve whistle?

Step 2 is not built if a boost does not end by itself, also without the box, or if the ordinary target does not come back.

**Step 2: the rules**, as above, in a pure module of its own with the driver and the correction told of it. The numbers follow the trial.

## Acceptance

Step 1:

- Through Home Assistant's real integration a press starts the boost in the fake box and it ends by itself, also with the box down.
- With 7 K beside the radiator, a room warmed to 22 °C with today's code stays more than 1 K below it for 3 hours. Step 2 turns this test.

Step 2:

- The same room, from 19 °C, reaches 21.5 °C at most 30 minutes later than with a valve held fully open, and rises to at most 22.5 °C.
- **The controller is stopped at every minute of a phase:** the valve is regulated again at most `minutes` and 5 after the last press, each time at the ordinary target.
- Each cause in "It ends" ends a phase on its own, and each condition in "It begins" on its own prevents one.
- A frozen sensor, one that falls silent and one that reads 3 K too low: the hours of full power stay within the limits named.
- An end that is lost, refused or finds its button unavailable is repeated and told. A start template of another room is ended and told. A start template with 120 minutes is never renewed.
- With each option of the fake box no boost becomes an override, and a target turned at the thermostat during one does.
- Never more than 4 starts in an hour, and an end goes out with the budget used up.
- The correction after a phase is what it was before it. The pre-heat is ready on the first morning after switching on and after switching off.
- A restart during a phase, and with a state file of the release before.
- A home without the key, and one with the switch off, sends exactly what it sent before.

**Paths:** step 1: `sim/cave_sim/fritz/box.py`, `sim/cave_sim/room.py`, `sim/cave_sim/home.py`, `sim/README.md`, `tests/sim/`, `tests/fritz_home/`, `docs/hardware-acceptance.md`. Step 2: `custom_components/cave_heating/` (new `full_power.py`; `schema.py`, `driver.py`, `correction.py`, `room_features.py`, `runtime.py`, `preheat.py`, `radiator_check.py`, `climate.py`, `switch.py`, `diagnostics.py`, `texts.py`, `icons.json`, `translations/`, `README.md`), `tools/render_dashboard.py`, `tools/dashboard_texts.py`, `tools/features.py` and the rendered dashboards, `homeassistant/heating.example.yaml`, `docs/pairing.md`, their tests; shared: `docs/concept.md`, `docs/hardware-acceptance.md`, this file.

## For the owner

1. **Try the offset of -2 K first?** Recommended: yes, for a week, while step 1 is built. If the rooms get warm with it, step 2 may not be worth its risk.
2. **The trial takes about an hour** at one thermostat, with the box unplugged once. Step 2 waits for it.
