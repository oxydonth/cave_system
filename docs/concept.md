# cave_system — concept

| | |
|---|---|
| Status | Proposed, third revision after review. Becomes binding when this pull request is merged. |
| Date | 2026-11-15 |
| Owner | Max Bielka |
| Owner decisions | Build on Home Assistant. Hot-water radiators only. Everything runs locally. The garage door is part of the system (30 November 2026). The Midea PortaSplit air conditioner is part of the system: it cools by room temperature, on a schedule, and not while nobody is home (1 December 2026). The system shows what heating and cooling cost: per period and per room, from the heat cost allocators' readings and the landlord's bill for heating and from the air conditioner's own reading for cooling, with a calculator for "what if" (2 December 2026). |

How the build is split up is in [work-packages.md](work-packages.md).

## 1. What we are building

A home automation system for a flat in Germany that runs entirely on a small server at home. Heating comes first: every radiator is controlled per room, on a schedule, with pauses while a window is open and a setback while nobody is home. The garage door is the second thing it operates (section 13), and a portable air conditioner that cools a room in summer the third (section 14). It also shows what heating and cooling cost, per room and per period, and what a change would save (section 15). Home Assistant provides the device support, the web UI and the phone apps. This repository provides everything around it: the deployment, the heating logic, the dashboard, simulated devices for testing, and the pipeline that ships tested changes to the server.

Requirements, referenced by ID in the work packages:

| ID | Requirement |
|---|---|
| R1 | **Local.** Every control path works with the internet unplugged. The internet is used only to fetch updates, optionally for phone push notifications, and once when the air conditioner is added, to fetch its local key from Midea's cloud (section 14.1; subject to the owner's answer in section 14.6). |
| R2 | **Heating first.** Per-room radiator control with schedules, window-open pause, away setback and boost. Thermostats that accept an external temperature (Sonoff, Bosch) regulate on the room sensor instead of the sensor next to the hot radiator; FRITZ! thermostats regulate on their own sensor. |
| R3 | **Connects to every recommended product** in section 3. Each has a simulated counterpart, device integration tests exercise each one through Home Assistant, and the same checks can be run against the real device. |
| R4 | **Web UI.** Home Assistant's frontend plus a heating dashboard generated from the room configuration. |
| R5 | **Phone apps.** The official Home Assistant apps for Android and iOS work from day one. A custom app stays possible later (section 7). |
| R6 | **Reproducible.** A fresh server becomes the same working system from this repository, one `.env` file and the latest backup. Without a backup the system still comes up, but devices have to be paired again and schedules start from defaults. |
| R7 | **Tested before it reaches home.** Every change runs in CI against the simulated devices. |
| R8 | **Safe self-update.** The server pulls released versions on its own and rolls back if the new version is unhealthy. |
| R9 | **Fails gently.** If the server is down, radiators keep their last setpoint and their built-in frost protection. A radiator that was off at that moment, because of an open window or a room switched off, stays off with frost protection only. |
| R10 | **The garage door, safely.** The door is shown, opened and closed from the dashboard and the phone app, and opens by itself when the owner arrives by car. The system never closes it by itself, opens it by itself only under the arrival rule, sends one impulse per command, and stops when the door does not do what was asked (section 13). |
| R11 | **Cooling, never against the heating.** A portable air conditioner cools a room by its temperature, on a schedule, and not while nobody is home. The system never cools a room while one of its radiators is not confirmed off, uses the unit for cooling and nothing else, protects its compressor with minimum run and off times, and gives way to a change made at the unit for a bounded time (section 14). |
| R12 | **Costs, honestly.** Heating and cooling costs are shown per day, month and season and per room, from what was billed and read, priced with the owner's prices. Every figure says whether it was billed, read or estimated; an estimate never changes a figure that was read. Showing and calculating costs never changes the heating or the cooling (section 15). |

Out of scope for now: underfloor heating, boiler or heat-pump integration, a custom phone app, voice control, and community add-ons installed through HACS. Section 11 says how each could be added later.

## 2. Key decisions

| Topic | Decision | Why | Rejected |
|---|---|---|---|
| Platform | Home Assistant | Owner decision. It runs locally, supports every device in section 3, and has a web UI and phone apps today. | Custom-built system; custom UI on top of Home Assistant. |
| Install type | Home Assistant **Container** under Docker Compose on Debian | The repository can then be the single source of truth for the software: versions are pinned in Git, the exact stack that runs at home is booted in CI, and a release can be rolled back. Container is one of the two install types Home Assistant supports. | Home Assistant OS: an appliance with its own update channel and add-on store, which is convenient by hand but cannot be pinned, tested and rolled back from Git. Core and Supervised: unsupported since release 2025.12. |
| Device network | **Zigbee through Zigbee2MQTT** as the main network; **FRITZ!Box DECT** as a second, fully supported path | Zigbee devices are cheap, vendor-neutral, respond within seconds and expose more control (external temperature input, valve data). The FRITZ! path needs no extra radio and is the fallback where Zigbee does not reach. | FRITZ!Box as the only hub: small, expensive device range and slow command delivery. Thread/Matter: fewer suitable radiator thermostats, and Matter exposes only the basics. |
| Heating logic | A small custom integration, `cave_heating`, covered by tests | One thermostat per room instead of one per radiator, and logic that is tested against every Home Assistant upgrade. | Better Thermostat and Versatile Thermostat: capable, but they add a third-party update risk and are configured through UI dialogs. Plain YAML automations: no room-level thermostat entity and no unit tests. |
| Where the home is described | `heating.yaml` — rooms and their devices — is **state on the server**, not a file in Git. It takes effect only through `./cave apply`. | Adding a thermostat is then an edit and one command, taking seconds. In Git it would take a pull request, the pipeline, a release and an update for every change. `apply` validates the file and keeps the last valid version as the one Home Assistant loads, so a typo can never stop Home Assistant. The file is included in every backup. | Tracking the home description in Git; letting Home Assistant include the edited file directly. |
| Schedules | Home Assistant schedule helpers, one per room | They are edited on a weekly calendar in the web UI and the phone apps. | Schedules in YAML: not editable in the UI. |
| Operations tooling | The `cave` command is **Python, standard library only**, running on the server's own Python (3.11 or newer) | Update and rollback must be right the first time, so they need real tests; Python is testable on any machine, and shell written for Debian is not. | Bash scripts. |
| Deployment | The server **pulls** tagged releases from GitHub | No inbound access to the home network, no credentials for the home in GitHub. | A self-hosted Actions runner or SSH push from GitHub into the home. |
| Versions | Everything pinned; upgrades arrive as pull requests; CI gates them | Upgrades are the main source of breakage for a custom integration. | Floating tags such as `stable` or `latest`. |

Pinned versions at the time of writing: Home Assistant 2026.11.3 (since work package 15; the tests run against the same release through Home Assistant's own test library `pytest-homeassistant`, whose release numbers follow Home Assistant's, and which replaced the community's `pytest-homeassistant-custom-component` when that was retired in November 2026), Zigbee2MQTT 2.14.3, Mosquitto 2.0.22, Python 3.14 for development and inside the Home Assistant container.

## 3. Hardware

Prices are German street prices from mid-November 2026 unless marked. Sources are listed in section 16.

### 3.1 Recommended products

These are the products the system must connect to (R3). The last column says how each is represented in automated tests.

| Product | Role | Price | Path into Home Assistant | In tests |
|---|---|---|---|---|
| **Sonoff TRV Gen2** (TRV-ZBT) | Radiator thermostat, main pick | €31–35 | Zigbee → Zigbee2MQTT → MQTT discovery | Simulator model `TRV-ZBT` |
| **Sonoff TRVZB** | Radiator thermostat, proven fallback | €25–29 | same | Simulator model `TRVZB` |
| **Bosch Heizkörper-Thermostat II [+M]** (BTH-RA) | Radiator thermostat for quiet rooms | about €63 | same, with the device switched to Zigbee mode | Simulator model `BTH-RA` |
| **FRITZ!Smart Thermo 302** (and the older 301) | Radiator thermostat without an extra radio | €45–55 | DECT ULE → FRITZ!Box → "FRITZ!SmartHome" integration | Fake FRITZ!Box |
| **Sonoff SNZB-02P** | Room temperature and humidity | €10–12 | Zigbee → Zigbee2MQTT | Simulator model `SNZB-02P` |
| **Sonoff SNZB-04P** | Window and door contact | €10–12 | Zigbee → Zigbee2MQTT | Simulator model `SNZB-04P` |
| **SMLIGHT SLZB-06MG24** (Ethernet/PoE) | Zigbee coordinator | €40–45 | TCP → Zigbee2MQTT | Not simulated; Zigbee2MQTT itself is replaced by the simulator |
| **FRITZ!Box** (already owned) | Router, presence, VPN, DECT base | — | "FRITZ!Box Tools" and "FRITZ!SmartHome" integrations | Smart-home API faked; presence replaced by a test entity |
| **Shelly 1 Gen4** | Presses the garage door opener's push-button input with its relay; its input reads the door contact | €16–20 (the owner's research, 29 November 2026) | Wi-Fi → "Shelly" integration, on the home network | Simulated Shelly (work package 21) |
| **Wired reed contact** (for example an MC-38) | Says whether the garage door is closed | €2–6 | Wired to the Shelly's input | The door model behind the simulated Shelly |
| **Hörmann SupraMatic E, series 2** (already owned) | Garage door opener | — | Its terminals for an external push-button; it has no interface of its own | The door model behind the simulated Shelly |
| **Midea PortaSplit** (already owned) | Portable split air conditioner that cools one room in summer | — | Wi-Fi → Home Assistant's own "Midea" integration, on the home network (port 6444/TCP) | Simulated PortaSplit (work package 24) |

Why these:

- **Sonoff TRV Gen2** is heise's pick for Home Assistant (rated 4.5 of 5 on 1 November 2026): PID regulation, an input for an external room temperature, and three weekly plans stored on the device. It needs Zigbee2MQTT 2.12.1 or newer, which the pinned version satisfies. It only went on sale on 20 August 2026 and there are scattered early reports of connection drop-outs, so **buy one or two first** and check fit and noise on your own valves before equipping every radiator. Sonoff states up to six months on two AA cells.
- **Sonoff TRVZB** is the three-year-old predecessor: larger and louder, but well understood and driven by the same integration. Use it if the Gen2 disappoints.
- **Bosch Thermostat II [+M]** costs twice as much and is the choice where motor noise matters, typically a bedroom. It ships in Matter mode; it is switched to Zigbee on the device and paired with its install code. The Bosch controller is not needed.
- **FRITZ!Smart Thermo 302** talks straight to the FRITZ!Box you own, with DECT range that usually covers a whole flat. Home Assistant polls the FRITZ!Box locally every 30 seconds; a new setpoint reaches the valve after about three minutes (up to fifteen on the older 301). It was rated "gut (1.9)" and price tip by Stiftung Warentest in 2023 as the FRITZ!DECT 302. It is the right choice for a room the Zigbee network does not reach, or if you would rather not run Zigbee at all. It cannot use a Zigbee room sensor; it regulates on its own.
- **One room sensor per room**, placed away from the radiator, is what makes regulation accurate: the thermostat's own sensor sits next to the hot radiator and reads high.
- **A contact on every window that gets opened** lets the heating pause during airing (Stoßlüften) instead of heating the street.
- **A network-attached coordinator** can sit centrally in the flat, away from the server and the router. Battery-powered Zigbee devices do not relay for each other; if a room turns out to be out of reach, add a mains-powered Zigbee plug in between as a relay, or use a FRITZ!Smart Thermo 302 there.

### 3.2 Server

The stack needs about 2 GB of memory and very little CPU. What matters is storage that survives constant database writes.

| Option | Price | Verdict |
|---|---|---|
| **Mini PC with Intel N100 or N150**, 8–16 GB RAM, NVMe SSD | €190–280 new, refurbished business mini PCs from about €150 | **Recommended for a new purchase.** Real SSD, more headroom, 6–8 W idle. |
| **Raspberry Pi 4 or 5 you already own**, 4 GB or more | — | **Fine to start on**, with the official power supply and a 64-bit OS. It works from an SD card; an SSD (USB 3 or NVMe HAT) is the reliability recommendation before relying on it for a winter, because consumer SD cards wear out under database writes. |
| Raspberry Pi 5 bought new | US list price $110 (4 GB) / $175 (8 GB) for the bare board | Not recommended. After this year's memory price rises a complete mini PC costs about the same. The Pi's lower idle draw (about 3 W) saves roughly €14 a year. |
| Home Assistant Green | €179 | Not recommended here. It is an appliance for Home Assistant OS; this design uses Container. |

Both paths run Debian 13 (Raspberry Pi OS Lite 64-bit on the Pi) with Docker Engine, the Compose plugin, Git and the system Python. All images used are published for x86-64 and ARM64.

### 3.3 Example budget

A three-room flat with four radiators: four Sonoff TRV Gen2 (€140), three SNZB-02P (€36), four SNZB-04P (€48), one coordinator (€45) come to about **€270**, plus about €200 if a mini PC is bought.

### 3.4 Considered and not recommended

| Product | Reason |
|---|---|
| Aqara W600 | Tops several 2026 comparisons, but has open firmware problems that matter here: with an external sensor selected the valve still regulates on the internal one, and under Zigbee2MQTT the valve opening and heating state are not reported. |
| tado° X | Requires the vendor's cloud account. |
| Homematic IP Evo | Excellent regulation and a test winner, but needs its own hub (HCU or CCU3) and a custom integration to run locally. Worth it for a house with underfloor heating, not for radiators in a flat. |
| Eve Thermo | Fully local over Thread/Matter and a good fit for Apple Home. Costs twice as much, and Matter exposes only the basics to Home Assistant. |
| TP-Link Kasa KE100 | Cheap and local, but a proprietary hub family, so it does not double as the network for sensors and later devices. |

### 3.5 Fit and tenancy

- German radiator valves almost always have an M30 × 1.5 thread, which all thermostats above fit directly. Danfoss RA, RAV and RAVL valves need an adapter. The Sonoff thermostats include all three; the Bosch includes RA and RAVL; the FRITZ!Smart Thermo 302 includes RA only. Other adapters are bought separately.
- Tenants may generally replace the thermostat heads without asking the landlord, because the valve itself is not touched. Keep the original heads and refit them when moving out.

## 4. Architecture

```mermaid
flowchart LR
  subgraph home["Home network"]
    subgraph box["Server: Debian + Docker Compose"]
      ha["Home Assistant<br/>+ cave_heating"]
      mq["Mosquitto<br/>MQTT broker"]
      z2m["Zigbee2MQTT"]
      ops["cave update / backup<br/>systemd timers"]
    end
    coord["Zigbee coordinator"]
    fb["FRITZ!Box"]
    zdev["Zigbee thermostats,<br/>room sensors, window contacts"]
    fdev["FRITZ!Smart Thermo 302"]
    ui["Browser and<br/>Home Assistant phone apps"]
  end
  gh["GitHub: repository,<br/>Actions, Releases"]

  zdev <-- "Zigbee" --> coord
  coord <-- "TCP or USB" --> z2m
  z2m <-- "MQTT" --> mq
  mq <-- "MQTT" --> ha
  fdev <-- "DECT ULE" --> fb
  fb <-- "local HTTP API" --> ha
  ui <-- "HTTP + WebSocket, port 8123" --> ha
  ops -- "pulls releases, outbound only" --> gh
```

### 4.1 Runtime services

Service names and ports are part of the contract between work packages.

| Compose service | Image | Role | Network |
|---|---|---|---|
| `homeassistant` | `ghcr.io/home-assistant/home-assistant` | Devices, automation, web UI, API. Loads `cave_heating`. | Host network, port 8123 on the LAN |
| `mosquitto` | `eclipse-mosquitto` | MQTT broker with password authentication | Port 1883 on `127.0.0.1` and on the Compose network only |
| `zigbee2mqtt` | `ghcr.io/koenkk/zigbee2mqtt` | Zigbee network, pairing, firmware updates. Compose profile `zigbee`, so the stack also starts without a coordinator. | Web UI on port 8080 on the LAN, protected by a token |
| `sim` | built from `sim/` | Simulated devices. Only in the overlay `compose.sim.yaml` used by the demo and CI, never at home. | Fake FRITZ!Box on `127.0.0.1:8480`, control API on `127.0.0.1:8481`, simulated Shelly of the garage door on `127.0.0.1:8482`, MQTT through the Compose network |

Home Assistant runs on the host network and therefore reaches the broker and the simulators through `127.0.0.1`, never by Compose service name.

Zigbee2MQTT publishes its devices to Home Assistant through MQTT discovery under the prefix `homeassistant`, with device state under `zigbee2mqtt/<name>`. The entity IDs Home Assistant derives from it follow Zigbee2MQTT's scheme: the device's friendly name in lower case with spaces as underscores, followed by the property where there is one.

### 4.2 Code and state are separate

| | Where | Contents |
|---|---|---|
| Code | The repository checkout, mounted **read-only** into the containers | `compose.yaml`; `homeassistant/configuration.yaml` and `homeassistant/packages/`; `custom_components/cave_heating/` and `custom_components/cave_costs/`; `tools/` |
| State | `CAVE_DATA`: `/var/lib/cave` on the server, `./data` in a development checkout; never in Git | Home Assistant's `/config`: `.storage`, the database, `secrets.yaml`, `automations.yaml`, `scripts.yaml`, `scenes.yaml`, **`cave/heating.yaml`** (the description of the home, as edited), **`cave/.applied/heating.yaml`** (the last version that passed validation), in a home with costs **`cave/costs.yaml`** (the cost configuration, as edited) and **`cave/.applied/costs.yaml`** (the last version that passed validation; section 15.9), **`dashboards/heating.yaml`** (generated from them), and `.cave/token`. Zigbee2MQTT's data: its configuration with the network key, the device database, the coordinator backup. Mosquitto's data. |
| Secrets | `.env` in the checkout on the server, created by `./cave init`, mode 0600, never committed | Generated passwords and tokens, FRITZ!Box credentials |

`/config` is the state directory. The tracked pieces are mounted into it read-only as directories; `configuration.yaml` is the only single-file mount. A changed checkout takes effect when the containers are recreated, which `cave up` and `cave update` do.

Home Assistant does not create the files its configuration includes, so `cave init` creates `secrets.yaml`, empty `automations.yaml`, `scripts.yaml` and `scenes.yaml`, a starter `cave/heating.yaml` with no rooms together with its applied copy, and a placeholder dashboard. It creates no `cave/costs.yaml`: costs are optional, and a home without them has neither file.

Because code is read-only and state lives elsewhere, moving the server to another release is a `git checkout` plus recreating the containers, and a backup is a copy of `CAVE_DATA` and `.env`.

**The `.env` file.** `./cave init` writes every variable; `.env.example` documents them.

