# WP107 — Back from a holiday into the usual temperatures

**State:** built on 26 December 2026. One pull request. Not yet seen on real thermostats.

**Depends on:** 13, 38, 42, 106

**Reads:** 5.1, 5.2, 5.3, 5.4, 5.5, 5.9, 5.11, 5.12, 5.13, 5.16, 5.19, 6, 15.7, 18.3

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a way the warm-up never begins, begins days early, or falls back to the holiday temperature after it has begun, and for a way a room is heated above what its owner set. **Why this level:** It decides when an empty home is heated

**Goal.** A holiday ends in rooms that are as they usually are: each at its own comfort temperature, and in time also when they have cooled far. Until now the warm-up took every room to one temperature, whatever the room's own is, and began at a fixed time, however cold the rooms were.

**Decided by the owner on 26 December 2026:** the return uses the rooms' normal temperatures instead of one for all, and heating begins earlier if required. This replaces the 26 °C the owner asked for with work package 42.

**Decisions** (with what was rejected):

- In the warm-up a room's target is its comfort temperature, whatever its schedule says at that hour, with the preset `comfort` and the reason `warmup`. Rejected: following the schedule, which would leave the rooms at eco for a return in the late evening.
- `number.cave_holiday_warmup_temperature` goes, also from an installed home's registry, its state file and the dashboards. Rejected: keeping it as a second way, a setting that nobody would know the winner of.
- `number.cave_holiday_warmup_lead` stays, and is now the latest beginning. The warm-up begins earlier when a room needs longer by what the pre-heat has learnt of it (P7): its rate times the kelvin still missing, with the dead time and the margin of P2, and the no-heat time that lies in between. A room without a ready model, with a doubtful one, without a known temperature, switched off, or with `follows_away: false` asks for nothing earlier. Rejected: a guess for a room that has learnt nothing.
- Never more than 12 hours before the end by this reckoning; a longer lead set by hand stays as set. Rejected: no bound, with which one wrong model heats an empty home for days.
- The whole home begins together, at the earliest any room needs. Rejected: a beginning per room, because the holiday's phase, its notification and "someone is home" (H5, H7) have one beginning.
- Once begun, it stays begun for that end, also when the rooms get warmer and across a restart. An end moved by hand is reckoned anew.

**Acceptance**

- In the simulated home each room is at its own comfort temperature in the warm-up, and none is sent more than that (the sensor correction of section 5.13 aside).
- With a learnt model and cold rooms the warm-up begins earlier than the lead and the rooms are at comfort by the end; with warm rooms, or without `preheat`, it begins exactly at the lead.
- It never goes back to the holiday temperature after it has begun: with rising temperatures, a room sensor that drops out, a model that becomes doubtful, a restart and a jump of the clock. Moving the end begins the reckoning anew.
- A state file of the release before is read, and the removed number leaves no entity behind.
- A home without `holiday` does exactly what it did.

**Paths:** `custom_components/cave_heating/` (`holiday.py`, `logic.py`, `runtime.py`, `room_features.py`, `preheat.py`, `number.py`, `texts.py`, `diagnostics.py`, `icons.json`, `translations/`, `README.md`), `tools/render_dashboard.py`, `tools/dashboard_texts.py` and the rendered dashboards, their tests; shared: `docs/concept.md`, `docs/hardware-acceptance.md`, this file.
