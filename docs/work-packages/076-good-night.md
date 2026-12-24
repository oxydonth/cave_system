# WP76 — Good night and everything off

**State:** built; planned on 22 December 2026; built and merged on 23 December 2026 (#248).

**Depends on:** 64, 70, 73

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium. **Why this level:** Two generated automations beside the lamps' and one new entity of a contract section; the hint about open windows must not claim more than the system knows

**Waits for:** work package 64 (the lamps, merged), work package 70 (the wall dashboard) and the first step of work package 73 (the language).

**Goal.** Two buttons on the dashboard: "Everything off" switches every lamp off, "Good night" switches the lamps off except those meant to stay on, and shows which windows are open.

**Deliverables**

- **The file:** an optional `good_night` in `cave/lamps.yaml`, `good_night: {}` for every default, with `stays_on`, a list of lamp ids that "Good night" leaves alone (default none; an unknown id is refused by its field). Without `good_night` that button does not exist. "Everything off" exists whenever the file has a lamp.
- **The buttons:** `input_button.cave_everything_off` and `input_button.cave_good_night`, and one generated automation for each beside the other lamps' automations, by the same generator and reload.
- **The open windows as an entity,** new in contract section 5.2: `sensor.cave_open_windows` of `cave_heating`. Its state is the number of rooms with an open window, its attribute `rooms` lists them (`id`, `name`, `source`: `contact`, `detection` or `guess`), and `watched` names the rooms that have any of the three. It covers the rooms, `other_rooms` and `watched_rooms`. Today a guess exists only inside `cave_heating` and in its notification. Section 5.2 says of it:
  - it exists in every home with a room that has one of the three sources, with or without `window_reminder`;
  - a contact counts wherever one is configured, also in a room with `window_reminder: false`; `window_detection` counts only with `detection: true`, the guess only with `guess: true`; with several, the source is named in the order of W13;
  - `watched` lists only rooms whose source has a value at that moment, so a room whose only contact is silent is not in it;
  - it follows the opening, not the message: neither W5 nor a switched-off reminder changes it, and a guess that W16a holds back is shown at once, because "maybe open" is true of every room that shares the air.
- **The dashboard:** both buttons on the start view and on the wall dashboard, and under them, without a tap, one line that names the lamps that are on or cannot be reached (wherever the file has a lamp) and one that names the open windows (only with `good_night`). The wall card may call a closed list of services (work package 70); `input_button.press` is added to it, in its contract text and its test.

**Rules**

- **B10 Off, and only lamps.** The buttons call `turn_off` of the lamps' own domain, for the lamps of the file, and nothing else: no heating, no cooling, no garage door. They never switch anything on. A machine's plug is no lamp (L1): the lamps' validator is given `laundry.yaml` too (`--laundry`, or `--no-laundry`, as the plan's has it) and refuses a lamp that is a machine's `switch`. A laundry file that leaves `switch` out hides the mistake, so the guide warns of it.
- **B11 Only a lamp that is on is switched.** One whose plug is unavailable is left alone; it is not switched off later by surprise, except by rule B3.
- **B12 Only a press acts.** A start, a reload and a restored state of the helper do nothing. The first press of all does.
- **B13 What is on is told as it is.** The line names the lamps that are on, those of `stays_on` marked as such, and those that cannot be reached. It needs no memory of a press, so it is right before one too.
- **B14 The windows are told as known.** A window open by its contact is named as open; one from a thermostat's detection or a guess as "maybe open", because both are often wrong (W4). The line never says "all windows closed": it says "no open window known", and with rooms that nothing watches how many of the rooms are watched.
- **B15 It holds no state.** "Good night" does not change the home mode, the heating's schedule or the dusk rule: a lamp with `dusk` can come on again by B9, at dusk after an early "Good night" or when somebody comes home later in the evening. The guide says so.
- **B16 No message.** Nothing is sent to a phone, because the other person may be asleep.

The remote stays as it is: a mapping of `remote` still names one lamp (B4). Whether a button may do "Good night" is a later decision of the owner.

**Acceptance**

- Each button with lamps on, off and unavailable, with `stays_on`, pressed twice quickly, and while the dusk rule's run is under way: exactly the calls of B10 and B11. A restart, a reload and a restored helper give none; the first press of a new installation works.
- A test fails on any other service in the two automations and on an entity that is not a lamp of the file.
- An open window by contact, by detection and by guess, one held back by W16a, one with the reminder switched off, one by contact without `window_reminder`, a silent contact and none each give the entity and the line of B14, in both languages.
- A home without `lamps.yaml`, and one without `good_night`, have unchanged golden files, the second except for the button "Everything off" and the lamps' line.
- Both dashboards in the real browser at phone and tablet size; `make check` and the pipeline are green.

**The owner's checklist:** both buttons pressed with all lamps on; one plug pulled and seen in the line; a window opened and seen in the line.

**Paths:**
- **Shared, for the validator:** `ops/cave_ops/lamps.py`, `apply`, `update` and `restore` where they call it, and concept section 4.5.
- **Own:** the two automations in the lamps' generator, the entity in `custom_components/cave_heating/`, and their tests.
- **Shared:** `tools/lamps.py`, `tools/render_dashboard.py` with its golden files, the wall card, a package for the helpers, `homeassistant/configuration.yaml`, `sim/demo/`, concept sections 5.2, 6, 18.3 and 18.4, the lamps' guide, `docs/dashboard-and-notifications.md` and this file.

**Open questions for the owner:** none before the build; which lamp stays on at night, if any, is his file.
