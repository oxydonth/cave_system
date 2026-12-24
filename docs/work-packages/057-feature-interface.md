# WP57 — One interface for the heating's features

**State:** built (#228, #261).

**Depends on:** 52; it touches 56, 67 and 69

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

**Goal.** A feature of `cave_heating` is added in one module and one line of a list, and an error in one feature cannot stop the timer, the stored state or the start of the integration. This is the owner's decision on finding F1.1 of the architecture review, with F3.1 and F5.2.

**Background.** `custom_components/cave_heating/runtime.py` has 3,959 lines in one class. Each feature added since work package 10 (summer mode, insights, pre-heat, window reminder and guess, holiday, mould guard, sensor correction) has its own configure method, its own restore call, its own branch in the next timer, its own entry in the stored state and its own hooks in the evaluation: the three newest each changed the controller at 18 to 25 places. The guard of finding F5.2 and the rule of finding F3.1 exist since issue #166 (`_guarded`, `_part`, `_restored` and `stored.py`; concept section 11), but each call site names them again by hand, so a feature that is wired in without them still takes the timer or the stored state with it. This package puts the wiring in one place; it changes no rule of concept section 5.

**Waits for:** nothing: the owner decided on findings F1.1, F3.1 and F5.2, and the packages it touches (56, 67, 69) are merged.

**Deliverables**

- **The interface** in the new `custom_components/cave_heating/features.py`: the abstract class `Feature` that a feature implements, with its name (as the log and the diagnostics name it) and the key of its part of the state file, and these hooks, each with an empty default: `configure(config, now)` (from the applied file, on start and on reload), `restore` (from the stored part, once, when the feature first exists), `next_moments(now)`, `store()` (the part for the state file), `started(now)` (Home Assistant has finished starting), `before_rooms(now, away)` and `after_rooms(now, away)` (the hooks of an evaluation, around the rooms' decisions), and `step_failed(now)` and `step_ok(now)` (a feature that must not fire again at once after a failure). A base for the features that hold a stored part until a valid file says whether they are wanted: `wanted`, `create`, `restore_into`, `reconfigure` and `drop` for the five that need exactly that.
- **One list and one guarded helper** in `runtime.py`: `HeatingRuntime._features`, and one method through which every hook of every feature is called. It catches the error, logs it once until the hook works again, shows it under `failing` in the diagnostics (as `_guarded` does) and goes on with that hook's first-start value: for the next moments a retry after five minutes, the part as last written or as the file held it, the feature as it was. The timer, the stored state and the other features are untouched. A stored part that cannot be read is handled by the rule of concept section 11 and `stored.py` as before (kept as a copy, logged, reported once by the repair notice, replaced by the first-start value of that part): the interface calls `restore` through that rule and does not change it.
- **The features moved**, one at a time, each with its tests unchanged and green before the next: the mould guard, the window reminder, the window guess, the holiday mode, and the insights. Their configure, restore, next-moment, stored-part and evaluation code leaves `runtime.py` for `features.py` (or a module of its own); the attributes the entities read (`runtime.mould`, `runtime.holiday`, ...) stay. The pre-heat, the summer mode with the outdoor temperature, the sensor correction and the presence were left as the follow-up: each needed the interface to grow, not just one more class.
- **The follow-up** moved those four, a commit each: the presence and the summer mode with the outdoor temperature to `home_features.py`, with `read_home` (first in an evaluation, before the home's away is worked out) and `store_home` (keys of the state file's `home`); the pre-heat and the sensor correction to `room_features.py`, with the hooks of one room, `room_configured`, `room_preheat`, `room_decided`, `room_target_offset`, `room_hand_settled`, `room_moments` and `room_store`, each guarded for each room on its own. The four parts' own catches in their hooks went, so that their errors reach the guard: logged once and shown under `failing`, with the same fallbacks.
- **The documents**: `custom_components/cave_heating/README.md` ("Adding a feature": the module, the line in the list, the tests it needs), and the sentence of concept section 11 on the heating's features, which now names every hook. The rule for a stored part that cannot be read stays as work for issue #166 wrote it. No other rule of the concept changes.

**What stays.** Every rule of concept section 5; every key of the state file and every entity ID; the order in which the features are configured, stepped and asked for their moments; the diagnostics, apart from the added names under `failing`; the timer's behaviour. The log line for an error of a feature's evaluation changes from one per evaluation to one until the feature works again.

**Acceptance**

- The existing tests of the moved features pass unchanged, each feature's migration a commit of its own.
- A feature that raises in each hook (`configure`, `restore`, `next_moments`, `store`, `started`, `before_rooms`, `after_rooms`) does not stop the other features, the timer, the stored state or the start of the integration, and is reported once (logged once, shown under `failing`, and gone from it when the hook works again). Each guarantee has a test that fails when the guard for it is removed.
- A feature added in a test as one module and one line of the list takes part in the configure, the timer, the stored state and the evaluation with no other change of `runtime.py`.
- A stored part that cannot be read still starts the integration with that feature's first-start value, and the other parts are restored.
- `make check` is green. The pipeline is green; the server rehearsal and the ARM64 run do not start, since `custom_components/` is not a trigger of either.
- A breakage table in the pull request: each guard broken on purpose, and the test that fails.

**Paths:**
- **Own:** `custom_components/cave_heating/features.py`, `tests/cave_heating/test_features.py`.
- **Shared:**
  - `custom_components/cave_heating/runtime.py`, `home_features.py`, `room_features.py`, `values.py` and `const.py`, with the modules of the moved features and their tests (`mould.py`, `window_reminder.py`, `window_guess.py`, `holiday.py`, `insights.py`);
  - `custom_components/cave_heating/README.md`;
  - `docs/concept.md` (section 11, one sentence), and this file.
