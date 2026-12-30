# Simulated devices (`sim/`)

Software stand-ins for every device of concept section 3.1 that is marked as simulated, faithful
enough that Home Assistant's own MQTT, FRITZ!SmartHome, Shelly and Midea integrations accept them. They
power the tests (in-process, through `cave_sim.testing`), the demo and the end-to-end tests (as
the `sim` container of `compose.sim.yaml`). They are never used at home.

| Part | What it stands in for | Module |
|---|---|---|
| Zigbee2MQTT stand-in | Zigbee2MQTT 2.14.3 with Sonoff TRV-ZBT, TRVZB, SNZB-02P, SNZB-04P and Bosch BTH-RA | `cave_sim.zigbee` |
| Fake FRITZ!Box | The FRITZ!Box's login and smart-home HTTP API with FRITZ!Smart Thermo 302 thermostats, FRITZ!Smart Control 440 room sensors, FRITZ!Smart Control 350 window contacts, and FRITZ!Smart Energy 200 and 201 plugs with a washing machine's or a dryer's scripted cycle (concept section 17) | `cave_sim.fritz` |
| Simulated Shelly and garage door | A Shelly 1 Gen4 (its RPC over a WebSocket) wired to a Hörmann SupraMatic E of series 2 and its door (concept section 13) | `cave_sim.shelly` |
| Simulated plugs of the lamps | Shelly Plug M Gen3 plugs (the same RPC, with their meters, their own button and LEDs), each with a lamp behind it (concept section 18) | `cave_sim.shelly.plug` |
| Simulated PortaSplit | A Midea PortaSplit air conditioner, or the PortaSplit Cool without heat, on the local network: discovery, the encrypted version 3 connection and its air-conditioner messages, the unit's own regulation and its faults (concept section 14) | `cave_sim.midea` |
| Allocators by radio | QUNDIS Q caloric 5.5 heat cost allocators in C mode and neighbours in range: their wireless M-Bus telegrams as `rtl_wmbus` prints them, which the real wmbusmeters reads (concept section 15.3, work package 30) | `cave_sim.wmbus` |
| Outdoor temperature sensor | Met.no's weather entity, in the demo and the end-to-end tests: an MQTT-discovery sensor with the home's outdoor temperature (concept section 5.7) | `cave_sim.outdoor` |
| Room model | Rooms whose temperature follows valve openings, open windows, an air conditioner and the outdoor temperature | `cave_sim.room` |
| Synthetic seasons | One room of the room model through weeks or months of weather and a heating schedule, with the heat it really got, for the tests of the heating's estimate and calculator (work package 28) | `cave_sim.season` |
| Control API | HTTP endpoints to steer and read the simulation | `cave_sim.control_api` |
| Home description | Which rooms and devices exist (`sim/demo/home.yaml`) | `cave_sim.home` |
| Test interface | A simulated home inside Home Assistant's test harness | `cave_sim.testing` |

Everything timed (reporting intervals, the room model, the FRITZ! reporting delay, the Sonoff's and
the Bosch's sensor time-outs, the republish after Home Assistant's birth message) runs on
a clock (`cave_sim.clock`) that tests drive; nothing sleeps.

## Running it

In the demo and the pipeline it runs as the `sim` service of `compose.sim.yaml`, built from
`sim/Dockerfile` (build context: the repository root). By hand, from the repository root:

```sh
CAVE_FRITZ_PASSWORD=some-password CAVE_SIM_MQTT_HOST=127.0.0.1 PYTHONPATH=sim uv run python -m cave_sim
```

| Variable | Meaning | Default |
|---|---|---|
| `CAVE_SIM_HOME` | The home description | `sim/demo/home.yaml` |
| `CAVE_SIM_MQTT_HOST` | MQTT broker host | `mosquitto` |
| `CAVE_SIM_MQTT_PORT` | MQTT broker port | `1883` |
| `CAVE_MQTT_USER`, `CAVE_MQTT_PASSWORD` | Its broker login. `compose.sim.yaml` gives it its own, `simulator` with `CAVE_MQTT_SIM_PASSWORD` of the demo's `demo.env` (concept section 4.2); the broker's access control list lets that login use the topics of the devices it simulates and nothing else ([operations.md](../docs/operations.md#the-brokers-logins)). The smoke test (`python -m cave_sim.smoke`) plays Home Assistant and is given Home Assistant's | none |
| `CAVE_FRITZ_USER` | User the fake FRITZ!Box accepts (concept section 4.2) | `cave` |
| `CAVE_FRITZ_PASSWORD` | Its password; required | — |
| `CAVE_SIM_BIND` | Address the HTTP servers listen on | `0.0.0.0` |
| `CAVE_SIM_FRITZ_PORT` | Fake FRITZ!Box port | `8480` |
| `CAVE_SIM_CONTROL_PORT` | Control API port | `8481` |
| `CAVE_SIM_SHELLY_PORT` | The simulated Shelly's port, served only when the home has a garage door | `8482` |
| `CAVE_SIM_PLUG_PORT` | The first plug's port; the plugs are served in the order of the home description, each on the port after the one before (the demo's two on `8483` and `8484`) | `8483` |
| `CAVE_SIM_MIDEA_PORT` | The simulated PortaSplit's TCP port, served only when the home has one | `6444` |
| `CAVE_SIM_LOG_LEVEL` | Log level | `INFO` |

With a PortaSplit the simulator also answers Midea discovery on UDP port 6445 of
`CAVE_SIM_BIND`; the port is not configurable, because the client always sends there.

`python -m cave_sim.smoke` (same variables, plus `CAVE_SIM_SMOKE_HTTP_HOST`, default `127.0.0.1`)
checks a running simulator; the simulator check of the pipeline's `e2e` job uses it.
`python -m cave_sim.midea.probe [host]` sends Midea discovery to `host` (default `127.0.0.1`) as
Home Assistant does, and prints the appliance ID and TCP port of the reply, which has to come from
`host` itself; the same check runs it from the host network against the published UDP port.

Home Assistant connects the FRITZ!SmartHome integration to `http://127.0.0.1:8480` with
`CAVE_FRITZ_USER` and `CAVE_FRITZ_PASSWORD`. The simulator publishes into the broker as
Zigbee2MQTT would, so Home Assistant's MQTT integration needs nothing special. Home Assistant's
Shelly integration is set up with the host `127.0.0.1` and the port `8482`, as a person enters a
device's address in its config flow, and once more for each plug, with its own port (`8483` and
`8484` in the demo), each an entry of its own; `cave demo` does that through `bootstrap`, whose
setting `shelly` takes one device or a list of them. Home Assistant's
Midea integration is set up with its manual config flow: the appliance ID, the address
`127.0.0.1`, the port `6444`, protocol 3, the model and subtype, and the unit's token and key,
which `cave demo` passes to `bootstrap` (setting `midea`); the flow first discovers the unit on
UDP port 6445, whose reply Docker's published UDP port carries back from `127.0.0.1`.

## The home description

```yaml
outdoor_temperature: 5.0          # optional, °C
heat_hours: "05:00-23:00"         # optional: the boiler's day, local time; no heat outside it
fritzbox:
  report_delay: 0                 # seconds until a new setpoint is reported; 0 = at once
  window_target: unchanged        # what <tsoll> shows during window open mode: unchanged or off
  locked_command: refuse          # sethkrtsoll while locked: refuse (HTTP 400) or ignore (200, no effect)
  power_refresh: 120              # seconds between two readings of a plug's power, 1 to 600
fritz_plugs:                      # optional: FRITZ! plugs, each with a washing machine or a dryer
  - name: Waschmaschine           # the FRITZ! device name; the entity IDs follow it
    model: FRITZ!Smart Energy 200 # or FRITZ!Smart Energy 201 (no temperature)
    ain: "11657 0000001"          # optional; derived from the name otherwise
    standby: 0.8                  # optional: W the machine draws while no cycle runs, 0 to 50
    "on": true                    # optional: the switch at the start
zigbee2mqtt:                      # optional
  passive_timeout_minutes: 1500   # until a silent battery device shows as unavailable
  device_options: {}              # Zigbee2MQTT's device_options; default: those of compose.yaml
rooms:
  - id: living_room               # used by the control API
    name: Wohnzimmer
    temperature: 19.0             # optional start values
    humidity: 50
    heating_per_hour: 2.0         # optional room-model rates, see below
    loss_per_hour: 0.1
    window_loss_per_hour: 2.0
    radiator_bias: 2.0            # optional: K a thermostat's own sensor reads above this room beside
                                  # a fully open radiator, 0 to 15 (a radiator in a cove: more)
    devices:
      - model: TRV-ZBT            # TRV-ZBT, TRVZB, BTH-RA, SNZB-02P, SNZB-04P, "FRITZ!Smart Thermo 302",
                                  # "FRITZ!Smart Control 440" or "FRITZ!Smart Control 350"
        name: Wohnzimmer Heizung Fenster   # the Zigbee2MQTT friendly name or the FRITZ! device name
        ieee: "0x00158d0000000101"         # optional (Zigbee); derived from the name otherwise
        ain: "13979 0000001"               # optional (FRITZ!); derived from the name otherwise
        external_sensor: Wohnzimmer        # optional (FRITZ!Smart Thermo 302): a 440 of this room, by name,
                                           # as the box's automatic offset; default none
        sensor_bias: 1.5                   # optional (FRITZ!Smart Thermo 302): K its own sensor reads
                                           # above the room besides the radiator's warmth; default 0
garage_door:                      # optional: a Shelly 1 Gen4 on a Hörmann SupraMatic E series 2
  name: Garage                    # the Shelly's device name; Home Assistant's entity IDs follow it
  mac: "02CA0E000021"             # optional, 12 hex digits; derived from the name otherwise
  password: null                  # optional: the device password (authentication on)
  travel_time: 15                 # seconds from one end position to the other; at most 60
  open: false                     # where the door starts: closed (false) or open
  locked: false                   # the door's bolt: a locked door does not move
  contact: none                   # none, wire_broken, stuck_closed or magnet_shifted
  opens_after_power_cut: true     # the opener's first impulse after a power cut opens
  shelly_powered_by_opener: true  # a power cut of the opener is the Shelly's too
  shelly:                         # the Shelly's settings; one left out keeps the device's own
    input_type: switch            # switch or button
    input_invert: false
    in_mode: detached             # follow, flip, detached, activate or momentary
    initial_state: "off"          # off, on, restore_last or match_input (quote off and on)
    auto_off: true
    auto_off_delay: 1             # seconds
plugs:                            # optional: Shelly Plug M Gen3 plugs, each with a lamp, see below
  - name: Wohnzimmer Lampe        # the plug's device name; Home Assistant's entity IDs follow it
    mac: "02CA0E0000A1"           # optional, 12 hex digits; derived from the name otherwise
    password: null                # optional: the device password (authentication on)
    power: 7.5                    # optional: the lamp's watts while on, 0 to 3000; default 7.5
    "on": false                   # optional: the relay at the start (quote the key); default false
    initial_state: restore_last   # optional: off (the default, as the plug comes), on or restore_last
outdoor_sensor:                   # optional: an outdoor temperature sensor, see below
  name: Balkon                    # its device's name, default Outdoor; the entity ID follows it
portasplit:                       # optional: a Midea PortaSplit (cave_sim.midea)
  room: bedroom                   # the room it stands in and cools
  device_id: 150673205697265      # optional; the appliance ID, derived from the room otherwise
  mac: "02239F34E03E"             # optional; derived from the appliance ID otherwise
  token: "<128 hex digits>"       # optional; derived from the appliance ID otherwise
  key: "<64 hex digits>"          # optional; derived from the appliance ID otherwise
  model: "00000Q16"               # optional; the model code in its serial number
  subtype: 44204                  # optional
  power: false                    # how it starts: on or off, its mode and its target
  mode: cool                      # auto, cool, dry, heat or fan_only
  target: 24
  settings:                       # its behaviour; every key optional (see below)
    variant: portasplit           # portasplit, or portasplit_cool: no heat
allocators:                       # optional: heat cost allocators received by radio, see below
  interval: 450                   # seconds between two telegrams of each device
  devices:                        # ours: the costs' allocators
    - serial: "90000004"          # eight digits, invented
      installed: 2026-01-01       # it counts from this day
      reference_date: "12-31"     # MM-DD, default 12-31
      units_per_day: 12           # on a day of January; other months by their share, see below
      key: "0123456789ABCDEF0123456789ABCDEF"   # optional: encrypted (OMS mode 5) with this key
      manufacturer: QDS           # optional, three letters, default QDS
  neighbours:                     # devices in range that are not ours, with the same keys
    - serial: "91000001"
      installed: 2020-10-01
```

`outdoor_sensor: null`, or no key, means no outdoor sensor; `outdoor_sensor: {}` one named `Outdoor`.

`heat_hours` (work package 38, for the learning pre-heat of concept section 5.9) is the building's
boiler's day, `"HH:MM-HH:MM"` in quotes, the start before the end, in the time zone the simulator
runs in (`TZ`, Europe/Berlin without it): outside it an open valve gives a room no heat, as
the owner's home showed with no rise of its thermostats' readings between about 23:00 and 05:00.
Left out, the boiler heats around the clock, as before. `"5:00-23:00"`, an end before the start
or anything else is refused with the key's name.

A FRITZ!Smart Control 440 reads its room's temperature and humidity; a FRITZ!Smart Control 350 is
the window it sits on, which the control API opens and closes (`window`), as for a SNZB-04P. Both
have an AIN of their own; the 350's alarm is its unit `<AIN>-1`. `external_sensor` and
`sensor_bias` are accepted only on a FRITZ!Smart Thermo 302, and `external_sensor` only with the
name of a 440 in the same room; anything else is refused with the field's path. Home Assistant's
entity IDs for a 440 named `Wohnzimmer` are `sensor.wohnzimmer_temperature`, `_humidity` and
`_battery`, and for a 350 named `Wohnzimmer Fenster` `binary_sensor.wohnzimmer_fenster_alarm`
and `sensor.wohnzimmer_fenster_battery`. The tests' homes with them are
`tests/fritz_home/home_with_sensors.yaml` and those of `tests/devices/rig.py`; the demo home has
none.

`allocators` left out means none, and `GET /api/allocators` answers 404. An allocator counts
`units_per_day` on a day of January and a share of it on other days (`SEASON` in
`cave_sim/wmbus/allocator.py`: 0.9 in February down to 0.15 in May, nothing from June to August,
0.1 in September up to 0.9 in December), spread evenly over the day, plus what the control API
adds. Its display, and so each telegram, shows the current value (since the end of the last
reference date, or since it was installed), the reference-date value with its date and last
month's value with the month's last day, as concept section 15.2 describes; a value it has not
reached yet is sent as zero with the date `FFFF`. A neighbour of the same make must not have the
serial number of one of ours; one of another make may, as a real one can.

