# WP23 — The garage door's guide and checklist

**State:** built (#72).

**Depends on:** 22

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** The reader has the opener open and a wire in the hand: every statement needs its source. Built in December 2026

**Goal.** The owner gets from the parts on the table to a door that opens on arrival, in an order in which no step can move the door by surprise, and has checked on the real door what the tests could only simulate.

**Background.** The hardware statements in concept section 13.1 are the owner's research and unconfirmed. This work package is where each is read at its source. Its reader will have the opener's cover off and a wire in the hand, so what it says has to be right or marked as not known.

**Deliverables**

- **The guide**, a document of its own in `docs/` for the garage door, in the order the owner works:
  1. What to buy, and how to tell whether the door has a light barrier, with what follows from the answer (G9).
  2. Check the Wi-Fi in the garage.
  3. Set the Shelly up on the table, before it touches the opener: Wi-Fi, firmware, cloud off, the password, and every setting of G7, each with where it is in the Shelly's own pages and why it matters; then try on the table that the relay does not follow the input and stays off when power returns.
  4. Pull the opener's plug and wire it: which terminals, which polarity, what the output can deliver against what the Shelly draws, each with its source in Hörmann's manual for the series and Shelly's documentation, or marked as not confirmed.
  5. Mount the contact so that it fails to the safe side, with what a steel door means for a reed contact.
  6. Add the device in Home Assistant; describe the door and apply.
  7. Do the checklist.
  8. Set up the phone for the arrival rule: each documented arrival entity (the FRITZ!Box's tracker needs FRITZ!Box Tools, which first-run setup may have left out), the helper the phone app's Wi-Fi connection needs, the sensor for the car connection, the phone that counts as at home for a command, and what each depends on.
  9. Only then switch arrival opening on.
- What Hörmann's documentation says about operating the door without sight of it, quoted with its source, next to G3 and G9. What the applicable standard requires is named only as far as a source that was read supports it.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real door: the Shelly's settings tried on the table; the voltage at the opener's terminal with the Shelly connected; the device's real answers recorded for the simulator; power cut and return with the door closed; the contact's two states and a pulled wire; the time Home Assistant needs to see a change; each rule once on the real door, among them a locked door and the opener's force limit against an obstacle as its manual describes the test; whether the phone reports the car connection in time when it joins the Wi-Fi, on a round trip and on a walk home without the car; where the phone joins the Wi-Fi compared with where the door comes into view; a drive past the house and a short stop in front of it; whether the FRITZ!Box shows a phone that is connected through the VPN as at home; and the arrival rule tried with arrival opening on while someone stands at the door.
- `README.md`, `docs/install.md` (that the garage door is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about the door), `docs/operations.md` (that an update, a rollback and a restore send no impulse and leave arrival opening off after a restore, and that the backup contains the door's configuration).

**Acceptance**

- Every statement about the opener and the Shelly in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The order of the guide is shown to be safe: for each step, the pull request says what could move the door at that point and why it does not.

**Paths:** the new guide for the garage door in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 22's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.
