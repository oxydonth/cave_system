# WP115 — The Ring camera played in the tests

**State:** built on 27 December 2026. Not yet compared with a real camera.

**Depends on:** 74, 112

**Reads:** 4.5, 20

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a test that passes although the integration or an automation is broken, for a request that could leave the test machine, and for something played that Ring does otherwise. **Why this level:** An undocumented cloud and an encrypted push protocol played from the client library: fidelity decides what the tests are worth

**Goal.** An update of Home Assistant that breaks the camera is seen in the pipeline and not in the home.

**Why.** The camera's own rules were tested with made-up entities only. No test loaded Home Assistant's `ring` integration, whose library moved from 0.9.14 to 0.11.1 with one update.

**Decisions** (with what was rejected):

- The real integration and the real library, against a server on the test machine that answers under Ring's names. Rejected: replacing the library's classes, as Home Assistant's own tests do, which would not notice a change of the library.
- The push service is played below the receiver: its login, frames, encryption and reconnection are the installed code, and only the registration at Google and the opening of the connection are replaced. Rejected: calling the listener's callback, which would leave out the decryption and the parsing, where the library changed most.
- Every look-up or connection beyond the test machine, and every program that is started but the `/bin/false` of C9, fails the test, also when the integration swallows the error (`tests/ring/conftest.py`, `test_ring_guards.py`).
- `ring-doorbell` and `ha-ffmpeg` are pinned as the other client libraries. What they need themselves follows Home Assistant's own list of constraints, compared by `test_ring_libraries.py`. Rejected: leaving that to the resolver, which had `async-timeout` 5.0.1 where Home Assistant's image has 4.0.3.
- What the owner has to check stands in the guide; the integration's limits are held by tests, not worked around. Whether the system should tell a motion entity that stays `unavailable`, as it tells a camera off the network (C10), is the owner's decision.

**Acceptance**

1. The entity ids of the guide are those the integration makes, with the domains and features that `cameras.yaml` needs.
2. A push becomes one message per recipient while nobody is home, and none while somebody is, while paused or in the quiet time; other pushes make none.
3. The detection switch sends exactly one setting to Ring; refusals, silence and an expired login lead to the repeats and the message of C3.
4. The live picture opens and closes through Home Assistant's own command, a refusal is an error in the browser, and nothing is asked of Ring for it before.
5. No program runs but the `/bin/false` of C9.
6. After an outage movements are told again; after a failed start of the push receiver they are once the integration is loaded anew, as the guide says.
