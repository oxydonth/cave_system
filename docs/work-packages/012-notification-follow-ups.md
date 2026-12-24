# WP12 — Notification and dashboard follow-ups

**State:** built (#32).

**Depends on:** 5, 9

**Implementer:** Sonnet 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Templates, the generator and their tests

**Goal.** Notifications and the dashboard have no known rough edges (issue #16, and the dashboard item of issue #24).

**Deliverables**

- A high-humidity notification no longer stands for ever once the room's reading is gone: it ends when the room has had no reading for an hour, and does not come back after a restart for a room that has no humidity sensor any more. `docs/dashboard-and-notifications.md` ("What notifies, and when") names that hour.
- The package tests allow a logged error only in the tests that provoke it, and only with the expected text.
- The intermittent failures of the package tests are not part of this package: they kept `main` red, so they are fixed ahead of it in a pull request of their own. The cause, reproduced in the review of this plan, is the tests' frozen clock: Home Assistant runs a time-pattern timer up to half a second after the minute, the test library fires only timers due within half a second of the frozen time, and a clock frozen in the last half-second before a minute boundary can therefore miss every other evaluation. If a package test still fails now and then when this package starts, that comes first; say what it raced with.
- `docs/dashboard-and-notifications.md` says that a first install pushes nothing to the phone for conditions that already exist.
- On the generated dashboard the row of a window contact reads as a window. Today it shows the name Home Assistant derives from the device class, "Wohnzimmer Fenster Door" for a window. The generator knows a contact only by its entity ID, so choose how the label is made (for example the device's name through what the frontend offers, or the room's name with "window" and a number when a room has several), say why, and say what a contact on a balcony door shows. Check every other generated row for the same kind of label.

**Acceptance**

- Each change has a test that fails without it.
- The screenshots of the browser check show the contact rows with the chosen label and no error card.

**Paths:** `homeassistant/packages/`, `tools/render_dashboard.py`, `tests/packages/`, `tests/tools/`, `docs/dashboard-and-notifications.md`. Something outside these paths that shows a defect found here is reported in the pull request and in an issue, not changed.
