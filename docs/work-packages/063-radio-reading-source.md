# WP63 — Where a reading by radio came from

**State:** built. Planned on 14 December 2026. One pull request.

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

**Findings — how a decoded telegram tells whether it was encrypted.**

The investigation ran the pinned image (`wmbusmeters/wmbusmeters:release-3.1.1`, by digest) on a
plain and an encrypted telegram of the `qcaloric` driver built from the simulator's own telegram
code (`sim/cave_sim/wmbus/telegram.py`: the TPL configuration word `0x2000` plain, `0x2520` OMS
security mode 5), fed as `rtl_wmbus` lines through `stdin:rtlwmbus`, with `--network none` and
`--rm`, for example:

    docker run --rm -i --network none --entrypoint /wmbusmeters/wmbusmeters \
      wmbusmeters/wmbusmeters:release-3.1.1 --format=json stdin:rtlwmbus \
      hall qcaloric 90000004 <KEY|NOKEY>

Sources read: the `--format=json` output, the `--verbose` log, `--analyze`, `--listfields=qcaloric`
and the meter file with and without a key.

Result: **the decoded JSON does not tell it.** The JSON of the `qcaloric` driver is byte-for-byte
the same for a plain and an encrypted telegram (only the TPL configuration word differs, and that
is shown by `--verbose` as `CFG=2520 (… AES_CBC_IV …)` versus `CFG=2000 (synchronous)` and by
`--analyze` as `tpl-cfg`, neither of which the production path logs; `--listfields=qcaloric` has no
field for it). It is **the meter file's key** that tells it, reliably, because wmbusmeters publishes
a value only for a telegram whose encryption matches the key: a plain telegram of a keyed meter is
the warning `should have been encrypted, but was not` (problem `not_encrypted`) and is not handled,
an encrypted telegram of an unkeyed meter is `no key to decrypt payload` (`key_missing`), a wrong
key is `decrypted content failed check` (`key_wrong`) — none of these publishes a reading. So a
telegram that becomes a reading was encrypted exactly when the allocator has a `key`; the field is
derived from the configured key, not guessed. `tests/sim/test_wmbus_decoding.py` shows both halves
through the real image: the plain and encrypted telegrams decode to identical JSON, and fed through
the integration the plain allocator's reading is plain and the encrypted one's is encrypted.
