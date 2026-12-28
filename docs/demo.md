# The demo

The whole system with simulated devices: Home Assistant with `cave_heating`, the broker, and the
simulators of `sim/` standing in for the Zigbee thermostats, room sensors and window contacts, for
a FRITZ!Box with a FRITZ!Smart Thermo 302, for a Shelly 1 Gen4 on a garage door, and for two
Shelly Plug M Gen3 with a lamp each. Nothing has to be bought or paired, and timings are in
seconds, so what takes minutes or hours at home happens while you watch.

## Start and stop

On a machine with Docker and the Compose plugin, 2.24 or newer (`compose.sim.yaml` uses its
`!reset`), from a checkout of this repository:

```sh
./cave demo           # build, start, set up; takes a few minutes the first time
./cave demo down      # stop; the demo's state is kept for the next start
```

`./cave demo` needs no `./cave init`, and it never touches the home's `.env` or state. It runs as
a stack of its own:

| | The demo | The home |
|---|---|---|
| Compose project | `cave-demo` | `cave` |
| Compose files | `compose.yaml` and `compose.sim.yaml` | `compose.yaml` |
| State directory | `~/.local/state/cave/demo` (`$XDG_STATE_HOME/cave/demo`); `--data DIR` chooses another | `CAVE_DATA` |
| Settings and secrets | `demo.env` in its state directory, generated, mode 0600 | `.env` |

The demo's state directory may not be the home's state directory, lie inside it or contain it, and
a directory that is not empty must be a demo's (one with its `demo.env`); `./cave demo` refuses
anything else before it writes a byte.

Home Assistant runs on the host network in both, so the demo and the home's stack cannot run at the
same time: `./cave demo` refuses while the home's stack runs; stop that with `./cave down` first.
The other way round, **a demo left running keeps the ports busy**, also after a reboot, because
its containers restart by themselves: `./cave up` for the home then fails on port 1883 or 8123.
Stop the demo with `./cave demo down` when you are done.

What `./cave demo` does, in this order:

1. checks the state directory, then creates it and `demo.env` (generated passwords, and the
   FRITZ!Box login the simulated box accepts) if they are missing;
2. builds the simulator image;
3. validates [`sim/demo/heating.yaml`](../sim/demo/heating.yaml) and stores it as the demo's
   applied copy, with the same validation the home's description gets: an invalid file stops here,
   before Home Assistant starts. The demo's lamps, [`sim/demo/lamps.yaml`](../sim/demo/lamps.yaml),
   are validated against it and stored the same way. Then it generates the heating dashboard for
   the demo home from them, and the lamps' automations;
4. starts the stack and runs the first-run setup of `./cave bootstrap` against the simulators: the
   owner account, MQTT, FRITZ!SmartHome connected to the simulated FRITZ!Box at
   `http://127.0.0.1:8480`, a schedule for each room, the switch that stands in for presence
   (below), the Shelly integration for the simulated Shelly of the garage door at
   `127.0.0.1:8482` and for the two simulated plugs of the lamps at `127.0.0.1:8483` and
   `127.0.0.1:8484`, one entry each (below; at home you add a Shelly in Home Assistant's UI), and
   the script token;
5. waits until the stack is healthy and says where to log in.

Run again, it starts the demo afresh (the containers are recreated) with the state it has.
`--timeout SECONDS` (default 300) bounds each wait. If `demo.env` is lost while the state is
kept, the demo refuses to start, because new secrets would no longer match the broker's and Home
Assistant's: remove the state directory (below) and start again. `./cave demo down` stops the
demo's containers even then.

## Looking around

Open `http://<this machine>:8123` and log in as `owner` (the demo's `CAVE_HA_OWNER_USER`); the
password is `CAVE_HA_OWNER_PASSWORD` in the demo's `demo.env`.

The demo home has four heated rooms and a winter garden with a sensor and no thermostat
(`sim/README.md` lists every device and entity):

| Room | Thermostats | Sensors |
|---|---|---|
| Wohnzimmer (`living_room`) | Sonoff TRV-ZBT and TRVZB, fed with the room temperature | room sensor, window contact |
| Schlafzimmer (`bedroom`) | Bosch BTH-RA, fed with the room temperature | room sensor, window contact |
| Bad (`bathroom`) | FRITZ!Smart Thermo 302, through the FRITZ!Box | room sensor |
| Flur (`hall`) | FRITZ!Smart Thermo 302, through the FRITZ!Box | none, and no schedule: a room as a home with FRITZ! thermostats only has it |
| Wintergarten (`winter_garden`) | none: a watched room, shown and never heated | room sensor |

Each room is a `climate.cave_<room>` thermostat in Home Assistant, with its reason
(`sensor.cave_<room>_reason`), its problem sensor and, but for the hall, its schedule under
Settings → Devices & services → Helpers (`schedule.living_room_heating`, `schedule.bedroom_heating`,
`schedule.bathroom_heating`). The heating dashboard, **Heizung** in the sidebar
(`/cave-heating`), shows the four heated rooms with their targets, reasons and history, and a
maintenance view with batteries and problems; it is generated for the demo home when the demo
starts. The demo's commands are `./cave demo` and `./cave demo down` only: the home's commands,
such as `./cave apply`, work on the home's state and never on the demo's.

**Presence.** At home, presence comes from the phones' device trackers of FRITZ!Box Tools. The
simulated FRITZ!Box has no TR-064 interface, which FRITZ!Box Tools needs, so the demo leaves
FRITZ!Box Tools out and uses a switch instead: `input_boolean.demo_someone_home` ("Demo: someone is
home"). Turn it off and the home is away after five seconds; turn it on and everyone is back.
FRITZ!Box Tools, and with it presence from the FRITZ!Box, is unproven until it runs against a real
FRITZ!Box.

**The garage door.** The demo home has a garage door: a simulated Shelly 1 Gen4 wired to a
simulated Hörmann SupraMatic of series 2, with the Shelly's settings that concept section 13.3
asks for (rule G7). The first run sets up Home Assistant's Shelly integration for it, at
`127.0.0.1:8482`, as you would add a real Shelly in Home Assistant's UI. It shows up as the device
**Garage** with `switch.garage`, the relay that gives the opener its impulse, and
`binary_sensor.garage_input_0`, the reed contact, which is on while the door is closed. The
garage door's logic, `cave_garage`, runs on top with the demo's `sim/demo/garage.yaml`: the card
**Garage door** on the heating dashboard opens the door after a confirmation, one impulse, and the
door opens in 10 s while the contact goes off. The demo's door has a light barrier in its
configuration, so it can also be closed by command; a real door counts as having none until it is
checked, and is then not closed by command (concept section 13.3, rule G9). For the arrival rule
the first run creates two switches: `input_boolean.demo_phone_home` ("Demo: the phone is home")
and `input_boolean.demo_phone_in_car` ("Demo: the phone is connected to the car"). Switch
**Arrival opening** on in the card, turn the phone off, wait more than a minute, turn the car
connection on again (which reports it anew) and the phone on: three seconds later the door opens, and a
notification says so; a second arrival within two minutes does not open it again. Switching the
relay `switch.garage` on directly, past `cave_garage`, is something the system did not command:
the door's problem goes on (rule G7), and **Clear problem** in the card clears it. The
simulators' control API has a remote and the faults a door can have:

```sh
# the remote, which the Shelly does not see: the door moves, only the contact tells
curl -X POST localhost:8481/api/garage/remote -d '{}'
# the contact's wire breaks: the door reads as not closed
curl -X POST localhost:8481/api/garage/door -d '{"contact": "wire_broken"}'
# the Shelly loses its Wi-Fi, and comes back (Home Assistant tries every 60 s)
curl -X POST localhost:8481/api/garage/shelly/wifi -d '{"connected": false}'
# the door, the Shelly and its settings
curl localhost:8481/api/garage
```

**The air conditioner.** The bedroom has a simulated Midea PortaSplit, off at the start. The
first run sets up Home Assistant's Midea integration for it as you would add a real unit by hand:
its manual config flow with the unit's appliance ID, the address `127.0.0.1`, the port `6444`,
and its token and key (invented, the simulator's own; `MIDEA` in `ops/cave_ops/commands/demo.py`).
The flow first finds the unit by discovery on UDP port 6445. It shows up as the device **Air
Conditioner** with `climate.air_conditioner` and its sensors and switches (`sim/README.md` lists
them). Set it to cool at 16 °C and the bedroom cools by about a degree an hour against its one
radiator; the power sensor shows the compressor's 930 W within 30 s. Nothing of the system uses
it yet: the cooling logic comes with work package 25. The control API acts like the unit's remote
and its faults:

```sh
# the remote: the unit changes, and pushes its new state to Home Assistant at once
curl -X POST localhost:8481/api/portasplit/remote -d '{"mode": "cool", "target": 20}'
# its water tank fills: it stops, and reports itself off
curl -X POST localhost:8481/api/portasplit/tank -d '{"full": true}'
# it drops off the Wi-Fi without a word: Home Assistant notices after about two minutes
curl -X POST localhost:8481/api/portasplit/network -d '{"network": "silent"}'
curl -X POST localhost:8481/api/portasplit/network -d '{"network": "online"}'
# the unit, its settings and every command it received
curl localhost:8481/api/portasplit
```

**The lamps.** The demo home has two lamps, each on a simulated Shelly Plug M Gen3 set to "restore
last" (concept section 18): **Wohnzimmer Lampe** (`switch.wohnzimmer_lampe`, a lamp of 7.5 W) and
**Wintergarten Lampe** (`switch.wintergarten_lampe`, 9 W), both off at the start. The first run
sets up Home Assistant's Shelly integration for each plug, at `127.0.0.1:8483` and
`127.0.0.1:8484`, as you would add a real plug ([lamps.md](lamps.md)). The demo's
`sim/demo/lamps.yaml` names both: the living room's lamp has its tile on the start view, under
"Lamps", and on the room's page, the other on the start view only, because the demo home has no
winter garden among its heated rooms. A tap on a tile switches the lamp, and its power sensor
(`sensor.wohnzimmer_lampe_power`) shows its watts. Rule B3 runs as at home, with the demo's
timings: switch both lamps on and press **Leaving now**, or turn the presence switch
`input_boolean.demo_someone_home` off and wait the demo's away delay of five seconds, and both
lamps go off; **Back home** switches neither on again. The two automations are under Settings,
Automations & scenes, with their traces
([lamps.md](lamps.md#9-when-a-lamp-did-something-unexpected)). The control API acts like a person
at the plug and like the plug's faults (every endpoint is in
[sim/README.md](../sim/README.md#control-api-port-8481)):

```sh
# a person presses the plug's own button: the lamp toggles at the plug, Home Assistant follows
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/button -d '{}'
# the plug loses its Wi-Fi, and comes back (Home Assistant tries every 60 s)
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/wifi -d '{"connected": false}'
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/wifi -d '{"connected": true}'
# a power cut, and the power back: "restore last" puts the lamp as it was
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/power -d '{"on": false}'
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/power -d '{"on": true}'
# the plug's action on power-on, as on its web page: off, on or restore_last
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/settings -d '{"initial_state": "off"}'
curl -X POST localhost:8481/api/plugs/wohnzimmer_lampe/settings -d '{"initial_state": "restore_last"}'
# both plugs: relay, power, energy and every command they received
curl localhost:8481/api/plugs
```

With the home away, switch a lamp on at its button: it stays on. Then cut its Wi-Fi and bring it
back: at Home Assistant's next try the lamp is back, on, while nobody is home, and rule B3
switches it off, as it would a lamp that a power cut and "restore last" turned on again
([lamps.md](lamps.md#5-what-rule-b3-does-and-what-it-does-not)).

**The bin days.** The demo home has four invented bins (`sim/demo/bins.yaml`), and `./cave demo`
writes their calendar with dates counted from today, so that there is always a collection tomorrow
([bins.md](bins.md)).

**The laundry.** The demo home has a washing machine and a dryer, each on a simulated FRITZ! plug
of the fake FRITZ!Box (concept section 17): **Waschmaschine** (a FRITZ!Smart Energy 200,
`sensor.waschmaschine_power`, `switch.waschmaschine`) and **Trockner** (a 201). The demo's box
reads their power every 10 seconds instead of a real box's two minutes, and `sim/demo/laundry.yaml`
has timings in seconds to match, so that its short cycles take a few minutes; Home Assistant still
asks the box every 30 seconds. "More" has the card "Laundry", and the start view a line per
machine while it runs or is done. Start a cycle with the control
API, and a few minutes after its end the notification "Waschmaschine is done: …" comes with its
button "Emptied"; press "Emptied" on the card ([laundry.md](laundry.md)):

```sh
# the demo's short cycles; washing_machine, washing_machine_delayed and dryer are the real lengths
curl -X POST localhost:8481/api/fritz-plugs/waschmaschine/cycle -d '{"cycle": "washing_machine_demo"}'
curl -X POST localhost:8481/api/fritz-plugs/trockner/cycle -d '{"cycle": "dryer_demo"}'
# switched off at the plug's button during a run: it ends as stopped
curl -X POST localhost:8481/api/fritz-plugs/waschmaschine/switch -d '{"on": false}'
# out of DECT range, and back
curl -X POST localhost:8481/api/fritz-plugs/trockner/availability -d '{"available": false}'
# both plugs, their cycles and every switching command they received (the system sends none)
curl localhost:8481/api/fritz-plugs
```

**Things to try.** The simulators' control API on `http://127.0.0.1:8481` acts like the devices and
the rooms (every endpoint is in [sim/README.md](../sim/README.md#control-api-port-8481)):

```sh
# open the living room's window: after 3 s the room pauses, its thermostats go off
curl -X POST localhost:8481/api/devices/wohnzimmer_fenster/window -d '{"open": true}'
# turn the dial of a thermostat: after 5 s it is the room's override, the other one follows
curl -X POST localhost:8481/api/devices/wohnzimmer_heizung_fenster/dial -d '{"target": 23.5}'
# make the FRITZ!Box report a new setpoint only after 40 s, like a slow thermostat
curl -X POST localhost:8481/api/fritzbox -d '{"report_delay": 40}'
# take a thermostat offline, and back
curl -X POST localhost:8481/api/devices/wohnzimmer_heizung_tuer/availability -d '{"online": false}'
# see what every device has, including how many set commands the FRITZ! thermostat received
curl localhost:8481/api/state
```

Within `confirm_timeout` (20 s in the demo) after a start, a dial turn is put back rather than
taken over, as at home within five minutes (custom_components/cave_heating/README.md).

### The outdoor temperature and the summer mode

At home the outdoor temperature comes from Met.no, which `./cave bootstrap` sets up from
`CAVE_WEATHER_LOCATION` ([install.md](install.md#the-weather-location)). The demo leaves that
variable empty, so nothing is sent to Met.no, and its `heating.yaml` names a simulated outdoor
sensor instead: **Balkon**, `sensor.balkon_temperature`, published by the simulator through MQTT
discovery at the home's outdoor temperature of 5 °C (sim/README.md). The heating shows it as
`sensor.cave_outdoor_temperature`, and the automatic summer mode of concept section 5.7 runs on it
with days of 90 seconds: `sensor.cave_season` becomes `heating` after one cold day, the header of
the dashboard shows the outdoor temperature and the season, and the demo's costs take their
outdoor temperature from the same sensor.

```sh
# a warm spell: after two warm days of 90 s the home mode is off, every room's reason summer
curl -X POST localhost:8481/api/outdoor -d '{"temperature": 25}'
# a cold day switches the summer mode's own off back to auto
curl -X POST localhost:8481/api/outdoor -d '{"temperature": 5}'
# the sensor offline: nothing is switched off, and after two missing days the season is unknown
curl -X POST localhost:8481/api/outdoor/availability -d '{"online": false}'
curl -X POST localhost:8481/api/outdoor/availability -d '{"online": true}'
```

Set the home mode by hand in between, and the summer mode leaves it until the season changes.

### The costs

The demo applies a cost configuration of its own, `sim/demo/costs.yaml`: three allocators, one
for each of the living room, the bedroom and the bathroom, and a bill for 2025, every figure
invented. The heating dashboard has its **Costs** view ([costs.md](costs.md)). There are no
readings until you enter some: choose a radiator in the view's form, type a value and record it;
a second, higher reading of each radiator gives units and euros for this period, priced
provisionally at the 2025 bill's price. The phone notification's answer cannot be tried without
a phone: it counts only for a request that was sent to one.

### The heating insights

The demo's `heating.yaml` has `insights:` (concept section 5.8) with days of an hour
(`insights_day`), so the dashboard's last view, **Insights**, fills while you watch: per room the
hours it called for heat, and, for the living room and bedroom with their window contacts and the
bathroom and hall with their FRITZ! thermostat's window detection under `window_detection`, the
hours with a window open. A figure is shown to a tenth of an hour, so a window has to be open
about three minutes before it shows. The weekly summary comes every seven of these days, on the
demo's Mondays, 20 minutes into the hour (08:00 of a 24-hour day).

```sh
# open the living room's window for a few minutes: sensor.cave_living_room_window_open_time grows
curl -X POST localhost:8481/api/devices/wohnzimmer_fenster/window -d '{"open": true}'
# the bathroom's FRITZ! thermostat detects an open window for 10 minutes: counted, nothing pauses
curl -X POST localhost:8481/api/devices/bad_heizung/window-detection -d '{"minutes": 10}'
```

### The learning pre-heat

The demo's `heating.yaml` has `preheat: {}` (concept section 5.9), with every default. Each room
whose schedule is a `schedule` entity (the living room, the bedroom and the bathroom; the hall has
none) has the line **Pre-heat** on its card, and the home's section the switch **Pre-heat**, off
when it first appears. A room needs 8 usable warm-ups, each a change from eco to comfort with the
room at least a kelvin below its comfort temperature, before it is warmed early; the demo's rooms
do not get there while you watch, so the lines show `Learning`, and switching the pre-heat on
changes no target. The attribute `warmups` of `sensor.cave_<room>_preheat` (Developer tools,
States) shows each warm-up the room has recorded and whether it was learnt from or why not.

### The cooling

The demo applies a cooling configuration of its own, `sim/demo/cooling.yaml`: the bedroom (**Schlafzimmer**) is cooled by the simulated PortaSplit, `climate.air_conditioner`, with the room's sensor deciding and timings in seconds. The heating dashboard has the card **Cooling: Schlafzimmer** ([dashboard-and-notifications.md](dashboard-and-notifications.md)). The room cools only while the heating has its radiator confirmed off (concept section 14.3, rule C1), so switch the home mode to `off` first; until then the card's reason says that the heating is on. Two switches stand in for the schedules a real home would name: `input_boolean.demo_cooling_schedule` ("Demo: cooling schedule") and `input_boolean.demo_quiet_hours` ("Demo: quiet hours"). The first run creates both switched on, so the demo starts in quiet hours; switch the second off for the fan as the air conditioner has it, and the first off to keep the room from cooling.

## The optional parts

The demo has every optional block of `heating.yaml` (concept section 5.1) switched on: the window
reminder, the airing reminder, the dry-air hint, the radiator check, holiday mode, the mould guard,
the note on leaving, guest mode, days off, the summer hints, the outdoor humidity and the watched
room. None of them changes what a room heats to until you use it. The holiday, mould protection,
"Day off today" and "Day off tomorrow" switches start off, and so does guest mode's switch
`input_boolean.demo_guest_mode` ("Demo: guest mode"); switched on, it counts as somebody home. The
others only tell, most of them after hours or days.

It has the optional files too, as far as they need nothing outside the demo:

- **Batteries** (`sim/demo/batteries.yaml`, [concept section 6](concept.md)): the cells of two
  simulated sensors. They are full, so nothing is due.
- **Shopping list and appointments** (`sim/demo/household.yaml`): Home Assistant's local to-do list
  `todo.demo_shopping` and local calendar `calendar.demo_home`, which the first run creates empty.
- **A camera** (`sim/demo/cameras.yaml`) and **a TV** (`sim/demo/tv.yaml`): no simulator has
  either, so the first run creates Home Assistant's template helpers for them,
  `event.demo_camera_motion`, `switch.demo_camera_motion_detection` and `media_player.demo_tv`.
  The camera sees no movement while nobody is home and has no live picture; switching the TV does
  nothing. They show the tiles and run the automations, not a real device's behaviour.

Two files are left out. **Parcels** reads a mailbox through Home Assistant's IMAP integration,
which needs a mail server outside; **weather warnings and pollen** (`dwd.yaml`) come from the
Deutscher Wetterdienst, which the demo would have to ask. `tests/docs/contracts.py` (`LEFT_OUT`)
is the list of what is left out, and a new block or file that is in neither the demo nor that list
fails `tests/demo/test_demo_optional.py`.

## The demo's timings

`sim/demo/heating.yaml` sets the timings of concept section 5 to seconds: window delays 3 s, away
delay 5 s, boost 30 s, `confirm_timeout` 20 s, `confirm_timeout_slow` 90 s (longer than one FRITZ!Box
poll of 30 s plus a slow box's delay), `manual_settle` 5 s, the temperature feed every 10 to 60 s,
and for the summer mode a day of 90 s (`summer_day`), the outdoor sensor stale after 150 s, two warm
days to stop the heating, one cold day to start it, two missing days to make the season unknown,
and half a day with values for a day's mean, so that a restart of Home Assistant keeps the day,
and for the heating insights a day of an hour (`insights_day`).
The defaults, in hours and minutes, suit real devices; never copy the demo's timings home.

## The end-to-end tests

The pipeline's `e2e` job starts the demo the same way and runs `tests/e2e/test_scenarios.py`
against it: schedule, window pause, away, boost, the room-sensor feed, a slow FRITZ! thermostat, a
dial, a thermostat of each family going offline, the pre-heat's switch turned on and off by a
service call while every room is still learning, the garage door: the first run has set up the
Shelly, and an impulse sent through Home Assistant moves the simulated door while the contact
follows, and the lamps: with both on, "Leaving now" switches both off at the plugs, and "Back
home" switches neither on. One scenario reads the entities of the optional parts above
(`tests/e2e/demo_optional.py` lists them), finds the automations of the camera, the TV and the household on and no
repair notice from the heating, the batteries or the bins, and another turns guest mode on: the home then stays
occupied after everybody has left. Each scenario acts through Home Assistant's
API or the control API, waits for the outcome with a time limit, never for a fixed time, and checks
what the simulated device received. To run them yourself against a running demo:

```sh
CAVE_E2E=demo uv run pytest tests/e2e/test_scenarios.py -v
# for a demo started with --data DIR:
CAVE_E2E=demo CAVE_E2E_DEMO_DATA=DIR uv run pytest tests/e2e/test_scenarios.py -v
```

They change the demo as they go: the rooms' schedules are left switched on all week, and the
FRITZ!Box's reporting delay is set back to none.

The pipeline runs them in three parts side by side, each on a demo of its own:
`CAVE_E2E_SHARD=K/N` keeps the K-th of N parts, which `tests/e2e/shard.py` balances by each
scenario's measured time (its `SECONDS`, taken from the `--durations` list at the end of each
part's job log). Every wait is printed with how long it took (`pytest -s`).

**The plan and the wall.** The demo has the dashboard's Plan tab (work package 70):
`sim/demo/plan.yaml` draws an invented floor with its rooms, a lamp and the washing machine, which
`./cave demo` validates and applies with the other files
([the plan view](dashboard-and-notifications.md#the-plan-view)). The wall dashboard is at
`/cave-wall`, its neon look at `/cave-neon`, the floor plan alone at `/cave-plan` (**Plan** in the
sidebar) and the month in numbers at `/cave-month` (**Trends**,
[what it shows](dashboard-and-notifications.md#the-month-in-numbers)). So that the month has
something to show, `./cave demo` writes an invented past of three months (the book of days and the
laundry's list of runs) into the demo's state, once; where it cannot write there, it says so and goes
on without it. The page **Extras** (`/cave-extras`,
[what it shows](dashboard-and-notifications.md#the-page-extras)) lists what the demo's files set up.

## The browser check

Before the scenarios, the `e2e` job opens the demo's heating dashboard in a real browser
(`tests/e2e/test_dashboard_browser.py`, with the code in `tests/e2e/dashboard_browser.py`): it logs
in through the login form as the demo's owner, opens the start view `/cave-heating/rooms`,
`/cave-heating/costs`, `/cave-heating/plan`, `/cave-heating/more`, `/cave-heating/maintenance`,
`/cave-heating/insights`, `/cave-heating/shopping`, `/cave-heating/appointments` and each room's page,
at a desktop width (1280 pixels) and at a phone
width (390 × 844), and fails if any card shows an error. At the phone width it also measures the
start view: nothing wider than the screen, the banner (while shown) and the first room's line on
the first screen, no costs, no higher than three screens, and every card at least 44 pixels high.
With the living room's simulated window open, the room's line on the start view shows the open
window's icon, and after the window is closed its own again. It first waits until the page has rendered: every card of the
dashboard configuration is on the page, each room's thermostat card shows the live state of its
room thermostat with a temperature, and the maintenance cards show their results. Then it looks
for what the frontend (version 20261125.7, the one Home Assistant 2026.12.3 requires, with the same elements as 20261028.8 of 2026.11.3) shows for a
failed card: `hui-error-card` (an unknown card type or a rejected configuration), `hui-warning` (an
entity that does not exist), the error badges and sections, and an error alert of the markdown
card (a template that failed).

The same test then opens `/cave-wall`, `/cave-neon` (both its views) and the Plan tab at a phone's (390 × 844), a tablet's (820 ×
1180) and a desktop's size, with every request to another host refused, and uses both cards: a
lamp, the dial and the way back to the schedule, a tap on a room, an open window. It then makes
the Home Assistant container anew and opens all three again. `tests/e2e/test_cards_browser.py` and
`tests/e2e/test_month_card_browser.py` try the cards alone, against a stand-in for Home Assistant and
so without a demo, in the job with the stack check, as does `test_parcels_card_browser.py`, the card of
what is in the parcels (the demo has no parcels). The screenshots are `<size>-wall.png`,
`<size>-neon.png`, `<size>-neonplan.png`, `<size>-plan.png` and the same with `-recreated`. It visits `/cave-month` the same
way, which shows the three actions' answers in the real frontend (`<size>-month.png`).

To run it yourself against a running demo, after `uv run playwright install chromium` once:

```sh
uv run python tests/e2e/dashboard_browser.py --user owner --password "<CAVE_HA_OWNER_PASSWORD from demo.env>" \
  --thermostat climate.cave_living_room --thermostat climate.cave_bedroom --thermostat climate.cave_bathroom \
  --out screenshots
```

It prints each screenshot it took and every problem it found, and exits non-zero if there was one.

**The screenshots** are the artifact `dashboard-screenshots` of the run (kept for three days; on
ARM64 `dashboard-screenshots-arm64`): `desktop-` and `phone-` each with `start` (the start
view), `costs`, `plan`, `more`, `maintenance`, `insights`, `shopping`, `appointments` and
`room-<id>` for each room's page,
and `desktop-start-problem.png` and `phone-start-problem.png` with the banner. `phone-start.png`,
`phone-more.png` and `phone-plan.png` show the dashboard as a phone does. The
artifact storage of the account may be full; then the upload step fails without failing the job,
and the next step prints a smaller copy of each screenshot into the job log between
`-----BEGIN SCREENSHOT name-----` and `-----END SCREENSHOT name-----` lines. Get them back with the
job's id from the run's page:

```sh
gh run view <run id> --job <job id> --log | python3 tests/e2e/extract_screenshots.py out
```

## Removing the demo

`./cave demo down`, then remove the state directory. Home Assistant and the broker write files
there as root, so: `sudo rm -rf ~/.local/state/cave/demo` (or the directory given with `--data`).
