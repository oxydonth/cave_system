# WP80 — A lived-in look during a holiday

**State:** built; planned on 22 December 2026 and revised the same day after its review; built and merged on 23 December 2026 (#266).

**Depends on:** 74

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of every way in which a lamp can go on in an empty home or stay on. **Why this level:** A few lines of generated automation, but the first rule that switches something on in an empty home: it must end in every case, never begin in the night, and tell nobody that the home is empty

**Waits for:** work package 74 (branch `wp/74-indoor-camera`). It can be built beside 78 and 81. If step 1 of 79 is merged first, its texts go into the table there.

**Goal.** While a holiday is in effect and nobody is home, chosen lamps go on and off in the evening at times that differ from day to day, and are off at a set time at the latest.

**Background.** An automation throws the dice once a minute among its **conditions**: a run whose conditions fail writes no event, state or logbook line, and the operating system seeds the filter `random` at each start (read at the pinned version).

**Deliverables**

- **The key `lived_in`** per lamp in `cave/lamps.yaml`, with its validation.
- **Two generated automations per such lamp,** after those of `dusk` in the same file: `cave_lamp_lived_in_<lamp id>` (B18) and `cave_lamp_lived_in_end_<lamp id>` (B19).
- **The helper** `input_boolean.cave_lived_in_pause` ("Holiday lamps paused") in the package `cave_lamps.yaml`, without `initial`.
- **The dashboard:** with the holiday's card on "More", only while a lamp has the key, a line per lamp (name, from when, until when) and the helper's tile. Nothing elsewhere.
- **The documents:** concept sections 4.5 ("Generated automations"), 5.11 (one bullet), 18.3 (B17 to B22, and B1 and B9, by which only B9 switches a lamp on), 18.4 and 20.3 (C4 and C5); `cameras.md` and `messages.md` (B21); a section of `docs/lamps.md` (below).

**The key**

| Key of `lived_in` | Meaning |
|---|---|
| `minutes_from_sunset` | A whole number from −60 to 180, default 0: from then on the lamp may go on. |
| `off_at` | Required: a time from `18:00` to `23:59`. Off by then at the latest. |

The time between the two is the lamp's **evening**. The validator refuses, naming the field, any other key, and `lived_in`

- without `presence` and `holiday` in the `heating.yaml` it is applied with;
- for a lamp with `off_when_away: false` or in a room with `follows_away: false`, which B3 leaves alone;
- beside a `dusk` whose `off_at` is from 12:00 on and earlier than that of `lived_in` (a fixed minute every evening).

**Rules**

- **B17 When a lamp may go on.** Only while `sensor.cave_holiday` is `holiday` or `warmup`, `binary_sensor.cave_home_occupied` is `off` and the pause is `off`; any other value switches nothing on. The home mode is not read.
- **B18 The dice.** The first automation has a `time_pattern` trigger every minute, the mode `single` and, as the automation's own and not in its actions, these conditions in this order:
  1. one template for B17 with `states()`, so that a missing entity is no log line each minute;
  2. the evening, as `evening_condition()` builds it for `dusk`;
  3. the lamp is `on` or `off`;
  4. the draw, here for an `off_at` of 22:30:

     ```jinja
     {% set left = 22 * 60 + 30 - (now().hour * 60 + now().minute) %}
     {% if is_state('switch.example_lamp', 'on') %}{{ range(90 if left > 40 else left) | random == 0 }}
     {% else %}{{ left > 40 and range(20) | random == 0 }}{% endif %}
     ```

  The action switches a lamp that is `on` off and one that is `off` on. So a lamp goes on some 20 minutes after its evening begins and goes off for good at a random moment of the last 40.
- **B19 The ends.** The second automation switches off a lamp that is `on`, in the mode `parallel`. Its conditions, too, are the automation's own: an `or` with one branch per trigger id. Holiday and presence are read with `states()`. While one is missing, `unavailable` or `unknown`, the edges that still switch off, once, are `off_at`, the pause, and the start after its wait; the holiday's end needs presence `off`, and the repeat every minute a holiday known to be in effect. The holiday is "over" only as `off` or `planned`.

  | Trigger | The lamp goes off if |
  |---|---|
  | `time` at `off_at` | the holiday is not over; or presence is not `on`; or the lamp's `last_changed` is older than the holiday sensor's (on since before the holiday's last change; changed after the review from the presence sensor's, which also caught a lamp switched on by hand shortly before a phone was recognised on an ordinary evening) |
  | `time_pattern`, every minute | the time is from `off_at` to 06:00, the holiday is `holiday` or `warmup` and presence is not `on` |
  | the holiday from `holiday` or `warmup` to `off` or `planned`, `for` 5 seconds | presence is `off` |
  | the pause from `off` to `on` | the holiday is not over and presence is not `on` |
  | the start of Home Assistant | presence is not `on` and it is not the lamp's evening, whatever the holiday says |

  - The 5 seconds: an arrival in the warm-up also ends the holiday (H5), and the entities are written one after the other.
  - At the start alone the check is in the actions, after a wait (at most 5 minutes) until lamp and presence are each `on` or `off`. There "the lamp is on" and "not its evening" are both judged after the wait, not among the automation's own conditions.
  - **An arrival does nothing to a lamp.** One that is off stays off unless B9 switches it on, which it does not in the phase `holiday`.
- **B20 Never on outside the evening,** whatever happens. A plug that comes back on by "restore last" (B2) is switched off by B3 as before.
- **B21 The camera.** A camera may take the change of light for a movement. It is told all the same, and if a lamp with `lived_in` changed in the 60 seconds before the movement, the message
  - ends with "A lamp was switched shortly before." ("Kurz davor wurde eine Lampe geschaltet.") and nothing else about it;
  - has a tag and a `notification_id` of its own, `cave_camera_motion_<camera id>-lamp` (no camera id has a `-`), so that it never replaces a real movement's;
  - does not begin the quiet time (`quiet_for`).

  This is worked out from the event's time and the lamps' `last_changed` in the first action, before `wait_for_arrival`. The generator gives the cameras' automations the lamps of the applied `lamps.yaml`. A movement during the wait is not told by itself, as today (C4).
- **B22 What stays private.** The package sends no other message and logs nothing itself. The repository, a commit and a pull request hold invented examples only, and nothing about when the look is needed or was tried.

**What the guide says**

- **Which lamps:** an LED lamp of a few watts (more than 25 W at the plug is a wrong choice) that no camera sees. Nothing that heats or moves, no halogen lamp, none near a curtain or bedding or that could be knocked over, none with a mains adapter.
- **Summer:** an evening of 40 minutes stays dark, one of 60 on about a third of the days. A late `off_at` helps.
- While the server or the Wi-Fi is down, a lamp stays as it was.
- The trace of a switch is gone after five minutes, since both automations run every minute.
- In an empty home "Good night" and "Everything off" hold only until the next draw; the pause holds.
- **Limits with somebody home:** a restart after the arrival can leave a lamp on past `off_at`; a reload or a failure of `cave_heating`, a phone that is not recognised or a holiday still in effect can switch one off once at `off_at`, a failure and such a phone also once after a start; during a holiday, one goes off every minute from `off_at` to 06:00 while the only phone at home is not recognised. If the phone's tracker fails during the warm-up for longer than its grace time and the plug drops out the same evening, a lamp can stay on until the tracker is back.

**Not part of it:** an evening away without a holiday, the mornings, shutters, a dimmer's brightness.

**Acceptance**

- In a real Home Assistant, over three simulated evenings of a holiday with chosen draws, the lamp goes on and off exactly where B18 says; restarts in the evening, at 02:00 and at 12:00 never light it outside its evening.
- **The dice:** the generated templates, rendered with a fixed seed over 300 evenings of five hours: never switched on in the last 40 minutes, never on at `off_at`; the first and the last switch each vary by more than 20 minutes from the 10th to the 90th percentile; two lamps with the same key share at most 5 % of the minutes in which one switches. An evening of 40 minutes stays dark.
- Every row of B19's table, met and not met, with the lamp on. In particular:
  - the holiday and presence `unavailable`, and missing: a lamp that is off stays off, one that is on goes off at `off_at`;
  - an arrival in the warm-up, whichever of the two entities changes first: the lamp stays on and goes off at `off_at`; with `dusk` as well there is no flicker;
  - an ordinary evening, somebody home, the lamp switched on by hand: it stays on past `off_at` and through the night. With `cave_heating` failed, or a phone that is not known, it goes off once at `off_at`, and switched on again it stays on; a start by day switches it off at most once;
  - the holiday ended from afar with nobody home: off; with somebody home: no lamp changes;
  - the server off from the evening until 10:00 with the lamp on, the holiday still on or over meanwhile: off after the start, also when the plug and the presence sensor come 2 minutes late;
  - a plug that does not answer at `off_at` and is back at 03:00;
  - a switch-off call that fails while the plug stays `on` and available: the lamp goes off a minute later.
- A real movement, and after its quiet time a lamp and a movement 10 seconds later: two messages side by side, the second with the sentence; a movement after it is told too. A lamp that switches only during the wait adds no sentence. A home without cameras gets the same lamps' file.
- A quiet minute writes no state, event or logbook line (counted through the recorder's listener); an evening writes at most 40 state rows for the lamp's switch and its two automations together.
- A file without the key gives, byte for byte, the automations and the dashboard of before. Each refusal of the validator names its field.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the power of each lamp with the key; a holiday set on the dashboard for one evening out (the heating follows it too), then the lamps' history and what the camera reported.

**Paths:**
- **Shared:** `tools/lamps.py`, `cameras.py` beside it, `tools/render_dashboard.py` with the golden files (also 79 and 81; whichever merges second makes them anew), the package `cave_lamps.yaml`, `ops/cave_ops/lamps.py`, the example of `lamps.yaml`, their tests, the documents above, `docs/dashboard-and-notifications.md` and this file.

**Decided by the owner on 22 December 2026:** an arrival does nothing to a lamp; it stays on until its `off_at`. No question is open.
