# WP3 — Device simulators

**State:** built (#8).

**Depends on:** 1

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Protocol fidelity decides what the tests are worth

**Goal.** Software stand-ins for every recommended device (concept sections 3.1 and 8), faithful enough that Home Assistant's own integrations accept them.

**Deliverables**

- Package `sim/cave_sim` with:
  - a **Zigbee2MQTT stand-in** for the models TRV-ZBT, TRVZB, BTH-RA, SNZB-02P and SNZB-04P: discovery messages, state, availability and command handling, derived from Zigbee2MQTT's source and documentation at the pinned version, with the reference noted next to each model. Models are described as data. The thermostat models include the external temperature input and the settings entities of concept section 5.6 (sensor selection, window detection), and a Sonoff model switches its sensor selection by itself when the external temperature stops arriving, as the real device is documented to. Entity IDs come out as Zigbee2MQTT's scheme produces them (concept section 4.1). Message fixtures are laid out so that recordings from real devices can replace the hand-built ones, and a documented way to make such a recording is included;
  - a **fake FRITZ!Box**: the session login with the PBKDF2 challenge–response, and the smart-home commands that `pyfritzhome` and Home Assistant's `fritzbox` integration use, with FRITZ!Smart Thermo 302 devices. It can report a new setpoint at once or only after a configurable delay, and it can refuse commands the way a real box does while its summer or holiday mode or the key lock is active;
  - a **room model** in which temperature follows valve opening and open windows;
  - a **control API** over HTTP: open or close a window, set a room or outdoor temperature, take a device offline, change the FRITZ! behaviour, turn a thermostat's dial, read device state.
- `cave_sim.testing`: an importable module that wires the simulators into Home Assistant in-process, feeding the Zigbee2MQTT stand-in's messages into Home Assistant's MQTT integration and starting the fake FRITZ!Box on the loopback address. The tests here, the demo test in WP6 and the device tests in WP7 all use it.
- `paho-mqtt` and `pyfritzhome` as dev dependencies, pinned to exactly the versions Home Assistant's MQTT and FRITZ! integrations ask for, because the test library does not install them, and excluded from Dependabot like Home Assistant itself.
- `sim/demo/home.yaml`: a demo home of three rooms that between them use every simulated model and both device families.
- `python -m cave_sim`, configured through the environment; `sim/Dockerfile`; `compose.sim.yaml` adding the `sim` service with the ports of concept section 4.1.
- `.github/workflows/sim.yml` and its calling job: builds the image and runs it against a real broker, checking that it publishes its devices and answers a command.
- Tests in `tests/sim/` that show the simulators are accepted by the real clients:
  - the fake FRITZ!Box driven by the real `pyfritzhome` client: log in, list devices, set and read back a target temperature, both reporting behaviours, a refused command;
  - the discovery messages of every model fed into Home Assistant's real MQTT integration in-process, asserting that the expected entities appear with the expected entity IDs and that one command per model issued through Home Assistant changes the simulated device;
  - the room model and the control API.
- `sim/README.md`: every MQTT topic and HTTP endpoint implemented, and the known differences from real devices.

The exhaustive tests of each device against each capability belong to WP7, not here.

**Acceptance**

- The tests above pass locally and in the pipeline; the `sim` job is green.
- Every model in concept section 3.1 that is marked as simulated has a model here and is used in the demo home.

**Paths:** `sim/`, `tests/sim/`, `compose.sim.yaml`, `.github/workflows/sim.yml`. Shared: `ci.yml`, `.github/dependabot.yml`, `pyproject.toml`, `uv.lock`.