`plugs` left out means none, and `GET /api/plugs` answers `{}`. A plug's slug, its ID in the
control API, is its name as Home Assistant makes the start of an entity ID from it: lower case,
accents dropped, every other run of characters an underscore (`Wohnzimmer Lampe`:
`wohnzimmer_lampe`, so `switch.wohnzimmer_lampe`). Slugs and the MAC addresses of all Shellies of
the home, the garage door's included, must be unique; a MAC derived from the name starts with
`02` (locally administered). An unquoted `on` is a boolean to YAML, also as a key, and is read as
`on`; the same for `initial_state: off` and `on`. `initial_state` defaults to `off`, what
the real plugs came with (seen on the owner's devices, 17 December 2026); rule B2 asks for
`restore_last`, which the lamps' guide has the owner set, so a test of the rule sets it. The
plug's other settings keep what its fixture has (see "The simulated plugs" below).

A setting left out of `shelly:` keeps what the device's fixture has, which stands for a device as it
comes: `in_mode: follow`, `initial_state: match_input`, `auto_off: false` (assumed, see "The
simulated Shelly" below). With those the relay follows the contact and the door moves by itself,
which is what rule G7 of concept section 13.3 guards against; a home that means the door to be
safe names every setting, as the demo home does.

A device's ID in the control API is its name in lower case with runs of whitespace replaced by an
underscore, the same rule Zigbee2MQTT applies to build entity IDs. A contact sensor is a window of
its room.

### The demo home and its entity IDs

`sim/demo/home.yaml` has five rooms that together use every simulated model and both device
families. The fifth, the winter garden (`winter_garden`), has a SNZB-02P (`Wintergarten`:
`sensor.wintergarten_temperature`, `sensor.wintergarten_humidity`, `sensor.wintergarten_battery`)
and no thermostat: `heating.yaml` names it under `watched_rooms`. The fourth, the hall, has a FRITZ! thermostat and nothing else, as a home without Zigbee
has; its card on the demo's dashboard is the one the browser check shows for such a room. The names
follow the example of concept section 5.1 and fix the entity IDs below, which
`sim/demo/heating.yaml` (WP6) and the device tests (WP7) refer to. Change names only together with
those files. Tests assert the main ones (`tests/sim/test_home_assistant_mqtt.py`), the rooms
(`tests/sim/test_room_and_home.py`, `tests/sim/test_control_api.py`) and that `heating.yaml` names
only entities the simulators produce (`tests/demo/`).

| Room (`id`) | Device (control-API ID) | Model | Entity IDs the heating logic uses |
|---|---|---|---|
| Wohnzimmer (`living_room`) | Wohnzimmer Heizung Fenster (`wohnzimmer_heizung_fenster`) | TRV-ZBT | `climate.wohnzimmer_heizung_fenster`, `number.wohnzimmer_heizung_fenster_external_temperature_input`, `select.wohnzimmer_heizung_fenster_temperature_sensor_select`, `switch.wohnzimmer_heizung_fenster_open_window`, `sensor.wohnzimmer_heizung_fenster_battery` |
| | Wohnzimmer Heizung Tuer (`wohnzimmer_heizung_tuer`) | TRVZB | `climate.wohnzimmer_heizung_tuer`, `number.wohnzimmer_heizung_tuer_external_temperature_input`, `select.wohnzimmer_heizung_tuer_temperature_sensor_select`, `switch.wohnzimmer_heizung_tuer_open_window`, `sensor.wohnzimmer_heizung_tuer_battery` |
| | Wohnzimmer (`wohnzimmer`) | SNZB-02P | `sensor.wohnzimmer_temperature`, `sensor.wohnzimmer_humidity`, `sensor.wohnzimmer_battery` |
| | Wohnzimmer Fenster (`wohnzimmer_fenster`) | SNZB-04P | `binary_sensor.wohnzimmer_fenster_contact`, `sensor.wohnzimmer_fenster_battery`, `binary_sensor.wohnzimmer_fenster_battery_low` |
| Schlafzimmer (`bedroom`) | Schlafzimmer Heizung (`schlafzimmer_heizung`) | BTH-RA | `climate.schlafzimmer_heizung`, `number.schlafzimmer_heizung_remote_temperature`, `switch.schlafzimmer_heizung_window_detection`, `select.schlafzimmer_heizung_operating_mode`, `sensor.schlafzimmer_heizung_battery`, `binary_sensor.schlafzimmer_heizung_battery_low` |
| | Schlafzimmer (`schlafzimmer`) | SNZB-02P | `sensor.schlafzimmer_temperature`, `sensor.schlafzimmer_humidity`, `sensor.schlafzimmer_battery` |
| | Schlafzimmer Fenster (`schlafzimmer_fenster`) | SNZB-04P | `binary_sensor.schlafzimmer_fenster_contact`, `sensor.schlafzimmer_fenster_battery`, `binary_sensor.schlafzimmer_fenster_battery_low` |
| Bad (`bathroom`) | Bad Heizung (`bad_heizung`), AIN `13979 0000001` | FRITZ!Smart Thermo 302 | `climate.bad_heizung`, `sensor.bad_heizung_temperature`, `sensor.bad_heizung_battery`, `binary_sensor.bad_heizung_summer_mode`, `binary_sensor.bad_heizung_holiday_mode`, `binary_sensor.bad_heizung_button_lock_via_ui`, `binary_sensor.bad_heizung_button_lock_on_device`, `binary_sensor.bad_heizung_open_window_detected` |
| | Bad (`bad`) | SNZB-02P | `sensor.bad_temperature`, `sensor.bad_humidity`, `sensor.bad_battery` |
| Flur (`hall`) | Flur Heizung (`flur_heizung`), AIN `13979 0000002` | FRITZ!Smart Thermo 302 | `climate.flur_heizung`, `sensor.flur_heizung_temperature`, `sensor.flur_heizung_battery`, `binary_sensor.flur_heizung_open_window_detected`, and the other binary sensors `bad_heizung` has |

The demo home also has a washing machine and a dryer (work package 55), each on a FRITZ! plug of
the fake FRITZ!Box, whose power the demo's box reads every 10 seconds (`power_refresh: 10`):

| Plug (ID) | Model | Entities in Home Assistant |
|---|---|---|
| Waschmaschine (`waschmaschine`), AIN `11657 0000001` | FRITZ!Smart Energy 200 | `switch.waschmaschine`, `sensor.waschmaschine_power`, `sensor.waschmaschine_energy`, `sensor.waschmaschine_voltage`, `sensor.waschmaschine_current`, `sensor.waschmaschine_temperature` |
| Trockner (`trockner`), AIN `11657 0000002` | FRITZ!Smart Energy 201 | the same for `trockner`, without the temperature |

The cycles (`cave_sim.fritz.cycles`), by seconds from their start, with no date and no time of
day: `washing_machine` (64 minutes: water and a first wash at 150 W, heating at 2 kW, washing at
100 to 300 W with pauses near 2 W of up to four minutes, spinning at 450 W, standby at 0.8 W),
`washing_machine_delayed` (the same after 30 minutes at 1.5 W with a delayed start set), `dryer`
(70 minutes of program, then crease protection: 150 W for 20 s every five minutes for two
hours), and the demo's short `washing_machine_demo` and `dryer_demo` of the same shapes. Switching
a plug off ends its machine's cycle, as it ends a real machine's program.

`cave demo` also writes a book of days and a list of runs of the three months before today into the
demo's state, once, so that the month in numbers (`/cave-month`) has something to show: invented
rooms `living_room`, `bedroom`, `bathroom` and `hall`, windows and runs, with no past statistics, so
the past months have no temperatures. Nothing else in the demo reads them.

The demo's dashboards also include the page "Extras" at `/cave-extras`
([what it shows](../docs/dashboard-and-notifications.md#the-page-extras)).

The demo home also has a garage door: the Shelly `Garage` (ID `shelly1g4-02ca0e000021`, an invented,
locally administered MAC address), with the settings rule G7 asks for and a travel time of 10 s.
Home Assistant's Shelly integration (2026.12.4) creates these entities for it, recorded by
`tests/devices/test_garage_door.py` (`test_shelly_entities`), which work package 22 relies on:

| What | Entity ID | Notes |
|---|---|---|
| The relay (the opener's push-button) | `switch.garage` | unique ID `<MAC>-switch:0` |
| The input (the reed contact) | `binary_sensor.garage_input_0` | unique ID `<MAC>-input:0-input`, device class `power`; `on` while the contact is closed, that is while the door is closed. Only for an input of type `switch`: for a `button` there is `event.garage_input` instead, and no state of the contact |
| Diagnostics | `binary_sensor.garage_cloud`, `binary_sensor.garage_restart_required`, `sensor.garage_last_command_source`, `sensor.garage_signal_strength`, `sensor.garage_uptime` | most disabled by default |
| Device | `button.garage_restart`, `update.garage_firmware`, `update.garage_beta_firmware` | |
| Configuration | `switch.garage_input_lock` | the output's "Lock inputs" (`in_locked`), off by the setup sheet ([garage-door.md](../docs/garage-door.md), row 18); disabled by default; since Home Assistant 2026.12 |

None of the Shelly's settings of rule G7 (the input's type and inversion, detached, the state at
power-on, the automatic switch-off) has an entity. `cave_garage` does not read the input lock.

The demo home also has two lamps, each on a Shelly Plug M Gen3 (`plugs` in `sim/demo/home.yaml`):
`Wohnzimmer Lampe` (ID `shellyplugmg3-02ca0e0000a1`, a lamp of 7.5 W) and `Wintergarten Lampe`
(`shellyplugmg3-02ca0e0000a2`, 9 W), with invented, locally administered MAC addresses, both off
at the start and set to `restore_last` (the plug itself comes with `off`). The simulator serves
them on `8483` and `8484`. Home Assistant's Shelly integration (2026.12.4, `aioshelly` 14.8.1)
gives each an entry of its own, titled with the plug's name, with the unique ID its MAC address and the data `host`, `port`,
`sleep_period` 0, `model` `S3PL-30110EU`, `gen` 3, and creates these entities, recorded by
`tests/devices/test_shelly_plug.py` (`test_plug_entities`), which work package 64 relies on
(`<name>` is `wohnzimmer_lampe` or `wintergarten_lampe`, `<MAC>` the plug's in upper case):

| What | Entity ID | Notes |
|---|---|---|
| The relay, the lamp | `switch.<name>` | unique ID `<MAC>-switch:0`; a `switch`, since the plug's consumption type is not set to lights (`sys.ui_data`) |
| The lamp's power | `sensor.<name>_power` | unique ID `<MAC>-switch:0-power`, W, device class `power` |
| The energy counter | `sensor.<name>_energy` | unique ID `<MAC>-switch:0-energy`, shown in kWh (the plug counts Wh), device class `energy`, total increasing |
| The returned energy | `sensor.<name>_energy_returned` | unique ID `<MAC>-switch:0-ret_energy`, from the status's `ret_aenergy`, which the plug reports as 0 (a lamp returns nothing), kWh, total increasing |
| The consumed energy | `sensor.<name>_energy_consumed` | unique ID `<MAC>-switch:0-consumed_energy_switch`, the counter less the returned energy; disabled by default |
| Voltage, current, the plug's temperature | `sensor.<name>_voltage`, `sensor.<name>_current`, `sensor.<name>_temperature` | unique IDs `<MAC>-switch:0-voltage` and so on; disabled by default |
| The meter's problems | `binary_sensor.<name>_overcurrent`, `_overheating`, `_overpowering`, `_overvoltage` | from the switch's `errors`, which the simulated plug never reports |
| LEDs | `select.<name>_led_mode` | `power`, `switch` or `off` (`PLUGS_UI`) |
| Diagnostics | `binary_sensor.<name>_cloud`, `binary_sensor.<name>_restart_required`, `sensor.<name>_last_command_source`, `sensor.<name>_signal_strength`, `sensor.<name>_uptime` | most disabled by default |
| Device | `button.<name>_restart`, `update.<name>_firmware`, `update.<name>_beta_firmware` | |

So the demo's lamps are `switch.wohnzimmer_lampe` and `switch.wintergarten_lampe`, with
`sensor.wohnzimmer_lampe_power`, `sensor.wohnzimmer_lampe_energy`,
`sensor.wintergarten_lampe_power` and `sensor.wintergarten_lampe_energy`. None of the plug's
settings of rule B2 (the state at power-on, the access point, the password) has an entity.

The demo home also has a PortaSplit in the bedroom (`portasplit` in `sim/demo/home.yaml`), off at
the start, with an invented appliance ID (`150673205697265`), MAC address, token and key that
`cave demo` types into the Midea integration's manual flow. Home Assistant's Midea integration
(2026.12.4, `midea-local` 15.5.0, as 2026.11.3 with 15.2.1) names an entry added by hand ("Configure manually") "Air
Conditioner", the name of the device type, whatever the unit is called, and its entity IDs
follow from that title. (A unit added through "Search automatically" with a cloud login is named
as in the MSmartHome app instead, because the flow takes the name the cloud has for it,
`config_flow.py`, `async_step_auto`: a unit called "PortaSplit" there gets `climate.portasplit`;
`docs/cooling.md`, part 3, says how to look the IDs up.) The IDs of the manual flow are the same
for the PortaSplit and the PortaSplit Cool, recorded by `tests/devices/test_portasplit.py`
(`test_portasplit_entities`), and what the cooling work packages (25 and 29) rely on:

| What | Entity ID | Notes |
|---|---|---|
| The unit | `climate.air_conditioner` | unique ID `<appliance ID>_climate`. Modes `off`, `auto`, `cool`, `dry`, `heat` (not on the Cool), `fan_only`, from the unit's capabilities; 16 to 30 °C in steps of 0.5 K; fan modes `silent`, `low`, `medium`, `high`, `full`, `auto`; swing `off`, `vertical`, `horizontal`, `both`; presets `none`, `comfort`, `eco`, `boost`, `sleep`, `away`. `current_temperature` is the unit's own reading |
| Outdoor silent mode | `switch.air_conditioner_outdoor_silent_mode` | unique ID `<appliance ID>_out_silent`; a new-protocol property, so a change at the remote shows only at the next query (within 30 s) |
| The unit's reading, the outdoor temperature | `sensor.air_conditioner_indoor_temperature`, `sensor.air_conditioner_outdoor_temperature` (status) and `sensor.air_conditioner_outdoor_temperature_2` (the refrigerant circuit's ambient sensor) | |
| Power and energy (the power query) | `sensor.air_conditioner_real_time_power` (W), `sensor.air_conditioner_total_energy_consumption`, `sensor.air_conditioner_current_energy_consumption` (kWh) | unique IDs `<appliance ID>_realtime_power` and so on; read every 30 s |
| The compressor and the fans | `sensor.air_conditioner_compressor_frequency`, `_target_compressor_frequency`, `_compressor_current`, `_compressor_voltage`, `_compressor_power`, `_indoor_fan_speed`, `_target_indoor_fan_speed`, `_discharge_pipe_temperature`, `_indoor_coil_temperature` | |
| Others | `binary_sensor.air_conditioner_full_dust`, `binary_sensor.air_conditioner_water_pump_running`, `button.air_conditioner_reset_filter_counters`, `switch.air_conditioner_auxiliary_heating`, `_prompt_tone`, `_screen_display`, `_self_clean`, `_smart_eye`; `sensor.air_conditioner_predicted_mean_vote` disabled by default | the client creates them for every air conditioner |

The demo home's outdoor sensor is named `Balkon`: its entity is `sensor.balkon_temperature` (device
`Balkon`, unique ID `cave_sim_outdoor_balkon_temperature`), which `sim/demo/heating.yaml` names as
`outdoor_temperature`. It has a `humidity` of 80 %, so it also publishes
`sensor.balkon_humidity`, the demo's `outdoor_humidity`. See "The outdoor temperature sensor"
below.

The demo home's allocator by radio is the hall's, `90000004`, installed on 1 January 2026,
encrypted with the demo's key `0123456789ABCDEF0123456789ABCDEF`; `sim/demo/costs.yaml` names
the same number and key for its radiator `hall_radiator`, so the demo's wmbusmeters decodes it
and its readings have the source `radio`. Its neighbours are `91000001`, another flat's, and a
device of the make `LSE` with the number `90000004`; neither may leave a trace. All of them are
invented. The demo's other three allocators are read by hand and send nothing, so a demo left
running for a day shows each of them on the costs' problem sensor as an allocator not heard for a
day, as a home would whose allocators are out of the receiver's range.

Settings entries for `heating.yaml` (concept sections 5.1 and 5.6), with the option names the
devices show:

| Model | Sensor selection | Window detection off |
|---|---|---|
| TRV-ZBT, TRVZB | `select.<name>_temperature_sensor_select: remote_temperature` | `switch.<name>_open_window: "off"` |
| BTH-RA | none: the remote temperature is used whenever it is fresher than 30 minutes | `switch.<name>_window_detection: "off"` |

Every Zigbee device also has the entities Zigbee2MQTT creates for all its exposes (the full lists,
model by model, are in `tests/sim/test_home_assistant_mqtt.py`), a `sensor.<name>_last_seen`
(enabled by this project's `device_options`, see below), a `sensor.<name>_linkquality` (disabled
by default) and an `update.<name>`. The bridge adds
`binary_sensor.zigbee2mqtt_bridge_connection_state` and its siblings.

## MQTT topics

Zigbee2MQTT's settings as the stand-in assumes them: base topic `zigbee2mqtt`, discovery prefix
`homeassistant`, availability on, `last_seen: ISO_8601`, `cache_state: true`, output `json`, and
the `device_options` of `compose.yaml` (`ZIGBEE2MQTT_CONFIG_DEVICE_OPTIONS`):
`{"homeassistant": {"last_seen": {"enabled_by_default": true}}}`. A test keeps the two equal.

**Device options.** The fixtures hold the discovery a device's definition yields; the stand-in
applies the options when it publishes, as Zigbee2MQTT 2.14.3 does: a device's options are
`device_options` merged shallowly with its own (`lib/model/device.ts`, `get options()`), and in
`lib/extension/homeassistant.ts` a falsy `homeassistant` option discovers nothing (`discover`), an
entity whose entry is `null` is dropped (`getConfigs`), and after the converter's own override the
scalar values of `homeassistant` go into every payload (`name` excepted) and those of
`homeassistant.<object id>` into that entity's (`add` in `discover`), where `null` deletes a key
and `device` is merged. Renaming an entity through `type` or `object_id` is not transcribed; the
stand-in refuses such options. `Zigbee2Mqtt.set_device_options` stands for Zigbee2MQTT started
again with other options: changed discovery is published again, and discovery that is gone is
cleared. The stand-in's devices have no options of their own. The real Zigbee2MQTT applies its
`ZIGBEE2MQTT_CONFIG_*` variables by writing them into its `configuration.yaml` at every start
(`lib/util/onboarding.ts`, `onboard`, calls `settings.write()`, which applies them in
`lib/util/settings.ts`, `applyEnvironmentVariables`); `tests/sim/test_zigbee2mqtt_settings.py`
runs the pinned image in the pipeline to check that nothing else in that file changes.

| Topic | Direction | Content |
|---|---|---|
| `zigbee2mqtt/bridge/state` | published, retained | `{"state":"online"}`; `offline` as last will and on shutdown |
| `zigbee2mqtt/bridge/info` | published, retained | `version`, `coordinator`, `log_level`, `permit_join`, `restart_required` |
| `homeassistant/<component>/<ieee>/<object id>/config` | published, retained | Discovery, one message per entity |
| `homeassistant/<component>/2122...104_<coordinator>/<object id>/config` | published, retained | The bridge's entities (the key is the base topic's character codes) |
| `zigbee2mqtt/<name>/availability` | published, retained | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>` | published | The device's whole state, with `last_seen`, `linkquality` and `update` |
| `zigbee2mqtt/<name>/set` | subscribed | A JSON object of properties to set |
| `zigbee2mqtt/<name>/set/<property>` | subscribed | One property; the payload is the value (JSON or bare) |
| `zigbee2mqtt/<name>/get`, `.../get/<property>` | subscribed | The device answers with the current values |
| `homeassistant/status` | subscribed | `online` makes the bridge republish its state and every device's state 30 s later |
| `zigbee2mqtt/bridge/request/permit_join`, `restart`, `options` | subscribed | Answered on `zigbee2mqtt/bridge/response/<request>` |
| `zigbee2mqtt/bridge/request/<anything else>` | subscribed | Answered with `{"status":"error",...}` |

### The outdoor temperature sensor

Met.no's address is fixed in Home Assistant's Met.no integration, so the container stack cannot
point it at a fake Met.no (concept section 5.7). In the demo and the end-to-end tests, and in any
Home Assistant test that wants one, this sensor stands in for it: `outdoor_temperature` in
`heating.yaml` names `sensor.<object ID>_temperature` where at home it names
`weather.cave_outdoor`. It is not a Zigbee2MQTT device but a small publisher of its own
(`cave_sim.outdoor`), with one `sensor` entity on one device for Home Assistant's real MQTT
integration. Its value is the home's outdoor temperature, the one the room model loses heat to,
set with `POST /api/outdoor`.

The object ID is the name in lower case, accents dropped, every other run of characters an
underscore: `Balkon` gives `balkon` and the entity `sensor.balkon_temperature`, `Terrasse Süd`
gives `terrasse_sud`. The home description refuses a name whose object ID a device of the home
has, since a Zigbee sensor of that name would claim the same entity ID. For `Balkon`:

| Topic | Direction | Content |
|---|---|---|
| `homeassistant/sensor/cave_sim/balkon_temperature/config` | published, retained | Discovery: device class `temperature`, unit `°C`, state class `measurement`, `default_entity_id` `sensor.balkon_temperature`, unique ID `cave_sim_outdoor_balkon_temperature`, the device `Balkon` (manufacturer `cave_system`), the two topics below, and `force_update: true` |
| `cave_sim/outdoor/balkon/availability` | published, retained | `online` or `offline` |
| `cave_sim/outdoor/balkon/temperature` | published | The temperature in °C, rounded to 0.1 (`21.3`); not retained |
| `homeassistant/status` | subscribed | `online` makes it publish the temperature again 30 s later |

With `humidity` in its description (percent, above 0 to 100) it has a second sensor,
`sensor.balkon_humidity` (`.../balkon_humidity/config` and `cave_sim/outdoor/balkon/humidity`),
with the same availability and moments of publishing. The value stays as described.

The temperature is published at start, after every step of the room model (60 s), at once when it
is set, when the sensor comes back online, and 30 s after Home Assistant's birth message; never
while the sensor is offline. It is not retained, because a retained value would look fresh to Home
Assistant after its restart. Home Assistant's MQTT sensor writes its state only when it changed,
unless `force_update` is set; with it every message renews the state's `last_reported` (and
`last_updated` and `last_changed`), so a steady value does not look stale, as a weather entity
renews `last_reported` at every poll. Offline (`POST /api/outdoor/availability`) the sensor
publishes `offline` and nothing else, and Home Assistant shows it unavailable; the room model keeps
its outdoor temperature. Back online, it publishes `online` and the temperature at once.

## HTTP endpoints

### Fake FRITZ!Box (port 8480)

| Path | Parameters | Does |
|---|---|---|
| `/login_sid.lua` (GET or POST) | `version=2`; `username` and `response`; `sid`; `logout` or `security:command/logout` | Session login with the PBKDF2 challenge-response (offered with or without `version=2`; there is no MD5 login), session check, logout. Sessions last 20 minutes and are extended by use. |
| `/webservices/homeautoswitch.lua` (GET or POST) | `sid`, `switchcmd`, `ain`, `param`, `endtimestamp` | `getdevicelistinfos`, `getdeviceinfos`, `gettemplatelistinfos`, `gettriggerlistinfos`, `getswitchlist`, `getswitchpresent`, `getswitchname`, `gettemperature`, `gethkrtsoll`, `gethkrkomfort`, `gethkrabsenk`, `sethkrtsoll`, `sethkrboost`, `sethkrwindowopen`; for a plug `getswitchstate`, `getswitchpower`, `getswitchenergy`, `setswitchon`, `setswitchoff`, `setswitchtoggle` (refused with 400 while the box's lock is set). Without a valid session: 403. Unknown command, AIN or value: 400. |

While the box is down (`"down": true` in `POST /api/fritzbox`), both paths close the connection
without an answer, or answer HTTP 503 with `"down_reply": "error"`, and the box receives nothing. When it is up again, every session it had is gone,
so the next request with an old `sid` is answered 403. See "The box restarting" below.

### Simulated Shelly 1 Gen4 (port 8482, with a garage door)

| Path | Does |
|---|---|
| `GET /shelly` | The device's description (`Shelly.GetDeviceInfo`): `id`, `mac`, `model` `S4SW-001X16EU`, `gen` 4, `fw_id`, `ver`, `app`, `auth_en`, `auth_domain`. Never needs the password. |
| `GET /rpc` (WebSocket) | Gen2+ RPC: request frames `{"id", "src", "method", "params", "auth"}`, answered with `{"id", "src": <device ID>, "dst": <the request's src>, "result" or "error"}`. A client that has sent a request with a `src` receives the device's notifications: `NotifyStatus` (what changed of `switch:0` and `input:0`) and `NotifyEvent` (`config_changed`; `btn_down`, `btn_up`, `single_push` for a button input). |

Methods: `Shelly.GetDeviceInfo`, `Shelly.GetConfig`, `Shelly.GetStatus`, `Shelly.GetComponents`
(no dynamic components), `Shelly.ListMethods`, `Shelly.Reboot`, `Sys.GetConfig`, `Sys.GetStatus`,
`Switch.Set` (with `toggle_after`), `Switch.Toggle`, `Switch.GetConfig`, `Switch.GetStatus`,
`Switch.SetConfig` and `Input.SetConfig` (the settings of the home description only),
`Input.GetConfig`, `Input.GetStatus`, `Script.List` (always empty). Anything else is answered with
error 404 "No handler for ..."; `Script.Create` and the other script methods with -105.

With a password every method but `Shelly.GetDeviceInfo` needs the digest `auth` object; without
it, or with a wrong one, the answer is error 401 with the challenge (`auth_type` digest, `nonce`,
`nc`, `realm` = the device ID, `algorithm` SHA-256) as its message. The user is always `admin`.

While the device is not reachable (no power, no Wi-Fi) both paths close the connection without an
answer, and an open WebSocket is closed at once.

### Simulated Shelly Plug M Gen3 (port 8483 and on, with plugs)

Each plug on its own port (`CAVE_SIM_PLUG_PORT` for the first), with the same two paths as the
Shelly 1 Gen4 above, the same authentication and the same behaviour while it is not reachable.
`GET /shelly` gives `model` `S3PL-30110EU`, `gen` 3, `app` `PlugMG3` and the ID
`shellyplugmg3-<mac>`. Notifications: `NotifyStatus` with the whole status of `switch:0` at every
change of the relay, and with its `aenergy` at the start of every minute; `NotifyEvent` with
`config_changed` for `switch:0` and `plugs_ui`.

Methods: `Shelly.GetDeviceInfo`, `Shelly.GetConfig`, `Shelly.GetStatus`, `Shelly.GetComponents`,
`Shelly.ListMethods`, `Shelly.Reboot`, `Sys.GetConfig`, `Sys.GetStatus`, `Switch.Set` (with
`toggle_after`), `Switch.Toggle`, `Switch.GetConfig`, `Switch.GetStatus`, `Switch.SetConfig`
(`initial_state` only: `off`, `on` or `restore_last`), `PLUGS_UI.GetConfig`,
`PLUGS_UI.GetStatus` (`{}`), `PLUGS_UI.SetConfig` (merged into the configuration; `leds.mode`
`power`, `switch` or `off`, `controls.switch:0.in_mode` `momentary` or `detached`; a key the
configuration does not have is refused with -103), `Script.List` (always empty). There is no
`Input`: `Input.GetStatus` is answered with 404.

`switch:0`'s status: `id`, `source`, `output`, `apower` (W: the lamp's `power` while the relay is
on, 0 while off), `voltage` (230.0 V), `current` (A: `apower` / `voltage`, three decimals),
`aenergy` (`total` in Wh; `by_minute`, mWh in each of the last three whole minutes, the first the
minute before `minute_ts`; `minute_ts`, the start of the current minute), `ret_aenergy` (the
returned energy, the same shape, always 0: a lamp gives nothing back; Home Assistant makes
`sensor.<name>_energy_returned` of it, as on the real plug), `temperature`
(`tC` 28.5, `tF` 83.3). The energy is counted on the simulator's clock while the relay is on and
the plug has power.

### Simulated PortaSplit (TCP port 6444, UDP port 6445, with a PortaSplit)

What the unit speaks is what `midea-local` 15.2.1, the client of Home Assistant's Midea
integration, sends and reads: Midea publishes no documentation of its local protocol, so the
client's source is the reference, cited by file and function below. Each message is marked as
**client** (read from the client: what it sends, and the offsets it reads a reply at), **reports**
(issues and other projects that describe a real unit), or **assumed** (neither says; a
`docs/hardware-acceptance.md` point records the real unit's messages to settle these).

| Message | What the simulator does | Source |
|---|---|---|
| Discovery, UDP 6445 | A 72-byte V2 packet of type `0x1101` is answered with a version 3 reply: the 8370 header, a V2 packet whose AES-ECB part (the fixed key) carries the TCP port, the 32-character serial number with the model at 9 to 16, the Wi-Fi name `net_ac_XXXX`, the subtype and the MAC address. Sent to the sender, from the port it came to | client: `discover.py` (`BROADCAST_MSG`, `_parse_discover_response`, `_extract_subtype`, `_extract_mac`); the reply's layout beyond those offsets: assumed |
| Handshake, TCP | An 8370 frame of type 0 with the 64-byte token is answered with type 1: 32 random bytes encrypted with the key (AES-CBC, zero IV) and their SHA-256; the session key is the random bytes XOR the key. A token other than the unit's is answered `ERROR` and the connection closed | client: `security.py` (`LocalSecurity.tcp_key`, `encode_8370`, `decode_8370`), `device.py` (`authenticate`); the `ERROR` answer: reports (midea-local's `AuthException` on a short reply) and assumed |
| Encrypted frames | Type 6 from the client, type 3 back: AES-CBC with the session key, a SHA-256 signature, a counter; each carries one V2 packet (fixed-key AES-ECB, MD5 with the salt) with one appliance message (`AA` header, checksum; the body ends with a message ID and a CRC-8) | client: `security.py`, `device.py` (`send_message_v3`, `fetch_v2_message`), `message.py` (`MessageRequest`, `MessageBody`), `crc8.py` |
| Heartbeat | The client's V2 packet of type `0x1001`, every 10 s, without a message, is answered with one of the same type, which the client reads and drops | client: `device.py` (`send_heartbeat`), `packet_builder.py` (`finalize`); the answer: assumed |
| Appliance query `A0` | Answered with the message protocol version 3 in the header | client: `message.py` (`MessageQueryAppliance`, `MessageApplianceResponse`) |
| Status `41 81` (C0) | Power, mode, target with its half degree, fan speed, swings, ECO, sleep, boost, comfort, frost protection, the unit's reading and the outdoor temperature | client: `devices/ac/message.py` (`MessageQuery`, `XC0MessageBody`) |
| Group queries `41 21 01 4x` (C1) | Groups 0 (times), 1 (compressor, refrigerant circuit, outdoor), 2 (indoor fan), 3 (outdoor fan), 4 (energy and power), 5 (humidity: none), 7 (compressor power); the setting `groups` leaves some unanswered, which costs the client two 5 s timeouts each at every connection | client: `devices/ac/message.py` (`MessageGroupDataQuery`, `XC1MessageBody` and its sub-bodies); the values while the compressor runs: assumed |
| Power query (group 4) | Total, operating and current energy in 0.01 kWh (four bytes each) and the power in 0.1 W (three bytes), in one of three formats (`power_format`, below); not answered while the counter is silent | client: `devices/ac/__init__.py` (`_active_power_analysis_method`), `devices/ac/message.py` (`XC144MessageBody`, `PowerFormats`); which format a PortaSplit uses: not known (concept section 15.5) |
| Capabilities `B5 01 00` | Modes (the B5 mode value of `modes`, or of `capability_modes`), half degrees, the target range in each mode, vertical swing, fan speeds, ECO and the rest | client: `devices/ac/message.py` (`MessageCapabilitiesQuery`, `XB5MessageBody`) |
| Additional capabilities `B5 01 01 01` | An empty B5 reply | client; assumed |
| New-protocol query `B1` | The outdoor silent mode (`0x00CD`) and the screen display (`0x0017`); the self-clean query gets an empty reply | client: `NewProtocolQuery`, `SelfCleanQuery`, `XBXMessageBody`; that the models 00000Q11, Q16 and Q18 report the display here: client (`devices/ac/__init__.py`, `_update_capabilities`) |
| Set `40` (C0 back) | Power, mode, target, fan, swings, prompt tone, ECO, sleep, boost, comfort, frost protection, power saving; answered with the new status | client: `MessageGeneralSet`, `make_message_set` |
| New-protocol set `B0` | The outdoor silent mode, the screen display and the prompt tone; answered with what was taken | client: `MessageNewProtocolSet`, `XBXMessageBody` |
| Display toggle `41 ... 02` | Toggles the display; answered with the status | client: `MessageToggleDisplay` |
| Pushed change (notify `A0`) | After a change at the remote, the panel or the app, every connection gets the new status unasked (`pushes`, default on); the outdoor silent mode is not in it | client: `devices/ac/message.py` (`MessageACResponse` for message type `0x05`); that the unit pushes: reports (Midea AC LAN's documentation of status updates) and assumed for the PortaSplit |

The unit itself (`cave_sim.midea.unit.PortaSplit`, settings `UnitSettings`):

- **Its own regulation:** in cool and dry it starts the compressor when its reading is half the
  hysteresis (default 1 K) above the target and stops it half below, in heat the other way, in
  auto either; fan only never runs the compressor. A stopped compressor starts again only after
  `protection_delay` (180 s). The room loses `cooling_per_hour` (3 K/h, half in dry) while it
  cools, gains `heating_per_hour` while it heats; the outdoor temperature warms the room through
  the room model's losses. Assumed, as a typical inverter unit behaves.
- **Its reading differs from the room's:** `reading_offset` (0 K), and `reading_offset_cooling`
  (−1 K) more while it cools, because it sits near the floor where the cold air sinks. Reports.
- **ECO** raises a cool target below 24 °C to 24 °C in what it reports and regulates on; **sleep**
  shifts the target by 1 K after one hour and 2 K after two (up in cool, down in heat). The ECO
  floor: reports (Midea's manuals); the sleep steps: assumed, the PortaSplit's manual not read.
- **A target it is sent** is kept, rounded up to the whole degree (core issue 194444) or clamped
  to `target_range` (`target_handling`). The capabilities report `target_range`, which Home
  Assistant enforces, so clamping matters only for other clients.
- **Variants:** `variant: portasplit` has auto, cool, dry, heat and fan only;
  `portasplit_cool` the same without heat. `capability_modes` makes the capabilities leave out
  modes the unit has (Midea AC LAN issue 1008).
- **Energy:** `power_cooling` (900 W) while the compressor runs and `power_fan` (30 W) while the
  unit is on, counted into the energy the power query reports. Assumed figures.
- **The power query's format** (`power_format`), named as `midea-local`'s `PowerFormats`:
  `bcd` (format 1: energy and power as BCD, two digits a byte), `binary` (format 12, `BINARY1`:
  both as binary numbers) or `bcd_energy_binary_power` (format 101). The client does not ask the
  unit which one it uses; at 15.2.1 it chooses by the model: format 12 for `00000Q16`, `00000Q1B`
  and `00000Q1F`, format 1 for any other, unless the capabilities report energy statistics
  (`electricity_capability`, the B5 capability `0x0216`: 2 or 3 BCD, 4 or 5 binary, 0 none),
  whose BCD flag then wins (`devices/ac/__init__.py`, `_active_power_analysis_method`; the B5
  values in `devices/ac/message.py`, `B5_ENERGY_STATS_VALUES` and `B5_ENERGY_BCD_VALUES`). It
  never chooses format 101 by itself. What it decodes from 12.34 kWh and 930 W, recorded by
  `tests/sim/test_portasplit_client.py`, and through Home Assistant by
  `tests/devices/test_cooling_costs.py` (`test_cooling_costs_power_formats`, at 100 kWh):

  | The unit's format | Read as format 12 (`00000Q16`) | Read as format 1 (any other model) |
  |---|---|---|
  | `binary` | 12.34 kWh, 930 W | 5.32 kWh, 245.4 W |
  | `bcd` | 46.60 kWh, 3763.2 W | 12.34 kWh, 930 W |
  | `bcd_energy_binary_power` | 46.60 kWh, 930 W | 12.34 kWh, 245.4 W |

  A counter read in the wrong format still rises, by about 0.6 (binary read as BCD) or 1.6 to
  2.6 times (BCD read as binary) the true energy, and in steps; only a comparison with a meter
  shows it (the checklist, `docs/hardware-acceptance.md`, 9.2).
- **The counter's faults:** `reset_counter(kwh)` starts the reported counter again from a value
  (0 by default), as after a reset of the unit's memory; `glitch_counter(kwh, seconds)` reports it
  off by `kwh` for that long, then right again (negative for a dip or a misdecoded drop, positive
  for a jump; never below zero); `silence_counter(seconds)` leaves the power query unanswered
  for that long, after which the energy drawn meanwhile shows at once. The energy the unit draws
  counts on through all of them. Through the control API: `POST /api/portasplit/counter`.

Faults, through the control API or `SimulatedHome`:

| Fault | Behaviour | Source |
|---|---|---|
| A change at the remote, panel or app | The state changes and is pushed; nothing arrives as a command | reports |
| Water tank full | The compressor stops at once and the unit does nothing until the tank is emptied; it reports itself off (`tank_full_report: off`) or as before (`unchanged`), when only the power shows it | assumed: which of the two, and whether the unit reports the tank, is open (`docs/hardware-acceptance.md`) |
| Power lost and back | Without power it answers nothing and leaves connections open; when power returns it is off (`after_power: off`) or as before (`restore`), and its old connections are gone | assumed |
| Wi-Fi lost (`network: silent`) | Nothing answered, nothing closed: the client notices by its own timeouts, 12 read timeouts of 10 s, so about two minutes; back online, the old connections are gone | reports (midea-local's `RESPONSE_TIMEOUT`); the closing on return: assumed |
| Connections refused (`refuse_for`) | Open connections are closed and new ones refused for the time given, then taken again | reports: the Midea Smart AC project's README describes units that drop the connection and refuse for a while |
| Hourly drop (`hourly_drop`) | Off the Wi-Fi for `drop_duration` (60 s) every `drop_interval` (3600 s) | reports: units whose internet access is blocked |
| Commands in quick succession (`lose_quick_commands`) | A command within `quick_window` (2 s) of the previous one is ignored without an answer | core issue 195799 |
| Capabilities omitting modes (`capability_modes`) | The capability reply offers fewer modes than the unit has | Midea AC LAN issue 1008 |

### Control API (port 8481)

Requests and responses are JSON. Unknown room or device: 404; invalid request: 400 with
`{"error": "..."}`. A change answers with the new state of what was changed.

| Method and path | Body | Does |
|---|---|---|
| `GET /api/health` | | `{"status":"ok"}` once the devices are published and while the broker connection stands; otherwise 503 with `{"status":"unavailable","reason":...}`. The container's health check uses it. |
| `GET /api/state` | | Time, outdoor temperature, FRITZ!Box and Zigbee2MQTT settings, rooms, every device's state, the garage door, the plugs and the outdoor sensor (see below) |
| `GET /api/devices/{id}` | | One device (see below) |
| `POST /api/devices/{id}/window` | `{"open": true}` | Open or close the window a contact sensor sits on |
| `POST /api/devices/{id}/silent` | `{"silent": true}` | A Zigbee device stops answering (dead battery, out of range): it stays available until `passive_timeout_minutes` after its last message, commands to it fail without a trace, and what changes on it meanwhile is reported when it answers again (`"silent": false`) |
| `POST /api/devices/{id}/availability` | `{"online": false}` | A shortcut: the device stops answering and shows as unavailable at once; `true` brings it back. FRITZ!: `present` 0 or 1; a 350 out of reach tells the box nothing of its window until it is back |
| `POST /api/devices/{id}/mode` | `{"mode": "off"}` | Change a Zigbee thermostat's mode on the device: `system_mode` (`off`, `auto`, `heat`) for TRV-ZBT and TRVZB, `operating_mode` (`schedule`, `manual`, `pause`) for BTH-RA |
| `POST /api/devices/{id}/window-detection` | `{"minutes": 15}` | A FRITZ! thermostat's own window detection starts its window open mode |
| `POST /api/devices/{id}/dial` | `{"target": 22.5}`; FRITZ! also `"off"`, `"on"` | Turn a thermostat's dial |
| `POST /api/devices/{id}/battery` | `{"level": 15, "low": true}` | Battery level, and the low flag where the model has one |
| `POST /api/devices/{id}/fritz-lock` | `{"lock": true, "device_lock": false}` | A FRITZ! thermostat's key lock via UI/API and on the device |
| `POST /api/devices/{id}/sonoff` | `{"returns_on_feed": false}` | Whether a Sonoff goes back to the external sensor by itself |
| `POST /api/rooms/{id}/temperature` | `{"temperature": 21.0}` | Set a room's temperature |
| `POST /api/rooms/{id}/humidity` | `{"humidity": 70}` | Set a room's humidity |
| `POST /api/outdoor` | `{"temperature": -5}` | Set the outdoor temperature; the outdoor sensor, if the home has one, reports it at once |
| `POST /api/outdoor/availability` | `{"online": false}` | Take the outdoor sensor offline (unavailable in Home Assistant, no more values), or bring it back (`true`), when it reports the temperature at once. Answers with the sensor as in `/api/state`; 404 in a home without an outdoor sensor |
| `POST /api/fritzbox` | `{"report_delay": 180, "summer": true, "holiday": false, "txbusy_while_pending": false, "window_target": "off", "locked_command": "ignore", "down": true, "down_reply": "none", "power_refresh": 120}` | Change the FRITZ!Box's behaviour; omitted fields stay. `power_refresh`: the seconds between two readings of a plug's power, the next one at once. `down`: the box restarts; `down_reply`, `none` or `error`: how a request fails meanwhile; see "The box restarting" below |
| `POST /api/zigbee2mqtt` | `{"passive_timeout_minutes": 5}` | Zigbee2MQTT's `availability.passive.timeout`, in minutes, counted from each device's last message; answers with the Zigbee2MQTT part of `/api/state`, `device_options` included |
| `GET /api/wmbus/rtlwmbus` | | A stream of text lines for as long as the client reads: one telegram of every allocator and neighbour at once, then every telegram sent, in the format of `rtl_wmbus` (`C1;1;1;<time>;97;102;<serial>;0x<telegram>`). The demo's wmbusmeters reads it with `rtlwmbus:CMD(curl ...)` (`compose.sim.yaml`) |
| `GET /api/allocators` | | The allocators and neighbours with what their displays show now (see below); 404 in a home without allocators, as every `/api/allocators` path |
| `POST /api/allocators/send` | `{"serial": "90000004"}` or `{}` | One telegram of that allocator now, or of every device in range, instead of waiting for the interval |
| `POST /api/allocators/{serial}` | `{"add_units": 30, "key": "<32 hexadecimal digits>"}` | One of ours (not a neighbour) counts more units from now on, as if its radiator heated; and encrypts from its next telegram with the key, or sends plain with `null`. Either field or both |
| `GET /api/fritz-plugs` | | The FRITZ! plugs by ID: model, AIN, availability, switch, locks, the running cycle and how far it is, the power now, what the box reported at its last refresh, and every switching command received |
| `POST /api/fritz-plugs/{id}/cycle` | `{"cycle": "washing_machine"}` or `{"steps": [[0, 2000], [600, 0.5]]}` | The machine starts a cycle now: one of the cycles above, or steps of [seconds from the start, watts]; refused while the plug is switched off |
| `POST /api/fritz-plugs/{id}/switch` | `{"on": false}` | A person switches the plug at its button: off ends the cycle. Refused while its button is locked |
| `POST /api/fritz-plugs/{id}/availability` | `{"available": false}` | The plug leaves DECT range (not present), or comes back; the machine runs on meanwhile |
| `POST /api/fritz-plugs/{id}/settings` | `{"lock": true, "device_lock": true, "reset_energy": true}` | The box's lock of switching via UI/API, the lock of the plug's button, and a reset of its energy counter, as after it was reset or paired again |
| `GET /api/garage` | | The garage door and its Shelly (see below); 404 in a home without a garage door, as every `/api/garage` path |
| `POST /api/garage/remote` | `{}` | An impulse from the opener's remote or wall button, which the Shelly does not see |
| `POST /api/garage/door` | `{"locked": true, "contact": "wire_broken", "travel_time": 20, "opens_after_power_cut": false}` | Lock the door (it does not move), make the contact wrong (`none`, `wire_broken`, `stuck_closed`, `magnet_shifted`), change the travel time; omitted fields stay |
| `POST /api/garage/power` | `{"on": false}` | The opener's mains: a moving door stops; the Shelly loses its power too when `shelly_powered_by_opener`. When it returns, the opener is on before the Shelly sets its relay |
| `POST /api/garage/shelly` | `{"input_type": "button", "input_invert": false, "in_mode": "follow", "initial_state": "on", "auto_off": false, "auto_off_delay": 5}` | The Shelly's settings, as the owner changes them in its web page: the device announces each changed component with `config_changed`, on which Home Assistant reloads the entry (after 60 s) |
| `POST /api/garage/shelly/wifi` | `{"connected": false}` | The Shelly loses the Wi-Fi: its connections close and none is accepted; it goes on switching and reading its input |
| `POST /api/garage/shelly/power` | `{"on": false}` | The Shelly alone loses its power: its relay drops (no impulse); when it returns, `initial_state` sets the relay, which may be an impulse |
| `POST /api/garage/shelly/drop-next-command` | `{"mode": "executed"}` | The next `Switch.Set` or `Switch.Toggle` meets a connection that drops: `executed` (carried out, the answer lost), `not_executed`, or `null` to disarm |
| `GET /api/portasplit` | | The PortaSplit (see below); 404 in a home without one, as every `/api/portasplit` path |
| `POST /api/portasplit/remote` | `{"power": true, "mode": "cool", "target": 22, "fan": "silent", "swing": "vertical", "preset": "eco", "out_silent": true}` | A change at the unit's remote, panel or app: any of the fields; Home Assistant sees it only as the unit's report. `mode` `off` switches it off |
| `POST /api/portasplit/settings` | `{"pushes": false, "target_handling": "round_up", ...}` | Change the unit's behaviour, any key of `UnitSettings` (below) or `variant`; omitted keys stay. The capabilities change with it, read again at the client's next connection |
| `POST /api/portasplit/tank` | `{"full": true}` | Fill the water tank (the unit stops) or empty it |
| `POST /api/portasplit/power` | `{"on": false}` | Cut the unit's mains, or bring it back |
| `POST /api/portasplit/network` | `{"network": "silent"}` or `{"refuse_for": 300}` | The unit's Wi-Fi: `online`, `silent` (gone without a word) or `refused` (connections closed and refused); or refuse for that many seconds and then take connections again |
| `POST /api/portasplit/counter` | `{"action": "reset", "kwh": 0}`, `{"action": "glitch", "kwh": -5, "seconds": 120}` or `{"action": "silent", "seconds": 600}` | The unit's energy counter (above): reset to a value, off by `kwh` for `seconds`, or the power query unanswered for `seconds`. A reset below zero, a glitch without `kwh` and `seconds`, a time that is not positive and an unknown field are refused with 400 |
| `POST /api/garage/shelly/password` | `{"password": "..."}` | Set the device password, or remove it with `null`; Home Assistant's next call is refused and it asks for the password again |
| `GET /api/plugs` | | Every plug by its slug (see below); `{}` in a home without plugs. A path with an unknown slug answers 404 |
| `POST /api/plugs/{slug}/button` | `{}` | A person presses the plug's own button: the relay toggles at the device (unless the button is detached), and the plug pushes the change to Home Assistant. Without power it does nothing |
| `POST /api/plugs/{slug}/wifi` | `{"connected": false}` | The plug loses the Wi-Fi: its connections close and none is accepted; it goes on switching, by its button, and counting energy |
| `POST /api/plugs/{slug}/power` | `{"on": false}` | The plug loses its power (pulled, or the mains fail): the relay drops and the lamp goes out; when it returns, `initial_state` sets the relay, `restore_last` as it was before the cut |
| `POST /api/plugs/{slug}/settings` | `{"initial_state": "restore_last"}` | The plug's setting, as the owner changes it on its web page: `off`, `on` or `restore_last`; the plug announces it with `config_changed`, on which Home Assistant reloads the entry (after 60 s) |

### What the control API returns

`GET /api/state` (the same object as `SimulatedHome.state()`):

```json
{
  "time": 1767225600.0,
  "outdoor_temperature": 5.0,
  "fritzbox": {"report_delay": 0.0, "summer": false, "holiday": false, "txbusy_while_pending": false,
               "window_target": "unchanged", "locked_command": "refuse", "down": false,
               "down_reply": "none"},
  "zigbee2mqtt": {"passive_timeout_minutes": 1500.0,
                  "device_options": {"homeassistant": {"last_seen": {"enabled_by_default": true}}}},
  "rooms": {"bedroom": {"name": "Schlafzimmer", "temperature": 18.0, "humidity": 55.0, "open_windows": 0,
                        "devices": ["schlafzimmer_heizung", "schlafzimmer", "schlafzimmer_fenster"]}},
  "devices": {"<device id>": "<as GET /api/devices/{id}>"},
  "garage_door": "<as GET /api/garage, or null>",
  "plugs": "<as GET /api/plugs>",
  "outdoor_sensor": {"name": "Balkon", "entity_id": "sensor.balkon_temperature", "online": true}
}
```

`outdoor_sensor` is `null` in a home without one, and `allocators`, as `GET /api/allocators`,
too.

`GET /api/allocators` and every answer of a `POST /api/allocators/...`: `interval`, and lists
`allocators` and `neighbours` of objects with `serial`, `manufacturer`, `neighbour`, `encrypted`
(never the key), `current`, `reference_date` and `reference_value`, `month_date` and
`month_value` (the dates ISO, `null` and 0 while not reached), and `telegrams_sent`.

`GET /api/devices/{id}` (the same object as `SimulatedHome.device_state(id)`) and every answer of a
`POST /api/devices/{id}/...`:

| Field | Devices | Meaning |
|---|---|---|
| `id`, `family`, `model`, `name`, `room` | all | Control-API ID, `zigbee` or `fritz`, model, friendly or FRITZ! name, room ID |
| `ieee` | Zigbee | IEEE address |
| `ain` | FRITZ! | Actor identification number |
| `answering` | all | The device receives commands and its messages arrive (`false` while silent or unavailable; FRITZ!: `present`) |
| `available` | all | What Zigbee2MQTT publishes on `<name>/availability` (FRITZ!: `present`) |
| `state` | all | Zigbee: the device's own registers, keyed like Zigbee2MQTT's properties. FRITZ! thermostat: `target_temperature` (°C, `"off"` or `"on"`), `reported_target_temperature` (what the box reports), `comfort_temperature`, `eco_temperature`, `temperature` (with the offset), `offset` (K), `external_sensor` (the 440's control-API ID or `null`), `battery`, `battery_low`, `lock` (as reported, including summer and holiday), `device_lock`, `window_open_until` (Unix time or `null`). 440: `temperature`, `humidity`, `battery`, `battery_low`. 350: `window_open` (the window), `reported_open` (what the box knows), `battery`, `battery_low` |
| `unit_ain` | 350 | The AIN of its unit, which carries the alarm |
| `zigbee2mqtt_state` | Zigbee | What Zigbee2MQTT has cached and publishes on `zigbee2mqtt/<name>`, without `last_seen`, `linkquality` and `update`. It differs from `state` while the device is silent, and after a value the device ignored or rounded |
| `valve_opening` | thermostats | 0 to 1 |
| `set_commands` | FRITZ! thermostats | How many `sethkrtsoll` requests the box has received for it since the simulator started, refused ones included; a dial turn is not one. The end-to-end tests use it to tell one command from a resent one. |
| `internal_temperature`, `regulation_temperature` | Zigbee thermostats | What the own sensor reads; what the valve regulates on (and the device reports as `local_temperature`) |
| `external_received`, `returns_on_feed` | TRV-ZBT, TRVZB | Unix time of the last accepted external temperature (or `null`); whether the device returns to it by itself |
| `remote_received` | BTH-RA | Unix time of the last accepted remote temperature (or `null`) |

`GET /api/garage` (and `"garage_door"` in `GET /api/state`, `null` without one) and every answer of
a `POST /api/garage/...`:

| Field | Meaning |
|---|---|
| `door.state` | `closed`, `opening`, `stopped` (on the way), `closing` or `open` |
| `door.position` | 0 closed to 1 open |
| `door.last_direction` | `opening` or `closing`: the next impulse to a door that is not moving goes the other way |
| `door.impulses` | `{"relay": n, "remote": n}`: every impulse the opener received, by where it came from, also those of a locked or unpowered door, which did nothing. Work package 22 counts the system's impulses here |
| `door.contact`, `door.contact_closed` | The contact's fault, and what its circuit is |
| `door.locked`, `door.travel_time`, `door.powered`, `door.reference_lost`, `door.opens_after_power_cut` | As set; `reference_lost` after a power cut until the next impulse |
| `shelly.id`, `shelly.mac`, `shelly.name` | The device |
| `shelly.powered`, `shelly.wifi`, `shelly.reachable`, `shelly.connections` | Whether it answers, and how many WebSocket clients it has |
| `shelly.auth` | Whether it has a password |
| `shelly.output`, `shelly.input_state` | The relay, and the input's `state` (`null` for a button) |
| `shelly.settings` | `input_type`, `input_invert`, `in_mode`, `initial_state`, `auto_off`, `auto_off_delay` |
| `shelly.set_commands` | How many `Switch.Set` and `Switch.Toggle` requests reached it (a dropped one too) |
| `shelly.relay_on_count` | How often its relay closed, whatever closed it |
| `shelly.drop_next_command` | What is armed, or `null` |
| `shelly_powered_by_opener` | As in the home description |

`GET /api/plugs` (and `"plugs"` in `GET /api/state`) is an object of every plug by its slug; every
answer of a `POST /api/plugs/{slug}/...` is the one plug:

```json
{"id": "shellyplugmg3-02ca0e0000a1", "mac": "02CA0E0000A1", "name": "Wohnzimmer Lampe",
 "powered": true, "wifi": true, "reachable": true, "connections": 1, "auth": false,
 "output": true, "power": 7.5, "energy": 7.5, "load": 7.5, "initial_state": "restore_last",
 "button": "momentary", "button_presses": 1, "set_commands": 2, "relay_on_count": 2}
```

`power` is what the lamp draws now (W), `energy` the counter's total (Wh), `load` the lamp's watts
while on; `button` is `momentary` or `detached`; `set_commands` counts the `Switch.Set` and
`Switch.Toggle` requests that reached it, `button_presses` the presses of its button, and
`relay_on_count` how often its relay went on, whatever switched it.

`GET /api/portasplit`, and `portasplit` in `/api/state`:

```json
{"room": "bedroom", "power": true, "mode": "cool", "set_mode": "cool", "target": 22.0,
 "reported_target": 22.0, "fan": "auto", "swing": "off", "preset": "none", "out_silent": false,
 "screen_display": true, "reading": 25.4, "compressor": true, "compressor_mode": "cool",
 "last_stop": null, "tank_full": false, "powered": true, "network": "online", "connections": 1,
 "energy_kwh": 0.31, "counter_kwh": 0.31, "counter_silent": false, "power_w": 930.0,
 "commands": [{"time": 1767225660.0, "kind": "set", "fields": {"power": true, "...": "..."}, "lost": false}],
 "settings": {"modes": ["auto", "cool", "dry", "heat"], "capability_modes": null, "half_degree": true,
              "target_range": [16.0, 30.0], "target_handling": "keep", "out_silent": true,
              "after_power": "off", "tank_full_report": "off", "pushes": true,
              "lose_quick_commands": false, "quick_window": 2.0, "protection_delay": 180.0,
              "hysteresis": 1.0, "cooling_per_hour": 3.0, "heating_per_hour": 3.0,
              "reading_offset": 0.0, "reading_offset_cooling": -1.0, "power_cooling": 900.0,
              "power_fan": 30.0, "power_format": "binary", "electricity_capability": null,
              "groups": [0, 1, 2, 3, 4, 5, 7],
              "hourly_drop": false, "drop_interval": 3600.0, "drop_duration": 60.0},
 "device_id": 150673205697265, "model": "00000Q16", "subtype": 44204}
```

`mode` is `off` while the unit is off, `set_mode` the mode it keeps meanwhile; `reported_target` is
the target after ECO and sleep; `reading` is the unit's own temperature; `commands` lists every
command from a client (`set`, `new_protocol_set`, `toggle_display`) with what it carried and
whether it was lost. The settings, in `home.yaml` under `portasplit.settings` too: `modes` (of
`auto`, `cool`, `dry`, `heat`; or `variant`), `capability_modes`, `half_degree` (the
capabilities' half degrees: Home Assistant's step 0.5 or 1), `target_range`, `target_handling`
(`keep`, `round_up`, `clamp`), `out_silent` (has the outdoor silent mode), `after_power` (`off`,
`restore`), `tank_full_report` (`off`, `unchanged`), `pushes`, `lose_quick_commands`,
`quick_window`, `protection_delay`, `hysteresis`, `cooling_per_hour`, `heating_per_hour`,
`reading_offset`, `reading_offset_cooling`, `power_cooling`, `power_fan`, `power_format`
(`binary`, `bcd`, `bcd_energy_binary_power`), `electricity_capability` (a byte, or `null` to
leave the capability out, the default), `groups`, `hourly_drop`, `drop_interval`,
`drop_duration`. `energy_kwh` is what the unit drew since it was created; `counter_kwh` what
the power query reports (after resets and glitches); `counter_silent` whether it is unanswered.

### Renamed since the first version of this interface

The first version of this pull request (before review) used other names. Nothing in `main` used
them, but anyone who read that version should take the new ones:

- A device's `online` is now two fields: `answering` (it receives commands and is heard) and
  `available` (what Zigbee2MQTT publishes).
- A Zigbee device's `state` now means the device's own registers; Zigbee2MQTT's cache is
  `zigbee2mqtt_state` (in Python, `ZigbeeDevice.cache`).
- `ZigbeeDevice.online` and `ZigbeeDevice.set_online()` became `ZigbeeDevice.answering` and
  `ZigbeeDevice.set_answering()`. `SimulatedHome.set_online()` keeps its name and now means
  "unavailable at once"; `SimulatedHome.set_silent()` is the realistic case.
- The passive timeout is `passive_timeout_minutes` everywhere: in `home.yaml`, in
  `POST /api/zigbee2mqtt`, in its answer and in `/api/state`, and in
  `SimulatedHome.configure_zigbee2mqtt()`.

## `cave_sim.testing`: a simulated home inside Home Assistant's tests

For the simulator tests here, the demo test (WP6) and the device tests (WP7). Import the fixture
into the `conftest.py` of a Home Assistant test directory (see `tests/sim/conftest.py`):

```python
from cave_sim.testing.fixtures import simulated_home  # noqa: F401
```

```python
from cave_sim.testing import DEMO_HOME, async_advance


async def test_window_pause(hass, simulated_home, freezer):
    sim = await simulated_home(DEMO_HOME)  # or a HomeSpec, or a path; setup_fritzbox=False
    sim.home.set_window("wohnzimmer_fenster", True)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.wohnzimmer_fenster_contact").state == "on"
    await async_advance(hass, freezer, 3600)  # one hour, in 60 s steps
    assert sim.home.rooms["living_room"].temperature < 15
```

| Name | What it is |
|---|---|
| `simulated_home` (fixture) | `await simulated_home(home=DEMO_HOME, *, setup_fritzbox=True, setup_shelly=True, setup_plugs=True, setup_midea=False)` returns a `SimulatedHomeHandle`; everything is stopped after the test. One per test. With a garage door whose Shelly is set up, or with plugs, it also uses the test library's `mock_bluetooth` and `mock_async_zeroconf`. |
| `SimulatedHomeHandle.midea_server`, `.midea_entry`, `async_setup_midea(**changes)`, `midea_input()`, `async_midea_flow(**changes)` | The simulated PortaSplit's server on 127.0.0.1 (its TCP port in `midea_server.port`), Home Assistant's config entry for it, and its set-up through the Midea integration's manual flow with what `midea_input()` gives (appliance ID, address, port, protocol 3, model, subtype, token, key), `changes` replacing any of them; `async_midea_flow` returns the flow's result whatever it is. `simulated_home(..., setup_midea=True)` sets it up at the start; by default it is not |
| `midea_discovery(server, run_blocking)` | Let the unit answer discovery on UDP port 6445 while the `async with` body runs; the test processes take turns through a file lock, since every client sends to that one port |
| `MIDEA_BROADCAST` | Where `midea-local`'s search of the whole network goes in these tests: `127.0.0.1` only (`midealocal.discover.enum_all_broadcast` is patched for a home with a PortaSplit) |
| `SimulatedHomeHandle.shelly_port`, `.shelly_entry`, `async_setup_shelly(password=None)` | The simulated Shelly's port on 127.0.0.1, Home Assistant's config entry for it, and its set-up through the Shelly config flow (host and port, then the password if the device asks) |
| `SimulatedHomeHandle.plug_ports`, `.plug_entries`, `async_setup_plug(slug, password=None)`, `async_setup_plugs()` | Each plug's port on 127.0.0.1 and its `shelly` config entry, by slug in the order of the home description; one plug's set-up through the same config flow, and every plug's that has no entry yet. `simulated_home(..., setup_plugs=False)` starts the plugs without entries, for a test in which the Shelly entries load after something else |
| `SimulatedHomeHandle.home` | The `SimulatedHome`: the control functions and the state, below |
| `SimulatedHomeHandle.broker` | The in-process broker; `broker.messages("zigbee2mqtt/#")` lists what was published, `broker.retained` what is retained |
| `SimulatedHomeHandle.fritz_url`, `.fritz_entry` | The fake box's URL on 127.0.0.1 and Home Assistant's config entry for it |
| `async_refresh_fritzbox()` | Make Home Assistant poll the FRITZ!Box now instead of after its 30 s interval |
| `async_flush_subscriptions()` | Let Home Assistant's MQTT client send queued subscriptions (it waits 0.5 s otherwise); needed after anything that makes Home Assistant subscribe anew, such as reloading the MQTT entry |
| `async_start_simulated_home(hass, home, *, mqtt_client_mock, mqtt_mock_entry, setup_fritzbox=True)` | The same without the fixture; needs `mock_hass_config` and `socket_enabled`, and `await handle.async_stop()` at the end |
| `async_advance(hass, freezer, seconds, step=60)` | Move Home Assistant's and the simulators' time forward, firing timers each step |
| `HassClock`, `connect_hass_to_broker` | The building blocks: Home Assistant's clock, and the bridge between the mocked paho client and the broker |
| `DEMO_HOME` | The path of `sim/demo/home.yaml` |

A restart in which a plug's entry loads late, as the lamps' rule B3 has to handle it, needs
nothing more than Home Assistant's own `await hass.config_entries.async_unload(entry.entry_id)`:
the plug's entities stay in the registry and turn `unavailable` (with `restored: true`); and
`await hass.config_entries.async_setup(entry.entry_id)` (or `async_reload`), after which they
come back with what the plug has (`tests/sim/test_plugs_in_home_assistant.py`).

How it works: the Zigbee2MQTT stand-in and Home Assistant's real MQTT integration share an
in-process broker with retained messages; the test library's mocked paho client is routed through
it. The fake FRITZ!Box serves HTTP on `127.0.0.1` (the only address the test library lets sockets
reach), and Home Assistant's `fritzbox` integration is set up through its config flow, so
`pyfritzhome` talks real HTTP to it. The simulated Shelly serves HTTP and its WebSocket on
`127.0.0.1` too, and Home Assistant's `shelly` integration is set up through its config flow, so
`aioshelly` talks to it as to a device; Bluetooth and zeroconf, which the integration depends on,
are the test library's mocks. The simulated PortaSplit serves its TCP port on `127.0.0.1`, and
Home Assistant's `midea` integration, with the real `midea-local`, is set up through its manual
flow; its discovery needs the fixed UDP port 6445, held one test at a time
(`midea_discovery`). That port has to be free on 127.0.0.1: while `cave demo` runs on the same
machine, its simulator holds it and every test that sets up the Midea integration fails with
"address already in use"; stop the demo first (`cave demo down`). `midea-local` keeps its time with the event loop's clock, which the `freezer`
fixture freezes too, so its heartbeat, its 30 s query and its read timeouts move with
`async_advance` like everything else. The simulators run on Home Assistant's clock. On start, after
Home Assistant has processed discovery, every device's state (and the outdoor sensor's temperature)
is published once more, which is what Zigbee2MQTT does 30 s after Home Assistant's birth message.

Control functions of `SimulatedHome` (the control API calls the same ones):
`set_window(device_id, is_open)`, `set_room_temperature(room_id, t)`, `set_room_humidity(room_id, h)`,
`set_outdoor_temperature(t)`, `set_outdoor_sensor_online(online)`, `set_silent(device_id, silent)`, `set_online(device_id, online)`,
`configure_zigbee2mqtt(passive_timeout_minutes=)`, `turn_dial(device_id, target | "off" | "on")`,
`set_device_mode(device_id, mode)`, `set_battery(device_id, level, low=None)`,
`configure_fritzbox(report_delay=, summer=, holiday=, txbusy_while_pending=, window_target=, locked_command=, down=, down_reply=)`,
`detect_open_window(device_id, minutes)`, `set_fritz_lock(device_id, lock=, device_lock=)`,
`set_returns_on_feed(device_id, returns)`, and for the garage door `garage_remote()`,
`configure_garage_door(locked=, contact=, travel_time=, opens_after_power_cut=)`,
`set_opener_power(on)`, `configure_shelly(ShellySettings(...))`, `set_shelly_wifi(connected)`,
`set_shelly_power(on)`, `drop_next_shelly_command(mode)`, `set_shelly_password(password)`, for
the plugs `press_plug_button(slug)`, `set_plug_wifi(slug, connected)`, `set_plug_power(slug, on)`,
`configure_plug(slug, PlugSettings(initial_state=...))`, and for the PortaSplit `portasplit_remote(power=, mode=, target=, fan=, swing=, preset=, out_silent=)`,
`configure_portasplit(settings)`, `set_portasplit_tank(full)`, `set_portasplit_power(on)`,
`set_portasplit_network(network)`, `portasplit_refuse_for(seconds)`;
state: `device_state(device_id)`, `state()`, `garage_state()`, `plugs_state()`,
`outdoor_sensor_state()`, `portasplit_state()`, and the objects in `home.rooms`, `home.devices`,
`home.zigbee.devices`, `home.fritzbox`, `home.shelly`, `home.garage_door`, `home.plugs` (by slug;
`home.plug(slug)` raises for an unknown one), `home.outdoor_sensor`, `home.portasplit`. `republish_states()` publishes every state again, as
after Home Assistant's birth message.

## Models, fixtures and recordings

The models are data: `cave_sim/zigbee/models.py` lists each model's exposes, transcribed from
zigbee-herdsman-converters v26.125.0 (the version Zigbee2MQTT 2.14.3 pins), with the source next to
each model, plus the reporting configuration its `configure` sets up. `cave_sim/zigbee/discovery.py`
is a transcription of Zigbee2MQTT 2.14.3's `lib/extension/homeassistant.ts` that turns them into
discovery messages. Adding a model means adding its description, a behaviour class if it needs one,
and regenerating the fixtures.

The Zigbee2MQTT image in `compose.yaml` and this stand-in move together, by hand, in one pull
request: copy the changes of the new version's files listed under the sources below and of its
converters, regenerate the fixtures, and update the version everywhere it is named, in the
stand-in's code, its tests, `compose.yaml` and the documents (`git grep -e 2.14.3 -e v26.125.0`
finds them, with the old version numbers).
Dependabot ignores the image for that reason (`.github/dependabot.yml`).

At run time the discovery messages and the initial state come from `cave_sim/zigbee/fixtures/<model>.json`,
with the device's name and addresses as placeholders (`@FRIENDLY_NAME@`, `@OBJECT_ID@`, `@IEEE@`,
`@COORDINATOR_IEEE@`). The shipped fixtures are generated:

```sh
cd sim && uv run python -m cave_sim.zigbee.fixtures          # regenerate
cd sim && uv run python -m cave_sim.zigbee.fixtures --check  # what a test runs
```

**Recording a real device.** With a real Zigbee2MQTT (Home Assistant discovery on) and the device
paired under a friendly name containing a capital letter or a space, logged in with Home
Assistant's broker login (`CAVE_MQTT_USER` and `CAVE_MQTT_PASSWORD` of the server's `.env`), which
may read Zigbee2MQTT's topics and the discovery messages; the recorder publishes nothing:

```sh
cd sim && uv run python -m cave_sim.zigbee.record --host 127.0.0.1 --username "$CAVE_MQTT_USER" \
    --password-env CAVE_MQTT_PASSWORD --friendly-name "Wohnzimmer Heizung Fenster" --model TRV-ZBT --seconds 120
```

Touch the device (or publish `{"state": ""}` to its `/get` topic) so that it reports within the
time. The recording replaces `fixtures/<model>.json`, with a `source` starting `recorded:`; the
simulator then publishes exactly the recorded messages, and the generator leaves the file alone.
The model still decides how the device reacts to commands, so the two must agree: `--check`
(which a test runs) compares every recorded fixture with its model (entities, modes, ranges, steps,
options, payloads, command topics) and names what to change in `models.py`.

**Recording the real Shelly.** The simulated Shelly answers with `cave_sim/shelly/fixtures/S4SW-001X16EU.json`,
built from Shelly's documentation; what the device itself answers replaces it. With the Shelly on
the network (and before it is wired to the opener, or with someone watching the door: recording
moves nothing, but it is a connection to the device that drives the door):

```sh
cd sim && CAVE_SHELLY_PASSWORD='...' uv run python -m cave_sim.shelly.record \
    --host 192.168.178.50 --password-env CAVE_SHELLY_PASSWORD
```

It asks what Home Assistant asks when it sets the device up (`Shelly.GetDeviceInfo`,
`Shelly.GetConfig`, `Shelly.GetStatus`, `Shelly.ListMethods`), through `aioshelly`, and writes the
fixture with a `source` starting `recorded:`. The device's MAC address (in every spelling), ID and
name become the placeholders `@MAC@`, `@ID@` and `@NAME@`, and the names of its components
`null`; the Wi-Fi networks' names, the router's BSSID, the device's addresses, latitude and
longitude, the time server, the MQTT server, user, client ID and topic prefix, the outbound
WebSocket server, the UDP addresses, a backup's link and `ui_data` become invented values or
`null` (`PRIVATE` in `record.py`; the list is in `docs/hardware-acceptance.md`). Read the file
before committing it. The simulated settings (`input:0` and `switch:0`) are then applied over what
was recorded, and the status's `switch:0` and `input:0` keep the recorded fields the simulator does
not model. `tests/sim/test_shelly_record.py` records the simulated device this way and runs a new
device on the result.

**Recording the real FRITZ!Box.** The fake box's timing and its answers to three open points of
concept section 12 (a setpoint reported before the valve has it, a neutral timetable, the box's
window detection) are assumptions. `cave_sim.fritz.record` records what Home Assistant's
FRITZ!SmartHome integration reports for one thermostat, so that they can be read from a real box
(work package 60). It reads Home Assistant's REST API with a long-lived access token (a profile
page of Home Assistant makes one), polls the thermostat's entities every few seconds, and writes
only the changes, with their time in seconds since the start, to
`cave_sim/fritz/recordings/FRITZ-302-<scenario>.json`. It only reads: it sends no command to Home
Assistant or the box, so what the owner does meanwhile (a new setpoint, a turn of the dial, an
open window) he does by hand and announces by typing `command`, `dial`, `window-opened` or
`window-closed` and Enter, which makes a mark with its time. The device slug is the part of the
entity IDs after the domain (`climate.<slug>`); a home whose entity IDs are in another language
names an entity with `--entity ROLE=ENTITY_ID`:

```sh
cd sim && HA_TOKEN='...' uv run python -m cave_sim.fritz.record --url http://<Home Assistant>:8123 \
    --token-env HA_TOKEN --device-slug <slug> --scenario setpoint --seconds 1800
```

The scenarios are `setpoint`, `dial`, `window-detection`, `timetable` and `idle`; the checklist in
work package 60 says what to do in each. What the file holds is protocol shape: the entities by
role, never by ID or name; every temperature as the difference in kelvin to the recording's first
reading (the 8 to 28 °C range, the 0.5 K step and the modes of the integration stay); the time as
seconds since the start, never a clock time or a date, and the box's next scheduled change only as
`set` or `unknown`; the battery as `low` or `ok`; a state or attribute that is not one of the
expected words as `@OTHER@`. Before it writes, the recorder searches the result for every ID,
name and the slug it read and for the shape of an AIN, a MAC address, an IP address, a date and a
clock time, and writes nothing if one is there. Home Assistant polls the box every 30 seconds, so
a time in a recording is known to within that, and the valve's position is not reported at all.
Read the file before committing it. `tests/sim/test_fritz_record.py` shows each of these with
invented states, and that the entity IDs it reads are those the real integration makes for the
simulated box. Nothing yet changes the simulator from a recording.

## Sources

| What | Source |
|---|---|
| Discovery, entity IDs, topics, availability, state publishing, command parsing | Zigbee2MQTT 2.14.3: `lib/extension/homeassistant.ts`, `lib/extension/publish.ts`, `lib/extension/availability.ts`, `lib/controller.ts`, `lib/mqtt.ts`, `lib/model/device.ts`, `lib/util/stringify.ts` |
| Model exposes and reporting | zigbee-herdsman-converters v26.125.0: `src/devices/sonoff.ts`, `src/devices/bosch.ts`, `src/lib/bosch.ts`, `src/lib/modernExtend.ts`, `src/lib/exposes.ts`, `src/lib/ewelink.ts`, `src/lib/reporting.ts`, `src/converters/toZigbee.ts` |
| Sonoff fallback after two hours, return on the next value | zigbee-herdsman-converters pull request 8873 (comments of its author), and the `temperature_sensor_select` description in sonoff.ts |
| Bosch remote temperature at least every 30 min, boost 5 min, window mode | `src/lib/bosch.ts` descriptions |
| FRITZ! login | FRITZ! "HTTP_Session-ID_EN.pdf" (via fritz.com/en/pages/interfaces), whose worked examples are tests |
| FRITZ! smart-home API | FRITZ! "AHA-HTTP-Interface.pdf", 05.08.25 (`fritz.support/resources/AHA-HTTP-Interface.pdf`, read on 5 December 2026 for the 440 and 350: the `functionbitmask` bits, `<humidity><rel_humidity>`, `etsiunitinfo` and its unit type 514, the alert's `state` and `lastalertchgtimestamp`) |
| The FRITZ!Smart Control 440 and 350 as the box lists them | `pyfritzhome` 0.6.21's test data for a 440 (`functionbitmask` 1048864, four buttons); Home Assistant core issue 142506 (a real 350 on FRITZ!OS 8.02: a main device with `functionbitmask` 1 and the battery, a unit `<AIN>-1` with 8208 and the alarm) |
| The automatic offset from a 440 | AVM knowledge base article 3422, "Am Smart-Home-Gerät gemessene Temperatur anpassen", section 3, read on 5 December 2026 |
| What Home Assistant asks of the box | Home Assistant 2026.11.3 `homeassistant/components/fritzbox` and `pyfritzhome` 0.6.21 |
| What the FRITZ! recorder reads, and what is confirmed | Home Assistant 2026.12.4 (the pin) `homeassistant/components/fritzbox`, read on 22 December 2026 at 2026.12.2, the same files in it, and unchanged from 2026.11.3 in what is used here: `climate.py` (hvac modes heat and off, presets eco, comfort and boost, 8 to 28 °C, half-degree precision; a target of 126.5 or 127 reads as no target; commands refused in summer mode, holiday mode or key lock), `sensor.py` (the comfort, eco, next scheduled temperature, next scheduled change time and preset sensors; with a neutral timetable, `endperiod` 0, they read unknown), `binary_sensor.py` (open window detected from `windowopenactiv`, the two locks, the battery, holiday and summer mode), `coordinator.py` (a poll every 30 seconds; a device that is not present is unavailable), `strings.json` (the entity names the recorder's roles follow); `pyfritzhome` 0.6.21 `devicetypes/fritzhomedevicethermostat.py` (what `<hkr>` it reads). The box's own side of the three open points is in no source and stays assumed until recorded |
| The Shelly 1 Gen4 and its components | Shelly's API documentation, shelly-api-docs.shelly.cloud/gen2, read on 2 December 2026: `Devices/Gen4/Shelly1G4` (the components: `input:0`, `switch:0`, Sys, WiFi, BLE, Cloud, MQTT, Ws, Script and others), `ComponentsAndServices/Shelly` (`Shelly.GetDeviceInfo` and `/shelly`, `GetConfig`, `GetStatus`, `ListMethods`, `GetComponents`, `SetAuth`), `ComponentsAndServices/Switch` (`in_mode`, `initial_state`, `auto_off`, `auto_off_delay`, `Switch.Set` with `toggle_after`, the status fields), `ComponentsAndServices/Input` (`type`, `invert`, `state` `null` for a button, the push events) |
| The Shelly Plug M Gen3 and its components | Shelly's API documentation, shelly-api-docs.shelly.cloud/gen2, read on 16 December 2026: `Devices/Gen3/ShellyPlugMG3` (the components: System, WiFi, Bluetooth Low Energy, Cloud, MQTT, Outbound Websocket, `switch:0`, PLUGS_UI, virtual and BTHome components, Matter, up to 10 scripts; the PLUGS_UI component with its methods, its configuration, `leds.mode` `power`, `switch`, `off`, `controls.switch:0.in_mode` `momentary` (the button switches the relay) or `detached`, no status, and its `GetConfig` example, which the fixture has as it stands), `ComponentsAndServices/Switch` (the configuration's `initial_state` `off`, `on`, `restore_last`, `match_input`, `auto_on`, `auto_off`, the limits; the status of a switch with power metering: `apower`, `voltage`, `current`, `aenergy` with `total`, `by_minute` and `minute_ts`, `temperature` with `tC` and `tF`), `ComponentsAndServices/Shelly`, `Sys`, `WiFi`, `Cloud`, `BLE`, `Mqtt`, `Ws` (their fields, as for the Shelly 1 Gen4) |
| What Home Assistant creates for the plug | `aioshelly` 14.8.1 `const.py` (`MODEL_PLUG_M_G3` = `S3PL-30110EU`, "Shelly Plug M Gen3", generation 3, supported, `GEN3_MIN_FIRMWARE_DATE` 2023-11-02), `rpc_device/device.py` (`plugs_ui_setconfig`, `update_component_config` with `PLUGS_UI` for `plugs_ui`); Home Assistant 2026.12.4 `homeassistant/components/shelly`: `switch.py` (`is_rpc_exclude_from_relay`: a light instead of the switch when `sys.ui_data.consumption_types` names lights; the input lock only where the switch's configuration has `in_locked`), `sensor.py` (`power`, `energy` from `aenergy.total` in Wh shown in kWh, `voltage`, `current` and `temperature` disabled by default, a sensor only for a field the status has), `binary_sensor.py` (the four problem sensors of a switch with `apower`), `select.py` (the LED mode of `plugs_ui`), `coordinator.py` (`RPC_CONFIG_STATE_KEYS`: a `config_changed` of `plugs_ui` refreshes its configuration, one of `switch:0` beyond `in_locked` reloads the entry), `entity.py` (`async_setup_rpc_attribute_entities`) |
| RPC frames, authentication, notifications | The same documentation, `General/Authentication` (digest with SHA-256, user `admin`, realm the device ID, `ha2` of `dummy_method:dummy_uri`, the 401 challenge, what needs no authentication) and `General/Notifications` (`NotifyStatus`, `NotifyEvent` with `config_changed`, notifications only to a client that has sent a request with `src`) |
| What the client sends and expects | `aioshelly` 14.0.1: `common.py` (`get_info`), `rpc_device/wsrpc.py` (frames, `AuthData`, the 401 handling), `rpc_device/device.py` (`initialize` and `_init_calls`, `switch_set`, `supports_scripts`, `poll`), `const.py` (`MODEL_1_G4`, firmware dates, timeouts, `WS_HEARTBEAT`) |
| The outdoor sensor's discovery | Home Assistant 2026.11.3 `homeassistant/components/mqtt`: `schemas.py` (`default_entity_id`; `object_id` is no longer read, and discovery drops it), `entity.py` (`_init_entity_registry`: the entity ID from `default_entity_id`; `_message_callback` and `_attrs_have_changed`: a message is written to the state only when it changed something, or with `force_update`; `_set_entity_name`: no `name` and a device class give the name `Temperature`), `sensor.py` (`force_update`, default off) |
| The PortaSplit's protocol | `midea-local` 15.2.1 (the version Home Assistant 2026.11.3's `midea/manifest.json` pins): `discover.py`, `security.py`, `device.py` (`connect`, `authenticate`, `refresh_status`, `_run`, `_read_loop`; `QUERY_TIMEOUT`, `SOCKET_TIMEOUT`, `RESPONSE_TIMEOUT`), `message.py`, `crc8.py`, `devices/ac/__init__.py` and `devices/ac/message.py`. Each message's source is in the table above |
| What Home Assistant asks of the PortaSplit | Home Assistant 2026.11.3 `homeassistant/components/midea`: `config_flow.py` (`async_step_user` menu, `async_step_manually`, `_async_create_midea_entry`), `__init__.py` (`async_setup_entry`, `_async_discover_current_ip`), `climate.py`, `switch.py`, `sensor.py`, `entity.py` |
| The PortaSplit's reported behaviour | Home Assistant core issues 194444 (a half degree taken as the whole degree above) and 195799 (a command in quick succession lost); Midea AC LAN issue 1008 (capabilities that leave out modes); the Midea Smart AC project's README (connections dropped and refused for a while) |
| What Home Assistant asks of the Shelly | Home Assistant 2026.11.3 `homeassistant/components/shelly`: `manifest.json` (`aioshelly==14.0.1`; depends on `bluetooth`, `http`, `network`), `config_flow.py` (`async_step_user`, `user_manual`, `credentials`), `__init__.py` (`_async_setup_rpc_entry`), `coordinator.py` (`ShellyRpcCoordinator`: reconnect every `RPC_RECONNECT_INTERVAL` = 60 s and at once after a disconnect; a `config_changed` event reloads the entry after `ENTRY_RELOAD_COOLDOWN` = 60 s), `binary_sensor.py` and `utils.py` (`is_rpc_momentary_input`: no binary sensor for a `button` input), `event.py` (an event entity for it instead), `switch.py` |
| The allocators' telegrams | wmbusmeters at tag 3.1.1: `drivers/src/qcaloric.xmq` (the driver, `mvt = QDS,3a,08`, and its test telegram `HCA5_3a`, whose fields `cave_sim/wmbus/telegram.py` follows), `src/wmbus_utils.cc` (`decrypt_TPL_AES_CBC_IV`: OMS security mode 5), `src/wmbus_rtlwmbus.cc` (the line format of `rtl_wmbus`), and its README (`stdin:rtlwmbus`, `rtlwmbus:CMD(...)`). What the display shows and how often it sends: QUNDIS's data sheet of the Q caloric 5.5 of 7 May 2026 (concept section 15.2) |
| The opener's sequence | Hörmann, "Anleitung für Montage, Betrieb und Wartung, Garagentor-Antrieb", TR10A039-F RE / 06.2010 (SupraMatic, series 2, internal receiver), sections 1.3 ("Impulsfolgesteuerung": "Bei jeder Tastenbetätigung wird das Tor entgegen der letzten Fahrtrichtung gestartet, oder eine Torfahrt wird gestoppt."), 3.1 (mechanical locks of the door out of service), 3.7.2 (external push-button, potential-free closing contacts in parallel), 6.3 and 8.3.1 (1st impulse to an end position, 2nd stop, 3rd the other way, 4th stop), 6.3.1 (thermal protection), 13.1 (run-time limit of about 60 s), 14.1 ("Kein Referenzpunkt", cause "Netzausfall"). The same sections in TR10A019-D RE / 07.2010 (series 2, external receiver), which hoermann.de serves |

## Known differences from the real devices

General (Zigbee2MQTT):

- Only the parts of Zigbee2MQTT that face Home Assistant exist: no Zigbee network, pairing, groups,
  scenes, OTA, `bridge/devices` or the web UI. `bridge/info` carries only what the bridge entities
  read; the bridge's `log_level` select, network map and coordinator version entities are left out.
- Availability follows Zigbee2MQTT's passive check (`availability.ts`): a silent device stays
  available until `passive_timeout_minutes` (default 1500) after its last message. A device that
  answers counts as heard all the time, since real devices check in regularly; the moment it falls
  silent is its last message. Commands to a silent device fail without anything being published;
  the device keeps regulating with its own settings, and its own registers (`state`) stay separate
  from Zigbee2MQTT's cache (`zigbee2mqtt_state`), so a dial turned meanwhile is reported on return.
  `availability` (`online: false`) is a shortcut that shows a device unavailable at once.
- After a write the device's own report follows only where the stored value differs from the sent
  one (a setpoint rounded to 0.5 K). A real device reports when the attribute changed by at least
  its reportable change (0.1 °C for the setpoint), which makes no difference to Home Assistant.
- A setpoint outside the device's range is refused, as the ZCL attribute's limits make the device
  answer `INVALID_VALUE`. Other numeric values outside their range are published optimistically,
  because Zigbee2MQTT's `numeric` converter does no range check, and ignored by the device, as
  zigbee-herdsman-converters PR 8873 observed for the TRVZB's external temperature (assumed for
  the others).
- Attribute reporting follows each model's configured minimum, maximum and reportable change, checked
  on every 60 s step of the room model and after a change made through the control API. Battery
  levels change only through the control API.
- `linkquality` is fixed at 120; device `sw_version` is "Zigbee2MQTT 2.14.3" because the devices
  report no software build ID; the coordinator is "EmberZNet 8.0.2.0" at `0x00124b0000000001`.

Thermostats (all):

- The valve is proportional: fully open 1 K below the setpoint. The own sensor reads the room plus
  up to 2 K next to an open valve (with a 10-minute lag), so regulating on it under-heats the room,
  as the concept expects. On-device schedules, PID modes, temperature accuracy, valve positions,
  calibration of the motor and the device's own window detection are stored and reported but have
  no effect. Mode `auto` heats to the current setpoint.

TRV-ZBT and TRVZB:

- The external temperature is used while `temperature_sensor_select` is `remote_temperature` and
  the last value is less than two hours old; then the device reports `remote_source_offline` and
  regulates on its own sensor; the next value brings it back (switchable with
  `POST /api/devices/{id}/sonoff`, since our own hardware has not confirmed it). While the external
  value is in use it is reported as `local_temperature`. The two hours and the return are observed
  for the TRVZB only (zigbee-herdsman-converters PR 8873); applying them to the TRV-ZBT is an
  assumption.
- Frost protection opens the valve below `frost_protection_temperature` while the mode is `off`.

BTH-RA:

- The remote temperature is used for 30 minutes after it was written. `operating_mode: pause` and
  `window_detection: ON` close the valve, `boost_heating: ON` opens it for 5 minutes. A setpoint
  written over Zigbee is reported with `setpoint_change_source: externally`, a dial turn with
  `manual` (an assumption). Frost protection below 5 °C is assumed.

SNZB-02P and SNZB-04P:

- The SNZB-02P reports by its configured reporting (10 s, 1 h, 1 °C and 1 %); real ones may
  report smaller changes. Humidity is not modelled: it stays where it was set.
- The SNZB-04P has no settable property; its contact is the window of its room. Tamper never
  triggers.

FRITZ!Smart Thermo 302 and the FRITZ!Box:

- One delay (`report_delay`) governs both when the box reports a new setpoint and when the valve
  applies it; whether a real box reports before the valve has it is open (concept section 12). A
  dial turn is known to the box at once.
- While summer mode, holiday mode or the key lock via UI/API is active, the box reports `lock` set.
  Home Assistant refuses commands itself, by the values it last polled, with a
  `HomeAssistantError`. In the up to 30 s between the lock being set and the next poll the command
  reaches the box. What a real box then answers is not documented, so `locked_command` chooses:
  `refuse` (HTTP 400, which reaches the caller of the service as `requests.HTTPError`, not as a
  `HomeAssistantError`) or `ignore` (HTTP 200 and no effect, so only the missing confirmation shows
  it). Both are tested.
- The thermostat's own window detection can be triggered (`window-detection`); it closes the valve
  and reports `windowopenactiv`. Whether a real box shows the target unchanged or as OFF (253)
  meanwhile is open (concept section 12): `window_target` chooses; with `off` Home Assistant
  shows the thermostat as off.
- **Confirmed and assumed, as of the pinned versions (work package 60).** Confirmed from the
  sources of the integration and `pyfritzhome`, which is what Home Assistant does with an answer:
  the 30 s poll, the entities and their IDs, what a 126.5 or 127 target and an unknown timetable
  look like in Home Assistant, the refusals in summer mode, holiday mode and key lock. Assumed, because only
  a real box can tell and no recording of one exists yet: one delay for the box's report of a
  setpoint and the valve's taking it (the simulator reports no earlier than the valve has it), the
  box learning a dial turn at once, the neutral timetable's `endperiod` 0 and `tchange` 255, what the
  box reports as target during its own window detection, the box's answer to a command in a
  locked state, the live measured temperature, and the box's answers while it restarts. The
  recorder (`cave_sim.fritz.record`) makes the first four visible from Home Assistant's side; the
  tuning waits for the owner's recordings.
- **The box restarting**, as after a FRITZ!OS update: with `down` every request fails, in one of
  two ways (`down_reply`), because how a real box fails while it restarts is not confirmed. `none`
  (the default): the HTTP side closes each connection before a response, which `requests` 2.34.2
  raises as `requests.exceptions.ConnectionError` (`requests/adapters.py`, `HTTPAdapter.send`), as
  it does for a refused connection and, as `ConnectTimeout`, a subclass, for one that is not
  accepted in time. `error`: HTTP 503, which `pyfritzhome`'s `_request` (`raise_for_status`) raises
  as `requests.exceptions.HTTPError`. Not played: a connection that is accepted and never answered
  (`ReadTimeout`, which is not a `ConnectionError`) and a page that is not XML during the login
  (`ElementTree.ParseError`); for Home Assistant both take the path of `error` below. When it is up
  again, the box has forgotten every session. What Home Assistant 2026.11.3's `fritzbox` integration then does, read in
  its source: a poll that fails with `ConnectionError` or `HTTPError` (the 403 of a lost session)
  schedules a reload of the entry "to ensure proper re-login" (`coordinator.py`,
  `_async_update_data`); the unload writes every entity as unavailable (`helpers/entity.py`,
  `async_remove`), and the set-up logs in again (`coordinator.py`, `async_setup`). There only a
  `ConnectionError` is `ConfigEntryNotReady`: the entry waits in `setup_retry`, and Home Assistant
  tries again after a delay that doubles from 5 seconds up to 10 minutes (`config_entries.py`,
  `async_setup`, `SETUP_RETRY_MAX_WAIT`), so the thermostats can stay unavailable for up to ten
  more minutes once the box is back. Any other exception during the login (`HTTPError`,
  `ReadTimeout`, a parse error) is caught by nothing of the integration: Home Assistant logs
  "Error setting up entry", sets `setup_error` and does not try again, and the thermostats stay
  unavailable until the entry is reloaded. The thermostats keep
  regulating on their setpoints meanwhile; what a real box reports right after its restart, the
  values it had or something else, is not confirmed. `tests/sim/test_fritzbox.py` drives the down
  state with `pyfritzhome` itself and with Home Assistant.
- `BlockTime` is always 0 (a real box blocks logins after failures; pyfritzhome would sleep).
  `txbusy` is 0 unless `txbusy_while_pending` is set, because pyfritzhome waits with real sleeps
  while it is 1. The timetable is neutral: no next change (`endperiod` 0, `tchange` 255).
- The measured temperature is reported live; a real thermostat reports every few minutes. There
  are no statistics (`getbasicdevicestats`), switches, templates or triggers.
- `sensor_bias` makes the thermostat's own sensor read a fixed amount above the room, as in a
  cove, on top of the radiator's warmth that every simulated thermostat has.

FRITZ!Smart Control 440 and 350 (work package 19; no real one has been seen, concept section 12):

- The 440 reports its room's temperature in 0.1 K and its humidity in whole percent, at once and
  every time it is asked; its buttons are never pressed, and their names are assumed. Its
  firmware (05.10) is that of `pyfritzhome`'s test data.
- The 350's alarm `state` is 1 while the window is open and 0 while it is closed: FRITZ!'s
  document calls it the last alarm state sent and does not say which value is open (assumed). The
  box learns of a change at once, with `lastalertchgtimestamp` the time of the change.
- Out of reach (`availability`), a 440 or 350 is not present at once, with empty values, the 350's
  main device and its unit together; a real box waits a time it does not document. A window
  opened or closed meanwhile is unknown to the box until the 350 is back, which then reports it.
- **The automatic offset**: a thermostat with an `external_sensor` gets, at each step of the
  simulator, an offset of the 440's reading minus its own, rounded to 0.5 K, while the 440 is
  present (kept while it is not); it regulates on, and reports, its own reading plus the offset,
  and `<offset>` in its `<hkr>` shows it in tenths of a kelvin. So the offset also takes in the
  radiator's warmth while the valve is open. How often and in which steps a real box changes the
  offset, and whether the thermostat reports its reading with it, AVM does not say. The box's own
  link from a 350 to a thermostat ("Fenster-auf-Erkennung für Heizkörperregler") is not played:
  this project leaves it unset (`docs/pairing.md`).

The simulated Shelly 1 Gen4 (no real one has been seen; concept section 12):

- **From the documentation:** the components and their fields as listed under "Sources"; the
  meaning of `in_mode` `follow`, `flip`, `detached` and `activate`, of `initial_state`, `auto_off`
  and `auto_off_delay`, of the input's `type` and `invert`; `state` `null` for a button input; the
  RPC frames, the digest authentication and its challenge; `/shelly` and `Shelly.GetDeviceInfo`
  without authentication; `NotifyStatus` with what changed (a key that disappears as `null`) and
  `NotifyEvent` with `config_changed`, `restart_required` and `cfg_rev`; notifications only to a
  client that has sent a request with `src`.
- **Assumed:** the firmware (`fw_id` `20260601-000000/1.7.0-g0000000`, `ver` 1.7.0, chosen after
  the date `aioshelly` requires of a Gen4 device, 2024-09-02), the application name `S1G4`, the
  ID's prefix `shelly1g4-`, the memory and file-system figures, the Wi-Fi's signal and address, the
  list of methods, the error codes other than 401 (404 for an unknown method, -103, -105). The
  factory settings in the fixture (`in_mode` `follow`, `initial_state` `match_input`, `auto_off`
  off after 60 s) are not documented; Shelly's pages do not say what a new or reset device has.
  The fixture leaves out the components whose fields the documentation does not show or Home
  Assistant does not read for this device (Matter, Zigbee, KNX, Modbus, BTHome, virtual
  components); `Shelly.GetComponents` reports none. `momentary` (each push of a button toggles the
  relay) and what `follow`, `flip` and `activate` do with a button input are assumed; `cycle` is
  refused (two outputs). The status's `source` after the input or the timer switched the relay
  (`switch`, `button`, `timer`) is assumed; `WS_in` for a command and `init` at power-on are
  documented examples. A button's push events are reported at once (`btn_down` on pressing,
  `btn_up` and `single_push` on releasing); a real device waits to tell a single push from a double
  one. A switch-on while the relay is on starts `auto_off` again.
