# WP113 — What a failing feature may do to the heating

**State:** built on 27 December 2026. Part 5, the turn at the dial, is a commit of its own and can be a pull request of its own.

**Depends on:** 13, 57, 107, 108, 109

**Reads:** 5.3, 5.4, 5.5, 5.7, 5.13, 5.21, 11

**Implementer:** Opus 5.6, high. **Reviewer:** Opus 5.6, high, who looks for a home in which nothing fails and that is heated differently than before, for an error that still ends the set-up or an evaluation, and for a moment kept in memory that a clock set back lengthens. **Why this level:** Small changes, but on the paths that every room's heating takes

**Goal.** One feature that fails costs itself and nothing else, somebody is told when it stays so, and a wrong clock holds no thermostat back. From the second architecture review of 27 December 2026 (findings A1, A2, A3, A4, A6, A7, A8).

**What it does**

1. **Everything a feature is told or shows goes through the guard** (A1). The states of its entities, their first reading at a start or a reload, and every entity's display. Before, one reading that raised ended the set-up of the whole heating, and one display kept the entities after it from being told.
2. **What keeps failing is told** (A2): after ten minutes one repair notice, `feature_failing`, names each feature, room or entity in the owner's words, and goes when it works again. A presence that cannot be read counts as somebody at home, as section 5.4 says of every failure of it.
3. **A clock set back lengthens nothing** (A4). The minute's check hands the step to one method, and every part moves the moments it keeps back by it (concept section 5.4).
4. **The order of the features is declared** (A6) with the feature that needs it and held by a test; the decision table's test of every combination knows the pre-heat, the holiday, its warm-up and the mould protection (A7); the outdoor temperature's running day is stored every hour and not at every report (A8), so that a quiet home's state file is written a few times in three hours and not 180 times.
5. **A turn at the dial counts from what the thermostat showed** (A3; the owner's decision of 27 December 2026: "a turn at a corrected thermostat counts relative to the wanted room temperature"). With 21 °C wanted and 26 °C shown, a turn to 24 °C makes the room's target 19 °C. Before, it made it 24 °C, so that a turn down could heat the room more. Without a correction nothing changes. The rules are in concept sections 5.5 and 5.13.

**Decisions** (with what was rejected):

- One repair notice for all, with a constant id. Rejected: one for each feature, a flood when one cause breaks several; a notification on the phone, since the notice stands until it is over.
- Ten minutes. Rejected: at once, which tells of one odd reading that is gone at the next.
- The notice does not make the update's health check fail. Rejected for now: the owner decides whether a feature that fails should take a release back.
- The kept moments move with the clock. Rejected: counting with the monotonic clock everywhere, which changes every rule and cannot be stored; bounding each moment at each evaluation, which cuts a hold or a boost only to its longest length; a reload of the integration after a step, which loses what is not stored (the confirmations, the hour's commands).
- A clock set forward moves nothing. What is waited for ends early, never late, and a server that slept looks the same: its hours have passed.
- Figures that count each time once (the insights, the outdoor day) stand still until the clock has passed them. Rejected: moving them, which counts an hour twice.
- `Feature.after` names the other feature by its name. Rejected: sorting the list by it at the start, an order nobody can read in the code.
- A turn is counted from the correction in the target the thermostat last reported back. Rejected: from the correction wanted at the moment of the turn, which is wrong while a command is on its way; from the last command sent, which the person never saw if it was late or refused.
- After a start, a return or an off, until the first confirmation, the correction wanted now is taken off. Rejected: taking none, which can heat the room by the whole correction; storing what was shown, since the thermostat's report at the start tells it within minutes and no turn counts in the first five.
- The correction goes on after a turn, from what the display carries, so that the display stays. Rejected: zero while the override lasts, as before, with which the display would jump down by the whole correction after a turn up, and the room would miss the new target by it.
- A full target goes on after a turn while the room is colder than the new target. Rejected: ending it with every turn, where a turn up would make the display fall.
- The lowest and the highest target keep their meaning (a FRITZ! thermostat's "off" and "on"). Rejected: counting them from what was shown, since "off" then could not be told from a turn down.
- The finding A5 (the size of the controller) and A9 (small leftovers) are not part of it.

**Acceptance**

1. A feature, a display or a listener that raises leaves the start, every other feature, every room and every other entity as they are; the test runs through each hook.
2. The notice comes after ten minutes, in English and German, once, and goes when what failed works again or is no longer configured.
3. With a clock 8 minutes, 13 hours or 3 days ahead that is set right, a refused thermostat, the hour's commands, a hold, a boost, an override, a window pause, the away delay, a silent phone and a silent sensor take exactly as long as with a clock that is right.
4. Without an error and with a clock that runs true, the commands sent in a played home with every feature are the same as before, to the second.
5. The room's target after a turn is the dial's value less the correction that was shown: after several turns, with a command on its way, with the target clamped at the thermostat's maximum, with a negative correction and after a restart. The display stays where it was turned to, a late report of a command and a step of the correction are no turns, and a home without a correction gets the same commands as before.
