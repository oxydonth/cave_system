# WP69 — Rooms that share their air

**State:** built (#224).

**Depends on:** 67

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium. **Why this level:** A rule on the window guess about which opening is told when, with a hold that must end in every way an opening can end, and two keys of a contract file checked against the rooms of the file

**Goal.** Two rooms joined by an open passage share their air. When a window is opened in one, the window guess of work package 56 rightly notifies for it; some minutes later the same dry air reaches the other room and the guess notifies for that one too, though its window is shut. This is concept section 5.10, rule W16a.

**Background.** The follow-up can come while the first room's guess is on, or several minutes after it ended. Leaving the second room out of the guess is no solution: it has a window of its own that may be forgotten open.

**Waits for:** work package 67, which is merged.

**Deliverables**

- **The rule W16a** in `custom_components/cave_heating/window_guess.py`: a room of a group whose opening begins while another room of its group has a notified opening, or less than `guess_shared_hold` after such an opening ended (closed or dropped), tracks it as always but does not notify; it is notified when nothing holds it any more and it is still open, with the fall to the lowest median since the opening began, the minutes and the outdoor temperature as they are then; it sends nothing if it closes first. W5 is judged for a waiting opening only at that moment. Only a notified opening holds. The notification of a room in a group names the group's other rooms. W5, the switch, the stale sensor and the reload each have a defined effect on the hold, written in W16a.
- **The configuration**: the keys `guess_shared` (a list of groups of at least two room ids of `rooms` or `watched_rooms`, none by default) and `guess_shared_hold` (`"00:20:00"`, 1 minute to 2 hours, only with `guess_shared`) in the `window_reminder:` block, only with `guess: true`, validated against the rooms of the file, each error naming its field.
- **The documents**: the keys in `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`; in the concept, rule W16a in section 5.10, the keys in sections 4.1 and 5.1 (contracts) and the list of what the guess cannot know.

**Acceptance**

- A follow-up during the first opening, and one after its end within the hold, are not notified; one that closes within the hold sends nothing, ever; one still open after the hold is notified then; the other direction, two openings in one evaluation (the first in the file's order is notified), an opening held back by W5 or the spacing (it holds nobody), a waiting opening that W5 holds back only at its release (never sent) and one that W5 held back for a while earlier (sent), a break of a waiting room, a dropped opening, a reload that changes the groups, and a room in no group with its text byte for byte as before. Each with a test that fails when the rule is broken.
- The validator accepts each new key at both bounds and refuses a short group, an unknown id, an id twice or in two groups, a value outside the bounds and a key without `guess: true` or without `guess_shared`, naming the field.
- A home without `guess_shared` behaves and reads as before.
- No real room name, reading, date, time of day or floor plan of the owner's home is added to the repository, a commit or the pull request.
- The pipeline is green; the server rehearsal and the ARM64 run do not run.

**Paths:**
- **Own:** `tests/cave_heating/test_window_guess_shared.py`.
- **Shared:**
  - `custom_components/cave_heating/window_guess.py`, `window_reminder.py`, `schema.py` and `runtime.py` (the names of the rooms given to the guess), with their tests `tests/cave_heating/test_window_guess_schema.py`, `test_window_guess_ha.py` and `test_window_reminder_schema.py`;
  - `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 4.1, 5.1 and 5.10), and this file.
