# WP5 — Dashboard and notifications

**State:** built (#7).

**Depends on:** 2, 4

**Implementer:** Sonnet 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Generator plus configuration

**Goal.** The heating dashboard of concept section 6, generated from the room configuration with one command, and the notifications.

**Deliverables**

- `tools/render_dashboard.py`: reads a `heating.yaml` and writes the dashboard with the room view and the maintenance view. Output is deterministic. Built-in cards only, enforced by an allow-list of card types. Battery levels on the maintenance view come from a built-in card that lists every battery sensor Home Assistant knows, so the generator does not have to guess entity names.
- The `apply` command (`ops/cave_ops/commands/apply.py`), in this order: validate the edited file and store it as the applied copy, using the shared function from WP2; regenerate `dashboards/heating.yaml` from it; and call `cave_heating.reload` using the script token. Without a token it says that Home Assistant has to be restarted instead. An invalid file changes nothing and the errors are shown.
- `homeassistant/packages/cave_notifications.yaml`: `script.cave_notify` and `input_text.cave_notify_service` as described in concept section 6, and the notifications for a low battery, a device unavailable for too long, a window left open, high humidity and a room's problem sensor.
- Tests in `tests/tools/` and `tests/ops/`: golden-file tests for the generator, including the demo home and a home with no rooms; a test that fails when a card type outside the allow-list is produced; tests for `apply` with a fake Home Assistant, covering the valid, the invalid and the no-token case.

**Acceptance**

- `make check` passes with the new tests.
- The `stack` job still passes with the package loaded, and additionally shows that `./cave apply` produces a dashboard file for the starter configuration.

**Paths:** `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `tests/tools/`, `tests/ops/` (apply only), `homeassistant/packages/`. Shared: `stack.yml`, `pyproject.toml`, `uv.lock`.