| Variable | Set by | Read by | Meaning |
|---|---|---|---|
| `CAVE_DATA` | init, default as above | Compose, every command | State directory |
| `TZ` | init, default `Europe/Berlin` | all services; `cave bootstrap` for Home Assistant's own time zone, units, country and currency, which are not in `configuration.yaml` | Time zone |
| `COMPOSE_PROFILES` | owner; empty, or `zigbee` once a coordinator is connected | Compose | Whether Zigbee2MQTT runs |
| `CAVE_MQTT_USER`, `CAVE_MQTT_PASSWORD` | init, password generated | Mosquitto's password file, Zigbee2MQTT, bootstrap, simulators | Broker login |
| `CAVE_HA_OWNER_NAME`, `CAVE_HA_OWNER_USER`, `CAVE_HA_OWNER_PASSWORD` | init, password generated | bootstrap | Home Assistant's owner account |
| `CAVE_Z2M_SERIAL_PORT`, `CAVE_Z2M_ADAPTER` | owner | Zigbee2MQTT | Coordinator address (`tcp://<address>:6638` or a `/dev/serial/by-id/` path) and driver (`ember` or `zstack`) |
| `CAVE_Z2M_FRONTEND_TOKEN` | init, generated | Zigbee2MQTT | Token for its web UI |
| `CAVE_FRITZ_HOST`, `CAVE_FRITZ_USER`, `CAVE_FRITZ_PASSWORD` | owner, optional | bootstrap | FRITZ!Box address and login for the two integrations |
| `CAVE_AUTO_UPDATE` | init, default `1` | update timer | `0` means manual updates only |
| `CAVE_BACKUP_DIR`, `CAVE_BACKUP_KEEP`, `CAVE_BACKUP_COPY_TO` | init, defaults `/var/backups/cave`, `14`, empty | backup | Archive directory, number of archives kept, optional second location |
| `CAVE_ALERT_URL` | owner, optional; init writes it empty | `cave watch`, update, backup, restore | Where alerts that do not depend on Home Assistant are posted (4.5). Empty: nothing leaves the server |

### 4.3 Repository layout

```
compose.yaml              production stack
compose.sim.yaml          overlay adding simulated devices (demo, CI)
cave                      command-line entry point
ops/cave_ops/             the cave command: Python, standard library only
  commands/               one module per command
homeassistant/
  configuration.yaml
  packages/               notifications and helper entities
  heating.example.yaml    starter copied to the state directory by cave init
custom_components/cave_heating/   the heating integration
sim/                      simulator package, demo home, Dockerfile
tools/                    bootstrap and dashboard generator; run inside the Home Assistant container
scripts/                  provision-host.sh and systemd units
tests/                    unit, integration and end-to-end tests
docs/
.github/workflows/
```

### 4.4 The `cave` command

One entry point on the server and in CI. It is Python using only the standard library, must run on Python 3.11 or newer, and calls `docker compose` and `git`. Each command is its own module, so work packages add commands without touching each other's files.

