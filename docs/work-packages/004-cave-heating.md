# WP4 — `cave_heating` integration

**State:** built (#9).

**Depends on:** 1

**Implementer:** Opus 5.5, extra-high. **Reviewer:** Fable 5.2, high. **Why this level:** The control logic; timing, state and Home Assistant internals

**Goal.** The heating logic of concept section 5, complete and tested.

**Deliverables**

- The integration in `custom_components/cave_heating/`: the configuration schema and validation of section 5.1 including `version`, `presence` lists, `settings`, `slow` and the `timing` block; the entities and services of section 5.2 with exactly the entity IDs and unique IDs given there; the decision table and rules of section 5.3; the input handling of section 5.4; the thermostat handling of section 5.5.
- The integration reads the applied copy of `heating.yaml` itself (concept section 4.5), at start-up and on `cave_heating.reload`. A missing or invalid file at start-up means no rooms and a repair notice; an invalid file on reload leaves the running configuration in effect. It never keeps Home Assistant from starting.
- The validator of concept section 4.5, `python -m custom_components.cave_heating.validate <file>`, using the same schema.
- The file format carries a `version`. The loader converts older versions; a test loads a stored example of every version that ever existed.
- The integration is represented by one config entry, which it creates itself on first start, so that each room is a device in its Home Assistant area.
- The services `cave_heating.hold` and `cave_heating.release` of section 5.5.
- The decision logic of sections 5.3 and 5.4 is a pure module without Home Assistant imports. A separate controller applies section 5.5.
- State restore after a restart, the problem sensor and repair notices, diagnostics, English and German translations, strict typing.
- Tests in `tests/cave_heating/`:
  - unit tests with simulated time for every row and rule of sections 5.3 and 5.4;
  - integration tests with fake thermostat entities for every rule of section 5.5: rounding and clamping to a thermostat's step and range, including a thermostat without a step; the command form for heat and off; confirmation, resend and `unresponsive`; a refused command and `blocked`; a late report of an earlier command while a later one is waiting, which must not count as a hand change; a dial turned to a value that was sent earlier and since superseded, which must count; a thermostat that differs without a hand change, which is corrected; a dial turned through intermediate values; two dials turned within seconds of each other; a dial turned during a window pause; the first report after a start and after a thermostat returns from being unavailable, neither of which is adopted; a held thermostat, which receives nothing and from which nothing is adopted, released by the service and by its own time limit; the command budget; the temperature feed with its limits, its stops and its restart; device settings at their three moments, and a setting the device changes by itself, which is left alone; restore after restart; reload with a valid and an invalid file; a file with no rooms; a file that names entities which do not exist.

**Acceptance**

- The pull request contains a table mapping every row and rule of sections 5.3, 5.4 and 5.5 to the tests that prove it.
- A test asserts the exact entity IDs of section 5.2.
- Line coverage of the package is at least 90 %.
- hassfest passes; there is no blocking I/O in the event loop.
- Configurations with no rooms and with missing entities load without errors, the latter with the problem sensor on.

**Paths:** `custom_components/cave_heating/`, `tests/cave_heating/`. Shared: `pyproject.toml`, `uv.lock`.
