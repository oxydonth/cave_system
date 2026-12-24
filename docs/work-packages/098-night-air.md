# WP98 — Night air instead of cooling

**State:** built (#297). One small pull request.

**Depends on:** 25, 87

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the evening on which opening the windows is the worse advice. **Why this level:** One more sentence, but wrong advice costs cooled air or lets muggy air in: it must be silent when a reading or the reason for the rest is unclear

**Waits for:** work packages 87 (the evening hint) and 25 (`cave_cooling`). Both are merged.

**Goal.** While a unit cools and it is cooler outside, the owner is told to switch it off and open the windows instead, which saves electricity. It answers open question 4 of work package 87.

**Rules:** E17 of concept section 5.15, with the changes it makes to E6 and E15. The reason to speak is the cooling: a cooled room counts from 22 °C (E4's limit), not from `room_from`, since a unit holds its room below that. No new key and no new entity: it belongs to `summer_hints` and has an effect only in a home that cools. `switch.cave_summer_hints` turns it off with the other hints.

**Not part of it:** switching anything, a button, an opt-in, a key for the humidity limit. 

**Acceptance**

- The message in both languages, the switching off before the windows; the cooled room's 22 °C, `cooler_by` under it and the dew point, each just below, at and above; without a humidity it says so.
- Without a cooling unit, and in a home without the block, everything is as before and the golden files are unchanged.
- One message a day across a unit that pauses, stops and starts again, and across a restart.

**Paths:**
- **Shared:** in `custom_components/cave_heating/` `summer_hints.py`, `builtin_features.py`, `texts.py` and the README, with their tests; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.
