# WP29 — Cooling costs

**State:** built (#88).

**Depends on:** 15, 26, 28

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** A counter whose decoding format is not known, with gaps, dips, resets and spikes, through the simulated unit. Built in December 2026

**Goal.** The owner sees what the PortaSplit's electricity costs per day, month and summer and per cooled room, from the unit's own energy reading, labelled unverified until it has been compared with a meter, and the calculator answers "cooling to 26 instead of 24 °C" (concept sections 15.5 to 15.7).

**Background.** Which format the PortaSplit's energy counters use is not known: `midea-local` 12.2.0 decodes every unit as BCD, 15.0.0 (Home Assistant 2026.11.0) picks the format per model, and a format that decodes energy and power differently (101) exists (concept section 15.5). Core issue 189923 confirms only that the power was wrong at 12.2.0 and right at 15.0.0. This package therefore starts after work package 15 has moved Home Assistant to 2026.11.0 or newer, so that the counter is checked against the version that will run, reads the new `midea-local` again before building on it, and lets the comparison with a meter decide.

**Deliverables**

- **The simulated PortaSplit answers the power query**, if work package 24 did not build it: the unit's energy counters and power, encoded in each of the formats 1 (BCD), 12 (binary) and 101 (BCD energy, binary power), configurable per simulated model, with what `midea-local` at the new pinned version decodes for each cited in `sim/README.md`; and a counter that can be reset, dip, go silent and jump, through the control API.
- **The cooling's costs** of K8 in the integration of work package 27: the hourly change of the counter from the long-term statistics; the electricity price by date or from an entity; the plausibility bound that scales with the hours since the last valid value, against the rated input from the unit's manual (cited); negative changes carried forward; the problem sensor; per cooled room through the cooling's configuration; the label unverified until the configuration records the date of the checklist's comparison; and the priced energy per day in the integration's storage, from which it is rebuilt (K10).
- **Device tests** on the simulated unit through Home Assistant's real Midea integration: an outage of three hours of cooling, whose consumption is priced in the hour the counter returns; a dip and its recovery, which cost nothing extra; a misdecoded drop that the recorder's reset rule turns into a spike, which is held; a reset of the counter; a restart; the price changing within a day; each of the three formats, showing what the integration's sensors report for each at the pinned version; the statistics emptied and rebuilt from the storage.
- **The calculator for cooling** (concept section 15.7), with its refusal before 30 days of verified counter and its coarser label.
- **The checklist**, a point in the cooling's section of `docs/hardware-acceptance.md`, which work package 26 creates: the counter against a metering plug or the flat's meter, and what to do if it disagrees (the metering plug as the source instead).
- The README, the guide of work package 27 and the cooling guide of work package 26 (where the costs are), and the entities in concept section 15.9.

**Acceptance**

- Each clause of K8 and of the calculator for cooling has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without cooling shows no cooling costs, and the cooling's own tests pass unchanged.
- The pipeline is green with the device matrix and the end-to-end job, and so are the ARM64 run and the server rehearsal where they start.

**Paths:** the integration of work package 27 and its tests, `sim/` (the power query) with `tests/sim/` and `tests/devices/`, `tools/render_dashboard.py` with `tests/tools/`, `tests/e2e/`, `sim/demo/`. Shared: `docs/concept.md` (sections 15.5 and 15.9), `sim/README.md`, `docs/hardware-acceptance.md` (the one point), the guides and READMEs named above.
