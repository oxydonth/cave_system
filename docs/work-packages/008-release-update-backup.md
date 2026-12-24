# WP8 — Release, self-update and backup

**State:** built (#10).

**Depends on:** 2

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Rollback must be right the first time

**Goal.** A green `main` becomes a release, and the server installs releases by itself without ever being left broken (concept sections 9 and 11).

**Deliverables**

- `.github/workflows/release.yml` and its calling job, wired as described under "Shared files": creates the tag `vYYYY.MM.DD.N` and a GitHub Release with generated notes, and does nothing if the commit is already released.
- The `update` and `status` commands. `update` follows concept section 9 exactly:
  - holding the lock of section 4.5, fetch tags and find a newer release, skipping one remembered as failed unless `--force` is given;
  - before anything is touched: check that the running stack is healthy; export the new release into a temporary directory; pull its images; validate the Home Assistant configuration and the applied `heating.yaml` with the new release in the new image;
  - the switch: stop, snapshot, check out, start, wait for healthy;
  - on failure: stop, restore the snapshot and the previous release, start, wait for healthy; if that fails too, leave the previous release running and say so;
  - report every outcome through the notification contract of section 4.5, remember a failed release, and keep the last two snapshots.
  - `CAVE_AUTO_UPDATE=0` stops timer-started runs only.
- `status` shows the installed release, whether the stack is healthy, the last update's outcome, and whether `heating.yaml` differs from its applied copy.
- The `backup` and `restore` commands, holding the same lock: archive the state directory and `.env` without stopping the stack, using the SQLite online backup for Home Assistant's database; keep `CAVE_BACKUP_KEEP` archives; optionally copy to `CAVE_BACKUP_COPY_TO`; restore onto a fresh host.
- systemd service and timer units for update and backup in `scripts/systemd/`, installed by `scripts/provision-host.sh`.
- Tests in `tests/ops/`, with the runner replaced by a fake and real temporary directories and Git repositories: no new release; a successful update; an unhealthy stack before the update, which is left alone; a failed image pull, a failed configuration check and an invalid applied `heating.yaml`, after each of which nothing was stopped; a failed health check, after which the previous release and the snapshot are back and running; a failed rollback; a failed release that is skipped the next night and installed with `--force`; a refused concurrent run, including backup against update; backup retention; a backup-and-restore round trip including the database.
- `docs/operations.md`.

**Acceptance**

- The tests pass on Python 3.11 and 3.14.
- After the merge, the pipeline on `main` creates a release. This is checked on GitHub, not assumed.

**Paths:** `ops/cave_ops/commands/update.py`, `status.py`, `backup.py`, `restore.py` and helpers only they need, `scripts/systemd/`, `tests/ops/` (these commands), `.github/workflows/release.yml`, `docs/operations.md`. Shared: `ci.yml`, `scripts/provision-host.sh`.
