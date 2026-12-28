# cave_system

Local-first home automation for a flat in Germany, heating first. Every radiator is controlled per
room: on a schedule, paused while a window is open, set back while nobody is home, with a boost
button. Home Assistant provides the device support, the web UI and the phone apps; this repository
provides the deployment, the heating logic, the heating dashboard, simulated devices for testing,
and the pipeline that ships tested changes to the server.

Everything runs on a small server at home, and heating, garage door, cooling and lamps are controlled
without the internet. The server fetches its updates over it; push notifications and some optional
parts use it too, a few of them a maker's cloud, and each is off until you set it up. What leaves the
home, and who learns it, is in one table:
[what leaves the home](docs/concept.md#101-what-leaves-the-home-and-what-comes-in). The reasons for
each decision are in the [concept](docs/concept.md).

## What it needs

| | |
|---|---|
| A server | A mini PC (Intel N100 or N150, 8 GB or more, SSD) or a Raspberry Pi 4 or 5 with 4 GB or more, running Debian 13 or Raspberry Pi OS 64-bit. |
| Radiator thermostats | Sonoff TRV Gen2 or TRVZB, Bosch Thermostat II [+M], or FRITZ!Smart Thermo 302, for hot-water radiators. |
| Room sensors and window contacts | Sonoff SNZB-02P and SNZB-04P; with FRITZ! thermostats also FRITZ!Smart Control 440 and 350. |
| A Zigbee coordinator | SMLIGHT SLZB-06MG24 over Ethernet. Not needed for FRITZ! devices alone. |
| A FRITZ!Box | For FRITZ! thermostats, for knowing which phones are at home, and for the VPN to reach the system from outside. |
| Internet access to GitHub | The server clones this public repository and pulls tested releases from it over HTTPS. No GitHub account and no key are needed; an account only to report an issue. |

What to buy, how many, in what order and for roughly how much is in [hardware.md](docs/hardware.md).

**A home with FRITZ! thermostats only** needs the server, a FRITZ!Box with DECT and one
FRITZ!Smart Thermo 302 per radiator: no coordinator, no Zigbee device. It heats on schedules, sets
back while nobody is home and has the boost. A FRITZ!Smart Control 440 in a room adds regulation on
the room's temperature (through the FRITZ!Box) and the humidity warnings, and a FRITZ!Smart Control
350 per window the window pause; without them the thermostat's own window detection closes its
valve instead. [hardware.md](docs/hardware.md#a-home-with-fritz-thermostats-only) says what to buy,
and each guide says what it means for such a home.

## From nothing to a heated flat

Do these in order, once. Each guide is written to be read from its top and acted on.

| Step | Guide | Result |
|---|---|---|
| 1. Try it without hardware | [The demo](docs/demo.md) | The whole system with simulated devices on any machine with Docker, in a few minutes. |
| 2. Buy | [What to buy](docs/hardware.md) | The base first, then a trial room. |
| 3. Install the server | [Installing the system](docs/install.md) | A running, set-up Home Assistant with its broker, a nightly update and a nightly backup. |
| 4. Pair and describe the rooms | [Pairing devices and describing rooms](docs/pairing.md) | Thermostats and sensors paired, rooms applied, each thermostat checked. |
| 5. Phone and access from outside | [Phone, presence and remote access](docs/phone-and-remote.md) | The app, notifications, heating set back when nobody is home, the FRITZ!Box VPN. |
| 6. Check what only hardware can show | [Hardware acceptance](docs/hardware-acceptance.md) | A checklist, worked through once. |

Afterwards: [updates, backups and what to do when one fails](docs/operations.md), [the heating dashboard
and the notifications](docs/dashboard-and-notifications.md), and [what is tested on which
device, and how to check a real one](docs/devices.md). Optional, from the first month on: [what
the heating costs](docs/costs.md), from the heat cost allocators' readings and the landlord's
bill; a home without a cost configuration has none of it. The same guide says how to ask, after
a change, whether the radiators counted less. Optional, after step 6: [the garage
door](docs/garage-door.md), a Hörmann opener driven by a Shelly 1 Gen4, opened from the dashboard
and on arrival, with its own checklist (deprecated for the moment: it is not developed further); a
home without a garage door configuration has none of it.
Optional, after step 6: [cooling](docs/cooling.md) with a Midea PortaSplit, by the room's
temperature and a schedule, quiet at night and off while nobody is home, with one cloud login to
add the unit and its own checklist; a home without a cooling configuration has none of it.
Optional, after step 6: [lamps](docs/lamps.md) on Shelly plugs, switched from the dashboard and
the phone and off when nobody is home, with its own checklist; a home without a lamps
configuration has none of it.
Optional, after step 6: an [indoor camera](docs/cameras.md) (Ring, through its maker's cloud), a
message on movement while nobody is home, detection off while somebody is, the live picture on a
tap, with its own checklist; no alarm system, and a home without a camera configuration has none
of it.
Optional, after step 6: [laundry](docs/laundry.md), a notification when the washing machine or
the dryer is done, from the power its smart plug measures, which nothing ever switches, with its
own checklist; a home without a laundry configuration has none of it.
Optional, after step 6: [parcels](docs/parcels.md), the dashboard shows which parcels are on their
way, from the carriers' e-mails; a home without a parcels configuration has none of it. And
[a shopping list](docs/shopping-list.md): one list for both, on the phones and, if you like, the dashboards, with the day's appointments as a further option. And
[bin days](docs/bins.md): a message the evening before a collection, from the city's calendar file. And
[weather warnings](docs/weather-warnings.md): the German weather service's warnings on the phone and the
dashboard, with the open windows before a storm, and, if you like, the pollen forecast;
[the TV](docs/tv.md): what is on, off with "Good night", short messages on the screen while it
is on and, if you like, a lamp that goes off while a film plays. And [the server is silent](docs/server-silent.md): a script on a lamp's plug sends a message when the
server is off or hangs, which the server cannot tell itself.

**A phone is lost, or somebody knows a password?** [When a secret leaks](docs/when-a-secret-leaks.md) says
what to do first, and how every secret of the system is changed.

Optional, after step 3: [a backup outside the home](docs/offsite.md), the newest backup encrypted on
storage elsewhere, tested once a month.

Optional, after step 4: [Bluetooth room sensors](docs/bluetooth-sensors.md), cheap thermometers
with custom firmware, read through the server's own Bluetooth or an ESP32, which show a room's real
temperature and humidity, and with `sensor_correction: true` in the room's entry bring a FRITZ!
thermostat's room to its target on that temperature; a server not told to install Bluetooth has
nothing of it.

## The demo

`./cave demo` starts the whole system with simulated devices (four rooms with Zigbee and FRITZ!
thermostats, room sensors and window contacts, one of them a room with a FRITZ! thermostat and
nothing else, and a winter garden that is only watched; the optional parts that need no service
outside are on; timings in seconds), and says where to open it. It needs only Docker and a checkout of this repository, not
a server and not hardware. [docs/demo.md](docs/demo.md) says what to look at and how to open a
window, turn a dial or take a thermostat offline from the command line.

## Documentation

| Document | For |
|---|---|
| [Concept](docs/concept.md) | What is built and why; the contracts between the parts |
| [Work packages](docs/work-packages.md) | How the build was split up, implemented and reviewed |
| [`cave_heating`](custom_components/cave_heating/README.md) | The heating integration: the file format, the entities, the services |
| [`cave_costs`](custom_components/cave_costs/README.md) | The costs integration, optional: the file format, the figures, the entities, the services |
| [`cave_garage`](custom_components/cave_garage/README.md) | The garage door's integration, optional: the file format, the entities, the services, the rules |
| [`cave_cooling`](custom_components/cave_cooling/README.md) | The cooling integration, optional: the file format, the entities, the reasons, the services, the rules |
| [`cave_laundry`](custom_components/cave_laundry/README.md) | The laundry integration, optional |
| [`cave_update`](custom_components/cave_update/README.md) | The update and the check for a release in Home Assistant |
| [Parcels](docs/parcels.md), [bin days](docs/bins.md), [weather warnings](docs/weather-warnings.md) | The guides of the optional integrations without a README of their own; batteries and pushed messages are in [the dashboard and notifications](docs/dashboard-and-notifications.md) |
| [`cave` command](ops/README.md) | The command-line tool and how a command is added |
| [Simulated devices](sim/README.md) | Every simulated topic and endpoint, and the differences from the real devices |

## Development

Everything runs through [uv](https://docs.astral.sh/uv/) and `make`. The only prerequisites are `uv` and `make`; uv installs Python 3.14 and every tool, including ShellCheck and actionlint, from `uv.lock`. Docker is needed for the stack and the demo, never for `make check`.

```sh
make setup   # install Python 3.14 and all dependencies
make check   # lint, type check and tests: everything that can run locally
```

| Command | Does |
|---|---|
| `make setup` | `uv sync --locked`: create `.venv` from `uv.lock` |
| `make lint` | Ruff (lint and format check), yamllint, ShellCheck, actionlint, zizmor |
| `make format` | Apply Ruff fixes and formatting |
| `make typecheck` | mypy `--strict` on `custom_components`, `sim`, `tools` and `security`; `ops` and `cave` against Python 3.11 |
| `make test` | pytest with coverage: the unit tests, the device tests, and the check that the documentation matches the repository (below); after the whole suite, the [floors of the coverage](docs/work-packages.md#shared-files) |
| `make test-py311` | The tests of the `cave` command (`tests/ops`) on Python 3.11, without Home Assistant |
| `make versions` | Home Assistant's version in `uv.lock`, `compose.yaml` and `ci.yml`, and its client libraries, agree |
| `make check` | `lint`, `typecheck`, `test`, `test-py311` and `versions`: everything that can run locally |
| `make scan` | The security scan's parts that need no Docker; they ask the network, so `check` does not run them ([docs/operations.md](docs/operations.md), "The security scan") |

Configuration lives in `pyproject.toml` (dependencies, pytest, Ruff, mypy) and `.yamllint`. The pipeline is `.github/workflows/ci.yml`; the one check to wait for is `ci-ok`. The stack itself (`./cave up`, [docs/install.md](docs/install.md)) and the demo need Docker (the `cave` command, [ops/README.md](ops/README.md), needs only Python 3.11 or newer for `init`, `help` and `version`); hassfest, Home Assistant's validator for integrations, and the `e2e` job (the stack check, the simulator check, the demo and its scenarios, and the heating dashboard opened in a real browser, whose screenshots are an artifact of the run) run only in the pipeline, so a green `make check` does not replace a green pipeline. After editing dependencies in `pyproject.toml`, run `uv lock`.

Contributors and coding agents: see [CLAUDE.md](CLAUDE.md) for the delivery rules; the concept and work packages linked above say what is being built and how.

**The documentation is checked.** `tests/docs/test_documentation.py` runs with `make test`: every relative link in a Markdown file must resolve (including the heading it names), every `cave` command and option written in code must exist, and every path of the repository written in code must exist. Rename a file, remove a command or mistype one in a guide and `make check` says where.

**The browser check.** `tests/e2e/dashboard_browser.py` opens the heating dashboard of a running demo in headless Chromium, at a desktop and a phone width, and fails if a card shows an error. To run it against your own demo, install the browser once and point it at the demo: `uv run playwright install chromium`, then `uv run python tests/e2e/dashboard_browser.py --user owner --password <the demo's CAVE_HA_OWNER_PASSWORD from its demo.env> --thermostat climate.cave_living_room --out screenshots` ([docs/demo.md](docs/demo.md#the-browser-check) has the rest).

## Licence

[Apache License 2.0](LICENSE). The font of the wall dashboard's neon look, Rajdhani by the Indian Type Foundry, is
under the [SIL Open Font License 1.1](homeassistant/www/fonts/OFL.txt). Security problems: see [SECURITY.md](SECURITY.md); please do not open a public issue
for one.
