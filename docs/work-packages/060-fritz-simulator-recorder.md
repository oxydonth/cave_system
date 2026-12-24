# WP60 — The FRITZ! simulator against a live home

**State:** partly built: part 1, the recorder, is built (#229); part 2 waits for the owner's recordings.

**Depends on:** 52

**Reads:** 5.5, 5.10, 8, 12

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

**Waits for:** the owner's decision on finding F9.2 of the review (taken: the recorder is built), and, for the second part, the owner's recordings from a home with FRITZ! thermostats.

**Goal.** What the simulated FRITZ!Box does is what a real one was seen to do, and the three open points of concept section 12 are answered.

**Background.** The simulator assumes one delay for the box's report of a new setpoint and the valve's taking it, that the box learns a turn of the dial at once, a neutral timetable of `endperiod` 0 and `tchange` 255, and one of two behaviours of the box while its own window detection runs (`sim/README.md`, "Known differences"). No source says which is true; only a real box can. The work is in two parts, because the second needs the owner's FRITZ!Box and cannot be done by an agent:

1. **The recorder and the plan (built first).** A tool that records what Home Assistant's FRITZ!SmartHome integration reports for one thermostat, as neutral protocol shape, and the sources re-read for the pinned versions with what is confirmed and what is assumed written down.
2. **The recordings and the tuning (waits for the owner).** The owner runs the recorder against his own FRITZ!Box, commits the files after reading them, and a second pull request changes the simulator to match and closes the three points.

**Deliverables**

*Part 1 (the first pull request).*

- **The recorder** `sim/cave_sim/fritz/record.py` (`python -m cave_sim.fritz.record`): reads Home Assistant's REST API (a long-lived token from a variable, `GET` only), polls the thermostat's entities, and writes `sim/cave_sim/fritz/recordings/<model>-<scenario>.json` with the changes and their time in seconds since the start, and marks typed by the owner from a fixed list. It never sends a command to Home Assistant or the box. Privacy by construction: an allowlist of roles and attributes, entities keyed by role, temperatures as the difference to the first reading, no date or clock time, the battery as `low` or `ok`, and a final search of the output for every ID, name and slug read and for the shape of an AIN, a MAC address, an IP address, a date and a clock time, which stops the write.
- **The tests** `tests/sim/test_fritz_record.py`, driven by invented states: the stripping of every identifying field, the differences, the neutral timetable's shape, the marks, the second line of defence, the write, and the entity IDs the recorder expects against Home Assistant's real integration with the simulated box.
- **The sources re-read** for Home Assistant 2026.12.2 and `pyfritzhome` 0.6.21 (finding F9.2 names the old 2026.11.3), recorded in `sim/README.md` ("Sources", "Known differences") and in `docs/devices.md`: each cell of the FRITZ!Smart Thermo 302 that is confirmed from a source, and each that is assumed and marked so.
- **This plan**, and a pointer in concept section 12 to the pending recordings. The three open points stay in the concept, and the simulator's behaviour does not change in this part.

*Part 2 (after the owner's recordings).*

- **The recordings** `sim/cave_sim/fritz/recordings/FRITZ-302-<scenario>.json` for the scenarios below, committed by the owner or on his word after he has read them.
- **The simulator tuned to match**: separate delays for the box's report and the valve if the recordings show it, the box's real answer to a dial turn, the real timetable fields, and what the box reports during its own window detection (target unchanged or off, and for how long). `report_delay`, `window_target` and the neutral timetable keep their settings where a recording shows both are possible. `tests/sim/` and `tests/devices/capabilities.py` change with it, and a test reads each recording and plays it against the simulator: the simulator's timeline for the same steps has the same shape.
- **The documents**: `sim/README.md` ("Known differences" loses what is now known, "Sources" names the recorded files), `docs/devices.md` (the assumed cells become confirmed), `docs/hardware-acceptance.md` (it says there is no recorder for the FRITZ!Box and that what a real box reports is noted by hand; it points to the recorder and the checklist below), and concept section 12, which loses the three points (a change of a contract's neighbour, so the concept moves in that pull request).
- **At each bump of Home Assistant**, the sources named in `sim/README.md` for the FRITZ! parts are read again, as the review recommends; `make versions` stays as it is.

**The owner's checklist for the recordings.** Not done by an agent, and none of it is part of the first pull request: it needs the owner's FRITZ!Box and his Home Assistant. Each recording needs the recorder running on a machine that can reach Home Assistant, the thermostat's device slug (the part of `climate.<slug>` after the dot) and a long-lived access token made on the owner's own profile page; the token stays in a variable and nowhere in a file.

- [ ] **setpoint** (`--scenario setpoint`): with the room quiet, type `command` and set a new target through Home Assistant at the same moment; keep recording 15 minutes. The recording shows when the target Home Assistant reads changes, which is when the box reports it; whether the valve has it by then is judged by hand at the thermostat. Answers the first open point.
- [ ] **dial** (`--scenario dial`): type `dial` and turn the thermostat's dial by hand; keep recording 15 minutes. Shows how soon the box knows a turn of the dial.
- [ ] **window-detection** (`--scenario window-detection`): open the room's window wide for a few minutes, typing `window-opened` and `window-closed`. The thermostat's own detection needs a quick fall of the temperature and may not trigger; if it does not, say so, which is an answer too. Shows what the box reports meanwhile: the target unchanged or off, and the open-window sensor. Answers the third open point.
- [ ] **timetable** (`--scenario timetable`): record 10 minutes with the thermostat as it is, once with a timetable set in the FRITZ!Box's own settings and once with none, if the owner uses none. Shows what the next-change sensors read. Answers the second open point.
- [ ] **idle** (`--scenario idle`): 30 minutes with nothing touched, to see how often the box reports on its own.
- [ ] **Read each file** before it is committed: no entity ID, name, address, date or time may be in it (the recorder refuses to write one it finds, but the owner reads it all the same).
- [ ] **Hand the files over**: commit them to a branch, or pass them to whoever builds part 2; they are small JSON with no reading of the home in them.

**Acceptance**

*Part 1.*

- The recorder's tests show, for each field of a thermostat's entities, that nothing identifying survives: no entity ID or name, no slug, AIN, MAC or IP address, date or time of day, no absolute temperature, and the battery only in two classes; that a name which got into an allowed field is replaced, and that one which got past the first defence stops the write and leaves no file.
- The recorder only reads: it uses `GET` alone and has no call that changes anything, and a test fails if that changes.
- Its command line is documented in `sim/README.md` and the checklist above; `docs/hardware-acceptance.md` is not changed in this part, and the pull request says so.
- The simulator's behaviour and the three open points of concept section 12 are unchanged; every cell of `docs/devices.md` that is assumed says so.
- No real identifier, reading, time or presence enters the repository, a fixture, a commit or the pull request.
- The pipeline is green; the server rehearsal does not run (`sim/` is not one of its triggers), nor does the ARM64 run.

*Part 2.*

- Each of the three open points is answered by a recording, named in `sim/README.md`, or stays open with the reason a recording could not show it.
- The simulator reproduces each recording's timeline in shape, with a test that reads the file, and the device tests of concept section 12's variants still run in each behaviour a recording leaves possible.
- The pipeline is green, the device matrix without a gap or a finding.

**Paths:**
- **Own:** `sim/cave_sim/fritz/record.py`, the directory `recordings/` beside it (part 2) and `tests/sim/test_fritz_record.py`.
- **Shared:**
  - `sim/cave_sim/fritz/box.py` and `sim/cave_sim/fritz/server.py`, with `tests/sim/test_fritzbox.py` and `tests/devices/capabilities.py` (part 2 only);
  - `sim/README.md` and `docs/devices.md`;
  - `docs/concept.md` (section 12: a pointer in part 1, the three points removed in part 2), `docs/hardware-acceptance.md` (part 2), and this file.
