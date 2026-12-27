# WP112 — The camera is not reachable

**State:** built on 27 December 2026. One pull request. Not yet tried with a real camera.

**Depends on:** 74

**Reads:** 4.5, 5.6, 5.19, 18.3, 20

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message while somebody is home, one sent for a router restart or a short Wi-Fi drop, one sent twice, and any change in a home without the key. **Why this level:** One optional key and one automation on top of rules that exist, with a little memory across restarts

**Goal.** A camera without power or Wi-Fi is told while nobody is home, so that nobody believes it watches.

**Why.** Home Assistant's `ring` integration (2026.12.2) does not say whether a camera is online: an unplugged camera's entities keep their last state. The router's integration does, locally, with a `device_tracker` per network device.

**Decisions** (with what was rejected):

- An optional key `network` per camera, the camera's `device_tracker`. Rejected: guessing the tracker from a name or a MAC address.
- A look once a minute that reads `last_changed`. Rejected: a trigger with `for`, which a restart or a reload loses and which does not fire for a camera unplugged before everybody left.
- What was told is kept in one text helper, `input_text.cave_camera_told`, in the camera package. Rejected: the automation's `last_triggered`, which cannot say whether the camera was back since; a wait in a running automation, which a restart ends, so that a nightly update would ring again.
- Told again after the camera was back, and after somebody was home: the household thinks it watches again. Rejected: once per camera outage only.
- The dashboard and the wall say "not reachable" from the tracker at once, without the 15 minutes.

**Acceptance** (rule C10, concept section 20.3)

1. Without the key, the generated automations and dashboards are the same as before, but for one new row on the page Extras in a home that has `cameras.yaml`: "Camera not reachable · Not set up". A home without the file does not list it (FE8).
2. Empty home, not paused, `not_home` for 15 minutes: one message per recipient in the message language, that does not say that nobody is home.
3. Nothing for a drop shorter than that, `unknown`, `unavailable`, a missing tracker, a router restart, somebody home or paused.
4. A restart or a reload neither sends it twice nor loses it.
5. Back: the message is taken off without another one.
