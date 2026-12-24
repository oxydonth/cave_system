# WP67 — The guess tells a door from a window

**State:** built (#215).

**Depends on:** 56

**Implementer:** Sonnet 5.5, medium (the owner asked for cheaper agents). **Reviewer:** Opus 5.5, medium. **Why this level:** A new rule on the window guess and three keys of a contract file; it must not delay an airing that had no rise before it, must keep memory bounded, and must start without history after a restart. Built in December 2026

**Goal.** The window guess of work package 56 does not report an open window when the moisture of a shower, or of a kitchen hood whose exhaust ends in the room, only leaves through a door. This is concept section 5.10, rule W14b.

**Background.** The guess notifies when a room's dew point falls `guess_fall` (1.1 K) below its highest value within `guess_within`. After a shower the dew point rises; when the door to the rest of the flat is then opened, the moisture spreads and the dew point falls back to about the room's level before the rise, which is more than 1.1 K below the peak, and the guess reports an open window that is shut. An open window instead takes the dew point below the level before the rise. An offline analysis of labelled airings in the owner's home, which the owner approved for building, found values that kept 16 of 17 true airings, suppressed the door case, and delayed windows opened soon after a shower; airings without a preceding rise were delayed by minutes at most, but "a rise" is any drift of the dew point of more than about 0.8 K within `guess_baseline`, so a window simply left open after such a drift is also guessed later (in the recordings of work package 56 by about a quarter of an hour to half an hour). No reading of the owner's home is in the repository beyond the recordings of work package 56.

**Waits for:** work package 56, which is merged.

**Deliverables**

- **The rule W14b** in `custom_components/cave_heating/window_guess.py`: on top of W14a, an opening begins only if the median is at least `guess_below` (0.3 K) below the lowest median within `guess_baseline` (2 hours) before the moment of the highest value, or has fallen at least `guess_deep` (2.5 K) from the highest value. The lowest medians are kept per minute, for `guess_within` plus `guess_baseline` at most, and begin anew where the reference does; a restart starts without them and behaves as before.
- **The configuration**: the keys `guess_baseline` (`"02:00:00"`, 10 minutes to 4 hours), `guess_below` (0.3 K, 0.1 to 3.0) and `guess_deep` (2.5 K, 1.0 to 10.0) in the `window_reminder:` block, each only with `guess: true`, validated as the guess's other keys, with their defaults in `WindowReminderConfig`.
- **The documents**: the keys in `custom_components/cave_heating/README.md` and the guide `docs/dashboard-and-notifications.md`; in the concept, rule W14b in section 5.10 and the keys in sections 4.1 and 5.1 (contracts) and in the list of what the guess cannot know.

**Acceptance**

- A door after a shower (the dew point falls back to the level before the rise) begins no guess; a window after a shower (it falls below that level) does, later than before the rule; a fall of `guess_deep` or more does whatever the level before; an airing without a preceding rise begins at the moment it did before; a restart without history behaves as before; the history is bounded. Each with a test that fails when the rule is broken.
- The validator accepts each new key at both bounds and refuses a value outside them and a key without `guess: true`, naming the field.
- The tests of the recorded airings are changed only where W14b moves a guess, and say so.
- No real reading, date, time of day or duration of an event of the owner's home is added to the repository, a commit or the pull request.
- The pipeline is green; the server rehearsal, which `custom_components/` is not a trigger for, does not run, and the ARM64 run does not either.

**Paths:**
- **Own:** `tests/cave_heating/test_window_guess_door.py`.
- **Shared:**
  - `custom_components/cave_heating/window_guess.py`, `window_reminder.py` and `schema.py`, with their tests `tests/cave_heating/test_window_guess.py`, `test_window_guess_recordings.py`, `test_window_guess_schema.py` and `test_window_reminder_schema.py`;
  - `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 4.1, 5.1 and 5.10), and this file.