| Command | Does | Work package |
|---|---|---|
| `init` | Creates the state directories and the files listed in 4.2, generates secrets, writes `.env` and the broker's password file. Changes nothing when run again. | 2 |
| `up`, `down`, `restart`, `ps`, `logs` | Wrap Compose for the active profiles. | 2 |
| `check` | Validates the Compose file and the Home Assistant configuration in the pinned image. | 2 |
| `version` | Prints the release that is checked out and the image versions. | 2 |
| `apply` | Validates `cave/heating.yaml`, and `cave/costs.yaml` against it where that file exists. If both are valid: stores them as the applied copies (and removes the costs' applied copy when `cave/costs.yaml` is gone), regenerates the dashboard from them, and tells Home Assistant to reload `cave_heating`, and `cave_costs` while costs are or were configured. If either is not: reports the errors and changes nothing. | 5, 27 |
| `bootstrap` | First-run setup of Home Assistant (section 8). | 6 |
| `demo` | Starts the stack with simulated devices. | 6 |
| `device-check` | Runs the device checks against a real, paired thermostat, holding it out of the controller's reach meanwhile, and reports pass or fail with timings (section 8). | 7 |
| `update`, `status` | Installs the newest release with rollback; shows what is installed, whether it is healthy, and whether `heating.yaml` has changes that were not applied. | 8 |
| `backup`, `restore` | Archives and restores the state. | 8 |
| `watch` | Run every five minutes by a timer: alerts through `CAVE_ALERT_URL` when the stack has been down for 15 minutes, and when it is back (4.5). | 11 |

Whatever needs Home Assistant's own Python packages runs inside the Home Assistant container, started by the corresponding `cave` command: the bootstrap and the dashboard generator in `tools/`, and the validator that ships with the integration.

### 4.5 Contracts between components

| Contract | Definition |
|---|---|
| Script token | `CAVE_DATA/homeassistant/.cave/token`, seen in the container as `/config/.cave/token`: one line holding a Home Assistant long-lived access token named `cave-scripts`, mode 0600. Created by `cave bootstrap`; read by `apply`, `device-check`, `update`, `status` and the end-to-end tests. |
| Healthy | Every container of the active profiles is running and its Docker health check passes; Home Assistant's own check needs its frontend to answer and the line "Home Assistant initialized" in its log, so it is not healthy while it is still starting. If the script token exists, additionally `GET http://127.0.0.1:8123/api/config` returns 200, reports `state` `RUNNING` and neither `recovery_mode` nor `safe_mode`, and its `components` list contains `cave_heating`, and also `cave_costs` while costs are configured (the applied copy `cave/.applied/costs.yaml` exists). Without the token, recovery mode cannot be told from normal operation. |
| Notifications from scripts | A call to `script.cave_notify` (section 6) over Home Assistant's REST API; if that script does not exist yet, `persistent_notification.create`. Always also a line in the system journal. An outcome of `update`, `backup` or `restore` whose message is a warning also goes out as an alert, below. |
| Alerts without Home Assistant | Only when `CAVE_ALERT_URL` (4.2) is set: an HTTP POST to it with a plain UTF-8 body and the title in a `Title` header (ntfy's format). The text holds the server's name, the command, what happened and the stack's state, in fixed words: no room, device or reading (section 10), never a command's own message. The URL, with any token in it, is never printed or logged, and goes to no proxy and after no redirect. A send takes at most 10 seconds and never changes a command's exit status. Sent by `cave watch` once when an incident (the stack not healthy or stopped, unless stopped on purpose; an interrupted update; a restore stopped half-way) has lasted 15 minutes, and once when the stack is healthy again; it takes no lock, says nothing while another command holds it, and remembers what it sent in `CAVE_DATA/.cave/watch.json`. Sent at once by `update`, `backup` and `restore` for each outcome whose message is a warning; one about the stack (an update left it not healthy or not running, a restore stopped half-way or did not get it running and healthy) delivered while the stack is not healthy counts as that incident's alert. When its memory cannot be written, the watch trusts nothing it remembered: it alerts an incident at once and at every run, saying so, and sends no all-clear; never fewer incident alerts. |
| Stopped on purpose | `CAVE_DATA/.cave/stopped.json`, written by `down`, by a restore or `--undo` with `--no-start`, and by `init` for a state directory it creates; removed by every start of the stack by `cave` (`up` once Compose has started it, a restore or `--undo` once it changes the state, the recovery). A command that refuses or fails before it changes anything leaves it as it was. It states an intent: a decision to leave a stack stopped or to stay silent about it also looks at whether anything of the stack runs. `status` shows it while the stack does not run; `cave watch` raises no alert for a stopped stack while it exists, and removes one that containers outlive by more than five minutes. Like the lock and `.cave/ops`, it is in no snapshot and no backup. |
| Home description | Edited file: `CAVE_DATA/homeassistant/cave/heating.yaml`. Applied copy: `cave/.applied/heating.yaml` next to it, written only through one shared function that validates first, used by `init`, `apply` and `demo`. `cave_heating` reads only the applied copy. The cost configuration, optional: edited file `cave/costs.yaml`, applied copy `cave/.applied/costs.yaml`, written by `apply` and `demo` only after it was validated against the `heating.yaml` applied with it, removed by `apply` when the edited file is gone. `cave_costs` reads only its applied copy and the room ids and names of the applied `heating.yaml`. |
| Validator | `python -m custom_components.cave_heating.validate <file>`, run in a one-off Home Assistant container with `/config` as the working directory, so it also works while Home Assistant is down. Exit status 0 means valid; otherwise the messages name the room and field. The cost configuration's: `python -m custom_components.cave_costs.validate <file> --heating <heating.yaml>` the same way, its messages naming the radiator, room or bill and the field; `cave update` runs it on the applied copies against a new release before it stops anything. |
| Paths in the Home Assistant container | `/config` is the state directory; the integrations are at `/config/custom_components/cave_heating` and `/config/custom_components/cave_costs`; `tools/` is at `/cave/tools`. |
| Lock | One lock file, `CAVE_DATA/.cave/lock`, held by `apply`, `bootstrap`, `update`, `backup` and `restore`, so they never overlap. Root and the service user both take it: it needs no write access, and root gives it (and `.cave`) to the owner of `CAVE_DATA`. `apply`, `bootstrap` and `backup` refuse while an update is interrupted or a restore stopped half-way. A command that finds it taken tries for two seconds before it refuses, so that `status` and `cave watch`, which read who holds it without taking it, never make a command refuse; the holder is named only while its process lives. |
| Heating dashboard | YAML mode, URL path `cave-heating`, file `/config/dashboards/heating.yaml`. |
| Home Assistant version | The image tag in `compose.yaml` and the hassfest image tag in the pipeline equal the `homeassistant` version locked in `uv.lock`. A check enforces it. |

## 5. Heating logic: `cave_heating`

### 5.1 Configuration

The description of the home is `cave/heating.yaml` in the state directory. Change it on the server and run `./cave apply`.

```yaml
version: 1
presence:                      # optional; someone is home if any of these says so
  - device_tracker.max_phone
away_delay: "00:30:00"
away_temperature: 16.0         # first-start value, see below
defaults:                      # for every room unless the room sets its own
  comfort_temperature: 21.0    # first-start values, see below
  eco_temperature: 17.5
  boost_temperature: 25.0
  boost_duration: "00:30:00"
  override_max: "06:00:00"
  window_open_delay: "00:01:00"
  window_close_delay: "00:02:00"
rooms:
  - id: living_room            # ASCII slug, fixes the entity IDs
    name: Wohnzimmer           # display name, also the Home Assistant area
    trvs:
      - entity: climate.wohnzimmer_heizung_fenster
        external_temperature: number.wohnzimmer_heizung_fenster_external_temperature_input
        settings:              # device settings the controller sets, see 5.5
          select.wohnzimmer_heizung_fenster_temperature_sensor_select: remote_temperature
          switch.wohnzimmer_heizung_fenster_open_window: "off"
      - entity: climate.wohnzimmer_heizung_tuer
        external_temperature: number.wohnzimmer_heizung_tuer_external_temperature_input
    temperature_sensor: sensor.wohnzimmer_temperature
    humidity_sensor: sensor.wohnzimmer_humidity
    windows:
      - binary_sensor.wohnzimmer_fenster_contact
    schedule: schedule.living_room_heating
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung      # a FRITZ!Smart Thermo 302
    window_open_delay: "00:05:00"
```

- Per room only `id`, `name` and one thermostat are required. A room without a schedule is at comfort whenever someone is home; without a room sensor it shows the average of its thermostats' own readings; without window contacts it has no window pause. An empty room list is valid.
- `presence` takes one entity or a list. A zone counts as home when its count is above zero, a person or device tracker when it is `home`, anything else when it is `on`.
- **Temperatures are adjusted in the UI, not in this file.** The comfort, eco and away values in the file are used only the first time an entity appears. After that the value set in the UI wins, and a differing value in the file is reported in the log on load.
- A thermostat may be marked `slow: true`. Thermostats from the FRITZ!Box integration are slow by default.
- A thermostat's `settings` block lists device settings for the controller to set, such as which temperature sensor the thermostat regulates on. The option names are those the device shows in Home Assistant; the pairing guide lists them per model.
- An optional `timing:` block overrides the timing values named in sections 5.4 and 5.5. The defaults suit real devices. The demo home sets them to seconds so that end-to-end tests finish quickly.
- `version` is the format of the file. A newer release keeps accepting every earlier version and converts it on load.

**How a change takes effect.** Home Assistant never reads the file you edit. `./cave apply` validates it completely, with messages that name the room and field, and only then stores it as the applied copy. The applied copy is the only file `cave_heating` loads, at start-up and on reload. An invalid edit therefore changes nothing: not now, and not after a restart or an update. Before an update is installed, the applied copy is checked against the new release (section 9). Entities named in the file that do not exist yet, because a device is not paired, are handled as in section 5.4; they never stop Home Assistant or the other rooms.

### 5.2 Entities

The integration sets every entity ID explicitly from the room `id`, so the IDs below are a contract for the dashboard, the tests and any later app. Unique IDs follow the scheme `<room id>_<key>`. The integration is represented by one config entry, which it creates itself the first time Home Assistant starts with `cave_heating:` in its configuration, so that each room is a device placed in its area.

Per room:

| Entity | Purpose |
|---|---|
| `climate.cave_<room>` | The room thermostat. Modes `heat` and `off`. Target in 0.5 K steps from 5 to 30 °C. Presets `comfort`, `eco`, `away`, `boost` and `none`. Attributes `reason`, `override_until` and `boost_until`. |
| `number.cave_<room>_comfort_temperature`, `number.cave_<room>_eco_temperature` | The two schedule temperatures, 5 to 30 °C in 0.5 K steps. |
| `button.cave_<room>_resume_schedule` | Ends a boost or override. |
| `binary_sensor.cave_<room>_window_open` | On while the window pause is in effect. |
| `binary_sensor.cave_<room>_problem` | On when something needs attention. The attribute `thermostats` maps each thermostat to `ok`, `pending`, `unresponsive`, `blocked`, `held`, `unavailable` or `missing`; the attribute `messages` lists what is wrong in words. |
| `sensor.cave_<room>_reason` | Why the room is at its current target: one of the reasons in section 5.3. |

Once for the home:

| Entity | Purpose |
|---|---|
| `select.cave_home_mode` | `auto` (normal), `away` (forced setback, for holidays), `off` (summer). |
| `number.cave_away_temperature` | Setback temperature for the whole home. |
| `binary_sensor.cave_home_occupied` | Presence after the away delay has been applied. |

Services: `cave_heating.boost` (optional duration and temperature) and `cave_heating.resume_schedule`, both called on room thermostats `climate.cave_<room>`, chosen by entity, device or area; a target that is not a room thermostat is refused with a message, not ignored. `cave_heating.reload`, which reads the applied copy again; and `cave_heating.hold` and `cave_heating.release`, which take the thermostat's `entity_id`, and for `hold` an optional duration, described in section 5.5. Entity names ship in English and German.

### 5.3 What a room does

The first matching row wins.

| # | Condition | Radiators | Reason |
|---|---|---|---|
| 1 | Home mode is `off` | Off | `summer` |
| 2 | The room is switched `off` | Off | `room_off` |
| 3 | The window pause is in effect | Off | `window` |
| 4 | A boost or an override is active; if both were set, the later one | Boost temperature, or the chosen temperature | `boost` or `override` |
| 5 | Away: home mode is `away`, or presence reports nobody home for longer than the away delay | Away temperature | `away` |
| 6 | The schedule is on, or the room has no schedule | Comfort temperature | `comfort` |
| 7 | The schedule is off | Eco temperature | `eco` |

The room's target and preset always show the outcome of rows 4 to 7, also while the radiators are off, so the room returns to it when the pause ends.

**Window pause.** It starts when any contact has been open for the room's open delay and ends when all have been closed for the close delay.

**Boost** starts with the preset `boost` or the service and ends after its duration. Its clock keeps running during a window pause.

**Override** starts when a temperature is set by hand in the UI, when one of the presets `comfort`, `eco` or `away` is chosen by hand, or when a thermostat's dial is turned. The latest hand action replaces an earlier boost or override. An override ends at the earliest of:

- `override_max` after it was set;
- the next change of the room's schedule; for an override set while the home was away, the first schedule change after someone is home again, so the flat can be pre-heated from the phone;
- home mode being switched to `away` or `off` by hand;
- the room being switched `off`;
- resuming the schedule: the button, the service, or the preset `none`.

A boost ends on the last three as well. Switching the home mode to `away` or `off` by hand, or the room `off`, also discards dial changes that are still being collected (section 5.5).

Becoming away through presence does **not** cancel a boost or override, because phones drop off the Wi-Fi when they sleep. The cost is bounded by the rules above.

**Hand actions while the radiators are off.** While home mode is `off` or the room is switched `off`, setting a temperature or preset is refused with a message saying why. During a window pause it is accepted and takes effect when the pause ends.

### 5.4 Inputs that are missing, unknown or unavailable

The rule is to fail warm.

| Input | Treated as |
|---|---|
| Window contact | Closed. If it was open when it went silent, or when its entity was removed, the pause continues for `window_unavailable_grace` (30 minutes) and then ends, and the room's problem sensor turns on. Zigbee2MQTT declares a battery device unavailable only after 25 hours without a message, so a contact whose battery dies while the window is open can keep the room off for about a day. The "window left open" notification of section 6 comes long before that. |
| Presence | Home. An entity that becomes unavailable keeps its last reading for `presence_unavailable_grace` (30 minutes) and counts as home after that; without a last reading it counts as home at once. |
| Schedule | On, so the room is at comfort. |
| Room temperature sensor, also when it is stale | The room shows the average of its thermostats' own readings, and the temperature feed stops. |
| Humidity sensor | Not shown. |
| A thermostat | Skipped and brought in line when it returns. If no thermostat of a room is available, the room entity is unavailable. |
| A configured entity that does not exist | As unavailable, with the problem sensor on and a repair notice naming it. |

The room sensor counts as stale when its device has not been heard from for `sensor_stale` (3 hours). Home Assistant does not record a repeated identical value as a new report, so in a steady room the temperature, humidity and battery entities can all look silent although the sensor sends its values every hour. What counts is therefore, where the device has it, the value of Zigbee2MQTT's `last_seen` sensor: the time Zigbee2MQTT last heard the device, which changes with every message. It is taken at most as late as Home Assistant received it, and it is not moved by a restart, after which Home Assistant writes every entity again. Without a value of `last_seen`, the newest report of any entity of the device counts. Zigbee2MQTT enables the `last_seen` sensor of every device it discovers, through `device_options` in `compose.yaml`; `cave_heating` enables that of a room sensor which Home Assistant registered disabled before, which makes Home Assistant reload its MQTT integration once, about 30 seconds later. During that reload every MQTT entity is briefly unavailable and then unknown until Zigbee2MQTT sends the states again, and the rules above apply to it as to any short outage. A thermostat's own reading and FRITZ! devices are not judged by age: a thermostat is used while it is available.

### 5.5 How thermostats are driven

Timing names in `code font` are keys of the `timing:` block with the defaults given.

- **What is wanted from a thermostat** is either *off*, or *heat at a target*. The target is rounded to the thermostat's step, half up, and clamped to its minimum and maximum before it is sent and before it is compared. The step is the thermostat's `target_temp_step`; where it has none, as with FRITZ!, its precision; otherwise 0.5 K.
- **Commands.** Heat is one `climate.set_temperature` call with the target, including `hvac_mode: heat` when the thermostat is not in `heat` already. The mode is never set to `heat` on its own, because a FRITZ! thermostat would then apply the FRITZ!Box's own temperatures. Off is `climate.set_hvac_mode` with `off` where the thermostat has that mode, otherwise its minimum temperature.
- **When a command is sent.** When what is wanted changes. And when a thermostat reports something other than what is wanted, no command for it is waiting for confirmation, and the report is not a hand change. Never otherwise: nothing is sent to a thermostat that already matches. Changes within `debounce` (2 seconds) are sent once.
- **Confirmation.** The targets sent to a thermostat and not yet reported back form a queue. A report whose target has changed and equals a queued target removes the queue up to and including the first such entry. Heat is confirmed when the thermostat reports the mode `heat` (or its only heating mode) and the wanted target and the queue is empty; off is confirmed by the mode `off`, or by the minimum target where there is no such mode. If the thermostat matches what is wanted while entries remain, the command stays pending, and the queue is dropped when the confirmation timeout passes with the thermostat still matching. When a report removes the last queued target and the thermostat does not match what is wanted, it is corrected at once, unless the only difference is the mode and the command still pending sets the mode that would make it match; then that command's confirmation is awaited as usual. If confirmation does not arrive within `confirm_timeout` (5 minutes; `confirm_timeout_slow`, 20 minutes, for slow thermostats), the command is resent, at most `resend_attempts` (3) times. After that the thermostat is `unresponsive`, the problem sensor turns on, a repair notice is raised, and it is retried every `retry_interval` (30 minutes).
- **Refused commands.** If Home Assistant rejects a command — the FRITZ!Box does while its summer or holiday mode or the key lock is active — the thermostat is `blocked`. It is not resent into; it is tried again every `retry_interval`, or sooner when its availability, mode or target changes. A change of a blocked thermostat's target or mode is never adopted as a hand change; it is the trigger to try again.
- **Changes made on the thermostat.** A report is a hand change only if all of this holds: the thermostat is in a heating mode; its reported target has changed compared with its previous report; and the new target is neither the wanted one, nor a queued target, nor the target it last confirmed. A report that removes entries from the queue is not a hand change, so a late report of an earlier command never counts. Hand changes are collected per room: `manual_settle` (45 seconds) after the last one, the target of the thermostat that changed last becomes the room's override, and the room's other thermostats are brought to it. Turning a dial through intermediate values, or two dials at nearly the same time, therefore produces one override and one round of commands. Only the target is adopted; a thermostat that changes its mode on its own is put back. Nothing is adopted while the radiators are off (rows 1 to 3). Hand changes that are still being collected are discarded when the thermostat is held, when the room is switched off, and when the home mode is switched to `away` or `off` by hand; a held thermostat is never the source of an adopted target. For `confirm_timeout` after a start, after a thermostat returns from being unavailable, and after a hold is released, no report from that thermostat is a hand change; this window is `confirm_timeout` for every thermostat, slow ones included. In all these cases a differing thermostat is corrected.
- **Command budget.** At most `command_budget_per_hour` (20) mode and target commands go to one thermostat within an hour. Beyond that they are held until the hour has passed, and the problem sensor turns on. This bounds battery use if a device and the controller ever disagree persistently. The budget limits the rate, not the total: a thermostat whose budget is used up in `budget_exhausted_hours` (3) hours in a row is treated as unresponsive. It is then tried again only every `retry_interval`, and a repair notice is raised. The temperature feed and the device settings are not counted; both are limited by their own rules.
- **Room temperature to the thermostat.** Where a thermostat lists an `external_temperature` input, the room sensor's reading is written to it when it has changed by `feed_threshold` (0.2 K) and `feed_min_interval` (10 minutes) have passed since the last write, and in any case after `feed_max_interval` (25 minutes; Bosch requires a value at least every 30). The feed stops while home mode is `off`, while the room is switched `off`, and while the room sensor is unavailable or stale; the thermostat then falls back to its own sensor by itself. It continues during a window pause. When it starts again it writes at once, unless the last write was less than `feed_min_interval` ago; then the normal rule applies. Only a missing or unavailable input keeps the feed from writing; an input without a value yet is written.
- **Device settings.** Each entry of a thermostat's `settings` block is written once, if the entity's state differs from it, at three moments: when the configuration is loaded; when the thermostat returns from being unavailable; and `confirm_timeout` after the feed has started again. An entity that exists and is available but has no value yet is writable, and differs from every configured value. An entry whose entity is missing or unavailable at one of the three moments is written once as soon as the entity is available. Settings are not watched in between and not resent, so a setting the device changes by itself — a Sonoff switches its sensor selection when the room temperature stops arriving — is never fought. A setting that Home Assistant refuses, for example because the option name is wrong, is reported through the problem sensor.
- **Hold.** While a thermostat is held through `cave_heating.hold`, the controller sends it nothing and adopts nothing from it, and it shows as `held`. The hold ends with `cave_heating.release`, or by itself after its duration, 15 minutes unless another is given, so a check that crashes cannot leave a thermostat outside the controller. A hold lasts at most four hours; a duration of zero is refused. `cave device-check` uses this to test a real thermostat without the controller reacting.
- **Start-up.** Room state (mode, override, boost end time, temperatures) is restored, and so are whether each room's window pause is in effect, since when nobody has been home, and the schedule state under which an override was set. A restored window pause ends by the normal rule once the contact reports. A restored window pause whose contact does not exist yet, or is first heard from as unavailable, is treated like one whose contact went silent while open: it continues for `window_unavailable_grace`, and ends by the normal rule once the contact reports. Nothing is sent to any thermostat before Home Assistant has finished starting. A restart then sends nothing to a thermostat that is where it should be, whatever state the room is in. Nothing is sent to a thermostat that already matches, and nothing is sent until the thermostat is available. If the applied copy is missing or invalid, the integration loads without rooms and raises a repair notice; it never prevents Home Assistant from starting.
- **Reload.** The applied copy is read and validated again. If it is invalid, the running configuration stays in effect and a repair notice is raised.

### 5.6 One brain

Two schedulers fight each other, and device-side automatic functions look like hand changes. So the devices are reduced to what must work without the server: frost protection, the periodic valve exercise, the display and the dial.

| Device | Kept off or neutral | How |
|---|---|---|
| Sonoff TRV Gen2 and TRVZB | On-device schedule; on-device open-window detection; the internal sensor as regulation input where a room sensor exists | The controller holds the mode at `heat`; `settings` entries for the window detection switch and the sensor selection |
| Bosch Thermostat II | On-device schedule; on-device window detection | The controller holds the mode at `heat`; a `settings` entry for the window detection |
| FRITZ!Smart Thermo 302 | The FRITZ!Box timetable | Set up once in the FRITZ!Box so that it does not change the temperature during the day. Its own window detection may stay on in rooms without a contact. |

The pairing guide gives the exact entries per model. A FRITZ! dial turned all the way down reports the mode `off`, which the controller undoes; a room is switched off in the UI instead. What a FRITZ!Box timetable has to look like to stay neutral is confirmed on real hardware (section 12).

## 6. Web UI

- **Home Assistant frontend** on port 8123: its own overview dashboards, device pages, history and settings.
- **Heating dashboard** at `/cave-heating`, generated from the applied `heating.yaml` by `./cave apply`, so it cannot drift from the room configuration. One card per room with target, preset, resume button, temperature and humidity history, window state and the reason; a header with home mode, away temperature and who is home; a maintenance view with the battery levels of all battery-powered devices, unavailable devices and each room's problem sensor. It uses built-in cards only, so there is no third-party frontend code.
- **The garage door's card**, generated by `./cave apply` when a garage door is configured (section 13): its state, opening, closing where section 13 allows it, the switch for arrival opening and the door's problem sensor.
- **The cooling card**, generated by `./cave apply` for each cooled room when one is configured (section 14): the room's temperature, the cooling target, whether the unit cools and why, the resume button and the problem sensor.
- **The costs view**, generated by `./cave apply` when costs are configured (section 15): heating and cooling costs per period and per room, each figure marked as billed, read or estimated, the form for the allocators' readings, and the "what if" calculator.
- **Schedules** are edited under Settings → Devices & services → Helpers, on a weekly calendar.
- **Zigbee2MQTT's own web UI** on port 8080 is used for pairing and firmware updates.
- **Notifications** for a low battery, a device that has gone silent, a window left open, high humidity (a prompt to air the room), a room's problem sensor, and the result of each self-update and backup. All go through one script, `script.cave_notify` (fields `title` and `message`), which always creates a persistent notification in the UI and also calls the notify action whose full name (for example `notify.mobile_app_pixel_8`) is stored in the helper `input_text.cave_notify_service`; an empty helper means no phone. The helper has no `initial` value, so what the user enters survives restarts and updates.

## 7. Phone apps and remote access

- **Apps:** the official Home Assistant apps for Android and iOS are free and open source. They show the same dashboards and deliver notifications.
- **Presence:** the FRITZ!Box knows which phones are on the Wi-Fi. The "FRITZ!Box Tools" integration exposes each as a device tracker, entirely locally; the trackers for the household's phones are enabled once and listed under `presence`. The apps can report location too, but outside the home that only reaches the server while the phone is connected to the VPN.
- **Remote access without a cloud:** the WireGuard VPN built into the FRITZ!Box. The phone connects to the VPN and the app uses the same address as at home. With a plain `http://` address the app's connection security level must allow it over the VPN: on Android "Most secure" with "VPN connected" as home network, on iOS "Less secure", because iOS recognises the home network only by its Wi-Fi name. Connections where the provider gives no public IPv4 address (DS-Lite) need IPv6 on the phone's side.
- **Push notifications** to a phone outside the home travel through Apple's or Google's push service. This is the one place the internet is involved, and nothing depends on it.
- **A custom app later:** Home Assistant exposes a documented WebSocket and REST API with token authentication. The entities and services in section 5.2 are the stable contract; a custom app would be another client of that API and needs no change on the server.

## 8. Simulated devices and testing

No hardware is needed to develop or test, and the same simulators power a demo mode in which the complete UI can be explored before buying anything.

**Simulators** (`sim/`):

- A **Zigbee2MQTT stand-in** that publishes, over MQTT, the same discovery and state messages Zigbee2MQTT publishes for the TRV-ZBT, TRVZB, BTH-RA, SNZB-02P and SNZB-04P, including the settings entities of section 5.6, and reacts to the same commands. Models are described as data, so a further model is mostly a new description.
- A **fake FRITZ!Box** that implements the session login and the smart-home HTTP API used by Home Assistant's integration, with FRITZ!Smart Thermo 302 devices. Whether a new setpoint is reported at once or only after a delay is configurable, because which of the two a real FRITZ!Box does is not yet confirmed.
- A **simulated Shelly 1 Gen4** that answers Home Assistant's Shelly integration as the device does, with a model of the garage door behind it: the opener's sequence of open, stop, close, stop, the travel time, the contact and the ways it can be wrong, a door that is locked, and the remote that the Shelly does not see (work package 21).
- A **simulated Midea PortaSplit** that answers Home Assistant's Midea integration on the local network as the unit does: discovery, the encrypted connection with its token and key, the air conditioner's messages and the changes it pushes, with a model of the unit behind it: its own regulation, the compressor's protection delay, the remote that the system sees only as a report, and the ways it can be wrong (work package 24).
- A simple **room model**, so temperatures move when a valve opens or a window is opened, and a small **control API** for tests and demos: open a window, change a temperature, turn a dial, take a device offline.
- A **demo home** used by the simulators, the demo configuration and the end-to-end tests, with timings set to seconds.

**First-run setup.** `cave bootstrap` creates Home Assistant's owner account, sets up the MQTT and FRITZ! integrations, creates a schedule helper with a default timetable for every room that names one, and stores the script token. Running it again changes nothing.

**Test levels:**

| Level | Proves | Runs | Work package |
|---|---|---|---|
| Unit | The decision table in 5.3 and the rules in 5.4 and 5.5, with simulated time. The `cave` commands, with `docker` and `git` replaced by fakes. | Locally and in CI, seconds | 2, 4, 5, 7, 8 |
| Device integration, in-process | Every recommended device through Home Assistant's real MQTT and FRITZ! integrations, fed by the simulators, with `cave_heating` on top: each capability the controller uses on each device, each device's own quirks including both FRITZ! reporting behaviours, and rooms built from each device. The results appear as a device-by-capability matrix in every pipeline run. | Locally and in CI, about two minutes | 7; the simulators' own acceptance tests in 3 |
| Stack | The Compose file and configuration are valid and Home Assistant boots healthy in the pinned image | CI | 2 |
| End-to-end | The complete stack with simulated devices: first-run setup, then scenarios across both device families — schedule, window pause, away, boost, room-sensor feed, slow thermostat, offline device | CI, a few minutes | 6 |
| Browser | The heating dashboard loads in a browser with no error cards; a screenshot is kept | CI | 9 |
| Real hardware | `cave device-check` asks a real, paired thermostat the same questions as the device integration tests and measures how long it takes to answer | On the server, on demand | 7 |

**Limit of this approach:** the simulators are models built from documentation and source code. Once devices are bought, `cave device-check` runs the device checks against each real thermostat, and a hardware acceptance checklist covers what only a person can verify — pairing, radio range, coordinator attachment, FRITZ!Box presence, and the open points of section 12. The checklist includes recording the real devices' messages into the simulator fixtures, so the simulators converge on reality.

## 9. CI/CD

```mermaid
flowchart LR
  pr["Pull request"] --> checks["lint → tests → hassfest → stack → end-to-end"]
  checks --> review["Review by an Opus-class model or better"]
  review --> merge["Squash merge to main"]
  merge --> main["Same checks on main"]
  main --> rel["Tag and GitHub Release"]
  rel -. "pulled at night by the server" .-> pre["Before touching anything:<br/>pull images, validate with the new release"]
  pre --> upd["Stop → snapshot → check out → start → health check"]
  upd -- "unhealthy" --> rb["Restore snapshot and previous release, notify"]
```

- **One pipeline** in GitHub Actions. Checks: Ruff, mypy, yamllint, ShellCheck and actionlint; the unit tests and the device integration tests; hassfest; the simulator image; the stack check; the end-to-end test.
- **Release:** when the pipeline passes on `main`, it creates a tag `vYYYY.MM.DD.N` and a GitHub Release with generated notes.
- **Deployment:** a systemd timer on the server runs `cave update` at night. Holding the lock, it fetches tags and looks for a newer release. Then, in this order:
  1. *Before anything is touched.* It checks that the running stack is healthy and does not update an unhealthy one. It exports the new release into a temporary directory, pulls the new images named there, and validates both the Home Assistant configuration and the applied `heating.yaml` with the new release in the new image. A failure here costs no downtime.
  2. *The switch.* It stops the stack, takes a snapshot of the state, which is consistent because nothing is writing, checks out the release, starts the stack, and waits for it to be healthy as defined in 4.5.
  3. *If the switch fails.* It stops the stack, restores the snapshot and the previous release, and starts that. If even that is not healthy, it leaves the previous release running and says so.

  Every outcome is reported as a notification. A release that failed is remembered and not tried again until a newer one appears or `cave update --force` is run. `CAVE_AUTO_UPDATE=0` switches to manual updates.
- **Upgrades:** Dependabot proposes new versions of the Python packages, Actions and the other container images weekly. The Home Assistant image is excluded from Dependabot: it must match the Home Assistant version the tests run against (4.5), so both are raised together in one pull request, and every level of testing then runs against the same Home Assistant.
- **Rules:** no direct pushes to `main` after the bootstrap commit. Every change is a pull request with a green pipeline and a review by an Opus-class model or better, then a squash merge. The repository is public since 23 November 2026, so GitHub offers branch protection and rulesets for it, but none is set up: these rules are conventions followed by whoever works on the repository, not something GitHub enforces. (While the repository was private, the free plan offered neither.)

## 10. Security and privacy

- No port is opened to the internet. Remote access is through the FRITZ!Box VPN.
- The MQTT broker requires a password and listens only on localhost and the internal Compose network. The Zigbee2MQTT UI requires a token.
- Secrets are generated on the server and never committed: `.env` and the state directory are outside version control. On the development machine a hook scans commits and pushes for secrets.
- Supply chain: pinned image versions, Actions pinned to commit hashes, workflow tokens with the minimum permissions. The server reads the public repository over HTTPS and holds no key for it; it installs only release tags whose commit is on `main`.
- Apart from the air conditioner, no vendor cloud is involved, and device data stays in the home. The air conditioner's key is fetched from Midea's cloud once when the unit is added, and the unit's own Wi-Fi module keeps its connection to Midea's cloud unless the owner blocks it (section 14).
- Whoever can log in to Home Assistant can open the garage door. Home Assistant is reachable on the home network and through the VPN only. The Shelly's own web page gets a password, and its cloud connection stays off (section 13).
- The air conditioner's local token and key are stored in Home Assistant's state and therefore in every backup: whoever has them and reaches the unit on the network controls it. They are never printed, and Home Assistant's diagnostics leave them out. The unit itself keeps the connection to Midea's cloud that its Wi-Fi module was built for, unless the owner decides otherwise (sections 14.1 and 14.6).
- The allocators' readings, the heating bill and the prices are the household's data and stay on the server. If the allocators are ever received by radio (section 15.3), a receiver picks up every allocator and meter in range, the neighbours' too; everything that is not the flat's own is discarded unread: never logged, stored or shown. If the monthly information is ever read from the mailbox (section 15.3), the mailbox's login is stored in Home Assistant's state and therefore in every backup, as the air conditioner's key is, and only the provider's messages are searched for.

## 11. Operations and extension points

**Installing:** provision the host with `scripts/provision-host.sh`, clone the repository, run `./cave init`, add the FRITZ!Box credentials and the coordinator address to `.env`, then `./cave up` and `./cave bootstrap`. Pair the devices, describe the rooms in `cave/heating.yaml`, and run `./cave apply`.

**Backup:** `cave backup` runs nightly. It archives `CAVE_DATA` and `.env` without stopping anything, using the database's own online backup so the copy is consistent, keeps a set number of archives, and can copy them to a second location such as storage attached to the FRITZ!Box. `cave restore` is the documented way back, including onto a new server.

**Later additions, none of which changes the architecture:**

| Addition | How |
|---|---|
| Underfloor heating | Relays on the manifold through Home Assistant; `cave_heating` gains an on/off actuator type next to thermostats. |
| Room-sensor regulation for thermostats without an input, such as FRITZ! | A slow, bounded correction of the setpoint in `cave_heating`. |
| Boiler or heat pump | Local bus adapters that speak MQTT, such as ebusd for Vaillant or EMS-ESP for Bosch and Buderus. |
| Anything else | Home Assistant's own integrations, added in its UI. |
| Custom phone app | A client of Home Assistant's API (section 7). |

## 12. Risks and open points

| Risk | Mitigation |
|---|---|
| Simulators differ from real devices | `cave device-check` on each real thermostat; the hardware acceptance checklist; recording real messages into the fixtures. Until hardware arrives, "connects to" means proven against the simulators and Home Assistant's own integrations. |
| Not confirmed without hardware: whether the FRITZ!Box reports a new setpoint before the valve has it; what a neutral FRITZ!Box timetable looks like; what the FRITZ!Box reports during its own window detection; whether and when a Sonoff switches away from the external temperature, and whether it returns by itself when the feed resumes; what a Sonoff reports while its own frost protection is heating | Listed on the hardware acceptance checklist. The fake FRITZ!Box supports both reporting behaviours, and the controller is tested against both. Device settings are written again after the feed resumes, which covers a Sonoff that does not return by itself. |
| The Sonoff TRV Gen2 is three months old | Buy one or two first. The TRVZB and the FRITZ!Smart Thermo 302 are tested alternatives. |
| Adopting changes made on a thermostat is the most delicate rule | Only a changed report that matches nothing the controller sent counts; anything else that differs is corrected; the command budget bounds the damage if a device behaves unexpectedly. |
| A release changes the format of `heating.yaml` | The file carries a version, every earlier version stays accepted, and the update checks the applied copy against the new release before it stops anything. |
| A Home Assistant upgrade breaks `cave_heating` | Pinned versions; every upgrade runs the full pipeline against one Home Assistant version. If the integration fails at home, the thermostats remain directly controllable in Home Assistant. |
| A rollback after Home Assistant has migrated its database | The snapshot taken with the stack stopped is restored together with the previous release. |
| Zigbee range in concrete buildings | Network-attached coordinator placed centrally; relay plugs; FRITZ! thermostats as the alternative. |
| First-run setup relies on Home Assistant's onboarding and config-flow endpoints, which are not a formal public API | Exercised by the end-to-end test on every upgrade. |
| Not confirmed without the hardware, for the garage door: the opener's terminals and what its 24 V output delivers; what a Shelly 1 Gen4 reports and does when power returns; how quickly Home Assistant sees the contact; whether the Wi-Fi reaches the garage; whether the door has a light barrier; whether the phone reports the car connection in time | The guide gives each statement with its source; the hardware acceptance checklist has the checks on the real door; arrival opening is off until the owner has done them, and the door counts as having no light barrier until checked (sections 13.3 and 13.4). |
| Midea stops issuing the token and key that a PortaSplit needs for local control | A unit that is set up keeps working: the token and key do not expire and are in every backup. Only adding the unit again, after a factory reset or on a new account, would need the cloud. The way without any cloud is an ESPHome board in place of the unit's Wi-Fi module (section 14.1). |
| Home Assistant's Midea integration is young (since 2026.8) and has open issues for the PortaSplit | The simulated PortaSplit, device tests at the pinned version, one command at a time (C10), the hardware acceptance checklist, and the next Home Assistant upgrade. If the real unit fails with it, Midea Smart AC is the fallback, with the work its installation needs (section 14.1). |
| Not confirmed without the unit, for cooling: what it does when power returns; what it reports when its water tank is full or its compressor protection holds a start; the temperature step it accepts; how quickly a change at the remote reaches Home Assistant; how its own temperature reading compares with the room | The simulated unit makes each configurable; the checklist of work package 26 has the checks on the real unit (section 14.2). |
| A cost figure is taken for more than it is: the estimate for exact, a rough or provisional price for the billed one, the PortaSplit's energy reading for a measurement | Every figure carries its kind, in a stated order (K2); the estimate only distributes what was read; units are shown before any euro exists; the cooling's reading, whose decoding format is not known to be right at either Home Assistant version, is labelled unverified until the checklist has compared it with a meter (section 15.5). |
| Receiving the allocators by radio may be prohibited (§ 5 TDDDG) | Not built unless the owner decides it, knowing the open legal question (section 15.3). Reading the display, prompted by a phone notification, is the default. |
| GitHub Actions minutes | Free on GitHub's runners since the repository is public (23 November 2026); until then the free plan's 2,000 minutes of a private repository applied. The pipeline is kept short and superseded runs on pull requests are cancelled, which buys time now rather than money. |

## 13. Garage door

Added on 30 November 2026 by the owner's decision. Work packages 21 to 23 build it; until they are merged, nothing of this section exists.

### 13.1 Hardware and path

The opener is a Hörmann SupraMatic E of series 2. It has a radio remote and terminals for an external push-button, and no interface of its own. A Shelly 1 Gen4 is wired to it as that push-button: its relay, which is potential-free, closes the opener's impulse input for a second. A wired reed contact on the Shelly's own input says whether the door is closed. The Shelly joins the home Wi-Fi, and Home Assistant's Shelly integration reaches it on the home network. Shelly's cloud is not used. The remote and the wall button keep working, also while the server is down (R9).

The contact is wired so that it fails to the safe side: its circuit is closed while the door is closed, so a broken wire reads as not closed, and the Shelly's input is not inverted.

The following is the owner's research of 29 November 2026 and is not confirmed here: the impulse between the opener's terminals 20 and 21; 24 V DC at terminal 5 against 20; that this output can power the Shelly, whose range for direct current begins at 24 V (an older Hörmann manual gives about 24 V and at most 100 mA); and the polarity at the Shelly. The guide of work package 23 gives each with its source in Hörmann's and Shelly's documentation, and the hardware acceptance checklist has the checks on the real door. An opener's own automatic closing, if it has one, stays switched off. Hörmann's option board UAP 1, which would give separate commands for open and close and signals for both end positions, was not chosen: it costs several times as much. It stays possible later.

### 13.2 What the system can know

There is one contact, so the system knows two states: closed, and not closed. Not closed means open, stopped on the way, or moving. With each impulse the opener takes the next step of open, stop, close, stop. An impulse to a closed door opens it. What an impulse does to a door that is not closed depends on what the door did last, and the system knows that only if it sent the last impulse itself: the remote and the wall button are invisible to it.

The contact can be wrong: a reed that sticks, a magnet that has shifted. A wrong contact turns a command into its opposite: if it says closed while the door is open, an impulse meant to open closes the door. The system cannot see that before the impulse. It sees it after (G2), and then stops; what protects a person or a car in that one movement is the opener's own force limit, which the checklist tries.

### 13.3 Rules

| ID | Rule |
|---|---|
| G1 | **One impulse per command.** After an impulse the system sent or tried to send, there is no further impulse for the travel time, a configured value, whoever asks: a send that failed or was not answered counts as sent. A command that is refused is refused, not kept for later. No command is repeated by the system. |
| G2 | **The contact decides, and a contact that disagrees stops everything.** Opening is carried out for a closed door only, closing for a door that is not closed only; any other command sends no impulse. After an impulse the contact has to do what the command expects: leave closed within a few seconds after opening, be closed after the travel time after closing. If it does not (the door is locked by its bar, it was moving and the impulse stopped it, or the contact is wrong), or if the contact cannot be read when the check is due, the door's problem sensor goes on and the system says so in a notification. While the problem stands, no command is carried out and the arrival rule does not open, until a person has looked at the door and cleared the problem. |
| G3 | **Never closes by itself.** No automation, timer or away rule of this system closes the door. Closing is always the command of a person, and is offered only under G9. |
| G4 | **Opens by itself only on arrival.** The one case in which the system sends an impulse without a person's command is the arrival rule of 13.4. |
| G5 | **No state, no impulse.** While the contact's state is not known (the Shelly cannot be reached, the state is unknown, or Home Assistant has started and has no report yet), the system sends no impulse at all. |
| G6 | **A start sends nothing, and waits.** A start or restart of Home Assistant, of the stack or of the Shelly, an update, a rollback and a restore send no impulse, and nothing that was asked for before is carried out afterwards. After every start, and after every time the Shelly became reachable again, the system sends no impulse for one travel time, because it cannot know what happened meanwhile. |
| G7 | **The Shelly does nothing of its own, and the system notices when it does.** Preconditions, set by the owner before the Shelly touches the opener: the input is a switch input, not inverted and detached from the relay; the relay is off when power returns and switches off by itself after one second; the device has no schedule, script or action; its access point, its control over Bluetooth and Matter are off; its web page has a password. Home Assistant shows none of these settings, so the system judges by behaviour: a relay that is on without the system's command, or on for longer than a few seconds, raises the problem sensor as in G2. After each impulse the system also sends the relay's off itself. |
| G8 | **It says what it did.** Through `script.cave_notify` (section 6): the door was opened by the arrival rule; an arrival for which every condition held did not open the door, with the reason (a problem, an unknown contact, a running travel time, the repeat lock); a command did not do what it should (G2); the door has not been closed for longer than a configured time (10 minutes unless configured), once per opening, counted from when the contact left closed, also across a restart; the Shelly has not been reachable for longer than a configured time; the problem sensor. No notification carries a button that moves the door. |
| G9 | **Without sight, only with a light barrier.** Hörmann's documentation requires an additional light barrier for operating the door without sight of it; the guide quotes it with its source. The configuration says whether the door has one, and unless it says so, it has none. With a light barrier, which the checklist verifies on the real door, closing by command is offered and the phone's location may be the arrival entity. Without one: closing is not offered. Opening by command is for a person who sees the door: the card says so, and the command is carried out only while at least one phone named in the configuration is at home, so that the door is not opened by command while nobody of the household is there. It is not tied to the phone of the person who gives the command: a wall tablet and a household member without a named phone can open while someone's phone is at home, and so can anyone through the VPN in that time. A phone whose state is unknown or unavailable is not at home, and the card says why a command was refused. The arrival rule is available only if the owner has accepted that in the configuration, by a key of its own. And both, the phone at home and the arrival, are taken only from entities that cannot be the phone's location: a device tracker whose source is the router, which is what the FRITZ!Box's tracker is, or the helper for the phone app's Wi-Fi connection as the guide defines it. Everything else is refused, a person entity included, because it falls back to the location when the router does not see the phone. |

The owner decided on 30 November 2026, not knowing yet whether the door has a light barrier: it counts as having none until checked, and arrival opening without one is accepted for an arrival by home Wi-Fi. What follows from that decision, and was put to the owner the same day: the door can open on arrival, and on a command given at home, without anyone seeing it, since being on the home Wi-Fi is not seeing the door; a stop in front of the house that is long enough for the phone to join the Wi-Fi opens the door even if the car then drives on, the owner is told by the notification, and without a light barrier the system cannot close it again; a phone counts as at home for some minutes after it has left, because the FRITZ!Box reports it late and the phone app cannot report at all once it is off the Wi-Fi; and with a contact that wrongly says closed, one such impulse closes an open door, with the opener's force limit as the only protection (13.2). The checklist records where the phone joins the Wi-Fi compared with where the door comes into view, and tries a drive past the house.

### 13.4 The arrival rule

The door opens by itself after the arrival entity has changed to home (or on), if all of this holds. The system decides once, at the end of a short settle time after that change (30 seconds unless configured), which gives the phone time to report; whatever becomes true after that opens nothing.

- Arrival opening is switched on. It is a switch on the dashboard, off after the install. The system stores it at every change, not only at Home Assistant's own intervals, so that a switch turned off stays off across a power cut. Its value is not part of what a restore brings back: after a restore it is off, and so it is whenever the stored value cannot be read. The owner switches it on after the hardware acceptance checklist for the door.
- The running system saw the arrival entity away for at least a configured time before (10 minutes unless configured), by the server's clock. A state restored at a start, a change from unknown or unavailable, and a short drop do not count.
- At least one condition entity is named in the configuration, for example the phone app's sensor that says the phone is connected to the car, and every one of them is on. An old report must not count: a car connection that was true when the phone left and was never corrected proves nothing. But a round trip in which the phone stayed connected to the car has to open, and the phone may not report again what has not changed. What the phone apps send in that case is not known here. Work package 22 finds it out at the apps' source or documentation, decides what makes a condition count as current, writes it here, and tests a stale condition, a round trip and both orders in which the arrival and the condition can reach the server. If both cannot be had, the first wins: a stale condition does not open the door, even if a round trip then does not open it either.
- The arrival entity is still home at the end of the settle time.
- The contact says closed (G5), the door has no problem (G2, G7), and no travel time is running (G1, G6).
- The rule has not opened the door within a configured time before (30 minutes unless configured).
- If the arrival entity comes from the phone's location, which G9 allows with a light barrier only: the fix is at least as accurate as a configured bound, because Home Assistant counts a poor fix near the home as home.

Then the system sends one impulse (G1) and a notification, always. What follows is G2.

Which entity the arrival is, is the owner's choice among: the FRITZ!Box's tracker of the phone (section 7), which needs FRITZ!Box Tools to be set up and nothing on the phone, and is asked every 30 seconds; the phone app's connection to the home Wi-Fi, through the helper the guide defines; both work with the internet unplugged and reach as far as the Wi-Fi does. Or the phone's zone from its location, which opens earlier, reaches the server only while the phone is connected to the VPN, and needs a light barrier (G9). While the configuration names no light barrier, the validator and the running system accept only the first two kinds, as G9 says. The demo's home names a light barrier, because its arrival entity is a plain switch.

### 13.5 Configuration and entities

The garage door is optional. A home without one configures nothing, and then nothing of it exists: no entity, no card, no notification. `./cave apply` validates the garage door's configuration as it validates `heating.yaml`: completely, with each error named by its field, and nothing is changed while it is invalid. It then generates the door's card and reloads.

Expected are a cover entity of the device class garage, a switch for arrival opening, a problem sensor, and the means for a person to clear a problem. Work package 22 decides the file, its keys, the entity IDs and the services, and writes them here. From then on this subsection is a contract like sections 5.1 and 5.2.

## 14. Cooling

Added on 1 December 2026 by the owner's decision. Work packages 24 to 26 build it; until they are merged, nothing of this section exists. The owner has a Midea PortaSplit, a portable split air conditioner used mainly in summer, already on the home Wi-Fi through Midea's MSmartHome app. The owner chose three behaviours: cool by room temperature (on above a threshold, off below it), on a schedule like the heating's (for example the bedroom cooled before bedtime and quiet at night), and off while nobody is home, with presence as the heating uses it. Which room the unit stands in is not known yet: it is configuration. Section 14.6 lists what the owner still decides; until then the defaults written here apply.

### 14.1 Hardware and path

The PortaSplit has an indoor unit on wheels and an outdoor unit that hangs on a bracket at a window or stands on a terrace; the refrigerant line passes through the window or door, which therefore stays ajar while the unit is installed. Its manual lists the modes heat, cool, dry, fan and auto, cooling at room temperatures from 17 to 35 °C, a protection that keeps the compressor from restarting for up to three minutes after it stopped, a water tank that stops the unit with the code P1 or EH44 when it is full, and the MSmartHome app over 2.4 GHz Wi-Fi. A model "PortaSplit Cool" has a manual of its own; whether a unit can heat shows in the modes it offers Home Assistant.

The unit is reached on the home network: Home Assistant keeps one TCP connection to it on port 6444. Units of this generation speak Midea's protocol version 3, which accepts a command only after a handshake with two values that belong to the unit, a token and a key. There is no documented way to get them from the unit itself: they come from Midea's cloud, once, through the account the unit is registered to, and they do not expire. After that, control and status stay on the home network. This is why R1 names the one time the cloud is used. The unit's own Wi-Fi module keeps talking to Midea's cloud by design; where its internet access is blocked, it drops off the Wi-Fi and reconnects about every hour (Midea AC LAN's README; an issue of the msmart-ng library). The plan leaves the unit's internet access as it is (14.6).

**Which integration.** Researched on 1 December 2026 at the sources in section 16:

| Way | What it is | Verdict |
|---|---|---|
| **Home Assistant's own "Midea" integration** | Part of Home Assistant since 2026.8.0. At the pinned 2026.10.4 it requires `midea-local==12.2.0`, which the Home Assistant image installs at build time with every integration's requirements, and is rated gold on Home Assistant's quality scale. It sets up an air conditioner (device type 0xAC) found on the network or entered by hand; for a version 3 unit it fetches the token and key from a Midea cloud once, with a preset account or the owner's own, or takes them typed in. Its climate entity offers the modes the unit reports (off, auto, cool, dry, heat, fan only on a PortaSplit), fan modes from silent to full and auto, swing, and the presets comfort, eco, boost, sleep and away; it adds switches, among them the outdoor unit's silent mode, and the sensors the unit reports, among them its indoor temperature. The library pushes the unit's changes and asks for its state every 30 seconds. Open reports for the PortaSplit at the time of writing: commands sent in quick succession are lost (core issue 195799, a fix announced for 2026.12), target temperatures in whole degrees only (194444), and a wrong power reading (189923, closed: fixed in 2026.11.0 with midea-local 15.0.0, still present at the pinned 2026.10.4). | **Chosen.** No third-party code: it comes with the pinned Home Assistant, moves with it in one pull request, and needs nothing at runtime from the internet. |
| Midea AC LAN (`wuwentao/midea_ac_lan`) | Custom integration, HACS, MIT licence, newest release v2026.11.0 of 20 November 2026, which requires `midea-lan==2026.11.0` from PyPI and Home Assistant 2024.4.1 or newer, so it would fit the pinned version. Its `main` branch has required the library from Git (`midea-lan@git+https://github.com/wuwentao/midea-lan.git@main`) since 26 November 2026, after that release. Used for a PortaSplit in Rafael Pfister's guide (24 July 2026, which names v2026.9.2). | Not chosen: third-party code that needs the installation work described below, where Home Assistant's own integration needs none. |
| Midea Smart AC (`mill1000/midea-ac-py`) | Custom integration, HACS, MIT licence, newest release 2026.11.1 of 23 November 2026, requiring the library `msmart-ng==2026.11.1` from PyPI and Home Assistant 2026.11.0 or newer; release 2026.10.0 is the newest that accepts 2026.10.4. Air conditioners only; the outdoor unit's silent mode for the PortaSplit since 2026.4.0; polls every 15 seconds. Used for a PortaSplit in Florian Jensen's guide (10 August 2026). Its new "Follow Me" over the network does not change the PortaSplit's regulation (msmart-ng issue 303). | The fallback, if the real unit fails with Home Assistant's own integration. |
| ESPHome's `midea_portasplit` | A board that takes the place of the unit's Wi-Fi module on its serial connector (5 V logic), merged into ESPHome on 14 October 2026. No cloud at all, and 0.5 K steps. | Not chosen: it means opening the unit. It stays the way out if Midea stops issuing tokens. |

**How a third-party integration would enter.** This system has none, and section 1 keeps HACS out of scope. If the fallback is ever needed, it is its own work package, and it has to solve what this section found: Home Assistant installs a custom integration's Python requirements when it loads it, from PyPI, inside the running container (the image sets `UV_SYSTEM_PYTHON`, so Home Assistant's installer writes into the image's own packages). They are gone when the container is recreated, which `cave up`, `cave update` and every rollback do, so each of those would need the internet, against R1 and R8. The package would therefore have to: copy the integration's files at one release, with its tag and commit hash recorded and its licence kept, into the repository, mounted read-only as `cave_heating` is; pin its requirement in the `dev` group, checked by `make versions` against its manifest and against Home Assistant's own pins; install that requirement where a recreated container finds it without the internet (a derived image built and pinned in the pipeline, or wheels kept in the state directory); and run the device tests of work package 24 against it.

**Testing like the heating.** The simulated PortaSplit (work package 24) answers the real `midea-local` client and Home Assistant's real integration; nothing between them is replaced by a mock. `midea-local` is pinned in the `dev` group at exactly the version Home Assistant requires, because the test library does not install integrations' requirements, and `make versions` checks it as it checks `paho-mqtt` and `pyfritzhome`. The real unit is checked on the hardware acceptance checklist (work package 26).

### 14.2 What the system can know

Through the integration the system sees what the unit reports: on or off, the mode, the target, the fan mode, swing, presets, its own indoor temperature, the outdoor temperature, and sensors for power and energy, which are known to be wrong on the PortaSplit (core issue 189923; Midea AC LAN issue 865) and are not used to control the unit; section 15.5 says when the energy reading may be used for costs. It sees a change made with the remote, on the unit's panel or in the app as a report, the same way: it cannot tell the three apart. Some of the unit's own functions change its target by themselves: ECO raises a cooling target below 24 °C to 24 °C (the manual), sleep shifts it hour by hour, and a PortaSplit has been reported to turn a sent 23.5 °C into 24 °C (core issue 194444), although the integration offers half degrees at the pinned version (the library's step is 0.5 K, and Home Assistant passes it on). It cannot see why the unit switched itself off: a full water tank (P1, EH44) and the compressor's protection are not reported as such (Midea AC LAN issue 974; core issue 192149), so a unit that stops by itself looks like a person switching it off. It cannot see whether the outdoor unit is outside, whether the window is ajar, or whether the indoor unit's air reaches the room.

The unit's own temperature is measured at the indoor unit, in the room, near the floor. While the unit cools it may read lower than the rest of the room. The FRITZ! thermostat in the same room measures next to the radiator; in summer the radiator is cold, so its reading is a usable second view in steps of 0.5 K. Home Assistant asks the FRITZ!Box every 30 seconds, but the thermostat reports to the box less often, so the reading can be some minutes old. A room sensor (work package 19, or a Zigbee one) is better than either.

The connection: the library keeps the TCP connection open, sends a heartbeat every 10 seconds and a status query every 30, and receives the unit's pushed changes. When the connection fails and cannot be made again, the entities become unavailable, and the library tries again after 5 seconds, doubling the wait up to 10 minutes; so a unit that was gone for a long time can appear up to 10 minutes after it is back. A unit that disappears without closing the connection (Wi-Fi or power lost) is noticed only after twelve receive timeouts of 10 seconds, about two minutes: until then its entities stay available with their last values, and a command goes into the dead connection without an error. If the unit cannot be reached when Home Assistant starts, the integration's setup is retried by Home Assistant and its entities are unavailable meanwhile. If the unit's address has changed, the integration finds it again only when its setup runs again or through Home Assistant's DHCP discovery; while it runs, it keeps trying the old address. A fixed address in the FRITZ!Box is therefore part of the setup.

Not known without the unit (section 12): what it does when power returns (off, or as before); what it reports when its tank is full or its protection holds a start; whether it keeps a half degree that it is sent; how quickly a change at the remote reaches Home Assistant; how its indoor reading compares with a thermometer in the middle of the room.

### 14.3 Rules

Timing values in `code font` are configuration with the defaults given, set to seconds in the demo as the heating's are.

| ID | Rule |
|---|---|
| C1 | **Never against the radiators.** The system cools a room only while every radiator that could warm it is confirmed off. A thermostat counts as off when both hold: the heating has nothing waiting for it, which its room's problem sensor shows as `ok` in its `thermostats` attribute (section 5.2); and the thermostat's own climate entity, named under `trvs` in the applied `heating.yaml` (section 5.1), reports off as section 5.5 defines it, the mode `off`, or its minimum target where it has no off mode. `ok` alone is not enough: it only says that nothing is waiting for confirmation, which is also true during the heating's `debounce` before the off command is sent, while the command budget holds that command back, and after a start before the first command. When the cooled room names its heating room, that room's reason (section 5.3) is `summer` or `room_off` and each of its thermostats counts as off. When it names none, the home mode is `off` and every thermostat of every room counts as off. A FRITZ! thermostat can take 20 minutes and more to confirm (section 5.5); until it has, the room does not cool. A thermostat that is `pending`, `unresponsive`, `blocked`, `held`, `unavailable` or `missing`, and a reason, home mode, problem sensor or thermostat entity that is unknown or unavailable, count as heating. In summer that keeps a room from cooling for as long as one of its thermostats has flat batteries or is refused by the FRITZ!Box's own summer mode; the notification (C12) names the thermostat and what to do. When C1 stops holding, the system ends its cooling at once, without waiting for C5, and starts none until it holds again. What a person does at the unit meanwhile is theirs (C9). The dashboard and a notification (C12) say why the room does not cool. |
| C2 | **Cool or off, nothing else.** The system sets the unit to cool at a target, or off, and to nothing else: never heat, auto (which may heat), dry or fan only. It changes the fan mode and the outdoor unit's silent switch only for quiet hours (C6), once at each change, and never presets, swing or the unit's other switches. |
| C3 | **Which temperature decides.** The room's temperature sensor, if the configuration names one and it is not stale by the rule of section 5.4; otherwise the unit's own reading. The sensor may be any temperature entity, also the FRITZ! thermostat's temperature sensor in that room. A sensor that is stale or unavailable makes the problem sensor say so, and the unit's reading decides. Without either reading, the unit cannot be reached, and C8 applies. |
| C4 | **On above, off below.** Each cooled room has a cooling target T (25 °C at first start; set in the UI, as the heating's temperatures are). Cooling starts when the deciding temperature has stayed at or above T + `start_above` (0.5 K) for `start_delay` (5 minutes), and ends when it reaches T − `stop_below` (0.5 K). While it cools, the unit's own target is T − `setpoint_offset` (1 K), rounded down to `unit_step` (1 K) and clamped to the unit's range (16 to 30 °C on a PortaSplit), because the unit regulates on its own sensor and would otherwise idle before the room reaches the off threshold. `unit_step` stays at whole degrees until the hardware acceptance checklist shows that the real unit keeps a half degree (14.2); then the owner may set it to 0.5. While the unit shows a preset other than none (ECO, sleep, boost and the others are a person's choice, C2), the system sends only on and off, no target. |
| C5 | **The compressor is protected.** After the system switched the unit on, it does not switch it off before `min_run` (10 minutes); after the unit went off, for whatever reason, the system does not switch it on before `min_off` (5 minutes; the unit's own protection holds up to 3). At most `max_starts_per_hour` (4) starts by the system within any hour. Only C1 and a person (at the unit, or by switching the room off in the UI) end a run earlier. The times of the system's last start and of the unit's last stop are stored and restored after a restart (C11). They count as just now only when nothing was stored, when the unit was unreachable, and when the unit is found in another state than the one stored, because it then changed at an unknown time during the outage: a unit stored as cooling and found off counts as stopped just now, so that `min_off` is not cut short; a unit stored as off and found cooling counts as started just now. A unit found cooling as stored keeps the stored start if the system had started it. |
| C6 | **The schedule.** A cooled room may name a schedule helper, edited in the UI like the heating's: while it is on, the room is cooled under C4; while it is off, the system keeps the unit off. A room without a schedule may be cooled at any time. A room may also name a second schedule for quiet hours: when it turns on while the unit cools, or when cooling starts while it is on, the system sets the fan mode `silent` and, where the unit has it, the outdoor unit's silent switch on; when it turns off, the fan mode the unit had when quiet hours began (or `auto` if it was off then) and the switch off, unless a person changed the fan during quiet hours: then the fan is left as the person set it. A missing or unavailable cooling schedule counts as on, as in section 5.4; a missing or unavailable quiet-hours schedule counts as off, so that the unit does not run silently all day. |
| C7 | **Nobody home, no cooling.** The system cools only while `binary_sensor.cave_home_occupied` (section 5.2) is on: the heating's presence, after its away delay, with its rules for a presence entity that is unavailable (section 5.4); while the occupancy sensor itself is unavailable, someone counts as home. When it turns off, a running cooling ends under C5. A home whose heating names no presence counts as occupied, so this rule does nothing until the household's phones are listed there (14.6). |
| C8 | **The unit cannot be reached.** Nothing is sent and nothing is kept to be sent later: when the unit is back, the system waits `confirm_timeout` (2 minutes) without taking reports as hand changes, then brings it to what C1 to C7 want now, with C5. After `unreachable_grace` (15 minutes) the problem sensor turns on and C12 notifies. The same holds after a start of Home Assistant: nothing is sent before Home Assistant has started, nothing to a unit that already matches. |
| C9 | **A change at the unit is a person's.** A report of a different power state, mode or target that is not the confirmation of something the system sent (C10), and arrives outside the waiting time of C8, is an override: the system sends the unit nothing until the override ends. It ends at the earliest of `override_max` (6 hours), the next change of the room's schedule, the resume button or service, and the room switched off in the UI. Then the rules apply again, with C5. A person who switches the unit off therefore keeps it off until then; a person who switches it on from the app while away keeps it on, as the heating keeps a boost (section 5.3). Fan, swing and presets changed at the unit are left alone and start no override, and neither does a target change while a preset is on (C4). A person who cools by hand while C1 does not hold is told once (C12). A unit that stops by itself looks the same (14.2) and is treated the same, with a notification (C12). |
| C10 | **One command at a time.** Turning the unit on is one call that sets mode and target together; while a preset is on (C4) it is `climate.set_hvac_mode` with `cool` alone, which the library sends as one message with power on and the target it has. A command is confirmed by the first report after it that shows the power state and mode it sent. A target that the unit reports in that report or the next one and that lies within 1 K of the target sent is the unit's own rounding or clamping: it counts as confirmed, starts no override and no resend, and the room shows it next to the target sent. The same window also absorbs a change of up to 1 K made at the remote within those seconds; that is intended, because the next change at the remote is seen as usual. A command is followed by the next only when it is confirmed or `confirm_timeout` has passed. An unconfirmed command is sent again at most `resend_attempts` (2) times; then the unit is `unresponsive`, the problem sensor turns on, and it is tried again every `retry_interval` (30 minutes). At most `command_budget_per_hour` (12) commands go to the unit within an hour. A command that Home Assistant refuses is not repeated until the unit's state changes. |
| C11 | **Fails gently.** If Home Assistant or the server stops, the unit keeps what it was doing: cooling at the target last sent, under its own regulation, or off. A restart sends nothing to a unit that matches, takes nothing that the unit reports during C8's waiting time as a hand change, and restores each room's override, the times of the last start and stop (which C5 uses as it says there), and whether the start delay was running. |
| C12 | **It says what it did not do.** Through `script.cave_notify` (section 6): a room that should cool but does not because of C1, once a day per room; the unit unreachable for longer than `unreachable_grace`, and back; the unit stopped by itself or by a person while the system was cooling (the tank may be full); `unresponsive`; a stale or unavailable room sensor; a room kept from cooling by a thermostat that is `blocked`, `unavailable` or `missing`, naming the thermostat and what to check (its batteries, the FRITZ!Box's summer mode); a person cooling by hand while C1 does not hold, once per override. Nothing is notified when cooling simply starts or ends. |

The refrigerant line keeps a window or door ajar (14.1). That is not the system's business: cooling has no window pause, because the window it would watch is the one that has to stay open. One consequence for the heating, which the guide states: if the unit stays installed into the heating season and that window has a contact, the room's window pause holds the radiators off.

The unit's own timer and the app's schedules stay unused, as the FRITZ!Box timetable is kept neutral (section 5.6): two schedulers fight each other. The guide says so.

### 14.4 How it sits beside the heating

Cooling is a custom integration of its own, `cave_cooling`, next to `cave_heating` under `custom_components/` (and next to the garage door's integration, once work package 22 has built it), so that the heating's controller and its tests stay as they are. It reads these contracts of the heating (sections 4.5, 5.1 and 5.2): the cooled room's reason sensor, the `thermostats` attribute of the rooms' problem sensors, `select.cave_home_mode`, `binary_sensor.cave_home_occupied`, and the applied `heating.yaml` for the list of rooms and their thermostats; and it reads those thermostats' own climate entities (C1). The heating reads nothing of the cooling. A cooled room is a room of the cooling's configuration with an `id` of its own; it may name the heating room it belongs to.

### 14.5 Configuration and entities

Cooling is optional. A home without a cooled room configures nothing, and then nothing of it exists: no entity, no card, no notification. `./cave apply` validates the cooling's configuration as it validates `heating.yaml`, completely, with each error named by its field, and nothing is changed while it is invalid; it then generates the cooling card and reloads.

Expected per cooled room: its `id` and name; the unit's climate entity, which must offer the mode `cool` (a PortaSplit has been reported to lose its modes after a change in how its capabilities were read, Midea AC LAN issue 1008, so the problem sensor also turns on when the entity stops offering it); optionally a temperature sensor, the heating room, the schedule and the quiet-hours schedule; the first-start cooling target; the timing values of 14.3, overridable in a `timing:` block. Expected entities per cooled room: one that shows the cooling target and the deciding temperature and lets the room be switched off, a reason sensor, a problem sensor and a resume button. Work package 25 decides the file, its keys, the entity IDs, the reasons and the services, and writes them here. From then on this subsection is a contract like sections 5.1 and 5.2.

### 14.6 What the owner still decides

The defaults above apply until the owner answers otherwise. Settled without a question: the numbers of 14.3 (a cooling target of 25 °C at first start, on at 0.5 K above it after 5 minutes, off at 0.5 K below it, a change at the remote holding at most 6 hours as a turned radiator dial does), all of which can be changed later; the system never heats with the unit (R11, C2); and whether the unit is a PortaSplit or a PortaSplit Cool, which the system reads from the modes the unit offers.

1. **The cloud, once.** Adding the unit to Home Assistant logs into Midea's cloud one time to fetch its token and key. At the pinned version, "search automatically" asks you to choose between the integration's preset account (the default) and your own MSmartHome account; with your own, it falls back to the preset account when no key comes back, and with the preset, a failure shows an error and you can choose again. "Configure manually" with an empty token tries only the preset account. Midea AC LAN reports that only a personal account to which the unit is bound still gets a token. Is a one-time login with your account acceptable? Default: yes, through "search automatically" with your own account, by you in Home Assistant's own pages. If not, the only way is an ESPHome board in place of the unit's Wi-Fi module.
2. **The unit's internet access.** Leave it as it is (the app keeps working away from home; the unit stays on the Wi-Fi), or block it in the FRITZ!Box (nothing leaves the home; the unit is reported to drop off the Wi-Fi about hourly, which the system rides out but the app does not)? Default: leave it.
3. **Which room.** In which room does the unit stand? The configuration names it; there is no default.
4. **Which temperature decides.** The unit's own reading, or the FRITZ! thermostat's in the same room (next to the radiator, cold in summer)? A room sensor of work package 19 would be better than both. Default: the unit's own until a room sensor exists.
5. **Quiet at night.** Does "quiet" mean cooling with the silent fan and the outdoor unit's silent mode, or no cooling at all? Default: silent cooling, by a second schedule; no cooling at night is the main schedule switched off.
6. **Cooling while the heating is on.** Cooling only while the heating has confirmed every radiator of the room off (C1), or also on a warm day in spring while the heating is still in `auto`? Default: only when confirmed off; in spring you switch the heating's home mode to `off` first.
7. **Presence.** Cooling uses the heating's presence. Listing your phones under the heating's `presence` also turns on the heating's away setback in winter. Is that what you want, or should cooling have a list of its own? Default: shared, as you chose.
8. **Pre-cooling before you come home** is not planned: the household is mostly home, and the app can switch the unit on from away. Wanted? Default: no.

## 15. Costs

Added on 2 December 2026 by the owner's decision. Work packages 27 to 29 build it; work package 30, the allocators by radio, is planned as an option after work package 27, and 31, the monthly information by e-mail, is defined for a choice the owner has not made (15.11). Until they are merged, nothing of this section exists. The owner wants three things: an overview of what heating and cooling really cost, per day, month and season, on the dashboard and priced with the owner's own prices; a calculator that answers "what if" (one degree less comfort, a longer setback, cooling to 26 instead of 24 °C); and a breakdown per room.

The flat is rented. Its radiators are fed by the building's central heating, which the owner pays through the landlord's yearly heating bill (Heizkostenabrechnung). Every radiator carries an electronic heat cost allocator (elektronischer Heizkostenverteiler) with a display: a QUNDIS Q caloric 5.5 in its C-mode radio variant, installed and read by a metering service company (identified from the owner's photo on 2 December 2026; 15.2). Its serial number and readings are household data and never go into this repository. The three FRITZ!Smart Thermo 302 report their target and their own reading, nothing about the valve or the heat; there is no room sensor and no outdoor sensor. Cooling is the PortaSplit of section 14, whose electricity is taken from the unit's own reading. The household is mostly at home.

**There is no heating bill yet** (2 December 2026): the owner has not received one in this flat. So the price per unit, the base share and, if the displays are in the unit scale, the rating factors are not known. The plan therefore delivers its first value in **units**, which are real measurements from the first reading on: per radiator and room and month, each room's share of the flat's units, a month against the month before, and a week with a longer setback against an ordinary week. Euros come in three steps, each labelled (K2): a rough scale from the monthly heating advance payment (Vorauszahlung) of the rental contract or the last service-charge statement; a provisional price once the landlord or the metering company has given the price per unit of the last billing period, which is the same for the whole building, and the rating factors; and the bill itself. The owner is advised to note the displays' current values on the 1st of each month from now on, on paper if nothing is built yet: every reading before the first bill is one the bill can later be compared with. Section 15.11 lists what the owner still decides; until then the defaults written here apply.

### 15.1 What the heating bill is made of

The Heizkostenverordnung (HeizkostenV) governs how a landlord divides the costs of a central heating among the flats. Read on 2 December 2026 at the sources in section 16:

- The costs are divided by recorded consumption (§ 6 Abs. 1). At least 50 and at most 70 % are divided by the recorded consumption; the rest, the base share (Grundkosten), by floor area or volume (§ 7 Abs. 1). The consumption share is 70 % for a building that does not meet the Wärmeschutzverordnung of 1994, is heated by oil or gas and has its exposed pipes mostly insulated.
- Devices installed after 1 December 2021 must be readable remotely; devices installed before that are to be retrofitted or replaced by 31 December 2026, unless that is technically impossible, unreasonably expensive or an unfair hardship (§ 5 Abs. 2 and 3).
- Where remotely readable devices are installed, the tenant is informed every month since 1 January 2022 (unterjährige Verbrauchsinformation, § 6a): the consumption of the last month in kilowatt-hours; a comparison with the month before and with the same month of the year before, as far as these were collected ("soweit erhoben"); and a comparison with an average user of the same category. ista delivers it through its EcoTrend app or e-mail, from the fifth day of the month, for the flat, in "HKV units" for heating and in kWh; Techem through its tenant portal, linked by a monthly e-mail, in kWh; Brunata-Metrona through its BRUdirekt portal and app; Minol through "Minol direct" and its app; KALO through its residents' portal and app. None of these sources says that it gives values per radiator. The owner's allocators are labelled "AMR" (automatic meter reading, 15.2), which suggests that they are read remotely, and so that the monthly information is owed; who delivers it, and how, the owner learns from the landlord (15.11, question 2).
- Where the costs are not divided by consumption, a tenant may cut their share by 15 %; where the remotely readable devices or the monthly information are missing, by 3 % (§ 12 Abs. 1). This plan states the text and gives no advice on it.

So the money arrives in arrears. A bill covers a billing period, usually a year ending at a reference date (Stichtag). Its heating part states the flat's consumption costs, as its rated units times the building's price per unit of the consumption share, and the flat's base share. It lists every allocator with its reading, its rating factor and its rated units; an allocator exchanged during the period appears with both devices. The price per unit is known only when the bill comes, months after the period. Hot water, where the building heats it centrally, is billed on the same bill by its own meter; this section leaves it out, and every comparison with the bill is with its heating part only.

### 15.2 The allocators

An electronic allocator measures the temperature of the radiator's surface (and, with two sensors, of the room) and counts units from it over time. It does not measure heat. It counts nothing below its start temperature, and many suppress counting in summer. Its units become comparable between radiators only through the rating factor of the radiator it sits on (EN 834: KQ for the radiator's output, KC for how well the sensor follows the radiator). A display in the **unit scale** (Einheitsskala) shows raw units, to be multiplied by the factor; one in the **product scale** (Produktskala) shows rated units already. The bill's table of allocators gives the factor; before the first bill, the metering company or the landlord can.

What follows for comparing units before the factors are known: a radiator compared with itself (this month against the last, a setback week against an ordinary one) is a real measurement in any scale. Radiators compared with each other, and a room's share of the flat, are real only in the product scale or with the factors; in the unit scale without factors the view says that the shares are of raw units and may differ from what will be billed.

What the common families show, read in their manufacturers' documents (section 16):

| Family | What the display shows, and how | Scale | Check value | Radio |
|---|---|---|---|---|
| ista doprimo 3 radio net | A short press on the button; then the current value and the reference-date value (marked "A") alternate every 2 seconds | Unit scale by default | None documented | Wireless M-Bus C1 every 4 minutes, encrypted with a key per device; monthly values only over ista's own radio |
| Techem radio 4, data III | The current value for 5 seconds, then the reference-date value, blinking twice; the device number, or a check digit with its last two digits | Product scale (radio 4) | Check digit | Wireless M-Bus C1 (OMS), encrypted; the reference-date value and 12 mid-month and month-end values |
| QUNDIS Q caloric 5 and 5.5 | An automatic loop: current value (2 s), display test, reference date ("MD", 2 s), reference-date value ("M", 5 s), checksum (2 s), rating level ("K", 1 s), a code for radio mode, algorithm and sensors | Product or unit scale, programmed | Checksum | Wireless M-Bus; S mode (AMR every 4 hours) or C mode (OMS every 7.5 minutes, walk-by every 112 seconds from 8 to 18 h); AES-128 (OMS security mode 5 or 7) available |
| Brunata-Metrona | Four displays of 8 seconds each: device number, current value, last reference-date value, rating and check number | Not found | Check number | Not verified |
| Minol Minometer M6 to M8 | Wakes when light is shone on it; current value, segment test, reference-date value with its date, a code (E unit scale, P product scale; 1F or 2F); a second level with 18 monthly values | Unit scale by default (M8) | None documented | M8: LoRaWAN, not wireless M-Bus |
| Zenner caltos E | The current value; further loops only through the optical interface | Unit scale by default | None documented | Wireless M-Bus C1 every 3 minutes, encrypted |
| KALO kaloBLUE K1.5X | A loop of four: current value, code with the reference date, segment test, previous year's value (blinking) | Not found | None documented | "OMS-ready", 15 month-end values; mode and encryption not found |
| Engelmann HCA e2 | A constant loop: current value, reference date, reference-date value (marked "B"), checksum ("C"), segment test | Unit or product scale | Checksum | Wireless M-Bus S1, T1 or C1, encryption switchable |
| Sontex 868 | A button steps through consumption, the reference date and its value ("Sd"), a check code ("CC") and monthly values | Unit or product scale | Check code | Wireless M-Bus (OMS), encryption available |

The display durations and the marks "MD" and "M" of the QUNDIS row are from QUNDIS's German Q caloric 5.5 data sheet, version 2.6 of 3 December 2019, which gives each frame of the display test 0.5 s and a different loop for a device still in the sleep mode it is delivered in; the English data sheet of 7 May 2026 shows the same loop in the same order.

What follows for reading a display: the value to take is the **current value**, the consumption of the running period. At the reference date the current value starts again from zero and the old one becomes the reference-date value, which is what the bill uses; a reading just after the reference date therefore needs both. Whether a display is in the unit or the product scale shows on the display (some mark it) and on the bill. How the check values are computed is not published in what was read, so the system cannot verify them; it stores one if the owner enters it, for comparison with the provider's reading. An allocator is replaced when its battery ends (QUNDIS gives 10 years), when it fails, or with its radiator; a new radiator can also bring a new rating factor. Either is an **exchange** (K3).

**The owner's allocators.** The label reads "Q caloric 5.5", "P2-AMR+WB" and an article number of the form HCA5xxx8, which QUNDIS's data sheet of 7 May 2026 lists as the C-mode variant with Q AMR and Q walk-by. In C mode it sends an OMS telegram every 450 seconds, day and night, with the current value and its date, last month's value with its date, the reference-date value with its date and the device status; from 8 to 18 h it also sends a walk-by telegram every 112 seconds that adds the values of the previous 12 months. It counts with one or two sensors, in the product or the unit scale, with its rating level and factors (K, KC, KQ) and the reference date programmed by the metering company; the variable code at the end of the display loop shows "FC" for C mode, the algorithm and "1s" or "2s" for the sensors. The data sheet offers AES-128 encryption as a variant; whether the owner's devices encrypt is found out only by receiving them. Its current value shows for two seconds in a loop of about fourteen, so reading it takes a moment of attention: the value without a mark, not the one after "MD" or "M", not the checksum ("c") and not "K".

### 15.3 Ways to get the readings

Ranked by convenience, as put to the owner on 2 December 2026:

| Way | What it gives | Local? | Verdict |
|---|---|---|---|
| **(1) The monthly information** (§ 6a) | The provider's monthly figure (15.1), for the flat, not per radiator, a few days after each month. Asked for at the landlord. Typed in, or picked up from the mailbox if it arrives by e-mail with the figure in the text. | Typed in yes; the mailbox is on the internet | Typed in: part of work package 27, as a check of the radiators' sum (K6). From the mailbox: **the owner decides** (question 5), work package 31, defined but not scheduled. |
| **(2) By hand, from a phone notification** | On the 1st of each month the phone gets one notification per allocator with a text field; the owner stands at the radiator, reads the current value and types it into the notification. The dashboard has the same form for any other moment (a setback week's edges, a reading missed). Every model, per radiator, exact at the moment of reading. | Yes; a notification to a phone outside the home travels through Apple's or Google's push service (section 7), and the answer goes from the app to Home Assistant directly, at home or through the VPN | **The default.** Work package 27. |
| **(3) By radio** | A receiver on the server picks up the allocators' wireless M-Bus telegrams (868 MHz) and decodes them with wmbusmeters: for the owner's Q caloric 5.5 every 7.5 minutes the current value, last month's value and the reference-date value, per radiator. | Yes | **The owner decides** (questions 3 and 4). Work package 30, planned as an option after work package 27. |
| **(4) A camera** | A camera such as an ESP32-CAM with "AI-on-the-edge-device" (jomjol), which reads meters from photographs and reports over MQTT. | Yes | **Considered and not planned**, for the reasons below. |

**The phone notification.** The Home Assistant apps for Android and iOS support actionable notifications whose action asks for text (`behavior: textInput`, or the action `REPLY`); Home Assistant receives the event `mobile_app_notification_action` with the typed text in `reply_text`. Android shows at most three actions per notification, iOS about ten. So each allocator gets a notification of its own, named after its radiator, with one action that asks for the value and one that postpones it; a typed value goes through the same checks as one entered on the dashboard (K3), and a value that is refused comes back as a new notification that says why. Each notification carries the allocator and the month it asks for, so an old notification answered late records its value for the moment it was typed, never for a month it no longer belongs to. It goes to the phone named in `input_text.cave_notify_service` (section 6), when that names a companion app's notify action (`notify.mobile_app_...`), the only kind that carries actions. When the helper is empty or names another notify action, the reminder is one persistent notification in Home Assistant that lists the allocators due and links to the form on the dashboard, and the guide says so; it is dismissed when their readings are in.

**The monthly information from the mailbox.** Home Assistant's IMAP integration (in core at the pinned version) watches one folder of a mailbox with an IMAP search (by default `UnSeen UnDeleted` in `INBOX`, which catches all new mail) and, at each check, fires an event `imap_content` for the newest message that matches, with its sender, subject and the list of its parts. The message's text (up to 2,048 characters unless configured, at most 30,000) and headers are in the event only if they are chosen in the entry's settings, which by default chooses neither; a custom event template sees the text without putting it into the event. Its action `imap.fetch_part` returns an attachment, undecoded. Events are recorded in the database, and so in every backup, unless they are excluded. So this path restricts the search to the provider's sender, or to a folder into which only the provider's messages are filed, leaves text and headers out of the event, extracts the figure with the custom template, and excludes the event from the recorder: a message of anyone else then never reaches Home Assistant, and the provider's leave only the figure. It connects to the owner's mail provider, so it is an internet path, which R1 does not allow today; choosing it adds it to R1 as a read-only path that controls nothing. It is useful only if the message carries the figure in its text: Home Assistant cannot read a PDF attachment, and a link to a portal leads to a login. Which of the three the provider sends is not known until the first message arrives; work package 31 waits for it.

**ista EcoTrend.** Home Assistant's ista EcoTrend integration, part of Home Assistant since 2024.7, fetches ista's monthly information with the tenant's login, once a day, as a cloud service (at the pinned 2026.10.4 it requires `pyecotrend-ista==3.4.0`). It serves only ista's own devices; the owner's are QUNDIS, which ista does not install, so it is not planned.

**A camera** is not planned. The display shows the current value for two seconds in a loop of about fourteen, among a test pattern, the reference date and its value, a checksum and two codes, so a camera has to catch the right two seconds and tell the screens apart. It needs power at every radiator, next to hot pipes. And it would sit at a billing device: heat or light near the allocator can disturb its measurement (with two sensors it measures the room air too), and a device fixed to it may look like tampering with a meter that the landlord's bill rests on. A camera must never touch or sit at an allocator; this plan does not build one.

**By radio.** wmbusmeters has decoders for Techem (`fhkvdataiii` for the older proprietary telegram, `fhkvdataiv` for the OMS one), Qundis (`qcaloric`), Zenner (`caltose`), Engelmann (`hcae2`), Sontex (`sontex868`) and Metrona (`metronahca`) among others; none was found for ista, KALO, Minol or Brunata. Most current devices can encrypt with AES-128 and a key per device that only the metering company has. Techem refers tenants who ask for the keys to the property management; a tenant who asked Techem in January 2026 was refused ("Die Schlüssel sind Teil der Sicherheitsarchitektur des Messsystems"). Two civil courts held that radio allocators whose codes are withheld are defective, in disputes between landlords and the companies that rent the devices to them (LG Mönchengladbach, 4 S 147/19, 2 March 2020; AG Frankfurt am Main, 30 C 796/22, 20 April 2023); neither concerns a tenant. Hardware would be an RTL-SDR stick or a wireless M-Bus USB receiver; Home Assistant has no integration for wireless M-Bus, and the wmbusmeters add-on needs Home Assistant's Supervisor, which this installation type does not have (section 2), so wmbusmeters would be a container of its own in the Compose file, publishing to Mosquitto.

**For the owner's Q caloric 5.5** the path is concrete. Its telegrams identify as manufacturer QDS, version 0x3a, type 0x08 (heat cost allocator). wmbusmeters issue 2017 (June 2026) reported exactly this device, "Q caloric 5.5 P2-AMR-WB (HCA5xxx8)", received with an RTL-SDR stick and not recognised by the `qcaloric` driver; adding the line `mvt = QDS,3a,08` to the driver made it work on 16 meters. The issue was closed as stale in September 2026 without a merge, but the same line was added to the driver on 28 October 2026 together with a test telegram of a version 0x3a device that decodes without a key, and it is in the tag 3.1.1 of 31 October 2026, whose Docker image `wmbusmeters/wmbusmeters:release-3.1.1` exists for x86-64 and ARM64; the tag 3.1.0 and the newest GitHub release page, 3.0.0, do not have it. Issue 766 (December 2022) found that Q caloric 5.5 units sent some telegrams encrypted and others not, and left the long telegrams partly undecoded. The project `marty90/mbus-qcaloric-ha` (MIT) shows the chain rtl_433 to wmbusmeters to Home Assistant over MQTT for this driver. So: the receiver goes on the server, not on a development machine; wmbusmeters at 3.1.1 or newer decodes the device; whether a key is needed shows in the first telegrams received, and a key could only come from the metering company. wmbusmeters reads telegrams from a file or from standard input as well as from a receiver (its README: `stdin:hex`, `stdin:rtlwmbus` and files named `simulation_...`), so recorded and generated telegrams can be replayed into it for tests.

**The legal question** is stated here, not answered. § 5 Abs. 1 TDDDG (formerly § 89 TKG) reads: "Mit einer Funkanlage (§ 3 Absatz 1 Nr 1 des Funkanlagengesetzes) dürfen nur solche Nachrichten abgehört oder in vergleichbarer Weise zur Kenntnis genommen werden, die für den Betreiber der Funkanlage, für Funkamateure im Sinne des § 2 Nummer 1 des Amateurfunkgesetzes, für die Allgemeinheit oder für einen unbestimmten Personenkreis bestimmt sind." Abs. 2 forbids telling others the content of other messages, and the fact of receiving them, even when they were received by accident. § 27 Abs. 1 TDDDG makes both an offence, punishable by up to two years' imprisonment or a fine. The telegrams of the flat's own allocators are addressed to the metering company. No court decision, commentary or article was found that applies the provision to receiving one's own allocators or meters; c't covered reading them with wmbusmeters in issue 25/2021, behind a paywall that was not read. Whether path (3) is allowed is therefore a question for the owner, who may want legal advice before choosing it. It is not built otherwise.

### 15.4 What the system can know about heating

**Exactly:** each allocator's current value at the moment it was read (and, by radio, every 7.5 minutes); the units of any interval between two readings of the same device; the rated units and euros of every billing period whose bill has been entered; the reference date. **With a price but no bill:** the euros of a running period, provisionally. **Roughly:** euros scaled from the advance payment. **Not at all:** the heat a radiator gave between two readings; how the building, the neighbours' flats, the pipes, the sun or an open window shared in it; how the allocator's start temperature and summer suppression treat a lukewarm radiator; what the price per unit of the running period will be.

What the system knows that relates to heat, all through the heating's contracts (sections 5.2 and 5.3): per room and minute, whether its radiators are wanted on and at which target (the reason sensor and the room thermostat), the thermostats' own readings, the schedule, presence and the home mode. A room's FRITZ! reading sits next to the radiator and reads high while it heats (section 3.1).

**Outdoor temperature.** Heat loss grows with the difference between inside and outside, so a defensible estimate needs the outside. The home has no outdoor sensor; the FRITZ!Box has none; the PortaSplit's outdoor unit reports one, but only while it is installed and powered, which is summer. Home Assistant's weather integrations (Met.no, Open-Meteo) fetch from the internet, and its only DWD integration gives weather warnings, not temperatures. The DWD publishes, free, hourly and monthly station temperatures and monthly heating degree days (VDI 3807) as open data. The default keeps R1 as it is: the cost configuration holds a table of monthly mean outdoor temperatures, prefilled by work package 27 from DWD's long-term monthly means with the source named; the owner may replace a month's mean with the real value of a given year and month from the nearest station (DWD's monthly station values), or enter that month's degree-days of the station directly (DWD's monthly degree-days after VDI 3807, as open data), and may name an outdoor temperature entity instead if one is added (question 6). The table also gives the year's shape for the rough scale (K5).

### 15.5 What the system can know about cooling

At the pinned 2026.10.4, Home Assistant's Midea integration creates, for every value the unit reports, a diagnostic sensor: `total_energy_consumption` and `current_energy_consumption` in kWh with the state class "total increasing", and `realtime_power` in W. They come from one reply of the unit to a power query that the library sends with every status query, every 30 seconds. The library decodes that reply in one of several formats (`midea-local`'s `PowerFormats`: BCD, binary, mixed, and 101, which decodes the energy as BCD and the power as binary). At `midea-local` 12.2.0 the format is BCD for every unit, and Home Assistant offers no way to change it. Core issue 189923 reported the PortaSplit's real-time power at about a third of the true value; it was closed on 3 November 2026, confirmed fixed for the power in 2026.11.0, whose `midea-local` 15.0.0 picks the format per model (model `00000Q16` gets format 12, which decodes both power and energy as binary). A second owner reported a wrong power reading on 7 November 2026 with 15.0.0 on another unit. Nothing that was read says which format the PortaSplit's energy counters use: if they are BCD with binary power (format 101), the energy is right at 12.2.0 and wrong at 15.0.0; if they are binary, the reverse. **Whether the owner's unit reports its energy right, at either version, is not known.**

So cooling costs come from `total_energy_consumption`, labelled unverified until the hardware acceptance checklist has compared the counter with an independent measurement (a metering plug, or the flat's electricity meter over an hour with everything else off). Work package 29 starts after Home Assistant has moved to 2026.11.0 or newer (work package 15), because the power format changed there and the counter is checked against the version that will run. The power reading is not integrated into energy: it is a decoded value of the same reply and no better. If the owner's unit turns out to report no plausible counter at either version, an energy-metering plug between the unit and the socket is the fallback, named in the configuration instead.

Home Assistant itself keeps hourly long-term statistics of a "total increasing" sensor, as a running sum. Its rules, read in the recorder's sensor statistics at the pinned version: unavailable and unknown states are skipped, so the consumption during an outage is counted in the hour the counter is heard again. A value that falls but stays at or above 90 % of the one before is a dip: it is warned about and lowers the sum, so that hour's change is negative, and the later rise back is counted again. A value below 90 % of the one before counts as a reset: the new cycle starts at zero, so the whole new value is counted as consumption. A wrong value that jumps up is counted as consumption. Home Assistant's statistics tool can adjust the sum of an hour afterwards. Long-term statistics are not removed by the recorder's purge (`purge_keep_days` is 30 days here, in `homeassistant/configuration.yaml`); the five-minute statistics and the states are. When the database file is damaged, Home Assistant moves it aside and starts an empty one, and its statistics are then gone until a restore.

The electricity price is the owner's contract price per kWh, fixed by date ranges in the configuration, or an entity that holds it. Home Assistant's Energy dashboard is not used: `homeassistant/configuration.yaml` leaves the `energy` integration out on purpose, it cannot show allocator units, and the costs view shows what it would.

### 15.6 Rules

| ID | Rule |
|---|---|
| K1 | **Costs change nothing.** The cost integration reads the heating's and the cooling's entities and writes nothing to them, to a thermostat or to the unit. The calculator computes and changes nothing. |
| K2 | **Every figure says what it is.** Units are *read* (from readings) or *estimated* (15.7). Euros are, from the strongest kind to the weakest: *billed*, from an entered bill; *read*, readings priced at the bill of their period; *provisional*, readings priced at a price per unit that is not their period's bill (an older bill, or a price from the landlord or the metering company); *estimated*, from the model of 15.7; *rough*, scaled from the advance payment; *unverified*, the cooling's energy before the checklist (15.5). A figure that combines kinds shows each part, and its label is the weakest kind in it, by this order. An allocator whose scale or factor is not known has no billed, read, provisional or estimated euros: those figures show *not priced*, and its units stay raw. Only the rough scale spreads euros over raw units, and says so. |
| K3 | **A reading is kept as entered.** Each reading has its allocator, its time, its value, its source (phone, dashboard, radio, monthly information) and optionally the check value. Within a billing period a value lower than the one before is refused, with the reason; it is accepted only when a reference date lies between the two, and then the reference-date value is asked for, because it closes the old period. A value that would mean more units per day since the reading before than a configured bound is held until the owner confirms it. A correction is a new entry that supersedes the old; nothing is changed or removed silently, and everything derived from a corrected reading is computed again, its statistics included. **An exchange** is recorded with its date, the old device's final value, the new device's serial number and start value (usually 0), and, if they change, the new scale and factor; it belongs to the radiator, which keeps its place in the room. |
| K4 | **Prices belong to periods.** Each bill gives its period's price per unit and the flat's base share. A period without a bill is priced provisionally at the price the owner entered last (an older bill's, or one from the landlord or the metering company); when its bill is entered, that period is priced again, and no other billed period changes. A scale or rating factor is valid from the device's start, or from the exchange that brought it, not from the day it became known; entering one later prices again every figure of that device that is not billed. The electricity price applies by date. A price is never applied to a time outside its range. |
| K5 | **Units to euros.** Each allocator's scale and factor are valid by date ranges. An interval's units are summed per device: across an exchange, the old device's final value minus its previous reading, plus the new device's reading minus its start value. Rated units are the displayed units times the factor valid on that day (unit scale), or the displayed units (product scale); an interval that spans a change of factor is split at the exchange that brought it. Consumption costs are rated units times the price per unit. The base share is spread evenly over the days of its period; per room by floor area if the owner gives each room's area, otherwise for the flat only. **Cents:** every figure is computed exactly and rounded once; where parts are shown with a total (rooms of the flat, days of a month, the bill's heating total), the total is rounded and distributed to the parts by the largest-remainder method, so the parts always add up to the total shown. **The rough scale:** without a price, the owner may enter the monthly heating advance payment. The rough price per unit is the yearly advance times a consumption share, divided by the flat's units of the last twelve months, or, before twelve months of readings, by the units so far divided by the share of the year's degree-days they cover; the rest of the advance is the rough base share. The consumption share is 70 % unless entered: that is the building's split under § 7 (50 to 70 %), and it is the consumption part of this flat's own bill only for a flat that heats like the building's average; a flat that heats less has a smaller one, a flat that heats more a larger one. A price per unit from the landlord or the metering company replaces the rough scale. The degree-days are those with a room temperature of 20 °C and a heating limit of 15 °C, as the DWD computes its degree-days after VDI 3807 (and its Gradtagzahlen after VDI 2067), but from the monthly means of the table of 15.4 instead of daily ones: a month's days times 20 °C minus its mean, when the mean is below 15 °C, and none otherwise. This errs in the months around 15 °C, in either direction: a month whose mean is 15 °C or more gets none although some of its days are heating days, and one whose mean is just below counts its warmer days as well. A month for which the owner entered DWD's degree-days of a station uses them as they are, computed by the DWD from daily means, and has no such error; a part month counts the share of its month's degree-days that its days are of the month's days. **The rough euros of a year add up to the advance payments by construction** (before a year of readings, to their extrapolation): they show how the advance falls on months, rooms and setbacks, and cannot show whether a refund or a back payment is coming. The view says so next to the label. If the advance also covers hot water, the figure is rougher still, and the view says so. |
| K6 | **The bill is the truth.** When a bill is entered, the system compares it with the readings, and shows each difference: per allocator, its rated units at the reference date against the bill's, a difference counting only when it exceeds half a unit of the last digit the bill prints; for the flat, the rooms' heating costs against the heating part of the bill (hot water excluded), to the cent. The monthly information is compared in units with the radiators' sum of rated units where the provider gives units; where it gives only kWh, the kWh are shown beside the units without a claim that they agree, and the month-to-month change of each is compared as a ratio. |
| K7 | **The estimate distributes, it does not add.** Between two readings of an allocator, the units read are spread over the days in proportion to its room's heating weight (15.7); the days' sum equals what was read, exactly, after the rounding of K5. An interval whose weight is zero (the radiators were off by `summer`, `room_off` or `window` throughout, and the allocator still counted, from the pipes or from a radiator the system does not drive) has its units spread evenly over its days, labelled so, and is left out of the fit. After the last reading, the days up to now are estimated with the allocator's factor of 15.7 and labelled estimated, and replaced by distribution when the next reading arrives. An interval across an exchange is distributed as one, its units summed by K5. A radiator without readings shows no estimate. |
| K8 | **Cooling from the counter.** The cooling's energy is the hourly change of the unit's counter in Home Assistant's long-term statistics, priced at the electricity price of that hour. A change is implausible when it exceeds the unit's rated input times the hours since the last valid value, times a margin, so that the consumption of an outage, counted in the hour the counter returns, is kept; an implausible hour is held, not priced, the costs' problem sensor turns on, and the guide shows how to correct it in the statistics. A negative hourly change (a dip, 15.5) is not priced and is carried forward against the next rises, so that a dip and its recovery cost nothing; a reset that the recorder turns into a spike is held by the same bound. |
| K9 | **The calculator is honest about itself.** It answers from the model of 15.7 over a past period the owner chooses (default: the last complete heating season with readings, else everything since readings began), as a difference to what was read, in units and, where a price exists, in euros of that price's kind, and in percent, with a range. It answers only when the period holds at least three reading intervals with positive degree-hours that together cover at least 90 days (for cooling: at least 30 days of verified counter), and otherwise says what is missing. The range covers only the spread of the fit, not what the model leaves out; the answer names what it leaves out (15.7). |
| K10 | **Nothing is lost with the database.** Readings, exchanges, bills and corrections, and the cooling's priced energy per day, are kept in the integration's own storage, which every backup contains; the statistics derived from them are rebuilt from it when they are missing. Long-term statistics are kept past the recorder's purge. A restore of an older backup loses what was entered after it; the next reminder names the allocators whose last reading is older than a month. |
| K11 | **Reminders, not nagging.** On a configured day of each month (the 1st unless configured) the phone notifications of 15.3, or without a companion app the persistent notification of 15.3, ask for the readings, and are dismissed as they are answered. Nothing else is notified except the problem sensor (K8, an implausible reading held, a bill that differs from the readings beyond K6's tolerance, a reading that could not be recorded). |

### 15.7 The estimate and the calculator

**The heating weight.** Per room and hour: the room's target minus the outdoor temperature (15.4), counted only while its radiators are wanted on (the reasons `comfort`, `eco`, `away`, `boost` and `override` of section 5.3) and only when positive; nothing during `summer`, `room_off` and `window`. Its sum over a period is the room's degree-hours. The target is used rather than the FRITZ! reading, because the reading sits at the radiator and reads high while it heats; work package 28 compares both against synthetic seasons and states what it found. The integration keeps per room two counters as sensors with long-term statistics: the degree-hours and the hours with radiators wanted on. They need nothing from the heating but its contracts.

**The factor.** One per allocator: the sum of its units over the intervals of the current heating season that have positive degree-hours, divided by the sum of its room's degree-hours over the same intervals (a ratio of sums; all such intervals so far if the season has fewer than three). Rated units where the factor of K5 is known, raw units otherwise. The fit's spread is the spread of the intervals' own ratios around it, weighted by their degree-hours; the calculator turns it into its range. The estimate after the last reading uses this factor (K7).

**What the calculator can answer.** For heating: a room's or every room's comfort, eco or away temperature changed by some kelvin; the comfort hours of a day lengthened or shortened; and, for comparison, the home in `away` for given days. It recomputes the degree-hours of the chosen past period hour by hour with the changed targets and the same outdoor temperatures, times the factors, and prices the difference where a price exists; the base share does not change. For cooling: the cooling target changed by some kelvin, from the unit's counter and the hours it cooled against the outdoor unit's temperature, the same way and labelled coarser, because the PortaSplit's own regulation and the sun dominate.

**What the model leaves out, and the calculator says so:** the real outdoor temperature, where the table holds long-term means (a month 2 K colder than its mean, at about 15 K between inside and outside, makes the factor and the stated saving about 13 % too large; entering the real monthly values of 15.4 removes most of it); heat stored in the walls (a longer setback saves less than its degree-hours say, because the room is warmed again afterwards); heat from and to the neighbours' flats; the sun, cooking and people; the allocators' start temperature; the building's own regulation of the flow temperature; and that the price per unit depends on the whole building's consumption. A widely repeated rule of thumb says each kelvin less saves about six percent of the heating energy (BUND Naturschutz); the Umweltbundesamt's own page, updated 4 November 2026, says only that every degree less saves energy. The calculator shows its own figure and, next to it, that a saving reduces only the consumption share of the bill.

**Where it lives.** On the costs view: helpers for the inputs (which room, which change, which period), a button that calls the integration's calculation service, and a card that shows the answer with its range and its caveats. The service returns the same answer to a caller (a script, a later app). Nothing else.

### 15.8 The costs view

A view of its own on the heating dashboard (section 4.5), generated by `./cave apply` when costs are configured, with built-in cards only (statistics graphs and statistic cards join the allow-list from Home Assistant's documentation): units per radiator, room and month, each room's share, a month against the one before, and two chosen weeks against each other (from readings taken at their edges, on the dashboard or by radio); heating and cooling in euros for today, this month, this heating season and the previous one, where a price exists, each figure with its kind (K2), and rough euros with the sentence that they add up to the advance payment and cannot foretell a refund or a back payment; the allocators with their last reading, its age and the form to enter new ones; the exchanges; the bills and how they compare with the readings (K6); the calculator. A home without a cost configuration has no such view.

### 15.9 Configuration and entities

Costs are optional. A home without a cost configuration configures nothing, and then nothing of it exists: no entity, no view, no notification. `./cave apply` validates the cost configuration as it validates `heating.yaml`, completely, with each error named by its field, and nothing is changed while it is invalid; it then generates the view and reloads.

Work package 27 decided the following; it is a contract like sections 5.1 and 5.2, and work packages 28 to 30 add theirs. `custom_components/cave_costs/README.md` has the reference with an example of every key.

**The file** is `cave/costs.yaml` in the state directory, applied as `cave/.applied/costs.yaml` (sections 4.2 and 4.5), version 1. Its keys:

| Key | Meaning |
|---|---|
| `version` | `1`. Required. |
| `reference_date` | The day the billing period ends, `"MM-DD"`, a day of every year. Required. |
| `rooms` | Optional; the ids `home` and `base` are reserved. Per room `id`, `name` and `area` (square metres): an `id` of `heating.yaml` only to give its area, or a room of its own (with a `name`) for a radiator without a thermostat. With every room's area the base share is spread over the rooms, otherwise it is shown for the flat only. |
| `radiators` | Required, at least one. Per radiator `id` (an ASCII slug that fixes the entity IDs, different from every room's id), `name`, `room`, `allocator` (`serial` in quotes as on the display, `from` the day it was installed, `start_value`), `exchanges` (each `date`, `final_value` of the old device, `serial` and `start_value` of the new one) and `ratings`: ranges of validity (`from`, `to` except on the last, `scale` `unit` or `product`, `factor`), each beginning at a device's start, without overlap or gap, scale and factor each left out while unknown. |
| `bills` | Optional. Per bill `from` and `to` (a reference date), `price_per_unit`, `base_share`, `heating_total` (hot water excluded), and `allocators`: per line `serial`, `rated_units` as printed (in quotes to keep the last digit), optionally `reading` and `factor`. Periods do not overlap. |
| `prices` | Optional. Per price `from`, `to` (except on the last), `price_per_unit`, `source` (`landlord` or `metering_company`). Without overlap or gap. |
| `advance_payment` | Optional, for the rough scale: `monthly`, `consumption_share` (default 0.7), `includes_hot_water`. |
| `outdoor_temperatures` | Optional overrides of the built-in table of DWD's monthly means 1991 to 2020: `means` by month number, and `months` by `"YYYY-MM"`, each with `mean` or `degree_days`. |
| `reminder` | Optional: `day` (1 to 28, default 1) and `time` (default `"09:00"`), or `false` for no reminder. |
| `readings` | Optional: `by` (`notification`, the default, or `dashboard`) and `max_units_per_day` (default 200), above which a reading is held until confirmed. |

The electricity price, the cooling's energy entity and the unit's rated input are work package 29's keys; an outdoor temperature entity is not supported yet (question 6 keeps the table). Readings are not in the file: they are entered on the phone or the dashboard, and kept in the integration's own storage `.storage/cave_costs.readings`, which every backup contains, together with what the reminders remember.

**The entities** belong to one device, "Heating costs"; `<radiator>` and `<room>` are ids, `home` is the flat, `<period>` is `last_month`, `this_period` or `previous_period` (a month runs from the reading that opens it, the first in the ten days from the reminder day, to the one that opens the next; a period from the end of one reference date to the end of the next):

| Entity | Shows |
|---|---|
| `sensor.cave_costs_<radiator>_reading` | The newest reading that counts; attributes `time`, `age_days`, `source`, `serial`, `reading_id`, `units_this_period`, `rated_units_this_period`, `held`, `reference_value_needed`, `check_value`. |
| `sensor.cave_costs_home_units_<period>`, `sensor.cave_costs_<room>_units_<period>` | Units, rated where all are known, else raw; attributes `period`, `basis`, `kind`, `radiators`, `share_percent` (rooms), `note`, `missing`, and for the last month `previous_month` and `change_percent`. |
| `sensor.cave_costs_home_cost_<period>`, `sensor.cave_costs_<room>_cost_<period>` | Euros, unknown when not priced; attributes `kind` (rule K2, or `not priced`), `parts` (each with its kind; they add up to the state by rule K5), `base_share`, `base_share_euros`, `note`, `not_priced`, `missing`, and for a billed period `billed`, `read` and the readings' `read_parts`. |
| `sensor.cave_costs_bill_check` | `no_bill`, `not_compared`, `matches`, `differs` or `incomplete` (rule K6); attributes `bills`, `differences`. |
| `sensor.cave_costs_monthly_information` | The newest monthly figure; attribute `months` with the comparison of rule K6. |
| `sensor.cave_costs_week_comparison` | Week B against week A in percent, from `date.cave_costs_week_a` and `date.cave_costs_week_b`. |
| `binary_sensor.cave_costs_problem` | Rule K11's problem sensor; attribute `messages`. |
| `select.cave_costs_reading_radiator`, `number.cave_costs_reading_value`, `number.cave_costs_reading_reference_value`, `button.cave_costs_record_reading`, `button.cave_costs_correct_reading`, `button.cave_costs_confirm_reading` | The form on the view. |

The readings are also long-term statistics, one per radiator: the external statistic `cave_costs:<radiator>_units`, at the hour of each reading its value and the raw units counted since the start described below, rebuilt from the storage when missing (rule K10).

Units are counted from where the radiator's display started counting the period of its first reading: the end of the last reference date before it, where the allocator in service then started again from zero (its current value is the consumption of the running period, 15.2), or, for a radiator whose first allocator was installed after that, its start with its start value. Exchanges in between are counted with their final and start values. So a billed period in which readings begin counts from its start, as the bill does, also across an exchange before the first reading. An exchange is recorded in the file (`exchanges`) and applied before the new allocator's first reading; until then that reading is refused as lower than the one before, with a reason that says so. A bill whose period ends before the first reading gives its price only: it is not compared with readings (`sensor.cave_costs_bill_check` is `not_compared`).

**The services**: `cave_costs.record_reading` (`radiator`, `value`, optionally `time`, `reference_value`, `check_value`; a refused value fails the call with the reason), `cave_costs.correct_reading` (`radiator`, optionally `value`, `reference_value`, `reading_id`), `cave_costs.confirm_reading` (`radiator`), `cave_costs.record_monthly_information` (`month`, `units` and/or `kwh`) and `cave_costs.reload`. The calculator's service and the two counters of 15.7 are work package 28's.

**The phone notification** of 15.3 carries the actions `CAVE_COSTS_READING:<radiator>|<month>` (with a text field), `CAVE_COSTS_LATER:<radiator>|<month>` and, for a reference-date value, `CAVE_COSTS_REFERENCE:<radiator>|<reading id>`, and is tagged `cave_costs_<radiator>`; the persistent reminder is `cave_costs_readings_due`. If readings arrive by radio, the MQTT topic the integration reads them from is part of this contract (work package 30).

### 15.10 Testing like the heating

Everything is computed by a pure module without Home Assistant imports, tested with synthetic histories: hourly targets, reasons and outdoor temperatures of whole seasons, readings, exchanges and bills, and counter histories with gaps, dips, resets and spikes. Real readings, bills and telegrams of the owner's devices are household data and never go into this repository. Each rule K1 to K11 has a test that fails when it is broken; sums are compared exactly, in cents, with the rounding of K5. The integration is tested in Home Assistant with the heating's real integration on the FRITZ! home of work package 18, and the cooling's on the simulated PortaSplit of work package 24, whose power query reply it gains if work package 24 did not build it. The demo home gets a cost configuration, allocators and a bill; end to end, a reading entered through the dashboard and one answered to a notification change the costs, and the browser check shows the view. The real system is checked against the real bill: the hardware acceptance checklist gets a section for the day the first bill arrives (per allocator, the bill's reading against the one entered, the bill's heating total against the system's) and, for cooling, the comparison with a meter of 15.5.

### 15.11 What the owner still decides

The defaults above apply until the owner answers otherwise. Settled without a question: costs change nothing in the heating or cooling (K1); every figure says what it is (K2); hot water stays out; a camera is not built (15.3). Advised now: note the allocators' current values on the 1st of each month, from this month on.

1. **Scale and rating factors.** The allocators are QUNDIS Q caloric 5.5 in C mode (answered on 2 December 2026 by a photo). Whether their displays are in the unit or the product scale, and each radiator's rating factor, are on the first bill's table of allocators; until then the landlord or the metering company can tell. No default; until they are known, units are shown raw and priced only by the rough scale.
2. **The monthly information.** Which metering company reads the allocators, and does the household already receive the § 6a information, and how: as an e-mail with the figure in its text, as a PDF, or through a portal? Default: ask the landlord; until it arrives, nothing is compared with it.
3. **How the readings arrive.** The phone notification on the 1st of each month and the dashboard (2), radio (3), or both? Default: the phone notification and the dashboard, with the monthly information typed in as a check when it comes.
4. **Radio and § 5 TDDDG.** Only if (3): receiving telegrams addressed to the metering company may fall under the prohibition quoted in 15.3, and if the owner's allocators encrypt, decoding needs the metering company's key. Do you want it, knowing that the legal question is open and that the system does not answer it? It needs an RTL-SDR stick or a wireless M-Bus USB receiver on the server. Default: no; work package 30 is not built.
5. **The monthly information from the mailbox.** Only if it arrives as an e-mail with the figure in its text: should Home Assistant read that mailbox (an internet path, added to R1)? Default: no; you type the figure in.
6. **Outdoor temperature.** The table of monthly means (local; you may enter the real monthly values from DWD), a weather integration (Met.no, from the internet, added to R1), or a sensor you add later? Default: the table.
7. **Prices without a bill.** Enter the monthly heating advance payment for the rough scale (labelled rough), and ask the landlord or the metering company for the last period's price per unit, which is the same for the whole building? Default: the rough scale as soon as you enter the advance; the price per unit when you have it; your electricity contract's price per kWh as a fixed value, or an entity if you have a dynamic tariff.
8. **Base share per room.** Spread over the rooms by floor area (you give the areas), or shown for the flat only? Default: the flat only until areas are given.
9. **Reading day.** The 1st of each month, another day, or no reminder? Default: the 1st.
10. **Cooling costs before the checklist.** Shown and labelled unverified, or hidden until the counter is compared with a meter? Default: shown, labelled.

## 16. Sources

Thermostats and tests
- [heise: the ten best radiator thermostats, 7 Nov 2026](https://www.heise.de/bestenlisten/testsieger/top-10-das-beste-heizkoerperthermostat-im-test-testsieger-heizt-ohne-cloud/1e43f3r)
- [heise: Sonoff TRV Gen2 review](https://www.heise.de/bestenlisten/testbericht/sonoff-trv-gen2-im-test-guenstiges-heizkoerperthermostat-fuer-home-assistant/wh3ff9g)
- [Sonoff TRV Gen2 with Zigbee2MQTT and ZHA](https://localsmarthomeguide.com/articles/sonoff-trv-gen2-home-assistant-setup/)
- [Sonoff TRVZB external temperature sensor, Zigbee2MQTT discussion](https://github.com/Koenkk/zigbee2mqtt/discussions/26308)
- [Bosch Thermostat II [+M]: switching from Matter to Zigbee](https://www.thing-king.de/bosch-heizkoerper-thermostat-ii-m-von-matter-thread-zu-zigbee-umstellen/) and [pairing with Zigbee2MQTT](https://www.thing-king.de/bosch-smart-home-heizkoerper-thermostat-ii-ueber-zigbee2mqtt-mit-home-assistant-verbinden/)
- [Bosch Thermostat II [+M] prices, Geizhals](https://geizhals.de/bosch-smart-home-heizkoerper-thermostat-ii-m-matter-8750002982-a3337738.html)
- [FRITZ!Smart Thermo 302 prices, heise Preisvergleich](https://preisvergleich.heise.de/fritz-fritz-smart-thermo-302-funk-heizkoerperthermostat-20003120-a3712218.html)
- [FRITZ!Smart Thermo 302 with Home Assistant](https://www.einfachgadgets.de/artikel/fritz-smart-thermo-302-home-assistant)
- [FRITZ!DECT 301/302 command delay, simon42 community](https://community.simon42.com/t/dect-301-bzw-302-die-verzoegerungszeit-umgehen/38542)
- [FRITZ! interface documentation](https://fritz.com/en/pages/interfaces)
- [Bosch Thermostat II package contents](https://www.bosch-smarthome.com/de/de/produkte/heizung/heizkoerper-thermostat/) and [FRITZ!Smart Thermo 302 package contents](https://fritz.com/en/products/fritz-smart-thermo-302)
- [Stiftung Warentest: smart radiator thermostats](https://www.test.de/Heizkoerperthermostat-Test-5115581-0/) and [ADAC summary](https://www.adac.de/rund-ums-haus/energie/versorgung/smarte-heizkoerperthermostate/)
- [Aqara W600: valve opening and heating state not reported, Zigbee2MQTT issue 33428](https://github.com/Koenkk/zigbee2mqtt/issues/33428) and [external sensor does not control the valve, Aqara forum](https://forum.aqara.com/t/w600-external-sensor-does-not-control-valve-firmware-issue/341137)

Sensors and coordinators
- [Sonoff SNZB-02P](https://www.berrybase.de/en/sonoff-snzb-02p-temperature-humidity-sensor-temperatur-luftfeuchte-sensor-zigbee-rund) and [SNZB-04P](https://www.berrybase.de/en/sonoff-snzb-04p-door-window-sensor-tuer-und-fensterkontakt-zigbee) at BerryBase
- [Twelve Zigbee sensors tested](https://smarthome-assistant.info/12-zigbee-sensoren-im-test-marktfuehrer-im-vergleich/)
- [Best Zigbee coordinators for Home Assistant 2026](https://smarthomescene.com/top-picks/best-zigbee-coordinators-for-home-assistant/)
- [SMLIGHT 2026 range guide](https://howmation.com/en_UK/blog/article/smlight-2026-range-guide-choosing-right-zigbee-thread-matter-coordinator)

Server and platform
- [Raspberry Pi 5 or N100 mini PC for Home Assistant, 2026](https://raspberry.tips/en/smart-home/home-assistant-hardware-2026-raspberry-pi-5-or-n100-mini-pc)
- [Home Assistant Green pricing change](https://www.nabucasa.com/news/2026-01-08-green-pricing-change/)
- [Home Assistant: deprecating the Core and Supervised installation methods](https://www.home-assistant.io/blog/2025/05/22/deprecating-core-and-supervised-installation-methods-and-32-bit-systems/)

Tenancy
- [Smart thermostats in a rented flat](https://www.drohnen.de/71799/smartes-heizkoerperthermostat-mietwohnung/)

Cooling (read on 1 December 2026)
- [Home Assistant: the Midea integration](https://www.home-assistant.io/integrations/midea/), and its source at the pinned version: [`homeassistant/components/midea` at 2026.10.4](https://github.com/home-assistant/core/tree/2026.10.4/homeassistant/components/midea), with its requirement in [`requirements_all.txt`](https://github.com/home-assistant/core/blob/2026.10.4/requirements_all.txt) and the image's [Dockerfile](https://github.com/home-assistant/core/blob/2026.10.4/Dockerfile)
- [midea-local 12.2.0 on PyPI](https://pypi.org/project/midea-local/12.2.0/) and [its repository](https://github.com/midea-lan/midea-local): the connection, heartbeat, status query and reconnect back-off in `midealocal/device.py`, discovery in `midealocal/discover.py`
- Home Assistant core issues for the PortaSplit: [189923, wrong power, fixed in 2026.11.0](https://github.com/home-assistant/core/issues/189923), [194444, whole degrees](https://github.com/home-assistant/core/issues/194444), [195799, commands in quick succession](https://github.com/home-assistant/core/issues/195799), [192149, error code](https://github.com/home-assistant/core/issues/192149)
- [Midea AC LAN](https://github.com/wuwentao/midea_ac_lan): README (token services, the Wi-Fi module and the cloud, refresh interval), its manifest [at v2026.11.0](https://github.com/wuwentao/midea_ac_lan/blob/v2026.11.0/custom_components/midea_ac_lan/manifest.json) (`midea-lan==2026.11.0`) and [on `main`](https://github.com/wuwentao/midea_ac_lan/blob/main/custom_components/midea_ac_lan/manifest.json) (the library from Git, since commit 66e93ee7 of 26 November 2026), [issue 865](https://github.com/wuwentao/midea_ac_lan/issues/865), [issue 974](https://github.com/wuwentao/midea_ac_lan/issues/974), [issue 1008](https://github.com/wuwentao/midea_ac_lan/issues/1008), and [discussion 853](https://github.com/wuwentao/midea_ac_lan/discussions/853), in which a core maintainer wrote on 24 June 2026 that the integration would be merged into Home Assistant
- [Midea Smart AC](https://github.com/mill1000/midea-ac-py) with its [releases](https://github.com/mill1000/midea-ac-py/releases), [msmart-ng on PyPI](https://pypi.org/project/msmart-ng/), and the library's issues [277, blocked internet access](https://github.com/mill1000/midea-msmart/issues/277) and [303, Follow Me on the PortaSplit](https://github.com/mill1000/midea-msmart/issues/303)
- [ESPHome: the `midea_portasplit` component](https://next.esphome.io/components/climate/midea_portasplit/) and [its pull request](https://github.com/esphome/esphome/pull/18033)
- Guides: [Florian Jensen, connecting the PortaSplit to Home Assistant, 10 August 2026](https://florianjensen.com/2026/08/10/connecting-the-midea-portasplit-to-home-assistant/); Rafael Pfister, [setup, 24 July 2026](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-setup-and-hardening), [token, key and home network, updated 25 October 2026](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-integration) and [the cloud API warnings, updated 25 October 2026](https://rafaelpfister.ch/en/blog/midea-v2-cloud-api-clarified-portasplit-home-assistant)
- [Midea PortaSplit user manual (English)](https://www.midea.com/content/dam/midea-aem/nl/nl-en/air-solutions/air-conditioning/portasplit/portasplit/Portasplit-User-Manual-ENG.pdf), page numbers as printed: operating ranges (page 13), installation through a window or door (pages 16 to 20), ECO and silent (pages 25 to 31), the app (pages 32 and 33), troubleshooting with the 3-minute protection and P1/EH44 (page 36); the [PortaSplit Cool manual](https://www.midea.com/content/dam/midea-aem/nl/nl-en/air-solutions/air-conditioning/portasplit/portasplit-cool/PortaSplit-Cool-Manual.pdf) exists and was not read here

Costs (read on 2 December 2026)
- Heizkostenverordnung at gesetze-im-internet.de: [§ 5, remotely readable devices](https://www.gesetze-im-internet.de/heizkostenv/__5.html), [§ 6, division by consumption](https://www.gesetze-im-internet.de/heizkostenv/__6.html), [§ 6a, the monthly information](https://www.gesetze-im-internet.de/heizkostenv/__6a.html), [§ 7, consumption and base share](https://www.gesetze-im-internet.de/heizkostenv/__7.html), [§ 12, reductions](https://www.gesetze-im-internet.de/heizkostenv/__12.html)
- TDDDG (filed under its former abbreviation TTDSG): [§ 5, the prohibition of interception](https://www.gesetze-im-internet.de/ttdsg/__5.html) and [§ 27, offences](https://www.gesetze-im-internet.de/ttdsg/__27.html); [c't 25/2021, "Selbstableser"](https://www.heise.de/select/ct/2021/25/2028616030220371058) (legal part behind a paywall, not read); [LG Mönchengladbach, 4 S 147/19](https://www.verwalterakademie.de/urteilkurzfassung/funkbasierte-heizkostenverteiler-muessen-frei-auslesbar-sein/) and [AG Frankfurt am Main, 30 C 796/22](https://www.meinmietrecht.de/artikel/funkablesbaren-erfassungsgeraete-vermieter-muss-deren-codes-mitteilen/), as summarised there
- The providers' monthly information: [ista, tenants' questions](https://www.ista.com/de/kontakt-service/mieter-oder-bewohner/faq/) and [EcoTrend](https://www.ista.com/de/loesungen/ecotrend-verbrauchsinformation/); [Techem](https://www.techem.com/de/de/immobilienservices/verbrauchsinformation/ihre-fragen-zur-verbrauchsinformation--hkvo-und-eed); [Brunata-Metrona, BRUdirekt](https://www.brunata-metrona.de/bewohner/verbrauch-und-abrechnung/brudirekt-nutzerportal/); [Minol](https://www.minol.de/uvi-rechte.html); [KALO](https://bewohner-hilfe.kalo.de/start/wie-erhalte-ich-meine-monatliche-verbrauchsinforma)
- Allocators: [ista doprimo 3 radio net, data sheet](https://www.ista.com/fileadmin/media_ista/switzerland_ch/Download_Center/technisches_Datenblatt_doprimo_3_Radio_net_DE.pdf) and [a user leaflet](https://bergedorf-bille.de/fileadmin/user_upload/Genossenschaft/Service/Downloads/Ista_HKV_Bedienungsanleitung_-_doprimo_3_ready.pdf); [Techem radio 4](https://www.techem.com/content/dam/techem/downloads/geraete/heizkostenverteiler/Datenblatt_Elektronischer_Funk-Heizkostenverteiler_1019.pdf.coredownload.pdf), [Techem data III](https://www.techem.com/content/dam/techem/downloads/geraete/smart-system/84204-11-0321-Funk_datalll-E.pdf.coredownload.pdf) and [Techem's explanation of the display](https://www.techem.com/at/de/weitere-infos/techem-insights/tipps-energieffizienz/heizkostenverteiler); [QUNDIS Q caloric 5.5, German data sheet V 2.6 of 3 December 2019](https://hundt.at/pdf/Datenblatt%20Q%20Caloric%205.pdf); [Brunata-Metrona's display](https://www.brunata-metrona.de/haeufige-fragen/was-bedeuten-die-zahlen-und-zeichen-im-display-eines-heizkostenverteilers/); [Minometer M6 to M8 display](https://www.wohnbau-rheinfelden.de/wp-content/uploads/2023/11/Anzeigenablauf_Minometer_M6_M7_M8-2.pdf) and [Minometer M8 radio](https://www.minol.de/wp-content/uploads/sites/9/2025/08/Minol-Datenblatt-Minometer-M8-radio-Elektronischer-Funk-Heizkostenverteiler.pdf); [Zenner caltos E](https://brunata.com/wp-content/uploads/2025/10/DB_EHKV-caltos-E_L868_wMB_EN.pdf); [KALO kaloBLUE K1.5X](https://www.kalo.de/fileadmin/html/building_edit_AB/pdf/220817_KALO_Geraetedatenblatt_Funk-Heizkostenverteiler_1.5X_web.pdf); [Engelmann HCA e2](https://www.engelmann.de/wp-content/uploads/2023/03/5081200002_BA_HCAe2_2023_03_17_de_en_fr_es.pdf); [Sontex 868](https://antap.com.ua/storage/app/uploads/public/670/a8c/4b7/670a8c4b73ddc386870253.pdf); unit and product scale: [Skibatron's FAQ](https://www.skibatron.de/wp-content/uploads/sites/5/2025/01/FAQ-zur-Einheitsskalierung-von-Elektronischen-Heizkostenverteilern_v3.pdf)
- The owner's allocator: [QUNDIS Q caloric 5.5, data sheet of 7 May 2026](https://qundis.com/fileadmin/user_upload/01_Produkte/01_Qcaloric_HKV/02_PDF/02_ENG/QUNDIS_Q_caloric_5.5_datasheet_05-2026.pdf) (type overview, radio features in S and C mode, technical data, display loop on page 8); wmbusmeters [issue 2017](https://github.com/wmbusmeters/wmbusmeters/issues/2017), [issue 766](https://github.com/wmbusmeters/wmbusmeters/issues/766), [the commit adding `QDS,3a,08` to `qcaloric`](https://github.com/wmbusmeters/wmbusmeters/commit/5e7528247e), [the driver at tag 3.1.1](https://github.com/wmbusmeters/wmbusmeters/blob/3.1.1/drivers/src/qcaloric.xmq), [the Docker image's tags](https://hub.docker.com/r/wmbusmeters/wmbusmeters/tags); [marty90/mbus-qcaloric-ha](https://github.com/marty90/mbus-qcaloric-ha)
- Radio: [wmbusmeters](https://github.com/wmbusmeters/wmbusmeters) and [its drivers](https://wmbusmeters.org/drivers/), [the discussion about Techem's keys](https://github.com/orgs/wmbusmeters/discussions/1312), [the add-on's documentation](https://raw.githubusercontent.com/wmbusmeters/wmbusmeters-ha-addon/main/wmbusmeters-ha-addon-edge/DOCS.md); [rtl_433](https://github.com/merbanan/rtl_433)
- Home Assistant: [ista EcoTrend](https://www.home-assistant.io/integrations/ista_ecotrend/) and its source at the pinned version in [`homeassistant/components/ista_ecotrend`](https://github.com/home-assistant/core/tree/2026.10.4/homeassistant/components/ista_ecotrend); [long-term statistics](https://www.home-assistant.io/docs/configuration/long-term-statistics/), and the recorder's purge and the sensor statistics' reset rule in [`recorder/purge.py`](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/recorder/purge.py) and [`sensor/recorder.py`](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/sensor/recorder.py); [the statistics tool](https://www.home-assistant.io/docs/tools/dev-tools/); [the Energy dashboard](https://www.home-assistant.io/docs/energy/); [`utility_meter`](https://www.home-assistant.io/integrations/utility_meter/) and [`integration`](https://www.home-assistant.io/integrations/integration/); [Met.no](https://www.home-assistant.io/integrations/met/), [Open-Meteo](https://www.home-assistant.io/integrations/open_meteo/), [DWD weather warnings](https://www.home-assistant.io/integrations/dwd_weather_warnings/)
- The PortaSplit's energy: the Midea integration's [`sensor.py` at 2026.10.4](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/midea/sensor.py); `midea-local` [12.2.0, the air conditioner](https://github.com/midea-lan/midea-local/blob/v12.2.0/midealocal/devices/ac/__init__.py) and [its messages](https://github.com/midea-lan/midea-local/blob/v12.2.0/midealocal/devices/ac/message.py), [15.0.0, the air conditioner](https://github.com/midea-lan/midea-local/blob/v15.0.0/midealocal/devices/ac/__init__.py) and [its per-model exceptions](https://github.com/midea-lan/midea-local/blob/v15.0.0/midealocal/const/climate_exceptions.py); [core issue 189923](https://github.com/home-assistant/core/issues/189923)
- Outdoor temperature: [DWD hourly air temperature, open data](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/), [DWD degree days (VDI 3807), free](https://www.dwd.de/DE/leistungen/gtz_kostenfrei/gtz_kostenfrei.html) and [as open data](https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/heating_degreedays/hdd_3807/)
- Ways in: [the companion apps' actionable notifications](https://companion.home-assistant.io/docs/notifications/actionable-notifications/) (text input, the limits of actions per platform, the event `mobile_app_notification_action`); [Home Assistant's IMAP integration](https://www.home-assistant.io/integrations/imap/) and its source at the pinned version in [`homeassistant/components/imap`](https://github.com/home-assistant/core/tree/2026.10.4/homeassistant/components/imap) (the event `imap_content`, the message size limits, `imap.fetch_part`); [AI-on-the-edge-device](https://github.com/jomjol/AI-on-the-edge-device)
- More of the recorder at the pinned version: the dip and reset handling in [`sensor/recorder.py`](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/sensor/recorder.py) and a damaged database moved aside in [`recorder/util.py`](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/recorder/util.py); [DWD monthly station values](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/monthly/kl/)
- Degree-days: the DWD's glossary entry ["Gradtage"](https://www.dwd.de/DE/service/lexikon/Functions/glossar.html?lv2=100932&lv3=101064) (VDI 3807: 20 °C room temperature, days with a mean below 15 °C) and [its description of the monthly degree-days as open data](https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/heating_degreedays/hdd_3807/recent/BESCHREIBUNG_derivgermany_techn_monthly_heating_degreedays_hdd_3807_recent_de.pdf); [Gradtagzahl](https://de.wikipedia.org/wiki/Gradtagzahl) (20/15 after VDI 2067 and DIN 4108-6)
- One kelvin less: [BUND Naturschutz, "Richtig heizen"](https://www.bund-naturschutz.de/oekologisch-leben/energie-sparen/richtig-heizen) and [Umweltbundesamt, "Heizen, Raumtemperatur"](https://www.umweltbundesamt.de/umwelttipps-fuer-den-alltag/heizen-bauen/heizen-raumtemperatur) (updated 4 November 2026)