- **Differences:** the device answers at once; a real one takes some milliseconds, and its Wi-Fi
  can be slow in a garage (concept section 12). Without Wi-Fi or power its connections close at
  once, while a real device simply disappears: a client then notices only by the WebSocket's
  heartbeat (`aioshelly`: 55 s) or a call's time-out (10 s), so Home Assistant may show the device
  available for up to about a minute longer than here. After `invert` is changed the new level
  applies at once (the documentation: the input has to change once first). The auth nonce is a
  number and the challenge carries `nc`, as before firmware 2.0.0; the documented 8-hex-digit `nc`
  and the stale-nonce handling of 2.0.0 are not simulated (`aioshelly` sends `nc` as a number).
  No HTTP form of RPC (`GET /rpc/<method>`), no outbound WebSocket, no cloud, MQTT, Bluetooth,
  scripts, schedules or webhooks; `Shelly.Reboot` is a power cycle after its delay. A recording of
  the real device (above) replaces the fixture; the hardware acceptance checklist has the point.

The simulated plugs, Shelly Plug M Gen3 (`cave_sim.shelly.plug`; none has been seen; what they
share with the Shelly 1 Gen4, the RPC, the authentication, the notifications, the Wi-Fi and the
power, is in `cave_sim.shelly.rpc` and as described above):

