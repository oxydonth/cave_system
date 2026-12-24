# WP65 — The remote

**State:** built (#194).

**Depends on:** 64, 36

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** A simulated encrypted BTHome remote in-process, one more client library, and mappings generated into 64's automations that must act once per press, never at a start or for a plain advertisement, and reach nothing but a lamp

**Goal.** A four-button Bluetooth remote, used by a second person in the household, switches the lamps of work package 64: button 1 the living room lamp, button 2 the winter garden lamp. It is encrypted, and a press acts once, when it is made. This is concept section 18, rules B4 to B8.

**Background.** Asked for by the owner on 15 December 2026, with one Shelly BLU RC Button 4 ZB ordered, used over Bluetooth since the home has no Zigbee; his decisions are in concept section 18.5. Home Assistant's own Bluetooth and BTHome integrations at the pinned 2026.12.2, with `bthome-ble` 3.25.0, cover it (concept sections 18.1 and 18.2, with what was read). It is received by the server's own Bluetooth (work package 36). The pipeline's runners have no Bluetooth, so its tests run in-process.

**Waits for:** work package 64 (the lamps and the generated automations), and 36 (Bluetooth), which is merged.

**Deliverables**

- **The configuration**: the key `remote` of `cave/lamps.yaml` (concept section 18.4). The validator refuses each of these, named by its field:
  - an action other than a lamp's toggle (B4);
  - a lamp that is not in the file;
  - a kind of press the remote does not send (`hold_release` among them);
  - a button and kind mapped twice;
  - an `event` that is no event entity.
- **The behaviour**: one generated automation per mapping, in work package 64's directory, with the trigger `event.received` for its button and kind and the lamp's toggle. Each has a stable `id` from its button and kind and the mode `queued` (B5). `apply` reloads them as it does B3's.
- **The simulated remote**, in-process: BTHome v2 advertisements of the BLU RC Button 4 ZB, built as the BTHome format and `bthome-ble` describe them. They are handed to Home Assistant through its Bluetooth test helpers, with a source of their own, and include:
  - each button and kind of press, with the packet id;
  - the beacon with the battery and the firmware;
  - with and without the sleepy flag;
  - encrypted with AES-CCM and a key made for the test, and as a plain advertisement from the same address.
- **The device matrix**: the remote through the real BTHome integration: the event entities and their kinds of press, the battery, encryption, and a plain advertisement refused. `bthome-ble` 3.25.0 joins the dev group as Home Assistant requires it, and joins the version check's client libraries (`CLIENT_LIBRARIES` in `ops/cave_ops/versioncheck.py`, and the line of `CLAUDE.md` that lists them).
- **The dashboard**: the mapping in words under the lamps' tiles (B7), only while `remote` is configured.
- **The guide**, a section of `docs/bluetooth-sensors.md`:
  - pairing the remote (four presses) and its firmware;
  - setting the encryption key once with Shelly's app;
  - adding it in Home Assistant with the key, and where the owner keeps the key and what to do if it is lost (B6);
  - pressing each button once, then writing the mapping with the entity IDs Home Assistant shows (B5);
  - the file with the owner's two mappings as the example.
- **The owner's checklist**, a section of `docs/hardware-acceptance.md`:
  - whether Shelly's app asks for an account to set the key;
  - the firmware shown;
  - whether the advertisements carry the sleepy flag;
  - each mapped button pressed once from where the second person uses it, each acting once, and the unmapped buttons doing nothing;
  - the battery shown;
  - BTHome's repair raised for a plain advertisement, if the owner wants to try it by switching the encryption off and on again in the app.
- **The concept**: the key `remote` in section 18.4 and the contract sections that name the file, section 10 (the remote, its key and what a forged or replayed press can reach), and section 18 from planned to built for the remote.

**Acceptance**

- **Through Home Assistant with the real BTHome integration** and the simulated, encrypted remote:
  - Each mapped button and kind toggles its lamp once. An unmapped button, or another kind of the same button, does nothing.
  - A packet repeated within 4 seconds acts once.
  - These never act: a restart and a reload of Home Assistant, a reload of the automations, a restored event entity, a packet replayed at the start, the first press that creates a button's entity, and a plain advertisement from the encrypted remote (with BTHome's repair raised).
  - A lamp whose plug is unavailable is not switched.
  - Two presses in quick succession both act.

  Each with a test that fails when the rule is broken. The pull request lists the breakages tried.
- **The validator** refuses every action other than a lamp's toggle, each named by its field; a test fails if one is accepted.
- **No test, fixture or document holds a real address, key or time of a press.**
- **The pipeline is green** with the device matrix, and so are the server rehearsal, which `tools/` and `ops/cave_ops/versioncheck.py` start, and the ARM64 run, which `uv.lock` starts. The security scan, which `uv.lock` starts, is read: `bthome-ble` and what it brings are new to the lock, and what they bring is fixed or accepted in `security/accepted.yaml`.

**Paths:**
- **Own:** the simulated remote with its tests; `tests/devices/` (the matrix row).
- **Shared:**
  - the validator and `tools/render_dashboard.py` with their golden files and `tests/tools/`;
  - `pyproject.toml`, `uv.lock`, `ops/cave_ops/versioncheck.py` and `CLAUDE.md`;
  - `homeassistant/configuration.yaml`, only if the owner excludes the presses from the recorder (concept section 18.5);
  - `docs/bluetooth-sensors.md`, `docs/hardware-acceptance.md`, `docs/devices.md`, `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 10 and 18, and those that name the file), and this file.
