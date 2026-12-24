# WP66 — The lamps at dusk

**State:** built (#205).

**Depends on:** 64

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** One more generated automation per lamp and a key of a contract file, but the first rule that switches a lamp on: it must act on its three edges only, never at a start or reload, hold a hand change, wrap past midnight, and change nothing in a home without the key. Built in December 2026

**Goal.** A lamp the file asks for goes on at dusk while someone is home, also when someone comes home later in the evening, and off at a set time. A hand change in between holds. This is concept section 18.3, rule B9.

**Background.** The owner decided on 20 December 2026 that a lamp can be switched on at dusk while someone is home, and off at a set time. This package makes it part of the system, generated from `cave/lamps.yaml` beside rule B3's automations (work package 64), so that it is reviewed, tested and kept with the file. Home Assistant's own `sun` and `time` triggers and conditions at the pinned 2026.12.2 cover it; nothing new is installed. Concept section 18.5 had "a lamp switched by the sun" as a later option.

**Waits for:** work package 64 (the lamps' file, the generated automations and their reload by `apply` and the update), which is merged. Work package 65's automations share the file and come before this package's.

**Deliverables**

- **The configuration**: the optional key `dusk` of a lamp in `cave/lamps.yaml` (concept section 18.4), with `minutes_from_sunset` (whole minutes, −180 to 180, default 0) and `off_at` (`HH:MM`, required; before 12:00 it is after midnight). The validator refuses, each named by its field (`dusk.<key>`): a `dusk` that is no mapping, an unknown key of it, an offset that is no whole number or out of range, a missing `off_at`, and an `off_at` that is no time `HH:MM`.
- **The behaviour**: one generated automation per lamp with `dusk`, in work package 64's file after the remote's, with the stable id `cave_lamp_dusk_<lamp id>` and the mode `queued`. Its triggers: Home Assistant's `sun` trigger at sunset with the offset, the occupancy sensor from `off` to `on` (only with `presence`), and the `time` trigger at `off_at`. The lamp goes on at the first two while someone is home (occupancy `on`, home mode `auto` or `off`, no holiday in effect), in the evening, and while it is `off`; it goes off at the third while it is `on`. `apply` and the update reload it as they reload B3's.
- **The device matrix**: rows for B9 through Home Assistant, with its own `sun` integration and a clock moved across sunset, on the simulated plugs.
- **The guide**, a part of `docs/lamps.md`: the key with invented values as the example, the home location Home Assistant needs for sunset, what B9 does and does not do, the clock changes, and off times that surprise.
- **The owner's checklist**, a point of `docs/hardware-acceptance.md`: the home location set, and the lamp on at dusk while someone is home and off at the set time.
- **The concept**: rule B9 in section 18.3, with B1, B3 and B8 saying how it fits; the key and the automation in section 18.4 and "Generated automations" in section 4.5, which are contracts; the decision in section 18.5.

**Acceptance**

- **Through Home Assistant with the real `cave_heating`, its presence stand-in and Home Assistant's own sun, in fake time across sunset,** loading the automation the generator really writes:
  - At dusk, while someone is home, a lamp that is off goes on once.
  - At dusk it does not go on while the home is away by presence, while the home mode is `away` with the phones at home, or while its plug is unavailable; nor when that plug comes back later.
  - A home without `presence` counts as occupied: the lamp goes on at dusk, and there is no arrival trigger.
  - An arrival (the occupancy sensor from `off` to `on`) between dusk and the off time switches it on; one before dusk or after the off time does not.
  - At the off time a lamp that is on goes off once.
  - An off time after midnight keeps the evening open past midnight: the lamp is still on after midnight and goes off at its time, and an arrival after midnight and before it switches the lamp on.
  - A lamp switched off by hand after dusk stays off; one switched on by hand after the off time stays on.
  - A reload of the automations, a start of Home Assistant (the occupancy sensor's first state, the plug's entry loading late) and the occupancy sensor back from `unavailable`, between the edges, switch nothing; the next edge acts.

  Each with a test that fails when the rule is broken. The pull request lists the breakages tried.
- **The validator** refuses each error above, named by its field; a test fails if one is accepted.
- **The generated file**: tests of the automation for a lamp with and without the key, for a same-evening off time, one after midnight and `00:00`, and for a home without `presence` or `holiday`; a golden file of a home with the key.
- **A home without the key changes nothing:** the golden files of every other home stay byte for byte, a `lamps.yaml` without `dusk` gives the same automations as before, and so the update reloads nothing for it.
- **No test, fixture or document holds a real location, the owner's lamp or his values, or a time of his day:** examples use invented lamps and values, and the tests take their moments from the sunset of the test library's location on the day after they run.
- **The pipeline is green** with the device matrix, and so is the server rehearsal, which `tools/` starts. The security scan, which Python code starts, is read.

**Paths:**
- **Own:** `tests/devices/test_lamp_dusk.py`, `tests/tools/golden/dusk/`.
- **Shared:**
  - the validator `tools/lamps.py` with `tests/tools/test_lamps.py`;
  - `tests/devices/capabilities.py` (the matrix rows) and `tests/devices/lamp_rig.py`;
  - `docs/lamps.md`, `docs/hardware-acceptance.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `docs/demo.md` (a link);
  - `docs/concept.md` (sections 4.5 and 18), and this file.
