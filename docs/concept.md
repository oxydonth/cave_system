# cave_system — concept

This document describes the system as it is built. What is not built yet begins with **Planned (work package N).** Owner: Max.

How the build is split up is in [work-packages.md](work-packages.md).

**Contract sections.** The names in these sections are contracts: a pull request that changes one updates it here. `tests/docs/contracts.py` reads this list.

- 4.1 Runtime services
- 4.2 Code and state are separate
- 4.4 The `cave` command
- 4.5 Contracts between components
- 4.6 Updates from Home Assistant
- 5.1 Configuration of the heating
- 5.2 Entities of the heating
- 6.1 When a battery will be low
- 6.2 Names the parts share
- 13.5 Garage door: configuration and entities
- 14.5 Cooling: configuration and entities
- 15.9 Costs: configuration and entities
- 17.4 Laundry: configuration and entities
- 18.4 Lamps and the remote: configuration and where the behaviour lives
- 19.4 Parcels: configuration and entities
- 20.4 The indoor camera: configuration and entities
- 21.3 Bin days: configuration and entities
- 22.5 Official weather warnings: configuration and entities
- 23.3 The TV: configuration and entities
- 24.3 The shopping list and the appointments: configuration and entities

## 1. What we are building

A home automation system for a flat in Germany that runs entirely on a small server at home.
Heating comes first: every hot-water radiator is controlled per room, on a schedule, with pauses while a window is open and a setback while nobody is home.
The garage door is the second thing it operates (section 13), and a portable air conditioner that cools a room in summer the third (section 14).
It also shows what heating and cooling cost, per room and per period, and what a change would save (section 15).
Home Assistant provides the device support, the web UI and the phone apps.
This repository provides everything around it: the deployment, the heating logic, the dashboard, simulated devices for testing, and the pipeline that ships tested changes to the server.

Requirements, referenced by ID in the work packages:

| ID | Requirement |
|---|---|
| R1 | **Local.** Every control path of the heating, the garage door, the cooling and the lamps works with the internet unplugged. The internet is used only for what the first table of [section 10.1](#101-what-leaves-the-home-and-what-comes-in) lists: the server's updates and the integrations' icons in every home, push notifications to a phone, and optional parts, each off until the household sets it up. |
| R2 | **Heating first.** Per-room radiator control with schedules, window-open pause, away setback and boost. Thermostats that accept an external temperature (Sonoff, Bosch) regulate on the room sensor instead of the sensor next to the hot radiator; FRITZ! thermostats regulate on their own sensor, which the FRITZ!Box corrects from a FRITZ!Smart Control 440 room sensor where the room has one; with a room sensor the FRITZ!Box cannot use, such as a Bluetooth one, `cave_heating` corrects the target it sends them instead, where the room asks for it (section 5.13). |
| R3 | **Connects to every recommended product** in section 3. Each has a simulated counterpart, device integration tests exercise each one through Home Assistant, and the same checks can be run against the real device. |
| R4 | **Web UI.** Home Assistant's frontend plus a heating dashboard generated from the room configuration. |
| R5 | **Phone apps.** The official Home Assistant apps for Android and iOS work from day one. A custom app stays possible later (section 7). |
| R6 | **Reproducible.** A fresh server becomes the same working system from this repository, one `.env` file and the latest backup. Without a backup the system still comes up, but devices have to be paired again and schedules start from defaults. |
| R7 | **Tested before it reaches home.** Every change runs in CI against the simulated devices. |
| R8 | **Safe self-update.** The server pulls released versions on its own and rolls back if the new version is unhealthy. An administrator can also start that update from Home Assistant, and nothing else (section 4.6). |
| R9 | **Fails gently.** If the server is down, radiators keep their last setpoint and their built-in frost protection. A radiator that was off at that moment, because of an open window or a room switched off, stays off with frost protection only. |
| R10 | **The garage door, safely.** The door is shown, opened and closed from the dashboard and the phone app, and opens by itself when the owner arrives by car. The system never closes it by itself, opens it by itself only under the arrival rule, sends one impulse per command, and stops when the door does not do what was asked (section 13). |
| R11 | **Cooling, never against the heating.** A portable air conditioner cools a room by its temperature, on a schedule, and not while nobody is home. The system never cools a room while one of its radiators is not confirmed off, uses the unit for cooling and nothing else, protects its compressor with minimum run and off times, and gives way to a change made at the unit for a bounded time (section 14). |
| R12 | **Costs, honestly.** Heating and cooling costs are shown per day, month and season and per room, from what was billed and read, priced with the owner's prices. Every figure says whether it was billed, read or estimated; an estimate never changes a figure that was read. Showing and calculating costs never changes the heating or the cooling (section 15). |

Out of scope for now: underfloor heating, boiler or heat-pump integration, a custom phone app, voice control, and community add-ons installed through HACS (the repository's own two dashboard cards of work package 70 are not such add-ons, section 10).
Section 11 says how each could be added later.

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

Pinned versions at the time of writing: Home Assistant 2026.12.4 (moved by hand together with the test library, as work package 15 moved it to 2026.11.3; the tests run against the same release through Home Assistant's own test library `pytest-homeassistant`, whose release numbers follow Home Assistant's, and which replaced the community's `pytest-homeassistant-custom-component` when that was retired in November 2026), Zigbee2MQTT 2.14.3, Mosquitto 2.0.23, Python 3.14 for development and inside the Home Assistant container.

**What goes into YAML and what into Python.**
An automation, generated by `tools/` or written in a package of `homeassistant/packages/`, takes a trigger, a few conditions and an action, and remembers nothing of its own.
What has states, waits more than once on the way, or has to remember something, also across a restart, goes into an integration: there the rules are a pure module with unit tests, while a sequence put together from template strings can only be tested through Home Assistant.
The notification package, and the TV's automations for the welcome and for a film (section 23), are past this line already: they stay as they are until they are next changed, and are no pattern for something new.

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
| **FRITZ!Smart Control 440** | Room temperature and humidity without Zigbee; the FRITZ!Box's external sensor for a FRITZ! thermostat | about €58–66 (Geizhals, 5 December 2026) | DECT ULE → FRITZ!Box → "FRITZ!SmartHome" integration | Fake FRITZ!Box (work package 19) |
| **FRITZ!Smart Control 350** | Window and door contact without Zigbee | about €37–50 (Geizhals, 5 December 2026) | same | Fake FRITZ!Box (work package 19) |
| **SMLIGHT SLZB-06MG24** (Ethernet/PoE) | Zigbee coordinator | €40–45 | TCP → Zigbee2MQTT | Not simulated; Zigbee2MQTT itself is replaced by the simulator |
| **FRITZ!Box** (already owned) | Router, presence, VPN, DECT base | — | "FRITZ!Box Tools" and "FRITZ!SmartHome" integrations | Smart-home API faked; presence replaced by a test entity |
| **Shelly 1 Gen4** | Presses the garage door opener's push-button input with its relay; its input reads the door contact | €16–20 (the owner's research, 29 November 2026) | Wi-Fi → "Shelly" integration, on the home network | Simulated Shelly (work package 21) |
| **Wired reed contact** (for example an MC-38) | Says whether the garage door is closed | €2–6 | Wired to the Shelly's input | The door model behind the simulated Shelly |
| **Hörmann SupraMatic E, series 2** (already owned) | Garage door opener | — | Its terminals for an external push-button; it has no interface of its own | The door model behind the simulated Shelly |
| **Shelly Plug M Gen3** (S3PL-30110EU), two, ordered by the owner on 15 December 2026 | Switches a lamp: a plug with a Schuko socket that measures the lamp's power and restores its last state after a power cut (section 18) | — | Wi-Fi → "Shelly" integration, on the home network | Simulated Plug M Gen3 (work package 64) |
| **Midea PortaSplit** (already owned) | Portable split air conditioner that cools one room in summer | — | Wi-Fi → Home Assistant's own "Midea" integration, on the home network (port 6444/TCP) | Simulated PortaSplit (work package 24) |
| **Xiaomi LYWSD03MMC** with pvvx's custom firmware, optional | Room temperature and humidity, shown; for a FRITZ! thermostat the number for its offset | not researched | Bluetooth LE (BTHome) → the server's own adapter, or an ESPHome Bluetooth proxy → Home Assistant's own "Bluetooth" and "BTHome" integrations | Not simulated; the host's Bluetooth and the container's access are (work package 36) |

Why these:

- **Sonoff TRV Gen2** is heise's pick for Home Assistant (rated 4.5 of 5 on 1 November 2026): PID regulation, an input for an external room temperature, and three weekly plans stored on the device.
  It needs Zigbee2MQTT 2.12.1 or newer, which the pinned version satisfies.
  It only went on sale on 20 August 2026 and there are scattered early reports of connection drop-outs, so **buy one or two first** and check fit and noise on your own valves before equipping every radiator.
  Sonoff states up to six months on two AA cells.
- **Sonoff TRVZB** is the three-year-old predecessor: larger and louder, but well understood and driven by the same integration. Use it if the Gen2 disappoints.
- **Bosch Thermostat II [+M]** costs twice as much and is the choice where motor noise matters, typically a bedroom.
  It ships in Matter mode; it is switched to Zigbee on the device and paired with its install code.
  The Bosch controller is not needed.
- **FRITZ!Smart Thermo 302** talks straight to the FRITZ!Box you own, with DECT range that usually covers a whole flat.
  Home Assistant polls the FRITZ!Box locally every 30 seconds; a new setpoint reaches the valve after about three minutes (up to fifteen on the older 301).
  It was rated "gut (1.9)" and price tip by Stiftung Warentest in 2023 as the FRITZ!DECT 302. It is the right choice for a room the Zigbee network does not reach, or if you would rather not run Zigbee at all.
  It cannot use a Zigbee room sensor; it regulates on its own, which the FRITZ!Box can correct from a FRITZ!Smart Control 440 room sensor (its automatic offset, AVM's knowledge base article 3422).
- **FRITZ!Smart Control 440 and 350** give a home without Zigbee a room sensor and window contacts, on the same FRITZ!Box.
  The 440 serves twice: in the box as the thermostat's external sensor, so that the thermostat regulates on the room's temperature, and in `heating.yaml` as the room's temperature and humidity sensor.
  The 350's alarm is a window under `windows:`.
  Home Assistant asks the box every 30 seconds, so a window reaches the heating up to 30 seconds later than a Zigbee contact's; the 440's buttons reach it not at all.
- **One room sensor per room**, placed away from the radiator, is what makes regulation accurate: the thermostat's own sensor sits next to the hot radiator and reads high.
- **A contact on every window that gets opened** lets the heating pause during airing (Stoßlüften) instead of heating the street.
- **A Bluetooth room sensor** (work package 36, `docs/bluetooth-sensors.md`) is the cheap way to see a room's real temperature and humidity without Zigbee.
  Any sensor entity can be a room's `temperature_sensor` and `humidity_sensor` (section 5.1), so it needs nothing of `cave_heating`.
  A FRITZ! thermostat still regulates on its own reading; the sensor gives the number for its offset in the FRITZ!Box.
  It needs Bluetooth on the server, which is set up only when the owner asks (section 11) and costs the container rights (section 10), or an ESP32 as a Bluetooth proxy.
  The firmware's author no longer recommends buying the LYWSD03MMC, because units made since 2025 may be a defective version; the guide says how to tell.
- **A network-attached coordinator** can sit centrally in the flat, away from the server and the router.
  Battery-powered Zigbee devices do not relay for each other; if a room turns out to be out of reach, add a mains-powered Zigbee plug in between as a relay, or use a FRITZ!Smart Thermo 302 there.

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

- German radiator valves almost always have an M30 × 1.5 thread, which all thermostats above fit directly.
  Danfoss RA, RAV and RAVL valves need an adapter.
  The Sonoff thermostats include all three; the Bosch includes RA and RAVL; the FRITZ!Smart Thermo 302 includes RA only.
  Other adapters are bought separately.
- Tenants may generally replace the thermostat heads without asking the landlord, because the valve itself is not touched. Keep the original heads and refit them when moving out.

## 4. Architecture

```mermaid
flowchart LR
  subgraph home["Home network"]
    subgraph box["Server: Debian + Docker Compose"]
      ha["Home Assistant<br/>+ cave_heating"]
      opt["Optional integrations"]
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
  ext["Services outside<br/>that a home may ask"]

  zdev <-- "Zigbee" --> coord
  coord <-- "TCP or USB" --> z2m
  z2m <-- "MQTT" --> mq
  mq <-- "MQTT" --> ha
  fdev <-- "DECT ULE" --> fb
  fb <-- "local HTTP API" --> ha
  opt --- ha
  ha -. "only when set up" .-> ext
  ui <-- "HTTP + WebSocket, port 8123" --> ha
  ops -- "pulls releases, outbound only" --> gh
```

### 4.1 Runtime services

Service names and ports are part of the contract between work packages.

| Compose service | Image | Role | Network |
|---|---|---|---|
| `homeassistant` | `ghcr.io/home-assistant/home-assistant` | Devices, automation, web UI, API. Loads `cave_heating`. | Host network, port 8123 on the LAN |
| `mosquitto` | `eclipse-mosquitto` | MQTT broker with password authentication and one login per client (Home Assistant, Zigbee2MQTT, wmbusmeters, the broker's health check; the simulator's too in the demo and the pipeline), created by `init`, `update`, `restore` and `demo` (sections 4.2 and 4.4). Each client logs in with its own login only, and the access control list `mosquitto/acl`, tracked and mounted read-only beside `mosquitto.conf`, lets each login read and write only the topics its client uses, nothing else (section 10). Its entry point `mosquitto/entrypoint.sh` gives the broker its own copy of the list at every start | Port 1883 on `127.0.0.1` and on the Compose network only |
| `zigbee2mqtt` | `ghcr.io/koenkk/zigbee2mqtt` | Zigbee network, pairing, firmware updates. Compose profile `zigbee`, so the stack also starts without a coordinator. | Web UI on port 8080 on the LAN, protected by a token |
| `wmbusmeters` | `wmbusmeters/wmbusmeters`, `release-3.1.1` or newer, pinned by digest | Receives the heat cost allocators' radio telegrams (section 15.3) with the receiver of `CAVE_WMBUS_RECEIVER` and `CAVE_WMBUS_DEVICE` (an RTL-SDR stick corrected by `CAVE_WMBUS_PPM`), decodes those of the allocators `./cave apply` configured, and publishes them to Mosquitto with its own login, `wmbusmeters`, which may read and write `cave/radio/#` and nothing else. Compose profile `radio`, so the stack starts without it. Its entry point is `wmbusmeters/entrypoint.sh` of the checkout, which makes the device with `wmbusmeters/receiver.sh` | No port; Mosquitto through the Compose network |
| `sim` | built from `sim/` | Simulated devices. Only in the overlay `compose.sim.yaml` used by the demo and CI, never at home. | Fake FRITZ!Box on `127.0.0.1:8480`, control API on `127.0.0.1:8481`, simulated Shelly of the garage door on `127.0.0.1:8482`, the two simulated Shelly Plug M Gen3 of the lamps on `127.0.0.1:8483` and `127.0.0.1:8484`, simulated PortaSplit on `127.0.0.1:6444` with its discovery on UDP `127.0.0.1:6445`, MQTT through the Compose network |

Home Assistant runs on the host network and therefore reaches the broker and the simulators through `127.0.0.1`, never by Compose service name.

Zigbee2MQTT publishes its devices to Home Assistant through MQTT discovery under the prefix `homeassistant`, with device state under `zigbee2mqtt/<name>`.
The entity IDs Home Assistant derives from it follow Zigbee2MQTT's scheme: the device's friendly name in lower case with spaces as underscores, followed by the property where there is one.

### 4.2 Code and state are separate

- **Code.** The repository checkout, mounted **read-only** into the containers

  `compose.yaml`; `homeassistant/configuration.yaml`, `homeassistant/packages/` and `homeassistant/www/`; `custom_components/`, each integration by itself; `tools/`; `mosquitto/`; `wmbusmeters/` (the entry point of the service `wmbusmeters`)

- **State.** `CAVE_DATA`: `/var/lib/cave` on the server, `./data` in a development checkout; never in Git

  Home Assistant's `/config`: `.storage`, the database, `secrets.yaml`, `automations.yaml`, `scripts.yaml`, `scenes.yaml`, **`cave/heating.yaml`** (the description of the home, as edited), **`cave/.applied/heating.yaml`** (the last version that passed validation), for each optional file of the home (the table of 4.5) **`cave/<file>`** (as edited) and **`cave/.applied/<file>`** (the last version that passed validation), **`www/`**, the owner's own files, which Home Assistant serves at `/local/` and in which `www/cave` is where the release's cards are mounted read-only, **`dashboards/heating.yaml`**, for the wall dashboard and its neon look, **`dashboards/wall.yaml`** and **`dashboards/neon.yaml`**, for the month in numbers **`dashboards/month.yaml`**, for the floor plan's **`dashboards/floor_plan.yaml`**, and for the page of the optional parts **`dashboards/extras.yaml`** (all generated from the applied copies), **`cave/.automations/`** (the automations generated from the applied copies, such as those of the lamps and of their remote; 4.5 and section 18.4), and `.cave/token`, and in a home with bin days **`cave/bins.ics`** (the city's calendar, which holds the home's address; mode 0600) and **`cave/.applied/bins-dates.json`** (section 21.3).
  Zigbee2MQTT's data: its configuration with the network key, the device database, the coordinator backup.
  Mosquitto's data.
  In a home with allocators by radio, `wmbusmeters/` (mode 0700): `wmbusmeters.conf` and `wmbusmeters.d/<radiator>`, one meter file per allocator in service with its serial number, driver and key (mode 0600), written by `apply` from the applied cost configuration and mounted read-only into the service `wmbusmeters` (section 15.9).

- **Secrets.** `.env` in the checkout on the server, created by `./cave init`, mode 0600, never committed

  Generated passwords and tokens, FRITZ!Box credentials

- **Outside the home.** On the server, only where set up (`provision-host.sh --offsite`); never in Git, in `CAVE_DATA` or in a backup

  `/etc/cave/offsite` (root, 0700): the `age` keys.
  `/var/lib/cave-offsite`: the settings of `rclone` (`config/rclone.conf`, the access to the provider) and the encrypted file while it is sent (`outbox/`), both reachable by the user `cave-offsite`, who is in no group but its own and can read neither the archives nor `.env` nor a key.
  `/var/lib/cave-offsite/private` (root, 0700): the command's record, which alone decides what is deleted or accepted, its lock, and a download while it is checked.
  `CAVE_DATA/.cave/offsite.json`: a summary of the record for `status` and `watch`, never read back to decide anything.
  None of these is state that a backup holds.

`/config` is the state directory.
The tracked pieces are mounted into it read-only as directories; `configuration.yaml` is the only single-file mount.
A changed checkout takes effect when the containers are recreated, which `cave up` does for every container and `cave update` for every container that runs something the release changes: its image, its Compose definition or a file of the checkout mounted into it (work package 47, section 9).

Home Assistant does not create the files its configuration includes, so `cave init` creates `secrets.yaml`, empty `automations.yaml`, `scripts.yaml` and `scenes.yaml`, a starter `cave/heating.yaml` with no rooms together with its applied copy, and a placeholder for each dashboard.
It creates none of the optional files of 4.5: each part is optional, and a home without it has none of its files; a home without lamps, cameras and a TV has no `cave/.automations` either.

Because code is read-only and state lives elsewhere, moving the server to another release is a `git checkout` plus recreating the containers that run something it changes, and a backup is a copy of `CAVE_DATA` and `.env`.

**The `.env` file.** `./cave init` writes every variable; `.env.example` documents them.

| Variable | Set by | Read by | Meaning |
|---|---|---|---|
| `CAVE_DATA` | init, default as above | Compose, every command | State directory |
| `TZ` | init, default `Europe/Berlin` | all services; `cave bootstrap` for Home Assistant's own time zone, units, country and currency, which are not in `configuration.yaml` | Time zone |
| `COMPOSE_PROFILES` | owner; empty, `zigbee` once a coordinator is connected, `radio` for the allocators by radio, or both separated by a comma | Compose; `up` makes the directory `wmbusmeters/` before Compose would make it as root | Whether Zigbee2MQTT and wmbusmeters run |
| `CAVE_MQTT_USER`, `CAVE_MQTT_PASSWORD` | init, password generated | Mosquitto's password file, bootstrap | Home Assistant's broker login (the one `bootstrap` stores in its MQTT entry), and only Home Assistant's. The name is `cave`: the access control list `mosquitto/acl` gives Home Assistant's topics to that login, so `check` and `up` refuse another |
| `CAVE_MQTT_Z2M_PASSWORD`, `CAVE_MQTT_WMBUS_PASSWORD`, `CAVE_MQTT_HEALTH_PASSWORD` | init, generated; completed by `update` as root, `restore` and `demo` | Mosquitto's password file; each its own client, through `compose.yaml`: Zigbee2MQTT, wmbusmeters, the broker's health check | The passwords of the logins `zigbee2mqtt`, `wmbusmeters` and `healthcheck` (the broker's own health check), each one's alone; a client is given its own and no other. The names are fixed. In the demo's `demo.env` and the pipeline the simulator's, `CAVE_MQTT_SIM_PASSWORD` (login `simulator`, given to the simulator by `compose.sim.yaml`), is added, and is never in a home's `.env` or password file |
| `CAVE_HA_OWNER_NAME`, `CAVE_HA_OWNER_USER`, `CAVE_HA_OWNER_PASSWORD` | init, password generated | bootstrap | Home Assistant's owner account |
| `CAVE_Z2M_SERIAL_PORT`, `CAVE_Z2M_ADAPTER` | owner | Zigbee2MQTT | Coordinator address (`tcp://<address>:6638` or a `/dev/serial/by-id/` path) and driver (`ember` or `zstack`) |
| `CAVE_Z2M_FRONTEND_TOKEN` | init, generated | Zigbee2MQTT | Token for its web UI |
| `CAVE_FRITZ_HOST`, `CAVE_FRITZ_USER`, `CAVE_FRITZ_PASSWORD` | owner, optional | bootstrap | FRITZ!Box address and login for the two integrations |
| `CAVE_AUTO_UPDATE` | init, default `1` | the nightly update (`cave update --auto`, started by its timer); the release file (4.6) | `0` means manual updates only: the timer installs nothing, while the Install button in Home Assistant and `sudo ./cave update` still do |
| `CAVE_UPDATE_RESTART` | owner, optional; init writes it empty | update; the release check (4.6) | `all`: every update stops and starts the whole stack and its snapshot holds all of the state, as before work package 47. Empty: an update restarts only the services that run something the release changes (section 9). Any other value counts as `all` |
| `CAVE_BACKUP_DIR`, `CAVE_BACKUP_KEEP`, `CAVE_BACKUP_KEEP_WEEKS`, `CAVE_BACKUP_KEEP_MONTHS`, `CAVE_BACKUP_COPY_TO` | init writes `/var/backups/cave`, `14`, empty; the two others are optional, `4` and `3` | backup, `cave status`, `cave watch` | Archive directory; how many days' (at least 1), ISO weeks' and calendar months' (from 0) newest archives are kept (section 11); optional second location |
| `CAVE_OFFSITE_TO`, `CAVE_OFFSITE_KEEP_DAYS`, `CAVE_OFFSITE_KEEP_MONTHS` | owner, optional; init writes empty, `7`, `6` | `cave offsite`, `cave watch`, `cave status` | Where the encrypted copy of the newest backup goes (`<remote>:<path>` of rclone), and how many days' and months' newest files stay there. Empty: nothing leaves the server |
| `CAVE_ALERT_URL` | owner, optional; init writes it empty | `cave watch`, update, backup, restore | Where alerts that do not depend on Home Assistant are posted (4.5). Empty: nothing leaves the server |
| `CAVE_SILENCE_URL` | owner, optional; init writes it empty | `cave watch`, `cave status`, `cave restore` | A topic on an ntfy server outside the home (v2.16.0 or newer) for the alarm of a silent home (4.5): the server sends there every 15 minutes. A token as in `CAVE_ALERT_URL`. Empty: no alarm |
| `CAVE_WMBUS_RECEIVER`, `CAVE_WMBUS_DEVICE` | owner, optional; init writes them empty | wmbusmeters | The allocators' radio receiver (section 15.3): `im871a`, `iu891a`, `amb8465` or `cul` with the stick's `/dev/serial/by-id/` path, or `rtlwmbus` for an RTL-SDR stick with its one node `/dev/bus/usb/BBB/DDD` (never the whole `/dev/bus/usb`). The device is passed into the container, which has no capability but `DAC_OVERRIDE` (never `DAC_READ_SEARCH`, which opens `open_by_handle_at` in Docker's seccomp profile); without a receiver the service refuses to start |
| `CAVE_WMBUS_PPM` | owner, optional; init writes it empty | wmbusmeters | An RTL-SDR stick's frequency correction in ppm, a whole number from -1000 to 1000, passed to wmbusmeters as `rtlwmbus(ppm=<n>)` (issue #94): a cheap stick without a temperature-compensated crystal can be tens of ppm off (rtl-wmbus's author had to tune 50 kHz, about 58 ppm, below 868.95 MHz). Only with `CAVE_WMBUS_RECEIVER=rtlwmbus`; `cave check` and the service's entry point refuse any other value |
| `CAVE_WEATHER_LOCATION` | owner, optional; init writes it empty | bootstrap | Where Met.no is asked for the outdoor temperature (5.7): `<latitude>,<longitude>,<elevation in metres>`, all three; bootstrap rounds them to two decimals and 10 m before Home Assistant stores them. Empty: no Met.no entry, nothing is sent |

`CAVE_POWER_GUARD_LOW` is not a key of `.env`: it is the level in percent at which the power guard acts (8), set in a drop-in of `cave-power-guard.service` ([operations.md](operations.md)).

**The update's two directories** (section 4.6), through which Home Assistant and the server exchange the release file and the update request: `CAVE_DATA/.cave/update/status/` (the release file and the last request, mounted read-only into the Home Assistant container) and `CAVE_DATA/.cave/update/request/` (the request, mounted read-write), below `CAVE_DATA/.cave/update/`.
All three belong to the owner of `CAVE_DATA`, the service user, modes 0755, 0755 and 0700 for `.cave/update`, `status/` and `request/`.
Like the lock and `.cave/ops` they are records of the commands, in no snapshot and no backup.
They add no variable.

**The backup's record**, `CAVE_DATA/.cave/backup.json`, written by `cave backup` and read by `cave status` and `cave watch` (readable by the service user), in no snapshot and no backup: `state_size` and `database_size` (the bytes of the state and of its largest SQLite database), `archive` and `archive_state_size` (the last archive written and the state's size then), and `places`, per place (`directory`, `copy`) `count`, `room` (archives that would have been kept were deleted for room), `needed` (the bytes the last backup needed there and did not find, or `null`), `good` (the newest archive without unreadable databases) and `bad` (archives known not to be it), each with its `name`, `size` and `mtime_ns`, `held` (the bytes that have to be free there before anything more is deleted for room, or `null`) and `held_for` (the archive whose deletion set it; while that file is there, `held` means nothing).

### 4.3 Repository layout

```
compose.yaml              production stack
compose.sim.yaml          overlay adding simulated devices (demo, CI)
compose.bluetooth.yaml    optional overlay giving Home Assistant Bluetooth; linked as compose.override.yaml
cave                      command-line entry point
ops/update-steps.txt      the releases that an update must not jump over (section 9)
ops/cave_ops/             the cave command: Python, standard library only
  commands/               one module per command
homeassistant/
  configuration.yaml
  packages/               notifications and helper entities
  heating.example.yaml    starter copied to the state directory by cave init
custom_components/        the integrations: cave_heating, one for each optional file that has one (4.5), cave_push (section 6), cave_update (4.6)
sim/                      simulator package, demo home, Dockerfile
tools/                    bootstrap and dashboard generator; run inside the Home Assistant container
wmbusmeters/              the entry point of the wmbusmeters service and its receiver.sh (allocators by radio)
shelly/                   a script the owner pastes into a plug: it tells when the server is silent
scripts/                  provision-host.sh, systemd units and the host's own scripts (host/)
tests/                    unit, integration and end-to-end tests
docs/
.github/workflows/
```

### 4.4 The `cave` command

One entry point on the server and in CI.
It is Python using only the standard library, must run on Python 3.11 or newer, and calls `docker compose` and `git`.
Each command is its own module, so work packages add commands without touching each other's files.

- **`init`.** Creates the state directories and the files listed in 4.2, generates secrets, writes `.env` and the broker's password file with a login for every client. Changes nothing when run again.
- **`up`, `down`, `restart`, `ps`, `logs`.** Wrap Compose for the active profiles. `up` refuses a `CAVE_MQTT_USER` other than `cave` (4.2).
- **`check`.** Validates the Compose file, that `CAVE_MQTT_USER` is the login the broker's access control list names (4.2), the radio receiver's settings in `.env` where the radio is used (`CAVE_WMBUS_PPM`, section 15.3), and the Home Assistant configuration in the pinned image, on a copy of `/config`, never on the live one, because Home Assistant's check writes back a stored file a newer Home Assistant migrates.
  It holds the lock while it makes the copy and checks; the copy is removed afterwards.
  Run as root, it makes the copy in its own `CAVE_DATA/.cave/ops/check`; run as the service user, in `CAVE_DATA/.cave/check`, which like the lock and `.cave/ops` is in no snapshot and no backup, and it leaves out the files that only root may read and names them.
- **`version`.** Prints the release that is checked out and the image versions.
- **`apply`.** Validates `cave/heating.yaml`, `cave/costs.yaml` against it where that file exists, `cave/garage.yaml` where that file exists, `cave/cooling.yaml` against `cave/heating.yaml` where that file exists, `cave/lamps.yaml` against `cave/heating.yaml`, and `cave/garage.yaml` in a home with a garage door, where that file exists, `cave/laundry.yaml` where that file exists, `cave/parcels.yaml` where that file exists, `cave/cameras.yaml` against `cave/heating.yaml` and, in a home that has them, `cave/garage.yaml`, `cave/lamps.yaml` and `cave/laundry.yaml`, where that file exists, `cave/bins.yaml` where that file exists, `cave/dwd.yaml` where that file exists, `cave/batteries.yaml` where that file exists, `cave/tv.yaml` against `cave/heating.yaml`, and `cave/lamps.yaml` in a home with lamps, where that file exists, `cave/household.yaml` against `cave/heating.yaml` where that file exists (section 24), and `cave/plan.yaml` against `cave/heating.yaml` and, where those files exist, `cave/lamps.yaml`, `cave/laundry.yaml`, `cave/tv.yaml` and `cave/cameras.yaml`, where that file exists; it refuses a `www/cave` of the owner's that holds anything.
  In a home with a camera it validates `cave/cameras.yaml` too, against `cave/heating.yaml` and, where they exist, `cave/garage.yaml`, `cave/lamps.yaml` and `cave/laundry.yaml` (section 20.4).
  If all are valid: stores them as the applied copies, takes the dates of `cave/bins.ics` where `cave/bins.yaml` exists (section 21) (and removes the applied copy of an optional file whose edited file is gone), regenerates the dashboard and the lamps' automations (4.5) from them, and tells Home Assistant to reload `cave_heating`, `cave_costs` while costs are or were configured, `cave_garage` while a garage door is or was configured, whose reload restarts the door only when the applied copy differs from what runs, `cave_cooling` while cooling is or was configured, whose reload likewise changes nothing when the applied copy reads the same, `cave_laundry` while laundry is or was configured, whose reload likewise changes nothing when the applied copy reads the same, `cave_parcels` while parcels are or were configured, whose reload only reads the mailbox again when the applied copy reads the same, `cave_bins` while bins are or were configured, whose reload takes the dates anew, `cave_dwd` while weather warnings are or were configured, whose reload changes nothing when the applied copy reads the same, `cave_batteries` while the battery forecast is or was configured, likewise, and its automations while lamps are or were configured, or the generated automations differ from what it was last told to load.
  If any is not: reports the errors and changes nothing.
- **`bootstrap`.** First-run setup of Home Assistant (section 8).
- **`demo`.** Starts the stack with simulated devices, with the demo's own applied copies, dashboard and lamps' automations, its invented floor plan, and the broker's logins of the demo's own `demo.env`, the simulator's among them, with which the simulator logs in.
- **`device-check`.** Runs the device checks against a real, paired thermostat, holding it out of the controller's reach meanwhile, and reports pass or fail with timings (section 8).
- **`update`, `status`.** Run as root, every run of `update` (the nightly one, a manual one, `--check`, `--recover`, one with `CAVE_AUTO_UPDATE=0`) first completes the broker's logins, before it looks at a release: holding the lock of 4.5, it generates the passwords of section 4.2 that `.env` lacks and makes the broker's password file accept every login, and changes nothing when both are right already.
  While another command holds the lock it leaves them to the next run and says so.
  A failure is a warning, never a reason not to update.
  Installs the newest release with rollback, restarting only the services that run something the release changes (section 9); shows what is installed, whether it is healthy, and whether `heating.yaml`, and the lamps', the laundry's, the parcels', the cameras', the bins', the TV's, the plan's, the weather warnings' and the battery forecast's file where there is one, has changes that were not applied, and, on Debian or Raspberry Pi OS run by systemd, whether the installed units and host scripts are the checkout's (named when they differ; `status` installs nothing).
  `update --back [--state keep|snapshot]` goes back to the release before the installed one, after saying what that means for the state, or decides about an update that waits for its owner (section 9).
  Before the switch, `update` validates the applied copies with the new release, the lamps', the laundry's, the parcels' and the floor plan's among them.
  Once an install is recorded, `update` regenerates the dashboard and the lamps' automations from the applied copies with that release's generator, as `apply` does (both in the language of the message setting, 4.5), applying nothing; it has Home Assistant reload its automations only when the generated ones differ from what it was last told to load, and reloads nothing else.
  A dashboard or automations that are not the ones the checked-out release makes, or automations Home Assistant was not told to load (a regeneration or a reload cut off, failed or refused, a restore), are made again, and loaded, by `update --recover` and by a run that installs nothing.
  A failed regeneration, and one that left a part of the dashboard out (section 4.5), is notified once per release and changes no outcome; a reload that Home Assistant does not take is said in the journal and tried again by the next run.
  `update --check`, the release check, fetches the release tags and writes the release file without installing or stopping anything, as the service user; `update --request`, the request service, carries out a request from Home Assistant, an install of exactly the release it showed or a check (4.6).
  `status` also shows the newest available release, whether the Install button is set up, and the last request, and, when an entry of the FRITZ! integrations in Home Assistant has another address than `CAVE_FRITZ_HOST`, both addresses; a name and the number it resolves to are the same one.
  When Home Assistant has an entry of an integration that sends raw packets (Ping, Nmap Tracker) and its container has no `NET_RAW`, a line `Raw packets` says so (section 10).
- **`backup`, `restore`.** Archives and restores the state, `.env` and the local `compose.override.yaml`; `backup` keeps the archives by the rules of section 11, makes room for the new one and records what it saw (4.2).
  A restore completes the broker's logins as `update` does, under the lock it holds, so that a backup from before them ends with every login.
- **`offsite`.** Run by a timer at 04:15, only where set up (section 11, `docs/offsite.md`): encrypts the newest finished backup with `age` for the owner's key, uploads it with `rclone` as the user `cave-offsite` under a temporary name, reads it back, compares its checksum, renames it, then deletes what the retention does not keep; once a month and with `--check` it downloads the newest file and unpacks and checks it in a private directory.
  `--new-key`, `--confirm-key`, `--import-key` manage the key; `--list` shows the names at the provider; `--fetch` (`--any-time` with `--name` for a backup whose time differs from its name) writes the archive for `restore`, also on a new server without `.env`.
- **`watch`.** Run every five minutes by a timer: alerts through `CAVE_ALERT_URL` when the stack has been down for 15 minutes, and when it is back, and when no backup was made for two nights, and when one is made again, and when the server's own operating-system updates are stuck, and when they are not any more, and when the disk of the state or of the backups has been short of room for an hour, and when a newer release has been waiting for more than three days or nobody could look for one for as long, and when that is over (4.5).
  With `CAVE_SILENCE_URL`, it first reports to the alarm of a silent home, also while another command holds the lock.
  `--silence-test` only tests that receiver: exit status 0 if it answers as ntfy does, else 1 (4.5).

A dropped SSH connection (SIGHUP) does not end `update`, `backup`, `restore`, `apply`, `up`, `down` or `restart`, nor the programs they start: they finish, because half of such a change is worse than all of it and nobody is at the terminal to repeat it.
For `up`, `down` and `restart`, whose Compose writes to the caller's output itself, that holds on a terminal (a login, `ssh -t`); without one, Compose can end at its next line.
Ctrl-C and SIGTERM stop them as before.

Whatever needs Home Assistant's own Python packages runs inside the Home Assistant container, started by the corresponding `cave` command: the bootstrap, the dashboard generator and the lamps', the cameras' and the floor plan's validators in `tools/`, and the validator that ships with the integration.

### 4.5 Contracts between components

- **Script token.** `CAVE_DATA/homeassistant/.cave/token`, seen in the container as `/config/.cave/token`: one line holding a Home Assistant long-lived access token named `cave-scripts`, mode 0600. Created by `cave bootstrap`; read by `apply`, `device-check`, `update`, `status` and the end-to-end tests.
- **Healthy.** Every container of the active profiles is running and its Docker health check passes; Home Assistant's own check needs its frontend to answer and the line "Home Assistant initialized" in its log, so it is not healthy while it is still starting.
  If the script token exists, additionally `GET http://127.0.0.1:8123/api/config` returns 200, reports `state` `RUNNING` and neither `recovery_mode` nor `safe_mode`, and `GET http://127.0.0.1:8123/api/config/config_entries/entry?domain=cave_heating` returns at least one config entry and every one of them with `state` `loaded`; the same for each integration that the table of the optional files below says "Healthy" asks, while its file is configured (the applied copy `cave/.applied/<file>` exists).
  `cave_push` and `cave_update`, which read no file of the home, are not asked about.
  None of these integrations whose entries are `loaded` has refused its applied copy: the active repair issues, which `POST http://127.0.0.1:8123/api/template` with the template `{{ issues() | list | tojson }}` returns as `[domain, issue_id]` pairs (the endpoint needs an administrator's token, as the script token is), include none of `cave_heating`'s `applied_file_invalid` (refused at start: no rooms) and `reload_invalid` (refused by a reload: the rooms of the copy before keep running until the next start), and no `applied_file_invalid` of an optional integration that is asked (nothing of what its file configures); the integrations keep these issue IDs, and an issue ignored in the UI still counts.
  Nor does `cave_heating`, whose entry is `loaded`, miss its applied copy: the active repair issues include no `applied_file_missing` of `cave_heating` (the applied copy `cave/.applied/heating.yaml` is gone, which `init` and `demo` write before Home Assistant first starts and every backup of such a state holds, and the heating runs no room); it is no refusal and has its own message, which names the file and the remedy.
  Home Assistant raises it when it sets the entry up, so a copy that goes missing while it runs counts from its next start.
  The optional integrations raise nothing without their applied copy and are not asked about then.
  An integration that refused its copy still loads its entry, without rooms or without what its file configures, and Home Assistant's REST API has no other way to the repair issues that say so than its template endpoint.
  So "Healthy" asks that, and the update rolls back a release that refuses the copy.
  Any other state of an entry (`setup_error`, `setup_retry`, `setup_in_progress`, `not_loaded`, `migration_error`, ...) or no entry is not healthy; whoever waits for healthy (`up`, `restart`, `bootstrap`, `update`, the end of a restore) waits through an entry that is still setting up.
  Home Assistant's `components` list is not enough: it names an integration once its `async_setup` has run, also when the set-up of its entry then failed.
  An update whose integration is listed but did not set up is therefore rolled back.
  Without the token, recovery mode cannot be told from normal operation.
  **Two levels.** All of this is "healthy", for `status`, `watch`, `up`, `restart`, `bootstrap` and a restore.
  An update decides by less: *what the heating needs*, which is all of it except the optional integrations (an entry that is not loaded, an applied copy refused) and the service `wmbusmeters`, which only reads for the costs.
  A part the heating does not need is told like any other problem, and in an update it counts only when it was in order before (section 9).
  `up`, `update` and a restore start the services the heating needs first and by themselves, then `wmbusmeters` alone, so that a receiver that is not plugged in keeps nothing else down; that it did not start is told and decides nothing.
- **Notifications from scripts.** A call to `script.cave_notify` (section 6) over Home Assistant's REST API; if that script does not exist yet, `persistent_notification.create`.
  A call of the script that Home Assistant answers with an error is written to the journal and shown with `persistent_notification.create`, so in the UI only; it does not count as delivered, so what is tried again until it is delivered still is.
  A call without an answer (a time limit, a lost connection) is not shown a second time: the script may have run.
  The messages that are tried again (a failed dashboard, the off-site backup's) carry a `notification_id`, so that the tries replace each other.
  The script's fields are `title` and `message`, and, optional, `notification_id`, `copy`, `actions` (the buttons of section 6), `tag` (the phone app's tag, section 6), `later` (the copy may wait for the daily summary, section 6) and `ui_message` (what the persistent notification says instead of `message`, section 6); `script.cave_notify_clear`, with the optional fields `notification_id`, `tag` and `notify_service`, removes such a notification again (section 6); `cave` uses `title` and `message`, `ui_message` where a name or the output of a command in the message is written differently for the UI (section 6), `notification_id` for the messages it tries again, and `later: true` for two results only: a backup whose message is made of nothing but `backup.written` and, where they apply, `backup.pruned`, `backup.copied` and `backup.same_directory`, and an update that ended as installed with neither a note nor an unwritten record.
  Every other message of `cave`, and `persistent_notification.create`, is sent without it; a script that does not know the field ignores it.
  For the phone app the copy and the clear go through `cave_push.send` (fields `action`, a `notify.mobile_app_...`, and `data`; internal; optional `notification_id`, `later` and `named`, the last two only to a `cave_push` whose state `cave_push.ready` has the attribute `later`), which sends a failed push again and holds what can wait while the helper `input_text.cave_notify_summary_at` (`HH:MM`, 06:00 to 21:59, at most 5 characters, without `initial`; empty: at once) holds a time (section 6).
  Always also a line in the system journal.
  An outcome of `update`, `backup` or `restore` whose message is a warning also goes out as an alert, below.
  Every outcome of an install requested from Home Assistant is notified, also those that the nightly update writes to the journal only (up to date, skipped); a check is not (4.6).
- **Alerts without Home Assistant.** Only when `CAVE_ALERT_URL` (4.2) is set: an HTTP POST to it with a plain UTF-8 body and the title in a `Title` header (ntfy's format).
  The text holds the server's name, the command, what happened and the stack's state, in fixed words: no room, device or reading (section 10), never a command's own message.
  The URL, with any token in it, is never printed or logged, and goes to no proxy and after no redirect.
  A send takes at most 10 seconds and never changes a command's exit status; of a name with several addresses, the first of each family (IPv6, IPv4) is tried, in the order the system lists them, and then the others, each for at most 3 seconds until the connection stands, TLS included, and the last one for what is left of the 10, so that one dead path does not use up the time.
  Sent by `cave watch` once when an incident (the stack not healthy or stopped, unless stopped on purpose; an interrupted update; a restore stopped half-way) has lasted 15 minutes, and once when the stack is healthy again; and at once, once, when no backup was made for two nights (the newest archive in `CAVE_BACKUP_DIR` was written more than 50 hours ago, or there is none, counted from no earlier than the watch's first run, or its first after a break of more than six hours), and once when an archive newer than that alert is written; and once when the disk of `CAVE_DATA` or of `CAVE_BACKUP_DIR` has had less free than twice the state's size and 1 GB for an hour without a break, and once when a quarter more than that is free (without the backup's record, 4.2, it judges nothing); and on Debian or Raspberry Pi OS run by systemd, at once, once, when a reboot that an installed update asked for (`/var/run/reboot-required`) has been pending for more than three days, and once when the machine has booted since; and at once, once, when `unattended-upgrades` is not installed or not switched on (`APT::Periodic::Update-Package-Lists` or `APT::Periodic::Unattended-Upgrade` unset or `0`, or `APT::Periodic::Enable` `0`), or has not finished a run for more than three days (`/var/lib/apt/periodic/upgrade-stamp`), and once when a run has finished since; both three days are counted from no earlier than the watch's first run that looked at them, or its first after a break of more than six hours (a memory written before the watch had a key counts it as not yet set; for these two that starts the three days afresh); and, on the same hosts, at once, once, when an installed unit of `scripts/systemd/` or script of `scripts/host/` is not the checkout's (`provision-host.sh` installs them and an update does not), naming them and the command, and once when they are; and at once, once, when a release newer than the installed one has been waiting on this server for more than three days, whatever the reason (postponed, refused by a check, failed, the nightly timer not running), counted for each release from the watch's first run that saw it with automatic updates switched on, except with `CAVE_AUTO_UPDATE=0` and for a release whose interrupted update a restore ended, and once when none waits any more; and at once, once, when nobody has looked for a release for more than three days (`checked` of the release file, 4.6), whatever `CAVE_AUTO_UPDATE` says, and once when somebody has again; both are counted from no earlier than the watch's first run that looked at them, or its first after a break of more than six hours, and the watch fetches nothing itself; it takes no lock, says nothing while another command holds it, and remembers what it sent in `CAVE_DATA/.cave/watch.json`.
  An update that waits for a service to start or for its owner (section 9) is a condition of its own: sent once when it begins, by the update or, when that alert did not arrive, by the watch, and once when it ends; the stack is judged without the service waited for.
  Sent at once by `update`, `backup` and `restore` for each outcome whose message is a warning; one about the stack (an update left it not healthy or not running, a restore stopped half-way or did not get it running and healthy) delivered while the stack is not healthy counts as that incident's alert.
  When its memory cannot be written, the watch trusts nothing it remembered: it alerts an incident, a backup that is overdue by the newest archive's age alone, the operating system's updates that are stuck by the files' times alone, and the host's files that are not the checkout's, and a release that waits or was not looked for by what it held before and the release file alone, at once and at every run, saying so, and sends no all-clear; never fewer incident alerts.
  Where `CAVE_OFFSITE_TO` is set, additionally: `cave offsite` sends at once when a test of the copy outside the home fails and when an archive has waited on three nights without a confirmed upload, and once each when that is over; `cave watch` sends once when `cave offsite` has not run for 74 hours or has not finished a test for 40 days, and once when it has again.
  `cave offsite` takes a lock of its own (`CAVE_DATA/.cave/offsite.lock`), not the one of this section; its record is `CAVE_DATA/.cave/offsite.json`; neither is state: no backup or snapshot holds them.
  **The alarm of a silent home** (`CAVE_SILENCE_URL`, 4.2; work package 101), independent of `CAVE_ALERT_URL`: at the start of a run of `cave watch`, before the lock is looked at, a report goes out every 15 minutes, a POST with `X-Sequence-ID` (random, this server's own), `Delay: 75m` and `Priority: high`, which replaces the pending message of the same ID on ntfy.
  So ntfy delivers "has not reported" 60 to 75 minutes after the reports stop.
  A report counts only if the answer is JSON with that `sequence_id` and a `time`.
  When the next `time` is 75 minutes or more after the last, the alarm went out: a new ID is stored with the old one, a report is accepted under the new ID, and only then "reports again" goes out without a delay under the old ID, saying how long the silence was and whether the server ran.
  The first message to a new address is a probe with its own text.
  A receiver that answers the probe, or three reports in a row, with success but not as ntfy does gets no more reports; a probe under a new ID goes out after an hour, then one a day (the first also after a day if the alarm was unarmed within the last 24 hours), and one alert goes to `CAVE_ALERT_URL` until it is armed again.
  A try that may have arrived is repeated after 10 minutes, another at the next run: at most about 150 requests a day, of the 250 ntfy.sh allows.
  At most one report and one "reports again" a run, 10 seconds each; of a name with several addresses, they are tried as for the alerts above; no proxy, no redirect.
  What is remembered is in `CAVE_DATA/.cave/silence.json` (mode 0600, the service user's, no address, only a hash of ID and address; in no backup or snapshot); a file that cannot be read is not replaced and nothing is sent; when it cannot be written, an armed ID is reported at the first run of each quarter of an hour, and no "reports again" is sent.
  The address is a secret as `CAVE_ALERT_URL` is.
  Its failures change neither the rest of the run nor its exit status; `cave status` shows the line `Silence alarm` without changing its exit status; `cave restore` says when the restored value differs.
- **Stopped on purpose.** `CAVE_DATA/.cave/stopped.json`, written by `down`, by a restore or `--undo` with `--no-start`, and by `init` for a state directory it creates; removed by every start of the stack by `cave` (`up` once Compose has started it, a restore or `--undo` once it changes the state, the recovery).
  A command that refuses or fails before it changes anything leaves it as it was.
  It states an intent: a decision to leave a stack stopped or to stay silent about it also looks at whether anything of the stack runs.
  `status` shows it while the stack does not run; `cave watch` raises no alert for a stopped stack while it exists, and removes one that containers outlive by more than five minutes.
  Like the lock and `.cave/ops`, it is in no snapshot and no backup.
- **Home description.** Edited file: `CAVE_DATA/homeassistant/cave/heating.yaml`.
  Applied copy: `cave/.applied/heating.yaml` next to it, written by `apply` and `demo` only after its validator has passed; `init` stores the starter file as it is, which the release tracks and which is known to be valid.
  `cave_heating` reads only the applied copy.
  Each optional file of the table below has an edited file `cave/<file>` and an applied copy `cave/.applied/<file>`.
  `apply`, and `demo` where the demo has such a file, write the copy only after the file was validated against the files the table names, as they are applied with it; `apply` removes it when the edited file is gone.
  An integration reads only the applied copy of its own file; the dashboard generator reads the applied copies too.
  The demo has no mailbox and asks no weather service.
  `cave_costs` reads, besides its applied copy, only the room ids and names of the applied `heating.yaml` and the ids and names of the cooled rooms of the applied `cooling.yaml`; `cave_cooling` reads only the rooms and thermostats of the applied `heating.yaml`.
  It refuses one whose `version` it does not know, rather than find no thermostat in it (rule C1).
  No integration reads the lamps', the cameras', the floor plan's or the TV's file (`cave_heating` never reads the lamps'); the dashboard generator reads only their applied copies.
  Of the lamps' it reads the remote's mappings (`remote`) too, and, of the applied `heating.yaml`, the rooms with their `follows_away`, the watched rooms, `presence` and `holiday` (section 18.4).
  The floor plan's is for the plan view of section 6, the TV's for what section 23.3 says, the household's for the shopping list's and the appointments' cards and automation (section 24).
  With the bins' applied copy go `cave/.applied/bins-dates.json`, the dates that `apply` and `demo` take from `cave/bins.ics`: `cave_bins` reads only these two applied files, and `apply` removes both (section 21.3).
- **Validator.** Every home file has a validator, run in a one-off Home Assistant container with `/config` as the working directory, so it also works while Home Assistant is down.
  Exit status 0 means valid; otherwise the messages name what is wrong.
  `cave update` runs it on the applied copies against a new release before it stops anything.
  The heating's: `python -m custom_components.cave_heating.validate <file>`, its messages naming the room and field.
  The cost configuration's: `python -m custom_components.cave_costs.validate <file> --heating <heating.yaml> [--cooling <cooling.yaml> | --no-cooling]` the same way, its messages naming the radiator, room or bill and the field.
  The garage door's: `python -m custom_components.cave_garage.validate <file>` the same way, its messages naming the field.
  The cooling's: `python -m custom_components.cave_cooling.validate <file> --heating <heating.yaml>` the same way, its messages naming the cooled room and the field.
  The lamps': `python3 /cave/tools/lamps.py <file> --heating <heating.yaml> [--garage <garage.yaml>] [--laundry <laundry.yaml> | --no-laundry]`, beside the dashboard generator, since no integration reads the file, the same way, with `--garage` in a home with a garage door, and with `--laundry` in a home with a laundry or else `--no-laundry` (both may be left out, as the `cave` of a release before work package 76 does), exit status 0 valid, 1 not valid or not readable, 2 called wrongly, its messages naming the lamp and the field.
  The laundry's: `python -m custom_components.cave_laundry.validate <file>` the same way, its messages naming the machine's place in the list and the field.
  The parcels': `python -m custom_components.cave_parcels.validate <file>` the same way, its messages naming the field and never quoting the value of `mailbox`.
  The bins': `python -m custom_components.cave_bins.validate <file>` the same way, its messages naming the field.
  With `--calendar` it reads the calendar from standard input (section 21.3); only `apply` and `demo` call it so.
  The weather warnings': `python -m custom_components.cave_dwd.validate <file>` the same way, its messages naming the field and never quoting a value.
  The battery forecast's: `python -m custom_components.cave_batteries.validate <file>`, likewise.
  The household's: `python3 /cave/tools/household.py <file> --heating <heating.yaml>`, beside the dashboard generator, the same way, exit status 0 valid, 1 not valid or not readable, 2 called wrongly, its messages naming the field (section 24.3).
  The floor plan's: `python3 /cave/tools/plan.py <file> --heating <heating.yaml> [--lamps <lamps.yaml>] [--laundry <laundry.yaml>] [--tv <tv.yaml>] [--cameras <cameras.yaml>] [--edited]`, beside the dashboard generator, the same way as the lamps', with `--lamps`, `--laundry`, `--tv` and `--cameras` where those files exist, exit status 0 valid, 1 not valid or not readable, 2 called wrongly, its messages naming the floor, room, lamp, machine or camera and the field.
  `--edited` is passed by `apply` and `demo` and refuses a file of version 1; without it, for an applied copy, such a file passes with a line that says so.
  `cave restore` runs each of them on the applied copies it has put in place, with the release checked out, before it starts the stack, reports a copy that is rejected, and still starts the stack.
  The cameras': `python3 /cave/tools/cameras.py <file> --heating <heating.yaml> [--garage <file>] [--lamps <file>] [--laundry <file>]` (20.4).
  The TV's: `python3 /cave/tools/tv.py <file> --heating <heating.yaml> [--lamps <lamps.yaml>]`, with `--lamps` where that file exists, beside the dashboard generator, the same way as the lamps', exit status 0 valid, 1 not valid or not readable, 2 called wrongly, its messages naming the field (23.3).
- **Paths in the Home Assistant container.** `/config` is the state directory; each integration of `custom_components/` is at `/config/custom_components/<name>`, read-only; `tools/` is at `/cave/tools`, read-only; `homeassistant/www/` is at `/config/www/cave`, read-only; the update's directories (4.2) are at `/cave/update/status`, read-only, and `/cave/update/request`, read-write.
- **Lock.** One lock file, `CAVE_DATA/.cave/lock`, held by `apply`, `bootstrap`, `check`, `update`, `backup` and `restore`, so they never overlap, and by the release check (`update --check`) under the name "release check" for at most 90 seconds.
  Root and the service user both take it: it needs no write access, and root gives it (and `.cave`) to the owner of `CAVE_DATA`.
  `apply`, `bootstrap` and `backup` refuse while an update is interrupted or a restore stopped half-way; so do `up` and `restart`, which do not take the lock.
  A command that finds it taken tries for two seconds before it refuses, so that `status` and `cave watch`, which read who holds it without taking it, never make a command refuse; one that finds the release check holding it waits up to 2 minutes and 10 seconds instead.
  Each try reads the holder again.
  The holder is named only while its process lives.
- **Release file and update request.** Section 4.6 gives every key's meaning and the rules.
  `CAVE_DATA/.cave/update/status/release.json`: one JSON object, `format` 1, with `written`, `checked`, `installed`, `latest`, `failed`, `notes`, `notes_url`, `auto_update`, `button` (`state` and `concerned`), `run` and `restarts`; written by `cave update` while it holds the lock and by the release check, under a temporary name renamed into place.
  A reader that does not know `restarts` ignores it, and `cave_update` reads a file without it as not knowing what installing restarts.
  `last-request.json` next to it: `format` 1, `id`, `kind`, `release`, `taken`, `waiting`, `outcome`, `message`, `newer`, `ended` and `written`; written by the request service, and by the recovery, which ends a request that was interrupted.
  `CAVE_DATA/.cave/update/request/request.json`: exactly `format` (1), `kind`, `release`, `id`, `requested_at` and `user`; written by `cave_update` under a temporary name and renamed, taken by `cave-update-request.service` (started by `cave-update-request.path`) with one rename.
- **Heating dashboard.** YAML mode, URL path `cave-heating`, file `/config/dashboards/heating.yaml`, URL path `cave-wall`, file `/config/dashboards/wall.yaml` (work package 70), and URL path `cave-plan`, file `/config/dashboards/floor_plan.yaml` (issue #253, section 6; not a path `plan-…`, which a dashboard made in the UI may have, and not the file name `plan.yaml`, which is the owner's file), and URL path `cave-neon`, file `/config/dashboards/neon.yaml` (work package 85, section 6), with the view `neon` and, in a home with a floor plan of version 2, the view `plan` (work package 86; the two paths `/cave-neon/neon` and `/cave-neon/plan` are also the only ones outside `/cave-heating` that the system's cards go to), and URL path `cave-month`, file `/config/dashboards/month.yaml` (work package 84, sections 5.8 and 6); the heating dashboard's views' paths `rooms` (the start view), `costs`, `plan`, `more`, `maintenance`, `insights` and `room-<room id>` (section 6).
  Written by the generator `tools/render_dashboard.py` of the checked-out release, from the applied copies, run by `apply`, and by `update` after an install and whenever a file is not the one the checked-out release makes (4.4); `demo` runs it for the demo's own state.
  `init` and `demo` write placeholders before Home Assistant first starts, and `cave_update` writes those of `floor_plan.yaml`, `wall.yaml`, `neon.yaml`, `month.yaml` and `extras.yaml` at its setup where nothing is there, so that none of these dashboards leads to a missing file: an update from a release without a file is run by that release's `cave`, which makes it only after the new one has started.
  `cave_update` never touches a file that is there.
  A programming error in making the cards of one optional file leaves out those cards only: a notice stands in their place, a line on stderr names the file and the error's type (`apply` and `update` show it), the run succeeds and every other card is written.
  A file the generator refuses, or an error in the heating's own part, writes nothing.
  The generator replaces each file in one step, and leaves one alone that already holds exactly what it would write: Home Assistant reads a file again whenever it is newer, so nothing is reloaded after it.
  A file that is not English says so in a header line, `# Language: de` (work package 79).
  `cave` writes the dashboards in the language of the setting; without an answer in the language of the heating dashboard's line, English only without a file.
  A dashboard in another language than the answer is owed.
  `apply` and `update` record which commit's generator made the files last, and their checksums, in `CAVE_DATA/.cave/dashboard.json`, the service user's; like the lock and `.cave/ops`, it is in no snapshot and no backup.
  The same run writes `/config/dashboards/extras.yaml`, URL path `cave-extras`, title "Extras", `require_admin: true`, in the sidebar (work package 102): every optional part, whether it is set up, whether it acts, and the file, key, helper or variable that sets it (section 6).
  It is made after the other files and on its own: an error in it leaves them as they would be, and the page then says that it could not be made.
- **Generated automations.** The directory `CAVE_DATA/homeassistant/cave/.automations`, seen as `/config/cave/.automations`, which `homeassistant/configuration.yaml` loads with `automation cave: !include_dir_merge_list cave/.automations`: a directory that is missing or empty gives no automation.
  Written only by the generator `tools/render_dashboard.py` of the checked-out release, in the run that writes the dashboard, from the applied `lamps.yaml` and `heating.yaml` (`--lamps`, `--automations`): the file `lamps.yaml` with the two automations of rule B3, `cave_lamps_off_when_away` and `cave_lamps_off_when_back_while_away`, after them one per mapping of the remote, `cave_remote_<press>_<object id of the button's event entity>` (rules B4 and B5; section 18.4), and after those one per lamp with `dusk`, `cave_lamp_dusk_<lamp id>` (rule B9), then two per lamp with `lived_in`, `cave_lamp_lived_in_<lamp id>` and `cave_lamp_lived_in_end_<lamp id>` (rules B17 to B20, work package 80), and last `cave_lamps_everything_off` and, with the key `good_night`, `cave_lamps_good_night` (rules B10 to B16), while the file has a lamp; no file otherwise; every other `*.yaml` there is removed.
  A file that already holds what the generator would write is left alone, and no directory is made for nothing.
  Home Assistant loads them when it starts and when it is told to reload its automations, which `apply` does while lamps are or were configured and `update` after a regeneration whose files differ from what it was last told to load (4.4).
  The record `CAVE_DATA/.cave/dashboard.json` holds, as `automations`, the SHA-256 of the applied `lamps.yaml` and the generated files together that Home Assistant was last told to load, `null` for neither; a record without the key, written before work package 64, reads as `null`.
  The same run writes the cameras' automations there as the file `cameras.yaml`, from the applied `cameras.yaml` (20.4).
  With `--household` and `--automations` it writes the file `household.yaml` there while the applied file has `calendars`, with `cave_household_calendars` (24.3).
  With `--tv` and `--automations` it writes the file `tv.yaml` there, with `cave_tv_off`, for a TV in a room or on the plan `cave_tv_on`, with `notify`, `cave_tv_message` and `cave_tv_parcels`, and with `welcome`, `cave_tv_welcome`, which the generator makes from `presence`, `holiday` and the guest switches of the applied `heating.yaml` and the lamps of B3 in the applied `lamps.yaml`, with `film_lamp`, `cave_tv_film_lamp`, made from that lamp of the applied `lamps.yaml`, and with `off_when_leaving`, `cave_tv_leaving`, made from `presence` and `holiday` of the applied `heating.yaml` (section 23.3).
- **Message language.** `input_select.cave_message_language` of the notification package (work package 73, section 6), options `English` and `Deutsch`, without `initial`, so it starts as `English` and survives restarts.
  Every integration that makes a message or a text of its own (all but `cave_parcels` and `cave_update`) and the package read it when a message is made; missing, unknown, unavailable or any other value means English.
  It decides every title, text and button the system sends or shows as a notification, the values written into them (decimal comma, "Std." and "Min.", days and dates) and the problem sensors' attribute `messages`; a message already sent and shown again keeps the title and text it was sent with (except the garage door's standing problem and its alert for a door left open, which are written anew in the language set then).
  It also decides the language of the generated dashboards (work package 79, section 6).
  The options name it: `English` is `en`, `Deutsch` is `de`.
  It decides nothing else: entity names, the log, repair issues, the alerts to `CAVE_ALERT_URL` and the reasons of a refused action are as before.
  The `cave` command also asks for it, once per run and with a time limit of 3 seconds, before it makes the dashboards (4.4).
  The `cave` command asks Home Assistant for it when it sends a notification (the results of an update, a backup and a restore, the copy outside the home, the warnings it sends) and takes English when it gets no answer; its terminal output, the journal and the update's record stay English.
- **Home Assistant version.** The image tag in `compose.yaml` and the hassfest image tag in the pipeline equal the `homeassistant` version locked in `uv.lock`. A check enforces it.

**The optional files.** A home may have these beside `heating.yaml`; a file named under "Judged against" counts where the home has it.

| File | Read by | Judged against | "Healthy" asks | Demo has one | Section |
|---|---|---|---|---|---|
| `batteries.yaml` | `cave_batteries` | — | yes | yes | 6.1 |
| `bins.yaml` | `cave_bins` | — | yes | yes | 21.3 |
| `cameras.yaml` | the dashboard generator | `heating.yaml`, `garage.yaml`, `lamps.yaml`, `laundry.yaml` | no | yes | 20.4 |
| `cooling.yaml` | `cave_cooling` | `heating.yaml` | yes | yes | 14.5 |
| `costs.yaml` | `cave_costs` | `heating.yaml`, `cooling.yaml` | yes | yes | 15.9 |
| `dwd.yaml` | `cave_dwd` | — | yes | no | 22.5 |
| `garage.yaml` | `cave_garage` | — | yes | yes | 13.5 |
| `household.yaml` | the dashboard generator | `heating.yaml` | no | yes | 24.3 |
| `lamps.yaml` | the dashboard generator | `heating.yaml`, `garage.yaml`, `laundry.yaml` | no | yes | 18.4 |
| `laundry.yaml` | `cave_laundry` | — | yes | yes | 17.4 |
| `parcels.yaml` | `cave_parcels` | — | yes | no | 19.4 |
| `plan.yaml` | the dashboard generator | `heating.yaml`, `lamps.yaml`, `laundry.yaml`, `tv.yaml`, `cameras.yaml` | no | yes | 6 |
| `tv.yaml` | the dashboard generator | `heating.yaml`, `lamps.yaml` | no | yes | 23.3 |

### 4.6 Updates from Home Assistant

Added on 3 December 2026 by the owner's decision and built by work package 34. The names are in sections 4.2, 4.4 and 4.5; this subsection is the description.

The owner asked for an entry under Settings › Updates in Home Assistant that shows the installed release against the newest one, and whose Install button starts the update that `cave update` does, with its checks, snapshot and rollback (section 9); and, from the same entry, a check for a new release now, without waiting for the hourly one.
He agreed to this outline: the server, which fetches the release tags anyway, writes what is available into a file that Home Assistant reads, so that Home Assistant gets no new path to the internet; the button runs nothing on the server, it leaves a request that a systemd path unit on the server picks up, so that the update holds the same lock and takes the same snapshot as the nightly one; progress and outcome show in Home Assistant, and the usual notification arrives at the end; and only administrators can install, which Home Assistant's update entities already require.
The owner's partner has an account that is not an administrator's.

**The two directories.** Home Assistant and the server exchange files in two directories below `CAVE_DATA/.cave/update/`, mounted into the Home Assistant container.
Directories, not files, are mounted, because a file is replaced by renaming and a mounted file would keep the old one.

| On the server | In the Home Assistant container | Written by | Read by |
|---|---|---|---|
| `CAVE_DATA/.cave/update/status/release.json` | `/cave/update/status/release.json`, mounted read-only | `cave update` in every mode while it holds the lock, as root, and the release check, as the service user | `cave_update`, `cave status` |
| `CAVE_DATA/.cave/update/status/last-request.json` | `/cave/update/status/last-request.json`, the same mount | the request service and the recovery, as root | `cave_update`, `cave status` |
| `CAVE_DATA/.cave/update/request/request.json` | `/cave/update/request/request.json`, mounted read-write | `cave_update` | the request service, as root |

Each file has one writer at a time, so that no write undoes another: the release file only the holder of the lock, the last request only the request service, which systemd never runs twice at once, or the recovery, which takes that service's lock for it.

**Owners and modes.** `CAVE_DATA/.cave/update/` and `status/` belong to the owner of `CAVE_DATA` (the service user), mode 0755, so that the release check can write and Home Assistant can read.
`request/` belongs to the service user too, mode 0700: the container's root writes it without being its owner, and nobody else needs it.
Root writes into `status/` only through a temporary file it creates with `O_EXCL` and `O_NOFOLLOW`, renamed into place.
The request service never changes an owner or a mode inside `request/`; it only renames out of it (below).
A rollback and a restore leave both directories as they are, down to the inode, which matters because a bind mount holds the inode and not the path.

**Who creates them, and the first update.** `cave init` creates both, and `up` and `update` create them when they are missing.
But the update that installs work package 34's release still runs the release before's code, which knows nothing of them, so the new `compose.yaml` starts with both missing, and Docker creates a missing bind-mount source itself, as root, mode 0755. Refusing the start instead (`create_host_path: false`) would fail the switch and roll the release back.
So the commands that run as root put existing directories right: every run of `cave update` from this release on, the nightly one under `CAVE_AUTO_UPDATE=0` and `--recover` included, and `scripts/provision-host.sh` give `.cave/update`, `status/` and `request/` to the owner of `CAVE_DATA` with the modes above, by `fchown` and `fchmod` on the directory itself, opened without following a link, never on anything inside, and refuse, with the message of a symbolic link, a path that is a link or not a directory.
The inode stays, so the running container keeps seeing the same directories.
`up` and `init`, which run as the service user and cannot do it, say so and name `sudo /opt/cave/scripts/provision-host.sh`.
Wrong owners or modes count for the button as not set up (below).
Both directories are records of the commands, as the lock, `.cave/ops`, `stopped.json` and `watch.json` are: no snapshot, backup or restore contains or moves them.
A rollback therefore never brings back an earlier progress, and a restore never brings back a request.
A restore onto a new state directory (`--data`) starts the stack before they exist there, so Docker makes them root's, and the path unit still watches the old directory: the next run of `cave update` puts the directories right and says that the path unit is out of date, and `provision-host.sh`, run again, sets up both (docs/operations.md).
The request directory is the only place on the server, besides `/config`, that the Home Assistant container can write.

**The release file** says what is installed and what an Install would install. It is one JSON object, written to a temporary name and renamed into place, so that Home Assistant never reads half of it:

| Key | Meaning |
|---|---|
| `format` | `1`. A reader that does not know the format shows nothing rather than guess. |
| `written`, `checked` | When the file was written, and when the tags were last fetched. |
| `installed` | The release that is checked out. |
| `latest` | The release `cave update` would install now: the newest release on `main` newer than the installed one, skipping one that failed before, leaving out a tag dated ahead and going no further than one that must not be jumped over, exactly as section 9 chooses without `--force`; the installed release when there is none. |
| `failed` | The releases newer than the installed one that failed before and are skipped, each with when. |
| `notes`, `notes_url` | The release notes and their link (below). |
| `auto_update` | Whether `CAVE_AUTO_UPDATE` lets the timer install. |
| `button` | Whether the server can take a request: its `state`, `ready`, `missing`, `disabled`, `failed`, `outdated` or `directories`, with the units or directories `concerned`, or `no-systemd` (below). |
| `run` | While an update runs, `null` otherwise: its kind (`nightly`, `request`, `recover`, `manual`), the request's `id` if it has one, its `stage` and since when, and its `progress` (below). The release check never sets it. |
| `restarts` | What installing `latest` restarts, as far as the server can tell before it pulls anything (work package 47): the list of Compose services whose image reference, Compose definition or mounted files of the checkout `latest` changes, with those that depend on them or share their state; `[]` for none; `null` when it cannot tell or nothing is offered. Worked out from `latest`'s `compose.yaml` and files in Git, as section 9's switch works it out, except that the switch also compares the images after the pull and the running containers, so it may restart more than this says, never less. |

The stages, in order: `checking` (the fetch and the choice), `preparing` (export, pull and the checks before anything is touched), `switching` (stop what the release changes, snapshot it, check out, start it; section 9), `starting` (waiting for healthy), `rolling-back`.
Every run of `cave update` that holds the lock writes the file when it starts, at each stage, at each step of `preparing` (the export, the pull, the configuration check, each validator) and at its end, the way back and `--recover` included.
`run.progress` says how far the run is: `from` and `to`, the percent at which the step under way begins and ends, `since`, when it began, and `seconds`, how long it usually takes.
A step's part of the bar is its part of the usual time still ahead: the pull counts for minutes only when an image is not on the server yet, and the switch only when Home Assistant is expected to restart.
It is `null` where the run does not say it (`rolling-back`, a start owed by a restore), and a release before 30 December 2026 does not write it.
Nothing is decided on it.
A write that fails is a warning and changes neither what the update does nor its exit status.

**The last request** (`last-request.json`) says what became of the last request the server took: its `id`, `kind`, `release` and when it was taken; while an install waits for the lock, `waiting` with the holder in fixed words (a backup, a restore, `apply`, `bootstrap`, another update, a configuration check, the release check); and its `outcome`.
For an install: `accepted`, `refused`, `installed`, `not-updated`, `rolled-back`, `broken` or `interrupted`, with the update's message, which is the notification's, or for a refusal the rule it broke in fixed words.
For a check: `checking`, then `checked` (with `newer`, whether a newer release is now offered), `busy` (another command held the lock, or an interrupted update or an unfinished restore comes first), `failed` (the fetch failed, or the check ended itself), `refused` or `interrupted`.
`ended` says when it ended; the spacing of checks counts from it.
`interrupted` is written by `--recover`, which runs after every request run and at boot: a last request still `accepted` or `checking` while no request run is alive was cut off by a kill or a power cut, and would otherwise keep Home Assistant showing it under way, and refusing Install, for five hours.
Whether a request run is alive `--recover` learns from a lock of its own, `CAVE_DATA/.cave/ops/request-run.lock`, which a request run holds for its whole life and the kernel releases however the run ends; so the recovery after the nightly run leaves alone a request that waits for the lock.

**Release notes, without a new internet path.** The notes are the subjects of the commits on `main` between the installed and the latest release, which the fetch has brought to the server anyway: squash merges, so each is the title of a pull request.
Newest first, each after the release that brought it (`vYYYY.MM.DD.N: subject`), the oldest release in between whose tag is on its commit or a later one of the span, so that every release between the installed and the latest one is named, one that failed included (work package 44).
At most 30, each cleaned (`cleaned`, section 6) and cut to at most 120 characters, the last one "…" when something is missing, as plain text; when there are more, the 30th says how many earlier changes there are and in which releases.
`notes_url` is GitHub's page of the latest release, built from the address of `origin` when that is GitHub's, and empty otherwise.
Home Assistant fetches neither: it shows the notes from the file, and the link is opened by the person's browser.
`cave_update` puts one line above them that names the release they belong to and the installed one, both from the same reading of the file: Home Assistant's update dialog asks for the notes once, when it opens (frontend 20261028.8, `more-info-update.ts`, `firstUpdated`), and keeps them while the offer changes under it, so notes that are no longer the offer's say so themselves; opened again, the dialog shows the offer's own.

**The release check.** So that the button offers a release soon after it is made and not only after the nightly run, `cave update` has a check-only mode: it fetches the tags as section 9 does, chooses as above and writes the release file, all while holding the lock.
It installs nothing, stops nothing, removes no image and sends no notification.
`cave-release-check.timer` runs it as the service user every 15 minutes, day and night, at 7, 22, 37 and 52 minutes past the hour plus up to a minute, between the runs of `cave watch` at the full five minutes, whatever `CAVE_AUTO_UPDATE` says; a check request from Home Assistant (below) starts the same unit at once.
Until work package 44 it ran every hour from 06:00 to 23:00, and a release made after the evening's last check was offered only the next morning (the owner's decision 3, below).
Its fetch of the tags is two HTTPS requests to GitHub that fetch nothing when nothing is new, about 5 KB of answer; a new release's commits are fetched once.
When the backup (02:30), the nightly update (03:30), a restore or an install holds the lock, the check gives way (below); when the check holds it, they wait for it, seconds in practice.
Its rules:

- **Bounded.** Its fetch has a timeout of 60 seconds, not the update's 300, and the check ends itself after 90 seconds whatever it is doing (an alarm in its own process), so it never holds the lock longer.
  `cave-release-check.service` has `TimeoutStartSec=2min` as a backstop; the operating system releases the lock of a process it ends.
- **A name of its own in the lock**, the words "release check", which no other command writes, so that a command can tell it apart from an update.
- **Waiting for it.** A command that finds the lock held by the release check waits for it, at most 2 minutes and 10 seconds (the backstop and a margin), and then refuses as today, naming the release check; for every other holder it tries for two seconds as before.
  That is the change to "Lock" in section 4.5. The nightly `--recover` waits up to four hours anyway; `status` and `cave watch` only look at the lock and are not affected.
- **It finds the lock taken**: it does nothing (the holder writes the release file anyway), and the next check, 15 minutes later, tries again; a check request ends as `busy`.
  Its unit counts that as success: no notification, no alert, no failed unit.
- **As the service user**, always, in `cave-release-check.service`, also when Home Assistant asked for it: the request service, which runs as root, starts that unit and does not check itself.
  The check mode does not ask for root (the other modes of `update` stop at once without it): it reads the update record, which every user may read, and writes only the release file.
  Git runs as the owner of the checkout, as always.
  Its exit status says what it did: 0 checked, 1 failed (the fetch, or it ended itself), 75 the lock was taken, 76 a half-done state (below); the unit counts 75 and 76 as success.
- **Never on a half-done state.** While an update is interrupted (the update record has a switch in flight), a restore is unfinished or owes its start, the check writes nothing and ends: the release file keeps what the last run wrote until the recovery or the restore writes it, so that `installed` never comes from a half-switched checkout.
- **Never a run.** It does not set `run`, so Install is never refused because a check is under way; holding the lock, it knows that no update runs, and writes `run` as `null`.

The internet is used as before, to fetch updates (R1), and only by the server.

**The request** is one JSON object with exactly these keys:

| Key | Meaning |
|---|---|
| `format` | `1`, a JSON integer. |
| `kind` | `install` or `check`. |
| `release` | For `install`, the release Home Assistant showed as `latest` when the button was pressed; for `check`, `null`. |
| `id` | 32 lower-case hexadecimal characters, new for every request. |
| `requested_at` | When, in ISO 8601 with a UTC offset (`+00:00` or `Z`). |
| `user` | The Home Assistant user ID of the person who asked, 32 lower-case hexadecimal characters as Home Assistant makes them, or `null` when an automation asked, and for a check through `homeassistant.update_entity`, whose call Home Assistant does not hand to the entity. Only the journal line of the request reads it, so that the owner can tell a press from a file that nobody pressed; nothing is decided on it. |

`cave_update` writes it under a temporary name in the request directory and renames it to `request.json`, so that the server only ever sees a whole request.

**The server's side.** `cave-update-request.path` starts `cave-update-request.service` when `request.json` exists (`PathExists=`).
That service runs `cave update` for the request as root, with the timeouts of `cave-update.service` (its start timeout longer by the 30 minutes an install may wait for the lock: 3 hours 30 minutes) and the same `ExecStopPost=` that finishes an interrupted switch, so that an install run that is killed is rolled back like the nightly one; a run stopped by `systemctl stop` during its switch rolls back itself, as the nightly one does, and the recovery then finds nothing left.
That recovery, `--recover`, first puts the directories right and ends a last request that a killed run left under way (above); then it ends at once without waiting for the lock when no update is in flight and no restore owes its start, so that it never keeps a unit busy while a backup holds the lock.
It is a unit of its own and not `cave-update.service`, which the outline named: that unit runs `cave update --auto`, which is the nightly run and does nothing under `CAVE_AUTO_UPDATE=0`, and a run started by the path unit must never install anything without a valid request, which a run that falls back to the nightly behaviour would.
Both run the same command with the same lock, checks, snapshot and rollback.
The run:

1. **Takes the request**, before anything else, with one `rename(2)` of `request.json` into `CAVE_DATA/.cave/ops/taken/`, a directory of root's, mode 0700, on the same file system.
   After that the container can no longer change what is examined, and the path unit does not start the service again for it.
   No request to rename: the run ends quietly with a line in the journal.
   Then, without opening it, it looks at what it took (`lstat`): only a regular file is opened, with `O_RDONLY`, `O_NOFOLLOW` and `O_NONBLOCK`, checked again with `fstat` to be the same regular file, and read once, at most 1 KiB and one byte.
   A link, a FIFO, a device, a socket or a directory is never opened: it is removed (a directory with all it holds, through descriptors, following no link and without recursion: its directories are moved up into `taken/` and removed one by one, so that a tree thousands of levels deep, which the container can make, costs a few descriptors and no stack), and the request is refused.
   What cannot be removed is said, without the names the container chose, and left in `taken/`, where every later run tries again; the names there are unique, so a leftover never stands in the way of the next request.
   The device matters because the container runs as root: opening a serial device resets many USB adapters, and a Zigbee stick is one.
   Besides, the Home Assistant service does not have the capability to create device nodes (it drops all and adds back three others in `compose.yaml`, section 10), which it has no use for; the check of the type stays, because it does not depend on that.
2. **Checks it strictly.** UTF-8; one JSON object with exactly the keys above; no key twice; `format` and the times of the right type, where an integer is an integer and not `true` (a JSON `true` is no `1`); `NaN` and `Infinity`, which Python's reader would accept, and a nesting so deep that the reader gives up are refusals, not errors; `kind` one of the two; for `install`, `release` a whole release tag (`vYYYY.MM.DD.N`, matched in full, so that a line break after it does not pass); for `check`, `release` `null`; an `id` that the server has not taken in the last 11 minutes; `requested_at` with a UTC offset, not older than 10 minutes and not more than one minute ahead of the server's clock; `user` `null` or 32 lower-case hexadecimal characters; and the spacing: an install at least 5 minutes after the last install the server accepted, a check at least one minute after the last check ended, so that a check that took 50 seconds is not followed by another 10 seconds later.
   An accepted install that then changed nothing because its release was no longer the one to choose once the tags were fetched (step 5) does not count (work package 44); the spacing then counts from the install before it.
   Such a run pulled and touched nothing, so the press for the release then offered works at once; a failed fetch still counts.
   One whose wait for the lock ran out (step 4) counts, but that wait is longer than the spacing, so the press after it works at once as well.
   Anything else is refused: the journal names the rule broken, never the content; the last request says `refused` with the rule in fixed words; nothing else happens.
   The ids taken in the last 11 minutes and the times of the last accepted install and check are kept in `CAVE_DATA/.cave/ops/`, in no snapshot and no backup; an older id needs no keeping, because its request is refused by its age: 10 minutes after its time, which may be a minute ahead of the server's clock.
   The taken file is removed once it is judged.
   An error while taking or checking the request ends this run and nothing else; the nightly run never looks into the request directory.
3. **A check** starts `cave-release-check.service`, the release check of above as the service user, and waits for it, at most 150 seconds (its unit's two minutes and a margin).
   The check keeps its rules: it does not wait for the lock (`busy` if it is taken), writes nothing on a half-done state (`busy` too), and ends within its 90 seconds; its exit status gives the last request's `checked`, with whether a newer release is now offered, `busy` or `failed`.
   A check never installs anything.
4. **An install waits for the lock**, at most 30 minutes, saying `waiting` and the holder in the last request; a request pressed during a backup is installed after it.
   If the lock is still held then, nothing is installed and the last request says which command held it.
5. **An install updates as section 9 does**, whatever `CAVE_AUTO_UPDATE` says, to exactly the release in the request, and only if it is the release `cave update` would choose now.
   A request for a release that is not newer than the installed one, that failed before, that is not a release on `main` among the tags the server has fetched, or that is older than the release an update would choose among them (`a newer release is offered now`), or newer than one that must not be jumped over (`another release has to be installed before it`, section 9), or older than one that failed while the installed release was not healthy (section 9), is refused when it is taken, as the last rule of step 2, before it waits for the lock: nothing is fetched or locked for it.
   The last of these (work package 44) keeps a request repeated after it changed nothing, which no longer counts for the spacing, from fetching again: it fetches once for each release that appears.
   Once the lock is held and the tags are fetched, a newer release that has appeared since the button was shown means that nothing is installed (`not-updated`), and the release file then offers it.
   The request never forces, never installs an older release, a release that failed or anything that is not a release on `main`, and passes nothing of its content to any command: its `release` is only compared with the releases the server itself has listed.
   Everything else is section 9 unchanged: an interrupted update is finished first and the request is then not installed; an unfinished restore, a stack in a state that no release changes (section 9), local changes, a thermostat held by `cave device-check` (for at most three days, section 9) or a check that fails stop it before anything is touched; a failed switch is rolled back and the release remembered as failed.
6. **Reports** every outcome of an install through the notification contract of section 4.5, also those that the nightly run writes to the journal only (up to date, skipped), because a person pressed the button and waits; and the alerts of section 4.5 as for every update.
   A check notifies nothing: its result is in the entry.

**Withdrawal, exactly.** Home Assistant withdraws a request that is not taken in time by removing `request.json`.
The server's rename and that removal cannot both succeed: if the server renamed first, the removal finds nothing, and Home Assistant knows the request was taken and waits for the last request instead of reporting a failure; if Home Assistant removed first, the rename finds nothing, and the server does nothing.
So "not taken" in Home Assistant always means that nothing will be installed.

**Home Assistant's side.** A small integration of its own, `cave_update`, next to the others under `custom_components/`, mounted and enabled as `cave_heating` is, which creates its own config entry.
It is not part of `cave_heating`, which is about heating, and a fault in one does not take the other down.
It is not part of "Healthy" (section 4.5): the nightly update and `sudo ./cave update` do not need it, and a release whose `cave_update` fails to load is better kept than rolled back, because the home works.
Beside the update it writes the placeholders of the floor plan's, the wall's and the neon look's dashboard where there is none (4.5, "Heating dashboard"), because it is loaded in every home and does not touch the heating; a failure of that is ignored.
It has two entities on one device, "cave_system":

- `update.cave_system`, with the features install, progress and release notes, and no others: no choice of version, because only the release the server would choose is installable, and no backup option, because every update takes its snapshot anyway (a backup in Home Assistant's own sense would be something else).
  It does not poll; it reads the files on its own timer.
- `button.cave_system_check_for_updates`, which asks for a check.

They show no picture, since a custom integration has none at Home Assistant's brands service, and their names ship in English and German.

| Attribute of the update entity | From the two files |
|---|---|
| installed version | `installed` |
| latest version | `latest` |
| in progress, percentage | `run` and the last request: in progress while a run is under way or an install request of this integration waits; a percentage, a rough guide and labelled as one: from `run.progress`, moved from `from` towards `to` with the time since the step began, slower the longer it takes, and never above 99; without a usable `progress` by stage (waiting for the lock 0, `checking` 10, `preparing` 30, `switching` 60, `starting` 80, `rolling-back` 90); the stage itself as an attribute `stage`. A check is not progress: it shows as `stage` `checking` without the entry being in progress, so that it never blocks an Install |
| release summary | In at most 255 characters: whether updates are automatic at night or manual only; while a release is offered and no run is under way, what installing it restarts, from `restarts` ("Installing restarts Home Assistant for about a minute; this page reconnects by itself.", "Installing should restart only mosquitto; Home Assistant should keep running.", "Installing should not restart Home Assistant: the release changes nothing it runs.", or for `null` "Installing may restart Home Assistant …"); the releases that failed and are skipped; the outcome of the last request while it is less than a day old, for a check "checked at HH:MM: no newer release" or the newer release; that the release file is old, when it was written more than a day ago; and the button not set up, with the command (below). It is read as Markdown, so what the server wrote (its sentence about a request, the names of services, units and directories) is escaped (`cleaned`, `markdown_stranger`, section 6); a text that is too long is not cut inside an escape |
| release notes, release link | `notes`, `notes_url`; after the notes' first line (the release they belong to), the same sentence about what installing restarts, because the install dialog shows the notes and not the summary |
| automatic update | `auto_update`. While it is on, Home Assistant offers no Skip, which would only hide the entry in Home Assistant while the nightly update installs the release anyway |

`cave_update` reads the two files every 30 seconds, and every 5 seconds while a run or a request is under way.
The entity is unavailable while the release file cannot be read, is not one JSON object of a known format, or is incomplete.
A release file that does not exist is not such an error: it is what a server shows on which the button's units were never installed (below).
A `run` that has not changed for five hours (the longest a run can last under its unit's timeouts) counts as ended without a word: not in progress, and the summary says to look at `cave status`.
When the integration is set up, at every start of Home Assistant, it removes a `request.json` older than 10 minutes, which the server would refuse anyway, so that a request left behind by a restart within the 60 seconds below never blocks Install.

**Check for updates now.** Home Assistant's frontend at 2026.12.4 (frontend 20261125.7, as 20261028.8 of 2026.11.3, `src/data/update.ts`, `checkForEntityUpdates`) has "Check for updates" in the menu of Settings and of Settings › Updates; it calls `homeassistant.update_entity` on every update entity and then waits 15 seconds for one of them to change, saying "no new updates" if none does.
The update entity's more-info dialog has no such action.
So the integration turns a refresh of `update.cave_system` into a check request: Home Assistant's `homeassistant.update_entity` calls the entity's update, and since the entity does not poll, nothing else does.
The button entity asks for the same, for a dashboard and the phone app.
Either:

- refuses, without writing anything, while any request waits to be taken or the button is not set up, and is silently skipped while an update runs or an install this integration asked for waits for the lock (its end writes the release file anyway).
  Through `homeassistant.update_entity` it never fails: a refusal there is only logged, because the frontend's "Check for updates" calls it for every update entity at once;
- writes a request of kind `check`, at most one a minute from Home Assistant's side as well, and shows `stage` `checking` until the last request says `checked`, `busy` or `refused`; then the entry shows the newer release, or "no newer release" in its summary.
  The server answers within the check's 90 seconds; the frontend's toast, which waits 15 seconds, sees the entity change when the check has been taken.

A check changes nothing on the server but the release file, at most once a minute, so it is allowed to every user who may control the entity, the partner included: `homeassistant.update_entity` is not an administrator's action in Home Assistant, and the decision is to leave it so rather than build a second rule for the button.

The Install action, for administrators only, which Home Assistant enforces itself (at 2026.12.4, as at 2026.11.3, the actions `update.install`, `update.skip` and `update.clear_skipped` are registered for administrators only, and so are the full release notes over the WebSocket API):

- refuses while a run is under way or a request is waiting to be taken, and when `latest` equals `installed`;
- refuses, without writing a request, while the release file is missing or its `button` is not `ready`, with the message below;
- writes the request and waits up to 60 seconds until the last request names its `id`, and up to 150 seconds more while the server runs a check, because the request service takes the next request only once the check has ended.
  `accepted` or later: the action returns, and the entity shows the progress from then on.
  `refused`: it fails with the server's reason in fixed words.
  Not taken in time: it withdraws its request (above) and fails with "the server did not take the request", naming `cave-update-request.path` and `sudo /opt/cave/scripts/provision-host.sh`, which installs it; if the request was gone already, because the server took it in the last moment, it waits once more for the last request.

The partner, who is not an administrator, sees the entity's state where a dashboard shows it: the installed and latest version, the release summary and the release link, which are attributes every user can read.
She can ask for a check, and can neither install, skip nor read the full release notes.
An automation calls the actions without a user and is allowed: only an administrator can make one.

**What Home Assistant shows during its own update.**

| While | Home Assistant |
|---|---|
| The request waits for the lock; the fetch, the pull and the checks (minutes) | Runs as before: the entry is in progress, with its stage. |
| The switch of a release that changes nothing Home Assistant runs (`restarts` without `homeassistant`) | Runs as before: the release is checked out (and any other service it changes restarted) beside it; the stage is `switching`, then `starting`. |
| The switch of a release that changes what Home Assistant runs: stop, snapshot, check out, start | Stopped. The web page shows the frontend's own "connection lost" and reconnects by itself; the phone apps show that they are not connected. There is nothing else Home Assistant can show while it is not running. |
| The new release has started and the server waits for it to be healthy | The new release reads the release file: in progress, stage `starting`. |
| Installed | Not in progress; the installed version is the new release; the notification `Installed v…`. |
| Rolled back | The previous release starts again with the snapshot's state, but reads the release file, which no snapshot contains: in progress at `rolling-back`, then the installed version is the previous release, the failed one is no longer offered, and the summary says it failed; the notification and the alert `update rolled back` of section 4.5. |
| The run was killed or the power cut | The recovery (section 9) finishes the switch and writes the outcome at its end; until then, after the five hours above at the latest, the entry stops showing progress. |

**When the button is not set up.** The four units come with the release, but only `scripts/provision-host.sh` installs and enables them, so a server installed before work package 34 has the integration after its next update and not the units, and directories that Docker made (above).
The owner decided that this is detected and shown, not only documented, in three places, each naming the one command that sets it up, `sudo /opt/cave/scripts/provision-host.sh`:

- **The server** decides it, in one function that `cave update` and `cave status` share.
  For each of `cave-update-request.path`, `cave-update-request.service`, `cave-release-check.timer` and `cave-release-check.service` it asks systemd (`systemctl show`, which needs no root) whether the unit is known, whether the path unit and the timer are enabled, and whether the path unit has failed, and it compares each installed unit file with the release's own as `provision-host.sh` writes it (the service user's name, and in the path unit the state directory, put in); and it looks at the owners and modes of the two directories.
  The answer is the first that applies: `no-systemd` on a machine without systemd (a development checkout, the demo, the pipeline), `missing`, `disabled`, `failed`, `outdated`, `directories`, otherwise `ready`.
  An error while asking counts as `missing`, never as `ready`.
- **`cave update`** writes the answer into the release file's `button` in every run, the nightly one under `CAVE_AUTO_UPDATE=0` included, which for this writes the release file without fetching, so that the morning after the release arrives the entry says so; as root it first puts the directories right (above).
  While the answer is not `ready` (and not `no-systemd`), the run's output and the journal say so with the command, and one notification says it once per installed release, remembered in `CAVE_DATA/.cave/ops/`, so that it is not repeated every night.
  It is a notification, not an alert: the home works.
  The run that installs work package 34's release is still the release before's code and cannot see it; the next run does, at the latest the next night.
- **`cave status`** asks systemd itself, not the file, and shows the line `Install button:` with `ready`, or what is wrong, which units and directories, and the command.
  Its exit status does not change.
- **The entities** show it in the update entity's release summary, raise a repair issue in Home Assistant (Settings › Repairs) with the command, and refuse Install and a check at once without writing a request.
  A missing release file is shown the same way, because on such a server nothing writes it: the release check's timer is one of the missing units.
  The repair issue goes away when the release file says `ready`.
  Under `no-systemd` the summary says that the button needs the server's units, and there is no repair issue.

`provision-host.sh` starts the release check's service once after it has installed its units and put the directories right, so that the release file says `ready` at once and not only at the next check.

**A unit of an earlier release.** Only `provision-host.sh` installs units, but a server provisioned before work package 44 has the release check's hourly timer, and the owner cannot be asked to provision again for a schedule.
So every run of `cave update` as root (the nightly one, `--recover`, a request run, `sudo ./cave update`) first replaces a unit file in `/etc/systemd/system` that is exactly one of an earlier release's, as provisioning wrote it (the list `EARLIER_UNITS`, today that timer alone), with the release's own, as provisioning writes it, then runs `systemctl daemon-reload` and restarts the timer if it runs, and says so in its output and the journal.
The update that installs work package 44's release runs the release before's code, which cannot; the recovery that its unit runs right after it (`ExecStopPost=`) is the new release's, and renews the timer then.
Until it is renewed, the server's answer above counts the earlier file as up to date: it works, only less often.
Any other file, changed by hand or a link, is left alone and is `outdated` as before; a renewal that fails is a warning naming `provision-host.sh` and changes nothing else; when `systemctl daemon-reload` fails after the file was replaced, it says that systemd keeps the earlier schedule until it reloads its units (at the next boot, by hand or by `provision-host.sh`).
A run that finds a switch or a restore left to finish renews nothing, because its recovery may return to the release before, whose answer would find the new file out of date; the first run after the recovery renews it.
The 60 seconds after which Install gives up remain for what no one can see in advance: a path unit stopped by hand, or a server that does not answer.

**`cave status` and `cave watch`.** `status` reads the two files and the systemd units without taking the lock, and adds three lines: the newest available release and when it was checked; `Install button:` as above; and the last request with its outcome, or a request that waits.
Its exit status does not change: a button that is not set up leaves the home as healthy as before.
`cave watch` does not change: an install request run is an update, so the watch says nothing while it holds the lock and reports whatever incident it leaves behind, as for the nightly one; a request that waits holds no lock, and the watch watches meanwhile; a release check holds the lock for seconds, during which the watch says nothing, as for any holder.
A path unit that has failed is not an incident of the stack; `status` shows it.

**What a forged request can do.** The Home Assistant container is less trusted than root: an integration or a mistake in it can write any file into its request directory.
The most such a file can do is start, at most once every 5 minutes, the update to the release that the nightly run would install anyway, at a time the owner did not choose: a few minutes without Home Assistant, as every update costs, with the rollback if it fails; and a fetch of the tags at most once a minute for checks, and for installs at most once every 5 minutes plus once for each release that appears (an install that changed nothing does not count for the 5 minutes, and a request for the release it asked for is refused from then on without a fetch).
It cannot choose a commit, an older or failed release, `--force`, an option, a path or a command; the server takes it by renaming it out of the container's reach, opens nothing but a regular file, follows no link and reads at most 1 KiB of it.
`cave_update` looks at a waiting request the same way, so that a FIFO or a link left there cannot hold or mislead it.
A request that is not taken within 10 minutes, because the path unit is missing or stopped, is refused when it is taken later, so that no forgotten press installs anything days afterwards.
A request is taken once: its id is remembered for as long as its time can pass the rule of age.

**Fail-safe.** Whatever of this fails, the nightly update and `sudo ./cave update` work as before: they do not read the request directory, and a failure to write the release file changes no outcome.
Without the button's units, Install and a check are refused at once and name the command that sets them up; a path unit stopped in a way the server has not reported yet makes Install fail after 60 seconds; nothing is installed in either case.
A `request.json` that the server cannot rename (a disk error) would start the service again and again; systemd's limit on how often a path unit may start its unit then stops the path unit, which `cave status` shows, and nothing is installed.
A release file that Home Assistant cannot read makes the entity unavailable, never a wrong offer.
Home Assistant down, or the integration not loaded: there is no button, and nothing else changes.

**What the owner decided** (3 December 2026), beyond the outline, so that these are no longer defaults but answers:

1. **Without automatic updates.** An Install works with `CAVE_AUTO_UPDATE=0`, because a manual update is what that setting leaves.
2. **What the button installs.** Only the release it showed, and it never forces; a release that failed stays for `sudo ./cave update --force` on the server.
   A request pressed during a backup or `apply` waits for it; one pressed during an update is refused by Home Assistant.
3. **The release check.** Every hour from 06:00 to 23:00, so that a release made by day is offered the same day.
   Changed on 10 December 2026 at the owner's request, "Home Assistant should always offer the latest update": every 15 minutes, day and night (work package 44).
4. **A newer release between showing and pressing.** Nothing is installed, and the newer release is offered, to be pressed again.
5. **Missing units.** `cave update`, `cave status` and the entity itself detect that the button's units are missing, disabled, failed or out of date, and name the one command that sets them up, `sudo /opt/cave/scripts/provision-host.sh`; documenting it alone is not enough (above).
6. **Check for updates now.** From the entry, through Home Assistant's own "Check for updates" and a button of the integration, as a request of kind `check` through the same strictly checked path, at most once a minute, allowed to every user who may control the entity, never an install.

Nothing of this subsection is open.

## 5. Heating logic: `cave_heating`

### 5.1 Configuration

The description of the home is `cave/heating.yaml` in the state directory. Change it on the server and run `./cave apply`.

```yaml
version: 1
presence:                      # optional; someone is home if any of these says so
  - device_tracker.max_phone
away_delay: "00:30:00"
away_temperature: 16.0         # first-start value, see below
heat_while_away: "17:00-22:00" # optional: an empty home keeps its schedule then, see 5.3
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
    window_detection:          # counted by the insights and the pre-heat, see 5.8 and 5.9
      - binary_sensor.bad_heizung_open_window_detected
    schedule: schedule.bathroom_heating
    preheat: false             # optional: left out of the pre-heat, see 5.9
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung   # a FRITZ!Smart Thermo 302
    temperature_sensor: sensor.schlafzimmer_temperature  # a Bluetooth thermometer
    sensor_correction: true    # optional: the target sent follows the room sensor, see 5.13
    full_warmup: true          # optional: warmed up at full power, see 5.13
    guest_mode: false          # optional: set back when the residents leave while a guest stays, see 5.19
  - id: guest_room
    name: Gästezimmer
    trvs:
      - entity: climate.gaestezimmer_heizung
    schedule: input_boolean.guest_mode   # on while guests stay
    follows_away: false        # optional: keeps its schedule while away and on holiday, see 5.3
insights: {}                   # optional, see 5.8
preheat: {}                    # optional, see 5.9
holiday:                       # optional, see 5.11
  calendar: calendar.holidays  # optional: its events are holidays
  title: Holiday               # with calendar: only events whose title contains it
mould: {}                      # optional, see 5.12
outdoor_temperature: sensor.balcony_temperature   # optional, see 5.7
outdoor_humidity: sensor.balcony_humidity   # optional, the same place as the temperature, see 5.14
airing_reminder: {}            # optional, needs outdoor_humidity and mould, see 5.14
radiator_check: {}             # optional, needs preheat, insights and outdoor_temperature, see 5.16
summer_hints: {}               # optional, needs outdoor_temperature, see 5.15
dry_air: {}                    # optional, needs outdoor_temperature and mould, see 5.17
leaving_note: {}               # optional, needs presence, see 5.18
guest_mode:                    # optional, see 5.19
  entity: input_boolean.guest_mode
days_off:                      # optional, see 5.20; {} gives the two switches alone
  public_holidays: calendar.public_holidays
watched_rooms:                 # optional: rooms without a thermostat, see below
  - id: hallway
    name: Flur
    temperature_sensor: sensor.flur_temperature
    humidity_sensor: sensor.flur_humidity
```

- Per room only `id`, `name` and one thermostat are required.
  A room's `id` may not be `outdoor` or `home_outdoor`, whose temperature sensor would clash with the home's outdoor temperature sensor (section 5.2).
  A room's `temperature_sensor` may not be the temperature sensor `cave_heating` creates for a room of the file, `sensor.cave_<room>_temperature`, its own or another's: that sensor shows a room's temperature, which comes from the room sensor, so the room would read its own reading back and keep its last reading as fresh after the real sensor had stopped.
  A room without a schedule is at comfort whenever someone is home; without a room sensor it shows the average of its thermostats' own readings; without window contacts it has no window pause.
  An empty room list is valid.
- `presence` takes one entity or a list. A zone counts as home when its count is above zero, a person or device tracker when it is `home`, anything else when it is `on`.
- **Temperatures are adjusted in the UI, not in this file.** The comfort, eco and away values in the file are used only the first time an entity appears.
  After that the value set in the UI wins, and a differing value in the file is reported in the log on load.
- A thermostat may be marked `slow: true`. Thermostats from the FRITZ!Box integration are slow by default.
- A thermostat's `settings` block lists device settings for the controller to set, such as which temperature sensor the thermostat regulates on.
  The option names are those the device shows in Home Assistant; the pairing guide lists them per model.
- An optional `timing:` block overrides the timing values named in sections 5.4 and 5.5. The defaults suit real devices. The demo home sets them to seconds so that end-to-end tests finish quickly.
- `version` is the format of the file.
  A newer release keeps accepting every earlier version and converts it on load.
  A new optional key keeps the version: a file that was valid stays valid, or the version changes with a converter.
  For `heating.yaml` that has no exception.
  An optional file may instead be refused with a message that says what to do, as `plan.yaml` of version 1 is by `apply`; its applied copy still passes.
- `heat_while_away` is optional and needs `presence`: `"HH:MM-HH:MM"` in local time, the start before the end (`"24:00"` is allowed as the end), the hours in which a room that is away by presence follows its schedule (section 5.3, "The evening of an empty home").
  Without it nothing of that exists.
- `outdoor_temperature` is optional: a `weather` entity (its attribute `temperature`) or a `sensor` in °C (or °F, converted), from which the system takes the outdoor temperature (section 5.7).
  At home it is `weather.cave_outdoor`, the Met.no entry `cave bootstrap` sets up from `CAVE_WEATHER_LOCATION`.
- `summer` is optional, and needs `outdoor_temperature`: the automatic summer mode of section 5.7. `summer: {}` takes every default; its keys are `summer_from` (16.0 °C), `summer_days` (3), `heating_below` (14.0 °C, lower than `summer_from`), `heating_days` (2), `min_coverage` (0.75, from 0.5 to 1), `missing_days` (3) and `forecast_days` (2, from 0 to 2; 0 uses no forecast; section 5.7, S10); the thresholds from -30 to 40 °C, the days whole numbers of at least 1, `summer_days` and `heating_days` at most 7 (the days kept for the notification, S9).
  Without it the home mode changes only by hand.
- The `timing:` block also holds `summer_day` (24 hours: a local calendar day; any other value, at least 30 seconds, makes days of exactly that length, counted from the Unix epoch, as in the demo) and `outdoor_stale` (3 hours), both of section 5.7.
- `insights` is optional: the heating insights of section 5.8. `insights: {}` takes every default; its keys are `summary` (`true`; `false` sends no weekly summary) and `summary_time` (`"08:00"`, `HH:MM`, the local time on Monday at which the weekly summary is sent).
  Without it nothing is counted, and no entity, view or notification of section 5.8 exists.
- `window_detection` is optional per room and needs `insights`, `preheat` or `window_reminder`: one entity or a list of `binary_sensor` or `input_boolean` entities that are `on` while the room's window is open, or a device believes it is, and that must not pause the heating, such as the FRITZ!SmartHome integration's "Open window detected" of a thermostat (section 5.6).
  They count as windows for the insights (section 5.8, I2) and for the pre-heat (section 5.9, P5), and, with the reminder's `detection: true`, as the source of a room without window contacts for the window-open reminder (section 5.10, W1), and for nothing else; an entity may not be listed both there and under `windows`.
- The `timing:` block also holds `insights_day` (24 hours, at least 30 seconds), the length of the insights' day, as `summer_day` is the summer mode's (section 5.8, I3).
- `preheat` is optional: the learning pre-heat of section 5.9. `preheat: {}` takes every default; its keys are `max_lead` (`"02:00:00"`, from 15 minutes to 4 hours), `dead_time` (`"00:15:00"`, up to 1 hour), `margin` (`"00:10:00"`, up to 1 hour), `min_rise` (1.0 K, from 0.5 to 5), `min_samples` (8, a whole number from 3 to 30) and `heat_hours` (optional, `"HH:MM-HH:MM"` in local time, the start before the end: when the building's boiler heats, an override of what P6 learns).
  Without it nothing is recorded, and no entity, card line or notification of section 5.9 exists.
- `preheat` is also optional per room, and needs the block: `false` leaves the room out of the pre-heat; `true` pre-heats a room without a room sensor, and needs a `schedule` that is a `schedule` entity.
  Unset, a room whose `schedule` is a `schedule` entity takes part, and is pre-heated once it has a `temperature_sensor` (section 5.9, P10).
- The `timing:` block also holds `preheat_check` (5 minutes, at least 10 seconds), how often the controller evaluates while a comfort start lies within `max_lead` (section 5.9, P2).
- `window_reminder` is optional: the window-open reminder of section 5.10. `window_reminder: {}` takes every default; its keys are `delay` (`"00:20:00"`) and `repeat_every` (`"00:30:00"`), both from 10 seconds to 4 hours, `repeats` (2, a whole number from 0 to 5), `colder_than` (15.0 °C, from −30 to 40), `detection` (`false`), `on_leaving` (`true`), `other_rooms` (none), and the guess from the room sensor (section 5.10, W13 to W20, work package 56): `guess` (`false`; `true` turns it on), `guess_fall` (1.1 K, from 0.3 to 5.0), `guess_within` (`"01:30:00"`, from 10 minutes to 4 hours) `guess_recover` (0.3 K, from 0.1 to 3.0), and, work package 67, `guess_baseline` (`"02:00:00"`, from 10 minutes to 4 hours), `guess_below` (0.3 K, from 0.1 to 3.0) and `guess_deep` (2.5 K, from 1.0 to 10.0), and, work package 69, `guess_shared` (none: a list of groups, each a list of at least two ids of `rooms` or `watched_rooms`, each id in one group only) and `guess_shared_hold` (`"00:20:00"`, from 1 minute to 2 hours, only with `guess_shared`), all eight only with `guess: true`.
  Without it nothing of section 5.10 exists, and the notification package's "Window left open" stays as it is.
- `other_rooms` of `window_reminder` lists rooms without a thermostat that get reminders and nothing else (section 5.10), each with `id` (an ASCII slug, as a room's, distinct from every room's and from each other's), `name` (for the messages) and `windows` (one entity or a list of `binary_sensor` or `input_boolean` entities, none named anywhere else in the file), and no other key.
- `window_reminder` is also a key of a room, optional and only with the block: `false` leaves the room out of the reminder, its guess included (section 5.10, W1 and W13).
  It is a key of a room of `watched_rooms` too, optional and allowed whenever the block exists: `false` leaves the watched room out of the guess, which is all of the reminder such a room can have (W13).
- `holiday` is optional: holiday mode of section 5.11. `holiday: {}` takes every default; its keys are `calendar` (none; a `calendar` entity whose events are holidays), `title` (required with `calendar` and not allowed without it: a non-empty text an event's title must contain, case ignored, so that not every event of the calendar is a holiday) and `wait_after_end` (`"02:00:00"`, from 0 to 24 hours: how long after a holiday's end its warm-up waits for someone to come home).
  Without it nothing of section 5.11 exists.
- `mould` is optional: the mould guard of section 5.12. `mould: {}` takes every default; its keys are `surface_factor` (0.70, from 0.3 to 0.95: the temperature factor f_Rsi of the room's coldest wall, DIN 4108-2's minimum) and `high_for` (`"02:00:00"`, from 10 seconds to 24 hours: how long a room's risk must stay high before it is told).
  Without it nothing of section 5.12 exists, and the notification package's "High humidity" stays as it is.
- `sensor_correction` is optional per room, `false` by default: `true` corrects the target sent to the room's thermostats from its `temperature_sensor`, so that the room reaches its target where it is measured (section 5.13).
  It needs a `temperature_sensor`, and is refused for a room with a thermostat that has an `external_temperature`, which regulates on the room sensor already.
  `sensor_correction_max` (3.0 K, from 0.5 to 6, only with `sensor_correction: true`) bounds the correction either way; the correction is sent in whole steps of the room's thermostats, so a maximum below their step (0.5 for thermostats that take whole degrees) sends nothing: the correction reaches the maximum and holds there (`holding`, at its limit).
  The `timing:` block holds `sensor_correction_interval` (15 minutes, at least 10 seconds), how often the correction moves; a room sensor that has not reported for two of these intervals holds it.
- `full_warmup` is optional per room, `false` by default, and `true` needs `sensor_correction: true`: a room clearly below its target is sent the target plus its whole `sensor_correction_max` at once, and a warm-up begins with the correction that last held the room (work package 108, section 5.13).
  Without it the room is sent exactly what it was sent before.
- `follows_away` is optional per room, `true` by default: `false` keeps the room on its own schedule while the home is away and during a holiday, so that neither row 5 of section 5.3 (the away temperature, by presence or by the home mode `away`) nor rows 4b and 4c (the holiday and its warm-up, section 5.11) ever set it.
  It was added at the owner's request: a guest room that stays at its eco temperature while nobody is home and is at its comfort temperature while a guest switch, its `schedule`, is on, also while the owners are away or on holiday and guests are in the flat.
  Anything but `true` or `false` is refused.
  Everything else stays as for any room: summer, a room switched off, the window pause, a boost or an override, the mould guard and the sensor correction.
- `mould` is also a key of a room, optional and only with the block: `false` leaves the room out of the guard; `true` needs the room's `temperature_sensor` and `humidity_sensor`.
  Unset, a room with both takes part (section 5.12, M1).
- `outdoor_humidity` is optional and needs `outdoor_temperature`: a `sensor` in %, beside it (work package 71, section 5.14).
  A dew point needs both, so the file is refused with one and not the other.
  A value not above 0 % or above 100 %, or unavailable, unknown or older than `sensor_stale` (section 5.4), is no reading.
  Without `airing_reminder` only the dashboard cards read it, which show it as it is beside the outdoor temperature (section 6).
  `outdoor_temperature` and `outdoor_humidity` must be measured at the same place, best by one device: a relative humidity belongs to the temperature it was measured at, so one read on a warmer wall does not fit a weather service's temperature.
  At 2 °C and 90 % (dew point 0.5 °C) a sensor 3 K warmer reads 73 %, and the dew point computed from it and the 2 °C is -2.4 °C, about 3 K too low, which uses up the default `dew_point_gap` of 3 K: the message would say airing helps when it may not.
  The validator cannot know this.
  If the two are not one device, make a template sensor that gives the humidity at the temperature of `outdoor_temperature` (the dew point of the humidity sensor's air, converted to relative humidity at that temperature) and name it as `outdoor_humidity`.
- `airing_reminder` is optional: the airing reminder of section 5.14, and it needs `outdoor_humidity` and `mould`.
  `airing_reminder: {}` takes every default; its keys are `time` (`"08:00"`, `HH:MM`, local time), `dew_point_gap` (3.0 K, from 0.5 to 15.0), `catch_up_until` (`"11:00"`, `HH:MM`, not before `time`), `surface_from` (70.0 %, from 50.0 to 95.0), `max_rooms` (3, a whole number from 1 to 10) and `recipients` (a list of Home Assistant notify actions such as `notify.mobile_app_<phone>`, each once, none by default, which means the one phone of `input_text.cave_notify_service` as every notification goes; **a list replaces that default**, so with any entry every phone that is to get the message is named, the first one included).
  Without it nothing of section 5.14 exists.
- `radiator_check` is optional: the weak radiator check of section 5.16, and it needs `preheat`, `insights` and `outdoor_temperature`.
  `radiator_check: {}` takes every default; its keys are `slower` (1.6, from 1.3 to 3: how many times as long as usual a warm-up takes to count as slow) and `recipients` (notify actions that get its messages instead of the one in `input_text.cave_notify_service`, as for `airing_reminder`).
  Without it nothing of section 5.16 exists.
- `leaving_note` is optional: the note of what is open or on of section 5.18, and it needs `presence`.
  `leaving_note: {}` takes every default; its keys are `after` (`"00:10:00"`, or `away_delay` where that is shorter; from 10 seconds to `away_delay`), `only_when_cold` (`false`), `machines` (`true`), `also` (none, at most 10; each with `entity`, a `switch`, `binary_sensor`, `input_boolean` or `media_player` that is not one of the system's own `cave_...`, each once, and `name`, 1 to 40 characters) and `recipients` (as the airing reminder's).
  Without it nothing of section 5.18 exists.
- `guest_mode` is optional: guest mode of section 5.19.
  Its keys are `entity` (required: an `input_boolean` that is not one of the system's own `cave_...`; it may be a room's `schedule` and may not stand in `presence` as well), `remind_after` (3, a whole number of days from 1 to 14), `recipients` (as the airing reminder's) and `ask_new_devices` (`false`; `true`: a new phone on the Wi-Fi asks whether a guest stays, G13 to G17).
  Without it nothing of section 5.19 exists, also where a guest switch is a room's schedule.
- `days_off` is optional: public holidays and days off of section 5.20.
  Its one key is `public_holidays` (none by default: a `calendar` whose all-day events are the public holidays, not the calendar of the holiday mode).
  `days_off: {}` gives the two switches for a day off alone.
  Without it nothing of section 5.20 exists.
- A room's `guest_mode` is optional, `true` by default: `false` marks a room a guest does not use, which is set back once the residents have been gone for the away delay although guest mode keeps the home as it is (rule G12 of section 5.19).
  It is refused without the block `guest_mode`, without `presence`, and together with `follows_away: false`, which already says that the room never follows the residents.
- `watched_rooms` is optional (work package 51): rooms without a thermostat, which are watched and never heated, such as a bathroom or a hallway with only a temperature and humidity sensor.
  Each has `id` (an ASCII slug, as a room's, distinct from every room's and each other's; it may be the id of an entry of the window reminder's `other_rooms`, which then holds the same room's window contacts), `name` (shown, and the Home Assistant area of its device, as a room's), `temperature_sensor` (required, a `sensor`, not a heated room's `sensor.cave_<room>_temperature`), `humidity_sensor` (optional, a `sensor`, not its `temperature_sensor` and not another watched room's, as the notification package keys "High humidity" by it), `mould` (optional and only with the `mould` block, as a room's: `false` leaves it out of the guard, `true` needs its `humidity_sensor`; unset, one with a `humidity_sensor` takes part) and `window_reminder` (optional, whenever the `window_reminder` block exists: `false` leaves it out of the guess from the room sensor, section 5.10, W13), and no other key.
  Such a room has no room thermostat, schedule, window pause, target or problem sensor, and nothing sends anything to a device for it; the home mode, away, holiday mode, the summer mode, the pre-heat, the insights, the window-open reminder but for its guess from the room sensor (section 5.10, W13: with `guess: true`, a watched room with a `humidity_sensor` and no entry of `other_rooms` of its id gets the guess's notification), what the thermostats accept (section 5.2) and the costs (section 15) do not know it.
  It gets a line in the dashboard's start view (section 6), the notification package's "High humidity" read from its `humidity_sensor`, and with `mould` the guard's risk and notifications, never its protection (section 5.12).
  Without the key nothing of it exists.
- `summer_hints` is optional: the summer hints of section 5.15, which need `outdoor_temperature`.
  `summer_hints: {}` takes every default; its keys are in section 5.15: `room_from` (25.0 °C, from 15 to 35), `cooler_by` (2.0 K, from 0.5 to 10), `day_from` (18.0 °C, from 5 to 30), `evening` (`"18:00-22:30"`), `morning` (`"06:30-12:00"`), both two times of day with the first before the second, `weather` (none), `wall_below` (2.0 K, from 0 to 6) and `recipients`.
  `damp_in_summer: true` is a key of a room of `rooms` and of `watched_rooms`: a room where airing in summer can bring damp in (E8).
  It needs both of the room's sensors, `outdoor_humidity` and the `summer_hints` block, and is refused without them.
- `dry_air` is optional: the "Dry air" hint of section 5.17, which needs `mould` and `outdoor_temperature`.
  `dry_air: {}` takes every default; its keys are `below` (35 %, from 20 to 40), `days` (3, a whole number from 2 to 7) and `recipients` (as the airing reminder's).
  Without it nothing of section 5.17 exists.

**The `timing:` block.** Every key is optional. Its default, as the file writes it, and the section that says what it does:

| Key | Default | Section |
|---|---|---|
| `debounce` | `"00:00:02"` | 5.5 |
| `confirm_timeout` | `"00:05:00"` | 5.5 |
| `confirm_timeout_slow` | `"00:20:00"` | 5.5 |
| `resend_attempts` | `3` | 5.5 |
| `retry_interval` | `"00:30:00"` | 5.5 |
| `manual_settle` | `"00:00:45"` | 5.5 |
| `command_budget_per_hour` | `20` | 5.5 |
| `budget_exhausted_hours` | `3` | 5.5 |
| `feed_threshold` | `0.2` | 5.5 |
| `feed_min_interval` | `"00:10:00"` | 5.5 |
| `feed_max_interval` | `"00:25:00"` | 5.5 |
| `sensor_stale` | `"03:00:00"` | 5.4 |
| `window_unavailable_grace` | `"00:30:00"` | 5.4 |
| `presence_unavailable_grace` | `"00:30:00"` | 5.4 |
| `summer_day` | `"24:00:00"` | 5.7 |
| `outdoor_stale` | `"03:00:00"` | 5.7 |
| `insights_day` | `"24:00:00"` | 5.8 |
| `preheat_check` | `"00:05:00"` | 5.9 |
| `sensor_correction_interval` | `"00:15:00"` | 5.13 |

**How a change takes effect.** Home Assistant never reads the file you edit.
`./cave apply` validates it completely, with messages that name the room and field, and only then stores it as the applied copy.
The applied copy is the only file `cave_heating` loads, at start-up and on reload.
An invalid edit therefore changes nothing: not now, and not after a restart or an update.
Before an update is installed, the applied copy is checked against the new release (section 9).
Entities named in the file that do not exist yet, because a device is not paired, are handled as in section 5.4; they never stop Home Assistant or the other rooms.

### 5.2 Entities

The integration sets every entity ID explicitly from the room `id`, so the IDs below are a contract for the dashboard, the tests and any later app.
Unique IDs follow the scheme `<room id>_<key>`.
The integration is represented by one config entry, which it creates itself the first time Home Assistant starts with `cave_heating:` in its configuration, so that each room is a device placed in its area.

**How often they are written** (rule V1 of work package 78, for the size of the database).
`climate.cave_<room>`, `sensor.cave_<room>_temperature` and `sensor.cave_<room>_mould_risk` show one stored snapshot of their room, also when Home Assistant writes one of them by itself.
It is written at once when anything but a measured number changes (the mode, the target, the preset, the action, the reason, an end time, the level, `high_since`, `protection`, the availability, or a number that appears or disappears), or when the room's temperature moved by 0.2 °C or its humidity by 2 % since the last write, compared in whole tenths.
Any other changed number is written once 5 minutes have passed since the last write, by a timer and not by the next reading; what is computed from the readings (`dew_point`, `surface_humidity`, `surface_temperature`, `outdoor`) never writes sooner.
The mould sensor of a watched room follows the same rule alone.
Nothing that decides reads a held value (V2): the control, the pre-heat, the insights, the window guess, the mould guard and the airing reminder work on the controller's own readings.
The dashboard sees held values, and so does "High humidity" of the notification package (section 6), which can come and go up to 5 minutes later.

Per room:

| Entity | Purpose |
|---|---|
| `climate.cave_<room>` | The room thermostat. Modes `heat` and `off`. Target within what the room's thermostats accept, in their step (below; 5 to 30 °C in 0.5 K steps until they have reported). Presets `comfort`, `eco`, `away`, `boost` and `none`. Attributes `reason` (as `sensor.cave_<room>_reason`), `override_until` and `boost_until`; only for a room with `sensor_correction: true` also `sensor_correction` (K added to the target sent to its thermostats now, 0.0 when none) and `sensor_correction_state` (`active`, `holding`, `no_sensor` or `failed`, and with `full_warmup: true` also `full`; section 5.13). The target shown is always the room's own. |
| `number.cave_<room>_comfort_temperature`, `number.cave_<room>_eco_temperature` | The two schedule temperatures, within what the room's thermostats accept, as the room's target. |
| `button.cave_<room>_resume_schedule` | Ends a boost or override. |
| `binary_sensor.cave_<room>_window_open` | On while the window pause is in effect. |
| `binary_sensor.cave_<room>_problem` | On when something needs attention. The attribute `thermostats` maps each thermostat to `ok`, `pending`, `unresponsive`, `blocked`, `held`, `unavailable` or `missing`; the attribute `messages` lists what is wrong in words. |
| `sensor.cave_<room>_temperature` | The room's temperature as a state: the number `climate.cave_<room>` shows as its `current_temperature` (the room sensor while it is fresh, otherwise the average of the thermostats' own readings, section 5.4), to a tenth, in °C, device class `temperature`, state class `measurement`; unknown while the room has no temperature, unavailable while `climate.cave_<room>` is. It gives the dashboard's graph of every room's temperature one line per room (section 6, work package 50); a graph of `climate.cave_<room>` would also draw the room's target and when it heated. It changes nothing the controller does. Because of it, a room's `id` may not be `outdoor` or `home_outdoor`, whose sensor would be `sensor.cave_outdoor_temperature` or have its unique ID, and no room's `temperature_sensor` may be one of these sensors (section 5.1). |
| `sensor.cave_<room>_reason` | Why the room is at its current target: one of the reasons in section 5.3. For a room whose `schedule` is a `schedule` entity, the attribute `week`: the helper's periods per weekday, `monday` to `sunday`, each a list of `"HH:MM-HH:MM"` in the order of their start (`24:00` for the end of the day), read with `schedule.get_schedule` at the start, after a reload that changes the room's schedule and whenever the helper writes its state; none while the helper cannot be read. It is for the dashboard's week plan (section 6), which a template cannot read from the helper, changes nothing the controller does, and is not recorded. |
| `sensor.cave_<room>_heat_call_time` | Only while `insights` is configured: the hours today that the room called for heat (section 5.8, I1), device class duration, unit h, state class `total` with `last_reset` at the start of the day, so that Home Assistant keeps its long-term statistics; unknown while nothing of today is known. Attributes `unknown_hours` (today's hours not known), `basis` (`thermostat` while a thermostat of the room reports what it does, else `temperature`) and `days` (the last 14 completed days, oldest first, each `date`, `hours`, none when nothing of the day is known, and `unknown_hours`). |
| `sensor.cave_<room>_window_open_time` | Only while `insights` is configured, and only for a room with `windows` or `window_detection`: the hours today that its windows were open (section 5.8, I2), as the one above. Attributes `unknown_hours`, `sources` (the entities it reads) and `days`. |
| `sensor.cave_<room>_preheat` | Only while `preheat` is configured, and only for a room that takes part (section 5.9, P10): `learning`, `doubtful`, `waiting`, `planned`, `preheating` or `off` (P9), an enum. Attributes `basis` (`room_sensor` or `thermostats`), `samples` (how many the model uses), `minutes_per_kelvin` (or none), `reach_level` (P4), `no_heat` (the no-heat times that apply to the room, each `"HH:MM-HH:MM"`), `earliest_start` (the learned earliest useful start before the next comfort start, or none), `next_comfort` (the comfort start, or none), `start` (when pre-heat starts or started for it, rounded to 5 minutes, or none), `lead` (minutes, or none), `because` (for `doubtful` one of `scatter`, `not_reached`, `late` and `low_level`; for `waiting` with a comfort start within `max_lead` one of `warm`, `away`, `summer`, `room_off`, `hand`, `heat_hours`, `no_heat`, `no_temperature`, `basis` and `no_room_sensor`; otherwise none) and `warmups` (the last 14 warm-ups, oldest first, each `start`, `comfort_start`, `reached` or none, `minutes`, `late` in minutes, negative when early, `outdoor` or none, `basis`, and `result`: `sample`, `outlier`, `not_reached` or the cause of P5 it was discarded for). `lead`, `minutes_per_kelvin` and `warmups` are not recorded by the recorder. It writes a state only when what it shows changes, `lead` aside, and a `start` that alone moves at most once every 5 minutes (P9). |
| `sensor.cave_<room>_mould_risk` | Only while `mould` is configured, and only for a room that takes part (section 5.12, M1): `low`, `elevated` or `high` (M5), an enum; unavailable while the room's temperature or humidity has no fresh reading (M2, M6). Attributes `dew_point` and `surface_temperature` (°C, to 0.1), `surface_humidity` (%, to 0.1: the estimated relative humidity on the coldest spot of the outer walls), `temperature` and `humidity` (the readings used), `outdoor` (°C) and `outdoor_assumed` (true while it is the assumption of M3), `high_since` (since when the level is `high`, or none) and `protection` (whether the room needs protection, M9). Also for a room of `watched_rooms` that takes part (M1), on that room's own device, whose model is "Room without a thermostat"; its `protection` is always false. |
| `sensor.cave_<room>_link_losses` | The room's thermostats' link losses of the last 7 days (work package 49), a number, state class `measurement`, diagnostic; it needs no configuration. A loss: a thermostat goes from available to `unavailable` while Home Assistant runs and its integration is loaded, for at least 45 seconds (more than one FRITZ!SmartHome poll of 30 seconds, so that a single missed answer never counts), until it is available again; it counts from then on, also while it lasts; a restart is none, and one that lasts across a restart counts once. A loss is the hub's, not the thermostat's, when at least two thermostats of its config entry dropped together, each within one minute of the drop before (a thermostat's second drop among them does not lengthen them), and every other one was down already at the first of these drops (unavailable, or without a state), decided one minute after the last of them; or when it begins while its config entry is being unloaded, as FRITZ!SmartHome's is when the box stops answering. Attributes `losses_30_days`, `hub_losses` (7 days), `minutes_7_days` (the own losses of the 7 days that have ended), `last_start` and `last_minutes` (none while it lasts), the sums of the room's thermostats and their latest loss; with several thermostats `thermostats`: each one's figures, with `losses_7_days`. Kept 30 days in `.storage/cave_heating.link_losses`. |
| `sensor.cave_<room>_radiator` | Only while `radiator_check` is configured, and only for a room the pre-heat records (section 5.16): `learning`, `ok`, `slow` or `unclear`, an enum. Attributes `factor` (how many times as long as usual), `judged`, `compared_with`, `since` and `hint` (`covered` or `cold`, or none). |
| `button.cave_<room>_radiator_reset` | With the sensor: "this is the new normal", the room's comparison begins anew (section 5.16, Q13). |

Once for the home:

| Entity | Purpose |
|---|---|
| `select.cave_home_mode` | `auto` (normal), `away` (forced setback, for holidays; holiday mode of section 5.11 adds a warm-up before the return), `off` (summer). `away` is refused while guest mode is on (section 5.19, G5). |
| `number.cave_away_temperature` | Setback temperature of every room that follows away (`follows_away`, section 5.1), within what every room's thermostats accept (below). |
| `binary_sensor.cave_home_occupied` | Presence after the away delay has been applied. Attribute `presence`: the entities listed under `presence` in `heating.yaml`, empty without any, so that the notification package keeps reporting the phones the heating relies on (section 6); not recorded. While guest mode is on it is `on` (section 5.19, G2), and `presence` does not name the helper. |
| `select.cave_home_mode`, attribute `set_by` | Who set the home mode: `hand` or `summer` (section 5.7, S5). |
| `sensor.cave_outdoor_temperature` | Only while `outdoor_temperature` is configured: the outdoor temperature as the system sees it, in °C, with the device class `temperature`; unavailable while the source is missing, unavailable, not a number or stale (section 5.7). Attributes `source` (the entity it reads) and `daily_means` (the last seven completed days, each `date`, `mean` or none, and `hours` with a value). |
| `sensor.cave_season` | Only while `summer` is configured: `heating`, `summer` or `unknown` (section 5.7, S4). Attributes `since`, `streak` (the days counted towards the next change), `held` (a hand change of the home mode holds, S6) and `weather` (`ok`, or `missing` after a day without a valid mean). |
| `switch.cave_preheat` | Only while `preheat` is configured: on, pre-heat may start early; off, it learns and shows, and starts nothing early (section 5.9, P10). Kept across restarts, off the first time it appears. |
| `switch.cave_window_reminder` | Only while `window_reminder` is configured (section 5.10): on, the reminder notifies; off, it sends no reminder, no leaving message and no notification of the guess from the room sensor (W5, W16). Kept across restarts, on the first time it appears. Attribute `rooms`: the ids of the rooms of `heating.yaml` the reminder covers from contacts or the thermostats' detection (W1), which the notification package's "Window left open" leaves out while the switch is `on` or `off` (W10); a room the guess covers is not among them (W16). |
| `switch.cave_holiday` | Only while `holiday` is configured (section 5.11, as the seven below): on, the holiday set by the two dates below acts (H1). Off the first time it appears; it turns itself off when its holiday is over (H5). Switching it on is refused without both dates, with the end not after the start, or with an end already past (H9). |
| `datetime.cave_holiday_start`, `datetime.cave_holiday_end` | The dashboard's holiday, in local time; unknown until set. While `switch.cave_holiday` is on, a date that puts the end before the start is refused (H9). |
| `number.cave_holiday_temperature` | Every room's target during a holiday (H2), within what every room's thermostats accept (below), 8 °C at first. |
| `switch.cave_holiday_warmup` | On: a holiday ends with the warm-up for the return (H3). On the first time it appears. |
| `number.cave_holiday_warmup_lead` | How long before a holiday's end its warm-up begins at the latest (H3), 0 to 48 hours in half hours, 7 at first; device class duration, unit h. |
| `button.cave_end_holiday` | Ends every holiday in effect now, from the dashboard or the calendar (H5); refused while none is. |
| `sensor.cave_holiday` | `off`, `planned`, `holiday` or `warmup`, an enum: the holiday in effect, or else the next one planned (H6). Attributes `source` (`dashboard` or `calendar`), `start`, `end`, `warmup_from` and `warmup_until` (none without the warm-up). |
| `switch.cave_airing_reminder` | Only while `airing_reminder` is configured (section 5.14): on, the reminder judges each morning and notifies; off, it sends nothing and counts no day (A6). Kept across restarts, on the first time it appears: it only governs messages. Attributes `rooms`, the ids of the rooms that take part (A4), and `last`, what the reminder judged last (the date, the result, the rooms named, the outdoor dew point and the highest dew point of the rooms named; none before the first judgement), so that a quiet morning can be explained (A6). |
| `switch.cave_summer_hints` | Only while `summer_hints` is configured (section 5.15): on, the two hints and the messages about a damp room are sent; off, nothing is. It governs messages only. Kept across restarts, on the first time it appears. Attribute `last`: what each hint found, by `evening` and `morning` (`date`, `result`, `rooms`) and by `damp` and room (`date`, `result`). |
| `binary_sensor.cave_<room>_airing_damp` | Only for a room with `damp_in_summer: true` (section 5.15, E8): on while airing would bring damp in, unavailable while a reading is missing. Unique ID `<room>_airing_damp`. |
| `switch.cave_dry_air` | Only while `dry_air` is configured (section 5.17): on, the "Dry air" message is sent; off, nothing is and one that stands is removed. It governs messages only. Kept across restarts, on the first time it appears. Attributes `rooms`, the ids of the rooms that take part (DA1), `dry`, the ids of those that are dry now (DA3), and `last`, the `date` and `rooms` of the last message sent (none before the first). |
| `switch.cave_leaving_note` | Only while `leaving_note` is configured (section 5.18): on, the note of what is open or on is sent when the home is left; off, a departure is judged and nothing is sent. It governs messages only. Kept across restarts, on the first time it appears. Attribute `last`, not recorded: what became of the last departure, `sent`, `nothing`, `came_back`, `switched_off` or `failed` (none before the first). |
| `switch.cave_day_off_today`, `switch.cave_day_off_tomorrow` | Only while `days_off` is configured (section 5.20): on, the day was chosen as a day off, and the rooms follow the Sunday of their schedule helper on it. The date is kept, across restarts too, so each goes off by itself (DO5). Attributes, not recorded: `public_holiday`, whether the calendar names the day (none while it was never read), and `follows_sunday`, whether the rooms follow their Sunday on it for either reason (DO2). |
| `switch.cave_on_our_way` | Only with `presence` and at least one room that follows away (section 5.21): on, somebody is coming home, and every room that follows away is warmed to its own comfort temperature. It turns itself off when somebody is home, and after six hours. Off takes it back. Switching it on is refused while the home mode is `off`, while guest mode is on, and while the home is not set back (Z2). Kept across restarts. Attribute `until`: when it ends if nobody comes, none while it is off. |
| `switch.cave_mould_protection` | Only while `mould` is configured (section 5.12): on, row 4a of section 5.3 raises a room that needs protection to the protection temperature (M9); off, the guard only shows and notifies. Kept across restarts, off the first time it appears. Attribute `rooms`: the ids of the rooms that take part (M1), which the notification package's "High humidity" leaves out while the switch is `on` or `off` (M11). |
| `number.cave_mould_protection_temperature` | Only while `mould` is configured: the protection temperature of row 4a, within what the thermostats of the rooms the guard covers accept (below), 16 °C the first time it appears, kept across restarts (section 5.12, M9). |
| `sensor.cave_watched_rooms` | Only while `watched_rooms` lists a room (section 5.1): how many it lists. Attribute `rooms`: each one's `id`, `name`, `temperature_sensor` and `humidity_sensor` (none without one), in the order of the file, so that the notification package's "High humidity" (section 6) reads their humidity sensors itself; not recorded. |
| `sensor.cave_open_windows` | In every home with a room, of `rooms`, `other_rooms` (section 5.10) or `watched_rooms`, that has a window source: a contact wherever one is configured, also in a room with `window_reminder: false`; `window_detection` only with `detection: true`, and not for a room with `window_reminder: false`; the guess from the room sensor only with `guess: true`. It does not depend on `window_reminder` being configured (work package 76, rule B14). State: the number of rooms with an open window. Attribute `rooms`: each of them with `id`, `name` and `source` (`contact`, `guess` or `detection`). One source decides for a room, as W1 and W13 make them exclusive: the first of its contacts, its guess and its detection that has a value at that moment. A closed contact outweighs a detection that says open; a silent contact falls through to the next source. Attribute `watched`: `id` and `name` of each room whose source has a value at that moment (a room whose only contact is silent is not in it). It follows the opening, not the message: neither W5 nor the reminder's switch changes it, and a guess that W16a holds back is counted at once. A contact counts while its state is `on`. A guessed opening counts until the guess closes or drops it (W14, W15, W17), also while its sensor is silent and has no value (through a break of W17 too; a stale sensor drops it). Neither attribute is recorded. |

Unique IDs of the home's entities are `home_<key>`; the holiday's dates, numbers and switches are kept across restarts.
A reload that drops `outdoor_temperature`, `summer`, `window_reminder`, `airing_reminder`, `dry_air` or `leaving_note` removes the entity with it, one that drops `days_off` its two switches, one that drops `holiday` the eight entities of section 5.11, one that drops `summer_hints` its switch, one that takes `damp_in_summer` from a room, or drops that room, its `binary_sensor.cave_<room>_airing_damp`, one that drops `radiator_check` every room's radiator sensor and its button, one that drops `insights`, or a room's last window source, removes the room's insights entities with it, one that drops `preheat` removes `switch.cave_preheat` and every room's pre-heat sensor, as one that leaves a room out of the pre-heat removes its sensor, and one that drops `mould` removes `switch.cave_mould_protection`, `number.cave_mould_protection_temperature` and every room's mould risk sensor, as one that leaves a room out of the guard removes its sensor; one that drops `presence`, or the last room that follows away, removes `switch.cave_on_our_way`; one that drops `watched_rooms` removes `sensor.cave_watched_rooms`, and one that drops a watched room its device with its mould risk sensor.

**The radiator thermostats in Home Assistant's own dashboards** (work package 46).
A room stands in for its thermostats, so `cave_heating` hides each thermostat named under `trvs` in Home Assistant's entity registry, with `hidden_by` `integration`, as Home Assistant's own helpers hide the entity they wrap.
The dashboards Home Assistant generates, the Climate page and the area views among them, then show each room once, as `climate.cave_<room>` in its area, and not also its thermostat under "Other devices" with a target of its own (a FRITZ! thermostat cannot go below 8 °C), where a change would be taken for a turned dial (section 5.5).
A hidden thermostat keeps working: the controller's commands reach it, `cave device-check` and `cave_heating.hold` take it, and a card that names it shows it.
Only a thermostat that is not hidden is hidden; one hidden by the user, or by its own integration, is left as it is.
What the integration decided is kept per registry entry in `.storage/cave_heating.hidden`, and a thermostat once decided is not hidden again, so one the user shows again stays shown, also after it left the file and was named again.
A thermostat that a valid file no longer names is shown again if the integration hid it and it is still hidden by an integration, and that record is dropped, so that naming it again hides it again; the record of a user's choice is kept.
A record whose registry entry is deleted for now is kept too, since Home Assistant brings a re-paired device's entity back with the same registry entry and its `hidden_by`.
Every thermostat the integration hid is shown again when the config entry is removed.
An invalid file changes nothing, and a file of records that cannot be read is logged and taken as none: it never keeps the integration from starting.
A thermostat the entity registry does not know (one without a unique ID) is left alone; one that appears in the registry, or is renamed to an entity ID the file names, is hidden then, as a thermostat named before it was paired.
The thermostats' devices get no area, which would show them in the room's area beside the room, and their other entities (battery, window detection) are not touched.
There is no key to switch this off: showing a thermostat again in its settings (**Visible**) is that switch, per thermostat.

**What the thermostats accept** (work package 48).
Every temperature set in `cave_heating` is one the thermostats it reaches accept, taken from what they report and not fixed per brand.
A thermostat accepts its `min_temp` to `max_temp` in its `target_temp_step`; one that reports no step, as a FRITZ! thermostat, accepts half degrees, or its precision where that is coarser (section 5.5).
A range's ends are taken to the multiples of its step within it (4.5 to 30 °C in whole degrees is 5 to 30), so that a value brought into it stays as it is.
A room accepts what all its thermostats accept: the intersection of their ranges, in the coarsest of their steps.
A FRITZ!Smart Thermo 302 room is 8 to 28 °C in 0.5 K steps.
The room's target, comfort and eco, a boost's temperature and an override's use the room's range; the away temperature and the holiday's two temperatures use the intersection over every room; the mould protection temperature the intersection over the rooms the guard covers (M1).
Where ranges have no temperature in common, the widest single one is used instead, a warning names them once in the log, and the room's diagnostics show `limits_conflict`; each thermostat is then sent the nearest it accepts, as before, and the integration starts as usual.
Until a thermostat has reported (at a start, or while it is unavailable), the range it last reported counts, kept in the state file.
A thermostat never seen is left out: a room offers what its other thermostats accept, the home what the rooms with a thermostat seen accept, and only where none was ever seen 5 to 30 °C in 0.5 K steps.
A thermostat the file names anew is read when the file is applied, before anything is brought into its range.
A range reported later changes the entities' `min_temp`, `max_temp` and `target_temp_step` (the numbers' `min`, `max` and `step`) at once, without a restart.

- **Input.** The entities offer only what is accepted.
  A value outside the range is refused: by Home Assistant's own `climate.set_temperature` and `number.set_value`, which check an entity's range, and by `cave_heating.boost` with a message that names the accepted range (`temperature_out_of_range`).
  A value within it is rounded to the step, half up.
- **What was stored or configured.** A temperature outside its range, kept from before or the first-start value of `heating.yaml`, is kept as it is until every thermostat it reaches has reported its range (now or before; 5 to 30 °C never changes it), and then becomes the nearest accepted one, which is what the thermostat already did with it (section 5.5): an away temperature of 6 °C in a home of FRITZ! thermostats becomes 8 °C, which they were sent before as well.
  The corrected value is stored, and the log says once at info level what was changed.
  A boost temperature of `heating.yaml` outside a room's range is shown as the nearest the room accepts.
  The file's own check (`./cave apply`) keeps 5 to 30 °C in steps of 0.5 (section 5.1), because it runs before any thermostat is known.
  While a stored setting of the home waits, the diagnostics name, under `limits`, the thermostats never seen that the away and holiday temperatures (`home_fit_waits_for`) and the mould protection temperature (`mould_fit_waits_for`) wait for, and the log says once at info level when a fit starts waiting and when it no longer waits.
  A temperature in the state file that is not a number from -50 to 100 °C (1e30, NaN, an infinity, a string) is damage that only a file edited by hand holds: it is not kept, the setting takes its default (for a boost the room's `boost_temperature`; an override is dropped), a warning names the setting once, and the integration starts as usual (issue #133).
- **Not added:** no setting switches a thermostat off; a room is switched off with its mode.

Services: `cave_heating.boost` (optional duration and temperature, within what the room's thermostats accept) and `cave_heating.resume_schedule`, both called on room thermostats `climate.cave_<room>`, chosen by entity, device or area; a target that is not a room thermostat is refused with a message, not ignored.
`cave_heating.reload`, which reads the applied copy again; `cave_heating.month`, which changes nothing, is open to every user and answers the month in numbers (section 5.8); and `cave_heating.hold` and `cave_heating.release`, which take the thermostat's `entity_id`, and for `hold` an optional duration, described in section 5.5. Entity names ship in English and German.

Phone buttons: while `window_reminder` is configured, `cave_heating` handles the event `mobile_app_notification_action` with the action identifiers `CAVE_HEATING_WINDOW_SNOOZE:<room id>|<opening>` ("Remind me in 15 min") and `CAVE_HEATING_WINDOW_STOP:<room id>|<opening>` ("Stop reminding"), where `<opening>` is the start of the room's opening in whole seconds since the Unix epoch; it ignores every other action (section 5.10, W12).

### 5.3 What a room does

The first matching row wins.

| # | Condition | Radiators | Reason |
|---|---|---|---|
| 1 | Home mode is `off` | Off | `summer` |
| 2 | The room is switched `off` | Off | `room_off` |
| 3 | The window pause is in effect | Off | `window` |
| 4 | A boost or an override is active; if both were set, the later one | Boost temperature, or the chosen temperature | `boost` or `override` |
| 4a | The mould protection holds for the room (section 5.12, M9: `switch.cave_mould_protection` on, and the room's risk `high` for `high_for` and not yet `low` again), and rows 4b to 8 would give a lower target than `number.cave_mould_protection_temperature` | The protection temperature, with the preset rows 4b to 8 give | `mould` |
| 4b | A holiday is in effect (section 5.11, only while `holiday` is configured); never for a room with `follows_away: false` (section 5.1) | Holiday temperature, preset `away` | `holiday` |
| 4c | A holiday's warm-up for the return is in effect (section 5.11), or somebody is on the way (section 5.21); never for a room with `follows_away: false` | Comfort temperature, preset `comfort`, whatever the schedule says | `warmup` |
| 5 | Away: home mode is `away`, or presence reports nobody home for longer than the away delay, but not by presence in the hours of `heat_while_away` (below); never for a room with `follows_away: false` (section 5.1), which goes on to rows 6 to 8. Also a room with `guest_mode: false` once the residents have been gone for the away delay, whatever guest mode says (G12 of section 5.19) | Away temperature | `away` |
| 6 | Pre-heat runs for the room (section 5.9, only while `preheat` is configured) | Comfort temperature | `preheat` |
| 7 | The schedule is on, or the room has no schedule | Comfort temperature | `comfort` |
| 8 | The schedule is off | Eco temperature | `eco` |

The room's target and preset always show the outcome of rows 4 to 8, also while the radiators are off, so the room returns to it when the pause ends.
Rows 4a to 4c lie between rows 4 and 5, so "rows 4 to 8" includes them.
Guest mode (section 5.19) changes only rows 4b, 4c and 5: it counts as presence for row 5 and holds the holiday back from rows 4b and 4c.
On a public holiday or a day off (section 5.20), "the schedule" in rows 7 and 8, and in the end of an override below, is the Sunday of the room's schedule helper.
While somebody is on the way (section 5.21) row 4c also stands above row 4b.

**Mould protection (row 4a)** raises a room whose walls are damp enough for mould (section 5.12) to a protection temperature, 16 °C unless set otherwise, and only while the owner has switched it on.
Its place in the table:

- **Below rows 1 to 3.** The home mode `off`, a room switched `off` and the window pause turn the radiators off whatever the risk; the target still shows the protection temperature, so the room returns to it.
  An open window is itself the remedy the notification asks for, and heating into it wastes the heat.
  A room switched `off`, and the home mode `off` set by hand, are the owner's deliberate choice; the summer mode's `off` comes in warm weeks, when the walls are warm and the risk low, and ends by its own rules when it turns cold (section 5.7).
- **Below row 4.** A boost is warmer than any protection temperature that makes sense; an override is a hand choice, bounded by `override_max` and the next schedule change, and whoever sets a room lower by hand gets it, after the notification has said what helps.
- **Above rows 4b and 4c** (the holiday and its warm-up, section 5.11).
  A flat left for days at the holiday's 8 °C, with nobody airing, is where damp walls stay damp, so the holiday temperature is raised for a room that needs protection, with the preset `away` kept; the holiday's own rules (H2) are unchanged otherwise.
  The warm-up for the return is at the room's comfort temperature: above the protection temperature it stays as it is, and a comfort temperature set lower is raised, as at comfort.
- **Above row 5.** Nobody home means nobody airs, so the walls need the warmth most then; the away temperature is raised when it is lower than the protection temperature.
- **Above rows 6 to 8.** Row 4a raises only a target below the protection temperature, so a pre-heat or a comfort period above it is unchanged, and eco, or a comfort temperature set lower, is raised.
  The pre-heat learns nothing from a warm-up begun at `mould`, since a warm-up of P4 begins only from `eco` or `away`, and a change to `mould` during one discards it as any change of reason does (P5).
- **The window-open reminder** (section 5.10) reads the windows, the home mode and whether a room is switched `off`, none of which row 4a changes.

**Window pause.** It starts when any contact has been open for the room's open delay and ends when all have been closed for the close delay.

**Boost** starts with the preset `boost` or the service and ends after its duration. Its clock keeps running during a window pause.

**Override** starts when a temperature is set by hand in the UI, when one of the presets `comfort`, `eco` or `away` is chosen by hand, or when a thermostat's dial is turned.
The latest hand action replaces an earlier boost or override.
An override ends at the earliest of:

- `override_max` after it was set;
- the next change of the room's schedule; for an override set while the home was away, the first schedule change after someone is home again, so the flat can be pre-heated from the phone;
- home mode being switched to `away` (not in a room with `follows_away: false`, below) or `off` by hand;
- the room being switched `off`;
- resuming the schedule: the button, the service, or the preset `none`.

A boost ends on the last three as well.
Switching the home mode to `away` (not in a room with `follows_away: false`, below) or `off` by hand, or the room `off`, also discards dial changes that are still being collected (section 5.5).

Becoming away through presence does **not** cancel a boost or override, because phones drop off the Wi-Fi when they sleep. The cost is bounded by the rules above.

**The evening of an empty home** (`heat_while_away`, section 5.1; decided by the owner on 31 December 2026).
A building's boiler that rests at night leaves no time to warm rooms that cooled all afternoon when somebody comes home late: in the owner's home the radiators get no heat from about 22:00 to 05:30, and a room gains only some tenths of a kelvin an hour.
In the hours given, `"17:00-22:00"` for instance, row 5 therefore does not apply to a room that is away by presence, a room of G12 included: it follows its schedule (rows 6 to 8), with the reasons they give, and is warm before the boiler rests.
After them it is away again.
It holds only for an absence that began less than 24 hours before the hours begin, so a journey for which no holiday was set is not heated evening after evening.
The home mode `away` and a holiday come first: whoever sets one says that nobody comes.
An absence that begins within the hours is measured at the next day's start of them, so leaving at 18:00 for a journey heats two evenings, and a presence entity that is unavailable for longer than its grace counts as home (section 5.4), so the absence begins anew when it returns.
The home is still empty for the lamps, the messages, the camera and on our way, and an override set meanwhile waits for somebody at home as before.
Whatever goes by a room's reason or target sees comfort or eco as with somebody home: the pre-heat, its warm-ups, the sensor correction, the radiator check and the costs; only the pre-heat's shortfall does not count these hours (P4).

**A room that does not follow away** (`follows_away: false`, section 5.1) is never away and never on holiday: rows 4b, 4c and 5 never apply to it, so while the home is away, during a holiday and during its warm-up it is at comfort or eco by its schedule, with the reasons `comfort` and `eco` as at any time.
It is pre-heated as with someone home (section 5.9, P3), and an override set in it while the home is away ends at its next schedule change, as one set while someone is home.
Switching the home mode to `away` by hand does not reach it either: it ends no boost or override set in it and discards no dial change still being collected there, so that a guest's own temperature is kept; `off` by hand ends them, as above.
The away temperature is still within what such a room's thermostats accept (section 5.2), since the preset `away` chosen by hand sets it there.

**A room the guest does not use** (`guest_mode: false`, rule G12 of section 5.19) is also away once the residents, the entities of `presence` alone, have been gone for the away delay: row 5 applies to it, and with it everything this section says of a home that is away, so an override set in it then waits, and the pre-heat does not run.
Rows 1 to 4a come first as ever.

**Hand actions while the radiators are off.** While home mode is `off` or the room is switched `off`, setting a temperature or preset is refused with a message saying why.
During a window pause it is accepted and takes effect when the pause ends.

**What each feature touches.** One row for each feature of the heating, in the order in which the controller asks them, and one column for each thing in which they meet most often.
What else two features share (the home mode, the outdoor temperature, a weather warning, the cooling) stands in the cell it changes.
Whoever adds a feature reads this table and then only the sections of the rows it meets, and adds its own row.
Whoever changes a rule that a cell names changes the cell in the same pull request.
"–" means that the two do not meet.
The rules stand in the sections named; where a cell and a rule differ, the rule counts.

| Feature | The room's target | Window pause (row 3) | Sensor correction (5.13) | Pre-heat and what it learns (5.9) | Messages | Costs (15) | Holiday (5.11) | Guest mode (5.19) |
|---|---|---|---|---|---|---|---|---|
| **Outdoor temperature** (5.7) | None of its own; the summer mode judges by its days (S1) | – | – | Its mean stands with each warm-up (P4), and the radiator check compares by it (Q3) | None of its own; read by the window reminder, the guess and the note (W5, W16, J6), airing (A2), the summer hints (E2, E5, E8), dry air (DA4) and the mould guard (M3) | Its sensor is read (15.4) | – | – |
| **Summer mode** (5.7) | Row 1, by setting the home mode `off` (S5); that ends a boost, an override and on our way (Z7) | Row 1 comes first; both turn the radiators off | Kept, and not moved while the radiators are off | None starts and one that runs ends (P3); a warm-up is discarded (P5) | At once (S9). The home mode `off` silences the window reminder and the guess (W5, W16), a guess in the note (J6), dry air (DA4) and the summary of a week spent in it (I6), and frees the evening hint from the reminder's rule (E6) | `summer` is not wanted on | Row 1 wins, and the holiday's dates go on | Row 1 comes first (G1) |
| **Guest mode** (5.19) | Holds back rows 4b, 4c and 5, but not row 5 of a room with `guest_mode: false` whose residents are gone (G12). Refuses the home mode `away`, and a helper that turns on in a home that is `away` sets `auto` (G5), which counts as set by hand (S6). Ends on our way (Z7) | Row 3 wins, and does not read it (G1, G11) | No setback, but in a room of G12 whose residents are gone | Runs as with somebody home, but not in a room of G12 whose residents are gone (P3) | Two of its own (G9, G10). Counts as somebody home for airing, the summer hints, dry air and the note (G2, G8); the leaving message (W6), the holiday's messages (G6) and the question about a new phone (G15) do not come | – | Waits; for its end and its messages only the residents count as somebody home (G6) | – |
| **Presence** (5.4) | Row 5, never for a room with `follows_away: false`, and not in the hours of `heat_while_away` (5.3); an arrival ends on our way (Z5) | Row 3 wins | Row 5 is a setback: the value from before is remembered | None starts and one that runs ends in row 5; it may start when somebody comes home, and in the hours of `heat_while_away` (P3). A warm-up begun by coming home inside a no-heat time is discarded (P5) | Airing (A1), the summer hints (E13) and dry air (DA6) need somebody home; the leaving message (W6), the note (J1) and the guest mode's (G9) follow a departure; the window reminder comes either way (W6) | `away` is wanted on | Somebody home in the warm-up ends it (H5), before that not (H2); one from the calendar that begins with somebody home is told (H7) | Counts as presence (G2); the residents are counted apart (G3) |
| **On our way** (5.21) | Row 4c, above row 4b while it runs, never for a room with `follows_away: false`. Refused while the home mode is `off`, and ended by `away` or `off` (Z2, Z7); an arrival turns `away` into `auto` (Z5), which counts as set by hand (S6) | Row 3 wins (Z3) | The value from before the setback is taken up again; the full target may be sent | None starts and one that runs ends; nothing is learnt | None (Z9); all others go on as in an empty home (Z4) | `warmup` is wanted on | Warms the rooms in one without changing it; an arrival ends the one in effect at the press (Z5), and without one its dates stay (Z6) | Refused while it is on, and ended by it (Z2, Z7) |
| **Days off** (5.20) | Which day's schedule rows 7 and 8 follow, and when an override ends (DO4) | – | – | Its next comfort start is the Sunday's (DO4) | None; the others do not follow it | – | None: a holiday does not read the schedule | None: guest mode does not read the schedule |
| **Weak radiator check** (5.16), needs the insights | – | An open window before or in a warm-up leaves it out (Q2), a guessed one too | Warm-ups with the full target are compared apart (Q3) | Reads its warm-ups, also while its switch is off; needs their outdoor mean (Q3); its list is in the book's store | Can wait for the daily summary, but not "no heat at all" (Q7); while a room is `slow` and told of, the pre-heat's "doubtful" is not sent for it (Q9) | – | – | – |
| **Pre-heat** (5.9) | Row 6, only with its switch on (P10); on a day off before the Sunday's start (DO4) | Row 3 wins, and it goes on afterwards (P3); an open window discards the warm-up (P5), a guessed one does not (W19) | Holds it; the full target may be sent, and the warm-up is marked (P7) | Notes the outdoor mean of each warm-up (P4) | Can wait for the daily summary; "doubtful" gives way to the radiator check's message (Q9) | `preheat` is wanted on | None starts and one that runs ends, in one and in its warm-up; it tells how early the warm-up has to begin, also with its switch off (H3) | Runs as with somebody home, but not in a room of G12 whose residents are gone (P3) |
| **Insights** (5.8), needed by the book and the radiator check | None; they count while rows 4 to 8 want the radiators on (I1) | None; the windows' own states are counted (I2), a guess is not (W19) | The room's own target counts | Its hours count as calling for heat (I1) | The weekly summary can wait for the daily one; none for a week spent entirely in `off` (I6) | – | Its hours count as any | – |
| **Note at leaving** (5.18) | None (J16); the home mode `away` is a departure too (J3) | None; names what the contacts, the guess and the detection say (J6) | – | – | At once, not on the TV (J11). Takes the place of the leaving message, puts off the next window reminder and drops a detection's notice (J9); a guess or a detection is named only while W5 lets reminders through (J6) | – | Its beginning and its end are no departure (J5) | Counts as somebody home, and its end as a departure (G8) |
| **Window reminder** (5.10) | None (W11); silent for a room switched `off` (W5) | None; reads the same contacts | – | – | At once, also on the TV, only while it is cold outside (W5). The guess (W16) and the note's guesses (J6) come only while that rule lets a reminder through, the evening hint only while it does not (E6). Its leaving message gives way to the note (W6); "Window left open" leaves out its rooms (W10) | – | Goes on in one | The leaving message does not come while it is on (W6); the reminders go on |
| **Window guess** (5.10) | None (W19) | Starts none (W19); the book counts it (Y2) | – | Does not count as open (W19), but for the radiator check (Q2) | At once, also on the TV, only while the window reminder's rule W5 lets it through (W16). The note names it as "Maybe open" (J6), the leaving message does not (W18); the summer hints read it (E4, E10) | – | Goes on in one | – |
| **Holiday** (5.11) | Rows 4b and 4c, never for a room with `follows_away: false`; 4b also replaces `away` (H2). On our way stands above it (Z1) | Row 3 wins | Row 4b is a setback; with the warm-up the value from before is taken up again, and the full target may be sent | None starts and one that runs ends; nothing is learnt. Its models say how early the warm-up begins (H3) | When the warm-up begins, and when one from the calendar begins while somebody is home (H7). Airing, the summer hints and dry air send nothing in one; the window reminder and the mould guard go on | `holiday` and `warmup` are wanted on | – | Waits, and tells nothing (G6) |
| **Mould guard** (5.12) | Row 4a, only with its switch on (M9); it raises and never lowers | Row 3 wins | Counts as the row it raises | A warm-up does not begin from `mould`, and one that changes to it is discarded (P5) | Judged with the outdoor temperature (M3); at once, held by a weather warning (M13). "High humidity" leaves out its rooms (M11), airing a room it has told of (A4), dry air one whose level is not `low` or which it has told of (DA5); the summer hints change its advice (E16); the book keeps how long the risk was high (Y1) | `mould` is wanted on | Raises the holiday temperature, and a warm-up below its own; its messages go on | Does not read it (G11) |
| **New phone question** (5.19) | – | – | – | – | One question a day, not at night (G15) | – | – | Asks nothing while it is on, and a question that stands is removed (G15) |
| **Summer hints** (5.15) | – | None; reads which windows are open, the guessed ones too (E3, E4, E10) | – | – | At once, not on the TV (E15). The evening and the morning hint need a warm day before (E2), a damp room's message does not (E10). The evening hint is held by a weather warning, while W5 would let a reminder through (E6), and by a cooling unit unless it asks to switch that off (E17). The morning hint replaces "Airing", or waits an hour after it (E7). Changes the advice of "Mould risk" (E16) | – | Sends nothing (E13) | Counts as somebody home (E13) |
| **Airing reminder** (5.14) | – | – | – | – | Only for rooms the mould guard covers (A4), and while the air outside is drier (A2, A4); at once, held by a weather warning (A10). Leaves out a room the mould guard has told of (A4); gives way to the morning hint, which waits an hour after it (E7); dry air leaves out a room it named today (DA5) | – | Sends nothing (A1) | Counts as somebody home (A1) |
| **Dry air** (5.17) | – | – | – | – | Only for rooms the mould guard covers, but not one marked `damp_in_summer` (DA1); can wait for the daily summary, not on the TV (DA7). Not with the home mode `off`, nor after a day that was not cold or reached the summer hints' `day_from` (DA4); gives way to mould and airing (DA5), and needs no hold for a weather warning (DA7) | – | Sends nothing (DA6) | Counts as somebody home (DA6) |
| **Book of days** (5.8), needs the insights | – | None; counts the openings, the guessed ones too (Y1, Y2) | – | Keeps the radiator check's list of warm-ups | None (Y7); it keeps how long the mould risk was high and whether that called for a message (Y1) | – | – | – |
| **Sensor correction** (5.13) | None: it changes only what is sent to the thermostats; row 4a counts as the row it raises | Kept, and not moved | – | Held while one runs; a warm-up with the full target is marked (P7), which the radiator check compares apart (Q3); what is learnt includes the correction | None | The room's own target counts | Set back in one, and taken up again with its warm-up | Not set back, but in a room of G12 whose residents are gone |

The window pause (row 3), a room switched `off` (row 2), and a boost or an override (row 4) belong to the room itself and to no feature; their rules stand above.

### 5.4 Inputs that are missing, unknown or unavailable

The rule is to fail warm.

| Input | Treated as |
|---|---|
| Window contact | Closed. If it was open when it went silent, or when its entity was removed, the pause continues for `window_unavailable_grace` (30 minutes) and then ends, and the room's problem sensor turns on. Zigbee2MQTT declares a battery device unavailable only after 25 hours without a message, so a contact whose battery dies while the window is open can keep the room off for about a day. The "window left open" notification of section 6 comes long before that. |
| Presence | Home. An entity that becomes unavailable keeps its last reading for `presence_unavailable_grace` (30 minutes) and counts as home after that; without a last reading it counts as home at once. The same when the presence cannot be worked out at all, because `cave_heating` itself fails at it (work package 113): somebody is home, at once, also for the rooms that follow the residents alone (section 5.19, G12). |
| The helper of guest mode (section 5.19) | Its last reading, for as long as it is gone, also across a restart (G4): it is a person's choice and does not grow old. Without one it counts as off. A helper that does not exist raises a repair notice. |
| Schedule | On, so the room is at comfort. |
| The calendar of the public holidays, and a schedule helper's week (section 5.20) | What was last read, also across a restart; without that, the day is an ordinary weekday. A calendar that does not exist raises a repair notice, and one that cannot be read for a day the notice below. |
| The holiday calendar (section 5.11) | What was last read, also across a restart (H1). The same two notices. |
| Room temperature sensor, also when it is stale | The room shows the average of its thermostats' own readings, and the temperature feed stops. |
| Humidity sensor | Not shown. For the mould guard (section 5.12) it is judged by age as the room sensor is, below; without a fresh reading the room's risk is not known (M2, M6). |
| A thermostat | Skipped and brought in line when it returns. If no thermostat of a room is available, the room entity is unavailable. |
| A configured entity that does not exist | As unavailable, with the problem sensor on and a repair notice naming it. |

The room sensor counts as stale when its device has not been heard from for `sensor_stale` (3 hours).
Home Assistant does not record a repeated identical value as a new report, so in a steady room the temperature, humidity and battery entities can all look silent although the sensor sends its values every hour.
What counts is therefore, where the device has it, the value of Zigbee2MQTT's `last_seen` sensor: the time Zigbee2MQTT last heard the device, which changes with every message.
It is taken at most as late as Home Assistant received it, and it is not moved by a restart, after which Home Assistant writes every entity again.
Without a value of `last_seen`, the newest report of any entity of the device counts.
Zigbee2MQTT enables the `last_seen` sensor of every device it discovers, through `device_options` in `compose.yaml`; `cave_heating` enables that of a room sensor which Home Assistant registered disabled before, which makes Home Assistant reload its MQTT integration once, about 30 seconds later.
During that reload every MQTT entity is briefly unavailable and then unknown until Zigbee2MQTT sends the states again, and the rules above apply to it as to any short outage.
A thermostat's own reading and FRITZ! devices are not judged by age: a thermostat is used while it is available.

**A calendar that cannot be read for a day.**
What was last read from the holiday calendar (H1) or from the calendar of the public holidays (DO1) goes on counting for as long as no new answer comes, so a holiday that was changed or deleted there since acts as it was.
After a day without a successful reading the repair notice `calendar_unread` says so: which calendar, since about when, what the heating does meanwhile and what to do.
It is one notice for both, its list in the setting's language (4.5), changes with what it names, and goes with the next successful reading, or when the file no longer names the calendar.
It names no event and no date of one, pushes no message and changes nothing the heating does.
It is no refusal of an applied copy and leaves the stack healthy (4.5).
The day counts from the first failed reading to the last.
The state file keeps the first once the readings have failed for an hour, so that a calendar that comes and goes does not write it each time.
So a restart after that does not begin the day anew, and one before loses at most that hour; the time the server was off counts too, and after a start nothing is told before a reading has failed again.
A calendar that does not exist, or that lists the days that are worked (DO1), has a notice of its own instead, and the readings of one that does not exist do not count.
Not noticed is an integration that answers with what it fetched before and does not say that it can fetch nothing new.

**A step of the server's clock** (issue #259).
Home Assistant's timers, those of its `schedule` helpers among them, wait for a moment of the wall clock, so after the clock was changed they switch at the wrong time until Home Assistant is restarted.
`cave_heating` notices this and says so.
Every minute it compares how far the wall clock moved since the check before with how far the event loop's monotonic clock moved; the first reading is taken as the integration is set up, and a reload keeps the last one.
More than five minutes between the two, in either direction, raises the repair notice `clock_step` and sends one notification through `script.cave_notify` (section 6), or a persistent notification while that script does not exist, with the id `cave_heating_clock_step`, in the setting's language (4.5): the server's clock was changed or the server slept; check that the clock is right, then restart Home Assistant.
It comes once until Home Assistant starts again, also across a reload.
The comparison is from check to check, so that many small corrections never add up to a step; two steps that cancel out within a minute, and a change made of parts of at most five minutes each, stay unseen; daylight saving time is no step; a server that slept counts, since its timers are late too.
Nothing is stored or restarted, and the notice is gone after the restart.

A clock that was set back lengthens nothing that `cave_heating` itself waits for (work package 113).
The check that notices the step moves every moment it keeps in memory back by it, so that each is as far off, or as long ago, as before: a thermostat's confirmation, its next try after a refusal, its hold and the commands of the last hour; the end of an override and of a boost; the window pause, the away delay, a silent phone and a silent sensor; and what the features wait for.
Then the rooms are evaluated and the timer is set anew.
Without that, a clock that was three days ahead would leave a refused thermostat untried, and a boost running, for three days.
Not moved is what a person chose on the calendar (a holiday, a schedule, the first and last day of the summer mode), and what the insights and the days of the outdoor temperature had already counted: they stand still until the clock has passed it (section 5.8, I8), so that nothing counts twice.
A clock set forward ends what is waited for early, never late, so nothing moves then; only a warm-up that somebody on the way asked for is reckoned anew at once (section 5.21, Z8).
Two limits: a step of at most five minutes is not seen and lengthens a wait by as much; and what is set in the minute between the step and the check, and lasts at least as long as the step, ends early by the step.
Early too comes what may be long due and was held back (a command during a start, a window reminder, the reading of a calendar): nothing tells one that is overdue from one set in that minute, and early is harmless where days late is not.
Of what lasts a known time its beginning tells: the minutes in which no report of a thermostat that came back is a turn at its dial (5.5), and the half hour for which a report of the room sensor counts for a full target (5.13), are moved when they began before the step and keep their length when they began after it.
It is no refusal of an applied copy and leaves the stack healthy (4.5).

### 5.5 How thermostats are driven

Timing names in `code font` are keys of the `timing:` block with the defaults given.

- **What is wanted from a thermostat** is either *off*, or *heat at a target*: the room's target, plus its sensor correction where it has one (section 5.13), so that a corrected target the thermostat reports back is what was sent and never a hand change.
  The target is rounded to the thermostat's step, half up, and clamped to its minimum and maximum before it is sent and before it is compared.
  The step is the thermostat's `target_temp_step`; where it has none, as with FRITZ!, its precision; otherwise 0.5 K.
- **Commands.** Heat is one `climate.set_temperature` call with the target, including `hvac_mode: heat` when the thermostat is not in `heat` already.
  The mode is never set to `heat` on its own, because a FRITZ! thermostat would then apply the FRITZ!Box's own temperatures.
  Off is `climate.set_hvac_mode` with `off` where the thermostat has that mode, otherwise its minimum temperature.
- **When a command is sent.** When what is wanted changes.
  And when a thermostat reports something other than what is wanted, no command for it is waiting for confirmation, and the report is not a hand change.
  Never otherwise: nothing is sent to a thermostat that already matches.
  Changes within `debounce` (2 seconds) are sent once.
- **Confirmation.** The targets sent to a thermostat and not yet reported back form a queue.
  A report whose target has changed and equals a queued target removes the queue up to and including the first such entry.
  Heat is confirmed when the thermostat reports the mode `heat` (or its only heating mode) and the wanted target and the queue is empty; off is confirmed by the mode `off`, or by the minimum target where there is no such mode.
  If the thermostat matches what is wanted while entries remain, the command stays pending, and the queue is dropped when the confirmation timeout passes with the thermostat still matching.
  When a report removes the last queued target and the thermostat does not match what is wanted, it is corrected at once, unless the only difference is the mode and the command still pending sets the mode that would make it match; then that command's confirmation is awaited as usual.
  If confirmation does not arrive within `confirm_timeout` (5 minutes; for slow thermostats `confirm_timeout_slow` (20 minutes)), the command is resent, at most `resend_attempts` (3) times.
  After that the thermostat is `unresponsive`, the problem sensor turns on, a repair notice is raised, and it is retried every `retry_interval` (30 minutes).
- **Refused commands.** If Home Assistant rejects a command — the FRITZ!Box does while its summer or holiday mode or the key lock is active — the thermostat is `blocked`.
  It is not resent into; it is tried again every `retry_interval`, or sooner when its availability, mode or target changes.
  A change of a blocked thermostat's target or mode is never adopted as a hand change; it is the trigger to try again.
- **Commands without an answer.** A call that ends without a connection, or without an answer in time, is no refusal, and it may have arrived all the same.
  It is told from a refusal as far as the integration lets it be seen; an answer that is an error is a refusal.
  The command stays unconfirmed and is resent like any other, but after `confirm_timeout` for slow thermostats too, at most `resend_attempts` times; after that the thermostat is `unresponsive`.
  Already the second call in a row without an answer turns the problem sensor on, while the thermostat is still `pending`; one alone does not.
- **A problem stays until something is confirmed.** What turned the problem sensor on, a refusal or calls without an answer, keeps it on while the command is sent again, until the thermostat reports what is wanted, or becomes unavailable, which is a problem of its own, or is held.
- **Changes made on the thermostat.** A report is a hand change only if all of this holds: the thermostat is in a heating mode; its reported target has changed compared with its previous report; and the new target is neither the wanted one, nor a queued target, nor the target it last confirmed.
  A report that removes entries from the queue is not a hand change, so a late report of an earlier command never counts.
  Hand changes are collected per room: `manual_settle` (45 seconds) after the last one, the target of the thermostat that changed last becomes the room's override, and the room's other thermostats are brought to it.
  Turning a dial through intermediate values, or two dials at nearly the same time, therefore produces one override and one round of commands.
  A thermostat of a room with a sensor correction (section 5.13) shows the room's target and the correction in one figure, so a turn counts from what it showed (the owner's decision of 27 December 2026): the room's new target is the dial's value less the correction in the value it last showed.
  With 21 °C wanted, a correction of 5 K and so 26 °C shown, a turn to 24 °C makes the room's target 19 °C, and one to 27 °C makes it 22 °C; without a correction it is the dial's value.
  The correction counted is the part of it that was shown: less than the whole where the target was clamped at the thermostat's maximum, and that of the last target it reported back while a newer command is still on its way.
  Several turns within `manual_settle` count from what was shown before the first; a later one counts from the display it finds.
  A command that arrives at the thermostat within that time replaces what was turned, as without a correction, and is not read as a turn.
  Before the thermostat has confirmed or reported back a target for the first time since a start, a return from being unavailable or an off, the correction wanted at that moment is taken off: taking none would heat the room by as much.
  No figure is special, neither the lowest nor the highest: only what the thermostat reports as the mode `off` or without a target (a FRITZ! thermostat's "off" and "on") is no target, and is put back.
  The room's target stays within what its thermostats accept, as any (section 5.2), and what a turn asks for beyond that is remembered while its override lasts: from 26 °C shown for 21 °C to 8 °C and back to 26 °C the room is wanted at 21 °C again, also after a restart in between.
  **A limit:** what the thermostat shows is known only from what it, or the FRITZ!Box, reports.
  Should the box report a new target before the valve has it (not known, [hardware acceptance](hardware-acceptance.md), 1.1 and 8.8), a turn at the valve within those minutes counts from the new target, which nobody saw there yet: from 19.5 °C on the valve up to 21 °C, while the box reports 26 °C for 21 °C, makes the room's target 16 °C.
  Only the target is adopted; a thermostat that changes its mode on its own is put back.
  Nothing is adopted while the radiators are off (rows 1 to 3).
  Hand changes that are still being collected are discarded when the thermostat is held, when the room is switched off, and when the home mode is switched to `away` or `off` by hand; a held thermostat is never the source of an adopted target.
  For `confirm_timeout` after a start, after a thermostat returns from being unavailable, and after a hold is released, no report from that thermostat is a hand change; this window is `confirm_timeout` for every thermostat, slow ones included.
  In all these cases a differing thermostat is corrected.
- **Command budget.** At most `command_budget_per_hour` (20) mode and target commands go to one thermostat within an hour.
  Beyond that they are held until the hour has passed, and the problem sensor turns on.
  This bounds battery use if a device and the controller ever disagree persistently.
  The budget limits the rate, not the total: a thermostat whose budget is used up in `budget_exhausted_hours` (3) hours in a row is treated as unresponsive.
  It is then tried again only every `retry_interval`, and a repair notice is raised.
  The temperature feed and the device settings are not counted; both are limited by their own rules.
- **Room temperature to the thermostat.** Where a thermostat lists an `external_temperature` input, the room sensor's reading is written to it when it has changed by `feed_threshold` (0.2 K) and `feed_min_interval` (10 minutes) have passed since the last write, and in any case after `feed_max_interval` (25 minutes; Bosch requires a value at least every 30).
  The feed stops while home mode is `off`, while the room is switched `off`, and while the room sensor is unavailable or stale; the thermostat then falls back to its own sensor by itself.
  It continues during a window pause.
  When it starts again it writes at once, unless the last write was less than `feed_min_interval` ago; then the normal rule applies.
  Only a missing or unavailable input keeps the feed from writing; an input without a value yet is written.
- **Device settings.** Each entry of a thermostat's `settings` block is written once, if the entity's state differs from it, at three moments: when the configuration is loaded; when the thermostat returns from being unavailable; and `confirm_timeout` after the feed has started again.
  An entity that exists and is available but has no value yet is writable, and differs from every configured value.
  An entry whose entity is missing or unavailable at one of the three moments is written once as soon as the entity is available.
  Settings are not watched in between and not resent, so a setting the device changes by itself — a Sonoff switches its sensor selection when the room temperature stops arriving — is never fought.
  A setting that Home Assistant refuses, for example because the option name is wrong, is reported through the problem sensor.
- **Hold.** While a thermostat is held through `cave_heating.hold`, the controller sends it nothing and adopts nothing from it, and it shows as `held`.
  The hold ends with `cave_heating.release`, or by itself after its duration, 15 minutes unless another is given, so a check that crashes cannot leave a thermostat outside the controller.
  A hold lasts at most four hours; a duration of zero is refused.
  `cave device-check` uses this to test a real thermostat without the controller reacting.
- **Start-up.** Room state (mode, override, boost end time, temperatures) is restored, and so are whether each room's window pause is in effect, since when nobody has been home, and the schedule state under which an override was set.
  Three of the moments restored here are bounded, because a clock that was ahead when they were stored (a start before the time is synchronised) would otherwise hold them back by as long as it was ahead; each one bounded is logged as a warning, and a minute of tolerance absorbs a clock synchronised meanwhile (issues #169 and #188).
  An override's end more than the room's `override_max` and a minute ahead is cut to end `override_max` from now, also when `override_max` was lowered since it was set, so that the person's choice holds within the bound; a sensor correction that gave way to it (section 5.13) gives way until its new end.
  A boost's end further ahead than its own duration (its start is kept with it) means that it began ahead of now: its start counts as now, so it ends its duration from now; a boost kept by a release before, without its start, stays as it was.
  A "nobody home since" more than a minute ahead counts as now, so that the away delay begins again.
  Guest mode's moments (since when it is on, since when the residents are gone, what was told) are bounded alike (section 5.19).
  The window-open reminder and the mould guard bound their kept moments alike (section 5.10, W9; section 5.12, M12), and the insights forget a week last summarised that had not begun when they were stored (section 5.8, I7); a clock that is earlier than what they counted pauses them (I8).
  A restored window pause ends by the normal rule once the contact reports.
  A restored window pause whose contact does not exist yet, or is first heard from as unavailable, is treated like one whose contact went silent while open: it continues for `window_unavailable_grace`, and ends by the normal rule once the contact reports.
  Nothing is sent to any thermostat before Home Assistant has finished starting.
  A restart then sends nothing to a thermostat that is where it should be, whatever state the room is in.
  Nothing is sent to a thermostat that already matches, and nothing is sent until the thermostat is available.
  If the applied copy is missing or invalid, the integration loads without rooms and raises a repair notice; it never prevents Home Assistant from starting.
- **Reload.** The applied copy is read and validated again. If it is invalid, the running configuration stays in effect and a repair notice is raised.

### 5.6 One brain

Two schedulers fight each other, and device-side automatic functions look like hand changes.
So the devices are reduced to what must work without the server: frost protection, the periodic valve exercise, the display and the dial.

| Device | Kept off or neutral | How |
|---|---|---|
| Sonoff TRV Gen2 and TRVZB | On-device schedule; on-device open-window detection; the internal sensor as regulation input where a room sensor exists | The controller holds the mode at `heat`; `settings` entries for the window detection switch and the sensor selection |
| Bosch Thermostat II | On-device schedule; on-device window detection | The controller holds the mode at `heat`; a `settings` entry for the window detection |
| FRITZ!Smart Thermo 302 | The FRITZ!Box timetable; the box's link from a FRITZ!Smart Control 350 to the thermostat | Set up once in the FRITZ!Box so that it does not change the temperature during the day. Its own window detection is always on and cannot be switched off (AVM's knowledge base article 3391); where it fires without an open window it is made less sensitive. A 350 is not linked to the thermostat in the box: its window pause comes from `heating.yaml`. The box's automatic offset from a FRITZ!Smart Control 440 stays on: it changes the thermostat's measurement, not its target, so it is never taken for a change by hand (section 5.5). |

The pairing guide gives the exact entries per model.
A FRITZ! dial turned all the way down reports the mode `off`, which the controller undoes; a room is switched off in the UI instead.
What a FRITZ!Box timetable has to look like to stay neutral is confirmed on real hardware (section 12).

### 5.7 Outdoor temperature and the automatic summer mode

Added on 3 December 2026 by the owner's decision; work package 32 built it.
The keys and entities are part of the contract in sections 5.1 and 5.2. The owner asked for a schedule that depends on the outdoor temperature.
What was put to him, and what he chose:

- **Targets by outdoor temperature: not planned.** The building's boiler already follows the outdoor temperature with its heating curve, and the room thermostats close their valves when the room has reached its target.
  A room target that moves with the weather would add little to either.
- **An automatic summer mode.** The heating switches itself to `off` after a sustained warm spell and back to `auto` after a cold one, so that nobody has to remember either, and so that cooling (section 14.3, C1) is not held back in spring by a heating still in `auto`.
- **The outdoor temperature from Met.no.** It is optional and an internet path, listed in section 10.1. Work package 28's estimate uses it as well (section 15.4).
- **An adaptive start** ("optimum start": heating up early enough to reach comfort when the schedule begins) would bring something too.
  It is not part of this subsection: it is the learning pre-heat of section 5.9 (work package 38).

**The source.** Home Assistant's own Met.no integration, part of the pinned Home Assistant, read at its source on 3 December 2026 for 2026.11.3 and again on 12 December 2026 for 2026.12.2 with `PyMetno` 0.14.0, unchanged in the pinned 2026.12.4 (section 16):

- It requires `PyMetno==0.14.0`, is a cloud-polling service, and creates one `weather` entity per configured location and no sensors.
  The current temperature is that entity's attribute `temperature`.
  It is Met.no's forecast for the hour that has begun, the latest time step of its stored answer that is not in the future, at the location and elevation sent: a model value, not a measurement.
- Its form asks for a location (a point on a map) and an elevation in metres.
  Onboarding creates an entry of its own, "Home", that follows Home Assistant's home location exactly and moves with it, but only when a home location is set and it is not onboarding's example location.
  `cave bootstrap` completes onboarding before any home location exists, so Met.no declines that step (`tools/bootstrap.py` says so), and this stays so: the system never uses the entry that follows the home.
- What it sends: an HTTPS GET to Home Assistant's dedicated endpoint `https://aa015h6buqvih86i1.api.met.no/weatherapi/locationforecast/2.0/complete` with the parameters `lat` and `lon` (`PyMetno` rounds them to four decimals, about 11 m, which is not enough on its own) and `altitude` (whole metres), and the user agent `HomeAssistant/<version> aiohttp/<version> Python/3.14`, and since `PyMetno` 0.14 the header `If-Modified-Since` with the time Met.no gave for its stored answer.
  Nothing else of the home.
- The elevation matters: Met.no's documentation calls `altitude` optional but recommended for precise temperatures, and uses it to correct the temperature; without it Met.no uses its own coarse topography.
  `PyMetno` always sends it, so an elevation left at 0 asks for the temperature at sea level, warmer than at the home by about 0.65 K per 100 m (the standard atmosphere's lapse rate of 6.5 K per km): 1 to 3 K for most of Germany, as wide as the band between the summer mode's thresholds.
- How often: the integration refreshes once when the entry is set up or reloaded, and then every 55 to 65 minutes, an interval drawn at random when the entry is set up.
  Since `PyMetno` 0.14 (Home Assistant 2026.12) a refresh asks Met.no only when the stored answer is at least three hours old and the time in its `Expires` has passed; until then it reads the stored answer again, whose later hours then give the current temperature.
  So Met.no is asked about every three to four hours, and a new forecast reaches the system up to that much later.
  Before, every refresh asked.
- When it fails: a failed request makes the weather entity unavailable until a request succeeds.
  `PyMetno` asks again no earlier than a delay that starts at one minute and doubles with every failure up to an hour (or later, when Met.no says so in `Retry-After` or `Expires`); a refresh before then fails at once and sends nothing.
  On its own the integration refreshes only at its next interval, about an hour later; since 14 December 2026, by the owner's request, `cave_heating` asks Home Assistant every five minutes to update the entity while it has no temperature (below, "The outdoor temperature in the system"), and for this entity that is a refresh (`CoordinatorEntity.async_update` refreshes the integration's coordinator through its debouncer, read in 2026.12.4).
  So after a short outage the temperature is back within about five minutes of Met.no being reachable and `PyMetno`'s delay being over; after a long one, `PyMetno`'s delay, up to an hour, decides how often Met.no is asked.
  A failure while the entry is set up (Home Assistant starting without internet) leaves the entry not ready; Home Assistant retries the set-up after 5, 10, 20, 40, 80, 160 and 320 seconds and then every 10 minutes (`config_entries.py`, `SETUP_RETRY_MAX_WAIT`), and each try asks Met.no, because it starts a new `PyMetno` whose wait after a failure is empty.
  The entity does not exist meanwhile, so `cave_heating` asks nothing of it then.
- Met.no's terms of service ask for an identifying user agent, less than 20 requests a second per application in total, no request before the time in `Expires`, coordinates of at most four decimals, and attribution under CC BY 4.0, which the entity carries in its `attribution` attribute.
  A client that breaks them gets 429 and may be blocked.
  Met.no stores the caller's IP address in its logs together with the coordinates of the request, and recommends a proxy to anyone who must not show it.
  The terms also ask for contact details in the user agent; Home Assistant's dedicated endpoint stands in for them.

**Rounding, and who sets it up.** The location is rounded to two decimals, about 1.1 km north to south and 0.7 km east to west in Germany, and the elevation to 10 m.
So that this does not depend on what is typed into a map, `cave bootstrap` creates the Met.no entry from the `.env` variable `CAVE_WEATHER_LOCATION`, `<latitude>,<longitude>,<elevation>` with the elevation in metres, all three required, because an elevation left out would be 0 (above).
The owner enters it on the server; it never goes into the repository.
Empty, the default, means no weather: nothing is sent and the system behaves as before.
The demo, the end-to-end tests and the server rehearsal leave it empty, so no pipeline run reaches Met.no.
The entry lives in Home Assistant's state and every backup.
How bootstrap treats it:

- **Its own entry** is the one titled `cave_system Met.no`: bootstrap creates it through the integration's form with the rounded values, then sets that title.
  The integration's options flow keeps a title it did not generate, so the entry stays recognisable after a change in its options.
  An entry with another title was added by hand and is never touched; bootstrap reports that it exists and sends its own location.
  If such an entry sits at exactly the rounded latitude and longitude, Home Assistant refuses bootstrap's create as `already_configured` (its form compares the stored values as they are, so a hand entry a few metres away is not refused, and both send); bootstrap reports that case too and creates nothing.
- **The entity** is renamed to `weather.cave_outdoor` once the entry is set up: bootstrap waits for the entry to load, at most 90 seconds as for every other integration's entry (not `--timeout`, which would hold every run five minutes while Met.no is down), and if Met.no cannot be reached meanwhile the entity does not exist yet and bootstrap says so.
  The entry then loads when Home Assistant tries again, and its entity is named after the entry's title by then, `weather.cave_system_met_no`.
  Every run therefore makes sure the name is right: an entity of its own entry under another ID (`weather.met_no_…` from the integration's own title, or `weather.cave_system_met_no` after a late load) is renamed, and an ID taken by another entity is reported.
  The integration derives the entity's unique ID from the location, so moving the location in the options would register a second entity and leave `weather.cave_outdoor` behind, orphaned.
  Bootstrap therefore never moves an entry: a new location means removing its own entry, which removes its entity, creating it again and renaming the new entity.
  If `weather.cave_outdoor` belongs to another entity, bootstrap leaves the name and reports it.
- **Run again**, it compares its own entry's location and elevation with the rounded variable.
  Equal: nothing changes, except the entity's name as above.
  Different, and the entry's values have two decimals and a multiple of 10 m, so that they were bootstrap's own: it is created again with the new values.
  Different, and not so, the location was changed by hand on the map: bootstrap leaves the entry, reports that it sends an unrounded location and that the move left `weather.cave_outdoor` without its entity, so that the outdoor temperature is unavailable (and the summer mode fails safe), and says how to put it right (remove the entry, run bootstrap).
  The variable empty: bootstrap removes its own entry, so that nothing is sent, and touches nothing else.

**The outdoor temperature in the system.** `cave_heating` reads the entity named by `outdoor_temperature` in `heating.yaml`: a `weather` entity (its `temperature` attribute) or a temperature sensor, so that a sensor on the balcony can replace Met.no later and the demo can use a simulated one.
It shows it as `sensor.cave_outdoor_temperature` in °C, unavailable while the source is missing, unavailable or not a number, or its newest report is older than `outdoor_stale` (3 hours).
The newest report is the source's `last_reported`, which a weather entity renews at every poll even when nothing changed; for a sensor of a Zigbee2MQTT device it is the device's `last_seen`, as section 5.4 explains.
This sensor is what the cost configuration names as `outdoor_temperatures.entity` (the key that work package 28 added to section 15.9), whose counters fall back to the month's entered mean or the table of monthly means for every hour it has no number.
The outdoor temperature never changes a room's target.

**The outdoor humidity** (work package 71, 22 December 2026).
The airing reminder (section 5.14) needs to know whether the outdoor air holds less water than a room's, which a dew point tells and a temperature alone does not.
`outdoor_humidity` in `heating.yaml` names a `sensor` in %, read where `outdoor_temperature` is, and is refused without it; the two readings give the outdoor dew point by the mould guard's formula (section 5.12, M4).
A value not above 0 % or above 100 %, or unavailable, unknown or older than `sensor_stale` (section 5.4, judged by its device's reports as a room sensor is), is no reading.
It has no entity of its own, the summer mode and the outdoor temperature's sensor do not use it, and the mould guard does not either (its M3 assumes an outdoor temperature, not a humidity: a wall's condensation depends on the room's moisture and the surface's temperature, not on how humid the outside is).
It is defined here, once, for every feature that reads it.

While the source has no temperature (unavailable, unknown, not a number, or without a unit of temperature), `cave_heating` asks Home Assistant to update it, with the action `homeassistant.update_entity`: five minutes after it was first found without one, and every five minutes after that, never more often, and not at all while it has one.
A source that is not an entity of Home Assistant (no state, a state written by hand, or one kept for an integration that is not loaded) is not asked, because Home Assistant would only log a warning each time.
A request gives up after a minute; one that fails changes nothing else and is logged once until the source has a temperature again, and Home Assistant itself logs `Update of <entity> is taking over 10 seconds` for each request that takes that long.
When Home Assistant stops, a request under way is cancelled and nothing more is asked.
A source that only has not reported for `outdoor_stale` is not asked either: for a sensor that does not poll, the action writes its last value again, which would renew its report without a new reading.
For Met.no's entity the request is a refresh of the integration (above, "When it fails"); the rate at which Met.no is asked stays bounded by `PyMetno`'s own delay and the time in `Expires`, so the terms of service hold.
The summer mode's days and its forecast (S10), the pre-heat, the window reminder, the mould guard and the cost counters all read this one value, so they all have it back together; none of them asks the source to update on its own.

**The rules.** Values in `code font` are keys of the `summer:` block, or of the `timing:` block where marked, with the defaults given.

| ID | Rule |
|---|---|
| S1 | **A day's mean.** For each local day from midnight to midnight (23 or 25 hours when the clocks change; `summer_day` in the `timing:` block, 24 hours, shortened in the demo to days of exactly that length, counted from the Unix epoch), the time-weighted mean of `sensor.cave_outdoor_temperature` over the time it had a value. A day is valid when values cover at least `min_coverage` (0.75, 18 of 24 hours) of it, and missing otherwise. Only completed days count, never today. The time Home Assistant was stopped counts as without a value, and so does the time after a value's newest report plus `outdoor_stale`, also when nothing looked at that moment (the machine slept, the container was paused, the clock jumped). |
| S2 | **Summer begins** after `summer_days` (3) consecutive valid days whose mean is at or above `summer_from` (16.0 °C). |
| S3 | **The heating season begins** after `heating_days` (2) consecutive valid days whose mean is below `heating_below` (14.0 °C). Between the two thresholds nothing changes. |
| S4 | **The season** is `heating`, `summer` or `unknown`; it is `unknown` at the first start and after S7. At the first start there is no last season that was not `unknown`, so the first S2 or S3 counts as a change and acts by S5 as usual. It is judged once a day, just after midnight, and once at a start for the days completed while Home Assistant was stopped. S2 makes it `summer` and S3 `heating`, from `heating` or `summer` and equally from `unknown`; S10 may end `summer` at the same judgement. Every change the summer mode makes, of the season and of the home mode, happens at that judgement (S10's a moment later, when the forecast has answered), so the home mode changes at most once a day. Without `summer` the days are not judged: removing it from the applied file returns the summer mode's own `off` to `auto`, told once (S9), and forgets the season and the streaks, so that `summer` added again starts as at the first start; an applied file that cannot be read at a start changes nothing of it. |
| S5 | **What a change of the season does.** When it becomes `summer` and the home mode is `auto` and not held, the summer mode sets `off`. When it becomes `heating` and the home mode is the summer mode's own `off`, it sets `auto`. It changes nothing else: never `away`, never an `off` set by hand, never a held `auto`, and nothing at all while the season is `unknown`. Its change of the home mode has the effects of a change by hand (section 5.3): `off` ends boosts and overrides and discards dial changes still being collected. `select.cave_home_mode` shows in its attribute `set_by` who set the mode: `hand` or `summer`. |
| S6 | **A hand change wins.** Every change of the home mode in the UI, the app or by a service is a hand change, and it holds until the season becomes different from the last season that was not `unknown`: an outage in between (S7) ends no hold, so a hand `auto` set in summer is not switched off when the season returns from `unknown` to `summer`, while a hand `auto` set in the heating season ends its hold when the season becomes `summer`, with or without an `unknown` in between. So a hand `auto` in summer, also one that ends a holiday in `away`, keeps the heating in `auto` until the season changes; a hand `off` is never switched to `auto`, and `away` is never changed. A mode restored without `set_by`, from a release before this one, counts as set by hand, except `auto`, which is the normal state and holds nothing. |
| S7 | **Missing data never switches the heating off.** A missing day ends every streak of S2 and S3, so `off` is set only when the last `summer_days` days were all valid and all warm; in a judgement of several days at a start, summer that a warm day would begin does not begin when a missing day follows it there. After `missing_days` (3) missing days in a row, whatever the home mode, the season becomes `unknown`: a summer mode's own `off` becomes `auto`, as section 5.4 fails warm, and the owner is told once (S9); every other mode stays as it is. While the season is `unknown` the summer mode sets nothing. Valid days start the streaks again, and the next S2 or S3 sets the season and acts by S5 as usual, which never overrides a held `auto` (S6), so a summer that resumes after an outage switches the heating off again and cooling (section 14.3, C1) is not held back for the rest of it. |
| S8 | **Across a restart** the season and since when, the streaks, the means of the last seven days, the running day's weighted sum and coverage, `set_by` and the hold are restored. The running day is stored when it begins, at a clean stop and at least every hour in between, not at every count, so that the state file is not written at each: a crash loses at most what was counted since, up to an hour, which then counts as without a value (S1). Nothing is switched before Home Assistant has finished starting. |
| S9 | **It says what it did,** through `script.cave_notify` (section 6): each change of the home mode it makes, with the days' means that caused it (the forecast's, naming it, after S10) and how to undo it; the season becoming `unknown`, once, with whether the heating went back to `auto`; a day missing by S1 (its values covered too little of it), once, and the first valid day after it, except the first day after the first start, which began before anything was counted; and, once, a heating season that begins while an `off` set by hand holds, so that the flat does not stay unheated into the autumn without a word. A hand change is not notified. |
| S10 | **The forecast ends summer early, and does nothing else.** At each judgement of S4 that finds the season `summer` and leaves it `summer`, while `forecast_days` (2) is at least 1, `outdoor_temperature` is a `weather` entity that offers an hourly forecast and has a value (S1: not missing, unavailable or stale), and the days are calendar days (`summer_day` of 24 hours), the system asks that entity for its hourly forecast (the action `weather.get_forecasts`, type `hourly`). It takes the running day, which has just begun, and the `forecast_days` − 1 days after it. A day's forecast mean is the mean of the hourly temperatures whose time lies in it, each standing for its hour, and counts only when they cover at least `min_coverage` of the day, as in S1. When every one of those days has a forecast mean below `heating_below`, the season becomes `heating` at once, as by S3: S5, S6 and S9 apply as for S3, and the warm streak starts again from zero, so that summer begins again only after `summer_days` new measured warm days (S2). The forecast never makes the season `summer` or `unknown`, never ends `unknown`, never sets `off`, and counts in no streak and no daily mean. Without a usable forecast (a `sensor` as the source, an entity without an hourly forecast, an answer that fails or takes more than 10 seconds, too few hours, a shortened `summer_day`) it does nothing and tells nothing: the measured days decide alone, as before. |

The thresholds follow the German heating limit (Heizgrenze): the daily mean outdoor temperature below which a building needs heating, about 15 °C for a room at 20 °C (BauNetz Wissen; the DWD's degree-days after VDI 3807 count the days below 15 °C, rule K5 in section 15.6), lower in a well insulated building.
No law fixes it, and landlords and suppliers decide the season over several days: Gewobag starts heating after three consecutive days with a mean below 16 °C, Berlin's district heating supplier BEW starts it after three consecutive autumn days with 12 °C or less at 21:00 and ends it after three days with more.
The defaults put a 2 K band around 15 °C so that a day near the limit changes nothing, take three days to stop heating as these conventions do, and two to start it again, because a flat that is too cold is the worse mistake (section 5.4).
All of them are configuration, and the owner may lower both thresholds for a well insulated building.

**Why the forecast only ends summer** (S10, decided by the owner on 6 December 2026; work package 37 built it).
The two mistakes the season can make cost differently: heating switched off too early leaves the flat cold, which is the costly mistake (section 5.4 fails warm for the same reason), while heating switched on too early costs almost nothing, because the thermostats regulate on the room's temperature and close their valves when it is warm enough.
And a forecast two or three days ahead is least reliable in spring and autumn, exactly when the season changes.
So the forecast may only shorten the wait for the heating: a cold front forecast for today and tomorrow switches the summer mode's own `off` back to `auto` just after midnight, where the measured rule waits for `heating_days` (2) cold days to end, two days later.
Summer itself still begins only on measured days, and a wrong forecast costs a few days of heating in `auto` that the thermostats barely use.
The forecast's source and limits:

- **Hourly, not daily.** Home Assistant's Met.no integration offers both (its coordinator, read at 2026.11.3 on 6 December 2026, and unchanged in the pinned 2026.12.4).
  Its daily forecast gives each day only the highest and lowest temperature, from days cut in the container's own time zone by `PyMetno`; its hourly forecast gives the temperature of each hour, the quantity whose mean S1 measures.
  So S10 uses the hourly one, and a day's forecast mean is comparable with `heating_below`.
- **Two days at most.** The hourly forecast holds the 48 hours after the hour Met.no was last asked (`PyMetno`'s `get_forecast` with `range_stop=49`).
  At the judgement just after midnight that covers the running day (0 to 24 hours ahead) and the next (24 to 48 hours ahead), and no third day; so `forecast_days` is 0, 1 or 2. The forecast at that range is the most reliable one Met.no gives.
- **Once a day.** The forecast is asked at the day's judgement and at no other time, so that S5's one change a day holds, a forecast that changes hourly cannot switch back and forth, and the change happens at the time of day the owner already knows from the measured rule.
  A judgement at a start (S4) asks it too; Met.no's hourly forecast begins at the hour after its last request, so from about 06:00 on the running day's remaining hours cover less than `min_coverage` (0.75) of it, and nothing happens.
- **No new data leaves the home.** The Met.no entry already fetches the complete forecast with every request, about every three to four hours; `weather.get_forecasts` returns what Home Assistant holds and sends nothing (R1).

**Configuration and entities.** The contract is in sections 5.1 and 5.2; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `outdoor_temperature` | Optional. A `weather` entity or a temperature sensor in °C. Required by `summer`. |
| `summer` | Optional; without it the home mode changes only by hand. `summer_from` (16.0), `summer_days` (3, at most 7), `heating_below` (14.0, lower than `summer_from`), `heating_days` (2, at most 7), `min_coverage` (0.75), `missing_days` (3), `forecast_days` (2, from 0 to 2; S10). |
| `timing:` `summer_day`, `outdoor_stale` | 24 hours (at least 30 seconds) and 3 hours, as above. |

| Entity | Purpose |
|---|---|
| `sensor.cave_outdoor_temperature` | The outdoor temperature as the system sees it; attributes `source` and `daily_means` (the last seven days, each with its mean or none and the hours covered). Exists while `outdoor_temperature` is configured. |
| `sensor.cave_season` | `heating`, `summer` or `unknown`; attributes `since`, `streak` (the days counted towards the next change), `held` and `weather` (`ok` or `missing`). Exists while `summer` is configured. |
| `select.cave_home_mode`, attribute `set_by` | `hand` or `summer` (S5). |

**What the owner decided** (3 December 2026), so that these are no longer defaults but answers:

1. **Weather missing while the summer mode has the heating off.** After `missing_days` (3) days without a valid day the season becomes `unknown`, the heating returns to `auto`, the owner is told once, and the summer mode sets nothing until valid days set the season again (S7).
   On an `unknown` season nothing ever sets `off`.
2. **Back from a holiday in summer.** A hand change from `away` to `auto` wins like any other: the heating stays in `auto` until the season changes next (S6).
3. **Thresholds.** 16 °C on 3 days to stop, below 14 °C on 2 days to start (S2, S3); they stay configuration.
4. **The location.** `CAVE_WEATHER_LOCATION` with latitude, longitude and elevation, entered by the owner in `.env` on the server, never in the repository, rounded by bootstrap.
5. **The forecast** (6 December 2026).
   It may end summer early and do nothing else: never begin summer, never set or end `unknown` (S10).
   Heating on too early costs almost nothing, heating off too early leaves the flat cold, and a forecast is least reliable when the season changes.

Nothing of this subsection is open. Lower thresholds for a better insulated building, and a sensor at home in place of Met.no, are configuration the owner may change at any time.

**Why in `cave_heating`, and not an automation.** The summer mode changes `select.cave_home_mode`, which `cave_heating` owns, and its hardest rule, S6, needs to know who set the mode and to remember it across restarts: `cave_heating` already tells a change by hand from its own (section 5.3) and restores the home's state (section 5.5), while an automation would see its own change and a person's as the same state change, and a helper that remembers which was which can drift from the mode it describes.
The days' means with their coverage, the clock change and the time Home Assistant was stopped are arithmetic over simulated days, which belongs in a pure module tested in simulated time, as the decision table is; an automation built from Home Assistant's statistics and template helpers can only be tested in Home Assistant, in real time.
And section 5.6 says why there is one brain: a second writer of the home mode would be a second scheduler.
A separate integration was rejected for the same reason.
The cost is a contract change of sections 5.1 and 5.2, additive and optional: a `heating.yaml` without the new keys behaves as before, and the heating's tests pass unchanged.

**Testing like the heating.** No test reaches the internet.
S1 to S10 are tested in the pure module with simulated days, clock changes included, S10 with forecasts given as lists of hourly values; S10 also in Home Assistant, with a fake weather entity that answers `weather.get_forecasts` and with the real Met.no integration's 48 hourly steps.
In Home Assistant, the real Met.no integration runs with its HTTP requests answered in-process by the test library's mocked client with Met.no's answer format, which shows the request's parameters, the entity's temperature, an answer that fails or never comes (a mocked `TimeoutError`, since `PyMetno` itself waits 30 seconds), and the requests to update the entity every five minutes while it is unavailable, reaching Met.no, and ending when it is back.
Met.no's address is fixed in the integration, so the container stack cannot be pointed at a fake Met.no: the demo and the end-to-end tests use a simulated outdoor temperature sensor of the simulator instead, which `outdoor_temperature` may name, with days of seconds.
A sensor has no forecast and those days are not calendar days, so S10 does nothing there; its tests are the ones above.

### 5.8 Heating insights

Added on 5 December 2026 at the owner's request; work package 14 built it.
The keys and entities are part of the contract in sections 5.1 and 5.2. The owner wants to see where the heat goes: per room and day, how long the room called for heat and how long its windows were open, and once a week a summary.
What the system can know about it is limited, and the figures say so.
A FRITZ!Smart Thermo 302 reports its target and its own reading, next to the radiator, and neither whether its valve is open nor a room temperature (section 3.1); a Sonoff or Bosch reports what it does (`hvac_action`).
A home without window contacts knows of an open window only what a thermostat's own window detection guesses.
And no device measures heat: these are durations, never energy.

**The rules.** Values in `code font` are keys of the `insights:` block, or of the `timing:` block where marked, with the defaults given.

| ID | Rule |
|---|---|
| I1 | **Calling for heat.** A room calls for heat while its radiators are wanted on (rows 4 to 8 of section 5.3, pre-heat included) and a thermostat of the room reports that it heats (`hvac_action` `heating`), or, while none of its available thermostats reports what it does, the room's temperature as `climate.cave_<room>` shows it is below the room's target. A room whose available thermostats all report something other than `heating` does not call, whatever its temperature. While its radiators are off (rows 1 to 3: `summer`, `room_off`, `window`) it does not call. It is not known while no thermostat of the room is available, while the controller failed on the room, and while the temperature it would be judged by is unknown. A FRITZ! thermostat regulates on its own reading, so that reading below its target is when it opens its valve, as near as the system can know; the reading's steps of 0.5 K, its place next to the radiator and the box's polling make it coarse. |
| I2 | **Windows open.** A room's windows are open while any entity of `windows` or `window_detection` is `on`, closed while all are `off`, and not known otherwise (one missing, unavailable or unknown, and none `on`). These are the entities' own states, not the window pause, which starts and ends after delays and counts a silent contact as closed (section 5.4). A room with neither key has no such figure: no entity and no line, not zero. The FRITZ! thermostat's window detection guesses from a falling temperature and stays on for as long as the window mode set in the FRITZ!Box, so through `window_detection` it tells when and how often a window was opened, not how long. |
| I3 | **Days.** A day is a local calendar day from midnight to midnight, 23 or 25 hours when the clocks change; `insights_day` in the `timing:` block (24 hours), shortened in the demo, makes days of exactly that length, counted from the Unix epoch, as `summer_day` does (section 5.7, S1). What a room does holds from one evaluation of the controller to the next. The time Home Assistant is stopped or still starting is not known, and so is, after a stop that was not clean, the time since the figures were last stored (at most an hour, I7), and a gap of more than two hours between two evaluations (the pre-heat's bound, section 5.9: the controller evaluates at least hourly, so it is a host that slept or a clock that jumped). The last 21 completed days are kept, so that a summary sent late in its week (I6) still has the week before the one it covers, and the last 14 are shown; after an outage longer than the days kept, the days before them are not visited. |
| I4 | **Figures, not energy.** A day's figure is the hours during which the room called for heat (or its windows were open) within the time known, with the hours not known beside it; a day of which nothing is known has no figure, never zero. Shown to a tenth of an hour. No energy is claimed, in kWh or otherwise: how much heat a radiator gave while its room called depends on the building's flow temperature, the valve's opening and the room, none of which the system knows. Units read and euros are section 15's. |
| I5 | **Insights change nothing.** They read what the controller decided and what the entities report, and send nothing to a thermostat; `window_detection` pauses nothing. |
| I6 | **The weekly summary.** On Monday at `summary_time` (`"08:00"`, local time; with a shortened `insights_day`, the same share of the day, on the days that the calendar's weekdays counted from the Unix epoch make Mondays), one notification through `script.cave_notify` (section 6), with the id `cave_heating_insights_week`, for the week from Monday to Sunday just completed: per room the hours it called for heat, beside the week before where that has a figure, and the hours its windows were open, each with the hours not known; the hours the home mode was `off`; and that these are durations, not energy. It is sent once per week, and one that fell due while Home Assistant was stopped is sent at the next start within that week, never later. It is not sent for a week of which nothing is known, nor for one whose known time the home mode spent entirely in `off` (summer, by the summer mode of section 5.7 or by hand). `summary: false` sends none. |
| I7 | **Across a restart and a reload.** The running day's counts, the completed days and the week last summarised are kept in the state file, stored at the end of every day, every hour and at a stop; a week last summarised that had not begun when the figures were stored is forgotten (section 5.5, start-up). A reload keeps the figures of the rooms and sources that stay; a room, or a room's last window source, taken out loses its figures, and one added starts without any. A file without `insights` counts nothing and forgets the stored figures; an applied file that cannot be read at a start forgets nothing. |
| I8 | **A wrong clock pauses.** While the clock is more than 5 minutes earlier than the newest moment counted, the insights and the book of days are paused as a whole: nothing is counted, marked, completed or written, no summary is sent, and what was stored, the running day with its openings too, stays as it is, also across a restart. While paused, today's figures are not known (the sensors are `unknown`, `last_reset` is the clock's today) and `days` is empty. It goes on when the clock has passed that moment, without a restart. Openings are still observed, so that a window open at that moment is not counted as newly opened. The clock is behind (before a time sync) or was ahead then; nothing tells which, and neither is trusted. |

**The book of days** (work package 84, step 1).
The statistics and the insights' 21 days forget what nothing else keeps: how often windows were open, the days with a mould risk, and the hours not known, which the statistics do not show (at a start Home Assistant compiles the missed hours from the last value before the stop, so an outage looks like a steady temperature).
While `insights` is configured, `cave_heating` keeps it in a store of its own, `.storage/cave_heating.days`.
What is shown from it is the month in numbers, below.

| ID | Rule |
|---|---|
| Y1 | **One entry per completed local day in which the system ran,** with the time the system was running and, per room: the time it called for heat (I1); the openings by source (`contact`, `guess`, `detection`) and, from contacts, the time open; the time the mould risk was `high`, and whether M7's condition (high for `high_for` without a break) held at any moment. Each with its time known, as in I4; without `mould` the risk is missing, not zero. Watched rooms and `other_rooms` are in it too. |
| Y2 | **An opening** is a change from closed to open of the source that decides for the room in `sensor.cave_open_windows`, and counts on its first day. One that begins within 5 minutes of the last closing continues it, and so does a window still open after its source was silent or Home Assistant stopped. While a higher source is silent, a lower source's own change from closed to open counts, also where the silent one last said open. A closed contact also ends what the guess or the detection had seen open, and what they say then has to be heard anew before a change of theirs counts. A source that a room no longer has is forgotten. A guess that has not yet heard enough to see a window says nothing. In a `guess_shared` group a guess that begins while another room of the group has one, or within `guess_shared_hold` after it, is the same opening and not counted again (W16a). A guess that W5 keeps silent counts. |
| Y3 | **Written once a day,** and made whole at every start with the days that the insights still keep and the book lacks. From days before the book began it takes only the heat demand and the time running; windows and mould begin with it. A day in the book never changes and is never deleted, also when its room leaves the file. A day in which the system did not run at all has no entry. **While the clock is wrong nothing is written** (I8). A book that outlived the state file waits likewise while today is earlier than its newest day. A repair notice `book_waits` names the moment the clock has to pass. |
| Y4 | **Compact.** One line of numbers per day and room, and a room's last name once: a year of 15 rooms is under 500 KB as Home Assistant writes it. |
| Y5 | **Only calendar days.** With a shortened `insights_day` (the demo) nothing is written. |
| Y7 | **Quiet.** No entity, no message, no row in the recorder. The openings tell when somebody was home, so the diagnostics download leaves the book out. |

The store holds `rooms` (each id's last name) and `days` by local date, each with `run`, the seconds the system was running, and `rooms`, one line per room of which anything is known: `heat,heat_known,openings_known,contact,guess,detection,contact_open,contact_known,mould_high,mould_known,mould_alarm`, times in seconds, `mould_alarm` 0 or 1, and an empty field for what is not known, never a zero.
A part that cannot be read is set aside as every stored state is (section 11).
(Y6 is the laundry's, section 17.3.)

**The month in numbers** (work package 84, step 2).
Three actions change nothing, are open to every user and answer with data: `cave_heating.month`, `cave_costs.month` (section 15.9) and `cave_laundry.month` (section 17.4).
Each takes `month` (`"2026-11"`, optional: the month of yesterday).
A month before the first data or after the running one is refused.
The card `custom:cave-month-card` on the dashboard `/cave-month` draws the answers.

| ID | Rule |
|---|---|
| Y8 | **Three ranges:** the month, the month before and the same month a year earlier. A month that is over counts whole. The running month counts up to yesterday, and the two others stop at the same day of the month, or at their last. |
| Y9 | **A day counts for a figure when at least three quarters of it are known.** A temperature or humidity also needs the system to have run that long (by the book; before the book began this cannot be seen, and the card says so) and the hourly statistics of that share. The energy of measured devices counts every day since the first counted hour; runs count from the day their list began; heat demand comes from the book. |
| Y10 | **Nothing is filled in.** A sum holds what was measured and is never scaled. Days are counted from the calendar, so a missing day is "not known", never "off"; the card names the counted days. |
| Y11 | **A difference needs at least 7 counted days and three quarters of the range on both sides.** Amounts are compared per counted day in percent, which the card says ("per day"), and not against zero; temperatures in °C and humidity in points, as the difference of the two values as shown. Lowest and highest have no difference, and runs and days with a mould risk show the numbers alone. A sum (all measured devices, the cooling, the heat demand of all rooms) has a difference only when the same devices or rooms make it up on both sides, each counted for the same days. |
| Y12 | **Degree-days** are the sum of 20 °C minus the day's mean over the days with a mean below 15 °C (section 15.4). Nothing is corrected by them. |
| Y13 | **Costs compute nothing of their own:** a month that is over shows the figure of "last month" to the cent, the running month the sum of the estimate's days (K7). Units in raw and rated form are never compared, and a difference carries the weaker kind of its two sides. |
| Y14 | **Windows:** how often from every source, how long only from contacts. Figures of different sources are not compared; a `guess_shared` group is one line with all its names. |
| Y15 | **Cheap:** only the hourly statistics of the three ranges and of the sensors shown are read, one query at a time, within 60 seconds each. The calculation runs off the event loop, so that it delays no heating. Calls of `cave_heating.month` take turns; while one is answered at most 8 wait, and one more is refused. If the statistics cannot be read, the answer says so and has no weather and no room values. |
| Y16 | **The answers hold numbers, days, names and words of a fixed list;** the costs' reservations come from the integration's own table. No time of day is given. |

The answer of the heating has the weather outside (mean, lowest, highest, degree-days), the heat demand of all rooms and of each with, for the shown month only, a value per day (hours and outdoor mean), per room temperature (the room sensor, or the thermostat's reading, which the card says), humidity and days with a mould risk, and the windows.

**What each comparison cannot say.** A month's figures can tell when somebody was away: low heat demand, no laundry runs, little energy.
Only the household sees the dashboard, whoever can log in.
A difference is not caused by one thing: the weather, the settings and the people change together.

While `radiator_check` is configured, the same store holds under `radiator` the weak radiator check's list per room (section 5.16): the room's `identity`, the number of its comparison and one short line per warm-up, kept for two years and at most 700 lines.
It is written when a warm-up ends and left out of the diagnostics download like the days (Y7).

**Long-term statistics.** Each sensor shows today's hours with the state class `total` and `last_reset` at the start of the day, so Home Assistant keeps its hourly long-term statistics, which the recorder's purge does not remove (section 15.5), and a statistics graph shows a day's hours as the day's change.
An hour of which nothing is known has no statistic.
The state is updated at least once a minute and rounded to a tenth of an hour, so a day's change in the statistics can differ from its figure in `days` by a few minutes; `days` is the figure.

**Configuration and entities.** The contract is in sections 5.1 and 5.2; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `insights` | Optional; without it nothing of this section exists. `summary` (`true`), `summary_time` (`"08:00"`). |
| Per room, `window_detection` | Optional, needs `insights`: entities that are `on` while a window is open and pause nothing, counted by I2. |
| `timing:` `insights_day` | 24 hours (at least 30 seconds), as above. |

| Entity | Purpose |
|---|---|
| `sensor.cave_<room>_heat_call_time` | Today's hours of calling for heat; attributes `unknown_hours`, `basis` and `days` (the last 14 days). |
| `sensor.cave_<room>_window_open_time` | Today's hours with windows open, only for a room with a window source; attributes `unknown_hours`, `sources` and `days`. |

**Why these figures, and not others.** Work package 28 counts per room the hours its radiators were wanted on (`sensor.cave_costs_<room>_heating_hours`, section 15.7), for the costs' weight and only with a cost configuration.
That is a different figure: a room held at its eco target while it is warmer does not call for heat.
The insights do not repeat it.
An adaptive start would need how long a room takes to reach its target, which these figures do not measure; the learning pre-heat of section 5.9 therefore records its warm-ups itself, from the same readings.

**Testing like the heating.** I1 to I7 are tested in the pure module `insights.py` with simulated time, clock changes included; in Home Assistant on fake thermostats with and without an action, and on the FRITZ! home of work package 18 with the fake FRITZ!Box's window detection; end to end on the demo.

### 5.9 Learning pre-heat

Planned on 6 December 2026 at the owner's request and built by work package 38 in December 2026. The owner decided its open points on the same day (below).
Without it a room's target rises from eco to comfort at the moment its schedule turns on, so the room is cool when its comfort period begins and warm some time later; how much later depends on the room, how far it has cooled, the weather and the building's boiler.
Pre-heat ("optimum start") starts heating just early enough that the room has reached its comfort temperature when the period begins, and no earlier than it has to.

**What it learns from.** The owner asked for it to learn from the heating insights.
Their figures cannot carry it: section 5.8 counts per day how long a room called for heat, not how long it took to get warm.
What the insights read can: the room's reason, its temperature as `climate.cave_<room>` shows it, and its window sources.
So the pre-heat records each warm-up from these as it happens (P4), from the day it is installed, also while it is switched off (P10).
It learns live only: Home Assistant's recorder is not read, so a room starts learning on the day the package is installed, and is ready after `min_samples` usable warm-ups, about two weeks for a room with one comfort start a day.
That is why the owner chose to have it built in December, switched off, so that it learns at once.

**What the home sets.** The owner's home has FRITZ!Smart Thermo 302 thermostats on the FRITZ!Box, no room sensor yet, and radiators fed by the landlord's gas boiler:

- A new target reaches a FRITZ! thermostat over DECT about 3 minutes after it is sent, and the radiator then needs some minutes to get warm.
  This dead time is configuration (`dead_time`), the same for every room and not learnt, because it enters every lead and must not move with one slow morning; a reading in steps of 0.5 K would also time it only to within several minutes.
  What each room's own delay to its first rise is, is learnt separately and used only to tell the boiler's night (P6).
- A room without a room sensor shows its thermostats' own reading, next to the radiator, which rises faster than the room's air (section 5.8, I1).
  It is also what a FRITZ! thermostat regulates on, so "warm" in such a room means that reading at the comfort temperature, as near as the system can know.
  Its steps of 0.5 K make a single warm-up's timing coarse, which is why such a room needs a larger rise before a warm-up counts (P4).
  A FRITZ!Smart Control 440 (work package 19) or a Bluetooth sensor (work package 36) named as the room's `temperature_sensor` gives the room's own temperature.
  Each warm-up records which temperature it was measured on (its basis), and a room learns only from warm-ups on the basis it shows now.
- A FRITZ! thermostat with a Bluetooth room sensor, the owner's planned setup, still regulates on its own reading next to the radiator, which reads high while the radiator is warm; the room's air therefore settles below the comfort temperature, by an amount that changes with the valve's opening and the weather, and a manual offset in the FRITZ!Box (the Bluetooth guide, part 6) narrows it without removing it.
  So a warm-up is not judged against the comfort temperature but against the level the room really settles at in its comfort periods, at most 1 K below it (its reach level, P4).
  Judged against the comfort temperature less 0.2 K, every warm-up of such a room could stay `not_reached` and the room doubtful for ever; judged on the thermostat's reading, a warm-up would end while the air is still well below where it settles.
- The boiler has a night setback whose times the owner does not know: during it an open valve brings little heat, and a pre-heat started then mostly waits.
  The pre-heat finds the boiler's day from its own warm-ups: one that a pre-heat began early and that rose much later than the room's warm-ups usually do shows a night without heat, and the time it showed becomes a no-heat time, whose end is the learned earliest useful start, which later pre-heats keep to, trying a little earlier every 14 days in case the boiler starts earlier now (P6).
  A night that only one room shows is that room's fault, not the boiler's, and stays that room's; one that two rooms show is the home's.
  So a night without heat neither raises the rate nor makes every morning start earlier.
  A boiler that only lowers its flow at night gives slow warm-ups that P6 does not tell from a slow room; those are left to the outlier rule (P7) and, where the owner knows the hours, to `heat_hours`, an optional override that this home does without.
  Targets raised by hand at night in the owner's home in early December 2026 showed what to expect: no rise at all between about 23:00 and 05:00, a first rise of 0.5 K about 15 minutes after 05:00, rises in the evening until about 22:00 and none after 23:00. So the boiler's day there is roughly 05:00 to between 22:00 and 23:00, with no heat at night, and a thermostat's reading first rises about 15 minutes after heat arrives.
  The pre-heat is meant to learn this by itself.
  It also bounds what pre-heat can do there: with no heat before about 05:00, a room that cooled through a cold night cannot be warm by a comfort start at 06:00 however early the pre-heat is asked to start.
  Pre-heat then starts when the heat comes and the room is warm sooner than now, by up to about an hour in the simulator's January (work package 38), while a comfort start later in the morning can be met.
- The building's boiler follows the outdoor temperature with its heating curve (section 5.7), so a cold day brings hotter water to the radiators as well as a colder room, and how a room's warm-up depends on the weather is not known in advance.
  The model is therefore one median rate per room (P7).
  Each warm-up records the mean outdoor temperature over it where the outdoor temperature of section 5.7 is configured, and shows it, so that a later package can judge from real warm-ups whether the weather should move the lead; nothing of this subsection uses it.

**The rules.** Values in `code font` are keys of the `preheat:` block, or of the `timing:` block where marked, with the defaults given.

| ID | Rule |
|---|---|
| P1 | **What pre-heat does.** It is row 6 of the decision table of section 5.3, between away (row 5) and the schedule (rows 7 and 8): while pre-heat runs for a room, the room's target is its comfort temperature, its preset `comfort` and its reason `preheat`. Rows 1 to 5 still come first: the radiators stay off in summer, with the room switched off and during a window pause, and a boost, an override and away win over it. It changes nothing else: not the comfort and eco temperatures, not the schedule, and not how thermostats are driven (section 5.5). It sends the comfort target earlier than the schedule would, with the same commands, and nothing more. |
| P2 | **When it starts.** Only in a room that takes part (P10), whose model is ready (P7) and not doubtful (P8), while `switch.cave_preheat` is on, the room's schedule, a `schedule` entity, is `off`, and its attribute `next_event`, which while it is off is the start of its next on period (the comfort start), lies no more than `max_lead` (2 hours) ahead. `next_event` is read from the schedule's state each time, never from the recorder, which does not keep it. On a day off, and on the evening before one, it is the Sunday's first start (DO4 of section 5.20). The lead is `dead_time` (15 minutes) plus the room's rate (P7) times the kelvin from the room's temperature now up to its reach threshold (P4), plus `margin` (10 minutes), and at most `max_lead`; a room at or above its reach threshold needs none. Pre-heat starts at the first evaluation at or after the comfort start less the lead; a start that falls before `heat_hours` begins that day, or within a no-heat time that applies to the room (P6), moves to its end (for a probe of P6, to 30 minutes before its end), and is dropped when that is not before the comfort start. The controller evaluates at least every `preheat_check` (5 minutes, `timing:`) while a comfort start lies within `max_lead`, because the room's temperature moves the lead. Once started, it runs until the schedule turns on and the room's reason becomes `comfort`, and at the latest until the comfort start it served plus `preheat_check`, whatever the schedule shows then (a clock change, or a state change that was missed); a room that is warm before then stays at its comfort temperature. |
| P3 | **What prevents it or ends it.** It does not start, and one that runs ends, when the home mode is `off` or `away`, or presence reports nobody home for longer than the away delay (row 5, so not in the hours of `heat_while_away`), the last two not for a room with `follows_away: false` (section 5.1), which row 5 never sets back, and also, in a room with `guest_mode: false`, when the residents have been gone that long (G12 of section 5.19); while a holiday, its warm-up or on our way sets the room's target (rows 4b and 4c, sections 5.11 and 5.21); when the room is switched `off`; when an override begins, by a temperature, a preset or the dial: one in effect within `max_lead` before a comfort start holds pre-heat off until that comfort start has passed (choosing `eco` by hand is how to stop one pre-heat), and one that ended before then holds nothing; when `switch.cave_preheat` is switched off; and when `next_event` disappears, or moves, because the schedule was edited, more than `max_lead` ahead. A boost wins while it lasts (row 4) and holds nothing off: when it ends before the comfort start, pre-heat runs, or starts, if it is due. It does not start, but one that runs goes on, while the room's temperature is not known or not on the basis of the room's model. A window pause ends nothing: the radiators are off meanwhile, as in every row, and heat at the comfort temperature again when the pause ends before the comfort start. A pre-heat that ends before the comfort start returns the room to eco, with the commands of section 5.5. Someone coming home within the lead lets it start then, if it is due. |
| P4 | **A warm-up.** Recorded in every room that takes part, also while `switch.cave_preheat` is off. It begins when the room's reason changes from `eco` or `away` to `comfort` or `preheat`, with the room's temperature at least `min_rise` (1.0 K) below its reach threshold on the basis `room_sensor`, and at least `min_rise` + 0.5 K on the basis `thermostats`, whose readings come in steps of 0.5 K (a step's uncertainty is then at most a sixth of the rise); it ends when the room's temperature first reaches the reach threshold (reached), or after 4 hours without (not reached). The room's temperature is the one `climate.cave_<room>` shows (section 5.4): the room sensor while it is fresh, the basis `room_sensor`; otherwise the average of the thermostats' own readings, the basis `thermostats`. The reach threshold is the room's reach level less 0.2 K. The reach level is the comfort temperature now less the room's shortfall. A day's shortfall is the comfort temperature then less the median of the room's temperature in its comfort periods from 2 hours after their start, or after the arrival when somebody comes home later than that start, with its reason `comfort`, the room not away (so not in the hours of `heat_while_away` in an empty home) and no window open, on a day that had at least an hour of such time; the room's shortfall is the median of its last 7 such days, each counted once also when the clock went back (P11), at least 0, and the reach level uses it capped at 1.0 K. So a changed comfort temperature moves the reach level with it, and a room whose shortfall is more than 1.0 K is judged at 1.0 K below comfort and is doubtful (`low_level`, P8, judged on the shortfall before the cap). Until 3 such days exist the shortfall is 0: a room whose comfort periods are too short to settle in (under about 3 hours) is judged at the comfort temperature less 0.2 K. Should such a room not get there, its warm-ups are `not_reached` and it becomes doubtful (P8), which leaves it on its plain schedule: the safe side. A warm-up records its start, the comfort start it served (none when it began because someone came home), the temperature at its start, the comfort temperature, the minutes at which the room's temperature first reached each 0.1 K above its start (so that a changed reach level judges it again), the minutes from when every thermostat of the room confirmed the comfort target (section 5.5) to its first rise, 0.5 K above its start, its basis, and the time-weighted mean of `sensor.cave_outdoor_temperature` over it where that is configured and had a value for at least three quarters of it. Its rate is its minutes to the reach threshold less `dead_time`, divided by the kelvin from its start to the reach threshold: minutes per kelvin, computed when it is used, so that a changed `dead_time` or reach level applies to every warm-up. |
| P5 | **What is discarded.** A warm-up is no sample, and the first cause that applies, in this order, is kept (P9): `window`, a window of the room was open in it or in the 30 minutes before it (any entity of `windows` or `window_detection` `on`, read for the pre-heat also without `insights`, or the window pause in effect); `reason`, the room's reason became anything other than `comfort` or `preheat` before it ended, the end of its comfort period included; `comfort_changed`, the comfort temperature changed; `thermostat`, a thermostat of the room was `unresponsive`, `blocked` (as in the FRITZ!Box's holiday or summer mode, or with its key lock), `held`, `unavailable` or `missing` at any time in it; `temperature`, its basis changed, or the room's temperature was not known for more than 10 minutes of it; `stopped`, Home Assistant was stopped or still starting during it, or a reading of the room came before the one before it (a clock stepped back) or more than 2 hours after it (a clock that jumped forward, or a host that slept; P11); `home_mode`, the home mode was not `auto`; `heat_hours`, it began outside `heat_hours`; `no_heat_time`, it began because someone came home, inside a no-heat time that applies to the room (P6); `no_heat` (P6), judged only on a warm-up that none of the causes before it discards; `rate`, its rate is below 1 or above 240 minutes per kelvin, which no radiator under a room of this home explains. A room whose comfort periods are shorter than its warm-ups learns at first only from its quicker ones, and from all once pre-heat starts them earlier. A warm-up not reached within 4 hours under none of these causes is kept as `not_reached`: it counts for P8, not for P7. |
| P6 | **The boiler's night, learnt.** This is how the system finds the boiler's day without being told; it finds a night without heat, as the owner's home has. A room's usual first rise is the median of the minutes to their first rise of its samples that began at a comfort start, or at or after the end of a no-heat time that applies to it, so that no warm-up begun in the night moves it, and never less than `dead_time`, because a reading in steps of 0.5 K can take its first step within minutes; `dead_time` until it has had 3. When fewer than 3 of the samples the room keeps count for it, the last usual first rise taken from at least 3 stays, also across a restart (P11): a room that is pre-heated every morning keeps it after its samples from comfort starts have left its last 60, and a slow radiator is not taken for the boiler's night. A warm-up's heat arrival is the time every thermostat of the room confirmed the comfort target, plus its minutes to its first rise, less the room's usual first rise, rounded up to 5 minutes: when the radiators began to give heat, as near as the room can tell. A warm-up that a pre-heat began before the comfort start, and whose first rise came more than 20 minutes later than the room's usual first rise, is `no_heat`: the radiators gave no heat for a time. The time of day from `max_lead` before the comfort start it served (the earliest any pre-heat for that start could begin), rounded down to 5 minutes, to its heat arrival is the room's no-heat time; one such morning finds it, and each later `no_heat` warm-up sets its end to its own heat arrival. A room has one no-heat time: a `no_heat` warm-up whose time does not overlap it, such as one for a comfort start at another time of day, leaves it as it is, and so does one that would make it longer than `max_lead` and 4 hours together, the most that a pre-heat and its warm-up can show. The time of the last `no_heat` warm-up that did not overlap the room's is kept as the room's other time, which applies to nothing and is forgotten when a `no_heat` warm-up shows the room's time again. A later such warm-up, within 14 days, whose time overlaps the other time has shown it a second time: it takes the place of the room's no-heat time if that applies to nothing (an end at or after the comfort start shown on one morning only), was forgotten (below), or has not been shown by a `no_heat` warm-up for 28 days, because its probes rose in time or none came near it (a probe that rose in time shows heat, not the time), and the warm-up then sets its end as above; otherwise its time becomes the other time, and a second showing more than 14 days after the first starts over. So a time that one evening without heat showed before the boiler's night was found does not keep the room from learning the night for ever, a time that a late warm-up showed within 28 days gives way to none, and two odd evenings months apart move nothing. The room's samples that a pre-heat began inside it become `no_heat` as well and leave the model. An end at or after the comfort start takes effect only once a second morning has shown one: until then the room's no-heat time stays as it was, and when it had none, none applies, not even one cut at the comfort start, so that one odd morning cannot stop or shorten the pre-heat for a whole period. A warm-up that no earlier cause of P5 discards and whose first rise was not that late proves heat at its heat arrival: every no-heat time, a room's own and the home's, ends no later than the earliest heat arrival that any room taking part showed inside it since it was last shown, and is forgotten when that is at or before its start. The boiler is shared, a radiator is not: once at least two different rooms have no-heat times that overlap, the home has one, from the earliest of their starts to the earliest of their ends, taken from the most rooms whose times overlap one room's (at equal numbers the earliest), whatever the order of the rooms, ended earlier by heat arrivals as above, and it applies to every room that takes part, also to one that found none (a room on its thermostats' reading, whose first rise comes soon after the heat, loses too little to the night to find it). A room's own no-heat time applies only to that room, however many mornings showed it: a stuck valve pin or air in one radiator stops nothing in the other rooms, and their heat arrivals end the faulty room's time where the boiler did heat. Pre-heat does not start in a no-heat time that applies to the room but at its end (P2), except to probe it: since no pre-heat starts inside it, nothing else would show that the boiler now starts earlier. A no-heat time is probed by the first pre-heat, in any room it applies to, 14 days after a `no_heat` warm-up last showed it (the home's: the newest of the rooms' it comes from), and by the next one after a probe whose first rise was not late: that pre-heat may start up to 30 minutes before the end of the no-heat times that apply (anywhere in one shorter than 30 minutes, and never earlier than its start because of it), or at the start P2 computes when that is later, so that two faulty rooms cannot hold the home's no-heat time for longer than a probe takes. A probe that rises late is `no_heat`, sets the end as above, and the next probe comes 14 days later; one that does not, and whose heat arrival lies before the end, ends the time at its heat arrival, and the next morning probes again, so that a time that has grown too long shrinks by up to 30 minutes a morning; one whose heat arrival lies at or after the end shows the time again, and the next probe comes 14 days later. A probe costs at most 30 minutes of heating while the boiler gives none, and the model never sees it as a sample unless it rose in time. A pre-heat started in the boiler's night still warms the room no later than the plain schedule would. Pre-heats are what find and probe it: while `switch.cave_preheat` is off, nothing starts in the night. `sensor.cave_<room>_preheat` shows the no-heat times that apply to the room (`no_heat`) and the learned earliest useful start before the next comfort start (`earliest_start`). The owner is told when a no-heat time first applies to a room, with the time from which the radiators heat, and when that time has moved by 15 minutes or more since he was last told; one message names every room that a change concerns, so that the home's no-heat time arrives as one message, and the end moving by a 5-minute step at a probe is not notified (P9). `heat_hours`, where set, overrides: a warm-up that begins outside it is discarded before this rule looks at it, and no pre-heat starts outside it. |
| P7 | **The model, per room.** It is made from the room's samples on its current basis, of the last 60 the room keeps, none older than a year, each with its rate against the reach threshold now (P4). First, samples whose rate differs from the median rate by more than three times the scaled deviation are left out as outliers; the scaled deviation is 1.4826 times the median of the absolute differences from the median rate, and at least a tenth of the median rate and at least 1 minute per kelvin, so that a room with very even warm-ups does not throw out its good samples. The room's rate is the median rate of the samples that remain, at every outdoor temperature. The model is ready once at least `min_samples` (8) samples remain. Each sample notes whether the full target of section 5.13 was sent in it. A room with `full_warmup: true` uses all its samples, so it begins too early at first, never too late; one without uses only those without that note once they make a ready model, until then all, so that it does not begin too late for long after the key was taken out. |
| P8 | **Doubtful: the plain schedule.** A room whose model is not ready, or is doubtful, is not pre-heated: its comfort begins with its schedule, exactly as without this subsection, and its warm-ups go on being recorded. A model is doubtful while one of these holds: `scatter`, the scaled deviation of the samples that remain after the outliers (P7) is more than half their median (the warm-ups scatter too much to predict); `not_reached`, more than a third of the room's last 12 warm-ups that became a sample, an outlier or `not_reached` were `not_reached`; `late`, the room's last three pre-heats that started on time and whose warm-up became a sample each reached their reach threshold more than 30 minutes after the comfort start. A pre-heat started on time when it started at the minute P2 computed, with nothing of P3 holding it back, and with its lead not cut by `max_lead`, `heat_hours` or a no-heat time. `late` clears once at least 3 new samples have been added since it was set, which the plain schedule's warm-ups still bring every day. `low_level`: the room's shortfall (P4), before it is capped, is more than 1.0 K, so its radiators cannot bring it near its comfort temperature, or a FRITZ! thermostat with a room sensor needs its offset set (the Bluetooth guide, part 6); it clears when the shortfall is 1.0 K or less again. Each cause is checked every day. The model is ready again as soon as none holds. |
| P9 | **It says what it did.** While pre-heat runs, the room's reason, on `sensor.cave_<room>_reason` and in the attribute `reason` of `climate.cave_<room>`, is `preheat`. `sensor.cave_<room>_preheat` shows per room where the pre-heat stands, why, and what it did last (section 5.2): `learning` (fewer than `min_samples` samples), `doubtful` (P8, with the cause), `waiting` (ready, and no comfort start within `max_lead`, or one that needs no pre-heat or that P3 holds back, with the cause), `planned` (ready, a comfort start within `max_lead`, with the time it would start at the room's temperature now), `preheating`, or `off` while `switch.cave_preheat` is off, with what it would have done. Its attributes give the room's minutes per kelvin and how many samples they rest on, its reach level, its no-heat times, and the last warm-ups, each with its start, the comfort start, when it reached its reach threshold and how many minutes before or after the comfort start, its outdoor mean, and whether it became a sample or why not. Through `script.cave_notify` (section 6), with the id `cave_heating_preheat`, it tells once when a room's model becomes ready for the first time, with the lead it would take for the median rise of its samples; once when it becomes doubtful, with the cause (for `low_level` with the shortfall), also when it is doubtful as it first becomes ready: that is told then, and that it is ready once the doubt has gone; once when it is ready again; and when a no-heat time first applies to the room or the time from which the radiators heat has moved by 15 minutes or more since the owner was last told (P6), in one message for every room it concerns. Neither a single pre-heat nor a probe is notified. The sensor writes its state only when what it shows changes, `lead` aside, which moves with the room's temperature: its state, `because`, `start` rounded to 5 minutes, or what a warm-up that ended, a no-heat time or a changed model changes in the other attributes; a `start` that alone moves is written at most once every 5 minutes. So a `planned` start that moves with the room's temperature writes at most one state every 5 minutes, and none while it stays within the same 5 minutes. |
| P10 | **Switching it off.** `switch.cave_preheat`, in the dashboard's header and the app: off, nothing starts early in any room and one that runs ends, while warm-ups are still recorded and the sensors show what pre-heat would do, so that it can be watched before it acts. It is kept across restarts, and is off the first time it appears (the owner's decision 4 below). One room is left out with `preheat: false` in its entry of `heating.yaml`: it has no pre-heat sensor and records nothing, and what it had recorded is forgotten. A room whose `schedule` is not a `schedule` entity (an `input_boolean` or a `binary_sensor`, which have no `next_event`), or that has none, takes no part, because it has no comfort start to look ahead to; `preheat: true` on such a room is refused by `./cave apply`. A room without a `temperature_sensor` records its warm-ups on its thermostats' reading and shows its model, but is pre-heated only with `preheat: true` set explicitly in its entry; without it, it stays `waiting` with the cause `no_room_sensor` when a pre-heat would be due. That reading reaches the comfort temperature before the room's air does (above), so a pre-heat learnt on it starts later than the room needs, and a room should not act on it unless its owner chose so. Without the `preheat` block nothing of this subsection exists: no row, entity, recording or notification, and the stored warm-ups are forgotten; an applied file that cannot be read at a start forgets nothing. |
| P11 | **Across a restart and a reload.** The warm-ups each room keeps, its shortfalls of the last 7 days, its no-heat time with when it was last shown, the last day a `no_heat` warm-up showed it, when it is next probed and an end shown once at or after the comfort start, its other time (P6), the heat arrivals that can still end a no-heat time, its usual first rise (P6), whether `late` is set and the samples since, an override's hold (P3), when its comfort period began and when a window last closed (P4, P5), the state of `switch.cave_preheat`, the notifications already sent, and a pre-heat that runs, with its comfort start, are kept in the state file: what changes them at once, the running day's counting at least every hour. What the state file holds that cannot be read, or cannot be real (a date outside the years 2000 to 2999, a temperature outside −50 to 100 °C, and of what matters only near the start a window that closed, a comfort period that began or a pre-heat that started after the start), is left out, a value or a warm-up at a time, and a room whose state cannot be read at all learns again; a warm-up that began after the start is kept, because a server without a clock battery can start Home Assistant before its time is synced, and the rooms' warm-ups must not go with a clock that is behind, and a reading from before a warm-up's start records nothing in it. Time counts only between two readings of a room at most 2 hours apart: the controller reads every room at least once an hour (at the state file's checkpoint), also in a quiet comfort period that brings no other reading, so a longer gap is a clock that jumped forward, as it does when it is synced after such a start, or a host that slept, and counting it would count days or years at the last reading as settled comfort (P4). Such a gap counts nothing towards the day's shortfall, and neither does a reading before the room's last one, a clock stepped back; at either the room's comfort period counts as begun at that reading, no warm-up begins at it, a warm-up that runs is discarded as `stopped` (P5), because its steps would be timed against a clock that jumped, and the last warm-up records no more steps (P4). A known limit: a step back is seen only when a reading falls inside the time stepped back, after the room's last reading by the clock before the step, so a quiet room may count less than it was in comfort, and a warm-up read more sparsely than the step can still give a sample that is too fast; closing that needs a clock that never goes back (a monotonic clock), which the readings do not carry. A reading on a day before the one the room is counting, a clock behind at a start or stepped back over midnight, counts nothing and completes no day: the day being counted completes once, at the first reading or daily check on a later day, with all its settled time, and does not count twice among the last 7. A clock that stays behind that day for a day (24 hours by itself, from the first reading behind it, or from a further step back) is taken as right: the day being counted completes, and the clock's day counts from then on, so a clock that was ahead and is set right stops the counting for a day, not until it reaches that day again. The controller's checkpoint is taken again at the first evaluation that finds it after the clock, a step back, so the hourly reading of every room goes on an hour after the time the clock shows, not an hour after a time it reaches again only later; Home Assistant's own timer waits for the clock, so in a home quiet after a step back that evaluation is the next one anything else brings. After a restart the time Home Assistant was down counts nothing either: the first reading counts nothing back, the day of the stop completes with what it had counted, and a comfort period that ran at the stop and still runs counts from its start, because the thermostats keep the target they last had. None of this stops the heating, and neither does any part of the pre-heat that fails: the room then follows its plain schedule. A pre-heat that ran at a stop runs on after the start if its comfort start still lies ahead and P3 does not end it; a warm-up that ran at a stop is discarded (P5). Nothing is sent before Home Assistant has finished starting. A reload keeps the warm-ups of the rooms that stay; a room whose `temperature_sensor` or thermostats change, a room sensor added included, forgets its warm-ups and no-heat times, because another sensor or radiator warms differently, and starts learning again on the new basis; changed values of the `preheat` block keep them. |
| P12 | **Nothing new leaves the home (R1).** The pre-heat reads only states that Home Assistant holds, and sends only the comfort target to the room's own thermostats, earlier. It asks no forecast, does not make Met.no be asked more often, and works without the internet and without an outdoor temperature. The warm-ups stay in the state file and in every backup, and in the integration's diagnostics, which are downloaded locally and leave out the moments of the warm-ups, why one was discarded (but for a cause that lies with a device, Home Assistant or the file), the days of the no-heat times and their probes, and since when a room is in comfort. |

**What it costs.** A pre-heat moves heating hours from the comfort period to the time just before it, and adds the hours in which a room at eco would have warmed anyway.
The costs (section 15.7) count the reason `preheat` as wanted on, at its target, as they count `comfort`; the insights (section 5.8, I1) count it as wanted on.
`max_lead` bounds the hours a day can gain, and `switch.cave_preheat` off shows, before it acts, how early it would have started.

**Configuration and entities.** Sections 5.1 and 5.2 hold them as the contract; this is their summary.

| Key in `heating.yaml` | Meaning |
|---|---|
| `preheat` | Optional; without it nothing of this subsection exists. `max_lead` (`"02:00:00"`, from 15 minutes to 4 hours), `dead_time` (`"00:15:00"`, up to 1 hour), `margin` (`"00:10:00"`, up to 1 hour), `min_rise` (1.0 K, from 0.5 to 5), `min_samples` (8, from 3 to 30), `heat_hours` (optional, `"HH:MM-HH:MM"` in local time, the start before the end: when the building's boiler heats, an override of what P6 learns). `preheat: {}` takes every default. |
| Per room, `preheat` | Optional. `false` leaves the room out. Unset, a room whose `schedule` is a `schedule` entity takes part, and is pre-heated if it has a `temperature_sensor`; one without a room sensor learns and shows, and is pre-heated only with `preheat: true` (P10). |
| Per room, `window_detection` | As in section 5.1, and allowed with `preheat` as with `insights`: the pre-heat reads it too (P5). |
| `timing:` `preheat_check` | 5 minutes, at least 10 seconds (P2). |

| Entity | Purpose |
|---|---|
| `switch.cave_preheat` | Exists while `preheat` is configured. On: pre-heat may start early. Off: it learns and shows, and starts nothing early (P10). Kept across restarts, off the first time it appears. Unique ID `home_preheat`. |
| `sensor.cave_<room>_preheat` | Per room that takes part: `learning`, `doubtful`, `waiting`, `planned`, `preheating` or `off` (P9). Attributes `basis`, `samples` (how many the model uses), `minutes_per_kelvin` (or none), `reach_level` (P4), `no_heat` (the room's no-heat times, each `"HH:MM-HH:MM"`), `earliest_start` (the learned earliest useful start before the next comfort start, or none), `next_comfort` (the comfort start, or none), `start` (when pre-heat starts or started for it, or none), `lead` (minutes, or none), `because` (for `doubtful` one of `scatter`, `not_reached`, `late` and `low_level`; for `waiting` with a comfort start within `max_lead` one of `warm`, `away`, `summer`, `room_off`, `hand`, `heat_hours`, `no_heat`, `no_temperature`, `basis` and `no_room_sensor`; otherwise none) and `warmups` (the last 14 warm-ups, oldest first, each `start`, `comfort_start`, `reached` or none, `minutes`, `late` in minutes, negative when early, `outdoor` or none, `basis`, and `result`: `sample`, `outlier`, `not_reached` or the cause of P5 it was discarded for). `lead`, `minutes_per_kelvin` and `warmups` are not recorded by the recorder; `start` is, rounded to 5 minutes, and the entity writes a state only when what it shows changes, `lead` aside, and a `start` that alone moves at most once every 5 minutes (P9). |
| `sensor.cave_<room>_reason`, `climate.cave_<room>` attribute `reason` | The new reason `preheat` (P1). |

**Why in `cave_heating`, and not an automation.** Pre-heat changes a room's target, which only the controller may do (section 5.6, one brain), and it has to give way to every row above it in the decision table, which the controller evaluates; an automation that raised the target would be a hand change, an override that outlives the pre-heat.
The warm-ups, their discard rules and the robust statistics are arithmetic over simulated days, which belongs in a pure module tested in simulated time, as `summer.py` and `insights.py` are.
The cost is a contract change of sections 5.1 and 5.2, additive and optional: a `heating.yaml` without `preheat` behaves exactly as before, and the heating's tests pass unchanged.

**Testing like the heating.** P1 to P12 are tested in a pure module beside `insights.py` with simulated time, clock changes included.
The model is tested against the simulator's room model (section 8), extended by work package 38 with what real valves and this home have: a valve with integral action, which brings the reading it regulates on to its target; a FRITZ! thermostat that regulates on its own reading next to the radiator, beside a separate room sensor; a radiator that warms after a delay, and one that gives no heat on chosen mornings, as with a stuck valve pin; and a boiler with no heat at night.
Run through synthetic January weeks in simulated time, with the rooms of one home side by side so that the home's no-heat time is tested too, the tests know the truth and measure how late or early each room reaches its reach threshold, with `heat_hours` and without; the numbers in work package 38's acceptance come from running such a model.
In Home Assistant the pre-heat runs on the FRITZ! home of work package 18, with its fake FRITZ!Box and fake time.
End to end, the demo shows its entities.

**What the owner decided** (6 December 2026), so that these are no longer defaults but answers:

1. **How early at most.** `max_lead` stays at 2 hours: for the living room's 06:00, pre-heat starts at 04:00 at the earliest.
2. **The bedroom stays cool.** It takes no part: its entry in `heating.yaml` has `preheat: false`, and the example for this home in the pairing guide shows it so.
3. **The boiler's day is learnt, not entered.** The owner does not know when the landlord's boiler ends its night setback, and expects the system to see it from the heating's own data.
   P6 is how: a warm-up that hardly moves at first marks a no-heat time, whose end is the room's learned earliest useful start, shown on the room's pre-heat sensor and notified when it is found and when it moves by 15 minutes or more; a pre-heat tries a little earlier every 14 days, so that a boiler that starts earlier is noticed.
   `heat_hours` stays an optional override, unset in this home.
   As an optional tip, the integration's README says how to read the boiler's day off a test morning: the living room set to comfort by hand at 03:00, and the time its temperature first rises clearly found in Home Assistant's history.
4. **Watch first.** `switch.cave_preheat` is off when it first appears; the rooms learn and show when they would have started, and the owner switches it on when that looks right.
5. **Room sensors first.** The owner adds room sensors (Bluetooth, work package 36) later, before pre-heat acts.
   In this home pre-heat is therefore switched on only for rooms with a room sensor: a room without one learns and shows, and is pre-heated only with `preheat: true`, which this home does not set (P10).
   Warm-ups learnt on a thermostat's reading are forgotten when the room's sensor is added, and the room learns again on the sensor (P11).
6. **Build it now.** In the owner's words, "Start learning pre heating now": work package 38 is built in December 2026, right after this plan is approved, with `switch.cave_preheat` off, so that the rooms start learning at once and each room with a room sensor learns on it from the day the sensor is added.

Nothing of this subsection is open.

### 5.10 Window-open reminder

Planned on 6 December 2026 at the owner's request and built by work package 39. The owner decided its points on the same day (below).
The owner airs both bathrooms by opening their windows, and wants to be reminded when a window stays open too long while it is cold, so that a forgotten tilted window does not cool a room for hours.
Before it, the only window notification was "Window left open" of the notification package (section 6): it comes once, after a room's window pause has lasted 30 minutes, whatever the weather, and so only in a room with a window contact.
The owner's home has none, and his main bathroom has no radiator thermostat, so it is not a room of `heating.yaml` at all.
His FRITZ!Smart Thermo 302 thermostats guess an open window from a falling temperature, and that guess pauses nothing in `cave_heating` and notifies nothing (section 5.8, I2).

**Why window contacts, and not the thermostats' guesses.** What a FRITZ! thermostat's window detection tells was verified in Home Assistant's FRITZ!SmartHome integration at 2026.11.3, with `pyfritzhome` 0.6.21, read at its source on 6 December 2026 (both unchanged at the pinned 2026.12.4), and in AVM's knowledge base article 3391, read on the same day (section 16):

- The integration gives each thermostat a binary sensor with the key `window_open`, named "Open window detected" ("Offenes Fenster erkannt" in German), so `binary_sensor.<thermostat>_open_window_detected`, with no device class and the unique ID `<AIN>_window_open`.
  It is `on` while the FRITZ!Box reports the thermostat's window mode (`windowopenactiv` 1), `off` when it reports 0, and unavailable while the box reports the thermostat as not present.
  The box is polled every 30 seconds.
- The box also reports when the window mode will end (`windowopenactiveendtime`); `pyfritzhome` reads it into `window_open_endtime`, and Home Assistant shows it nowhere: not as an attribute of the binary sensor or the climate entity, and not as an entity.
- The thermostat starts its window mode when it measures a fall of 1.1 K within 2 minutes (0.7 or 1.9 K at the other two sensitivities), closes its valve, keeps it closed for the time set in the box (1 to 120 minutes, 10 when new), and then behaves as usual.
  A press of the window button on the thermostat ends the mode early, or starts it by hand.
  The article says nothing of the mode ending when the window is closed, nor of a second detection while the window stays open.

So the detection's start says, as near as the thermostat can tell, that a window was opened wide, and its end is the end of a timer, not the window being closed: when the window mode's time is over, the thermostat opens its valve again whether the window is closed or not, and nothing in Home Assistant shows whether it is still open.
A window opened only a little, or tilted, cools the room slowly and may never make the fall the detection needs.
A reminder from the detection alone can therefore only ask, once, whether a window opened at 07:12 is still open; the review of this plan estimated from the owner's airings, a few minutes each, that 95 % or more of such reminders would come after a window that had been closed in time, and the main bathroom, without a thermostat, would get none.
The owner therefore chose window contacts (decision 1 below); the detection's reminder stays specified (W4), off unless `detection: true`.

**The contact: Shelly BLU Door/Window.** One per bathroom window, model SBDW-002C, a battery contact (CR2032) that sends BTHome over Bluetooth, received by the server's Bluetooth as the room sensors of work package 36 are.
Verified on 6 December 2026 in Home Assistant's BTHome integration at the pinned 2026.11.3, its library `bthome-ble` 3.25.0 (read from its published wheel) and `habluetooth` 7.1.2, and in Shelly's documentation of the device (section 16):

- `bthome-ble` recognises the advertised name `SBDW-002C` as "Shelly BLU Door/Window", and names the device "Shelly BLU Door/Window" followed by the last four hexadecimal digits of its address.
- The device sends its window state (BTHome object 0x2D, 1 open, 0 closed), the rotation (0x3F, in degrees from the closed position, in steps of 0.1, measured two seconds after it opens and sent when not zero), the illuminance (0x05), the battery (0x01, percent) and its button (0x3A).
  An opening is sent at once.
  In beacon mode it also sends its last state periodically; Shelly's documentation gives no interval.
  Its payload can be encrypted, set up in Shelly's app; the documentation does not say whether that is on when new.
- Home Assistant makes of the window state a binary sensor of the device class `window`, named after the class, so `binary_sensor.<device>_window`, `on` while open; of the rotation a sensor "Rotation" in °, of the battery a sensor in percent, and of the illuminance one in lux.
  For an encrypted device its form asks for the 32-character key.
- A device whose advertisements carry BTHome's sleepy flag (it sends only when something changes) is never shown unavailable.
  Any other is shown unavailable once nothing has been heard from it for longer than the advertising interval Home Assistant has learnt for it (after 16 advertisements) plus 5 seconds, or for 15 minutes before it has learnt one.
  So the contact's beacon mode is to be on; whether it sets the sleepy flag is for the hardware acceptance checklist.
  If it does, Home Assistant never shows it unavailable: a flat battery or a contact out of range while its window is open then gives three reminders and silence, with no "Device unavailable" and, in a room without a thermostat, no problem sensor.
  The notification package's "Low battery", from the contact's battery sensor at 20 %, warns before the battery is flat; nothing tells of lost range.

The reminder does not use the rotation: what it reads for a tilted window and for one turned wide open is not confirmed, and the reminder is the same for both.
Not confirmed either: the battery's life, the range from the bathrooms to the server, and how often beacon mode sends; all three are on the hardware acceptance checklist.
The contact also goes under the room's `windows:` where the room has a thermostat, so that the window pause, which today only the thermostat's own valve closing stands in for, becomes exact (section 5.3); a Bluetooth contact that falls silent is handled as any contact (section 5.4).
The price of an exact pause: on every airing the controller sends the FRITZ! thermostat the off and heat commands of section 5.5, each taking minutes over the FRITZ!Box.

**Rooms without a thermostat.** A room of `heating.yaml` needs a thermostat (section 5.1).
A room that has a window to remind of and no thermostat, as the owner's main bathroom, is listed under `other_rooms` of the `window_reminder:` block, with an `id` (an ASCII slug, as a room's, and not one of the rooms' ids), a `name` for the messages, and its `windows`.
Such a room gets reminders and nothing else: no entity, no window pause, no card.
A contact named there that Home Assistant does not have gets the repair notice of a room's missing entity (section 5.4), since such a room has no problem sensor that would tell of it.
In the owner's home:

```yaml
window_reminder:
  other_rooms:
    - id: main_bathroom
      name: Badezimmer
      windows:
        - binary_sensor.badezimmer_fenster_window
rooms:
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    windows:
      - binary_sensor.bad_fenster_window
```

So both bathrooms are covered, from their contacts. The rooms with a thermostat and no contact get no reminder while `detection` and `guess` (below) are off.

**The rules.** Values in `code font` are keys of the `window_reminder:` block, with the defaults given. "A room" below is a room of `heating.yaml` or an entry of `other_rooms`.

| ID | Rule |
|---|---|
| W1 | **Sources.** A room's reminder reads its window contacts (`windows`) when it has any. Only a room of `heating.yaml` without contacts reads its `window_detection`, and only with `detection: true`: next to a contact, a thermostat's guess adds nothing. With `guess: true`, a room without contacts that has a `temperature_sensor` and a `humidity_sensor` is guessed for from them instead, and reads no `window_detection` (W13). A room with none of these, or with `window_reminder: false` in its entry, gets no reminder. |
| W2 | **An opening, from contacts.** It begins when one of the room's contacts turns `on` while none was `on`; also from unavailable or unknown, when that contact's last available state was `off`, because a Bluetooth or FRITZ! contact can drop out for a moment. It ends when all are `off`. While one is `on` the window is open; while none is `on` and one is unavailable, unknown or missing, it is not known, and the opening goes on: a reminder that falls due meanwhile waits, goes out when a contact of the room is `on` again and W5 lets it through, and is dropped when the opening ends first (a contact that went silent is reported as a device unavailable, unless it is sleepy (above), and through the room's problem sensor when it is a room of `heating.yaml`, section 5.4). Its times count from the contact, not from the window pause, which starts after the room's open delay. After a start, W9 decides. |
| W3 | **Reminders from contacts.** The first is due `delay` (20 minutes) after the opening began, each next one `repeat_every` (30 minutes) after the last one sent. Only reminders sent count: at most 1 + `repeats` (2), so three for one opening, the last saying that it is the last. A reminder that is due but held back (W2, W5) waits, and goes out at once when nothing holds it any more; the next is then due `repeat_every` after it. For a room that the note of section 5.18 named, the next reminder is due at the earliest `repeat_every` after the note (J9); it counts as before. After the third, nothing more until the window has been closed and opened again. When the opening ends, its notification is removed from the UI, and from the phone app as W8 says; the closing is not pushed, as no recovery is (section 6). Times are real minutes: an opening at 01:50 on the day the clocks go forward reminds 20 minutes later, at 03:10, and says "since 01:50". |
| W4 | **A reminder from the thermostat's detection,** only with `detection: true`. In a room of `heating.yaml` without contacts, a `window_detection` entity that changes to `on` from `off`, or from unavailable or unknown when its last available state was `off`, begins a detected opening, unless one of the room's is already waiting for its reminder; the first state after a start begins nothing. Its one reminder comes `delay` after the detection began, whether the detection still runs then or not, and asks rather than states (W8). It has no repeats and no end: it stays in the UI until it is dismissed or the room's next replaces it. |
| W4a | **The room sensor says closed.** A detected opening in a room whose `temperature_sensor` is fresh (section 5.4) sends no reminder when the sensor's reading, at the reminder's time, is at least 0.5 K above the lowest it showed since the detection began: the room warms again, so its window is closed. Without a room sensor, or with one that is stale or has no reading, the reminder is sent, as section 5.4 fails warm. |
| W5 | **Only when it matters.** A reminder is sent only while the outdoor temperature of section 5.7, `sensor.cave_outdoor_temperature`, is below `colder_than` (15.0 °C, the heating limit that section 5.7 cites), or has no value, or `outdoor_temperature` is not configured: without it every day counts as cold, because a reminder too many costs a glance and one too few a night's heat (section 5.4 fails warm for the same reason). None at all while the home mode is `off` (summer, by hand or by the summer mode), while the room is a room of `heating.yaml` switched `off`, which is how to air a room for a long time without being reminded, or while `switch.cave_window_reminder` is off. A reminder from contacts that falls due while one of these holds is not sent and not counted: it waits, and goes out at once when none holds any more and the opening still goes on, the next `repeat_every` after it (W3). So an opening that began on a mild afternoon still reminds when the evening turns cold, and an outdoor temperature that crosses `colder_than` back and forth sends no more than three. A detected opening whose one reminder falls due while one of these holds is dropped. |
| W6 | **Nobody home, and leaving.** Presence changes no reminder: they come as when someone is home, so that someone can be asked to close the window, and W3 bounds them. When the home becomes away (presence reports nobody home for longer than the away delay, or the home mode is set to `away`), one message names every room with a contact `on` now for which W5 lets reminders through, with since when (`on_leaving`, `true`), once per time the home becomes away. Rooms with the thermostat's detection only are not named: their one reminder has already said all that the detection knows. While `heating.yaml` has a `leaving_note:` block, this message is not sent, whatever `on_leaving` says and also with the note's switch off: the note of section 5.18 takes its place (J9). While guest mode is on the home does not become away, so the message does not come (section 5.19). |
| W7 | **Restarts and the UI.** Home Assistant keeps persistent notifications in memory only, so a restart empties the UI. At the start, each opening that W9 keeps and that has had a reminder shows its last reminder again, in the UI only (`script.cave_notify` with `copy: false`), as the notification package does with what it had reported (section 6). |
| W8 | **What it says.** Through `script.cave_notify` (section 6), or as a persistent notification while that script does not exist, with the title "Window open" ("Fenster offen"), in the language of the message setting (4.5; the texts given here are the English ones, and a notification shown again keeps the title and text it was sent with), naming the room by its `name` and the times in local time. One notification per room, with the id `cave_heating_window_<room id>`, which each repeat replaces in the UI and sends to the phone again; one room's opening says nothing of another's, whose times differ. The ids of the rooms and of `other_rooms` are distinct. The leaving message is one for all rooms, with the id `cave_heating_windows_away`, which no room's id can make. The texts, with the outdoor clause left out while there is no outdoor temperature: from contacts, "Bad: a window has been open for 20 minutes, since 07:12, and it is 3 °C outside. Close it once the room is aired.", the last adding "This is the last reminder until it has been closed.", and for an opening begun at a start (W9), whose real start is not known, "Bad: a window has been open since at least 07:12, when Home Assistant started, and it is 3 °C outside. Close it once the room is aired."; from the detection, "Bad: the thermostat noticed an open window at 07:12, 20 minutes ago, and it is 3 °C outside. It cannot tell whether the window has been closed since: if it is still open, close it."; on leaving, "A window is still open: Badezimmer since 07:12, Bad since 09:40." The id goes to `script.cave_notify` as its `tag` too (section 6), so that on the Home Assistant app a repeat replaces the last one on the phone as well. A removal of a room's notification (W3, W15, W17, W20, a reload or the block removed) goes through `script.cave_notify_clear` with the id as `notification_id` and `tag`, which removes it from the phone app too, when a notification of the room was sent since `cave_heating` was set up, one shown again by W7 included, since its copy reached the phone before the restart, and a kept opening's reminder even when its window was closed while `cave_heating` was stopped; otherwise, and while that script does not exist, the notification is removed from the UI only, so that a window closed before its first reminder sends the phone nothing. A clear shows nothing: the closing is still not pushed. With `tv.yaml` and its `notify`, the reminders of W3 and W4 and the notice of a guess (W16) are also shown on the TV (section 23, F14). |
| W9 | **Across a restart and a reload.** Each room's opening (its start, the reminders sent and the next one's time, and the last reminder's text), a detected opening waiting for its reminder with the lowest reading of W4a, each contact's last available state, and whether the leaving message was sent for the present time away are kept in the state file. The diagnostics download leaves the openings out. Nothing is sent before Home Assistant has finished starting. A kept moment stored by a clock that was ahead does not hold a reminder back (as in section 5.5, start-up): an opening's or a detected opening's start more than a minute ahead counts as now (an opening's as begun at the start, "since at least", with its first reminder `delay` after it if none was sent), and a next reminder due further ahead than the longest of `delay`, `repeat_every` and the 15 minutes of "Remind me in 15 min" (W12), and a minute, is due at that bound, with a warning in the log. At the start, a kept opening goes on while a contact of the room is `on`, and ends when all are `off`; a contact `on` without a kept opening begins one at the start. The time Home Assistant was stopped holds reminders back as W2 and W5 do: a reminder from contacts that fell due meanwhile goes out once at the start if a contact of the room is `on` and W5 lets it through, and the next is due `repeat_every` after it; one from the detection that fell due meanwhile is dropped, because it would say less than it did. A reload keeps the openings of the rooms whose sources stay; a room that loses its last source, is removed from `other_rooms`, or gets `window_reminder: false` loses its opening and its notification in the UI. A file without `window_reminder` removes the switch, every opening and their notifications; an applied file that cannot be read at a start forgets nothing. |
| W10 | **One window notification, not two.** `switch.cave_window_reminder` has the attribute `rooms`, the ids of the rooms of `heating.yaml` that the reminder covers from contacts or the thermostats' detection (W1); a room the guess covers is not among them, since it has no contact whose window pause "Window left open" could follow (W16). While the switch is `on` or `off`, the notification package's "Window left open" leaves out those rooms, so that a room with a contact is not told twice; it keeps every other room, among them one with `window_reminder: false`. While the switch is unavailable or does not exist (no `window_reminder`, or `cave_heating` failed to load), "Window left open" works as before for every room. |
| W11 | **It changes nothing.** The reminder sends no command to a thermostat and changes no room, mode or schedule. Nothing new leaves the home (R1): a push to the phone travels as every notification's does (section 7), and the contact's Bluetooth is received on the server only. |
| W12 | **Buttons on the phone** (work package 41, 7 December 2026, at the owner's request). A reminder from contacts carries two buttons for the Home Assistant phone app (section 6): "Remind me in 15 min" and "Stop reminding"; the last of an opening's reminders only the first, since nothing is left to stop. "Remind me in 15 min" makes the room's next reminder due 15 minutes after the press, sooner or later than `repeat_every` would; pressed on the last reminder it brings one more, which says it is the last and offers the button again. "Stop reminding" sends no more reminders for this opening; the next opening reminds as usual. The later press wins. Everything else holds as before: a reminder asked for waits while W2 or W5 holds it back, the closing removes the notification, and the leaving message (W6) still names a room whose reminders were stopped, because it is not a reminder of the room but the last chance to close it. Each button names its room and opening (section 5.2), so a press of an earlier opening's button, a press after the closing or before the opening's first reminder, of a room the reminder no longer covers, without `window_reminder`, and any other app's action change nothing. A press is kept in the state file with the opening (W9), so it holds across a restart. The detection's reminder (W4), the leaving message and a reminder shown again after a start (W7) carry no button. The buttons only change when the reminder speaks: no button switches a room, the heating or a window pause. Any phone registered with the Home Assistant app, by any user of this Home Assistant, can fire the event; the most it can do is snooze or stop the reminders of a window open now, after the first of them, as the cost reminders' buttons answer only a request that was sent (section 15.3). |

**Configuration and entities.** Sections 5.1 and 5.2 hold them as the contract; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `window_reminder` | Optional; without it nothing of this subsection exists, and "Window left open" of the notification package stays as it is. `delay` (`"00:20:00"`), `repeat_every` (`"00:30:00"`), both from 10 seconds, so that the demo can use seconds, to 4 hours; `repeats` (2, from 0 to 5); `colder_than` (15.0 °C, from −30 to 40); `detection` (`false`); `on_leaving` (`true`); `other_rooms` (none); the guess's `guess` (`false`), `guess_fall`, `guess_within`, `guess_recover`, `guess_baseline`, `guess_below`, `guess_deep`, `guess_shared` and `guess_shared_hold` (below, "A guess from the room sensor"). `window_reminder: {}` takes every default. |
| `window_reminder` › `other_rooms` | Optional: rooms without a thermostat that get reminders only, each with `id` (an ASCII slug, distinct from every room's and from each other's), `name` and `windows` (one entity or a list of `binary_sensor` or `input_boolean` entities, none listed elsewhere in the file). |
| Per room, `window_reminder` | Optional. `false` leaves the room out, its guess included. |
| Per room, `window_detection` | As in section 5.1, and allowed with `window_reminder` as with `insights`. |

| Entity | Purpose |
|---|---|
| `switch.cave_window_reminder` | Exists while `window_reminder` is configured. Off: no reminder, no leaving message and no notification of the guess (W16), and, by W10, no "Window left open" for the rooms it covers. Kept across restarts, and on the first time it appears: unlike the pre-heat's switch (section 5.9), which starts off so that the owner can watch what it would do to the heating first, the reminder acts on nothing in the home but a message the owner asked for. Attribute `rooms` (W10). Unique ID `home_window_reminder`; named in English and German. Shown in the header of the heating dashboard. |

**Switching it off.** For everything, `switch.cave_window_reminder`, from the dashboard or the app; for one room, `window_reminder: false` in its entry, or its entry removed from `other_rooms`; for one long airing, the room switched `off` on the dashboard, which also ends a boost, an override and a pre-heat that runs (sections 5.3 and 5.9), so that the room returns to its schedule when it is switched on again.
A reminder that falls due while the room is switched off waits (W5): when the room is switched on again and the window is still open, it goes out at once, so a window left open after a long airing is still told.
Removing the block brings back "Window left open" as it was.

**Why in `cave_heating`, and not in the notification package.** The reminder needs each room's contacts and `window_detection` from the applied `heating.yaml`, whether the room is switched off, the home mode, presence after the away delay, the outdoor temperature and the room sensor's freshness, which `cave_heating` has; it already notifies through `script.cave_notify` and keeps a state file.
The package's sensors announce a condition once and remove it when it ends, which fits neither three reminders spaced in time nor a reminder for a detection that has already ended, and they do not know which entities are a room's.
The times, repeats and restarts are arithmetic over simulated time, which belongs in a pure module tested in simulated time, as `insights.py` is.
The cost is a contract change of sections 5.1 and 5.2, additive and optional: a `heating.yaml` without `window_reminder` behaves exactly as before.

**Testing like the heating.** W1 to W11 are tested in a pure module with simulated time, a clock change included.
In Home Assistant, on the FRITZ! home of work package 18 with its fake FRITZ!Box and fake time: a stand-in for the Bluetooth contact, a binary sensor of the class `window` that the test sets to `on`, `off` and unavailable, in a room with a thermostat and in an entry of `other_rooms`; a FRITZ!Smart Control 350 of work package 19 as a second kind of contact; and, with `detection: true`, the thermostat's own window mode started through the fake box.
The package's tests show "Window left open" with the switch `on`, `off` and unavailable.
The real contact, its Bluetooth and its beacon are for the hardware acceptance checklist, as the room sensors of work package 36 are.

**What the owner decided** (6 December 2026), so that these are no longer defaults but answers:

1. **Contacts.** One Shelly BLU Door/Window per bathroom window, received by the server's Bluetooth as the room sensors of work package 36 are; contacts are the reminder's source.
   The guest bathroom's goes under its room's `windows:`, which makes its window pause exact too; the main bathroom, without a thermostat, is an entry of `other_rooms`.
2. **The thermostats' guesses.** First accepted, then, with the review's estimate of 95 % or more false reminders and the main bathroom not covered, left off: `detection` is `false` by default, and W4 and W4a stay specified for a home that turns it on.
3. **When and how often.** The first reminder 20 minutes after the window was opened, then every 30 minutes, at most three for one opening.
4. **No quiet hours.** A window forgotten at bedtime is the case that costs the most, and the phone's own do-not-disturb keeps the night quiet.
5. **A message when leaving.** Yes, one message when the home becomes away while a contact shows a window open (W6).

Nothing of this subsection is open.

**A guess from the room sensor** (planned on 12 December 2026 at the owner's request, and planned again on 16 December 2026 from the home's recorded airings, with the owner's decisions of that day; built by work package 56 in December 2026, in the pure module `window_guess.py` beside the reminder's).
Since 12 December 2026 the owner has a Bluetooth room sensor in five rooms (work package 36, section 5.1) and a contact on none of his eleven windows.
A contact serves one window and costs about €20; a room sensor costs about €11 and already gives its room the temperature, the humidity, the correction of section 5.13 and the mould guard of section 5.12. In the cold half of the year the outdoor air holds less water than a heated room's: an open window lowers the room air's water content, its dew point, whatever the radiator does to the temperature, and once the window is closed the room's own moisture (people, water, the walls) lifts it again.
So the room sensor can stand in for a contact as a guess that asks rather than states.
It differs from the thermostat's detection (W4), which measures the temperature on the radiator and ends on a timer: the room sensor keeps reading after the fall.
In a first stage the guess only tells: one notification that a window may be open, removed when the guess sees the window closed.
Its rules continue the reminder's, W13 to W20; where they change an earlier rule they say so, and W1 and W10, the row of `switch.cave_window_reminder` in section 5.2 and the keys of section 5.1 include them.

**Why the humidity, and not the temperature** (the owner's decision of 16 December 2026, from the recordings).
The owner recorded 18 events in his home: tilted windows, windows left open for 50 minutes or more, wide-open airings, a door to a cold room, a draught from another room's window, two showers followed by a tilted window, changes to eco and a room cooling with its window shut.
The rule planned before them, a fall of the temperature by 1.0 K within 10 minutes, begins nothing in any of them, not even in the wide-open airings: the radiator heats against the window, and the temperature at the sensor fell by at most 0.1 K in every tilted window shorter than an hour and every wide-open airing, while the dew point fell steadily and turned up again within minutes of the closing.
The analysis, its table per event and how much room its defaults leave are in [the review of the recordings](reviews/window-guess-recordings.md).

| ID | Rule |
|---|---|
| W13 | **Sources, amending W1.** With `guess: true` in the `window_reminder:` block, a room's sources are, in this order: its contacts; else its room sensor's guess; else, with `detection: true`, its thermostat's detection (W4). A room of `heating.yaml` or of `watched_rooms` with both a `temperature_sensor` and a `humidity_sensor` and no contact is guessed for, unless its entry says `window_reminder: false`. A watched room's entry may carry that key whenever the `window_reminder:` block exists; it governs only the guess. A contact always wins: a room with one under its `windows:`, or a watched room with an entry of `other_rooms` of its id, is never guessed for, also while the contact is unavailable. A room without a humidity sensor is not guessed for, and an entry of `other_rooms` without a watched room of its id has no sensor and nothing to guess from. |
| W14 | **The dew point and its median.** The module takes each state of the room's two sensors with the time Home Assistant stamped it, in UTC; a state stamped earlier than the one before it (a clock stepped back) is taken as held from the earlier one's time, so that no time held is negative. Each change of either sensor's state gives the room's dew point from the latest temperature and humidity, with the Magnus formula of the mould guard (section 5.12, M4), while both readings are known by the rule of M2; it is held until the next change. A reading that is not known (unavailable, unknown or out of range) for less than 10 minutes is a short gap: the dew point held before it is taken as held through it, as W2 holds a contact's last state, and nothing begins anew. A reading not known for 10 minutes or more is a break (W17). The median at a moment t is taken over the dew points held within [t − 5 minutes, t] and after the history's beginning (W14a): each is weighted by the part of its holding that lies in that span, and the median is the lowest dew point whose weight, with that of all lower ones, reaches half of the total weight. So a burst of a minute or two (a person at the sensor, steam through a door) does not count. It is evaluated at each change of either sensor and once a minute; the medians of these evaluations are the ones W14a takes its highest value from and W15 its lowest. |
| W14a | **An opening begins** at a moment t when the median is at least `guess_fall` (1.1 K) below its highest value within [t − `guess_within` (90 minutes), t], counting only medians since the reference's beginning, and the room has no guessed opening. What begins anew: after a guessed closing, only the reference, at the closing, while the median keeps its readings, so a new guess needs no fresh 5 minutes; at a start of Home Assistant, at a reload that gives the room the guess or other sensors, and at a break's end (W17), both the history and the reference: the median counts only readings from then on, and no opening begins before it holds 5 minutes of them; the medians of those first 5 minutes count toward the highest value. A reload that keeps the room's guess and its two sensors begins nothing anew. The highest value is the level before the fall; the moment it was held is the last moment within the span at which the median had it, that is the last evaluation of W14 at which it had it. |
| W14b | **A door is not a window** (work package 67). An opening of W14a begins only if, at the moment t, the median is also at least `guess_below` (0.3 K) below the lowest median within [t₀ − `guess_baseline` (2 hours), t₀], where t₀ is the moment its highest value was last held (the "level before the rise"; the highest value itself counts, so without a rise before it this is that value), or has fallen at least `guess_deep` (2.5 K) from the highest value. After a shower, or where a kitchen hood's exhaust ends in the room, the dew point rises; if only the door to the rest of the flat is opened, the moisture spreads and the dew point falls back to about the level before the rise, which an open window passes. Until one of the two holds nothing begins, and the opening begins at the moment one does, with the text of W16 (the fall is still the highest value minus the median). The lowest medians the rule needs are kept per minute for `guess_within` plus `guess_baseline` and are dropped where the reference begins anew (W14a); a restart has none (W20) and the rule then changes nothing until the room has a rise. An analysis of labelled airings in the owner's home kept 16 of 17 true airings with these values, suppressed the door case, and delayed the guess for windows opened soon after a shower; airings without a preceding rise were delayed by minutes at most, but "a rise" is any drift of the dew point of more than about 0.8 K within `guess_baseline`, so a window simply left open after such a drift is also guessed later (in the recordings of work package 56 by about a quarter of an hour to half an hour). |
| W15 | **Closed.** A guessed opening ends when the median has risen `guess_recover` (0.3 K) above its lowest since the opening began: with the window closed, the room's own moisture lifts its dew point again. Until then the window counts as open. |
| W16 | **One notification** (the first stage). When a guessed opening begins and W5 lets it through, one notification through `script.cave_notify` (section 6), or as a persistent notification while that script does not exist, with the title "Window may be open" and the room's id of W8, `cave_heating_window_<room id>`, in the setting's language (4.5): "Bad: the air in the room has become drier, its dew point 1.2 K lower than 52 minutes ago, as when a window is open, and it is 3 °C outside. This is a guess from the room sensor: if a window is open, close it once the room is aired." The fall is the level before the fall minus the median, to 0.1 K, and the minutes are those from the moment the level was held (W14a) to the beginning, rounded down to whole minutes; the outdoor clause is left out while there is no outdoor temperature, as in W8. An opening that begins while W5 holds it back (the outdoor temperature at `colder_than` or above, the home mode `off`, the room switched `off`, or the switch off) sends no notification, also not later, as W5 drops a detected opening's reminder: a guess is weakest in mild weather, and a notification sent hours later could speak of a window long closed. No room gets a second notification within 30 minutes of its last one: an opening that begins sooner sends none. The opening itself goes on in both cases and ends as W15 says. It is sent once per guessed opening: none of the reminders of W3, no buttons (W12), and no line in the leaving message (W18). It is removed from the UI, and from the phone app as W8 says, when the opening ends (W15), is dropped (W17) or the room loses the guess (W20), as W3 removes a contact's; the closing is not pushed. A guessed room is not added to the attribute `rooms` of `switch.cave_window_reminder` (W10): it has no contact, so "Window left open", which follows a contact's window pause, never concerns it. Whether a later stage gives a guessed opening the reminders of W3 is for the owner to decide once the first stage has shown how often its guesses are right. |
| W16a | **Rooms that share their air** (work package 69). Two rooms joined by an open passage share their air: the dry air of a window opened in one reaches the other minutes later and the guess of that one begins too, though its window is shut, while the first's guess is still on or some minutes after it ended. A group of `guess_shared` (a list of room ids of `rooms` or `watched_rooms`) says which rooms. A room's opening that begins while another room of its group *holds* it is tracked as always (its lowest median, its closing by W15) but not notified: it *waits*. Another room holds while it has an opening whose notification was sent (W16), and for `guess_shared_hold` (20 minutes) after such an opening ended, by its closing (W15) or by being dropped (W17), whatever opening the room has by then (one that W5 or the 30 minutes of W16 kept from notifying holds nothing, and does not end the hold of the one before it); a restart forgets the hold (W20), a reload keeps it and takes the groups and the hold of the new file at once. Only a notified opening holds: one that W5 or the 30 minutes of W16 held back, and one that waits, hold nobody, so two rooms never silence each other. When two rooms of a group begin in the same evaluation, the first of them in the order of the file (the rooms of `rooms`, then those of `watched_rooms`) is notified and the other waits; the same order decides when several that wait are free at once, the first being notified and then holding the next. A waiting opening that closes (W15) or is dropped (W17) sends nothing, ever, and has nothing to remove. One that is still open when no other room holds it is notified then, at the evaluation that finds it free, with the title of W16 and its text but for the numbers: the fall is the level before the fall minus the lowest median since the opening began (never smaller than the opening's own fall, whatever the median has done since), the minutes those from the moment the level was held to now, the outdoor clause the outdoor temperature now. W5 is judged for a waiting opening only at that moment: if it does not let the notification through then (the outdoor temperature at `colder_than` or above, the home mode `off`, the room switched `off`, the switch off), none is ever sent for the opening, as W16 says of one that begins while W5 holds; a time in which W5 did not let it through while the opening waited loses nothing. After a break (W17) a waiting opening is judged again, and so released, only once the median holds 5 minutes of readings; one whose window was closed meanwhile closes by W15 and sends nothing. Turning the switch off or on removes nothing that was sent (W16) and does not end a hold: the notified opening stays notified and holds. A room whose guess ends at a reload (W20) holds nobody afterwards. The notification of a room in a group names the others, since the readings cannot tell which window it is: the last sentence reads "This is a guess from the room sensor: if a window is open here or in Dining Room, close it once the room is aired.", with the names of the group's other rooms in the group's own order, as the file names them, separated by ", ", also those of a room that is not guessed for (it has a contact, or `window_reminder: false`) and holds nothing. A room in no group keeps W16's text byte for byte, and a home without `guess_shared` behaves as before. |
| W17 | **Not known.** A gap shorter than 10 minutes changes nothing (W14). A reading not known for 10 minutes or more is a break: from its tenth minute no new dew point is held and no opening begins; a guessed opening goes on through it, with its lowest median and its notification. When the readings are known again the break ends, and history and reference begin anew (W14a); the opening's closing is then judged from the new medians, once the median holds 5 minutes of readings again, not before. When a sensor's last reading is older than `sensor_stale` (section 5.4), the opening is dropped and its notification removed, without a message: the guess has nothing left to go on. Its last reading is counted as section 5.4 counts a room sensor's, from when its device was last heard from; while it is stale nothing begins, as in a break, and history and reference begin anew once it is heard from again. |
| W18 | **Leaving.** W6 is unchanged: the leaving message names the rooms with a contact `on`, not a room with a guessed opening. The note of section 5.18, which takes W6's place while it is configured, names a guess as "Maybe open" (J6). |
| W19 | **It changes nothing.** A guessed opening starts no window pause and sends no command, as W11: a wrong guess must not keep a room cold. Where the FRITZ!Box's own window detection is on, a FRITZ! thermostat closes its valve on a fast fall itself; a watched room has nothing to pause. A guessed opening does not count as an open window for the insights (section 5.8, I2), the pre-heat (section 5.9, P5) or "Window left open". It does count for `sensor.cave_open_windows`, and so for who reads the windows there: the book of days (section 5.8, Y2), the radiator check (section 5.16, Q2), the summer hints (section 5.15, E4 and E10) and the note at leaving (section 5.18, J6). |
| W20 | **Restarts and reloads.** Nothing of the guess is kept in the state file: a restart begins with no guessed opening and no readings, so no opening begins in its first 5 minutes (W14a), and a guessed opening's notification, which Home Assistant does not keep across a restart, is not shown again (W7 does not apply). A reload keeps a room's readings and its guessed opening while the room is still guessed for with the same two sensors; otherwise the opening ends and its notification is removed, as when `guess` is turned off or the block removed. |

**Configuration** (the names the plan proposed, kept by the build; the defaults are set from the recordings, and section 5.1 has them as the contract):

| Key of `window_reminder:` | Meaning |
|---|---|
| `guess` | `false` by default: no room is guessed for. `true` turns the guess on (W13). |
| `guess_fall` | 1.1 K, from 0.3 to 5.0, only with `guess: true` (W14a). The smallest fall of a recorded window left open 50 minutes or more was 1.32 K (helped by a person's moisture), the largest fall of the four recorded events without a window 0.84 K. The recordings hold 45 minutes of history before each event, half of `guess_within`, so these margins hold for the recordings as they are. |
| `guess_within` | `"01:30:00"`, from 10 minutes to 4 hours, only with `guess: true` (W14a). Every value from 75 to 120 minutes gives the same result on the recordings, within their 45 minutes of history; 30 minutes or less misses the windows left open in mild weather. |
| `guess_baseline` | `"02:00:00"`, from 10 minutes to 4 hours, only with `guess: true` (W14b): how far before the highest value the level before a rise is looked for. |
| `guess_below` | 0.3 K, from 0.1 to 3.0, only with `guess: true` (W14b): how far below that level the median must be. |
| `guess_deep` | 2.5 K, from 1.0 to 10.0, only with `guess: true` (W14b): a fall of this much from the highest value counts whatever the level before. |
| `guess_shared` | None by default, only with `guess: true` (W16a): a list of groups, each a list of at least two room ids, each id an id of `rooms` or `watched_rooms`, in one group only and once in it; otherwise the validator names the field. |
| `guess_shared_hold` | `"00:20:00"`, from 1 minute to 2 hours, only with `guess: true` and `guess_shared` (W16a): how long after a notified opening ended the group's other rooms are still held. |
| `guess_recover` | 0.3 K, from 0.1 to 3.0, only with `guess: true` (W15). While a recorded window was open the median rose at most 0.20 K above its running low; within 20 minutes of each recorded closing it rose 0.32 K or more. |
| Per watched room, `window_reminder` | `false` leaves the room out of the guess (W13). |

The 5-minute median, the 10 minutes of a short gap and the 30 minutes between two notifications are part of the rule, not keys.
The only reading not known in the recordings lasted 37 s.
As for the median: with 2 to 4 minutes, a burst of moisture lasting a minute with the window shut begins a guess in the recordings; with 7 minutes or more, a wide-open airing of 5 minutes is seen only after it has ended.

**What the guess cannot know.**

- A short airing in a room with people, or with the radiator heating against it, may barely move the dew point: two recorded wide-open airings of 6 and 8 minutes, in the living room and the bedroom, fell by 0.37 and 0.18 K, and a tilted window closed after 25 minutes by 0.81 K.
  No defaults begin a guess for them without beginning one where no window was open; the guess is for windows left open, and each of these was closed within 25 minutes.
- A window opened while the outdoor air holds nearly as much water as the room's (mild, damp weather) barely lowers the dew point.
  In the recordings the room's dew point was at least 2.8 K above the outdoor air's for every window; the system reads the outdoor temperature only (section 5.7), and W5 holds notifications back from 15 °C on.
- A door to a cold room or a stairwell dries a room as a window does: the recorded door to the winter garden began a guess after 310 s, which ended after 820 s, when the room's air had mixed, while the door stayed open.
  The air of another room can do the same to a room without a window: the hallway's dew point fell by 2.8 K in an unexplained fall in the hallway and the bedroom.
  That is why the text asks, and why a room without a window, such as the hallway, is left out (`window_reminder: false`).
- A person who comes in raises the dew point by up to a kelvin; a window opened then falls from there, which helped the guess in three recorded windows left open.
  A person who comes in while a guessed window is still open lifts the median by more than `guess_recover`: the guess ends and its notification is removed while the window is open, and once the room has dried again a second guess can follow, with a notification no sooner than 30 minutes after the first (W16).
  It did not happen in the recordings, and it is accepted.
- A shower: its moisture, leaving through an opened door while the window stays shut, falls back to the level before it and, since work package 67 (W14b), is not guessed as a window unless it falls by `guess_deep` or more; before that package the owner accepted the false guess for the first stage (decision 6 below).
  A window opened soon after a shower is guessed later.
  No such event is labelled in the recordings; the unlabelled falls after e01 and e02 may be such showers or windows opened after them.
  The one labelled shower with the window shut held its peak, 0.08 K in 10 minutes, until its window was tilted.
  A burst of moisture of a minute with the window shut, and its fall of 0.84 K, stayed below `guess_fall`.
  The review of the recordings has the numbers.
- The closing: the guess saw every recorded closing within 50 to 622 s, but after one tilted window in mild weather the dew point rose by only 0.32 K within 20 minutes, 0.02 K more than `guess_recover`.
  A room with no moisture of its own after a long airing may be seen closed late, or not at all until someone comes in.
- Rooms that share their air (W16a, work package 69) are told apart only by the owner's `guess_shared`: the readings cannot tell which of the rooms' windows is open, so the text names them all.
  A second window opened in a room of the group while the first's is still open, or within `guess_shared_hold` after it, is not told at the time: it is told once the first is closed and the hold has passed, if it is still open then and W5 lets it through at that moment, late by as long as the first stayed open and the hold; one opened and closed within that time is not told at all.
  A group joins rooms that really share air: a group of rooms with a door between them silences the second's own window for the same time.
- A restart forgets the guess (W20), and a room without a humidity sensor, such as the kitchen, has none.

**What the owner decided** (16 December 2026, on the plan's review):

1. **Which rooms.** Every room with both sensors and no contact is guessed for (W13), except the hallway, which has no window to guess for and gets `window_reminder: false`.
   A room without a humidity sensor, such as the kitchen, needs one for the guess.
2. **The misses.** Accepted: the two short wide-open airings and the 25-minute tilt begin no guess, and a door to a cold room is guessed as a window.
   This replaces the earlier aim that every wide-open airing begins a guess; the package is built with the results the review's table shows.
3. **When it notifies.** At once, when the opening is guessed (W16), with no wait for the reminder's `delay`, so that the first stage shows every guess.
4. **The recordings as test data.** The recorded readings go into the build's pull request as test fixtures, by seconds from each event's start only, with no date and no time of day.
5. **The falls outside the recorded events.** Two are known from the owner's notes: the fall in the living room before e14 was the winter garden's door to the garden open (e13's other opening), a door to a cold room guessed as a window, as point 2 accepts; the fall after e07 is e09's window.
   The others (before n02's eco change, after e02 and after e09, and one after e01 found when the median was defined by time) are not known: they stay unlabelled and count as neither a right nor a wrong guess.
6. **A shower.** No rule of its own: after a shower with the window shut and the door open, a "Window may be open" notification may come although no window is open, and that is accepted for the first stage, because it is only a notification; a window opened after a shower is still notified.
   The owner labels his showers from now on (window or door open), so that a rule holding a guess back for some minutes after a large rise of the dew point can be judged later on real numbers; that would be a later stage, not part of this one.

**What the owner still decides.**

1. Whether `guess` is turned on in his `heating.yaml` (it is off by default).
2. Whether a guess should ever pause the heating. Planned: never (W19).
3. Whether a later stage gives a guessed opening the reminders of W3, after the first stage has run in the home. Not part of this stage.

### 5.11 Holiday mode

Planned at the owner's request and built by work package 42. Before it, a holiday was the home mode `away` set by hand: every room at the away temperature, and nothing warmed the flat before the return.
On the return day presence still reports nobody home, so row 5 holds the away temperature even while the schedule is on, and walls cooled for days warm up only after someone is back.
The owner wants to come back into rooms that are as they usually are, and the schedule back once someone is home.
Holiday mode holds every room at a low holiday temperature for the holiday, warms each room to its own comfort temperature in time for its end, earlier when the rooms have cooled far, and returns the rooms to their schedule when someone is home.
Until 26 December 2026 the warm-up took every room to one temperature, 26 °C, and began at a fixed time; the owner replaced both, built by work package 107.

**The rules.** Values in `code font` are keys of the `holiday:` block or entities of this subsection, with their defaults.

| ID | Rule |
|---|---|
| H1 | **Two sources.** A holiday is a start and an end, each a date and a time. On the dashboard: `datetime.cave_holiday_start` and `datetime.cave_holiday_end`, which act while `switch.cave_holiday` is on. From a calendar, with `calendar` set: every event of that `calendar` entity whose title contains `title`, case ignored; events that overlap or touch are one holiday. An all-day event runs from local midnight before its first day to local midnight after its last, so for the day of the return a timed event, or the dashboard, gives the warm-up its right time. The calendar is read through `calendar.get_events`, from `wait_after_end` before now to 60 days ahead, at the start, after every reload, whenever the calendar entity writes its state (an event begins or ends, the next one changes) and every 15 minutes. An answer that fails, or takes more than 10 seconds, changes nothing: what was last read stands, and after a day without a successful one a repair notice says so (section 5.4). |
| H2 | **The holiday.** From its start every room (but one with `follows_away: false`, section 5.1) is at `number.cave_holiday_temperature` (8 °C), with the preset `away` and the reason `holiday` (row 4b of section 5.3), whatever presence, the schedule and the pre-heat say: also while someone is home, and also with the home mode `away`, whose away temperature it replaces. Rows 1 to 4 keep their meaning. The home mode `off`, set by hand or by the summer mode, a room switched `off` and a window pause turn the radiators off. A boost or an override wins until it ends as section 5.3 says, and the room then returns to the holiday. |
| H3 | **The warm-up for the return.** While `switch.cave_holiday_warmup` is on (on), from the end less `number.cave_holiday_warmup_lead` (7 hours) at the latest, but not before the start, every room (but one with `follows_away: false`) is at its own comfort temperature, whatever its schedule says at that hour, with the preset `comfort` and the reason `warmup` (row 4c), also while nobody is home. **Earlier when a room needs it:** with `preheat` configured, the warm-up begins as soon as a room needs longer than is left until the end by what the pre-heat has learnt of it, also while `switch.cave_preheat` is off: the dead time, the rate times the kelvin missing to its comfort temperature and the margin of P2, and the no-heat times (P6) that lie in between. A room asks for nothing earlier while its model is not ready or doubtful (P7, P8), while its temperature is unknown or is not from the thermometer the model learnt on, while it is as warm as its comfort temperature, while it or the home is `off`, or with `follows_away: false`. A room with a window open asks too, although a window pause (row 3) keeps its radiators off. By this reckoning the warm-up begins at most 12 hours before the end, so that one wrong model does not heat an empty home for days; a longer lead set by hand stays as set. The whole home begins together, at the earliest any room needs. **Once begun, it stays begun** for that end, whatever the rooms' temperatures, their sensors and models do since, and across a restart; an end that is moved is reckoned anew, so a holiday lengthened during its warm-up may return to the holiday temperature. So is a holiday that is taken away and set again, by its switch or because the calendar's answer lacked it once. It lasts until `wait_after_end` (2 hours) after the end, unless H5 ends it earlier. Rows 1 to 4 keep their meaning as in H2. Each thermostat gets the target rounded and clamped to its own range (section 5.5): a FRITZ!Smart Thermo 302 heats to at most 28 °C, a thermostat that reports a lower maximum to that. The room entity shows the target clamped to what the room's thermostats accept (section 5.2, work package 48). With the switch off there is no warm-up, and the holiday temperature holds until the end. |
| H4 | **The dashboard wins.** When the dashboard's holiday and one from the calendar are in effect at the same moment, the dashboard's decides the phase. The dashboard is the hand change of a holiday: the place to lengthen or shorten one at short notice, from the phone, without editing the calendar. The holiday temperature, the lead and the warm-up switch are the same for both. |
| H5 | **The end.** A holiday is over `wait_after_end` after its end, or at its end without the warm-up. Someone home during the warm-up, as `binary_sensor.cave_home_occupied` shows it, ends every holiday in effect at once, as the end button does, also a longer one from the calendar under the dashboard's, and each room returns to rows 5 to 8, so to its schedule. One reading of "home" is enough, and the holiday stays ended when presence changes back; a presence entity unavailable for longer than `presence_unavailable_grace` counts as home (section 5.4), so one that drops out during the warm-up ends the holiday too. Someone home before the warm-up ends nothing (H2): a neighbour watering the plants carries a phone that may count as present. A home without `presence` never knows that someone came home, so its warm-up lasts until `wait_after_end` after the end. `button.cave_end_holiday` ends every holiday in effect at once, and is refused while none is. The dashboard's holiday turns `switch.cave_holiday` off when it ends, by any of these. A holiday from the calendar that ended early is remembered as ended, and comes back only when its end changes in the calendar: a holiday is known by its end, so one whose first event no longer comes in the calendar's answer stays the same holiday. The other side of it: a new, separate event that ends at exactly the same moment as one ended early (with all-day events, on the same last day) counts as ended too, never acts and is not shown as planned, until its end is moved. While guest mode is on only the residents count as somebody home (section 5.19, G6). |
| H6 | **What shows it.** `sensor.cave_holiday` is `off`, `planned`, `holiday` or `warmup`: for the holiday in effect, or else for the next one planned. Its attributes are `source` (`dashboard` or `calendar`), `start`, `end`, `warmup_from` and `warmup_until` (none without the warm-up). `warmup_from` is when the warm-up began, and until then its latest beginning, the end less the lead; the card says "at the latest" while `preheat` is configured. The heating dashboard's home section ends with the holiday's card (section 6). While guest mode is on, a holiday that would be in effect shows as `planned` with its real dates (G6). |
| H7 | **What it tells.** When a holiday's warm-up begins, a notification goes through `script.cave_notify` (section 6), or as a persistent notification while that script does not exist, with the title "Heating" and the id `cave_heating_holiday`. It goes once per holiday, also across restarts, and never before Home Assistant has finished starting. A locked phone shows it to anybody, so it says nothing of a holiday, an absence, a return or a time (the owner's decision of 24 December 2026, which replaces that of 11 December 2026 to name the holiday's end): "The warm-up has begun." When someone is home as the warm-up begins, the holiday ends at once, and it says "The rooms follow their schedule again." Until when the holiday and the warm-up last is on the dashboard's holiday card, and each room shows its target and what it does. On the Home Assistant phone app both carry the button "Open dashboard", a link to the heating dashboard's start view (`/cave-heating/rooms`); the holiday's card, one tap further on "More", moves the end of a late return or sets a holiday again (section 6). **A holiday from the calendar that begins while someone is home** is told as well, by the same id, title and button, because it was set elsewhere, perhaps weeks before: "Somebody is home, but the rooms are being kept cooler. If you do not want that, end it on the heating dashboard under "More"." There the card has the button "End holiday". It is decided once, when the holiday first acts (after guest mode has held it back, or once the dashboard's no longer covers it, at that moment), but never from 22:00 to 08:00: a holiday that begins in the night, as every all-day event does, is told at 08:00 if it still acts and someone is home then. Someone who comes later is not told, and it goes once per holiday, also across restarts; it changes nothing of H2. A home without `presence` never knows that someone is home and gets none, and the dashboard's own holiday is not told as it begins. |
| H8 | **Kept, and inert without a holiday.** The state file keeps the dashboard's switch and dates, the holiday temperature, the lead, the warm-up switch, what was last read from the calendar and since when it cannot be read, the holidays that ended early, that have begun or whose warm-up was told, and when a warm-up that has begun began. A state file of a release before work package 107 is read as it is; its warm-up temperature is dropped, and `number.cave_holiday_warmup_temperature` is removed from the entity registry. A reload keeps all of it; another `calendar` or `title` forgets what was read of the old one. A file without `holiday` removes every entity of this subsection and forgets all of it; added again, everything starts at its default. An applied file that cannot be read at a start forgets nothing. Without the block, or with it and no holiday set on the dashboard or in the calendar, every room does exactly what it did before; the reason sensor's list of reasons gains `holiday` and `warmup` either way. |
| H9 | **Refused.** Switching the holiday on is refused, with a message that says why, without both dates, with the end not after the start, or with an end already past. While it is on, a date that puts the end before the start is refused. Before it is switched on, the dates may be set in any order. A holiday from the calendar first read after its end does nothing. |
| H10 | **Restarts and clock jumps.** A holiday's phase follows from the time and from whether its warm-up has begun (H3). Its moments are kept in UTC, so the lead and `wait_after_end` are real hours also on the days the clocks change to or from summer time. After a restart, or a jump of the clock forward or back, every room is at what the new time asks. A warm-up that has begun stays begun when the clock steps back, to at most 2 hours before the earliest moment it could have begun (12 hours, or a longer lead, before the end); further back it is forgotten and reckoned anew, so that a clock that was days ahead does not heat an empty home for days. A warm-up that began while Home Assistant was stopped is told once at the start; one that was told is not told again. A jump past a holiday's end ends it as its end does. |
| H11 | **It changes nothing else.** The holiday never changes the home mode, a room's mode or schedule, or the comfort, eco and away temperatures. It acts only through rows 4b and 4c and the notifications of H7, so an automation that sets the home mode works as before. Nothing new leaves the home (R1): the calendar is read through Home Assistant, from wherever its integration keeps it. |

**How it sits beside the rest.**

- **The summer mode (5.7).** In summer the home mode is `off`, and row 1 wins: neither the holiday temperature nor the warm-up heats.
  The holiday never touches the home mode, so the summer mode's changes and a hand change it holds (S5, S6) are as before.
- **The insights (5.8).** A room at the holiday temperature or in the warm-up calls for heat as at any target, and its hours count as any.
- **The pre-heat (5.9).** During a holiday the pre-heat is told that the home is away, so it waits (P9, `because` `away`), except in a room with `follows_away: false`, which the holiday does not reach, and rows 4b and 4c come before row 6 anyway.
  It learns nothing from a holiday: a warm-up of P4 begins only from `eco` or `away`, and the warm-up for the return ends from `warmup`.
  The warm-up asks its models how long the rooms need (H3): only read, never changed, also while `switch.cave_preheat` is off and for a room that learns on its thermostats' reading, which the pre-heat itself would not start early.
  Without `preheat`, or before a room has learnt, the lead decides alone.
- **The window-open reminder (5.10).** Unchanged: a window left open during a holiday is reminded of, one that `guess: true` only guesses (W16) is told of, and the leaving message comes when the home becomes away.
  The window pause (row 3) turns the radiators off, also in the warm-up.
- **A boost and a hand change.** Row 4 stays above rows 4b and 4c: whoever is in the flat during a holiday gets the warmth they ask for, bounded by the boost's duration and the override's end (section 5.3).
- **The home mode.** `off` set by hand keeps its meaning (row 1). `away` gives way to the holiday (row 5 is below), because the holiday's own temperature and its warm-up are what a holiday is set for.
  Guest mode holds the holiday back, and `away` is refused while it is on (section 5.19).
- **A room that does not follow away** (`follows_away: false`, sections 5.1 and 5.3).
  The holiday and its warm-up do not reach it: it follows its own schedule throughout, as it does while the home is away, so that guests staying in it while the owners are on holiday have its comfort temperature while its guest switch is on, and it stays at eco otherwise (the owner's decision when the key was added).
  H2 and H3's "every room" mean every other room.
- **The mould guard (5.12).** With `mould` configured and `switch.cave_mould_protection` on, row 4a comes before rows 4b and 4c: a room that needs protection (M9) is held at the protection temperature (16 °C) rather than the holiday's 8 °C, with the preset `away` and the reason `mould`, so that a flat nobody airs for days does not grow mould.
  The warm-up's comfort temperature is above it and stays; a comfort temperature set below it is raised, as on any day.
  Without the block, or with its switch off, the holiday is as above.
- **The room-sensor correction (5.13).** On holiday it shrinks as while away; the warm-up takes up again at once what was learnt before, and from then on it moves as in any comfort period.
- **On our way (5.21).** A press warms the rooms during a holiday without changing it, and the arrival then ends it as H5 says, also before its warm-up.
- **The costs (15.7).** The reasons `holiday` and `warmup` count as wanted on, at their targets.
- **The lamps (18.3, B17 to B22).** While a holiday is in effect, its warm-up included, and nobody is home, a lamp with `lived_in` goes on and off in the evening.
  The holiday's card is followed by a line per such lamp and the pause.
- **The FRITZ!Box's own holiday setting** is not used: the thermostats would follow two masters, and the controller would write its targets over the box's.

**Configuration and entities.** Sections 5.1 and 5.2 hold them as the contract; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `holiday` | Optional; without it nothing of this subsection exists. `holiday: {}` takes every default. |
| `holiday` › `calendar` | Optional: a `calendar` entity whose events are holidays (H1); it needs `title`. Give the holidays a calendar of their own, which adds no invitations by itself. |
| `holiday` › `title` | Required with `calendar`, and not allowed without it: a non-empty text that an event's title must contain, case ignored, so that not every event of the calendar is a holiday. |
| `holiday` › `wait_after_end` | `"02:00:00"`, from 0 to 24 hours: how long after the end the warm-up waits for someone to come home (H3, H5). |

| Entity | Purpose |
|---|---|
| `switch.cave_holiday` | On: the dashboard's holiday acts. Off the first time it appears; it turns itself off when its holiday is over (H5). Kept across restarts. |
| `datetime.cave_holiday_start`, `datetime.cave_holiday_end` | The dashboard's holiday, in local time. Unknown until set. Kept across restarts. |
| `number.cave_holiday_temperature` | Within what every room's thermostats accept (section 5.2), 8 °C at first. |
| `switch.cave_holiday_warmup` | On: a holiday ends with the warm-up for the return. On at first, and kept for every holiday after it. |
| `number.cave_holiday_warmup_lead` | The latest beginning of the warm-up before the end (H3): 0 to 48 hours in half hours, 7 at first; device class duration, unit h. |
| `button.cave_end_holiday` | Ends every holiday in effect now (H5). |
| `sensor.cave_holiday` | `off`, `planned`, `holiday` or `warmup`, an enum, with `source`, `start`, `end`, `warmup_from` and `warmup_until` (H6). |

Each exists while `holiday` is configured; unique IDs `home_<key>`, named in English and German.
The numbers and the warm-up switch are kept across restarts.
The diagnostics download redacts whether a holiday is set, its dates, those read from the calendar, which of them have begun and when a warm-up began, since they tell when the home is empty, as it redacts presence; and which calendar and title they are read from.
For the same reason it redacts the targets that follow from the home mode, away or a holiday: each room's decided target, the target wanted from each thermostat with those queued for it and last confirmed, and the target the sensor correction saw last (section 5.13), whether the home is occupied or not.
Of the full target of a warm-up (section 5.13) it redacts whether a lower target came before, the sensor's report it counts from and its pause, which tell since when the room is warmed for people, and for every room with a correction what is added to the target now.
The rooms' comfort and eco temperatures, an override's or a boost's temperature and the away and holiday temperatures as settings stay.

**Why these defaults.** The owner confirms or changes them:

- **8 °C on holiday.** The lowest target a FRITZ!Smart Thermo 302 takes in heat mode; lower targets would be clamped to it anyway (section 5.5).
- **Each room's comfort temperature for the warm-up.** The owner's decision of 26 December 2026, which replaces the 26 °C asked for at first: the return is into the rooms as they usually are, and no second temperature has to be kept in step with the rooms' own.
- **7 hours before the end at the latest, up to 12 when a room needs it.** Seven hours warm a flat after a few days away; what a room has learnt says when they do not.
  Twelve bound what a wrong model or a wrong reading can cost: some hours of heating at comfort, once per holiday.
- **`wait_after_end` of 2 hours.** Covers a late return without heating an empty flat for long.
- **The warm-up switch on, the holiday switch off.** The warm-up is the point of a holiday ended in a warm flat.
  The holiday switch starts off, so that installing a release changes nothing until a holiday is set.
- **The dashboard wins over the calendar.** It is where a change at short notice is made.
- **Calendar reads.** Every 15 minutes, 60 days ahead; a title matches when it contains the text, case ignored.

**Testing like the heating.** H1 to H11 and rows 4b and 4c are tested in a pure module with simulated time, clock jumps included, and every combination of the table's conditions with a holiday and a warm-up.
The earlier beginning is tested there with rooms that have learnt, and in Home Assistant with simulated rooms that cool and warm up.
In Home Assistant, on fake thermostats with a phone as presence and Home Assistant's own calendar integration with a test calendar, the tests cover:

- the whole timeline from the dashboard: planned, the holiday, the warm-up with each room at its own comfort temperature, someone coming home, and nobody coming;
- the calendar: its title, all-day events, an edit, a failing answer, a missing calendar, the message when its holiday begins with someone home, and the dashboard winning over it;
- the refusals and the end button;
- the home mode `off`, a window pause and a boost during a holiday;
- a restart in every phase and while Home Assistant starts;
- a reload that removes the block, and a home without it.

On the FRITZ! home of work package 18, a holiday drives the fake FRITZ!Box's thermostats.

### 5.12 Mould guard

Planned and built by work package 43 (10 December 2026) at the owner's request.
Mould grows where a surface stays damp for a long time, and in a flat heated with radiators the dampest surfaces are the coldest: the corners of the outer walls and the window reveals, which are colder than the room's air.
So the humidity of the air alone says little. 50 % at 21 °C with 5 °C outside leaves the coldest wall, at about 16 °C, near 68 %, which is harmless; 65 % at 16 °C in a bedroom with -5 °C outside brings that wall, at about 10 °C, near 100 %.
Before the guard, the only humidity notification was "High humidity" of the notification package (section 6): a room's air above 70 %, whatever its temperature and the weather.
The guard estimates, per room, the humidity on the coldest spot of its outer walls from the room's temperature and humidity and the outdoor temperature; tells when it stays high, and what helps; and, only when the owner switches it on, keeps such a room from being set back below a protection temperature.

**How the coldest wall is estimated.** DIN 4108-2, the German standard for the minimum thermal protection of buildings, asks that the inside surface of every thermal bridge stays warm enough to avoid mould: with 20 °C and 50 % inside and -5 °C outside, at least 12.6 °C, where the air's humidity would reach 80 % (the Umweltbundesamt's guide of 2005, page 43, citing DIN 4108-2:2003-07).
As a temperature factor, f_Rsi = (θsi − θe) / (θi − θe), the surface's temperature above the outside's as a share of the room's: at least 0.70 (energie-experten.org, read on 7 December 2026).
The standard itself was not read: it is sold, and the sources above quote it; a 2026 edition may have replaced the 2013 one, which the guard's figures do not depend on.
The guard takes the factor as given (`surface_factor`, 0.70) and computes:

- the surface's temperature θsi = θe + f_Rsi · (θi − θe), from the room's temperature θi and the outdoor temperature θe, and never above θi: on a day warmer than the room the wall counts as warm as the room (a wall against the ground is colder still);
- the vapour pressure of the room's air e = RH · e_w(θi), and the dew point from it, with the Magnus formula and the coefficients of the WMO's guide (WMO-No. 8, Annex 4.B): e_w(t) = 6.112 hPa · exp(17.62 t / (243.12 °C + t)), for -45 to 60 °C;
- the surface's relative humidity e / e_w(θsi), at most 100 %.

At DIN's design point (20 °C, 50 %, -5 °C) this gives 12.5 °C and 81 %, the standard's criterion.
The formula's dew points agree with the dew point table of DIN 4108 (Tabelle 1, as Roos Fenster's guide reproduces it, 18 to 30 °C and 30 to 65 %) within 0.08 K; a test checks all 104 of its values to within 0.1 K, the table's rounding.

What the estimate leaves out: a corner behind a wardrobe, or a thermal bridge worse than the standard allows, which an old building may have, is colder; the walls' stored heat lags behind a change of the outdoor temperature by hours; the room's sensor measures the air where it stands, not at the wall.
A home that knows a room's corner to be colder can lower `surface_factor`.
The guard is a guide to airing and heating, not a measurement of the wall.

**The rules.** Values in `code font` are keys of the `mould:` block, with the defaults given.

| ID | Rule |
|---|---|
| M1 | **Which rooms.** A room of `heating.yaml` with a `temperature_sensor` and a `humidity_sensor` takes part, unless its entry says `mould: false`; `mould: true` without both is refused by the validator. A room of `watched_rooms` (section 5.1, work package 51), which has no thermostat, takes part in the same way once it has a `humidity_sensor` beside its `temperature_sensor`. The thermostats' own readings are never used: they measure next to the radiator. |
| M2 | **The readings.** The room's temperature and humidity are read from the two sensors while they are fresh by the rule of section 5.4 (`sensor_stale`, 3 hours, after the device was last heard from), each on its own; a temperature outside -45 to 60 °C or a humidity not above 0 % or above 100 % is no reading. Without both, the room's risk is not known now. |
| M3 | **The outdoor temperature.** `sensor.cave_outdoor_temperature` (section 5.7) while `outdoor_temperature` is configured and it has a value. Otherwise an assumed one: the month's long-term mean air temperature in Germany (1991 to 2020, the Deutscher Wetterdienst's regional averages) less 5 K, so -4.1 °C in January, close to DIN's -5 °C, and 13.3 °C in July. On a mild day the assumption is colder than the weather and the risk shown higher, which errs on the side of the wall: in January 20 °C and 51 % in a room are already `high` (about 81 % at the wall), which with 5 °C outside would be `low` (about 68 %). So a home with the guard should configure `outdoor_temperature`. The sensor and the notification say which it used. |
| M4 | **The risk.** From the readings and the outdoor temperature: the dew point, the surface's temperature and its relative humidity, as above. |
| M5 | **The level.** `high` from 80 % at the surface (DIN 4108-2's criterion; the Umweltbundesamt's guide of 2017: at 80 % many moulds of indoor rooms grow), `elevated` from 70 % (the guide: below about 70 % at the surface nothing grows), `low` below. A level is left only 5 points below where it begins, so `high` lasts until the surface is below 75 %, `elevated` until below 65 %, and a reading that wavers around a threshold does not flap. |
| M6 | **Without readings.** While M2 gives no risk, `sensor.cave_<room>_mould_risk` is unavailable. The level found last is kept for `sensor_stale` (3 hours) after the last reading, for M7 and M9; then it is forgotten, and the next reading starts afresh. |
| M7 | **The notification.** When a room's level has been `high` for `high_for` (2 hours) without a break and its readings are known, one notification through `script.cave_notify` (section 6), or as a persistent notification while that script does not exist, with the title "Mould risk" and the id `cave_heating_mould_<room id>`, in the setting's language (4.5): "Schlafzimmer: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room briefly with the window wide open, and heat it to at least 16 °C." The outdoor part reads "an assumed -4.1 °C outside" under M3's assumption; with the protection switched on, the end reads "...wide open; the mould protection heats it to at least 16 °C until the risk is low." It carries one button for the Home Assistant phone app, "Open dashboard", which opens the room's page of the heating dashboard (`/cave-heating/room-<room id>`). A shower or a cooked meal raises a room's humidity for less than an hour, and a bathroom with a window is aired after it, so `high_for` keeps such spikes out. One notification per time high: when the level is no longer `high`, one more, pushed as the first was, replaces it: "Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the humidity is about 74 % now." The next notification comes after the next `high_for` of `high`. For a room of `watched_rooms`, which has no thermostat and so no protection (M9), the end reads "...wide open, and warm it to at least 16 °C by other means: the heating has no thermostat in it.", with the switch on or off, and the button opens the start view (`/cave-heating/rooms`), since such a room has no page of its own. |
| M8 | **Restarts and the UI.** Nothing is read or sent before Home Assistant has finished starting. At the start, a notification shown before the stop whose risk is not over is shown again in the UI only (`copy: false`, as W7). |
| M9 | **The protection.** While `switch.cave_mould_protection` is on (off the first time it appears), a room needs protection once its level has been `high` for `high_for` (2 hours, as for M7's notification) without a break, until it is `low` again: a shower's spike raises no target, as it sends no notification, and the protection's own warmth, which lowers the surface's humidity, does not end it at once. While a room needs protection, row 4a of section 5.3 raises a target of rows 4b to 8 below `number.cave_mould_protection_temperature` (16 °C the first time it appears: the Umweltbundesamt's guide of 2017 finds 16 to 18 °C in a bedroom generally enough against damp and mould) to that temperature: eco, away, the schedule and a holiday (section 5.11). A boost or a hand change, the window pause, a room switched `off` and the home mode `off` win (section 5.3). Without readings the need is kept as the level is (M6), so a sensor that drops out for a moment does not drop the room to eco; after `sensor_stale` it ends. A room of `watched_rooms` never needs protection: it has no thermostat to raise, so its risk changes no target anywhere, and its sensor's `protection` stays false. |
| M10 | **It changes nothing else.** The guard never changes the home mode, a room's mode or schedule, or the comfort, eco and away temperatures; it acts only through row 4a and its notifications, and only row 4a sends anything to a thermostat. Nothing new leaves the home (R1). |
| M11 | **One humidity notification, not two.** `switch.cave_mould_protection` has the attribute `rooms`, the ids of the rooms that take part (M1), those of `watched_rooms` after the others. While the switch is `on` or `off`, the notification package's "High humidity" leaves out those rooms, a watched one as a heated one: the guard tells of their humidity, judged by the wall's temperature, and a fixed 70 % of the air would tell a warm room too often and a cold one too late. It keeps every other room, among them one without a temperature sensor or with `mould: false`. While the switch is unavailable or does not exist (no `mould`, or `cave_heating` failed to load), "High humidity" works as before for every room. |
| M12 | **Across a restart and a reload.** The switch, the protection temperature, and per room the level, the time of its last reading (rounded down to the quarter hour, so that the readings do not write the file at every evaluation; a level held after a restart lapses that much early at most), since when it is `high`, whether its notification was sent and its text, and whether it needs protection are kept in the state file; the readings themselves are read again. The time of the last reading and since when the level has been `high` are starts: one more than a minute ahead was stored by a clock that was ahead and counts as now, with a warning in the log (as in section 5.5, start-up), so that it neither keeps a level for longer than M6's `sensor_stale` from the start nor holds M7's notification and M9's protection back. The guard keeps no other moment: its deadlines follow from these two. A reload keeps the state of the rooms that stay; a room that leaves the guard loses its state and its notification in the UI. A file without `mould` removes the switch, the number, every room's sensor and every notification of the guard, and forgets the switch and the temperature; an applied file that cannot be read at a start forgets nothing. A file without `mould` behaves as before work package 43: no entity, no state, no humidity sensor watched, no row 4a, no other target, and "High humidity" for every room. Only the reason sensor's list of possible states (section 5.2) gains `mould`, which it never shows, and the diagnostics an empty `mould` entry. |
| M13 | **A weather warning.** While a warning of storm, thunderstorm or rain of level 2 or above is in force (`sensor.cave_weather_warnings`, begun and not ended, firm or in advance; an entry that cannot be read is none), M7's notification and the package's "High humidity" are not sent, since both ask for a wide open window. Level 1 holds nothing back: it is told to nobody (section 22.3), so the silence could not be explained. They come once no such warning is in force, if their reason still holds then, and at the latest 24 hours after the message was first due, warning or not. The guard counts from `high_since` plus `high_for`, which the state file keeps; the package keeps since when it holds a room's message in the attribute `held_since` of `sensor.cave_attention_humidity`, restored across a restart: from the first reading above the limit, kept while the reading stays at or above the clearing limit or is missing, forgotten once no warning holds. A time ahead of the clock counts as now. While the warnings sensor is `unknown` or `unavailable`, after a start or while `cave_dwd` reloads, both wait for it, at most 5 minutes from when it became so (the guard, which knows when Home Assistant has started, from then if that came later); a change between the two does not count anew, so an unreadable sensor never silences a message for good. While it is registered and has no state yet, the 5 minutes count from the start. One that already stands stays: it asks to air briefly, and a copy on a phone could not be taken back. A warning changes nothing of the readings, the level, the sensor, the protection (M9) or "the risk of mould is over". |

**How it sits beside the rest.**

- **Holiday mode (5.11).** Row 4a comes before the holiday's rows 4b and 4c.
  During a holiday nobody airs, so with the protection on a room that needs it is held at the protection temperature, 16 °C, rather than the holiday's 8 °C, with the holiday's preset `away`; the warm-up for the return, at the room's comfort temperature, is warmer and stays, unless comfort is set below the protection temperature.
  The guard's notifications go on during a holiday, as the window-open reminder's do.
  A holiday never changes what the guard reads.

**Configuration and entities.** Sections 5.1 and 5.2 hold them as the contract; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `mould` | Optional; without it nothing of this subsection exists. `surface_factor` (0.70, from 0.3 to 0.95), `high_for` (`"02:00:00"`, from 10 seconds, so that the demo can use seconds, to 24 hours). `mould: {}` takes every default. |
| Per room, `mould` | Optional, only with the block. `false` leaves the room out; `true` needs both sensors (M1). |

| Entity | Purpose |
|---|---|
| `sensor.cave_<room>_mould_risk` | Per room that takes part: `low`, `elevated` or `high`, with the dew point, the surface's temperature and humidity, the readings and the outdoor temperature used as attributes (section 5.2). |
| `switch.cave_mould_protection` | Off the first time it appears, kept across restarts: on, row 4a protects the rooms that need it. Unlike the window-open reminder's switch, which only governs messages, it changes what rooms heat to, so the owner switches it on. Attribute `rooms` (M11). |
| `number.cave_mould_protection_temperature` | 16 °C the first time it appears, within what the thermostats of the rooms the guard covers accept (section 5.2), kept across restarts. |

```yaml
mould:                         # optional; {} takes every default
  surface_factor: 0.70         # f_Rsi of the coldest wall, DIN 4108-2
  high_for: "02:00:00"         # how long high before the notification
rooms:
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung
    temperature_sensor: sensor.schlafzimmer_temperature
    humidity_sensor: sensor.schlafzimmer_humidity
  - id: kitchen
    name: Küche
    trvs:
      - entity: climate.kueche_heizung
    temperature_sensor: sensor.kueche_temperature
    humidity_sensor: sensor.kueche_humidity
    mould: false               # cooking steam, aired at once
watched_rooms:                 # no thermostat: told, never heated (M1, M9)
  - id: hallway
    name: Flur
    temperature_sensor: sensor.flur_temperature
    humidity_sensor: sensor.flur_humidity
```

**Why in `cave_heating`, and not in the notification package.** The guard needs the room's sensors from the applied `heating.yaml` and their freshness (section 5.4), the outdoor temperature of section 5.7, and for the protection the decision table itself, which only `cave_heating` has; it already notifies through `script.cave_notify` and keeps a state file.
The physics and the times are arithmetic, which belongs in a pure module tested without Home Assistant, as `window_reminder.py` is.
The cost is a contract change of sections 5.1, 5.2 and 5.3, additive and optional.

**Testing like the heating.** M1 to M13 and row 4a are tested in a pure module: the dew points against DIN 4108's table, DIN's design point, the levels and their hysteresis, the notification's times, the hold without readings, the state file, and every combination of the decision table's inputs, a holiday and its warm-up among them, with and without a protection temperature (row 4a changes nothing without one).
In Home Assistant, with stand-in sensors: the entities and their removal on reload, stale and unavailable sensors, the thermostat's reading never used, the notification and its end, a shower's spike, the protection on and off and not before `high_for`, the window pause, the home mode `off` and a boost winning, a holiday raised and its warm-up left alone, a restart that holds the protection until the sensors report, a real start of Home Assistant that shows the notification again, and a home without the block.
On the FRITZ! home of work package 18 with a FRITZ!Smart Control 440 through the fake FRITZ!Box: a humid day told and ended, and the protection raising eco, paused by the window.
The package's tests show "High humidity" with the switch `on`, `off`, unavailable and missing, and with the real integration.

**What the owner still decides.** None of these is needed for the guard to work; each has a default above.

1. **The protection.** Off until the owner switches it on, because it changes what rooms heat to; and its temperature, 16 °C.
2. **Which rooms.** Every room with both sensors takes part; a room that is aired at once after each shower or meal may be left out with `mould: false`, though `high_for` keeps its spikes out.
3. **The factor.** 0.70 is the standard's minimum, which an old building's worst corner may not meet; a lower `surface_factor` for the whole home makes the guard warn earlier.
4. **A cool bedroom.** At 17 °C and 60 % with 0 °C outside, the coldest wall is at about 83 %: `high`, and so a notification on a night with the window closed.
   That is the guide's case for heating bedrooms to 16 to 18 °C and airing in the morning; if the notifications come too often, the remedy is in the room, not a higher threshold.

### 5.13 Room-sensor correction

A thermostat without an input for an external temperature, such as a FRITZ!Smart Thermo 302, regulates on its own sensor next to the radiator, which reads warmer than the room while the radiator is warm, so the room stays below its target.
With a FRITZ!Smart Control 440 the FRITZ!Box corrects that itself (section 5.6); a room sensor the box cannot use, such as a Bluetooth thermometer (work package 36), cannot reach the thermostat.
Work package 13 corrects the target `cave_heating` sends instead, where a room asks for it with `sensor_correction: true` (section 5.1).

- **What it is.** An offset added to the room's target in what is sent to the room's thermostats.
  The room's target itself, which `climate.cave_<room>` shows and the costs count (section 15), does not change.
  Every `sensor_correction_interval` (15 minutes) the offset moves by half of what the room sensor is below the room's target (above it: down), by at most 0.5 K, and not at all within 0.2 K of the target.
  It stays within `sensor_correction_max` (3 K) either way, and is sent in the thermostats' step, within what they accept (section 5.2); it does not move further beyond their maximum or minimum, where the valve can do no more.
  Integral action of this kind brings the room to its target on the room sensor, as long as the offset needed is within the bound.
- **When it holds.** It is kept as it is, and not moved, while moving would only wind it up: the radiators are off (rows 1 to 3), a boost or a pre-heat is in effect, a thermostat of the room is held, has a command in flight or cannot be reached, the room's target changed within the last interval, the room already moves towards its target by more than 0.5 K an hour, the room is too warm while every thermostat reads at least 0.5 K above the target it has, so that its valve is shut and a lower target would change nothing (as after the change to eco, when the correction learnt at comfort would otherwise be wound down overnight), or the room sensor has not reported for two intervals, so that its reading may be frozen though it is still fresh (it is `holding` until the sensor reports again, and drops to zero when the reading turns stale).
  While the radiators heat, a kept offset is sent with the target, also during a boost; it is kept through the radiators' off times and the summer too, and sent again when they heat.
  The state and the reason for a hold that the room shows are those of the correction's last step, which comes every interval.
- **Away and on holiday** (work package 106, on the owner's word of 25 December 2026) the offset moves as on any evening.
  What was learnt at comfort beside a hot radiator does not fit a room that only cools: kept as it was, it opened the valves up to `sensor_correction_max` above the lower target, and the room stayed that much too warm for as long as nobody was home.
  Now it stays while the valves are shut, shrinks step by step once a thermostat would open in a room still too warm, and grows again in a room below its lower target.
  The offset from before is remembered, in the state file too, and taken up again at once when a row that heats for people follows (comfort, eco, an override, the warm-up, a pre-heat, also a boost while away), so that the way back is as quick as before.
  In a holiday's warm-up, and while somebody is on the way (section 5.21), it then moves as in any comfort period, within the same bound and step (work package 107): the target is the comfort temperature, and the warm-up can last 14 hours and more, in which a room held below comfort would otherwise stay there.
  The mould protection counts as the row it raises: with away or the holiday under it the setback goes on.
  A room that is away because its residents are (G12 of section 5.19) is set back in the same way.
  Radiators switched off in between (a window, the room, the home, the summer) neither begin nor end it.
  Whatever drops the offset to zero, below, forgets the remembered one as well: after a room sensor's dropout while away, the return starts from zero, after a holiday already with its warm-up; in a room with `full_warmup` it starts from the correction remembered (below).
- **When it drops to zero.** When the room sensor's reading turns stale (section 5.4: silent for `sensor_stale`), at once; when the room sensor turns unavailable or unknown, 30 minutes after it last reported (at once if that is longer ago), and until then it is kept and `holding`, so that a short dropout of the sensor or its integration does not throw it away (a fresh reading within that time lets it go on); it starts again from zero with the next fresh reading.
  Dropped rather than wound down step by step: without the room sensor nothing says the offset still fits, and the thermostat falls back to regulating on its own as it did before.
- **A turn at the dial** (work package 113; until then the dial's value became the room's target, with the correction at zero while the override lasted, so that a turn down at a raised display could heat the room more).
  It is taken as a wish for warmer or cooler than the display showed, and moves the room's target by as much (section 5.5).
  Nothing is sent and the display stays where it was turned to, also while the home is away; where the correction alone would show another figure, the difference is held back, and given back first when the correction next moves that way.
  When the override ends, the correction counts in full again.
  Each later step changes the display again, by half a degree at most, until the room is at its new target: that is the correction and no second turn.
  If the room sensor is lost afterwards, the thermostat is sent the room's new target itself.
- **Warm up at full power** (work package 108), for a room with `full_warmup: true`.
  In steps of a quarter of an hour the correction needs hours to get where it ends anyway, and in every night's eco it goes down again. Two things spare the room that way:
  - **The full target.** In the rows `preheat`, `warmup`, `comfort` and `boost`, a room at least 1.0 K below its target is sent the target plus its whole `sensor_correction_max`, within what the thermostats accept.
    That is where the correction would climb to by itself, only at once.
    It ends 0.2 K below the target, where the correction's dead band begins and a warm-up counts as reached (P4).
    It also ends when another row applies, an override from the app included, and when the radiators go off.
    After a turn at the dial, which moves the room's target, a full target that is sent goes on in the override for as long as the room is colder than that by more than 0.2 K, so that the display stays; none begins there.
    A turn that puts the target below the room's temperature ends it: the display then falls further, to the new target and the correction.
    Lowering it step by step instead was simulated and rejected: a strong radiator then took the room up to 1.9 K above the lower target instead of 0.5 K.
    Turned up again after such a fall, the dial means the target from before the first turn at most, until it is beyond the figure it showed then: with 26 °C shown for 21 °C, down to 25 °C, the display fallen to 22 °C, both 25 °C and 26 °C are 21 °C again, and 27 °C is 22 °C.
    The figure of before would else heat the room by what the full target had added.
    A target that changes within the four rows only sends a new one.
  - **The memory.** The correction that held the room in one of these rows is remembered: after two steps in a row with the room within 0.5 K of its target and the correction free to move, or at its limit while the room is too cold and does not fall.
    The first of these rows after eco, away, holiday or mould begins with it, if it is higher than the present correction.
    After away and a holiday the value from before the setback comes back as well, as without the key and in the same rows.
    The memory outlives every drop to zero: once a room sensor that was gone reports again, or the server was stopped for longer than `sensor_stale`, the next of these rows takes it up too, the one in effect included, where a room without the key starts again from zero.
    It is forgotten when the room's sensor or thermostats change.
    An offset changed in the FRITZ!Box does the same to it and cannot be seen: it is then wrong until a day at comfort has corrected it.
  - **The first day is as without the key:** the full target waits until something is remembered, because without that the room would fall back by about a kelvin when it ends.
  - **The sensor has to be heard.** The full target needs a report of the room sensor within the last 30 minutes, and ends when that time is over.
    It also ends, and none begins, when the reading has fallen by 0.5 K within 30 minutes, as beside an open window without a contact; what the room lost while the radiators were off does not count.
    After an end because the room is warm or because it falls, none begins for 1 hour.
    The end by a silent sensor has no such pause: with reports every 35 to 50 minutes the full target goes on and off with them, within the command budget.
    A pause there made the warm-up after a short outage up to 20 minutes longer.
  - **The correction meanwhile** goes on by its own rules: it stands still while the room rises fast, and climbs in a room that rises slowly even so.
    Its own value is what is stored and remembered, never the full target.
    After the end it rests for one interval.
  - **Warmer after a change of weather.** On the first mild day after cold ones, and on the day after hours without hot water, the remembered correction is too high, and the room becomes warmer than without the key: in a simulation 0.5 to 0.8 K above its target instead of 0.3 to 0.45 K, with a very strong radiator about 1 K, and 1.2 K after an evening without hot water.
    The correction takes it back by itself within hours, while the room sensor reports.
    With a sensor that drops out for more than 30 minutes again and again, each return begins with the remembered value anew, and the room can stay too warm all day, by at most `sensor_correction_max`.
  - **There is no time limit.** A room that never arrives is kept at its `sensor_correction_max`, as the correction would keep it.
  - **If the server stops meanwhile,** the last target stays at the thermostat, at most `sensor_correction_max` above the room's.
    In mild weather the room can come close to that; a room with a smaller maximum is bounded more tightly.
    The correction alone leaves less, because it seldom stands at its maximum.
- **Told apart from a hand change.** The target wanted from a thermostat includes the offset, so a corrected target it reports back is the wanted one, or a queued or last confirmed one, and is never taken for a turned dial (section 5.5).
  A change of the offset is a change of what is wanted, sent and confirmed as any other, and counted against the command budget: at most four a thermostat an hour, none once the room is at its target.
- **Visible.** The room's `climate.cave_<room>` shows `sensor_correction` and `sensor_correction_state` (section 5.2); the diagnostics its state and offset, without what tells that the home is away or on holiday: what holds it, what it adds now, what it remembers from before a setback and the target it saw last (section 5.11).
  An error in the correction itself is logged once and adds nothing, so the room heats to its own target; while it lasts the state is `failed` and the diagnostics say `failed: true`, and the correction goes on when the error is gone.
- **Restarts.** The offset is kept in the state file and applied again at the start, also before the room sensor has reported again.
  It is dropped when its last step with a fresh reading lies more than `sensor_stale` back, or when no fresh reading comes within that time after the start.
  A reload that keeps the room's sensor keeps it; one that changes the sensor or turns the correction off drops it.
  For a room with `full_warmup: true` the state file also keeps the memory, whether a lower target came before, the pause, and for a running full target the sensor's last report: it goes on after a restart, nothing is sent, and it ends 30 minutes after that report unless a new one comes.
  While Home Assistant starts, both stand still.
  While the override from a turn at the dial lasts, `turn` keeps what the display stands for: its end, what it asked for beyond the range, what is held back of the correction, and what the first turn found.
  An older release ignores these keys.
  It also ignores the mark on the warm-ups (section 5.9, P7), so after going back to one its pre-heat counts the faster warm-ups and begins too late, and its radiator check may call the room slow, until enough slower ones are learnt.
- **Beside the rest.** The pre-heat (section 5.9) and the mould guard (section 5.12) read the room sensor as before; a pre-heat's warm-up holds the correction, and its learnt leads include what the correction adds.
  A room whose thermostat the FRITZ!Box already corrects from a 440 should not also ask for this, which would be two brains on one valve (section 5.6).
  A home that sets no `sensor_correction` sends exactly what it sent before.
  The insights, the costs and the dashboard count and show the room's own target, never the one sent, also during the full target.
- **Testing like the heating.** The rules in a pure module (`correction.py`), the controller with fake thermostats, and the fake FRITZ!Box with Home Assistant's real FRITZ!SmartHome integration, whose simulated thermostat reads up to 2 K above the room while its valve is open: without the correction the room settles about 2 K below its target, with it within 0.3 K of it.

### 5.14 Airing reminder

Planned on 22 December 2026 and built by work package 71, the first feature added through the interface of work package 57 (`features.py`): one pure module, `airing.py`, and one entry in the controller's list of features.
Section 5.13 is the room-sensor correction.
The mould guard (section 5.12) tells of a room whose level stayed `high` for `high_for` (M7) and tells nothing of a room that is `elevated`, nor of when airing would help.
This reminder sends one message each morning, when someone is home and airing would really dry the rooms, naming the rooms whose walls are dampest, most at risk first.
Airing helps only when the outdoor air holds less water than the room's: on a damp or foggy morning it brings moisture in, and the reminder stays quiet.
The test is the dew point, by the Magnus formula the guard uses (M4): air with a lower dew point than the room's takes up the room's moisture when it is let in and warmed, whatever the two relative humidities say.
A wrong claim costs a room's heat, a missing reminder costs nothing the guard does not tell already, so whenever the outdoor air is not known the reminder says nothing.

**The rules.** Values in `code font` are keys of the `airing_reminder:` block or entities of this subsection, with their defaults.
It reads the guard's present readings of each room (M2, M4) and the outdoor dew point; it changes nothing (A9).

| ID | Rule |
|---|---|
| A1 | **Somebody is home.** The home mode is not `away`, presence does not report nobody home for longer than the away delay (row 5's test of section 5.3, read at the evaluation) and no holiday (section 5.11) is in effect; a holiday counts as away. Without `presence` the home counts as occupied. |
| A2 | **The outdoor dew point is known.** It is computed from `outdoor_temperature` and `outdoor_humidity` (sections 5.7 and 5.1), both fresh and in range (a temperature from -45 to 60 °C, a humidity above 0 and not above 100 %). Without either, nothing is sent, and the day is not judged: it waits (A3). An exception of the feature does the same, and so does a judgement in which no room qualifies while a room that takes part has no known reading (M2), as if its sensors were down: it is not a clean read, whatever order the sensors return in. Only a clean read that says airing does not help (A4 to A6 find no room, every room's reading is known, or the gap is too small) ends the day. If another room qualifies, the message is sent as it is. |
| A3 | **The moment.** The reminder judges once at `time`, in local time. The first evaluation that finds `time` reached judges it, also a few minutes late (at most 5), never one a longer gap would make up. If A1 or A2 fails at `time` the day waits: at each evaluation before `catch_up_until` (local time, not before `time`) at which A1 holds and A2 is known, it is judged with the readings of that moment, not of `time`, so that a room whose gap closed since (the outdoor air turned damp, the room dried) is not named. The first clean judgement ends the day, sent or not. A day nobody came home before `catch_up_until`, or whose readings did not return before it, ends without a message; a holiday ends it at once and never catches up. With `catch_up_until` equal to `time` there is no catch-up. |
| A4 | **A room qualifies** when it takes part, its readings are known (M2), its estimated surface humidity (M4) is at least `surface_from` (70 %, where the guard's level `elevated` begins, M5), its dew point is at least `dew_point_gap` above the outdoor dew point (equal counts), and it has no mould notification in force: the guard has sent M7's notification for it and not yet replaced it with "the risk is over", so that a room is told of once, with a button and a way out, and not twice (M11's rule). A room whose notification ended qualifies again. Those that take part are the rooms the guard covers (M1): the rooms with a `temperature_sensor` and a `humidity_sensor` and without `mould: false`, and the `watched_rooms` with both sensors. The thermostats' readings are never used. |
| A5 | **The ranking** is by surface humidity, highest first, ties in the order of the file, the rooms of `watched_rooms` after the others as in M11. At most `max_rooms` (3) are named; the others are counted. |
| A6 | **Nothing qualifies, nothing is sent**, and the day counts as judged, also after a catch-up: a later evaluation the same day sends nothing even if the gap opens. `switch.cave_airing_reminder` off: nothing is sent and the day is not counted; a day that waited stops waiting, and a morning that passed while it was off is not made up, also when the switch is on again the same morning. `last` of the switch says what the reminder found: `sent`, `no_room`, `holiday`, `nobody_home`, `no_outdoor_reading`, `no_room_reading`, `failed`, `warning` (A10), or one of the last five behind `waiting_` while the day waits. It is `warm_outside` when the summer hint to close the windows went out first: the day is not judged (section 5.15, E7). |
| A7 | **The notification**, in the setting's language (4.5), through `script.cave_notify` (section 6), or as a persistent notification while that script does not exist, with the title "Airing" and the id `cave_heating_airing`, which the next day's replaces, on the phone too (its `tag`). For example: "Air the rooms this morning, the walls are damp: Room A about 78 %, Room B about 72 % on the coldest spot. Outside the air is drier (dew point 1.2 °C against 9.8 °C inside at most). Open the windows wide for a few minutes." Rooms not named are counted: "2 more rooms are damp too." The names are the rooms' `name`s, numbers rounded as the guard rounds them, and the dew point inside is the highest of the rooms named; the text is made at the moment it is sent, from the readings that decided. On a high day of pollen it ends with one line (section 22.7, U18). It carries the guard's button "Open dashboard" to the first room's page (the start view for a watched room). `recipients` empty: one call, as every other notification goes. Otherwise one call for each recipient with the script's field `notify_service`; the text, the id and the button are the same, and the buttons go along only to a `notify.mobile_app_...` action (section 6). |
| A8 | **Once a day, across a restart.** The state file keeps the switch, the local date of the last judgement, the date of a day that waits, `last` and the moment of the last message (the summer hints wait an hour after it, section 5.15, E7). A restart or a reload sends nothing by itself and judges nothing for a moment already past (a reload that moves `time` to a moment just past included): a `time` that passed while Home Assistant was down, or while it was starting, is not made up. A day that waited stays waiting across a restart and is judged at the next arrival (or return of the readings) before `catch_up_until`; a day neither judged nor waiting, and past `time`, is lost. A date after today was stored by a clock that was ahead and is dropped. The judged day is written to the state file before the message is sent, so that a stop cannot send it twice; a stop between the two loses that morning's message. The day is the local date, `time` is a local time: on the day the clocks go forward a `time` in the skipped hour is judged at the moment after the gap begins, on the day they go back a `time` in the repeated hour at its first, and the reminder sends once on each. |
| A9 | **It changes nothing else.** No room's target, mode or schedule, no row of the decision table, no mould level; "Mould risk" and "High humidity" are as they were. A home without the block behaves, reads and stores as before: no entity, no state key, no message. An error in the feature is caught by the interface's guarded helper, logged once and shown under `failing` in the diagnostics; it leaves the timer, the state file and the guard working, and the day waiting (A2). The diagnostics leave out the days (A8), which say whether anybody was home. |
| A10 | **A weather warning.** While a warning of storm, thunderstorm or rain of any level is in force (read as M13 reads it, levels aside), the day waits, `last` `waiting_warning`. It waits for a warnings sensor that cannot be read as M13 does, at most 5 minutes. It is judged once the warning ends or is taken back before `catch_up_until`, else it ends without a message (`warning`): no 24-hour limit is needed, since a day left out does no harm and the switch says why. A message already sent stays when a warning begins. |

**Configuration and entities.** Sections 5.1, 5.2 and 5.7 hold them as the contract; in short:

| Key in `heating.yaml` | Meaning |
|---|---|
| `outdoor_humidity` | Optional: a `sensor` in %, and refused without `outdoor_temperature` (section 5.7). |
| `airing_reminder` | Optional; without it nothing of this subsection exists. It needs `outdoor_humidity` and `mould`. `airing_reminder: {}` takes every default. |
| `airing_reminder` › `time` | `"08:00"`, any `HH:MM`, local time (A3). |
| `airing_reminder` › `dew_point_gap` | 3.0 K, from 0.5 to 15.0: how far the outdoor dew point must lie below the room's (A4). |
| `airing_reminder` › `catch_up_until` | `"11:00"`, any `HH:MM` not before `time`: the latest moment a judgement held back by A1 or A2 can still be made (A3). |
| `airing_reminder` › `surface_from` | 70.0 %, from 50.0 to 95.0: a room is named only when its estimated surface humidity is at least this (A4). |
| `airing_reminder` › `max_rooms` | 3, from 1 to 10: the most rooms named (A5). |
| `airing_reminder` › `recipients` | A list of notify actions such as `notify.mobile_app_<phone>`, each once; empty by default, which is the one phone of `input_text.cave_notify_service`. A list replaces that default: name every phone, the first included (A7). |

| Entity | Purpose |
|---|---|
| `switch.cave_airing_reminder` | On: the reminder judges each morning. Kept across restarts, on the first time it appears. Attributes `rooms` and `last` (section 5.2, A6). |

It exists while `airing_reminder` is configured; unique ID `home_airing_reminder`, named in English and German. A reload that drops the block removes it and forgets its state.

**A second recipient later:** `recipients` replaces the default phone, so the list names both: the first phone's `notify.mobile_app_<phone>` and the second's, found under Developer tools, Actions.
Adding only the second phone to an empty list would leave the first without the message.

**Why `catch_up_until`, `surface_from` and the dew point.** The owner decided on 22 December 2026: a morning nobody is home at is judged at the first arrival before 11:00, so that the reminder is for the person who is there; `surface_from` stays at the guard's level `elevated`, so that a room is named only when the guard already counts it as at risk; and the mould guard's M3 does not use the outdoor humidity, since the outdoor humidity only decides whether airing dries a room, which is this subsection's question and not the guard's.

**Testing like the heating.** A1 to A10 are tested in a pure module with simulated time: the dew point against the table of DIN 4108 the guard's tests use, the gap at and a tenth of a kelvin below, the ranking, ties and cut, the text, every combination of home, holiday and readings at `time` and at a catch-up, restarts, reloads and the two days the clocks change.
In Home Assistant, on fake thermostats and stand-in sensors: the entity, the message through `script.cave_notify` with its button and for each recipient, the switch, a failing feature, a home without the block; and in the notification package's tests, `notify_service` with the phone app and another notify action.

### 5.15 Summer hints

Planned on 23 December 2026 and built by work package 87: one pure module, `summer_hints.py`, and one entry in the controller's list of features.
On warm days two hints: in the evening "open the windows" once it is cooler outside than in the warm rooms, in the morning "close them" once it is warmer outside than inside.
For a room marked `damp_in_summer`, such as a cool basement, a sensor and a warning while airing would bring damp in.
It only tells: nothing that heats, cools or switches changes (E15), and an error in it is caught by the interface's guarded helper (`features.py`).

**The two hints**

| ID | Rule |
|---|---|
| E1 | **Which rooms.** Every room of `rooms` and `watched_rooms` with a `temperature_sensor`, but for those marked `damp_in_summer`. A thermostat's own reading is never used. |
| E2 | **Warm days** are told by what was measured: the last completed day is yesterday, has a valid mean (section 5.7, S1) and it is at least `day_from`. Otherwise there is no hint that day, so the first warm day of a spell has none. |
| E3 | **The evening hint** is due within `evening` when it has been at least `cooler_by` cooler outside than in a room at `room_from` or above (E5). It names those rooms, warmest first, at most five and the number of the others, without those whose contact says the window is open. Sent at most until the end of `evening`: no message at night. On a high day of pollen it ends with one line (section 22.7, U18). |
| E4 | **The morning hint.** Concerned are the rooms of `sensor.cave_open_windows`, and those named the evening before unless their contact says closed (a guess and a detection can miss an opening), in both cases rooms of E1 at 22 °C or above. The hint is due within `morning` when it has been warmer outside than in the coolest of them (E5). "Close the windows" names only rooms whose contact says open and that are no warmer than it is outside; the others no warmer than outside are "perhaps still open". For a warmer room it says that an open window can stay open until it is warmer outside than inside there. |
| E5 | **A sensor in the sun reads high.** With `weather` set, the hint to open needs both sources to be cooler, the hint to close both to be warmer; a source without a fresh value leaves the other to decide. Where only a sensor decides, the text says what it reads, not how warm it is; the number shown is the one both sources agree to (the warmer in the evening, the cooler in the morning). A comparison must hold 15 minutes without a break, counted anew after a restart. |
| E6 | **When it stays silent.** No hint to open while a cooling unit cools or did in the last 30 minutes (`hvac_action` of `climate.cave_cooling_<room>`), for any room, but for the one to stop cooling (E17); while a warning of `sensor.cave_weather_warnings` of kind `storm`, `thunderstorm` or `rain`, firm or in advance, holds or begins before 07:00; and while the window reminder would soon ask to close again. That is told by the reminder's own rule (W5), on what it judges and on the hint's two sources: it holds nothing back with the home mode `off` or the reminder switched off, and a missing outdoor temperature counts as cold, as it does for the reminder. The morning hint leaves out a room whose unit cools. A unit or a warning that is unavailable holds nothing back. A unit or a warning that would have held back a hint already sent takes it back (E15). |
| E7 | **Beside the airing reminder** (section 5.14). Once the morning hint was sent, the reminder does not judge that day (`last`: `warm_outside`), unless the reminder is switched off. If "Airing" was sent first, the morning hint waits until an hour after it; where that hour ends after `morning` does, the hint may still go in the 15 minutes after it. |
| E17 | **Night air instead of cooling** (work package 98). While a unit cools, or did in the last 30 minutes, the evening hint says to switch the cooling off on the dashboard first and then open the windows, under E2, E5, E11, E13 and the warnings and the window reminder of E6; it is that day's evening hint, with its id, and has no button. A unit that does not cool is one of them only while it rests: its `climate` entity is not `off` and its `reason` (14.5) is `idle`, `start_delay` or `protection`. With any other, as after an off on the dashboard or at the remote (C9), or a unit out of reach, it counts as switched off: E6's 30 minutes apply and then the plain hint. **The reason to speak is the cooling:** a cooled room needs no `room_from`. It counts and is named when it is at 22 °C or above (E4's limit; below that the warmth is welcome) and both sources have been at least `cooler_by` cooler than it for 15 minutes without a break, by the `current_temperature` of its `climate` entity (C3; E12's 90 minutes do not apply to it: it is as old as C3 allows, a room sensor up to the cooling's `sensor_stale`, else the unit's own reading), also while its window's contact says open, since the unit's hose holds it ajar. Every other room is named only as E3 says. If outside is not that much cooler than the room of each of these units, or a temperature is missing, E6's silence holds. A unit that cannot be reached is not counted. **Humid air:** with `outdoor_humidity` and a fresh `outdoor_temperature`, an outdoor dew point of 16 °C or above (`mould.dew_point`) keeps it silent, since such air brings back what the unit dried; without them the humidity is not judged and the message says that it is not known. After a unit cooled on that day, the plain hint keeps this limit too, so that the two never say the opposite; a home without a unit has no such limit. A hint already sent is not taken back because the air turns humid. The message is not removed because a unit cools, stops or starts again (E15); it goes when it has been warmer outside than in the coolest room it named. A cooled room should use its heating room's id; under another id the two are matched by their names for the morning hint, and a cooled room without a `temperature_sensor` in `heating.yaml` gets no morning hint. Nothing is switched. |

**A damp room**

| ID | Rule |
|---|---|
| E8 | **Airing brings damp in** while the outdoor dew point is at least 1.0 K above the room's dew point, or at or above the assumed temperature of the coldest wall (E9) and at least 0.5 K above the room's dew point. The wall counts only for air damper than the room's: air that is not takes damp with it, however cold the walls are. It ends when the outdoor dew point is at or below the room's. Between, the last state holds; with none stored it is on. |
| E9 | **The coldest wall is assumed** `wall_below` colder than the room's air. Nothing measures it: a message that rests on it says that water would "probably" settle on the walls. The mould guard's surface temperature (M4) is not used. |
| E10 | **When it tells.** At the change to damp, between 07:00 and 21:00, at most once in 7 days; a change at night is told at 07:00 if it still holds. A first judgement, with no state stored, is no change. When the room's window is open while it is damp, once a day, stated for a contact and "may be open" for a guess or a detection. No message when it ends. Between the limits of E8 nothing is said. A message that is no longer true is removed, without a sound, from the interface and every recipient's phone: the room's message once airing has done no harm for 15 minutes, the window's also once a source says something of the window and none says open, and the message of a room that loses its mark. And each ends without a reading too: the window's at the latest at the end of its day, the change's at the latest 7 days after it was sent. |

**For all three**

| ID | Rule |
|---|---|
| E11 | **At most one message of each kind a day**, by the local date: the evening hint, the morning hint, and for each marked room the change to damp and the open window. If both of a room's are due at once, only the one about the open window is sent, and it counts as both. |
| E12 | **Fresh readings only.** For the two hints and the outdoor readings a reading counts while its sensor was heard from in the last 90 minutes (or `sensor_stale` or `outdoor_stale`, if shorter); for the marked rooms' own sensors `sensor_stale` applies. A room without a fresh reading is not named. Without a fresh outdoor temperature nothing is sent; the damp room uses `outdoor_temperature` only, and without the outdoor humidity nothing about damp is sent. |
| E13 | **Somebody is home**, by the airing reminder's test (A1). Otherwise a hint waits for the first arrival within its hours and is judged anew then. A holiday sends nothing. |
| E14 | **A restart sends nothing by itself.** The state file keeps the switch, the date of each kind's last message, the rooms of the last evening hint, which messages still stand, the damp state, a change not yet told, when a unit last cooled, and each unit, whether the last evening hint was the one to stop cooling and `last`. The date is stored before the message is sent. A stored date ahead of the clock counts as today, at a start and while running; a clock that falls far behind, at a start or while running, can so cost one second message that day. The diagnostics leave out the dates, moments (`units_cooled` among them), `night_air` and `last`. They also leave out the rooms of the last evening hint and whether it still stands (`evening_rooms`, `evening_open`), the morning hint's room (`morning_room`), which messages about a damp room stand (`damp_stands`) and what is still to be told (`pending`). |
| E15 | **It only tells.** Ids `cave_heating_summer_windows` for both hints, so the later replaces the earlier, and `cave_heating_damp_<room id>`. None goes to the TV. A message is removed from the interface and every recipient's phone (`script.cave_notify_clear`) once it is no longer true. The evening hint, unless the morning hint replaced it: when it has been warmer outside than in the coolest room it named for 15 minutes; at once when a unit starts to cool (not the one to stop cooling, E17), or when a warning of E6 holds or begins before the 07:00 after it (from that 07:00 on: once one is in force); at the latest at the end of `morning`. It is not sent again that evening (E11). A cold window reminder does not take it back. The morning hint: when it has not been warmer outside than in the room it named for 15 minutes, at the latest at the end of its day. A damp room's: as E10 says. Removing the block removes the messages. |
| E16 | **One advice.** For a room marked `damp_in_summer`, "Mould risk" and "High humidity" say, in all three states of `binary_sensor.cave_<room>_airing_damp`, in place of the advice to air: "Air briefly with the window wide open, but only while the dashboard shows that airing does no harm." A message stands for days and is not rewritten, so the one sentence is true whenever it is read, and "Mould risk" and "High humidity" never advise the opposite of the room's damp message. A guarded room without the mark gets "Air it when it is cooler and drier outside, such as early in the morning." in "Mould risk" while the block and `outdoor_humidity` are configured and the outdoor dew point is at or above the room's (A4's two values). The rest of the messages, the levels and limits are unchanged, and this holds with the switch off too. |

**Configuration.** Optional; without it nothing of this subsection exists. It needs `outdoor_temperature`.

| Key of `summer_hints:` | Meaning |
|---|---|
| `room_from` | 25.0 °C, from 15 to 35: a room this warm is worth cooling (E3). |
| `cooler_by` | 2.0 K, from 0.5 to 10: how much cooler outside than the room (E3). |
| `day_from` | 18.0 °C, from 5 to 30: yesterday's mean that makes a warm day (E2). |
| `evening` | `"18:00-22:30"`, local time, the first before the second (E3). |
| `morning` | `"06:30-12:00"`, as above (E4). |
| `weather` | none: a second outdoor source, a `weather` or `sensor` entity, not the `outdoor_temperature` (E5). |
| `wall_below` | 2.0 K, from 0 to 6: how much colder than the room's air its coldest wall is assumed (E9). |
| `recipients` | As the airing reminder's (A7). |

The entities are in section 5.2.

### 5.16 Weak radiator check

Work package 88. It tells when a room warms up clearly slower than it used to, and tells that apart from a building whose heating is off.
It only tells: it sends nothing to a thermostat and changes no target, lead or schedule.
Its configuration is in section 5.1, its entities in 5.2. A failure in it is logged once and does not reach the heating.

**What it reads.** The warm-ups the pre-heat records (section 5.9, P4), also while `switch.cave_preheat` is off.
While one runs, and for the 30 minutes before, the check itself notes the room's window as `sensor.cave_open_windows` sees it, the guess too, and the thermostats' own reading.
Both stay in the state file until the warm-up's line is written.

**The rules.**

| ID | Rule |
|---|---|
| Q1 | **The figure** of a warm-up is the time from the thermostats' confirmation until the room is 1.0 K warmer than at its start. One that ends before that has the figure "at least" the time it ran. |
| Q2 | **Which count.** Not one with any cause of P5 but `reason`, not one without the thermostats' confirmation, not one that started less than 1.5 K below the comfort temperature, not one with an open window noted from 30 minutes before its start, not one in the home's no-heat time (P6). One that came late (`no_heat`) counts if another room's warm-up that overlapped it rose in its usual time; one that ended because the reason changed counts if its "at least" is already slow. |
| Q3 | **Like with like:** the room's earlier warm-ups on the same basis (room sensor or thermostat), with an outdoor mean within 5 K, started at most 1 K colder, and begun at most 90 minutes earlier or 10 minutes later in the day. One that began later had hot water sooner after the boiler's day began, so it is no fair measure. At least 8 are needed. A warm-up without an outdoor mean is neither judged nor compared with. One in which the full target of section 5.13 was sent is compared only with such ones, and one without only with those without: after `full_warmup` is set or taken out, the check says nothing of the room until there are 8 of the new kind. |
| Q4 | **Slow:** at least `slower` times the median of the like ones and at least 15 minutes more. A warm-up in which the room did not rise by 0.5 K in 4 hours is slow without like ones once the room has 8 of any kind. An "at least" below the limit is not judged. |
| Q5 | **The room is `slow`** when 4 of its last 5 judged warm-ups, all from the last 21 days, were slow, and `ok` again after 3 in a row that were not. The five, and all while the room is `slow`, are not compared with. A verdict is fixed when given. `learning` until 5 were judged since the last new start. `unclear` when the like ones of the newest scatter by more than half their median; it is never told and never ends `slow`. |
| Q6 | **All rooms slow is the building.** A day on which more than half of the judged rooms, and at least two, were slow counts for the building and for no room, and is left out of every room's five and comparison. A day is judged when it is over, so a room's message comes the next morning from 08:00. The lines of every comparison count here, so a room that begins anew does not hand the building's days of the past to the others. After 3 such days within 7 the building's message is sent. Messages about a single room are then held for 28 days, except for a room of which 4 of the last 5 judged warm-ups were slow "at least" figures, which hardly ever warmed. The hold only postpones: if the building stays weak, a single room can be told after four weeks. The building's message is removed once 3 days or more were judged in the last 7 and none of them was the building's. |
| Q7 | **No heat at all** is told the same morning, from 07:00: at least two rooms have warmed up for 2 hours without a rise of 0.5 K, no room whose warm-up began in the last 4 hours has risen, and at least 5 earlier warm-ups of each named room at this time of day had risen in half that time. Only rooms whose sensor, if any, was heard from an hour after the start, whose thermostats confirmed and whose warm-up has nothing against it. A message replaces it when a room rises; else it is removed when a named room is 0.5 K above its start, at the latest at midnight. Once a day. |
| Q8 | **One room only.** Where no other room can tell the building's heating apart, the message names both causes. |
| Q9 | **How often.** Once when a room becomes `slow`, once more after 4 weeks if it still is and a warm-up of the last 7 days was slow. A room that was `ok` in between is told again no sooner than 4 weeks after its last message. Between 08:00 and 21:00, except Q7. While a room is `slow` and its own message was sent or is about to be, the pre-heat's "doubtful" for `not_reached`, `late` and `low_level` is not sent for it; while that message is held back (Q6, or the four weeks above) the "doubtful" is sent, so that one matter gives one message and never none. |
| Q10 | **The advice** says how many times as long the room took ("at least" where one of the slow figures is one), what the radiator feels like for each cause, and links to the room's page. |
| Q11 | **A hint** where the room has a sensor of its own and earlier warm-ups show the two apart: the thermostat's reading rises as before while the room does not (`covered`), or neither does (`cold`). Not before 8 earlier warm-ups have the reading. |
| Q13 | **A new start:** another room sensor or thermostat, or the button, begins the comparison anew. The old lines stay and are not used. |

**Its memory** is in the book's store (section 5.8); a room that is taken out of the file loses its lines.
At every start it adds the pre-heat's warm-ups that are not yet in the list.
Those the check did not watch serve as comparison only.
What was told, and when, is in the state file, so a restart loses and repeats nothing.
While the clock is behind what was counted (I8), the check pauses.

**Messages** go through `script.cave_notify`: `cave_heating_radiator_<room id>` (removed when the room is `ok` again or the button is pressed), `cave_heating_radiator_building` and `cave_heating_radiator_no_heat`, to the phone of `input_text.cave_notify_service` or to each of `recipients`.
A removal goes through `script.cave_notify_clear` to each of those, also after a restart.
A room with the id `building` or `no_heat` has the id `cave_heating_radiator__<room id>`, which no other message can make.

**What stays uncertain.** No device here measures the radiator.
An open window that no contact reports, or a door now left open, looks like a weak radiator.
A room without a sensor of its own shows a cold radiator, not a covered one.
A radiator that was weak from the beginning, or one that weakens very slowly, counts as normal.

- **Half power in a room that warms up quickly is often not told.** A room that took 30 minutes takes about 45 at half power; `slower` 1.6 asks for 48 (a lower `slower` tells it sooner).
  In the simulator, rooms that warm up in about 30 minutes were not told with the plain schedule in three of three winters; with pre-heat they were told in all three, but only after 7 to 10 judged mornings.
  Rooms that take about an hour were told after 4 or 5 judged mornings with the plain schedule; with pre-heat after 5 in two winters and not in the third.
  Where every room is at half power and warms up quickly, nothing at all may be told.
- **The building's message and a room's.** The 28 days of Q6 only postpone.
  If the building's heating stays weak, a single room can be told after four weeks, although the building is the cause.
  A radiator that really is weak may be told up to four weeks late.
  One that hardly warms at all is told in spite of the hold, but not while the building is still weak: its days are then the building's days.
  The hold does not help where a room's message comes before the building's, or where only one room is slow on enough days.

### 5.17 Dry air

Planned and built by work package 94 (23 December 2026): one pure module, `dry_air.py`, and one entry in the controller's list of features, directly after the airing reminder.
In cold weather, when a room's air has been below a limit for days, one message names the dry rooms and says what helps.
The hint itself moistens nothing: what it can change is a window left open for long in the cold and a room kept warmer than needed.
It only tells.

**The figures.** The Umweltbundesamt gives 30 to 60 % as the humidity of a home, and says it can drop to about 20 to 25 % for a short time in a school in winter ([Lüftungskonzeptionen in Wohngebäuden](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/fb_anforderungen_an_lueftungskonzeptionen_in_wohngebaeuden_bf.pdf), [in Unterrichtsgebäuden](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/uba_empfehlungspapier_lueftung_unterrichtsgebaeude_final_bf.pdf), read on 23 December 2026).
So 30 % has a source and the default 35 % has none: it is a margin above it, for a hint while something can still be done and for the error of a cheap sensor.
Three days are a choice.
Outdoor air of 80 %, warmed to 20 °C, has 21 % if it came in at 0 °C and 42 % at 10 °C ([Schimmelleitfaden](https://www.umweltbundesamt.de/system/files/medien/4031/publikationen/240513_uba_fb_schimmelleitfaden_0.pdf)), so only cold days count; the same guide advises against drying laundry in humid rooms in the cold season, and to air when it dries in a closed one, so the message advises it for dry rooms only, which are the ones it names.
Air a degree cooler has a few points more humidity ([BAuA](https://www.baua.de/DE/Angebote/Publikationen/Fokus/Luftfeuchte.pdf?__blob=publicationFile&v=2)).

| ID | Rule |
|---|---|
| DA1 | **Which rooms.** Those the mould guard covers (M1), heated and watched, but not one marked `damp_in_summer`, whose own message may say the opposite. So a bathroom or kitchen with `mould: false` is left out, and "High humidity" leaves out every room of this subsection (M11) while `cave_heating` runs. |
| DA2 | **The day's figure** is the mean of the room's humidity over a local calendar day, weighted by time (S1), whatever `summer_day` says. It is valid when the sensor had a fresh reading (M2; above 0 and not above 100 %) for at least 75 % of the day. The time Home Assistant was stopped or starting counts as unknown. |
| DA3 | **A room is dry** when yesterday is valid and its last `days` valid days, all among the last `days` + 2 calendar days, each have a mean below `below`. A day that is not valid is skipped. The room stays dry until a valid day has a mean of at least `below` + 3, or until none of the last `days` + 2 days is valid. A room with another humidity sensor in the file begins anew. The limits here and in DA4 are compared with the airing reminder's tolerance (1e-9), so a mean of exactly 35.0 % is not dry, one of 38.0 % ends it and 10.0 °C is not cold. |
| DA4 | **Only on cold days.** The home mode is not `off`, and yesterday's outdoor mean is valid and below 10 °C, and below `day_from` where the summer hints are configured (section 5.15). Without yesterday's mean nothing is sent. |
| DA5 | **Damp wins.** When the message is sent, a room is not named while the guard's level for it is not `low` or is not known now (no present reading), its "Mould risk" message is in force, or today's "Airing" message named it. |
| DA6 | **One message a dry spell.** The home's spell begins when a room becomes dry and ends when none is. In each spell one message is sent, at the first evaluation from 08:00 to 21:00 at which somebody is home (A1), no holiday is in effect and DA4 and DA5 leave a room. It names every dry room not held whose mean of yesterday was below `below`, driest first, at most five and the number of the others. If no such room is left, nothing is sent and the spell stays untold. A room that becomes dry later in the spell is not told; the switch shows it. Between two messages lie at least 14 days, also across spells. |
| DA7 | **What it says.** Title "Dry air", id `cave_heating_dry_air`, the button "Open dashboard" as A7 has it, not on the TV. The figures are yesterday's means in whole percent. "The air has been dry for days: Room A about 31 %, Room B about 33 %. When it is cold outside, air only briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, or laundry drying in the room, raises the humidity a little." It says nothing about health, names no time to air and asks nobody to open a window, so it needs no hold for a weather warning (A10). |
| DA8 | **How it ends.** The message is removed without a sound from the interface and every recipient's phone (`script.cave_notify_clear`) as soon as a room it named is no longer dry, is named by today's "Airing", has its "Mould risk" in force or has left the file; when the home mode is `off` or yesterday's outdoor mean is known and not cold; when the switch is turned off, the block is removed or the recipients change; and at the latest 7 days after it was sent. A level that is only `elevated`, or `high` for less than the guard's `high_for`, does not remove it: no message speaks against it yet. No message tells the end, and it is not sent again in that spell. The check runs in the same evaluation as the guard's and the airing reminder's and after them. |
| DA9 | **A restart sends nothing twice.** The state file keeps under `dry_air` the switch, each room's sensor, running day, the days of the last `days` + 2 dates and whether it is dry, whether this spell was told, `last`, whether that message stands, since when and to whom. All this is stored before the message goes; a message removed between the storing and the sending is not sent. The running days are stored as the outdoor temperature's (S8): when they begin, at a clean stop and at least every hour in between, not at every reading, so a power cut loses at most what was counted since. A date ahead of the clock counts as today. After a restart the message is not shown again in the interface; the copy on the phone stays, and DA8 still removes it. The diagnostics leave out `last`, whether the message stands, since when and to whom, and whether the spell was told. |
| DA10 | **It only tells.** No target, mode, schedule or level changes, and no rule of the guard, the airing reminder or the summer hints. While the switch is off the days are still counted. An error is caught by the interface's guarded helper and tried again after five minutes. |

**Configuration and entities.** Sections 5.1 and 5.2 hold them as the contract. A home without the block has no entity, no key in the state file and no message.

| Key of `dry_air:` | Meaning |
|---|---|
| `below` | 35 %, from 20 to 40: a day whose mean is below this is a dry day. |
| `days` | 3, a whole number from 2 to 7: how many dry days make a room dry. |
| `recipients` | As the airing reminder's (A7). |

### 5.18 A note of what is open or on

Built by work package 90: one pure module, `leaving.py`, and one entry in the controller's list of features, before the window reminder.
When everybody has left, one message says what is still open or on.
If nothing is, there is no message.
It only tells.

**When**

| ID | Rule |
|---|---|
| J1 | **Left.** The home is left when every `presence` entity has said "not home" for `after`, without a break and by the rules of section 5.4 (an unavailable one counts as home once its grace time is over). Guest mode counts as somebody at home (section 5.19, G8). |
| J2 | **At night only the away delay counts.** From 22:00 to 06:00 `away_delay` is used in place of `after`: when `after` ends in these hours, and when a departure is judged late within them. |
| J3 | **"Leaving now" is certain.** When the home mode changes to `away` from `auto` or `off`, the note is judged at once (J8). The phones' departure afterwards gives no second one. |
| J4 | **Once per departure.** What is open or on is looked at once. The next departure counts only after a presence entity has said "home" for 10 minutes without a break, or after the home mode was taken back from `away`; after the mode was taken back, only an absence that begins later counts. After "Leaving now" the 10 minutes count only from a return, not from phones that have not left yet. A home where nobody was ever seen has no departure. |
| J5 | **A holiday holds nothing back.** The beginning or end of a holiday is no departure. |

**What**

| ID | Rule |
|---|---|
| J6 | **Windows.** One source decides for each room, as in `sensor.cave_open_windows`. A contact that says open: "Window open". A contact that fell silent while it was open (the opening of W2), a guess or a thermostat's detection: "Maybe open". A guess or a detection is named only while W5 lets reminders through (with the defaults of the window reminder where it is not configured), and of rooms that share their air (W16a) only the one whose notice was sent. A contact counts in every weather unless `only_when_cold` is `true`. A room with `window_reminder: false` is left out. |
| J7 | **Machines.** With `machines`, one whose `sensor.cave_laundry_<id>` is `running`, by its name; the entities are found through the registry. Not one that is done or stopped. |
| J8 | **What else is on:** the entries of `also` whose state is `on`, by their names. For the TV only the name is said, never what is playing; `tools/tv.py` lets the TV's `tv` entity be named here and nowhere else in `heating.yaml` (section 23.3). If an entry of `also` is `on` at "Leaving now", the whole note waits 30 seconds, since "Everything off", the end of the music and F17 (section 23) switch the TV off by themselves; everything is read then. If the home mode is taken back within them, there is no note. |
| J9 | **No matter twice.** While the block exists, W6 sends nothing; for a room the note named, the next reminder of W3 is due at the earliest `repeat_every` after the note, and a detection's one notice that was not yet sent is dropped; without `recipients`, a room whose reminder or notice reached the phone in the last 15 minutes is left out. A room whose reminders were stopped (W12) is named. |
| J10 | **What it never says.** Not that all windows are closed, not that all is well, not that something was not reachable. No message means "nothing known". |

**The message**

| ID | Rule |
|---|---|
| J11 | **To whom.** To all `recipients`, the same text; without them the phone of `input_text.cave_notify_service`. Not on the TV (F14). |
| J12 | **The lock screen.** No text, title, id or button says that nobody is home, that somebody left or since when. The note comes only at leaving, so whoever knows the system can tell; the guide says how to hide the text on a locked phone. |
| J13 | **The text**, one sentence per part that has an entry, at most five names a part and then the number of the others: "Window open: Room A.", "Maybe open: Room B.", "Still running: Dryer.", "On: TV." Title "Open or on", id and tag `cave_heating_leaving`, the button "Open dashboard" to the rooms' view. |
| J14 | **Somebody returns.** Home before the time is over: no note. A return afterwards (a change from "all gone" to a presence entity saying "home"), or the home mode taken back from `away`: the note is removed from the interface and each phone. It is also removed once nothing it names holds any more (what is not known still holds), after 12 hours, and when the block is taken out. It is never sent again or extended. |
| J15 | **A restart repeats nothing.** The state file keeps the departure, what the note named and the switch, and the departure is marked as judged before the message is sent. A departure that could not be judged when it was due, because Home Assistant was stopped, is judged only within an hour of its start. When the phones left during a stop, its start cannot be known: it counts from the start of Home Assistant, and the note, which is still true, comes `after` that. |
| J16 | **It only tells.** It switches nothing, and no rule reads it. |

### 5.19 Guest mode

Built by work package 103: step 1 in `guest_mode.py`, step 2, rule G12, in the controller and the schema, step 3, the question about a new phone, in `guest_devices.py`, each one entry in the controller's list of features.
While a guest stays, the home does not shut down when the residents leave, and one switch does it.
Only a room that is marked for it cools down then (G12).
The switch is an `input_boolean` that the household names under `guest_mode` in `heating.yaml` (section 5.1); it may be the schedule of a guest room.
Without the key nothing of this subsection exists.

| ID | Rule |
|---|---|
| G1 | **It only holds back.** Guest mode switches no device. While it is on, the home is not set back; what a schedule, a pre-heat, the cooling or the dusk rule then does is what it does with somebody home. It comes after the summer mode, a room that is off, a window pause, a boost and an override, and changes only rows 4b, 4c and 5 of section 5.3. A room of G12 keeps its row 5. |
| G2 | **It counts as presence.** While it is on, `binary_sensor.cave_home_occupied` is `on`. When it goes off with every entity of `presence` gone, the away delay begins at that moment. Without `presence` the home counts as occupied whether guest mode is on or off: the helper is never one more reading beside an empty list. The attribute `presence` does not name it. |
| G3 | **The residents are counted apart,** over `presence` alone and by section 5.4, and the state file keeps since when they are gone. Without a stored start it takes over since when the home had nobody; without that too, with everybody gone, it counts from now, and until a phone has said "home" this absence counts as complete for H5 and G9 sends nothing for it. Without `presence`, nobody is known to come home. |
| G4 | **A lost helper keeps its last reading,** also across a restart. The reading belongs to the entity named in the file: another one starts without a reading, which counts as off. A helper that does not exist raises a repair notice, which says so where its last reading was on. |
| G5 | **The home mode `away` and guest mode exclude each other.** While it is on, `away` is refused with a sentence; `off` stays possible. A helper that says `on` in a home that is `away`, after Home Assistant has started, sets the home mode to `auto`, with the effects of "Back home". A kept reading does not. |
| G6 | **A holiday waits.** While it is on, no holiday and no warm-up is in effect, `sensor.cave_holiday` shows `planned` with the real dates, and no message of H7 is sent. When it goes off within the holiday, the phase that the time asks for begins at once. For H5 and H7 only the residents count as somebody home, so with everybody gone the warm-up runs, and with a phone home it ends the holiday. A holiday whose end passes meanwhile is over as by H5. The end button also ends a waiting one. |
| G7 | **Switching it on is no arrival,** for the dusk lamps (B9) and the TV's music (F8). The residents' return starts nothing either. |
| G8 | **Its end is a departure.** For the note at leaving (J1, J4) guest mode counts as somebody at home; switched off in an empty home, the note comes after its `after`. |
| G9 | **The residents hear that it is on when they leave.** When they have been gone for 10 minutes, from 22:00 to 06:00 for the away delay, while it is on, one message comes. At most one a day, never lost, only later: if the day's message has been used and the residents are still gone while guest mode is on, it comes at 08:00 the next morning, once, and never between 22:00 and 08:00; a phone that is back or guest mode going off cancels it. It is removed when a phone itself says home again or guest mode goes off. Switched on after they left, it needs none. |
| G10 | **It is not forgotten.** Once it has been on for `remind_after` days, a reminder comes at the first evaluation from 18:00 to 21:00, and again after as many days, whoever is home. It is removed when guest mode goes off. A start in the future counts as now. |
| G11 | **Every safety rule stays.** The window pause, the mould guard, frost, the problem sensors, the laundry and the silent-server alarms do not read guest mode. |
| G12 | **A room the guest does not use** (`guest_mode: false`, section 5.1) follows the residents (G3): once they have been gone for the away delay it is at the away temperature (row 5 of section 5.3), also while a holiday waits, and when one of them is back it follows its schedule. While guest mode is on a holiday waits (G6), so such a room never gets the holiday temperature or a warm-up then, and none begins earlier for it. Once guest mode is off it takes part in a holiday as every room does; until the home's own away delay has run (G2) it stays set back rather than warming up in between. A tracker that is lost counts as home (section 5.4), and a first start that knows nothing of the residents counts their absence from then. The window pause, the mould protection and frost apply in it as ever, an override set in it while it is set back waits, its sensor correction moves as in a home that is away (5.13), its lamps stay as they are and its cooling goes on (C7 reads only the home's sensor). |

Both messages have the title "Guest mode", the id and tag `cave_heating_guest_mode`, so the newer replaces the older, and the button "Open dashboard".
They go to `recipients`, without them to the phone of `input_text.cave_notify_service`, at once and not with the daily summary.
No text names a person or a device, or says that nobody is home or that a guest is alone.
The diagnostics leave the reading, the moments and what was told out, as they do for presence.
When the key is taken out, the home takes over since when the residents have been gone, so a home that is left counts as empty at once, and the warm-up of a holiday that waited runs on.

"Leaving now" and a holiday give way because each would leave a guest in the cold.
It never ends by itself: a date that is too early would leave the guest in a cold, dark home.

**A new phone asks** (`ask_new_devices: true`).
Without it nothing listens to the registry and nothing is kept, and what was kept before is dropped with the next write of the state file.
It needs a router integration that makes a device and a `device_tracker` for each client, such as FRITZ!Box Tools with its network device tracking.

| ID | Rule |
|---|---|
| G13 | **It asks and decides nothing.** A new phone leads to one message, "A new phone (Pixel-9a) is on the Wi-Fi. Is a guest staying?", with the title "Guest mode", the id and tag `cave_heating_guest_question` and one button, "Open dashboard", to `recipients` as the messages above. Nothing listens for an answer. Several phones of one question: "New phones (A, B) are on the Wi-Fi. Is a guest staying?", at most three names, then "and N more". A name is read from the device registry when the question is asked, by the hash of the address, the owner's (`name_by_user`) before the router's. It is whatever the phone's owner chose: one line of plain text, without control, format or direction characters, angle brackets and any "&" that could begin an HTML entity (before "#" or a letter), with at most two combining marks in a row, at most 40 characters ("…" when something is missing), and escaped in the notification in Home Assistant (section 6). A router's "PC-" name, a UUID, a hash, an empty name, one that holds a network address (also with dots), an IP address (version 4 or 6) or a web address (`://` or `www.`), in full-width characters too, and a device that has left the registry give no name; where no phone of the question has one, it says "A new phone is on the Wi-Fi. Is a guest staying?". |
| G14 | **What counts as a new phone.** First a new client: a `device_tracker` that is created in the entity registry, whose device has no identifiers of an integration, has a network (MAC) address that no other device with identifiers has, and has no other enabled entities than device trackers, switches and buttons (`fritz` registers a client's link sensors, disabled, before its tracker). An update of an entry (a rename, a new entity id, a tracker enabled) is not one. Not counted: what comes while Home Assistant starts; what comes in the first hour after the router's integration was added; more than five clients, phones or not, within ten minutes; and a phone that was asked about before. **Then whether it is a phone,** from its names in the registry (the router's, and the owner's where there is one) and its address, by words, split also where letters and digits meet. A word of another thing (computer, tablet, television, camera, printer maker, watch, console, plug and the like) says no, whatever else the names and the address say; so does a word that begins with "macbook" or "shelly" or ends in "laptop", "notebook", "kamera", "fernseher" or "tv", and a Samsung number "SM-P", "SM-T", "SM-X" (tablets), "SM-L" or "SM-R" (watches) followed by digits. A phone's word, a Samsung number "SM-A", "SM-F", "SM-G", "SM-M", "SM-N" or "SM-S" followed by digits, or "Mi" or "Xiaomi" with a number says yes; every other word counts only whole. Where the names say neither (the router's "PC-" name, a UUID, a hash, nothing, a person's name), a private (locally administered) address says yes, which phones use by default. The lists are in `guest_devices.py`. **A phone that shows up again is not new:** another device of the same address that already has a tracker (another router integration listed it before; of two that list a new phone at the same moment the first finds none, so one question comes, unless the first says nothing of a phone and only the second does), or another router's client, its tracker enabled or not, or a phone with the app carries one of its names, compared without case, spaces and marks. A name that many phones share, nothing but a phone's or a maker's word such as "iPhone", counts so only while that other one is away (its enabled tracker says neither `home` nor `unavailable` nor `unknown`); otherwise it asks. A router's "PC-" name is not compared. |
| G15 | **One question at a time, one a day.** Phones that join within ten minutes, or while a question is open, are one question. It is asked ten minutes after the first of them, from 08:00 to 22:00, else at 08:00; after the day's one it waits for the next morning, and a phone that could not be asked about for 24 hours is let go. While guest mode is on nothing is asked and nothing is kept. The question is removed when guest mode goes on, or 24 hours after it came, at the next full hour. |
| G16 | **Never twice for the same phone.** Kept in the state file for each phone asked about or waiting: a hash of its address, keyed with a random key made in this home, and a date; at most 200, for 12 months. |
| G17 | **Nobody is watched.** No tracker is enabled, no name is kept by it and nothing records when a device comes or goes. |

### 5.20 Public holidays and days off

Built by work package 111, with the rules in `days_off.py` and one entry in the controller's list of features, `days_off_feature.py`.
A room's schedule helper knows weekdays only.
On a public holiday from Monday to Friday, and on a day somebody chose, the rooms follow the Sunday of their own schedule instead.
Without the key `days_off` in `heating.yaml` (section 5.1) nothing of this subsection exists.
A "holiday" elsewhere in this section is a trip (section 5.11); here it is always a "public holiday".

| ID | Rule |
|---|---|
| DO1 | **Where public holidays come from.** The all-day events of the calendar `public_holidays`, meant for the one of Home Assistant's own Holiday integration, which works offline and holds the country and region the household chose. It is read as the holiday mode reads its calendar (H1): at the start, after a reload, when it writes its state, and every 15 minutes, 60 days ahead. The calendar of the Workday integration lists the days that are worked; it is not read, and a repair notice says so. |
| DO2 | **Which days follow the Sunday.** A public holiday from Monday to Friday, and a day chosen by hand (DO5) on any weekday. A public holiday on a Saturday stays a Saturday, and on a Sunday nothing changes. |
| DO3 | **What such a day is:** the periods of the helper's Sunday, read with `schedule.get_schedule`. A period over midnight belongs to the evening it began in, although the helper holds it as two. So what runs on into the day off is what the evening before brings, not a Saturday's; and what the Sunday evening brings after midnight runs on into the day after, in place of the weekday's. It runs on until 04:00 at most; a day that is on from 00:00 without being the evening's rest is on from 04:00 then. |
| DO4 | **One answer for every reader.** Rows 7 and 8 of section 5.3, the end of an override and the pre-heat (P2, P3) read the room's schedule through one function. On an ordinary day it hands on the helper's own state. On a day off, on the day after one, and while the helper's next change lies in or after one, it gives the state and the `next_event` of the day that counts. A day off that begins or ends at midnight, or by a switch, ends an override only where it changes the room between on and off. |
| DO5 | **The switches.** `switch.cave_day_off_today` and `switch.cave_day_off_tomorrow` choose a day by hand. What is kept is the date, not "on": at midnight "tomorrow" is off and "today" is on, a day later "today" is off, also after a restart, a stop over the day or a jump of the clock. A date that is not yesterday, today or tomorrow is dropped; yesterday's only gives what ran on over midnight. Neither switch shows a public holiday as on, and none can be switched off with them; whoever works that day sets the room by hand. |
| DO6 | **What is not known is the ordinary weekday.** A helper that is unavailable or missing means comfort as ever (section 5.4). A week that was never read, a calendar that never answered and a day beyond what it said leave the weekday. An answer that fails or is no week, and one of the calendar that takes longer than 10 seconds, changes nothing: what was last read stands, and after a day without a successful reading of the calendar a repair notice says so (section 5.4). |
| DO7 | **The state file** has a part `days_off`: the chosen dates, the public holidays with the calendar they were read from, since when it cannot be read, and each helper's week. So a restart on a day off does not heat for work until the first answers come, which would also end the overrides. A date or a week that cannot be read is left out alone. |
| DO8 | **Privacy.** A day off says that somebody is at home by day, and the public holidays say in which region. The diagnostics hold neither the dates nor the calendar, also not in the ID of a repair notice, which Home Assistant adds to the download, only which helpers' weeks were read, and with the key present they leave out of the pre-heat which comfort start is being heated for and which one an override holds. The log names neither a date nor the calendar. |

**Which rooms.** Every room whose `schedule` is a `schedule` helper, one with `follows_away: false` too.
A room with an `input_boolean` or a `binary_sensor`, or without a schedule, has no Sunday and stays as it is.

**What stays as it is.** Rows 1 to 6 of section 5.3 come first as ever: a holiday, away, guest mode and the mould protection do not read the schedule.
The attribute `week` of a room's reason sensor stays the helper's own week; the dashboard says above it which day follows the Sunday.
The cooling has schedules of its own (section 14.3) and does not follow, and neither do the lamps, the bins, the laundry, the reminders and the weekly summary.
Nothing is sent: the household knows its day off.

### 5.21 On our way

Built by work package 109, in `on_our_way.py` and one entry in the controller's list of features.
One tap on the phone, wherever its owner is, warms the rooms because the household is coming home, for instance earlier than planned.
`switch.cave_on_our_way` is that tap, and the dashboard shows it as a button while the home is set back (section 6).
A home that never uses it sends, stores and shows what it did without it, but for that switch.

| ID | Rule |
|---|---|
| Z1 | **A press.** Switched on, every room that follows away is at its own comfort temperature at once, whatever its schedule says, also in a holiday whose end is days off. Switching it on again changes nothing: it neither ends nor lengthens it. |
| Z2 | **Who has it, and when it is refused.** It exists with `presence` and at least one room that follows away, since only then an arrival can be seen. Switching it on is refused, with a sentence that says why, while the home mode is `off`, while guest mode is on, and while the home is not set back: somebody counts as home, the home mode is not `away` and no holiday is in effect. In the away delay, with everybody gone, it is accepted. |
| Z3 | **It is the warm-up of a holiday's return,** row 4c of section 5.3, with the preset `comfort` and the reason `warmup`; no second mechanism. The rows above it stay: a window, the room or the home that is off, a boost, an override, and the mould protection, which raises only a lower target. A room with `follows_away: false` keeps its schedule. |
| Z4 | **Nothing says that somebody is home.** The home mode, `binary_sensor.cave_home_occupied` and `sensor.cave_holiday` do not change by a press. So the lamps, the lived-in look, the camera, the cooling, the TV, the note at leaving and the reminders go on as in an empty home. |
| Z5 | **The arrival ends it:** an entity of `presence` that was not home at the press says home. Each is judged by itself, so somebody arrives also while another phone is at home. One that was home at the press or has not been read before (somebody waters the plants, or a telephone was left there) arrives only after it has been read as "not home" for the away delay (`away_delay`, section 5.4) without a "home" in between, since a telephone asleep drops off the Wi-Fi for a while. An outage is no reading, however long it lasts and also across a restart: a lost entity is no arrival, although it counts as home elsewhere (section 5.4), and the time of an outage is not counted as time away. After a restart an absence shorter than the away delay is counted anew. At the arrival the home mode `away` becomes `auto`, as by "Back home"; if a holiday was in effect at the press, every holiday in effect that was so then ends, as by the end button (H5): known by its end, as in H5, since its beginning moves when the first of several events is over and drops out of the calendar's answer (H1), and by its beginning when its end was moved meanwhile; and every room follows its schedule. Only when both happen between two readings of the calendar (15 minutes, or a stop of Home Assistant) is it not recognised, and goes on until "End holiday". A holiday that began after the press goes on: somebody came to fetch the bags (H2). |
| Z6 | **Six hours at most.** Without an arrival by then everything is as before: away, or the holiday with its dates and its own warm-up, which a press does not touch. Also with a phone at home that did not arrive, so that an empty home with a telephone in it is not heated for the rest of an absence; whoever sits there has "Back home" and "End holiday". |
| Z7 | **Taken back** by switching it off, by the home mode `away` or `off` set in any way ("Leaving now", a script, the summer mode), and by guest mode that goes on, since the home is not set back then. Everything is as before the press. "Back home" and `button.cave_end_holiday` do what they always do and leave it on. |
| Z8 | **Restarts and clock jumps.** The state file keeps its end, the ends of the holidays in effect at the press and which entities arrive with their next "home", under `on_our_way`, only while it runs. A release before this one ignores the key, and a file without it has nothing running. After a restart it goes on to its end, and an arrival counts once Home Assistant has started. One whose end passed at most six hours ago, while Home Assistant was stopped, warms nothing any more, but is judged once then: whoever has come meanwhile and is read as home at that moment has arrived. Later than that, or while the trackers are still silent, that arrival is lost, and "End holiday" or "Back home" does it. An end further off than six hours is cut to six from now, at the start and at each evaluation. A step of the server's clock (section 5.4) while it runs evaluates the rooms at once, because the timer of its end waits for the old time; its end moves with a clock that was set back, and an absence that is being counted (Z5) is counted anew. A part that cannot be read is as nothing pressed. |
| Z9 | **No message, and nothing in the diagnostics.** It sends none, also not at its end: that nobody came would stand on a locked phone. The diagnostics redact it, since it tells that the home is empty (section 5.11). |

What a press does in each phase:

| Pressed | The rooms | When somebody arrives | After six hours without an arrival |
|---|---|---|---|
| Nobody home, also before a planned holiday | Comfort | The schedule; a planned holiday stays planned | Away again |
| Home mode `away` | Comfort | `auto`, and the schedule | Away again |
| In a holiday | Comfort | The holiday is over; the schedule | The holiday again, with its warm-up at its time |
| In a holiday's own warm-up | Comfort, as they are | The holiday is over; the schedule | What the holiday asks then |
| Somebody home, or guest mode, or home mode `off` | Refused | | |

**Beside the rest.** The pre-heat learns nothing from it and waits, as in a holiday's warm-up.
The sensor correction takes up again what it knew before the setback, and shrinks again if nobody comes (section 5.13).
The costs count the reason `warmup` as wanted on.
A room with `guest_mode: false` (G12) is warmed as every other.

**Why these defaults.**

- **A switch, not a `button`.** Its state says whether it was pressed, and the same place takes it back; a second tap over a slow VPN changes nothing.
- **Six hours.** As long as a change made by hand may last (`override_max`), and longer than most journeys begun with a tap.
  On a longer journey it is pressed later, or again.
  It is no key: one that is too long is the way to heat an empty home for days.
- **Only with `presence`.** Without it nobody is seen arriving, and after six hours a home with people in it would be set back again.
  There "Back home" and "End holiday" do the same from afar.

From outside it needs the way to Home Assistant, the VPN of section 7.
A phone on the VPN must not count as home at the FRITZ!Box (`docs/hardware-acceptance.md` has the check).
If it did, the home would count as occupied and the button would be hidden; with the home mode `away` or in a holiday it is shown all the same, and then the VPN switched off and on again would be taken for the arrival and end the holiday.

**Testing like the heating.** The rules in a pure module with simulated time, clock jumps included; the controller with fake thermostats, two phones and a holiday; and the real `cave_heating` beside the generated automations of the lamps, the camera and the TV, which take only the arrival for one.

## 6. Web UI

- **Home Assistant frontend** on port 8123: its own overview dashboards, device pages, history and settings.
  In its own dashboards each room shows once: the radiator thermostats, the cooling units and the garage door's relay that the system stands in for, and the laundry plugs' switches, which nothing may switch, are hidden there (sections 5.2, 13.5, 14.5 and 17.4).
- **Heating dashboard** at `/cave-heating`, generated from the applied `heating.yaml` by `./cave apply`, so it cannot drift from the room configuration.
  It is laid out for a phone (work package 68): what matters at a glance on one screen, every detail one tap away.
  Its tabs are **Home** (the start view, at the rooms view's old address `/cave-heating/rooms`), **Costs** (only with costs), **Plan** (only with `cave/plan.yaml`) and **More** (`/cave-heating/more`); maintenance, the insights and each room's page are subviews with a back arrow, so every address (`/cave-heating/maintenance`, `/costs`, `/insights`, `/room-<id>`) keeps working.
  The start view has, in this order: a banner, only while something needs attention (a room's problem sensor not `off`, and the low batteries and silent devices the notifications report), that opens the maintenance view; who is home, a heading whose chips are `binary_sensor.cave_home_occupied` and the `presence` entities, and under it the home mode as a tile (a chip is lower than the 44 px a tap target needs; its tap opens the dialog that sets `auto`, `away` or `off`), then "Leaving now" and "Back home" (which set the home mode to `away` and `auto` after a confirmation, the first naming the rooms with `follows_away: false`, which keep their schedule), and "On our way" only while the home is set back (section 5.21); one line per room with its temperature, reason and target, which opens the room's own page, shown with the icon of an open window while one of the room's window contacts is open, and after them one read-only line per room of `watched_rooms`: its temperature sensor and, beside it, its humidity sensor, without a page; the lamps' tiles (below); a line for the garage door, each cooled room and each machine only while it has something to say (the door not closed, the room cooling, the machine running, done or stopped, or a problem), which opens "More"; and the entry to "More".
  It shows no costs.
  "More" has the ways to maintenance and the insights; the home's section with the away temperature and, only while they are configured, the outdoor temperature and the season with since when and whether a hand change holds (section 5.7), the window-open reminder's switch (section 5.10), `switch.cave_preheat` (section 5.9) and last the holiday's card (section 5.11): its phase, the holiday in words, and the switch, dates, temperatures, lead and end button that set it; only while `mould` is configured, a section with the mould risk of each room that takes part, `switch.cave_mould_protection` and `number.cave_mould_protection_temperature` (section 5.12); the week plan of the rooms whose schedule is a schedule helper, from the reason sensor's `week` (section 5.2); the garage door's, the cooling and the laundry's cards (below); and one history graph of the last 24 hours with a line per room from its `sensor.cave_<room>_temperature` (section 5.2), then each room of `watched_rooms` from its own `temperature_sensor` (section 5.1), and the outdoor temperature while it is configured (work package 50; its list of the same numbers was removed by work package 68, since the room lines show them).
  The room's page has one card with target, preset, resume button, temperature and humidity history, window state and the reason, in the card of each room that takes part in the pre-heat the line of `sensor.cave_<room>_preheat` under the reason, its warm-up buttons (a boost of 30, 60 or 120 minutes through `cave_heating.boost`; only there, the owner's decision of 9 December 2026), its week and, for a room the mould guard covers, a card with its risk, the humidity at the coldest wall and the dew point.
  A maintenance view with the battery levels of all battery-powered devices, unavailable devices, each room's problem sensor and its thermostats' link losses.
  While `radiator_check` is configured, maintenance has a line per room with its `sensor.cave_<room>_radiator`, and the page of a room that is `slow` shows that sensor and the button (section 5.16); the wall shows nothing of it.
  While the file of the lamps has a lamp, the start view has after the lamps' tiles the button "Everything off" and, with the key `good_night`, "Good night", and under them, without a tap, a line that names the lamps that are on or cannot be reached and, with `good_night`, a line about the open windows (rules B13 and B14); the buttons and lines are in the language of the dashboards (4.5), and change when the files are made anew.
  A room and a lamp have the name of their file on every view.
  It uses Home Assistant's built-in cards and the release's own cards (section 10), so there is no third-party frontend code.
  Home Assistant's own Overview and Map are hidden from the sidebar and the heating dashboard is made the one the phone opens by a step of `docs/dashboard-and-notifications.md` (the owner's decision on work package 68): at the pinned version the Map is a dashboard stored in Home Assistant and the default dashboard a setting per user and browser, and the system writes nothing to Home Assistant's storage.
- **On our way** (section 5.21), in a home with `switch.cave_on_our_way`: under "Back home" a tile that switches it on, at once and without a question, since it ends by itself and is taken back at the same place.
  It is shown while the switch is `off`, the home mode is not `off`, guest mode is not on, and the home is set back: nobody home after the away delay, the home mode `away`, or a holiday in its phase `holiday`.
  While the switch is `on` a sentence stands there instead that says until when, and a tap on it switches it off.
  The wall dashboard and the neon look have it under the same conditions as one button that switches it on and, while it runs, off: it is there for a phone that opens that page, and on the wall it shows with somebody home only in the home mode `away` or a holiday (the owner's decision of 1 January 2027).
  The card says until when in the time zone of the phone, as its clock does.
- **The page "Extras"** at `/cave-extras` (work package 102), generated from the applied copies, for administrators, with an entry in their sidebar.
  It lists every optional part in one sentence, with "Set up" or "Not set up" for the files, and beside it what the switch does ("acts", "switched off", "learns only" for the pre-heat, "warns only" for the mould guard) or "Set up, but not running" when the integration does not provide its entity; what it needs first; `key: {}` where that line is enough; and the file, key, helper or variable and the guide.
  The helpers of the messages to the phone and of the daily summary show only whether they hold anything, what is set on the server or on a device shows no state, and rows about persons (recipients, the pollen forecast, what is in a parcel) show none either.
  It is an overview: markdown cards only, nothing on it switches, and its one tap opens "More".
  No value of a file, a helper or `.env` is on it; room names are the only words of the home.
  A test holds its table against every key of the validators, every helper of the packages and every variable of `.env`.
- **The dashboards' texts** (work package 79): the heating, wall, neon and floor plan dashboards are in the language of the setting `input_select.cave_message_language` (4.5), the same for everybody who looks.
  Every text that `./cave apply` writes into them comes, as a whole sentence, from one table, `tools/dashboard_texts.py`; a new card brings its texts there, and `tests/tools` fails on one that does not.
  In a card's template, whatever else is printed goes through a helper (a word for a state, a number, a date or time, a name, an integration's sentence).
  The generator writes one language per file (`--language en` or `de`, English by default), with numbers and dates as that language writes them ("20,5 °C", "07.01.2030", "3 Std. 20 Min.", names of months and weekdays from the table).
  The wall, neon and plan cards take `language: en|de` from their configuration, which the generator always writes; a card without the key follows the profile's language.
- **The garage door's card**, generated by `./cave apply` when a garage door is configured (section 13): its state, opening, closing where section 13 allows it, the switch for arrival opening and the door's problem sensor.
- **The summer hints' cards**, generated by `./cave apply` when `summer_hints` is configured (section 5.15): the switch on "More" beside the other reminders', and for a room marked `damp_in_summer` a line "Airing brings damp in now" or "Airing does no harm now" (or that it is not known) on the start view and its page.
- **The "Dry air" hint's switch**, generated by `./cave apply` when `dry_air` is configured (section 5.17): a tile of `switch.cave_dry_air` on "More" after the other reminders'.
  Nothing else: the rooms show their humidity already.
- **The note's switch**, generated by `./cave apply` when `leaving_note` is configured (section 5.18): a tile of `switch.cave_leaving_note` on "More" after the other reminders'.
  Nothing on the start view or the wall.
- **Public holidays and days off**, generated by `./cave apply` when `days_off` is configured (section 5.20) and a room has a schedule helper: the tiles of `switch.cave_day_off_today` and `switch.cave_day_off_tomorrow` on "More", with the week plan.
  Above the week, there and on each such room's page, a sentence says that today or tomorrow is a public holiday or a day off and that the rooms follow their Sunday; on an ordinary day there is none.
  The row of the schedule helper on a room's page shows the helper's own state, which stays the weekday's.
- **The cooling card**, generated by `./cave apply` for each cooled room when one is configured (section 14): the room's temperature, the cooling target, whether the unit cools and why, the resume button and the problem sensor.
- **The laundry's card**, generated by `./cave apply` when laundry is configured (section 17), on "More" after the cooled rooms: a heading "Laundry" with each machine's problem sensor, per machine a tile of its state and a tile "Emptied", and a text with each machine's state, since when, and for a run that ended how long it ran and the energy it used.
  Nothing on it switches a plug.
- **The lamps' tiles**, generated by `./cave apply` when lamps are configured (section 18): a heading "Lamps" and a tile per lamp, named as the file names it, on the start view after the rooms' lines, and on the page of the room a lamp names; a tap on the tile switches the lamp, holding it opens its dialog with the plug's power.
- **The shopping list**, generated by `./cave apply` when `cave/household.yaml` is present (section 24): on the start view a card with the number of open entries, whose tap opens the list's page at `/cave-heating/shopping`, a subview with Home Assistant's `todo-list` card; with `shopping_on_wall` (the default) the wall card and the neon look have one chip with the number, which opens the same page.
- **The day's appointments**, generated when `household.yaml` names `calendars` (section 24): a page `/cave-heating/appointments` with the `calendar` card, a card on the start view that opens it, and with `appointments_on_wall` `time` or `title` one chip on the wall and in the neon look, which opens the same page.
- **The TV**, generated by `./cave apply` when `cave/tv.yaml` is present (section 23): on the start view what is on, and while it is on its play, pause and volume keys (no volume keys with `receiver: true`) and "Switch off"; the wall card has the same.
  With `room` in `tv.yaml` or `tv` in `plan.yaml` the TV also stands in its room and on the floor plan, on or off, and is switched there (F16).
  With `welcome`, the switch "Music when coming home" is on "More".
- **The costs view**, generated by `./cave apply` when costs are configured (section 15): heating and cooling costs per period and per room, each figure marked as billed, read or estimated, the form for the allocators' readings, and the "what if" calculator.
- **The insights view**, generated by `./cave apply` when `insights` is configured (section 5.8), a subview reached from "More": per room and day the hours it called for heat and the hours its windows were open, as statistics graphs, and a table of today, yesterday and the last seven days with what is not known, and the sentence that these are durations, not energy.
- **The plan view**, generated by `./cave apply` when `cave/plan.yaml` is present (work packages 68 and 70, sections 4.2, 4.4 and 4.5): the release's plan card, which draws the floors from the file's geometry, with the values of the rooms, the lamps, the machines of section 17, the TV of section 23, the cameras of section 20 and, derived from a room whose `schedule` is an `input_boolean`, that room's guest-mode switch; and Home Assistant's map card beside it while a `presence` entity is a `person` or `device_tracker`.
  The file, version 2: `version: 2` and `floors` (1 to 6), each with `id`, `name`, `view_box`, `rooms` (an `id` of `rooms` or `watched_rooms` in `heating.yaml`, or a `name` without values; a `shape` as `rect` or `polygon`; optional `label_box` and `guest_switch_at`), and optional `outside`, `lamps` and `machines` (an `id` of `lamps.yaml` or `laundry.yaml` and `at`), `tv` (only `at`; on one floor, and only with a `tv.yaml`, F16), `cameras` (an `id` of `cameras.yaml`, each at most once in the file, and `at`; only with a `cameras.yaml`, section 20.4), `labels`, `arrows`, `walls_open` and `curtains`.
  It names no entity: the generator derives each from the ids.
  Version 1 (a picture and positions in percent) is not drawn: `apply` refuses it, and an applied copy of it shows a note in the Plan tab.
  No plan of a real home is in the repository.
  A home without the file has no Plan tab.
  The same card alone, without the map, is also a dashboard of its own at `/cave-plan`, "Plan" in the sidebar (issue #253): a panel view; without the file, or with version 1, it says so.
- **The weather warnings' cards,** generated by `./cave apply` when `cave/dwd.yaml` is configured (section 22.6): a line per event on the start view, every warning with the service's text on "More", and chips on the wall card.
- **The wall dashboard** at `/cave-wall`, titled "Dashboard" in Home Assistant's lists, so also in the sidebar of a user who made it the default (issue #253), generated beside the heating dashboard for a home with a room (work package 70): one card for a tablet with who is home, the machines, what needs attention, the weather and the outdoor values, a tile per room, a dial for a room's target, the lamps and the way to `away` and back, and, while the lamps' file has a lamp, "Everything off", "Good night" (with `good_night`) and the same two lines, under the right-hand column of rooms on a wide screen and under the other buttons on a narrow one.
  Its texts are in the language of the file (above).
- **The neon look** at `/cave-neon` (work package 85), in the sidebar as "Neon", is a second view of the wall dashboard beside the first, which it does not change: the same generated configuration with the card `custom:cave-neon-card`, a subclass of the wall card that draws its own frame (tabs for the rooms, the settings and maintenance, the rooms as a list, the chosen room as a record with a gauge and the last 24 hours as bars, minus and plus instead of the dial).
  What is shown and what may be switched is the wall card's.
  Its font, Rajdhani (SIL Open Font License), is part of the release; without it the usual font is used.
  With a `plan.yaml` of version 2 it has a second view, `/cave-neon/plan` (work package 86): the floor plan in the same style, the plan card `custom:cave-neon-plan-card`, a subclass of the plan card with the configuration of the Plan tab (and `tabs`), and both views carry tabs between them, the present one marked; the key `tabs` is written into `neon.yaml` only, and only then.
  A tab is a button that the card it stands on navigates with, so the neon cards do not act.
  **The floor plan and the neon look always show the same things:** the neon plan card gets the configuration of the Plan tab and the neon card that of the wall card, apart from their type and `tabs`, and every state one draws the other draws, with the same words.
  On both plans a tap on a machine that is `done` or `stopped` opens a small window with its state, "Emptied" (L4), "Details" and "Close"; in every other state it opens the details.
  On both plans, what is not reachable (a lamp, the guest mode's button, the TV, a camera) is dashed and struck through and says so in its accessible name; an unreachable machine is dashed.
  The neon card arranges the rooms its own way, the chosen one as a record whose labelled fields include a status word that the wall card's dial does not say.
  A change to one is made in both.
  On a touch screen the plan covers Home Assistant's header as the wall card does, beside a docked sidebar, and scrolls inside where it is higher than the screen; with a mouse the header stays.
  Without a plan, or with one of version 1, `neon.yaml` is as before: one view, no tabs.
- **The month in numbers** at `/cave-month` (work package 84), in the sidebar as "Trends": one view that fills the screen with the card `custom:cave-month-card`, generated from the applied files.
  It shows a month beside the month before or the same month a year earlier (Y8 to Y16, section 5.8): the weather, the heat demand with a bar per day, the rooms, the windows, and with costs the units, euros, measured devices and cooling, and with a laundry its machines.
  It asks when it is opened or the month is changed, and never on a timer; a room's name opens its page in the heating dashboard.
  Without `insights` the page says so.
  The language is the one `apply` wrote into the file.
- **Schedules** are edited under Settings → Devices & services → Helpers, on a weekly calendar.
- **Zigbee2MQTT's own web UI** on port 8080 is used for pairing and firmware updates.
- **The system's own update** (section 4.6): an entry under Settings › Updates with the installed and the newest release, its release notes, a check for a new release now and, for administrators, the Install button.
- **Notifications** for a low battery, a device that has gone silent, a window left open, high humidity (a prompt to air the room; for a room of `watched_rooms` read from its humidity sensor, which `sensor.cave_watched_rooms` names), a room's problem sensor, the result of each self-update and backup, and, with the summer mode configured, each change of the home mode it makes, the season becoming unknown, a day without the outdoor temperature and its return, and a heating season that begins under an `off` set by hand (section 5.7, S9), and, with the insights configured, the weekly summary (section 5.8, I6), and, with the pre-heat configured, a room's model ready for the first time, doubtful with its cause, ready again, and a no-heat time that first applies or whose end moved by 15 minutes or more (section 5.9, P9), and, with holiday mode configured, the start of a holiday's warm-up for the return (section 5.11, H7), and, with the airing reminder configured, one "Airing" each morning (section 5.14), and, with laundry configured, a machine done or stopped and a plug carrying more than its limit (section 17.3, L4, L6 and L8), sent by `cave_laundry` itself.
  A device that has gone silent is told only when it matters: not a network client that a router tracks (a guest's phone, a PC: a device known only by its MAC address, with nothing but device trackers and the router's switches and buttons), unless one of its trackers belongs to a person or is one the heating's `presence` or the garage door names; and the owner overrides it per device with Home Assistant's labels "Cave ignore" (no "device unavailable" and no "low battery") and "Cave watch" (always), set in the UI (work package 45).
  All go through one script, `script.cave_notify` (fields `title` and `message`; optional `notification_id`, `copy`, `actions`, `tag`, `notify_service`, `later` and `ui_message`), which always creates a persistent notification in the UI and also calls the notify action whose full name (for example `notify.mobile_app_pixel_8`) is stored in the helper `input_text.cave_notify_service`; an empty helper means no phone, unless the call names its own recipient (below).
  The helper has no `initial` value, so what the user enters survives restarts and updates.
- **Language** (work package 73, 22 December 2026): the helper `input_select.cave_message_language` ("Language of messages and dashboard", `English` or `Deutsch`, section 4.5) decides the language of every title, text and button of a notification, the package's own, the integrations' and the `cave` command's.
  The package's titles and texts are one table in its template variables; each attention sensor keeps in its attribute `sent` the title and text an entry was first reported with, which the start-up shows again.
  A change of the setting sends nothing and ends nothing.
  The page [messages.md](messages.md) lists every message in both languages.
- **Text from outside.** A persistent notification is read as Markdown, a phone shows plain text.
  A sender that repeats a name somebody outside chose gives the script `ui_message`, the same words with that name escaped; the phones and the TV get `message`.
  A device's name is such a name, whoever gave it, in the package's own notifications too: "Low battery", "Device unavailable" and the other kinds.
  The package's template does not know where in a sentence the name ends, so there the whole sentence is escaped, which reads the same.
  The generated dashboards follow the same rule, `cleaned` and then `markdown_stranger`, with every text that does not come from the owner's files:

  | Place | The text from outside |
  |---|---|
  | The attention banner | The entries of "Low battery" and "Device unavailable", and a room's problem with the devices' names in it, each as a whole sentence |
  | "Rooms needing attention" | A room's problem, which can hold an error of an integration, as a whole sentence |
  | The batteries, the devices that are not available, the battery forecast | A sensor's or device's name, and a sensor's unit and state |
  | The cooling's card | The name of the sensor whose temperature decides; its problem, which can hold an error, as a whole sentence |

  The names in the configuration files, and the sentences the costs and the garage door make of nothing else, stay with `markdown_own`; so does the type of a battery, which `batteries.yaml` names.
  The TV's title and app (F4) and the weather service's text (U9) follow their own rules, which also cut them.
  `cave` does the same with every text its messages quote (a name, an error, the last lines of a command), line by line: `cleaned`, then `for_phone` in `message` and `markdown_stranger` in `ui_message`, and between backticks only without backticks.
  Its own words stay as they are, and the terminal, the journal and the records have the quoted text as it is.
- **A text that is shown** (work package 119) is made fit by rules with a name, in `shown.py`: the same file in the parcels, the heating, the weather warnings, the update, the costs, the batteries and the `cave` command.
  - `one_line` folds white space.
  - `cleaned`, for whatever somebody outside wrote, folds, takes out every character of the Unicode category C (control, format, direction, private use, unassigned) and every combining mark after the second in a row, and folds again.
  - `for_phone`, for a stranger's text in a message to a phone, takes out `<` and `>`, folds, then takes out any "&" that could begin an HTML entity; marks that only a bracket held apart are at most two as well.
  - `cut` leaves at most as many characters as it is given, the last one "…" when something is missing, with no blank before it.
  - `markdown_own`, for the owner's names where Markdown is read, is `one_line` with the 12 signs ``\*_[]<>&`~#|`` escaped.
  - `markdown_stranger`, for a stranger's text there, escapes all 32 ASCII punctuation marks.
  - The order is part of the rule: `cleaned`, `for_phone`, `cut`, then the escaping. Whether a text may be shown at all (an address, a code) is asked before `cut`.
  - What cannot call the module is held to its rules by one list of difficult texts, which a test sends through both: `markdown_text` of the dashboards' generator and the macros `cave_name` and `cave_sentence` (`markdown_own`), the macro `cave_stranger` (`cleaned`, `markdown_stranger`), the TV's title and app on the dashboard (`cleaned`, `cut`, `markdown_stranger`) and on the wall (`cleaned`, `cut`), an appointment's title on the wall (`cleaned`, `cut`), the sentences of the package's own notifications (`cleaned`, then `for_phone` or `markdown_stranger`; in these, in `cave_stranger` and in the dashboard's title only the combining marks of the general blocks are counted) and a message on the TV (`one_line`, `cut`), which by design is without any `<`, `>` and "&" and is cut after a whole word.
  - The cards' JavaScript escapes the five signs of HTML with one line, the same in all seven files.
- **Buttons on the phone** (work package 41, 7 December 2026): `actions` of `script.cave_notify` is a list of at most three buttons, each with `action` and `title`, and with `action` `URI` also `uri`, the format the Home Assistant app reads on both Android and iOS (its "Actionable notifications", section 16).
  They go along, under `data`, only when the helper names that app's notify action (`notify.mobile_app_...`); any other notify action gets the title and the message alone, as without buttons, and the persistent notification never shows them.
  A press comes back as the event `mobile_app_notification_action`, handled by whoever offered the button, which ignores every action not its own.
  Which notifications carry buttons: the window-open reminder's "Remind me in 15 min" and "Stop reminding" (section 5.10, W12); "Open dashboard", a link to the heating dashboard's maintenance view (`/cave-heating/maintenance`), on "Low battery", "Device unavailable" and "Heating problem" and their summaries; "Open dashboard" to the room's page (`/cave-heating/room-<room id>`), with its risk and the protection's switch, on the mould guard's "Mould risk" (section 5.12, M7); the cost reminders' own (section 15.3), sent by `cave_costs` itself; "Enter the value", a link to the costs view, on the one request for the readings that can wait (15.3); "Open dashboard", a link to the start view (`/cave-heating/rooms`), on the holiday's notification (section 5.11, H7), whose entry to "More" leads to the holiday's card, which moves the end of a late return: a button that ended the holiday or the warm-up would switch the heating from afar; "Open dashboard" to the page of the first room named on the airing reminder's "Airing" (section 5.14, A7); "Emptied" on the laundry's notification of a machine done or stopped (section 17.3, L4), which makes the machine idle and switches nothing.
  The others carry none, because no button would do anything useful and safe there: a summer-mode change would be undone with a mode change, which is a deliberate act on the dashboard; the garage door never moves from a notification (G8); the cooling, the pre-heat, the insights' summary, the window left open, high humidity and the outcomes of `cave update` and `cave backup` (sent by the `cave` command, 4.5) ask nothing a button could answer.
  No button switches the heating, the cooling or the garage door.
- **A push that could not be delivered** (issue #263): the app's notify action writes a failed push to the log and returns as after a success, so the copies and clears for `notify.mobile_app_...` go through `cave_push.send`, which watches that integration's logger for the length of its own call (the record's level only, not its text) and sends the message again after 1, 5, 15 and 30 minutes, then gives up with one log line.
  Messages are told apart by notify action and tag, and by `notification_id`, which the event `cave_notify_copy` carries to `cave_push.send` and which never reaches the phone; one without a tag gets one of its own, so that a second delivery replaces the first.
  Only the newest of a tag or id is repeated, a clear included, and none whose persistent notification was removed, by the system or the person, and one under way is waited for before the next of its tag goes.
  A rate limit (logged as a warning) is not repeated.
  What waits is held in memory and lost at a restart.
  The pushes `cave_costs` sends itself (all but the one request for the readings) go through `cave_push.send` too (15.3).
  Not covered: other notify actions, a push accepted and not received, and a local push whose connection broke before it was confirmed (the guide).
  An integration that stopped logging would mean no repeats, and a test against the real `mobile_app` would fail.
- **One daily summary** (work package 100, 24 December 2026): a caller of `script.cave_notify` may say `later: true`; the copy on the phone then waits for the time of day in the helper `input_text.cave_notify_summary_at` ("Notify: what can wait comes at, HH:MM (empty: at once)").
  The persistent notification appears at once, as always.
  Without the helper's time, or without `later`, everything goes as before.
  `cave_push` collects; the call of the phone app stays its one service call.
  - **Can wait:** "Low battery" by a percentage (not a flag, and not a device that is charged: the phone app's, one with a vacuum or lawn mower, or with a `battery_charging` or `plug` sensor), batteries soon, "Dry air", the weekly summary, the pre-heat's messages, the radiator check of a room and of all rooms slower, care of a machine or the air conditioner, the one request for the allocators' readings (15.3, K11), the bin calendar running out or with unmatched entries while the first date it names is at least two days away, and a plain success of `cave backup` and of an installed `cave update` (4.5: a warning, a remark, a failure or anything in doubt comes at once).
    **At once:** everything else, what is urgent or tied to a moment or in doubt, and every message with `tv`; the alerts of `CAVE_ALERT_URL`, `cave watch` and the plug's script do not go through Home Assistant at all.
  - **Taken (V1, V3):** only with `later`, a valid time, a phone app's action and at most 50 waiting for that recipient, a line "title: text" of at most 3,000 bytes, and the list `.storage/cave_push.later` (version 1) written with it (atomically, private, and raising: not a `Store`, which hides a failed write) within 10 seconds, else it goes at once and nothing more is taken until that write has ended.
    Anything else, and any error, sends at once.
    A message without a tag gets one.
    The recipient is the action the sender named, or "the helper's phone".
  - **Leaves the list (V4):** when its notification is removed from the interface (dismissing counts as read, for every phone; one already gone when the copy is taken or the summary made is left out); by a clear of its tag (which still goes to the phone); when a newer message of its tag for the same recipient, or of its id with the same title and text, takes its place; after 7 days, with one log line that holds only a number.
    After a restart the notifications of the waiting messages are shown again, silently and with the words they had, so with the sender's `ui_message` where it gave one (V5); one without an id is not.
  - **When (V6 to V9):** in the chosen minute of each day, or the first minute after it in which the helpers can be read, and only once Home Assistant has started; else at the next day's.
    A pause of up to five minutes over the chosen minute (a machine that slept) counts as minutes that could not be read; nothing is sent after 21:59. A changed time holds from the next minute; an emptied helper gives each waiting message back, sent singly as every message goes (only while the copy's automation is on and runs nothing, at most ten at each look, twice a minute).
    A helper that is unavailable or absent changes nothing.
    The recipients are looked up when the summary is made, so one phone gets one summary; the helper's phone is the one it names then; a helper naming no phone app gives its messages back; an action that does not exist keeps its messages, with one log line a day.
  - **The message (V10 to V12):** one waiting message goes as it is, with its buttons and tag; two or more become one with the title "Daily summary, <date>", the tag `cave_push_summary`, one button "Open dashboard" to the start view, and a line "title: text" each in the order they came.
    At most 3,000 bytes of lines; the rest waits for the next day, and a last line says how many.
  - **Forgotten only when it arrived (V13 to V17):** a minute after the call returned without an error or a rate limit heard (for a summary's attempt a warning counts too), the messages in it leave the list.
    No other attempt begins for that action meanwhile.
    After a failure the list stays and a summary is tried hourly until 21:59 (a time moved to later the same day is waited for), then at the next day's time; the repeats of 1 to 30 minutes do not apply.
    A restart forgets the minute, so a summary can be sent a second time, never lost.
    If the list cannot be written after a summary or after any change but a taking, the log says so once, the change holds in memory, nothing more is taken and everything comes at once until a write succeeds, tried hourly.
    A summary whose text cannot be made gives each message back.
    What was in a summary is not in the next.
    The log names no title, text or phone.
  - **What can be lost** is the copy on the phone of a message that was allowed to wait: after 7 days without a summary, by a damaged list (set aside, and an empty one begins; only the newest one set aside is kept), or by a push that failed without a word, as today.
    An older release after a rollback does not know the list; it stays in the file.
- **A recipient of its own** (work package 71, 22 December 2026): `notify_service` of `script.cave_notify` is an optional notify action, with or without the `notify.` prefix, that gets the copy instead of the action in `input_text.cave_notify_service`; the persistent notification is created as always, and a field that is missing (or none) leaves the helper in charge, so every other notification goes as before.
  The same rule as for the helper holds: only a notify action is ever called, and a field that is given and is not a text naming one (empty, a number, a list, `unknown`) is logged and ignored, never replaced by the helper's phone, and the buttons and the tag go along only to `notify.mobile_app_...`, whoever names it.
  `script.cave_notify_clear` takes the same field under the same rule (issue #245): without it the clear goes where the helper points.
  The airing reminder calls the script once for each of its `recipients`, which is how a second person's phone is added, the first phone named too (section 5.14, A7).
- **Removing from the phone** (a fix of 20 December 2026): `tag` of `script.cave_notify` goes along, under `data`, only to the Home Assistant app's notify action (`notify.mobile_app_...`), as the buttons do; a later notification with the same tag replaces the earlier one on the phone.
  `script.cave_notify_clear` (optional fields `notification_id` and `tag`) dismisses the persistent notification of that id and sends that app the message `clear_notification` with the tag, which removes the notification there and shows nothing (the app's "Clearing", section 16).
  Any other notify action gets no clear, since it would show that message as text, and never sees the tag.
  The window reminder and the window guess (section 5.10, W8), the airing reminder (section 5.14, A7) and the laundry with `recipients` (section 17.4) give a tag, and the laundry clears on each recipient (`notify_service`); a copy without a clear stays on the phone until it is swiped away.
- **The window-open reminder** (section 5.10), while `window_reminder` is configured: up to three reminders for a window left open while it is cold, from window contacts, also in a room without a thermostat, and one message when the home becomes away with a window open, through the same script, under the ids `cave_heating_window_<room id>` and `cave_heating_windows_away`.
  It takes the place of "a window left open" above for the rooms it covers (W10), and its switch `switch.cave_window_reminder` is in the home's section of the dashboard's "More".
- **The note of what is open or on** (section 5.18), while `leaving_note` is configured: one message when the home is left while a window is or may be open, a machine runs or something of its `also` is on, under the id `cave_heating_leaving`, through the same script, with the button "Open dashboard"; it takes the place of the window reminder's message at leaving.
- **Guest mode** (section 5.19), while `guest_mode` is configured: the start view gets a tile of its helper under "Who is home", with a sentence under it while it is on; "Leaving now" is hidden meanwhile, the holiday's card says that the holiday waits, and "Extras" lists the part.
  One message when the residents leave while it is on and a reminder after some days go through `script.cave_notify`, under the id `cave_heating_guest_mode`, with the button "Open dashboard".
  With `ask_new_devices`, the question about a new phone goes the same way, under the id `cave_heating_guest_question`; it names the phone (G13 of section 5.19).
- **The mould guard** (section 5.12), while `mould` is configured: per room with a temperature and a humidity sensor, "Mould risk" once the humidity estimated on the coldest spot of its outer walls has been high for two hours, saying what helps, and once more when the risk is over, through the same script, under the id `cave_heating_mould_<room id>`.
  It takes the place of "high humidity" above for the rooms it covers (M11).
- **The airing reminder** (section 5.14), while `airing_reminder` is configured: once each morning, when someone is home and the outdoor air is drier than the rooms' by a margin, "Airing" names the rooms whose walls are dampest and says to open the windows wide for a few minutes, through the same script, under the id `cave_heating_airing`, to the owner's phone or to each of its `recipients`, with the button "Open dashboard".
  Its switch `switch.cave_airing_reminder` is in the home's section of the dashboard's "More", in the place of the window-open reminder's and with the same tile, after it.
- **The "Dry air" hint** (section 5.17), while `dry_air` is configured: at most one message in a dry spell, "Dry air", which names the rooms whose air has been dry for days, through the same script under the id `cave_heating_dry_air`, with the button "Open dashboard"; it is removed from the interface and each phone when it is no longer true.

### 6.1 When a battery will be low

In a home with `cave/batteries.yaml` (work package 97) the integration `cave_batteries` says how long each battery still lasts and what to buy.
It only reads battery sensors.
"Low battery" of the notification package stays as it is: the same level, the same moment, the same text.
A home without the file has no entity, card or message of this.

| Key | Required | Meaning |
|---|---|---|
| `version` | yes | `1` |
| `time` | no | When the message goes out, `"08:00"` to `"20:00"`, default `"10:00"` |
| `ahead_weeks` | no | How many weeks ahead a battery is named, 1 to 8, default 3 |
| `types` | no | A list, at most 100: `sensor` (a `sensor.*` or `binary_sensor.*` battery entity), `type` (a text of 1 to 20 characters, such as `CR2032`), `count` (1 to 20, default 1). Home Assistant knows no battery type, so it is written here |

**The entities** are one sensor.
`sensor.cave_batteries` counts the batteries to change now or soon; its attributes, not recorded, are `batteries` (`name`, `level`, `outlook`, `weeks`, `type`, `count`), `to_buy` and `without_type`.
`outlook` is `low`, `weeks`, `months`, `unknown` or `flag`.
`cave_batteries.reload` reads the applied copy again.

A renamed sensor keeps its history; its type is kept until the next start and a warning in the log says to change the file, as one does for a sensor of the file that Home Assistant does not know.
A type counts once per device.

**Which batteries.** Every battery sensor, as "Low battery" picks them: no phone or tablet of the Home Assistant app, no device labelled "Cave ignore" without "Cave watch".
A device with only a low flag gets no forecast.
A sensor that is unavailable or unknown is no reading, never 0 %.

**The calculation.** One reading per battery and day, the day's highest, kept for 180 days in `.storage/cave_batteries`, from the day the file is applied: older history is not read.
The level of "Low battery" (`input_text.cave_notify_battery_below`, 20 without it) is the end.
A forecast needs at least 14 days with a reading over at least 28 days, a fall of at least 10 points (smoothed over 7 readings) of which no single step is more than 60 %, and a fall of at least 0.02 points a day by least squares over the last 120 days, or the faster fall of the last 30 days where that itself falls by 10. Anything else is `unknown`, "not known yet", and so is a last reading older than 7 days.
"More than 2 months" is not said while the readings as they are fell by 10 points or more in the last 14 days and would reach the level within 56 days at that pace: then it is `unknown`.
A cell that holds its level and ends within days is announced late or not at all.
The answer is "about N weeks" up to 8 weeks and "more than 2 months" beyond, never a date.

**What is no reading.** Unavailable and unknown.
Home Assistant's availability is all there is to tell a silent sensor: Zigbee (a battery device after 25 hours), FRITZ! and most Bluetooth sensors become unavailable by themselves.
Bluetooth buttons, window contacts and motion sensors that sleep (BTHome's sleepy flag) keep their last value, which is read as a level that holds.
An MQTT sensor writes an unchanged value no more, so no time of the last report could tell them apart.
**A wrong clock:** one or two stored days after today's are dropped.
With more, the reading is ignored; when readings are still ignored 7 days later, the later days are dropped instead and the calculation goes on.
Nothing is forgotten for age on one day's reading alone.

**A new battery** is a rise of 25 points over the readings before, or of 15 to 95 % or more, seen on two days; then the history and the message begin again.
Until the second day the answer is `unknown`.

**The message.** Once a day at `time`, when a battery has been within `ahead_weeks` on three days in a row and was not announced before: one message with it, every other battery that is due, and every announced one not seen changed that has no reading or still has weeks left, with their types and what to buy, since it replaces the one before.
A battery is announced once; one that reached the level of "Low battery" first is not named in advance.
A start sends nothing by itself.

### 6.2 Names the parts share

Entities that one part makes and another reads, and that no other section lists.
The helpers are those of the notification package (`homeassistant/packages/cave_notifications.yaml`); the owner sets them, and an empty threshold means the default.

| Entity | What it holds |
|---|---|
| `input_text.cave_notify_service` | The notify action of the phone that gets the notifications. |
| `input_select.cave_message_language` | `English` or `Deutsch` (section 4.5). |
| `input_text.cave_notify_summary_at` | The time of day at which what can wait comes (section 6); empty: at once. |
| `input_text.cave_notify_battery_below` | Battery at or below, percent (20). |
| `input_text.cave_notify_battery_clear_above` | Battery clears at, percent (30). |
| `input_text.cave_notify_unavailable_minutes` | Device unavailable for, minutes (60). |
| `input_text.cave_notify_window_open_minutes` | Window pause longer than, minutes (30). |
| `input_text.cave_notify_humidity_above` | Humidity above, percent (70). |
| `input_text.cave_notify_humidity_clear_below` | Humidity clears below, percent (65). |
| `input_text.cave_notify_problem_minutes` | Room problem for, minutes (10). |

The attention sensors hold what the notifications found, one entry per thing to tell. The banner reads the first two, the wall's card all five.

| Entity | What it counts |
|---|---|
| `sensor.cave_attention_battery` | Low batteries. |
| `sensor.cave_attention_unavailable` | Silent devices. |
| `sensor.cave_attention_windows` | Windows left open. |
| `sensor.cave_attention_humidity` | Rooms with high humidity. |
| `sensor.cave_attention_problems` | Rooms with a heating problem. |

`automation.cave_notify_about_what_needs_attention` is the package's automation that starts their check every minute and sends the notifications.
While it is off the sensors keep what they last found, so the banner reads them only while it is on.
Each sensor is computed on its own (a template block of its own): one that fails keeps what it listed, the other four go on, and the automation says in the UI, not to the phone, that this check has stopped, once the sensor was last written 150 seconds before the newest of the five, or, all five having stopped, 150 seconds ago while the automation ran less than 90 seconds before.

## 7. Phone apps and remote access

- **Apps:** the official Home Assistant apps for Android and iOS are free and open source. They show the same dashboards and deliver notifications, with their buttons (section 6).
- **Presence:** the FRITZ!Box knows which phones are on the Wi-Fi.
  The "FRITZ!Box Tools" integration exposes each as a device tracker, entirely locally; the trackers for the household's phones are enabled once and listed under `presence`.
  The apps can report location too, but outside the home that only reaches the server while the phone is connected to the VPN.
- **Remote access without a cloud:** the WireGuard VPN built into the FRITZ!Box.
  The phone connects to the VPN and the app uses the same address as at home.
  With a plain `http://` address the app's connection security level must allow it over the VPN: on Android "Most secure" with "VPN connected" as home network, on iOS "Less secure", because iOS recognises the home network only by its Wi-Fi name.
  Connections where the provider gives no public IPv4 address (DS-Lite) need IPv6 on the phone's side.
- **Push notifications** to a phone outside the home travel through Apple's or Google's push service. No control path depends on it; what else uses the internet is in section 10.1.
- **A custom app later:** Home Assistant exposes a documented WebSocket and REST API with token authentication.
  The entities and services in section 5.2 are the stable contract; a custom app would be another client of that API and needs no change on the server.

## 8. Simulated devices and testing

No hardware is needed to develop or test, and the same simulators power a demo mode in which the complete UI can be explored before buying anything.

**Simulators** (`sim/`):

- A **Zigbee2MQTT stand-in** that publishes, over MQTT, the same discovery and state messages Zigbee2MQTT publishes for the TRV-ZBT, TRVZB, BTH-RA, SNZB-02P and SNZB-04P, including the settings entities of section 5.6, and reacts to the same commands.
  Models are described as data, so a further model is mostly a new description.
- A **fake FRITZ!Box** that implements the session login and the smart-home HTTP API used by Home Assistant's integration, with FRITZ!Smart Thermo 302 devices, FRITZ!Smart Control 440 room sensors and FRITZ!Smart Control 350 window contacts, and the box's automatic offset of a thermostat from a 440 of its room.
  Whether a new setpoint is reported at once or only after a delay is configurable, because which of the two a real FRITZ!Box does is not yet confirmed.
- A **simulated Shelly 1 Gen4** that answers Home Assistant's Shelly integration as the device does, with a model of the garage door behind it: the opener's sequence of open, stop, close, stop, the travel time, the contact and the ways it can be wrong, a door that is locked, and the remote that the Shelly does not see (work package 21).
- A **simulated Shelly Plug M Gen3** per lamp, a second model of the simulated Shelly: it answers Home Assistant's Shelly integration as the plug does, with the lamp's power and energy behind its relay, its own button, "restore last" and the other actions on power-on, and the loss of its Wi-Fi and of its power (work package 64).
- A **simulated Midea PortaSplit** that answers Home Assistant's Midea integration on the local network as the unit does: discovery, the encrypted connection with its token and key, the air conditioner's messages and the changes it pushes, with a model of the unit behind it: its own regulation, the compressor's protection delay, the remote that the system sees only as a report, and the ways it can be wrong (work package 24).
- A simple **room model**, so temperatures move when a valve opens or a window is opened, and a small **control API** for tests and demos: open a window, change a temperature, turn a dial, take a device offline.
  A home may have a boiler day (`heat_hours` in its `home.yaml`), outside which an open valve brings no heat, as the owner's boiler at night; and for the learning pre-heat (section 5.9, work package 38) the room model has, as options off by default, a valve with integral action, a radiator that warms only after the hot water has come, a FRITZ! thermostat that has a new target 3 minutes after it is sent, and a radiator that gives no heat until a given time on given mornings, run minute by minute with the rooms of one home side by side.
- A **simulated outdoor temperature sensor**, published through MQTT discovery, whose temperature is set and which is taken offline through the control API: it stands in for Met.no, whose address is fixed in Home Assistant's integration, in the demo and the end-to-end tests (section 5.7).
  Where its description gives a humidity, it publishes an outdoor humidity sensor too (section 5.14).
- A **demo home** used by the simulators, the demo configuration and the end-to-end tests, with timings set to seconds.
  The demo has every optional block of `heating.yaml` and every optional file of section 4.5 that needs no service outside; `cave demo` makes the camera, the TV, the list and the calendar as Home Assistant's template and local helpers.

**First-run setup.** `cave bootstrap` creates Home Assistant's owner account, sets up the MQTT and FRITZ! integrations, creates a schedule helper with a default timetable for every room that names one, sets up Met.no for the outdoor temperature from `CAVE_WEATHER_LOCATION`, rounded (section 5.7), and stores the script token.
Running it again changes nothing.

**Test levels:**

| Level | Proves | Runs | Work package |
|---|---|---|---|
| Unit | The decision table in 5.3 and the rules in 5.4 and 5.5, with simulated time. The `cave` commands, with `docker` and `git` replaced by fakes. | Locally and in CI, seconds | 2, 4, 5, 7, 8 |
| Device integration, in-process | Every recommended device through Home Assistant's real MQTT and FRITZ! integrations, fed by the simulators, with `cave_heating` on top: each capability the controller uses on each device, each device's own quirks including both FRITZ! reporting behaviours, and rooms built from each device. The results appear as a device-by-capability matrix in every pipeline run. | Locally and in CI, about two minutes | 7; the simulators' own acceptance tests in 3 |
| Stack | The Compose file and configuration are valid and Home Assistant boots healthy in the pinned image | CI | 2 |
| End-to-end | The complete stack with simulated devices: first-run setup, then scenarios across both device families — schedule, window pause, away, boost, room-sensor feed, slow thermostat, offline device | CI, a few minutes | 6 |
| Browser | The heating dashboard loads in a browser with no error cards; a screenshot is kept | CI | 9 |
| Real hardware | `cave device-check` asks a real, paired thermostat the same questions as the device integration tests and measures how long it takes to answer | On the server, on demand | 7 |

**Limit of this approach:** the simulators are models built from documentation and source code.
Once devices are bought, `cave device-check` runs the device checks against each real thermostat, and a hardware acceptance checklist covers what only a person can verify — pairing, radio range, coordinator attachment, FRITZ!Box presence, and the open points of section 12. The checklist includes recording the real devices' messages into the simulator fixtures, so the simulators converge on reality.

## 9. CI/CD

```mermaid
flowchart LR
  pr["Pull request"] --> checks["lint → tests → hassfest → stack → end-to-end"]
  checks --> review["Review by an Opus-class model or better"]
  review --> merge["Squash merge to main"]
  merge --> main["Same checks on main"]
  main --> rel["Tag and GitHub Release"]
  rel -. "pulled at night by the server" .-> pre["Before touching anything:<br/>pull images, validate with the new release"]
  pre --> upd["Stop what the release changes → snapshot → check out → start → health check"]
  upd -- "unhealthy" --> rb["Restore snapshot and previous release, notify"]
```

- **One pipeline** in GitHub Actions.
  Checks: Ruff, mypy, yamllint, ShellCheck and actionlint; the unit tests and the device integration tests; hassfest; the simulator image; the stack check; the end-to-end test.
- **Release:** when the pipeline passes on `main`, it creates a tag `vYYYY.MM.DD.N` and a GitHub Release with generated notes.
  The date orders the releases, so a tag dated more than a day ahead is no release: the release job fails while there is one, naming it, and a server leaves it out by its own clock and names it.
- **Releases that must not be jumped over:** `ops/update-steps.txt` names those that a later release needs to have run on the server first, a tag and the reason in each line.
  A server reads it from the newest release on `main` with its own, older code, so its path and form are a contract.
  Of those newer than the installed release it installs the oldest first, and what comes after it with the next update; `--force`, the release check and a request from Home Assistant follow the same rule.
  One that failed is not tried again by itself, and nothing after it is installed until `--force` or a newer release whose list names another.
  When it was withdrawn or is dated ahead, the oldest release after it takes its place.
  A server whose installed release does not know the file still jumps.
- **Deployment:** a systemd timer on the server runs `cave update` at night. Holding the lock, it fetches tags and looks for a newer release. Then, in this order:
  1. *Before anything is touched.*
     It looks at the running stack.
     An installed release that is not healthy, in what the heating needs (4.5, "Two levels") and after two more minutes, does not hold a newer one back, which may be what repairs it: the update goes on as always, and the whole stack restarts.
     When the update's record cannot be written, nothing is stopped either: an update that was cut off could not be finished without it.
     It stops only at what no release changes: Docker does not say what runs, the stack was stopped on purpose, the applied `heating.yaml` is missing, or the host does not have the device of a service the heating needs.
     It exports the new release into a temporary directory, pulls the new images named there, and validates both the Home Assistant configuration and the applied `heating.yaml` with the new release in the new image.
     An applied optional file that the new release does not accept refuses it too, but is only told when the installed release is not healthy or did not accept it either.
     A failure here costs no downtime.
     Last, it asks whether a thermostat is held (section 5.5) and then waits for the next run, so that the switch does not stop Home Assistant under a `cave device-check`; when every run has found one held for more than three days, which no check lasts, it goes on and says so: the restart ends the hold and the controller sends the room's target.
  2. *The switch.*
     It stops the services that run something the release changes, takes a snapshot of their state, which is consistent because nothing is writing it, checks out the release, starts those services, and waits for the stack to be healthy as defined in 4.5: everything the heating needs, and every other part that was in order before; one that was not may stay so, and the message names it.
     A service runs its image, its Compose definition and the files of the checkout mounted into it (4.2); the update compares these by content (the image the running container was made from against the release's after the pull; Compose's resolved definition; Git's entries of the mounted paths; Compose's hash of the definition on the container against the checkout's now) and lets a service for which none differs keep running.
     A service that depends on a restarted one, or shares a part of the state with one, restarts too.
     Paths are compared as the system reads them (`/var/lib/cave/` and `/var/lib//cave` are `/var/lib/cave`).
     When it is not sure (a service added or removed, a change outside the services in the Compose file, a construct the comparison does not follow, a container not as Compose made it, a service to restart that mounts what a snapshot of its part of the state would not hold, other than a read-only mount from outside the checkout and the state such as the host's D-Bus, anything it cannot find out), or when `CAVE_UPDATE_RESTART=all` is set (4.2), it stops and snapshots the whole stack, as every update did before work package 47 (10 December 2026).
     A release that changes nothing a service runs stops nothing and needs no snapshot.
  3. *If the switch fails.*
     It stops the whole stack, restores the snapshot, if one was taken, and the previous release, and starts that.
     A service that kept running ran the previous release's content all along, and its state is its own, current one; every other service's is the state from before the update.
     If the stack does not start as a whole, it starts each service by itself.
     If even that is not healthy, it leaves the previous release running and says so.
     No service that ran before is to be down afterwards: while one is, the update stays in flight and a later run goes on with the way back, and a run that installs then also tries a newer release (and `--back` the one before).
     Once the state and the release are back, going on means to start what does not run, by itself: what runs is never stopped for it.
     Each nightly run tries that once, the recovery only when something has changed (another service lost, a missing device there again); until then backups are made as usual and `apply`, `bootstrap`, `up` and `restart` run, since the state is whole.
     The wait is told once when it begins and once when it ends, apart from the alerts about the stack.
     Once a run has ended with the stack in order but the snapshot not back, no run puts it back by itself, since what runs learns from then on: the owner is told once and decides, with `cave update --back --state keep` (today's state stays, the update ends) or `--state snapshot` (the snapshot is put back, and what it replaces is kept as one).
     Until then backups are made and those commands run, as while a service is waited for, and nothing is installed or repaired by itself.
     What runs and what is on the disk decide that, not the record, which a full disk may have kept from saying it.
     A later run than the one that switched keeps what it replaces as a snapshot, listed before anything is stopped; without room for that it does not put the old state back over the release from before.
     `docs/operations.md`, "Interrupted updates", has every state of an update in flight in one table.
     A power cut while Git writes the release's files leaves files of both releases, and `cave_ops` that can often not be imported.
     So before the first file is written the update leaves a mark in the checkout, `.git/cave-checkout` (the commit of the release from before, the other one, and the one checked out until then), and removes it when the last file but `cave` is on the disk.
     The script `cave` looks for the mark before it imports anything and first makes the checkout the release from before again, with Git alone; then the recovery goes on as above.
     The script itself is replaced in one step, so it is never half written, and only once the mark is gone; a script from before the mark, which does not know it, is replaced before the mark comes.
     So beside a mark there is always a script that can do this, and no mark stays for a later release.
     A release that has passed the health check of step 2 is installed, also when the record of that could not be written: a mark beside the record, `CAVE_DATA/.cave/ops/proven-healthy` (a symbolic link whose target is the commit), says so, and the next run records it; without the mark a run that was cut off goes back.
     Docker gets up to ten minutes to answer before the way back stops or starts anything.
     A service the heating does not need (`wmbusmeters`) decides nothing here, whether it does not start or exits after every start.
     A previous release that was not healthy before the update either runs again as it did (exit status 2): that is where the server was.
     The release is then recorded as failed over one that is not healthy, and while that is so, only a release newer than it is tried, not those before it; once the installed release is healthy, the record goes and the release gets one more try.

  `cave update --back` is the owner's way back from an installed release that turned out not to work: to the release the last update came from, with its kept images.
  Before anything changes it says what the two choices about the state mean, and without `--state` it stops there.
  `--state keep` keeps today's state, once the older release has validated it as step 1 does and its recorder reads the database's schema (with a newer schema it would record nothing while the stack is healthy); `--state snapshot` puts back the snapshot the update took.
  It is a switch as above, of the whole stack, with a snapshot of today's state and the same way back if the older release is not healthy.
  Then the releases it left behind count as failed, so that no run brings them back, and there is no second step back.
  It refuses, changing nothing, when no older release is recorded, its images cannot be had, it does not read the state to be kept, or the chosen snapshot is not there whole.

  Every outcome is reported as a notification.
  A release that failed is remembered and not tried again until a newer one appears or `cave update --force` is run; after one that must not be jumped over (above) a newer one alone does not end the wait, and the message says so.
  `CAVE_AUTO_UPDATE=0` switches to manual updates.
  An administrator starts the same update from Home Assistant's Install button, through a request that the server checks, and a release check every 15 minutes, or at once when asked for there, offers a new release soon after it is made (section 4.6).
- **Upgrades:** Dependabot proposes new versions of the Python packages, Actions and the other container images weekly.
  The Home Assistant image is excluded from Dependabot: it must match the Home Assistant version the tests run against (4.5), so both are raised together in one pull request, and every level of testing then runs against the same Home Assistant.
- **Rules:** no direct pushes to `main` after the bootstrap commit.
  Every change is a pull request with a green pipeline and a review by an Opus-class model or better, then a squash merge.
  The repository is public since 23 November 2026, so GitHub offers rulesets for it.
  Since 7 December 2026 the ruleset `main` enforces the pull request, the squash merge and the green pipeline on a branch up to date with `main`, and forbids deleting or force-pushing `main`; the ruleset `release tags` keeps a `v*` tag from being deleted or moved.
  The review stays a convention, since one account cannot approve its own pull request.
  (While the repository was private, the free plan offered no rulesets or branch protection.)

## 10. Security and privacy

- **The page "Extras"** (`/cave-extras`, section 6) has `require_admin: true`: Home Assistant leaves it out of the panels of anybody who is no administrator.
  That hides it and is no lock: `lovelace/config` answers any user who asks for the address, and `lovelace/dashboards/list` gives every user its title.
  So it holds nothing private: which parts are set up, and room names, which the other dashboards show too; nothing about a person, and no value of a file, a helper or `.env`.
  It switches nothing.
- **Databases are opened without root.** `cave backup`, and the monthly test of the backup outside the home, run as root and read what the containers own, but SQLite opens such a file only in a process of its own.
  It runs as `nobody`, without capabilities, new privileges, the network or a sight of other processes, and its whole file system is one new directory with the database's bytes, which root copied there through descriptors opened without following a link, holding a reader's locks.
  One new regular file comes back from it, or a word; where it cannot be shut in, there is no copy and the backup says so.
- **The release's own dashboard cards** (work packages 70, 84, 85 and 86) are JavaScript that runs in the browser with the user's session.
  They are reviewed code of the repository, served from the release, without a dependency and without a connection of their own.
  What they may call is closed, per file, each only on an entity of their own generated configuration:

  | File | Services |
  |---|---|
  | `cave-wall-card.js` | `climate.set_temperature`, `climate.set_preset_mode` (the rooms' `climate.cave_*`), `button.press` (their resume buttons), `homeassistant.toggle` (the lamps), `select.select_option` (`select.cave_home_mode`), `input_button.press` (only `input_button.cave_everything_off` and `input_button.cave_good_night`, work package 76), `switch.turn_on` and `switch.turn_off` (only `switch.cave_on_our_way`, section 5.21) |
  | `cave-plan-card.js` | `homeassistant.toggle`, `input_button.press` (only `input_button.cave_tv_on` and `input_button.cave_tv_off`), `button.press` (only `button.cave_laundry_<id>_emptied` of the machines on the plan, L4) |
  | `cave-month-card.js` | `cave_heating.month`, `cave_costs.month`, `cave_laundry.month` |
  | `cave-parcels-card.js` | `cave_parcels.details` (work package 92), `cave_parcels.done` (work package 105) |
  | `cave-tv-card.js` | `media_player.volume_down`, `media_player.media_play`, `media_player.media_pause`, `media_player.volume_up` (only the TV's `tv`), `input_button.press` (only `input_button.cave_tv_off` and `input_button.cave_tv_on`) |
  | `cave-neon-card.js`, `cave-neon-plan-card.js` | none |

  They make one websocket call (`history/history_during_period`), and navigate only under `/cave-heating` and to `/cave-neon/neon` and `/cave-neon/plan` (work package 86; written out, both pages of the system that every user may open); they use no `fetch`, WebSocket, `eval`, storage or resource of another host, and escape every name and state.
  The month card (work package 84) calls only the three actions `cave_heating.month`, `cave_costs.month` and `cave_laundry.month`, which change nothing, through one function that refuses any other domain, and navigates only under `/cave-heating`.
  The neon card is a subclass of the wall card that neither overrides, assigns nor calls what calls a service, holds the list of what may be switched or handles a tap, and that listens for, presses, navigates and schedules nothing; it alone uses `document`, in one fixed form that registers its font from the release (same host).
  The neon plan card (work package 86) is a subclass of the plan card held to the same, with the listeners, the long press, the window of a machine that is done and the whole-screen rule the plan card's.
  The TV's part of the wall card (work package 82, section 23) is a file of its own, `cave-tv-card.js`, with a small limit of its own: the wall card puts its element among its buttons and hands it `hass` and its configuration, and no other element gets them.
  It has no websocket call and does not navigate.
  A missing or failing file leaves the wall card drawn without the TV.
  The parcels' card (work packages 92 and 105) calls only `cave_parcels.details` and `cave_parcels.done`, each through one function, takes a press on its own buttons alone, in one written form, makes no websocket call and does not navigate.
  `done` follows two presses on one button within 5 seconds, where a double tap and a held key count as one, and the integration answers it only for a person of `details_for` (P12).
  A test reads the files for this.
- **What is in the parcels** (section 19.3, P11) is told only to the people of `details_for`.
  Home Assistant does not tell an action which device calls: a wall tablet needs a user of its own that is not named, or the wall shows everything.
  Reading and changing the parcels' mailbox through Home Assistant's own IMAP actions is for administrators (P11).
  Who can read the texts all the same: an administrator (the IMAP actions, a script that calls the action and its trace, debug logging of `homeassistant.components.websocket_api`, which logs every answer, a backup downloaded from Home Assistant, a person's login changed, or a person's state set through the API), whoever has the mailbox, and whoever can read the server's files.
  The backups on the server and in `CAVE_BACKUP_COPY_TO` are not encrypted (mode 0600 on the server); the copy outside the home is encrypted.
  A backup keeps the texts of its day for as long as it is kept, by default up to three months on the server and six outside; the same holds for an update's snapshot and for a copy set aside because the store could not be read.
- No port is opened to the internet. Remote access is through the FRITZ!Box VPN.
- **Public holidays and days off** (section 5.20) say that somebody is at home by day, and in which region.
  The dates are in the state file, and the recorder keeps when the two switches were on; both are in the backups. The diagnostics and the log leave them out (DO8).
  The country and region stand only in Home Assistant's Holiday integration.
- **The question about a new phone** (section 5.19, `ask_new_devices`) is about other people's devices.
  Its message names the phone, the owner's decision of 27 December 2026: the name its owner or the household gave it goes to the recipients' phones through the push services, and stands in Home Assistant's notification, which every login can read, until the question goes.
  As every message's text, it is also in what Home Assistant keeps of the actions and events that sent it: the recorder's records, up to 90 days and in the backups, and the traces of the sending script and automation.
  `cave_heating` writes no name into its log, the diagnostics or the state file, and no address or time of coming and going into any of these or the message.
  Kept are a keyed hash and a date for each phone, and the hour at which a question that stands is removed.
  The key lies beside the hashes in the state file, so it is in the backups too, and whoever has both can find out by trying whether a known address was among them.
  Apart from this part, the router and Home Assistant's registries hold the names and addresses of the devices that joined, and so do the backups; Home Assistant's own log names a new tracker.
- **The alarm of a silent home** (`CAVE_SILENCE_URL`, section 4.5; empty by default) sends to an ntfy server outside the home every 15 minutes, where an alert goes out only when something is wrong.
  That service learns the topic, the home's public IP address, the time of each report and so when the home was offline, and the server's name in the title; ntfy.sh keeps its logs for up to 60 days.
  No room, device or reading is sent, and no text says anything about who is at home.
  Whoever knows the topic can read the pending alarm (and so see that the home is online), cancel it and send false ones: a long random name is the protection, or a token on a server with accounts.
  Nothing new comes in: of an answer the server uses `sequence_id` for a comparison and `time` as a number within bounds.
- **The shopping list** (section 24): Home Assistant has no rights per list, so every user can read, change and empty every list.
  The wall shows the number only; a visitor who taps it gets the list's page, unless `shopping_on_wall` is `false`.
  The recorder keeps nothing of the list's state; the action that added or ticked an entry is recorded with its text, as every action is.
  A picture in an entry's note is fetched by every device that opens the list, from the address in the note (X4).
- **The appointments** (section 24): every user sees every appointment.
  The wall shows nothing of them unless `appointments_on_wall` says so, and a visitor who taps the chip gets the page.
  A calendar at a provider is a connection to it: its provider learns the home's public IP address and when it is read, which with this system is every hour from 06:00 to 22:00 too.
  Its secret address is a password, kept in Home Assistant and in every backup.
  The recorder keeps nothing of a calendar.
- **The indoor camera** (section 20) is the first device that can see and hear.
  Its pictures and sound are with its maker, not with the system: nothing is stored or sent by the system, and the recorder leaves out the camera entities.
  Who is a user of the dashboard can see the live picture at any time, also while somebody is home.
  Ring's login token lies in Home Assistant's state and so in every backup: whoever has it can look into the home from anywhere.
  It is ended by signing the device out in Ring's app ([cameras.md](cameras.md#if-something-leaks)).
  Motion, the detection switch and the last activity are presence data like every reading here.
- **The TV** (section 23): the app for messages takes them from everybody on the home network, without a password and not encrypted, and what is shown on it can be read by everyone in the room, so the list of what it shows is closed (F14).
  Titles are strangers' text (F4).
  The recorder keeps nothing of what is watched (F5).
  The optional music when somebody comes home tells Google when that is (F12).
- The MQTT broker requires a password and listens only on localhost and the internal Compose network.
  The Zigbee2MQTT UI requires a token.
  Every client has a login of its own on the broker, created by the commands of section 4.4, and is given only its own.
  The broker's access control list (`mosquitto/acl`, work package 62) lets each login read and write only the topics its client uses: Home Assistant the discovery prefix, Zigbee2MQTT's base topic, and reads of the allocators' topics (and, for the demo only, of the simulated outdoor sensor's `cave_sim/#`); Zigbee2MQTT its base topic and the discovery prefix; wmbusmeters `cave/radio/#`; the health check the broker's version; the simulator, in the demo and the pipeline only, the topics of the devices it simulates.
  A client that is taken over can therefore neither read nor write another client's topics outside what both share, which is little: Zigbee2MQTT and Home Assistant share the Zigbee topics and the discovery prefix by design, so either can still forge a Zigbee device's state or command or a discovery message.
- A backup holds every password, so it leaves the home only encrypted, for a key the owner keeps outside the home and only where the owner set it up (`CAVE_OFFSITE_TO`, section 11).
  The one new outgoing connection is rclone's, run as the user `cave-offsite`; no port is opened.
- Secrets are generated on the server and never committed: `.env` and the state directory are outside version control. On the development machine a hook scans commits and pushes for secrets.
- Supply chain: pinned image versions, Actions pinned to commit hashes (enforced by the repository's Actions settings since 7 December 2026, which also allow only GitHub's own actions and the two third-party ones in use), workflow tokens with the minimum permissions.
  The server reads the public repository over HTTPS and holds no key for it; it installs only release tags whose commit is on `main`.
- Which connection leaves the home and who learns what by it is the first table of section 10.1; no control path of the heating, the garage door, the cooling or the lamps needs one of them.
  The air conditioner's key is fetched from Midea's cloud once when the unit is added, and the unit's own Wi-Fi module keeps its connection to Midea's cloud unless the owner blocks it (section 14).
- Home Assistant's container can write one directory on the server besides its own state (section 4.6), the request directory, and what it writes there can at most start, once every five minutes, the update to the release the nightly run would install anyway.
  The server takes every request by renaming it out of the container's reach, opens nothing but a regular file, checks it strictly and runs nothing named in it; the container also has no capability to create device nodes.
  Only administrators can press Install, which Home Assistant enforces itself; a check for a new release, which changes nothing, is open to every user, at most once a minute.
- Every container drops all capabilities and adds back only those its start or its work needs, and no process in one can gain another (`no-new-privileges`).
  Home Assistant keeps `DAC_OVERRIDE`, `CHOWN` and `FOWNER`, the broker `CHOWN`, `DAC_OVERRIDE`, `SETUID` and `SETGID` until it has become its own user, who has none, and Zigbee2MQTT and wmbusmeters `DAC_OVERRIDE`.
  Without Bluetooth none has `NET_RAW`, one of Docker's defaults: nothing the guides set up needs it, but Ping and Nmap Tracker, which an owner may add, report `not_home` without it, and `cave status` says so.
  Their root file systems are read-only, except Home Assistant's, which installs into it the Python packages of an integration that its image lacks.
  `docs/operations.md` ("The containers' rights") gives the reason of each and says how to add one for an integration of one's own, and a test holds the list.
- Home Assistant's container gets no Bluetooth unless the owner links `compose.bluetooth.yaml` as `compose.override.yaml` for Bluetooth room sensors (section 11).
  It then reaches the host's system bus as root and has `NET_ADMIN` on the host's network, which Home Assistant's documentation asks for; such a container counts as root on the server, so this is a choice for the owner, made in the guide (`docs/bluetooth-sensors.md`) and not by any default.
  An ESP32 as a Bluetooth proxy needs none of it.
  A sensor on Xiaomi's firmware 2.1.1_0159 needs a Mi Home account once, before the custom firmware; afterwards none.
- The lamps' remote (section 18) is encrypted with a key set once in Shelly's app (B6).
  The key is in Home Assistant's BTHome entry and therefore in every backup, and in the owner's password manager; never in the repository.
  Without the key a forged press is refused, and a plain advertisement from the remote's address raises BTHome's repair "encryption removed".
  With it, or with a press recorded from the air, a forged or replayed press can do what a button does and nothing more: toggle one lamp of `cave/lamps.yaml`.
  That is never the garage door (the validator refuses its relay and contact as a lamp) and never the home mode; it is not the cooling or the heating as long as each lamp's `entity` is a lamp's plug, as the guide says, because the validator takes any `switch` or `light` that is not the system's own (B4).
  A recorded press is refused once a newer one was heard in the same run of Home Assistant, unless its counter is below 100; after a start of Home Assistant it is taken until the remote's next own packet is heard (B6).
  What the remote's presses tell about who is home stays on the server (B8).
- Whoever can log in to Home Assistant can open the garage door.
  Home Assistant is reachable on the home network and through the VPN only.
  The Shelly's own web page gets a password, and its cloud connection stays off (section 13).
- The integrations' own services (`cave_*`) that do something administrative require an administrator, which Home Assistant enforces: the cost services that record, correct or confirm a reading or record the monthly information, each integration's `reload`, and the garage door's `clear_problem`.
  A call that carries no user, such as an automation or `cave apply` with the script token, is allowed, as it is for Home Assistant's own administrator-only services.
  A button's press carries the user who pressed it, and a button is no such service: by the owner's decision "Clear problem" of the garage door and the buttons of the form for the readings are open to every login, although the services that do the same are for administrators.
  Everyday heating and cooling comfort control (`cave_heating`'s hold, boost, release and resume-schedule, `cave_cooling`'s resume) stays open to any logged-in user, as does the cost what-if calculator, which changes nothing; controlling a thermostat or the home mode through Home Assistant's own entities is unchanged.
  Such a login can also change helpers and switch automations on and off, as in every Home Assistant.
- The air conditioner's local token and key are stored in Home Assistant's state and therefore in every backup: whoever has them and reaches the unit on the network controls it.
  They are never printed, and Home Assistant's diagnostics leave them out.
  The unit itself keeps the connection to Midea's cloud that its Wi-Fi module was built for, unless the owner decides otherwise (sections 14.1 and 14.6).
- With the weather configured (section 5.7), Met.no receives the home's location rounded to two decimals and its elevation rounded to 10 m, about every three to four hours (more often only while its requests fail, section 5.7), from the home's public IP address, which it logs together with the coordinates; Met.no recommends a proxy to anyone who must not show it, which this plan does not build.
  The rounding is done by `cave bootstrap`, before Home Assistant stores the location; `.env` keeps what was typed there, so the guide (`docs/install.md`) suggests typing the rounded values.
  Without `CAVE_WEATHER_LOCATION` nothing is sent.
  Not covered by the rounding: an entry moved on the map or a Met.no entry added by hand sends what was typed; bootstrap reports both but cannot prevent them.
- With weather warnings (section 22), the German weather service learns the municipality's warn cell ID and the home's public IP address every 15 minutes.
  The warn cell stays in Home Assistant's own DWD entry (U12); the DWD integration's diagnostics download names it and is not to be shared.
  With `pollen:` in `dwd.yaml` the service also learns the home's public IP address when its pollen file is fetched; the pollen region stays in that file and its copy, mode 0600, and is sent nowhere (section 22.7, U13 and U21).
- The calendar of the bin days (`cave/bins.ics`) names the home's address in every entry.
  Only `cave apply` reads it, in a one-off container that gets it on standard input, and keeps nothing of it but bin ids and dates; its mode is 0600 (section 21, rule T7).
  With the city's form, `cave/bins.yaml` and its applied copy name the address too, with mode 0600; `cave_bins` sends it to the host of the configured `url` only (rule T12).
  It is in the backups, as all of the state.
- The allocators' readings, the heating bill and the prices are the household's data and stay on the server.
  If the allocators are ever received by radio (section 15.3), a receiver picks up every allocator and meter in range, the neighbours' too; everything that is not the flat's own is discarded unread: never logged, stored or shown.
  If the monthly information is ever read from the mailbox (section 15.3), the mailbox's login is stored in Home Assistant's state and therefore in every backup, as the air conditioner's key is, and only the provider's messages are searched for.

### 10.1 What leaves the home, and what comes in

Whoever adds a connection or a source adds its row here and, for a source, in the [threat model](security.md#sources-outside-the-system), in the same pull request.

**What leaves the home.** Every service also learns the home's public IP address and the time; that is not repeated.
The first five rows are in every home, the others only once the household sets the part up.

| Connection | Set up by | It learns | When |
|---|---|---|---|
| GitHub: the releases of this repository | Always | Nothing more | Every 15 minutes, and at an update |
| The image registries (`ghcr.io`, Docker Hub) | Always | Which images | At an update that brings a new image |
| The package servers of Debian and of Docker | Always | Which packages | Daily, by the operating system |
| The time servers the operating system is set to: Debian's, unless the server or its network names others | Always | Nothing more | Regularly, by the operating system |
| `brands.home-assistant.io`, asked by Home Assistant's own `brands` | Always | Which integration's icon | When one is shown and the stored copy is missing or old |
| GitHub: the list of firmware for Zigbee devices, asked by Zigbee2MQTT | With Zigbee devices | Nothing more | When a device asks for firmware |
| Apple's or Google's push service, through the relay of Home Assistant's phone app | `input_text.cave_notify_service`, `recipients` | Every message's title and text, with `ask_new_devices` the new phone's name | At every message to a phone |
| MyFRITZ!, asked by the FRITZ!Box and by the phone (section 7) | The VPN's guide | The address the VPN needs | When the address changes, and when the phone connects |
| Met.no (section 5.7) | `CAVE_WEATHER_LOCATION` | The location rounded to about a kilometre, the elevation rounded to 10 m | About every three to four hours |
| The German weather service, by Home Assistant's own integration: warnings (section 22.1) | The integration, `dwd.yaml` | The municipality's warn cell | Every 15 minutes |
| The German weather service, `opendata.dwd.de`: the pollen file (section 22.7) | `pollen` in `dwd.yaml` | Nothing more | About once a day |
| The provider of the parcels' mailbox (section 19) | The integration IMAP, `parcels.yaml` | The login, and that a message is read | Connected all the time |
| The city's web form for the bin days (section 21) | `form` in `bins.yaml` | Street and house number | About once a month; once a day while the dates run out |
| A calendar or a to-do list kept at a provider (sections 5.11, 5.20, 24) | Its integration, `household.yaml` | The login or the calendar's address, and a list's entries | As its integration asks; for `calendars` also hourly from 06:00 to 22:00 |
| The address of a picture in the note of a list's entry (rule X4) | Whoever writes the note | That the list was opened | When a device opens the list's page |
| Ring's cloud and Google's push service for it; for the live picture also Home Assistant's STUN server (section 20) | The integration, `cameras.yaml` | Pictures and sound, movements, the switched detection, when somebody looks | About once a minute, and at each movement and look |
| Midea's cloud (section 14.1) | Adding the unit | Once the account, for the unit's key; from the unit's own module how it is used, unless its internet access is blocked | Once; the module all the time |
| YouTube, opened by the TV (rule F12) | `welcome` in `tv.yaml` | When somebody comes home, on the TV's account | Once a day at most |
| OpenStreetMap, asked by Home Assistant for its map card | A phone's position or a person in `presence`, `plan.yaml` | The part of the map that is shown | While the plan page is open, for pictures Home Assistant does not have in memory |
| An ntfy server outside: the alarm of a silent home (section 4.5) | `CAVE_SILENCE_URL` | The server's name, and when it did not report | Every 15 minutes |
| The address for alerts, if it is outside | `CAVE_ALERT_URL` | The server's name and what happened, in fixed words | When something is wrong, and when it is right again |
| An ntfy server, by the plug's script ([the server is silent](server-silent.md)) | `shelly/server-silent.js` | That a server is silent or back, without a name | At those two moments |
| The storage outside for the backups (section 11) | `CAVE_OFFSITE_TO` | An encrypted file, its size and name | Every night |

What a phone, the TV, the FRITZ!Box or the camera's app asks by itself is theirs and not listed, and neither is what a Shelly device asks by itself: its maker for new firmware, and a time server.
The guides leave the cloud connection of Shelly devices off, and Home Assistant's own analytics and alerts are off too.

**What comes in, and who checks it.** Who can write to each source, and what it can change at most, is in the [threat model](security.md#sources-outside-the-system).

| Input | Checked by | How |
|---|---|---|
| A release | `cave update` (section 4.4) | Only a release tag whose commit is on `main`; checked against the home's files before the switch, rolled back if unhealthy |
| Container images | Docker | The digest in `compose.yaml` |
| The operating system's and Docker's packages | apt, `scripts/provision-host.sh` | The packages' signatures; Docker's key by its fingerprint |
| The outdoor temperature and the forecast | `cave_heating` (section 5.7) | A number with a unit, not older than `outdoor_stale`; without it nothing is switched off for summer |
| The messages of the parcels' mailbox | `cave_parcels` (P2 to P5, P8, P11) | Known senders, closed patterns, at most 2 MiB a text; only a fixed vocabulary, and texts cleaned and cut |
| The city's form and its calendar | `cave_bins`, `cave apply` (T2, T5, T7, T8, T10) | One host, no redirect, bounds on time and size, a complete calendar that agrees with the dates before it |
| Weather warnings | `cave_dwd` (U1 to U4, U9) | The event's code from a table, plausible times; the text only on "More", cut and escaped |
| The pollen file | `cave_dwd` (U13 to U16) | One address, no redirect, bounds on time and size; numbers only |
| Calendars: holidays, public holidays | `cave_heating` (H1, H7, H9, DO1) | The title, readable dates within the bounds, ten seconds; a holiday that begins with someone home is told |
| The shopping list and the day's appointments | The generated cards, `cave apply` (X4, X12, X13) | Shown as text, a note as Markdown, a title on the wall cleaned and cut; no calendar the heating uses, and they decide nothing |
| The camera's movements | The generated automations (C4, C5, C7) | They send a message and decide nothing else |
| Titles from the TV | The dashboards (F4) | Cleaned, cut and shown as text |
| Names of devices, errors of integrations | The generated cards and the package's notifications (section 6) | Cleaned and shown as text |
| Phones: who is home | `cave_heating` (section 5.4), `cave_garage` (section 13.4) | Missing counts as home; the door opens by itself only under every condition of its rule |
| Phones: a button or an answer in a message | `cave_heating`, `cave_cooling`, `cave_laundry`, `cave_costs` (W12, L13, section 15.3) | Only for a message that was sent; a reading is a number of a fixed form, and has to be plausible |
| The router's list of devices | `cave_heating` (G13 to G17) | It asks a question and switches nothing; a name from it is shown as plain text, cut and escaped |
| Zigbee, Bluetooth and the FRITZ!Box: readings | The broker's logins and list; `cave_heating` (section 5.4), the remote's key (B6) | Range and age; a silent sensor stops counting |
| The allocators' radio | wmbusmeters, `cave_costs` (section 15.3) | Only the flat's own numbers, with their key; a reading has to be plausible |
| The answer of the silence alarm's server | `cave watch` (section 4.5) | One value compared, one number within bounds |
| People, on the home network or through the VPN | Home Assistant's login | Administrators only for updates and administrative services |
| Home Assistant's request to the server | `cave update --request` (section 4.6) | Taken by renaming, a regular file, checked strictly, nothing in it is run |

**An ordinary login**, such as the partner's or a wall tablet's, controls every room, the home mode, the lamps, the cooling, the TV and the garage door, sees the live picture and the costs, and may ask for a check for a release.
It cannot install a release, call the administrative services or use the mailbox's IMAP actions (above).
Home Assistant has no rights per entity, so this holds for every ordinary login alike.

## 11. Operations and extension points

**Installing:** provision the host with `scripts/provision-host.sh`, clone the repository, run `./cave init`, add the FRITZ!Box credentials and the coordinator address to `.env`, then `./cave up` and `./cave bootstrap`.
Pair the devices, describe the rooms in `cave/heating.yaml`, and run `./cave apply`.

**The host** is prepared by the same script for what a server meets at home, whatever the machine (work package 35).
At boot, Docker waits up to five minutes for a nameserver in `/etc/resolv.conf`, because a container on the host's network, as Home Assistant's, keeps the copy of that file it got at its start: a server on Wi-Fi, or one that starts before the FRITZ!Box after a power cut, would otherwise run Home Assistant without name resolution until it is restarted.
A machine with a battery of its own, such as a laptop, is shut down cleanly once it runs on its battery at 8 % or less, so that a long power cut ends in a shutdown and not in a crash; afterwards it stays off until someone presses its power button, unless its firmware starts it when the adapter gets power.
On a machine without a battery the guard does nothing. [operations.md](operations.md#the-host-name-resolution-at-boot-and-the-battery) describes both.
Bluetooth is set up only when asked (`provision-host.sh --bluetooth`, work package 36): BlueZ with its experimental interfaces, which Home Assistant needs for passive scanning, and nothing of it otherwise, even on a machine with an adapter, because on a laptop Bluetooth may share the Wi-Fi's antenna and the container needs more rights for it (section 10).
Once set up, every run keeps it as the release has it; none removes it.

**Backup:** `cave backup` runs nightly.
It archives `CAVE_DATA` and `.env` without stopping anything, with a consistent and compact copy of each database (`VACUUM INTO`, else the database's own online backup; made by a process without root, section 10), and can copy the archive to a second location such as storage attached to the FRITZ!Box.
`cave restore` is the documented way back, including onto a new server.

**Rolling backups** (work package 78), at each of the two places for itself:

- Kept are the newest archive of each of the last `CAVE_BACKUP_KEEP` days that have one, of each of the last `CAVE_BACKUP_KEEP_WEEKS` ISO weeks and of each of the last `CAVE_BACKUP_KEEP_MONTHS` calendar months (UTC, by the time in the name; names dated ahead are kept and count for none; after a jump of more than 45 days everything is kept).
  In any case also the archive just written, every file written within the last 7 days and the newest archive without unreadable databases.
  Only the command's own names, and only regular files, are touched.
- A new archive is read back from the disk to its end before it gets its name, and the copy is compared with it; before that nothing is deleted on its account.
- Room is made before writing: first what a killed backup left; then, if deleting what may go would be enough and one of the newest three is whole, one archive at a time: what is not kept, then what is kept, the oldest first, then those of the last 7 days, those dated ahead last.
  Never for room: the three newest kept, and the newest without unreadable databases.
  What would have been kept and went is said, and alerted (4.5) once a run where fewer archives are left there than the last run left or than there were at the start of this one.
  A deletion whose space does not show within a minute (snapshots) stops it, and nothing more is deleted there for room until that space is free; where that cannot be recorded first, nothing is deleted for room.
- Where it does not fit, or the disk fills while writing, no archive and no partial file is left behind and what is there stays; the other place is served all the same.

**A copy outside the home** (work package 75, `docs/offsite.md`): optional.
`cave offsite` copies the newest backup there, encrypted before it leaves the server, and proves monthly that such a copy can be read back.
Only `rclone` talks to the provider, as a user of its own that sees nothing but the encrypted file.
What protects the copies from a server that was taken over is the provider's keeping of old versions.

**History** (work package 78).
Home Assistant's database keeps measured numbers (every sensor with a state class, and the mould sensors) for 30 days, everything else it records for 90 days (`purge_keep_days`), and the hourly long-term statistics for good.
The first is the automation of `homeassistant/packages/cave_history.yaml`, which calls `recorder.purge_entities` at 04:05 every night; a night missed is made up the next, and without it everything stays 90 days.
Not recorded at all: `camera`, `device_tracker`, `media_player`, `remote`, `notify`, `todo` and `calendar` entities (the last two for section 24), radio quality (`sensor.*_signal_strength`, `_signalstarke`, `_rssi`, `_linkquality`, `_bluetooth_signal`, `_wi_fi_signal`, `_wlan_signal`), the router's throughput (`sensor.*_throughput`, `sensor.*_durchsatz*`), `sensor.*_last_seen`, the notifications' own check, the TV's two automations "TV shows today's parcels" and "TV music when coming home" (section 23), and of the mould sensor the attributes `dew_point`, `surface_humidity`, `surface_temperature`, `temperature`, `humidity` and `outdoor`.
What is not recorded has no history, no logbook line and no long-term statistics; the old rows of it are removed by the same automation.
`person` entities, `binary_sensor.cave_home_occupied`, the rooms' own sensors, the climate entities, the reasons, the energy counters and the contacts stay recorded.

**Stored state the code cannot read** (issue #166).
What an integration keeps across a restart in Home Assistant's `.storage` follows one rule in all of them: a stored part that its code cannot read (a file of another version, a damaged file, a value it cannot use, such as a date outside the years it can count with) is kept, logged, reported once by the integration's repair notice `stored_state_unreadable`, which names the part and the copy, and replaced by the first-start value of that part only; the integration starts, and everything else in the file is kept.
Kept means: before the integration writes the file again, its bytes go unchanged beside it as `<file>.unreadable-<UTC time>` in the same `.storage` directory, once per file and start, with the file's permission bits, never through a link; the new copy always stays, and of the earlier ones the newest two by name; [the operations guide](operations.md#a-part-of-the-stored-state-could-not-be-read) says how to bring one back (stop, copy over, start).
The notice is no refusal of an applied copy and leaves the stack healthy (4.5): the integration runs, and what the part held is in the copy and the backups.
The garage door's state file is stricter, as G2 asks: one it cannot read is also the door's standing problem.
While `cave_heating` runs, each feature's hooks (configure, the readings it is told, at a start, on a reload and with each change, for each entity on its own, next moment, part of the state file, start, evaluation, stop, and in each room its creation, early heating, decision, target, change at a thermostat, next moment and part of the state file) are called on their own, a room's for that room alone, through one interface (work package 57): a hook that fails is logged once until it works again, shown under `failing` in the diagnostics and replaced by its first-start value (a next moment is asked again five minutes later, a part of the state file is kept as written last, or before the first write of a run as the file held it, and never written as null), and the timer, the state file and the other features go on.
What is shown is guarded alike, each entity on its own (work package 113): an entity whose display fails keeps what it showed, one that shows a feature's judgement of a room is unavailable or unknown, and every other entity shows what was decided.
So an error in a feature that only sends messages neither ends the set-up nor freezes what the home shows.
What has failed for ten minutes without working once in between is told to the owner by one repair notice, `feature_failing` (work package 113), which names every such part in the words of the dashboard and in the setting's language (4.5); it changes with what fails, goes with the evaluation in which everything works again, and pushes no message.
A room whose own evaluation fails is named too, beside its problem sensor, and so are the thermostats' ranges.
What is asked only when something happens (a turn at a thermostat, the changed clock, a start) and failed once is logged and not told, because nothing says that it still fails: it is named once its tries have failed for ten minutes from the first to the last.
Three such failures last by themselves and are named after ten minutes: a feature that could not take its configuration, one that could not say which sensors and entities it listens to and so is told nothing until the next start or reload, and a state of an entity that a feature could not take, until the next one.
An optional message is not named closer than that (section 5.18, J12).
The presence is the one feature whose first-start value would be cold, so while it fails somebody counts as home (section 5.4).
The notice is no refusal of an applied copy and leaves the stack healthy (4.5), so a new release that brings such an error is not rolled back.

**How long what is kept.** The recorder keeps the history of every entity for a number of days (section 2) and the hourly statistics of sensors with a state class for good.
Beyond that, the integrations keep in `.storage`, and so in every backup: the costs' days and readings (15), the book of days (5.8: per day the heat demand, openings, mould risk and time running, for good) and the list of laundry runs (17.3, for good).
Nothing removes them.

**Later additions, none of which changes the architecture:**

| Addition | How |
|---|---|
| Underfloor heating | Relays on the manifold through Home Assistant; `cave_heating` gains an on/off actuator type next to thermostats. |
| Boiler or heat pump | Local bus adapters that speak MQTT, such as ebusd for Vaillant or EMS-ESP for Bosch and Buderus. |
| Anything else | Home Assistant's own integrations, added in its UI. |
| Custom phone app | A client of Home Assistant's API (section 7). |
| Adaptive start ("optimum start") | Built as the learning pre-heat of section 5.9 (work package 38): `cave_heating` learns per room, from its own warm-ups, how long it takes to reach comfort, and starts that much before the schedule's comfort begins. A lead that follows the weather would use the outdoor mean each warm-up records. |

## 12. Risks and open points

| Risk | Mitigation |
|---|---|
| The copy outside the home is unreadable when it is needed, or gone: the key or the access lost with the house, the provider's account closed, a server taken over that deletes the copies | The key is confirmed before the first upload and kept with the access outside the home; a monthly test reads a copy back; old versions at the provider outlast a deletion. None of it replaces one restore tried by hand (`docs/offsite.md`). |
| Simulators differ from real devices | `cave device-check` on each real thermostat; the hardware acceptance checklist; recording real messages into the fixtures. Until hardware arrives, "connects to" means proven against the simulators and Home Assistant's own integrations. |
| Not confirmed without hardware: whether the FRITZ!Box reports a new setpoint before the valve has it; what a neutral FRITZ!Box timetable looks like; what the FRITZ!Box reports during its own window detection; whether and when a Sonoff switches away from the external temperature, and whether it returns by itself when the feed resumes; what a Sonoff reports while its own frost protection is heating | Listed on the hardware acceptance checklist. The fake FRITZ!Box supports both reporting behaviours, and the controller is tested against both. Device settings are written again after the feed resumes, which covers a Sonoff that does not return by itself. The first three points are to be answered by recordings of the owner's own FRITZ!Box made with `cave_sim.fritz.record`; they are pending (work package 60). |
| Not confirmed without a FRITZ!Smart Control 440 and 350: whether the 350's alarm state 1 means open; how fast a change of either reaches Home Assistant; how long one that stopped answering stays present in the box; how often and in which steps the box's automatic offset changes, and whether the thermostat reports its reading with the offset | Listed on the hardware acceptance checklist (point 1.9). The fake FRITZ!Box assumes the alarm on while open, changes known at once, and the offset changed at each simulator step in 0.5 K steps and reported with the reading. The controller sends nothing because of the offset, whatever its steps, and a 440 or 350 that is not present is unavailable as any device is. |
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
| Receiving the allocators by radio may be prohibited (§ 5 TDDDG) | Built as an option (work package 30) that the owner chose, knowing the open legal question (section 15.3); off without `radio`. Reading the display, prompted by a phone notification, is the default. |
| Met.no changes or ends the endpoint that Home Assistant's integration uses, or the weather is missing for days | No control path needs it (R1): the summer mode switches nothing off on missing data, and after three days without it the season becomes `unknown` and its own `off` returns to `auto` (section 5.7, S7), the costs fall back to their table, and a notification says so. A sensor at home can replace Met.no through `outdoor_temperature`. |
| The automatic summer mode switches at the wrong time: a building that needs heat at a higher daily mean, or a warm spell in April that ends in frost | Two thresholds with a 2 K band, several days each, the start of heating faster than its end, at most one change a day, a notification with how to undo it, and every hand change of the mode held until the season changes (S2 to S6). The thresholds are configuration. |
| The Install button in Home Assistant (section 4.6) starts an update at a bad moment, or a forged request starts one | Only the release the nightly run would install, at most once every five minutes, with the same checks, snapshot and rollback; a request older than 10 minutes is refused; administrators only. The nightly update does not depend on the button, and the button's parts failing leave it as it was. |
| Bluetooth beside Wi-Fi on one card (the owner's laptop: an Intel Dual Band Wireless-AC 3165, 1x1, whose auxiliary antenna is said to serve Wi-Fi and Bluetooth) slows or drops the server's Wi-Fi | Bluetooth only when asked; passive scanning; the Wi-Fi on 5 GHz where the FRITZ!Box offers it; a check before and after and four ways back in `docs/bluetooth-sensors.md`, down to the adapter switched off and an ESP32 proxy on Ethernet. |
| Not confirmed without the devices, for Bluetooth room sensors: which hardware version a bought LYWSD03MMC is; the flasher's activation on current Xiaomi firmware; the entity IDs Home Assistant gives; how long a sensor in a steady room sends no changed value; the range in the flat; the FRITZ!Box's offset range and steps | Every statement in the guide is sourced or marked not confirmed; the hardware acceptance checklist, section 8, has the checks. A sensor that falls silent makes the room show its thermostat's reading (section 5.4), as any room sensor does. |
| Not confirmed without the devices, for the room-sensor correction (section 5.13): how a real FRITZ!Smart Thermo 302's reading and valve answer a raised target, so whether 3 K are enough and the room settles without swinging; how its display shows the corrected target | Off unless a room asks for it; bounded in size and rate, held while a command is in flight, the room is on its way or its sensor has been quiet for two intervals, zero with a stale sensor or one unavailable for 30 minutes; the hardware acceptance checklist, point 8.8, has the checks, and `sensor_correction_max` goes up to 6 K. For `full_warmup: true`: whether a real thermostat opens its valve further at a higher target while it reads below it, and how much earlier the room is warm. Two effects only a real home shows are left to that checklist: while the boiler's night setback (or any time the radiators get no hot water) keeps the room below its target although the thermostat's valve is open, the correction climbs towards its maximum, and the room may overshoot in the morning when the heat comes back; and since 0.4 K around the target count as there while the thermostat moves in 0.5 K steps, a room may hunt slowly by half a degree. |
| The learning pre-heat (section 5.9) learns the wrong lead: a thermostat's reading next to the radiator, a boiler in its night setback, an airing or a hand change in a warm-up | A warm-up is used only when nothing of P5 happened in it; medians and an outlier rule rather than means; a warm-up that a pre-heat began in the boiler's night is discarded and marks a no-heat time that later pre-heats keep out of (P6), so a slow night never raises the lead; one room's faulty radiator marks a no-heat time for that room only, and every room's warm-ups that heated end it; a lead never longer than `max_lead`; the plain schedule while a room's model is learning or doubtful (P8); in the owner's home only rooms with a room sensor act; the switch starts off, so the owner sees when it would start before it acts; every pre-heat in the room's reason. The simulator's boiler day, radiator delay and DECT delay that the tests assume come from one test morning in the owner's home; the rooms' own warm-ups replace them as they come. |
| The window-open reminder (section 5.10) misses a window: a Bluetooth contact out of range, with a flat battery, or shown unavailable between its beacons | A contact that falls silent is reported as a device unavailable and, in a room with a thermostat, through its problem sensor; an opening goes on across a dropout and a contact back `on` from unavailable begins one (W2); the contact's beacon, range and battery are on the hardware acceptance checklist. The thermostats' own detection, which would remind after nearly every airing, is off unless asked for (W4). |
| The mould guard (section 5.12) misjudges a wall: an old building's corner colder than DIN 4108-2's minimum, a wall behind a wardrobe, the walls' stored heat lagging behind the weather, a sensor far from the outer wall, or the outdoor temperature assumed from the month | The estimate is a guide, and says so: the notification names the readings and the outdoor temperature it used, and whether that was assumed; `surface_factor` can be lowered for a home with colder corners; the assumption without an outdoor temperature is 5 K colder than the month's mean, so it errs towards warning; the protection is off until the owner switches it on, and a boost, a hand change, a window pause and the home mode `off` still win (row 4a). |
| GitHub Actions minutes | Free on GitHub's runners since the repository is public (23 November 2026); until then the free plan's 2,000 minutes of a private repository applied. The pipeline is kept short and superseded runs on pull requests are cancelled, which buys time now rather than money. |

## 13. Garage door

Added on 30 November 2026 by the owner's decision. Work packages 21 to 23 built it.
Deprecated for the moment by the owner's decision of 28 December 2026: it is not developed further, while its code, its rules and its tests stay.

### 13.1 Hardware and path

The opener is a Hörmann SupraMatic E of series 2. It has a radio remote and terminals for an external push-button, and no interface of its own.
A Shelly 1 Gen4 is wired to it as that push-button: its relay, which is potential-free, closes the opener's impulse input for a second.
A wired reed contact on the Shelly's own input says whether the door is closed.
The Shelly joins the home Wi-Fi, and Home Assistant's Shelly integration reaches it on the home network.
Shelly's cloud is not used.
The remote and the wall button keep working, also while the server is down (R9).

The contact is wired so that it fails to the safe side: its circuit is closed while the door is closed, so a broken wire reads as not closed, and the Shelly's input is not inverted.

The following is the owner's research of 29 November 2026 and is not confirmed here: the impulse between the opener's terminals 20 and 21; 24 V DC at terminal 5 against 20; that this output can power the Shelly, whose range for direct current begins at 24 V (an older Hörmann manual gives about 24 V and at most 100 mA); and the polarity at the Shelly.
The guide of work package 23 gives each with its source in Hörmann's and Shelly's documentation, and the hardware acceptance checklist has the checks on the real door.
An opener's own automatic closing, if it has one, stays switched off.
Hörmann's option board UAP 1, which would give separate commands for open and close and signals for both end positions, was not chosen: it costs several times as much.
It stays possible later.

### 13.2 What the system can know

There is one contact, so the system knows two states: closed, and not closed.
Not closed means open, stopped on the way, or moving.
With each impulse the opener takes the next step of open, stop, close, stop.
An impulse to a closed door opens it.
What an impulse does to a door that is not closed depends on what the door did last, and the system knows that only if it sent the last impulse itself: the remote and the wall button are invisible to it.

The contact can be wrong: a reed that sticks, a magnet that has shifted.
A wrong contact turns a command into its opposite: if it says closed while the door is open, an impulse meant to open closes the door.
The system cannot see that before the impulse.
It sees it after (G2), and then stops; what protects a person or a car in that one movement is the opener's own force limit, which the checklist tries.

### 13.3 Rules

| ID | Rule |
|---|---|
| G1 | **One impulse per command.** After an impulse the system sent or tried to send, there is no further impulse for the travel time, a configured value, whoever asks: a send that failed or was not answered counts as sent. A command that is refused is refused, not kept for later. No command is repeated by the system. |
| G2 | **The contact decides, and a contact that disagrees stops everything.** Opening is carried out for a closed door only, closing for a door that is not closed only; any other command sends no impulse. After an impulse the contact has to do what the command expects: leave closed within a few seconds after opening, be closed after the travel time after closing. If it does not (the door is locked by its bar, it was moving and the impulse stopped it, or the contact is wrong), or if the contact cannot be read when the check is due, the door's problem sensor goes on and the system says so in a notification. While the problem stands, no command is carried out and the arrival rule does not open, until a person has looked at the door and cleared the problem. |
| G3 | **Never closes by itself.** No automation, timer or away rule of this system closes the door. Closing is always the command of a person, and is offered only under G9. |
| G4 | **Opens by itself only on arrival.** The one case in which the system sends an impulse without a person's command is the arrival rule of 13.4. |
| G5 | **No state, no impulse.** While the contact's state is not known (the Shelly cannot be reached, the state is unknown, or Home Assistant has started and has no report yet), the system sends no impulse at all. |
| G6 | **A start sends nothing, and waits.** A start or restart of Home Assistant, of the stack or of the Shelly, an update, a rollback and a restore send no impulse, and nothing that was asked for before is carried out afterwards. After every start, and after every time the Shelly became reachable again, the system sends no impulse for one travel time, because it cannot know what happened meanwhile. |
| G7 | **The Shelly does nothing of its own, and the system notices when it does.** Preconditions, set by the owner before the Shelly touches the opener: the input is a switch input, not inverted and detached from the relay; the relay is off when power returns, switches off by itself after one second and does not switch itself on again (no automatic on); the device has no schedule, script or action; its access point, its control over Bluetooth and Matter are off; its web page has a password. Home Assistant shows none of these settings, so the system judges by behaviour, as far as the Shelly lets it: a relay that is on without the system's command, that is still on when the system sends its own off 2.5 seconds after the relay reported on (when the Shelly's own off after one second should have come), or that is on for longer than a few seconds raises the problem sensor as in G2. After each impulse the system sends the relay's off itself. Beyond that it sends one corrective off for a relay that is on when it should not be, and no second one until a person has cleared the problem, and none while a problem stood already when the relay came on: an off is no impulse for the opener, but for a Shelly that switches itself on again after an off (automatic on) every off becomes one, and unbounded offs would move the door again and again. What this cannot see, setting by setting, as the device tests show: (1) the relay on when power returns, "on", or "match input" with the door closed, which is the simulated device's assumed factory value: with the auto-off the relay is on only at the Shelly's start, before Home Assistant is connected again, so the opener gets an impulse the system never sees, and only the door it moved shows, as a door not closed (G8); without the auto-off the relay is still on when Home Assistant connects, and the problem goes on. (2) "Restore last": a power cut while the relay is off changes nothing, one within a pulse gives a second impulse when power returns, again unseen. (3) An inverted input reads every state the wrong way round, so the contact agrees with every command: without a light barrier nothing opens and the system reports the closed door as not closed (G8); with one, a command to close opens the closed door unseen by G2. (4) An input that is not detached (follow, flip, activate), a schedule, a script or an action: seen when they switch the relay while Home Assistant is connected, not while it is not. (5) No auto-off: seen at the system's own off; but while Home Assistant is stopped or has lost the Shelly between the on and the off, nothing ends the pulse, and the relay holds the opener's input until Home Assistant sees it and switches it off. (6) Automatic on: an on after the system's off is seen, and answered by no further off, so the relay then holds the opener's input after one impulse of the Shelly's own. (7) The access point, Bluetooth, Matter and the password: not seen at all. All are therefore tried on the table (work package 23). |
| G8 | **It says what it did.** Through `script.cave_notify` (section 6): the door was opened by the arrival rule; an arrival for which every condition held did not open the door, with the reason (a problem, an unknown contact, a running travel time, the repeat lock); a command did not do what it should (G2); the door has not been closed for longer than a configured time (10 minutes unless configured), once per opening, counted from when the contact left closed, also across a restart; the Shelly has not been reachable for longer than a configured time; the problem sensor. No notification carries a button that moves the door. |
| G9 | **Without sight, only with a light barrier.** Hörmann's documentation requires an additional light barrier for operating the door without sight of it; the guide quotes it with its source. The configuration says whether the door has one, and unless it says so, it has none. With a light barrier, which the checklist verifies on the real door, closing by command is offered and the phone's location may be the arrival entity. Without one: closing is not offered. Opening by command is for a person who sees the door: the card says so, and the command is carried out only while at least one phone named in the configuration is at home, so that the door is not opened by command while nobody of the household is there. It is not tied to the phone of the person who gives the command: a wall tablet and a household member without a named phone can open while someone's phone is at home, and so can anyone through the VPN in that time. A phone whose state is unknown or unavailable is not at home, and the card says why a command was refused. The arrival rule is available only if the owner has accepted that in the configuration, by a key of its own. And both, the phone at home and the arrival, are taken only from entities that cannot be the phone's location: a device tracker whose source is the router, which is what the FRITZ!Box's tracker is, or the helper for the phone app's Wi-Fi connection as the guide defines it. Everything else is refused, a person entity included, because it falls back to the location when the router does not see the phone. |

The owner decided on 30 November 2026, not knowing yet whether the door has a light barrier: it counts as having none until checked, and arrival opening without one is accepted for an arrival by home Wi-Fi.
What follows from that decision, and was put to the owner the same day: the door can open on arrival, and on a command given at home, without anyone seeing it, since being on the home Wi-Fi is not seeing the door; a stop in front of the house that is long enough for the phone to join the Wi-Fi opens the door even if the car then drives on, the owner is told by the notification, and without a light barrier the system cannot close it again; a phone counts as at home for some minutes after it has left, because the FRITZ!Box reports it late and the phone app cannot report at all once it is off the Wi-Fi; and with a contact that wrongly says closed, one such impulse closes an open door, with the opener's force limit as the only protection (13.2).
The checklist records where the phone joins the Wi-Fi compared with where the door comes into view, and tries a drive past the house.

**The words.** The messages are in the setting's language (4.5).
The standing problem is stored as the list of its English sentences, which an older release reads, and beside it, under `problem_said`, each sentence's key and values, from which the current language is written; a problem an older release stored as a sentence alone stays as it is, counts as the same problem when the same thing happens again, blocks the door and is cleared like any other.

### 13.4 The arrival rule

The door opens by itself after the arrival entity has changed to home (or on), if all of this holds.
The system decides once, at the end of a short settle time after that change (30 seconds unless configured), which gives the phone time to report; whatever becomes true after that opens nothing.

- Arrival opening is switched on.
  It is a switch on the dashboard, off after the install.
  The system stores it at every change, not only at Home Assistant's own intervals, so that a switch turned off stays off across a power cut.
  Its value is not part of what a restore brings back: after a restore it is off, and so it is whenever the stored value cannot be read.
  The owner switches it on after the hardware acceptance checklist for the door.
- The running system saw the arrival entity away for at least a configured time before (10 minutes unless configured), by the server's clock.
  A state restored at a start, a change from unknown or unavailable, anything unknown or unavailable in between, and a short drop do not count: the away time runs from a change from home to away that the running system saw.
- At least one condition entity is named in the configuration, for example the phone app's sensor that says the phone is connected to the car, and every one of them is on.
  An old report must not count: a car connection that was true when the phone left and was never corrected proves nothing.
  But a round trip in which the phone stayed connected to the car has to open, and the phone may not report again what has not changed.
  If both cannot be had, the first wins: a stale condition does not open the door, even if a round trip then does not open it either.
  Work package 22 read the apps' source (2 December 2026) and decided: **a condition counts as current only when Home Assistant received a report of it, changed or not (the state's `last_reported`), after the running system saw the arrival entity leave**, in either order with the arrival as long as it arrives before the decision.
  The Android app sends a sensor only when its state or icon changed since its last successful send (home-assistant/android at `d99cc257`, `SensorUpdater.kt` lines 341 to 349), also at its start, on its 15-minute worker and when the Wi-Fi changes; and a send that fails moves nothing: line 359 moves the last sent state only after a send that succeeded, and lines 364 to 373 take a failure for want of the server (the phone away without the VPN) as no error.
  So on Android the arrival opens only if the app got the car connection through to Home Assistant after the departure the running system saw: with the VPN connected while away, or after a departure the app could not report before the phone left the Wi-Fi (an "on" still unsent then goes out when the phone joins the Wi-Fi again).
  Without the VPN, a round trip with the car connected throughout does not open, and neither does an ordinary trip in which the car was switched off and on again away from home: the car connected at 07:58 and sent, the phone away at 08:03, the car off at work and on again in the evening, both unsent, and at home the "on" equals what the app last sent, so it sends nothing, the condition was last reported before the departure, and the door does not open, without a notification, since a condition did not hold.
  Whether the same trip opens thus depends on whether a send got through in the half minute of the departure; the checklist of work package 23 tries this, with the VPN and without.
  A stale connection is corrected when the phone joins the Wi-Fi, in the same report as the Wi-Fi's.
  The iOS app sends every sensor at every update (home-assistant/iOS at `d4c62704`, `HAAPI.swift` lines 1083 to 1116), but has no sensor for a car connection.
  Home Assistant moves `last_reported` for an unchanged report of the phone app (2026.11.3, `core.py` `async_set_internal`).
- The arrival entity is still home at the end of the settle time.
- The contact says closed (G5), the door has no problem (G2, G7), and no travel time is running (G1, G6).
- The rule has not opened the door within a configured time before (30 minutes unless configured).
- If the arrival entity comes from the phone's location, which G9 allows with a light barrier only: the fix is at least as accurate as a configured bound, because Home Assistant counts a poor fix near the home as home.

Then the system sends one impulse (G1) and a notification, always. What follows is G2.

Which entity the arrival is, is the owner's choice among: the FRITZ!Box's tracker of the phone (section 7), which needs FRITZ!Box Tools to be set up and nothing on the phone, and is asked every 30 seconds; the phone app's connection to the home Wi-Fi, through the helper the guide defines; both work with the internet unplugged and reach as far as the Wi-Fi does.
Or the phone's zone from its location, which opens earlier, reaches the server only while the phone is connected to the VPN, and needs a light barrier (G9).
While the configuration names no light barrier, the validator and the running system accept only the first two kinds, as G9 says.
The demo's home names a light barrier, because its arrival entity is a plain switch.

### 13.5 Configuration and entities

The garage door is optional.
A home without one configures nothing, and then nothing of it exists: no entity, no card, no notification.
`./cave apply` validates the garage door's configuration as it validates `heating.yaml`: completely, with each error named by its field, and nothing is changed while it is invalid.
It then generates the door's card and reloads.

Work package 22 decided the following; it is a contract like sections 5.1 and 5.2. `custom_components/cave_garage/README.md` has the reference with an example.

**The file** is `cave/garage.yaml` in the state directory, applied as `cave/.applied/garage.yaml` (sections 4.2 and 4.5), version 1. Its keys:

| Key | Meaning |
|---|---|
| `version` | `1`. Required. |
| `relay` | The Shelly's relay, a `switch` (`switch.garage` for a Shelly named "Garage"). Required. |
| `contact` | The Shelly's input with the door's contact, a `binary_sensor`, on while the door is closed (`binary_sensor.garage_input_0`). Required. |
| `travel_time` | Seconds, default 60 (the opener's run-time limit), from 5 to 120: G1's block, G6's wait, and when the door must be closed after closing (G2). |
| `light_barrier` | `true` only for a light barrier the checklist verified; default `false` (G9). |
| `phones` | One entity or a list: a command is carried out only while one is at home. Required without a light barrier, where each must be a device tracker or a binary sensor (G9). |
| `arrival` | Optional, the arrival rule (13.4): `entity`, `conditions` (at least one), `accept_without_light_barrier` (must be `true` without a light barrier), `settle_time` (default 30 s, at most 2 minutes), `away_for` (default 10 minutes, at least 1 minute), `repeat_lock` (default 30 minutes, at least 2 minutes), and `max_accuracy` (metres, default 50, only with a light barrier). |
| `open_alert_after`, `unreachable_alert_after` | G8's times, default 10 minutes each. |
| `open_check` | Seconds within which the contact has to leave closed after an impulse to open (G2), default 10, at most `travel_time`, to which the default is held. |
| `relay_on_max` | Seconds after which a relay still on raises the problem (G7), default 5, from 3 to 60. |

Durations are seconds or `"HH:MM:SS"`.
Without a light barrier, the validator accepts as a phone at home or as the arrival only a device tracker or a binary sensor, and the running system then only a device tracker whose `source_type` is `router` and the helper for the phone app's Wi-Fi connection: a template binary sensor created as a helper in Home Assistant's UI, whose state template names exactly one entity, in quotes, and reads nothing else, that entity being the phone app's Wi-Fi sensor (unique ID ending in `wifi_connection` or `wifi_bssid` on Android, `connectivity_ssid` or `connectivity_bssid` on iOS).
Anything else counts as not at home and gets a repair notice.

**The entities** belong to one device, "Garage door":

| Entity | Purpose |
|---|---|
| `cover.cave_garage_door` | The door, device class `garage`: `closed`, `open` (anything not closed), `opening` or `closing` only within the travel time of the system's own impulse, unknown while the contact is not known. Open always offered, close only with a light barrier, stop never. Attributes `light_barrier`, `blocked_until`, `blocked_by`, `last_command`, `last_command_by`, `last_command_at`, `last_refusal`, `last_refusal_at`, and `phones` and `arrival_entity` (the `phones` of the file and its `arrival.entity`, or none), so that the notification package keeps reporting the phones the door relies on (section 6); those two are not recorded. A refused command fails with its reason. |
| `switch.cave_garage_arrival_opening` | Arrival opening, only with an `arrival` block; stored in `.storage/cave_garage.arrival_opening` at every change, written directly so that a failed write is seen (switching on then fails and stays off; switching off is off at once and removes the file if it cannot write it, which reads as off), removed when the configuration has no `arrival` block, and left out by `cave backup`. |
| `binary_sensor.cave_garage_problem` | The problem of G2 and G7; attributes `messages` and `since`. It outlasts a restart in `.storage/cave_garage.state`, with the check of an impulse that a reload or a restart interrupted, whose problem then says that what the door did is not known; a state file that cannot be read or written is a problem itself. The state is written one save at a time; the save of an impulse's check has one second's head start before the impulse goes out, and an impulse whose rules no longer hold when it would go out is not sent and counts as sent. |
| `button.cave_garage_clear_problem` | A person clears the problem. |

The sentence in `last_refusal` is in the setting's language (4.5) and is written again when it changes.

**The relay in Home Assistant's own dashboards** (work package 46): `cave_garage` hides the `relay` in Home Assistant's entity registry by the rules section 5.2 gives for the heating's thermostats, its records in `.storage/cave_garage.hidden`, so that the dashboards Home Assistant generates offer no switch that moves the door past every rule; with no door configured (no file, or an invalid one) and when the config entry is removed, it is shown again.
The contact is a reading and stays as it is.

**The services**: `cover.open_cover` and `cover.close_cover` on the door, `cave_garage.clear_problem`, and `cave_garage.reload`, which reads the applied copy again and refuses an invalid one; a copy that reads the same as what runs changes nothing, any other restarts the door's controller, which is a start (G6).
**The notifications** of G8 go through `script.cave_notify` with the title "Garage door" and the notification ids `cave_garage_problem`, `cave_garage_arrival`, `cave_garage_open` and `cave_garage_unreachable`; the notifications package leaves `binary_sensor.cave_garage_problem` to the integration.

**An entity ID that is taken** (an open point).
A heating room whose id is `garage` makes `binary_sensor.cave_garage_problem` too, as a room whose id is `costs` makes `binary_sensor.cave_costs_problem` (section 15.9).
Home Assistant then gives the entity that starts second the ID with `_2`, and the door's card, which names the ID, shows the other.
The notifications package tells problem sensors apart by their integration and reads both forms, so the room's "Heating problem" and the door's own notifications both come.
No impulse depends on it. Such a room id stays allowed, since a home may already have it; `cave_garage` raises a repair notice when one of its entities did not get its ID.

## 14. Cooling

Added on 1 December 2026 by the owner's decision.
Work packages 24 to 26 built it.
The owner has a Midea PortaSplit, a portable split air conditioner used mainly in summer, already on the home Wi-Fi through Midea's MSmartHome app.
The owner chose three behaviours: cool by room temperature (on above a threshold, off below it), on a schedule like the heating's (for example the bedroom cooled before bedtime and quiet at night), and off while nobody is home, with presence as the heating uses it.
Which room the unit stands in is not known yet: it is configuration.
Section 14.6 lists what the owner still decides; until then the defaults written here apply.

### 14.1 Hardware and path

The PortaSplit has an indoor unit on wheels and an outdoor unit that hangs on a bracket at a window or stands on a terrace; the refrigerant line passes through the window or door, which therefore stays ajar while the unit is installed.
Its manual lists the modes heat, cool, dry, fan and auto, cooling at room temperatures from 17 to 35 °C, a protection that keeps the compressor from restarting for up to three minutes after it stopped, a unit that stops unexpectedly and shows the code P1 or EH44 when its indoor unit "may need to be drained" of condensate that its pump has not carried to the outdoor unit (the manual does not speak of a full tank), and the MSmartHome app over 2.4 GHz Wi-Fi.
A model "PortaSplit Cool" has a manual of its own; whether a unit can heat shows in the modes it offers Home Assistant.

The unit is reached on the home network: Home Assistant keeps one TCP connection to it on port 6444. Units of this generation speak Midea's protocol version 3, which accepts a command only after a handshake with two values that belong to the unit, a token and a key.
There is no documented way to get them from the unit itself: they come from Midea's cloud, once, through the account the unit is registered to, and they do not expire.
After that, control and status stay on the home network.
This is why section 10.1 lists Midea's cloud.
The unit's own Wi-Fi module keeps talking to Midea's cloud by design; where its internet access is blocked, the module keeps restarting and probing until it reaches the cloud (Midea AC LAN's README, which gives no interval), and a PortaSplit so blocked has been reported to drop off the Wi-Fi and reconnect every hour (msmart-ng issue 277).
The plan leaves the unit's internet access as it is (14.6).

**Which integration.** Researched on 1 December 2026 at the sources in section 16; the pinned versions, the open reports and the facts the work packages 24 to 26 found otherwise brought up to date on 6 December 2026:

| Way | What it is | Verdict |
|---|---|---|
| **Home Assistant's own "Midea" integration** | Part of Home Assistant since 2026.8.0. At the pinned 2026.12.4 it requires `midea-local==15.5.0`, which the Home Assistant image installs at build time with every integration's requirements, and is rated platinum on Home Assistant's quality scale (its manifest). It sets up an air conditioner (device type 0xAC) found on the network or entered by hand; for a version 3 unit it fetches the token and key from a Midea cloud once, with a preset account or the owner's own, or takes them typed in. Its climate entity offers the modes the unit reports (off, auto, cool, dry, heat, fan only on a PortaSplit), fan modes from silent to full and auto, swing, and the presets comfort, eco, boost, sleep and away; it adds switches, among them the outdoor unit's silent mode, and the sensors the unit reports, among them its indoor temperature. The library pushes the unit's changes and asks for its state every 30 seconds. Reports for the PortaSplit on 6 December 2026: commands sent in quick succession are lost (core issue 195799, open: reported with 2026.11.3; a maintainer pointed to a fix in the 2026.12 beta, and on 3 December 2026 the reporter still saw the loss with 2026.12.0, while a pause between the calls, 10 seconds in the report, avoided it), target temperatures in whole degrees only (194444, open), and a wrong power reading (189923, closed: fixed in 2026.11.0 with midea-local 15.0.0, so fixed at the pinned 2026.11.3). | **Chosen.** No third-party code: it comes with the pinned Home Assistant, moves with it in one pull request, and needs nothing at runtime from the internet. |
| Midea AC LAN (`wuwentao/midea_ac_lan`) | Custom integration, HACS, MIT licence, newest release v2026.11.0 of 20 November 2026, which requires `midea-lan==2026.11.0` from PyPI and Home Assistant 2024.4.1 or newer, so it would fit the pinned version. Its `main` branch has required the library from Git (`midea-lan@git+https://github.com/wuwentao/midea-lan.git@main`) since 26 November 2026, after that release. Used for a PortaSplit in Rafael Pfister's guide (24 July 2026, which names v2026.9.2). | Not chosen: third-party code that needs the installation work described below, where Home Assistant's own integration needs none. |
| Midea Smart AC (`mill1000/midea-ac-py`) | Custom integration, HACS, MIT licence, newest release 2026.11.1 of 23 November 2026, requiring the library `msmart-ng==2026.11.1` from PyPI and Home Assistant 2026.11.0 or newer, so it would fit the pinned 2026.11.3. Air conditioners only; the outdoor unit's silent mode for the PortaSplit since 2026.4.0; polls every 15 seconds. Used for a PortaSplit in Florian Jensen's guide (10 August 2026). Its new "Follow Me" over the network does not change the PortaSplit's regulation (msmart-ng issue 303). | The fallback, if the real unit fails with Home Assistant's own integration. |
| ESPHome's `midea_portasplit` | A board that takes the place of the unit's Wi-Fi module on its serial connector (5 V logic), merged into ESPHome on 14 October 2026. No cloud at all, and 0.5 K steps. | Not chosen: it means opening the unit. It stays the way out if Midea stops issuing tokens. |

**How a third-party integration would enter.** This system has none, and section 1 keeps HACS out of scope.
If the fallback is ever needed, it is its own work package, and it has to solve what this section found: Home Assistant installs a custom integration's Python requirements when it loads it, from PyPI, inside the running container (the image sets `UV_SYSTEM_PYTHON`, so Home Assistant's installer writes into the image's own packages).
They are gone when the container is recreated, which `cave up`, `cave update` and every rollback do, so each of those would need the internet, against R1 and R8. The package would therefore have to: copy the integration's files at one release, with its tag and commit hash recorded and its licence kept, into the repository, mounted read-only as `cave_heating` is; pin its requirement in the `dev` group, checked by `make versions` against its manifest and against Home Assistant's own pins; install that requirement where a recreated container finds it without the internet (a derived image built and pinned in the pipeline, or wheels kept in the state directory); and run the device tests of work package 24 against it.

**Testing like the heating.** The simulated PortaSplit (work package 24) answers the real `midea-local` client and Home Assistant's real integration; nothing between them is replaced by a mock.
`midea-local` is pinned in the `dev` group at exactly the version Home Assistant requires, because the test library does not install integrations' requirements, and `make versions` checks it as it checks `paho-mqtt` and `pyfritzhome`.
The real unit is checked on the hardware acceptance checklist (work package 26).

### 14.2 What the system can know

Through the integration the system sees what the unit reports: on or off, the mode, the target, the fan mode, swing, presets, its own indoor temperature, the outdoor temperature, and sensors for power and energy, which are known to be wrong on the PortaSplit (core issue 189923; Midea AC LAN issue 865) and are not used to control the unit; section 15.5 says when the energy reading may be used for costs.
It sees a change made with the remote, on the unit's panel or in the app as a report, the same way: it cannot tell the three apart.
Some of the unit's own functions change its target by themselves: ECO, switched on while the unit cools, sets the target to 24 °C and the fan to auto, and the manual says in the same place both that the target then cannot be set below 24 °C and that setting it below 24 °C ends ECO (pages 26 and 30), sleep shifts it hour by hour, and a PortaSplit has been reported to turn a sent 23.5 °C into 24 °C (core issue 194444), although the integration offers half degrees at the pinned version (the library's step is 0.5 K, and Home Assistant passes it on).
It cannot see why the unit switched itself off: an indoor unit that needs draining (P1, EH44) and the compressor's protection are not reported as such (Midea AC LAN issue 974; core issue 192149), so a unit that stops by itself looks like a person switching it off.
It cannot see whether the outdoor unit is outside, whether the window is ajar, or whether the indoor unit's air reaches the room.

The unit's own temperature is measured at the indoor unit, in the room, near the floor.
While the unit cools it may read lower than the rest of the room.
The FRITZ! thermostat in the same room measures next to the radiator; in summer the radiator is cold, so its reading is a usable second view in steps of 0.5 K.
Home Assistant asks the FRITZ!Box every 30 seconds, but the thermostat reports to the box less often, so the reading can be some minutes old.
A room sensor (work package 19, or a Zigbee one) is better than either.

The connection: the library keeps the TCP connection open, sends a heartbeat every 10 seconds and a status query every 30, and receives the unit's pushed changes.
When the connection fails and cannot be made again, the entities become unavailable, and the library tries again after 5 seconds, doubling the wait up to 10 minutes; so a unit that was gone for a long time can appear up to 10 minutes after it is back.
A unit that disappears without closing the connection (Wi-Fi or power lost) is noticed only after twelve receive timeouts of 10 seconds, about two minutes: until then its entities stay available with their last values, and a command goes into the dead connection without an error.
If the unit cannot be reached when Home Assistant starts, the integration's setup is retried by Home Assistant and its entities are unavailable meanwhile.
If the unit's address has changed, the integration finds it again only when its setup runs again or through Home Assistant's DHCP discovery; while it runs, it keeps trying the old address.
A fixed address in the FRITZ!Box is therefore part of the setup.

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
| C7 | **Nobody home, no cooling.** The system cools only while `binary_sensor.cave_home_occupied` (section 5.2) is on: the heating's presence, after its away delay, with its rules for a presence entity that is unavailable (section 5.4); while the occupancy sensor itself is unavailable, someone counts as home. When it turns off, a running cooling ends under C5. A home whose heating names no presence counts as occupied, so this rule does nothing until the household's phones are listed there (14.6). While guest mode is on the sensor is `on` (section 5.19). |
| C8 | **The unit cannot be reached.** Nothing is sent and nothing is kept to be sent later: when the unit is back, the system waits `confirm_timeout` (2 minutes) without taking reports as hand changes, then brings it to what C1 to C7 want now, with C5. After `unreachable_grace` (15 minutes) the problem sensor turns on and C12 notifies. The same holds after a start of Home Assistant: nothing is sent before Home Assistant has started, nothing to a unit that already matches. |
| C9 | **A change at the unit is a person's.** A report of a different power state, mode or target that is not the confirmation of something the system sent (C10), and arrives outside the waiting time of C8, is an override: the system sends the unit nothing until the override ends. It ends at the earliest of `override_max` (6 hours), the next change of the room's schedule, the resume button or service, and the room switched off in the UI. Then the rules apply again, with C5. A person who switches the unit off therefore keeps it off until then; a person who switches it on from the app while away keeps it on, as the heating keeps a boost (section 5.3). Fan, swing and presets changed at the unit are left alone and start no override, and neither does a target change while a preset is on (C4). A person who cools by hand while C1 does not hold is told once (C12). A unit that stops by itself looks the same (14.2) and is treated the same, with a notification (C12). |
| C10 | **One command at a time.** Turning the unit on is one call that sets mode and target together; while a preset is on (C4) it is `climate.set_hvac_mode` with `cool` alone, which the library sends as one message with power on and the target it has. A command is confirmed by the first report after it that shows the power state and mode it sent. A target that the unit reports in that report or the next one and that lies within 1 K of the target sent is the unit's own rounding or clamping: it counts as confirmed, starts no override and no resend, and the room shows it next to the target sent. The same window also absorbs a change of up to 1 K made at the remote within those seconds; that is intended, because the next change at the remote is seen as usual. A command is followed by the next only when it is confirmed or `confirm_timeout` has passed, and not sooner than `command_spacing` (5 seconds) after it, because the integration loses commands that follow each other closely (core issue 195799; added by work package 25). An unconfirmed command is sent again at most `resend_attempts` (2) times; then the unit is `unresponsive`, the problem sensor turns on, and it is tried again every `retry_interval` (30 minutes), except for a stop by C1 or by the room switched off, which is sent again about every `confirm_timeout` until it is confirmed, outside the command budget; it is no longer `unresponsive` once it was unreachable and is back. At most `command_budget_per_hour` (20) commands go to the unit within an hour. A command that Home Assistant refuses is not repeated until the unit's state changes; other commands still go out, and a refused stop is tried again after `confirm_timeout`. A stop is never held back for long: a stop by C1 or by the room switched off goes out also while the unit is `unresponsive` and when the budget is used up, after the command in flight and `command_spacing` (the budget, 12 before, and the stop's precedence changed in the review of work package 25). |
| C11 | **Fails gently.** If Home Assistant or the server stops, the unit keeps what it was doing: cooling at the target last sent, under its own regulation, or off. A restart sends nothing to a unit that matches, takes nothing that the unit reports during C8's waiting time as a hand change, and restores each room's override, the times of the last start and stop (which C5 uses as it says there), and whether the start delay was running. As in the heating (section 5.5, start-up), an override's end more than `override_max` and a minute ahead, and the last start, the last stop, the start delay's start or one of the starts of the last hour that `max_starts_per_hour` counts more than a minute ahead, were stored by a clock that was ahead (or the override under an `override_max` since lowered): the override is cut to end `override_max` from now, and the others count as just now, as C5 counts a time it does not know, with a warning in the log. |
| C12 | **It says what it did not do.** No message names the heating's home mode or reason, because a locked phone shows it. Through `script.cave_notify` (section 6): a room that should cool but does not because of C1, once a day per room; the unit unreachable for longer than `unreachable_grace`, and back; the unit stopped by itself or by a person while the system was cooling (its indoor unit may need draining, P1 or EH44); `unresponsive`; a stale or unavailable room sensor; a room kept from cooling by a thermostat that is `blocked`, `unavailable` or `missing`, naming the thermostat and what to check (its batteries, the FRITZ!Box's summer mode); a person cooling by hand while C1 does not hold, once per override. Nothing is notified when cooling simply starts or ends. |
| C13 | **Care by use** (work package 93; optional, a room's `care`, 14.5). The system counts the hours the unit was on and reminds somebody to care for it after real use, such as cleaning a filter. L9 and L11 to L14 of section 17.3 hold here with the room's count of hours in place of the machine's runs, the phone's action `CAVE_COOLING_CARE` and the store `.storage/cave_cooling.care`; the message goes to the helper's phone. **L10, what an hour is:** the time between two looks at the unit, when it was on at the first, in any mode. The runtime looks at every report of the unit and, while it is on, at least every 15 minutes; a look reads the unit's state and reaches no rule, and no command is sent because of it. One interval counts at most 30 minutes and never less than nothing, so a clock put forward adds at most 30 minutes and one put back nothing. While the unit cannot be reached or Home Assistant is stopped nothing is counted, and the first look after a start counts nothing backwards. Whole hours are shown, rounded down; each entry keeps its own seconds, and "Done" sets them to zero. |

The refrigerant line keeps a window or door ajar (14.1).
That is not the system's business: cooling has no window pause, because the window it would watch is the one that has to stay open.
One consequence for the heating, which the guide states: if the unit stays installed into the heating season and that window has a contact, the room's window pause holds the radiators off.

The unit's own timer and the app's schedules stay unused, as the FRITZ!Box timetable is kept neutral (section 5.6): two schedulers fight each other. The guide says so.

### 14.4 How it sits beside the heating

Cooling is a custom integration of its own, `cave_cooling`, next to `cave_heating` under `custom_components/` (and next to the garage door's integration, once work package 22 has built it), so that the heating's controller and its tests stay as they are.
It reads these contracts of the heating (sections 4.5, 5.1 and 5.2): the cooled room's reason sensor, the `thermostats` attribute of the rooms' problem sensors, `select.cave_home_mode`, `binary_sensor.cave_home_occupied`, and the applied `heating.yaml` for the list of rooms and their thermostats; and it reads those thermostats' own climate entities (C1).
The heating reads nothing of the cooling.
A cooled room is a room of the cooling's configuration with an `id` of its own; it may name the heating room it belongs to.
The heating's summer hints (section 5.15, E6 and E17) read the units' state, `hvac_action`, `reason` and `current_temperature` and their devices' names: while a unit cools they stay silent, or say in the evening to switch it off and open the windows.

### 14.5 Configuration and entities

Cooling is optional.
A home without a cooled room configures nothing, and then nothing of it exists: no entity, no card, no notification.
`./cave apply` validates the cooling's configuration as it validates `heating.yaml`, completely, with each error named by its field, and nothing is changed while it is invalid; it then generates the cooling card and reloads.

Per cooled room: its `id` and name; the unit's climate entity, which must offer the mode `cool` (a PortaSplit has been reported to lose its modes after a change in how its capabilities were read, Midea AC LAN issue 1008, so the problem sensor also turns on when the entity stops offering it); optionally a temperature sensor, the heating room, the schedule and the quiet-hours schedule; the first-start cooling target; the timing values of 14.3, overridable in a `timing:` block.

Work package 25 decided the following; it is a contract like sections 5.1 and 5.2. `custom_components/cave_cooling/README.md` has the reference with an example of every key.

**The file** is `cave/cooling.yaml` in the state directory, applied as `cave/.applied/cooling.yaml` (sections 4.2 and 4.5), version 1, validated against the `heating.yaml` applied with it. Its keys:

| Key | Meaning |
|---|---|
| `version` | `1`. Required. |
| `rooms` | Required, a list; empty means no cooling, as no file does. Per room: `id` (lower-case ASCII letters, digits and single underscores; it fixes the entity IDs and may equal a heating room's id; unique), `name`, `unit` (a `climate` entity that is not `cave_heating`'s or `cave_cooling`'s own, not a thermostat of `heating.yaml` and not another room's unit), `target` (the first-start target, 16 to 30 °C in steps of 0.5, default 25), and optionally `silent_switch` (a `switch`), `temperature_sensor` (a `sensor`), `heating_room` (an `id` of `heating.yaml`), `schedule` and `quiet_schedule` (each a `schedule`, `input_boolean` or `binary_sensor`, not the same entity) and `timing`. |
| `care` | Optional, per room (C13): a list of 1 to 5 entries, each with `id` (lower-case letters, digits and single underscores, beginning with a letter and not ending with an underscore, at most 30 characters, unique in the room), `task` (printable, at most 60 characters, a full stop at its end dropped) and `every_hours` (a whole number from 10 to 10000). Without it nothing of C13 exists for the room. |
| `timing` | Optional, at the top for every room and per room, which overrides it key by key: the values of 14.3 (`start_above`, `start_delay`, `stop_below`, `setpoint_offset`, `unit_step`, `min_run`, `min_off`, `max_starts_per_hour`, `override_max`, `confirm_timeout`, `unreachable_grace`, `resend_attempts`, `retry_interval`, `command_budget_per_hour`), and two more: `command_spacing` (5 s, the least time between two commands, C10) and `sensor_stale` (3 hours, the age at which the room sensor counts as stale by the rule of section 5.4, C3). Durations in seconds or `"HH:MM:SS"`; each value has a range, and one outside it is refused with its room and key. |

**The entities** per cooled room `<room>` (its `id`), on one device named as the room, in the heating room's area where it names one:

| Entity | Shows |
|---|---|
| `climate.cave_cooling_<room>` | Modes `cool` (the rules apply) and `off` (the room switched off in the UI). Target: the cooling target T, kept across restarts, within the range the unit reports it accepts, its `min_temp` to `max_temp`, in steps of 0.5 whatever the unit's `target_temp_step`, because T is never sent: T less `setpoint_offset`, rounded down to `unit_step`, is (C4). The range's ends are taken to the half degrees within it. While the unit is unreachable the range it last reported counts (kept across restarts), and 16 to 30 °C until it has ever reported (work package 48). A target outside is refused (`temperature_out_of_range`, with the range); one within is rounded to half degrees, half up; a stored or first-start target outside a range the unit reported becomes the nearest accepted one, is stored, and is logged once; a stored target outside -50 to 100 °C, or not a number, is damage: the configured target is used, with one warning (issue #133); 16 to 30 °C never changes a target. Current temperature: the deciding one (C3). `hvac_action` `cooling`, `idle` or `off`. Attributes `reason`, `source` (the entity whose temperature decides), `cooling` (whether the unit cools), `unit_target` (the unit's target the system sends), `unit_reported_target` (what the unit reports), `override_until` and `protection_until`. |
| `sensor.cave_cooling_<room>_reason` | Why the room cools or does not, the first that applies: `override`, `room_off`, `unreachable`, `starting` (C8's waiting time), `cannot_cool` (no mode `cool`), `heating` (C1), `away`, `schedule`, `no_temperature`, `protection` (C5), `cooling`, `start_delay`, `idle`. |
| `binary_sensor.cave_cooling_<room>_problem` | On while something needs a person. Attributes `messages`; `unit`: `ok`, `pending`, `unresponsive`, `refused`, `held` (the command budget used up) or `unreachable`; `radiators`: each thermostat C1 looks at, with `off`, `heating` or the heating's own status. |
| `button.cave_cooling_<room>_resume` | Ends the override (C9) and tries a refused or unresponsive unit again. |
| `binary_sensor.cave_cooling_<room>_care_<id>` | Only with `care` (C13): on while the care is due. No device class; named by the task. Attributes `count` (whole hours), `every`, `unit` (`hours`), `since` (when the count began). |
| `button.cave_cooling_<room>_care_<id>_done` | "Done: `<task>`": the count begins at zero and the message is removed. |

**The unit in Home Assistant's own dashboards** (work package 46): `cave_cooling` hides each room's `unit` in Home Assistant's entity registry by the rules section 5.2 gives for the heating's thermostats, its records in `.storage/cave_cooling.hidden`, so that the Climate page and the area views show the cooled room once, as `climate.cave_cooling_<room>`, and not also the unit, a change at whose card would be a change at the remote (C9).
A unit no cooled room names any more, every unit when there is no cooling (no file, an invalid one, or no room), and every unit when the config entry is removed, is shown again.
The silent switch stays as it is.

**The services:** `cave_cooling.reload` reads the applied copies again (an invalid one is refused and the running rooms stay; one that reads the same changes nothing); `cave_cooling.resume` with target `climate.cave_cooling_<room>` does what the button does.
Switching a room off and setting its target are Home Assistant's own climate services.

**What it stores:** each room's mode and target, override, the times of the last start and stop, the start delay, the quiet hours' state and what was notified, in `.storage/cave_cooling.state`, which every backup contains (C11).
With `care`, the counts are in a store of its own, `.storage/cave_cooling.care`, version 1, per room and entry `since`, `told` and `seconds` (L14).

**The notifications** (C12) go through `script.cave_notify` with the title "Cooling" and the notification id `cave_cooling_<room>_<what>`, `<what>` one of `heating`, `thermostats`, `hand_cooling`, `sensor`, `unreachable`, `unresponsive` and `stopped`, or as a persistent notification while the script does not exist.
A thermostat that keeps the room from cooling is named in its own notification, `thermostats`, which also says that the room does not cool; on such a day the general one, `heating`, is not sent as well.
`cave_notifications.yaml` does not treat the cooling's problem sensors as the heating's.

A due care (C13) is told as `cave_cooling_<room>_care_<id>`, with the button "Done" as the action `CAVE_COOLING_CARE:<room>|<id>|<since>`, `<since>` in whole seconds: "`<name>`: the air conditioner was on for `<count>` hours since this count began.
`<task>`."
It is not shown on the TV.

The cooling card on the dashboard, generated by `apply` per cooled room, is described in `docs/dashboard-and-notifications.md`.

### 14.6 What the owner still decides

The defaults above apply until the owner answers otherwise.
Settled without a question: the numbers of 14.3 (a cooling target of 25 °C at first start, on at 0.5 K above it after 5 minutes, off at 0.5 K below it, a change at the remote holding at most 6 hours as a turned radiator dial does), all of which can be changed later; the system never heats with the unit (R11, C2); and whether the unit is a PortaSplit or a PortaSplit Cool, which the system reads from the modes the unit offers.

1. **The cloud, once.** Adding the unit to Home Assistant logs into Midea's cloud one time to fetch its token and key.
   At the pinned version, "search automatically" asks you to choose between the integration's preset account (the default) and your own MSmartHome account; with your own, it falls back to the preset account when no key comes back, and with the preset, a failure shows an error and you can choose again.
   "Configure manually" with an empty token tries only the preset account.
   The preset account is one of the NetHome Plus cloud (`midea-local` 15.2.1, its default cloud), and Midea AC LAN's README, read on 6 December 2026, says that NetHome Plus issues no tokens for now, that only a personal account to which the unit is bound still gets one, and that an MSmartHome (SmartHome) account migrated from another app gets none: such an account has to be registered anew in the MSmartHome app and the unit added to it.
   So in practice only your own account can fetch the key.
   Is a one-time login with your account acceptable?
   Default: yes, through "search automatically" with your own account, by you in Home Assistant's own pages.
   If not, the only way is an ESPHome board in place of the unit's Wi-Fi module.
2. **The unit's internet access.** Leave it as it is (the app keeps working away from home; the unit stays on the Wi-Fi), or block it in the FRITZ!Box (nothing leaves the home; the unit is reported to drop off the Wi-Fi about hourly, msmart-ng issue 277, which the system rides out but the app does not)?
   Default: leave it.
3. **Which room.** In which room does the unit stand? The configuration names it; there is no default.
4. **Which temperature decides.** The unit's own reading, or the FRITZ! thermostat's in the same room (next to the radiator, cold in summer)?
   A room sensor of work package 19 would be better than both.
   Default: the unit's own until a room sensor exists.
5. **Quiet at night.** Does "quiet" mean cooling with the silent fan and the outdoor unit's silent mode, or no cooling at all?
   Default: silent cooling, by a second schedule; no cooling at night is the main schedule switched off.
6. **Cooling while the heating is on.** Cooling only while the heating has confirmed every radiator of the room off (C1), or also on a warm day in spring while the heating is still in `auto`?
   Default: only when confirmed off; in spring you switch the heating's home mode to `off` first, or its automatic summer mode does after a warm spell (section 5.7).
7. **Presence.** Cooling uses the heating's presence.
   Listing your phones under the heating's `presence` also turns on the heating's away setback in winter.
   Is that what you want, or should cooling have a list of its own?
   Default: shared, as you chose.
8. **Pre-cooling before you come home** is not planned: the app can switch the unit on from away. Wanted? Default: no.

## 15. Costs

Added on 2 December 2026 by the owner's decision.
Work packages 27 to 29 built it; work package 30, the allocators by radio, built the option the owner chose on 5 December 2026 (15.11, question 4).
**Planned (work package 31).** The monthly information by e-mail, read from the mailbox, is defined for a choice the owner has not made (15.11).
The owner wants three things: an overview of what heating and cooling really cost, per day, month and season, on the dashboard and priced with the owner's own prices; a calculator that answers "what if" (one degree less comfort, a longer setback, cooling to 26 instead of 24 °C); and a breakdown per room.

The flat is rented.
Its radiators are fed by the building's central heating, which the owner pays through the landlord's yearly heating bill (Heizkostenabrechnung).
Every radiator carries an electronic heat cost allocator (elektronischer Heizkostenverteiler) with a display: a QUNDIS Q caloric 5.5 in its C-mode radio variant, installed and read by a metering service company (identified from the owner's photo on 2 December 2026; 15.2).
Its serial number and readings are household data and never go into this repository.
The three FRITZ!Smart Thermo 302 report their target and their own reading, nothing about the valve or the heat; there is no room sensor and no outdoor sensor.
Cooling is the PortaSplit of section 14, whose electricity is taken from the unit's own reading.

**There is no heating bill yet** (2 December 2026): the owner has not received one in this flat.
So the price per unit, the base share and, if the displays are in the unit scale, the rating factors are not known.
The plan therefore delivers its first value in **units**, which are real measurements from the first reading on: per radiator and room and month, each room's share of the flat's units, a month against the month before, and a week with a longer setback against an ordinary week.
Euros come in three steps, each labelled (K2): a rough scale from the monthly heating advance payment (Vorauszahlung) of the rental contract or the last service-charge statement; a provisional price once the landlord or the metering company has given the price per unit of the last billing period, which is the same for the whole building, and the rating factors; and the bill itself.
The owner is advised to note the displays' current values on the 1st of each month from now on, on paper if nothing is built yet: every reading before the first bill is one the bill can later be compared with.
Section 15.11 lists what the owner still decides; until then the defaults written here apply.

### 15.1 What the heating bill is made of

The Heizkostenverordnung (HeizkostenV) governs how a landlord divides the costs of a central heating among the flats. Read on 2 December 2026 at the sources in section 16:

- The costs are divided by recorded consumption (§ 6 Abs. 1).
  At least 50 and at most 70 % are divided by the recorded consumption; the rest, the base share (Grundkosten), by floor area or volume (§ 7 Abs. 1).
  The consumption share is 70 % for a building that does not meet the Wärmeschutzverordnung of 1994, is heated by oil or gas and has its exposed pipes mostly insulated.
- Devices installed after 1 December 2021 must be readable remotely; devices installed before that are to be retrofitted or replaced by 31 December 2026, unless that is technically impossible, unreasonably expensive or an unfair hardship (§ 5 Abs. 2 and 3).
- Where remotely readable devices are installed, the tenant is informed every month since 1 January 2022 (unterjährige Verbrauchsinformation, § 6a): the consumption of the last month in kilowatt-hours; a comparison with the month before and with the same month of the year before, as far as these were collected ("soweit erhoben"); and a comparison with an average user of the same category. ista delivers it through its EcoTrend app or e-mail, from the fifth day of the month, for the flat, in "HKV units" for heating and in kWh; Techem through its tenant portal, linked by a monthly e-mail, in kWh; Brunata-Metrona through its BRUdirekt portal and app; Minol through "Minol direct" and its app; KALO through its residents' portal and app.
  None of these sources says that it gives values per radiator.
  The owner's allocators are labelled "AMR" (automatic meter reading, 15.2), which suggests that they are read remotely, and so that the monthly information is owed; who delivers it, and how, the owner learns from the landlord (15.11, question 2).
- Where the costs are not divided by consumption, a tenant may cut their share by 15 %; where the remotely readable devices or the monthly information are missing, by 3 % (§ 12 Abs. 1).
  This plan states the text and gives no advice on it.

So the money arrives in arrears.
A bill covers a billing period, usually a year ending at a reference date (Stichtag).
Its heating part states the flat's consumption costs, as its rated units times the building's price per unit of the consumption share, and the flat's base share.
It lists every allocator with its reading, its rating factor and its rated units; an allocator exchanged during the period appears with both devices.
The price per unit is known only when the bill comes, months after the period.
Hot water, where the building heats it centrally, is billed on the same bill by its own meter; this section leaves it out, and every comparison with the bill is with its heating part only.

### 15.2 The allocators

An electronic allocator measures the temperature of the radiator's surface (and, with two sensors, of the room) and counts units from it over time.
It does not measure heat.
It counts nothing below its start temperature, and many suppress counting in summer.
Its units become comparable between radiators only through the rating factor of the radiator it sits on (EN 834: KQ for the radiator's output, KC for how well the sensor follows the radiator).
A display in the **unit scale** (Einheitsskala) shows raw units, to be multiplied by the factor; one in the **product scale** (Produktskala) shows rated units already.
The bill's table of allocators gives the factor; before the first bill, the metering company or the landlord can.

What follows for comparing units before the factors are known: a radiator compared with itself (this month against the last, a setback week against an ordinary one) is a real measurement in any scale.
Radiators compared with each other, and a room's share of the flat, are real only in the product scale or with the factors; in the unit scale without factors the view says that the shares are of raw units and may differ from what will be billed.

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

What follows for reading a display: the value to take is the **current value**, the consumption of the running period.
At the reference date the current value starts again from zero and the old one becomes the reference-date value, which is what the bill uses; a reading just after the reference date therefore needs both.
Not every device does that: on 1 January 2027 the owner's Q caloric 5.5 still counted on from the reference-date value instead of from zero.
For such displays the file says `display_restarts: false` (15.9): the new period is then the current value minus the reference-date value, a lower value is refused after the reference date as well (only an exchange explains one), a reference-date value above the current value is refused, and the bound on units a day (K3) holds across the reference date too.
Whether a display is in the unit or the product scale shows on the display (some mark it) and on the bill.
How the check values are computed is not published in what was read, so the system cannot verify them; it stores one if the owner enters it, for comparison with the provider's reading.
An allocator is replaced when its battery ends (QUNDIS gives 10 years), when it fails, or with its radiator; a new radiator can also bring a new rating factor.
Either is an **exchange** (K3).

**The owner's allocators.** The label reads "Q caloric 5.5", "P2-AMR+WB" and an article number of the form HCA5xxx8, which QUNDIS's data sheet of 7 May 2026 lists as the C-mode variant with Q AMR and Q walk-by.
In C mode it sends an OMS telegram every 450 seconds, day and night, with the current value and its date, last month's value with its date, the reference-date value with its date and the device status; from 8 to 18 h it also sends a walk-by telegram every 112 seconds that adds the values of the previous 12 months.
It counts with one or two sensors, in the product or the unit scale, with its rating level and factors (K, KC, KQ) and the reference date programmed by the metering company; the variable code at the end of the display loop shows "FC" for C mode, the algorithm and "1s" or "2s" for the sensors.
The data sheet offers AES-128 encryption as a variant; whether the owner's devices encrypt is found out only by receiving them.
Its current value shows for two seconds in a loop of about fourteen, so reading it takes a moment of attention: the value without a mark, not the one after "MD" or "M", not the checksum ("c") and not "K".

### 15.3 Ways to get the readings

Ranked by convenience, as put to the owner on 2 December 2026:

| Way | What it gives | Local? | Verdict |
|---|---|---|---|
| **(1) The monthly information** (§ 6a) | The provider's monthly figure (15.1), for the flat, not per radiator, a few days after each month. Asked for at the landlord. Typed in, or picked up from the mailbox if it arrives by e-mail with the figure in the text. | Typed in yes; the mailbox is on the internet | Typed in: part of work package 27, as a check of the radiators' sum (K6). From the mailbox: **Planned (work package 31).** **The owner decides** (question 5); defined but not scheduled. |
| **(2) By hand, from a phone notification** | On the 1st of each month the phone gets one notification per allocator with a text field; the owner stands at the radiator, reads the current value and types it into the notification. The dashboard has the same form for any other moment (a setback week's edges, a reading missed). Every model, per radiator, exact at the moment of reading. | Yes; a notification to a phone outside the home travels through Apple's or Google's push service (section 7), and the answer goes from the app to Home Assistant directly, at home or through the VPN | **The default.** Work package 27. |
| **(3) By radio** | A receiver on the server picks up the allocators' wireless M-Bus telegrams (868 MHz) and decodes them with wmbusmeters: for the owner's Q caloric 5.5 every 7.5 minutes the current value, last month's value and the reference-date value, per radiator. | Yes | **Chosen by the owner** on 5 December 2026 (question 4), beside (2), which stays the default. Work package 30. |
| **(4) A camera** | A camera such as an ESP32-CAM with "AI-on-the-edge-device" (jomjol), which reads meters from photographs and reports over MQTT. | Yes | **Considered and not planned**, for the reasons below. |

**The phone notification.** The Home Assistant apps for Android and iOS support actionable notifications whose action asks for text (`behavior: textInput`, or the action `REPLY`); Home Assistant receives the event `mobile_app_notification_action` with the typed text in `reply_text`.
Android shows at most three actions per notification, iOS about ten.
So each allocator gets a notification of its own, named after its radiator, with one action that asks for the value and one that postpones it; a typed value goes through the same checks as one entered on the dashboard (K3), and a value that is refused comes back as a new notification that says why.
What is no number is repeated there as it was typed, cleaned (`cleaned`, section 6) and at most 40 characters long, the last one "…" when something is missing.
Each notification carries the allocator and the month it asks for, so an old notification answered late records its value for the moment it was typed, never for a month it no longer belongs to.
An answer counts for a request that was sent: the phone was asked for this allocator's reading of that month, by its own notification or by the one for all (15.9), or the reading named waits for its reference-date value.
It counts whether or not a reading is in already: a second one is a further reading, checked like any other.
For anything else nothing is recorded, and the phone is told so with the link to the costs view.
It goes to the phone named in `input_text.cave_notify_service` (section 6), when that names a companion app's notify action (`notify.mobile_app_...`), the only kind that carries actions.
When the helper is empty or names another notify action, the reminder is one persistent notification in Home Assistant that lists the allocators due and links to the form on the dashboard, and the guide says so; it is dismissed when their readings are in.
With a time for the daily summary (section 6), the month's notifications are one message that can wait, without the text field (15.9, work package 100).

**Planned (work package 31).** **The monthly information from the mailbox.**
Home Assistant's IMAP integration (in core at the pinned version) watches one folder of a mailbox with an IMAP search (by default `UnSeen UnDeleted` in `INBOX`, which catches all new mail) and, at each check, fires an event `imap_content` for the newest message that matches, with its sender, subject and the list of its parts.
The message's text (up to 2,048 characters unless configured, at most 30,000) and headers are in the event only if they are chosen in the entry's settings, which by default chooses neither; a custom event template sees the text without putting it into the event.
Its action `imap.fetch_part` returns an attachment, undecoded.
Events are recorded in the database, and so in every backup, unless they are excluded.
So this path restricts the search to the provider's sender, or to a folder into which only the provider's messages are filed, leaves text and headers out of the event, extracts the figure with the custom template, and excludes the event from the recorder: a message of anyone else then never reaches Home Assistant, and the provider's leave only the figure.
It connects to the owner's mail provider, so it is an internet path, which R1 does not allow today; choosing it adds it to R1 as a read-only path that controls nothing.
It is useful only if the message carries the figure in its text: Home Assistant cannot read a PDF attachment, and a link to a portal leads to a login.
Which of the three the provider sends is not known until the first message arrives; work package 31 waits for it.

**ista EcoTrend.** Home Assistant's ista EcoTrend integration, part of Home Assistant since 2024.7, fetches ista's monthly information with the tenant's login, once a day, as a cloud service (at the pinned 2026.10.4 it requires `pyecotrend-ista==3.4.0`).
It serves only ista's own devices; the owner's are QUNDIS, which ista does not install, so it is not planned.

**A camera** is not planned.
The display shows the current value for two seconds in a loop of about fourteen, among a test pattern, the reference date and its value, a checksum and two codes, so a camera has to catch the right two seconds and tell the screens apart.
It needs power at every radiator, next to hot pipes.
And it would sit at a billing device: heat or light near the allocator can disturb its measurement (with two sensors it measures the room air too), and a device fixed to it may look like tampering with a meter that the landlord's bill rests on.
A camera must never touch or sit at an allocator; this plan does not build one.

**By radio.** wmbusmeters has decoders for Techem (`fhkvdataiii` for the older proprietary telegram, `fhkvdataiv` for the OMS one), Qundis (`qcaloric`), Zenner (`caltose`), Engelmann (`hcae2`), Sontex (`sontex868`) and Metrona (`metronahca`) among others; none was found for ista, KALO, Minol or Brunata.
Most current devices can encrypt with AES-128 and a key per device that only the metering company has.
Techem refers tenants who ask for the keys to the property management; a tenant who asked Techem in January 2026 was refused ("Die Schlüssel sind Teil der Sicherheitsarchitektur des Messsystems").
Two civil courts held that radio allocators whose codes are withheld are defective, in disputes between landlords and the companies that rent the devices to them (LG Mönchengladbach, 4 S 147/19, 2 March 2020; AG Frankfurt am Main, 30 C 796/22, 20 April 2023); neither concerns a tenant.
Hardware would be an RTL-SDR stick or a wireless M-Bus USB receiver; Home Assistant has no integration for wireless M-Bus, and the wmbusmeters add-on needs Home Assistant's Supervisor, which this installation type does not have (section 2), so wmbusmeters would be a container of its own in the Compose file, publishing to Mosquitto.

**For the owner's Q caloric 5.5** the path is concrete.
Its telegrams identify as manufacturer QDS, version 0x3a, type 0x08 (heat cost allocator). wmbusmeters issue 2017 (June 2026) reported exactly this device, "Q caloric 5.5 P2-AMR-WB (HCA5xxx8)", received with an RTL-SDR stick and not recognised by the `qcaloric` driver; adding the line `mvt = QDS,3a,08` to the driver made it work on 16 meters.
The issue was closed as stale in September 2026 without a merge, but the same line was added to the driver on 28 October 2026 together with a test telegram of a version 0x3a device that decodes without a key, and it is in the tag 3.1.1 of 31 October 2026, whose Docker image `wmbusmeters/wmbusmeters:release-3.1.1` exists for x86-64 and ARM64; the tag 3.1.0 and the newest GitHub release page, 3.0.0, do not have it.
Issue 766 (December 2022) found that Q caloric 5.5 units sent some telegrams encrypted and others not, and left the long telegrams partly undecoded.
The project `marty90/mbus-qcaloric-ha` (MIT) shows the chain rtl_433 to wmbusmeters to Home Assistant over MQTT for this driver.
So: the receiver goes on the server, not on a development machine; wmbusmeters at 3.1.1 or newer decodes the device; whether a key is needed shows in the first telegrams received, and a key could only come from the metering company. wmbusmeters reads telegrams from a file or from standard input as well as from a receiver (its README: `stdin:hex`, `stdin:rtlwmbus` and files named `simulation_...`), so recorded and generated telegrams can be replayed into it for tests.

**The legal question** is stated here, not answered. § 5 Abs. 1 TDDDG (formerly § 89 TKG) reads: "Mit einer Funkanlage (§ 3 Absatz 1 Nr 1 des Funkanlagengesetzes) dürfen nur solche Nachrichten abgehört oder in vergleichbarer Weise zur Kenntnis genommen werden, die für den Betreiber der Funkanlage, für Funkamateure im Sinne des § 2 Nummer 1 des Amateurfunkgesetzes, für die Allgemeinheit oder für einen unbestimmten Personenkreis bestimmt sind."
Abs. 2 forbids telling others the content of other messages, and the fact of receiving them, even when they were received by accident. § 27 Abs. 1 TDDDG makes both an offence, punishable by up to two years' imprisonment or a fine.
The telegrams of the flat's own allocators are addressed to the metering company.
No court decision, commentary or article was found that applies the provision to receiving one's own allocators or meters; c't covered reading them with wmbusmeters in issue 25/2021, behind a paywall that was not read.
Whether path (3) is allowed is therefore a question for the owner, who may want legal advice before choosing it.
The owner chose it on 5 December 2026 knowing that the question is open (15.11, question 4); the system does not answer it, and the guide `docs/costs.md` states it as here.

**As built** (work package 30): the service `wmbusmeters` of section 4.1, under the Compose profile `radio`, with the image pinned at `release-3.1.1` by digest; the receivers it accepts are those of wmbusmeters' README at that tag that hear C mode at 868 MHz (an IMST iM871A or iU891A, an Amber AMB8465 or Metis-II, a CUL with its limit to short telegrams, or an RTL-SDR stick through `rtl_wmbus`).
`./cave apply` writes its configuration from the applied cost configuration (15.9): one meter file per allocator in service, with its serial number, manufacturer `QDS` and type 0x08, so that wmbusmeters decodes nothing else; at the log level `normal` it then says nothing about another device's telegram, as the tests show with the image, and the service refuses to start without a meter file, because wmbusmeters without one prints the number of every device it hears ("No meters configured.
Printing id:s of all telegrams heard!", `src/main.cc` at tag 3.1.1).
Its warnings about a telegram of a configured allocator that cannot be decrypted become retained problem messages.
The keys stay in the state directory, readable by the service user only.
The simulator (section 8) generates the allocators' telegrams in the format of the driver's own test telegram, with invented numbers, plain and encrypted (OMS security mode 5), and the demo, the device tests and the end-to-end job run the real image on them; a foreign device's telegrams are shown to leave no trace in the log, on the broker or in the costs.

### 15.4 What the system can know about heating

**Exactly:** each allocator's current value at the moment it was read (and, by radio, every 7.5 minutes); the units of any interval between two readings of the same device; the rated units and euros of every billing period whose bill has been entered; the reference date.
**With a price but no bill:** the euros of a running period, provisionally.
**Roughly:** euros scaled from the advance payment.
**Not at all:** the heat a radiator gave between two readings; how the building, the neighbours' flats, the pipes, the sun or an open window shared in it; how the allocator's start temperature and summer suppression treat a lukewarm radiator; what the price per unit of the running period will be.

What the system knows that relates to heat, all through the heating's contracts (sections 5.2 and 5.3): per room and minute, whether its radiators are wanted on and at which target (the reason sensor and the room thermostat), the thermostats' own readings, the schedule, presence and the home mode.
A room's FRITZ! reading sits next to the radiator and reads high while it heats (section 3.1).

**Outdoor temperature.** Heat loss grows with the difference between inside and outside, so a defensible estimate needs the outside.
The home has no outdoor sensor; the FRITZ!Box has none; the PortaSplit's outdoor unit reports one, but only while it is installed and powered, which is summer.
Home Assistant's weather integrations (Met.no, Open-Meteo) fetch from the internet, and its only DWD integration gives weather warnings, not temperatures.
The DWD publishes, free, hourly and monthly station temperatures and monthly heating degree days (VDI 3807) as open data.
The default keeps R1 as it is: the cost configuration holds a table of monthly mean outdoor temperatures, prefilled by work package 27 from DWD's long-term monthly means with the source named; the owner may replace a month's mean with the real value of a given year and month from the nearest station (DWD's monthly station values), or enter that month's degree-days of the station directly (DWD's monthly degree-days after VDI 3807, as open data), and may name an outdoor temperature entity instead if one is added (question 6).
The table also gives the year's shape for the rough scale (K5).
Question 6 was answered on 3 December 2026: Met.no, its location rounded, through `sensor.cave_outdoor_temperature` of section 5.7 (work package 32), named as `outdoor_temperatures.entity`, the key that work package 28 added to section 15.9; the table stays for the rough scale and for every hour the entity has no number.

### 15.5 What the system can know about cooling

Home Assistant's Midea integration creates, for every value the unit reports, a diagnostic sensor: `total_energy_consumption` and `current_energy_consumption` in kWh with the state class "total increasing", and `realtime_power` in W (the entity IDs `sensor.<unit>_total_energy_consumption` and `sensor.<unit>_real_time_power`, `sim/README.md`).
They come from one reply of the unit to a power query that the library sends with every status query, every 30 seconds.
The library decodes that reply in one of several formats (`midea-local`'s `PowerFormats`: format 1 BCD, format 12 binary, and 101, which decodes the energy as BCD and the power as binary), and the unit does not say which.
At `midea-local` 12.2.0 the format was BCD for every unit.
Core issue 189923 reported the PortaSplit's real-time power at about a third of the true value; it was closed on 3 November 2026, confirmed fixed for the power in 2026.11.0, whose `midea-local` 15.0.0 picks the format per model.
At the pinned 2026.11.3, with `midea-local` 15.2.1 (read for work package 29, `devices/ac/__init__.py`, `_active_power_analysis_method`): the models `00000Q16`, `00000Q1B` and `00000Q1F` get format 12, every other model format 1, unless the unit's capabilities report energy statistics (the B5 capability `0x0216`), whose BCD flag then decides; format 101 is never chosen by itself.
A second owner reported a wrong power reading on 7 November 2026 with 15.0.0 on another unit.
The simulated unit answers in each of the three formats, and the device tests record what Home Assistant then shows (`sim/README.md`): a counter read in the wrong format still rises, but by about 0.6 or 1.6 to 2.6 times the true energy, and in steps.
Nothing that was read says which format the PortaSplit's energy counters use.
**Whether the owner's unit reports its energy right is not known.**

So cooling costs come from `total_energy_consumption`, labelled unverified until the hardware acceptance checklist has compared the counter with an independent measurement (a metering plug, or the flat's electricity meter over an hour with everything else off).
Work package 29 was built at 2026.11.3, after work package 15 had moved Home Assistant past 2026.11.0, so that the counter is checked against the version that runs; a Home Assistant upgrade that changes `midea-local`'s choice of format is a reason to compare again.
The power reading is not integrated into energy: it is a decoded value of the same reply and no better.
If the owner's unit turns out to report no plausible counter at either version, an energy-metering plug between the unit and the socket is the fallback, named in the configuration instead.

Home Assistant itself keeps hourly long-term statistics of a "total increasing" sensor, as a running sum.
Its rules, read in the recorder's sensor statistics at the pinned version: unavailable and unknown states are skipped, so the consumption during an outage is counted in the hour the counter is heard again.
A value that falls but stays at or above 90 % of the one before is a dip: it is warned about and lowers the sum, so that hour's change is negative, and the later rise back is counted again.
A value below 90 % of the one before counts as a reset: the new cycle starts at zero, so the whole new value is counted as consumption.
A wrong value that jumps up is counted as consumption.
Home Assistant's statistics tool can adjust the sum of an hour afterwards.
Long-term statistics are not removed by the recorder's purge (`purge_keep_days` is 90 days here, in `homeassistant/configuration.yaml`); the five-minute statistics and the states are.
When the database file is damaged, Home Assistant moves it aside and starts an empty one, and its statistics are then gone until a restore.

The electricity price is the owner's contract price per kWh, fixed by date ranges in the configuration, or an entity that holds it.
Home Assistant's Energy dashboard is not used: `homeassistant/configuration.yaml` leaves the `energy` integration out on purpose, it cannot show allocator units, and the costs view shows what it would.

### 15.6 Rules

| ID | Rule |
|---|---|
| K1 | **Costs change nothing.** The cost integration reads the heating's and the cooling's entities and writes nothing to them, to a thermostat or to the unit. The calculator computes and changes nothing. |
| K2 | **Every figure says what it is.** Units are *read* (from readings) or *estimated* (15.7). Euros are, from the strongest kind to the weakest: *billed*, from an entered bill; *read*, readings priced at the bill of their period; *provisional*, readings priced at a price per unit that is not their period's bill (an older bill, or a price from the landlord or the metering company); *estimated*, from the model of 15.7; *rough*, scaled from the advance payment; *unverified*, the cooling's energy before the checklist (15.5). The energy and euros of a measured device (K12) are *read* from the start: a plug's counter measures, so it has no checklist date. A figure that combines kinds shows each part, and its label is the weakest kind in it, by this order. An allocator whose scale or factor is not known has no billed, read, provisional or estimated euros: those figures show *not priced*, and its units stay raw. Only the rough scale spreads euros over raw units, and says so. |
| K3 | **A reading is kept as entered.** Each reading has its allocator, its time, its value, its source (phone, dashboard, radio, monthly information, or the service that corrected it, section 15.9) and optionally the check value. Within a billing period a value lower than the one before is refused, with the reason; it is accepted only when a reference date lies between the two, and then the reference-date value is asked for, because it closes the old period. On displays that keep counting (`display_restarts: false`, 15.2) it is refused there too, and the reference-date value before the first reading is asked for as well, because the count starts from it. A value that would mean more units per day since the reading before than a configured bound is held until the owner confirms it. A correction is a new entry that supersedes the old; nothing is changed or removed silently, and everything derived from a corrected reading is computed again, its statistics included. **An exchange** is recorded with its date, the old device's final value, the new device's serial number and start value (usually 0), and, if they change, the new scale and factor; it belongs to the radiator, which keeps its place in the room. |
| K4 | **Prices belong to periods.** Each bill gives its period's price per unit and the flat's base share. A period without a bill is priced provisionally at the price the owner entered last (an older bill's, or one from the landlord or the metering company); when its bill is entered, that period is priced again, and no other billed period changes. A scale or rating factor is valid from the device's start, or from the exchange that brought it, not from the day it became known; entering one later prices again every figure of that device that is not billed. The electricity price applies by date. A price is never applied to a time outside its range. |
| K5 | **Units to euros.** Each allocator's scale and factor are valid by date ranges. An interval's units are summed per device: across an exchange, the old device's final value minus its previous reading, plus the new device's reading minus its start value. Rated units are the displayed units times the factor valid on that day (unit scale), or the displayed units (product scale); an interval that spans a change of factor is split at the exchange that brought it. Consumption costs are rated units times the price per unit. The base share is spread evenly over the days of its period; per room by floor area if the owner gives each room's area, otherwise for the flat only. **Cents:** every figure is computed exactly and rounded once; where parts are shown with a total (rooms of the flat, days of a month, the bill's heating total), the total is rounded and distributed to the parts by the largest-remainder method, so the parts always add up to the total shown. **The rough scale:** without a price, the owner may enter the monthly heating advance payment. The rough price per unit is the yearly advance times a consumption share, divided by the flat's units of the last twelve months, or, before twelve months of readings, by the units so far divided by the share of the year's degree-days they cover; the rest of the advance is the rough base share. The consumption share is 70 % unless entered: that is the building's split under § 7 (50 to 70 %), and it is the consumption part of this flat's own bill only for a flat that heats like the building's average; a flat that heats less has a smaller one, a flat that heats more a larger one. A price per unit from the landlord or the metering company replaces the rough scale. The degree-days are those with a room temperature of 20 °C and a heating limit of 15 °C, as the DWD computes its degree-days after VDI 3807 (and its Gradtagzahlen after VDI 2067), but from the monthly means of the table of 15.4 instead of daily ones: a month's days times 20 °C minus its mean, when the mean is below 15 °C, and none otherwise. This errs in the months around 15 °C, in either direction: a month whose mean is 15 °C or more gets none although some of its days are heating days, and one whose mean is just below counts its warmer days as well. A month for which the owner entered DWD's degree-days of a station uses them as they are, computed by the DWD from daily means, and has no such error; a part month counts the share of its month's degree-days that its days are of the month's days. **The rough euros of a year add up to the advance payments by construction** (before a year of readings, to their extrapolation): they show how the advance falls on months, rooms and setbacks, and cannot show whether a refund or a back payment is coming. The view says so next to the label. If the advance also covers hot water, the figure is rougher still, and the view says so. |
| K6 | **The bill is the truth.** When a bill is entered, the system compares it with the readings, and shows each difference: per allocator, its rated units at the reference date against the bill's, a difference counting only when it exceeds half a unit of the last digit the bill prints; for the flat, the rooms' heating costs against the heating part of the bill (hot water excluded), to the cent. The monthly information is compared in units with the radiators' sum of rated units where the provider gives units; where it gives only kWh, the kWh are shown beside the units without a claim that they agree, and the month-to-month change of each is compared as a ratio. |
| K7 | **The estimate distributes, it does not add.** Between two readings of an allocator, the units read are spread over the days in proportion to its room's heating weight (15.7); the days' sum equals what was read, exactly, after the rounding of K5. An interval whose weight is zero (the radiators were off by `summer`, `room_off` or `window` throughout, and the allocator still counted, from the pipes or from a radiator the system does not drive) has its units spread evenly over its days, labelled so, and is left out of the fit. After the last reading, the days up to now are estimated with the allocator's factor of 15.7 and labelled estimated, and replaced by distribution when the next reading arrives. An interval across an exchange is distributed as one, its units summed by K5. A radiator without readings shows no estimate. |
| K8 | **Cooling from the counter.** The cooling's energy is the hourly change of the unit's counter in Home Assistant's long-term statistics, priced at the electricity price of that hour. A change is implausible when it exceeds the unit's rated input times the hours since the last valid value, times a margin, so that the consumption of an outage, counted in the hour the counter returns, is kept; an implausible hour is held, not priced, the costs' problem sensor turns on, and the guide shows how to correct it in the statistics. A negative hourly change (a dip, 15.5) is not priced and is carried forward against the next rises, so that a dip and its recovery cost nothing; a reset that the recorder turns into a spike is held by the same bound. |
| K9 | **The calculator is honest about itself.** It answers from the model of 15.7 over a past period the owner chooses (default: the last complete heating season with readings, else everything since readings began), as a difference to what was read, in units and, where a price exists, in euros of that price's kind, and in percent, with a range. It answers only when the period holds at least three reading intervals with positive degree-hours that together cover at least 90 days (for cooling: at least 30 days of verified counter), and otherwise says what is missing. The range covers only the spread of the fit, not what the model leaves out; the answer names what it leaves out (15.7). |
| K10 | **Nothing is lost with the database.** Readings, exchanges, bills and corrections, and the cooling's priced energy per day, are kept in the integration's own storage, which every backup contains; the statistics derived from them are rebuilt from it when they are missing. Long-term statistics are kept past the recorder's purge. A restore of an older backup loses what was entered after it; the next reminder names the allocators whose last reading is older than a month. |
| K11 | **Reminders, not nagging.** On a configured day of each month (the 1st unless configured) the phone notifications of 15.3, or without a companion app the persistent notification of 15.3, ask for the readings, and are dismissed as they are answered. In a home with a time for the daily summary and a phone app's action, the month's requests are one message that can wait instead (15.3). No month asks twice, also across a restart and when the summary's time is set or emptied within it (only "Later" and a refused value ask again, as they did), and the one request is removed only once every reading of its month is in, or a new month asks. Nothing else is notified except the problem sensor (K8, an implausible reading held, a bill that differs from the readings beyond K6's tolerance, a reading that could not be recorded). |
| K12 | **One way to count.** A measured device's energy is counted and priced by the code of K8, not a copy of it: the same bound (its `max_power` in W, with the default margin of 1.5), held hours, dips, resets and gaps, and a price entity's last value holding until the next. The cooling's figures are unchanged by it. |
| K13 | **No price, no euros.** An hour before the first price, or outside every range, gives kWh only. A missing price never counts as zero. A device with an unpriced hour takes the euros from itself and the sum, not from the other devices. |
| K14 | **A run is priced at its end,** at the price of that moment (the moment it is told). With a price that changes within the run it is an approximation; the hourly figures are the exact ones. A run once priced does not change when a price is corrected later. A price entity that is unavailable at that moment, a price beyond 100 EUR/kWh either way, or a run whose energy is unknown, gives no euros: the reason is in the attribute, and the message is the one without a price. |
| K15 | **The laundry does not depend on the costs.** Without `price_entity`, or while it is unavailable, detection, messages and buttons are exactly as without it. |
| K16 | **It says what it does not know.** The sum of the devices is named "measured devices", never the flat's electricity. A period in which no hour of a device was counted has no figure and no euros for it, not zero. |
| K17 | **The owner names the change, the system checks it.** A change is an entry `changes` in `costs.yaml` (15.9). The system does not guess changes: it knows the targets, but not a thermostat turned by hand on a radiator it does not drive, a new curtain or a moved sofa. What it does know, it holds against the entry (K23). Changes of one room less than 28 days apart are one change: before the first, after the last, and the paragraph names both. A change without `rooms` is one of every room. |
| K18 | **Before and after are whole intervals between readings.** *Before* ends at the last reading on or before the day of the change. *After* begins with the first reading 3 to 7 days after it, so that the walls have settled, else with the first on or after that day. An interval with the change inside it is in neither. Each side takes the intervals nearest to the change until it has 56 days, and at most 100; it ends at the room's next or previous change. Readings closer together than a week are joined to pieces of at least 7 days, so weekdays weigh the same. A piece counts only with at least 5 degree-days per day on average: near the heating limit the sun decides, not the weather. Pieces more than 180 days from the change are not used; where the sides lie far apart, the paragraph says how far. The days estimated by K7 are never compared. |
| K19 | **The weather is taken out by degree-days, never by the room.** A day has 20 °C minus its mean outdoor temperature, if that mean is below 15 °C (VDI 3807, as K5), a part of a day its share. The mean comes from the stored hours of any room, only from real values: the outdoor entity, or a month's real mean from `outdoor_temperatures.months`, also for the time before the counters began. The table's long-term means are never used here. A side of which less than nine tenths of the days are known gives `cannot_tell`; the days missing take the mean of the others of their piece. Neither the target nor the room's temperature is in the divisor, or a lowered target would cancel its own saving. |
| K20 | **The figure** is units per degree-day after, divided by units per degree-day before. A radiator is compared with itself in raw units while its allocator, scale and factor are the same on both sides, so a wrong or later corrected factor does not move its percentage. When an exchange brought another factor or scale, rated units are compared, and without both factors the reason is that the radiator's factor is not known. A radiator that counted nothing before has no percentage. |
| K21 | **A room is judged as a whole,** with all its radiators, since one takes over when the other is turned down. Their units are added as rated units. A factor counts as confirmed when a bill's line for that serial number has the same one. One that is not confirmed is tried 1.3 times larger and smaller, and the range holds every result; where a radiator's sides hold different allocators, 1.5 times when no bill confirms any of them, and 2.25 times (1.5 by 1.5) for the one no bill confirms when a bill confirms the other, since how the new one counts beside the old one is only what the file says. With a factor unknown, the range goes from the lowest to the highest of the room's radiators. Each radiator stands below with its own figure, as information only. A reading missing for one radiator of the room leaves the room without an answer, and the paragraph names the radiator. |
| K22 | **The range** holds all of this: the weather computed twice, from 20 °C and from 13 °C inside (a day with heating counts at least 1 degree-day from there), because sun and people heat too; the display's whole units (one unit at each edge); days in `away` or `holiday` (with a larger share of them *after*, the upper end is divided by one minus the difference; with more of them *before*, the lower end is multiplied by it); and the usual ups and downs of a home, 20 % from 14 days on, 15 % from 28, 13 % from 56, by the shorter side. When the home's own quiet pairs (neighbouring stretches of that length without a change, at least 10 of them) scatter more, the value that eight of ten stay below counts instead; it only ever gets wider. The view shows the range in whole percent, rounded outward, and no middle value. |
| K23 | **The other rooms are the witness.** The rooms without a change, over the same days, tell what the building, the wind or the caretaker did. A room is a witness when it has its readings (each at most 2 days from the room's own) and, by the stored hours, its mean target changed by less than 0.5 °C and its hours wanted on by less than one a day. With at least three witnesses the middle one's figure counts. With fewer, or for a change of the whole flat, there is none: the ups and downs of K22 are then 10 points larger, and the paragraph says why. |
| K24 | **`less` or `more` is said only when it holds twice:** the whole range lies on one side of zero, and it still does after dividing by the witnesses' middle figure. If all rooms fell together, the answer is `cannot_tell`: the other rooms used less too, so the building or the season may be the cause. The witnesses are not subtracted from the figure: a room next door gives heat to a cooler one and is no clean measure. |
| K25 | **When it looks, and when it stops.** At the first reading that gives *after* 14, 28 and 56 days, and at no other: whoever looks every day finds a saving by chance at some point. Between the looks the last result stands with its days. Before the first look the result is `waiting`, with the date from which a reading helps; so it is while a reference-date value is missing, with the name of the radiator. `cannot_tell` before the last look says "yet" and the next date. After it, it is final, and so it is when the next change of the room came first or 180 days are over. *Before* needs 14 days as well; if it lacks them, no waiting helps, and the result is `cannot_tell` at once. |
| K26 | **No number where there is no answer.** `waiting` and `cannot_tell` show no percentage, neither on the view nor in the attributes, but one reason: too small to be seen here (a change of less than about 20 % does not show), the other rooms too, a factor, the outdoor temperature, no heating before, too little before. The first one points to the calculator. |
| K27 | **What else was different** stands below: the room's mean target and hours wanted on, before and after; a comfort or eco temperature or the hours that were different after the change (said as it is, since the entry's text is not read); more days in `away` or `holiday` on one side, as "the heating was turned down on more days". If those days differ by more than a tenth of the time it is a reservation; by more than a quarter the result is `cannot_tell`. Below that the difference widens the range (K22). |
| K28 | **The flat's share,** only with `less` or `more`, and only with all scales and factors known: about how many of 100 units of the flat, if the other rooms stay as they are, widened as in K21. The witnesses' own change stands beside it as a figure. A change of the flat as a whole of a few percent cannot be seen and is never claimed. |
| K29 | **Units, not heat, and no euros.** An allocator counts a lukewarm radiator less than its heat. What is compared is what the bill counts. Euros wait for a price; the calculator has them then. |

### 15.7 The estimate and the calculator

**The heating weight.** Per room and hour: the room's target minus the outdoor temperature (15.4), counted only while its radiators are wanted on (the reasons `comfort`, `preheat`, `eco`, `away`, `boost`, `override`, `mould`, `holiday` and `warmup` of section 5.3) and only when positive; nothing during `summer`, `room_off` and `window`.
Its sum over a period is the room's degree-hours.
The target is used rather than the FRITZ! reading, because the reading sits at the radiator and reads high while it heats; work package 28 compared both on six synthetic winters of the simulators' room model with a known heat: as a weight the reading tracked the true daily heat a little worse on every one (summed daily errors 10.4 to 16.4 % of the season's heat against 10.0 to 15.7 % for the target, with the table's means), so the target stays; both errors come mostly from the weather, and fall to 1 to 2 % with the real hourly outdoor temperature.
The integration keeps per room two counters as sensors with long-term statistics: the degree-hours and the hours with radiators wanted on.
They need nothing from the heating but its contracts.
Between two observations a room's state is held; after a restart the time since the counters were last stored is counted with the state last seen, because the thermostats keep their last target meanwhile, so a restart neither loses nor double-counts an hour.
While the heating's reason or room thermostat is unavailable, the last known reason and target hold, for the same reason (R9).
The outdoor temperature of an hour is an outdoor entity's while one is named, has a number and is a temperature in °C or °F, else the real mean entered for the year and month (a month entered as degree-days as the mean they imply), else the table's long-term mean.
A day of which a part is not estimated (after the last reading without a factor or without counter hours, or in an interval whose units are unknown) shows no figure and says why.

**The factor.** One per allocator: the sum of its units over the intervals of the current heating season (1 July to 30 June) that have positive degree-hours, divided by the sum of its room's degree-hours over the same intervals (a ratio of sums; all such intervals so far if the season has fewer than three).
An interval with hours the counters have no record of (before they began, or a room of its own without a thermostat) is spread by the table's degree-days instead, labelled so, and left out of the fit, like one of zero weight.
Rated units where the factor of K5 is known, raw units otherwise.
The fit's spread is the spread of the intervals' own ratios around it, weighted by their degree-hours; the calculator turns it into its range.
The estimate after the last reading uses this factor (K7).

**What the calculator can answer.** For heating: a room's or every room's comfort, eco or away temperature changed by some kelvin (the hours of a pre-heat, section 5.9, at the comfort temperature's); the comfort hours of a day lengthened or shortened (the eco hours next to comfort hours become comfort, or the reverse); and, for comparison, the home in `away` for given days (the mean change of a day's degree-hours, times the days; none in a room with `follows_away: false` in `heating.yaml`, which keeps its schedule while the home is away, section 5.3, and which the answer names).
A heating season for the default period runs from 1 July to 30 June; the boundary of K9 applies to every radiator the question covers and counts calendar days in the home's time zone, and a room of its own, which has no degree-hours, is left out and named.
Its euros are priced day by day, each day at its price by K4. It recomputes the degree-hours of the chosen past period hour by hour with the changed targets and the same outdoor temperatures, times the factors, and prices the difference where a price exists; the base share does not change.
For cooling: the cooling target changed by some kelvin, from the unit's counter and the hours it cooled against the outdoor unit's temperature, the same way and labelled coarser, because the PortaSplit's own regulation and the sun dominate.

**What the model leaves out, and the calculator says so:** the real outdoor temperature, where the table holds long-term means (a month 2 K colder than its mean, at about 15 K between inside and outside, makes the factor and the stated saving about 13 % too large; entering the real monthly values of 15.4 removes most of it); heat stored in the walls (a longer setback saves less than its degree-hours say, because the room is warmed again afterwards); heat from and to the neighbours' flats; the sun, cooking and people; the allocators' start temperature; the building's own regulation of the flow temperature; and that the price per unit depends on the whole building's consumption.
A widely repeated rule of thumb says each kelvin less saves about six percent of the heating energy (BUND Naturschutz); the Umweltbundesamt's own page, updated 4 November 2026, says only that every degree less saves energy.
The calculator shows its own figure and, next to it, that a saving reduces only the consumption share of the bill.

**Where it lives.** On the costs view: helpers for the inputs (which room, which change, which period), a button that calls the integration's calculation service, and a card that shows the answer with its range and its caveats.
The service returns the same answer to a caller (a script, a later app).
Nothing else.

### 15.8 The costs view

A view of its own on the heating dashboard (section 4.5), generated by `./cave apply` when costs are configured, with built-in cards only (statistics graphs and statistic cards join the allow-list from Home Assistant's documentation): units per radiator, room and month, each room's share, a month against the one before, and two chosen weeks against each other (from readings taken at their edges, on the dashboard or by radio); heating and cooling in euros for today, this month, this heating season and the previous one, where a price exists, each figure with its kind (K2), and rough euros with the sentence that they add up to the advance payment and cannot foretell a refund or a back payment; the allocators with their last reading, its age and the form to enter new ones; the exchanges; the bills and how they compare with the readings (K6); the calculator; a part "Electricity" with a line per measured device (K12), dearest first this year, and their sum for the cooling's periods from today to last year, without the contract's basic charge and without the cooling, and saying so (K16).
A home without a cost configuration has no such view.

**What did it bring?** (work package 89, only with `changes`): a section below the calculator, not on the wall and not on the start view, with a paragraph per change, the newest first: the owner's words (shown as typed, never as HTML or Markdown), the rooms, the answer of rules K17 to K29 as a range or the reason why there is none, both sides' days, units and degree-days, each radiator, the other rooms, the share of the flat and what else was different.
With `waiting` and `cannot_tell` it holds no percentage of the result and no colour that calls it good or bad (K26).
No message is sent.
The **two weeks** name the degree-days of each week beside their percentage and say that it corrects nothing, and that it adds the raw units of radiators whose factors differ, which is no fair sum (15.2).

### 15.9 Configuration and entities

Costs are optional.
A home without a cost configuration configures nothing, and then nothing of it exists: no entity, no view, no notification.
`./cave apply` validates the cost configuration as it validates `heating.yaml`, completely, with each error named by its field, and nothing is changed while it is invalid; it then generates the view and reloads.

Work package 27 decided the following; it is a contract like sections 5.1 and 5.2, and work packages 28 to 30 add theirs.
Work package 84 added `cave_costs.month` (rules Y8 to Y13 of section 5.8): per range the units and euros of all radiators, the energy and euros of each measured device and their sum (never the flat's), the cooling, and the reservations as sentences in the message language; it changes nothing and every user may call it.
`custom_components/cave_costs/README.md` has the reference with an example of every key.

**The file** is `cave/costs.yaml` in the state directory, applied as `cave/.applied/costs.yaml` (sections 4.2 and 4.5), version 1. Its keys:

| Key | Meaning |
|---|---|
| `version` | `1`. Required. |
| `reference_date` | The day the billing period ends, `"MM-DD"`, a day of every year. Required. |
| `display_restarts` | Optional, `true` (the default) or `false`: whether the displays start again from zero after the reference date (15.2). It holds for all radiators and all years. A release before the key refuses the file. |
| `rooms` | Optional; the ids `home` and `base` are reserved. Per room `id`, `name` and `area` (square metres): an `id` of `heating.yaml` only to give its area, or a room of its own (with a `name`) for a radiator without a thermostat. With every room's area the base share is spread over the rooms, otherwise it is shown for the flat only. |
| `radiators` | Required, at least one. Per radiator `id` (an ASCII slug that fixes the entity IDs, different from every room's id), `name`, `room`, `allocator` (`serial` in quotes as on the display, `from` the day it was installed, `start_value`), `exchanges` (each `date`, `final_value` of the old device, `serial` and `start_value` of the new one) and `ratings`: ranges of validity (`from`, `to` except on the last, `scale` `unit` or `product`, `factor`), each beginning at a device's start, without overlap or gap, scale and factor each left out while unknown. |
| `bills` | Optional. Per bill `from` and `to` (a reference date), `price_per_unit`, `base_share`, `heating_total` (hot water excluded), and `allocators`: per line `serial`, `rated_units` as printed (in quotes to keep the last digit), optionally `reading` and `factor`. Periods do not overlap. |
| `prices` | Optional. Per price `from`, `to` (except on the last), `price_per_unit`, `source` (`landlord` or `metering_company`). Without overlap or gap. |
| `advance_payment` | Optional, for the rough scale: `monthly`, `consumption_share` (default 0.7), `includes_hot_water`. |
| `outdoor_temperatures` | Optional overrides of the built-in table of DWD's monthly means 1991 to 2020: `means` by month number, and `months` by `"YYYY-MM"`, each with `mean` or `degree_days`; and `entity`, an outdoor temperature entity for the heating weight of 15.7 (work package 28). |
| `reminder` | Optional: `day` (1 to 28, default 1) and `time` (default `"09:00"`), or `false` for no reminder. |
| `readings` | Optional: `by` (`notification`, the default, or `dashboard`) and `max_units_per_day` (default 200), above which a reading is held until confirmed. |
| `radio` | Optional (work package 30): `driver`, `qcaloric`. The allocators are then also received by radio; every serial number must be eight digits, and an allocator or exchange may have `key`, its AES-128 key as 32 hexadecimal digits in quotes, a secret that no message shows. |
| `cooling` | Optional, the cooling's electricity (rule K8, work package 29): `rooms`, at least one, per room `room` (a cooled room of the applied `cooling.yaml`), `energy` (the unit's `total_increasing` counter, a `sensor`), `rated_input` (kW, positive, at most 20) and optionally `outdoor_temperature` (an entity, for the calculator); `prices` (per range `from`, `to` except on the last, `price_per_kwh`; without overlap or gap) or `price_entity` (an entity holding the price in EUR/kWh), not both, or neither for kWh only; `verified` (the day the checklist compared the counter with a meter); `margin` (1 to 5, default 1.5). |
| `changes` | Optional (work package 89), the changes the owner asks about (rules K17 to K29), at most 50: `date` (a day), `rooms` (ids of rooms of this file that have a radiator; left out, the whole flat) and `what` (one line of at most 80 characters). Refused, each by its field: an unknown room or one without a radiator, and a room named twice for one day. A release before the key refuses the file. |
| `electricity` | Optional (work package 77), the measured devices (rules K12 to K16): `devices`, at least one, per device `id` (an ASCII slug that fixes the entity IDs, different from every room's, radiator's and other device's id and not `home` or `base`), `name`, `energy` (the plug's `total_increasing` counter in kWh or Wh, a `sensor`, named once, the cooling's included) and `max_power` (W, 10 to 20000, the bound of K8); and `prices` or `price_entity` in the form of `cooling`'s, not both, or neither for kWh only, separate from the cooling's. |

Work package 29 added `cooling`.
`./cave apply` refuses a costed room that is not a cooled room of the `cooling.yaml` it applies with the costs, naming the field (`cooling.rooms[<i>].room`), and every costed room when there is no `cave/cooling.yaml`: its validator is given that file as well (`--cooling`, or `--no-cooling`; issue #90, after work package 29 had left it to the integration).
The integration checks the same against the applied copy when it loads, for copies that disagree all the same (a file restored by hand): such a room is not counted, and the problem sensor says so.
Work package 28 added `outdoor_temperatures.entity`: an entity ID of a `sensor`, `number` or `input_number` whose state, while it is a number with the unit °C (or °F, converted) and no device class other than `temperature`, is the outdoor temperature of the heating weight (15.7); the table otherwise, and an entity of another unit or kind turns the problem sensor on.
Question 6 (15.11) was answered on 3 December 2026: it names `sensor.cave_outdoor_temperature` of section 5.7 (Met.no, its location rounded; work package 32), and the table stays for the rough scale and for every hour that sensor has no number.
Readings are not in the file: they are entered on the phone or the dashboard, and kept in the integration's own storage `.storage/cave_costs.readings`, which every backup contains, together with what the reminders remember.
A reading's source is `phone`, `dashboard` or `radio`, and a correction's is the one it was made by, not the one of the reading it replaces: the dashboard's button is `dashboard`, the phone's action `phone`, and the `correct_reading` service `service`; a later telegram that completes a reading by radio keeps the source `radio` (work package 63, the architecture review's finding F1.5).
The counters of 15.7 keep their hours in `.storage/cave_costs.weights`; the cooling keeps the hourly changes of each counter, which counter is a room's from which hour (a counter named instead of another counts from the hour it is applied, the old one's hours before it stay), the price entity's values (only prices: while the entity has none the last holds) and the hours the unit cooled in `.storage/cave_costs.cooling` (K10).

**The entities** belong to one device, "Heating costs"; `<radiator>` and `<room>` are ids, `home` is the flat, `<period>` is `last_month`, `this_period` or `previous_period` (a month runs from the reading that opens it, the first in the ten days from the reminder day, to the one that opens the next; a period from the end of one reference date to the end of the next):

| Entity | Shows |
|---|---|
| `sensor.cave_costs_<radiator>_reading` | The newest reading that counts; attributes `time`, `age_days`, `source`, `serial`, `reading_id`, `units_this_period`, `rated_units_this_period`, `held`, `reference_value_needed`, `check_value`. |
| `sensor.cave_costs_home_units_<period>`, `sensor.cave_costs_<room>_units_<period>` | Units, rated where all are known, else raw; attributes `period`, `basis`, `kind`, `radiators`, `share_percent` (rooms), `note`, `missing`, and for the last month `previous_month` and `change_percent`. |
| `sensor.cave_costs_home_cost_<period>`, `sensor.cave_costs_<room>_cost_<period>` | Euros, unknown when not priced; attributes `kind` (rule K2, or `not priced`), `parts` (each with its kind; they add up to the state by rule K5), `base_share`, `base_share_euros`, `note`, `not_priced`, `missing`, and for a billed period `billed`, `read` and the readings' `read_parts`. |
| `sensor.cave_costs_bill_check` | `no_bill`, `not_compared`, `matches`, `differs` or `incomplete` (rule K6); attributes `bills`, `differences`. |
| `sensor.cave_costs_monthly_information` | The newest monthly figure; attribute `months` with the comparison of rule K6. |
| `sensor.cave_costs_week_comparison` | Week B against week A in percent, from `date.cave_costs_week_a` and `date.cave_costs_week_b`; attributes among them `degree_days_a` and `degree_days_b` (the weather of each week after K19, none while less than nine tenths of its days are known) and `note`: it corrects nothing. |
| `sensor.cave_costs_changes` | Work package 89, only with `changes`: the newest change's result, `waiting`, `less`, `more` or `cannot_tell` (device class `enum`). Attribute `changes`, the newest ten, newest first, not recorded: `date` and `dates` (changes judged as one), `rooms`, `whole_flat`, `what`, `result`, `reason` (a sentence), `range` (two signed whole percent, only `less` and `more`), `final`, `next_look`, `look_days`, `before` and `after` (`first`, `last`, `days`, `units`, `raw`, `degree_days`), `apart_days`, `radiators` (`name`, `room`, `units_before`, `units_after`, `percent`), `witnesses` (`room`, `percent`), `witness_percent`, `flat` (of 100 units), `conditions` (per room: target, hours wanted on, comfort, eco and away share, before and after), and `lines` and `details`, the paragraph's sentences. `percent`, `witness_percent`, `range` and `flat` only with `less` or `more` (K26). |
| `binary_sensor.cave_costs_problem` | Rule K11's problem sensor; attribute `messages`. |
| `sensor.cave_costs_home_electricity_<period>`, `sensor.cave_costs_<id>_electricity_<period>` | Work package 77, only with `electricity`: all measured devices and each one; `<period>` is `today`, `yesterday`, `this_month`, `last_month`, `this_year` or `last_year`. kWh, up to the last full hour, unknown for a period in which no hour was counted (K16); attributes `period`, `kind` (`read`), `euros` and `euros_kind` where a price covers every hour with energy, of that device or, for `home`, of every device, `not_priced`, `held_kwh`, `held`, `hours`, `note`, and `devices` (home) or `device`. What is kept is in `.storage/cave_costs.electricity`, a file of its own beside the cooling's, whose version stays. |
| `sensor.cave_costs_electricity_price` | Only with `electricity`: the price of this moment in EUR/kWh, unavailable without one and while the owner's `price_entity` is unavailable (the hourly figures keep the last price, K12). The laundry may name it (17.4). |
| `select.cave_costs_reading_radiator`, `number.cave_costs_reading_value`, `number.cave_costs_reading_reference_value`, `button.cave_costs_record_reading`, `button.cave_costs_correct_reading`, `button.cave_costs_confirm_reading` | The form on the view. |
| `sensor.cave_costs_home_units_<day period>`, `sensor.cave_costs_<room>_units_<day period>`, `sensor.cave_costs_home_cost_<day period>`, `sensor.cave_costs_<room>_cost_<day period>` | The estimate of K7 (work package 28); `<day period>` is `today`, `yesterday`, `this_week` (from Monday) or `last_week`. As the other units and cost sensors, with `kind` `estimated` (or `rough`, or a weaker base share's), `how` and, on `today`'s units, `days` (the last 14 days). |
| `sensor.cave_costs_<room>_degree_hours`, `sensor.cave_costs_<room>_heating_hours` | The two counters of 15.7 per room of `heating.yaml` with a radiator, in K·h and h, `total_increasing`; attributes `since`, `room`. |
| `sensor.cave_costs_calculator` | The calculator's last answer: the change in percent of the units read; the answer as the service returns it in its attributes. |
| `select.cave_costs_calculator_room`, `select.cave_costs_calculator_change`, `number.cave_costs_calculator_amount`, `date.cave_costs_calculator_from`, `date.cave_costs_calculator_to`, `button.cave_costs_calculate` | The calculator's inputs on the view and its button. |
| `sensor.cave_costs_home_cooling_<cooling period>`, `sensor.cave_costs_<room>_cooling_<cooling period>` | The cooling's electricity of K8 (work package 29), only with `cooling`, per room of `cooling.rooms` that `cooling.yaml` cools; `<cooling period>` is `today`, `yesterday`, `this_month`, `last_month`, `this_year` or `last_year`. kWh, device class `energy`, up to the last full hour; attributes `period`, `kind` (`unverified` before `verified`, else `read`), `euros` and `euros_kind` where a price covers every hour, `not_priced`, `held_kwh`, `held` (the held hours), `hours`, `note`, and `rooms` (home) or `room`. |

The sentences in these attributes (`note`, `missing`, `not_priced`, `how`, `caveats`, `parts.source`, a bill's and its lines' `note`, a change's `reason`, `lines` and `details`) are written in the setting's language (4.5) and written again when it changes, the answer of `cave_costs.calculate` too; the states, the numbers and the statistics stay as they are.

The readings are also long-term statistics, one per radiator: the external statistic `cave_costs:<radiator>_units`, at the hour of each reading its value and the raw units counted since the start described below, rebuilt from the storage when missing (rule K10).
The cooling's counted energy is the external statistic `cave_costs:<room>_cooling_energy` (kWh, each hour's energy and the running sum; a held hour counts nothing), written whole from the storage at every start.

Units are counted from where the radiator's display started counting the period of its first reading: the end of the last reference date before it, where the allocator in service then started again from zero (its current value is the consumption of the running period, 15.2), or, for a radiator whose first allocator was installed after that, its start with its start value.
With `display_restarts: false` the display stood at its reference-date value there instead: the units up to the first reading are unknown until that value is entered with it.
Exchanges in between are counted with their final and start values.
So a billed period in which readings begin counts from its start, as the bill does, also across an exchange before the first reading.
An exchange is recorded in the file (`exchanges`) and applied before the new allocator's first reading; until then that reading is refused as lower than the one before, with a reason that says so.
A bill whose period ends before the first reading gives its price only: it is not compared with readings (`sensor.cave_costs_bill_check` is `not_compared`).

**The services**: `cave_costs.record_reading` (`radiator`, `value`, optionally `time`, `reference_value`, `check_value`; a refused value fails the call with the reason), `cave_costs.correct_reading` (`radiator`, optionally `value`, `reference_value`, `reading_id`), `cave_costs.confirm_reading` (`radiator`), `cave_costs.record_monthly_information` (`month`, `units` and/or `kwh`), `cave_costs.reload` and, from work package 28, `cave_costs.calculate` (`change`: `comfort_temperature`, `eco_temperature`, `away_temperature`, `comfort_hours`, `away_days` or, from work package 29 and with `cooling`, `cooling_target`; `amount`; optionally `room`, `from`, `to`), which returns the answer (`status` answered or refused, `missing`, `period`, `basis`, `units`, `units_range`, `read_units`, `percent`, `percent_range`, `euros`, `euros_range`, `euros_kind`, `not_priced`, `degree_hours`, `degree_hours_changed`, `radiators`, `excluded`, `caveats`; for `cooling_target` with `basis` `kWh`, the figures in kWh, and also `change`, `amount`, `unit_of_change`, `room`, `coarse` and `rooms`, per room `name`, `factor`, `spread`, `read_kwh` and `kwh`) and shows it in `sensor.cave_costs_calculator`.

**The phone notification** of 15.3 carries the actions `CAVE_COSTS_READING:<radiator>|<month>` (with a text field), `CAVE_COSTS_LATER:<radiator>|<month>` and, for a reference-date value, `CAVE_COSTS_REFERENCE:<radiator>|<reading id>`, and is tagged `cave_costs_<radiator>`; the persistent reminder is `cave_costs_readings_due`.
**One request for all** (work package 100): where the helper of the daily summary holds a time (`HH:MM`, 06:00 to 21:59), the notify action is a phone app's and `script.cave_notify` exists (during a start it counts as there, and the message is handed over once Home Assistant runs), the month's reminder is one message through that script with `later: true`, the id and tag `cave_costs_readings_due`, the title "Heating costs: readings due", a text that names no allocator, and the button "Enter the value", a link to the costs view.
The notification of that id in Home Assistant lists the radiators not yet read.
Once all are, or a new month asks, `cave_costs` removes it, which takes a waiting copy off `cave_push`'s list (section 6), and clears the tag on the phone.
A call of the script that fails is tried again as a request that certainly did not leave is (below), and then the radiators are listed in the persistent reminder.
Everywhere else the requests are as above, and "Later" and the answers to a typed value are the same in both.
Those requests and answers, which keep their text field, go through `cave_push.send` while `cave_push.ready` is `on`, so a failed push is repeated (section 6).
A month's request that `cave_push` took, or whose call returned, counts as asked.
One that certainly did not leave, because the notify action is not there, is tried again after 30 minutes, 2 hours and 6 hours, the retries only between 06:00 and 22:00, four attempts in all.
One whose call failed in another way may have arrived, so it is never asked a second time (K11).
A radiator whose request is not tried again this month is listed in the persistent reminder `cave_costs_readings_due` until it is read, also after a restart.
**By radio** (work package 30): the service `wmbusmeters` publishes each decoded telegram of a configured allocator to `cave/radio/telegram/<serial>` (not retained; the JSON of wmbusmeters' `qcaloric` driver with `current_consumption_hca`, `set_date`, `consumption_at_set_date_hca`, `set_date_17`, `consumption_at_set_date_17_hca` and `timestamp`), and a telegram of one that cannot be decrypted to `cave/radio/problem/<serial>` (retained; `{"reason": "key_missing" | "key_wrong" | "not_encrypted", "time": "<UTC, ISO 8601>"}`, emptied by every telegram of it that is decoded); `<serial>` is the allocator's eight digits.
`cave_costs` subscribes to both through Home Assistant's MQTT integration while `radio` is configured.
The first telegram of a local day with values becomes that day's reading with the source `radio` (K3), at the time it was received, with the reference-date value when its `set_date` is the reference date that ended since the reading before (a later telegram completes a reading that lacked it); a telegram whose `set_date` is not the reference date that ended since the reading before still counts the period before and is held, neither a reading nor a point, until one of the new period arrives; the later ones of the day are points of the statistic `cave_costs:<radiator>_units` only.
Last month's value checks the reading before that month's end.
A problem message (`not_encrypted` only when no telegram was decoded in the day before it), a telegram without values, a reference date other than the configuration's, a reading higher than last month's value, a value the readings refuse, a day of telegrams held as the period before (named as a clock behind, or as an allocator that sends no reference date) and an allocator in service not heard for a day (not while its telegrams cannot be decrypted, which wmbusmeters reports once and then ignores) each turn `binary_sensor.cave_costs_problem` on with the reason.
The meter files are written by `./cave apply` into `CAVE_DATA/wmbusmeters` (section 4.2) from `python -m custom_components.cave_costs.meters <applied costs.yaml>`, run in a one-off Home Assistant container; it restarts the service when they change, and removes them and stops it when `radio` is taken out.

### 15.10 Testing like the heating

Everything is computed by a pure module without Home Assistant imports, tested with synthetic histories: hourly targets, reasons and outdoor temperatures of whole seasons, readings, exchanges and bills, and counter histories with gaps, dips, resets and spikes.
Real readings, bills and telegrams of the owner's devices are household data and never go into this repository.
Each rule K1 to K11 has a test that fails when it is broken; sums are compared exactly, in cents, with the rounding of K5. The integration is tested in Home Assistant with the heating's real integration on the FRITZ! home of work package 18, and the cooling's on the simulated PortaSplit of work package 24, whose power query reply it gains if work package 24 did not build it.
The demo home gets a cost configuration, allocators and a bill; end to end, a reading entered through the dashboard and one answered to a notification change the costs, and the browser check shows the view.
The real system is checked against the real bill: the hardware acceptance checklist gets a section for the day the first bill arrives (per allocator, the bill's reading against the one entered, the bill's heating total against the system's) and, for cooling, the comparison with a meter of 15.5.

### 15.11 What the owner still decides

The defaults above apply until the owner answers otherwise.
Settled without a question: costs change nothing in the heating or cooling (K1); every figure says what it is (K2); hot water stays out; a camera is not built (15.3).
Advised now: note the allocators' current values on the 1st of each month, from this month on.

1. **Scale and rating factors.** The allocators are QUNDIS Q caloric 5.5 in C mode (answered on 2 December 2026 by a photo).
   Whether their displays are in the unit or the product scale, and each radiator's rating factor, are on the first bill's table of allocators; until then the landlord or the metering company can tell.
   No default; until they are known, units are shown raw and priced only by the rough scale.
2. **The monthly information.** Which metering company reads the allocators, and does the household already receive the § 6a information, and how: as an e-mail with the figure in its text, as a PDF, or through a portal?
   Default: ask the landlord; until it arrives, nothing is compared with it.
3. **How the readings arrive.** The phone notification on the 1st of each month and the dashboard (2), radio (3), or both?
   Default: the phone notification and the dashboard, with the monthly information typed in as a check when it comes.
4. **Radio and § 5 TDDDG.** Only if (3): receiving telegrams addressed to the metering company may fall under the prohibition quoted in 15.3, and if the owner's allocators encrypt, decoding needs the metering company's key.
   Do you want it, knowing that the legal question is open and that the system does not answer it?
   It needs an RTL-SDR stick or a wireless M-Bus USB receiver on the server.
   **Answered on 5 December 2026: yes.**
   The owner wants the readings received by radio, knowing that the legal question of § 5 TDDDG is open and that the system does not answer it.
   Work package 30 builds it; the phone notification and the dashboard stay the default and keep working beside it.
   Whether the allocators encrypt, and so whether the metering company's keys are needed, shows when the receiver is on the server (`docs/hardware-acceptance.md`).
5. **The monthly information from the mailbox.** Only if it arrives as an e-mail with the figure in its text: should Home Assistant read that mailbox (an internet path, added to R1)?
   Default: no; you type the figure in.
6. **Outdoor temperature.** Answered on 3 December 2026: Home Assistant's Met.no integration, with the location rounded to two decimals, added to R1 (section 5.7, work package 32).
   The cost configuration names `sensor.cave_outdoor_temperature` as `outdoor_temperatures.entity`, the key that work package 28 added to section 15.9; while it has no number, and for the rough scale, the table of monthly means applies as before.
   A sensor added later can replace Met.no through `outdoor_temperature` in `heating.yaml`.
7. **Prices without a bill.** Enter the monthly heating advance payment for the rough scale (labelled rough), and ask the landlord or the metering company for the last period's price per unit, which is the same for the whole building?
   Default: the rough scale as soon as you enter the advance; the price per unit when you have it; your electricity contract's price per kWh as a fixed value, or an entity if you have a dynamic tariff.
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
- [FRITZ! interface documentation](https://fritz.com/en/pages/interfaces), and its [AHA-HTTP-Interface.pdf of 05.08.25](https://fritz.support/resources/AHA-HTTP-Interface.pdf), read again on 5 December 2026 for the FRITZ!Smart Control 440 and 350
- AVM's knowledge base, the versions for the FRITZ!Box 6660 Cable, read on 5 December 2026: [article 3422, "Am Smart-Home-Gerät gemessene Temperatur anpassen"](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/3422?market=de-de) (the offset, and the automatic offset from a FRITZ!Smart Control 440) and [article 3391, "Fenster-auf-Erkennung für FRITZ!-Heizkörperregler nutzen"](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/3391_Fenster-auf-Erkennung-fur-FRITZ-Heizkorperregler-nutzen?market=de-de) (the own window detection, always on; linking a FRITZ!Smart Control 350); article 3391 read again on 6 December 2026 for section 5.10 (the fall that starts the window mode, the valve closed for 1 to 120 minutes, the button that ends it early)
- Home Assistant's [FRITZ!SmartHome documentation](https://www.home-assistant.io/integrations/fritzbox/) (page of 2026.12.0, read on 5 December 2026: polling every 30 seconds; event-based devices such as the 350 and the 440's buttons not supported, their sensors are), core pull request [54597](https://github.com/home-assistant/core/pull/54597) (the 440's humidity, merged 30 September 2021), issue [142506](https://github.com/home-assistant/core/issues/142506) (a real 350 in the box's device list) and pull request [142845](https://github.com/home-assistant/core/pull/142845) (its device and unit on one device)
- The FRITZ!SmartHome integration's source at 2026.11.3, unchanged at the pinned 2026.12.4 (`binary_sensor.py`, `entity.py`, `coordinator.py`, the translations) and `pyfritzhome` 0.6.21 (`fritzhomedevicethermostat.py`), read in the installed packages on 6 December 2026 for section 5.10: the "Open window detected" sensor from `windowopenactiv`, its availability from `present`, the 30-second poll, and `windowopenactiveendtime`, which `pyfritzhome` reads and Home Assistant does not show
- Home Assistant's BTHome integration at 2026.11.3 (`binary_sensor.py`, `sensor.py`, `config_flow.py`, `manifest.json`), `bthome-ble` 3.25.0 from its published wheel (`parser.py`, `const.py`: the name `SBDW-002C`, the objects 0x2D and 0x3F, the sleepy flag) and `habluetooth` 7.1.2 (`manager.py`, `const.py`: when a device that sends only advertisements is shown unavailable), read on 6 December 2026 for section 5.10, and the facts cited read again at 2026.12.2 with `habluetooth` 7.2.1 on 12 December 2026 (unchanged; a sleepy device's packets are now taken from any scanner), and unchanged in what is cited at the pinned 2026.12.4; Shelly's documentation of the [BLU Door/Window](https://shelly-api-docs.shelly.cloud/docs-ble/Devices/BLU/dw) and of [the BLU devices' common features](https://shelly-api-docs.shelly.cloud/docs-ble/common), read on the same day
- [Bosch Thermostat II package contents](https://www.bosch-smarthome.com/de/de/produkte/heizung/heizkoerper-thermostat/) and [FRITZ!Smart Thermo 302 package contents](https://fritz.com/en/products/fritz-smart-thermo-302)
- [Stiftung Warentest: smart radiator thermostats](https://www.test.de/Heizkoerperthermostat-Test-5115581-0/) and [ADAC summary](https://www.adac.de/rund-ums-haus/energie/versorgung/smarte-heizkoerperthermostate/)
- [Aqara W600: valve opening and heating state not reported, Zigbee2MQTT issue 33428](https://github.com/Koenkk/zigbee2mqtt/issues/33428) and [external sensor does not control the valve, Aqara forum](https://forum.aqara.com/t/w600-external-sensor-does-not-control-valve-firmware-issue/341137)

Sensors and coordinators
- AVM's manual of the [FRITZ!Smart Control 440](https://assets.avm.de/files/docs/fritzsmart/fritzsmart-control-440/fritzsmart-control-440_qig_de_DE.pdf) and of the FRITZ!Smart Control 350 ([a copy Amazon hosts](https://m.media-amazon.com/images/I/C132OwW8JRL.pdf)), read on 5 December 2026: registration, FRITZ!OS 7.50 or later; prices of the [440](https://geizhals.de/fritz-fritz-smart-control-440-20003121-a3674305.html) and the [350](https://geizhals.de/fritz-fritz-smart-control-350-fenstersensor-20003119-a3715575.html) at Geizhals, read the same day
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
- [Home Assistant: the Midea integration](https://www.home-assistant.io/integrations/midea/), and its source at the pinned version: [`homeassistant/components/midea` at 2026.12.4](https://github.com/home-assistant/core/tree/2026.12.4/homeassistant/components/midea) (its [manifest](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/midea/manifest.json): `midea-local==15.5.0`, quality scale platinum), with its requirement in [`requirements_all.txt`](https://github.com/home-assistant/core/blob/2026.12.4/requirements_all.txt) and the image's [Dockerfile](https://github.com/home-assistant/core/blob/2026.12.4/Dockerfile)
- [midea-local 15.2.1 on PyPI](https://pypi.org/project/midea-local/15.2.1/) and [its repository](https://github.com/midea-lan/midea-local): the connection, heartbeat, status query and reconnect back-off in `midealocal/device.py`, discovery in `midealocal/discover.py`, the clouds and the preset account's (NetHome Plus) in `midealocal/cloud.py`
- Home Assistant core issues for the PortaSplit: [189923, wrong power, fixed in 2026.11.0](https://github.com/home-assistant/core/issues/189923), [194444, whole degrees](https://github.com/home-assistant/core/issues/194444), [195799, commands in quick succession, open on 6 December 2026, seen again with 2026.12.0](https://github.com/home-assistant/core/issues/195799), [192149, error code](https://github.com/home-assistant/core/issues/192149)
- [Midea AC LAN](https://github.com/wuwentao/midea_ac_lan): README (token services, read again on 6 December 2026: NetHome Plus issues no tokens, a migrated SmartHome account gets none; the Wi-Fi module restarts and probes while the cloud is blocked, without an interval; refresh interval), its manifest [at v2026.11.0](https://github.com/wuwentao/midea_ac_lan/blob/v2026.11.0/custom_components/midea_ac_lan/manifest.json) (`midea-lan==2026.11.0`) and [on `main`](https://github.com/wuwentao/midea_ac_lan/blob/main/custom_components/midea_ac_lan/manifest.json) (the library from Git, since commit 66e93ee7 of 26 November 2026), [issue 865](https://github.com/wuwentao/midea_ac_lan/issues/865), [issue 974](https://github.com/wuwentao/midea_ac_lan/issues/974), [issue 1008](https://github.com/wuwentao/midea_ac_lan/issues/1008), and [discussion 853](https://github.com/wuwentao/midea_ac_lan/discussions/853), in which a core maintainer wrote on 24 June 2026 that the integration would be merged into Home Assistant
- [Midea Smart AC](https://github.com/mill1000/midea-ac-py) with its [releases](https://github.com/mill1000/midea-ac-py/releases), [msmart-ng on PyPI](https://pypi.org/project/msmart-ng/), and the library's issues [277, blocked internet access: the unit leaves the Wi-Fi and reconnects every hour](https://github.com/mill1000/midea-msmart/issues/277) and [303, Follow Me on the PortaSplit](https://github.com/mill1000/midea-msmart/issues/303)
- [ESPHome: the `midea_portasplit` component](https://next.esphome.io/components/climate/midea_portasplit/) and [its pull request](https://github.com/esphome/esphome/pull/18033)
- Guides: [Florian Jensen, connecting the PortaSplit to Home Assistant, 10 August 2026](https://florianjensen.com/2026/08/10/connecting-the-midea-portasplit-to-home-assistant/); Rafael Pfister, [setup, 24 July 2026](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-setup-and-hardening), [token, key and home network, updated 25 October 2026](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-integration) and [the cloud API warnings, updated 25 October 2026](https://rafaelpfister.ch/en/blog/midea-v2-cloud-api-clarified-portasplit-home-assistant)
- [Midea PortaSplit user manual (English)](https://www.midea.com/content/dam/midea-aem/nl/nl-en/air-solutions/air-conditioning/portasplit/portasplit/Portasplit-User-Manual-ENG.pdf), page numbers as printed: operating ranges (page 13), installation through a window or door (pages 16 to 20), ECO and silent (pages 25 to 31), the app (pages 32 and 33), troubleshooting with the 3-minute protection and P1/EH44, "may need to be drained" (page 36); the [PortaSplit Cool manual](https://www.midea.com/content/dam/midea-aem/nl/nl-en/air-solutions/air-conditioning/portasplit/portasplit-cool/PortaSplit-Cool-Manual.pdf) exists and was not read here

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

Bluetooth room sensors (read on 5 December 2026; the full list with what was read is at the end of `docs/bluetooth-sensors.md`)
- pvvx, [ATC_MiThermometer](https://github.com/pvvx/ATC_MiThermometer): the README (no longer recommended, the hardware versions, flashing), [issue 664](https://github.com/pvvx/ATC_MiThermometer/issues/664) on the 2025 units, and the [TelinkMiFlasher](https://pvvx.github.io/ATC_MiThermometer/TelinkMiFlasher.html)
- Home Assistant: [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) (its requirements for a container), [About Bluetooth](https://www.home-assistant.io/connectivity/bluetooth/) (scanning modes, proxies), [BTHome](https://www.home-assistant.io/integrations/bthome/), and the pinned version's `components/bluetooth` with habluetooth 7.1.2
- BlueZ 5.82, [src/adapter.c](https://github.com/bluez/bluez/blob/5.82/src/adapter.c): the advertisement monitor, which passive scanning needs, only with the experimental interfaces; [Debian's bluez in trixie](https://packages.debian.org/trixie/bluez)
- Intel, [Dual Band Wireless-AC 3165](https://www.intel.com/content/www/us/en/products/sku/89450/intel-dual-band-wirelessac-3165/specifications.html) and [its Bluetooth FAQ](https://www.intel.com/content/www/us/en/support/articles/000005821/wireless/legacy-intel-wireless-products.html)
- ESPHome, [Bluetooth Proxy](https://esphome.io/components/bluetooth_proxy/)

Buttons on the phone (read on 7 December 2026)
- The Home Assistant companion apps' [actionable notifications](https://companion.home-assistant.io/docs/notifications/actionable-notifications/): an action's `action` and `title` on both platforms, `uri` with the action `URI` (Android needs that action for a link, and both open a relative path such as `/lovelace/test` in the app), at most 3 actions on Android and about 10 on iOS, and the event `mobile_app_notification_action` with `action`, on Android also the notification's own data; identifiers are shared by every notification, so they should be unique
- The Home Assistant companion apps' [basic notifications](https://companion.home-assistant.io/docs/notifications/notifications-basic/), "Replacing" and "Clearing" (read on 20 December 2026): a notification with a `tag` replaces an earlier one with the same tag, and the message `clear_notification` with that tag removes it, on Android and on iOS (app 2021.5 or later)
- Home Assistant's `mobile_app` notify platform at 2026.11.3 and again at the pinned 2026.12.4 (its `notify.py`, read in the installed package): it passes the call's `data` to the app unchanged

Mould guard (read on 7 December 2026, the dashboard's attribute row on 10 December 2026)
- Umweltbundesamt, ["Leitfaden zur Vorbeugung, Erfassung und Sanierung von Schimmelbefall in Gebäuden", 2017](https://www.nachhaltigesbauen.de/fileadmin/pdf/PDF_weitere_leitfaeden/schimmelpilzleitfaden-umweltbundesamt-2017.pdf): printed pages 23 and 24 (no growth below about 70 % at the surface; at 80 % the conditions for many moulds of indoor rooms) and 87 (Infobox 10: 16 to 18 °C in bedrooms generally enough against damp and mould)
- Umweltbundesamt, ["Leitfaden zur Ursachensuche und Sanierung bei Schimmelpilzwachstum in Innenräumen", 2005](https://www.umweltbundesamt.de/system/files/medien/1/dokumente/uba_schimmelpilzsanierungs_leitfaden.pdf), printed page 43: DIN 4108-2:2003-07's boundary conditions (20 °C, 50 %, -5 °C outside), the surface temperature of 12.6 °C and the critical surface humidity of 80 %
- energie-experten.org, ["fRsi-Wert"](https://www.energie-experten.org/bauen-und-sanieren/altbausanierung/schimmelsanierung/frsi-wert) (updated 9 September 2026): the temperature factor f_Rsi = (θsi − θe) / (θi − θe) and DIN 4108-2's minimum of 0.70. DIN 4108-2 itself was not read; secondary sources say a 2026 edition may have replaced that of February 2013
- The WMO's Guide to Meteorological Instruments and Methods of Observation (WMO-No. 8, 2008 edition), [Annex 4.B](https://www.weather.gov/media/epz/mesonet/CWOP-WMO8.pdf): the saturation vapour pressure over water, e_w(t) = 6.112 hPa · exp(17.62 t / (243.12 + t)), for -45 to 60 °C
- The dew point table of DIN 4108 (Tabelle 1), as reproduced in [Roos Fenster's guide to the dew point](https://www.roos-fenster.de/ratgeber.html?file=files%2Fcontent%2Fratgeber%2F03_Taupunktberechnung_Roos_Fenster_Ratgeber.pdf): 18 to 30 °C and 30 to 65 %, the published table the guard's dew points are tested against
- Deutscher Wetterdienst, [regional averages, monthly mean air temperature](https://opendata.dwd.de/climate_environment/CDC/regional_averages_DE/monthly/air_temperature_mean/) (read on 2 December 2026 for the costs' table, section 15.9): the 1991 to 2020 means for Germany
- Home Assistant's documentation of the [entities card](https://www.home-assistant.io/dashboards/entities/) ([its source](https://raw.githubusercontent.com/home-assistant/home-assistant.io/current/source/_dashboards/entities.markdown)): the special row `attribute`, with `entity`, `attribute`, `prefix`, `suffix`, `name` and `icon`

Outdoor temperature and summer mode (read on 3 December 2026)
- Home Assistant's Met.no integration: [its documentation](https://www.home-assistant.io/integrations/met/) (one weather entity per location, polled every 55 to 65 minutes) and its source at the pinned version in [`homeassistant/components/met` at 2026.12.4](https://github.com/home-assistant/core/tree/2026.12.4/homeassistant/components/met): the requirement in `manifest.json`, the form and the onboarding entry in `config_flow.py`, the endpoint, the interval and the failure in `coordinator.py`, the setup in `__init__.py`, the entity and its attribution in `weather.py`; the user agent in [`helpers/aiohttp_client.py`](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/helpers/aiohttp_client.py); since `PyMetno` 0.14.0 the stored answer, the three hours and the retries in its `metno/cache.py`, read in the installed package on 12 December 2026
- [PyMetno 0.13.0, `metno/__init__.py`](https://github.com/Danielhiversen/pyMetno/blob/0.13.0/metno/__init__.py): the parameters `lat`, `lon` (four decimals) and `altitude`, the request and its errors
- [Met.no's Locationforecast documentation](https://api.met.no/weatherapi/locationforecast/2.0/documentation): `altitude` optional but recommended, used to correct the temperature
- [Met.no's terms of service](https://api.met.no/doc/TermsOfService): identification, 20 requests a second, `Expires` and `If-Modified-Since`, four decimals, 429 and blocking, CC BY 4.0, the IP address and coordinates in its logs
- The heating limit: [BauNetz Wissen, "Heizgrenze"](https://www.baunetzwissen.de/glossar/h/heizgrenze-664246) (the daily mean outdoor temperature, about 15 °C for 20 °C inside, about 12 °C in new buildings); the DWD's ["Gradtage"](https://www.dwd.de/DE/service/lexikon/Functions/glossar.html?lv2=100932&lv3=101064) (VDI 3807, days below 15 °C); [Gewobag, "Wann beginnt die Heizsaison?"](https://www.gewobag.de/service-frage/wann-beginnt-die-heizsaison/) (three consecutive days with a mean below 16 °C); [BEW, "Heizperiode"](https://www.bew.berlin/aktuelles-und-presse/2026/heizperiode/) (three consecutive days at 21:00, 12 °C, Berlin-Dahlem)

Laundry (section 17)
- [FRITZ!Smart Energy 200, technical data](https://fritz.com/produkte/smart-home/fritzsmart-energy-200/technische-daten/) and [its manual](https://www.manualslib.com/manual/4031870/Fritz-Smart-Energy-200.html): 2,300 W / 10 A for a resistive load, 0 to 40 °C, no damp rooms, about 40 m indoors
- [The FRITZ!Smart Energy 201's launch](https://basic-tutorials.com/news/fritzsmart-energy-201-is-here-smart-outlet-with-16-a-for-49-euros/): 3,680 W / 16 A, no temperature sensor
- [Home Assistant's FRITZ!SmartHome integration](https://www.home-assistant.io/integrations/fritzbox/): a plug's switch, power, energy, voltage, current and (200) temperature, polled every 30 seconds
- How often the FRITZ!Box refreshes a plug's power, about every two minutes: [openHAB add-ons issue 4711](https://github.com/openhab/openhab-addons/issues/4711) and [Home Assistant community thread 679737](https://community.home-assistant.io/t/679737) (not confirmed for current FRITZ!OS or the 201)

Lamps and the remote (section 18), read on 15 December 2026
- Shelly's [user and safety guide of the Plug M Gen3](https://shelly.ee/wp-content/uploads/2026/03/EN_User-and-safety-guide-Shelly-Plug-M-Gen3-1.pdf) (version 1.0 of 14 November 2025): 3,000 W for a resistive load, 13 A, below 1 W of its own, 2.4 GHz Wi-Fi and Bluetooth 4.2, its meters; and its [API page](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen3/ShellyPlugMG3): `switch:0` with a power meter
- Shelly's [API page of the BLU RC Button 4 ZB](https://shelly-api-docs.shelly.cloud/docs-ble/Devices/BLU_ZB/button4_ZB/) (SBBT-104CUS: object 0x3A per button with its kinds of press, sent for 1.5 seconds; the beacon every 15 minutes, 12 seconds in beacon mode; pairing) and its [knowledge base page](https://kb.shelly.cloud/knowledge-base/shelly-blu-rc-button-4-zb) (CR2032, up to 10 m indoors and 30 m outdoors, four presses for Bluetooth and five for Zigbee pairing, encryption); [the BLU devices' common features](https://shelly-api-docs.shelly.cloud/docs-ble/common) (the encryption key and passkey, set in Shelly's app)
- A [Home Assistant forum thread](https://community.home-assistant.io/t/shelly-blu-rc-button-4-zigbee-mode/978579) (January and February 2026): BTHome on this model from firmware 1.7.4, and four buttons with their kinds of press through the BTHome integration; a user's report, not confirmed
- Home Assistant 2026.12.4 in the installed packages: the Shelly integration (`manifest.json`, `utils.py`, `switch.py`, `sensor.py`; the BLE scanner option in `bluetooth/__init__.py`, `coordinator.py` and `config_flow.py` for the later option of a proxy) with `aioshelly` 14.8.1 (`const.py`: the model S3PL-30110EU); the BTHome integration (`__init__.py`, `config_flow.py`, `event.py`: the event entities, the replay at start, the downgrade repair, the re-authentication) with `bthome-ble` 3.25.0 from its published wheel (`parser.py`, `event.py`: the names it knows, the kinds of press, the packet id, the encryption counter); the event platform's `trigger.py` and the helper `trigger/entity_trigger.py` (`event.received`, never from unavailable or without an earlier state)

## 17. Laundry

Added on 12 December 2026 by the owner's decision, built by work package 55 in December 2026 (`custom_components/cave_laundry`, its guide [docs/laundry.md](laundry.md)).
It follows the sources (section 16) so that no section number before it changes.
The plan named FRITZ! plugs; the owner has not bought the plugs yet and considers a Shelly Plug M Gen3 as well (the lamps' plug, section 18.1).
The rules and the file read any Home Assistant power sensor and switch, so the choice stays open (17.5); 17.1 and 17.2 describe the FRITZ! plug the plan chose, and its two-minute refresh, against which the defaults are set.

The washing machine and the dryer stand on another floor, where nobody hears them finish. The system tells when each is done, from how much power it draws, and changes nothing about how either runs.

### 17.1 Hardware and path

Each machine is plugged into a FRITZ! smart plug that measures power, on a socket on the owner's own meter.
The plug joins the FRITZ!Box over DECT, as the thermostats do, and Home Assistant's FRITZ!SmartHome integration, which the heating uses already, shows its switch and its power, energy and voltage.
No cloud, no new radio, no new integration of Home Assistant.

The owner decided on the FRITZ! plug on 12 December 2026; the machines have no Wi-Fi and no app. Which model:

- **FRITZ!Smart Energy 201** is recommended for both machines. It switches up to 3,680 W (16 A).
- **FRITZ!Smart Energy 200** (formerly FRITZ!DECT 200) switches up to 2,300 W (10 A), given for a resistive load.
  A washing machine that heats water and a condenser or vented dryer can draw more.
  It is enough only where the machine's rating label says clearly less; a heat-pump dryer usually does.
- The 200 is for dry rooms from 0 to 40 °C; for the 201 its maker says indoor use. A damp laundry room is no place for either.
- DECT reaches about 40 m indoors, less through a floor. The FRITZ!Box shows each device's signal; a plug with a weak signal needs a FRITZ! repeater with DECT before it is relied on.
- The Smart Energy 201 is new (November 2026).
  That Home Assistant's integration shows its power and energy is not confirmed here: the checklist confirms it on the real plug, and the 200 is the fallback.

The sources are in section 16, under "Laundry".

### 17.2 What the system can know

The power a machine draws and the plug's total energy, as the FRITZ!Box last measured them.
Home Assistant asks every 30 seconds, but the FRITZ!Box refreshes a plug's power only about every two minutes (reports for older plugs and FRITZ!OS; the checklist measures it on the owner's): one reading can be seen four times, and anything shorter than the refresh can be missed or held for a whole refresh.
Not the program, not the time left, not whether the door was opened or the laundry taken out.
A machine pauses during a program (soaking, a washing machine's pauses between rinses, a dryer's cooling), and a dryer with crease protection turns its drum for a few seconds every few minutes for up to two hours after its program; each looks, for a while, like the end or like a new start.
Switching a plug on and off to force a new reading is ruled out (L1).

### 17.3 Rules

All times count in time, from the readings' changes, never in polls.

- **L1 Never switch.** The system never switches a laundry plug, on or off: a plug switched off stops a machine in the middle of its program.
  No code of the integration, no automation or script of the system's packages and no card of the generated dashboard switches one, and a test says so.
  The plug's switch is hidden in Home Assistant's own dashboards by the rules of section 5.2 for the thermostats.
  The FRITZ!Box can switch a plug by itself as well: the guide switches off, and the checklist confirms off, the plug's timers, its standby switch-off below a power (which would stop a soaking machine), routines, and switching from the FRITZ!App or a voice assistant; it sets each plug to switch on again after a power cut, and says how to lock its button.
- **L2 Running.** A machine is running once its power has been at or above `start_power` for `start_after`.
  A dryer's `start_power` lies above what its crease protection draws, so that a turn after its program is no new run.
- **L3 Done.** A running machine is done when its power has stayed below `stop_power` for `stop_after`.
  Once a run has lasted `min_run`, a reading above `stop_power` that lasts at most `ignore_short` does not end that waiting: a program's pauses and the crease protection's turns do not count.
  `stop_power` lies above what the machine draws in standby, with its display on or a delayed start set; `stop_after` is longer than the machine's longest pause, and the guide says that a longer one makes the notification later.
  A run that ends before `min_run` is no run: no notification, but see L15.
- **L4 Tell once.** When a machine is done, one notification says so, with how long it ran and the energy it used ("The washing machine is done: 1 h 42 min, 0.9 kWh"), and a button "Emptied".
  A reminder repeats it every `remind_after` until someone presses "Emptied", at most three times; without `remind_after`, none.
  A done machine becomes idle when "Emptied" is pressed (on the notification or the dashboard), when its next run starts, or after 12 hours.
  With `off_power` (17.4), a done or stopped machine that is switched off is idle too, exactly as "Emptied" does it: its power has been below `off_power` for two refreshes, after a reading at or above it since the run was told done or stopped (the reading held at that moment counts).
  One that draws less from that moment on stays done, since nobody has been there; an unknown reading counts as neither.
  The text holds no time of day.
  Where the file names a price entity (17.4), a run that ended also says what it cost ("1 h 12 min, 0.8 kWh, 0.29 €", K13 to K15).
  The message, its button and its title are in the setting's language (4.5).
  With `recipients` in `laundry.yaml` (17.4), each of those phones gets it once, instead of the one in the helper; "Emptied" on any of them empties the machine for all, and whenever a done or stopped machine becomes idle or starts again, the message goes from each of those phones (17.4).
- **L5 No guessing.** While a plug's power is unknown (the plug unavailable, DECT lost), nothing starts or ends.
  A machine that was running stays running; once the power reads again, L3 counts from then.
  A plug that stays unavailable is reported like every device that matters (section 6), since the system relies on it.
  An energy counter that goes down (the plug reset or paired again) gives an unknown energy for that run, never a negative one.
- **L6 Stopped is not done.** A run during which the plug's switch was off, or during which the plug was unavailable for longer than a refresh, does not end as done: it ends as `stopped`, and the notification says that the machine may have stopped before its program ended, and why (the plug was switched off; the plug could not be reached from one time to another).
  The system cannot tell a power cut from a lost DECT link, so it says so rather than guess.
- **L7 Restarts.** A machine's state, the start of its run, the energy reading at that start and whether a done or stopped machine has been at or above `off_power` since (L4) survive a restart of Home Assistant; L3's waiting and L4's two refreshes start again after a restart.
- **Y6 Every run that ended** (work package 84), done or stopped, is recorded once and never removed: the machine, the moment it finished, which gives its local day and tells it from every other run, its minutes, kWh and euros, each of the last two missing where not known.
  The last run of each machine, which the laundry's state holds anyway, is added at a start if it is missing.
  A run shorter than `min_run` is none (L3), also one that L15 tells.
- **L8 The plug's limit.** Each plug has its limit (`max_power`, from its model).
  A machine whose power stays above the limit for two refreshes raises a problem: the plug is overloaded and should be replaced by one that carries it.
  The system does not switch it off (L1).
- **L15 A short run** (work package 96; only with a dryer's `tell_short_run`, 17.4).
  A dryer with a moisture sensor ends after a few minutes, without any crease protection, when the laundry is dry already, typically when somebody starts it again after a run to be sure; a dryer that broke off looks the same.
  So a run that ends before `min_run`, while the dryer is still switched on, is told once and never as broken off.
  Begun at most 1 hour after the end of a run of this machine that was done (not stopped): "the laundry is probably dry already".
  Otherwise: either it is dry, or it stopped, check the door, the water container and the lint filter.
  The end of the last done run is stored (L7); a later run that was not done forgets it.
  It stays no run (L3): the machine is idle, nothing in the list (Y6), no price, no care (L9), no button.
  The message goes to the recipients and the TV as "done" does, and goes at the machine's next run or 12 hours after it was sent.
  Nothing is said when somebody switched it off (the plug's switch was off during the run or is off now, or the power is below `off_power` when the message is due), when the plug was away for long (L6), or when the moment it stood still may have been missed: after an unknown reading or a restart of Home Assistant, until the dryer is heard drawing `start_power` again.
  A dryer that starts again before the message is due is a run that goes on: its waiting begins anew (L3).
- **L9 What a run is** (work package 93, care by use; a machine's `care`, 17.4).
  Every run of Y6, done or stopped: a run cut short has used the machine too.
  The count is the number of the machine's runs with `since` < finished <= now; a run dated ahead of the clock does not count.
  So a run under way at "Done" belongs to the new count, and one that had finished but was not told yet belongs to the old one.
  Two programs closer together than `stop_after` are one run, as everywhere.
- **L10 What an hour is** is the cooling's and stands with C13 (section 14.3).
- **L11 Told by use, not by the day.** A care is due from the moment the count reaches the number until "Done".
  With `told`, the count it was last told at, it is told when count >= number and (`told` is empty, or `told` < number, or count >= `told` + number): with 30, at 30 and at 60; one that waited for the morning and was told at 31 comes next at 61; a changed number is judged by the same rule.
  Only from 08:00 until before 21:00 local time; due outside, it is told at the next 08:00 with the count of that moment, if it is still due.
  Nothing before Home Assistant has started.
  `told` is stored before the message is sent, so a restart repeats nothing; a stop between the two loses that message, and the sensor and the start view still show the care as due.
- **L12 The message** goes the way the integration's others go (the laundry's `recipients` or the helper's phone; the cooling's to the helper's phone), with the button "Done", not on the TV (F14).
  It replaces nothing and does not touch "is done"; it holds no date and no time.
- **L13 "Done"** is said by the button on the dashboard or on the message, by everybody who sees one of them.
  It begins the count at zero, also before the care is due, ends the sensor and removes the message.
  The phone's action is `CAVE_LAUNDRY_CARE:<machine>|<id>|<since>` or `CAVE_COOLING_CARE:<room>|<id>|<since>`, `<since>` in whole seconds: it acts only on the count it was sent for, and only once a message was sent for it, so a second phone's press or an old message does nothing.
- **L14 What is kept.** Each integration has a store of its own, `.storage/cave_laundry.care` and `.storage/cave_cooling.care`, version 1, read as every stored state is (section 11): per entry `since` and `told`, for the cooling also its seconds (L10).
  A `told` above the count is forgotten.
  A new entry begins at zero at the first start with it; runs from before are not counted.
  Another number or `task` keeps the count; another `id` is a new entry at zero.
  Entries missing from the file are written back unchanged, so one taken out and put back goes on: the laundry counts the runs in between, the cooling not its hours.
  No count of runs is kept beside the list of runs: a run that ended while the clock was ahead can be listed twice (Y6) and is then counted twice at most once, and runs the list has lost are missing.
  A `since` ahead of the clock at a start counts as now.
  The cooling writes its seconds at least every 15 minutes while the unit is on, when it goes off, at "Done" and at a stop.
  A home without `care` has no such store.
  It only tells: no machine and no unit is switched, held or slowed because care is due (L1, C2), and no other rule reads these entities.

Laundry times tell when someone is at home.
They stay on the server as every reading does, and nothing about them goes into the repository (section 10): recorded test cycles hold seconds from their start only, no date and no time of day.

### 17.4 Configuration and entities

Laundry is optional: a home without its file has none of it, no entity, no card and no notification. This section is a contract, like sections 13.5 and 14.5.

**The file** is `cave/laundry.yaml` in the state directory, applied as `cave/.applied/laundry.yaml` (sections 4.2 and 4.5), version 1, validated by `./cave apply` with each error named by its field (`machines[<i>].<key>`), and checked again by the update's pre-check and by `cave restore`.
Durations are `"HH:MM:SS"`, `"HH:MM"` or seconds; powers are watts.
Its keys:

| Key | Meaning |
|---|---|
| `version` | Required, `1`. |
| `refresh` | Optional, how often the plug's power reading changes at most (default `"00:02:00"`, a FRITZ!Box's; about 10 seconds for a plug on Wi-Fi that reports at once, such as a Shelly; 5 seconds to 10 minutes). L8's "two refreshes" count it, and L6's "longer than a refresh" with at least two minutes: a plug on Wi-Fi loses its link now and then for a minute or so, which hides no program's end. The defaults of `stop_after` and `ignore_short` are derived from it (below). |
| `machines` | Required, a list of at least one machine. |
| `price_entity` | Optional (work package 77): a `sensor`, `number` or `input_number` with the unit EUR/kWh (or €/kWh). The system's own entities are refused, with one exception, only for this key: `sensor.cave_costs_electricity_price` (15.9). A run that ended, done or stopped, is priced once at its end (K14), rounded half up to cents, and has the attribute `euros`, or `not_priced` with the reason; the message and the card name the euros. |
| `recipients` | Optional: a list of notify actions such as `notify.mobile_app_<phone>`, each once. Absent or empty, the message goes where every other one goes (the helper's phone, section 6); given, it goes to these instead. Done, stopped, reminder and overload go to each once; the persistent notification shows once; a recipient that fails does not keep the message from the others. |
| `id` | Required: lower-case letters, digits and underscores, starting with a letter, at most 40 characters; unique. The end of the machine's entity IDs. |
| `name` | Required: the machine's name, in its notifications and on the card. |
| `kind` | `washing_machine` or `dryer`, which sets the defaults below; optional when the `id` is one of the two. |
| `power` | Required: the plug's power sensor (a `sensor`, in W, kW or mW), of any make. |
| `energy` | Optional: the plug's energy counter (a `sensor`, in kWh, Wh or MWh); without it the energy of a run is unknown. |
| `switch` | Optional: the plug's switch (a `switch`), read only, for L6, and hidden in Home Assistant's own dashboards (L1). |
| `max_power` | Required: the most the plug carries, in W, above 100 and at most 3680 (2300 for a plug of 10 A, 3680 for one of 16 A), for L8. |
| `start_power`, `start_after` | L2. Defaults: a washing machine 10 W for `"00:01:00"`, a dryer 300 W for `"00:01:00"`. `start_power` lies above `stop_power` and below `max_power`; `start_after` 1 second to 30 minutes. |
| `stop_power`, `stop_after` | L3. `stop_power` defaults to 5 W. `stop_after` defaults, from `refresh`: a washing machine the longer of 10 minutes and 4 min 30 s plus `refresh` plus its `ignore_short` (a pause of four minutes as it is seen); a dryer the longer of 5 minutes and its `ignore_short` plus 2 minutes. With the default refresh: 10 and 5 minutes. 1 minute to 2 hours. |
| `min_run` | L3, default `"00:10:00"`; 1 minute to 6 hours. |
| `ignore_short` | L3, shorter than `stop_after`. Defaults, from `refresh`: a washing machine half a refresh (at least a second), shorter than one held reading, so that every drum turn the plug shows ends the waiting, also a turn of 10 seconds with a fast plug; a dryer a refresh plus a minute, which covers one turn of its crease protection held for a refresh. With the default refresh: 1 and 3 minutes; with `refresh: 10`, 5 and 70 seconds. |
| `remind_after` | L4, optional (no reminder without it); 5 minutes to 12 hours. |
| `off_power` | L4, optional, in W, no default: above 0 and below `stop_power`. Below it a done or stopped machine counts as switched off; without it, switching the machine off changes nothing. |
| `tell_short_run` | Optional, `true` or `false`, a dryer's only (refused for a washing machine): L15. Absent or `false`, not. With it, `start_after` must be longer than `refresh` (else refused: a turn held by a slow plug would count as a run), and `start_power` should lie above the peak of the dryer's crease protection turns, which the file cannot check. An older release does not know the key and refuses the whole file. |
| `care` | Optional, per machine (L9 to L14): a list of 1 to 5 entries, each with `id` (lower-case letters, digits and single underscores, beginning with a letter and not ending with an underscore, at most 30 characters, unique in the machine), `task` (printable, at most 60 characters, a full stop at its end dropped) and `every_runs` (a whole number from 2 to 1000). Without it the machine has nothing of care. An older release does not know the key and refuses the whole file. |

No other key is accepted.
The entities are none of the system's own (`<domain>.cave_...`, but for the one of `price_entity` above), and no entity is named twice.
The defaults are set from the simulated cycles (`sim/cave_sim/fritz/cycles.py`), seen through a two-minute refresh and through a fast plug's; the guide shows how to adjust them from the first real cycle.

In L3, a rise that is under way when the waiting reaches `stop_after` and is not yet longer than `ignore_short` holds the end back only while it is at or above `start_power`, which L2 counts as a machine running: the end then waits until the rise is over or has lasted longer than `ignore_short`.
A dryer's crease protection lies below `start_power` and holds nothing back; a washing machine going on after a pause shorter than `stop_after` is not taken for its end.

**The entities**, per machine:

| Entity | Meaning |
|---|---|
| `sensor.cave_laundry_<id>` | `idle`, `running`, `done` or `stopped`; unknown while the machine is idle and its power is unknown. Attributes: `power` (W, as last read), `started`, `finished`, `duration` (minutes), `energy` (kWh, unknown when the counter went down or could not be read) of the current or last run, `since` (when the state began, as far as it is known) and, for a stopped run, `reason` (`switched_off` or `unreachable`); with a price entity, `euros` or `not_priced` of a run that ended. |
| `button.cave_laundry_<id>_emptied` | "Emptied": a done or stopped machine becomes idle and its notification is removed from Home Assistant's UI (L4). With `recipients`, the copy on each of their phones is removed too; without, it stays, and its button then does nothing, since it belongs to a run that is no longer the last. |
| `binary_sensor.cave_laundry_<id>_problem` | L8: on while the plug has carried more than `max_power` for two refreshes, until it has carried at most that for two refreshes; attribute `messages`. |
| `binary_sensor.cave_laundry_<id>_care_<entry>` | Only with `care`: on while the care is due (L11). No device class; named by the task. Attributes `count`, `every`, `unit` (`runs`), `since`. |
| `button.cave_laundry_<id>_care_<entry>_done` | "Done: `<task>`" (L13). |

Each machine is a device of its own.
The action `cave_laundry.reload` reads the applied copy again (`./cave apply` calls it); a copy that reads the same as the running configuration changes nothing, and a reload keeps each machine's state (L7).
The state lives in `.storage/cave_laundry`, the counts of care (L14) in `.storage/cave_laundry.care`.

**The month in numbers** (work package 84): the action `cave_laundry.month`, open to every user, changes nothing and answers, per machine and per range of Y8, the runs, their kWh and euros with how many of the runs have them (section 5.8).
A run is of the local day it finished; runs count from `since`; no time of a run is given.

**The list of runs** (Y6) lives in a store of its own, `.storage/cave_laundry.runs`: `since`, the local date the list began, and `runs`, one line per run in the order recorded, `machine,finished,minutes,kwh,euros`: `finished` in whole seconds since the Unix epoch, `kwh` to three decimals and `euros` to two, each empty where not known.
The machine's state is written before the list.
A part that cannot be read is set aside as every stored state is (section 11).

**The notifications** go through `script.cave_notify`, once or once per `recipients`, in the setting's language (4.5; the English words follow), with the title "Laundry" and the id `cave_laundry_<id>` (the overload `cave_laundry_<id>_overload`).
The messages and their removal wait for each other, in the order the rules asked for them: each call of a script is given 20 seconds, then the next message has its turn, and a message that no call brought is shown in the UI.
The button "Done" of a care (L12, L13) is the phone action `CAVE_LAUNDRY_CARE:<machine>|<id>|<since>`.
With `recipients`, each copy has the notification's id as its `tag` (section 6), so the next one of that id replaces it, and when a done or stopped machine becomes idle ("Emptied", switched off, the 12 hours) or starts its next run, `script.cave_notify_clear` is called with the tag once per recipient (`notify_service`), after Home Assistant has started and after any message still going out; a recipient that fails does not keep it from the others.
The overload's message is not removed.
Without `recipients` no tag is given and nothing is cleared.
The app may need to have been used recently to remove a notification (section 16).
A machine done: "`<name>` is done: 1 h 42 min, 0.9 kWh." ("energy not known" without one), with the button "Emptied" as the action `CAVE_LAUNDRY_EMPTIED:<id>|<end>`, `<end>` being the moment the run ended in whole seconds since the Unix epoch, which empties only that run; a reminder begins with "Reminder:".
A machine stopped: that it may have stopped before its program ended, because its plug was switched off during the run, or because its plug could not be reached from one time of day to another, and how long it ran.
Each of those carries "Emptied" and is shown on the TV.
A short run (L15), without a button, also on the TV: "`<name>` ended after 8 min: the laundry is probably dry already." or "`<name>` ended after 8 min.
Either the laundry is dry already, or it stopped: check the door, the water container and the lint filter."; it goes, at the next run or after 12 hours, as the others do.
A due care (L11) is told once per recipient as `cave_laundry_<id>_care_<entry>` with the title "Laundry": "`<name>` has run 30 times since this count began.
`<task>`.", with the button "Done" (L13).
The notification package's "Heating problem" leaves the problem sensors of `cave_laundry` out; a plug that stays unavailable is reported as "Device unavailable" like every device that matters (section 6).

### 17.5 What the owner still decides

1. The plug model for each machine, from its rating label (17.1): a FRITZ!Smart Energy 200 or 201, or a Shelly Plug M Gen3 (13 A, 3,000 W for a resistive load), not chosen yet; the plug's rating must exceed the machine's rated power.
2. Whether a reminder repeats, and how often (L4).
3. Whether each plug's button is locked (L1).

## 18. Lamps and the remote

Added on 15 December 2026 by the owner's decisions of that day.
Work package 64 built the lamps and work package 65 the remote.
Work package 66 added rule B9 after the owner decided on 20 December 2026 that a lamp can be switched on at dusk while someone is home, and off at a set time.
It follows laundry (section 17) so that no section number before it changes.

Two lamps, one in the living room and one in the winter garden, are switched from the dashboard and the phone app.
When nobody is home, the system switches them off.
A lamp the file asks for goes on at dusk while someone is home, and off at a set time.
A four-button remote, used by a second person in the household, switches them too.

### 18.1 Hardware and path

- **Shelly Plug M Gen3** (S3PL-30110EU), two, one per lamp.
  A plug with a Schuko socket that switches up to 3,000 W for a resistive load (13 A) and measures power, energy, voltage, current and its own temperature; 2.4 GHz Wi-Fi and Bluetooth 4.2; below 1 W of its own.
  It joins the home Wi-Fi and is reached by Home Assistant's own Shelly integration on the home network, as the garage door's Shelly 1 Gen4 is (section 13.1).
  It is set up on its own web page in the same way: the home Wi-Fi, a fixed address in the FRITZ!Box, a password, and its cloud and its access point off.
  The owner's two plugs, set up on 17 December 2026, came with firmware 2.1.99 (one took 2.2.0 at the second run; the other got no update information while Shelly's update server timed out, and was still on 2.1.99), Matter and control over Bluetooth on, and the action on power-on `off`; the guide (`docs/lamps.md`) switches them off and sets "restore last" (B2).
  `aioshelly` 14.8.1, which the pinned Home Assistant 2026.12.4 requires and `make versions` already checks, knows the model as "Shelly Plug M Gen3", generation 3, supported.
  Home Assistant then shows its switch with its power, energy, voltage, current and temperature (a `light` instead of the switch, if the plug's consumption type is set to lights on the device).
  Nothing changes in `compose.yaml`, in the provisioning or in the server's Bluetooth.
- **Shelly BLU RC Button 4 ZB** (SBBT-104CUS), one: four buttons on a CR2032, with Bluetooth LE and Zigbee on one chip.
  The home has no Zigbee coordinator, so it is used over Bluetooth.
  When a button is pressed it sends a BTHome advertisement: object 0x3A per button, with one, two or three short presses, one, two or three long presses, or hold.
  A beacon with its battery (0x01) and firmware goes out every 15 minutes, or every 12 seconds in its beacon mode.
  Four presses start its Bluetooth pairing; its Zigbee commissioning starts only at five.
  It is received by the server's own Bluetooth (work package 36), through Home Assistant's own Bluetooth and BTHome integrations: no new integration and no cloud.
  `bthome-ble` 3.25.0, which the BTHome integration requires, names the older BLU RC Button 4 (SBBT-004CUS) but not this model.
  It decodes the model's objects all the same; the owner's remote was discovered as "BTHome sensor" followed by four characters of its address.
  A Home Assistant forum thread (February 2026, not Shelly's documentation) says that BTHome came to this model with its firmware 1.7.4; the owner's remote came with firmware 1.2.13 and sent BTHome with it (seen on 17 December 2026); the checklist reads the firmware in Shelly's app.
  The beacon carries the firmware (objects 0xF1 and 0xF2), and `bthome-ble` reads it, but Home Assistant's BTHome integration writes the device's version only at a press, from that packet, which carries none: the device shows "BTHome BLE v2 (encrypted)" (work package 65's device tests).
  Shelly's app, which needs a Shelly account, switches the remote's encryption on but does not show the key; Shelly's separate app "Shelly BLE Debug" shows it (`docs/bluetooth-sensors.md`).

The sources are in section 16, under "Lamps and the remote".

### 18.2 What the system can know

**A lamp:** whether its plug's relay is on, and the power it draws, as the plug reports them over its connection to Home Assistant.
Nothing while the plug is off the Wi-Fi or without power.
Not whether the bulb works, other than by its power.

**The remote:** that a button was pressed, which one and how. The event entity of each button gets the kind of press as its `event_type`; the battery comes from the beacon.
- Home Assistant's BTHome integration creates one event entity per button (`event.<device>_button_1` to `_4`) at the first press of that button, with that press as its first state.
  It keeps the entity available whatever the device's state.
  It fires nothing for a packet replayed from before its start or already processed (`event.py`, `__init__.py` at 2026.12.4).
- It cannot know who pressed, whether the press was meant, or anything of a press the server did not hear. The remote sends each event once, for 1.5 seconds, and is not told whether it arrived.
- Shelly does not document whether its advertisements carry BTHome's sleepy flag.
  If they do, Home Assistant never shows the remote unavailable (section 5.10 explains it for the window contact).
  The checklist finds out which it is.

### 18.3 Rules

- **B1 A lamp is its plug.** The system keeps no state of its own about a lamp.
  It switches the plug from the state Home Assistant has of it.
  A plug that is unavailable is not switched, and the automation's trace says why.
  The system switches a lamp by itself only under B3, which only switches off, under B9, which switches a lamp with `dusk` on while someone is home, and under B17 to B20, which switch a lamp with `lived_in` on and off during a holiday while nobody is home, and under F13 (section 23), which switches one lamp off while a film plays and on again; only B9, B18 and F13 switch a lamp on, and F13 only a lamp that it switched off itself and only while somebody is home.
  Other schedules are later options (18.5).
- **B2 The plugs do nothing of their own, and restore their last state.** Each plug is set up as the garage door's Shelly is, without that door's safety rules: cloud and access point off, a password, no schedule, timer, script or action on the device, control over Bluetooth and over Matter off.
  One exception, by the owner's decision of 24 December 2026: one plug may run `shelly/server-silent.js` (work package 99, [server-silent.md](server-silent.md)), which asks the server whether Home Assistant answers and sends a message when it does not; it holds no call that switches the plug or changes a setting.
  After a power cut each plug restores the state it had: the setting is its switch's `initial_state`, "restore last", on its web page, without a delay before it (the Switch component's `power_restore_delay_enable` off: with a delay the plug would come back off and switch on afterwards, which the second part of B3 does not see as a lamp coming back on).
  Home Assistant shows none of these settings, so the guide sets them and the checklist checks them on the table: the lamp on, the plug pulled and put back, and the lamp on again; the same with the lamp off.
- **B3 All lamps off when nobody is home.** Every lamp with `off_when_away` (true unless the file says otherwise) is switched off once each time the home becomes away.
  The home becomes away when one of these changes:
  - `binary_sensor.cave_home_occupied` from `on` to `off`, the heating's presence after its away delay (section 5.2, as the cooling reads it in C7);
  - `select.cave_home_mode` to `away` from `auto` or `off`, for instance by "Leaving now" (the occupancy sensor does not follow the home mode);
  - `sensor.cave_holiday` to `holiday` (section 5.11, H6), only while `holiday` is configured, since the sensor exists only then.

  The rule acts on these changes only, as the running system sees them. Nothing happens for:
  - a change from or to `unavailable` or `unknown`;
  - a state of these three entities restored or first set at a start of Home Assistant;
  - an occupancy sensor that the heating holds at home because a presence entity has been unavailable (section 5.4).

  A home without `presence` always counts as occupied, so there only the home mode and the holiday switch the lamps off.
  Coming home switches nothing on under this rule; B9 does, for a lamp with `dusk`, in its evening.

  **The home is away** while `binary_sensor.cave_home_occupied` is `off`, or the home mode is `away`, or `sensor.cave_holiday` is `holiday`.
  The holiday's warm-up (`warmup`) does not count, and an occupancy sensor that is `unavailable` or `unknown` counts as home, as in C7.

  While the home is away, one more case is acted on: a lamp whose plug comes back from `unavailable` and is on is switched off as soon as it is available.
  This covers a lamp that was unavailable at the change, and one whose plug's power returned and "restore last" turned it on.

  It also covers a lamp that a person switched on by hand while the home is away, once its plug drops and comes back.
  That happens on a Wi-Fi drop, and at any restart of Home Assistant, the nightly update's included, when the Shelly entry loads after the automations.
  The system keeps no state of its own about a lamp (B1), so it cannot tell such a lamp from one that power brought back on.
  The owner accepted this on 15 December 2026. Otherwise a lamp switched on by hand while the home is away is left on.

  A lamp in a room with `follows_away: false` (section 5.1) is left alone, as that room's heating is.
  The rule depends on the entities of contract section 5.2 and section 5.11; it is part of the lamps' generated automations, and `cave_heating` does not change.
- **B4 The remote does only what the file maps, from a closed set.** A press does what the configuration maps to that button and kind, and nothing else.
  For now the one kind of action is toggling a lamp of the file.
  The configuration may leave out buttons and kinds, and the owner's maps only buttons 1 and 2 (18.4).
  The validator refuses every other action; later kinds would be added to this rule one by one.
  Nothing reachable from a button moves the garage door or changes the home mode; nothing switches the cooling or the heating as long as each lamp's `entity` is a lamp's plug, since the validator takes any `switch` or `light` that is not the system's own.
- **B5 One press, one action, at the time of the press.**
  - **Duplicates:** `bthome-ble` drops a packet whose packet id it has just seen (within 4 seconds), so a repeated packet acts once.
  - **Nothing acts later:** not a start or reload of Home Assistant, not a reload of the automations, not a state restored at a start, not a packet replayed from Home Assistant's Bluetooth history.
    Home Assistant's trigger `event.received` with the kind of press fires on a new event only.
    It never fires on a change from unavailable, and never without an earlier state (`helpers/trigger/entity_trigger.py` at 2026.12.4).
  - **The first press of each button acts not at all,** because it creates the entity.
    So the guide says to press each button once after pairing, and only then to write the mapping, with the entity IDs Home Assistant then shows.
    The entity's first state alone would fire nothing, but Home Assistant's BTHome integration writes that press to the new entity a second time, in the same call and a millisecond later, which `event.received` takes for a new event (work package 65 found it in its device tests).
    So each generated automation's first condition lets a press act only if Home Assistant wrote it at least 0.1 seconds before or after the button's last event of any kind, by the states' `last_changed`; no button reports two presses so close together.
    The entity's state itself is no measure: Home Assistant makes it rise by at least a millisecond with every event, also after the server's clock was set back.
  - **Each generated automation has a stable `id`,** made from its button and kind, so that its traces are kept, and the mode `queued`, so that a second press during the first's action is carried out after it and not dropped.
    The first waits until the plug reports the lamp's new state, at most 5 seconds, so that the second toggles from that state and not from the one before.
- **B6 The remote is encrypted.** The owner decided this on 15 December 2026.
  - **The key:** it is set once with Shelly's app over Bluetooth.
    It is entered in Home Assistant's BTHome entry when the remote is added, and Home Assistant keeps it there and in the backups.
    The owner keeps a copy in his password manager.
    It never goes into the repository.
  - **A lost key:** if the copy is lost, Home Assistant and the backups still hold it.
    If the remote is given a new key, Home Assistant cannot decrypt its advertisements and starts BTHome's re-authentication by itself; the new key is entered there.
    The entry, its event entities and the mapping stay as they were.
  - **What a known key protects:**
    - `bthome-ble` ignores a plain advertisement from that address, and Home Assistant raises its repair "encryption removed".
    - It refuses an advertisement whose counter is lower than the last one it saw in the same run.
      It accepts any counter below 100, because a remote whose battery was changed starts counting again.
      The last counter is held in memory only.
    - So after a start of Home Assistant, recorded presses can be replayed in the order they were sent, until the remote's next own packet raises the counter.
      A recorded packet with a counter below 100 is never refused.

    B4 bounds what such a press can do: switch a lamp.
- **B7 What the buttons mean is told where the remote is used.** The mapping is in the configuration and, in words ("Button 1: living room lamp"), under the lamps' tiles on the dashboard.
  That way the second person and the owner read the same thing.
- **B8 Lamps and presses are presence data.** When a lamp is switched and when a button is pressed tell when someone is at home, and B3 and B9 make the lamps follow the home's presence.
  All of it stays on the server, as every reading does (section 10): in the recorder, the logbook, the automations' traces and the backups.
  Nothing of it goes into the repository.
  Tests run on invented times, invented addresses and keys made for the test.
- **B9 A lamp on at dusk while someone is home, off at a set time.** The owner decided on 20 December 2026 that a lamp can be switched on at dusk while someone is home, and off at a set time.
  It applies only to a lamp with the key `dusk` (18.4), which gives the dusk moment as minutes from sunset and the off time.
  - **The evening** runs from the dusk moment to the off time.
    An off time from 12:00 on is the same evening; one before 12:00 is after midnight, in the night that follows, so the evening runs past midnight.
    If the dusk moment falls after a same-evening off time (a late summer sunset), the lamp is not switched on that day.
  - **Someone is home** while `binary_sensor.cave_home_occupied` is `on`, the home mode is `auto` or `off`, and, while `holiday` is configured, `sensor.cave_holiday` is not `holiday`: not the opposite of B3's away, but stricter, since a lamp goes on here.
    An entity that is `unavailable` or `unknown` switches nothing on.
    A home without `presence` always counts as occupied (B3), so there the occupancy sensor is not read, there is no arrival, and only the home mode and the holiday keep the lamp off at dusk.
  - **Three edges act, and nothing else:**
    - **the dusk moment**, sunset plus the minutes, computed by Home Assistant for the home's location in its settings (18.4): the lamp goes on if someone is home, the evening has not ended, and the lamp is `off`, which also means that its plug is available (B1);
    - **an arrival**, `binary_sensor.cave_home_occupied` from `off` to `on`, during the evening: the lamp goes on under the same conditions;
      While guest mode is configured, the arrival of the dusk rule also needs its helper not to be `on`: switching guest mode on is no arrival (section 5.19, G7).
    - **the off time:** the lamp goes off if it is `on`, whether or not B9 switched it on.
  - **A hand change holds until the next edge.** A lamp switched off after dusk stays off for the evening, unless someone comes home; one switched on after the off time stays on until the next off time.
    The system keeps no state of its own (B1): it never puts a lamp back.
  - **Nothing acts later:** not a start or restart of Home Assistant, not a reload of the automations, not a reload of `cave_heating`, not a state restored at a start.
    Home Assistant's `sun` and `time` triggers fire only when their moment comes while Home Assistant runs, and are armed afresh for the next one at a start or reload.
    The arrival's trigger names the state it comes from, so the occupancy sensor's first state at a start, and a change from `unavailable`, are no arrival.
    The other side of it: an edge that falls while Home Assistant is stopped, an update's restart among them, is not made up afterwards; the lamp is then switched by hand, or by the next edge.
  - **B3 wins:** when the home becomes away, B3 switches the lamp off as every other lamp it switches, and while the home is away no edge of B9 switches it on.
    A lamp that B3 leaves out, one with `off_when_away: false` and one in a room with `follows_away: false`, is still switched on only while someone is home, the whole home's presence.
  - **Clock changes:** the `time` trigger follows the local wall clock.
    An off time in the hour skipped on the night the clocks go forward does not exist that night, and Home Assistant fires it the next day, so the lamp stays on a day longer.
    One in the hour repeated in autumn may fire twice, which switches off a lamp that is already off: nothing.
  - The dusk moment is at most three hours from sunset.
    Where it would fall after midnight (a large offset after sunset in a northern summer), Home Assistant's `sun` condition sees no evening that day, and an arrival after midnight and before the off time switches the lamp on even before that dusk moment.
    Neither happens with an offset of up to an hour in Germany.
- **B10 Off, and only lamps.** "Everything off" and "Good night" call `turn_off` of the lamps' own domain, for the lamps of the file, and nothing else: no heating, no cooling, no garage door.
  They never switch anything on.
  The TV's own automation (section 23, F1) starts on the same buttons and switches only the TV off.
  A machine's plug is no lamp (L1): the lamps' validator is given the `laundry.yaml` applied with them and refuses a lamp that is a machine's `switch`.
  A laundry file that leaves `switch` out hides such a mistake, so the lamps' guide warns of it.
- **B11 Only a lamp that is on is switched.** One whose plug is unavailable is left alone, and is not switched off later by surprise, except by rule B3.
- **B12 Only a press acts.** A start, a reload and a restored state of the button's helper do nothing. The first press of all does.
- **B13 What is on is told as it is.** The line names the lamps that are on, those of `stays_on` marked as such, and those that cannot be reached.
  It needs no memory of a press, so it is right before one too.
- **B14 The windows are told as known.** One source decides for each room, as in W13: the first of its contacts, its guess and its detection that has a value; a silent one falls through to the next, and they are never combined (section 5.2).
  A window open by its contact is named as open; one from a thermostat's detection or a guess as "maybe open", because both are often wrong (W4).
  The line never says that all windows are closed: it says "no open window known", and, when not every room is watched, how many of the rooms are.
- **B15 It holds no state.** "Good night" does not change the home mode, the heating's schedule or the dusk rule: a lamp with `dusk` can come on again by B9, at dusk after an early "Good night" or when somebody comes home later in the evening.
- **B16 No message.** Nothing is sent to a phone, because another person may be asleep.
- **B17 When a lamp of the lived-in look may go on** (work package 80, only a lamp with `lived_in`, 18.4).
  Only while `sensor.cave_holiday` is `holiday` or `warmup`, `binary_sensor.cave_home_occupied` is `off` and the helper "Holiday lamps paused" (`input_boolean.cave_lived_in_pause`) is `off`; any other value, also a missing one, switches nothing on.
  The home mode is not read.
- **B18 The dice.** Once a minute, in the lamp's **evening** (from sunset plus `minutes_from_sunset` to `off_at`), while B17 holds and the lamp is `on` or `off`, a draw among the automation's conditions switches it: a lamp that is on goes off with one chance in 90 until 40 minutes before `off_at` and from then on with one in the minutes left; one that is off goes on with one chance in 20, never in those last 40 minutes.
  A minute whose conditions fail writes no state, event or logbook line.
  So a lamp goes on some 20 minutes after its evening begins, goes off for good at a random moment of the last 40, and is certainly off at `off_at`.
- **B19 The ends.** A second automation switches off a lamp that is `on`.
  While holiday or presence is missing, `unavailable` or `unknown`, the edges that still switch off, once, are `off_at`, the pause and the start after its wait; the holiday's end needs presence `off`, and the repeat every minute a holiday known to be in effect.
  The holiday is over only as `off` or `planned`.

  | Trigger | The lamp goes off if |
  |---|---|
  | `off_at` | the holiday is not over; or presence is not `on`; or the lamp has been on since before the holiday sensor's last change, as one the dice lit is once the holiday is over (an arrival in the warm-up ends it). The system keeps nothing of its own: after a restart of Home Assistant both changes are new, in no set order |
  | every minute | the time is from `off_at` to 06:00, the holiday is `holiday` or `warmup` and presence is not `on` |
  | the holiday from `holiday` or `warmup` to `off` or `planned`, for 5 seconds | presence is `off` |
  | the pause from `off` to `on` | the holiday is not over and presence is not `on` |
  | the start of Home Assistant | after a wait of at most 5 minutes for the lamp and presence each to be `on` or `off`: the lamp is on, presence is not `on` and it is not the lamp's evening |

  The 5 seconds: an arrival in the warm-up also ends the holiday (H5), and the entities are written one after the other.
  **An arrival does nothing to a lamp:** one that is off stays off unless B9 switches it on.
- **B20 Never on outside the evening,** whatever happens: only B18 switches a lamp of the look on, and its conditions include the evening.
  A plug that comes back on by "restore last" (B2) is switched off by B3 as before.
- **B21 The camera** (20.3, C4 and C5).
  A camera may take the change of light for a movement.
  It is told all the same, and if a lamp with `lived_in` changed in the 60 seconds before the movement, the message ends with "A lamp was switched shortly before."
  ("Kurz davor wurde eine Lampe geschaltet."), has a tag and `notification_id` of its own, `cave_camera_motion_<camera id>-lamp`, and does not begin the quiet time.
- **B22 What stays private.** The look sends no other message and logs nothing itself.
  The repository, a commit and a pull request hold invented examples only, and nothing about when the look is needed or was tried.

### 18.4 Configuration and where the behaviour lives

Work package 64 decided the names of the lamps' part, and work package 65 those of the remote.
The file with its keys `version`, `lamps`, `good_night` (work package 76) and `remote`, the directory of the generated automations and their ids are a contract like sections 13.5 and 14.5, and sections 4.2, 4.4 and 4.5 name them.

**The file** is `cave/lamps.yaml` in the state directory, optional.
It is applied as the cooling's is: validated by `./cave apply` against the `heating.yaml` it is applied with, and in a home with a garage door against its `garage.yaml`, with each error named by its field, and nothing changed while it is invalid.
It is checked again by the update's pre-check and by `cave restore`.
`cave_heating` never reads it, so nothing in it can make the heating refuse its own copy.
The validator is `tools/lamps.py`, beside the generator, which reads the file with the same code (section 4.5).
Its keys:

| Key | Meaning |
|---|---|
| `version` | `1`, required; another number is refused. |
| `lamps` | Required; a list, which may be empty. Per lamp: `id` (a lower-case ASCII slug, unique in the file), `name` (a non-empty text, shown on the tile), `entity` (the plug's `switch`, or its `light`; no entity of the system's own, `<domain>.cave_...`, no entity named by two lamps, and in a home with a garage door not the `relay` or `contact` of the `garage.yaml` applied with it (13.5): a tap on a lamp's tile switches its entity, which for the relay would be an impulse to the opener past every rule of section 13, and B4 keeps the door out of the remote's reach), optionally `room` (a room of `rooms` in `heating.yaml`, on whose page its tile is shown, and whose `follows_away` B3 reads; a watched room has no page and no `follows_away`, so a lamp there names no room and its tile is in the start view only), `off_when_away` (`true` or `false`, default `true`, B3), and `dusk` (B9), a mapping of `minutes_from_sunset` (a whole number from −180 to 180, negative before sunset, default 0) and `off_at` (required: a time `HH:MM` from `00:00` to `23:59`; before 12:00 it is after midnight), with no other key. Any other key is refused, named by its field (`dusk.off_at` for a key of `dusk`). Optionally also `lived_in` (B17 to B20), a mapping of `off_at`, required, a time from `18:00` to `23:59`, and `minutes_from_sunset`, a whole number from -60 to 180, default 0, and of no other key. It is refused without `presence` and `holiday` in the `heating.yaml`, for a lamp with `off_when_away: false` or in a room with `follows_away: false`, beside a `dusk` whose `off_at` is from 12:00 on and earlier than its own, and for a lamp `x` while a lamp `end_x` has it too (their automations would share an id). |
| `remote` | Optional; a list of mappings, which may be empty. Per mapping: `event` (a button's event entity, domain `event`), `press` (one of `press`, `double_press`, `triple_press`, `long_press`, `long_double_press`, `long_triple_press`, `hold_press`; `hold_release`, which BTHome also lists, is refused because the remote does not send it), and `lamp`, the id of a lamp of the file, which it toggles (B4). A button and kind appears at most once. Any other key of a mapping (an action, a service, an entity) is refused, named by its field: a button toggles a lamp and does nothing else. The validator cannot know whether an event entity exists, since it appears only at the button's first press (B5). |
| `good_night` | Optional (work package 76); a mapping, `good_night: {}` for every default, with `stays_on`, a list of ids of lamps of the file that "Good night" leaves alone (default none; an id that is no lamp of the file is refused, named `good_night.stays_on[<n>]`). Any other key is refused. Without `good_night` there is no button "Good night". |

The owner's file maps button 1 `press` to the living room lamp and button 2 `press` to the winter garden lamp, and nothing else.

**The automations.** `./cave apply` generates Home Assistant automations from the applied `lamps.yaml`: B3's rule, and, with work package 65, one per mapping of `remote`, and, with work package 66, one per lamp with `dusk`.
The generator is the one that already makes the dashboard, `tools/render_dashboard.py` with `--lamps` and `--automations`.
Its output goes into `cave/.automations` in the state directory, which only the generator writes: the file `lamps.yaml`, and no other `*.yaml`.
`homeassistant/configuration.yaml` loads that directory with `automation cave: !include_dir_merge_list cave/.automations`, which gives an empty list for a directory that is missing or empty.
So a home without `lamps.yaml` has no file there, and no directory, and Home Assistant starts as before, also on a server updated from a release before the line.
- B3 is two automations, the remote one per mapping (below).
  `cave_lamps_off_when_away` ("Cave: lamps off when the home becomes away", mode `single`, so that a second change to away while the first switches the lamps off adds nothing) has the triggers of B3, `sensor.cave_holiday`'s from `off`, `planned` or `warmup`, and switches each lamp that is on off with its own domain's `turn_off`, and a lamp whose plug is unavailable not at all.
  `cave_lamps_off_when_back_while_away` ("Cave: a lamp that comes back on while the home is away goes off", mode `queued`) is triggered by a lamp's entity from `unavailable` to `on`, and acts only while the home is away.
  A home without `presence` has neither the trigger nor the condition of the occupancy sensor, and a home without `holiday` none of the holiday.
  A file without a lamp that B3 switches gives neither of the two.
- Each mapping of `remote` is one automation, after B3's, with the id `cave_remote_<press>_<object id of the event entity>` (`cave_remote_press_sbbt_104cus_53b4_button_1`; no kind followed by `_` begins another, so no two mappings share an id), the name "Cave: remote Button 1, press: toggle Living room lamp", and the mode `queued`.
  Its trigger is `event.received` for the button's event entity and the mapping's kind of press.
  Two conditions, each named in the trace: Home Assistant wrote the press at least 0.1 seconds apart from the button's last event of any kind, by `last_changed` (B5), and the lamp's entity is `on` or `off` (B1).
  Its action toggles the lamp with its own domain's `toggle`, then waits until the plug reports the new state, at most 5 seconds (B5).
- Each lamp with `dusk` is one automation, after the remote's, with the id `cave_lamp_dusk_<lamp id>`, the name "Cave: Reading lamp on at dusk while someone is home, off at 22:00", and the mode `queued`, so that an edge that comes while another's run is under way is carried out after it.
  Its triggers are Home Assistant's `sun` trigger at `sunset` with the offset (id `dusk`), the occupancy sensor from `off` to `on` (id `arrival`, only with `presence`), and the `time` trigger at the off time (id `off_at`).
  Its action chooses by the trigger, and the conditions are judged when the run starts, each named in the trace: at `off_at`, the lamp off with its own domain's `turn_off` if it is `on`; at `dusk` or `arrival`, someone is home (B9), the evening (`sun` condition `after: sunset` with the offset, and `time` condition `before` the off time; both for a same-evening off time, either for one after midnight, and the `sun` condition alone for `00:00`, since `before: "00:00:00"` reads as the whole day in Home Assistant), and the lamp `off`; then its domain's `turn_on`, and a wait until the plug reports it, at most 5 seconds, so that a queued edge sees it on.
- Each lamp with `lived_in` is two automations, after those of `dusk`: `cave_lamp_lived_in_<lamp id>` (B18, mode `single`, a `time_pattern` every minute) and `cave_lamp_lived_in_end_<lamp id>` (B19, mode `parallel`).
  The dashboard shows, only while a lamp has the key, a line per such lamp and the pause after the holiday's card on "More".
- "Everything off" and "Good night" are one automation each, the last of the file, `cave_lamps_everything_off` (while the file has a lamp) and `cave_lamps_good_night` (while `good_night` leaves a lamp to switch off), with mode `queued` and the trigger `button.pressed` of `input_button.cave_everything_off` or `input_button.cave_good_night` (helpers of the package `homeassistant/packages/cave_lamps.yaml`, which every installation has).
  Each switches off every lamp of its list that is `on`, one after the other, going on after one that fails, and then waits until the plugs report it, at most 5 seconds, so that a second press finds them off and calls nothing.
  The trigger fires for a press, also the helper's first, and never for a state restored at a start or for a change from `unavailable` (B12).
- A file without a lamp gives no automation and no file.
  A file without `remote` gives the same file as before work package 65, and one without `dusk` the same as before work package 66, and one without `lived_in` the same as before work package 80.
- `apply` reloads Home Assistant's automations after it writes them, while lamps are or were configured, and whenever the generated automations differ from what Home Assistant was last told to load: B3 reads `heating.yaml` too.
  Home Assistant then replaces only the automations whose configuration changed.
- The update reloads them after Home Assistant is healthy, the way work package 64 chose: once an install is recorded, the new release's generator makes the dashboard and the automations from the applied copies, and the update has Home Assistant reload its automations when they differ from what it was last told to load.
  The update's record of the dashboard keeps what that was (section 4.5), so `update --recover` and a run that installs nothing make and load automations that are owed: a regeneration or a reload cut off, refused or failed, or a restore, which puts back the automations of the archive's release and `lamps.yaml`.
  A rollback leaves the automations of the release it returns to: the snapshot holds them, and a switch without a snapshot had not touched them.
  Generating them before Home Assistant starts was not chosen: it needs the new release's generator inside the switch and again on its way back, and a reload all the same when the switch restarts nothing.
- Generated automations are read-only in Home Assistant's UI, and their traces show the owner what a press, a change to away or an edge of B9 did.

Rejected, after the review of the plan:
- The keys in `heating.yaml`: `cave_heating` refuses its whole copy when it is invalid, so a lamp or a mapping could stop the heating.
- A custom integration: it would add "Healthy" and a runtime for what is two service calls.
- A feature of `cave_heating`: lamps are not heating.

**The entities** are Home Assistant's own: the plugs' switches and sensors, and the remote's four event entities and battery sensor.
The system adds only the generated automations and the helpers of `homeassistant/packages/cave_lamps.yaml`: the buttons `input_button.cave_everything_off` and `input_button.cave_good_night` and `input_boolean.cave_lived_in_pause` ("Holiday lamps paused", rule B17).
Home Assistant's `sun` trigger and condition need no entity: they compute sunset from the home's location in Home Assistant's settings (Settings, System, General).
`cave bootstrap` does not set it (section 5.7: it completes onboarding before any home location exists), and `homeassistant/configuration.yaml` leaves it to the UI, so the owner sets it; without it Home Assistant computes sunset for latitude and longitude 0, about 18:00 UTC all year.
The lamps' guide says so and the checklist checks it.

**The dashboard:** a tile per lamp, with its switch, on the start view after the rooms' lines (section 6, work package 68), and on the page of the room it names.
Under the tiles of the start view, while `remote` maps a button, the remote's mapping in words (B7): a markdown card headed **Remote** with a line per mapping, "Button 1: Living room lamp", and the kind where it is not a press, "Button 2, long press: …".
A button whose entity ID does not end in `_button_<n>` is named by its entity ID.
A room's page shows no mapping.
- The remote's battery is in the maintenance view already, as every battery sensor is.
- "Low battery" warns at 20 %.
- The plugs and the remote are devices that matter for "Device unavailable" (section 6).
  That message needs every entity of a device to be unavailable, and the remote's event entities never are.
  So it never names the remote: only its battery falling tells of a remote that is gone.

### 18.5 What the owner still decides, and what the hardware shows

The owner decided on 15 December 2026: two plugs, both for lamps; the mapping of buttons 1 and 2 (B4); the encrypted remote (B6); "restore last" (B2); and the lamps off when nobody is home (B3).

On 20 December 2026 the owner decided that a lamp can be switched on at dusk while someone is home, and off at a set time (B9).

On 16 December 2026, after the plan, the owner decided the one point it had left open: the remote's presses stay in the recorder and the logbook like every other state (B8), and no recorder `exclude` is added for its event entities.

Seen on the owner's devices on 17 December 2026 (18.1): the remote's firmware, and that Shelly's app asks for an account to switch the encryption on; what each plug came with.

For the hardware acceptance checklist:
- whether the remote's advertisements carry the sleepy flag (18.2);
- whether the remote sends a plain advertisement now and then with its encryption on, as reported for another Shelly BLU device (`bthome-ble` issue 448);
- each plug's settings of B2 and its Wi-Fi signal where it is placed;
- "restore last" tried on the table.

**Later options, none part of work packages 64 and 65:**
- a schedule for a lamp other than B9's, such as a lamp on in the morning;
- a lamp switched on but drawing nothing;
- further kinds of action for buttons 3 and 4, such as a room's boost or the guest mode, each added to B4 with its own review;
- a Bluetooth proxy.
  A Shelly Gen3 plug can pass Bluetooth advertisements to Home Assistant (passive scanning, set up from the Shelly entry's options).
  That is worth it if a plug is ever placed where the server's reception of Bluetooth sensors is weak.

## 19. Parcels

Added on 22 December 2026 by the owner's decision, built by work package 72 (`custom_components/cave_parcels`, its guide [docs/parcels.md](parcels.md)).
It follows the lamps (section 18) so that no section number before it changes.

The dashboard shows which parcels are on their way to the household, of every carrier that writes an e-mail, with the expected day and, where the carrier tells it, the time window.
It is a display only: no notification, because the carriers send their own.

### 19.1 Path

No carrier lists the parcels of an address or an account through a public interface, and a lookup by parcel number needs the number first.
What every carrier does send is an e-mail to the recipient.
So a mailbox of its own, used for nothing else, receives these messages through a forwarding filter in each person's own mailbox, and Home Assistant's own IMAP integration watches it.
The filter keeps the original sender and subject.
Which messages are forwarded is the owner's setting in his mailbox, not the system's.

### 19.2 What the system can know

The integration reads DHL, Hermes, DPD, UPS and Amazon (GLS once there is an example of a current message).
DHL, Hermes, DPD and UPS name a parcel number; Amazon names an order number only.
A day and a time window exist only where the message says them.

What Home Assistant's IMAP integration does, on which the design rests: it announces the newest message only (`imap_content`); its `uid` is the message's sequence number in the folder, which identifies nothing beyond the moment; `imap.fetch` returns sender, subject, date and text, preferring the plain-text part, without marking the message as read, and no headers, so nothing tells whether the sender is genuine; with the search `ALL` its sensor is the number of messages, which is also the newest one's number; a malformed message makes `imap.fetch` raise something other than `ServiceValidationError`, and with push on the same message ends the integration's push loop without a sign; a stub of a plain-text part hides the HTML, which `imap.fetch_part` reaches.

### 19.3 Rules

- **P1 Read only.** The integration calls `imap.fetch`, and `imap.fetch_part` for the HTML part when no pattern of the carrier fits the text, and no other action of any integration: it never marks, moves or deletes a message, opens no link of a message and asks no carrier.
  It opens no connection of its own.
- **P2 Every message counts, once.** At an `imap_content` event of its entry, at the start, at a reload, when the mailbox's sensor comes back and once an hour, it reads from the newest message back to the first one it has read before, one after another, and then judges them oldest first.
  At the first start it reads at most 30, later at most 200, and logs when that limit cut it short.
  It stops only at three known messages in a row, so that a message moved back into the folder hides none, and only once it passed at least as many messages as the folder grew since the last step that succeeded, so that old messages sent again hide none that arrived before them; after the folder shrank it cannot tell what is new and reads up to the limit.
  Steps never overlap; an event during a step starts one more after it.
  What a message says is worked out in another thread, from at most 2 MiB of its text.
  A message is known by a hash of its sender, date, subject and text, never by its number; the last 250 hashes are stored.
  The mailbox not answering (`ServiceValidationError`) ends the step, which stores nothing and is made again after five minutes and at the next reason to read.
  Anything else that goes wrong with one message leaves out that message alone, so that no message can block the ones after it.
  A message the mailbox does not answer for or refuses to hand out, while it answers for another, is left out after three such steps, for a day or until the folder shrinks; after that it is read again only while fewer than three known messages lie above it, so a refusal that lasts for one message alone can lose it, until its parcel's next message.
  The messages are known by their numbers there, so after a removal and an arrival between two steps another message can be left out in its place (both stated limits).
  When none can be fetched, the mailbox is unreachable.
  Judging a message twice changes nothing.
- **P3 Known senders only.** Each carrier has a list of full sender addresses in the code.
  A message of another sender, one that no pattern of its carrier fits (but P13), one without a readable date and one dated more than two days ahead is left alone; the log says so at debug level only, without sender, subject or text.
  A message dated ahead of the time of reading takes that time as its place among the messages, and every message that arrives after it counts, whatever its date; its days still count from the written date.
  A sender can be forged and Home Assistant does not tell, so a parcel in the list is a hint and never the condition of anything but the TV's message (rule F15, section 23).
- **P4 Only a fixed vocabulary leaves the parser.** Carrier and status come from lists in the code, days and times are parsed into dates and times.
  No text, link, name, shop, product or number of a message reaches an entity, the dashboard or the log, with one exception: with `details_for`, the item, the shop and two counts of a message are also kept, cleaned and cut (P11).
  They reach nothing but the store and the answer to a person named there: no entity, event, log, notice or notification, not the TV and not the wall.
  Links, names of recipients, addresses and numbers of parcels stay out as before.
  HTML is stripped of its tags, styles and scripts, and what is left is read up to 64 KiB.
- **P5 Days belong to the message.** "Heute", "morgen", "today" and "tomorrow" count from the message's date in local time; a date without a zone is UTC.
  A day without a year is the one nearest to the message's date, and a day more than 60 days before it or 21 days after it is not taken.
  A date in figures is read day first, and a weekday beside it must agree. "1-2 Werktage" gives a first and a last day, counting Monday to Saturday, shown with "by"; public holidays are not known, so it can be a day early.
  Amazon also writes a weekday ("Arriving Thursday": the next one; the name of the message's own day is unknown), a day with the month's name ("Arriving 30 December") and two of them ("22 June - 23 June": the first and the last).
  When something that may belong to the day stands directly behind such a weekday or date (another day, a comma, a bracket, a figure that is no time), or one of two days cannot be taken, the day stays unknown.
  What is not clearly a day or a window stays unknown.
- **P6 One parcel, one entry.** A parcel is its carrier and its number.
  A later message (by its date) updates the entry; an older one changes nothing.
  A message that gives a day replaces the day, the last day and the window together; one that says the delivery failed or moved clears them; any other keeps them.
  After such a message, a day or window of Amazon's half (P7) counts only if Amazon's message is newer than it.
  Once the expected day has passed without a delivery, a parcel that is announced or out for delivery (never one that waits in a shop) is overdue, without a window.
  An order that Amazon sends in two parcels is one entry: a stated limit.
- **P7 Amazon and the carrier.** The records of Amazon and of the carriers are kept apart, and the pairs are worked out anew from them: an Amazon record goes with at most one record of another carrier whose message names Amazon as the sender, the earliest with the earliest, when they were first reported within three days of each other and their known days do not contradict.
  A pair is one line and counts once; it shows the carrier and the carrier's status, and the window of whichever has one for that day.
  It is no pair once the days contradict, or once one half is delivered and a later message calls the other still under way.
  The kept records of parcels that left still take part, so a pair that left, finished or dropped as overdue, leaves as a whole.
  Amazon's half comes back alone only when it has a message newer than the carrier's last one and the carrier did not deliver; a carrier's record that was never in the list hides nothing.
  Stated limit: when the carrier comes on another day than Amazon expected, one parcel can be two lines until the next message.
- **P8 Nothing stays for ever.** A delivered parcel is shown until the end of the day of its message.
  An undelivered one is dropped `forget_after` days after its last expected day; one without a day, and one waiting in a shop, ten days after its last message.
  What left is kept, not shown, for 30 days, so that a late or older message does not bring it back; a newer one that is not "delivered" does, except for a delivered parcel.
  The list holds at most 100 records and at most 200 more are kept.
  What leaves the list that day anyway takes no room.
  Over 100 the records give way in this order, and a new one is judged by the same: delivered ones, overdue ones, those expected after tomorrow (the farthest first), those without a day ahead or waiting in a shop, whatever day they still carry, and last those expected by tomorrow; among equals the one with the oldest last message.
  So forged messages without a day, or of parcels waiting in a shop, push out no parcel expected today or tomorrow, but can refuse one expected later for up to ten days; forged ones with a day can refuse only one expected later than theirs, until that day has passed.
  A parcel that gave way or was refused comes back with its next message, not before; the log says once per step that the list is full, without content.
  Of the kept ones the youngest go first.
  Stated limits: a flood can push out known parcels until their next message; a flood of 200 delivered ones can push out the kept record of a parcel delivered that day, whose Amazon half may then show again as announced.
- **P9 Private.** The numbers and whether the sender was Amazon are kept in `.storage/cave_parcels` only, which `cave backup` includes; it holds also the contents of P11 while the parcel is in the list, and so do the backups made in that time.
  The repository holds no real message.
  Home Assistant's own IMAP integration logs sender and subject of a message too large for an event (a subject over about 32 KB) as a warning; `homeassistant/configuration.yaml` filters that one line out by its beginning.
  Its debug logging holds sender and subject of every message, so it stays off.
- **P10 It touches nothing else.** The mailbox unreachable or the IMAP entry missing leaves the parcels as last known with `mailbox: unreachable`; a message that breaks the parser is left out (P2).
  Neither changes anything about the heating or any other part.
  A restart keeps the list.
  An IMAP entry with another search than `ALL` (nothing is read then) or with push on, or a `mailbox` that belongs to no IMAP entry, raises a repair issue that says what to set; none of them counts against the stack's health.
  Neither does the repair issue of P11 about the mailbox's actions.
- **P11 What is in a parcel, to named people.** Only with `details_for` (19.4; decided by the owner on 23 December 2026, for the page "Parcels" on a phone, never the wall).
  - *Who gets it.*
    The action `cave_parcels.details` compares the user of the call, which Home Assistant sets and no field can change, with the logins of the people in `details_for`, read from the `person` entities at every call.
    Everybody else, an administrator who is not named, a call without a user (an automation, also one a named person set off) and a home without the key get `{"allowed": false}`.
    A script a named person starts runs as that person, and so does an `intent_script` their spoken or typed request sets off.
  - *The mailbox* is for administrators.
    The integration registers every action of Home Assistant's IMAP integration (the domain `imap`) again as an administrators' action, with the same handler, fields and answer: also one that a later Home Assistant adds, whichever of the two integrations starts first, after each new registration, and without the parcels' file.
    A call without a user (this integration, an automation) works as before; a script acts for the person who starts it.
    If this fails for an action, the parcels go on, and the log and a repair issue name the action.
    The event `imap_content` can be followed by administrators only, which Home Assistant enforces itself.
  - *What is taken out*, after the cleaning of the rest of the message; what fits no pattern is unknown (P5).
    Amazon: from the subject, after the status and the colon, a count or none, the item in quotes (from the opening one to the last closing one, and no item at all when a second quoted part stands between them, any double or angle quote, or a single one after anything but a letter or a figure, so that "left with “Max”" never names a recipient; a closing single quote, which is also the apostrophe, only before "and N more" or the end), then "and N more items".
    Everybody else the sender, which comes from exactly one line, never from lines joined together: DPD the one line between a line "Versender & Paketnummer:" and a line with the number, both of the plain-text part; Hermes after "Paket von" or "Sendung von" in the subject, else in one line of the plain-text part; DHL between "Ihre" and "Sendung" in the subject; UPS a line of the plain-text part that is "From" and a name of at most six words, each with a capital or a figure, and nothing else.
    HTML gives no line.
    A sender longer than 60 characters, or with the end of a sentence or a comma, a greeting or form of address, "Empfänger", "Recipient", "deliver to", a word like "an", "for", "bei", "nach", "dein" or "you", a neighbour, a street, a house number or a postcode, is unknown; in a UPS line a date or a time is too.
    One legal form of a closed list at the very end (GmbH & Co.
    KG, e.K., Inc., S.p.A. and the like) is set aside for this check and then written from the list: a changed wording of a carrier must not put the recipient into the text, so a name such as one with a dot is lost.
    A carrier's parcel that names Amazon (P7) says "Amazon", from the code.
  - *A stranger wrote it.*
    Every control, format and direction character (Unicode category C) is removed, white space joined, at most two combining marks in a row left, and the text cut at 80 characters with "…".
    An empty text, and one with `://` or `www.` (also written with full-width characters), is dropped; an address written in another way is shown as written.
    The card writes it escaped, as plain text, inside `<bdi>`.
    A forged message (P3) can therefore show up to 80 characters of its own words to the named people, 60 as a sender.
  - *Which message wins:* as in P6, the later one; one without a text keeps the one before.
  - *Amazon and the carrier (P7):* a pair's line has Amazon's item with the carrier's status. `maybe` is true when either half could go with another record too.
  - *How long:* only while a line of the list shows it.
    Without a line the text goes at once, also while the mailbox is unreachable (at midnight and every hour); the record of 30 days keeps none.
    Without `details_for` or the file, the next `apply` removes all texts, and so does removing the integration's entry.
    The store's file is private (mode 0600).
    Messages read before are not read again: a parcel gets its text with its next message.
- **P12 "Got it": a parcel taken off the list** (decided by the owner on 25 December 2026; carriers do not always send a last message).
  The action `cave_parcels.done` is allowed to the same logins as `cave_parcels.details` (P11); everybody else is refused with an error that says nothing about parcels, and a home without `details_for` has nobody who may.
  A line is named by an id: a shortened HMAC-SHA256 over the carrier and number of its record, with a random key made at each start of the integration and kept in memory only, so that no number leaves the integration.
  A parcel marked as done counts as delivered and leaves at once, both records of a pair (P7); they are kept as any that left (P8), so a late or repeated message does not bring it back, and its text goes (P11).
  Neither record is half of a pair again (P7), so that a tick hides no other parcel.
  It is stored before the action returns, and never falls into the middle of a step.
  An unknown or outdated id changes nothing and is answered with an error.
  Stated limits: an Amazon order in two parcels is one entry, so both go; a wrong pair takes the other parcel's Amazon record along; a record that did not exist yet shows as a new line; nothing on the dashboard brings a parcel back.

- **P13 A message not understood is said** (decided by the owner on 30 December 2026; a carrier changes its words without telling).
  A message of a known sender that names the number of a parcel in the list, with or without the usual word before it, but whose words fit no pattern of its carrier, marks that parcel, and each one if it names several: the parcels' page says that there is a new message from the carrier and to look at the mail.
  The mark holds the carrier's name and nothing of the message (P4), changes neither status, day nor how long the parcel stays (P8), and brings no parcel into the list.
  It goes with the first message about the parcel that is understood and is not older, and with the delivery.
  At a pair (P7) the carrier's mark counts first, Amazon's only when the carrier has said nothing since.
  Stated limits: a message about something else than the delivery that names the number, such as an advertisement or an invoice, marks the parcel too; a forged one can do the same (P3), and no more than that; one dated ahead of its reading has the time of its reading, so that only what is dated later ends its mark.

### 19.4 Configuration and entities

Parcels are optional: a home without their file has none of them, no entity, no card and no chip. This section is a contract, like sections 13.5 and 14.5.

**The file** is `cave/parcels.yaml` in the state directory, applied as `cave/.applied/parcels.yaml` (sections 4.2 and 4.5), version 1, validated by `./cave apply` with each error named by its field, and checked again by the update's pre-check and by `cave restore`.
Its keys:

| Key | Meaning |
|---|---|
| `version` | Required, `1`. |
| `mailbox` | Required: the message sensor of the mailbox's IMAP entry (a `sensor`), from which the integration finds the entry. The password stays in Home Assistant's own entry. The entity's default ID holds the mailbox's address, so it is renamed before it is entered, and no message quotes the field's value. |
| `forget_after` | Optional, how many days after the expected day an undelivered parcel is dropped (default 3, from 1 to 14). |
| `details_for` | Optional: 1 to 10 `person` entities, none twice, who are told what is in a parcel or who sent it (P11). Without it no text is taken out of a message. A person who does not exist or has no login raises a repair issue that names nobody. |

**The entities**

| Entity | What |
|---|---|
| `sensor.cave_parcels` | The number of parcels not delivered yet. Attributes: `parcels`, a list in the order of arrival (what waits in a shop first, what was delivered today last), each with `carrier` (`dhl`, `hermes`, `dpd`, `ups`, `amazon`), `status` (`announced`, `out_for_delivery`, `ready_for_pickup`, `not_delivered`, `delivered`), `day` and `day_latest` (dates, or none), `from` and `until` (`HH:MM`, or none), `overdue` and `unread` (the carrier whose newest message was not understood, or none; P13); `listed`, the list's length, by which the cards are shown; `mailbox` (`ok` or `unreachable`) and `mailbox_since` (since when it is unreachable, or none). `parcels` is not recorded. |

The action `cave_parcels.details`, open to every user, takes no field and only answers.
To the login of a person of `details_for`: `{"allowed": true, "parcels": [...]}`, every parcel as in the list above with `id` (P12), `item` and `sender` (text or none), `pieces` and `more` (whole numbers or none) and `maybe`; the list comes whole, so that no text is matched to a line that has moved.
To everybody else `{"allowed": false}` and nothing more.
The recorder keeps that the action was called and by whom, never the answer.

The action `cave_parcels.done`, open to every user, takes one required field, `parcel`: the `id` of a line, 16 characters `0-9a-f`.
It answers nothing and refuses with an error: everybody who is not a person of `details_for`, and an id that names no line now (P12).
The recorder keeps the call with its user and the id, which names nothing without the key.

The action `cave_parcels.reload`, for administrators, reads the applied copy again (`./cave apply` calls it). Event `imap_content` is left out of the recorder, because it holds sender and subject.

Home Assistant's own actions `imap.*` (`fetch`, `fetch_part`, `seen`, `move`, `delete`) are for administrators in every home with this integration, for all IMAP entries (P11).

**The dashboard:** on the wall card one chip, only while a parcel is expected or was delivered today, with the number and the next arrival ("2 Pakete · Hermes heute 14:00–16:00"), and a tap opens the parcels' page.
The next arrival is today's, else one out for delivery without a day, else what waits in a shop, else a later day's; never a parcel that could not be delivered or is overdue.
On the generated dashboard a card on the start view under the same condition, which a tap opens in the same way, and a card on "More" that leads to the page.
With `details_for` the page holds under the list the card `cave-parcels-card.js`: it asks when the page is opened and when `sensor.cave_parcels` changes, keeps the answer nowhere else, drops it when the page is left, and lists every parcel of it (one without a text under its carrier's name), each one not delivered with the button of P12; for everybody else, and after an error, it takes no room.
It is on no other dashboard.
The parcels' page is a subview, there only with `parcels.yaml`: one block per parcel with carrier, expected day and time window and status, what comes next first (today's with a window, today's without, "by" a day whose first day has come, out for delivery without a day, what waits in a shop, later days, no day known, not delivered, overdue, delivered today; the card and the chip name the first one still to come), a sentence at a parcel with a message that was not understood (P13), one when there is no parcel, another when the parcels are not known (sensor missing or unavailable), and the note that the mailbox has been unreachable for more than a day.
Its back arrow leads back to where it was opened, so it has no `back_path`.
Without a known day the wall card's line says only that a parcel is on its way, the start view's that it is out for delivery or on its way.

## 20. The indoor camera

Added on 22 December 2026 by the owner's decisions of that day, built by work package 74, its guide [docs/cameras.md](cameras.md).
It follows the parcels (section 19) so that no section number before it changes.

While nobody is home, a movement in front of an indoor camera is told on the phones of the household; while somebody is home, the camera's motion detection is off.
In a home that names the camera's network tracker, a camera that is off the network while nobody is home is told too (C10, work package 112).
A camera that cannot report movements while nobody is home is told as well (C11, work package 116).
The live picture is one tap away on the dashboard.

### 20.1 Hardware and path

The owner ordered a Ring Indoor Camera (2nd generation, mains-powered).
It has no local interface: Home Assistant's own integration `ring` talks to Ring's cloud, with the account's login and second factor.
So it is the first device of this home that works only with the internet and a maker's account (R1), and the first that can see and hear (section 10).
What the integration gives, read in its source at the version of the pinned Home Assistant:

- an event entity for motion, which arrives through Google's push service (`mtalk.google.com`, outgoing, TCP port 5228) and not by the poll once a minute; it does not tell a person from anything else;
- a switch for the camera's motion detection, a setting at Ring, not in Home Assistant;
- a camera entity for the live picture over WebRTC, between the browser and Ring, without `stream` or `go2rtc`, which stay out; to set the connection up, each device that shows it also asks Home Assistant's default STUN server (`stun.home-assistant.io`);
- a second camera entity for the last recording, off by default and only with a Ring subscription;
- FFmpeg in both camera entities: with a subscription a still picture or an MJPEG stream would be made by FFmpeg from Ring's last recording, also for the live entity; this system does not run FFmpeg (C9), so there is none, as without a subscription;
- a siren, where the model has one, which nothing here uses.

Any camera with such entities fits, not Ring's alone.
Ring's library and the FFmpeg integration's (`ring-doorbell`, `ha-ffmpeg`) are locked in `uv.lock` at the versions Home Assistant asks for, which `make versions` checks: `tests/ring` runs the real integration against a played Ring cloud and a played push service (work package 115).

### 20.2 What the system can know

That the camera's service reported a movement, and whether the detection switch says on or off.
The switch shows a new state before Ring has confirmed it, and Ring's library can leave a change out without an error; so it is read again later (C3).
The integration does not say whether the camera is online: the entities of an unplugged camera keep their last state, and they become `unavailable` only when Ring's cloud cannot be asked, the motion event also when its push receiver did not start.
It signs up for the pushes once, when the integration is loaded; if that fails at that moment, it may not try again, and movements are told only after the integration is loaded anew.
`on` says what the detection is set to, not that movements arrive; `tests/ring` holds the integration's limits.
While the motion event is `unavailable`, the dashboards say "reports nothing" instead of "watching", and C11 tells it; the guide says what to do.
The router's integration does say whether the camera is online, for a camera it lists: its `device_tracker` is `home` while the camera is connected and `not_home` otherwise, which needs no internet (C10).
**It is no alarm system:** without power, internet or the maker's servers it sees nothing and says nothing.
The guide and the dashboard say so, and nothing else in the system relies on it.

### 20.3 Rules

- **C1 Off while somebody is home.** The wanted state of every camera's detection is: off while `binary_sensor.cave_home_occupied` is `on` or the helper "Camera paused" is on; on while the sensor is `off` and the helper is off; none while the sensor is `unknown` or `unavailable`.
  While guest mode is on the sensor is `on`, so the camera does not watch (section 5.19).
  It is set each time the sensor becomes `on` or `off` (also from `unknown` or `unavailable`), the helper changes, Home Assistant has started, the detection switch comes back from `unavailable` or `unknown` however long it was gone, and the automations are reloaded (as `./cave apply` and an update do).
- **C2 A change by hand stands** until the next of these moments.
  So a restart, a reload of the automations or a return of the switch undoes it, and the switch is gone for a moment whenever one of the integration's polls, about one a minute, fails.
  The lasting pause is the helper.
- **C3 It is checked that it worked.** The state is read 90 seconds after the call.
  As wanted, the check is over and later changes by hand stand; if not, the call is repeated and read the same way, at most three times more, and then one message names the camera, says that its detection could not be set and to look in the maker's app.
  A change by hand within the first 90 seconds is taken for a failure and undone.
  A later moment of C1 takes over from a check in progress, and a check whose wanted state is no longer the wanted one ends.
  After the last try nothing more is attempted until the next moment of C1. The library leaves a change out without an error also when Ring's answer lacks the setting: then "off" can read as reached although nothing was sent, which the guide's step of looking in Ring's app covers.
- **Only the occupancy sensor counts,** not the home mode or the holiday as for the lamps (B3): both can be in effect while somebody is home, and neither reliably ends when somebody comes back early.
  Two limits follow: after everybody left, also with "Leaving now", the detection begins only after the away delay; and a phone unavailable for longer than its grace time counts as home, so the detection goes off while the home may be empty.
  The other direction is the worse one: the camera also watches a person who is at home while their phone is off or off the Wi-Fi (the router reports it `not_home`, so after the away delay the home counts as empty), and a visitor or child whose phone is not in `presence`; the movement is then told on the phone of whoever is out.
  "Camera paused" is the way for visitors, sitters and people without a listed phone.
  The dashboard therefore always says "watching", "not watching" or "paused" ("not reachable" while the switch says nothing, or while the camera's `network` tracker is `not_home`; "reports nothing" while the switch says `on` and the motion event is `unavailable`, at once), never only the camera's name.
- **C4 A movement is told** when the home is empty at that moment (sensor `off`, not paused) and still is after `wait_for_arrival`: whoever comes home passes the camera before the phone is recognised.
  If somebody was recognised meanwhile, or the helper was switched on, nothing is sent.
  A movement within `quiet_for` of the last message sends nothing.
  A wait or a quiet time does not survive a restart of Home Assistant or a reload of the automations: a movement in those minutes may be missed or told twice.
  An event entity that comes back from `unavailable`, or gets its old state back after a restart, is no movement.
  A message of B21 (a lamp of the lived-in look changed shortly before) is the exception to the quiet time: it does not begin it.
- **C5 What the message says:** the camera's name, that it saw a movement, and when, in the message language (4.5), with a button to the page with the camera's card (`/cave-heating/more`) where the camera has a live picture.
  It does not say that nobody is home, because a locked phone shows it to anybody.
  It replaces the camera's earlier message on the phone.
  One right after a lamp of the lived-in look changed says so and has a tag of its own (B21, 18.3), so that it never replaces a real movement's.
- **C6 It only looks.** No automation sounds a siren, switches a lamp, records or opens the live picture, and none calls anything of the camera but its detection switch.
- **C7 It decides nothing.** A movement never counts as somebody being home, neither for the heating nor for the garage door or the lamps: the validator refuses a camera whose entity those files name.
- **C8 What stays private.** Every user of the dashboard can see the live picture, also while somebody is home, since Home Assistant has no rights per entity: the guide says so and recommends the camera's own cover while at home.
  The recorder leaves out the domain `camera` (a recording's address is among the attributes; the entity ids are the owner's, so none is listed).
  The motion event, the detection switch, the integration's "last activity" and the two helpers of what was told (C10, C11) are presence data as in B8: they stay on the server, in the recorder, the logbook, the traces and the backups, and nothing of them goes into the repository.
  No picture is ever sent with a message or stored by the system.
- **C9 The program FFmpeg is never run.** `ffmpeg_bin` in `homeassistant/configuration.yaml` names `/bin/false`, so an integration that asks Home Assistant for FFmpeg gets a command that ends at once.
  FFmpeg would read what the camera maker's servers answer, as root in the container, for still pictures that nothing here shows.
  Added on 27 December 2026; the live picture is not touched, and recordings are watched in the maker's app.
  A camera added by hand that uses the integration `stream`, such as Generic Camera, reads its video with FFmpeg's libraries inside Home Assistant: this setting does not stop that.
- **C10 A camera that is off the network is told.** Only for a camera with `network`, its `device_tracker`.
  Once a minute the system looks, and tells the camera's recipients when the home is empty (sensor `off`), "Camera paused" is off and the tracker has been `not_home` for 15 minutes without a break, counted from its last change.
  So a short drop of the Wi-Fi says nothing, a camera that was unplugged before everybody left is told once the home counts as empty, and after a restart of Home Assistant the 15 minutes start again.
  `unknown`, `unavailable` and a tracker that is not there say nothing, so a restart of the router or of its integration says nothing unless the camera stays `not_home` for the whole time after it.
  It is told once: the helper "Cameras told as not reachable" remembers it across restarts and reloads, and while that helper is missing or `unavailable` nothing is told.
  Told means handed over to the notification script: a push to the phone app that fails is repeated for about an hour (`cave_push`), not beyond a restart of Home Assistant.
  It is told again when the camera was back (`home`) in between and is lost again, and when somebody was home in between and it is still missing after everybody left.
  The message says which camera, that it is not reachable and to check power and Wi-Fi, in the message language, under a tag of its own; like C5 it does not say that nobody is home.
  When the tracker is `home` again, the message is taken off the phones (`script.cave_notify_clear`), without a second message.
  It is no alarm system here either: the message goes by the phones' push service, so with the home's internet down it arrives only later or not at all, and a camera that is connected but cannot reach its maker's servers is not noticed.
- **C11 A camera that cannot report movements is told.** For every camera, by its `motion` entity, on the pattern of C10: once a minute the system looks, and tells the camera's recipients when the home is empty (sensor `off`), "Camera paused" is off and the motion entity has been `unavailable` for 15 minutes without a break, counted from its last change.
  `unknown` is a working entity without a movement yet, and an entity that is not there says nothing.
  While the camera's `network` tracker is `not_home`, only C10 tells.
  It is told once, remembered in the helper "Cameras told as reporting nothing", and while that helper is missing or `unavailable` nothing is told; told again as in C10.
  The message says which camera, that it cannot report movements at the moment and to reload the camera's integration in Home Assistant (Settings, Devices & services), in the message language, under a tag of its own; like C5 it does not say that nobody is home.
  When the entity is back, which is any state but `unavailable`, the message is taken off the phones (`script.cave_notify_clear`), without a second message.
  The system does not reload the integration itself (C6).
  When Ring's cloud is away at a start or a reload, the entity is restored as `unavailable` and the message comes too; Home Assistant tries again by itself, the message goes when the cloud is back, and reloading does not help until then.
  **Not covered:** a closed privacy cover: the integration has no entity for it, so the camera then counts as watching.
  A motion entity that is missing (renamed, disabled, mistyped): it says nothing, and the camera counts as watching.

### 20.4 Configuration and entities

The file, its keys, the helper, the automations and their ids are a contract like sections 13.5 and 14.5.

**The file** is `cave/cameras.yaml` in the state directory, optional, applied as the lamps' is (18.4): validated by `./cave apply` with `tools/cameras.py` against the `heating.yaml` it is applied with and, where the home has them, `garage.yaml`, `lamps.yaml` and `laundry.yaml`; stored as `cave/.applied/cameras.yaml`; checked again by the update's pre-check and `cave restore`.
It needs `presence` in `heating.yaml`.

| Key | Meaning |
|---|---|
| `version` | `1`, required. |
| `cameras` | Required; a list, which may be empty. Per camera: `id` (a lower-case ASCII slug, unique), `name`, `motion` (an `event` entity), `motion_type` (its event type, default `motion`), `detection` (the `switch` of the motion detection), `live` (a `camera` entity, optional), `network` (the camera's own `device_tracker`, optional, C10) and `room` (optional: a room of `rooms` in `heating.yaml`). No entity of the system's own (`<domain>.cave_...`), none named by two cameras, and none named anywhere in the other files, so no phone of `presence`. The ids of the cameras with `network` have to fit the helper together (255 characters, two more per id than its length), and none of them is `unknown` or `unavailable`. |
| `wait_for_arrival` | Optional, whole minutes from 0 to 10, default 2 (C4). |
| `quiet_for` | Optional, whole minutes from 1 to 120, default 10: the least time between two messages of one camera (C4). |
| `recipients` | Optional, as the airing reminder's (5.14): notify actions that each get the messages; without, the helper's phone. |

**The entities.** The helper `input_boolean.cave_camera_pause`, "Camera paused" (package `homeassistant/packages/cave_cameras.yaml`, in every installation): on means no detection and no message.
Without `initial`, so it is off the first time and keeps its state across restarts.
The helper `input_text.cave_camera_told`, "Cameras told as not reachable" (same package, in every installation, written only by the automations of C10): the ids of the cameras told, each `<id>` while the household is still away and `<id>~` once somebody was home again; without `initial` too.
The helper `input_text.cave_camera_silent_told`, "Cameras told as reporting nothing" (the same, written only by the automations of C11): the same entries, but of a key per camera, `c` and the first six hex digits of the SHA-256 of its `id`, so that C11 asks nothing of the ids.
Everything else is the camera's integration's.

**The automations**, generated by `./cave apply` into `cave/.automations/cameras.yaml` beside the lamps' (18.4), three per camera: `cave_camera_detection_<id>` (C1 to C3, mode `restart`), `cave_camera_motion_<id>` (C4, C5, mode `single`, triggered by `event.received`) and `cave_camera_silent_<id>` (C11, mode `single`, triggered once a minute), and for a camera with `network` a fourth, `cave_camera_offline_<id>` (C10, mode `single`, triggered once a minute).
No integration of its own: the rules are few and hold no state but what Home Assistant keeps.
The messages' tags are `cave_camera_motion_<id>`, `cave_camera_detection_<id>`, `cave_camera_offline_<id>` and `cave_camera_silent_<id>`.

**The dashboard:** a card per camera on "More" and on its room's page, with what the detection does and, with `live`, a tap to Home Assistant's live view, and a tile for the pause; always on the wall dashboard and the neon look; on the start view only while nobody is home, and also while somebody is home as long as the detection is `on` (a camera that could not be switched off is not hidden).
No card requests a picture, still or live, before the tap, and the live picture is never opened by itself.

**On the floor plan** (work package 114) a camera that `plan.yaml` places (`cameras`, section 6) is a round button with a camera, as a lamp's or the TV's.
It says what the camera's card says, from the same table of the generator, so the two cannot differ: "watching" is filled and has an eye, "paused" has a pause sign, "not watching" is plain, "not reachable" has a struck-through camera and "reports nothing" a camera with a "!", both with a dashed edge and the word under it; not by colour alone.
Its accessible name is the camera's name and that word, in the language of the dashboard.
A tap, a held press and the keyboard open the live view, as the card's tap does, and never switch the detection, the pause or anything else.
Without `live` it is no button, and a tap does nothing, as on the card.
The camera is always there, on the Plan tab, on `/cave-plan` and in the neon look, also while somebody is home.
A detection switch that is missing reads as "not reachable", a motion entity that is missing as one that works ("watching" while the detection is on), and neither hides anything else.
The generator writes per camera of a floor `name`, `at`, `live` (when it has one) and `states` (in this order, the first that holds counts: `state`, `word` and, but for the last, `when`, a list of pairs of an entity and a state that all have to hold).

The live view also requests a still picture as its poster, once or twice (seen with a made-up camera in the pinned frontend): such a request fails without a visible error, with and without a Ring subscription (C9).

### 20.5 What the owner still decides, and what the hardware shows

Decided on 22 December 2026: a message on movement while nobody is home, to both phones; the detection off by itself while somebody is home; the live picture on the dashboard on a tap; no lamp switched by a movement.
A Ring subscription is his choice at any time.
For the real camera (the guide's checklist): the login with the second factor, the delays, the live picture on each device, the router without internet, and whether Ring's end-to-end encryption, if switched on, still allows the live picture (not known today).

## 21. Bin days

Added on 22 December 2026 by the owner's decision, built by work package 81 (`custom_components/cave_bins`, its guide [docs/bins.md](bins.md)).
Its number follows the camera's (section 20), so that no section number before it changes.

The evening before a collection one message names the bins that go out, and the dashboard shows the next collection.

### 21.1 Path

The city offers a calendar file (`.ics`) for an address.
The owner puts it on the server as `cave/bins.ics`, and `./cave apply` takes its collections into a file of bin ids and dates, which the integration reads.
Without the field `form` the system fetches nothing.

Many cities offer no lasting address for the file but a web form that gives it out.
With `form` the server asks such a form itself and renews the dates (T8 to T12).
One kind is read, `athos`: the servlet `WasteManagementServlet`.
The integration then keeps its own dates in its store, fed by the form and by `bins-dates.json`.

The calendars seen hold one all-day event per collection, none recurring, about nine months ahead; the title is the bin's name, sometimes with an addition after a comma; one event is the notice of the next calendar; and every event holds the home's address, which is why Home Assistant's own calendar integrations, which show it to every user, are not used.

### 21.2 Rules

- **T1 Dates come from the calendar only,** never from a rhythm.
  An all-day date is a local date, never converted between zones; an entry with a time counts on its local day; "tomorrow" is the next date, not 24 hours later.
  An entry that recurs, has no readable date or lies more than 18 months ahead is not taken and counts as unknown.
  A cancelled one (`STATUS:CANCELLED`) is none.
- **T2 The kind is the beginning of the title,** unfolded, unescaped and trimmed, case ignored, followed by the end or something that is no letter.
  The longest `match` wins, `ignore` wins over `match`, and the validator refuses the same word twice.
  Two entries of one bin on one day are one.
  An entry that fits nothing is unknown and is no reminder; `apply` says its date, never its text.
- **T3 One message an evening** names all bins of the next day in the order of the file: "Tomorrow: paper, organic."
  It goes through `script.cave_notify` to the phone of its helper.
  From `time` until 22:00, if this evening's message was not sent and T4 does not hold it back, it is sent, but never before Home Assistant has finished starting.
  The evening is stored before the message is sent, so a stop between the two loses it and never repeats it; a stored day that lies ahead is dropped.
  A fixed id and tag let a new message replace the old one.
- **T4 Not during a holiday.** While `sensor.cave_holiday` is `holiday` no message of the bins is sent. The warm-up, the home mode, presence and an unknown holiday hold nothing back.
- **T5 Only a sound calendar is taken.** It is complete to its `END:VCALENDAR`, is UTF-8, has at most 2 MB, 2,000 entries and 10,000 characters a line, and holds a date from today on for every bin that is not `seasonal`, and at least one in all.
  Its dates replace the stored ones from its own first date on, that of any entry with a date; those before it, from today on, stay, because a new calendar may begin only where the old one ends.
  Any other calendar, a link included, is a warning that says which condition failed: the dates stay as they were, and `apply` does everything else as always.
- **T6 The dates run out.** On the first evening with 14 days or fewer until `last_date`, and once more on the evening of `last_date`, a message with an id of its own says what to do: fetch the calendar from the city's page, put it on the server as `cave/bins.ics`, run `./cave apply`.
  It follows T3's hours and order.
- **T7 The address stays in `bins.ics`** (and, with `form`, in `bins.yaml`, T12).
  The file has mode 0600; `apply` tightens a wider one and says so.
  No address, title or place of an entry appears in the dates file, the store, a log, message, attribute, diagnostics download, process argument or output.
  Errors in `bins.yaml` are told as the parcels' are: by field, or by line and column for broken YAML, never with a value.

The rules of the city's form:

- **T8 A new calendar is compared with the stored dates.** Beside T5, the last date of every bin that is not `seasonal` may lie at most 7 days before that bin's last stored date; otherwise nothing changes.
  After a new change mark the form's calendar is not compared until one was taken.
  A calendar by hand is always compared.
  With `form`, `apply` writes the calendar's own dates into `bins-dates.json` and leaves merging to the integration, so that the passing of days does not change the file (a file that already says the same from the calendar's first date on stays as it is).
  Two limits of it: a calendar by hand that reaches beyond 18 months is compared again when a further date comes within them, and with `form` a calendar by hand replaces dates from its first collection on, not from the first date of any entry.
  Each content of `bins-dates.json` is judged once, by a fingerprint of its dates in the store, so that an old one never replaces a newer one of the form.
  Taking `form` out makes `bins-dates.json` the truth again.
- **T9 When it asks the city:** at a random minute between 09:00 and 17:00, with more than 14 days of dates left 25 to 35 days after the last success and a week after a failed try; otherwise once a day, and after 14 failures in a row once a week until a try succeeds.
  A readable calendar is no failure, also when it is still the old one or is not taken.
  After a 403 or 429 not for a week, `apply` included.
  Never two tries in one day, counted and stored before the try starts, a try that a restart stops included.
  Only a new change mark starts one try at once, at any hour, at most three a day.
- **T10 How it asks.** As a browser takes it: the first page, asked for with the fixed query `?SubmitAction=wasteDisposalServices`, which sets the session; the form's hidden fields, which lie in a text of the page's script (`var text = '…'`) and are read as text, never run; the list of the streets of a letter; the address; the calendar.
  `https` with the certificate checked, and only the scheme, host and port of `url`; every POST goes to `url` itself, never to an address in the page, and no redirect is followed. 30 seconds a step, 2 minutes and 2 MB in all, counted after decompression (and as sent); at most 20 cookies of 8 KB together, which the reader keeps itself, name and value only, so that no library parses or logs what a server sends; a new session each time.
  Pages and calendars are read outside the event loop, in a time that grows only linearly with their size.
  The `User-Agent` is the same in every home, does not pretend to be a browser and names neither this system nor the home.
  The street has to be in the city's list, compared without case, and is sent in the list's spelling and the page's declared encoding.
  Only fields of the known names are sent back, and nothing of a page is shown, stored or logged.
- **T11 What it says.** A success says nothing.
  A failed try or a calendar not taken is one word in `problem`: `unreachable` (also a wrong certificate or too slow), `refused` (403 or 429), `form_changed` (also a redirect or too large), `street_unknown`, `not_a_calendar`, `bin_missing` or `ends_earlier`.
  With `form` the first message of T6 comes at 10 days instead of 14. One more message, by T3's hours and order and with an id of its own, comes once when a calendar taken from the form brings unknown entries ahead that the one before did not have: it names their dates (at most ten, then how many more) and says to add them to `match` or `ignore`.
- **T12 The address, also in `bins.yaml`.** With `form` that file, its applied copy and the copy that is validated have mode 0600 (`apply` makes them so in every home with bin days).
  The address goes to the host of `url` and nowhere else.
  T7 holds for the street, the house number and `url`, which names the city; errors name the step and the kind of failure and quote no exception of the HTTP library, and no unknown field's name inside `form`.

### 21.3 Configuration and entities

Bin days are optional: a home without their file has none of them, no entity, no card and no chip. This section is a contract, like sections 17.4 and 19.4.

**The file** is `cave/bins.yaml` in the state directory, applied as `cave/.applied/bins.yaml` (sections 4.2 and 4.5), version 1, validated by `./cave apply` with each error named by its field, and checked again by the update's pre-check and by `cave restore`.
Its keys; any other is refused:

| Key | Meaning |
|---|---|
| `version` | Required, `1`. |
| `bins` | Required, from 1 to 10. Each has `id` (lower-case letters, digits and `_`), `name` (shown, up to 40 characters), `match` (the beginning of its entries, or a list of them) and `seasonal` (default `false`; `true` for a bin that is not collected all year). |
| `ignore` | Optional: beginnings of entries that are no collection. It does nothing else. |
| `time` | Optional, when the message is sent (default `"17:00"`, from `"12:00"` to `"21:00"`). |
| `form` | Optional: the city's web form. `kind` (required, only `athos`), `url` (required, `https`, without a user, a query or a fragment), `street` and `house_number` (required) and `addition` (optional). |

**The calendar** is `cave/bins.ics` beside it, read by `./cave apply` (and `demo`, for its own) only, never by Home Assistant, `update` or `restore`.
It is given to the validator on standard input, and only dates and bin ids are written to `cave/.applied/bins-dates.json` (`{"version": 1, "bins": {"<id>": ["YYYY-MM-DD", ...]}}`).
Without `bins.yaml`, `apply` removes both applied files.
`apply` says how many dates of which bin the calendar holds, the first and the last, whether it ends earlier than the dates before it, and the date of every unknown entry; after a changed `bins.yaml` without a calendar it says that a changed `match` or a new bin needs the calendar again, or, with `form`, that the server fetches the dates.

**The change mark.** With `form` the dates file also has `"mark"`, a random value that `apply` makes anew when `form`, `ignore` or a bin's `id`, `match` or `seasonal` differs from the applied copy, before it replaces that copy.
So a move is noticed, and neither the address nor a hash of it is stored.
Without `form` there is no mark.

**The entities**

| Entity | What |
|---|---|
| `sensor.cave_bins` | The date of the next collection from today on (device class `date`), unknown when none is left. Attributes: `bins`, every bin in the file's order with its `name` and next `date` (or none), not recorded; `last_date`, of any bin; and `days_until`, the days to the next collection (or none), by which the start view's card is shown. With `form` also `fetched` (the day of the last calendar taken from the form, or none), `problem` (none, or a word of T11) and `unknown_entries` (how many lie ahead). |

The action `cave_bins.reload`, for administrators, reads the two applied files again (`./cave apply` calls it); it also notices a change of the dates alone.
A missing or unreadable dates file means no dates, not a refused copy.
The integration's store, `.storage/cave_bins`, holds what was sent and, with `form`, the dates, the mark and how asking went; nothing of it is taken or derived from the address.
A line of `cave status` says until when the dates reach, from the entity, and what `problem` and `unknown_entries` say when there is something.

**The dashboard:** on the start view a line, and on the wall card a chip, while a collection is today or tomorrow ("Tomorrow: paper, organic"); on "More" the next date of every bin and until when the dates reach, and, when there is something, the problem of asking the form and the number of unknown entries.
Without a date left all three say so instead of showing nothing.
The words are English or German, in the language of the file (section 4.5), on the dashboard and on the wall card.

## 22. Official weather warnings

Added on 22 December 2026 by the owner's decision, built by work package 83 (`custom_components/cave_dwd`, its guide [docs/weather-warnings.md](weather-warnings.md)).
Its number follows the bin days' (section 21).
The pollen forecast (22.7) was added by work package 95, decided on 23 December 2026.

Before severe weather one message says what comes, when, and which window to close. The dashboard shows every warning.

### 22.1 Path

The source is Home Assistant's own `dwd_weather_warnings` integration of the German weather service (DWD), set up by the owner with the municipality's warn cell ID.
Every 15 minutes the DWD learns that ID and the home's public IP address (R1).
A device tracker would send the phone's exact position and is refused (U10).

The integration has two sensors, "current" (every firm warning, also tomorrow's) and "advance" (advance information on possible severe weather).
Their attributes hold `last_update` and per warning the event code, level, start, end and German texts.
It passes on no message ID, no reference to an earlier warning and no mark of a cancellation or a test.
A failed request makes both sensors unavailable.
A warning without an end (by the service's profile only coast, sea and lake ones) makes its sensor fail to write its state: it keeps the old one and looks available, and every firm warning beside it is not seen.
From outside this shows only as a `last_update` that stays, which U7 covers: no good read, after 45 minutes `service` is `unreachable`.

`cave_dwd` finds the two sensors through the entity registry.
The region is in the DWD entry's title, the device's name, the entity IDs, the attributes and the DWD's diagnostics download; it stays there (U12).

### 22.2 Which warnings count, and the set-up

- **U1 The kind comes from the event code,** by a table in the code:

  | Kind | Event codes | Message from level |
  |---|---|---|
  | `storm` | 51 to 56 | 2 |
  | `thunderstorm` | 31 to 49, 90 to 96 | 2 |
  | `rain` | 61 to 66 | 2 |
  | `ice` | 84 to 87 | 2 |
  | `frost` | 22, 82 | 2 (severe frost) |
  | `heat` | 247, 248 | 1 |
  | `snow`, `thaw` | 70 to 76; 88, 89 | 3 |
  | `other` | every other code, such as fog and UV | 3 |

- **U2 No warning is** a test code (98, 99), an entry without a readable start or end, one whose end is not after its start, one whose headline begins with "AUFHEBUNG", and a level outside 1 to 4.
- **U10 A wrong set-up** is a repair issue that names no region: no DWD entry or more than one (`dwd_entry`), one with a device tracker or a name instead of an ID (`dwd_region`), a disabled sensor (`dwd_sensor_disabled`).
  `service` is then `missing` and nothing is read.
  Sensors under other names than `sensor.dwd_current` and `sensor.dwd_advance` are read, but raise `dwd_sensor_names`.
  While the DWD's device has no name of its own (`name_by_user`), so that the place is its name, `dwd_device_name` is raised; it is read all the same.

### 22.3 From a warning to a message

- **U3 The event.** Only warnings that reach their kind's level in U1 take part.
  Those of one kind are one event if they overlap or lie at most 6 hours apart, 24 hours for `heat` and `frost`.
  A stored event (U6) takes part with its times.
  Per event the system knows the level it has sent: none, advance, or 1 to 4, in this order, from when to when the last message said, and when a message of level 3 or 4 was last sent for it.
  The joined event keeps the level and the times of one message, the one that stays (of those still there, the one of the highest level): what a message already taken away had said no longer counts.
  If none is still there, the one of the highest level counts as before.
  When two stored events become one and a message of level 3 or 4 that had not ended would be taken away, one message for the joined event goes out under the id that stays.
- **U4 What is due.** A message gives the highest level among the warnings it covers, their earliest start and their latest end; if the highest level begins later than the rest, also from when.
  A message of level 3 or 4 covers every firm time of level 3 or 4 of the event that has not ended, because it replaces the one before.
  Advance information counts as the level "advance".
  So an update, a split or a lower level alone sends nothing.
  "Severe" below means firm and of level 3 or 4; the last four rows apply once such a message was sent for the event.

  | Case | When it is sent | At night (U5) |
  |---|---|---|
  | First message: a firm warning at its kind's level | 6 hours before its earliest start, at once if that has passed | Level 3 and 4 only |
  | Advance information, nothing sent for the event yet | At once | Waits until 07:00 |
  | A level above the one sent | As the first message | As the first message |
  | A severe time the message does not name that **begins**: a new period that starts at or after the named end, or a start earlier than the message says, of level 3 or of the highest level | 6 hours after the kind's last severe message, 1 hour before it begins at the latest | Only if it begins within 6 hours |
  | A severe warning that began before the named **end** and runs past it | 6 hours after the kind's last severe message, at the named end at the latest | Only if the named end is within 6 hours or passed |
  | A severe warning of an event whose message was removed (taken back or ended) | 1 hour after the removal, 1 hour before it begins at the latest | Only if it begins within 6 hours |
  | Two stored events become one, and a severe message that had not ended would be taken away | At once, under the id that stays | At once |

  - Advance information and level 2 and below never hold a severe message back.
  - **How often.** A warning whose end is moved on again and again is told each time the named end is reached: with an end that always lies an hour ahead, once an hour.
    There is no fixed bound a day; at most one message per event and answer of the service.
- **U5 The night** is from 22:00 to 07:00. From 21:00 on, every firm warning that falls due before 07:00 is sent.
  In the night U4 looks at warnings of level 3 and 4 only, and sends them when they fall due.
  Everything else, and all advance information, waits until 07:00 and is sent if it has not ended.
- **U6 The end and the store.** When a message is sent, the event is stored: kind, sent level, start, last known end, and what the message said.
  Each good read brings the end up to date.
  When it has passed, the message is removed from phone and interface, without a new one.
  When two good reads in a row hold no warning of the event, it ends then: the message is removed, and the hours of U3 count from that moment, not from an end that lay ahead.
  The stored event stays until those hours have passed.
  - **Order.** Messages are removed before the store says so.
    The store is written before the messages of a step are sent, so a stop between the two never repeats one.
    An event with a severe message in that step is stored as not yet sure until it was sent: after a stop between the two it is sent again, under the same id.
    A stop or a reload waits for a step that is sending, at most 30 seconds; a step that outlasts that writes nothing more.
    Each call of a script is given 20 seconds, and a call that fails is not repeated while Home Assistant runs; a severe message that no call brought to a phone stays stored as not yet sure (U11).
  - **Every told event has its own id and tag,** stored with it: `cave_dwd_<kind>`, then `cave_dwd_<kind>_2` and so on while another message of the kind is still there.
    So a later event neither replaces an earlier one's message nor takes it away.
  - **Bounds.** At most 5 messages of a kind stand side by side.
    A message of level 3 or 4 that finds all 5 taken takes the id of the least of those below level 3, or, when all are severe, one of the ids 6 to 10. One step sends at most 5 messages below level 3, and per kind one for advance information, the soonest first; messages of level 3 and 4 go first and are not counted.
    What a bound holds back is not marked as sent: it is on the dashboard and is sent when there is room.
- **U7 Without the service.** A good read is one that brings a newer `last_update` from both sensors; `as_of` is the oldest of the two and of the moment the answer came.
  - While only `sensor.dwd_current` brings newer answers (`sensor.dwd_advance` is stuck or unavailable), its warnings are added to the known ones after a minute, also after a restart, and are sent by U4. That is no good read: a warning taken back stays, no event ends sooner than it was known to, and `as_of` stays.
    `service` is `unreachable` at once while the other sensor is unavailable, else after 45 minutes.
  - An answer is taken whatever its `last_update` says about the server's clock; `as_of` is then the moment it came.
    A stored time that lies ahead of the clock holds nothing back: the next answer is taken though it is older.
    When the server's clock was put back, the state is unknown until that answer.
    A clock that runs fast makes the answers look old: `service` can show `unreachable` although the warnings are read, and messages go out and end by the server's clock.
  - Until the next good read the known warnings are shown, sent and ended by the system's own clock. `service` is `unreachable` while a sensor is unavailable, or after 45 minutes without a good read.
  - After 3 hours the state is unknown, unless a known firm warning still holds, and the dashboard says since when nothing is known, never "no warnings". No message says so.
  - After a restart nothing is judged before Home Assistant has finished starting and a good read came, or firm warnings from `sensor.dwd_current` alone (above).
    The state is unknown until a good read; until warnings came, only the ends of sent messages are acted on, from the store.

### 22.4 What is said

- **U8 The message,** in the message language: kind, level in words, times in local time, and one hint. "Storm, severe weather, today 18:00 to 23:00. Close the window in Room A."
  - For `storm`, `thunderstorm` and `rain` the hint names the windows open when it is sent: "close" for a contact, "may be open" for a detection or a guess.
    With none it says that no open window is known, never that all are closed; without `sensor.cave_open_windows`, to check them.
  - The others have a fixed hint.
  - The first call of a firm warning's message of level 3 or 4 sets `tv: true` (rule F14 of work package 82); level 2 and below and advance information do not. `cave_dwd.test` does the same.
  - It holds no text of the DWD and no place, because it passes the phone makers' push services and lies on a locked screen. It is sent, home or away, without saying which.
- **U9 The DWD's text** is shown on "More" only, in German and marked as such: folded to one line, without characters that do not show and with at most two combining marks in a row (`cleaned`, section 6), cut to at most 500 characters, the last one "…" when something is missing, and escaped so that no Markdown, HTML, link or template in it works.
- **U11 It only tells.** It calls `script.cave_notify` and `script.cave_notify_clear`, and nothing that switches reads it.
  When no recipient's call of `script.cave_notify` works, because the script is missing, fails or is given up (U6), the message is shown in Home Assistant's own notifications (`persistent_notification.create`) under the id of the message, so it replaces one there and never stands beside it.
  When no call of `script.cave_notify_clear` works, it is dismissed there (`persistent_notification.dismiss`).
  This holds for the warnings, the morning message of U20 and `cave_dwd.test`, and it calls nothing else.
  A restart of Home Assistant removes it from there, as it does every notification of its own.
  Such a message counts as sent (U6), except one of level 3 or 4: its event stays stored as not yet sure, and it is sent again after the next start or reload of the integration while the warning is in force, once for each.
  The same holds for one of level 3 or 4 that was being sent while Home Assistant stopped, because a stop can cut off the second recipient; the first may then get it twice.

### 22.5 Configuration and entities

The weather warnings are optional: a home without their file has none of them, no entity, no card and no chip, also with the DWD's integration set up.
This section is a contract, like sections 17.4, 19.4 and 21.3.

**The file** is `cave/dwd.yaml` in the state directory, applied as `cave/.applied/dwd.yaml` (sections 4.2 and 4.5), version 1, validated by `./cave apply` with each error named by its field, and checked again by the update's pre-check and by `cave restore`.
Its keys; any other is refused:

| Key | Meaning |
|---|---|
| `version` | Required, `1`. |
| `recipients` | Optional: up to 10 notify actions, as the airing reminder's (section 5.14). Without it the one phone of the helper `input_text.cave_notify_service`. |
| `pollen` | Optional: the pollen forecast (22.7). Without it nothing of it exists. A mapping; an unknown field in it is refused. |
| `region` | Under `pollen`, required: the number of the DWD's pollen region, or of its part where it has parts (the guide has the list). A number with parts is refused with "has parts: enter the number of the part". |
| `kinds` | Under `pollen`, required: 1 to 8 of `hazel`, `alder`, `ash`, `birch`, `grasses`, `rye`, `mugwort`, `ragweed`, none twice. |
| `from_level` | Under `pollen`: from which level a day counts as high, 1, 1.5, 2, 2.5 (default) or 3. |
| `message` | Under `pollen`: `true` for the morning message. Default `false`. |

A refusal names the field and never the value. Levels and hours of the warnings and of the pollen message are constants.

**The entities**

| Entity | What |
|---|---|
| `sensor.cave_weather_warnings` | The highest level of the firm warnings in force or ahead, 0 for none, unknown when nothing is known (U7). Attributes: `warnings`, each with `kind`, `level`, `advance`, `start`, `end` and `text`, and `lines`, one per event for the dashboard and the wall card (22.6), each with `kind`, `level`, `advance`, `start`, `end` and `windows` (both not recorded); `service` (`ok`, `unreachable`, `missing`); `as_of`. |

| `sensor.cave_pollen` | Only with `pollen`. State: the highest level of the chosen kinds today, 0 to 3 in half steps, unknown by U15. Attributes: `today` and `tomorrow`, each a list of `kind` and `level` (a number, or null when not known), the highest first, those not known last, ties in the order of `kinds`, both not recorded; `high_today` (U17); `service` (`ok`, `unreachable`, `changed`, or null, U16); `as_of`, the date of the DWD's file. A reload that drops the block removes the entity. |

**The actions,** for administrators: `cave_dwd.reload` reads the applied copy again (`./cave apply` calls it); `cave_dwd.test` with `kind`, `level` (default 2) and `advance` sends such a warning's message at once, from the next full hour for 5 hours, with the windows as they are, "Test" in the title and the id `cave_dwd_test`; it changes neither the store nor the entity.
With `kind: pollen` it sends the pollen message of the level "high", with "Test" in the title and the same id; `level` and `advance` are ignored, it works without `message: true` and is refused without the block.
The store, `.storage/cave_dwd`, holds the events a message was sent for and nothing of the region.
The recorder leaves out `sensor.dwd_current` and `sensor.dwd_advance`, which change at every poll.

### 22.6 The dashboard, the region and the limits

- **The lines** (`lines`) are one per event of U3 that has not ended: the firm warnings of level 2 and above (`ice` and `heat` from level 1), with the highest level, the earliest start and the latest end, and advance information that no such line covers.
  `windows` marks `storm`, `thunderstorm` and `rain`.
- **The start view** shows the lines ("Storm, level 3, today 18:00 to 23:00") and, once, the open windows, live, when a line is marked.
  It says since when there is no news after 3 hours.
  **The wall card** shows the same as a chip per line and one for the windows; its words for these, and for parcels and bins, come with its configuration (`words`).
  While `service` is not `ok`, neither "More" nor anything else says that there are no warnings: "No warnings as of today 10:00." **"More"** shows all warnings with the DWD's text and "Source: Deutscher Wetterdienst", as its licence (CC BY 4.0) asks.
  The words are English or German, in the language of the file (section 4.5), on the dashboard and on the wall card.
- **U12 The warnings' region, the warn cell, stays on the server,** in Home Assistant's own entry.
  The notification package's "Device unavailable" leaves out the devices of `dwd_weather_warnings`, whose names are the place (22.3, U7).
  Except for what the DWD's text itself says in `text`, it is in no file, store, log line, message, repair issue, attribute or diagnostics of `cave_dwd`, and in no output of `cave`.
  (The pollen region is another, coarser one: U21.)
- **Limits.** A warning arrives up to 15 minutes late, and the phone's silent mode still holds: this does not replace a warning app.
  Advance information sends nothing once a firm message of the event was sent, even if it is of a higher level.

### 22.7 The pollen forecast

Built by work package 95 in `cave_dwd`, only with `pollen:` in `dwd.yaml` (22.5).
The source is the DWD's open data file [`s31fg.json`](https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json), one file for all of Germany with 27 regions and eight kinds, each with a value for the file's day, the next and the one after, renewed about 11:00 ([CC BY 4.0](https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise.html), "Quelle: Deutscher Wetterdienst").
The scale is seven texts, `0`, `0-1`, `1`, `1-2`, `2`, `2-3`, `3`, shown as the numbers 0 to 3 in half steps.
It is a forecast for a large region, not a measurement, and no medical advice.

- **U13 The request.** One address, a constant, by HTTPS, without a redirect, with a generic client name and no cookie.
  At most 30 seconds and 256 KiB; `Accept-Encoding: identity` is sent, and an answer with a `Content-Encoding` is refused unread.
  - It asks only after Home Assistant has started, and at most once an hour while the file it holds is not the newest: from 11:10 that is the one dated today, before that yesterday's.
    A request that a reload or a stop ended does not count.
  - The DWD learns the home's IP address, and neither the region nor the kinds.
  - It runs as a background task, cancelled on unload. A failure in setting pollen up costs pollen only; nothing in it delays, stops or changes a weather warning.
  - The store `.storage/cave_dwd.pollen` holds the file's date, the values of every region and kind of the table as numbers, the date of the last morning message and whether it still stands.
    So it says neither which region nor which kinds are chosen, and a changed choice is right at once, without a request.
- **U14 Values belong to a date,** never to the word "today": the date in the file's `last_update`, the day after and the one after that.
  The entity moves on at local midnight.
  An old file loses its days one by one; a file dated ahead has no value for today until that date.
  A file older than the one held is not taken, unless the one held lies ahead of the clock.
- **U15 Not known is not none.** `-1`, a missing kind and any text outside the seven are not known, for that kind and day only.
  The state is the highest known level; it is unknown when no chosen kind is known, or when those known are 0 and another is not.
- **U16 A bad answer changes nothing that is known.** No connection, a wrong status or a time-out is `unreachable`.
  Too large, compressed, no JSON, another shape, no readable date or not one region of the table is `changed`.
  The values held stay and run out by U14; the next request is an hour later.
  - An answer that only lacks regions is taken; the missing ones are not known, and `service` is `changed` while the chosen one is among them.
  - `service` is `ok` otherwise, also when the file is old, which `as_of` tells. It is null while there is neither a file nor an ended request.
  - No repair issue and no message: "More" says it, and the log has one line per change of the word, without the region, the kinds, or anything of the answer.
    No text of the answer is shown, stored or logged.
- **U17 A high day** is one on which a chosen kind is known to reach `from_level` today.
- **U18 The line in two messages of `cave_heating`.** On a high day "Airing" (5.14) ends with "Pollen load today: medium to high.
  Shut the windows fully afterwards.", and the evening summer hint (5.15) with "Pollen load today: medium to high.", without advice.
  No other message changes.
  Without the entity, a known state or a high day there is no line.
- **U19 Pollen holds nothing back.** "Mould risk", "High humidity", "Airing" and the summer hints are judged, sent and timed as without it.
- **U20 The morning message,** only with `message: true`: on a high day at 07:00, or at the first moment until 10:00 at which that is known.
  "Pollen load today: medium to high.
  The dashboard shows which kinds."
  At most one a day, by the local date, which is stored before it is sent.
  Its id and tag are `cave_dwd_pollen`; it is removed when the day is over, also after a restart and when `message` was set to `false` meanwhile.
  When the block is taken out, one already sent stays until it is dismissed.
  It never asks for the TV.
- **U21 What nobody else is told.** The region is in the owner's file and its applied copy, mode 0600, and so in the backups; it is in no entity, attribute, store, log line, message, error, repair issue, diagnostics or output of `cave`, and not in the generated dashboard.
  The store holds every region's values alike.
  The chosen kinds may say something about a person: no message names one.
  They stand on the entity and so on the dashboard, which everybody with a login can open; the wall dashboards show nothing of pollen.
  Home Assistant writes every state with its attributes to its log at debug level, the kinds among them.
- **The dashboard.** Start view: one card, today and tomorrow by kind without those at 0, hidden while every chosen kind is known to be 0 on both days; with nothing known "Pollen: not known.", with the date of the last forecast when it is more than two days old.
  "More": every chosen kind for both days, the file's date, what is wrong with the service, and "Source: Deutscher Wetterdienst".

## 23. The TV

Added on 22 December 2026 by the owner's decision, built by work package 82, steps 1 to 3 (`tools/tv.py`, `homeassistant/packages/cave_tv.yaml`, its guide [docs/tv.md](tv.md)).
Section 22 is work package 83's.

The dashboard and the wall say whether the TV is on and what is playing, with play, pause, louder, quieter and off.
"Good night" and "Everything off" switch it off, and, where the household set it up, so does leaving (F17, added on 26 December 2026).
While it is on, it shows for a moment what a message said.
A lamp can follow a film (F13, step 3, added on 26 December 2026; off unless the household sets it up, and not yet seen on a real TV).
Two things switch the TV on, each only where the household set it up: the music when somebody comes home, while it is switched on (F8 to F12, added on 23 December 2026 with step 2), and a person's press of "Switch on" in the TV's room or on the floor plan (F16, added on 24 December 2026 with work package 104).

### 23.1 Path

The TV is reached on the home network by Home Assistant's own integrations: `androidtv_remote` (on or off, the app in front, the keys), optionally `cast` (title, app, `playing` or `paused`) and, for messages, `nfandroidtv` with the app "Notifications for Android TV" on the TV.
There is no integration of this system.
The dashboard generator writes the automations into a file of their own in the directory of generated automations.
The server contacts nothing on the internet for the TV; for the music it hands the TV a link on the home network, and the TV opens YouTube (F12).

The app takes messages from everybody on the home network, without a password and not encrypted. A message on the screen is therefore no proof that it comes from this system.

### 23.2 Rules

- **F1 One way to switch off.** `input_button.cave_tv_off`, "Everything off" and "Good night" start one automation, mode `single`.
  If the TV is `on` it calls `media_player.turn_off`.
  Off and on are one key of the TV, so the second key needs proof that `on` is current: it waits up to 20 seconds for the TV to report `on` anew and stay so for 5 seconds, then calls once more only if the state is `on`, never a third time, and rests 5 seconds.
  (The integration's library closes a silent connection after 16 seconds, so an `on` that lasts longer is a live one.)
  A press during the run does nothing.
  A restart of Home Assistant, or an apply that changes the TV's automations, during the wait ends the run without the second key.
- **F2 Only a press acts on off** (F11 and F17 press the button too); the music of F8 to F11 and the "Switch on" of F16 are the only other things that switch the TV.
  A TV that is `off`, `unavailable` or missing is left alone, and nothing is made up for later.
  A start, a reload and a restored state press nothing.
  The lamps keep their own automations.
- **F3 What the tile says.** Only the TV's own state decides between on and off.

  | The TV | The tile |
  |---|---|
  | `on`, and `cast` is `playing`, `paused` or `buffering` | The title and the app |
  | `on` otherwise | The app in front, if the table of names has it, else "On" |
  | `off` | "Off" |
  | `unavailable`, `unknown` or missing | "Off", and under it "Not reachable. Switch it on with its own remote control." |

  The last line is no fault: no message, no banner.
- **F4 A title is a stranger's text.** It and the app's name are cleaned (`cleaned`, section 6), cut at 80 characters and, on the heating dashboard, escaped for Markdown and HTML; the wall card shows them as text.
  A title of which nothing is left counts as none.
  No picture of it is shown.
- **F5 What somebody watches is nobody's business.** The recorder leaves out the domains `media_player` and `remote`, `input_text.cave_tv_parcels` and the automation "Cave: TV shows today's parcels", which runs with every start of the TV and keeps no trace; also the domain `notify`, whose entities' state is only the time of their last message.
  It also leaves out the automation "Cave: TV film lamp" (`automation.cave_tv_film_lamp`), which runs with a film and keeps no trace (F13): the lamp's own states stay recorded (B8).
  It also leaves out `input_button.cave_tv_on`, whose state is the time of its last press, and the automation "Cave: TV on" (`automation.cave_tv_on`), which keeps no trace (F16).
  Nothing of it is logged or sent, with one exception: where the TV is named in `leaving_note.also`, the note at leaving says its name while it is on, and nothing about what is playing (section 5.18, J8).
  A message that is shown leaves the record of its call, as every action of the home does: after a parcel message the database holds the carrier and the time window in `call_service` rows, for as long as it keeps history (section 11).
  Only leaving out that event type for the whole home would remove them; that is the owner's choice.
- **F6 It decides nothing.** The TV never counts as somebody being home.
- **F7 It may fail.** Nothing waits for the TV: not the heating, a lamp, a phone's message, `apply`, an update or the health check.
  "Device unavailable" (section 4.2) leaves out a device with an entity of `cast`, `androidtv_remote` or `nfandroidtv`, unless it has the label "Cave watch".
- **F8 What coming home is.** The arrival of B9: `binary_sensor.cave_home_occupied` from `off` to `on`.
  The helper of guest mode counts among the guest switches, so switching guest mode on starts no music (section 5.19, G7).
  A second person, a start, a reload and a return from `unavailable` are none.
  The TV makes noise, so all of this must hold too, or nothing happens:
  - **Somebody is seen.** An entity of `presence` itself says home, read as the heating reads it (section 5.4), and no entity of `presence` is `unavailable`, `unknown` or missing.
  - **The home was empty for an hour:** the sensor had been `off` for 60 minutes.
    With the default away delay the last phone was gone for an hour and a half, so a phone that lost the Wi-Fi for less, or a router that restarted, starts nothing.
    Nor does an arrival in the first hour after a start of Home Assistant or a reload of `cave_heating`.
  - **Nobody was there without a phone:** no lamp that B3 switches off has been on for more than 15 minutes; in a holiday's warm-up, a lamp with `lived_in` says nothing, since the look (B17) may have left it on (the arrival itself ends that holiday, so one that changed within the last 5 seconds counts like the warm-up); every guest switch (a room's `schedule` that is an `input_boolean`, or the helper of guest mode) is `off`; "Good night" was not pressed since 12:00.

  **What remains:** a listed phone that was off or out of the Wi-Fi for longer than that, while its owner sat at home without a lamp on, looks like an arrival.
  Nothing this system measures tells the two apart.
  F9 bounds it to the hours, a TV that is `off`, and once a day.
- **F9 It starts only if,** at that moment, and is not made up for later:
  - the switch is on and the time is from `from` to `until`;
  - the TV is `off`: not `on`, because somebody uses it, and not `unavailable`;
  - the home mode is `auto` or `off` and, with `holiday`, `sensor.cave_holiday` is not `holiday` (B9);
  - none of F1's three buttons was pressed in the last minute;
  - it has not run today, by its own `last_triggered`, which survives a restart.

  These and F8's are the automation's own conditions, so an arrival that starts nothing leaves no event and is not the day's one.
  In F8 and F9 an entity that is `unavailable`, `unknown` or missing starts nothing, with two exceptions: a button that was never pressed is `unknown` and counts as not pressed, and a lamp counts only while it is `on`.
- **F10 On, proof, volume, link.** Each step once, and no message when one fails.
  A TV that was switched off while YouTube played wakes in YouTube and goes on with the last video by itself, within a second or two of `on`: for a few seconds it is heard, at the receiver's or the TV's level.
  That video playing is not somebody's hand.
  1. **On:** `media_player.turn_on` on `tv`, and up to 20 seconds for `on`.
     On is the same toggle key as off, so there is never a second one, and 20 seconds are longer than the 16 after which the integration's library closes a silent connection.
  2. **Volume,** only with `volume`, as soon as the TV is `on` and `cast` answers: `media_player.volume_set` on `cast`.
  3. **Proof:** the TV stays `on` without a break until 5 seconds after `on`, and no other app comes in front than the one that stood 2 seconds after `on`.
     A change is somebody's hand: the run ends and leaves the TV alone.
     The integration's library names the app in a message of its own, after `on`, and after a start of Home Assistant the app is empty at first; so a change from an empty or missing app is never a hand.
     Going off counts at every moment.
  4. With `volume`, up to 10 seconds after setting it the level that `tv` reports must be at most 2 percent above it.
     If it is not, or `cast` did not answer, the TV is switched off again (by F1) and nothing plays.
     With `receiver: true` nothing is set and nothing is claimed.
  5. **The link,** only if in the same moment the TV is `on`, the switch is on and none of F1's buttons was pressed since the run began: `media_player.play_media` on `tv` with the type `url` and `vnd.youtube://<video>`, or for a playlist `vnd.youtube://www.youtube.com/watch?v=<video>&list=<playlist>` with a `<video>` of `starts` drawn at random for this run.
     The run before is not known without a new store, so the same song can come twice in a row.

  **Off wins over a start.** Once the TV is `on`, F1 switches it off and the run ends.
  Before that F1 finds no TV that is `on`; so the run remembers the press, and when `on` comes it presses `input_button.cave_tv_off` once instead of steps 2 to 5. **What is left:** somebody who presses the TV's own key in the same 2 to 4 seconds, before Home Assistant knows of it, can end with a TV that is off.
- **F11 What ends the music.** One tap: "Switch off", pause, "Everything off", "Good night" or the TV's own remote control.
  Nothing starts it again that day.
  With one `video`, the run otherwise waits for the first of the home becoming away (by the three edges of B3, or already away a minute after the link) and `minutes` after the link, and then presses `input_button.cave_tv_off`, so that F1 stays the one way to switch off.
  It does so **only if the music is still what plays:** the TV `on`, YouTube in front, `cast` `playing`, `paused` or `buffering`, and its title the music's.
  **The music's title** is the first one after the link that differs from the one that stood before the link while `cast` plays, or the one that stands 15 seconds after the link (the TV goes on with its last video at the wake, so an old title may stand for a moment, and that video may be the music itself).
  Where `cast` showed no title before the link, only the one at 15 seconds counts.
  The same title has to stand a minute after the link; if another does, somebody may have chosen it, and the run ends without any key.
  In every doubt the TV stays on.
  F17, where it is set up, switches it off on leaving all the same, whatever plays.
  Anything else is somebody's choice and is left alone; so is a TV whose title could not be read or cannot be now, and one that was switched off meanwhile (`off`, or `unavailable` for a minute).
  **With a playlist** the title changes with every song, so the music cannot be told from something a person chose, and no time ends it (`minutes` is refused): it plays until somebody switches it off, everybody leaves, or the TV stops by itself.
  No title is compared, so a video that somebody chose inside YouTube cannot be told from the next song.
  When the home becomes away, the run switches off only if the TV is `on`, `cast` `playing`, `paused` or `buffering`, and YouTube has stayed in front since the link; it waits for that for a day at most.
  The switch turned off ends no music.
  A restart of Home Assistant, or an `apply` that changes this automation, ends the run: the music goes on until somebody ends it.
- **F12 Who learns of it.** **Google:** the TV opens YouTube with the account on it, so Google learns when the music starts, which is when somebody comes home.
  The server sends the link to the TV only and tells nobody else.
  **This server:** when somebody comes home is recorded already (`binary_sensor.cave_home_occupied`).
  The recorder and the nightly thinning leave out the automation, and it keeps no trace.
  The calls stay in the `call_service` rows, as F5 says of every action, here with the video.
  **The video, the playlist and its songs** stand only in `cave/tv.yaml`, its applied copy, the automations made from them, those rows and the backups.
  An error names the field and never quotes the value.
- **F13 A lamp follows a film,** only with `film_lamp` in `tv.yaml`, off without it.
  When `cast` becomes `playing` in one of the `apps` while the TV and the lamp are `on`, the lamp goes off.
  "Becomes playing" is a change from `paused`, `idle` or `off` to `playing`, also over `buffering` (waited for up to 60 seconds): a `buffering` between two `playing` is no new film, so a lamp switched by hand during it stays.
  The same run then waits for the first of these:

  | First comes | The lamp |
  |---|---|
  | `cast` is `paused`, `idle` or `off` for 3 seconds, or the TV goes `off` | On again, if somebody is home as B9 has it |
  | Anything else changes the lamp; "Good night" or "Everything off"; the home becomes away; the `off_at` of the lamp's `dusk` | Is left alone |
  | `cast` or the TV is `unavailable` or `unknown` for 3 seconds; 5 hours | Stays off |

  Before it switches the lamp on again, the run checks once more that the lamp is still `off`, that neither off button was pressed and that `off_at` has not passed since it began, and that somebody is home.
  A lamp that was off when the film began is never switched on.
  A plug that does not report the lamp off within 5 seconds ends the run.
  A restart or a reload ends the run, and the lamp stays off.
  The music of F8 to F11 is no film: F13 does nothing in the first two minutes after `cave_tv_welcome` was triggered.
  It switches nothing but the lamp, and the automation keeps no trace.
- **F14 What the TV shows.** Anyone in the room reads it, so the list is closed. A new kind is added here first.
  - **Which:** a machine is done, a machine may have stopped, a dryer's short run (L15), the bins of the next day, the parcels expected today (F15), an open window (section 5.10: W3 with its repeats, W4 and the notice of a guess, W16; not W6, nor a reminder shown again after a restart, W7), and an official weather warning of level 3 or 4 (work package 83).
    Nothing else.
  - **When** (F15 has its own rule): only if the TV is `on` just before sending. Otherwise it is dropped, never shown later.
  - **Beside the phones, never instead.** What is sent to them does not change.
  - **The text** is the phones' own, without buttons: white space folded, `<`, `>` and `&` taken out, the title cut at 40 characters and the text at 160, after a whole word and with "…".
  - **How:** `nfandroidtv.send_message`, top right, 20 seconds, teal, not interactive, once, no second try. Two messages at the same time are shown one after the other.
- **F15 The parcels expected today,** only with `notify` and only with `sensor.cave_parcels` (section 19). No phone gets a message for them.
  - **What:** one message, "2 parcels today: DHL · Hermes 14:00–16:00".
    A parcel counts if its last expected day (`day_latest`, else `day`) is today, its status is `announced` or `out_for_delivery` and it is not overdue.
    At most ten.
    Never a shop, a product or a number.
  - **When:** when the TV has been `on` for 30 seconds, at any change of the sensor, at 07:00 and when the `notify` entity comes back.
    Sent only between 07:00 and 22:00, with the TV `on` for 30 seconds, `notify` available and the mailbox read (`mailbox: ok`).
  - **Once:** the helper holds the date and, per parcel shown, carrier and window, never the text.
    It is written before the message is sent.
    An entry that is gone is taken out without a message.
    After a crash a message can come twice, and so can a parcel that changes from Amazon to its carrier.

- **F16 The TV in its room,** only with `room` in `tv.yaml` or `tv` in `plan.yaml`.
  - **Where:** on the room's page and on every form of the floor plan the TV is a symbol or tile as a lamp's, lit while the TV is `on`, and on or off by its word or icon too, not by colour alone.
    `unavailable`, `unknown` or missing shows as off, with that it cannot be reached.
  - **Off:** a tap on a TV that is `on` presses `input_button.cave_tv_off` (F1).
  - **On:** a tap on a TV that is `off` presses `input_button.cave_tv_on`, without a confirmation, as for a lamp.
    The wall and the start view get the same "Switch on" while the TV is `off`.
    A tap on a TV that cannot be reached presses nothing and says "The TV cannot be reached. Switch it on with its remote."
  - **One key:** the automation `cave_tv_on` sends `media_player.turn_on` only if the state is exactly `off`, once, and then rests 20 seconds, in which a press does nothing.
    It waits up to 40 seconds for a run of F1 to end, whose second key would switch the TV off again, and gives up if one of F1's buttons was pressed meanwhile.
  - **With the music:** it does nothing within 20 seconds after a run of F8 began, and F9 starts no music while it is at work, so the two never send the key at the same time.
  - **Only a person:** nothing of the system presses `input_button.cave_tv_on`; "Everything off", "Good night" and leaving stay as they are.
  - **A second tap:** at the press the floor plan and the wall say that the TV is being switched on, and to tap again in half a minute if it stays off.
    For 5 seconds after it the plan takes no tap on the TV and the wall no "off", unless the press failed.
    Neither does the automation take a press within 20 seconds of its last run, also after it was reloaded.
  - **What is left:** an off button pressed in the 2 to 4 seconds between the key and the TV's `on` finds no TV that is `on`, and the TV stays on.
    The room's page and the start view use Home Assistant's own tiles: a second tap there just after the TV reports `on` is an off, and so is one on the plan or the wall when "on" had to wait for an off run and its 5 seconds are over.
- **F17 Off when everybody leaves,** only with `off_when_leaving: true` in `tv.yaml`, off without it.
  At each of the changes of B3 (section 18.3), and at no other, the automation presses `input_button.cave_tv_off` once.
  Each counts on its own: the away delay that ends after "Leaving now", or a holiday that begins while the home is away, switches off a TV that is on again by then.
  F1 does the rest: it alone sends a key, only to a TV that is `on`, so a TV that is `off`, `unavailable` or missing is left alone and nothing is made up for later, and a second press while it runs, as by the music of F11 at the same moment, does nothing.
  Nothing happens for a change from or to `unavailable` or `unknown`, nor at a start of Home Assistant or a reload, and, unlike B3 with a lamp, a TV that comes back `on` while the home is away is left alone.
  While guest mode is on the home counts as occupied, `away` is refused and a holiday waits (section 5.19), so nothing of this happens.
  **What it cannot know:** somebody without a phone is not seen, and "Leaving now" or a holiday that begins says away also while somebody still watches; the TV is then switched off, as the lamps are.
  Whoever switches it on again with its remote control within F1's 20 seconds loses it a second time, because F1 takes it for a lost key; "Switch on" (F16) waits for that by itself.
  It keeps its trace and is recorded as the lamps' automations are: it runs at every departure, with the TV on or off, and says nothing of what was watched.

### 23.3 Configuration and entities

The TV is optional: a home without its file has no tile and no automation. This section is a contract, like sections 19.4 and 21.3.

**The file** is `cave/tv.yaml` in the state directory, applied as `cave/.applied/tv.yaml` (sections 4.2 and 4.5), version 1, validated by `./cave apply` against the `heating.yaml` it is applied with, with each error named by its field, and checked again by the update's pre-check and by `cave restore`.
With `film_lamp` it is judged against the `lamps.yaml` applied with it too.
The validator is `tools/tv.py`.
Its keys; any other is refused:

| Key | Meaning |
|---|---|
| `version` | Required, `1`. |
| `name` | Required, shown on the dashboards. |
| `room` | Optional: the `id` of a room of `rooms` in `heating.yaml`, not of `watched_rooms`, which have no page (F16). |
| `tv` | Required: the `media_player` of `androidtv_remote`. |
| `cast` | Optional: the `media_player` of `cast`. |
| `notify` | Optional: the `notify` entity of `nfandroidtv`. Without it there are no messages on the TV. |
| `receiver` | Optional, `true` or `false` (default): the sound goes through a device that the TV cannot turn up or down. With `true` "louder" and "quieter" are gone from the tile, the wall and the neon card. |
| `welcome` | Optional mapping (F8 to F12). Needs `cast`, and `presence` in `heating.yaml`. Its keys: `video` or `playlist` with `starts`, `from`, `until`, `volume`, `minutes`. |
| `off_when_leaving` | Optional, `true` or `false` (default): the TV goes off when everybody leaves (F17). Needs nothing more: the home mode is in every home, `presence` and `holiday` add their moments. |
| `film_lamp` | Optional mapping (F13), no other key. Needs `cast`, and `lamps.yaml`: `lamp`, the `id` of one of its lamps, and `apps`, 1 to 20 names of apps as `cast` shows them (`app_name`), each once. |

The keys of `welcome`; any other is refused:

| Key | Meaning |
|---|---|
| `video` | Required without `playlist`, refused with it: the 11 characters (`A` to `Z`, `a` to `z`, `0` to `9`, `-`, `_`) that name a YouTube video, in quotes. No address: the generator writes `vnd.youtube://` before it, so the file can open nothing else on the TV. |
| `playlist` | Instead of `video`: the id of a public or unlisted playlist, 13 to 64 characters (`A` to `Z`, `a` to `z`, `0` to `9`, `-`, `_`), in quotes, never an address. |
| `starts` | Required with `playlist`, refused without: 1 to 50 videos of that playlist, each as `video` and each once. Each run starts with one of them, drawn at random. |
| `from`, `until` | Required, `HH:MM`, from `12:00` to `22:00`, `until` after `from`. No default. |
| `volume` | From 1 to 100, percent of the TV's own scale. Required without `receiver: true`, refused with it. |
| `minutes` | Optional, from 15 to 360, default 120: the longest it plays (F11). Refused with `playlist`. |

Refused are also one entity named twice, one of the system itself (object id `cave_...`) and one that `heating.yaml` names.
The one exception: the TV's `tv` entity may be named in `leaving_note.also` of `heating.yaml`, and nowhere else in that file (section 5.18, J8).

**The entities**

| Entity | What |
|---|---|
| `input_button.cave_tv_on` | "Switch on": pressed only by a person, on the dashboards and the floor plan (F16). In every home; only a TV in a room or on the plan has a key for it. |
| `input_button.cave_tv_off` | "Switch off": pressed by the dashboard and the wall card (`homeassistant/packages/cave_tv.yaml`), and by F10, F11 and F17. |
| `input_boolean.cave_tv_welcome` | "Music when coming home": off the first time, then as left (no `initial`). In every home; its tile is on "More" only with `welcome`. |
| `input_text.cave_tv_parcels` | The parcels shown today, "`2026-12-23\|dhl\|hermes 14:00-16:00`" (F15). In every home; empty without `notify`. |

**The field and the event.** `script.cave_notify` has an optional field `tv` (default `false`).
It goes along in the event `cave_notify_copy` as `tv`.
The event with `tv: true` shows the message on the TV.

**The automations,** in the file `tv.yaml` of the directory of generated automations:

| Id | Calls | When |
|---|---|---|
| `cave_tv_off` (`automation.cave_tv_off`) | `media_player.turn_off` on `tv` | F1, F2 |
| `cave_tv_on`, "Cave: TV on" (`automation.cave_tv_on`), `single` | `media_player.turn_on` on `tv`; only with `room` or a place on the plan | F16 |
| `cave_tv_film_lamp`, "Cave: TV film lamp" (`automation.cave_tv_film_lamp`), `single`, `stored_traces: 0` | `turn_off` and `turn_on` of the lamp's domain on that lamp; only with `film_lamp` | F13 |
| `cave_tv_leaving`, "Cave: TV off when the home becomes away" (`automation.cave_tv_off_when_the_home_becomes_away`), `single` | `input_button.press` on `input_button.cave_tv_off`, nothing else; only with `off_when_leaving` | F17 |
| `cave_tv_message` | `nfandroidtv.send_message` on `notify`; only with `notify` | F14 |
| `cave_tv_parcels` | the same and `input_text.set_value` on `input_text.cave_tv_parcels`; only with `notify` | F15 |
| `cave_tv_welcome`, "Cave: TV music when coming home" (`automation.cave_tv_music_when_coming_home`), `single`, `stored_traces: 0` | `media_player.turn_on` and `media_player.play_media` on `tv`, `input_button.press` on `input_button.cave_tv_off`, and only with `volume` `media_player.volume_set` on `cast`; only with `welcome` | F8 to F12 |

**The dashboard:** on the start view a card with F3's lines and, while the TV is `on`, a tile with the feature `media-player-playback` (controls `volume_down`, `media_play`, `media_pause`, `volume_up`) and "Switch off" (with `receiver: true` the controls are `media_play` and `media_pause` only), and with `welcome` the switch's tile on "More"; the wall and the neon card have the same, without the switch, drawn by `cave-tv-card.js` (section 10), which has no other service than those four on `tv` and `input_button.press` on the two helpers; the wall card itself calls none of them.
Neither has a tap or hold action on the TV, whose dialog has a power key.

## 24. The shopping list and the day's appointments

Added on 27 December 2026 by the owner's decision, built by work package 91 (`tools/household.py`, its guide [docs/shopping-list.md](shopping-list.md)).
The owner decided to build it without waiting for the trial of the guide: a local list, visitors may open it from the wall, nothing is put on it from a phone's "Share".
The day's appointments are built too, and are off until the file names a calendar; the wall shows nothing of them until the file says so.

### 24.1 Path

The list is Home Assistant's own Local to-do integration, on the server, without an account.
There is no integration, automation, message or entity of this system.
The dashboard generator reads the applied copy of `cave/household.yaml` and writes the number, the page and the wall's chip.
Another to-do entity, such as a cloud list's, can be named instead.

The appointments are those of up to six calendars that Home Assistant already has, local or external.
The generator writes the page, the start view's card, the wall's chip and one automation that asks the calendars anew.
The system stores no appointment and opens no connection of its own.

### 24.2 Rules

- **X1 The list is Home Assistant's.** The system stores no entry, copies none and sends none.
- **X2 Everybody in the home may do everything:** see, add, tick, delete. Home Assistant has no rights per list, so the guide says: no surprise presents there, and nothing about health.
- **X3 The wall shows a number, no entry.** A visitor who taps it gets the page and can read and change the list there; that is accepted for a shopping list, and `shopping_on_wall: false` takes the chip away.
  The wall card's closed list of actions (section 10) does not grow: the chip only navigates, under `/cave-heating`.
- **X4 An entry is text.** The system's own cards and templates print the number only.
  The built-in card shows the entries, and a note there is Markdown; only somebody with a login can write one.
  A picture written into a note is fetched by every device that opens the list, from the address in the note.
  Entries that come from outside are not taken: no automation listens to `mobile_app.share`, to a mail or to a message.
- **X5 What stays on the server.** The recorder keeps nothing of the list's state. The text of an added entry stays in the record of its action, up to 90 days, as every action of the home does.
- **X6 Backups.** The list is in every backup, the encrypted one outside the home included, and a deleted entry stays in the old ones. A restore brings back the list of that day.
- **X7 Nothing depends on it.** No list, a renamed one or one that cannot be read: the card and the chip say so, and everything else goes on. The health check does not look at it.
  A list file cut off half-way, as by a power cut while it is saved, is not recognised: it usually loads as an empty list.
- **X8 No message.** Nobody's phone rings because of an entry.
- **X9 External is a choice, with a price.** A local calendar sends and fetches nothing.
  An external one is read by Home Assistant's own integration: its provider sees the home's address and when it is read, and what is in the calendar comes into the home.
  The address of a calendar is a password; it is never written into `household.yaml`, a log or the repository.
- **X10 Everybody in the home sees every appointment,** on the page and in Home Assistant's own calendar page.
- **X11 The wall shows nothing by itself.** With `appointments_on_wall: none`, the default, the wall's configuration names no calendar.
  With `time` or `title` a visitor learns when somebody goes out, so both are a choice.
  Home Assistant sends the state of every entity to every logged-in browser, the title among a calendar's attributes: `time` keeps a title off the screen, not out of the browser.
- **X12 A title is a stranger's text,** because anybody can send an invitation.
  The wall card cleans it (`cleaned`, section 6), cuts it at 60 characters and shows it as text, in both looks; of a title of which nothing is left the time stays.
  No own card shows a place, a description or a link, and no template and no message gets a title.
- **X13 No calendar of this kind steers the home.** `apply` refuses a calendar that `holiday.calendar` (H1) or `days_off.public_holidays` in `heating.yaml` names too: an invitation would otherwise change the temperatures.
  The files are checked together.
- **X14 The next one only.** A calendar's state knows one appointment, the current or the next, so an all-day one can hide a later one on the wall.
  The chip says the earliest appointment with a time that starts later today, of all calendars, else that there is one all day, and is otherwise absent; it never says "nothing today".
  A running appointment with a time shows no chip.
- **X15 No reminder.** The phones do that.
- **X16 Old news is marked.** If a calendar is unavailable, unknown or missing, the start view's card says so, and never "no appointments".

### 24.3 The shopping list and the appointments: configuration and entities

**The file** is `cave/household.yaml` in the state directory, applied as `cave/.applied/household.yaml` (sections 4.2 and 4.5), optional, version 1, validated by `./cave apply`, with each error named by its field, and checked again by the update's pre-check and by `cave restore`.
Any other key is refused.

| Key | Meaning |
|---|---|
| `version` | `1`. |
| `shopping` | The `todo` entity of the list, such as `todo.shopping_list`. Required where `calendars` is not given. |
| `shopping_on_wall` | Optional, default `true`: the chip on the wall and in the neon look. Refused without `shopping`. |
| `calendars` | Optional: 1 to 6 `calendar` entities, each once, none that `heating.yaml` names (X13). |
| `appointments_on_wall` | Optional, default `none`: `none`, `time` or `title`. Refused without `calendars`. |

**The entities.** The system makes none.
It reads the state of `shopping`, the number of open entries; the entries are in no attribute.
Of each calendar the wall card reads the state and the attributes `message`, `all_day`, `start_time` and `end_time`.

**The page and the card.** The page `/cave-heating/appointments` is a subview with Home Assistant's `calendar` card as a list of the week; the start view has a card that opens it.

**The automation.** With `calendars` the generator writes `cave/.automations/household.yaml` with one automation, `cave_household_calendars`: every hour from 06:00 to 22:00, 17 times a day, `homeassistant.update_entity` for the calendars, and never because of a start or a reload.
A remote calendar is otherwise read once a day.
Without `calendars` there is no such file.

**Texts.**

| English | German |
|---|---|
| Shopping list | Einkaufsliste |
| 5 to buy | 5 offen |
| Nothing to buy | Nichts offen |
| List not reachable. Look under Settings, Devices & services. | Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |
| Appointments | Termine |
| Next at 15:00 | Nächster um 15:00 Uhr |
| Next today, all day | Heute, ganztägig |
| Calendar not reachable. Look under Settings, Devices & services. | Kalender nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |
