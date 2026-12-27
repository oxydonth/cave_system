# WP116 — The camera cannot report movements

**State:** built on 27 December 2026. One pull request.

**Depends on:** 74, 112, 114

**Reads:** 4.5, 5.6, 5.19, 18.3, 20

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message while somebody is home, one after a restart or a short failure, one sent twice, a "watching" that is not true, and a wall that no longer fits. **Why this level:** It follows WP112's rule, with a memory of its own

**Goal.** Nobody believes the camera watches while its movements cannot arrive, and the wall's camera button is always there.

**Why.** Home Assistant's `ring` integration signs up for movements once, when it is loaded. If that fails, the motion entity stays `unavailable`, no movement is told, and the dashboard still says "watching". Until now the guide asked the household to look at the entity after every restart.

**Decisions** (with what was rejected):

- A camera whose `motion` entity has been `unavailable` for 15 minutes without a break is told while the home is empty and "Camera paused" is off, once, by the rules of C10. It needs no key: every camera has a `motion` entity.
- The memory is a text helper of its own. Rejected: C10's helper, which two automations would then write in the same minute.
- While the camera's `network` tracker is `not_home`, only C10 tells.
- The dashboards say "reports nothing" instead of "watching" at once, without the 15 minutes.
- The system does not reload the integration itself (C6: it only looks).
- The floor plan and the neon look always show the same things: the neon cards get the configuration of the Plan tab and of the wall card apart from their type and `tabs`, and draw every state with the same words; a change to one is made in both. Decided by the owner on 27 December 2026.
- The new state has a picture of its own on the plan, a camera with a "!" with the dashed edge and the word of "not reachable": struck through like that, the two would look the same on a phone, which shows no word.
- The memory of C11 holds a short key per camera (`c` and six hex digits of the SHA-256 of its `id`), not the id: any id that was valid stays valid, and the validator gains no rule. Rejected: the ids, as C10 keeps them, which would forbid `unknown`, `unavailable` and many long ids.
- The wall dashboard and the neon look always show the camera, also while somebody is home. The start view stays as it is. Decided by the owner on 27 December 2026.
- **Not covered:** a closed privacy cover. The integration has no entity for it, so the camera then counts as watching. Rejected: reading the integration's internal data, which no interface promises.
- **Not covered:** a motion entity that is missing (renamed, disabled, mistyped). It says nothing, and the camera counts as watching.

**Acceptance** (rule C11, concept section 20.3)

1. Empty home, not paused, `unavailable` for 15 minutes: one message per recipient in the message language, that does not say that nobody is home and says what to do.
2. Nothing for a shorter time, `unknown`, a missing entity, somebody home, paused, or a camera that is `not_home`.
3. A restart or a reload neither sends it twice nor loses it.
4. The entity is back: the message is taken off without another one.
5. The card, the plan's button and the wall say "reports nothing" while the detection is on and the motion entity is `unavailable`.
6. The wall and the neon look show the camera while somebody is home, and the wall still fits its screens.
7. The floor plan and the neon look show the same: the same configuration apart from type and `tabs`, and every state of one is drawn in the other with the same words and names, unlike every other state there; the same for the wall card and the neon card, compared for the cameras, lamps, machines, people, rooms, the TV and the home mode (not for the weather's chips and "Everything off").
