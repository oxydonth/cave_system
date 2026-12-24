# WP2 — Runtime stack and host provisioning

**State:** built (#6).

**Depends on:** 1

**Implementer:** Sonnet 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Compose, configuration and a small command-line tool; careful rather than hard

**Goal.** `./cave init && ./cave up` turns a clean checkout into a running, healthy Home Assistant with the broker, on a Debian server or a Raspberry Pi.

**Deliverables**

- **The `cave` command** as in concept section 4.4: the executable `cave`; the package `ops/cave_ops/` using only the standard library and running on Python 3.11 or newer; command discovery from `ops/cave_ops/commands/`; the commands `init`, `up`, `down`, `restart`, `ps`, `logs`, `check`, `version` and `help`; and the core modules listed under "Shared files". With an older Python it stops with a clear message.
- **`init`** creates the state directories and every file listed in concept section 4.2, including the starter `cave/heating.yaml` and its applied copy; generates passwords and tokens; writes `.env` (mode 0600) for the complete variable table in that section; and writes the broker's password file. Run again, it changes nothing.
- **`compose.yaml`** with the services `homeassistant`, `mosquitto` and `zigbee2mqtt` exactly as in concept section 4.1: pinned versions, health checks, restart policies, log rotation, and the read-only code mounts, state directories and container paths of sections 4.2 and 4.5.
- **`homeassistant/configuration.yaml`**: packages loaded from `packages/`; the heating dashboard registered as in section 4.5; `cave_heating` enabled with an empty entry, because the integration reads its applied copy itself; recorder retention; the UI-managed `automations.yaml`, `scripts.yaml` and `scenes.yaml` included from the state directory.
- **`homeassistant/heating.example.yaml`**: a commented starter with the defaults from concept section 5.1 and an empty room list.
- **`mosquitto/mosquitto.conf`** (password authentication, persistence, listeners as in section 4.1) and **`zigbee2mqtt/configuration.template.yaml`**: Home Assistant discovery on; availability on, with Zigbee2MQTT's 25 hours for battery devices stated explicitly; `last_seen` enabled; coordinator address, driver and UI token from the environment. `init` copies it into the state directory, where Zigbee2MQTT keeps writing to it.
- **`.env.example`** documenting every variable of the table in section 4.2.
- **A version check**, part of `make check`: the Home Assistant image tag in `compose.yaml` and the hassfest image tag in the pipeline both equal the `homeassistant` version locked in `uv.lock`; and the client libraries of Home Assistant's MQTT and FRITZ! integrations, `paho-mqtt` and `pyfritzhome`, are locked at exactly the versions those integrations ask for, whenever they are locked at all.
- **`scripts/provision-host.sh`** for Debian 13 and Raspberry Pi OS 64-bit: installs Docker Engine and the Compose plugin from Docker's package repository, Git and Python; creates the service user, `/opt/cave` and `/var/lib/cave`. Idempotent, with a `--dry-run` mode.
- **Tests** in `tests/ops/` for the commands and the core modules, with the runner replaced by a fake. They import nothing from Home Assistant and run on Python 3.14 with the rest of the suite and on Python 3.11 in a separate pipeline step. Ruff and mypy check `ops/` against Python 3.11.
- **`.github/workflows/stack.yml`** and its calling job: `./cave init`, `./cave check`, `./cave up` without the `zigbee` profile, wait until healthy as in section 4.5, assert from the log that `cave_heating` was set up and that no errors were logged apart from an explicit, commented allow-list, then `./cave down`.
- **`docs/install.md`**, first version.

**Acceptance**

- The `stack` job proves a healthy boot from a clean checkout with no interaction.
- `docker compose config` is valid with and without the `zigbee` profile; the shell script passes ShellCheck.
- No secret is tracked; a second `./cave init` is a no-op, asserted by a test.
- The `tests/ops` tests pass on Python 3.11 and 3.14.

**Paths:** `compose.yaml`, `cave`, `ops/`, `tests/ops/`, `scripts/provision-host.sh`, `homeassistant/`, `mosquitto/`, `zigbee2mqtt/`, `.env.example`, `docs/install.md`, `.github/workflows/stack.yml`. Shared: `ci.yml`, `Makefile`, `pyproject.toml`.
