# WP21 — A simulated Shelly and garage door

**State:** built (#63).

**Depends on:** 3, 6, 18, 20

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Protocol fidelity decides what the tests are worth, as for work package 3. Built in December 2026

**Goal.** Home Assistant's real Shelly integration talks to a simulated Shelly 1 Gen4 that has a garage door behind it, so that everything work package 22 builds is tested before it reaches the real door (concept sections 8 and 13, requirements R3 and R7).

**Background.** The owner's garage door opener, a Hörmann SupraMatic E of series 2, is to be driven by a Shelly 1 Gen4 wired to its push-button terminals, with a wired reed contact on the Shelly's input (concept section 13.1). Nothing of this is in the repository. Home Assistant's Shelly integration at the pinned version requires `aioshelly==13.34.1`, which the development environment does not install: the test library brings Home Assistant without the requirements of its integrations, which is why `paho-mqtt` and `pyfritzhome` are pinned by hand and checked by `make versions`. The integration also depends on other integrations of Home Assistant, Bluetooth among them. It creates a binary sensor for an input only when the input's type is a switch, not a button, and it has no entity for the settings that matter here (detached, the state when power returns, the automatic switch-off, inversion). It is pushed state changes by the device and tries to reconnect every 60 seconds. No real Shelly 1 Gen4 has been seen: what it reports is known from Shelly's documentation and from the client library only.

**Deliverables**

- `aioshelly` in the `dev` group at exactly the version Home Assistant requires, checked by `make versions` as the other two client libraries are.
- **The simulated Shelly**, in `sim/`. It answers what `aioshelly` at the pinned version asks of a device of this generation and what the Shelly integration needs to set up a Shelly 1 Gen4 and to keep it: the device's description, its configuration, its status, the changes it pushes, and the command that switches the relay. With and without a device password, because the guide will tell the owner to set one. Transcribed from Shelly's API documentation and from `aioshelly`'s source, each cited in `sim/README.md` as for the other simulators, with the known differences listed. Which values are from documentation and which are assumed is stated, and `docs/hardware-acceptance.md` gets a point for recording the real device's answers, so that the simulator can be corrected from them.
- **The settings that matter for a door**, each settable in the home's description and through the control API, because work package 22 has to show what happens with each wrong one: the input's type (switch or button), whether it is inverted, whether it is detached from the relay, what the relay does when power returns (off, on, as before), and after how long it switches off by itself.
- **The door model** behind it: with each impulse (the relay closing; a relay that stays closed is one impulse) the next step of open, stop, close, stop; a travel time; the contact, closed only while the door is completely closed; a door that is locked and does not move; an impulse from the remote, sent through the control API, which the Shelly does not see. The opener's sequence is taken from Hörmann's manual for the series, cited; what the manual does not settle is configurable and listed as open.
- **What can go wrong**, through the control API: the device loses the Wi-Fi and returns; it loses power and returns, with what its setting then does to the relay and so to the door; a command arrives just as the connection drops; the contact's wire breaks (it reads not closed); the contact sticks at closed; the magnet has shifted (it reads not closed although the door is closed).
- **The home's description** gains an optional garage door, and the demo home has one. The first-run tool gains the step that sets the Shelly integration up through its config flow, with the device's address and port, switched on by a setting that only `cave demo` passes, as the demo's presence switch is. `.env` and a real home's first-run setup do not change: on a real home the owner adds the device in Home Assistant's UI, which work package 23's guide describes.
- **Tests.**
  - In `tests/sim/`: the real `aioshelly` client against the simulated device, as `tests/sim/test_fritzbox.py` drives the real `pyfritzhome`.
  - Device tests through Home Assistant's real Shelly integration, in-process: which entities appear for the relay and for the input (their IDs are recorded, because work package 22's validator and work package 23's guide rely on them), that none appears for a button input, an impulse seen as on and then off, a change of the contact reaching Home Assistant and within what time, unavailable and back, the device password. The device is in the device matrix with its own capabilities. Replacing the integration's client by a mock is not a device test: the point is the real client against the simulated device. What that needs is expected to be the test library's fixtures for Bluetooth, its HTTP server, the simulated device on a port of 127.0.0.1, and that port in the config entry; if it needs more, the pull request says what stood in the way and how it was solved.
  - End to end: the demo's first run sets the device up, and an impulse sent through Home Assistant moves the simulated door and the contact follows. The pull request says what the job takes before and after.
- `sim/README.md`, `docs/devices.md`, `docs/demo.md`.

**Acceptance**

- Each behaviour of the simulated device and of the door model has a test that fails when the behaviour is broken; the pull request lists the breakages tried.
- The device matrix shows the Shelly without a finding, or with findings that are named, each with an issue.
- The pipeline is green with the end-to-end job, and so are the ARM64 run, which starts because `uv.lock` and the simulator's Compose file change, and the server rehearsal, which starts because `tools/` and `ops/` change.

**Paths:** `sim/`, `compose.sim.yaml`, `tests/sim/`, `tests/devices/`, `tests/demo/`, `tests/e2e/`, `tools/bootstrap.py` and `ops/cave_ops/commands/demo.py` (only the step for the demo and its setting) with `tests/bootstrap/` and `tests/ops/`, `ops/cave_ops/versioncheck.py` with its tests, `pyproject.toml`, `uv.lock`. Shared: `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/hardware-acceptance.md` (the one new point).
