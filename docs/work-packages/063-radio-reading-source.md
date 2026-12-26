# WP63 — Where a reading by radio came from

**State:** partly built. Planned on 14 December 2026. The correction's source is built. Whether a telegram was encrypted is not: wmbusmeters does not tell it (Findings), and the owner decides.

**Depends on:** 30

**Reads:** 4.5, 8, 15.2, 15.3, 15.6, 15.8, 15.9

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** A field and a source in the costs' ledger, but what tells an encrypted telegram must first be found in the pinned wmbusmeters, and the stored readings of before must still be read

**Goal.** A reading received by radio shows whether its telegram was encrypted, and a corrected reading shows that it was corrected and how.

**Background.** Asked for by the owner on 14 December 2026, together with work package 62. A reading's source is one of `phone`, `dashboard` and `radio` (`custom_components/cave_costs/ledger.py`); a telegram of an allocator can arrive encrypted (OMS security mode 5) or plain, and concept section 15.9 already names a problem `not_encrypted`. The architecture review's finding F1.5 ([docs/reviews/architecture.md](../reviews/architecture.md)): a corrected reading keeps the source of the reading it replaces.

**Waits for:** work package 30 (the allocators by radio), merged.

**Deliverables**

- **Encrypted or plain.** The package first finds out, from the pinned wmbusmeters (its JSON for the `qcaloric` driver, its log, the meter file with or without a key), how a decoded telegram tells whether it was encrypted, and records the source it read. A reading by radio then carries that as a field of its own, shown where the reading's source is shown; readings stored before the package show it as not known, and the stored state is read as before. If wmbusmeters does not tell it, the pull request stops there and the owner decides.
- **The correction's source.** A correction records the source it was made by: the phone's action, the dashboard's button, or the service `correct_reading` (whose source the package names); a later telegram that completes a reading by radio (`custom_components/cave_costs/runtime.py`) keeps the source `radio`. Every caller of `ledger.correct` is covered, and the reading it replaces is kept as the one it corrects.
- **The concept**: section 15.9, the reading's new field and the correction's source (a contract change).
- **Documentation**: the `cave_costs` README and `docs/costs.md`, what the field shows.

**Acceptance**

- A reading from an encrypted telegram and one from a plain telegram, both from the simulator's telegrams through the real image, show the difference; a reading stored before the package shows "not known".
- A corrected reading by radio shows its own source, and does not make a second reading of that day; each with a test that fails without the change.
- The pipeline is green with the device matrix and the end-to-end job, and so is the ARM64 run where it starts.

**Paths:** `custom_components/cave_costs/` with `tests/cave_costs/`, the simulator's telegrams in `sim/` where a test needs both kinds. Shared: `docs/concept.md` (section 15.9), `docs/costs.md`, this file (the package's row and section).

**Findings: a decoded telegram does not tell whether it was encrypted.** Tried with the pinned image
(`wmbusmeters/wmbusmeters:release-3.1.1`, by digest) and read in its source at that tag.

- The JSON of the `qcaloric` driver has no field for it. Only `--verbose` and `--analyze` show the
  telegram's configuration word, and the running service logs neither.
- The meter file's key does not tell it either. Without a key a reading comes only from a telegram
  whose value is plain. With a key wmbusmeters refuses a plain telegram that has a transport
  header (CI 0x7A), but it publishes one without that header (CI 0x78): `parse_TPL_78` in
  `src/wmbus.cc` never makes that check. So a reading of an allocator with a key can come from
  either kind, and section 15.3 names allocators that send both.

What is left for the owner to decide: to leave the field out, or to show "plain" for an allocator
without a key and "not known" for one with a key. For the second, the meter file would have to
carry the state into the JSON (a line `field_<name>=<value>` does that), because `apply` gives
wmbusmeters a new key before the costs read theirs.
