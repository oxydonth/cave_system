# WP26 — The cooling guide and checklist

**State:** built (#86).

**Depends on:** 25

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Every statement needs its source, as for work package 23, and the one cloud login has fallbacks that are easy to get wrong. Built in December 2026

**Goal.** The owner adds the PortaSplit to the system, knows what the system does with it and what it leaves to the unit and the person, and has checked on the real unit what the tests could only simulate.

**Background.** The statements about the unit in concept section 14 come from its manual, from Home Assistant's and the community integrations' source and issues, and from two owners' guides. This package reads each at its source again, and the checklist turns the open points of concept section 14.2 into answers.

**Deliverables**

- **The guide**, a document of its own in `docs/` for cooling, in the order the owner works:
  1. In the FRITZ!Box: a fixed address for the unit; whether its internet access stays as it is, and what blocking it costs (concept section 14.6).
  2. In the MSmartHome app: the unit's own timers and schedules off, and why (two schedulers).
  3. Add the unit in Home Assistant: the Midea integration, search or manual entry, the one cloud login and which account to use (through "search", because manual entry with an empty token tries only the preset account), what Home Assistant stores and where, that every `cave backup` contains the token and key and that a backup is the way back if Midea stops issuing them, and what to do if the setup does not find a token, as the flow behaves at the pinned version (concept section 14.6, question 1).
  4. Describe the cooled room and apply: which temperature to name (the unit's own, the FRITZ! thermostat's sensor, later a room sensor), the heating room, the schedules for cooling and for quiet hours, presence through the heating's `presence`, and what each rule of concept section 14.3 means at home.
  5. Living with it: what a change at the remote does and how long it holds, the resume button, why a room does not cool while the heating is on or one of its thermostats is not confirmed off (flat batteries, the FRITZ!Box's summer mode), what the notifications mean, a full water tank, and the window that stays ajar, including the heating's window pause if a contact sits on that window in winter.
  6. Do the checklist.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real unit: the entities Home Assistant creates, compared with those work package 24 recorded; the modes, range and step the climate entity reports, and whether a half degree is kept, which decides `unit_step` (concept section 14.3, C4); the real unit's messages recorded for the simulator; how long a change at the remote, the panel and the app takes to reach Home Assistant; what the unit does when power returns; what it reports with a full tank (if the owner meets one) and during the protection delay; the Wi-Fi lost and back, and, if the owner blocks its internet access, its behaviour over a day; quiet hours, the fan and the outdoor unit's silent switch, heard at night; the unit's own reading against the FRITZ! thermostat's and, if there is one, a room sensor's, over a hot afternoon; and every rule once on the real unit, C1 with the heating's home mode switched to `auto` among them.
- If the real unit fails with Home Assistant's own integration in a way that the next Home Assistant upgrade does not fix, the checklist says so, and the owner is asked whether to plan the fallback of concept section 14.1 as a work package of its own.
- `README.md`, `docs/install.md` (that cooling is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about cooling), `docs/operations.md` (that backups contain the unit's token and key, that an update, a rollback and a restore send the unit nothing it already matches, and that a restore onto a new server keeps the unit working without the cloud).

**Acceptance**

- Every statement about the unit, the integration and the cloud in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The guide's description of the setup is shown against Home Assistant's config flow at the pinned version: each field and choice it names exists there.

**Paths:** the new guide for cooling in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 25's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.