- **From the documentation:** the components as listed under "Sources"; the PLUGS_UI component's
  configuration as its `GetConfig` example has it (LED mode `power`, night mode off, the button
  `momentary`), that its button switches the relay while `momentary` and not while `detached`,
  and that it has no status; the fields of a metering switch's status; the values of
  `initial_state`; and from `aioshelly` 14.8.1, the model's name, generation and support.
- **Assumed:** the firmware (as for the Gen4, after `aioshelly`'s minimum for Gen3, 2023-11-02),
  the application name `PlugMG3`, the ID's prefix `shellyplugmg3-`, the memory figures, the
  Wi-Fi's signal and address; the switch's configuration beyond the documented example's fields
  that a plug cannot have (no `in_mode`, `in_locked` or `input_id`, since its button belongs to
  PLUGS_UI; no `power_restore_delay`, `counts` or `reverse`), its limits (`power_limit` 3000 W,
  `current_limit` 13 A, after the rating in concept section 18.1; `voltage_limit` 280 V and
  `undervoltage_limit` 0 as in the documentation's example) and its factory `initial_state`
  `off`, which Shelly's pages do not give (a real plug has since shown it, `docs/lamps.md`).
  `match_input` is refused, as the plug has no input. The status has `apower`, `voltage`,
  `current`, `aenergy`, `ret_aenergy` (always 0, as on a real plug with a lamp) and
  `temperature` and nothing else: not `freq`, `pf`, `counts` or `errors`, which the
  documentation shows "if applicable" without saying for which devices; a recording would show
  them, and Home Assistant would then add a sensor for each. The readings: 230.0 V, a constant
  28.5 °C, the current as the power over the voltage, the lamp's power exact and constant. The energy counter survives a
  power cut. The status's `source` after the button is `button` (`WS_in` for a command and `init`
  at power-on are documented examples). The energy is sent at the start of each minute, and the
  whole `switch:0` status at each change of the relay.
- **Differences:** as for the Gen4: the plug answers at once, and without Wi-Fi or power its
  connections close at once instead of the client noticing by its heartbeat. A lamp draws its
  power at once and exactly; a real one's reading takes a moment and varies. No overpower,
  overvoltage or overtemperature protection, no LEDs, no night mode, no schedules, timers beyond
  `auto_off` and `toggle_after`, scripts, webhooks, Matter, Bluetooth or BTHome. The button press
  is one action: no long press (the factory reset) and no push events, which the documentation does
  not list for this device. There is no recording tool for the plug yet: `cave_sim.shelly.record`
  is for the Shelly 1 Gen4; a recording of the plug would have to take the night mode's times out
  of `plugs_ui` as well, which tell when someone sleeps.

The door (`cave_sim.shelly.door`; Hörmann's manual as under "Sources"):

- **From the manual:** the sequence open, stop, close, stop, each impulse against the last
  direction or stopping a travel; an impulse to a closed door opens it; the remote and the
  Shelly's relay are two ways to the same impulse input; the run-time limit of about 60 s, so a
  `travel_time` above 60 s is refused, in the home description and the control API (what the
  opener does when the limit cuts a travel off is not modelled).
- **Configurable, because the manual does not settle it:** the travel time (`travel_time`, up to
  that limit); whether
  the first impulse after a power cut opens whatever the door did last (`opens_after_power_cut`,
  default yes: the manual names "Kein Referenzpunkt" after "Netzausfall" and, as the remedy, driving
  to Tor-Auf); whether the opener's power cut is the Shelly's too (`shelly_powered_by_opener`,
  default yes: concept section 13.1 has the Shelly on the opener's 24 V, which is not confirmed).
- **Assumed:** the door moves at a constant speed, a stopped one goes the rest in proportion, and
  the contact leaves closed the moment the door starts to open and closes only at the end. A
  locked door does not move and the opener forgets the impulse (in reality its force limit
  trips, section 7.6 and 7.8; what it then remembers is open). When power returns the opener is
  ready before the Shelly sets its relay. The thermal protection (section 6.3.1), soft start and
  stop, the light, the emergency battery and the light barrier are not modelled.
- **The contact's faults:** `wire_broken` and `magnet_shifted` read not closed whatever the door
  does (with a shifted magnet a closed door is not detected; that it never reads closed by chance
  on the way is assumed), `stuck_closed` reads closed whatever the door does (concept section
  13.2).

The simulated PortaSplit (`cave_sim.midea`):

- Only what Home Assistant's Midea integration uses for an air conditioner exists: no cloud, no
  version 1 or 2 units, no other appliance types, no Fahrenheit, no fresh air, no humidity sensor
  (group 5 answers "none"), no breezeless or wind angles, no error codes. Every part marked
  assumed in the tables above is open until the real unit's messages are recorded
  (`docs/hardware-acceptance.md`).
- The discovery reply comes from the port it was sent to; the TCP port it names is the one the
  unit listens on. The integration's manual flow connects to the port typed in, not to the one in
  the reply.
- The room model knows one unit per home. The unit's figures (cooling rate, power, sleep steps)
  are invented to make the room move plausibly, not measured.

The outdoor temperature sensor (`cave_sim.outdoor`) stands for Met.no, which it is not like:

- Met.no's weather entity is polled about once an hour and carries the temperature as its
  attribute `temperature`; the sensor reports a state every 60 s, and its temperature is only what
  was set through the control API, without a daily swing. A failed Met.no request makes the
  weather entity unavailable; here that is `POST /api/outdoor/availability` with `false`.
- `force_update` renews `last_reported` at every message, as a weather entity does at every poll.
  The Zigbee2MQTT stand-in's discovery, like Zigbee2MQTT 2.14.3's, has no `force_update`, so a
  Zigbee sensor's `last_reported` stays while its value does; for such a sensor the device's
  `last_seen` is the newest report (concept section 5.4).

The allocators (`cave_sim.wmbus`) are QUNDIS's as far as wmbusmeters' driver and test telegram
show them:

- Only the C-mode telegram every `interval` seconds; the walk-by telegram between 8 and 18 h,
  which adds the values of the previous 12 months, is not sent. The telegram's layout follows
  the driver's single test telegram of version 0x3a; a real device may send other records in
  other telegrams (issue 766 of wmbusmeters saw partly undecoded long telegrams).
- It counts evenly through each day, by a fixed share per month, not from a radiator's
  temperature; it has no start temperature and no summer suppression of its own. Its clock is
  exact, and its status shows no error.
- The `rtl_wmbus` line carries fixed signal strengths and no CRC bytes, as a frame whose checks
  passed.

## Synthetic seasons

`cave_sim.season` runs one room of the room model (`cave_sim.room`) through a stretch of days in
steps of ten minutes, without the devices: a thermostat on the radiator with a proportional valve
that regulates on its own reading, which sits next to the radiator (`RadiatorBias`); a schedule
of comfort and eco hours, days away, days with the home `off` and a window opened every morning
(`Schedule`); and weather around each month's long-term mean (`Weather`: a per-month anomaly, a
seeded day-to-day random walk whose days add up to nothing within each month, and a daily
swing). `simulate(SeasonSpec(...))` returns what the cost integration can see, every change of
the room's reason, target and schedule temperatures as the heating's entities show them, and the
truth per hour: the heat the radiator gave (`heating_per_hour` times the valve's opening, in K·h),
the room's and the thermostat's temperatures and the real outdoor temperature. An allocator counts
`units_per_heat` units per K·h; `display()` is what its display shows. The tests of
`custom_components/cave_costs` (`tests/cave_costs/seasons.py`) read it monthly like a flat and
compare the estimate with the truth. Every figure is invented.

**Rooms side by side, minute by minute** (`MinuteHome`, work package 38). The learning pre-heat's
tests (`tests/cave_heating/preheat_season.py`) need a warm-up timed to the minute and the rooms of
one home under one boiler, so `MinuteHome(MinuteSpec(...))` runs several rooms through the same
weather in steps of one minute, its target set from outside a minute at a time (`want`), and says
when each room really got warm. It adds what real valves and the owner's home have, each an
assumption, marked as such in the code: a valve controller with integral action (`IntegralValve`:
a proportional band of 1 K and an integral time of 40 minutes, with anti-windup), so that the
reading it regulates on reaches its target; a radiator that starts to warm 8 minutes after its
valve opens and follows with a time constant of 12 minutes (`DelayedRadiator`); a FRITZ!
thermostat that has a new target 3 minutes after it was sent; a thermostat that regulates on its
own reading next to the radiator (`regulates_on: reading`, the bias of 2 K times the radiator's
warmth, reported in steps of 0.5 K) or on the room sensor (`air`, reported in 0.1 K); a boiler
with no heat outside `heat_hours` (05:00 to 23:00 unless set); and, on chosen mornings, a radiator
that gives no heat until a given time (`no_heat_until`, as with a stuck valve pin). Together these
make a FRITZ! thermostat's reading first rise 12 to 22 minutes after the boiler starts, as the
owner saw about 15, and the room sensor's 30 to 43 minutes after it
(`tests/sim/test_preheat_simulator.py`). None of it changes `simulate` or the costs' seasons. The
room model of the running simulator gains only the boiler's day, from `heat_hours` above.
