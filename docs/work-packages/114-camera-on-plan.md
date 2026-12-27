# WP114 — A camera on the floor plan

**State:** built on 27 December 2026. One pull request. Not yet tried with a real camera.

**Depends on:** 70, 74, 86, 104, 112

**Reads:** 4.5, 6, 10, 20

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a tap that switches something, a picture asked for before a tap, a state that differs from the camera's card, and any change in a home without the key. **Why this level:** One optional key, but it touches the validator, `apply`, the generator, two cards and what a home shows of its camera

**Goal.** A camera of `cave/cameras.yaml` stands on the floor plan where it is, says whether it watches, and opens its live picture with a tap.

**Decisions** (with what was rejected):

- An optional key `cameras` per floor of `plan.yaml`, `id` and `at` as a lamp's, in version 2 of the file. Rejected: the camera's `room` as its place, which is not a point and which a camera may lack.
- One table of the states in the generator, from which the camera's card and the plan's button both get their conditions and words. Rejected: a second set of rules in the plan card's JavaScript. The wall card keeps its own rule of work package 74; a test compares all three in every combination of states.
- "Watching" has an eye and "not reachable" a struck-through camera, a dashed edge and its words. Rejected: a colour alone.
- Every press (a tap, a held one, the keyboard) opens the live view, nothing else. Rejected: switching the detection or the pause, as a lamp is switched: C1 to C3 decide that.
- Without `live` no button, as the camera's card has no tap then. Rejected: the dialog of the detection switch, in which the detection can be switched.
- The Plan tab and `/cave-plan` always show the camera, as "More" does; the neon look's plan only while nobody is home or the detection is on, as the wall does. Rejected: the camera always on a screen that hangs on a wall. Changed by WP116: the wall and the neon look now always show the camera.

**Acceptance** (concept sections 6 and 20.4)

1. Without the key every generated file is as before (the golden files), but for a line break inside a comment in the source of the cameras' sentence, which nobody sees.
2. The validators refuse a camera that `cameras.yaml` does not have, one named twice, and the key without a `cameras.yaml`; `apply` that removes the file or a camera the plan names changes nothing and says why.
3. The button says "watching", "not watching", "paused" or "not reachable" exactly as the camera's card and the wall do, in both languages, also in its accessible name.
4. A tap, a held press, Enter and the space bar open the live view and call no service; before that the page asks for no picture.
5. A camera whose entity is missing reads as "not reachable", and the rest of the plan is drawn.

**Paths:** `tools/plan.py`, `tools/render_dashboard.py`, `ops/cave_ops/plan.py`, `ops/cave_ops/integrations.py`, `homeassistant/www/cave-plan-card.js`, `homeassistant/www/cave-neon-plan-card.js`, `homeassistant/configuration.yaml` (the cards' hashes), `homeassistant/plan.example.yaml`, `docs/`, `tests/`.
