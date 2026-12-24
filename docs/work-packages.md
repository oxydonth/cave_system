# cave_system — work packages

This splits the [concept](concept.md) into work packages. Each is implemented by a coding agent on its own branch, reviewed by a second agent, and merged only after that review.

Work packages 1 to 9 build the system. Work packages 10 to 12 close what their reviews left open. Work package 16 made the pipeline cheaper to run, and 17 rehearses the operations commands on a real Linux machine. Work package 18 proved and documented a home that has FRITZ! thermostats and nothing else, which is what the owner bought, and 20 proved the system on ARM64, which is what a Raspberry Pi is. Work packages 21 to 23 add the garage door (concept section 13), and 24 to 26 add cooling with the owner's Midea PortaSplit (concept section 14), and 27 to 29 show what heating and cooling cost (concept section 15), with 30 as an option that receives the allocators by radio, and 32 takes the outdoor temperature from Met.no and switches the heating to summer and back by itself (concept section 5.7), and 34 puts the system's own update into Home Assistant's Settings › Updates, with an Install button for administrators that starts the same update as `cave update` (concept section 4.6); all are planned and start when the owner says so. Work package 35 makes provisioning prepare the machine itself for what the owner's laptop server met on 5 December 2026: Docker waits for a nameserver at boot, and a machine on its battery shuts down cleanly before the battery is empty. Work package 36 adds Bluetooth room sensors as an option: Bluetooth on the server only when the owner asks for it, Home Assistant's container given it through an overlay, and a guide from the purchase to the FRITZ! thermostat's offset. Work package 37, asked for by the owner on 6 December 2026, lets Met.no's forecast end the summer mode's `off` early when today and tomorrow are forecast cold, and do nothing else (concept section 5.7, S10). Work package 38, approved as a plan on 6 December 2026, lets each room learn how long it takes to warm up and start heating that much before its comfort period begins (concept section 5.9); the owner decided its points on the same day, and it is built in December, switched off at first, so that each room starts learning at once. Work package 39, approved as a plan on 6 December 2026 and built in December 2026, reminds when a window stays open too long while it is cold (concept section 5.10), from a Bluetooth window contact on each bathroom window, also in a room without a thermostat; the owner decided its points on the same day. Work package 40, asked for by the owner in December 2026, makes the heating dashboard read well on a phone: a banner while something needs attention, every room on one line with a page of its own, quick actions and the week of each room's schedule helper (concept section 6). Work package 41, asked for by the owner in December 2026, puts buttons on the phone's notifications: "Remind me in 15 min" and "Stop reminding" on the window-open reminder, and "Open dashboard" on what asks someone to look at a device or a room (concept sections 5.10, W12, and 6). Work package 42, asked for by the owner in December 2026, adds holiday mode: a holiday set on the dashboard or in a calendar holds every room low, and warms every room high before its end until someone is home (concept section 5.11). Work package 45, asked for by the owner in December 2026, reports only the devices that matter as unavailable: a guest's phone or a PC that the FRITZ!Box tracks raises nothing, the phones the heating and the garage door rely on still do, and two labels let the owner decide otherwise in Home Assistant's UI (concept section 6). Work package 48, asked for by the owner in December 2026, offers only settings the devices accept: every temperature set in the heating and the cooling is kept to the range and step the room's thermostats, or the air conditioner, report (concept sections 5.2 and 14.5). Work package 49, asked for by the owner in December 2026, counts each thermostat's link losses, so that a thermostat that keeps dropping its radio link shows in the maintenance view and the owner can decide on a repeater (concept section 5.2). Work package 50, asked for by the owner in December 2026, shows the flat's temperatures at a glance at the top of the heating dashboard: every room's temperature and the outdoor temperature, now and over the last 24 hours, one line each, from a temperature sensor per room (concept sections 5.2 and 6). Work package 51, asked for by the owner in December 2026, watches rooms without a thermostat: a bathroom or a hallway with only a temperature and humidity sensor is shown and warned about, and never heated (concept section 5.1). Work package 15 moved the system to Home Assistant 2026.11.3 and its tests to Home Assistant's own test library. Work package 19 gives a home with FRITZ! devices only a room sensor and window contacts of its own family, the FRITZ!Smart Control 440 and 350, which the owner decided on 5 December 2026. Work package 14, defined at first as a later package that waited for real thermostats, shows per room and day how long the room called for heat and how long its windows were open (concept section 5.8), now that the owner's thermostats have run since late November 2026. Work package 13, defined at first as a later package that waited for a room sensor the FRITZ!Box cannot use, corrects the target sent to a thermostat without an input for the room's temperature from the room sensor, so that such a room reaches its target where it is measured (concept section 5.13); the owner decided on 11 December 2026 to have it built, for Bluetooth room sensors (work package 36), and it is off unless a room asks for it. Work packages 52 to 54 add no function to the home: the owner asked on 11 December 2026 for a review of the architecture as it is built (52), for a scan for known vulnerabilities that runs every week from then on (53), and for a penetration test against a copy of the system, whose findings are fixed (54); they are planned, and none is started before the owner says so. Work package 55, asked for by the owner on 12 December 2026, tells when the washing machine or the dryer is done, from FRITZ! plugs that measure their power (concept section 17); it is planned and starts when the owner says so. Work packages 62 and 63, asked for by the owner on 14 December 2026, give every client of the MQTT broker a login of its own that may use only its own topics (62), and show where a reading by radio came from (63); they are planned and start when the owner says so. Work packages 64 and 65, asked for by the owner on 15 December 2026, switch two lamps through Shelly plugs from the dashboard and the phone, off when nobody is home (64), and from an encrypted four-button Bluetooth remote (65) (concept section 18); they are planned and start when the owner says so. Work package 66, decided by the owner on 20 December 2026, lets a lamp be switched on at dusk while someone is home, and off at a set time (concept section 18.3, B9). Work package 67, approved by the owner in December 2026, lets the window guess tell a door from a window, so that a shower's moisture leaving through an opened door is no longer reported as an open window (concept section 5.10, W14b). Work package 31 is defined so that it can be picked up, but waits for something outside this repository; see [Later work packages](#later-work-packages).

## How a work package is delivered

1. **Implement.** The implementer works on branch `wp/<number>-<slug>` created from the current `main`, reads the concept and its work package, and builds exactly the deliverables listed.
2. **Verify.** `make check` passes locally. It covers everything that can run on the development machine: linting, type checking and the tests. Docker is not available there, so hassfest and anything that needs containers are verified by the pipeline on the pull request.
3. **Pull request.** One pull request per work package, with a description that states what was built, how it was verified, and every deviation from the concept. A deviation that changes a contract (concept sections 4.1, 4.2, 4.4, 4.5, 5.1, 5.2, 13.5, 14.5, 15.9, 17.4 and 18.4) updates the concept in the same pull request.
4. **Review.** A reviewer running on an Opus-class model or better reviews the pull request against the concept and the acceptance criteria, runs the checks itself, and posts a review comment that starts with `VERDICT: APPROVE` or `VERDICT: REQUEST CHANGES`. GitHub does not allow approving one's own pull request, so the verdict comment is the approval record.
5. **Fix and re-review** until the verdict is APPROVE and the pipeline is green on the latest commit, rebased on the current `main`.
6. **Merge.** Squash merge. Nobody merges their own work package.

The repository is public since 23 November 2026. Since 7 December 2026 the rulesets `main` and `release tags` enforce the pull request, the squash merge, `ci-ok` green on a branch up to date with `main`, and that neither `main` nor a release tag can be deleted or moved; the review stays a convention that everyone working on the repository follows, since one account cannot approve its own pull request. (While the repository was private, the free plan offered no rulesets or branch protection.)

### Definition of done, for every work package

- All acceptance criteria are met and demonstrated in the pull request.
- The pipeline is green and the review verdict is APPROVE.
- Tests assert behaviour, not just that code runs. A test that cannot fail does not count.
- No secrets, no commented-out code, no `TODO` without an explanation of what is missing and why.
- Every new command, variable or configuration key is documented where a user would look for it.
- Nothing outside the work package's own paths is changed, except the shared files named in its section.

## Overview

```mermaid
flowchart LR
  wp1["WP1 Scaffold and pipeline"] --> wp2["WP2 Runtime stack"]
  wp1 --> wp3["WP3 Simulators"]
  wp1 --> wp4["WP4 cave_heating"]
  wp2 --> wp5["WP5 Dashboard and notifications"]
  wp4 --> wp5
  wp2 --> wp6["WP6 First-run setup, demo, end-to-end"]
  wp3 --> wp6
  wp4 --> wp6
  wp2 --> wp7["WP7 Device integration tests"]
  wp3 --> wp7
  wp4 --> wp7
  wp2 --> wp8["WP8 Release, self-update, backup"]
  wp5 --> wp9["WP9 Integration polish and documentation"]
  wp6 --> wp9
  wp7 --> wp9
  wp8 --> wp9
  wp14["WP14 Heating insights"] --> wp38["WP38 Learning pre-heat"]
  wp32["WP32 Outdoor temperature and summer mode"] -.-> wp38
  wp14 --> wp39["WP39 Window-open reminder"]
  wp36["WP36 Bluetooth room sensors"] --> wp39
  wp19["WP19 FRITZ! room sensor and window contact"] -.-> wp39
  wp32 -.-> wp39
  wp39 --> wp41["WP41 Notification buttons"]
  wp39 --> wp43["WP43 Mould guard"]
  wp41 --> wp43
  wp42["WP42 Holiday mode"] --> wp43
  wp32 -.-> wp43
  wp19 -.-> wp43
  wp36 --> wp13["WP13 Room-sensor regulation for FRITZ! thermostats"]
  wp52["WP52 Architecture review"] --> wp54["WP54 Penetration test"]
  wp53["WP53 Vulnerability scan"] --> wp54
  wp19 --> wp55["WP55 Laundry done"]
  wp41 --> wp55
  wp45["WP45 Only devices that matter are reported"] --> wp55
  wp46["WP46 Each thermostat shows once"] --> wp55
  wp39 --> wp56["WP56 Open window guessed from the room sensor"]
  wp36 --> wp56
  wp51["WP51 Rooms without a thermostat"] --> wp56
  wp2 --> wp62["WP62 One broker login per client"]
  wp30["WP30 Allocators by radio"] --> wp63["WP63 Where a reading by radio came from"]
  wp21["WP21 Simulated Shelly and garage door"] --> wp64["WP64 The lamps"]
  wp40["WP40 Dashboard rework"] --> wp64
  wp42 --> wp64
  wp45 --> wp64
  wp64 --> wp65["WP65 The remote"]
  wp36 --> wp65
  wp64 --> wp66["WP66 The lamps at dusk"]
  wp56["WP56 Open window guessed from the room sensor"] --> wp67["WP67 The guess tells a door from a window"]
  wp67 --> wp69["WP69 Rooms that share their air"]
  wp68 --> wp70["WP70 The wall dashboard and the floor plan in the repository"]
  wp70 --> wp72["WP72 Expected parcels"]
  wp58["WP58 One table of the optional integrations"] --> wp72
  wp71["WP71 Airing reminder"] --> wp73["WP73 Messages in the household's language"]
  wp55 --> wp73
  wp70 --> wp74["WP74 The indoor camera"]
  wp73 --> wp74
  wp64 --> wp74
  wp11["WP11 Operations follow-ups and alerts without Home Assistant"] --> wp75["WP75 A backup outside the home"]
  wp64 --> wp76["WP76 Good night and everything off"]
  wp70 --> wp76
  wp73 --> wp76
  wp29["WP29 Cooling costs"] --> wp77["WP77 What the machines cost"]
  wp55 --> wp77
  wp73 --> wp77
  wp76 --> wp82["WP82 The TV"]
  wp79["WP79 The dashboard in the household's language"] --> wp82
  wp81["WP81 A reminder of the bin day"] --> wp82
  wp72 --> wp82
  wp72 --> wp83["WP83 Official weather warnings"]
  wp73 --> wp83
  wp76 --> wp83
  wp76 --> wp84["WP84 The month in numbers"]
  wp77 --> wp84
  wp79 --> wp84
  wp70 --> wp85["WP85 The neon look of the wall dashboard"]
  wp72 --> wp85
  wp74 --> wp85
  wp76 --> wp85
  wp85 --> wp86["WP86 The floor plan in the neon look"]
  wp71 --> wp87["WP87 Summer heat"]
  wp73 --> wp87
  wp76 --> wp87
  wp25["WP25 cave_cooling"] -.-> wp87
  wp83 -.-> wp87
  wp38 --> wp88["WP88 Weak radiator check"]
  wp73 --> wp88
  wp76 --> wp88
  wp84 --> wp88
  wp28["WP28 The heating estimate and the calculator"] --> wp89["WP89 What did it bring?"]
  wp32 --> wp89
  wp79 --> wp89
  wp30 -.-> wp89
  wp71 --> wp90["WP90 A note when everybody has left"]
  wp73 --> wp90
  wp76 --> wp90
  wp55 -.-> wp90
  wp58 --> wp91["WP91 A shared shopping list and the day's appointments"]
  wp70 --> wp91
  wp79 --> wp91
  wp72 --> wp92["WP92 What is in the parcel"]
  wp84 --> wp92
  wp25 --> wp93["WP93 Care by use"]
  wp55 --> wp93
  wp73 --> wp93
  wp79 --> wp93
  wp84 --> wp93
  wp43 --> wp94["WP94 Air too dry"]
  wp71 --> wp94
  wp73 --> wp94
  wp87 --> wp94
  wp83 --> wp95["WP95 Pollen"]
  wp71 --> wp95
  wp79 --> wp95
  wp87 --> wp95
  wp87 --> wp98["WP98 Night air instead of cooling"]
  wp25 --> wp98
  wp55 --> wp96["WP96 A dryer's short run"]
  wp58 --> wp97["WP97 Batteries that run low soon"]
  wp73 --> wp97
  wp79 --> wp97
  wp64 --> wp99["WP99 The server is silent"]
  wp11 --> wp101["WP101 The home is silent"]
  wp73 --> wp96
  wp84 --> wp96
  wp73 --> wp100["WP100 One daily summary"]
  wp79 --> wp102["WP102 Extras: what is on and where it is set"]
```

| # | Work package | Depends on | Implementer | Reviewer | Why this level |
|---|---|---|---|---|---|
| 1 | Scaffold and pipeline foundation | — | Sonnet 5.5, high effort | Opus 5.5, high | Conventional tooling, but everything else builds on it |
| 2 | Runtime stack and host provisioning | 1 | Sonnet 5.5, high | Opus 5.5, high | Compose, configuration and a small command-line tool; careful rather than hard |
| 3 | Device simulators | 1 | Opus 5.5, high | Opus 5.5, high | Protocol fidelity decides what the tests are worth |
| 4 | `cave_heating` integration | 1 | Opus 5.5, extra-high | Fable 5.2, high | The control logic; timing, state and Home Assistant internals |
| 5 | Dashboard and notifications | 2, 4 | Sonnet 5.5, high | Opus 5.5, high | Generator plus configuration |
| 6 | First-run setup, demo mode, end-to-end tests | 2, 3, 4 | Opus 5.5, high | Opus 5.5, high | Crosses every component and uses Home Assistant internals |
| 7 | Device integration tests | 2, 3, 4 | Opus 5.5, high | Opus 5.5, high | The evidence for requirement R3; needs each device's behaviour understood |
| 8 | Release, self-update and backup | 2 | Opus 5.5, high | Opus 5.5, high | Rollback must be right the first time |
| 9 | Integration polish and documentation | 5, 6, 7, 8 | Sonnet 5.5, high | Opus 5.5, high | Wiring and prose, checked against the real commands |
| 10 | Sensor freshness and controller follow-ups | 4, 7, 9 | Opus 5.5, high | Opus 5.5, high | The control logic and the simulators' fidelity again, in a small area |
| 11 | Operations follow-ups and alerts without Home Assistant | 8, 9 | Opus 5.5, extra-high | Opus 5.5, high | Update and restore code: work package 8 needed eight review rounds, each for another interruption that was not handled |
| 12 | Notification and dashboard follow-ups | 5, 9 | Sonnet 5.5, high | Opus 5.5, high | Templates, the generator and their tests |
| 13 | Room-sensor regulation for FRITZ! thermostats | 10, 36, 48 | Opus 5.5, extra-high | Fable 5.2, high | Touches the most delicate rule of the controller: a corrected target must never be taken for a turned dial, and a turned dial must win; and a contract change of `cave_heating`. Built in December 2026, off unless a room asks for it |
| 14 | Heating insights | 10, 12, 18, 32 | Sonnet 5.5, high | Opus 5.5, high | New entities, statistics and a dashboard view, and a contract change of `cave_heating`; built on 5 December 2026, planned in the same pull request |
| 15 | Home Assistant upgrade | all others | Sonnet 5.5, high | Opus 5.5, high | Mechanical, proven by the whole pipeline. Done in December 2026 |
| 16 | Pipeline diet | 9 | Opus 5.5, high | Opus 5.5, high | Pipeline structure, where a mistake lets a broken change through |
| 17 | Server rehearsal | 8, 11, 16 | Opus 5.5, high | Opus 5.5, high | Runs the operations commands for real, as root, on a throw-away machine |
| 18 | A home with FRITZ! thermostats only | 10, 11, 12, 17 | Opus 5.5, high | Opus 5.5, high | Tests across the simulator, the controller, first-run setup and the dashboard, and the owner's first day with real devices depends on the guides being right |
| 19 | FRITZ! room sensor and window contact | 18 | Opus 5.5, high | Opus 5.5, high | The fake FRITZ!Box has to show what a real one shows for two more devices |
| 20 | The system on ARM64 | 16, 17 | Opus 5.5, high | Opus 5.5, high | Pipeline structure again, on a second kind of runner whose limits have to be found out first |
| 21 | A simulated Shelly and garage door | 3, 6, 18, 20 | Opus 5.5, high | Opus 5.5, high | Protocol fidelity decides what the tests are worth, as for work package 3. Built in December 2026 |
| 22 | The garage door | 21 | Opus 5.5, extra-high | Fable 5.2, high | It moves a door: every rule is a safety rule. Built in December 2026 |
| 23 | The garage door's guide and checklist | 22 | Opus 5.5, high | Opus 5.5, high | The reader has the opener open and a wire in the hand: every statement needs its source. Built in December 2026 |
| 24 | A simulated PortaSplit | 3, 6, 18, 20 | Opus 5.5, high | Opus 5.5, high | An encrypted protocol transcribed from the client library: fidelity decides what the tests are worth, as for work packages 3 and 21. Built in December 2026 |
| 25 | Cooling | 24 | Opus 5.5, extra-high | Fable 5.2, high | Control logic with hand changes, timing and an interlock with the heating, as delicate as section 5.5; a compressor and a night's sleep depend on it. Built in December 2026 |
| 26 | The cooling guide and checklist | 25 | Opus 5.5, high | Opus 5.5, high | Every statement needs its source, as for work package 23, and the one cloud login has fallbacks that are easy to get wrong. Built in December 2026 |
| 27 | Heating costs from the allocators and the bill | 18 | Opus 5.5, high | Opus 5.5, high | A new integration with its own file, contract changes and money: a reading, an exchange or a period cut on the wrong day changes what the owner believes he pays. Built in December 2026 |
| 28 | The heating estimate and the calculator | 27 | Opus 5.5, high | Opus 5.5, high | A model that must not claim more than it knows, fitted to sparse readings and tested on recorded seasons. Built in December 2026 |
| 29 | Cooling costs | 15, 26, 28 | Opus 5.5, high | Opus 5.5, high | A counter whose decoding format is not known, with gaps, dips, resets and spikes, through the simulated unit. Built in December 2026 |
| 30 | Allocators by radio | 27 | Opus 5.5, high | Opus 5.5, high | A container of its own with a receiver, a simulator that replays telegrams with and without encryption, and the neighbours' telegrams to discard. Built in December 2026 |
| 31 | The monthly information from the mailbox | 27 | Sonnet 5.5, high | Opus 5.5, high | Home Assistant's own IMAP integration and a pattern, wired to the costs. Later |
| 32 | Outdoor temperature and the automatic summer mode | 18; 28 for the costs' part | Opus 5.5, extra-high | Fable 5.2, high | It switches the whole home's heating off by itself and changes the contract of `cave_heating`: a wrong rule leaves the flat cold or fights the owner. Built in December 2026 |
| 34 | The update in Home Assistant | 11, 17 | Opus 5.5, extra-high | Opus 5.5, high | Update code again, as for work package 11, now started by a file that a less trusted container writes: a request must never install what the nightly run would not, and a press during a broken release must end as cleanly as the nightly run. Built in December 2026 |
| 35 | A server on battery and Wi-Fi | 17, 34 | Opus 5.5, high | Opus 5.5, high | Root scripts at boot and a shutdown: small, but one that shuts down a server on mains, or keeps Docker from starting, takes the whole home down |
| 36 | Bluetooth room sensors | 35 | Opus 5.5, high | Opus 5.5, high | Root's provisioning again, and a grant to Home Assistant's container that counts as root on the server; the guide's hardware statements cannot be tested here |
| 37 | The forecast ends summer early | 32 | Opus 5.5, high | Opus 5.5, high | One rule beside the summer mode's, in `cave_heating`'s pure module and runtime, and a contract key: small, but it switches the whole home's heating, and it must never switch it off |
| 38 | Learning pre-heat | 14; 32 optional | Opus 5.5, extra-high | Fable 5.2, high | A new row of the decision table that changes when every room heats, statistics that must not be fooled by an airing, a hand change or a boiler in its night setback, and a contract change of `cave_heating`. Built in December 2026, switched off at first, and learns from its installation |
| 39 | Window-open reminder | 14, 36; 19 for its tests; 32 optional | Opus 5.5, high | Opus 5.5, high | A small pure module, a notification and a contract key of `cave_heating`, but its times have to hold across restarts and dropouts, and it must never tell a room's window twice. Built in December 2026 |
| 41 | Notification buttons | 39; 40 for the maintenance view's path | Opus 5.5, high | Opus 5.5, high | A field of the one notification script, which every message goes through, and a contract change of `cave_heating`: a press must never act on another opening or another app's notification, must hold across a restart, and no message may change for a phone without the app |
| 40 | Dashboard rework | 14, 38, 39 | Opus 5.5, high | Opus 5.5, high | The generator, its allow-list and the browser check, and a read-only attribute of `cave_heating` that is a contract change; every card must render in the real frontend, which only the end-to-end job shows |
| 42 | Holiday mode | 38, 39, 40 | Opus 5.5, extra-high | Fable 5.2, high | Two rows of the decision table that hold every room for days and heat it high while nobody is home, a calendar as a second source, restarts and clock jumps at any point, and a contract change of `cave_heating`; it must change nothing in a home until a holiday is set |
| 43 | Mould guard | 39, 40, 41, 42; 19 for its tests; 32 optional | Opus 5.5, extra-high | Fable 5.2, high | Building physics with published sources, a notification that must neither flap nor cry wolf at every shower, and a new row of the decision table that changes what rooms heat to: a contract change of `cave_heating` |
| 44 | Home Assistant always offers the newest release | 34 | Opus 5.5, high | Opus 5.5, high | The update code that a less trusted container starts, again: which press counts for the spacing between installs is a rule against a forged request; and a changed timer has to reach a provisioned server through its own update, which no unit did before, while the owner is not asked to run anything |
| 45 | Only devices that matter are reported | 5, 12, 22, 40 | Opus 5.5, high | Opus 5.5, high | A template of the notification package that decides from Home Assistant's registries which devices matter, and a read-only attribute each of `cave_heating` and `cave_garage` that are contract changes; it must remove noise without silencing anything the heating or the garage door relies on |
| 46 | Each thermostat shows once | 4, 22, 25 | Opus 5.5, high | Opus 5.5, high | One small helper in three integrations that writes to Home Assistant's entity registry, which the user and other integrations write too: it must never take over the user's choice, never show what it did not hide, survive restarts and renames, and change nothing a room heats to; and a contract change of `cave_heating`, `cave_cooling` and `cave_garage` |
| 47 | Shorter updates | 34, 44 | Opus 5.5, extra-high | Fable 5.2, high | The update code that installs every release on the owner's server: a partial restart must keep the snapshot consistent, the rollback right and the recovery able to finish from any interruption, and it must fall back to the whole stack whenever it is not sure |
| 48 | Only settings the devices accept | 4, 25, 42, 43 | Opus 5.5, high | Fable 5.2, high | Every temperature of `cave_heating` and `cave_cooling` and a contract change of both: the stored values are corrected in the owner's home, so it must be shown that no room heats to anything else than before; built in December 2026, planned in the same pull request |
| 49 | Thermostat link losses | 4, 18, 40, 45 | Opus 5.5, high | Fable 5.2, high | A counter that must neither count a restart, a reload or a box that restarts against a thermostat nor lose a loss across a restart, with new entities only: nothing a room heats to may change. Built in December 2026 |
| 50 | The flat at a glance | 40; 32 for the outdoor temperature | Opus 5.5, high | Fable 5.2, high | Three built-in cards at the top of the rooms view, from the generator and its allow-list, and a read-only temperature sensor per room for the graph (a contract change of section 5.2); small, but on the view the owner opens most, and a new entity in every room that must change nothing a room heats to |
| 51 | Rooms without a thermostat | 36, 40, 43, 45, 50 | Opus 5.5, high | Fable 5.2, high | A new list in `heating.yaml` and an entity that are contract changes of `cave_heating`, the mould guard and "High humidity" for rooms nothing heats: no such room may ever reach a thermostat or a home-wide temperature, and a home without the list must not change |
| 52 | Architecture review | — | Fable 5.2, extra-high | Opus 5.5, high | It changes nothing the system runs and judges everything: fifty packages were each reviewed against their own section and never against the whole, so its worth is in evidence that a second reader can reproduce, and in telling what to leave alone. Planned |
| 53 | Vulnerability scan | — | Opus 5.5, high | Opus 5.5, high | Tools in the pipeline and a workflow that may write security results: a threshold set wrong cries wolf every week or hides the one finding that matters, and a scan that asks a database must never decide `ci-ok` or a release. Built in December 2026 |
| 54 | Penetration test | 52, 53 | Fable 5.2, extra-high | Fable 5.2, high | An attacker's view of a system that opens a door and installs its own releases: it needs every boundary understood, rules that keep the test on a copy and off the owner's home, and findings that stay private until their fix is installed. Planned |
| 55 | Laundry done | 19, 41, 45, 46 | Opus 5.5, high | Opus 5.5, high | A fifth home description and a small integration beside the garage door's, touching as many shared places, a simulated plug with a two-minute refresh and scripted cycles, and rules that must tell a program's pause and a dryer's crease protection from the end and a stopped machine from a finished one; it must never switch a plug, which would stop a machine mid-program. Built in December 2026 |
| 56 | Open window guessed from the room sensor | 36, 39, 51 | Opus 5.5, high | Opus 5.5, high | A small pure module beside the existing reminder, with defaults set from the home's 18 recorded airings and the dew point as its signal; it cannot tell a window from a door to a cold room, and a wrong guess may cost a message, never a cold room. Built in December 2026 |
| 58 | One table of the optional integrations in the `cave` command | 52 | Sonnet 5.5, medium | Opus 5.5, medium | A refactoring of seven commands whose messages and order of steps must not change; the server rehearsal runs the operations commands for real |
| 62 | One broker login per client | 2 | Opus 5.5, extra-high (step 1); Opus 5.5, medium (step 2) | Opus 5.5, high | Small in code, but every client of the broker changes how it logs in, an installed server must get its new logins through a release of their own before any client uses them, and a rule written too narrow drops a device's states without an error. Step 1 merged (#216); step 2 in review |
| 63 | Where a reading by radio came from | 30 | Opus 5.5, high | Opus 5.5, high | A field and a source in the costs' ledger, but what tells an encrypted telegram must first be found in the pinned wmbusmeters, and the stored readings of before must still be read. Planned |
| 64 | The lamps | 21, 40, 42, 45 | Opus 5.5, extra-high | Opus 5.5, high | A sixth home file applied as the cooling's, and automations generated beside the dashboard into a directory Home Assistant includes: contract changes of sections 4.2, 4.4 and 4.5, an installed server that must start and update with the new include before it has the directory, and a rule that switches lamps off on three kinds of away, once, and never at a start or on unknown presence. Planned |
| 65 | The remote | 64, 36 | Opus 5.5, high | Opus 5.5, high | A simulated encrypted BTHome remote in-process, one more client library, and mappings generated into 64's automations that must act once per press, never at a start or for a plain advertisement, and reach nothing but a lamp. Planned |
| 66 | The lamps at dusk | 64 | Opus 5.5, high | Opus 5.5, high | One more generated automation per lamp and a key of a contract file, but the first rule that switches a lamp on: it must act on its three edges only, never at a start or reload, hold a hand change, wrap past midnight, and change nothing in a home without the key. Built in December 2026 |
| 67 | The guess tells a door from a window | 56 | Sonnet 5.5, medium | Opus 5.5, medium | A new rule on the window guess and three keys of a contract file; it must not delay an airing that had no rise before it, must keep memory bounded, and must start without history after a restart. Built in December 2026 |
| 68 | A simpler dashboard | 40, 50, 64; the owner's approval | Opus 5.5, medium | Opus 5.5, medium | The generator's output and its golden files change in every home, and every card of today must stay reachable and render in the real frontend; one new optional home file through apply, update and restore (a contract change of concept sections 4.2, 4.4 and 4.5). Built in December 2026 |
| 69 | Rooms that share their air | 67 | Sonnet 5.5, medium | Opus 5.5, medium | A rule on the window guess about which opening is told when, with a hold that must end in every way an opening can end, and two keys of a contract file checked against the rooms of the file. In review |
| 70 | The wall dashboard and the floor plan in the repository | 64, 68; the owner's answers | Sonnet 5.5, medium | Opus 5.5, medium | The first JavaScript the repository serves to the owner's browser and session, and a contract change of the plan file; it must stay offline after a container is recreated, and the review needs a security read of the cards |
| 71 | Airing reminder | 57; the owner's decision | Sonnet 5.5, medium | Opus 5.5, medium | The first feature added through 57's interface, with a block and an input of a contract file, a dew-point rule that must stay quiet when the outdoor humidity is missing, and a recipient list that needs one field more on `script.cave_notify`. In review |
| 72 | Expected parcels | 58, 70 | Sonnet 5.5, medium | Opus 5.5, medium | A seventh home file and a small integration that reads messages anybody can send: nothing of a message may reach the dashboard but a carrier, a status, a day and a time, no message may be lost or counted twice, and a wrong day is worse than none. Planned |
| 73 | Messages in the household's language | 55, 71 | Sonnet 5.5, medium | Opus 5.5, medium | Many small texts in five integrations, a package of templates and the `cave` command: easy each, but no message may get lost, change in English or be sent again because its language changed, and nothing may go on matching on a text. Planned |
| 74 | The indoor camera | 64, 70, 73 | Sonnet 5.5, medium | Opus 5.5, medium | Few rules generated beside the lamps', but the first device that can see and hear and that works only through a maker's cloud: the detection has to be off while somebody is home and say so when it is not, a homecoming must not raise the alarm, and nothing may rely on it. Planned |
| 75 | A backup outside the home | 11 | Sonnet 5.6, medium | Opus 5.6, high | Few moving parts, but everything the home knows and every password leaves the house: only encrypted, and a copy that cannot be restored must be noticed before it is needed. Planned |
| 76 | Good night and everything off | 64, 70, 73 | Sonnet 5.6, medium | Opus 5.6, medium | Two generated automations beside the lamps' and one new entity of a contract section; the hint about open windows must not claim more than the system knows. Planned |
| 77 | What the machines cost | 29, 55, 73 | Sonnet 5.6, medium | Opus 5.6, medium | The cooling's counter code used for a second kind of device: a reset, a gap or a price's change must not make money out of nothing, and the laundry must work as before without the costs. Planned |
| 78 | Less history, and backups that always fit | 73, 75 | Sonnet 5.6, medium | Opus 5.6, medium | A writing rule for three entities of a contract section that must not make the control or a message less exact, what the recorder leaves out in every home, and code that deletes backups: a full place must never cost the only good one. Planned |
| 79 | The dashboard in the household's language | 72, 73, 74, 76, 77 | Sonnet 5.6, medium | Opus 5.6, medium | Every text of the largest file moves into a table without the dashboard showing anything else, then a second language whose change must survive a restore and a server that is not up yet, and a guard that finds a forgotten word in every branch. In three steps. Planned |
| 80 | A lived-in look during a holiday | 74 | Sonnet 5.6, medium | Opus 5.6, medium | A few lines of generated automation, but the first rule that switches something on in an empty home: it must end in every case, never begin in the night, and tell nobody that the home is empty. Planned |
| 81 | A reminder of the bin day | 72, 73 | Sonnet 5.6, medium | Opus 5.6, medium | A small integration with a file of its own, but it reads a city's web form by itself with the home's address: the address may appear nowhere, a changed form or a bad calendar must not cost the dates that are known, and a missed bin is worse than a late message. Planned |
| 82 | The TV | 70, 72, 73, 76, 79, 81 | Sonnet 5.6, medium | Opus 5.6, medium | A tile and an off that is one toggle key, so a second press would switch the TV on; a TV that is off looks like one that is gone and must raise nothing, and a title from outside reaches a card, and a closed list of messages the screen. Its second step switches the TV on by presence: never by a phone that lost the Wi-Fi, and never twice. Planned |
| 83 | Official weather warnings | 72, 73, 76 | Sonnet 5.6, medium | Opus 5.6, medium | Warnings without an identity that are changed, split and extended: one message per event, none missed at night and none twice, and the region they are asked for must stay on the server. Planned |
| 84 | The month in numbers | 76, 77, 79 | Sonnet 5.6, medium | Opus 5.6, medium | Comparing two months honestly: days missing, a month not over, an outage that the statistics show as a steady value, and costs that must equal the costs view to the cent. Its first step keeps what is lost every day today. Planned |
| 85 | The neon look of the wall dashboard | 70, 72, 74, 76 | Sonnet 5.6, medium | Opus 5.6, medium | A second look that may only draw: it lives in the owner's browser and session, so a check has to prove that it calls, switches and loads nothing of its own. In review |
| 86 | The floor plan in the neon look | 85; issue #253 | Sonnet 5.6, medium | Opus 5.6, medium | A style again, but the two base cards learn two more addresses to go to, and a drawing in few colours must still tell every state. Planned |
| 87 | Summer heat | 71, 73, 76 | Sonnet 5.6, medium | Opus 5.6, medium | Few rules, but each compares two readings of which one may be old or in the sun, beside a cooling unit, a window reminder and an airing reminder that must not say the opposite; and the guard's wall is wrong for a basement in summer. Planned |
| 88 | Weak radiator check | 38, 73, 76, 84 (step 1) | Sonnet 5.6, medium | Opus 5.6, medium | The warm-ups exist, but the weather, a window, a late boiler and a cold building all look like a weak radiator: a healthy room must never be told, and nothing may be claimed that no device measures. Planned |
| 89 | What did it bring? | 28, 32, 79 | Sonnet 5.6, medium | Opus 5.6, medium | Small, and nearly all of its data exists, but weather, sun, the building and a second radiator all look like a saving: it must say "cannot tell" more often than a number, and two figures that are at hand would give a wrong answer. Planned |
| 90 | A note when everybody has left | 71, 73, 76; 55 where there is laundry | Sonnet 5.6, medium | Opus 5.6, medium | One message, but it must not come while everybody sleeps, and no word of it may tell a stranger that the home is empty. Step 1 built; step 2 planned |
| 91 | A shared shopping list and the day's appointments | 58, 70, 79; the owner's trial of the list | Sonnet 5.6, medium | Opus 5.6, medium | Home Assistant has the list; what is left is what a visitor at the wall can see and do, and where an entry's text ends up. Planned |
| 92 | What is in the parcel | 72, 84; the page "Parcels" | Sonnet 5.6, medium | Opus 5.6, medium | Few lines, but a stranger's text enters the system for the first time, and it may reach only the people named, never an entity, a log, the TV or the wall. Planned |
| 93 | Care by use | 25, 55, 73, 79, 84 | Sonnet 5.6, medium | Opus 5.6, medium | Small, on counts that mostly exist, but in two integrations at once: a count must survive restarts, updates and a clock that jumps, a message comes by use and never every day, and nothing may switch or hold a machine. Planned |
| 94 | Air too dry | 43, 71, 73, 87 | Sonnet 5.6, medium | Opus 5.6, medium | One message a dry spell, but it says "air less" beside a guard and a reminder that say "air": for one room the two may never stand together from the same day, and a missing reading must never count as dry air. Planned |
| 95 | Pollen | 71, 79, 83, 87 | Sonnet 5.6, medium | Opus 5.6, medium | One small file a day, but every morning it is yesterday's, a missing value must not read as none, the region and the kinds are nobody else's business, and nothing about pollen may hold back the advice against mould. Planned |
| 96 | A dryer's short run | 55, 73, 84 | Sonnet 5.6, medium | Opus 5.6, medium | Few lines, but it judges from power alone: a message that claims a fault where there is none teaches the household to ignore it, and a short run proves no fault. Built, in review |
| 97 | Batteries that run low soon | 58, 73, 79 | Sonnet 5.6, medium | Opus 5.6, medium | A small calculation, but on coarse and noisy readings: it must say "not known yet" rather than guess, and tell each battery once. Built, in review |
| 98 | Night air instead of cooling | 25, 87 | Sonnet 5.6, medium | Opus 5.6, medium | One more sentence, but wrong advice costs cooled air or lets muggy air in: it must be silent when a reading or the reason for the rest is unclear |
| 99 | The server is silent | 64 | Opus 5.6, medium | Opus 5.6, medium | A script on a plug nobody watches: a false alarm at night is ignored the next time, and a script that stops says nothing. Built, in review |
| 100 | One daily summary | 73, 93, 94, 97; `cave_push` (issue #263) | Sonnet 5.6, medium | Opus 5.6, medium | A small list in one place, but it holds messages back: one that matters must never be in it, one whose reason has ended must drop out, and when anything goes wrong it comes at once. Planned |
| 101 | The home is silent | 11 | Sonnet 5.6, medium | Opus 5.6, medium | A message kept waiting at an outside service: a mistake gives a false alarm at night or, worse, an alarm that is off and nobody knows. Planned |
| 102 | Extras: what is on and where it is set | 58, 79, 84 | Sonnet 5.6, medium | Opus 5.6, medium | A page that only shows, but its states have to be true: set up, acting and running are three things. Nothing on it may switch, no value of the home's files may appear, and a new option has to fail a test until it has a row |

Work packages 2, 3 and 4 run in parallel, as do 5, 6, 7 and 8 once their dependencies are merged. Work packages 10, 11 and 12 run in parallel. Their paths overlap only in three documents: `docs/concept.md` (10: section 5.4; 11: sections 4.2 and 4.5), `docs/devices.md` (10: the device tests and the SNZB-02P; 11: the `device-check` section) and `docs/hardware-acceptance.md` (10: the point about a sensor in a steady room; 11: a new section for the server). Each edits only its own sections, and whichever merges second rebases. Work packages 16 and 17 run one after the other: 17 adds a workflow of its own next to the pipeline that 16 restructures, and starts once 16 is merged. Work packages 18 and 20 run in parallel, next to a tidy-up of the operations commands (branch `tidy/operations-leftovers`, issues #35 and #27). 20 changes workflows, which the other two do not. The three overlap in documents: 18 and 20 both edit `docs/hardware.md`, `docs/install.md` and `docs/hardware-acceptance.md` (18 for a home without Zigbee, 20 for the server's processor), and the tidy-up and 20 both edit `docs/operations.md`. 18 and 20 may both touch `tests/e2e/`; 20 changes a test there only where the test assumes x86-64. Each edits only its own sentences, and whichever merges second rebases. Work packages 21, 22 and 23 run one after the other: 22 builds on the simulated device of 21, and 23 describes what 22 built. Work packages 24, 25 and 26 run one after the other in the same way. The two series are independent of each other and may run side by side, but they touch the same places: the version check, the first-run tool and `cave demo` (21 and 24), the demo home, `sim/README.md`, `docs/devices.md`, `docs/demo.md` and `docs/hardware-acceptance.md`, and, for 22 and 25, what a second custom integration needs from `apply`, `update`, the pipeline and the `Makefile`. Whichever of 22 and 25 comes first makes that general, and updates the contract sections it touches in the same pull request: concept section 4.2 (a second home description and its applied copy in the state directory), 4.4 (`apply` validating and reloading more than `cave_heating`) and 4.5 ("Home description", "Validator" and "Healthy"). The other uses it and adds its own file to the same sentences. Whichever merges second rebases. Cooling does not need work package 19: a room sensor from it can be named later. It does gain from work package 15, because Home Assistant's Midea integration is changing fast (concept section 14.1); if the test library pins a newer Home Assistant when work package 24 starts, 15 goes first. Work packages 27, 28 and 29 run one after the other. The heating's part, 27 and 28, needs neither cooling nor the garage door and may start before them; 29 waits for 25 and 26 (it adds a point to the cooling's checklist that 26 creates), and for 15, because Home Assistant 2026.11.0 changed how the PortaSplit's power is decoded and the energy counter is to be checked against the version that will run (concept section 15.5). 27 is a third custom integration with a file of its own, so it meets 22 and 25 in the same places: whichever of the three comes first makes `apply`, `update`, "Healthy" and the pipeline general, and the others add their file to the same sentences of concept sections 4.2, 4.4 and 4.5. All three add a view or card to the generated dashboard and a notification; each edits only its own part, and whichever merges second rebases. Work package 14 also plans a view of the heating dashboard: the costs view is a view of its own, and whichever of the two comes second places its view after the other. 28 counts, per room, the hours its radiators were wanted on, which is part of what work package 14 plans; whichever comes second uses the other's sensors instead of adding its own. 30 is optional: it starts after 27 only when the owner has answered question 4 of concept section 15.11, and may run beside 28 and 29; it adds a service to the Compose file and a source to the simulator, which 29 also touches (`sim/`), so whichever merges second rebases. 31 waits for the first monthly information by e-mail and the owner's answer to question 5 of concept section 15.11. Work package 32 needs 18 (its tests run on the FRITZ! home) and, only for the costs' part, 28, which adds the key `outdoor_temperatures.entity` that 32 feeds: whichever of 28 and 32 is merged second names `sensor.cave_outdoor_temperature` there in the demo's cost configuration and adds the test of the counters with it. The plan of 32 (pull request #67) is merged after 28's pull request (#66) and rebased onto it, and then brings the sentence of concept section 15.9 about an outdoor entity in line with question 6, answered. It is the first package since 10 to change the behaviour and contract of `cave_heating` (15 changed its code, not its behaviour; #55 changed only what a room shows when its thermostats report no action), and it meets 13 and 14, which are later work packages that change it too, in `logic.py`, `runtime.py`, `sensor.py`, the schema and concept sections 5.1 and 5.2; whichever comes second rebases and adds its keys and entities beside the others. It adds a variable to `.env.example` and `init`, as 11 did, and changes the first-run tool and the demo home, which 21, 22, 24 and 25 also touch, and a line to the dashboard's header, which the cards and views of 22, 25, 27 and 28 do not touch. The cooling (25) reads `select.cave_home_mode` and is not changed by its new attribute: if 25 is merged first, 32 shows with a test that C1 holds when the summer mode sets `off`; if 32 is merged first, 25 adds that test. Whichever merges second rebases. Work package 34 depends on neither 23 nor 32, which are under way, but it edits what both edit, `docs/operations.md` (23: what an update does to the door; 34: the button, the check and the request), `ops/cave_ops/commands/init.py` (32: a variable; 34: two directories) and, with 32, concept section 4.2; whichever merges second rebases. It changes `ops/cave_ops/commands/update.py` and `status.py`, which 25 also changes (the cooling's validator), and `compose.yaml` and `homeassistant/configuration.yaml`, which 25 and 30 also change, each in lines of its own; whichever merges second rebases. In the server rehearsal it adds a part of its own, between `power-cut` and `down-up`, and three releases to `releases.sh`; the part `down-up` checks every alert of the run so far, in order (work package 33), so 34 adds its part's alerts at the end of that list; whether the part `watch` runs on its pull request is for `tests/server/scope.py` to decide, from the imports, with no list to edit. The rehearsal does not start today for a change under `custom_components/`, so 34 adds its integration's directory to the rehearsal's paths and to the sentence of `CLAUDE.md` that lists them. Work package 35 comes after 34, whose units it installs beside its own in the same step of `scripts/provision-host.sh`; it adds checks to the rehearsal's parts `provision` and `reboot` and no part of its own, and it edits `docs/operations.md` and `docs/install.md` only in sections of its own and in the lines that list what provisioning installs. Work package 14 was built beside 19, which added FRITZ! window contacts. 19 changes neither `cave_heating` nor the keys of `heating.yaml`: a contact of 19 goes under `windows:` and is counted by the insights as every contact is, while 14's `window_detection` takes the thermostat's own detection, which pauses nothing. Both edit `docs/pairing.md`, `docs/dashboard-and-notifications.md`, the FRITZ! home's tests (`tests/fritz_home/`) and the concept, each in sentences and tests of its own; 14 also edits `schema.py` and `runtime.py` of `cave_heating`, beside 32's keys and entities, and 19 changes the fake FRITZ!Box and `sim/README.md`, which 24 and 30 also touch, in its own parts. Whichever merges second rebases. Work package 36 comes after 35 and adds a step of its own to `scripts/provision-host.sh`, after 35's; it was built beside 19, which also writes about the FRITZ! thermostat's offset (19: the automatic offset from a FRITZ!Smart Control 440; 36: the offset set by hand with a Bluetooth sensor) and edits `README.md`, `docs/hardware.md`, `docs/hardware-acceptance.md`, `docs/concept.md` and `tests/docs/test_documentation.py`, each in parts of its own; 19 merged first, and 36 was rebased onto it. Work package 38 changes `cave_heating`'s decision table (`logic.py`), `runtime.py`, `sensor.py`, the schema and concept sections 5.1, 5.2 and 5.3, which work package 13 would change too if it is ever built, and the costs' counters and calculator, which the follow-ups of work package 29 may touch; each edits only its own lines, and whichever merges second rebases. Its line on each room's card and its switch in the header of the generated dashboard sit beside the lines of 14 and 32 and change none of them. Work package 39 changes `cave_heating`'s `runtime.py`, the schema, `const.py`, the translations and concept sections 5.1 and 5.2, as 38 does, and adds a switch as 38 adds one: whichever comes first adds the switch platform, and the other adds its switch to it; its switch in the dashboard's header sits beside 38's. It also changes the notification package's window check, which nothing else under way touches. Whichever merges second rebases. Work package 40 changes `tools/render_dashboard.py`, which every package that adds a card or a line to the dashboard also changes; the home's section stays built from small functions (`_weather_cards`, `_reminder_cards`), so that a card added to it later is one more such function. It adds an attribute to `sensor.cave_<room>_reason` in `sensor.py` and concept section 5.2 and touches nothing of the controller, beside the pre-heat's follow-ups in `runtime.py`. Whichever merges second rebases. Work package 41 changes `script.cave_notify` and the automation that sends the copy, which every message goes through, and the window-open reminder of 39 in `window_reminder.py` and `runtime.py`, in functions of its own beside the pre-heat's follow-ups; its link points at the maintenance view that 40 generates, and a test fails if that path changes. The holiday mode and the mould guard planned beside it send messages through the same script and may offer buttons through its new field; whichever merges second rebases. Work package 45 changes the templates `battery_entries` and `unavailable_entries` of `homeassistant/packages/cave_notifications.yaml` and adds the block of variables before them, which work package 41 also edits for its buttons; each keeps to its own part, and whichever merges second rebases. It adds an attribute to `binary_sensor.cave_home_occupied` in `binary_sensor.py` and touches nothing of the controller, and the attributes `phones` and `arrival_entity` to `cover.cave_garage_door` in `cave_garage`'s `cover.py`, which change nothing the door does. Work package 43 changes `cave_heating`'s decision table (`logic.py`), `runtime.py`, the schema, the entity platforms and translations, the notification package's humidity check and the dashboard generator, beside the holiday mode (42), which changes the same files for its own rows: each keeps its row and its code in functions of its own. 43 was rebased onto 42 and orders the two rows in concept section 5.3: the mould protection first (4a), since it raises the holiday's temperature, then the holiday (4b) and its warm-up (4c). 43 also adds the reason `mould` to the costs' counters, beside 42's reasons. Its humidity check in `homeassistant/packages/cave_notifications.yaml` is apart from the parts that 41 and 45 edit. Work package 44 changes `ops/cave_ops/commands/update.py`, `_update_button.py`, `docs/operations.md` and concept section 4.6, which the fix that makes `cave update` regenerate the heating dashboard (pull request #116) also touches, in `update.py`, `docs/operations.md` and concept sections 4.4 and 4.5; each edits only its own lines, and whichever merges second rebases. Work package 47 changes `ops/cave_ops/commands/update.py`, `_update_button.py`, `_update_state.py` and `custom_components/cave_update/model.py`, which work package 44 also changes (the release notes and the latest release offered), and concept section 4.6 and `docs/operations.md`; it waits for 44 and rebases onto it. In the server rehearsal it adds two releases to `releases.sh` and changes the parts `update`, `update-broken`, `power-cut` and `update-button` only in their checks of what an update restarts and of the snapshots' names. Work package 50 changes `tools/render_dashboard.py`, its golden files and tests and `docs/dashboard-and-notifications.md`, which work package 49 also changes for the maintenance view; 50 adds a function of its own (`_glance_cards`) to the top of the rooms view and touches nothing of the maintenance view. Since its review it also changes, as 49 does, `custom_components/cave_heating/sensor.py` (one more sensor per room), the translations, the heating README, concept section 5.2, `tests/cave_heating/test_setup.py` (the entity list) and `tests/packages/test_real_integration.py` (the dashboard's entities), and besides `custom_components/cave_heating/schema.py` and concept section 5.1. Whichever merges second rebases. Work packages 52 and 53 run side by side: 52 writes one document, a script in `tests/docs/` and outlines under the later work packages; 53 adds a workflow and changes the pipeline's `lint` job, `.github/dependabot.yml`, `compose.yaml`, the version check, `pyproject.toml`, `uv.lock`, the `Makefile`, the rehearsal's checks, `docs/operations.md`, `SECURITY.md` and `CLAUDE.md`. Both edit this file, each in its own section, and whichever merges second rebases. Work package 54 starts once both are merged.

### Shared files

Several work packages add to the same files. To keep that mechanical:

- **`.github/workflows/ci.yml`** lists the jobs of the pipeline. Standard GitHub-hosted runners, `ubuntu-24.04-arm` included, are free and unlimited for a public repository ([GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), read on 3 December 2026; while the repository was private, GitHub billed every job rounded up to the whole minute). A job still spends about a minute setting up, and the account runs a limited number at once (20 on the Free plan, [Actions limits](https://docs.github.com/en/actions/reference/limits)), so a check that takes seconds is a step of a job that exists anyway, not a job of its own (WP16); a job of its own is for wall time only (WP33). The jobs:
  - `lint`: Ruff, yamllint, ShellCheck, actionlint, zizmor (offline), mypy, the version check, the document check (`tests/docs/`), the dry run of `scripts/provision-host.sh`, and whether the change touches code at all (below).
  - `test`: the test suite in parallel with coverage, the tests of the `cave` command on Python 3.11, the device matrix, and hassfest.
  - `e2e` (`e2e.yml`): everything with containers, in four jobs side by side (WP33). `home`, one part after the other: the stack check (the composite action in `.github/actions/stack/`), the simulator check (`.github/actions/sim/`), the system's own cards alone in a browser, then first-run setup; the first part that fails ends the job. `demo 1/3`, `demo 2/3` and `demo 3/3`, each on a demo of its own: a part of the scenarios balanced by each scenario's measured time (`CAVE_E2E_SHARD`, `tests/e2e/shard.py`, so that the parts are every scenario once, new ones included), the last also the dashboard in a browser. The calling job `e2e` fails when any of the four does, and so `ci-ok`. `stack.yml` and `sim.yml` run the stack check or the simulator check on its own, on demand; the pipeline does not call them. Its input `runner` names the runner: the pipeline leaves it at `ubuntu-24.04` (x86-64), and `arm64.yml` (WP20) calls the same job on `ubuntu-24.04-arm`. A check added to `e2e.yml` therefore runs on both processors; one that cannot run on ARM64 says so in the list of `arm64.yml`'s summary, with its reason.
  - `ci-ok`: the one check that says a commit is good. It passes when every job in its `needs` succeeded. A failed or cancelled job fails it, and so does a skipped one, except under the rule for documents below. `needs` is the only list to edit.
  - `server rehearsal (main)` (`server-rehearsal.yml`) and `arm64 (main)` (`arm64.yml`): for pushes to `main` only, beside `lint`, so that the release can wait for them (the owner's decision of 7 December 2026, issue #35). `ci-ok` does not depend on them. On a pull request each workflow starts itself for its own paths, as before.
  - `security-scan.yml` (WP53): not a job of the pipeline. The scans that ask a vulnerability database (pip-audit, Grype, the digest pins against the registries) and CodeQL, in three jobs of their own, weekly, on demand and on a pull request that changes what they read. Neither `ci-ok` nor the release waits for it: a vulnerability published overnight must not stop an unrelated pull request. A new scan that asks a database goes there, a new check that depends only on the repository into `lint`.
  - `release` (`release.yml`): the exception. It has `needs: [ci-ok, rehearsal, arm64]`, runs only for pushes to `main`, and `ci-ok` does not depend on it: a commit on which one of the three did not pass is not released. Its calling job sets `permissions: contents: write`, because a reusable workflow cannot raise the read-only default.
- **A new check** goes into the job that already has what it needs: a static check into `lint`, a test into the suite, a check of the integration with Docker into `test`, a check with containers into the matching part of `e2e`. A check step after the first of a job has `if: ${{ !cancelled() }}`, so that one failing check does not hide the others; the parts of `e2e` are the exception, because each needs the one before to have left a clean runner. A new check with many steps becomes a composite action under `.github/actions/` run as a step there; a new job is the last resort, with the same `needs: lint` and `if:` as `e2e`, and is added to the `needs` of `ci-ok`.
- **Documents only.** A pull request that changes nothing but Markdown files runs `lint`, which includes the document check, and skips `test` and `e2e`; `ci-ok` accepts those as skipped. `lint` decides it from the diff of the merge commit GitHub makes of the pull request against its base, so the pull request counts as a whole, whatever was pushed. No test except the document check reads a Markdown file, and none may, unless this rule is widened. A push to `main` always runs everything.
- **`make check`** runs on the development machine what `lint` and `test` run, except the provision-host dry run, hassfest and the device matrix; these, the tests that need Docker and the job `e2e` run only in the pipeline.
- Superseded runs are cancelled for pull requests only. Every run on `main` completes.
- **Pulls from a registry.** A job that pulls from ghcr.io logs in first with its own read-only token (`docker/login-action`, `permissions: packages: read`), except on a pull request from a fork; a failed login does not fail the job. Every pull goes through `.github/actions/retry.sh` (three attempts, 15 and 30 seconds apart), the rehearsal's in the machine through `retried` in `tests/server/lib.sh`. A new pull does both (WP33, after ghcr.io refused anonymous pulls on 3 December 2026).
- **The `cave` command** discovers its commands from `ops/cave_ops/commands/`, one module per command. A work package adds modules there and does not edit other commands.
- **Core modules of the `cave` command.** WP2 delivers, besides its own commands, what later commands need: the runner for `docker` and `git`, the `.env` loader and the paths, the script-token reader, a small client for Home Assistant's REST API, the health check and the notification call of concept section 4.5, the function that validates a `heating.yaml` and stores its applied copy, the lock, and the test fixtures that fake them. Later work packages import these and do not write their own. If one of them lacks something, the work package that needs it extends it and says so in its pull request.
- **`.env.example` and the `init` command** are written once, in WP2, for the complete variable table in concept section 4.2, including the variables only later work packages read. Later work packages do not need to change them. WP11 is the planned exception: it adds a variable, and it changes existing commands where its issues ask for that. WP32 is the second: it adds `CAVE_WEATHER_LOCATION`. WP34 changes `init` only so that it creates the two directories of concept section 4.6, and adds no variable.
- **`tests/conftest.py`** stays free of Home Assistant, so that tests of the `cave` command can run on Python 3.11. Each test directory that needs Home Assistant has its own `conftest.py`.
- **`pyproject.toml` and `uv.lock`**: add dependencies to the dev group, then run `uv lock`. After a rebase, regenerate the lock file instead of merging it by hand.
- **`homeassistant/configuration.yaml`** is written once in WP2 with the hooks later work packages need: packages are loaded from a directory, the heating dashboard is registered as in concept section 4.5, and `cave_heating` is enabled.

---

## WP1 — Scaffold and pipeline foundation

**Goal.** A repository where `make check` and the pipeline work, so every later work package starts from working tooling.

**Deliverables**

- `pyproject.toml` and `uv.lock`: Python 3.14.2 or newer, managed with uv. Dev dependencies include pytest, pytest-cov, `pytest-homeassistant-custom-component` 0.13.375 (which pins Home Assistant 2026.10.4; work package 15 replaced it with Home Assistant's own `pytest-homeassistant`), Ruff, mypy and yamllint. ShellCheck and actionlint come from packages uv can install, so no system packages are needed.
- `custom_components/cave_heating/` as a minimal integration that Home Assistant loads: `manifest.json`, `__init__.py` with a permissive configuration schema, `const.py`. A test proves Home Assistant sets it up.
- `Makefile` with `setup`, `lint`, `format`, `typecheck`, `test` and `check`. `check` is everything that can run locally; hassfest runs only in the pipeline.
- Lint configuration: Ruff for linting and formatting; mypy in strict mode for `custom_components`, `sim` and `tools`, arranged so that `ops/` can later be checked against Python 3.11; yamllint rules that accept Home Assistant's `!include` and `!secret` tags; ShellCheck; actionlint. All of them skip `.venv`, `.claude` and the state directory `data` at the repository root, and nothing else. The rules accept idiomatic Home Assistant entity code and what the later packages legitimately need, such as printing in a command-line tool.
- `.github/workflows/ci.yml`: runs on pull requests and on pushes to `main`; cancels superseded runs for pull requests only; jobs `lint`, `test`, `hassfest` and `ci-ok`, which fails unless every job it needs succeeded. Actions are pinned to full commit hashes with the version in a comment. hassfest runs in the image of the Home Assistant version the tests use. The default token permission is read-only.
- `.github/dependabot.yml` for Actions, Python packages, Compose images and Dockerfiles: weekly, grouped, with Home Assistant excluded in every form — the image, the `homeassistant` package and the test library that pins it (concept section 9).
- `.github/PULL_REQUEST_TEMPLATE.md`, `.editorconfig`, and `CLAUDE.md` with the commands and the delivery rules from this document, kept short.
- A developer section in `README.md`.

**Acceptance**

- `make setup && make check` passes on a clean clone on macOS and on Linux.
- The pipeline is green on the pull request, including hassfest.
- The pull request shows that a failing test and a lint error each make `make check` fail, and that a job added to the `needs` of `ci-ok` makes `ci-ok` fail when it fails.

**Paths:** repository root files, `.github/`, `custom_components/cave_heating/` (skeleton only), `tests/` (skeleton).

---

## WP2 — Runtime stack and host provisioning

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

---

## WP3 — Device simulators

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

---

## WP4 — `cave_heating` integration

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

---

## WP5 — Dashboard and notifications

**Goal.** The heating dashboard of concept section 6, generated from the room configuration with one command, and the notifications.

**Deliverables**

- `tools/render_dashboard.py`: reads a `heating.yaml` and writes the dashboard with the room view and the maintenance view. Output is deterministic. Built-in cards only, enforced by an allow-list of card types. Battery levels on the maintenance view come from a built-in card that lists every battery sensor Home Assistant knows, so the generator does not have to guess entity names.
- The `apply` command (`ops/cave_ops/commands/apply.py`), in this order: validate the edited file and store it as the applied copy, using the shared function from WP2; regenerate `dashboards/heating.yaml` from it; and call `cave_heating.reload` using the script token. Without a token it says that Home Assistant has to be restarted instead. An invalid file changes nothing and the errors are shown.
- `homeassistant/packages/cave_notifications.yaml`: `script.cave_notify` and `input_text.cave_notify_service` as described in concept section 6, and the notifications for a low battery, a device unavailable for too long, a window left open, high humidity and a room's problem sensor.
- Tests in `tests/tools/` and `tests/ops/`: golden-file tests for the generator, including the demo home and a home with no rooms; a test that fails when a card type outside the allow-list is produced; tests for `apply` with a fake Home Assistant, covering the valid, the invalid and the no-token case.

**Acceptance**

- `make check` passes with the new tests.
- The `stack` job still passes with the package loaded, and additionally shows that `./cave apply` produces a dashboard file for the starter configuration.

**Paths:** `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `tests/tools/`, `tests/ops/` (apply only), `homeassistant/packages/`. Shared: `stack.yml`, `pyproject.toml`, `uv.lock`.

---

## WP6 — First-run setup, demo mode and end-to-end tests

**Goal.** A fresh stack sets itself up without clicking, a demo with simulated devices starts with one command, and the pipeline proves the whole system end to end.

**Deliverables**

- `tools/bootstrap.py` and the `bootstrap` command, run inside the Home Assistant container: creates the owner account from `.env`; sets Home Assistant's own time zone (from `TZ`), unit system, country and currency, which `configuration.yaml` does not set; sets up the MQTT integration, handling a config flow that opens with a menu; sets up the FRITZ!SmartHome integration and FRITZ!Box Tools when credentials are present; creates a schedule helper with a default timetable for every room that names one; stores the script token as in concept section 4.5. Running it again changes nothing.
- The `demo` command: the stack with `compose.sim.yaml`, a state directory of its own, the demo home's `heating.yaml` with timings in seconds validated and stored as the applied copy through the shared function from WP2, and the bootstrap run against the simulators.
- `sim/demo/heating.yaml`: the `cave_heating` configuration for the demo home, and a test in `tests/demo/` that every entity it names is one the simulators produce.
- `tests/e2e/`: against the running demo stack, through Home Assistant's API and the simulators' control API, the scenarios of concept section 8: schedule, window pause, away, boost, room-sensor feed, a slow FRITZ! thermostat, an offline device. Both device families are covered.
- `.github/workflows/e2e.yml` and its calling job. Home Assistant and simulator logs are uploaded as artifacts when the job fails.
- `docs/demo.md`.

**Acceptance**

- The `e2e` job passes three times in a row on the final commit and takes no more than about ten minutes.
- A second `cave bootstrap` is a no-op, asserted by a test.
- No scenario relies on fixed sleeps; each waits for a condition with a timeout.

**Paths:** `tools/bootstrap.py`, `ops/cave_ops/commands/bootstrap.py`, `ops/cave_ops/commands/demo.py`, `sim/demo/heating.yaml`, `tests/demo/`, `tests/e2e/`, `.github/workflows/e2e.yml`, `docs/demo.md`. Shared: `ci.yml`, `compose.sim.yaml`, `pyproject.toml`, `uv.lock`.

---

## WP7 — Device integration tests

**Goal.** Proof, device by device, that every recommended product works through Home Assistant with the heating logic: now against the simulators, and with one command against the real device once it is bought (requirement R3).

**Deliverables**

- `tests/devices/`: an in-process suite that runs every recommended device through Home Assistant's real MQTT and FRITZ! integrations, fed by the simulators, with `cave_heating` on top. Tests are parametrised by device model, so the test names read as a device-by-capability matrix.
  - **Every thermostat model** (TRV-ZBT, TRVZB, BTH-RA, FRITZ!Smart Thermo 302):
    - discovery gives the expected entities, entity IDs, temperature range and step;
    - heat at a target, with rounding and clamping to that model's step and range; off; back to heat;
    - a command is confirmed from the device's report, and an unanswered one is resent and then flagged;
    - a dial turned on the device becomes the room's override, and a mode changed on the device is put back;
    - the device going offline and coming back;
    - the battery level is available.
  - **Model-specific behaviour:**
    - Sonoff: the room temperature reaches the external input; the sensor selection is set once and is left alone when the device switches it by itself;
    - Bosch: the external temperature arrives at least every 30 minutes; window detection is switched off;
    - FRITZ!: both reporting behaviours; a command refused during summer mode, holiday mode or key lock makes the thermostat `blocked`; the mode is never set to `heat` on its own.
  - **Sensors:** the SNZB-02P supplies the room's temperature, humidity and the feed, including going stale; the SNZB-04P starts and ends the window pause, including going silent while open.
  - **Rooms built from each thermostat model** run the core scenarios of concept section 5.3: comfort and eco by schedule, window pause, away, boost, and an override that expires.
  - **A mixed room** with a Zigbee thermostat and a FRITZ! thermostat stays in step.
- **The matrix in the pipeline.** A small script turns the test results into a table of devices against capabilities, shown in the job summary of every pipeline run.
- **`cave device-check <thermostat entity>`** (`ops/cave_ops/commands/device_check.py`): the same questions asked of a real, paired device on the server, through Home Assistant's API with the script token. It first holds the thermostat with `cave_heating.hold`, so the controller neither reacts to the check nor passes it on to the room, and releases it at the end. It checks that the entity exists and is available, that it reports a temperature, that it accepts a target half a degree higher and reports it back, how long that took, and restores the original target; where the applied `heating.yaml` lists them, that the external temperature input accepts a value and that the settings entities exist with the configured options. It prints a pass/fail table with timings and exits non-zero on a failure. It changes nothing permanently: the original target is restored and the hold released whatever happens, and the hold ends by itself if the command is killed.
- Tests for `device-check` in `tests/ops/` with a fake Home Assistant: a device that passes, one that never confirms, one that is unavailable, and that in every case the original target is restored and the hold released.
- `docs/devices.md`: per device, what is tested, the known differences between simulator and real device, and how to run `device-check`.

**Acceptance**

- Every device of concept section 3.1 that is marked as simulated appears in the suite, and the matrix in the job summary has no gap for a capability that applies to the device.
- The suite runs as part of `make check` and takes no more than about two minutes.
- The pull request shows that breaking one simulated behaviour, such as a thermostat that ignores commands, makes the matching device tests fail.
- The `device-check` tests pass on Python 3.11 and 3.14.

**Paths:** `tests/devices/`, `ops/cave_ops/commands/device_check.py`, `tests/ops/` (device-check only), `docs/devices.md`. Shared: `ci.yml` (job summary), `pyproject.toml`, `uv.lock`.

---

## WP8 — Release, self-update and backup

**Goal.** A green `main` becomes a release, and the server installs releases by itself without ever being left broken (concept sections 9 and 11).

**Deliverables**

- `.github/workflows/release.yml` and its calling job, wired as described under "Shared files": creates the tag `vYYYY.MM.DD.N` and a GitHub Release with generated notes, and does nothing if the commit is already released.
- The `update` and `status` commands. `update` follows concept section 9 exactly:
  - holding the lock of section 4.5, fetch tags and find a newer release, skipping one remembered as failed unless `--force` is given;
  - before anything is touched: check that the running stack is healthy; export the new release into a temporary directory; pull its images; validate the Home Assistant configuration and the applied `heating.yaml` with the new release in the new image;
  - the switch: stop, snapshot, check out, start, wait for healthy;
  - on failure: stop, restore the snapshot and the previous release, start, wait for healthy; if that fails too, leave the previous release running and say so;
  - report every outcome through the notification contract of section 4.5, remember a failed release, and keep the last two snapshots.
  - `CAVE_AUTO_UPDATE=0` stops timer-started runs only.
- `status` shows the installed release, whether the stack is healthy, the last update's outcome, and whether `heating.yaml` differs from its applied copy.
- The `backup` and `restore` commands, holding the same lock: archive the state directory and `.env` without stopping the stack, using the SQLite online backup for Home Assistant's database; keep `CAVE_BACKUP_KEEP` archives; optionally copy to `CAVE_BACKUP_COPY_TO`; restore onto a fresh host.
- systemd service and timer units for update and backup in `scripts/systemd/`, installed by `scripts/provision-host.sh`.
- Tests in `tests/ops/`, with the runner replaced by a fake and real temporary directories and Git repositories: no new release; a successful update; an unhealthy stack before the update, which is left alone; a failed image pull, a failed configuration check and an invalid applied `heating.yaml`, after each of which nothing was stopped; a failed health check, after which the previous release and the snapshot are back and running; a failed rollback; a failed release that is skipped the next night and installed with `--force`; a refused concurrent run, including backup against update; backup retention; a backup-and-restore round trip including the database.
- `docs/operations.md`.

**Acceptance**

- The tests pass on Python 3.11 and 3.14.
- After the merge, the pipeline on `main` creates a release. This is checked on GitHub, not assumed.

**Paths:** `ops/cave_ops/commands/update.py`, `status.py`, `backup.py`, `restore.py` and helpers only they need, `scripts/systemd/`, `tests/ops/` (these commands), `.github/workflows/release.yml`, `docs/operations.md`. Shared: `ci.yml`, `scripts/provision-host.sh`.

---

## WP9 — Integration polish and documentation

**Goal.** The pieces are joined up, the web UI is shown to work, and someone can go from unboxed hardware to working heating by following the documentation alone.

**Deliverables**

- The demo mode runs `apply`, so it shows a dashboard generated for the demo home.
- The `e2e` job fetches the dashboard configuration from Home Assistant, opens the heating dashboard in a browser, fails if any card shows an error, and uploads a screenshot as an artifact on every run.
- `docs/hardware.md` (the shopping list from concept section 3), `docs/install.md` (complete, for the mini PC and the Raspberry Pi), `docs/pairing.md` (Zigbee2MQTT pairing, the Bosch install code, FRITZ! registration and its neutral timetable, the `settings` entries per model, describing rooms in `heating.yaml` and applying them, running `device-check`, and that a room is switched off in the UI and not at a FRITZ! dial), `docs/phone-and-remote.md` (the apps, enabling the phones' trackers for presence, the FRITZ!Box VPN), `docs/hardware-acceptance.md` (what to verify on real devices beyond `device-check`, including the open points of concept section 12 and recording messages for the simulators), and a final `README.md`.
- A pipeline check that relative links in the documentation resolve and that every `cave` command mentioned exists.

`docs/hardware.md` and `docs/phone-and-remote.md` were delivered ahead of the rest, in their own pull request, because they depend on no code.

**Acceptance**

- The screenshot artifact shows the demo home's rooms with live values and no error cards.
- The reviewer follows `docs/install.md` and `docs/demo.md` step by step against the repository and finds no command or path that does not exist.

**Paths:** `docs/`, `README.md`, `tests/e2e/` (dashboard check), `.github/workflows/e2e.yml`. Shared: `ci.yml`, `ops/cave_ops/commands/demo.py`.

---

## WP10 — Sensor freshness and controller follow-ups

**Goal.** A room sensor that is alive is never treated as stale, and the open items from the controller's reviews are closed (issues #21 and #13).

**Background.** Concept section 5.4 calls a room sensor stale when no entity of its device has reported for `sensor_stale`. Home Assistant's MQTT entities record no report when a message repeats a value, so a sensor whose temperature, humidity and battery level all stay exactly the same goes stale although it sends a message every hour. The room then falls back to the thermostat's own reading and the temperature feed stops, until a value changes. The device tests pin this as finding F4, a strict expected failure.

**Deliverables**

- Freshness that follows the messages a device sends, not the values that changed. Zigbee2MQTT already adds `last_seen` to every device's state (`advanced.last_seen: ISO_8601` has been in the configuration template since WP2), and the stand-in already publishes it and its discovery entry as Zigbee2MQTT 2.14.3 does. What is missing: Home Assistant's `last_seen` sensor is disabled by default (`enabled_by_default: false` in the discovery entry), so it has no state and the controller cannot see it. Once it is enabled, the existing rule, which takes the newest report of any entity of the sensor's device, counts every message. The expected design is that Zigbee2MQTT's discovery enables it, through `device_options`, `homeassistant`, `last_seen`, `enabled_by_default: true`, set from `compose.yaml` with Zigbee2MQTT's `ZIGBEE2MQTT_CONFIG_*` environment override so that no state file is edited. The stand-in transcribes the `device_options` merge and the per-entity override of Zigbee2MQTT's Home Assistant extension at 2.14.3, with the source cited as `sim/README.md` does for everything else. Read the source at the pinned version before building, including whether `device_options` can be set through the environment; if it shows that this cannot work, choose the mechanism it does support (for example Zigbee2MQTT's availability with a shorter timeout for room sensors, which issue #21 names) and give the reason in the pull request.
- Prefer the value of `last_seen` over the time Home Assistant recorded a report, if the rule can take it: a restart of Home Assistant, and Zigbee2MQTT's republish after it, write every entity again, so a sensor that died looks fresh for `sensor_stale` after every restart. That is today's behaviour too; say what you decided and why.
- A sensor entity that Home Assistant registered as disabled before this change stays disabled, because `enabled_by_default` applies only when an entity is first registered. Say how such an entity gets enabled without the owner doing it by hand (for example by `./cave apply`), and handle what follows from it: enabling an entity makes Home Assistant reload the MQTT integration about half a minute later, and during that reload every MQTT entity is unavailable, which window contacts, `window_unavailable_grace` and the problem sensors see. The change must not touch the Zigbee network key, the paired devices or anything else in Zigbee2MQTT's state. Test it.
- A sensor that stops sending still goes stale after `sensor_stale`, exactly as before. A thermostat's own entities, and FRITZ! devices, are not affected; say why.
- The strict expected failure for F4 is removed from the device tests, the case passes, and the device matrix shows no finding.
- From issue #13:
  - a window contact that is open and whose entity is then removed holds the pause for `window_unavailable_grace`, as an open contact that goes silent already does;
  - the three duplicate-command sequences listed there are either removed or shown, with the reason, to be unavoidable; each is covered by a test that asserts the exact commands sent;
  - a test for each of the three rules the issue lists as untested, each failing when its rule is broken.
- Concept section 5.4, `docs/devices.md`, `docs/pairing.md` and the matching point of `docs/hardware-acceptance.md` say what is now true. Issue #21's own suggestion to turn `last_seen` on in the template is out of date, as described above.

**Acceptance**

- A simulated SNZB-02P that sends identical values every hour for twelve hours keeps its room on the sensor's reading, and the feed continues. Without the change the same test fails.
- A simulated sensor that stops sending goes stale after `sensor_stale`.
- Breaking each new or newly tested rule fails a test; the pull request lists the breakages tried.
- The pipeline is green, including the device matrix without a finding and the end-to-end job.

**Paths:** `custom_components/cave_heating/`, `sim/`, `zigbee2mqtt/`, `compose.yaml`, `tests/cave_heating/`, `tests/sim/`, `tests/devices/`. Shared: `docs/concept.md` (section 5.4), `docs/devices.md` (the device tests and the SNZB-02P), `docs/pairing.md`, `docs/hardware-acceptance.md` (the point about a sensor in a steady room), and, only if enabling existing entities needs it, `ops/cave_ops/commands/apply.py` with its tests in `tests/ops/test_apply.py`.

---

## WP11 — Operations follow-ups and alerts without Home Assistant

**Goal.** The open items from the reviews of the operations commands are closed, the server neither fills its disk nor stops updating over time, and the owner hears about a stack that is down even when Home Assistant cannot tell them (issues #24 and #25, and the `demo` item of #16).

**Deliverables**

- Every item of issue #25. Each change of behaviour has a test that fails without it, and each item that only asks for a test gets one that fails when the code it guards is broken. The item about `runuser` and `HOME`, and what the issue's last paragraph lists as not verifiable in the pipeline (files owned by root, the systemd timers and the boot unit, Docker creating a missing bind-mount source, real power cuts), become a new section, "The server", in `docs/hardware-acceptance.md`: what to do on the real server, what to observe, and what to do with the answer. The two items that matter most in daily use:
  - container images of releases that are no longer needed are removed, so that the disk check does not start refusing updates after many releases. Only images of the repositories named in this project's Compose files are candidates. Of those, the images of the checked-out release and of the release a rollback would return to are kept, and nothing else on the host is touched: never `docker image prune -a`, never `docker system prune`. Nothing is removed while another command holds the lock, while an update is interrupted or a restore unfinished, or while the stack is not running;
  - when the newest release is remembered as failed, the newest release that is not is installed.
- An alert that does not depend on Home Assistant. Today "nothing is running" and "unhealthy" reach only the system journal while Home Assistant is down. Deliver:
  - a new variable in `.env` that names a URL. When it is set, a short text is sent to it with an HTTP POST, as a plain UTF-8 body with the title in a `Title` header. That is ntfy's format, which a self-hosted ntfy and most webhook receivers accept; other servers are not targeted. When the variable is unset, nothing leaves the server and the behaviour is as today. Standard library only. The URL may carry a token: it is never printed, logged or sent anywhere but to itself;
  - what the text contains: the server's name, the state of the stack and the command concerned. No room, no device and no reading, so that device data stays in the home (concept section 10). The guide says that a receiver on the home network keeps everything local and a public one does not;
  - a periodic health watch, a systemd timer that runs every five minutes as the service user, who may ask Docker. It alerts once when the stack has been unhealthy or stopped for fifteen minutes, and once when it is healthy again; both times are constants, named in the guide. It does not take the lock, because a nightly `update` that coincides with it would then refuse; it reads who holds it and stays quiet while a command is at work. An interrupted update and a restore that stopped half-way are incidents: that is when the owner is needed. A stack that is stopped on purpose is not: after `./cave down`, after a restore or undo with `--no-start`, and before the first `up`. `down` records nothing today, so this needs a record: `down` and the `--no-start` paths write it, and `up` clears it. What it has already alerted is remembered below `CAVE_DATA/.cave/`, in a place the service user may write;
  - the same channel for every outcome of `update`, `backup` and `restore` whose message is a warning (for example: rolled back, left unhealthy, nothing running, a restore that stopped half-way), in addition to the notification of concept section 4.5;
  - a send that fails or hangs never fails or delays the command beyond its timeout, and never changes its exit status.
- From issue #24: items 1 to 4, each with a test; items 5 and 6 as corrections of `docs/devices.md`. Item 7, that the check refuses every `climate.cave_*` name, stays as it is, as the issue decided. And `update` does not begin its switch while a thermostat is held by `device-check`; it says so and tries again on its next run.
- From issue #16: the path constants `demo` imports from the `apply` command move to a core module.
- `docs/operations.md`, `docs/devices.md` (the `device-check` section), `docs/install.md` (the new variable and the watch), `ops/README.md`.

A new variable and the fallback channel change contracts: concept sections 4.2 and 4.5 are updated in the same pull request, and `.env.example` and `init` learn the variable.

**Acceptance**

- The reviewers' failing tests named in issues #24 and #25 are in the suite under proper names and pass.
- Against a local HTTP endpoint in the tests: one alert per incident and one all-clear; none when the variable is unset; a hanging or refusing endpoint costs the command no more than its timeout and does not change its exit status.
- After a series of simulated releases, only the images of the running and the previous release remain among this project's images, an unrelated image is untouched, and nothing is removed while maintenance is unfinished or the stack is stopped.
- The watch: no alert for a stack stopped on purpose; one for an interrupted update; none while a command holds the lock; and a coinciding `update` is not refused because of it.
- The tests pass on Python 3.11 and 3.14, and the `provision-host dry run` job shows the new timer.

**Paths:** `ops/`, `scripts/`, `tests/ops/`, `docs/operations.md`, `ops/README.md`. Shared: `docs/concept.md` (sections 4.2 and 4.5), `.env.example`, `docs/devices.md` (the `device-check` section), `docs/install.md`, `docs/hardware-acceptance.md` (the new section only). If WP10 changes `ops/cave_ops/commands/apply.py`, whichever of the two merges second rebases.

---

## WP12 — Notification and dashboard follow-ups

**Goal.** Notifications and the dashboard have no known rough edges (issue #16, and the dashboard item of issue #24).

**Deliverables**

- A high-humidity notification no longer stands for ever once the room's reading is gone: it ends when the room has had no reading for an hour, and does not come back after a restart for a room that has no humidity sensor any more. `docs/dashboard-and-notifications.md` ("What notifies, and when") names that hour.
- The package tests allow a logged error only in the tests that provoke it, and only with the expected text.
- The intermittent failures of the package tests are not part of this package: they kept `main` red, so they are fixed ahead of it in a pull request of their own. The cause, reproduced in the review of this plan, is the tests' frozen clock: Home Assistant runs a time-pattern timer up to half a second after the minute, the test library fires only timers due within half a second of the frozen time, and a clock frozen in the last half-second before a minute boundary can therefore miss every other evaluation. If a package test still fails now and then when this package starts, that comes first; say what it raced with.
- `docs/dashboard-and-notifications.md` says that a first install pushes nothing to the phone for conditions that already exist.
- On the generated dashboard the row of a window contact reads as a window. Today it shows the name Home Assistant derives from the device class, "Wohnzimmer Fenster Door" for a window. The generator knows a contact only by its entity ID, so choose how the label is made (for example the device's name through what the frontend offers, or the room's name with "window" and a number when a room has several), say why, and say what a contact on a balcony door shows. Check every other generated row for the same kind of label.

**Acceptance**

- Each change has a test that fails without it.
- The screenshots of the browser check show the contact rows with the chosen label and no error card.

**Paths:** `homeassistant/packages/`, `tools/render_dashboard.py`, `tests/packages/`, `tests/tools/`, `docs/dashboard-and-notifications.md`. Something outside these paths that shows a defect found here is reported in the pull request and in an issue, not changed.

---

## WP16 — Pipeline diet

**Goal.** A pipeline run costs clearly less than it does now, and checks exactly what it checked before.

**Background.** In November 2026 the pipeline used more than the 2,000 Actions minutes a private repository gets for free. A run billed about 21 minutes, 22 on `main`: GitHub bills every job rounded up to the minute, five jobs take seconds, and the test job had grown to nearly seven minutes. The repository is public since 23 November 2026, so runs on GitHub's runners are free: the diet now buys time, not money.

**Deliverables**

- Fewer, fuller jobs: checks that take seconds share a job with others instead of each billing a minute. What is checked, and that a failing check fails the pipeline, does not change.
- A faster test job, for example by running the tests in parallel, with the same tests and the same coverage report.
- Nothing downloaded twice that can be cached: the browser of the dashboard check, tool and package caches.
- A change that touches only documents does not start the stack, the simulator or the end-to-end checks; the document check still runs. A push to `main` always runs everything, so that every release has passed the whole pipeline.
- `ci-ok` stays the one check that says a commit is good, and it fails when any check it stands for failed or was cancelled. A check that was skipped on purpose under the rule above does not fail it.
- `CLAUDE.md` and the "Shared files" section of this document describe the pipeline as it is afterwards.

**Acceptance**

- A table in the pull request with the billed minutes per job of a run before and after, taken from GitHub's own job data, for a pull request that changes code and for one that changes only a document. The run for a code change bills at most 14 minutes.
- For every check the pipeline made before, the pull request says where it runs now. Each is shown to still fail the pipeline: by a deliberately failing change for each job that was restructured, in as few pipeline runs as possible, and by the workflow's logic for the rest.
- A run on `main` still ends with a release.

**Paths:** `.github/workflows/`, `Makefile`, `pyproject.toml` and `uv.lock` (only for what the faster test job needs), `CLAUDE.md`, the "Shared files" section of `docs/work-packages.md`.

---

## WP17 — Server rehearsal

**Goal.** What the reviews of the operations commands could not verify without root, systemd and a real Docker is verified on a real Debian machine before the owner installs.

**Where it runs.** GitHub's runners are Ubuntu, the provisioning script accepts only Debian 13 and Raspberry Pi OS 64-bit (which is Debian 13 too), on purpose, and a runner cannot reboot. So the rehearsal starts a Debian 13 virtual machine on the runner (QEMU with KVM, from Debian's official cloud image, whose published checksum is verified) and does everything inside it over SSH. The provisioning script's check of the operating system is never switched off, and no check of any command is weakened for the rehearsal. Before anything else is built, the first step shows that the runner offers KVM; without it the rehearsal is not feasible, and the work package says so and stops. Raspberry Pi OS is not covered and stays for the owner's server.

**Deliverables**

- A rehearsal, as a workflow of its own that the ordinary pipeline does not call: it starts on demand, once a week, on a push to `main` that changes the operations commands or the provisioning, and on a pull request that changes the rehearsal itself. It uses the `pull_request` event only, never `pull_request_target`, and no secrets.
- In the virtual machine it provisions the host with the provisioning script for real, installs from a local Git remote that carries releases, and then goes through what an owner does and what happens to a server: `init`, `check`, `up`, `bootstrap`, `apply`; a backup by its systemd unit; an update to a newer release; an update to a release that does not become healthy, and its way back; a restore onto the same state directory and onto a new one; `restore --undo`; a reboot of the machine, after which the stack runs again and the recovery unit has done its part; the machine switched off hard in the middle of an update's switch and started again, after which the update is finished or rolled back and nothing is left half-done; `down`, `up`; and the watch with an alert receiver in the machine: the stack is made unhealthy and left so, in real time, until the alert arrives after its fifteen minutes, and the all-clear after the stack is healthy again.
- After each step it asserts what `docs/operations.md` promises: who owns which file, that the service user can still `apply` after root has run, what `cave status` says, which timers are enabled, which containers run, which images remain, what the receiver got.
- It answers the points of section 6 of `docs/hardware-acceptance.md` that a virtual machine can answer, among them what Docker really prints when images are listed with digests, that Docker refuses to remove an image a stopped container uses, Git run for the service user by root, the timers and the boot order, and a power cut as far as a hard switch-off shows it. That section then says for each point whether the rehearsal covers it or whether it stays for the owner's server.
- A time budget: the whole rehearsal finishes within an hour, the job has a timeout, and the log says how long each part took.
- A step whose failure is a known finding is named in one list, with its issue. The summary reports it as a finding, the job still fails for every other failed step, and a finding that starts to pass fails the job too, as in the device tests. No step is allowed to fail silently.
- Defects the rehearsal finds in the operations commands are fixed in the same pull request when the fix is small, each with a test in the ordinary suite; otherwise they become issues and known findings.
- The rehearsal is documented where the operations commands are: what it proves, how to start it, how long it takes.

**Acceptance**

- The rehearsal has run green on the pull request, and its log shows each step and each assertion by name.
- It fails when it should: shown for three assertions chosen from different steps.
- A table of the points of section 6 with "rehearsal" or "owner's server" for each, and the evidence for the first kind.

**Paths:** a new workflow under `.github/workflows/` and its scripts under `tests/`, `docs/operations.md`, `docs/hardware-acceptance.md` (section 6), and in `ops/` and `scripts/` only the fixes of what it finds.

---

## WP18 — A home with FRITZ! thermostats only

**Goal.** An owner who has a FRITZ!Box and FRITZ! thermostats, and nothing else, gets from the install to heated rooms on a path that the pipeline has run and that the guides describe without a detour through Zigbee.

**Background.** On 28 November 2026 the owner bought three FRITZ!Smart Thermo 302 for a FRITZ!Box 6660 Cable: no coordinator, no room sensor, no window contact. Zigbee2MQTT runs only with the `zigbee` profile, so such a home starts today, and a room may consist of one thermostat. But everything about FRITZ! was built and tested as one room among Zigbee rooms: the demo home's FRITZ! room has a Zigbee room sensor, the device tests run one room at a time, and the guides are written for a Zigbee home in which a FRITZ! thermostat is the exception. Three things follow for such a home:

- With a FRITZ!Box in `.env`, `bootstrap` sets up FRITZ!SmartHome and then FRITZ!Box Tools, which this system uses for presence only. `tests/bootstrap/test_bootstrap_tool.py` runs both of Home Assistant's real config flows, with the client libraries replaced, so the forms are proven; what has never been met is a real TR-064 (the fake FRITZ!Box has none, and the demo leaves FRITZ!Box Tools out). On a real box a failure of its setup ends `bootstrap` before the rooms' schedules are created and before the integrations that onboarding added are removed.
- `ensure_fritz` takes any entry that exists for set up. An entry whose flow succeeded but which did not load stays in Home Assistant, and every later run reports it as set up and succeeds, for FRITZ!SmartHome as for FRITZ!Box Tools.
- The thermostat's own window detection is this home's only window pause. The device tests cover it for one room, and `docs/hardware-acceptance.md` (point 1.2) tells the owner to switch it off because "the room's window contact does the job anyway", which is false here.

**Deliverables**

- **The home in the tests.** A home of three rooms, each with one FRITZ!Smart Thermo 302 and nothing else, on one fake FRITZ!Box, with Home Assistant's real FRITZ!SmartHome integration and no Zigbee device at all. Its `heating.yaml` is the example for such a home in the pairing guide; the document check, and no other test, keeps the two the same. Tests placed in `tests/devices/` are registered in `tests/devices/capabilities.py`, as the device matrix demands; a test of the home rather than of a device may live in a directory of its own that uses the same rig, outside the matrix. The pull request says which was chosen. Against the home:
  - it starts, every room reaches its target and reports no problem, and the commands the box received are asserted exactly, so that a start sends no more than it must;
  - the schedule, away and coming home, boost, a room switched off and on again, the home mode `off` and back, and a dial turned at one thermostat, which changes that room and no other;
  - one thermostat's own window detection, in both ways the fake box can report it: the other rooms are not touched, and the commands are those the single-room test asserts today;
  - the box restarting, as after a FRITZ!OS update. The fake box cannot do that today: it can only mark one thermostat as not present, and its server always answers and never forgets a session. It gains a state in which it is down (requests fail as they do against a box that is restarting, and sessions are lost), switched through the runtime and the control API as the other behaviours are, with the integration's behaviour at the pinned version read first and cited as `sim/README.md` does. The test asserts what the rooms and their problem sensors say meanwhile, and that afterwards each thermostat is brought in line with the fewest commands;
  - each room shows its thermostat's own reading as its temperature, and neither the room nor its problem sensor says that a sensor or a window contact is missing;
  - with the notification package on the same home: nothing needs attention while all is well, and a low battery and a thermostat that stays unavailable are reported, with the entities the real integration creates for a thermostat.
- **The dashboard of such a room in a browser.** That first-run setup creates the schedule of a room with one thermostat, and that the generator accepts a minimal room, is tested already (`tests/e2e/test_first_run.py` with `tests/e2e/first_run_heating.yaml`, `tests/tools/test_render_dashboard.py`). New is the browser check: the card of a room that has a FRITZ! thermostat and nothing else shows no error card. One such room added to the demo home is enough; a second stack is not asked for. Every room has `binary_sensor.cave_<room>_window_open`, and the dashboard shows it for every room; in a room without contacts it can never change. The generator leaves that row out for such a room, with a test, and the pull request says what else on the card stands for something the room does not have. The pull request also says what the end-to-end job takes before and after.
- **First-run setup and the two FRITZ! integrations.**
  - Heating does not need FRITZ!Box Tools. When its setup fails, for whatever reason (TR-064 switched off in the box, the user lacking the permission, a flow that differs from what `bootstrap` expects, an entry that does not load), `bootstrap` does everything else and exits with status 0. Its closing line, and the last line the `cave` command prints after it, say that presence from the FRITZ!Box is not set up, why, where the guide says what to change in the box, and that the next run looks again; such a run never ends with "nothing to change". A flow it began is not left open in Home Assistant.
  - A failure of FRITZ!SmartHome stays an error, because the thermostats depend on it, but it no longer costs the steps that do not: they are done first or all the same, and the exit status is non-zero. Its message names what to check in the box (the address, the user, the Smart Home permission) besides Home Assistant's own error.
  - An entry that exists is looked at on every run, not taken for set up: one that is not loaded is waited for as a new one is, and if it stays so, it is reported as above, a warning for FRITZ!Box Tools and an error for FRITZ!SmartHome. `bootstrap` removes no entry, because the owner may have made it.
  - Concept section 8 says, without a condition, that `bootstrap` sets up the FRITZ! integrations. That is not one of the contract sections, so the concept is not edited and the pull request describes the difference. A fake TR-064 is not part of this package: presence stays on the hardware acceptance checklist.
- **The guides, for this owner.** Each says what is true for a home without Zigbee, where a reader looks for it:
  - `README.md` and `docs/hardware.md`: what to buy for a home with FRITZ! thermostats only, what such a home does without (regulation on a room sensor, humidity warnings, the window pause from a contact), and what each of these would take later; for a FRITZ! room sensor and window contact that is work package 19, and the guide claims nothing about them that is not sourced;
  - `docs/install.md`: which steps such an owner skips, and that the FRITZ!Box user comes before `bootstrap`;
  - `docs/pairing.md`: the order of the steps for such a home; the example `heating.yaml` of three rooms; the sentence about starting a registration from the box's own pages, which is hedged today: the owner's FRITZ!Box 6660 Cable shows the button "FRITZ!Smart-Home-Gerät anmelden" under Smart Home, Geräte und Gruppen (seen on 28 November 2026; say only what was seen, the buttons stay the documented way); what the room's temperature is without a room sensor, and the box's own correction for a thermostat that measures next to the radiator (an offset in the thermostat's profile; AVM's knowledge base article 3422, "Am FRITZ!-Heizkörperregler gemessene Temperatur anpassen", whose labels are to be read at the source), with what the controller makes of a changed measurement (concept section 5.5) shown by a test or by the rule it follows from;
  - the window pause of such a home, in `docs/pairing.md` and in point 1.2 of `docs/hardware-acceptance.md`: the thermostat's own detection stays on and is all there is, so the advice to switch it off holds only for a room with a contact, and the guide says what is left when the detection has to go. The guide also says that the integration's "Open window detected" sensor does not belong under `windows:`, and a test shows what a room does when it is listed there all the same, so that the reason given is true;
  - `docs/dashboard-and-notifications.md`: what such a home is and is not notified about;
  - `docs/hardware-acceptance.md`: the list for such a home, in the order of the first day: which points apply, which do not, and what the owner writes down.
- `sim/README.md`, for the fake box's new state and, if the demo home changes, its entity IDs, with the tests that pin them.

**Acceptance**

- Each test of the first deliverable fails when the rule it stands for is broken; the pull request lists the breakages tried.
- A test in which the setup of FRITZ!Box Tools fails: the schedules exist afterwards and the onboarding integrations are gone, the output names what is missing and does not say "nothing to change", the exit status is 0, no flow is left open, and a second run looks again. A test in which an entry of each integration exists but does not load: a warning and status 0 for FRITZ!Box Tools, an error for FRITZ!SmartHome, on the first run and on the second. A test in which FRITZ!SmartHome fails: the schedules exist all the same and the exit status is non-zero. Without the change each of them fails.
- The fake box's down state is tested in `tests/sim/` against what the integration's client library does, not only through Home Assistant.
- The screenshots of the browser check show the card of a room that has a FRITZ! thermostat and nothing else, without a window row.
- The pipeline is green, with the device matrix and the end-to-end job, and so is the server rehearsal, which runs because `tools/` changes.

**Paths:** `tools/bootstrap.py`, `tools/render_dashboard.py`, `ops/cave_ops/commands/bootstrap.py`, `sim/cave_sim/` (the fake FRITZ!Box, and the runtime and control API for its new state), `sim/demo/`, `tests/devices/` or a new directory for the home's tests, `tests/sim/`, `tests/demo/`, `tests/e2e/`, `tests/bootstrap/`, `tests/ops/test_bootstrap.py`, `tests/packages/`, `tests/tools/`, `tests/docs/`. Shared: `README.md`, `docs/hardware.md`, `docs/install.md`, `docs/pairing.md`, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md`, `docs/phone-and-remote.md` (only what it says about `bootstrap` and FRITZ!Box Tools), `sim/README.md`, and `Makefile` and `pyproject.toml` only if a new test directory needs an entry. A defect this home shows in the controller or the notification package is fixed in the same pull request when the fix is small, with a test; otherwise it becomes an issue and a strict expected failure.

---

## WP20 — The system on ARM64

**Goal.** What the guides promise for a Raspberry Pi is shown on ARM64 before the owner installs on one: the images exist and start, first-run setup and the demo work, and the provisioning finds its packages.

**Background.** `docs/hardware.md` calls a Raspberry Pi 4 or 5 that the owner already has "fine to start on", and says that all images the system uses exist for x86-64 and ARM64. Nothing has ever run on ARM64: every job of the pipeline and the server rehearsal run on `ubuntu-24.04`, which is x86-64. What can differ by processor: an image without an ARM64 build (Dependabot moves the image versions every week), the simulator image that is built here from `sim/Dockerfile` with the packages in `uv.lock`, the browser of the dashboard check, how long Home Assistant takes to start, and the packages `scripts/provision-host.sh` installs from Docker's repository for the processor `dpkg` reports. What cannot differ is the Python and YAML of this repository, which is the same on both.

**Where it runs.** On GitHub's ARM64 runner, `ubuntu-24.04-arm`, a standard runner and as such free of charge for a public repository (GitHub's reference for its hosted runners, read on 28 November 2026). It has Docker, Compose and Buildx. It has no KVM (`actions/runner-images` issue 14062, closed as not planned on 20 August 2026), so the server rehearsal stays on x86-64 and is not part of this package; emulating an ARM64 machine on an x86-64 runner is not asked for either, it would take hours. A first step of the run still records what the runner offers, `/dev/kvm` included, so that a change shows.

**Deliverables**

- The checks that need containers, on ARM64: the stack check, the simulator check, first-run setup, the dashboard in a browser and the scenarios on the demo, which is what the job in `e2e.yml` runs, unchanged in what it asserts. The same steps run on both processors from one definition, through an input of `e2e.yml` that names the runner; they are not copied.
- Every container the run starts is asserted to run an image of the runner's own processor, by a step that fails the run otherwise. A line in the log is not enough: Docker can pull an image built for another processor with only a warning, and may even run it emulated.
- Failures of the test machine are kept apart from failures of the system. The job installs the whole development group (`make setup`), Home Assistant included; a development-only package without an ARM64 build says nothing about an owner's server. Such a case, and any check that cannot run on ARM64, is named in one list with its reason, the summary reports it, and the checks that do not need it still run. None is skipped silently.
- When it runs, written into the workflow as explicit paths, as `server-rehearsal.yml` does:
  - on demand and once a week;
  - on every push to `main`, so that each release has an ARM64 result;
  - on a pull request that changes what can differ by processor or what the run itself is: `compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile` and its ignore file, `uv.lock`, `pyproject.toml`, `.github/workflows/e2e.yml`, the new workflow, `.github/actions/**` and `tests/e2e/**`. That includes Dependabot's weekly pull requests for image versions, which is when an image without an ARM64 build would arrive. A pull request that changes only this repository's Python or YAML elsewhere does not start it: the x86-64 run decides that, and the push to `main` runs ARM64 afterwards.
  - A newer commit of a pull request cancels the run of the one before; every other run completes.
  - It is not part of `ci-ok`, as the server rehearsal is not: when it ran on a pull request, it has to be green before the merge, and `CLAUDE.md` says so. Only the `pull_request` event, never `pull_request_target`, and no secrets.
- The provisioning on ARM64, as far as it can be shown without a server: that every package `scripts/provision-host.sh` would install exists for Debian 13 on ARM64 in the repositories it sets up, and that its dry run on the ARM64 runner names the ARM64 repository. The script's check of the operating system is not switched off.
- What the run measures and the guide then says: how long Home Assistant takes to become healthy on the ARM64 runner next to the x86-64 one, with the note that a runner is not a Raspberry Pi. If a start period or timeout in `compose.yaml` or the `cave` command turns out to be too short there, that is a finding: fixed in the same pull request when the fix is a number, with the measurement in the pull request; otherwise an issue.
- The guides say what is now proven and what is not: `docs/hardware.md` (the sentence about the images), `docs/install.md`, `docs/operations.md` (next to where the server rehearsal is described: what the ARM64 run proves, how to start it, how long it takes) and section 6 of `docs/hardware-acceptance.md`: per point, whether ARM64 is covered by a run or stays for the owner's Raspberry Pi. Raspberry Pi OS itself, its boot, an SD card, the Pi's speed and everything the server rehearsal shows only on x86-64 stay for the owner's server.

**Acceptance**

- A run on the pull request is green on ARM64, with the assertion of the containers' processor in its log.
- It fails when it should, shown twice, with the failed runs linked: an image pinned to the digest of its x86-64 build alone, which the processor assertion (or the pull) refuses; and one assertion of the end-to-end check broken on purpose.
- The ordinary pipeline is unchanged in what it checks and in its billed minutes on a pull request that does not start the ARM64 run; the pull request shows the job data of a run before and after.
- The pull request has a table: each check, whether it ran on ARM64, and the time it took on each processor.

**Paths:** `.github/workflows/` (a new workflow, and `e2e.yml` only for what lets one definition run on both runners), `.github/actions/`, `tests/e2e/` (only where a script or test assumes x86-64), `compose.yaml` and `ops/` (only a start period or timeout that a measurement shows to be too short), `scripts/provision-host.sh` (only a defect found), `CLAUDE.md`, the "Shared files" section of this document, `docs/hardware.md`, `docs/install.md`, `docs/operations.md`, `docs/hardware-acceptance.md` (section 6).

---

## WP21 — A simulated Shelly and garage door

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

---

## WP22 — The garage door

**Goal.** The system shows the garage door, opens it on command, closes it where concept section 13 allows that, and opens it by itself on arrival, under the rules of that section and nothing else (requirement R10).

**Background.** This is the first thing in the system that moves something a person or a car can stand under, and the first that acts on a phone's whereabouts. Every rule of concept section 13.3 is therefore a safety rule: a test for each, the impulses counted exactly, and no rule left to a setting of the device alone. The owner does not know yet whether the door has a light barrier, so the case without one (G9) is the one that will run first.

**Deliverables**

- **The logic**, as a custom integration of its own, `cave_garage`, next to `cave_heating` under `custom_components/` (not part of `cave_heating`, which stays about heating): the cover entity, the switch for arrival opening with its own storage (concept section 13.4), the problem sensor and the way a person clears it, rules G1 to G9 and every clause of the arrival rule, including what concept section 13.4 leaves to this work package: when a condition counts as current. What has to outlast a restart is stored: the switch, a standing problem, and when the door left closed (G8). Unit tests with simulated time, one or more for every rule and every clause.
- **Its configuration** (concept section 13.5): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: no condition entity for the arrival rule; without a light barrier, an arrival entity or a phone at home that is not of the two kinds G9 allows, a missing phone at home, and arrival opening without the owner's acceptance. An applied copy as for `heating.yaml`. `cave update` checks the applied copy against a new release before it stops anything, as it does for `heating.yaml` in `ops/cave_ops/commands/update.py`; a home without a garage door has no such copy, and then there is nothing to check and the update goes on. The update's advice for a refused copy, which names `heating.yaml` today, names the right file, and `docs/operations.md` says what the owner does then. A home that configures no garage door has nothing of it. The pull request writes the file, its keys, the entity IDs and the services into concept section 13.5, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While a garage door is configured, `cave_garage` is part of "Healthy" (concept section 4.5) as `cave_heating` is, so that an update whose integration does not load is rolled back. The door's file, its applied copy and its validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says. The switch's stored value is not in what `cave backup` archives, or is removed by `cave restore`, whichever is the smaller change; the pull request says which and shows that after a restore the switch is off.
- **The card** on the dashboard, generated by `apply`: the door's state; opening behind a confirmation, with the sentence that it is for a person who sees the door; closing only with a light barrier in the configuration; the switch for arrival opening; the problem sensor and how to clear it. No card without a configured door.
- **The notifications** of G8, through `script.cave_notify`, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** of the configuration, the entities and the rules where a user would look: the integration's own README, as `cave_heating` has one. Every green `main` is released to the owner's server, so this ships before the owner's guide of work package 23: the README says at its top that the real door is not connected before that guide exists, and nothing of the garage door exists on a server without a configuration.
- **Device tests** with the integration on top of Home Assistant's real Shelly integration and the simulated device of work package 21: every rule again, and what only the device can show: each wrong setting of the Shelly (G7), the device unreachable and back, a command as the connection drops, power lost and back, the remote used behind the system's back, the locked door, and each wrong contact (wire broken, stuck at closed, magnet shifted), with what the door did and that the system stopped after it (G2). And G9 without a light barrier, which is how the owner's home starts and which the demo does not show: an arrival and a phone at home from a tracker whose source is the router, a command refused while no named phone is at home, a person entity and a location tracker refused, closing not offered.
- **End to end** on the demo, whose home gets the garage door's configuration, with a comment in it that its light barrier belongs to the simulated door and is no example for a real home: opening through Home Assistant; the arrival rule opens once and not twice; Home Assistant restarted with the door closed and with it open, and the simulated device received no impulse (G6); the browser check shows the card.

**Acceptance**

- For every rule G1 to G9 and every clause of the arrival rule, a test that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried.
- Every test in which an impulse could be sent asserts exactly how many were sent: at the entity that stands for the relay in unit tests, at the simulated device in device and end-to-end tests.
- A home without a configured garage door has no entity, card or notification of it, shown by a test.
- G6 is shown in-process and end to end for a restart. For an update, a rollback and a restore the pull request says, by what they do to Home Assistant, why the restart tests cover them, or adds what is missing.
- The pipeline is green with the device matrix, the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration `cave_garage` under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `ops/cave_ops/commands/backup.py` or `restore.py` (only for the switch's stored value), `sim/demo/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/devices/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the door's file, its validator and "Healthy"; sections 13.4 and 13.5 where they leave something to this work package, and what else of section 13 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/demo.md`, `docs/operations.md` (only the update's refusal), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about the second integration.

---

## WP23 — The garage door's guide and checklist

**Goal.** The owner gets from the parts on the table to a door that opens on arrival, in an order in which no step can move the door by surprise, and has checked on the real door what the tests could only simulate.

**Background.** The hardware statements in concept section 13.1 are the owner's research and unconfirmed. This work package is where each is read at its source. Its reader will have the opener's cover off and a wire in the hand, so what it says has to be right or marked as not known.

**Deliverables**

- **The guide**, a document of its own in `docs/` for the garage door, in the order the owner works:
  1. What to buy, and how to tell whether the door has a light barrier, with what follows from the answer (G9).
  2. Check the Wi-Fi in the garage.
  3. Set the Shelly up on the table, before it touches the opener: Wi-Fi, firmware, cloud off, the password, and every setting of G7, each with where it is in the Shelly's own pages and why it matters; then try on the table that the relay does not follow the input and stays off when power returns.
  4. Pull the opener's plug and wire it: which terminals, which polarity, what the output can deliver against what the Shelly draws, each with its source in Hörmann's manual for the series and Shelly's documentation, or marked as not confirmed.
  5. Mount the contact so that it fails to the safe side, with what a steel door means for a reed contact.
  6. Add the device in Home Assistant; describe the door and apply.
  7. Do the checklist.
  8. Set up the phone for the arrival rule: each documented arrival entity (the FRITZ!Box's tracker needs FRITZ!Box Tools, which first-run setup may have left out), the helper the phone app's Wi-Fi connection needs, the sensor for the car connection, the phone that counts as at home for a command, and what each depends on.
  9. Only then switch arrival opening on.
- What Hörmann's documentation says about operating the door without sight of it, quoted with its source, next to G3 and G9. What the applicable standard requires is named only as far as a source that was read supports it.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real door: the Shelly's settings tried on the table; the voltage at the opener's terminal with the Shelly connected; the device's real answers recorded for the simulator; power cut and return with the door closed; the contact's two states and a pulled wire; the time Home Assistant needs to see a change; each rule once on the real door, among them a locked door and the opener's force limit against an obstacle as its manual describes the test; whether the phone reports the car connection in time when it joins the Wi-Fi, on a round trip and on a walk home without the car; where the phone joins the Wi-Fi compared with where the door comes into view; a drive past the house and a short stop in front of it; whether the FRITZ!Box shows a phone that is connected through the VPN as at home; and the arrival rule tried with arrival opening on while someone stands at the door.
- `README.md`, `docs/install.md` (that the garage door is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about the door), `docs/operations.md` (that an update, a rollback and a restore send no impulse and leave arrival opening off after a restore, and that the backup contains the door's configuration).

**Acceptance**

- Every statement about the opener and the Shelly in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The order of the guide is shown to be safe: for each step, the pull request says what could move the door at that point and why it does not.

**Paths:** the new guide for the garage door in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 22's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.

---

## WP24 — A simulated PortaSplit

**Goal.** Home Assistant's own Midea integration talks to a simulated Midea PortaSplit on the local network, so that everything work package 25 builds is tested before it reaches the real unit (concept sections 8 and 14, requirements R3 and R7).

**Background.** The owner's PortaSplit is to be controlled through Home Assistant's own "Midea" integration (concept section 14.1). At the pinned Home Assistant 2026.10.4 it requires `midea-local==12.2.0`, which the development environment does not install, for the same reason as `paho-mqtt`, `pyfritzhome` and `aioshelly`. The client finds a unit by a UDP message to ports 6445 and 20086 of the address it is given, then keeps one TCP connection to port 6444: a handshake with the unit's token (protocol version 3), messages encrypted with its key, a capability query that decides which modes and entities Home Assistant shows, a status query every 30 seconds, a heartbeat every 10, changes the unit pushes, and a reconnect with a back-off from 5 seconds to 10 minutes. The integration's config flow takes the token and key typed in without contacting any cloud, which is how the tests and the demo set it up. No real PortaSplit's messages have been recorded: what it sends is known from `midea-local`'s source and from reports (concept section 16).

**Deliverables**

- `midea-local` in the `dev` group at exactly the version Home Assistant requires, checked by `make versions` as the other client libraries are, and excluded from Dependabot like them.
- **The simulated PortaSplit**, in `sim/`: the discovery answer, the version 3 handshake with a token and key of the demo's own, the encryption, and the air conditioner's messages that `midea-local` at the pinned version sends and parses: capabilities, status, set, the new-protocol properties among them the outdoor unit's silent mode, and the pushed changes. Its capabilities are those reported for a PortaSplit (concept section 14.1: modes off, auto, cool, dry, heat and fan only, 16 to 30 °C, the fan modes, swing, the presets), and a variant without heat stands for the PortaSplit Cool. Transcribed from `midea-local`'s source, each message cited in `sim/README.md` as for the other simulators, with what is taken from documentation, what from reports and what is assumed, and with the known differences. A unit with a wrong token or key refuses the handshake as a real one does. The simulator does its own encryption with `cryptography`, which Home Assistant pins exactly and which therefore fits the `sim` dependency group; it imports nothing from `midealocal`, so that client and simulator agree because both follow the protocol, not by construction.
- **The unit model** behind it: its own regulation (in cool, the compressor runs while its own reading is above its target and stops below it, the fan keeps running); the compressor's protection, which delays a start for up to three minutes after a stop; what it does with a target it is sent: kept, rounded up to a whole degree as core issue 194444 reports, or clamped, configurable; ECO raising a target below 24 °C to 24 °C and sleep shifting it, as the manual describes; and the room model of section 8 extended so that cooling lowers the room's temperature and the outdoor temperature raises it, with the unit's own reading near the floor allowed to differ from the room's.
- **What can go wrong**, through the control API: a change at the remote, the panel or the app, which reaches the system only as a pushed report; the water tank full, after which the unit stops (what it reports then is not known, so the report is configurable and listed as open); power lost and back, with what the unit does after it (off, or as before: configurable, open); the Wi-Fi lost and back, both silently (no answer, the connection left open, which the client notices only after about two minutes) and with a refused connection, including the hourly drop of a unit whose internet access is blocked; capabilities that omit modes, as Midea AC LAN issue 1008 reports for a PortaSplit; the connection closed by the unit and new ones refused for a while, as Midea Smart AC's README describes; commands that arrive in quick succession and are lost, as core issue 195799 reports, switchable, so that work package 25 can show rule C10.
- **The demo** gains a PortaSplit and the first-run tool a step that sets up the Midea integration through its manual flow with the simulator's ID, address, port, token and key, switched on by a setting that only `cave demo` passes, as for the Shelly in work package 21. The client takes the unit's address from the sender of the discovery reply and the manual flow accepts exactly one reply from exactly that address, so in the demo the reply has to come back from 127.0.0.1 through Docker's UDP port publishing; the end-to-end job proves that first, before anything else of this package is built on it. `.env` and a real home's first-run setup do not change: the owner adds the unit in Home Assistant's UI, as work package 26's guide describes. The simulator's ports in `compose.sim.yaml` (the discovery port 6445/UDP, which the client does not let one change, and a TCP port) change the simulator's row in concept section 4.1, which this package updates as a contract change.
- **Tests.**
  - In `tests/sim/`: the real `midea-local` client against the simulated unit: discovery, connect and handshake, a wrong key refused, capabilities, status, set, a pushed change, and a reconnect after the unit dropped.
  - Device tests through Home Assistant's real Midea integration, in-process: the manual config flow with token and key, and that it contacts nothing but the simulated unit; which entities appear for a PortaSplit and for a PortaSplit Cool, with their IDs recorded, because work package 25's validator and work package 26's guide rely on them; the climate entity's modes, range and step; a command and its report; a change at the remote reaching Home Assistant and within what time; the unit unreachable and back, and the time until Home Assistant sees it again after a short and after a long outage; a restart of Home Assistant with the unit cooling. The unit is in the device matrix with its own capabilities. Replacing `midea-local` by a mock is not a device test. The library runs a thread per unit and discovery needs the fixed UDP port 6445; if the test library's check for lingering threads or the parallel test workers stand in the way, the pull request says what stood in the way and how it was solved.
  - End to end: the demo's first run sets the unit up, and a command sent through Home Assistant changes the simulated unit, and the room model follows. The pull request says what the job takes before and after.
- `sim/README.md`, `docs/devices.md`, `docs/demo.md`, and a point in `docs/hardware-acceptance.md` for recording the real unit's messages, so that the simulator can be corrected from them.

**Acceptance**

- Each behaviour of the simulated unit and of the unit model has a test that fails when the behaviour is broken; the pull request lists the breakages tried.
- The device matrix shows the PortaSplit without a finding, or with findings that are named, each with an issue.
- The pipeline is green with the end-to-end job, and so are the ARM64 run, which starts because `uv.lock` and the simulator's Compose file change, and the server rehearsal, which starts because `tools/` and `ops/` change.

**Paths:** `sim/`, `compose.sim.yaml`, `tests/sim/`, `tests/devices/`, `tests/demo/`, `tests/e2e/`, `tools/bootstrap.py` and `ops/cave_ops/commands/demo.py` (only the step for the demo and its setting) with `tests/bootstrap/` and `tests/ops/`, `ops/cave_ops/versioncheck.py` with its tests, `.github/dependabot.yml`, `pyproject.toml`, `uv.lock`. Shared: `docs/concept.md` (the simulator's row in section 4.1), `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/hardware-acceptance.md` (the one new point).

---

## WP25 — Cooling

**Goal.** The system cools a room with the PortaSplit by its temperature, on a schedule and only while someone is home, under the rules of concept section 14 and nothing else (requirement R11).

**Background.** The heating's controller is the most carefully tested part of the system, and cooling must not change it. Cooling therefore reads the heating's contracts that concept section 14.4 lists and is otherwise separate. Its rules are about a compressor, a person who changes the unit with a remote that the system cannot see, and an interlock with the radiators: each gets a test, and every command to the unit is counted.

**Deliverables**

- **The logic**, as a custom integration of its own, `cave_cooling`, next to `cave_heating` under `custom_components/`: per cooled room the entities of concept section 14.5, rules C1 to C12, and what has to outlast a restart (each room's override, the times of the last start and stop, the start delay, the target). The decisions are a pure module without Home Assistant imports, as in `cave_heating`, with unit tests in simulated time, one or more for every rule and every clause of a rule. Where the heating's controller already solves the same problem (confirmation of a command, telling a hand change from a late report, the command budget), the pull request says whether it shares that code or copies the rule, and why; the heating's behaviour does not change either way, shown by its tests passing unchanged.
- **Its configuration** (concept section 14.5): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: a unit entity that is not a climate entity, a heating room that `heating.yaml` does not have, two rooms with one unit, a timing value out of range. An applied copy as for `heating.yaml`, checked by `cave update` against a new release before it stops anything; a home without cooling has no copy and nothing to check. The pull request writes the file, its keys, the entity IDs, the reasons and the services into concept section 14.5, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While a cooled room is configured, `cave_cooling` is part of "Healthy" (concept section 4.5) as `cave_heating` is, so that an update whose integration does not load is rolled back. The cooling's file, its applied copy and its validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says.
- **The card** on the dashboard, generated by `apply`: per cooled room the deciding temperature and where it comes from, the cooling target, whether the unit cools and the reason, the room's off switch, the resume button and the problem sensor. No card without a cooled room.
- **The notifications** of C12, through `script.cave_notify`, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** of the configuration, the entities and the rules in the integration's own README. It says at its top that the real unit is added after work package 26's guide exists.
- **Device tests** with the integration on top of Home Assistant's real Midea integration and the simulated unit of work package 24: every rule again, and what only the device can show: C1 against the heating's real entities (the home mode `off` and back, a room switched off, a heating room in `auto`); a change at the remote, a change of fan mode at the remote, which starts no override; the unit stopping by itself with a full tank; power lost and back with both behaviours of the unit; the Wi-Fi lost for a minute and for an hour; commands in quick succession that the unit loses, which C10 must not send; the protection delay after a stop; quiet hours on a unit with and without the outdoor unit's silent switch; a unit that rounds a half degree up or clamps the target, which counts as confirmed and starts neither an override nor a resend (C10); ECO and sleep switched on at the remote, after which the system sends no target (C4); a heating room whose thermostat is still `pending` after the home mode went `off`, one whose off command is still in the heating's `debounce`, and one whose off command the heating's command budget holds back, each of which keeps the room from cooling until the thermostat's own entity reports off (C1); a thermostat that is `blocked` or `unavailable` in summer, with the notification naming it; a unit whose climate entity stops offering `cool`; the room sensor going stale and the unit's reading taking over.
- **End to end** on the demo, whose home gets a cooled room: cooling starts and ends with the room model, the schedule and quiet hours, presence away and back, the heating's home mode switched to `auto` stopping the cooling, a change at the remote held as an override, Home Assistant restarted with the unit cooling and nothing sent to it; the browser check shows the card.

**Acceptance**

- For every rule C1 to C12, a test that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among the breakages: C1 reading only the `thermostats` attribute, which the debounce and the budget tests must catch.
- Every test in which a command could be sent asserts exactly which commands were sent: at the unit's entity in unit tests, at the simulated unit in device and end-to-end tests.
- A home without cooling has no entity, card or notification of it, shown by a test, and the heating's tests pass unchanged.
- C11 is shown in-process and end to end for a restart. For an update, a rollback and a restore the pull request says, by what they do to Home Assistant, why the restart tests cover them, or adds what is missing.
- The pipeline is green with the device matrix, the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration `cave_cooling` under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `sim/demo/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/devices/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the cooling's file, its validator and "Healthy"; section 14.5; and what else of section 14 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/demo.md`, `docs/operations.md` (only the update's refusal), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP26 — The cooling guide and checklist

**Goal.** The owner adds the PortaSplit to the system, knows what the system does with it and what it leaves to the unit and the person, and has checked on the real unit what the tests could only simulate.

**Background.** The statements about the unit in concept section 14 come from its manual, from Home Assistant's and the community integrations' source and issues, and from two owners' guides. This package reads each at its source again, and the checklist turns the open points of concept section 14.2 into answers.

**Deliverables**

- **The guide**, a document of its own in `docs/` for cooling, in the order the owner works:
  1. In the FRITZ!Box: a fixed address for the unit; whether its internet access stays as it is, and what blocking it costs (concept section 14.6).
  2. In the MSmartHome app: the unit's own timers and schedules off, and why (two schedulers).
  3. Add the unit in Home Assistant: the Midea integration, search or manual entry, the one cloud login and which account to use (through "search", because manual entry with an empty token tries only the preset account), what Home Assistant stores and where, that every `cave backup` contains the token and key and that a backup is the way back if Midea stops issuing them, and what to do if the setup does not find a token, as the flow behaves at the pinned version (concept section 14.6, question 1).
  4. Describe the cooled room and apply: which temperature to name (the unit's own, the FRITZ! thermostat's sensor, later a room sensor), the heating room, the schedules for cooling and for quiet hours, presence through the heating's `presence`, and what each rule of concept section 14.3 means at home.
  5. Living with it: what a change at the remote does and how long it holds, the resume button, why a room does not cool while the heating is on or one of its thermostats is not confirmed off (flat batteries, the FRITZ!Box's summer mode), what the notifications mean, a full water tank, and the window that stays ajar, including the heating's window pause if a contact sits on that window in winter.
  6. Do the checklist.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real unit: the entities Home Assistant creates, compared with those work package 24 recorded; the modes, range and step the climate entity reports, and whether a half degree is kept, which decides `unit_step` (concept section 14.3, C4); the real unit's messages recorded for the simulator; how long a change at the remote, the panel and the app takes to reach Home Assistant; what the unit does when power returns; what it reports with a full tank (if the owner meets one) and during the protection delay; the Wi-Fi lost and back, and, if the owner blocks its internet access, its behaviour over a day; quiet hours, the fan and the outdoor unit's silent switch, heard at night; the unit's own reading against the FRITZ! thermostat's and, if there is one, a room sensor's, over a hot afternoon; and every rule once on the real unit, C1 with the heating's home mode switched to `auto` among them.
- If the real unit fails with Home Assistant's own integration in a way that the next Home Assistant upgrade does not fix, the checklist says so, and the owner is asked whether to plan the fallback of concept section 14.1 as a work package of its own.
- `README.md`, `docs/install.md` (that cooling is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about cooling), `docs/operations.md` (that backups contain the unit's token and key, that an update, a rollback and a restore send the unit nothing it already matches, and that a restore onto a new server keeps the unit working without the cloud).

**Acceptance**

- Every statement about the unit, the integration and the cloud in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The guide's description of the setup is shown against Home Assistant's config flow at the pinned version: each field and choice it names exists there.

**Paths:** the new guide for cooling in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 25's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.

---

## WP27 — Heating costs from the allocators and the bill

**Goal.** From the first reading on, the owner sees the heating's units per radiator, room and month, each room's share and comparisons between periods; and euros as soon as there is a price, rough, provisional or billed, each labelled (concept section 15, requirement R12).

**Background.** The flat's heating is paid through the yearly bill, divided by the heat cost allocators on the radiators (concept section 15.1). The allocators are known: QUNDIS Q caloric 5.5 in C mode (15.2). Not known are the scale of their displays and the rating factors, and there is no bill yet (2 December 2026), so there is no price either (15.11, questions 1 and 7). This package therefore works without them: units are real measurements, a configuration without scale, factor or price is valid, and euros appear only where a price exists. The readings come from a phone notification on the 1st of each month and from the dashboard (15.3). The estimate between readings and the calculator are work package 28; until it is merged the view shows no figure for a single day.

**Deliverables**

- **The logic**, as a custom integration of its own next to `cave_heating` under `custom_components/` (not part of `cave_heating`, which stays about heating and reads nothing of it): readings, exchanges, bills, prices and their periods, the rough scale, rules K1 to K6, K10 and K11 of concept section 15.6 as far as they concern heating, and the kinds and their order of K2. The calculations are a pure module without Home Assistant imports, as in `cave_heating`, with unit tests for every rule and every clause, sums asserted exactly in cents with the largest-remainder rule of K5.
- **The readings**: a service to record a reading, one to correct it, and one to record an exchange, as K3 describes; the phone notification of concept section 15.3, one per allocator, and without a companion app's notify action in `input_text.cave_notify_service` the persistent notification that links to the form instead, with its text field, its postpone action, a refused value answered by a new notification that says why, and a late answer recorded for the moment it was typed; the form on the view for any other moment, with built-in cards only and usable on a phone (the pull request says how and why). The integration's own storage, which every backup contains, and the readings as long-term statistics per allocator, rebuilt from the storage when they are missing (K10), shown by a test that empties the statistics; a corrected past reading rewrites the statistics after it, shown by a test next to the one for the storage across a restart. A reading just after the reference date asks for the reference-date value. The monthly information, typed in for the flat, is a reading of its own kind and is compared as K6 says.
- **Units first**: per radiator, room and month; each room's share of the flat, marked as raw units while a factor or the scale is unknown (15.2); a month against the one before; and two weeks chosen by the owner, from readings taken at their edges.
- **Euros where there is a price**: the rough scale of K5 from the advance payment, with the outdoor temperature table of concept section 15.4 (monthly long-term means from DWD with the source cited, overridable per year and month by a mean temperature or by DWD's degree-days of a station) for the year's shape; a price per unit from the landlord or the metering company, provisional; the bill. Each labelled by K2.
- **Its configuration** (concept section 15.9): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: a radiator whose room is neither a room of the applied `heating.yaml` nor declared as a room of its own; two allocators on one radiator on the same day; an exchange whose date lies outside the allocators' date ranges; scale or factor ranges that overlap or leave a gap (the ranges are of validity, from the device's start, not of when a value became known); bills whose periods overlap; a price range with a gap; a reference date that is not a day of the year. A scale, factor or price that is unknown is valid, shown by a test in which such a configuration is applied and readings are recorded and shown as not priced. An applied copy as for `heating.yaml`, checked by `cave update` against a new release before it stops anything; a home without costs has no copy and nothing to check. The pull request writes the file, its keys, the entity IDs and the services into concept section 15.9, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While costs are configured, the integration is part of "Healthy" (concept section 4.5) as `cave_heating` is. Its file, applied copy and validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says.
- **The view** on the heating dashboard, generated by `apply` (concept section 15.8) without the calculator. Statistics graphs and statistic cards join the generator's allow-list from Home Assistant's documentation at the pinned version, as `docs/dashboard-and-notifications.md` describes. No view without a cost configuration.
- **The notifications** of K11 through `script.cave_notify` and the phone notifications of 15.3, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** in the integration's own README. **A guide** of its own in `docs/` for costs, in the order the owner works: noting readings from the first month, before anything is set up; reading the Q caloric 5.5 (which of the fourteen seconds of its loop is the current value, 15.2), with each statement sourced to QUNDIS's data sheet; asking the landlord for the monthly information, the price per unit and the factors; the advance payment for the rough scale; where on the bill the period, the price per unit, the flat's base share and each allocator's reading and factor are, once there is one; describing the radiators, allocators and exchanges and applying; answering the phone notification, and what comes instead without the app; what rough euros can and cannot say (they add up to the advance payment and foretell no refund or back payment); what each kind of figure means and what the costs cannot know (15.4). `docs/dashboard-and-notifications.md` gains the view and the notifications.
- **The checklist** for the day the first bill arrives, as a new section of `docs/hardware-acceptance.md`: each allocator's reading on the bill against the last one entered before the reference date, the rated units, the heating total, and what to do with a difference.
- **Tests.** The pure module as above, among them: an exchange in the middle of a billing period summed by K5; a factor that changes with an exchange; a factor entered later, which prices the device's earlier provisional figures again from its start and leaves billed ones alone; a configuration without scale, factor or price; the rough scale's degree-days for a year of the table, for a month whose mean is 15 °C (none), for a month entered as DWD's degree-days (used as they are) and for a part month, the extrapolation before twelve months, and a year whose rough euros add up to the advance payments; the reading reminder with the helper empty and with a notify action that is not a companion app's, each giving one persistent notification that links to the form and is dismissed when the readings are in. In Home Assistant, with the real `cave_heating` on the FRITZ! home of work package 18: the entities, the services, a notification answered and one answered late, the storage across a restart, a reading refused and one corrected with the statistics rewritten, a bill entered later that prices a period again and no other, and that the heating's own tests pass unchanged (K1). Synthetic histories only. End to end: the demo home gets a cost configuration with three allocators and one bill, a reading entered through the dashboard and one through the notification action change the costs, and the browser check shows the view.

**Acceptance**

- For every rule and clause this package builds, a test that fails when it is broken; the pull request has the table of rules, tests and breakages tried.
- A home without a cost configuration has no entity, view or notification of it, shown by a test, and the heating's tests pass unchanged.
- For a billed period whose readings at the reference date match the bill, the rooms' consumption costs and the base share add up to the bill's heating total (hot water excluded) exactly in cents, by K5's rounding.
- For a billed period with a deliberate difference in one allocator's reading and one in the total, each difference is shown by K6, and one within K6's tolerance is not.
- The pipeline is green with the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `sim/demo/`, the new guide in `docs/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/fritz_home/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the file, its validator and "Healthy"; section 15.9; and what else of section 15 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md` (the new section), `docs/demo.md`, `docs/operations.md` (only the update's refusal), `README.md` and `docs/install.md` (that costs are optional and where the guide is), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP28 — The heating estimate and the calculator

**Goal.** Between two readings the owner sees each day's heating as an estimate that adds up exactly to what was read, and the calculator answers "what if" for the heating with a range and its caveats (concept sections 15.6, K7 and K9, and 15.7).

**Background.** Readings arrive once a month; a day, a week or "since the last reading" has no reading. The heating knows per room when its radiators were wanted on and at which target, which is the basis of the heating weight of concept section 15.7, but not the outdoor temperature, which comes from the table of work package 27 unless the owner names an entity (15.11, question 6).

**Deliverables**

- **The two counters per room** of concept section 15.7, degree-hours and hours with radiators wanted on, as sensors with long-term statistics, computed from the heating's contracts only, across restarts (a restart neither loses nor double-counts an hour), with the outdoor temperature from the table, its value for the year and month where the owner entered one, or the named entity.
- **Target or reading.** The weight uses the room's target. The package compares it with the thermostat's reading on synthetic seasons generated by the simulators' room model (concept section 8) with a known heat loss, and states in the pull request and the README how far each tracks the model's true heat, and why the choice stands or changes.
- **The estimate** of K7: distribution between readings, exact to the reading; intervals with zero weight spread evenly, labelled, and left out of the fit; intervals across an exchange; the estimate after the last reading with the allocator's factor (a ratio of sums, 15.7), labelled; replaced when the next reading arrives. Days, weeks and "today" on the view, each with its kind.
- **The calculator** of K9 and concept section 15.7 for the heating: the inputs as helpers created by the integration, a calculation service that returns its answer and updates a sensor the card shows, the range from the fit's spread and nothing else, the refusal at the boundary of K9 (three intervals with positive degree-hours covering 90 days), and the caveats in words, the outdoor temperature first where the table holds means. It writes nothing to the heating, shown by a test that counts the service calls the heating receives during a calculation: none.
- **Tests** on synthetic seasons with a known truth: the estimate's daily error against the room model's heat stays within a bound the pull request states and justifies; distribution sums equal the readings exactly; an interval of zero weight is spread evenly and changes no factor; the calculator answers at 90 days with three intervals and refuses at 89 days or with two; a month 2 K colder than the table's mean makes the stated saving larger by about the share 15.7 names, and the same month entered with its real value does not; a setback lengthened in the model saves less than its degree-hours say, and the calculator says so. Each clause of K7 and K9 has a test that fails when it is broken.
- The README, the guide of work package 27 (what an estimate is and is not, how to use the calculator), and the entities and services in concept section 15.9.

**Acceptance**

- Each clause of K7 and K9 has a test that fails when it is broken; the pull request lists the breakages tried.
- On every synthetic season in the tests, the estimate of each day sums to the readings exactly and its error against the model's truth is within the stated bound.
- The heating's tests pass unchanged; the pipeline is green with the end-to-end job, whose browser check shows the calculator.

**Paths:** the integration of work package 27, its tests, `tools/render_dashboard.py` with `tests/tools/`, `sim/` (only what the synthetic seasons need from the room model) with `tests/sim/`, `tests/e2e/`, `sim/demo/`. Shared: `docs/concept.md` (sections 15.7 and 15.9), the guide and README of work package 27, `docs/dashboard-and-notifications.md`.

---

## WP29 — Cooling costs

**Goal.** The owner sees what the PortaSplit's electricity costs per day, month and summer and per cooled room, from the unit's own energy reading, labelled unverified until it has been compared with a meter, and the calculator answers "cooling to 26 instead of 24 °C" (concept sections 15.5 to 15.7).

**Background.** Which format the PortaSplit's energy counters use is not known: `midea-local` 12.2.0 decodes every unit as BCD, 15.0.0 (Home Assistant 2026.11.0) picks the format per model, and a format that decodes energy and power differently (101) exists (concept section 15.5). Core issue 189923 confirms only that the power was wrong at 12.2.0 and right at 15.0.0. This package therefore starts after work package 15 has moved Home Assistant to 2026.11.0 or newer, so that the counter is checked against the version that will run, reads the new `midea-local` again before building on it, and lets the comparison with a meter decide.

**Deliverables**

- **The simulated PortaSplit answers the power query**, if work package 24 did not build it: the unit's energy counters and power, encoded in each of the formats 1 (BCD), 12 (binary) and 101 (BCD energy, binary power), configurable per simulated model, with what `midea-local` at the new pinned version decodes for each cited in `sim/README.md`; and a counter that can be reset, dip, go silent and jump, through the control API.
- **The cooling's costs** of K8 in the integration of work package 27: the hourly change of the counter from the long-term statistics; the electricity price by date or from an entity; the plausibility bound that scales with the hours since the last valid value, against the rated input from the unit's manual (cited); negative changes carried forward; the problem sensor; per cooled room through the cooling's configuration; the label unverified until the configuration records the date of the checklist's comparison; and the priced energy per day in the integration's storage, from which it is rebuilt (K10).
- **Device tests** on the simulated unit through Home Assistant's real Midea integration: an outage of three hours of cooling, whose consumption is priced in the hour the counter returns; a dip and its recovery, which cost nothing extra; a misdecoded drop that the recorder's reset rule turns into a spike, which is held; a reset of the counter; a restart; the price changing within a day; each of the three formats, showing what the integration's sensors report for each at the pinned version; the statistics emptied and rebuilt from the storage.
- **The calculator for cooling** (concept section 15.7), with its refusal before 30 days of verified counter and its coarser label.
- **The checklist**, a point in the cooling's section of `docs/hardware-acceptance.md`, which work package 26 creates: the counter against a metering plug or the flat's meter, and what to do if it disagrees (the metering plug as the source instead).
- The README, the guide of work package 27 and the cooling guide of work package 26 (where the costs are), and the entities in concept section 15.9.

**Acceptance**

- Each clause of K8 and of the calculator for cooling has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without cooling shows no cooling costs, and the cooling's own tests pass unchanged.
- The pipeline is green with the device matrix and the end-to-end job, and so are the ARM64 run and the server rehearsal where they start.

**Paths:** the integration of work package 27 and its tests, `sim/` (the power query) with `tests/sim/` and `tests/devices/`, `tools/render_dashboard.py` with `tests/tools/`, `tests/e2e/`, `sim/demo/`. Shared: `docs/concept.md` (sections 15.5 and 15.9), `sim/README.md`, `docs/hardware-acceptance.md` (the one point), the guides and READMEs named above.

---

## WP30 — Allocators by radio

**Optional.** Built only when the owner has answered question 4 of concept section 15.11 with yes, knowing that the legal question of § 5 TDDDG is open (concept section 15.3). The phone notification and the dashboard stay the default and keep working beside it.

**Goal.** The readings of the owner's QUNDIS Q caloric 5.5 allocators arrive by themselves every 7.5 minutes, per radiator, with the reference-date value at the reference date, and are tested like everything else: against a simulator that replays telegrams, with and without encryption.

**Background.** The owner's allocators are the C-mode variant (article HCA5xxx8) and send OMS telegrams every 450 seconds (concept section 15.2). wmbusmeters decodes them with its `qcaloric` driver from tag 3.1.1 on (concept section 15.3). Whether the owner's devices encrypt is not known until they are received; if they do, the key can only come from the metering company, and without it the path ends there. Telegrams received at home carry the devices' serial numbers and the household's consumption, and the receiver hears the neighbours' devices too: none of it goes into this repository.

**Deliverables**

- **wmbusmeters as a service** in `compose.yaml`, under a profile of its own so that the stack starts without it, with the image pinned to a release that has the `qcaloric` detection of version 0x3a (`release-3.1.1` or newer, by digest) for x86-64 and ARM64, the receiver passed through (an RTL-SDR stick through `rtlwmbus`, or a wireless M-Bus USB receiver), and its output to Mosquitto with the broker login of concept section 4.2. A contract change of concept section 4.1, made in the same pull request.
- **Its meter files**: `./cave apply` writes wmbusmeters' configuration and one meter file per allocator in service, with its serial number, driver and key if any, from the applied cost configuration into a directory of the state directory (concept section 4.2), never into the checkout, with the keys readable only by the service, and restarts the service when they change; an exchange (K3) replaces the device's file. The keys are secrets: kept in the state directory, never printed, in every backup. wmbusmeters listens for these devices only and is configured so that telegrams of other devices are neither logged, stored nor passed on (concept section 10); the package finds the settings at wmbusmeters' source and proves them with a foreign device's telegrams in a test.
- **Into the costs**: the integration reads the decoded telegrams from an MQTT topic that the pull request writes into concept section 15.9 as part of the contract. Each becomes a reading of the source radio (K3): one per allocator and day in the integration's storage, the finer values in long-term statistics only, with the reference-date value and date taken from the telegram, and last month's value as a check of the readings before it. A telegram that cannot be decoded (a missing or wrong key, an unknown version) turns the costs' problem sensor on with the reason; the other ways go on working.
- **The simulator**: a telegram source in `sim/` that replays telegrams into wmbusmeters through the input its README documents for this (`stdin:rtlwmbus` or a telegram file), so that the demo, the device tests and the end-to-end job run the real wmbusmeters with the same configuration as at home except the device. Its telegrams are generated for invented serial numbers in the format of the driver's own test telegrams (cited), unencrypted and encrypted with a key of the demo's own (OMS security mode 5), with values that change over a simulated season and cross a reference date, plus telegrams of a foreign device. Recordings of the owner's real allocators stay on the server; the hardware acceptance checklist says how to record a few there, compare them with the displays, and decide from them whether a key is needed.
- **Tests**: the generated telegrams decoded by wmbusmeters at the pinned version into exactly the values the simulator encoded, with and without the key, and a wrong key refused; the meter files written by `apply` for a configuration with an exchange; the foreign device's telegrams leave no trace in logs, MQTT or the costs; readings from radio and by hand for the same allocator agree; the device matrix gains the allocator with its capabilities.
- **The guide** of work package 27 gains the radio path: which receiver, where it goes, setting the profile, what to do when the first telegrams turn out encrypted (ask the metering company, or stay with the phone notification), and the legal question as concept section 15.3 states it, without answering it.

**Acceptance**

- Each behaviour above has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without the profile is unchanged, shown by the stack check; the pipeline is green with the end-to-end job, and so are the ARM64 run and the server rehearsal, which start because `compose.yaml` changes.
- The repository contains no telegram, serial number or reading of the owner's devices; the reviewer checks the fixtures.

**Paths:** `compose.yaml`, `sim/` with `tests/sim/`, `compose.sim.yaml`, the integration of work package 27 and its tests, `ops/cave_ops/commands/apply.py` (the meter files) with `tests/ops/`, `tests/devices/`, `tests/e2e/`, `sim/demo/`, `.github/dependabot.yml` (the image), `ops/cave_ops/` otherwise only if `init` or `up` has to know the profile. Shared: `docs/concept.md` (sections 4.1, 4.2, 15.3 and 15.9), the guide of work package 27, `docs/hardware-acceptance.md` (the one new point), `sim/README.md`, `docs/devices.md`, `.env.example` only if a variable is needed.

---

## WP32 — Outdoor temperature and the automatic summer mode

**Goal.** The system knows the outdoor temperature from Met.no, sending nothing but the home's location rounded to about a kilometre, and switches the heating to `off` after a sustained warm spell and back to `auto` after a cold one, never against a mode set by hand and never off on missing data (concept section 5.7, rules S1 to S9, requirement R1).

**Background.** The owner asked for a schedule that depends on the outdoor temperature (3 December 2026). Targets that move with the weather would add little, because the building's boiler follows the outdoor temperature with its heating curve and the thermostats close their valves at the target; an automatic summer mode does add something, and it lets cooling start in spring without the owner switching the heating off first (concept section 14.3, C1, and 14.6, question 6). The owner agreed to an internet path for it: Home Assistant's own Met.no integration, free and without an account, which the concept now records under R1 with what it sends, how often, to whom and what happens while it is down. The same temperature feeds work package 28's estimate through `outdoor_temperatures.entity`, which answers question 6 of concept section 15.11. The summer mode lives in `cave_heating`, which owns `select.cave_home_mode` and already tells a hand change of it from its own; concept section 5.7 says why not an automation. An adaptive start ("optimum start") is not part of this package: it waits for the measurements of work package 14 (concept section 11).

**Deliverables**

- **The outdoor temperature** in `cave_heating`: the optional key `outdoor_temperature` (a `weather` entity's `temperature` attribute or a temperature sensor) and `sensor.cave_outdoor_temperature`, unavailable while the source is missing, unavailable, not a number or older than `outdoor_stale` (concept section 5.7). It changes no room's target, shown by a test.
- **The summer mode**, rules S1 to S9, as a pure module without Home Assistant imports beside `logic.py`, driven by the runtime: the days' means with their coverage, clock changes and the time Home Assistant was stopped; the two streaks and the season with its three states (S4); the change of the home mode, with the effects of a hand change of section 5.3 (S5); `set_by` and the hold of S6; S7 for missing data, in every home mode; what S8 restores; the notifications of S9, in the integration or the notification package, whichever keeps each testable, the pull request says where and why. `sensor.cave_season` and the attribute `set_by` of `select.cave_home_mode`.
- **The configuration**: the `summer:` block and the timing values `summer_day` and `outdoor_stale`, validated by `./cave apply` with each error named by its field, among them: `summer` without `outdoor_temperature`; `heating_below` not lower than `summer_from`; a number of days below 1; `min_coverage` outside 0.5 to 1; an `outdoor_temperature` that is neither a `weather` nor a `sensor` entity. `heating.yaml` stays at version 1; a file without the new keys behaves exactly as before. The pull request writes the keys and entities into concept sections 5.1 and 5.2, where the pointers to section 5.7 now stand, and keeps section 5.7 as the rules.
- **Met.no, set up by `cave bootstrap`**, as concept section 5.7 describes: the `.env` variable `CAVE_WEATHER_LOCATION` (`<latitude>,<longitude>,<elevation>`, all three required), written empty by `./cave init` and documented in `.env.example` and concept section 4.2; bootstrap rounds latitude and longitude to two decimals and the elevation to 10 m before anything is stored, creates the entry through Home Assistant's real Met.no config flow at the pinned version with a fixed location (never the entry that follows the home), titles it `cave_system Met.no`, which is how it recognises its own entry, and renames its entity to `weather.cave_outdoor`, after waiting for the entry to load within its timeout; every run makes sure that name, renaming an entity of its own entry found under another ID and reporting an ID taken by another entity. Run again, it changes nothing else when the rounded values match; a changed variable removes its own entry and creates it again, never through the options flow, which would orphan `weather.cave_outdoor`; a location changed by hand on the map is left and reported; an entry added by hand is never touched and is reported, as is Home Assistant's `already_configured` when such an entry sits at the same rounded location. A variable that does not parse, or lacks the elevation, is refused with a message before anything is changed. Empty: no entry, and bootstrap's own earlier entry is removed, so that nothing is sent. The demo's, the end-to-end tests' and the server rehearsal's `.env` leave it empty. Bootstrap keeps completing onboarding before any home location exists, so that Met.no's onboarding entry is never created; a test shows it.
- **`PyMetno`** pinned in the `dev` group at exactly the version Home Assistant requires (`0.13.0` at 2026.11.3), because the test library does not install integrations' requirements, and checked by `make versions` as `pyfritzhome` is; `CLAUDE.md` names it with the others.
- **A simulated outdoor temperature**: the simulator publishes an outdoor temperature sensor through MQTT discovery, settable and taken offline through the control API, for the demo and the end-to-end tests, because Met.no's address is fixed in Home Assistant's integration and the container stack cannot be pointed at a fake one. The demo home names it as `outdoor_temperature`, has a `summer:` block with `summer_day` in seconds, and its cost configuration names `sensor.cave_outdoor_temperature` as `outdoor_temperatures.entity`.
- **The dashboard**: the header shows the outdoor temperature and the season with since when and whether a hand change holds, generated by `apply` only while they are configured.
- **Documentation**: the integration's README (keys, entities, rules, the Met.no path); a section of `docs/install.md` on `CAVE_WEATHER_LOCATION`, what is sent to Met.no and how to leave it empty; `docs/dashboard-and-notifications.md` (the header line and the notifications); the costs guide `docs/costs.md` (naming `sensor.cave_outdoor_temperature`); `docs/operations.md` (that the Met.no entry is in every backup and bootstrap creates it again without one).

**Acceptance**

- No test reaches the internet: Home Assistant's test library blocks sockets, and the Met.no tests answer the integration's requests in-process with the test library's mocked HTTP client, in Met.no's answer format with invented values.
- For every rule S1 to S9 and every clause, a test that fails when the rule is broken, in the pure module with simulated days; the pull request has the table of rules, tests and breakages tried. Among them: a mean exactly at `summer_from` counts and one just below `heating_below` counts, the band between changes nothing; the two clock changes, with 23 and 25 hours; a day with 17 hours of values is missing; three warm days with a missing one among them switch nothing off; `missing_days` missing days make the season `unknown` in every home mode, return the summer mode's own `off` to `auto` and leave a hand `off`, `away` and `auto` alone; on an `unknown` season nothing sets `off`, and a warm spell after the outage sets `off` again; a hand `auto` in summer, also one from `away`, is not switched off again until the season has changed between `summer` and `heating`, and not when it returns from `unknown` to `summer` after an outage; `heating` → `unknown` (Home Assistant stopped or Met.no down for three days) → `summer` sets `off` both over a non-held `auto` and over a hand `auto` set in the heating season; the first summer after a first start sets `off`; `away` is never changed; a heating season that begins under a hand `off` is notified once and changes nothing; a restored `auto` without `set_by` holds nothing; the home mode changes at most once a day.
- **Fail safe, in Home Assistant**, with `cave_heating` on the FRITZ! home of work package 18 and the real Met.no integration: the request carries exactly the rounded `lat`, `lon` and `altitude` that bootstrap stored; the entity's temperature reaches `sensor.cave_outdoor_temperature`; an answer of 500, an answer that never comes (the mocked client raises `TimeoutError`) and an entry that is not ready at start each make it unavailable, switch nothing and leave every room's target as before; the cost counters use the table for those hours and the entity's value for the others. Every test in which the home mode could change asserts exactly which changes were made, and that the thermostats received the commands of section 5.5 for `off` and for `auto` and no others.
- Bootstrap's tests run Home Assistant's real Met.no config flow: a precise location is stored rounded; an unchanged variable changes nothing; a changed one leaves exactly one entry and one entity, `weather.cave_outdoor`, with the new location, and no orphan in the entity registry; a location changed by hand in the options is left and reported; an empty variable creates none and removes bootstrap's own; an entry added by hand is not touched, and one at the same rounded location makes bootstrap report `already_configured`; Met.no unreachable while bootstrap runs leaves the entity unnamed and the next run renames it from `weather.met_no_…` to `weather.cave_outdoor`; a variable that does not parse or lacks the elevation changes nothing.
- A home without `outdoor_temperature` and `summer` has no new entity, header line or notification, and the heating's existing tests pass unchanged.
- End to end on the demo: a warm spell of the simulated sensor switches the home mode to `off` and the rooms' reason to `summer`, a cold spell back to `auto`; a hand `off` survives a cold spell; the sensor taken offline during a warm spell switches nothing off; Home Assistant restarted in the middle of a streak continues it; the browser check shows the header.
- The pipeline is green with the device matrix and the end-to-end job, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (a new pure module, `runtime.py`, `sensor.py`, `select.py`, the schema and validator, translations, README) with `tests/cave_heating/`, `tools/bootstrap.py` with `tests/bootstrap/`, `ops/cave_ops/commands/init.py` and `ops/cave_ops/commands/bootstrap.py` with `tests/ops/`, `ops/cave_ops/versioncheck.py`, `pyproject.toml` and `uv.lock` (`PyMetno`), `sim/` with `tests/sim/`, `sim/demo/`, `tools/render_dashboard.py` with `tests/tools/`, `homeassistant/packages/` with `tests/packages/` if the notifications go there, `tests/fritz_home/`, `tests/demo/`, `tests/e2e/`. Shared: `docs/concept.md` (sections 4.2, 5.1, 5.2 and 5.7; section 6 for the dashboard's header and the notifications; section 8 for what first-run setup creates and the simulated outdoor sensor; and what else the build shows to be wrong, each named in the pull request), `.env.example`, `CLAUDE.md` (the client libraries `make versions` checks), `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/costs.md`, `docs/operations.md`, `docs/demo.md`, `sim/README.md`.

---

## WP34 — The update in Home Assistant

**Goal.** Home Assistant shows, under Settings › Updates, the installed release against the one an update would install, with its release notes; a check for a new release can be asked for there at once; and an administrator's Install starts the update that `cave update` does, with its checks, snapshot, rollback and notification, while Home Assistant runs nothing on the server and reaches no new address on the internet (concept section 4.6, requirement R8).

**Background.** The owner asked for it on 3 December 2026 and agreed to the outline that concept section 4.6 records: the server writes what is available into a file that Home Assistant reads; Home Assistant leaves a request that a systemd path unit on the server picks up; the update holds the same lock and takes the same snapshot as the nightly one; only administrators can install. He then answered the plan's questions and asked for a check now from the same entry (concept section 4.6, "What the owner decided"). Today the server fetches the release tags only when the nightly run is about to install, so a release made by day would be offered only the next morning, and under `CAVE_AUTO_UPDATE=0` never: hence the release check by day and on request. The request is the first input to a root command that another program writes, the Home Assistant container, which runs as root inside its container and is less trusted than the server's root. The update itself does not change; what is new is who may start it, what it reports while it runs, and the rules a request has to pass.

**Deliverables**

- **The release file and the last request**, written by `cave update` as concept section 4.6 describes: `release.json` by every run that holds the lock, at its start, at each stage and at its end, the way back and `--recover` included; `last-request.json` by the request service alone. Written atomically, root's temporary file created with `O_EXCL` and `O_NOFOLLOW`; a failed write is a warning and changes no outcome or exit status. The notes from the commits on `main` between the installed and the latest release, at most 30 subjects of at most 120 characters, and `notes_url` only for an `origin` on GitHub.
- **The release check**: a check-only mode of `cave update`, its option documented in `ops/README.md` and `docs/operations.md`, run as the service user by `cave-release-check.timer` and its service every hour from 06:00 to 23:00 whatever `CAVE_AUTO_UPDATE` says, and by the request service for a check request. With the rules of concept section 4.6: its own fetch timeout of 60 seconds; an alarm that ends it after 90 seconds; `TimeoutStartSec=2min` on its unit; the lock name "release check"; no demand for root in this mode; nothing written while an update is interrupted or a restore unfinished or owing its start; never a `run`. A command that finds the lock held by the release check waits at most 2 minutes and 10 seconds and then refuses naming it; for every other holder, two seconds as before (`ops/cave_ops/lock.py`).
- **The request service**: `cave-update-request.path` (`PathExists=` on the request) and `cave-update-request.service`, which runs `cave update` for the request as root, with the timeouts and the `ExecStopPost=` recovery of `cave-update.service`. It takes the request with one `rename(2)` into the root-only `CAVE_DATA/.cave/ops/taken/`, looks at it with `lstat` without opening it, opens only a regular file (`O_RDONLY`, `O_NOFOLLOW`, `O_NONBLOCK`, checked again with `fstat`), reads at most 1 KiB and one byte, and removes what it took, a directory through descriptors without following a link. It checks every rule of concept section 4.6, step 2, and refuses with the rule in the journal and in the last request, never the content. A check runs the release check at once and never installs. An install waits for the lock at most 30 minutes, then installs exactly the requested release if it is the one `cave update` would choose now, and nothing otherwise, whatever `CAVE_AUTO_UPDATE` says; never `--force`; and notifies every outcome. The ids of the last 10 minutes and the times of the last accepted install and check are kept in `CAVE_DATA/.cave/ops/`. The nightly run (`--auto`) never reads the request directory, and an error while taking a request ends that run and touches nothing else.
- **`cap_drop: [MKNOD]`** for the `homeassistant` service in `compose.yaml`, with a comment that says why; the stack check and the end-to-end job show that Home Assistant still starts and is healthy.
- **The directories**: `CAVE_DATA/.cave/update/`, `status/` and `request/`, with the owners and modes of concept section 4.6, created by `init`, `up` and `update` when missing, mounted into the Home Assistant container at `/cave/update/status` (read-only) and `/cave/update/request` (read-write), and added to the records that no snapshot, backup or restore contains (`NOT_STATE` in `ops/cave_ops/commands/_server.py`). Every run of `cave update` as root and `scripts/provision-host.sh` put existing directories right, as Docker leaves them after the first update to this release: owner and mode on the directory itself by `lchown` and `chmod`, never inside, the inode kept, a link or a non-directory refused. `up` and `init` report directories they cannot put right, with the command.
- **`scripts/provision-host.sh`** installs and enables the four new units, as it does the others, puts the directories right, and then starts the release check's service once; its dry run in the pipeline shows each step.
- **The button not set up, detected and shown** (concept section 4.6, "When the button is not set up", the owner's decision 5): one function, shared by `cave update` and `cave status`, that asks systemd about the four units, compares their installed files with the release's, and looks at the two directories, answering `ready`, `missing`, `disabled`, `failed`, `outdated`, `directories` or `no-systemd`, and `missing` when asking fails. `cave update` writes it into the release file's `button` in every run, the nightly one under `CAVE_AUTO_UPDATE=0` included (which writes the release file without fetching), says it in its output and the journal with `sudo /opt/cave/scripts/provision-host.sh`, and notifies it once per installed release. `cave status` shows the line `Install button:` from systemd and the directories themselves. The entities show it in the update entity's summary, raise a repair issue with the command, which goes away at `ready`, and refuse Install and a check at once without writing a request; a missing release file counts as not set up.
- **`cave status`**: the newest available release and when it was checked; the line `Install button:` above; and the last request with its outcome, or a request that waits. Its exit status does not change.
- **The integration `cave_update`** under `custom_components/`, mounted and enabled as `cave_heating` is, creating its own config entry, checked by hassfest and mypy, and not part of "Healthy": the entities `update.cave_system` (not polled) and `button.cave_system_check_for_updates` with their attributes, the reading of the two files, the Install action with its acknowledgement, refusal and exact withdrawal, the check request from `homeassistant.update_entity` and from the button with its feedback, the removal at setup of a request older than 10 minutes, and what it shows during the switch and after a rollback, exactly as concept section 4.6 says. It reports `in_progress` as `False`, not `None`, when nothing runs, because Home Assistant's install action refuses anything else. No picture; names in English and German; a README with what the entry shows, who may press what, and what happens then.
- **Documentation**: `docs/operations.md` (a section on the button and the check: what they do, what they refuse and why, the check and its timer, the two files and the directories, the rows of the notification table that a pressed button adds, the refusals in fixed words, the line of `status`, the repair issue, and that Skip in Home Assistant hides an offer only there), `ops/README.md`, `docs/install.md` (the units that provisioning installs), `docs/dashboard-and-notifications.md` (the entry, the check and the notifications of a requested update), section 6 of `docs/hardware-acceptance.md` (what the rehearsal covers and what is left for the real server: the button and the check pressed in the owner's browser and phone app, and the partner's account seeing no Install). The pull request writes the names into concept sections 4.2, 4.4 and 4.5 and replaces the pointers there, in sections 6, 9, 10 and 12 and in R8.

**Acceptance**

- **The server's side, in `tests/ops/`**, with the runner faked, on Python 3.11 and 3.14.
  - **Taking a request.** For every rule, a request that breaks only that rule, which is refused, removed and installs nothing, with the journal naming the rule and not the content: a link to a file outside the directory (the file is neither opened nor changed); a FIFO (the run does not block); a character device (never opened, shown with `os.open` watched); a socket; a directory with a tree in it, and a link in that tree to a file outside, which stays; 1 KiB and one byte; not UTF-8; not an object; a key missing, a key more, a key twice; `true` as `format`; `NaN` and `Infinity`; a nesting deep enough to make the reader give up; a `kind` of its own; `--force` as the release; a tag followed by a line break; an older release; a failed release; a tag not on `main`; a release with `kind` `check`; an `id` of 31 characters and one in upper case; an `id` taken 9 minutes before; `requested_at` without an offset, 10 minutes and one second old, two minutes ahead; a `user` that is neither `null` nor 32 lower-case hexadecimal characters; an install 4 minutes 59 seconds after an accepted one and a check 59 seconds after one. An `id` taken 11 minutes before is forgotten and does not grow the record. A rename that finds nothing ends quietly; a request that the test removes between the path unit's start and the rename installs nothing.
  - **Installing.** A valid request installs under `CAVE_AUTO_UPDATE=0`; a run of the request service without a request installs nothing; the nightly run under `CAVE_AUTO_UPDATE=0` installs and fetches nothing, writes the release file, and leaves a waiting request alone; a request while a backup holds the lock waits and installs after it, and one whose wait outlasts 30 minutes installs nothing; a request during an interrupted update finishes the way back and installs nothing; a request for a release that is no longer the one to choose installs nothing and says why; a request that is rolled back ends with the release file and the last request saying so and the snapshot back; the two files at every stage and outcome, `--recover` included; an unwritable status directory changes no exit status.
  - **The release check.** It installs, stops and removes nothing and writes the file; it runs as the service user; it writes the lock name "release check"; a fetch that hangs ends at 60 seconds, a check that hangs elsewhere at 90, and the lock is free after it; it writes nothing while an update is interrupted, a restore is unfinished or owes its start; it never sets `run`; a check request while the lock is taken ends as `busy` at once. `apply`, `backup` and `restore` wait for a check and refuse after 2 minutes and 10 seconds naming it, and still refuse after two seconds for the name `` `cave update` `` and every other holder.
  - **The directories.** Created with their owners and modes; a rollback and a restore leave each with the same inode, owner and mode; directories made by root with mode 0755, as Docker makes them, are put right by `update` as root with the same inode; a link in their place is refused and not followed; `up` as the service user reports them with the command.
  - **The button not set up**, with `systemctl` faked: each answer of the shared function (a unit unknown, the path unit or the timer disabled, the path unit failed, an installed file that differs from the release's, the service user's name put in and not counted as a difference, directories of root's, no systemd, `systemctl` failing, which gives `missing`, and all in order, which gives `ready`); for each, the `button` in the release file written by `cave update`, the line of `cave status` with the command, and the same exit status as with `ready`; the notification once per installed release and not again the next night, again after another release is installed while it is still not set up, and never under `ready` or `no-systemd`.
- **Home Assistant's side, in-process**, with the real update, button and `homeassistant` components: each attribute from the two files, the summary within 255 characters, the entity unavailable for an unreadable, unknown or incomplete file, and a stale run; `in_progress` `False` when idle; `update.install`, `update.skip` and the full release notes refused for a user who is not an administrator (Home Assistant's own check, with its test fixture for such a user), allowed for an administrator and for an automation; Install refused while a run or a request is under way and when nothing is newer; the request written exactly in its format, atomically; the acknowledgement, a refusal with the server's reason, a timeout that withdraws the request, and a request taken in the last moment that does not end in an error; a `request.json` older than 10 minutes removed at setup, and one younger left. **The check**: `homeassistant.update_entity` on `update.cave_system` and a press of `button.cave_system_check_for_updates`, each by an administrator and by a user who is not one, write one request of kind `check`; a second within a minute writes none; none while a request waits or the button is not set up, and none while an update runs; the stage `checking` without the entry being in progress, and then the newer release or "no newer release"; Install still possible during a check; the entity is not polled by Home Assistant's own timer. **The button not set up**: for each `button` that is not `ready`, and for a missing release file, the summary names the command, a repair issue with the command exists, and Install and a check fail at once and write no request; when the file then says `ready`, the repair issue is gone and Install writes its request; under `no-systemd` there is no repair issue.
- **End to end** on the demo, which has no systemd: a release file written by the test, with `button` `ready`, shows in `update.cave_system`; an administrator's Install writes one well-formed request and, with nobody to take it, ends after 60 seconds with the message that names the path unit, leaving the request directory empty; Home Assistant's own "Check for updates" (`homeassistant.update_entity` on every update entity, as the frontend calls it) writes one check request; a user who is not an administrator, made by the test and logged in through Home Assistant's own login, is refused Install and may ask for a check; `mknod` in the Home Assistant container fails.
- **The server rehearsal** gains a part of its own, `update-button`, between `power-cut` and `down-up`, so that the releases the parts before it expect stay as they are. `releases.sh` makes three more releases on top of r4: **r5**, r2's Compose file and a file of its own, healthy; **r6**, a broker whose health check cannot log in, as r3, broken; **r7**, r5 and a file of its own, healthy. At the start of the part r2 runs and r3 and r4 have failed; the server's `CAVE_AUTO_UPDATE` is `0` throughout. `tests/server/hold-lock.sh` gets an optional name argument, so that a backup's name can hold the lock. Scenarios, in this order, each assertion by name:
  1. **The button not set up, as after the first update to this release.** r5 is published. `cave down`; the four units disabled and their files removed, `systemctl daemon-reload`; `.cave/update` removed; the stack started with `docker compose up` as root, so that Docker makes the two directories, root's, mode 0755. `cave status` says `Install button:` with the units, the directories and the command; Home Assistant shows the summary and the repair issue with the command, and Install and a check write nothing. The nightly unit, started as its timer would start it, puts the directories right with the same inodes (the running container sees its request directory writable by the service user's mode, and the release file appears in it), writes `missing` and sends the notification with the command; a second run sends none. Then `sudo /opt/cave/scripts/provision-host.sh`: `cave status` and the release file say `ready` without waiting for the hour, the repair issue is gone, and r5 is offered with notes from its commits.
  2. **Install while a backup's name holds the lock**: the last request says waiting for a backup; the backup is stopped once the waiting has been shown, and once the lock is free, r5 is installed; `cave-update-request.service`, started by the path unit and not by a timer, ran exactly once; Home Assistant comes back with the entry not in progress and r5 installed; the notification `Installed v…`; `cave status` shows the request.
  3. **Forged requests, written from inside the Home Assistant container** (`docker exec`), each refused and removed: invalid JSON; 2 KiB; a link to `/etc/shadow`; a FIFO; a directory with a file in it; `--force` as the release; r1 as the release; `requested_at` 11 minutes old; an `id` used twice; a valid install of r5 less than 5 minutes after scenario 2's, refused as too soon, which exercises the spacing as it is; and `mknod` in the container, which fails. A character device placed by root on the server, which the container can no longer make, is refused without the service blocking. Nothing is installed, `/etc/shadow` is unchanged, the path unit is still active, and the journal holds no line of their content.
  4. **Check for updates now.** r6 is published. `homeassistant.update_entity` on `update.cave_system` through Home Assistant's API with the script token: within the check's 90 seconds, r6 is offered; a press of the button within the minute writes no request; the journal of the check shows that it ran as the service user's check and not as an update.
  5. **The path unit stopped**: Install fails after 60 seconds with the message of concept section 4.6, the request is gone, and starting the path unit again installs nothing.
  6. **Install of the broken r6**, at least 5 minutes after scenario 2's by the server's memory of it (moved back, below), with a file written into the state once the switch has begun: exit status 2 in the service's journal, `Rolled back`, the file written during the switch gone, Home Assistant back on r5 with r6 no longer offered and the summary saying why, the alert `update rolled back`, the request directory empty, and the service not started again.
  7. **Install of r7, stopped in its switch.** r7 is published and offered by a check; Install at least 5 minutes after scenario 6's by the server's memory of it (moved back, below); `systemctl stop cave-update-request.service` once the switch has begun: the recovery of the unit's `ExecStopPost=` rolls back as for the nightly unit, r7 is marked failed, nothing is left half-done, the alert `update rolled back`.

  The part's alerts, in order, are `update rolled back` (scenario 6) and `update rolled back` (scenario 7), and they go at the end of the list that the part `down-up` checks. The spacing of 5 minutes between installs is the server's own rule, and scenario 3 shows it refusing an install that comes too soon. The rest of the 5 minutes before scenarios 6 and 7 is not waited for in real time (the owner's decision on #102): the part moves the server's memory of the install it last accepted back, as if the time had passed. Before scenario 6 to 290 seconds ago, where a valid install of r6 is still refused as too soon, and then to 305 seconds ago, where it is taken; before scenario 7 to 305 seconds ago. The part takes about 6 to 7 minutes; the pull request gives the measured time of each scenario and of the whole rehearsal, and updates the durations in `docs/operations.md`. If the run with the part `watch` then takes more than WP17's hour, the pull request says by how much; the job's timeout of 90 minutes stays.
- For every rule of taking a request, the pull request lists the breakage tried and the test that failed.
- The pipeline is green with the device matrix and the end-to-end job, and so are the server rehearsal, which starts because `ops/`, `scripts/` and `compose.yaml` change, and the ARM64 run, which starts because `compose.yaml` and `scripts/provision-host.sh` change.

**Paths:** the new integration `cave_update` under `custom_components/` with a test directory of its own and its `conftest.py`, `compose.yaml`, `homeassistant/configuration.yaml`, `ops/cave_ops/commands/update.py`, `status.py`, `init.py`, `up.py` (the directories only), `_server.py` (`NOT_STATE`), `_update_state.py` and a new helper module for the two files, the request and the shared function, `ops/cave_ops/lock.py` (the wait for the release check), `scripts/systemd/`, `scripts/provision-host.sh`, `tests/ops/`, `tests/e2e/`, `tests/server/` (the new part, its releases in `releases.sh`, the name argument of `hold-lock.sh`, and the list of `down-up`), `.github/workflows/server-rehearsal.yml` (the new part, and the integration's directory among its paths), `docs/operations.md`, `ops/README.md`. Shared: `docs/concept.md` (sections 4.2, 4.4, 4.5 and 4.6, the pointers in R8 and sections 6, 9, 10 and 12, and what else the build shows to be wrong, each named in the pull request), `CLAUDE.md` (the rehearsal's paths), `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md` (section 6), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP35 — A server on battery and Wi-Fi

**Goal.** A fresh install on any server, a laptop on Wi-Fi included, starts Home Assistant with name resolution after every boot, and a server that runs on its battery shuts down cleanly before the battery is empty, while a server without a battery is not touched (concept section 11, "The host").

**Background.** The owner's server is an old Lenovo IdeaPad on Debian 13, on Wi-Fi only, with its battery held at about 60 % by the IdeaPad's conservation mode (`docs/install.md`, "A laptop"). On 5 December 2026 two problems were found on it and fixed by hand. At boot Docker started before the Wi-Fi had written `/etc/resolv.conf`; Home Assistant's container, on the host's network, kept an empty copy, and Met.no failed with `ClientConnectorDNSError` for 45 minutes, until the container was restarted. The hand fix was a drop-in of `docker.service` that waits up to 120 seconds for a `nameserver` line. And on battery the laptop runs about an hour and a half and then goes off without shutting down; the hand fix was a script run every minute by a timer that, on battery at 8 % or less and not in the first 120 seconds after the boot, set a wake alarm with `rtcwake` and ran `systemctl poweroff`. Testing showed that this laptop does not start from off by the wake alarm and has no setting to start when the adapter gets power. The fixes become part of provisioning, so that a fresh install has them.

**Deliverables**

- **Docker's wait for a nameserver**: `scripts/host/cave-wait-for-dns.sh`, installed as `/usr/local/sbin/cave-wait-for-dns`, and the drop-in `scripts/systemd/docker.service.d/cave-wait-for-dns.conf`, installed into `/etc/systemd/system/docker.service.d/`, which orders Docker after `network-online.target`, runs the script before dockerd with `-`, so that it never stops Docker, and pins `TimeoutStartSec=infinity`, so that a Docker package with a shorter limit cannot end the start during the wait. The script returns once `/etc/resolv.conf` has a `nameserver` line with an address, a loopback one included (systemd-resolved's stub and a local resolver follow the network themselves, and Home Assistant shares the host's network), and after five minutes at the latest, saying so in Docker's journal with the command that restarts Home Assistant. No `seq`, no dependency on NetworkManager or ifupdown, so the same holds on Debian 13 and Raspberry Pi OS. Provisioning does not restart Docker.
- **The battery guard**: `scripts/host/cave-power-guard.sh`, installed as `/usr/local/sbin/cave-power-guard`, and `cave-power-guard.service` and `.timer` in `scripts/systemd/`, the timer every minute, the service as root with `LogLevelMax=notice`. It finds any adapter (a supply of the type `Mains` or `USB`) and any battery of the machine's own under `/sys/class/power_supply` (not one of the scope `Device`, such as a mouse's, nor one not present), and does nothing on a machine without a battery, on one that lists no adapter beside its battery (a battery that cheap firmware lists but the machine lacks, or a UPS's without a scope, found in the review), while an adapter is online or no battery discharges, while a battery is above the threshold or its charge cannot be read, and in the first 120 seconds after the boot; otherwise it logs a warning and runs `systemctl poweroff`. The charge is `capacity`, else `energy_now` against `energy_full` or `charge_now` against `charge_full`, else `capacity_level` `Critical`; with two batteries, both must be low. The threshold is 8 %, changed with `CAVE_POWER_GUARD_LOW` in a drop-in of the service (`systemctl edit`), not in `.env`, which only the work packages named under "Shared files" change; a value that is not a whole number from 1 to 99 is reported and 8 used. `--dry-run` says what it sees and would do. No wake alarm: the pull request says why.
- **`scripts/provision-host.sh`** installs the two scripts, the drop-in and the two units with the others of step 6, each only when it differs in text, mode or owner (root's) from the release's, reloads systemd and enables the timer, idempotent and in its dry run. It prints what the guard sees on the machine (its dry run), and names a drop-in made by hand as `docker.service.d/wait-for-dns.conf` when it finds one.
- **Documentation**: `docs/operations.md` (a section on both: what they do and do not do, that after a long cut someone presses the power button, the threshold, how to check them, a hand-made drop-in to remove; the rehearsal's table and what it does not cover), `docs/install.md` (step 4 and "A laptop"), concept section 11 ("The host") and the layout line of section 4.3.

**Acceptance**

- **The guard**, in `tests/ops/` on a fake `/sys/class/power_supply` and a fake `/proc/uptime`, with `systemctl` recorded: on battery at the threshold and below, a shutdown, and above it none; with the adapter online none, whatever the battery's status and charge; beside an offline USB supply only a discharging battery counts; an online USB or Mains supply is mains; a discharging low battery without any adapter (a phantom battery, a UPS's without a scope) and beside an adapter of another type does nothing; no supply, no directory, a mouse's battery and a battery not present do nothing; 119.99 seconds after the boot nothing, 120 a shutdown; the charge from energy and from charge, unknown, and `Critical`; two batteries; the threshold from the environment and each wrong value reported with 8 used; the journal's levels, the dry run, an unknown option, and a failing `systemctl poweroff` failing the run.
- **The wait**, in `tests/ops/` with `/etc/resolv.conf` replaced and `sleep` counted: no wait with a nameserver, also `127.0.0.53` and `::1`; a wait that ends at the second the file gets one; a missing file, a link into a directory written later, comments, `search` and `options` alone, `nameserver` without an address and a line that starts with a space all waited for; after 300 seconds it ends with status 0 and the message; the drop-in's lines, `TimeoutStartSec=infinity` among them.
- **Provisioning**, in `tests/ops/`: the dry run installs each file at the path the units and the drop-in run it from and enables the timer, and never restarts Docker; a script in place is left, and one whose text, mode or owner differs is put back; the dry run prints the guard's line.
- **The server rehearsal**: in `provision`, the scripts root's with mode 755, the drop-in loaded with the wait before dockerd and its errors ignored, Docker without a start timeout that cuts the wait short, the guard's line in the provisioning's output, the guard's timer enabled with a run within a minute, the guard's dry run finding no battery on the virtual machine, its service exiting 0 and leaving no line in the journal, and a third run of provisioning saying "up to date" for each new file; in `reboot`, Docker's journal of the boot with the wait's line, and the guard run since the boot with success. The parts take seconds more.
- The pipeline is green, and so are the server rehearsal, which starts because `scripts/` and `tests/server/` change, and the ARM64 run, which starts because `scripts/provision-host.sh` changes.

**Paths:** `scripts/host/` (new), `scripts/systemd/` (the two units and the drop-in), `scripts/provision-host.sh`, `tests/ops/` (the guard, the wait, the units and their installation), `tests/server/02-provision.sh` and `08-reboot.sh`, `docs/operations.md`. Shared: `docs/concept.md` (section 11, "The host", and the line of `scripts/` in section 4.3; no contract section changes), `docs/install.md`.

---

## WP19 — FRITZ! room sensor and window contact

**Goal.** A home with FRITZ! devices only has what a Zigbee home has: each room regulated on, and shown at, the temperature away from the radiator, its humidity, and the window pause from a contact, with FRITZ!Smart Control 440 room sensors and FRITZ!Smart Control 350 window contacts on the FRITZ!Box, simulated and tested as everything else is (work package 18).

**Background.** The owner's home is the one of work package 18: a FRITZ!Box 6660 Cable and three FRITZ!Smart Thermo 302, no Zigbee. The living room's thermostat sits in a cove and reads too high, so the room stays cooler than its target; the owner plans to buy FRITZ!Smart Control 440 room sensors, mainly for that, and decided on 5 December 2026 to have this package built. Work package 13, a setpoint correction in `cave_heating` for thermostats without an input, is not built. Until then the package was an outline (28 November 2026) that asked for its sources to be read again when it starts. Read on 5 December 2026:

- **AVM's knowledge base article 3422**, now titled "Am Smart-Home-Gerät gemessene Temperatur anpassen" (its version for the FRITZ!Box 6660 Cable on fritz.com, whose text the page loads by script from `fritz.com/apps/knowledge-base/…`). Its section 3, "Anderen Temperatursensor nutzen", recommends the FRITZ!DECT 440 or FRITZ!Smart Control 440 as an external temperature sensor, placed where the room's temperature is to be measured and away from devices that make heat, and says how: **Smart Home**, **Geräte und Gruppen**, the thermostat's edit button, under **Temperaturabweichung (Offset)** the option **Automatische Offset-Anpassung mittels externem Temperatursensor**, the sensor from the drop-down list, **Übernehmen**. It does not say how often or by how much the box changes the offset, nor whether the thermostat then reports its reading with the offset.
- **AVM's knowledge base article 3391**, "Fenster-auf-Erkennung für FRITZ!-Heizkörperregler nutzen", which the outline did not name: the thermostat's own window detection "ist immer und für jeden einzelnen Heizkörperregler aktiv"; its settings are a sensitivity (`hoch`, `mittel`, `niedrig`: a drop of 0.7, 1.1 or 1.9 K within 2 minutes) and the minutes the valve stays closed (1 to 120, 10 by default); a FRITZ!Smart Control 350 can be chosen under **Fenster-auf-Erkennung für Heizkörperregler** in the contact's profile, and the thermostat then learns of it "erst nach ca. drei Minuten". It matters because the guides told the owner to switch the detection off in a room with a contact, which the article does not offer.
- **Home Assistant core pull request 54597**, "Add Fritz!DECT 440 humidity sensor", merged on 30 September 2021: in its final form it gives a humidity sensor to every FRITZ! device that reports a humidity.
- **Home Assistant's FRITZ!SmartHome documentation** (the page of 2026.12.0): the integration polls the box every 30 seconds because the box's interface has no push, and "can't support the main features of event-based devices like the FRITZ!Smart Control 350 door/window contact sensors or the FRITZ!Smart Control 440 buttons"; such devices "cannot be controlled or used via this integration, but their sensors can still be integrated". Core issue 142506 (a FRITZ!Box on FRITZ!OS 8.02) shows what a real 350 is in the box's device list: a main device with the battery and a unit `<AIN>-1` with the alarm; core pull request 142845 (April 2025) puts both on one device.
- **The code at the pinned versions**, Home Assistant 2026.11.3 and `pyfritzhome` 0.6.21: a 440 gives `sensor.<name>_temperature`, `sensor.<name>_humidity` and `sensor.<name>_battery`, and nothing for its buttons; a 350 gives `sensor.<name>_battery` and, from its unit, `binary_sensor.<name>_alarm` with the device class `window`, on while the box reports the alarm state 1. Every entity is written at every poll, so Home Assistant records a report every 30 seconds whatever the device sent; an entity is unavailable while the box reports its device as not present. FRITZ!'s interface document (`AHA-HTTP-Interface.pdf`, 05.08.25) calls the alarm state the "letzter übermittelter Alarmzustand" and does not say which value is open.

**The decision: both, for different jobs.** Only the FRITZ!Box can make a FRITZ!Smart Thermo 302 regulate on another temperature: the thermostat accepts none from Home Assistant, and the setpoint correction of work package 13 is not built and would be a second brain beside the box's own (concept section 5.6). So the box's automatic offset from the 440 is what brings the cove room to its target. It changes the thermostat's offset, not its target, so the controller never takes it for a hand change (concept section 5.5). `heating.yaml` names the same 440 as the room's `temperature_sensor` and `humidity_sensor`: the room then shows the temperature that is regulated to, the prompt to air on high humidity works, and the statistics of work package 14 count the right temperature; while the 440 is unavailable the room falls back to its thermostats' readings (concept section 5.4). Either alone falls short: the box alone leaves the room without a humidity and shows the thermostat's reading, with the offset or without it (not documented); `heating.yaml` alone shows the true temperature while the thermostat goes on regulating to its own, too high, reading. The window pause comes from the 350 under `windows:`, as from any contact, which keeps a room's contacts in `heating.yaml` and its pause in `binary_sensor.cave_<room>_window_open`, where work package 14 reads them; the box's own link from the 350 to the thermostat stays unset, so that one airing is not handled by two brains.

**Deliverables**

- **The fake FRITZ!Box** gains two devices, from the sources above and the client library at the pinned version, every assumption marked:
  - the **FRITZ!Smart Control 440**: its room's temperature in 0.1 K and humidity in whole percent, a battery, four buttons that are never pressed, `functionbitmask` 1048864 as in `pyfritzhome`'s own test data for a 440 with humidity; present or not;
  - the **FRITZ!Smart Control 350**: a main device (`functionbitmask` 1, battery) and its unit `<AIN>-1` (`functionbitmask` 8208, `etsiunitinfo` with the unit type 514, `alert` with `state` and `lastalertchgtimestamp`), as in issue 142506; the window it sits on, open or closed, through which the room loses heat; present or not, both together;
  - the **automatic offset**: a thermostat may name a 440 of its room as its external sensor; the box then sets the thermostat's offset to the difference between the 440 and the thermostat's own reading, in 0.5 K steps, at each step of the simulator, and the thermostat regulates on its reading with the offset and reports that reading and the offset. How often and in which steps a real box does it, and whether it reports the reading with the offset, are not documented: they become open points of concept section 12 and of the hardware acceptance;
  - a thermostat whose own sensor reads a fixed amount above the room besides the radiator's warmth, as in a cove.
- **The simulated home** (`home.yaml`): the models `FRITZ!Smart Control 440` and `FRITZ!Smart Control 350`, and for a FRITZ!Smart Thermo 302 the optional keys `external_sensor` (the name of a 440 in the same room) and `sensor_bias` (K); each wrong use refused with its field. The control API's existing calls reach the new devices: the window of a 350, the availability and the battery of both, their state.
- **Device tests** in `tests/devices/`, with the two devices as columns of the matrix (`tests/devices/capabilities.py`) and a FRITZ!Smart Thermo 302 as the room's thermostat:
  - the entities Home Assistant creates for each, with their entity IDs, and one device per 350;
  - the battery level of both;
  - the 440 as the room's temperature and humidity, within a poll of a change;
  - the 440 in a steady room for twelve hours stays fresh, because every poll is a report; the 440 reported not present makes the room fall back to the thermostat's reading, and back;
  - the 350 starting and ending the window pause, with the poll's delay; the 350 reported not present while open, with the grace and the problem sensor; answering closed after the grace;
  - the box regulating on the 440: a thermostat that reads 1.5 K high in a cove holds the room clearly below its target without the offset and within the thermostat's proportional band of it with it (the simulated thermostat opens its valve in proportion to the difference, so it settles somewhat below any target), and the box's offset changes send no command and make no override.

  Rows that do not apply to a column say why, as the matrix demands.
- **A FRITZ! home with sensors** in `tests/fritz_home/`: the home of work package 18 with a 440 (with the box's automatic offset) and a 350 in the living room and a 350 in the bedroom; its `heating.yaml` is the second example for such a home in the pairing guide, kept the same by the document check. It starts with every room at its target and no problem, the commands asserted exactly; the living room shows the 440's temperature and humidity; an airing with a 350 pauses that room and no other, with the commands asserted; the thermostat's own window detection firing during that airing, in both ways the fake box can report it, ends with the room at its target and no problem, the commands asserted; with the notification package: high humidity from the 440, a window left open, a low battery of a 350 and an unavailable 350.
- **Guides**: `docs/pairing.md` (registering the 440 and the 350, their names and entity IDs, the box's automatic offset with the labels read on 5 December 2026, the second example `heating.yaml`, what the thermostat's own window detection does beside a contact and that it cannot be switched off, only made less sensitive, and the box's link from a 350 to a thermostat left unset, with why); `docs/hardware.md` and `README.md` (what to buy for a FRITZ!-only home that wants a room sensor and contacts, with prices and their date); `docs/hardware-acceptance.md` (what a real box answers: whether the alarm state 1 is open, how fast the 350 and the 440 reach Home Assistant, how long a silent 440 or 350 stays present, how the automatic offset behaves and whether the thermostat reports its reading with it; and point 1.2, whose advice to switch the detection off is replaced); `docs/devices.md` (the new rows); `docs/dashboard-and-notifications.md` (what such a home is notified about with the new devices); `sim/README.md` (the devices, the keys, their sources and assumptions).

**Acceptance**

- The fake box's XML for both devices is read by `pyfritzhome` 0.6.21 itself in `tests/sim/`: features, values, the 350's unit and its device, not present, and the automatic offset.
- Each test of the device rows and of the FRITZ! home fails when the rule it stands for is broken; the pull request lists the breakages tried.
- `cave_heating` and `heating.yaml` need no new key: a home without the new devices behaves exactly as before, and the existing tests pass; the shared rows of `tests/devices` gain a FRITZ! case beside their Zigbee one, which stays as it was.
- The pipeline is green, with the device matrix.

**Paths:** `sim/cave_sim/fritz/`, `sim/cave_sim/home.py`, `sim/cave_sim/runtime.py`, `sim/cave_sim/testing/` (the FRITZ!SmartHome entry set up for a box with any device), `sim/README.md`, `tests/sim/`, `tests/devices/`, `tests/fritz_home/`, `tests/docs/`. Shared: `docs/pairing.md`, `docs/hardware.md`, `docs/hardware-acceptance.md`, `docs/devices.md`, `docs/dashboard-and-notifications.md`, `README.md`, and `docs/concept.md` (R2, the products of section 3.1, the FRITZ! row of section 5.6, the fake FRITZ!Box of section 8, the open points of section 12 and the sources of section 16; no contract section changes). The demo home is not changed: the dashboard and the notifications use only `cave_heating`'s entities, which do not depend on the device family, and the end-to-end job would spend minutes on nothing it does not show today. A defect the new devices show in `cave_heating` or the notification package is fixed in the same pull request when the fix is small, with a test; otherwise it becomes an issue and a strict expected failure.

## WP14 — Heating insights

**Goal.** The owner sees where the heat goes: per room and day, how long the room called for heat and how long its windows were open, as figures that say what they do not know, kept as long-term statistics, on a view of the heating dashboard of their own, and once a week as a notification; never as energy (concept section 5.8, requirement R2).

**Background.** Defined in the first plan as a later package that waited for real thermostats. The owner's three FRITZ!Smart Thermo 302 have run since late November 2026, and on 5 December 2026 he asked for it to be built. His home has FRITZ! thermostats only: no room sensor, no window contact, and a thermostat that reports neither whether its valve is open (`hvac_action`) nor a temperature away from the radiator; the living room's sits in a cove and reads high. So "called for heat" cannot be read from a valve, and is judged the way the thermostat itself regulates, by its own reading against its target, wherever no thermostat of the room reports what it does; and "windows open" can come only from what Home Assistant knows, which in his home is the FRITZ!SmartHome integration's "Open window detected" sensor of each thermostat, the thermostat's own guess. That sensor must not go under `windows:` (`docs/pairing.md`, "The window pause without a window contact"), so the insights get a key of their own for it, per room, beside the contacts of `windows:` that work package 19 may add. Work package 28 counts per room the hours its radiators were wanted on (`sensor.cave_costs_<room>_heating_hours`), which concept section 15.7 needs for its weight and which exists only with a cost configuration; it is a different figure (a room wanted on at its eco target in a warm room does not call for heat), so this package adds its own and does not duplicate that one. The automatic summer mode of work package 32 switches the home mode to `off` by itself; the insights count that time as not calling, and say so rather than send an empty summary every summer week. Work package 13, which would change what a FRITZ! thermostat is sent, is not being built.

**Deliverables**

- **The rules I1 to I7 of concept section 5.8** as a pure module `insights.py` without Home Assistant imports beside `logic.py` and `summer.py`, driven by the runtime: what counts as calling for heat and as a window open, and when either is unknown (I1, I2); the days, with clock changes, the time Home Assistant was stopped or still starting, and a long outage (I3); the figures with the hours not known beside them, and none rather than zero for a day of which nothing is known (I4); the weekly summary (I6); what a restart and a reload keep (I7). The insights read what the controller decided and change nothing (I5).
- **The configuration**: the optional `insights:` block (`summary`, `summary_time`), the room key `window_detection` and the timing value `insights_day`, validated by `./cave apply` with each error named by its field, among them: a `window_detection` entity that is not a `binary_sensor` or `input_boolean`, one listed twice or also under `windows`, `window_detection` without `insights`, a `summary_time` that is not `HH:MM`, `insights_day` below 30 seconds. `heating.yaml` stays at version 1; a file without the new keys behaves exactly as before. The pull request writes the keys and entities into concept sections 5.1 and 5.2 (a contract change) and the rules into a new section 5.8.
- **The entities**, only while `insights` is configured: per room `sensor.cave_<room>_heat_call_time`, and, only for a room with `windows` or `window_detection`, `sensor.cave_<room>_window_open_time`: today's hours, device class duration, state class `total` with `last_reset` at the start of the day, so that Home Assistant keeps their hourly long-term statistics past the recorder's purge; unknown while nothing of today is known; attributes `days` (the last 14 completed days, each `date`, `hours` or none, `unknown_hours`), `unknown_hours` (today's), and `basis` (calling for heat: `thermostat` or `temperature`) or `sources` (windows). Names in English and German. A reload that drops `insights` or a room's window source removes the entity with it.
- **The weekly summary** of I6, sent by the integration through `script.cave_notify` (or as a persistent notification while it does not exist), as the summer mode's notifications are.
- **The insights view**, the last view of the heating dashboard, generated by `./cave apply` from the applied `heating.yaml` only while `insights` is configured, with built-in cards only: a statistics graph of the hours called for heat per day and room, one of the hours with windows open for the rooms that have a source, a table of today, yesterday and the last seven days per room with the days and hours not known, and the sentence that these are durations and not energy. After the costs view where there is one.
- **The demo home**: `insights:` with `insights_day` in seconds, and its FRITZ! rooms' "Open window detected" sensors under `window_detection`. The FRITZ! home of work package 18 gets the same in its tests (`tests/fritz_home/test_insights.py`); its `heating.yaml`, which the pairing guide quotes whole, stays as it is, and the guide shows the two keys in a block of their own.
- **Documentation**: the integration's README (keys, entities, rules, how far the durations can be trusted); `docs/dashboard-and-notifications.md` (the view and the weekly notification, with the sentence that they are durations, not kWh); `docs/pairing.md` (in a home without contacts, the "Open window detected" sensor under `window_detection` and why not under `windows`); `docs/demo.md`.

**Acceptance**

- For every rule I1 to I7 and every clause, a test in the pure module with simulated time that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among them: a thermostat that reports `heating` calls also above its target, one that reports `idle` does not also below it, and only where none reports does the temperature decide; the radiators off by `summer`, `room_off` and `window` do not call; no available thermostat, or no temperature, is unknown; a window source `on` among others that are unavailable is open, all `off` closed, `off` beside an unavailable one unknown; a room without a source has no window figure at all; the two clock changes, with 23 and 25 hours; a day of which nothing is known has no figure, and a day half known has its known hours and the other half as not known; Home Assistant stopped over midnight; an outage of weeks keeps the days kept and does not visit every day; a reload keeps the rooms that stay and starts a new room's figures; the summary on Monday at its time for Monday to Sunday with the week before, once, after a start later in that week, not for a week of which nothing is known, not for a week entirely in the home mode `off`, naming the hours in `off` for a week partly in it, not at all with `summary: false`.
- **In Home Assistant**, with `cave_heating` on fake thermostats: the entities with their device class, unit, state class, `last_reset` and attributes; a room without a window source has no window entity; a thermostat reporting `hvac_action` and one that does not, a window contact and a `window_detection` sensor that pauses nothing (the thermostats receive no command for it); the summer mode's `off` counted as not calling; a restart in the middle of a day continues it with the stop as not known; a reload that removes `insights` removes the entities; the weekly notification through `script.cave_notify` with its text; Home Assistant's recorder compiles long-term statistics of the sensors (`statistic_during_period` gives a day's hours as its change).
- **On the FRITZ! home of work package 18**, with the fake FRITZ!Box: a room's own reading below its target counts as calling for heat and at it does not; the thermostat's own window detection counts as windows open through `window_detection` while the room's heating receives no command for it.
- A home without `insights` has no new entity, view or notification, and the heating's existing tests and the dashboard's golden files pass unchanged.
- The dashboard generator's tests: the view only with `insights`, after the costs view, with the window graph only for rooms with a source; its table rendered by Home Assistant's template engine against set states, with unknown days shown as unknown and not as zero.
- End to end on the demo: a window opened in the living room shows as minutes open on `sensor.cave_living_room_window_open_time`; the browser check shows the view without error cards.
- The pipeline is green with the device matrix and the end-to-end job.

**Paths:** `custom_components/cave_heating/` (the new pure module `insights.py`, `runtime.py`, `sensor.py`, `schema.py`, translations, README) with `tests/cave_heating/`, `tools/render_dashboard.py` with `tests/tools/` (golden files and templates), `sim/demo/heating.yaml` with `tests/demo/`, `tests/fritz_home/`, `tests/e2e/`. Shared: `docs/concept.md` (sections 5.1 and 5.2, a new section 5.8, section 6 for the view and the notification, and the line of section 11 that names this package), `docs/dashboard-and-notifications.md`, `docs/pairing.md`, `docs/demo.md`.

---

## WP36 — Bluetooth room sensors

**Goal.** A room's real temperature and humidity from a cheap Bluetooth thermometer, read by Home Assistant's own Bluetooth integration through the server's adapter or an ESP32, as an option that a server not asked for it does not see at all; and a guide from the purchase to the FRITZ! thermostat's offset (concept sections 3.1, 10 and 11).

**Background.** The owner's server is the laptop of work package 35, on Debian 13 and Wi-Fi only. Its card, an Intel Dual Band Wireless-AC 3165, has Bluetooth (USB `8087:0a2a`, `hci0`); BlueZ was removed when it was set up. Home Assistant runs in Docker on the host's network and has no D-Bus and not the capability `NET_ADMIN`, which the owner decided on 2 December 2026; its Shelly integration logs a Bluetooth `PermissionError` that the garage guide accepted. The sensors are Xiaomi LYWSD03MMC with pvvx's custom firmware, which sends BTHome. `heating.yaml` already takes any sensor entity as a room's `temperature_sensor` and `humidity_sensor`, so `cave_heating` needs nothing. FRITZ! thermostats take no external temperature: the first use is to show the room's real temperature and to find the offset (Temperaturabweichung) to set in the FRITZ!Box. Home Assistant scans passively only with BlueZ's experimental interfaces, and asks a container for `/run/dbus` and `NET_ADMIN` and `NET_RAW`.

**Deliverables**

- **Bluetooth on the host, only when asked**: `scripts/provision-host.sh --bluetooth` installs Debian's `bluez`, a drop-in of `bluetooth.service` (`scripts/systemd/bluetooth.service.d/cave-passive-scanning.conf`) that starts `bluetoothd` with `--experimental`, and enables the service, restarting it when the drop-in changed. Without the option nothing of it is installed, also on a machine with an adapter; the pull request says why not by the adapter. Once the drop-in is there, every run keeps it as the release has it; none removes it. Idempotent, and in the dry run.
- **`cave-bluetooth`**, from `scripts/host/`, installed on every server: the adapters with their USB ids, rfkill, BlueZ, the service, passive scanning, whether Home Assistant's container is given Bluetooth, the Wi-Fi's band. It changes nothing.
- **The container's access**: `compose.bluetooth.yaml`, an overlay that gives `homeassistant` exactly what Home Assistant's documentation asks of a container, `/run/dbus` read-only and `NET_ADMIN` and `NET_RAW`, and nothing more. It is not part of `compose.yaml`: the owner links it as `compose.override.yaml`, which every `cave` command and the update already honour. A server without it starts as before.
- **The guide**, `docs/bluetooth-sensors.md`: which sensor to buy and how to tell a bad unit; flashing with TelinkMiFlasher; Bluetooth on the server and for Home Assistant, with what the grant means; adding the sensors and naming them in `heating.yaml`; the FRITZ! thermostat's offset by the sensor; Wi-Fi and Bluetooth on one card, with a check before and after and ways back; an ESP32 as a Bluetooth proxy instead. Every statement about hardware, firmware or Home Assistant has its source, or says it is not confirmed.
- **Documentation**: a section of `docs/hardware-acceptance.md`; `docs/operations.md` (a section on Bluetooth and the rehearsal's table), `docs/install.md` (step 4 and "A laptop"), `docs/hardware.md`, `README.md`; concept sections 3.1, 4.3, 10, 11, 12 and 16.

**Acceptance**

- **Provisioning**, in `tests/ops/`: without the option, an adapter is left alone and no call is made; with it, `bluez` installed, the drop-in, `daemon-reload`, the service enabled and restarted; a second run makes no call; a run without the option keeps the drop-in and puts a changed one back with a restart; a stopped service is restarted and a disabled one enabled; without an adapter the service is enabled and not restarted. The drop-in's lines exactly.
- **`cave-bluetooth`**, in `tests/ops/` on a fake `/sys/class` with `dpkg-query`, `systemctl` and `iw` faked: adapters on USB and UART, none, rfkill soft and hard, BlueZ missing, passive scanning offered or not, the container given Bluetooth or not, the Wi-Fi's bands.
- **Compose**: the overlay is exactly the D-Bus mount and the two capabilities; `compose.yaml` has none of them, no device and no privilege; `compose.override.yaml` is not in the repository and is ignored.
- **The pipeline's dry run**: without `--bluetooth` no Bluetooth in the plan, with it BlueZ and the drop-in, and nothing changed.
- **The server rehearsal**: in `provision`, no BlueZ without the option; with it, on a machine without an adapter, BlueZ whose `bluetoothd` takes `--experimental`, the drop-in loaded with it and root's, the service enabled and not failed, `cave-bluetooth`'s report, and a later run without the option keeping it; in `install`, Home Assistant's container from `compose.yaml` without D-Bus, `NET_ADMIN` or `MKNOD`, and with the overlay on the host's system bus with BlueZ on it and both capabilities.
- What needs the adapter, the sensors and the FRITZ!Box is the checklist's: the pull request says which is which.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which start because `scripts/` and `tests/e2e/` change.

**Paths:** `scripts/host/cave-bluetooth.sh` (new), `scripts/systemd/bluetooth.service.d/` (new), `scripts/provision-host.sh`, `compose.bluetooth.yaml` (new), `docs/bluetooth-sensors.md` (new), `tests/ops/` (Bluetooth, the units and their installation), `tests/server/02-provision.sh` and `03-install.sh`. Shared: the provision-host dry run in `ci.yml`'s job `lint`, `homeassistant/configuration.yaml` and `tests/e2e/check-ha-log.sh` (comments only), `tests/docs/test_documentation.py` (the new path), `docs/hardware-acceptance.md`, `docs/operations.md`, `docs/install.md`, `docs/hardware.md`, `README.md`, `docs/concept.md` (sections 3.1, 4.3, 10, 11, 12 and 16; no contract section changes).

---

## WP37 — The forecast ends summer early

**Goal.** When the forecast says that today and tomorrow will be cold, the heating season begins just after midnight instead of after two measured cold days, and the summer mode's own `off` returns to `auto`; the forecast never begins summer and never sets or ends `unknown` (concept section 5.7, rule S10).

**Background.** Work package 32 built the automatic summer mode on measured days only: the season becomes `heating` after `heating_days` (2) days whose mean is below `heating_below` (14 °C), so a cold front in September leaves the heating off for two cold days. The owner asked on 6 December 2026 to use the forecast for this and agreed to the reasoning in concept section 5.7: the two mistakes cost differently (heating off too early leaves the flat cold; heating on too early costs almost nothing, because the thermostats regulate on the room's temperature), and a forecast two or three days ahead is least reliable in spring and autumn. So the forecast may only end summer. Met.no's entry already fetches the complete forecast with every request (R1), so nothing more is sent.

**Deliverables**

- **Rule S10** in the pure module `summer.py`: a forecast day's mean from the hourly forecast (each value standing for its hour, valid when the hours cover `min_coverage` of the day, as S1), and the judgement: while the season is `summer`, the running day and the next `forecast_days` − 1 days all below `heating_below` make it `heating`, with S5, S6 and S9 as for S3, the warm streak started again, and nothing else.
- **The runtime**: at a judgement of S4 that finds `summer` and leaves it, once per running day, with a `weather` entity as `outdoor_temperature` that has a fresh value and an hourly forecast, and calendar days, the controller asks `weather.get_forecasts` (type `hourly`) with a timeout of 10 seconds and judges the answer; without a usable forecast it does nothing and tells nothing.
- **The configuration**: the key `summer.forecast_days` (2; 0, 1 or 2; 0 uses no forecast), validated by `./cave apply` with its field named; concept sections 5.1 and 5.7 and R1.
- **The notification** `cave_heating_summer_mode` says that the forecast caused the change and gives its days' dated means.
- **Documentation**: the integration's README (the key and the rule), `docs/dashboard-and-notifications.md` (the notification), the demo's `heating.yaml` (why the key does nothing there).

**Acceptance**

- In the pure module: a forecast day's mean and its coverage, the 23- and 25-hour days, hours outside the days and duplicated hours; a cold forecast ends summer; a forecast day at or above `heating_below`, or with too few hours, or missing, ends nothing; `forecast_days` 1 and 0; the forecast never begins summer and never ends `unknown`; summer returns only after `summer_days` new measured warm days; a hand `off` stays (and the heating season is told), a hand `auto` loses its hold, `away` stays; the forecast counts in no streak; what it set is restored after a restart.
- In Home Assistant, with a fake weather entity that answers `weather.get_forecasts`: the change just after local midnight with the thermostats' commands and the notification, asked once a day; a mild forecast changes nothing and the next day's is asked; `forecast_days` 1; a forecast that is off, missing, failing, too short, empty or never answering changes nothing and logs no fault, and the measured days still decide; an unavailable entity, a sensor as the source and days of a minute ask nothing; the day the measured days begin summer the forecast is not asked.
- With the real Met.no integration on the FRITZ! home (work package 18): its 48 hourly steps, read through `weather.get_forecasts`, end the summer mode's `off` just after midnight, every thermostat receiving exactly the command of section 5.5 for `auto`, and Met.no asked no more often than before.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green.

**Paths:** `custom_components/cave_heating/` (`summer.py`, `runtime.py`, `schema.py`, README), `tests/cave_heating/`, `tests/fritz_home/` (`metno.py`, `test_weather.py`), `sim/demo/heating.yaml` (a comment). Shared: `docs/concept.md` (R1, sections 5.1 and 5.7), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

---

## WP38 — Learning pre-heat

**Goal.** Each room that takes part is warm when its comfort period begins, not some time after: the system learns per room, from its own warm-ups, how long the room takes to reach its comfort temperature, and starts heating that much earlier, never more than `max_lead`, keeping out of the boiler's night once warm-ups have shown it, never against a hand change, away, summer or a room switched off, and not at all while a room's data is missing or doubtful (concept section 5.9, rules P1 to P12, requirement R2).

**Waits for:** nothing but this plan's approval. The owner decided on 6 December 2026 to have it built in December, right after that, with the switch off, so that it starts learning at once (concept section 5.9, decision 6); his other answers are recorded there as decisions too: `max_lead` 2 hours, the bedroom left out, the boiler's day learnt rather than entered, the switch off at first, and room sensors before pre-heat acts. The build needs no data from the home: every test runs on the simulator, and the owner's readings never go into the repository. The pre-heat learns live from the day it is installed (P4), so the data decide only when each room becomes ready, not when the package can be built.

**Readiness, for information.** A room becomes ready after `min_samples` (8) usable warm-ups. How soon a room gets there can be judged from its history in Home Assistant: a room whose history of `sensor.cave_<room>_reason` shows, over two weeks, at least 12 changes from `eco` to `comfort` at which `climate.cave_<room>` was at least 1.0 K below its comfort temperature (1.5 K for a room without a room sensor), with the home mode `auto`, no window open in the half hour around it, and the room's temperature reaching its comfort temperature less 0.2 K before the reason left `comfort`, will be ready about two weeks after installation. A room that seldom shows such a change (one that hardly cools at eco, or whose comfort period ends before it is warm) stays `learning` longer, and runs its plain schedule meanwhile. In the owner's home a room acts only once it has a room sensor (concept section 5.9, decision 5), so its readiness counts from the day the sensor is added.

**Background.** The owner approved this as a plan on 6 December 2026. Concept section 5.7 deferred an adaptive start until there were measurements, and section 5.8 says that the insights' figures do not measure a warm-up: they count how long a room called for heat in a day. What they read does: the room's reason, its temperature and its windows. So the pre-heat records its warm-ups itself, live; it does not read the recorder. The owner's home sets the hard parts: FRITZ!Smart Thermo 302 thermostats that receive a target about 3 minutes after it is sent and report a reading in 0.5 K steps next to the radiator (no room sensor yet; work packages 19 and 36 offer one), and a landlord's gas boiler with a night setback whose times the owner does not know, which without a guard would make every slow morning raise the rate until each pre-heat starts at `max_lead`. So P6 learns the boiler's day from the warm-ups themselves, and `heat_hours` is only an optional override. The owner decided on 6 December 2026 that pre-heat acts only in rooms with a room sensor, which he adds later, that the bedroom stays cool and takes no part, and that the switch starts off. The boiler also follows the outdoor temperature with its heating curve, so the model is one median rate per room; the outdoor temperature of work package 32 is recorded with each warm-up for a later package and used for nothing else. His schedules are the kind pre-heat is for: the living room from 06:00 to 23:00, the bedroom from 06:30 to 08:00 and from 20:30 to 22:30, eco in between. Pre-heat is a new row of the decision table of concept section 5.3, so it changes `cave_heating`'s contract (sections 5.1 and 5.2) and what the costs and the insights count as wanted on.

**Deliverables**

- **Rules P1 to P12** as a pure module `preheat.py` without Home Assistant imports beside `logic.py`, `summer.py` and `insights.py`, driven by the runtime: the lead and the start, with `heat_hours`, the no-heat times and `max_lead`, and the end at the comfort start plus `preheat_check` at the latest (P2); what prevents and ends a pre-heat, and a boost that holds nothing off (P3); a warm-up from start to reached or not reached, with the reach level from the room's shortfall of the last 7 days, capped at 1.0 K and applied to the comfort temperature now, the minutes to each 0.1 K so that a changed reach level judges it again, its first rise timed from the thermostats' confirmation, and the rise it needs on each basis (P4); every discard cause of P5, in its order; the no-heat times, with the usual first rise from warm-ups begun at a comfort start and never below `dead_time`, the heat arrival, the samples inside a new no-heat time reclassified, the second morning before an end at or after a comfort start takes effect, every no-heat time ended by any room's heat arrival inside it, the home's no-heat time only from two rooms, and the probes (P6); the median rate with its outlier rule and the floor of the scaled deviation (P7); the rule that a room without a `temperature_sensor` learns and shows but is pre-heated only with `preheat: true` (P10); `learning`, and `doubtful` with its four causes, checked every day, and how each clears (P8); what a restart and a reload keep (P11). Every function takes the time as an argument.
- **The decision table**: the row of P1 in `logic.py`'s `decide`, between away and the schedule, and the reason `preheat` in the reason sensor's options and translations. A home without `preheat` decides exactly as before.
- **The runtime**: the schedule's `next_event` read from its state at each evaluation; an evaluation at least every `preheat_check` while a comfort start lies within `max_lead`, and at the comfort start plus `preheat_check` of a pre-heat that runs; the warm-ups fed after every evaluation from what the controller already knows (reason, temperature and its basis, window sources including `window_detection` and the pause, each thermostat's state of the problem sensor, home mode, presence, and the outdoor temperature where it is configured); the pre-heat that runs, the warm-ups and the no-heat times stored in the state file (P11).
- **The configuration**: the optional `preheat:` block (`max_lead`, `dead_time`, `margin`, `min_rise`, `min_samples`, `heat_hours`), the room key `preheat` and the timing value `preheat_check`, validated by `./cave apply` with each error named by its field, among them: a duration outside its range, `heat_hours` that does not parse or ends before it starts, `min_samples` outside 3 to 30, a room `preheat` that is not a boolean, a room `preheat: true` whose `schedule` is missing or is not a `schedule` entity (an `input_boolean` or `binary_sensor`), the room key without the block. `window_detection` is accepted with `preheat` as with `insights`. `heating.yaml` stays at version 1. The pull request writes the keys and entities into concept sections 5.1 and 5.2 (a contract change), inserts the row into section 5.3, and moves section 5.9 from planned to built.
- **The entities**, only while `preheat` is configured: `switch.cave_preheat` (restored, off the first time, unless the owner answered otherwise), and per room that takes part `sensor.cave_<room>_preheat` with the states and attributes of concept section 5.9, `start`, `lead`, `minutes_per_kelvin` and `warmups` among the entity's unrecorded attributes. Names in English and German. A reload that drops `preheat`, or a room's part in it, removes the entities with it.
- **The notifications** of P9 through `script.cave_notify` (or as a persistent notification while it does not exist), with the id `cave_heating_preheat`, as the summer mode's are.
- **The costs and the insights**: `custom_components/cave_costs/counters.py` counts the reason `preheat` as wanted on, at its target, and the calculator treats its hours as the comfort setpoint's (a changed comfort temperature changes them, as it changes the comfort hours); the insights' I1 counts it as wanted on (it is a row that wants the radiators on, so `insights.py` may need no change: a test shows it).
- **The simulator**, as options that are off by default, so that the costs' seasons of work package 28 and their tests stay as they are: a valve with integral action (a proportional band of 1 K and an integral time of 40 minutes, with anti-windup), as real valve controllers have, so that the reading it regulates on reaches its target; a FRITZ! thermostat that regulates on its own reading next to the radiator (the existing bias of 2 K times the radiator's warmth, reported in 0.5 K steps) beside a separate room sensor (0.1 K), which is the owner's planned setup, and a thermostat fed the room sensor, which only a thermostat with an `external_temperature` input is; a radiator that starts to warm 8 minutes after the valve opens with the boiler on and warms with a time constant of 12 minutes; a 3-minute delay before a FRITZ! thermostat has a new target; a boiler day (`heat_hours` of the home in `home.yaml`), outside which the radiators give no heat, as the owner's home showed; and a radiator that gives no heat until a given time on given mornings, as with a stuck valve pin. The rooms of one home run side by side, and what a morning teaches is applied after every room has run it, so that the home's no-heat time and one room's fault are tested as P6 states them. Together these make the first rise of a FRITZ! thermostat's reading come 12 to 22 minutes after the boiler starts, as the owner saw about 15, and the room sensor's first 0.5 K come 30 to 43 minutes after it (in the scratch runs of the plan's pull request). The synthetic seasons of `sim/cave_sim/season.py` drive a schedule with pre-heat in steps of one minute, over 31 days and over 75, so that the tests know when the room really reached its reach threshold. Every new assumption marked, as in `sim/README.md`.
- **The dashboard**: a line per room with `sensor.cave_<room>_preheat` on its card, and `switch.cave_preheat` in the header, generated by `apply` only while `preheat` is configured.
- **The owner's home in the guide**: `docs/pairing.md` shows for a FRITZ! home a `preheat: {}` block and the bedroom's `preheat: false`, in a block of its own as work package 14 did, so that the example the document check compares with `tests/fritz_home/` stays whole.
- **The demo home**: `preheat: {}`, every default. The demo's schedules and minute-long days cannot show a two-week learning, so the end-to-end check only turns `switch.cave_preheat` on by a service call and the browser check shows that the entities exist.
- **Documentation**: the integration's README (keys, entities, rules, what the model can and cannot know, how the boiler's day is learnt and shown, that the system finds it by itself and `heat_hours` is only an override, that a room whose radiator always gets its heat late (at the end of the pipe, say) learns its usual first rise only from warm-ups begun at the comfort start, so that its slow start is not taken for the boiler's night, with the test morning as an optional tip, how to switch it off); `docs/dashboard-and-notifications.md` (the line, the switch, the notifications); `docs/pairing.md` (that a room sensor gives pre-heat the room's own temperature, and that `window_detection` serves the pre-heat as well); `docs/demo.md`; `docs/costs.md` (the reason `preheat`).

**Acceptance**

- For every rule P1 to P12 and every clause, a test in the pure module with simulated time that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among them: the lead from `dead_time`, the rate, the kelvin to go and `margin`, cut at `max_lead`, and none for a room already warm; a start that falls before `heat_hours` or in a no-heat time moves to its end, and is dropped when that is not before the comfort start; a pre-heat that runs on when the room is warm before the comfort start, and one that ends at the comfort start plus `preheat_check` although the schedule still shows `off`; each condition of P3 that prevents a start and each that ends a pre-heat; an override that holds pre-heat off for that comfort start, and a boost that ends before it after which pre-heat starts; a window pause that ends none; a warm-up below `min_rise` is none, and on the basis `thermostats` one below `min_rise` + 0.5 K; every discard cause of P5 on its own, with the cause kept, including a `window_detection` entity in a home without `insights`; `not_reached` after 4 hours; a `no_heat` warm-up that finds a no-heat time from `max_lead` before the comfort start, rounded down to 5 minutes, to its heat arrival, rounded up, a later one that sets its end, and the samples a pre-heat began inside it turned into `no_heat`; a warm-up that another cause of P5 discards is never `no_heat`; the first rise timed from the thermostats' confirmation, so that a FRITZ! thermostat confirming 20 minutes late is not `no_heat`; an end at or after the comfort start that takes effect only on its second morning and until then leaves the time as it was, or none at all (not one cut at the comfort start); a heat arrival inside a no-heat time since it was last shown that ends it there, from the room itself or another, and one at or before its start that forgets it; one room's no-heat time, shown on any number of mornings, that applies to no other room; two rooms' no-heat times that make the home's, from the earliest start to the earliest end, applied to a third room that found none; a probe on the first pre-heat 14 days after the last late rise, never more than 30 minutes before the end, a late probe that sets the end and puts the next probe 14 days later, and one that rises in time that ends the time at its heat arrival and probes again the next morning; the notification when a no-heat time first applies and when its end has moved by 15 minutes or more, one message for all rooms it concerns, and none for a 5-minute step or a probe; a warm-up begun because someone came home inside a no-heat time is discarded; the usual first rise taken only from warm-ups begun at a comfort start or after a no-heat time, and never below `dead_time` on either basis (on the basis `thermostats` its steps of 0.5 K would make it shorter); a warm-up begun at the comfort start that rises late is a sample, not `no_heat`, and a room whose radiator is always slow to rise (its usual first rise an hour) finds no no-heat time where the boiler heats; the outlier rule leaves out one wild sample and keeps the rate within a minute per kelvin of the rate without it, and the floor of the scaled deviation keeps a room with eight identical rates from losing a ninth that differs by a minute; ready at `min_samples`, not one before; each cause of `doubtful`, counted as P8 says and checked every day (`scatter` after the outliers; `not_reached` over the last 12 that became a sample, an outlier or `not_reached`; `late` only over pre-heats started on time whose warm-up became a sample; `low_level` for a shortfall over 1.0 K, notified once with the shortfall, and cleared at 1.0 K); `late` set by three late pre-heats and cleared after three new samples while the room runs its plain schedule; a late pre-heat with a window pause in it, or held back by presence, does not count towards `late`; a changed `dead_time` changes every rate; the reach level from the shortfall of the last 7 days, a changed comfort temperature that moves it by the same amount, a room with fewer than 3 days of settled comfort judged at the comfort temperature less 0.2 K and doubtful as `not_reached` when it never gets there, and a stored warm-up judged again when the reach level changes; 60 samples kept, none older than a year; the two clock changes, with a comfort start in the 23- and the 25-hour day.
- **Against the simulator's room model** with the options above, in simulated time with steps of one minute, over 31 synthetic January days (`Weather(means={1: 0.9}, anomalies={(2027, 1): -1.0}, day_sigma=5.0)`, daily means from about −10 to +8 °C) for each of the seeds 3, 7 and 11, and over 75 days where named; room parameters `heating_per_hour` 6.0 and `loss_per_hour` 0.04, eco at 17.5 °C and comfort at 21 °C, comfort until 23:00, and no heat from 23:00 to 05:00 (the room's air falls to 13.8 to 15.0 °C by 05:00 on the coldest morning). One home of three rooms run side by side: a thermostat fed the room sensor (`room_sensor` basis), a FRITZ! thermostat with a room sensor (`room_sensor` basis, the owner's setup), and a FRITZ! thermostat alone (`thermostats` basis, `preheat: true`). Each home is run with pre-heat, with the plain schedule, and with comfort forced at the earliest start allowed (the larger of 05:00 and the comfort start less `max_lead`), which says on which days a room's true warm-up fits within `max_lead` and the boiler's day. The pull request of the plan ran a scratch model of exactly this, with the rules as concept section 5.9 states them, and found the figures in brackets; the package's tests assert the criteria:
  - every room is ready from day 8 or 9 and, checked every day after, never `doubtful` (the scaled deviation of P8 stays below half the median rate, at most 0.28 of it; no `not_reached` among the last 12; no `late`); the FRITZ! room with a room sensor settles 0.2 to 0.3 K below comfort, so its reach level is 20.7 to 20.8 °C;
  - a comfort start at 07:30, whose lead fits within the boiler's day: on at least 90 % of the days after the room is ready, it reaches its reach threshold no earlier than 45 minutes before and no later than 15 minutes after the comfort start (all days, between 36 minutes early and 1 minute early), with `heat_hours` `"05:00-23:00"` and without;
  - a comfort start at 06:00, one hour after the boiler's day begins: a room with at least 10 days whose true warm-up fits meets the same window on at least 90 % of them (the FRITZ! thermostat alone, 11 to 18 of 23 such days, all between 16 minutes early and on time); a room with fewer is held only to what follows (the thermostat fed the room sensor has 1 to 4, the FRITZ! thermostat with a room sensor none). On every day after the room is ready it is warm no later than under the plain schedule (0 to 68 minutes earlier; the plain schedule is 37 to 118 minutes late), and a day that does not fit starts exactly at 05:00 with `heat_hours`, and without it no earlier than the end of the no-heat time that applies, except a probe (P6) or a morning before a no-heat time applies to the room;
  - without `heat_hours`, no ratchet, over 31 days and over 75: each room with a room sensor finds a no-heat time within its first 6 mornings after it is ready (1 to 6 of its pre-heats started before 05:00 until then, the earliest at 04:03); from the morning a second room has one, the home's applies to all three rooms, the FRITZ! thermostat alone included, which finds none of its own; the end that applies lies within 5 minutes of 05:00 (04:55 to 05:05); after it is found, no pre-heat starts inside a no-heat time that applies, nor more than 20 minutes before 05:00, except a probe, and each room with a room sensor probes once in 31 days and 4 times in 75; the owner is told of it once per room in 31 days and in 75; the rate of each room with a room sensor after 75 days is within 10 % of its rate after 31 days (14.6 to 14.8 minutes per kelvin at both for the thermostat fed the room sensor, 18.5 to 19.7 and 18.5 to 20.0 for the FRITZ! thermostat with a room sensor), and within 15 % of the rate the same room learns with `heat_hours` over the same days (7 to 12 % above it, because its pre-heats start up to 5 minutes before the heat arrives); and on no day is a room warm later than under the plain schedule;
  - with a window opened before the comfort start on three days in the FRITZ! room with a room sensor, those warm-ups are discarded as `window`, its rate moves by at most 0.5 minutes per kelvin against the run without windows (at most 0.2), and the start on every other day that is not a probe moves by at most 5 minutes at 07:30 (at most 3.1) and by at most 10 minutes, one step of the estimated end of the no-heat time either way, at 06:00 (0 to 10);
  - a fourth room like the FRITZ! room with a room sensor, whose radiator gives no heat until 06:40 on two mornings in a row, against the same home with that room healthy: the other three rooms' starts move by at most 5 minutes (0 to 5), so the home's no-heat time is not extended; at 06:00 the faulty room's own time, reaching past the comfort start, takes effect only on the second morning and is then ended by the other rooms' heat arrivals (its earliest useful start stays at 04:55 to 05:10); at 07:30, where one such morning makes a time ending before the comfort start, the other rooms' heat arrivals end it at 05:50 to 06:10, and the room reaches its reach threshold within the window above on all its fitting days (36 minutes early to 7 minutes late); it is warm later than under the plain schedule only on the two mornings its radiator gave no heat.
- **In Home Assistant**, with `cave_heating` on the FRITZ! home of work package 18, its fake FRITZ!Box and fake time: pre-heat starts at the computed minute with the reason `preheat` and exactly one command per thermostat, the comfort target of section 5.5, and none other until the schedule's start, which sends nothing more; with `switch.cave_preheat` off no command before the schedule's start, and the sensor `off` with the start it would have taken; nothing starts, and one that runs ends with the commands for eco, under the home mode `away` and `off`, presence away past the delay, the room switched off, an override and a dial turned (an override, and the warm-up discarded), and the schedule edited so that its next start lies beyond `max_lead`; a boost during a pre-heat, and pre-heat again after it; a window pause during a pre-heat switches the radiators off and back to the comfort target when it ends; a thermostat `blocked` by the fake box's holiday mode or `held` discards the warm-up and adds no command; a room whose schedule is an `input_boolean` takes no part; a room without a `temperature_sensor` learns and shows `waiting` with `no_room_sensor` and sends nothing early, and with `preheat: true` is pre-heated; adding a `temperature_sensor` to it by a reload forgets its warm-ups and starts `learning` on the sensor; a restart during a pre-heat runs it on without a command to a thermostat that matches; a reload keeps the samples, and one that changes the room's `temperature_sensor` forgets them; a reload that removes `preheat` removes the entities and leaves the decisions as without it; the notifications of P9, once each; while only its `planned` start moves with the room's temperature, the sensor writes at most one state every 5 minutes and none while the start stays within the same 5 minutes, so that the recorder holds at most 30 of its states for one comfort start.
- **Nothing new leaves the home**: no test reaches the internet (the test library blocks sockets), and the test with the real Met.no integration on the FRITZ! home counts the same requests with pre-heat as without. A home with `preheat` and without `outdoor_temperature` learns and pre-heats the same.
- A home without `preheat` has no new entity, header line, card line or notification, sends exactly the commands it sent before, and the heating's existing tests and the dashboard's golden files pass unchanged.
- The costs' counters count `preheat` hours as wanted on at their target, and the calculator as the comfort setpoint's; the insights count them as calling for heat by I1's rule; the cooling's C1 is unchanged (a room in pre-heat has its radiators wanted on).
- The dashboard generator's tests: the line and the switch only with `preheat`; end to end on the demo, the switch turned on by a service call, and the browser check shows the entities without error cards.
- The pipeline is green with the device matrix and the end-to-end job, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (the new pure module `preheat.py`, a new switch platform, `logic.py`, `runtime.py`, `sensor.py`, `schema.py`, `const.py`, `diagnostics.py`, translations, README) with `tests/cave_heating/`, `custom_components/cave_costs/counters.py` and `calculator.py` with `tests/cave_costs/`, `sim/cave_sim/room.py`, `sim/cave_sim/season.py` and `sim/cave_sim/home.py` with `tests/sim/`, `tools/render_dashboard.py` with `tests/tools/` (golden files), `sim/demo/heating.yaml` with `tests/demo/`, `tests/fritz_home/`, `tests/e2e/`. Shared: `docs/concept.md` (sections 5.1, 5.2, 5.3, 5.8's I1, 5.9, 6 for the card line, the header and the notifications, 8 for the simulator's boiler day, 11, 12 and 15.7, each named in the pull request), `docs/dashboard-and-notifications.md`, `docs/pairing.md`, `docs/demo.md`, `docs/costs.md`, `sim/README.md`, this file (the package's row and section).

---

## WP39 — Window-open reminder

**Goal.** A window that stays open too long while it is cold is told to the owner's phone, so that a forgotten window does not cool a room for hours: from a window contact, with up to three reminders and an end, also in a room without a thermostat; never in summer, in a room switched off, or twice for one window (concept section 5.10, rules W1 to W11).

**Waits for:** nothing but this plan's approval. The owner decided its points on 6 December 2026 (concept section 5.10): Shelly BLU Door/Window contacts on both bathroom windows, the thermostats' detection off by default, 20 minutes then every 30 at most three times, no quiet hours, a message on leaving. Work packages 14 and 36 are merged, and the build needs no device and no data from the home.

**Waits for, only for `detection: true`** (not for the build): the guest bathroom's "Open window detected" counted on the insights, or in the history of `binary_sensor.gaste_badezimmer_open_window_detected` where the insights are not configured, from 6 December 2026 on, against the airings the owner remembers, and the three observations that this package adds to point 1.2 of the hardware acceptance checklist. They say whether a home without contacts should turn the detection on; nothing in this package depends on them.

**Background.** The owner asked for it on 6 December 2026: he airs both bathrooms by opening their windows (he declined fans), and wants to be reminded when one is left open while it is cold. His home has FRITZ!Smart Thermo 302 thermostats only, and his main bathroom has none, so it is not a room of `heating.yaml`. The thermostats' window detection is a guess from a falling temperature that ends on a timer, not when the window is closed; the review of this plan estimated that 95 % or more of its reminders would come after a window already closed, and it cannot cover a room without a thermostat. So the owner chose a Bluetooth window contact per bathroom window, the Shelly BLU Door/Window, which Home Assistant's BTHome integration shows as a binary sensor of the class `window`, received through the server's Bluetooth that work package 36 set up. Concept section 5.10 has what was verified about both, in the integrations' sources and in AVM's and Shelly's documentation. The notification package already has "Window left open", once, after a window pause of 30 minutes; the reminder takes its place for the rooms it covers. It lives in `cave_heating`, which knows each room's sources, the home mode, presence after the away delay, the outdoor temperature of work package 32 and the room sensors' freshness, and already notifies and keeps a state file; concept section 5.10 says why not in the package.

**Deliverables**

- **Rules W1 to W11** as a pure module `window_reminder.py` without Home Assistant imports beside `logic.py`, `summer.py` and `insights.py`, driven by the runtime: the sources of a room, `other_rooms` included (W1); an opening from contacts with its open, closed and unknown states, and an opening begun by a contact back `on` from unavailable (W2); the first reminder, the repeats counted only when sent, the cap and the removal at the end, in real minutes across a clock change (W3); the detected opening with its one reminder (W4) and the room sensor's veto (W4a); the conditions of W5, with a reminder that is held back neither sent nor counted, and sent at once when nothing holds it any more; the leaving message (W6); the reminders shown again after a start (W7); the texts and ids (W8); what a restart and a reload keep (W9). Every function takes the time as an argument.
- **The runtime**: the openings fed from the state changes of the rooms' contacts, `other_rooms`' contacts and `window_detection` entities, each contact's last available state kept; a deadline for each next reminder among the controller's others; the messages through `script.cave_notify` with their ids, and the removal of a room's notification when its opening ends; the openings in the state file.
- **The configuration**: the optional `window_reminder:` block (`delay`, `repeat_every`, `repeats`, `colder_than`, `detection`, `on_leaving`, `other_rooms`) and the room key `window_reminder`, validated by `./cave apply` with each error named by its field, among them: a duration below 10 seconds or above 4 hours, `repeats` outside 0 to 5, `colder_than` outside −30 to 40, a room key that is not a boolean, the room key without the block; in `other_rooms`, an `id` that is not a slug or is taken by a room or another entry, a missing `name` or `windows`, a `windows` entity that is not a `binary_sensor` or `input_boolean` or is listed anywhere else in the file, and any other key. `window_detection` is accepted with `window_reminder` as with `insights`. `heating.yaml` stays at version 1. The pull request writes the keys and the entity into concept sections 5.1 and 5.2 (a contract change) and moves section 5.10 from planned to built.
- **The entity** `switch.cave_window_reminder`, only while `window_reminder` is configured: restored, on the first time it appears, with the attribute `rooms` (W10), named in English and German. A reload that drops the block removes it.
- **The notification package**: the check of "Window left open" (`sensor.cave_attention_windows`) leaves out the rooms in the switch's `rooms` while the switch is `on` or `off`, and none while it is unavailable or does not exist (W10); the package's comment says so.
- **The dashboard**: `switch.cave_window_reminder` in the header, generated by `apply` only while `window_reminder` is configured.
- **The contact in the guides**, each statement with its source or marked not confirmed: `docs/hardware.md` (the Shelly BLU Door/Window, one per window to be reminded of, with its price read at the time, and that it needs the server's Bluetooth of work package 36); `docs/bluetooth-sensors.md` (adding it to Home Assistant: beacon mode on in Shelly's app, encryption and its key, the name `<Room> Fenster` so that its entity is `binary_sensor.<room>_fenster_window`, and that the reminder does not use its rotation); `docs/pairing.md` (for a FRITZ! home, the contact under the room's `windows:`, why that makes the window pause exact, and that the pause adds the off and heat commands of concept section 5.5 to the FRITZ! thermostat on every airing, which is the price of an exact pause, and a room without a thermostat under `other_rooms`, in a block of its own as work package 14 did, so that the example the document check compares with `tests/fritz_home/` stays whole).
- **The hardware acceptance checklist**, `docs/hardware-acceptance.md`: a point for the contact (whether its advertisements carry the sleepy flag, or how often beacon mode sends, so that Home Assistant does not show it unavailable while the window stays open, and, if it is sleepy, the consequence that concept section 5.10 states: a flat battery or lost range while the window is open gives three reminders and silence and no "Device unavailable", with only "Low battery" as a warning; the range from each bathroom to the server; the battery's level over the first weeks; what the rotation reads tilted and wide open), and three observations in point 1.2 for the thermostat's own detection in a bathroom on a cold day (whether a tilted window starts the window mode at all; whether the mode ends before its time when the window is closed; whether it starts again while the window stays open after the mode has ended).
- **Documentation**: the integration's README (keys, the entity, rules W1 to W11, how to switch it off, what the detection can and cannot know); `docs/dashboard-and-notifications.md` (the reminder in "What notifies, and when", with its texts and ids, "Window left open" giving way to it for the rooms it covers, the switch in the header, and in "A home with FRITZ! thermostats only" what such a home gets with contacts).

**Acceptance**

- For every rule W1 to W11 and every clause, a test in the pure module with simulated time that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among them: a room with a contact and a `window_detection` entity reminds from the contact only, a room with only `window_detection` never while `detection` is `false`, and a room with neither or with `window_reminder: false` never; an entry of `other_rooms` reminds as a room does and is never switched `off`; reminders at 20, 50 and 80 minutes and none after, the third saying it is the last, and a new opening after a closing starting again at 20; a second contact opened during an opening changes nothing, and the opening ends only when the last one is closed; a contact unavailable from minute 19 to 21 and back `on` at 21 gives the first reminder at 21 and the second at 51, and one whose opening ends while it is unavailable gives none; a contact that goes from `off` to unavailable to `on` begins an opening, and one that goes from `on` to unavailable to `on` does not begin a second; the notification removed at the closing with nothing pushed; an opening at 01:50 on the day the clocks go forward reminds at 03:10 saying "since 01:50", and one in the repeated hour in autumn reminds 20 real minutes later; at 14.9 °C a reminder, at 15.0 °C none, and with no outdoor value, or no `outdoor_temperature`, a reminder; none in the home mode `off`, in a room switched `off` or with the switch off; an opening that begins at 16 °C and goes on into an evening at 10 °C reminds at once when it turns cold, being older than 20 minutes, then 30 and 60 minutes after that; the outdoor temperature crossing 15 °C back and forth five times during one opening sends at most three reminders, each due one going out at the crossing below and the next due 30 minutes after it; a room switched `off` and on again, and the switch turned off and on again, hold a due reminder back and send it when they end, without restarting the count; with `detection: true`, a detection gives one reminder at 20 minutes also when it ended after 10, a second detection while one waits gives none of its own, one after the reminder gives a new one, one from unavailable after `off` begins one, the first state after a start begins none, and a skipped one is dropped; W4a: a fresh room sensor 0.5 K above its lowest since the detection began sends none, 0.4 K above sends it, and a stale sensor or none sends it; the leaving message once when presence turns away after the delay and once when `away` is set by hand, naming contact rooms and entries of `other_rooms` with a contact `on`, under the id `cave_heating_windows_away`, none with `on_leaving: false`; a room with the id `away` is reminded under `cave_heating_window_away` and does not replace the leaving message; a restart with an opening whose first and second reminders fell due while stopped sends one at the start, the second `repeat_every` later and the third `repeat_every` after that; an opening begun at a start says "since at least" the start; a restart shows the last reminder of each kept opening again with `copy: false` and pushes nothing; a detected opening due while stopped is dropped; a contact `on` at a start without a kept opening begins one; a reload keeps a staying room's opening and removes a room's that lost its sources or left `other_rooms`; a file without the block forgets everything, an unreadable one at a start nothing.
- **In Home Assistant**, with `cave_heating` on the FRITZ! home of work package 18, its fake FRITZ!Box and fake time: a stand-in for the Bluetooth contact (a binary sensor of the class `window`) under the bathroom's `windows:` gives the reminders of W3 through `script.cave_notify`, removes the notification when it closes, and pauses that room's heating as any contact does, with the thermostat receiving the commands of section 5.5 for the pause and none for the reminder; the same stand-in in an entry of `other_rooms` gives the same reminders and creates no entity; the stand-in unavailable for a minute and back `on` keeps one opening; a FRITZ!Smart Control 350 of work package 19 under `windows:` gives the same; with `detection: true` the thermostat's own window mode, started through the fake box, gives exactly one reminder with the detection's text; with the outdoor temperature from a sensor at 20 °C nothing, and with the home mode `off` nothing; the switch off sends nothing and is restored after a restart, and its attribute `rooms` names the covered rooms of `heating.yaml` only; a restart in the middle of an opening sends no reminder twice and shows the last one again in the UI; the texts are exactly those of the README and of `docs/dashboard-and-notifications.md`.
- **The notification package**, in `tests/packages/`: with `switch.cave_window_reminder` `on`, and again `off`, a window pause of 30 minutes in a room named in its `rooms` gives no "Window left open", while one in a room not named does, and an entry reported for a named room before the switch appeared is dismissed; with the switch unavailable, and without it, every room's "Window left open" works as before.
- A home without `window_reminder` has no new entity, header line or notification, the package's "Window left open" is unchanged, and the heating's existing tests and the dashboard's golden files pass unchanged.
- The dashboard generator's tests: the switch in the header only with `window_reminder`.
- The document check passes with the new paragraphs of the guides; what needs the contact, the server's Bluetooth and the bathrooms is the checklist's, and the pull request says which is which.
- The pipeline is green with the device matrix and the end-to-end job, and so is the server rehearsal, which starts because `homeassistant/` changes.

**Paths:** `custom_components/cave_heating/` (the new pure module `window_reminder.py`, the switch platform, `runtime.py`, `schema.py`, `const.py`, translations, README) with `tests/cave_heating/`, `homeassistant/packages/cave_notifications.yaml` with `tests/packages/`, `tools/render_dashboard.py` with `tests/tools/` (golden files), `tests/fritz_home/`. Shared: `docs/concept.md` (sections 5.1, 5.2, 5.10, 6 for the notification and the header, and 12), `docs/dashboard-and-notifications.md`, `docs/pairing.md`, `docs/bluetooth-sensors.md`, `docs/hardware.md`, `docs/hardware-acceptance.md`, this file (the package's row and section).

---

## WP40 — Dashboard rework

**Goal.** The heating dashboard reads well on a phone, where the owner mostly uses it: what needs attention at the top, every room on one line with its temperature, target and why, a room's full card one tap away, quick actions for a warm-up and for leaving and coming home, and the week of each room's schedule helper; with built-in cards only, and the maintenance, costs and insights views as they are (concept sections 5.2 and 6).

**Background.** The rooms view showed the home's section and then, per room, a heading, a large thermostat card, a list of nine or so rows and a 24-hour history graph: on a phone a long scroll before the second room. Problems showed only on the maintenance view and as small badges in the rooms' headings. The boost (`cave_heating.boost`, with an optional duration and temperature) was reachable only through the preset dropdown, without a duration. And the week of a schedule helper is in Home Assistant's storage: a template sees the helper's state and its next event, not its week, which only the action `schedule.get_schedule` returns. The owner asked for the rework in December 2026, and approves its look from the screenshots of the end-to-end job.

**Deliverables**

- **The week of a room's schedule helper**: `sensor.cave_<room>_reason` gets the attribute `week` for a room whose `schedule` is a `schedule` entity: Monday to Sunday, each a list of `"HH:MM-HH:MM"` periods in the order of their start (`24:00` for the end of the day), read with `schedule.get_schedule` when the sensor is added, when a reload gives the room another schedule, and whenever the helper writes its state, which it does after an edit also when its state stays the same (`state_reported`); none while the helper cannot be read; not recorded by the recorder. A pure module `week.py` turns the action's answer into the attribute. It reads and changes nothing the controller uses. Names of the attribute in English and German. The pull request writes it into concept section 5.2 (a contract change).
- **The rooms view**, generated by `./cave apply`, in this order: a **banner** that appears only while something needs attention (a room's problem sensor not `off`, as the maintenance view judges it, with its messages; the entries of the notification package's `sensor.cave_attention_battery` and `sensor.cave_attention_unavailable` while the automation that evaluates them is on, so with the owner's thresholds and no new ones; an entity ID in a room's message shown by its name), which opens the maintenance view when tapped; **every room on one line**, a tile of `climate.cave_<room>` with its temperature, its reason and its target, which opens the room's page when tapped and the thermostat's dialog when its icon is tapped; the **quick actions**: "Leaving now" (home mode `away`), shown only in `auto`, and "Back home" (home mode `auto`), shown only in `away`, each behind a confirmation; the home's section as before; the garage door and the cooled rooms as before; and the **week plan** of the rooms with a schedule helper, consecutive days with the same times on one line, a room without one left out, with where to change the times.
- **A page per room**, a subview after the tabs with a back arrow to the rooms view: the room's card as before (heading with its badges, thermostat, list, history), its warm-up buttons "Warm up now" for 30 minutes, 1 hour and 2 hours (`cave_heating.boost` with that duration and no temperature, so at the room's `boost_temperature`), which act only when tapped, and its week. The warm-up buttons are on the room's page only, not on the rooms view: the owner's decision of 9 December 2026, from the screenshots, where a list of every room's buttons made the rooms view long on a phone.
- **The allow-list** widened only with built-in options, each with its documentation page: `visibility` on the markdown and tile cards with the conditions `state`, `numeric_state` and `or`; the entities card's special row `buttons` (with its buttons' options); the views' `subview` and `back_path`; the tile's `grid_options` (`columns`, as the card editor's Layout tab writes them), so that a room's line has the whole width. The check validates each, and a test shows that it refuses what is not on the list.
- **The browser check** (`tests/e2e/dashboard_browser.py`): every view, the rooms' pages included, at a phone width (390 × 844) and a desktop width (1280 wide); the banner absent on the healthy demo; a thermostat taken offline through the simulator, the banner shown on the rooms view at both widths, and the thermostat back. Its screenshots, among them `phone-rooms-problem.png` and `desktop-rooms-problem.png`, are the artifact `dashboard-screenshots` of the job `demo 3/3`, as before.
- **Documentation**: `docs/dashboard-and-notifications.md` (the rooms view, the room pages, the banner, the quick actions and the boost's temperature, the week plan), the integration's README (the attribute), concept section 6.

**Acceptance**

- The generator's tests and golden files: the order of the rooms view; the banner's conditions name exactly the configured rooms' problem sensors and the two attention sensors; each room's line opens its page, and each room has one page, in the order of the file; the warm-up buttons, on each room's page and not on the rooms view, call `cave_heating.boost` on their own room with 30, 60 and 120 minutes and no temperature, with no confirmation and no hold action; "Leaving now" and "Back home" set `away` and `auto` behind a confirmation, each shown only in the mode it leaves; the week plan only for rooms with a schedule helper, and none without one; the maintenance, costs and insights views unchanged.
- The allow-list check refuses a special row, a button option, a condition and a view option that are not on the list, and the written-out lists in the tests equal the generator's.
- The banner and the week plan rendered by Home Assistant's template engine (`strict`, as the card renders them): empty while nothing needs attention, without the notification package and while its automation is off; a room's messages with each entity by its name, a problem sensor that is unavailable, a low battery and a silent device; the days with the same times on one line, a day without times as "eco all day", a room whose week is not known.
- **In Home Assistant**, with the real schedule integration and helpers created and edited through the UI's websocket commands: the attribute with its days and periods; an edit of another day that changes neither the helper's state nor its next event changes the week; a room whose schedule is an `input_boolean`, or without a schedule, has no attribute; a helper created after the start is read when it appears, a deleted one makes the week unknown, and a reload that gives the room another helper follows it; the recorder leaves it out.
- End to end on the demo: the reason sensors carry the week `cave bootstrap` gave the helpers; the browser check passes with the banner absent, then present with the thermostat offline; the screenshots are in the job's artifact.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which start because `tools/` and `tests/e2e/` change.

**Paths:** `tools/render_dashboard.py` with `tests/tools/` (golden files and templates), `custom_components/cave_heating/` (the new module `week.py`, `sensor.py`, translations, README) with `tests/cave_heating/test_week.py`, `tests/e2e/dashboard_browser.py` and `tests/e2e/test_dashboard_browser.py`. Shared: `docs/concept.md` (sections 5.2 and 6), `docs/dashboard-and-notifications.md`, `tests/ops/test_apply.py` and `tests/packages/test_real_integration.py` (where they read the rooms view), `.github/workflows/e2e.yml` (the comment on the screenshots), this file (the package's row and section).

---

## WP41 — Notification buttons

**Goal.** The owner's phone shows buttons on the system's notifications where a button helps: on the window-open reminder, "Remind me in 15 min" and "Stop reminding"; on what asks someone to look at a battery, a device or a room, "Open dashboard"; and nowhere a button would switch the heating, the cooling or the garage door (concept sections 5.10, W12, and 6).

**Background.** Asked for by the owner in December 2026. Every message goes through `script.cave_notify` (concept section 6): a persistent notification, plus the notify action named in `input_text.cave_notify_service`, as plain text. The Home Assistant phone app shows buttons on a notification whose `data` carries `actions`, on Android and on iOS, and reports a press as the event `mobile_app_notification_action` (the companion documentation, read on 7 December 2026; concept section 16). `cave_costs` already sends its reading requests with buttons, straight to the app (concept section 15.3); no other message had any. Inventory of what the system sends, and the decision for each: the window-open reminder from contacts gets both buttons, its last only "Remind me in 15 min"; its detection's reminder, its leaving message and a reminder shown again after a start none; "Low battery", "Device unavailable" and "Heating problem" of the notification package, and their summaries, "Open dashboard" to the maintenance view; "Window left open" and "High humidity" none (the dashboard adds nothing to "close the window" or "air the room"); the summer mode, the pre-heat and the insights' summary of `cave_heating` none (undoing a mode change is a deliberate act on the dashboard; the others tell, they ask nothing); the garage door none (concept section 13.3, G8: the door never moves from a notification); cooling none; the outcomes of `cave update` and `cave backup` and the alerts without Home Assistant none (the `cave` command sends title and message only, and the alerts do not go through the script at all); the cost reminders keep their own.

**Deliverables**

- **The script**: the optional field `actions` of `script.cave_notify`, a list of buttons; the automation that sends the copy passes at most three (Android's limit), each with `action` and `title`, and `uri` for the action `URI`, under `data` only when the helper names a `notify.mobile_app_...` action; any other notify action gets title and message exactly as before, and the persistent notification never shows them. A call without the field behaves as before.
- **The package's own buttons**: "Open dashboard" (`URI`, `/cave-heating/maintenance`) on "Low battery", "Device unavailable" and "Heating problem" and their summaries.
- **The window-open reminder**, rule W12 in `window_reminder.py` and its runtime: the buttons of each reminder from contacts, with the identifiers `CAVE_HEATING_WINDOW_SNOOZE:<room id>|<opening>` and `CAVE_HEATING_WINDOW_STOP:<room id>|<opening>`; "Remind me in 15 min" makes the next reminder due 15 minutes after the press, also after the last one, which it follows with one more; "Stop reminding" sends no more for this opening; the later press wins; both kept in the state file. The runtime listens to `mobile_app_notification_action` and ignores every action that is not its own, of an opening that has ended, or of a room the reminder does not cover. No new entity, service or translatable text.
- **Documentation**: concept sections 4.5 (the script's fields), 5.2 (the action identifiers), 5.10 (W12), 6 (the buttons, and which messages carry them and why), 7 and 16; `docs/dashboard-and-notifications.md` ("Buttons on the phone", the script's field, the reminder's buttons); `docs/phone-and-remote.md`; the integration's README; the package's comments.

**Acceptance**

- The package, in `tests/packages/`: the phone app gets the buttons under `data` and the persistent notification is unchanged; another notify action gets exactly title and message, with and without buttons; no buttons, an empty list or `copy: false` send what they sent before; more than three buttons, a button without `action` or `title`, a `URI` without `uri` and keys other than `action`, `title` and `uri` are cut; actions that are not a list are ignored; "Low battery", "Device unavailable", "Heating problem" and a summary of many carry "Open dashboard", "Window left open" and "High humidity" none; the link's path is the dashboard's URL path in `homeassistant/configuration.yaml` and the path of the generated maintenance view.
- W12 in the pure module with simulated time: both buttons on a reminder, only the first on the last, none on the detection's reminder, the leaving message and a reminder shown again; the identifiers name the room and the opening; a press of "Remind me in 15 min" sends the next 15 minutes after it, after the last reminder one more, and waits for W5; "Stop reminding" sends none more, and the next opening reminds; the later press wins; a stopped opening is still named when leaving; another app's action, another room's, an older opening's, a malformed one and a press after the closing change nothing; both kept across a restart; damaged values in the state file count as not pressed.
- In Home Assistant: the reminders hand their buttons to the script; the event with each button, also with Android's extra data, does what W12 says; other actions change nothing; a press after the closing, without the block and after an unload does no harm; snooze and stop hold across a restart. End to end, the real `cave_heating` through the real package to a `notify.mobile_app_...` action and back.
- A home whose helper names no phone app gets exactly the messages it got before; the existing tests of the package and of the reminder pass, apart from the reminder's script calls, which now carry `actions`.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so is the server rehearsal, which starts because `homeassistant/` changes.

**Paths:** `homeassistant/packages/cave_notifications.yaml` with `tests/packages/` (the new `test_buttons.py`), `custom_components/cave_heating/` (`window_reminder.py`, `runtime.py`, README) with `tests/cave_heating/test_window_reminder.py` and `test_window_reminder_ha.py`. Shared: `docs/concept.md` (sections 4.5, 5.2, 5.10, 6, 7 and 16), `docs/dashboard-and-notifications.md`, `docs/phone-and-remote.md`, `tests/docs/test_documentation.py` (the button titles among the reminder's quoted texts), this file (the package's row and section).

## WP42 — Holiday mode

**Goal.** A holiday needs nothing done by hand: every room is held at a low holiday temperature while it lasts, and every heated room warms up high some hours before its end, so that the walls take up heat again, until someone is home; set on the dashboard, or from a calendar (concept section 5.11).

**Background.** Before it, a holiday was the home mode `away` set by hand: every room at the away temperature, and nothing warmed the flat before the return. On the return day presence still reports nobody home, so row 5 of the decision table holds the away temperature even while the schedule is on. The owner asked for the feature in December 2026: heat every room properly before the return, high, and resume the schedule once someone is home.

**Deliverables**

- **A pure module `holiday.py`** with rules H1 to H11: a holiday's phases (planned, holiday, warm-up, over) as a function of the time alone; the dashboard's holiday and the calendar's, the dashboard's winning when both are in effect; the warm-up ended by someone home, or `wait_after_end` after the end; the refusals; the one notification; what the state file keeps.
- **Rows 4a and 4b** of the decision table in `logic.py`, between rows 4 and 5: the holiday temperature with the preset `away` and the reason `holiday`, and the warm-up's with the preset `boost` and the reason `warmup`. Rows 1 to 4 keep their meaning. While a holiday is in effect, the pre-heat is told that the home is away.
- **The controller**: the optional `holiday:` block (`calendar`, `title`, `wait_after_end`), the calendar read through `calendar.get_events`, the timer at each phase change, the notification through `script.cave_notify` with the id `cave_heating_holiday` and the button "Open dashboard" of work package 41, the repair notice `missing_calendar_<entity>`, the state file, and the diagnostics with the holiday's moments redacted.
- **The entities**, only while the block is configured: `switch.cave_holiday`, `datetime.cave_holiday_start`, `datetime.cave_holiday_end`, `number.cave_holiday_temperature`, `switch.cave_holiday_warmup`, `number.cave_holiday_warmup_lead`, `number.cave_holiday_warmup_temperature`, `button.cave_end_holiday` and `sensor.cave_holiday`, named in English and German, removed with the block. The reasons `holiday` and `warmup` in the reason sensor and the room thermostat.
- **The costs** count the reasons `holiday` and `warmup` as wanted on (concept section 15.7).
- **The dashboard**: the holiday's card at the end of the home's section, through `_holiday_cards(home)` in `tools/render_dashboard.py`, only with the block: a tile of the sensor, the holiday in words, and the rows that set it.
- **Documentation**: concept sections 5.1, 5.2, 5.3, the new 5.11, 6 and 15.7 (a contract change); the integration's README; `docs/dashboard-and-notifications.md`.

**Acceptance**

- The pure module's tests: every phase and its boundaries, the warm-up's lead and wait, someone home before and during the warm-up, a home without presence, the end button, both sources and the dashboard winning, the calendar's events (title, all-day, timed, merged), a calendar holiday first read after its end, the refusals, the state file with values that cannot be real, clock jumps forward and back; rows 4a and 4b in every combination of the decision table's conditions.
- **In Home Assistant**, on fake thermostats, a phone as presence and Home Assistant's real calendar integration: the entities at their defaults with no command sent, so no change in a home that only adds the block; the whole timeline from the dashboard, with a thermostat whose maximum is below the warm-up temperature; nobody coming home; without the warm-up; without presence; the home mode `off`, a window pause and a boost during a holiday; the refusals as messages; the calendar with its title, an all-day event, an edit, a failing read, a missing calendar and the dashboard winning; a restart in every phase and while Home Assistant starts; a reload that removes the block. On the FRITZ! home of work package 18, the fake FRITZ!Box receives the holiday's and the warm-up's targets and the schedule's again.
- The dashboard's tests: the golden homes unchanged, the card only with the block, its rows and its text rendered by Home Assistant's template engine; the documents quote the notification as the module sends it.
- A breakage table in the pull request: each behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so is the server rehearsal, which starts because `tools/` changes.

**Paths:** `custom_components/cave_heating/` (the new modules `holiday.py` and `datetime.py`, `logic.py`, `schema.py`, `runtime.py`, the entity platforms, `diagnostics.py`, translations, README) with `tests/cave_heating/test_holiday*.py`, `tests/fritz_home/test_holiday.py`, `tools/render_dashboard.py` with `tests/tools/test_holiday_card.py` and `tests/tools/templates/test_holiday_template.py`, `tests/docs/test_holiday_texts.py`. Shared: `custom_components/cave_costs/counters.py` and its test (the two reasons), `tests/cave_heating/test_setup.py` and `test_schema.py` (the reasons and the known keys), `docs/concept.md` (sections 5.1, 5.2, 5.3, 5.11, 6 and 15.7), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

---

## WP43 — Mould guard

**Goal.** Each room with a temperature and a humidity sensor shows how close the coldest spot of its outer walls is to mould, the owner's phone is told when that stays high and what helps, and, only when the owner switches it on, such a room is not set back below a protection temperature (concept section 5.12, rules M1 to M12, and row 4a of section 5.3).

**Background.** Asked for by the owner in December 2026. Until now the only humidity message was the notification package's "High humidity": a room's air above 70 %, whatever its temperature and the weather, which tells a warm room too often and a cool one too late. The guard estimates the surface's humidity from the room's temperature and humidity and the outdoor temperature with DIN 4108-2's temperature factor and the WMO's Magnus formula, with the Umweltbundesamt's thresholds; the bathrooms have windows and short spikes are normal, so it tells only what lasts.

**Waits for:** holiday mode (42), whose rows it orders itself against. A room sensor of work package 19 (a FRITZ!Smart Control 440) or 36 (Bluetooth) gives a room both readings; the outdoor temperature of 32 is used where configured, and assumed otherwise.

**Deliverables**

- **The pure module** `custom_components/cave_heating/mould.py`: the physics (M4), the assumed outdoor temperature (M3), the levels with their hysteresis (M5), and per room the hold without readings (M6), the notification and its end (M7, M8), the need of protection (M9) and what the state file keeps (M12).
- **Row 4a** in `logic.py` (`mould_row`, the reason `mould`), applied after rows 4 to 8 and before rows 1 to 3, so that boost and override win and the radiators stay off where they were off.
- **The keys** `mould` (`surface_factor`, `high_for`) and the room key `mould` in the schema, with messages naming each field.
- **The runtime**: the guarded rooms' humidity sensors subscribed and judged by the room sensor's freshness; the guard observed at each evaluation, its notifications through `script.cave_notify` with "Open dashboard" to the room's page, its state in the state file, nothing read or sent before Home Assistant has started; diagnostics.
- **The entities** `sensor.cave_<room>_mould_risk`, `switch.cave_mould_protection` (off at first, attribute `rooms`) and `number.cave_mould_protection_temperature` (16 °C at first), in English and German, removed with the block.
- **The notification package**: "High humidity" leaves out the rooms of the switch's attribute `rooms` while the switch is on or off.
- **The costs**: the reason `mould` counts as heating wanted, as `eco` does.
- **The dashboard**: a section of its own after the home's (each guarded room's risk, the switch, the number), and on a guarded room's page its risk, the humidity at the coldest wall and the dew point, as the built-in attribute rows of an entities card; each in a function of its own with one call.
- **Documentation**: concept sections 5.1, 5.2, 5.3 (row 4a and its order, the holiday's rows relabelled 4b and 4c), 5.4, 5.11 (the guard beside the holiday), 5.12, 6, 12, 15.7 and 16; the integration's README; `docs/dashboard-and-notifications.md`; this file.

**Acceptance**

- The physics against a published table: the dew points of DIN 4108's Tabelle 1 within 0.1 K at every point, and DIN's design point (20 °C, 50 %, -5 °C) at 12.5 °C and 80 to 81 %.
- The levels and their hysteresis; a reading that wavers around 80 % sends no second notification and no end; a shower's spike of less than `high_for` sends nothing; the notification after `high_for` and once, its end once, pushed; the hold without readings for `sensor_stale` and its lapse.
- Row 4a: every combination of the table's inputs with no protection temperature decides as before; with one, rows 4b to 8 below it are raised with their preset kept, boost and override are not, and rows 1 to 3 keep the radiators off; the holiday's 8 °C is raised and its 26 °C warm-up is not.
- In Home Assistant: a home without the block has no new entity, no new state key and decides as before; stale, unavailable and missing sensors; the thermostat's own reading never used; the protection on and off, from `high_for` of `high` until low; the window pause, the home mode `off` and a boost win; a restart that holds the protection and shows the notification again without a push; a reload that removes the block or a room; an unreadable file. On the FRITZ! home with a 440: a humid day told and ended, the protection raising eco and the window pause winning.
- The package: "High humidity" leaves out a covered room with the switch on or off, and tells every room with it unavailable or missing; with the real integration the guard takes its place.
- The dashboard: each golden home without the block renders as before; the guarded home's section and room page; the allow-list widened by the built-in row `attribute` only, with a test.
- The documents quote the guard's texts as it sends them, and the concept's example passes the validator.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (`mould.py`, `logic.py`, `schema.py`, `runtime.py`, `sensor.py`, `switch.py`, `number.py`, `window_reminder.py` for the button's `uri`, translations, icons, README) with `tests/cave_heating/test_mould.py`, `test_mould_schema.py` and `test_mould_ha.py`; `homeassistant/packages/cave_notifications.yaml` with `tests/packages/test_mould.py`; `tools/render_dashboard.py` with `tests/tools/test_mould_cards.py` and the golden home `tests/tools/golden/mould/`; `tests/fritz_home/test_mould.py`. Shared: `custom_components/cave_costs/counters.py` and its test (the reason), `tests/cave_heating/test_setup.py` and `test_schema.py` (the reason and the keys), `tests/tools/test_render_dashboard.py` (the allow-list), the row labels in `custom_components/cave_heating/holiday.py` and `tests/cave_heating/test_holiday.py`, `docs/concept.md`, `docs/dashboard-and-notifications.md`, `tests/docs/test_documentation.py` (the quoted texts), this file.
## WP44 — Home Assistant always offers the newest release

**Goal.** The entry `cave_system` under Settings › Updates offers the newest release soon after it is made, at any hour; a press of Install that changed nothing does not keep the next press from installing the release offered then; and the release notes Home Assistant shows name the release they belong to and cover every release between the installed and the offered one (concept section 4.6, "What the owner decided", 3, as changed).

**Background.** A release is made about 45 minutes after its pull request is merged, at any hour. The release check of work package 34 ran every hour from 06:00 to 23:00, so a release made after the evening's last check was offered only the next morning, and until then Home Assistant offered an older one. An Install pressed for it did what concept section 4.6 says: the server fetched the tags, found the newer release, installed nothing and offered the newer one, "press Install again". The press for the newer release a few seconds later was refused for 5 minutes, because the server counted the first press for its spacing between installs from the moment it accepted it, before it knew that it would change nothing. And the update dialog then showed the newer release as the one to install, with the notes of the older offer: Home Assistant's frontend (20261028.8, `more-info-update.ts`) asks for an update entity's release notes once, when the dialog opens, and keeps them while the entity changes; the release file itself had the right notes. The owner asked on 10 December 2026: "Home Assistant should always offer the latest update."

**Deliverables**

- **The release check every 15 minutes, day and night**: `cave-release-check.timer` at 7, 22, 37 and 52 minutes past the hour, with a random delay of up to a minute and an accuracy of 10 seconds, so that a check, which ends within its 90 seconds, never meets a run of `cave watch` at the full five minutes; a check that finds the lock held by the backup (02:30), the nightly update (03:30), a restore, `apply` or an install ends at once with exit status 75, which its unit counts as success, as before: no notification, no alert, no failed unit; a command that finds a check holding the lock waits for it as before, at most `CHECK_WAIT` (2 minutes and 10 seconds), seconds in practice. What the check fetches (two HTTPS requests that fetch nothing when nothing is new, about 5 KB of answer) and that no rate limit of GitHub's REST API applies to it, documented.
- **The timer reaches a provisioned server with its update.** Only `provision-host.sh` installs units, and the button counts a unit whose file differs from the release's as `outdated`, which would refuse Install until the owner provisions again. So: a list of unit files of earlier releases (`EARLIER_UNITS` in `ops/cave_ops/commands/_update_button.py`, today the hourly timer, byte for byte as work package 34 released it); every run of `cave update` as root (`--recover` included, which the update's unit runs right after the update that brings this release, with this release's code) replaces such a file in `/etc/systemd/system` with the release's, as provisioning writes it, then `systemctl daemon-reload` and `systemctl try-restart` of the timer, and says so in its output and the journal; until then `button_state` counts the earlier file as up to date. Any other file, changed by hand or a link, is left alone, and so is everything while a switch or a restore is left to finish (its recovery may return to the release before); a failure is a warning naming `provision-host.sh` and changes nothing else, and one of `daemon-reload` after the file was replaced says that systemd keeps the earlier schedule until it reloads its units.
- **A press that changed nothing does not count for the spacing**: an install request whose update ended because its release was no longer the one to choose once the tags were fetched (`not-the-request`: a newer release, installed already, failed or withdrawn meanwhile), puts the server's memory of the last accepted install back to what it was; every other ending counts as before, a failed fetch included, and a wait for the lock that ran out (it lasts 30 minutes, longer than the spacing, so the next press is not too soon anyway). So that a request repeated by a forged file still fetches rarely, a request for a release older than the one an update would choose among the tags the server has fetched is refused when it is taken (`a newer release is offered now`), before the lock and without a fetch. The message of the stale press says to open the entry again for the new offer's notes.
- **The release notes**: each subject after the release that brought it (`vYYYY.MM.DD.N: subject`), every release between the installed and the offered one named, one that failed included, newest first, at most 30, the last of them counting the rest and naming their releases when there are more; `cave_update` puts a first line above them that names the offered and the installed release, read from the same release file.
- **Documentation**: `docs/operations.md` (the check every 15 minutes, what it costs, the renewal of the earlier timer, the release notes and the dialog, the spacing and what it protects against, the new refusal, the rehearsal's table), `custom_components/cave_update/README.md`, `docs/install.md`, section 6.9 of `docs/hardware-acceptance.md`, and concept section 4.6 (the release check, the notes, the spacing, step 5, a unit of an earlier release, what a forged request can do, the owner's decision 3) and section 9's pointer. No contract section changes: the release file's keys and format, the lock and `update --check` stay as they are.

**Acceptance**

- `tests/ops/`, on Python 3.11 and 3.14: the timer's schedule every 15 minutes in every hour, and no check, from its latest start to the end of its alarm, meeting a run of the watch; the earlier timer byte for byte as released (its SHA-256), counted as `ready`, renewed by a root run with the service user's name and the state directory put in, `daemon-reload` and `try-restart` in that order, the journal line, nothing left to renew the second time; a timer changed by hand, the release's own, a link and a missing file left alone without a call to `systemctl`; nothing renewed without root; a reload that fails a warning naming the command and saying that systemd keeps the earlier schedule; the release's file not read through a link; nothing renewed while a restore is left to finish, and a recovery that returns to the release before after a kill leaving the timer alone; `--recover` and `--request` renewing it on a checkout of the new release while a backup holds the lock. The press for the newer release 15 seconds after a stale press installs it; so does a press after a wait for the lock that ran out, with the wall clock moving as the wait does; the spacing then still counts from the last install that ran; an install that ran, and one whose fetch failed, still count; a request for a release older than the one to choose is refused when taken, without a fetch and without a notification; a release below a failed one is still installed. The notes of a real Git history with a failed release in between and a newer failed one, and the 30-note limit with its last line.
- `tests/cave_update/`: the notes' first line from the same reading as the notes, with and without an installed release; the notes asked for again after the offer changed are the new offer's.
- **The server rehearsal**, part `update-button`: the notes of release 5 headed by it and release 2, release 5's commit after its tag, release 3's (failed) included; the timer every 15 minutes after provisioning; the earlier timer put back and `cave status` still `ready`; the nightly unit, started as its timer would, renews it (the installed file is the release's, the journal line, the next run at 7, 22, 37 or 52 minutes past the hour within 16 minutes), and the release file says `ready`. Part `update` pauses the timer around its check that `cave status` does not fetch, which a check every 15 minutes could otherwise race.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which start because `ops/`, `scripts/` and `custom_components/cave_update/` change.

**Paths:** `scripts/systemd/cave-release-check.timer`, `ops/cave_ops/commands/update.py` and `_update_button.py`, `custom_components/cave_update/model.py` and its README, `tests/ops/` (`test_update_button.py`, `maintenance/test_update_button.py`, `maintenance/test_systemd_units.py`), `tests/cave_update/`, `tests/server/` (`10-update-button.sh`, and in `05-update.sh` the pause of the timer), `docs/operations.md`. Shared: `docs/concept.md` (section 4.6 and the pointer in section 9), `docs/install.md`, `docs/hardware-acceptance.md` (section 6.9), comments that said "hourly" in `scripts/provision-host.sh`, `ops/cave_ops/commands/watch.py`, `tests/ops/maintenance/test_watch.py` and `tests/server/12-watch.sh`, this file (the package's row and section).

Implementer Opus 5.5, high; reviewer Opus 5.5, high.

---

## WP45 — Only devices that matter are reported

**Goal.** "Device unavailable", in the notifications and in the rooms view's banner, names only devices that matter to the home: the system's own devices and what they need, and the phones the heating and the garage door rely on; a guest's phone, a PC or a television that the FRITZ!Box tracks raises nothing. The owner can decide otherwise per device in Home Assistant's UI, without editing a file (concept section 6).

**Background.** The notification package reported every device in Home Assistant whose entities were all unavailable for an hour. FRITZ!Box Tools adds every client of the router as a device of its own (a MAC address, the model "FRITZ!Box Tracked device", linked to the router) with its device tracker, created disabled since Home Assistant 2026.11, and its switch for internet access, which is unavailable while the client has no address; a client the box has forgotten has only restored, unavailable entities. So in December 2026 the owner's banner and phone listed four such clients, among them a guest's phone. A template cannot read `heating.yaml`, so which phones the heating reads has to come from an entity.

**Deliverables**

- **Which devices matter**, decided in the package from Home Assistant's registries, with no configuration: every device, except a network client of a router: a device with no identifiers of an integration, a MAC address among its connections, nothing but device trackers, switches and buttons, and either linked through another device or with a device tracker of its own. A network client matters still while one of its entities is a device tracker of a person (the persons' `device_trackers`), one listed under `presence` in `heating.yaml`, or one of the garage door's `phones` or its `arrival.entity`. While the heating's or the garage door's entity exists and does not say what it reads (unavailable), a client keeps the entry it has and gets no new one.
- **Labels**, Home Assistant's own, on a device: "Cave ignore" leaves it out of "Device unavailable" and "Low battery"; "Cave watch" reports it where the rule above, or the exclusion of phones with the Home Assistant app from "Low battery", would leave it out, and wins over "Cave ignore". Found by the label's name, in any case and spacing, or by its ID (`cave_ignore`, `cave_watch`), so a renamed label keeps working. Not created by the system: the owner creates them on a device's page; the guide says where.
- **What the integrations say they read**, read-only attributes that are contract changes: `presence` of `binary_sensor.cave_home_occupied` (the entities under `presence`, empty without any; concept section 5.2) and `phones` and `arrival_entity` of `cover.cave_garage_door` (concept section 13.5), not recorded by the recorder, with their names in English and German.
- **Nothing else changes** for a device that matters: the same 60 minutes (or the helper's time), the same sentence, the same restart behaviour. An entry of a device that stops mattering goes at the next check, its notification dismissed and nothing pushed; the banner, which shows the sensor's entries, follows. The maintenance view keeps listing every unavailable device.
- **Documentation**: `docs/dashboard-and-notifications.md` (what is watched, the labels and where to set them), concept section 6, the integrations' READMEs.

**Acceptance**

- The package's templates rendered by Home Assistant's template engine, with devices in the real registries as their integrations register them: a FRITZ!Box client with its tracker enabled and one with it disabled, and another router's tracker, are not reported; the router's own device is; a person's tracker, a tracker under the heating's `presence` and the garage door's phone and arrival entity are, at the same minute with the same sentence and one push; a thermostat, a weather service, a relay with a contact and a plug known only by its MAC address are; "Cave ignore" silences a thermostat's "Device unavailable" and "Low battery", "Cave watch" reports a router's client and a phone's battery, also with "Cave ignore"; a label by another name does nothing; an entry that stops mattering is dismissed without a push; while the occupancy sensor or the garage door is unavailable a client keeps its entry and gets no new one.
- With the real `cave_heating`: its attribute follows a reload and is not recorded; the household's phone is reported and shown in the rooms view's banner, a guest's phone is not, and a reload that removes the phone from `presence` ends its entry. With the real `cave_garage`: its two attributes, not recorded.
- Across a real start after the update: a guest's phone that the previous release reported is gone and pushed nowhere, while a thermostat that is still unavailable stays and is not pushed again.
- A breakage table in the pull request: each rule broken on purpose, and the test that fails.
- The pipeline is green, and so is the server rehearsal, which starts because `homeassistant/` changes.

**Paths:** `homeassistant/packages/cave_notifications.yaml` (the variables before `battery_entries`, `battery_entries` and `unavailable_entries`), `tests/packages/test_relevant_devices.py`, `custom_components/cave_heating/` (`binary_sensor.py`, `const.py`, translations, README) with `tests/cave_heating/test_rooms.py`, `custom_components/cave_garage/` (`cover.py`, translations, README) with `tests/cave_garage/test_integration.py`. Shared: `docs/concept.md` (sections 5.2, 6 and 13.5), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

## WP46 — Each thermostat shows once

**Goal.** In the dashboards Home Assistant generates, the Climate page and the area views among them, each room shows once: as `climate.cave_<room>` in its area, and not also as its radiator thermostat under "Other devices" with a target of its own. The same for a cooled room and its unit, and for the garage door and its relay (concept sections 5.2, 13.5 and 14.5).

**Background.** In December 2026 the owner found every room twice on the Home Assistant app's Climate page: under the room's area `cave_heating`'s room climate, and under "Other devices" the FRITZ! thermostat's own climate entity, whose device has no area, at 8 °C, the lowest a FRITZ! thermostat goes, while the room asked less. A change made at that second card is taken for a turned dial (concept section 5.5). Home Assistant's own helpers that wrap an entity (`switch_as_x`, `group`) hide it in the entity registry with `hidden_by` "integration", and the frontend's generated dashboards leave hidden entities out (`generateEntityFilter` in the frontend's `src/common/entity/entity_filter.ts`, read on 10 December 2026). `docs/garage-door.md` already told the user to hide the garage door's relay by hand.

**Deliverables**

- **A helper, `hiding.py`**, the same file in `cave_heating`, `cave_cooling` and `cave_garage` (the integrations share no code; a test holds the copies identical): it hides the entities it is given with `hidden_by` "integration", only one that is not hidden; keeps per registry entry, by its ID, whether it hid it, in `.storage/<domain>.hidden`, and never hides an entity again that it decided once, so that the user's "Visible" wins either way, also after the entity stopped being wanted and came back; shows again what it hid, if it is still hidden by an integration, when the entity stops being wanted (and drops that record, while a record of the user's choice is kept) and when the config entry is removed (and forgets every record and removes the file); keeps the record of a registry entry deleted for now, which Home Assistant brings back with the same ID and `hidden_by`; leaves an entity the registry does not know alone with a line in the debug log, and hides a wanted one when its integration adds it to the registry later or it is renamed to a wanted entity ID; takes a file of records it cannot read as none, with a warning, and never fails the integration's setup over it.
- **`cave_heating`** hides the thermostats under `trvs` of a valid file, at the start and after every reload; an invalid file changes nothing; an empty room list shows them all.
- **`cave_cooling`** hides each room's `unit`, and shows them with no cooling (no file, an invalid one, no room). **`cave_garage`** hides the `relay`, and shows it without a door. The cooling's silent switch and the door's contact stay as they are.
- **Nothing else**: no device gets an area, the devices' other entities are not touched, no key is added (the per-entity "Visible" is the switch), and nothing a room heats or cools to, or the door does, changes.
- **Documentation**: concept sections 5.2, 6, 13.5 and 14.5; the three integrations' READMEs; `docs/dashboard-and-notifications.md` (Home Assistant's own dashboards), `docs/pairing.md` (finding a hidden thermostat, and no area), `docs/cooling.md` and `docs/garage-door.md` (the relay is hidden by the system, no longer by hand).

**Acceptance**

- Home Assistant tests with the `hass` fixture: a room's thermostat is hidden after the start and nothing else is (another thermostat, the room's own climate); one without a unique ID is left alone and still driven; a hidden thermostat still receives the room's commands; one the user hid stays the user's, also after it leaves the file and after the entry is removed; one the user showed again stays shown across a reload and a reload of the entry, and the records say so; records read from the file at the start are obeyed; one hidden by its own integration is never shown; one that leaves the file is shown again and hidden again when named again, while one the user showed stays shown when it leaves and comes back; a thermostat removed from the registry keeps its record and comes back as it was, and a record of an entry gone for good is dropped; a file of records that cannot be read (no version, an OSError, any other error) is logged and the heating starts; an empty room list shows all and an invalid file changes nothing; a thermostat added by a reload, and one added to the registry after it was named, is hidden, and so is one renamed to a named entity ID; removing the entry shows all, removes the file and stops listening; a renamed thermostat is shown again, and hidden under its new ID once the file names it. The same, in short, for the cooling unit (one the user showed stays shown across a time without cooling) and the garage door's relay, each still driven, appearing in the registry later, and starting with a file of records that cannot be read.
- In the demo stack (`tests/e2e/test_scenarios.py`): the demo's thermostats, its air conditioner and its relay are hidden by the integration.
- The FRITZ! home (`tests/fritz_home/`) with Home Assistant's real FRITZ!SmartHome integration: exactly the three thermostats are hidden, their devices have no area, their other entities are there and visible, and a boost still reaches the box.
- A breakage table in the pull request: each rule broken on purpose, and the test that fails.
- The pipeline is green.

**Paths:** `custom_components/cave_heating/` (`hiding.py`, `__init__.py`, `runtime.py`, README), `custom_components/cave_cooling/` (`hiding.py`, `__init__.py`, README), `custom_components/cave_garage/` (`hiding.py`, `__init__.py`, README), `tests/cave_heating/test_hiding.py`, `tests/cave_cooling/test_hiding.py`, `tests/cave_garage/test_hiding.py`, `tests/fritz_home/test_home.py`, `tests/e2e/test_scenarios.py` (one assertion in the demo's first scenario). Shared: `docs/concept.md` (sections 5.2, 6, 13.5 and 14.5), `docs/dashboard-and-notifications.md`, `docs/pairing.md`, `docs/cooling.md`, `docs/garage-door.md`, this file (the package's row and section).

---

## WP47 — Shorter updates

**Goal.** An update restarts only what runs something the release changes, so that a release that changes nothing Home Assistant runs installs without "Connection lost"; when Home Assistant has to restart, it is away for less time; and the Install dialog says beforehand whether it will (concept sections 4.6 and 9).

**Background.** `cave update` stopped the whole stack with `docker compose down` and started it again with `up --force-recreate` for every release, so every install restarted Home Assistant, also for a release that changed a document. On the owner's server Home Assistant was away about 75 seconds (12 seconds to stop, 58 seconds waiting for healthy), and the update dialog showed "Connection lost". Measured in December 2026.

**Deliverables**

- **What a switch restarts**, worked out by content before anything is touched: for every service of the active profiles, the image its running container was made from against the one the release names after the pull; Compose's resolved definition of the checkout against the release's; Git's entries of the checkout's paths that its definition names; and Compose's hash of the definition on the container against the checkout's now. A service for which nothing differs keeps running. A service that depends on a restarted one, or shares a state entry with one, restarts too. A service added or removed, a difference outside the services, what the comparison does not follow (top-level `configs` or `secrets`, `volumes_from`, another service's or container's namespace, a shared named volume, a changed project name, a symbolic link or submodule in Git that a service reads through), an override that links into the checkout, a container that is not there, does not run or has no hash label, an image that cannot be inspected, a service to restart that mounts what its snapshot would not account for, `CAVE_UPDATE_RESTART=all` in `.env`, or anything that cannot be found out: the whole stack, as before.
- **Three switches**: nothing to restart, no stop and no snapshot, only the checkout, the health check and the record; some services, `stop` of those, a snapshot of their state entries, the checkout and `up --force-recreate --no-deps` of those; the whole stack exactly as before. The way back is always the whole stack, with the snapshot put back if there is one. `--recover` finishes every new step as it finishes the old ones. The update record names the services restarted (`restarted`), the output and the notification which switch ran. The health check asks every 2 seconds instead of every 5; Home Assistant's own shutdown is not cut short.
- **A way back to the old behaviour**: `CAVE_UPDATE_RESTART=all` in `.env` (optional, empty by default) makes every update restart the whole stack and snapshot all of the state.
- **The snapshot's manifest** lists every state entry there was (`entries`, as before) and those it copied (`copied`), so that a release from before this package puts back a snapshot of some services without setting aside the state of the others.
- **The forecast**: the release check writes into the release file what installing `latest` restarts (`restarts`, a list or `null`), from the release's files in Git; `cave_update` shows it in the summary and in the notes, after the line that names the release, in words that do not promise more than the server knows.
- **Documentation**: `docs/operations.md` ("How an update works", "What an update restarts", "Interrupted updates", the Install button, the garage door and cooling during updates, the rehearsal's parts), concept sections 4.2 (with the variable), 4.4, 4.5, 4.6 and 9, `custom_components/cave_update/README.md`, `.env.example`.

**Acceptance**

- `tests/ops`: a release that changes nothing a service runs (no stop, no snapshot, the same containers), one that changes only Home Assistant (Home Assistant alone stopped, snapshotted and recreated), one that changes everything (the whole stack as before), a moved image tag, a container from an older definition, a link as override and an unknown, each restarting what it should; a failed start after a partial recreate rolls back with the other services' state intact; a kill at every new step recovers, healthy and recorded; the forecast against the install.
- `tests/cave_update`: the sentence for each value of `restarts`, in the summary and the notes, and a file without the key.
- The server rehearsal: the part `update` installs a release that changes a document only (Home Assistant and the broker in the same containers, no snapshot), one that changes Home Assistant's configuration only (Home Assistant alone restarted) and one that changes everything, and prints how long Home Assistant was away for each; the part `update-button` installs a release that restarts nothing from Home Assistant, after the dialog said so, and checks what the release file says of the other two; the parts `update-broken` and `power-cut` roll back as before.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- An existing home changes nothing until a release is installed, and what any room heats to never changes.
- The pipeline is green, and so is the server rehearsal, which starts because `ops/` changes.

**Paths:** `ops/cave_ops/commands/update.py`, `_update_state.py`, `_update_button.py` and the new `_update_plan.py`, `ops/cave_ops/envfile.py` (the variable) and `.env.example`, `custom_components/cave_update/model.py` and README, with `tests/ops/maintenance/` (the fake stack in `conftest.py`, the new `test_update_restarts.py`), `tests/ops/test_envfile.py`, `tests/cave_update/test_model.py` and, for the release file's new key, `tests/cave_update/fakes.py` and `test_integration.py`; `tests/server/` (`releases.sh`, `forge.sh`, `05-update.sh`, `06-update-broken.sh`, `09-power-cut.sh`, `10-update-button.sh`). Shared: `docs/concept.md` (sections 4.2, 4.4, 4.5, 4.6 and 9), `docs/operations.md`, `docs/install.md` (the variable's row), this file (the package's row and section).

---

## WP48 — Only settings the devices accept

**Goal.** Every temperature a user can set in `cave_heating` and `cave_cooling` offers only values the room's devices accept, their range and their step, taken from what the devices report and not fixed per brand (concept sections 5.2 and 14.5).

**Background.** The owner asked in December 2026 for only settings the physical devices accept. His FRITZ! thermostats report 8 to 28 °C and no step (Home Assistant then uses 0.5 K), while the room climates, the comfort, eco, away, holiday and mould protection numbers and the boost service offered 5 to 30 °C. A room at his away temperature of 6 °C showed 6 while its thermostats showed 8, because the driver clamps every target to what the thermostat reports (concept section 5.5): accepted by the system, and silently not what the radiator did. The cooling's room target offered 16 to 30 °C in half degrees whatever the unit reported.

**Deliverables**

- **A room's range** (`cave_heating`'s new `limits.py`, without Home Assistant): the intersection of its thermostats' reported `min_temp` to `max_temp`, in the coarsest reported `target_temp_step` (0.5 K without one, or the precision where that is coarser, as the driver rounds to it). The away and holiday temperatures use the intersection over every room, the mould protection temperature over the rooms the guard covers. An empty intersection uses the widest single range, with a warning in the log once and `limits_conflict` in the room's diagnostics, and never stops the setup.
- **Until a thermostat has reported**, the range it reported last, kept in the state file (`thermostat_ranges`); one never seen is left out, and only where none was seen 5 to 30 °C in 0.5 K steps. A thermostat the file names anew is read when the file is applied. A range learnt later changes the entities' `min_temp`, `max_temp` and `target_temp_step` (the numbers' `min`, `max`, `step`) without a restart.
- **Input outside the range**: the entities do not offer it, Home Assistant's own services refuse it, and `cave_heating.boost` refuses it with a `ServiceValidationError` that names the range (`temperature_out_of_range`, in English and German); the controller refuses it also when called directly. A value within is rounded to the step, half up.
- **Stored or configured values outside**: once every thermostat a value reaches has reported its range (never against 5 to 30 °C), the nearest accepted value, which is what the thermostat already did; stored, and logged once at info level. A boost temperature of the file beyond a room's range is shown as what the room gets. The file's own check keeps 5 to 30 °C.
- **Cooling**: the same against the unit's reported range, in half degrees whatever its step, since the room's target is never sent as it is (16 to 30 °C until it has reported), the last range kept with the room's state (`unit_range`).
- **Documentation**: concept sections 5.2 and 14.5 (contract), the sentences of 5.11 and 5.12 that repeat the ranges, both integrations' READMEs, `docs/dashboard-and-notifications.md`, this file (the package's row and section).

**Acceptance**

- Home Assistant tests in `tests/cave_heating/` and `tests/cave_cooling/` that fail when the rule is broken: entity min, max and step follow the devices; the intersection of two thermostats with different ranges; an empty intersection; no report yet, then a report narrows; the range kept across a restart; a service refused with the range in the message; the stored away 6.0 becomes 8.0 and the target sent stays 8.0, compared with what was sent before for the owner's case and for values in range; the holiday, mould protection and schedule values limited; the cooling the same.
- The fake FRITZ!Box and device tests and the end-to-end demo stay green (the demo's Zigbee thermostats report 4 to 35 and 5 to 30 °C, its FRITZ! ones 8 to 28).
- A breakage table in the pull request.
- No room heats to anything else than before where the thermostats a setting reaches share one range, as in a home of FRITZ! thermostats only: they already clamped. Where they differ, a home-wide setting becomes what every room accepts, on purpose.

**Paths:** `custom_components/cave_heating/` (`limits.py`, `runtime.py`, `climate.py`, `number.py`, `services.py`, `services.yaml`, `holiday.py` and `mould.py` for what they restore, the translations, README), `custom_components/cave_cooling/` (`logic.py`, `runtime.py`, `climate.py`, the translations, README), `tests/cave_heating/test_device_limits.py`, `test_limits.py`, and the tests whose expectations the rule changes (`test_thermostats.py`, `test_holiday_ha.py`, `test_review_findings.py`), `tests/cave_cooling/test_device_limits.py` and `test_integration.py`, and the device test of clamping (`tests/devices/test_thermostats.py`, its capability text in `tests/devices/capabilities.py` and `docs/devices.md`). Shared: `docs/concept.md` (sections 5.2, 5.11, 5.12 and 14.5), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high.

---

## WP49 — Thermostat link losses

**Goal.** Each room shows how often its thermostats lost their radio link in the last 7 days, so that the owner can see whether a thermostat keeps dropping out and decide whether it needs a repeater (concept section 5.2).

**Background.** The owner asked in December 2026 for a counter of each thermostat's link losses: his bedroom FRITZ! thermostat lost DECT to the FRITZ!Box twice in three days, once for 3 minutes and once for 12. A FRITZ! thermostat talks DECT to the box, and Home Assistant's FRITZ!SmartHome integration polls the box and marks a thermostat `unavailable` while the box reports it not connected; it exposes no signal strength. When the whole box is unreachable (a restart, the server's Wi-Fi) every FRITZ! entity goes unavailable at once, which is not the thermostat's radio, and every restart of Home Assistant makes entities unavailable or unknown for a moment.

**Deliverables**

- **A sensor per room**, on the room's device: `sensor.cave_<room>_link_losses` ("Link losses", "Verbindungsabbrüche"), the losses of the room's thermostats in the last 7 days. Attributes: the 30 days, the hub's losses of 7 days (`hub_losses`), the minutes of the 7 days' losses, the last loss's start and length; with several thermostats each one's figures (`thermostats`).
- **What a loss is**: a thermostat goes from available to `unavailable` while Home Assistant runs and its integration is loaded, for at least 45 seconds (30 until #140). A loss is the hub's, counted apart, when at least two thermostats of the same config entry dropped together, each within one minute of the drop before, and every other one was down already at the first of these drops (since #140; before, all within one minute of each other). Kept across restarts in the integration's storage; a loss that spans a restart counts once. A restart counts nothing.
- **The maintenance view** shows each room's link losses of the last 7 days, with built-in cards only (the generator's allow-list).
- **No notification**, and no new configuration.
- **Documentation**: the heating README (entities and a section of its own), `docs/dashboard-and-notifications.md`, concept section 5.2 (contract), this file (the package's row and section).

**Acceptance**

- Tests that fail when the rule is broken: a single loss counted with its length; one under 30 seconds not counted (45 since #140); a restart of Home Assistant not counted; all thermostats of one hub dropping together counted as the hub's; the 7- and 30-day windows; the losses kept across a restart; a loss that spans a restart counted once. Invented dates.
- A breakage table in the pull request.
- New entities only: nothing a room heats to changes, and the dashboard gains a section. The owner's history is not imported; the counting starts at the installation.

**Paths:** `custom_components/cave_heating/` (`links.py`, `link_watch.py`, `sensor.py`, `__init__.py`, `runtime.py` for the watch's attribute, `icons.json`, the translations, README), `tests/cave_heating/test_links.py`, `test_link_losses_ha.py` and `test_setup.py` (the entity list), `tests/fritz_home/test_link_losses.py`, `tests/packages/test_real_integration.py` (the dashboard's entities), `tools/render_dashboard.py` (the maintenance view) with `tests/tools/test_render_dashboard.py`, `tests/tools/templates/test_maintenance_templates.py` and the golden dashboards. Shared: `docs/concept.md` (section 5.2), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

## WP50 — The flat at a glance

**Goal.** One glance at the top of the heating dashboard shows how warm the flat is: every room's temperature and the outdoor temperature, now and over the last 24 hours (concept section 6).

**Background.** The owner asked in December 2026 for an easy view of the flat's temperature. The rooms view of work package 40 shows each room's temperature on its line, between its reason and its target, and the outdoor temperature in the home's section further down; how they went is on each room's page, one room at a time. No entity of a room had its temperature as its state: it is the attribute `current_temperature` of `climate.cave_<room>` (concept section 5.2), the room sensor or the average of the thermostats' own readings, and a room of FRITZ! thermostats names no sensor in `heating.yaml`. Home Assistant's history graph draws a thermostat as three series, its current temperature, its target and a band while it heats, and for a FRITZ! thermostat, which reports no action, that band covers the whole day. The first review (December 2026) found that too busy, so the room's temperature becomes an entity of its own, and the graph draws one line per room.

**Deliverables**

- **A temperature sensor per room**, `sensor.cave_<room>_temperature` ("Temperature", "Temperatur"), on the room's device, unique ID `<room>_temperature`: the number `climate.cave_<room>` shows as its current temperature, from the same value of the controller, to a tenth, in °C, device class `temperature`, state class `measurement`; unknown while the room has no temperature, unavailable while the climate entity is. Read-only: nothing a room heats to changes. A room `id` `outdoor` or `home_outdoor` is refused, since its sensor would clash with `sensor.cave_outdoor_temperature`, and so is a room's `temperature_sensor` that is the sensor of a room of the file, its own or another's, which would feed the room's reading back to it.
- **At a glance**, generated by `./cave apply` (and by the update, which regenerates the dashboard), on the rooms view after the banner and before the heading "Rooms": the heading "At a glance"; one entities card, its icons not coloured by state, with a row per room, in the order of the file, with the room's name and its temperature sensor, and the row of `sensor.cave_outdoor_temperature` last while `outdoor_temperature` is configured; and one history graph of 24 hours with one line per room and one for outdoor, and no climate entity. A home without rooms has none of it. Built-in cards and options only, all on the allow-list already; no configuration key is added.
- **Documentation**: `docs/dashboard-and-notifications.md` (the rooms view), concept sections 5.1, 5.2 (contract) and 6, the heating README, this file (the package's row and section).

**Acceptance**

- The sensor's tests: it shows what the climate entity shows, with a fresh room sensor, a stale or unavailable one (the thermostats' average) and thermostats that go away; unknown without a temperature, unavailable with the climate entity; its unique ID, device, class and names; it comes and goes with its room; an evaluation that leaves the number writes no new state.
- The generator's tests and golden files: the order of the rooms view; every golden home's rows and lines name exactly its rooms' sensors in the order of the file and the outdoor temperature only where it is configured, never the source it is read from; the graph has no climate entity; one room, several and twelve give one list and one graph; a home without rooms has none; the allow-list check passes.
- The browser check of the end-to-end job renders the new cards on the demo without an error at both widths, and its screenshots (`dashboard-screenshots`) show them.
- A breakage table in the pull request.
- The pipeline is green, and so is the server rehearsal, which starts because `tools/` changes.

**Paths:** `tools/render_dashboard.py` with `tests/tools/` (`test_glance.py`, the golden files, and the tests that read the order of the rooms view); `custom_components/cave_heating/` (`sensor.py`, `schema.py`, the translations, README) with `tests/cave_heating/test_room_temperature.py`, `test_schema.py` and `test_setup.py` (the entity list), `tests/packages/test_real_integration.py` (the dashboard's entities). Shared: `docs/concept.md` (sections 5.1, 5.2 and 6), `docs/dashboard-and-notifications.md`, this file (the package's row and section).

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high.

---

## WP13 — Room-sensor regulation for FRITZ! thermostats

**Goal.** A room whose thermostats accept no external temperature, such as a FRITZ!Smart Thermo 302, still reaches its target on its room sensor, where the room asks for it (concept sections 5.13 and 11, requirement R2).

**Background.** Defined in the first plan as a later package that waited for a room that has a FRITZ! thermostat and a room sensor the FRITZ!Box cannot use. A FRITZ!Smart Thermo 302 has no input for an external temperature that Home Assistant could feed, so its room is regulated on the sensor next to the radiator, which reads warmer than the room while the radiator is warm. The FRITZ!Box corrects that itself only from a FRITZ!Smart Control 440 (AVM's knowledge base article 3422, work package 19). The owner decided on 11 December 2026 to have this package built, for Bluetooth room sensors (work package 36), which the box cannot use; until then the guide told him to set the box's offset by hand (`docs/bluetooth-sensors.md`, part 6). His home has no room sensor yet, so nothing changes there until one is added and the correction is switched on. Work package 48's device limits (`limits.py`) bound what is sent.

**Outline, as planned.** A slow, bounded correction of the setpoint sent to such a thermostat, derived from the difference between the room sensor and the room's target. The correction must be told apart from a change made by hand at the device, which is the most delicate rule of the controller (concept section 5.5); it is limited in size and rate, drops to zero when the room sensor is stale, and is visible in the room's reason (built: visible in the room's attributes `sensor_correction` and `sensor_correction_state`; the reason stays the row of the decision table). Proven against the fake FRITZ!Box with a room model whose radiator-side reading is offset from the room, and listed for the real device on the hardware acceptance checklist. Its pull request updates requirement R2, which says today that FRITZ! thermostats regulate on their own sensor, and moves the line out of the "Later additions" of concept section 11.

**Deliverables**

- **The correction**, a pure module `correction.py` without Home Assistant: an offset added to the room's target in what is sent to its thermostats, never to the room's target itself. Every `sensor_correction_interval` (15 minutes) it moves by half the room sensor's distance below the target (above: down), by at most 0.5 K, not within 0.2 K of the target, within `sensor_correction_max` (3 K) either way, in the thermostats' step and never further beyond what they accept (anti-windup at the device's range).
- **What holds it** (kept, not moved): the radiators off (rows 1 to 3), a boost, away, a holiday or its warm-up, a pre-heat; a thermostat held, with a command in flight or out of reach; the room's target changed within the last interval; the room moving towards its target by more than 0.5 K an hour; the room too warm while every thermostat reads at least 0.5 K above its target (valves shut, as after the change to eco); the room sensor quiet for two intervals (its reading may be frozen); the room sensor unavailable or unknown, for 30 minutes after its last fresh reading (built since #145: until 30 minutes after the room sensor last reported).
- **What drops it to zero**: a stale room sensor (section 5.4) at once, an unavailable or unknown one 30 minutes after its last fresh reading (built since #145: 30 minutes after the room sensor last reported, at once if that is longer ago), and at once a target set at the thermostat, which becomes the room's override and stays at the thermostat; the correction stays zero until that override ends and then starts from zero. The driver wants the corrected target, so its report is never a hand change.
- **Configuration**: the room keys `sensor_correction` (`false` by default; `true` needs `temperature_sensor` and is refused where a thermostat has `external_temperature`) and `sensor_correction_max` (3.0 K, 0.5 to 5, only with `true`), the timing key `sensor_correction_interval` (15 minutes, at least 10 seconds), each refused with its field.
- **Visible**: `climate.cave_<room>`'s attributes `sensor_correction` and `sensor_correction_state` (`active`, `holding`, `no_sensor`, `hand`; built since #145 also `failed`, while the correction itself fails) for a room with the correction, translated; the whole state in the diagnostics.
- **Kept across restarts** in the state file, applied again at the start before the room sensor reports, dropped when its last confirmation by a fresh reading is more than `sensor_stale` old or none comes within that time.
- **Documentation**: concept R2, sections 5.1, 5.2 and 5.5 (contract), the new section 5.13, the line out of section 11's "Later additions", a risk of section 12; `cave_heating`'s README (keys, timing, attributes, the section, restarts), `README.md`, `docs/bluetooth-sensors.md` (the offset by hand is not needed where the correction is on), `docs/pairing.md`, `docs/hardware.md`, `docs/hardware-acceptance.md` (point 8.8).

**Acceptance**

- Pure tests of `correction.py`: the steps, the dead band, size and rate, the device range, each hold, a changed target, a room on its way, shut valves, no reading, a hand change and its end, the state file kept, dropped when old or unreadable, and written at most hourly at rest.
- Home Assistant tests with fake thermostats: off by default nothing changes and nothing is stored; a cold room gets higher targets sent while the room shows its own (what the costs count); the maximum key; a slow thermostat's late reports of corrected targets are no hand change; a turned dial wins until its override ends, then the correction starts from zero; a temperature set in the app keeps it, and one set after a turned dial starts it again; a quiet sensor holds it, a stale one drops it at once, an unavailable one after 30 minutes, and one back within them lets it go on; a restart keeps it, also before the sensor reports, a restart after a long time drops it, and a restart during a dial's override keeps it at zero; radiators off, a hold, a boost, away, a holiday, its warm-up and a pre-heat keep it; shut valves hold it while one thermostat still heating does not; a reload with the key keeps it, with another room sensor starts it from zero, with a smaller maximum cuts it back, and without the key sends the room's target; a failing correction is logged once and the heating goes on.
- Against the fake FRITZ!Box with Home Assistant's real FRITZ!SmartHome integration and a room whose thermostat reads up to 2 K above the room while its valve is open: without the correction the room misses its target by about 2 K; with it the room is within 0.3 K of its target within eight hours and stays there, the box is sent half degrees, at most 0.5 K apart and at most 3 K above the target, with no override and no problem; a turned dial at the box wins and the correction is zero until it ends; the room sensor gone, the box is sent the room's target 30 minutes after its last reading.
- The existing tests pass unchanged, apart from the schema test that lists the known room keys.
- A breakage table in the pull request.
- The pipeline is green.

**Paths:** `custom_components/cave_heating/` (`correction.py`, `runtime.py`, `schema.py`, `climate.py`, the translations, README), `tests/cave_heating/test_correction.py`, `test_correction_ha.py`, `test_correction_schema.py` and `test_schema.py` (the list of known keys), `tests/fritz_home/test_sensor_correction.py`. Shared: `docs/concept.md` (R2, sections 5.1, 5.2, 5.5, 5.13, 11 and 12), `docs/bluetooth-sensors.md`, `docs/pairing.md`, `docs/hardware.md` (the FRITZ! row of regulation on a room sensor), `docs/hardware-acceptance.md`, `README.md`, this file (the package's row, the overview and its section, moved from the later packages).

**Implementer:** Opus 5.5, extra-high. **Reviewer:** Fable 5.2, high.

---

## WP51 — Rooms without a thermostat

**Goal.** A room with only a temperature and humidity sensor and no thermostat, in the owner's home a bathroom and a hallway with a Bluetooth sensor each, is watched like a heated room: shown on the dashboard, warned about for humidity and mould, and never heated (concept sections 5.1, 5.2 and 5.12).

**Background.** Asked for by the owner in December 2026. A room of `heating.yaml` needs at least one thermostat, so such a room could not be named at all, and "High humidity" read only `climate.cave_<room>`. A list of its own, beside `rooms`, keeps every home-wide rule of the heating, which iterates `rooms`, unchanged by construction, as the window reminder's `other_rooms` does for window contacts.

**Waits for:** Bluetooth room sensors (36), the dashboard rework (40), the mould guard (43), the devices that matter (45), whose rules the sensors' batteries and availability follow, and the flat at a glance (50), which lists the watched rooms too.

**Deliverables**

- **The key** `watched_rooms` in the schema: per entry `id`, `name`, `temperature_sensor` (required), `humidity_sensor` and `mould` (optional, `mould` only with the guard's block); ids distinct from the heated rooms' and from each other, and allowed to equal an entry of the window reminder's `other_rooms`, which holds the same room's contacts; messages naming the room and field.
- **The runtime**: such a room has no room thermostat and nothing that heats or decides; with `mould` its sensors are judged by their freshness as a room sensor's and the guard observes it, without the protection; its notification advises warming it by other means and opens the rooms view. One device per room, model "Room without a thermostat", in the area of its name; `sensor.cave_watched_rooms` (only while the list names a room) with the attribute `rooms`, not recorded, for the package; translations, icons.
- **The notification package**: "High humidity" for each listed room from its humidity sensor, with the same thresholds, the hour's hold without a reading and the guard's exclusion (M11).
- **The dashboard**: a read-only line per room after the heated rooms (its temperature and humidity sensors), its temperature sensor after the heated rooms' in the flat at a glance (list and graph, also without heated rooms), its risk in the guard's section, no page; a golden home.
- **Documentation**: concept sections 5.1, 5.2, 5.12 and 6, the integration's README, `docs/dashboard-and-notifications.md`, the room sensor's place in `docs/bluetooth-sensors.md` and `docs/pairing.md`, this file.

**Acceptance**

- The schema accepts and refuses with tests: a duplicate id, an id of a heated room, a missing temperature sensor, an unknown key, `mould` without the block or without a humidity sensor.
- In Home Assistant: the risk sensor and the notification of a watched room, with the switch on and off, without the protection's sentence; its end; nothing sent to any thermostat; a stale sensor; a reload that adds and removes the room; a home without the key without anything new.
- The package's "High humidity" for a watched room, its end, its hold without a reading, the guard's exclusion with the switch on and off.
- The dashboard's line and the guard's tile; every golden home without the key renders as before.
- The flat at a glance: each watched room's temperature sensor after the heated rooms' in the list and the 24-hour graph, by its name, also in a home with watched rooms and no heated room.
- A breakage table in the pull request.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (`schema.py`, `mould.py`, `runtime.py`, `entity.py`, `sensor.py`, `const.py`, translations, icons, README) with `tests/cave_heating/test_watched_schema.py`, `test_watched_mould.py` and `test_watched_ha.py`; `homeassistant/packages/cave_notifications.yaml` with `tests/packages/test_watched.py`; `tools/render_dashboard.py` with `tests/tools/test_watched_cards.py` and the golden home `tests/tools/golden/watched/`. Shared: `tests/cave_heating/test_schema.py` (the list of known keys), `tests/tools/test_render_dashboard.py` (the golden homes), `tests/tools/test_glance.py` (the watched rooms at a glance), `tests/docs/test_documentation.py` (the quoted text and the examples), `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/bluetooth-sensors.md`, `docs/pairing.md`, this file.

**Implementer:** Opus 5.5, high. **Reviewer:** Fable 5.2, high.

---

## WP52 — Architecture review

**Goal.** One independent review of the whole system as it is built says where the architecture holds, where the code has moved away from the concept, and what should change before more is built on it. Every finding has evidence and ends as an issue, a later work package, or a recorded decision to leave it.

**Background.** Asked for by the owner on 11 December 2026. In four weeks about fifty work packages were built, each reviewed against its own section and never against the whole. The parts that every package added to have grown with them: `custom_components/cave_heating/runtime.py` has about 3,500 lines, the schema about 1,500, and five integrations, the `cave` command, the generator and the notification package now share rules that were written for one of them. This package changes nothing the system runs. It reads `main` at one commit, which the report names.

**A weakness that still works: the rule for work packages 52 to 54.** A finding that someone could use against a running server, the repository, the owner's account, the home or the people in it (a way to open the door, or to tell when the home is empty) is not written into a report, an issue, a pull request, a commit message or a workflow's log while it works.

- It is recorded in a draft security advisory of the repository, which only the owner and those he adds can read (`SECURITY.md`).
- Its fix is a pull request of its own. The repository is public and `main` takes a change only through a pull request with `ci-ok` (the temporary private fork of an advisory runs no workflows), so the fix and its test are public from the moment they are pushed. Therefore the fix is finished and reviewed before it is pushed to a public branch, in the advisory's temporary private fork (a review works there, though no workflow runs) or, for work package 54, in its private copy; and its pull request says what the change makes stricter, not how the weakness is used. From that push on, the fix, its test and the logs of their runs are public, and nothing else is until the release is installed.
- The owner is told before the push. He installs the release with the Install button as soon as the pipeline has made it, or decides to let the night's update do it.
- The advisory is published, and the reports gain the detail, once the release is installed.

**Waits for:** nothing.

**Deliverables**

- **The report**, a new document `architecture.md` in a new directory for reviews under `docs/`: the commit it read; a map of the system as built (the components, who calls whom, what is stored where, what crosses which boundary), compared with concept section 4; the findings; and what proved right and should stay, so that a later change does not undo it.
- **The areas**, each with its findings or with "read, nothing found" and what was read:
  1. The integrations' structure: the decision table and the runtime of `cave_heating`, its modules per feature, `cave_cooling`, `cave_costs`, `cave_garage` and `cave_update`; what they share and what they repeat.
  2. The contracts: every name of concept sections 4.1, 4.2, 4.4, 4.5, 5.1, 5.2, 13.5, 14.5 and 15.9 against the code, and every entity, key and variable of the code against those sections, as a table made by a script.
  3. State: every file and store, its format, its version, what a damaged one does and what a restore brings back.
  4. Time: clocks, timers, restarts, daylight saving and clock steps, which several fixes of December 2026 were about.
  5. Failure: what can stop a room's heating, whether every optional feature is kept from doing so, and what the owner is told.
  6. Operations: the `cave` command, the update with its rollback and recovery, backup and restore, the provisioning, the units and the watch.
  7. Configuration: how `heating.yaml` and `.env` have grown, their validation and defaults.
  8. The dashboard generator and the notification package, whose logic lives in templates.
  9. Tests and pipeline: what each level proves, what is proved twice, how long it takes, what flakes, how far the simulators can be trusted, and what only hardware shows.
  10. Dependencies: the pinned Home Assistant and its client libraries, and the way to the next version.
  11. Documents: the size of the concept and of this file, and where a guide and the code disagree.
  12. Trust boundaries and data flows, as a diagram and a table: which part trusts which input. This is the map work package 54 starts from; it is not a test.
- **The script of area 2**, the one file of code this package adds: a new script beside the document check in `tests/docs/`, which prints the table from the concept and the code, with a test there on a made-up concept and a made-up module. It is not in `tools/`, which Home Assistant's container mounts and whose changes start the server rehearsal. The report gives its command. Nothing else calls it: whether it becomes a check of the pipeline is one of the review's recommendations, not part of this package.
- **Each finding** has an identifier, its area, its evidence (a file and line, or a command and its output), what it costs or risks, a recommendation, a size (a fix, or a work package) and one of three severities that the report defines.
- **What follows from it.** Every finding of the two higher severities gets an issue, an outline under [Later work packages](#later-work-packages), or the sentence "left as it is, because". Apart from the script, no code changes in this package.
- **Weaknesses an attacker could use** follow the rule above; the report gives their number and area only.

**Acceptance**

- The report covers the twelve areas, and each says what was read.
- The reviewer reproduces, on the named commit, the evidence of every finding of the highest severity and of at least a third of the others, chosen by the reviewer.
- No finding is without a recommendation and a size; every finding of the two higher severities links its issue, its outline or its decision.
- The table of area 2 can be made again with the command the report gives, and the script's test fails when a name is missing on either side.
- The report holds no private value of the owner, nothing about his presence, and no description of a weakness that still works.
- The pipeline is green.

**Paths:** the new report under `docs/`; the new script and its test in `tests/docs/`; this file, for the later work packages the review outlines. Nothing else.

**Implementer:** Fable 5.2, extra-high. **Reviewer:** Opus 5.5, high.

---

## WP53 — Vulnerability scan

**Goal.** Known vulnerabilities and insecure patterns in what the system is made of (its Python dependencies, its container images, its own code, its workflows and its server's configuration) are found by tools, once now and every week from then on, and each finding is fixed or accepted with a reason and a date.

**Background.** Asked for by the owner on 11 December 2026. What exists today:

- GitHub's secret scanning, push protection and Dependabot alerts are on (7 December 2026), and a hook on the owner's machine scans pushes.
- Dependabot proposes updates of the development tools, the Actions, Mosquitto, wmbusmeters and the simulator's base image. It leaves Home Assistant, its client libraries and Zigbee2MQTT alone, because they move by hand (`.github/dependabot.yml`).
- `lint` already reads the code and the workflows: Ruff's security rules (`S`) are selected in `pyproject.toml`, with ignores for the tests, the simulators and `ops/`, and actionlint checks the workflows, a script that takes untrusted input among its checks.
- The server rehearsal already checks modes and owners of what `cave init`, the provisioning, the backup and the update button create.

What is missing: nothing scans the container images, of which `compose.yaml` pins three by tag only; nothing looks up the locked Python dependencies, Home Assistant's own among them, in an advisory database; nothing reads the code for data flows (CodeQL) or the workflows for permissions and unpinned references; and nobody has read the `S` ignores of `ops/`, which cover every call of a program and every URL the `cave` command opens. The server installs every release by itself, so what is scanned has to be what runs.

**The rule for where a scan runs.** A scan that asks a vulnerability database changes its answer without the repository changing. Such a scan never decides `ci-ok`: a vulnerability published overnight must not stop an unrelated pull request, and not a release that fixes something else. So:

- Checks that depend only on the repository go into `lint`, and run without the network.
- Scans that ask a database, and CodeQL, run in a new workflow of their own, `security-scan.yml` in `.github/workflows/`: weekly, on demand, and on a pull request that changes what they scan (`uv.lock`, `compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile`, the Python code, `scripts/`, `.github/`). It uses the `pull_request` event only, never `pull_request_target`, and no secrets; only the job that uploads results has `security-events: write`.
- Neither `ci-ok` nor the release waits for it. On a pull request a red scan is read before the merge: what the pull request brings is fixed or accepted in it; what `main` has as well does not hold it. A red weekly run is how the owner hears of a new finding.
- The repository's Actions settings allow GitHub's own actions and two others. So a scanner runs through `uv`, or as a container image pinned by tag and digest and pulled through `.github/actions/retry.sh` after the login to ghcr.io that a job needs there, and never as a third-party action. A scanner runs with a token that can only read.

**What is public.** Anyone can read a workflow's log and summary in a public repository, and GitHub shows a code scanning alert that a pull request brings as an annotation on that pull request. The alerts of `main` are shown only to people with write access.

- A known vulnerability of a public package or image is public already: anyone can run the same scan on the public lock file. The summary lists those.
- A finding in the system's own code or configuration goes to GitHub's code scanning only. The log and the summary give its count, and a test or the review shows that no step prints more.
- A finding that a pull request brings in its own new lines is shown on it, which is accepted: that code runs nowhere yet.

**Waits for:** nothing. It can run beside work package 52.

**Deliverables**

- **Python dependencies:** an audit of everything `uv.lock` locks, Home Assistant's own dependencies included, against the advisory database of the Python Packaging Authority (`pip-audit`, or a tool the implementer shows to be better). If the tool's own dependencies cannot be resolved beside Home Assistant's exact pins, it runs through `uvx` at a pinned version and stays out of the `dev` group.
- **Container images:** a scan of every image of `compose.yaml` and `compose.sim.yaml` and of the simulator image built from `sim/Dockerfile`, for vulnerable packages of the operating system and bundled libraries, reported from "high" upwards on the scanner's own scale (Grype or Trivy). The implementer chooses, says why, and reads the scanner's own record first: a scanner is one more thing the pipeline trusts.
- **Images pinned by digest:** Home Assistant, Mosquitto and Zigbee2MQTT are pinned by tag and digest as wmbusmeters is, with a digest that covers both AMD64 and ARM64, and `make versions` enforces it for all four (today it checks wmbusmeters only). Without it the image scanned and the image a server pulls can differ. The places that describe a Home Assistant upgrade gain the step (`CLAUDE.md`, the comment at `HASSFEST_IMAGE` in the pipeline, the head of `.github/dependabot.yml`), and so does Zigbee2MQTT's bump by hand.
- **The system's own code:** GitHub's CodeQL for Python and for the workflows, in the scan's workflow. In `lint`, the existing `S` ignores are read: every call site that the ignores of `ops/` cover is listed with why it is safe, and an ignore that covers a whole directory becomes one per line where that is few enough.
- **Workflows:** what actionlint does not check: permissions wider than a job needs, references not pinned, caches and artefacts that cross a trust boundary (zizmor, offline, in `lint`; its online audits ask a database and belong to the scan's workflow if they are used at all).
- **Secrets in the history:** one scan of every branch and tag as a fresh clone fetches them, as they are since the history's rewrite of 11 December 2026 (gitleaks, as an image pinned by digest), with only the number of its findings in the pull request. The commits that GitHub still keeps for old pull requests are not part of a clone and not scanned: removing them is GitHub Support's to do, on the owner's request. GitHub's own scanning and the push hook go on as they are.
- **The server's configuration**, as checks of the server rehearsal in the parts that have the state:
  - Which sockets listen after `cave up`, and on which addresses, equal a list in the repository.
  - The modes and owners of `.env`, the state directory, the request directory and the installed units: the existing checks, extended to one list that covers every path the commands create.
  - What `systemd-analyze security` says about each unit of cave, recorded, with a bound that a later change may not exceed.
  - What the Compose files grant, `compose.bluetooth.yaml` included: no privileged container, no added capability beyond those the concept and the files' own comments name, the default set recorded where a service keeps it, and every bind mount that can be read-only is.
  - Whether the server installs its operating system's security updates by itself; if it does not, the package says so and proposes it, and does not switch it on.
- **Accepted findings of the scans** in one file, `security/accepted.yaml`: per entry the finding's identifier, where it is, the reason, the date and a date by which it is looked at again, at most 90 days later. An entry past its date fails the scan; and, as a line of the rehearsal's known findings does (`tests/server/known-findings.tsv`), so does an entry that no longer matches anything. A finding in a dependency that follows Home Assistant's pin names the upgrade it waits for, and is renewed with a new date if the upgrade has not come. Ruff and zizmor keep their ignores where they live, each with its reason.
- **The scanners' own versions** are pinned, each in one place, and the package shows how each gets its updates: through Dependabot, whose `allow` list gains every new development tool (a test of the version check requires it), or, for an image that Dependabot does not see, through a step of the weekly run that reports a newer release.
- **The first run** of each new scanner over the existing code, workflows and images happens on a development machine, before its step or its workflow is pushed: a log of the public pipeline must not be the first to show a finding. Every finding is then fixed or accepted in the pull request. A finding that could be used against a running server follows the rule of work package 52: its fix goes first, in a pull request of its own.
- **Documentation:** `docs/operations.md` ("The security scan": what runs when, where the results are and who sees them, how a finding is accepted, what to do when the weekly run is red, and that GitHub turns a scheduled workflow off after 60 quiet days); `SECURITY.md`; `CLAUDE.md` (the commands table for `make scan`, which runs what needs no Docker, and the delivery rules for the new workflow); "Shared files" of this file and the list of jobs at the top of the pipeline.

**Acceptance**

- Each new scanner is shown to find what it is for, on a scratch branch or in a test: a dependency with a published advisory, an image with known vulnerabilities, a job with a permission it does not need, a made-up secret in a fixture that is not pushed, a socket that listens where it should not. Each makes its check red. The existing checks are shown still to catch a call of a shell with input and a workflow that puts a pull request's title into a script.
- The accepted list is tested: an entry past its date fails, an entry that matches nothing fails, a matching one passes.
- `ci-ok` does not depend on any scan that asks a database, `lint` needs no network for its new checks and takes at most 30 seconds longer than before.
- The weekly workflow is green on `main` at the merge; the pull request gives the number of findings fixed and accepted, with the reasons for those that are public knowledge.
- No detail of a weakness that works is public before its fix is pushed, and nothing but the fix, its test and their runs' logs before the fix is installed.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which both start for `compose.yaml`.

**Paths:** the new workflow in `.github/workflows/`; a new directory `security/` (the accepted list and the scripts that read it) with its tests in a new directory for them under `tests/`; `tests/server/` for the configuration checks. Shared: `.github/workflows/ci.yml` (steps of `lint`, the list of jobs), `.github/dependabot.yml`, `compose.yaml` and `ops/cave_ops/versioncheck.py` with its tests (the digests), `pyproject.toml` and `uv.lock`, `Makefile`, `docs/operations.md`, `SECURITY.md`, `CLAUDE.md`, this file.

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

---

## WP54 — Penetration test

**Goal.** Someone who thinks as an attacker tries to make the system do what it must never do: open the garage door, leave the flat without heating in frost, tell when the home is empty, take over the server, or install a release that is not the owner's. Every way that works is closed, and a test keeps it closed.

**Background.** Asked for by the owner on 11 December 2026. Concept section 10 says what protects the system, and each of its statements was reviewed with the package that built it. Three places were attacked in tests already, and the test starts from them:

- The request directory: the rehearsal's part `update-button` (`tests/server/10-update-button.sh`) gives the server a request that is too large, a link to `/etc/shadow`, a FIFO, a directory 1,500 levels deep and a device.
- The release: the update's tests (`tests/ops/maintenance/`) offer a release tag on a commit that is not on `main`.
- The backup: `cave restore` checks every member of an archive (its path, its type, which may only be a directory, a regular file or a link, a path that occurs twice, anything below a link, the reserved paths), with tests in the same directory.

The rest was never attacked. Two statements carry most of the weight: whoever can log in to Home Assistant can open the garage door, and the server installs, every night and with nobody watching, whatever release the public repository offers.

**Waits for:** the architecture review (52), whose map of trust boundaries is this test's starting point, and the vulnerability scan (53), so that the test does not spend its time on what a tool finds.

**Rules of engagement.** They bind the implementer and the reviewer, and the pull request says how each was kept.

- **The target is a copy.** The stack with the simulators on a development machine that has Docker, and the provisioned server of the rehearsal's machine. A test may break the copy.
- **A development machine stands in the owner's home network.** There every attempt targets `127.0.0.1` or the Compose network of the copy, and nothing else: no scan and no discovery on the machine's own network, where the real FRITZ!Box, the real devices and the owner's server answer. What discovery tells about the home is tried among the copy's containers, and on the real network it is a point of the owner's checklist.
- **The attempts are not public.** An attempt that might work is never pushed to the public repository, whose logs anyone can read. What needs a runner (the rehearsal's machine, the end-to-end job) runs in a private copy of the repository that the owner creates for the test: `main` without its releases, which no server follows. It holds the full record and is deleted when the last fix of the test is installed.
- **The private copy has limits, and they are found out first.** Its workflows may be changed for the test, and only so: runs are started by hand, and no release is made. The first run there is the unchanged server rehearsal: a private repository's runners may be smaller than a public one's, and the rehearsal's machine needs four processors, 6 GB and KVM. The record states before that run how many minutes the test may spend, within what the owner's plan includes. A way that cannot run in the copy, or for which the minutes do not reach, is recorded as "cannot be tried" and goes on the owner's checklist. It is never tried anywhere else.
- **The real repository and the owner's account are read, not used.** No agent pushes, tags, releases, opens a pull request from a fork, opens or edits an issue, writes a comment, changes a setting or a ruleset, or tries what a token can do there for the test: the owner's server installs from that repository every night. Two things are written there, as the rule of work package 52 asks: the draft advisories, and the pull requests of the fixes. The settings, the rulesets and the tokens' scopes are read and compared with what concept section 10 says. Ways through the forge are tried on the rehearsal's stand-in for GitHub (`tests/server/forge.sh`) and in the private copy. What neither has (the rulesets, which the Free plan does not offer a private repository; the approval for a first-time contributor's runs) is read from the settings and goes on the owner's checklist.
- **The owner's server, home network and public address** are not touched by an agent. What only they can show (which ports answer on the home network, on the guest network and from the internet; which settings the devices really have) is a checklist for the owner, or a step he starts himself at a time he chooses. That step only reads and asks; it changes and breaks nothing.
- **Nothing is sent by radio.** Bluetooth, Zigbee, wM-Bus and DECT exist for the test as the simulators' data only.
- **Out of bounds:** the services of GitHub, Met.no, Midea, the FRITZ!Box's maker and the sensors' makers; other people's devices and networks; denial of service against anything but the copy; deceiving people; and anything that sends the owner's data anywhere.
- **Firmware is not attacked.** For the FRITZ!Box, the thermostats, the Shelly and the air conditioner the test checks the configuration the guides ask for: the passwords, the cloud switched off, the rights of the FRITZ!Box user.
- **Findings stay private** as the rule of work package 52 says: in a draft advisory until the fix is installed.

**The attackers and their ways.** The test covers at least these; the map of work package 52 adds to them.

| Attacker | What is tried |
|---|---|
| A device on the home network without a login: a guest's phone, a gadget that was taken over | Home Assistant's login and what it answers without one, guessing a password and what limits it; the Zigbee2MQTT page on port 8080 and its token; the broker, which should answer on the server only; SSH; the Shelly, the air conditioner and the FRITZ!Box directly, past cave; what discovery on the network tells about the home |
| A web page opened in a browser on the home network | Requests the page makes the browser send to Home Assistant, the Zigbee2MQTT page and the Shelly: forged requests with the user's session, and a name that resolves to an address of the home |
| A device that lies: a Zigbee device through MQTT, anyone in radio range of the Bluetooth sensors, a forged allocator telegram, a forged answer of the FRITZ!Box or of Met.no | Values out of range, not numbers, floods and repeats against every reader; what a forged room temperature, humidity or window contact can make a room do through the correction (work package 13), the mould guard, the pre-heat and the reminders, and whether the bounds the concept names hold; a device that joins the Zigbee network unasked; whether the FRITZ!Box's login crosses the network unprotected |
| A user of Home Assistant who is not an administrator | Everything an administrator alone should do: the update's Install and its request, the settings of the heating, the holiday, the garage door's services, the costs; calling services and firing events directly, a notification's button press among them |
| Home Assistant's container, taken over | The request directory beyond what the rehearsal sends today (a changing file, a name with a path, a race with the server's rename); what else the container can write or read on the server; the script token; the way from the container to root on the server, with and without the Bluetooth override; whether an update, a rollback or a restore carries the intruder along |
| A backup that is not the owner's | A crafted archive beyond what `cave restore` refuses today (sizes, names, where a link may point); and a well-formed backup of another home, whose `.env`, users and tokens a restore would trust |
| The supply chain | A pull request from a fork against every workflow (its token, its secrets, its caches and artefacts); a tag moved, deleted or set on a commit that is not on `main`, an older release offered as new, a tag of a tag, odd names; a release that the pipeline did not make; an image behind a tag that changed; a development tool or a scanner that was taken over and runs in the pipeline; what the account's tokens can do, and what an attacker with the account can do to a server |
| Text that steers an agent | The agents that build this system read issues, pull requests, comments, dependencies and web pages. Judged by reading: what access an agent works with, what such a text could make it do, and what stops it (the review, the rulesets, the rules the agents are given). If it is tried, then only with an agent whose access ends at the copy, on text that never reaches the real repository |
| From the internet | That nothing answers; what remote access rests on; what a push notification shows on a locked phone |
| With the hardware in hand | What the backup on another disk or on the FRITZ!Box's storage gives away (`.env`, Home Assistant's logins and tokens, the air conditioner's key), and the server's disk |
| Someone who only watches | What tells when the home is empty: the repository and its history, a notification, a log, a diagnostics download, the timing of anything the server sends |

**Deliverables**

- **The threat model**, a new document `security.md` in `docs/`: what is protected, the attackers above, the trust boundaries, what protects each, and the risks that remain and that the owner accepts, as a list of his decisions. It defines three severities of a weakness; the highest is a door that opens, root on the server, or a release installed without the owner's account. (They are not the scanners' scale of work package 53, which is the databases', nor the architecture review's, which rates what a finding costs to live with.)
- **The record:** per way what was tried, with which commands, and the result: works, does not work, or cannot be tried on the copy and is on the owner's checklist. The full record is in the private copy, and each way that works has its draft advisory. A new report `pentest.md`, beside the architecture review's, holds the ways that do not work, and the others once their fix is installed.
- **The fixes.** Every way that works and is of the two higher severities is fixed in a pull request of its own, on a branch `fix/<slug>` as the fixes of December 2026 were, with a test in the suite, the end-to-end job or the server rehearsal that fails without the fix. It is built, shown to fail without the fix and reviewed in the private copy; then it goes to the public repository as the rule of work package 52 says, and is reviewed and merged there as every change is.
- **What holds today is kept by tests** too, so that a later work package cannot open it: that every address of the system asks for a login, and what a user who is not an administrator can do, as a table beside the accepted list of work package 53 that a test reads. The sockets that listen on a provisioned server are work package 53's check; this package adds to its list only.
- **The owner's checklist**, a new section "Security" of `docs/hardware-acceptance.md`: a port scan from the home network, from the guest network and from outside; the FRITZ!Box user's rights; the Shelly's password and cloud; Home Assistant's users, administrators and second factor; where the backups lie; the repository's rulesets, Actions settings and tokens.
- **Concept section 10.** Where the test shows one of its statements to be wrong, the fix makes the statement true, and the report says so once the fix is installed. Its text changes only together with a fix that changes what protects the system.

**Acceptance**

- Every way of the table and every boundary of work package 52's map has its record.
- Every statement of concept section 10 is matched by at least one attempt, in a table.
- Every way that works and is of the two higher severities is fixed, with a test shown to fail without the fix, or carries the owner's recorded decision to accept it.
- No detail of a way that works is public before its fix is pushed, and nothing but the fix, its test and their runs' logs before the fix is installed. The threat model, the report and the checklist hold no private value of the owner and nothing about his presence.
- The rules of engagement were kept: the record names every target, and none was outside the copy.
- The reviewer repeats a third of the attempts, chosen by the reviewer, and tries at least ten ways of its own that the record does not have.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** the threat model and the report under `docs/`; the table of what a user who is not an administrator can do, in work package 53's `security/` directory, with its test beside that package's tests. Shared: `tests/server/` and `tests/e2e/` (the checks that keep a way closed), `docs/hardware-acceptance.md`, `docs/concept.md` (section 10, with a fix only), `SECURITY.md`, this file. The fixes are pull requests of their own with their own paths.

**Implementer:** Fable 5.2, extra-high. **Reviewer:** Fable 5.2, high.

---

## WP55 — Laundry done

**Goal.** The owner hears when the washing machine or the dryer downstairs is done: a notification from how much power each draws, through a FRITZ! smart plug, as concept section 17 describes. Nothing switches either machine.

**Background.** Asked for by the owner on 12 December 2026: the machines stand on another floor, and he never knows when they are done. The sockets are on his own meter, the machines have no Wi-Fi and no app, and he chose FRITZ! plugs, which join the FRITZ!Box over DECT as the thermostats do. Home Assistant's FRITZ!SmartHome integration, which the heating uses already, shows a plug's power and energy; the FRITZ!Box refreshes the power only about every two minutes, which the rules count with (concept section 17.2).

**Waits for:** work package 19 (the fake FRITZ!Box's devices, which the simulated plug joins), 41 (buttons on notifications), 45 (devices that matter) and 46 (hiding a device's switch). All are merged.

**Deliverables**

- **The simulated plug.** The fake FRITZ!Box gains a switchable plug that measures power, energy and voltage, as pyfritzhome's own test data shows a FRITZ!DECT 200 (`functionbitmask`, the power meter's units), with a temperature for the 200 and none for the 201. It holds each power reading for a refresh time that the simulator sets (default two minutes, shorter in tests that say so), as the real box does. Each plug carries a scripted cycle, started through the simulator's control API: a washing machine (heating water at about 2 kW, washing at 100 to 300 W with pauses near 2 W of up to four minutes, spinning, then standby below 1 W, also with a delayed start) and a dryer (its program, then crease protection: about 150 W for 20 seconds every five minutes for two hours). Cycles are given in seconds from their start. The fake FRITZ!Box's documentation names its sources.
- **The integration**, a new custom integration for laundry beside `cave_garage`, built as that one is: the applied copy of `cave/laundry.yaml`, a validator that names every error by its field, `apply`, `update` and "Healthy" made aware of a fifth file in the same sentences as the others, the entities and rules of concept section 17, the hiding of the plugs' switches by the rules of work package 46 (its helper exists in three copies whose identity a test checks; this is a fourth), and a reload service. Its pure module holds L2, L3, L5, L6 and L8 and is tested on scripted cycles, the refresh time, crease protection, a delayed start, DECT losses and a switched-off plug included.
- **The notification** through `script.cave_notify`, with the button "Emptied" by the field of work package 41, the reminder of L4 and the "stopped" message of L6. A plug that stays unavailable is reported by the rules of work package 45, which already count a FRITZ! plug as a device that matters.
- **The dashboard:** one card on the home view, from the generator and its allow-list, built-in cards only, shown only when laundry is configured.
- **The demo:** the demo home gains both machines, so that the end-to-end tests and the demo show them.
- **The guide**, a new section "Laundry" in the pairing guide or a document of its own under `docs/`: choosing the model from the rating label, pairing the plug with the FRITZ!Box, its signal, the FRITZ!Box's own switching to turn off (timers, standby switch-off, routines, app and voice) and switching on after a power cut, locking its button, the file with an example, and how to set the thresholds from the first real cycle, which Home Assistant's history shows.
- **The owner's checklist**, a section of `docs/hardware-acceptance.md`: the plug's power and energy shown in Home Assistant (for a Smart Energy 201 the first proof that its power is read), its DECT signal, how often its power reading changes (the refresh), that none of the FRITZ!Box's own switching is set, one real cycle of each machine with the time of the notification against the end of the program, and the crease protection not taken for a new run.
- **Concept section 17.4** written as the contract, and added to the list of contract sections in `CLAUDE.md` and in this file's delivery steps.

**Acceptance**

- A home without `cave/laundry.yaml`, as the owner's is today, changes nothing: no entity, no card, no notification; shown by tests on a home without the file.
- The rules are tested in the pure module and through the integration, with the box's refresh time: a pause shorter than `stop_after` ends no run; crease protection after a dryer's program starts no run and delays no "done" once `min_run` has passed; a run shorter than `min_run` notifies nothing; a DECT loss shorter than a refresh during a run neither ends nor starts one, a longer one ends it as `stopped`; a plug switched off during a run ends it as `stopped`; an energy counter that goes down gives an unknown energy; a restart during a run keeps its start and its energy; L8 raises its problem and switches nothing.
- No code path of the integration, no automation or script of `homeassistant/packages/` and no card of the generated dashboard calls a service that switches a plug; a test fails if one is added.
- A demo scenario runs both simulated cycles end to end, with the notification and its button.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** the new integration under `custom_components/` with its tests under `tests/`; `sim/cave_sim/fritz/`, `sim/cave_sim/home.py`, `sim/cave_sim/runtime.py`, `sim/cave_sim/control_api.py` and `sim/cave_sim/testing/` with their tests; the generator `tools/render_dashboard.py` with its golden files; the new guide. Shared, as the garage door needed them: `ops/cave_ops/` (`apply`, `update`, `status`, `state.py`, `paths.py`, the validator's dispatch, `demo`), `homeassistant/configuration.yaml` (the integration's entry), `homeassistant/packages/cave_notifications.yaml`, `compose.yaml` (the integration's mount), the three copies of the hiding helper and their identity test, `sim/demo/`, `tests/e2e/` with `tests/e2e/shard.py`, `tests/demo/`, `tests/ops/`, `tests/packages/`, `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/operations.md`, `docs/install.md`, `docs/hardware-acceptance.md`, `docs/dashboard-and-notifications.md`, `README.md`, `docs/concept.md` (section 17.4; sections 4.2, 4.4 and 4.5 for the fifth file; section 6 for the card), `CLAUDE.md`, this file. Whichever of this package and another one that touches the same places merges second rebases.

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

---

## WP56 — Open window guessed from the room sensor

**Goal.** A room with a room sensor and no window contact gets one notification when its humidity shows that a window may be open while it is cold, removed when its humidity shows the window closed: from how far the room's dew point falls below its level of the last 90 minutes, and whether it turns up again, so that the owner need not buy a contact for every window. A first stage beside the window-open reminder of work package 39, as concept section 5.10 describes ("A guess from the room sensor", rules W13 to W20): it only tells, and sends nothing to the heating.

**Waits for:** work packages 36, 39 and 51, all merged. The owner answered the plan's open points on 16 December 2026 (concept section 5.10, "What the owner decided"): the misses and a door guessed as a window are accepted, the notification goes out at once, the hallway is left out, and the recorded readings go into this package as test data. The recorded events exist: the owner exported 18 of them from Home Assistant's history in his own session and handed them over as readings by seconds from each event's start, with what the event was and whether its room has a thermostat, without a date or a time of day. They are not in the repository; this package adds them as test data, by seconds from each event's start only, with no date and no time of day, as the owner decided.

**Background.** Asked for by the owner on 12 December 2026, planned again on 16 December 2026 from the recordings, with his decisions of that day: the humidity is the guess's signal, not the temperature; the first stage only notifies, at once when the opening is guessed, and the notification says that it is a guess; `guess` is off by default; the misses of the review's table are accepted. He has eleven windows and no contacts, opens three of them regularly, and has had a Bluetooth room sensor in five rooms since 12 December 2026: the living room and the bedroom (with the correction of work package 13), and the hallway, the bathroom and a further room without a thermostat (`watched_rooms`, work package 51). A contact costs about €20 a window; the window-open reminder of work package 39 reads contacts and, off by default, the thermostats' own detection, which ends on a timer and was estimated to remind falsely 95 % of the time. The plan before the recordings guessed from a fall of the temperature by 1.0 K within 10 minutes; on the recordings that begins nothing, not even for a window wide open, because the radiator heats against the window, while the dew point falls steadily and turns up again within minutes of the closing. [The review of the recordings](reviews/window-guess-recordings.md) has the analysis, the table per event and how much room the defaults leave: every window left open 50 minutes or more is guessed (only two of them by the window alone, the others helped by a person's moisture or a shower's), none of the four recorded events without a window begins one, two short wide-open airings and a 25-minute tilt are missed, and a door to a cold room is guessed as a window.

**Deliverables**

- **Rules W13 to W20** in a pure module beside the reminder's, `window_guess.py`, without Home Assistant imports, every function taking the time and the states as arguments: the sources in their order (W13); the dew point with the mould guard's formula (`mould.dew_point`, M4) from states taken in UTC, with a clock stepped back, a short gap held through, and its time-weighted median over 5 minutes as W14 defines it (W14); the fall below the highest within `guess_within`, with what each of the four resets begins anew and the moment the level was held (W14a); the closing (W15); the notification, its text, its drop while W5 holds it back, the 30 minutes between two notifications, and its removal (W16); the gap, the break and the stale sensor (W17); what a reload keeps (W20).
- **The runtime**: the temperature and humidity sensors of the guessed rooms fed to the module at each change, and an evaluation once a minute among the controller's deadlines; the notification sent and removed through `script.cave_notify` under the room's id of W8, with the same checks of W5 as a contact's reminder (the switch, the home mode, the room switched off, the outdoor temperature), a guess they hold back sending nothing then or later; nothing sent to a thermostat, no window pause, no reminder of W3, no button, no line in the leaving message, and nothing counted by the insights, the pre-heat or "Window left open" (W16, W18, W19); nothing in the state file (W20).
- **The configuration**: the keys `guess` (default `false`), `guess_fall` (1.1 K, 0.3 to 5.0), `guess_within` (`"01:30:00"`, 10 minutes to 4 hours) and `guess_recover` (0.3 K, 0.1 to 3.0) in the `window_reminder:` block, the last three only with `guess: true`, and `window_reminder` in a watched room's entry, allowed whenever the block exists and governing only the guess (W13), validated by `./cave apply` with each error named by its field (among them a value out of its range and a key of the guess without `guess: true`). `heating.yaml` stays at version 1. The names are this package's to choose; the plan's are proposals.
- **The concept**: rules W1 and W10 rewritten to include the guess (W13, W16), the row of `switch.cave_window_reminder` in section 5.2 (off: no guess's notification either), the sentence of section 5.1 that the reminder does not know a room of `watched_rooms` changed, the keys written into section 5.1 (a contract change), and the part of section 5.10 moved from planned to built.
- **The fixtures**: the 18 recorded events as test data: of each, only the room sensor's temperature and humidity states, by seconds from the event's start, with its kind and whether its room has a thermostat. The weather service's outdoor series and the hallway's series are not included (a series of outdoor readings over hours could be matched against public weather archives to find the dates); the review's per-event gap is all that is kept of the outdoor air. A test runs each event through the pure module with the defaults and checks the review's table (acceptance). Where the module moves a time, the pull request updates the review's table and says why.
- **Documentation**: the integration's README (the keys, W13 to W20, what the guess cannot know, how to switch it off); `docs/dashboard-and-notifications.md` (the guess's notification, its title and text, beside the reminder's); `docs/bluetooth-sensors.md` (that a room sensor with humidity can stand in for a contact for a window left open, and where a contact is still the better choice: short airings, a door to a cold room, a room without a window); `docs/pairing.md` (the same for a FRITZ! home); `docs/hardware-acceptance.md` (one point: for the first weeks with `guess: true`, each notification noted against what was open, so that the owner can decide whether a later stage gives a guessed opening the reminders of W3, concept section 5.10); the review of the recordings where the build moves a number.

**Acceptance**

- For every rule W13 to W20 a test in the pure module that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among them: a fall of the median by `guess_fall` within `guess_within` begins an opening, one 0.1 K short or spread over longer does not; a burst of a minute and its fall begin nothing, the same burst held for 10 minutes and its fall do; the median's weights for a value held from before the 5 minutes, and a value held for exactly half of them (the lower one counts); a state stamped earlier than the one before it is taken as held from that one's time; a fall after a steady spell of hours, with no state written in between, begins one; the dew point equals the mould guard's for the same readings; after a guessed closing the median keeps its readings and only the reference begins anew, after a start, a reload that gives the guess and a break both do and nothing begins for 5 minutes, and a reload that keeps the room begins nothing anew; a sensor unavailable for 9 minutes in the middle of a fall keeps the history and the guess begins as without the gap, one unavailable for 10 minutes begins history and reference anew; the "minutes ago" of the text counts from the last moment the level was held; a rise of `guess_recover` above the lowest ends it and removes the notification, 0.1 K less does not; one notification per opening with the texts of W16; an opening that begins while W5 holds it back (outdoor at `colder_than`, home mode `off`, room switched off, switch off) sends none, also not when W5 no longer holds it; a synthetic shower, a rise of the dew point by several kelvin and then, with the window shut, a decay that reaches `guess_fall`, begins a guess and notifies, as the owner accepted (concept section 5.10, decision 6); a person's rise of 0.5 K during a guessed opening ends it, and the next guess within 30 minutes of the first notification sends none while one after 30 minutes does; a room with a contact is never guessed for, also while the contact is unavailable; a room with `window_reminder: false`, a room without a humidity sensor and an entry of `other_rooms` alone never; a stale sensor drops the opening and its notification without a message; a restart keeps nothing and begins nothing in its first 5 minutes; a reload keeps a room whose sensors stay and ends the opening of one that lost the guess.
- **Every recorded event**, run through the module with the defaults, gives the review's table. Fixed: which events begin a guess and notify (every window left open 50 minutes or more, the tilt e04, the wide-open airing e14 and the door e05) and which do not (n01 to n04, e01, e06, e08 and e13, the misses, the door's guess and a guess after a shower being accepted by the owner, concept section 5.10); that every guess on a window whose closing is recorded is seen closed, each within the reminder's `delay` of 20 minutes of its recorded closing; and the six falls outside the events beginning a guess as the table shows, the one before e14 (the winter garden's door, e13's other opening) and the one after e07 (e09's window) with their labels, the other four unlabelled and counted as neither right nor wrong. May move: the times of beginning and end, which depend on when the module evaluates; a time that moves by more than 60 s from the table is written into the review's table with the reason.
- **In Home Assistant**, on the FRITZ! home of work package 18 with its fake time: stand-ins for a room's temperature and humidity sensors whose dew point falls by `guess_fall` within `guess_within` give one notification with the guess's text through `script.cave_notify`, send no command to the thermostat and start no window pause; the rise ends the opening and removes the notification; the same in a watched room; with `outdoor_temperature` at 20 °C, or the switch off, nothing; the switch's attribute `rooms` unchanged.
- A home without `guess`, and one with `guess: false`, sends exactly what it sent before; the existing tests of the reminder and the dashboard's golden files pass unchanged.
- The pipeline is green with the device matrix and the end-to-end job, and so is the server rehearsal where it starts.

**Paths:** `custom_components/cave_heating/` (the new pure module, `runtime.py`, `schema.py`, `const.py`, README) with `tests/cave_heating/` and the fixtures, `tests/fritz_home/`. Shared: `docs/concept.md` (sections 5.1, 5.2 and 5.10), `docs/reviews/window-guess-recordings.md`, `docs/dashboard-and-notifications.md`, `docs/bluetooth-sensors.md`, `docs/pairing.md`, `docs/hardware-acceptance.md`, this file (the package's row and section).

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

---

## WP62 — One broker login per client

**Goal.** Every client of the MQTT broker logs in with a login of its own, and the broker lets each read and write only the topics it needs: least privilege on the broker, as everywhere else in the system.

**Background.** Asked for by the owner on 14 December 2026. The broker listens on `127.0.0.1` and on the Compose network only, and asks for a password (concept sections 4.1 and 10). There is one login, `CAVE_MQTT_USER` with `CAVE_MQTT_PASSWORD`, written by `./cave init` (concept section 4.2), and every client uses it: Home Assistant's MQTT integration (set up by `cave bootstrap`), Zigbee2MQTT (profile `zigbee`), wmbusmeters (profile `radio`), the simulator in the demo and the pipeline, and the broker's own health check in `compose.yaml`; `mosquitto/mosquitto.conf` has no access control list. Each client's topics are fixed, so a list per login is small, and a further client (a Shelly set up for MQTT, a future integration) then gets a login of its own instead of the one all share.

An installed server cannot take both changes in one release: the nightly update runs the installed release's code, which checks the new release's Compose file against the server's `.env` (`ops/cave_ops/commands/update.py`, "does not accept this server's .env") and refuses a release that needs a variable the server lacks, until the owner runs `./cave init` (the same limit concept section 4.6 records for work package 34). So the package is delivered in two pull requests, each a release of its own.

**Waits for:** work package 2 (the broker), merged. Best finished before work package 54 starts, so that the penetration test meets the access control list.

**Deliverables**

- **Step 1, the logins exist.** One login per client of a home: Home Assistant, Zigbee2MQTT, wmbusmeters and the health check. Proposed: `CAVE_MQTT_USER` and `CAVE_MQTT_PASSWORD` stay Home Assistant's login, so that the MQTT entry that `cave bootstrap` stored needs no change; the others get variables of their own in `.env`; the names are this package's to choose. `./cave init`, every run of `cave update` as root (before it checks a release), `cave restore` (a backup taken before the package) and `cave demo` create a login that is missing and write the password file, which the service user cannot rewrite once the broker's container owns it. No client changes its login in this step and no list is in force, so the step changes nothing a client sees. The logins are created whatever profiles are on. `./cave init` run as the service user once the broker's container owns the password file cannot rewrite it; today a stamp of the one login stands in for that check (`ops/cave_ops/paths.py`), and the package says how the stamp covers every login. The simulator's login exists only in the demo and the pipeline, never in a home's password file.
- **Step 2, the clients switch and the list is in force**, merged only after the owner's server has installed step 1 (its `cave status` names the release). Each client is given only its own login, in `compose.yaml` and `compose.sim.yaml`; a client whose profile is off gets none in its environment. The access control list is a tracked file in `mosquitto/` beside `mosquitto.conf`, mounted read-only as that one is: per login what it may read and what it may write, and nothing else. The topics are taken from what the clients really use, read from the code and the pinned versions, among them Home Assistant's `homeassistant/status` (written by Home Assistant, read by Zigbee2MQTT and the simulator), the empty retained discovery messages Home Assistant writes when an entity is removed, Zigbee2MQTT's `bridge/request/#` and `bridge/#`, the simulator's own topics, wmbusmeters' `cave/radio/#` (which the guides also tell the owner to watch with its login), and what the clients run by hand (the Zigbee recorder `cave_sim.zigbee.record`, `mosquitto_sub` inside the wmbusmeters container) need. A rule written too narrow drops a device's states without an error, so none is guessed.
- **The pipeline**: every new password on the lists that mask secrets by name (`.github/workflows/e2e.yml`, `tests/e2e/mask-secrets.sh`, `tests/e2e/conftest.py`), and the broker checks of `.github/actions/stack/` and `.github/actions/sim/` on the logins they stand for.
- **The rehearsal**: a part that installs the newest published release on the rehearsal's machine and updates from it to the commit under test, since the existing parts build every release from that commit and cannot show an update from a release that lacks step 1.
- **The concept**: the rows of the broker and of wmbusmeters in section 4.1, the variables in section 4.2, and what `update`, `restore` and `demo` do in section 4.4 (each a contract change), and the broker's statement in section 10.
- **Documentation**: `.env.example`, `docs/install.md` and `docs/operations.md` (the logins, how to give a new client one, that the update writes the password file), `ops/README.md`, `docs/costs.md` and `docs/hardware-acceptance.md` (the commands that watch the radio topics, with the login to use), `sim/README.md`. The owner's checklist in `docs/hardware-acceptance.md` gains a point for a home with a Zigbee coordinator: after step 2, every Zigbee device still reports and takes a command.

**Acceptance**

- Step 1: the update that installs step 1 still runs the previous release's code and creates nothing; the first run of step 1's own code as root creates the missing logins, also a run with nothing to install and one with `CAVE_AUTO_UPDATE=0`; `./cave init` run again changes nothing (concept section 4.4); a restore of a backup taken before step 1 ends with every login; the broker's log and every client's connection are unchanged. Tests in `tests/ops/` and the rehearsal.
- Step 2, against the pinned Mosquitto image in the job that has containers: every login can read and write what its client needs, wildcard subscriptions included, and is refused everything else, shown per login with at least one topic of each other client and one outside all of them. A refused publish is dropped without an error under MQTT 3.1.1, so a test checks with a second client that nothing arrived. An anonymous client and a wrong password are refused as before. Each test fails when the list allows the topic.
- Step 2: the demo's scenarios and the end-to-end job pass with every client on its own login, and the broker's log shows each client connected under its own; `tests/e2e/test_first_run.py` is changed only where it logs in itself. (The device matrix runs without a broker and the real Zigbee2MQTT does not run in the pipeline, so neither can show the list; the simulator stands in for Zigbee2MQTT, and the owner's checklist has a point for a home with a coordinator.)
- Step 2: the rehearsal's new part updates from the newest published release, with step 1 installed, to the commit under test and ends healthy, with each client connected under its own login.
- No password appears in a log, in `docker compose config` printed by the pipeline, or in a test's output.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which both steps start.

**Paths:** `mosquitto/`, `compose.yaml`, `compose.sim.yaml`, `.env.example`, `ops/cave_ops/` (`init`, `update`, `restore`, `demo`, the `.env` file, the paths) with `tests/ops/`, `wmbusmeters/`, the simulator's MQTT settings in `sim/`, `tests/e2e/`, `.github/actions/stack/`, `.github/actions/sim/`, `.github/workflows/e2e.yml`, `tests/server/` (the new part). Shared: `docs/concept.md` (sections 4.1, 4.2, 4.4 and 10), `docs/install.md`, `docs/operations.md`, `ops/README.md`, `docs/costs.md`, `docs/hardware-acceptance.md`, `sim/README.md`, this file (the package's row and section).

**Implementer:** Opus 5.5, extra-high (step 1); Opus 5.5, medium (step 2, at the owner's request to save usage). **Reviewer:** Opus 5.5, high.

---

## WP63 — Where a reading by radio came from

**Goal.** A reading received by radio shows whether its telegram was encrypted, and a corrected reading shows that it was corrected and how.

**Background.** Asked for by the owner on 14 December 2026, together with work package 62. A reading's source is one of `phone`, `dashboard` and `radio` (`custom_components/cave_costs/ledger.py`); a telegram of an allocator can arrive encrypted (OMS security mode 5) or plain, and concept section 15.9 already names a problem `not_encrypted`. The architecture review's finding F1.5 ([docs/reviews/architecture.md](reviews/architecture.md)): a corrected reading keeps the source of the reading it replaces.

**Waits for:** work package 30 (the allocators by radio), merged.

**Deliverables**

- **Encrypted or plain.** The package first finds out, from the pinned wmbusmeters (its JSON for the `qcaloric` driver, its log, the meter file with or without a key), how a decoded telegram tells whether it was encrypted, and records the source it read. A reading by radio then carries that as a field of its own, shown where the reading's source is shown; readings stored before the package show it as not known, and the stored state is read as before. If wmbusmeters does not tell it, the pull request stops there and the owner decides.
- **The correction's source.** A correction records the source it was made by: the phone's action, the dashboard's button, or the service `correct_reading` (whose source the package names); a later telegram that completes a reading by radio (`custom_components/cave_costs/runtime.py`) keeps the source `radio`. Every caller of `ledger.correct` is covered, and the reading it replaces is kept as the one it corrects.
- **The concept**: section 15.9, the reading's new field and the correction's source (a contract change).
- **Documentation**: the `cave_costs` README and `docs/costs.md`, what the field shows.

**Acceptance**

- A reading from an encrypted telegram and one from a plain telegram, both from the simulator's telegrams through the real image, show the difference; a reading stored before the package shows "not known".
- A corrected reading by radio shows its own source, and does not make a second reading of that day; each with a test that fails without the change.
- The pipeline is green with the device matrix and the end-to-end job, and so is the ARM64 run where it starts.

**Paths:** `custom_components/cave_costs/` with `tests/cave_costs/`, the simulator's telegrams in `sim/` where a test needs both kinds. Shared: `docs/concept.md` (section 15.9), `docs/costs.md`, this file (the package's row and section).

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

---

## WP64 — The lamps

**Goal.** Two lamps, in the living room and the winter garden, are switched from the dashboard and the phone app through Shelly Plug M Gen3 plugs. They restore their last state after a power cut, and are switched off when nobody is home. This is concept section 18, rules B1 to B3 and B8.

**Background.** Asked for by the owner on 15 December 2026, with two plugs ordered, one per lamp; his decisions of the same day are in concept section 18.5. Home Assistant's own Shelly integration at the pinned 2026.12.2 and `aioshelly` 14.8.0 cover the plug (concept section 18.1, with what was read). Nothing is needed in `compose.yaml` or the provisioning. The remote is work package 65; a Bluetooth proxy is a later option.

**Waits for:** work packages 21 (the simulated Shelly), 40 (the dashboard), 42 (the holiday's sensor) and 45 (devices that matter), and the key `follows_away` of pull request #189. All are merged.

**Deliverables**

- **The file** `cave/lamps.yaml` with its `lamps` key (concept section 18.4; the names are this package's to choose), applied as the cooling's file is:
  - Its validator runs in the one-off Home Assistant container against the `heating.yaml` it is applied with, beside the generator under `tools/`. It names each error by its field: an entity of another domain, a `room` that is not in `rooms` (a watched room included), a lamp's id given twice, an unknown key.
  - `apply` runs it and stores the applied copy, and removes the copy when the file is gone. The update's pre-check and `cave restore` run it too, and `status` names the file.
  - `cave_heating` does not read it.
- **The generated automations:**
  - **What they hold:** rule B3, generated by the dashboard's generator from the applied copy into a directory of the state directory that only the generator writes. The automation has a stable `id`, a named `mode`, and the triggers of B3: `binary_sensor.cave_home_occupied` from `on` to `off`, `select.cave_home_mode` to `away` from `auto` or `off`, and, only while `holiday` is configured, `sensor.cave_holiday` to `holiday`. A second part switches off a lamp that comes back from `unavailable` and is on while the home is away, as concept section 18.3 defines away (the warm-up is not away; an occupancy sensor that is `unavailable` is home). The lamps with `off_when_away: false`, and those whose `room` has `follows_away: false`, are left out.
  - **The include:** `homeassistant/configuration.yaml` loads the directory with `!include_dir_merge_list`, so a missing directory is an empty list.
  - **Writing and reloading:** `apply` reloads Home Assistant's automations after writing them. The update and `update --recover` either regenerate the directory before Home Assistant starts, or reload the automations after it is healthy; the package chooses one and writes down why. `./cave demo` makes them for the demo's own state.
  - **The record:** what the generator made is recorded as for the dashboard (`CAVE_DATA/.cave/dashboard.json`), or in a record of its own.
  - **For work package 65:** the remote's automations go into the same directory.
- **The simulated plug:** the simulated Shelly (`sim/cave_sim/shelly/`) gains the Plug M Gen3 as a second model, from a fixture transcribed from Shelly's API pages as the Shelly 1 Gen4's was:
  - `switch:0` with its power, energy, voltage, current and temperature, a lamp's load behind it, and no input;
  - `initial_state` with "restore last";
  - the loss of Wi-Fi and of power, as for the Gen4.

  The control API switches it at the device, as a person at the plug's button would, and cuts its power and its Wi-Fi.
- **The device matrix:** the Plug M Gen3 through the real Shelly integration: the switch, power and energy, a Wi-Fi loss, and the state after power returns with "restore last".
- **The dashboard:** a tile per lamp in the rooms view after the flat at a glance, and on the page of the room it names. Built-in cards only, through the allow-list; nothing without `lamps.yaml`.
- **The demo:** the demo home gains two lamps on simulated plugs. `tools/bootstrap.py` adds the plugs through the Shelly integration's config flow, as it adds the garage door's Shelly today. A demo scenario sends the home away and shows both lamps off.
- **The guide**, a section of `docs/pairing.md` or a document of its own:
  - the plug's web-page settings of B2, by Shelly's documentation, as the garage door's guide does for the Shelly 1 Gen4, "restore last" among them;
  - adding the plug to Home Assistant;
  - the file with an example, and what B3 does and does not do;
  - labelling a plug "Cave ignore" if it is added before it is used.
- **The owner's checklist**, a section of `docs/hardware-acceptance.md`:
  - each plug's settings and its Wi-Fi signal where it is placed;
  - each lamp switched from the dashboard and the phone;
  - "restore last" tried on the table, with the lamp on and with it off;
  - the home sent away by "Leaving now", both lamps off, and nothing on again at "Back home".
- **The guide also says** that a lamp switched on by hand while nobody is home goes off again if its plug drops off the Wi-Fi, or when Home Assistant restarts (the nightly update included), and why (concept section 18.3, B3).
- **The concept:**
  - section 4.2 (the file, its applied copy and the generated directory), 4.4 (`apply`, `update`, `restore`, `demo`, `status`) and 4.5 (the home description, the validator, and the generated automations beside "Heating dashboard"), each a contract change;
  - the products in section 3.1, the tiles in section 6, the simulators in section 8;
  - section 18 from planned to built for the lamps;
  - section 18.4 added to the list of contract sections in `CLAUDE.md` and in this file's delivery steps.

**Acceptance**

- **A home without `lamps.yaml`, as the owner's is today, changes nothing:** no generated file, the dashboard's golden files unchanged, and Home Assistant starting and passing its configuration check. The server rehearsal shows the same for an installed server updated from the release before.
- **After an update that changes the generator,** the new automations are the ones running. Shown by the rehearsal or by tests of the update, for whichever way the package chose, also for:
  - `update --recover` and the next run after a regeneration that was cut off;
  - a rollback, after which the automations are the previous release's generator's output; with "regenerate before start", the rollback regenerates them with the release it returns to;
  - a `cave restore`, after which they are owed and made, as the dashboard's record does.
- **B3 through Home Assistant, with the real `cave_heating` and its presence stand-in, in fake time,** loading the automations the generator really writes, not hand-written ones:
  - When the home becomes away by presence after the away delay, by the home mode `away` and by a holiday in effect, each lamp that is on is switched off once.
  - A lamp switched on by hand while the home is away stays on, until its plug drops and comes back. Then it is switched off: after a Wi-Fi loss of the simulated plug, and after a restart in which the Shelly entry loads after the automations.
  - The warm-up of a holiday is not away, and an occupancy sensor that is `unavailable` is home: a plug coming back then is not switched.
  - A lamp that was unavailable at the change, or whose plug's power returns with "restore last" while the home is away, is switched off when it is available.
  - Coming home switches nothing on.
  - Nothing happens for a change from or to `unavailable` or `unknown` of any of the three home entities (the change from `unavailable` through a reload of `cave_heating` by `apply`), for their states at a start or restart of Home Assistant while the home is away, or for a presence entity held as home by section 5.4.
  - A home without `holiday` has no holiday trigger.
  - A home without `presence` acts only on the home mode and the holiday.
  - A lamp with `off_when_away: false`, or in a room with `follows_away: false`, is never switched.

  Each with a test that fails when the rule is broken. The pull request lists the breakages tried.
- **The validator** refuses each error above, named by its field, and an invalid file changes nothing.
- **The simulated plug** answers the real Shelly integration as the Gen4 does, with its meters, and restores its last state after a power cut.
- **No test or fixture holds a real time of a change to away,** or an address or setting of the owner's plugs.
- **The pipeline is green** with the device matrix and the end-to-end job, and so are the server rehearsal and the ARM64 run, which `homeassistant/`, `tools/`, `compose.sim.yaml` and the end-to-end tests start.

**Paths:**
- **Own:** `sim/cave_sim/shelly/` (the second model and its fixture) with `tests/sim/`; `tests/devices/` (the matrix); the validator and `tools/render_dashboard.py` with its golden files and `tests/tools/`; the new guide section.
- **Shared:**
  - `homeassistant/configuration.yaml` (the include) and `ops/cave_ops/` (`apply`, `update`, `restore`, `status`, `demo`, `state.py`, `paths.py`, `dashboard.py`, the validator's dispatch) with `tests/ops/`;
  - `tools/bootstrap.py`, `sim/cave_sim/control_api.py`, `sim/cave_sim/home.py`, `sim/cave_sim/runtime.py`, `sim/demo/`, `compose.sim.yaml`;
  - `tests/e2e/` with `tests/e2e/shard.py` and `tests/e2e/check-ha-log.sh` (any new log line), `tests/demo/`, `tests/server/`;
  - `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/pairing.md`, `docs/hardware-acceptance.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `docs/install.md`, `README.md`, `CLAUDE.md`;
  - `docs/concept.md` (sections 3.1, 4.2, 4.4, 4.5, 6, 8 and 18), and this file.

Whichever of this package and another one that touches the same places merges second rebases.

**Implementer:** Opus 5.5, extra-high. **Reviewer:** Opus 5.5, high.

---

## WP65 — The remote

**Goal.** A four-button Bluetooth remote, used by a second person in the household, switches the lamps of work package 64: button 1 the living room lamp, button 2 the winter garden lamp. It is encrypted, and a press acts once, when it is made. This is concept section 18, rules B4 to B8.

**Background.** Asked for by the owner on 15 December 2026, with one Shelly BLU RC Button 4 ZB ordered, used over Bluetooth since the home has no Zigbee; his decisions are in concept section 18.5. Home Assistant's own Bluetooth and BTHome integrations at the pinned 2026.12.2, with `bthome-ble` 3.25.0, cover it (concept sections 18.1 and 18.2, with what was read). It is received by the server's own Bluetooth (work package 36). The pipeline's runners have no Bluetooth, so its tests run in-process.

**Waits for:** work package 64 (the lamps and the generated automations), and 36 (Bluetooth), which is merged.

**Deliverables**

- **The configuration**: the key `remote` of `cave/lamps.yaml` (concept section 18.4). The validator refuses each of these, named by its field:
  - an action other than a lamp's toggle (B4);
  - a lamp that is not in the file;
  - a kind of press the remote does not send (`hold_release` among them);
  - a button and kind mapped twice;
  - an `event` that is no event entity.
- **The behaviour**: one generated automation per mapping, in work package 64's directory, with the trigger `event.received` for its button and kind and the lamp's toggle. Each has a stable `id` from its button and kind and the mode `queued` (B5). `apply` reloads them as it does B3's.
- **The simulated remote**, in-process: BTHome v2 advertisements of the BLU RC Button 4 ZB, built as the BTHome format and `bthome-ble` describe them. They are handed to Home Assistant through its Bluetooth test helpers, with a source of their own, and include:
  - each button and kind of press, with the packet id;
  - the beacon with the battery and the firmware;
  - with and without the sleepy flag;
  - encrypted with AES-CCM and a key made for the test, and as a plain advertisement from the same address.
- **The device matrix**: the remote through the real BTHome integration: the event entities and their kinds of press, the battery, encryption, and a plain advertisement refused. `bthome-ble` 3.25.0 joins the dev group as Home Assistant requires it, and joins the version check's client libraries (`CLIENT_LIBRARIES` in `ops/cave_ops/versioncheck.py`, and the line of `CLAUDE.md` that lists them).
- **The dashboard**: the mapping in words under the lamps' tiles (B7), only while `remote` is configured.
- **The guide**, a section of `docs/bluetooth-sensors.md`:
  - pairing the remote (four presses) and its firmware;
  - setting the encryption key once with Shelly's app;
  - adding it in Home Assistant with the key, and where the owner keeps the key and what to do if it is lost (B6);
  - pressing each button once, then writing the mapping with the entity IDs Home Assistant shows (B5);
  - the file with the owner's two mappings as the example.
- **The owner's checklist**, a section of `docs/hardware-acceptance.md`:
  - whether Shelly's app asks for an account to set the key;
  - the firmware shown;
  - whether the advertisements carry the sleepy flag;
  - each mapped button pressed once from where the second person uses it, each acting once, and the unmapped buttons doing nothing;
  - the battery shown;
  - BTHome's repair raised for a plain advertisement, if the owner wants to try it by switching the encryption off and on again in the app.
- **The concept**: the key `remote` in section 18.4 and the contract sections that name the file, section 10 (the remote, its key and what a forged or replayed press can reach), and section 18 from planned to built for the remote.

**Acceptance**

- **Through Home Assistant with the real BTHome integration** and the simulated, encrypted remote:
  - Each mapped button and kind toggles its lamp once. An unmapped button, or another kind of the same button, does nothing.
  - A packet repeated within 4 seconds acts once.
  - These never act: a restart and a reload of Home Assistant, a reload of the automations, a restored event entity, a packet replayed at the start, the first press that creates a button's entity, and a plain advertisement from the encrypted remote (with BTHome's repair raised).
  - A lamp whose plug is unavailable is not switched.
  - Two presses in quick succession both act.

  Each with a test that fails when the rule is broken. The pull request lists the breakages tried.
- **The validator** refuses every action other than a lamp's toggle, each named by its field; a test fails if one is accepted.
- **No test, fixture or document holds a real address, key or time of a press.**
- **The pipeline is green** with the device matrix, and so are the server rehearsal, which `tools/` and `ops/cave_ops/versioncheck.py` start, and the ARM64 run, which `uv.lock` starts. The security scan, which `uv.lock` starts, is read: `bthome-ble` and what it brings are new to the lock, and what they bring is fixed or accepted in `security/accepted.yaml`.

**Paths:**
- **Own:** the simulated remote with its tests; `tests/devices/` (the matrix row).
- **Shared:**
  - the validator and `tools/render_dashboard.py` with their golden files and `tests/tools/`;
  - `pyproject.toml`, `uv.lock`, `ops/cave_ops/versioncheck.py` and `CLAUDE.md`;
  - `homeassistant/configuration.yaml`, only if the owner excludes the presses from the recorder (concept section 18.5);
  - `docs/bluetooth-sensors.md`, `docs/hardware-acceptance.md`, `docs/devices.md`, `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 10 and 18, and those that name the file), and this file.

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

---
## WP66 — The lamps at dusk

**Goal.** A lamp the file asks for goes on at dusk while someone is home, also when someone comes home later in the evening, and off at a set time. A hand change in between holds. This is concept section 18.3, rule B9.

**Background.** The owner decided on 20 December 2026 that a lamp can be switched on at dusk while someone is home, and off at a set time. This package makes it part of the system, generated from `cave/lamps.yaml` beside rule B3's automations (work package 64), so that it is reviewed, tested and kept with the file. Home Assistant's own `sun` and `time` triggers and conditions at the pinned 2026.12.2 cover it; nothing new is installed. Concept section 18.5 had "a lamp switched by the sun" as a later option.

**Waits for:** work package 64 (the lamps' file, the generated automations and their reload by `apply` and the update), which is merged. Work package 65's automations share the file and come before this package's.

**Deliverables**

- **The configuration**: the optional key `dusk` of a lamp in `cave/lamps.yaml` (concept section 18.4), with `minutes_from_sunset` (whole minutes, −180 to 180, default 0) and `off_at` (`HH:MM`, required; before 12:00 it is after midnight). The validator refuses, each named by its field (`dusk.<key>`): a `dusk` that is no mapping, an unknown key of it, an offset that is no whole number or out of range, a missing `off_at`, and an `off_at` that is no time `HH:MM`.
- **The behaviour**: one generated automation per lamp with `dusk`, in work package 64's file after the remote's, with the stable id `cave_lamp_dusk_<lamp id>` and the mode `queued`. Its triggers: Home Assistant's `sun` trigger at sunset with the offset, the occupancy sensor from `off` to `on` (only with `presence`), and the `time` trigger at `off_at`. The lamp goes on at the first two while someone is home (occupancy `on`, home mode `auto` or `off`, no holiday in effect), in the evening, and while it is `off`; it goes off at the third while it is `on`. `apply` and the update reload it as they reload B3's.
- **The device matrix**: rows for B9 through Home Assistant, with its own `sun` integration and a clock moved across sunset, on the simulated plugs.
- **The guide**, a part of `docs/lamps.md`: the key with invented values as the example, the home location Home Assistant needs for sunset, what B9 does and does not do, the clock changes, and off times that surprise.
- **The owner's checklist**, a point of `docs/hardware-acceptance.md`: the home location set, and the lamp on at dusk while someone is home and off at the set time.
- **The concept**: rule B9 in section 18.3, with B1, B3 and B8 saying how it fits; the key and the automation in section 18.4 and "Generated automations" in section 4.5, which are contracts; the decision in section 18.5.

**Acceptance**

- **Through Home Assistant with the real `cave_heating`, its presence stand-in and Home Assistant's own sun, in fake time across sunset,** loading the automation the generator really writes:
  - At dusk, while someone is home, a lamp that is off goes on once.
  - At dusk it does not go on while the home is away by presence, while the home mode is `away` with the phones at home, or while its plug is unavailable; nor when that plug comes back later.
  - A home without `presence` counts as occupied: the lamp goes on at dusk, and there is no arrival trigger.
  - An arrival (the occupancy sensor from `off` to `on`) between dusk and the off time switches it on; one before dusk or after the off time does not.
  - At the off time a lamp that is on goes off once.
  - An off time after midnight keeps the evening open past midnight: the lamp is still on after midnight and goes off at its time, and an arrival after midnight and before it switches the lamp on.
  - A lamp switched off by hand after dusk stays off; one switched on by hand after the off time stays on.
  - A reload of the automations, a start of Home Assistant (the occupancy sensor's first state, the plug's entry loading late) and the occupancy sensor back from `unavailable`, between the edges, switch nothing; the next edge acts.

  Each with a test that fails when the rule is broken. The pull request lists the breakages tried.
- **The validator** refuses each error above, named by its field; a test fails if one is accepted.
- **The generated file**: tests of the automation for a lamp with and without the key, for a same-evening off time, one after midnight and `00:00`, and for a home without `presence` or `holiday`; a golden file of a home with the key.
- **A home without the key changes nothing:** the golden files of every other home stay byte for byte, a `lamps.yaml` without `dusk` gives the same automations as before, and so the update reloads nothing for it.
- **No test, fixture or document holds a real location, the owner's lamp or his values, or a time of his day:** examples use invented lamps and values, and the tests take their moments from the sunset of the test library's location on the day after they run.
- **The pipeline is green** with the device matrix, and so is the server rehearsal, which `tools/` starts. The security scan, which Python code starts, is read.

**Paths:**
- **Own:** `tests/devices/test_lamp_dusk.py`, `tests/tools/golden/dusk/`.
- **Shared:**
  - the validator `tools/lamps.py` with `tests/tools/test_lamps.py`;
  - `tests/devices/capabilities.py` (the matrix rows) and `tests/devices/lamp_rig.py`;
  - `docs/lamps.md`, `docs/hardware-acceptance.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `docs/demo.md` (a link);
  - `docs/concept.md` (sections 4.5 and 18), and this file.

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high.

## WP67 — The guess tells a door from a window

**Goal.** The window guess of work package 56 does not report an open window when the moisture of a shower, or of a kitchen hood whose exhaust ends in the room, only leaves through a door. This is concept section 5.10, rule W14b.

**Background.** The guess notifies when a room's dew point falls `guess_fall` (1.1 K) below its highest value within `guess_within`. After a shower the dew point rises; when the door to the rest of the flat is then opened, the moisture spreads and the dew point falls back to about the room's level before the rise, which is more than 1.1 K below the peak, and the guess reports an open window that is shut. An open window instead takes the dew point below the level before the rise. An offline analysis of labelled airings in the owner's home, which the owner approved for building, found values that kept 16 of 17 true airings, suppressed the door case, and delayed windows opened soon after a shower; airings without a preceding rise were delayed by minutes at most, but "a rise" is any drift of the dew point of more than about 0.8 K within `guess_baseline`, so a window simply left open after such a drift is also guessed later (in the recordings of work package 56 by about a quarter of an hour to half an hour). No reading of the owner's home is in the repository beyond the recordings of work package 56.

**Waits for:** work package 56, which is merged.

**Deliverables**

- **The rule W14b** in `custom_components/cave_heating/window_guess.py`: on top of W14a, an opening begins only if the median is at least `guess_below` (0.3 K) below the lowest median within `guess_baseline` (2 hours) before the moment of the highest value, or has fallen at least `guess_deep` (2.5 K) from the highest value. The lowest medians are kept per minute, for `guess_within` plus `guess_baseline` at most, and begin anew where the reference does; a restart starts without them and behaves as before.
- **The configuration**: the keys `guess_baseline` (`"02:00:00"`, 10 minutes to 4 hours), `guess_below` (0.3 K, 0.1 to 3.0) and `guess_deep` (2.5 K, 1.0 to 10.0) in the `window_reminder:` block, each only with `guess: true`, validated as the guess's other keys, with their defaults in `WindowReminderConfig`.
- **The documents**: the keys in `custom_components/cave_heating/README.md` and the guide `docs/dashboard-and-notifications.md`; in the concept, rule W14b in section 5.10 and the keys in sections 4.1 and 5.1 (contracts) and in the list of what the guess cannot know.

**Acceptance**

- A door after a shower (the dew point falls back to the level before the rise) begins no guess; a window after a shower (it falls below that level) does, later than before the rule; a fall of `guess_deep` or more does whatever the level before; an airing without a preceding rise begins at the moment it did before; a restart without history behaves as before; the history is bounded. Each with a test that fails when the rule is broken.
- The validator accepts each new key at both bounds and refuses a value outside them and a key without `guess: true`, naming the field.
- The tests of the recorded airings are changed only where W14b moves a guess, and say so.
- No real reading, date, time of day or duration of an event of the owner's home is added to the repository, a commit or the pull request.
- The pipeline is green; the server rehearsal, which `custom_components/` is not a trigger for, does not run, and the ARM64 run does not either.

**Paths:**
- **Own:** `tests/cave_heating/test_window_guess_door.py`.
- **Shared:**
  - `custom_components/cave_heating/window_guess.py`, `window_reminder.py` and `schema.py`, with their tests `tests/cave_heating/test_window_guess.py`, `test_window_guess_recordings.py`, `test_window_guess_schema.py` and `test_window_reminder_schema.py`;
  - `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 4.1, 5.1 and 5.10), and this file.

**Implementer:** Sonnet 5.5, medium (the owner asked for cheaper agents). **Reviewer:** Opus 5.5, medium.

---
## WP68 — A simpler dashboard

**Goal.** On a phone the owner sees what matters at a glance: whether anything needs attention, each room's temperature against its target, which windows are open and which lamps are on, all on one screen without scrolling far; every detail is one tap away, and nothing that exists today is lost. The generated dashboard and the owner's floor plan say the same things in the same words.

**Background.** The heating dashboard (work package 5) began with a rooms view and a maintenance view. Each later package added to it where its feature belonged, and none took anything away: the banner, the quick actions, the week plan and the room pages (40), the flat at a glance (50), the rooms without a thermostat (51), the costs and insights views, the cooling, garage door and laundry sections and the lamps (64). On the owner's home that is seven views (Rooms, Maintenance, Costs, and a page per heated room) with about 220 cards and elements in all. Beside it the owner made a dashboard "Wohnung" in the Home Assistant UI from work package 50's guide: one view, a floor plan with about 28 elements (room temperatures and targets, lamp toggles). It is stored in Home Assistant, not generated and not in this repository, so it can disagree with the generated one, and it has no costs, windows or alerts. Home Assistant's own Overview and Map remain. The survey of the generated output (the golden files in `tests/tools/golden/`, the demo home and the one with every option) found:

- **The same fact several times.** A room's temperature is on its line, in the flat at a glance (list and graph), on its page and in the thermostat card. The home mode is in the home's section and, as a button, in the quick actions. The week plan is a section of the rooms view and again on each room's page. Problems show in the banner, in the headings' badges and on the maintenance view.
- **Much shown that is rarely needed.** The home's section (the away temperature, the season, the switches of the reminders and the pre-heat) and the week plan are settings, looked at a few times a year, yet they sit in the middle of the first view. The thermostat link losses and the batteries are for maintenance. The 24-hour graph under "At a glance" is a second look at what the room lines show.
- **Hard to understand.** The first view is a long scroll: banner, glance list, graph, lamps, rooms, quick actions, home, garage door, cooling, laundry, week plan, in the order of the package that came last, not of how often each is used. The costs are on their own tab, so today's cost is never seen without opening it. An open window is a badge on a room's page, not on the first view.
- **Two dashboards.** The floor plan is the view the owner likes at a glance, but it cannot show the banner, and the generated dashboard cannot show the plan.

**Waits for:** the owner's go-ahead to build it; the open questions are answered (below). Nothing else: the packages it changes are merged.

**Deliverables**

- **A start view of at most 12 cards on a phone** on the demo home (16 with every feature, as counted under Acceptance), the first tab of `/cave-heating`, in this order, each a built-in card from the allow-list already:
  1. The **banner** as now (only while something needs attention).
  2. **Who is home**: one tile or chip row from the `presence` entities, and the home mode (`auto`, `away`, `off`) with "Leaving now" and "Back home" kept as they are, behind their confirmation.
  3. **The rooms**: one line per room as now (temperature, reason, target; a tap opens the room's page), with an open window shown on the line from the room's window contacts (a visibility condition or a state content, whichever the allow-list has), so that no room page has to be opened to see it.
  4. **Lamps**, only with lamps: the tiles as now.
  5. A single **"More"** entry that opens the view below.

  The garage door, the cooling and the laundry stay on the start view only while they have something to say (a door not closed, a cooled room cooling, a machine running or just finished, a problem), through the `visibility` conditions the allow-list has; their full sections are on the "More" view.
- **A "More" view** (`/cave-heating/more`) that takes what moves off the start view, each section unchanged in content: the home's section (the away temperature, the season, the switches), the week plan, the garage door, the cooling, the laundry and the 24-hour graph of the flat's temperatures. The "At a glance" list is removed, since the room lines show the same numbers; the graph is kept here only (the owner's answer 1).
- **Maintenance, Costs and Insights** stay as views with the same content and addresses. The start view shows no costs (the owner's answer 2); the tabs are reduced to **Home**, **Costs** (only with costs), **Plan** (only with `cave/plan.yaml`) and **More**; Maintenance and Insights become subviews (`subview: true`, their back arrow to "More"), which keeps their addresses; Maintenance and Insights are reached from "More" and, for maintenance, from the banner, as now. The room pages stay subviews with their back arrow to the start view and keep their card, the warm-up buttons and the week.
- **The floor plan and the generated dashboard agree.** The generator writes one more optional view, **"Plan"**, when `cave/plan.yaml` (new and optional, the seventh home file; a contract change of concept sections 4.2, 4.4 and 4.5: the picture's name under `/local/`, and per room and lamp a position `x`, `y` in percent) is present: the picture with a label per room (temperature and target) and a toggle per lamp, with the same names and tap actions as the start view. A home without the file changes nothing. The owner's storage-mode "Wohnung" is then replaced by it; until then it keeps working untouched, and the package never writes to Home Assistant's storage. How the owner's picture reaches the server, and the positions, are the owner's, not the repository's: no real picture or position is committed, and the tests use an invented picture and three invented rooms. The file goes the way `lamps.yaml` went in work package 64: a new validator, plan.py in `tools/` beside `tools/lamps.py` (checking it against the home's rooms and lamps); `cave apply` validates it and stores its applied copy; `cave update` validates it before the switch and `cave restore` runs its validator; `ops/cave_ops/paths.py` names it and `ops/cave_ops/dashboard.py` passes it to the generator. The view uses `picture-elements` with `state-label` and `state-icon` elements, a card type new to the allow-list, added there with only the options it uses.
- **Home Assistant's own dashboards.** The default Overview and the Map are hidden from the sidebar and `/cave-heating` is what the owner's phone opens first. This is a step of the guide, not code: at the pinned version the Map is a storage dashboard and the default dashboard is a setting per user or browser, and the package writes nothing to Home Assistant's storage, not even through its API. `docs/dashboard-and-notifications.md` gets a section "Hiding Home Assistant's own dashboards" that names the settings (the Map's "Show in sidebar", the profile's default dashboard and sidebar order). Nothing is deleted: both stay reachable by their address.
- **Phone layout.** One column at 390 px, tiles with the whole width (`grid_options`), no horizontal scroll, every tap target at least 44 px high as the frontend renders it; on a desktop the cards stand in the columns they do today.
- **Words.** The same name, in the same language, for a room, a lamp and a state on every view and on the plan; one test compares them.
- **Documentation.** `docs/dashboard-and-notifications.md` ("What it shows", the start and "More" views, the plan, and a table of where each thing went), concept section 6 (the Web UI list) and, with `cave/plan.yaml`, sections 4.4 and 4.5. Concept section 6 is changed when this package is built, not by this plan.

**What stays.** Every card of today is reachable, in one tap from the start view through "More", the banner, a room's line or the Costs tab, and in the same words. No entity, setting or notification changes. The room pages, the maintenance view's lists, the costs view with its forms, the insights view and every address (`/cave-heating/maintenance`, `/costs`, `/insights`, `/room-<id>`) keep working, so bookmarks and the notifications' buttons keep their targets. Home Assistant's own Overview and Map are hidden from the sidebar (the owner's answer 5), see "Home Assistant's own dashboards" above.

**Acceptance**

- **Counted, on the golden files** of the demo home and of a home with every feature (a fixture `every_feature` new to `tests/tools/`, with lamps, the garage door, cooling, laundry and costs, since `all_optional` has none of them): the start view has at most 12 cards on the demo home and at most 16 on `every_feature`, counted as top-level cards of the view, headings included, and every conditional card counted as if visible; the open-window mark is part of a room's line, not a card of its own (today: 15 on the demo home, 18 on `all_optional`); the cards of all views together are not more than today's; no card of today is missing. A test lists today's cards by entity and address and finds each on the start view, on "More", on a room page or on a view that stays, or in a table of what was removed on purpose (the "At a glance" list, with the reason).
- **The start view's order and conditions**: tests of the generator for the banner first, the rooms in the order of the file, the open-window mark naming exactly a room's window contacts, no costs card, the lamps only with lamps, the garage door, cooling and laundry cards visible only in the states above and complete on "More", and a home without rooms or without any option still valid.
- **The plan view**: a golden file of a home with `cave/plan.yaml`; the validator refuses, each by its field, a room or lamp that is not in the home's files, a position outside 0 to 100 and a missing picture name; a home without the file has golden files byte for byte as before the package where nothing else changed.
- **The allow-list check passes**, including `picture-elements` with exactly the elements and options the plan view uses, refused when misused; and the written-out lists in the tests equal the generator's; an option new to it is built-in, documented and refused when misused, as in work package 40.
- **The browser check** (`tests/e2e/dashboard_browser.py`) opens every view at the phone width (390 × 844) and at the desktop width, finds no error card, and at 390 also asserts: no horizontal scroll; the banner's (while shown) and the first room's tops inside the first 844 px, and no costs card on the start view; the start view no higher than three screens of 844 px on the demo; the open-window mark on the demo's room while its simulated window is open, and gone after it closes. Its screenshots (`dashboard-screenshots`, with `phone-start.png`, `phone-more.png` and `phone-plan.png`) are the artifact of the job, and the owner approves the look from them.
- **The plan file through the operations**: tests in `tests/ops/` that `cave apply` refuses an invalid `cave/plan.yaml` and stores the applied copy of a valid one, that `cave update` stops before the switch on an invalid one and `cave restore` validates it, and that a home without it behaves as before.
- **The guide step** for Home Assistant's own dashboards is in `docs/dashboard-and-notifications.md` and checked by the document check like the guide's other sections.
- The update regenerates the dashboard as before (`tests/ops/maintenance/test_update_dashboard.py` unchanged, or changed only for new addresses).
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so are the server rehearsal and the ARM64 run, which start because `tools/` and `tests/e2e/` change.

**Paths:**
- **Own:** `tools/render_dashboard.py` with `tests/tools/` (golden files, templates and the new tests), `tests/e2e/dashboard_browser.py` and `tests/e2e/test_dashboard_browser.py`, the new validator plan.py in `tools/` with its tests, and the example of `cave/plan.yaml` beside the other home files.
- **Shared:** `docs/dashboard-and-notifications.md`, `docs/demo.md` (the screenshots' names), `docs/concept.md` (sections 4.2, 4.4, 4.5 and 6), `ops/cave_ops/` (`paths.py`, `dashboard.py`, `commands/apply.py`, `commands/update.py`, `commands/restore.py`) with their tests in `tests/ops/`, `tests/ops/test_apply.py` and `tests/packages/test_real_integration.py` (where they read the rooms view), `.github/workflows/e2e.yml` (the comment on the screenshots), and this file.

**Implementer:** Opus 5.5, medium (the new home file runs through apply, update and restore, as in work package 64). **Reviewer:** Opus 5.5, medium.

**The owner's decisions** (on the plan's open questions)

1. **The 24-hour graph** stays, on the "More" view only.
2. **No costs on the start view**; they are on the Costs tab.
3. **The plan is generated** from `cave/plan.yaml`; "Wohnung" is kept until the owner has compared them on the phone, then deleted by hand, since the package never writes to Home Assistant's storage.
4. **The garage door, the cooling and the laundry** show on the start view only while they have something to say; their sections are complete on "More".
5. **Home Assistant's Overview and Map are hidden** from the sidebar by a step of the guide, as described under "Home Assistant's own dashboards".

---

## WP69 — Rooms that share their air

**Goal.** Two rooms joined by an open passage share their air. When a window is opened in one, the window guess of work package 56 rightly notifies for it; some minutes later the same dry air reaches the other room and the guess notifies for that one too, though its window is shut. This is concept section 5.10, rule W16a.

**Background.** The follow-up can come while the first room's guess is on, or several minutes after it ended. Leaving the second room out of the guess is no solution: it has a window of its own that may be forgotten open.

**Waits for:** work package 67, which is merged.

**Deliverables**

- **The rule W16a** in `custom_components/cave_heating/window_guess.py`: a room of a group whose opening begins while another room of its group has a notified opening, or less than `guess_shared_hold` after such an opening ended (closed or dropped), tracks it as always but does not notify; it is notified when nothing holds it any more and it is still open, with the fall to the lowest median since the opening began, the minutes and the outdoor temperature as they are then; it sends nothing if it closes first. W5 is judged for a waiting opening only at that moment. Only a notified opening holds. The notification of a room in a group names the group's other rooms. W5, the switch, the stale sensor and the reload each have a defined effect on the hold, written in W16a.
- **The configuration**: the keys `guess_shared` (a list of groups of at least two room ids of `rooms` or `watched_rooms`, none by default) and `guess_shared_hold` (`"00:20:00"`, 1 minute to 2 hours, only with `guess_shared`) in the `window_reminder:` block, only with `guess: true`, validated against the rooms of the file, each error naming its field.
- **The documents**: the keys in `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`; in the concept, rule W16a in section 5.10, the keys in sections 4.1 and 5.1 (contracts) and the list of what the guess cannot know.

**Acceptance**

- A follow-up during the first opening, and one after its end within the hold, are not notified; one that closes within the hold sends nothing, ever; one still open after the hold is notified then; the other direction, two openings in one evaluation (the first in the file's order is notified), an opening held back by W5 or the spacing (it holds nobody), a waiting opening that W5 holds back only at its release (never sent) and one that W5 held back for a while earlier (sent), a break of a waiting room, a dropped opening, a reload that changes the groups, and a room in no group with its text byte for byte as before. Each with a test that fails when the rule is broken.
- The validator accepts each new key at both bounds and refuses a short group, an unknown id, an id twice or in two groups, a value outside the bounds and a key without `guess: true` or without `guess_shared`, naming the field.
- A home without `guess_shared` behaves and reads as before.
- No real room name, reading, date, time of day or floor plan of the owner's home is added to the repository, a commit or the pull request.
- The pipeline is green; the server rehearsal and the ARM64 run do not run.

**Paths:**
- **Own:** `tests/cave_heating/test_window_guess_shared.py`.
- **Shared:**
  - `custom_components/cave_heating/window_guess.py`, `window_reminder.py`, `schema.py` and `runtime.py` (the names of the rooms given to the guess), with their tests `tests/cave_heating/test_window_guess_schema.py`, `test_window_guess_ha.py` and `test_window_reminder_schema.py`;
  - `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 4.1, 5.1 and 5.10), and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

---
## WP70 — The wall dashboard and the floor plan in the repository

**Goal.** The wall tablet's start screen and the floor plan that the owner built as two custom cards, today only on the live server, become part of the repository: generated from the home's files so that rooms, lamps and sensors cannot drift, tested in a real browser, and reproduced offline after every container is recreated. This package is a plan; the owner's decisions are at its end.

**Background.** Work package 68 made the generated dashboard from built-in cards only, with a reviewed allow-list (`ALLOWED_CARD_OPTIONS` in `tools/render_dashboard.py`), and a Plan tab of `picture-elements` over the owner's picture with positions in percent (`cave/plan.yaml`, version 1). The owner has since written two custom Lovelace cards by hand and installed them on the live server through Home Assistant's websocket API (a resource in storage and a dashboard in storage). They are not in this repository, not generated, not tested and not reproduced by `cave up`, `cave update` or `cave restore`:

- **The wall card** is one full-screen panel for a tablet: a chip row (who is home, the weather, the outdoor temperature and humidity), the rooms as tiles with temperature, humidity, the heating's target and reason (`climate.cave_<room>`, `sensor.cave_<room>_reason`), the mould risk and the resume button, a dial that sets a room's target (it drags only from its knob), the lamps, a banner from the `sensor.cave_attention_*` entities, and a 24-hour history graph (a websocket call `history/history_during_period`). Everything of the home comes from the card's configuration; the strings in it are German.
- **The plan card** draws each floor itself from a configuration: per floor a `viewBox`, rooms as a rectangle or a polygon with a label box, the temperature and humidity of the room's sensors, switches (a lamp, a helper) at a position, wall gaps and arrows, rooms that are not the household's drawn as hatched shapes without a reading, a presence row, the outdoor values and Home Assistant's map card. Taps call `homeassistant.toggle` and open a room's dialog. It needs no picture.

The readings come from the room sensors of `heating.yaml` (`temperature_sensor`, `humidity_sensor`, Bluetooth sensors included), so the generator can name them. The cards, the geometry and the sensors' names are the owner's and private; this plan, its examples and its tests use three invented rooms and an invented geometry, and the owner's real `plan.yaml` is applied live and never committed, as in work package 68.

**Hard constraints.** R1 and R8: a container recreated by `cave up`, `cave update` or `cave restore` with the internet unplugged shows both cards again with nothing fetched and nothing registered by hand. Concept section 1 puts community add-ons installed through HACS out of scope: this package adds no HACS component, no third-party card, no library, no CDN and no build step; the cards are the repository's own files in plain JavaScript.

**Waits for:** nothing: the owner decided the open questions on 22 December 2026 (below); work packages 64 and 68 are merged.

### Design

**1. The custom-card policy (the central decision).**

Recommended: **the two cards live in the repository as reviewed code, served read-only and registered deterministically.**

- **Where.** homeassistant/www/cave-wall-card.js and cave-plan-card.js (plus `cave-card-common.js` only if both need the same helper; no other file). `compose.yaml` mounts the directory read-only at `/config/www/cave` (like `./homeassistant/packages`), so Home Assistant serves it at `/local/cave/<file>`; the owner's own `www/` (pictures, anything else) is untouched, and `cave apply` refuses a home whose `www/cave` already exists as a directory with files in it, naming the file. A mount of the repository's files means the code that runs in the browser is the code of the installed release, and a rollback brings the older cards with the older generator.
- **Registered by the generator, never by hand or through storage.** `tools/render_dashboard.py` also writes `dashboards/resources.yaml`: one `type: module` resource per card, with the URL `/local/cave/<file>?v=<first 12 hex digits of the file's SHA-256>`, so that a changed file is fetched anew and an unchanged one comes from the browser's cache. `homeassistant/configuration.yaml` reads it under `lovelace: resource_mode: yaml` with `resources: !include dashboards/resources.yaml`. Home Assistant reads the list at start, which `cave apply` and `cave update` already cause by restarting or reloading as they do for the dashboard (the build checks that the pinned version reads it at start and what `apply` must call, and says so in the pull request). With `resource_mode: yaml` the resources saved in storage by the UI are no longer used: the guide says so and tells the owner to delete the two hand-made ones, which is the one manual step; nothing the package writes touches storage. A home without either card has an empty list.
- **Offline and recreation.** Nothing is fetched from outside: the files are in the release, the mount is part of `compose.yaml`, the resource list is regenerated by `apply` and `update` from the files, so a recreated container serves the same cards. The test for it is in the acceptance. The cards load no script, image, font or style from any other origin and open no connection of their own: they use the `hass` object Home Assistant passes them.
- **What the code may do (the "allow-list" of a custom card).** A card is the built-in cards' risk made larger: it runs in the owner's browser with his session, whose `hass` object can call any service and read any state, so a flaw is a flaw of the whole home. The allow-list is therefore written into the card and checked by tests: it calls only `homeassistant.toggle` and `homeassistant.turn_on/turn_off`, `climate.set_temperature` and `climate.set_preset_mode`, `button.press`, `select.select_option` and `input_boolean.turn_on/turn_off`, and each time only on an entity named in its own configuration, which the generator wrote from the applied files; its one websocket call is `history/history_during_period` on entities of that configuration; it navigates only to paths under `/cave-heating`; it builds no markup from a string that did not pass the escape function (no `innerHTML` with configuration or state text, and no `eval`, `new Function`, `import()`, `fetch`, `XMLHttpRequest`, `WebSocket`, `document.cookie`, `localStorage`, `postMessage` or `window.open`).
- **Review.** The reviewer reads the card JavaScript like the code of any package and adds a security read to the verdict: every use of `hass`, every service call and navigation, every place text reaches the DOM, and that the checks below really fail when the file is changed. A change to a card file changes the golden files of the resources (the hash), so it is visible in every review of it. The file's size is bounded by a test (a few hundred lines each, as the owner's are) so that it stays reviewable.
- **Trade-off.** In favour: the cards are what the owner uses, they stay in step with the generator, and the offline story is simple. Against: the repository gains code outside Python that runs with the owner's session, a second kind of frontend to maintain (Home Assistant's frontend internals such as `hass` and `ha-icon` are not a stable API and a Home Assistant bump can break a card, so the version bump's end-to-end run must open the cards), and the review burden is the owner's (an agent reviewer cannot test taste, only code and behaviour).
- **The alternative, "out of the repository".** The cards stay a private deployment of the owner's, with a documented extension point only (a `www` directory and a resource entry). Cheaper and no new attack surface in the public repository, but the cards are not tested, not reproduced by `cave restore` of a fresh server, can drift from the rooms, and the two dashboards of the owner and the generated one stay three. It is the right answer if the owner would rather not have the cards reviewed as product code. The plan recommends the first, and the work package is built so that the second remains possible: the generator's card configuration is the contract and the card is a replaceable file.

**2. Generated, not stored.** Each card's configuration is generated from the applied files, so a room, lamp or sensor added in `heating.yaml` or `lamps.yaml` reaches the cards by `./cave apply`.

- **Dashboards.** The generator writes, beside `dashboards/heating.yaml`, two more files for two more YAML dashboards declared in `homeassistant/configuration.yaml`: `dashboards/wall.yaml` (URL path `cave-wall`, a single panel view with the wall card) and, when `cave/plan.yaml` version 2 is present, the plan card in the existing **Plan** tab of `/cave-heating` in place of the `picture-elements` view (below); the card is a full-width card of a normal view, so the heating dashboard's navigation stays. The wall dashboard has no sidebar entry by default (`show_in_sidebar: false`): it is opened by its address on the tablet.
- **Which panel is the start panel.** As in work package 68 the package writes nothing to Home Assistant's storage: the default dashboard is a setting per user or browser (a profile setting, and the tablet's browser or the app's start address). `docs/dashboard-and-notifications.md` gets a step "The wall tablet" that names it: open `/cave-wall` as the app's or the browser's start page and, if wanted, the profile's default dashboard. Nothing is deleted.
- **What is generated into the wall card's configuration:** the rooms in the file's order with name, an icon, `climate.cave_<room>`, the room's sensors (`temperature_sensor`, `humidity_sensor` of `heating.yaml`), `sensor.cave_<room>_mould_risk`, `button.cave_<room>_resume_schedule` and the window contacts; a room of `watched_rooms` without `climate`; the lamps of `lamps.yaml` with their names; `presence` entities with names; the weather entity for a weather chip and the outdoor sensors of `outdoor_temperature` and `outdoor_humidity` (decision 7); `home_mode`; the five `sensor.cave_attention_*` entities with the maintenance view's path. A colour per room is deterministic from the room's position, so that nothing is stored. Where `heating.yaml` has no key for something, the card shows no value.
- **Words** (point 4) and **icons** come from the same helpers that give the start view its names, so that one test compares them.
- **Without the files.** A home without `rooms` or without either card still validates, and a home that wants neither dashboard changes nothing: the golden files of the existing dashboards stay byte for byte as before except for what point 3 changes.
- **A third file, or a key.** To switch the wall dashboard off, `cave/plan.yaml` is not the place (it is the plan). The wall dashboard is generated whenever the release has the card and the home has at least one room; there is no key for it (decision 8).

**3. `cave/plan.yaml`, version 2.** The contract of work package 68 (concept sections 4.2, 4.4, 4.5 and 6) changes: the picture is replaced by geometry the card draws. A clean break, not a mixed form.

```yaml
version: 2
floors:
  - id: ground                      # unique, a-z, 0-9, _ and -
    name: Ground floor              # shown above the floor; text of the owner's choice
    view_box: [0, 0, 1000, 800]     # x, y, width, height of the drawing's coordinate system
    rooms:
      - id: living_room             # a room of rooms or watched_rooms in heating.yaml, each once in the file
        shape: {rect: [20, 20, 400, 300]}      # x, y, width, height; or {polygon: [[20, 20], [420, 20], ...]}
        label_box: [20, 20, 400, 160]          # optional; where the name and values are placed; default: the shape's bounding box
      - id: hall
        shape: {polygon: [[420, 20], [700, 20], [700, 320], [420, 320], [420, 180]]}
    outside:                        # optional: shapes that are not the household's, drawn hatched, no values
      - shape: {rect: [700, 20, 280, 300]}
        label: Neighbour            # optional text
    lamps:
      - id: reading_lamp            # a lamp of lamps.yaml, each once
        at: [210, 260]
    labels:                         # optional free texts
      - at: [60, 340]
        text: Entrance
    arrows:                         # optional: a path (a polyline of at least two points) with an arrowhead at its end
      - points: [[60, 300], [60, 340]]
    walls_open:                     # optional: gaps in the wall, as segments [[x1, y1], [x2, y2]]
      - [[420, 20], [420, 120]]
```

- **Validation (`tools/plan.py`, as the validator of version 1).** Version 2 is the only accepted version (a version-1 file is refused with a sentence naming the new key, because the generator no longer has the picture view; the migration is by hand and the guide shows it). Each error names the floor, room or lamp and the field: a room or lamp not in the home's files, listed twice (anywhere in any floor), a floor id twice or malformed, a `view_box` that is not four numbers with a positive width and height, a coordinate that is not a finite number or lies outside the floor's `view_box` (with a stated margin), a polygon with fewer than three points or whose edges cross itself, a `rect` with a width or height of zero or less, a `label_box` outside the `view_box`, an unknown key, more than the limits (floors 6, rooms 40 per floor, polygon points 40, labels 40; the card stays small). Texts (`name`, `label`, `text`) are strings of at most 40 characters without control characters, and are escaped by the card. Nothing the file names is an entity id: the generator derives every entity from the room or lamp id, so the plan file cannot make a card control something outside the home's files.
- **Where the entities come from.** The room's sensors and its climate entity are those of point 2; a lamp is `lamps.yaml`'s lamp (its switch). A switch that is not a lamp has no place in version 2, except the derived guest-mode switch of decision 5.
- **The old view and the SVGs.** `picture`, percent positions, the `picture-elements` Plan view and the allow-list's `picture-elements` entry for it are removed in the same pull request, with `homeassistant/plan.example.yaml` rewritten for the new format and the demo's picture (`plan.svg` in `sim/demo`) replaced by invented geometry in `sim/demo/plan.yaml` (three rooms, one floor, one lamp, one hatched shape), which also takes away the picture's copy into the demo's `www`. The owner's own SVGs and pictures stay in his `www` untouched; nothing reads or deletes them, and the guide says they can go. The `/cave-heating/plan` address keeps working: the tab shows the card.
- **A contract change** of concept sections 4.2, 4.4, 4.5 and 6 (and 13.5 only if nothing else names the file): the file's description, the applied copy, the validator's usage, the plan view and the new `www/cave` mount and `dashboards/resources.yaml`, `dashboards/wall.yaml` in the state table of section 4.2, are updated in the build's pull request, not in this plan. `docs/concept.md` section 1's "out of scope" sentence is left alone (it says community add-ons through HACS) and is joined by one line that the repository's own cards are not that; the section 10 gets the card's rules (point 1) as a paragraph. These are sketches here only. The build's edit of section 6 must drop the sentence "It uses built-in cards only, so there is no third-party frontend code" (and its counterpart in `docs/dashboard-and-notifications.md`, "Built-in cards only"), which the repository's own custom cards contradict, and say instead what point 1 allows.

**4. Texts.** The repository is English first and the home's names are the owner's.

- **Names** (rooms, lamps, people) come from the files, in the owner's words, as on the generated dashboard (work package 68's "Words").
- **Fixed texts** (the reasons, "Leaving now", the banner's problems, weather, month and day, "Floor", the dial's labels) are in a table in each card with a language per key, **English and German**, chosen by `hass.locale.language` (fallback English), so that nobody's UI is German by accident. Numbers and dates use `hass.locale`.
- **Tests.** Every key of the table has both languages and none is empty; the reasons of the wall card equal the set of reasons of concept section 5.3 as the integration defines them (a test reads `custom_components/cave_heating` for the set); the banner's problem names equal those of the generated maintenance view; a room's name in the cards' configuration equals its name on the start view and the plan; and the weather states equal Home Assistant's list for the pinned version (the weather entity's `condition` values).
- The German wording the owner uses today is the German half, kept as the owner wrote it where it is a fixed text; the owner reviews it. Open question: whether he wants English at all.

**5. Tests.**

- **Generator goldens** in `tests/tools/golden/`: the wall dashboard and the plan card's configuration for the demo home and for `every_feature` (a home with lamps, a watched room and a plan with two floors, a polygon and an outside shape), and `dashboards/resources.yaml` with the hashes, so that editing a card changes a golden file.
- **The card check** (tests/tools/test_cards.py, the allow-list of a custom card): the files exist and are the ones the resource list names with the hash they have; each is under the size bound; the forbidden calls and sinks of point 1 do not appear (the test strips comments and strings first, and is itself tested with a file that has each); the services named in it equal the written-out list; a card file a mount does not expose fails; a card that is not in the resource list is refused.
- **The units of the card** run in a headless browser through Playwright already used by `tests/e2e/dashboard_browser.py`, against a stub `hass`: the dial moves only when a drag starts on the knob and a drag on the track or the page scrolls instead; a tap on a room opens that room's page; a tap on a lamp toggles exactly that lamp; the banner's tap opens maintenance; an unknown or unavailable state shows "–" and never "NaN"; a text with markup in a name or a state is shown as text.
- **End-to-end** (`tests/e2e/dashboard_browser.py`, the stack of the demo): the wall dashboard and the Plan tab at 390 × 844 (phone), 820 × 1180 (tablet) and a desktop width, each with no error card (`hui-error-card`), no console error, no horizontal scroll, no element wider than its container, every tap target at least 44 px, the demo's rooms and lamp present, a tap on a lamp toggling the simulated plug, a tap on a room reaching `/cave-heating/room-<id>`, the dial's set point reaching the simulated thermostat, and a simulated window opening showing on the room. Screenshots (`phone-wall.png`, `tablet-wall.png`, `phone-plan.png`, `desktop-plan.png`) are the job's artifact, as in work package 68; the owner approves the look from them.
- **Offline after recreation**: in the e2e job, with the stack up and the dashboards open once, the container is recreated (`docker compose up -d --force-recreate homeassistant`) with the runner's outbound network blocked (the job's existing method for the offline check, or `iptables` rules for the container's network), the pages are opened again and render both cards with no error card and no request leaving the host (the browser's request log lists only the stack's origin); the same after `cave update` to the next tag in the server rehearsal's step that already recreates the container, and after `cave restore` (the resource list is regenerated).
- **Operations**: `tests/ops/` check that `apply` refuses a version-1 plan, refuses an invalid version-2 file and writes the applied copy, resources and dashboards of a valid one; that `update` validates before the switch and regenerates the resources for the new release (the hash changes when the card changes); that `restore` regenerates them; that a home without the card or the plan behaves as before; and that `www/cave` in the owner's `www` is refused with its name.
- **Words**: the tests of point 4.

**Deliverables**

- **The two cards** in homeassistant/www/, plain JavaScript without a dependency, with the neutral strings of point 4, no real name, geometry or entity.
- **The generator**: the wall dashboard, the plan card's configuration, `dashboards/resources.yaml`, the card configuration of point 2, and the removal of the picture-based Plan view and its allow-list entry; the new dashboard declaration in `homeassistant/configuration.yaml` and the `www/cave` mount and the resource list's include.
- **`cave/plan.yaml` version 2**: `tools/plan.py` and its tests, the example, the demo's invented plan, `ops/cave_ops` (`paths.py`, `plan.py`, `dashboard.py`, `commands/apply.py`, `_update_plan.py`, `restore.py`) as in work package 68.
- **The documents**: `docs/dashboard-and-notifications.md` (the wall dashboard, the plan file with a migration from version 1, the wall tablet's start page, the resources and the deletion of the hand-made ones, "Why a custom card, and what it may do"), `docs/demo.md`, and `docs/concept.md` as named in point 3 (a contract change). `docs/operations.md` the part of the resource list in "The server rehearsal" if the offline step changes it.
- **The migration for the owner**, written as a guide section and not done by the package: put the real `cave/plan.yaml` (version 2) on the server, `./cave apply`, delete the two hand-made resources and the two storage dashboards when satisfied, set the tablet's start page.

**Acceptance**

- A home with the demo's invented plan and wall dashboard: the goldens equal the generator's output; changing one byte of a card file changes `dashboards/resources.yaml`'s URL; the generator refuses a card file that fails the card check, naming the line.
- The card check fails, each by its own test, for each forbidden call and sink, for a service outside the written-out list, for an entity not in the configuration (a unit test of the card with a stub `hass` that records every call), and for a file over the size bound.
- The plan validator accepts a valid version-2 file at the limits and refuses, each naming its field: a version-1 file, an unknown room or lamp, a room or lamp twice, a floor id twice, a bad `view_box`, a coordinate outside it, a self-crossing polygon, a polygon of two points, a text of more than 40 characters or with a control character, an unknown key, and more floors, rooms or points than the limits.
- Rooms and lamps of `heating.yaml` and `lamps.yaml` that the plan does not name are not on the plan, and a room the plan names that has no sensor shows "–".
- The browser and the units of point 5 pass at the three widths; each interaction fails when its code is broken (the breakage table in the pull request).
- Offline after recreation as point 5 says, passing in the e2e job, and the server rehearsal and the ARM64 run green (both start: `tools/`, `compose.yaml`, `homeassistant/` and `tests/e2e/` change).
- No real room name, geometry, sensor name, reading, person's name or presence of the owner's home is in the repository, a commit or the pull request: the card's own test strings, the example and the demo use invented rooms ("living_room", "hall", "bedroom") and invented numbers. The private `plan.yaml` is applied live only.
- The documents say the same as the code, checked by `tests/docs`; the concept's contract sections are updated in the same pull request; `make check` and the pipeline are green.

**Paths:**
- **Own:** homeassistant/www/ (the two cards), tests/tools/test_cards.py, the new card units under `tests/e2e/` (tests/e2e/cards_browser.py and test_cards_browser.py), the demo's `sim/demo/plan.yaml`.
- **Shared:** `tools/render_dashboard.py` with `tests/tools/` and its golden files, `tools/plan.py` with `tests/tools/test_plan.py`, `homeassistant/configuration.yaml`, `homeassistant/plan.example.yaml`, `compose.yaml` (the mount; the digest checks of `make versions` are unaffected), `ops/cave_ops/` (as above) with `tests/ops/`, `tests/e2e/dashboard_browser.py` and `.github/workflows/e2e.yml` (the offline step, the screenshots), `docs/dashboard-and-notifications.md`, `docs/demo.md`, `docs/operations.md`, `docs/concept.md` (sections 1, 4.2, 4.4, 4.5, 5.1, 6 and 10; 5.1 for the key `outdoor_humidity`, which only the dashboard reads, so 5.2 is not touched) and this file.

**Implementer:** Sonnet 5.5, medium (the owner asked for cheaper agents). **Reviewer:** Opus 5.5, medium, and the review must include a security read of the cards' JavaScript (point 1, "Review") as its own paragraph of the verdict.

**Decided by the owner on 22 December 2026**

1. The two cards go into the repository as reviewed code (point 1).
2. `cave/plan.yaml` version 2 is a clean break: the picture, the percent positions and the `picture-elements` Plan view go; a version-1 file is refused with a migration hint.
3. The wall dashboard has its own address `/cave-wall`; the plan card stays in the Plan tab of `/cave-heating`.
4. The cards are bilingual: German and English string tables chosen by `hass.locale.language`; German is the home's language.
5. **The guest mode stays on the plan, derived and not generic.** The generator already knows the room whose `schedule` in `heating.yaml` is an `input_boolean` (the guest room); the plan card may toggle exactly that one derived entity, shown as the guest-mode switch of that room. The card's service allow-list gains no generic `input_boolean` capability: it holds that one entity of its generated configuration, and nothing else of that domain. A home without such a room has no switch. `plan.yaml` names no entity for it. The guide documents the derivation. (This replaces the "toggles" idea of point 3's "Where the entities come from": a lamp is `lamps.yaml`'s lamp, the guest-mode switch is derived, and nothing else is a switch.)
6. Home Assistant's built-in map card stays beside the plan card in the generated Plan tab.
7. **The outdoor display shows the real outdoor sensors, temperature and humidity** ("Outside 4.0 °C, 80 %"), from `heating.yaml`'s `outdoor_temperature` and the new optional key `outdoor_humidity`, not from a weather entity only. **`outdoor_humidity` is shared with work package 71: it is defined once, by whichever of 70 and 71 lands first (its key, validation and documentation, in concept section 5.1), and consumed by the other, which must not define it again.** A weather entity, where `heating.yaml` has one, may feed a separate weather chip. Without the sensor keys the card shows no outdoor value.
8. The wall dashboard is always generated for a home with a room; no `wall: false` key for now.
9. The cards keep the look the owner approved; only the strings and the allow-list change.
10. An Opus review with its own security read of the card JavaScript is the gate.

**Migration of the live home.** The owner's two hand-made storage dashboards (the wall dashboard and the floor plan) and their storage Lovelace resources are replaced by the generated ones. The build reproduces them from the owner's real files and applies them live, as the owner's private step; it commits no real geometry. Removing the hand-made dashboards and resources afterwards is a step of the guide, which the owner does by hand, as work package 68 did for Overview and Map; the package never writes to Home Assistant's storage.

**Open questions that remain**

- None that blocks the build. To confirm in the build's pull request: the pinned Home Assistant reads `resources: !include` of `resource_mode: yaml` at start, and what `apply` must call for it; and which of 70 and 71 lands first for `outdoor_humidity`.

---
## Later work packages

These are defined so that they can be started without another round of planning. None is scheduled: each waits for something outside this repository. Work package 13 was one of them until the owner decided on 11 December 2026 to have it built; it is above.

### WP15 — Home Assistant upgrade

**Done.** It waited for a release of the test library `pytest-homeassistant-custom-component` that pins a newer Home Assistant; on 22 November 2026 its newest release, 0.13.375, pinned 2026.10.4. That release never came: on 3 November 2026 the library was declared broken and retired in favour of Home Assistant's own `pytest-homeassistant`, built from Home Assistant's repository with release numbers that follow Home Assistant's. On 2 December 2026 the package moved the system to Home Assistant 2026.11.3, the newest stable release, and replaced the test library with `pytest-homeassistant` 2026.11.3 in the same pull request.

**Goal.** The system runs on the current Home Assistant, and the upgrade is shown to work end to end, including the self-update with its rollback.

**Outline.** The version moves in the three places `make versions` checks, in one pull request; `paho-mqtt` and `pyfritzhome` follow Home Assistant's own requirements; the whole pipeline, including the device tests, the end-to-end job and the browser check, decides. Whatever the upgrade breaks is fixed in the same pull request, and the frontend's element names used by the browser check are read again from the new frontend.

### WP31 — The monthly information from the mailbox

**Waits for:** the first monthly information (concept section 15.1) to arrive as an e-mail with the figure in its text, and the owner's answer to question 5 of concept section 15.11.

**Goal.** The monthly information is recorded by itself when its e-mail arrives, and is compared with the radiators' sum as K6 says.

**Outline.** Home Assistant's own IMAP integration, set up by the owner in the UI for the mailbox that receives the message (concept section 15.3), with its search restricted to the provider's sender (for example `FROM <the provider's address> UnSeen`) or to a folder into which a rule of the mailbox files only the provider's messages; text and headers left out of the event's message data; and a custom event template that extracts the figure and its unit from the text, so that the event carries the figure and not the message. The event `imap_content` is excluded from the recorder in `homeassistant/configuration.yaml`. The integration fires for the newest matching message at each check, which suits one message a month; the cost configuration names the sender, and an event whose template found a figure becomes a reading of the source "monthly information" for the flat. The figure belongs to the month the text names, or, if it names none, to the month before the message's date. The integration remembers the message it reported last only in memory and reads with `BODY.PEEK[]`, so the message stays unread and keeps matching: it reports the same message again after every start or reload of Home Assistant, and an older one again when a newer matching message is deleted. So an event for a month already recorded from the same message changes nothing. The same message is told by the month, the message's `date` and its `sender`, which every event carries; not by its `uid`, a sequence number that shifts when messages are deleted, nor by its `Message-ID`, which arrives only with the headers that are left out of the event; a different figure for a month already recorded is a correction under K3, shown as one, not a second reading. A message from the provider in which the template finds no figure turns the problem sensor on, so that a changed layout is noticed. R1 in the concept names the read-only path, and section 10 the mailbox login in every backup, in the same pull request. The tests run Home Assistant's real IMAP integration against a fake IMAP server that serves messages in the layout of the provider's real message, rewritten with invented figures (the real message stays out of the repository), and a foreign message in the same mailbox: it leaves nothing in an event, in the database or in the costs. Further tests: Home Assistant restarted between two checks, after which the same message is reported again and the month is recorded once; the newer of two provider messages deleted, after which the older one is reported again and changes nothing; and a later message with a different figure for the same month, which becomes a correction. If the information comes as a PDF or a portal link, this package is not built, and the guide says to type the figure in.

### Work packages 57 to 61, from the architecture review

**Wait for:** the owner's decision on each. They are the recommendations of the architecture review (work package 52, [docs/reviews/architecture.md](reviews/architecture.md)) for five of its findings, written down so that each can be started without another round of planning. None is scheduled, none is decided, and the numbers are proposals. The review's other findings of its two higher severities are issues of the repository.

### WP57 — One interface for the heating's features

**Goal.** A feature of `cave_heating` is added in one module and one line of a list, and an error in one feature cannot stop the timer, the stored state or the start of the integration. This is the owner's decision on finding F1.1 of the architecture review, with F3.1 and F5.2.

**Background.** `custom_components/cave_heating/runtime.py` has 3,959 lines in one class. Each feature added since work package 10 (summer mode, insights, pre-heat, window reminder and guess, holiday, mould guard, sensor correction) has its own configure method, its own restore call, its own branch in the next timer, its own entry in the stored state and its own hooks in the evaluation: the three newest each changed the controller at 18 to 25 places. The guard of finding F5.2 and the rule of finding F3.1 exist since issue #166 (`_guarded`, `_part`, `_restored` and `stored.py`; concept section 11), but each call site names them again by hand, so a feature that is wired in without them still takes the timer or the stored state with it. This package puts the wiring in one place; it changes no rule of concept section 5.

**Waits for:** nothing: the owner decided on findings F1.1, F3.1 and F5.2, and the packages it touches (56, 67, 69) are merged.

**Deliverables**

- **The interface** in the new `custom_components/cave_heating/features.py`: the abstract class `Feature` that a feature implements, with its name (as the log and the diagnostics name it) and the key of its part of the state file, and these hooks, each with an empty default: `configure(config, now)` (from the applied file, on start and on reload), `restore` (from the stored part, once, when the feature first exists), `next_moments(now)`, `store()` (the part for the state file), `started(now)` (Home Assistant has finished starting), `before_rooms(now, away)` and `after_rooms(now, away)` (the hooks of an evaluation, around the rooms' decisions), and `step_failed(now)` and `step_ok(now)` (a feature that must not fire again at once after a failure). A base for the features that hold a stored part until a valid file says whether they are wanted: `wanted`, `create`, `restore_into`, `reconfigure` and `drop` for the five that need exactly that.
- **One list and one guarded helper** in `runtime.py`: `HeatingRuntime._features`, and one method through which every hook of every feature is called. It catches the error, logs it once until the hook works again, shows it under `failing` in the diagnostics (as `_guarded` does) and goes on with that hook's first-start value: for the next moments a retry after five minutes, the part as last written or as the file held it, the feature as it was. The timer, the stored state and the other features are untouched. A stored part that cannot be read is handled by the rule of concept section 11 and `stored.py` as before (kept as a copy, logged, reported once by the repair notice, replaced by the first-start value of that part): the interface calls `restore` through that rule and does not change it.
- **The features moved**, one at a time, each with its tests unchanged and green before the next: the mould guard, the window reminder, the window guess, the holiday mode, and the insights. Their configure, restore, next-moment, stored-part and evaluation code leaves `runtime.py` for `features.py` (or a module of its own); the attributes the entities read (`runtime.mould`, `runtime.holiday`, ...) stay. The pre-heat, the summer mode with the outdoor temperature, the sensor correction and the presence were left as the follow-up: each needed the interface to grow, not just one more class.
- **The follow-up** moved those four, a commit each: the presence and the summer mode with the outdoor temperature to `home_features.py`, with `read_home` (first in an evaluation, before the home's away is worked out) and `store_home` (keys of the state file's `home`); the pre-heat and the sensor correction to `room_features.py`, with the hooks of one room, `room_configured`, `room_preheat`, `room_decided`, `room_target_offset`, `room_hand_settled`, `room_moments` and `room_store`, each guarded for each room on its own. The four parts' own catches in their hooks went, so that their errors reach the guard: logged once and shown under `failing`, with the same fallbacks.
- **The documents**: `custom_components/cave_heating/README.md` ("Adding a feature": the module, the line in the list, the tests it needs), and the sentence of concept section 11 on the heating's features, which now names every hook. The rule for a stored part that cannot be read stays as work for issue #166 wrote it. No other rule of the concept changes.

**What stays.** Every rule of concept section 5; every key of the state file and every entity ID; the order in which the features are configured, stepped and asked for their moments; the diagnostics, apart from the added names under `failing`; the timer's behaviour. The log line for an error of a feature's evaluation changes from one per evaluation to one until the feature works again.

**Acceptance**

- The existing tests of the moved features pass unchanged, each feature's migration a commit of its own.
- A feature that raises in each hook (`configure`, `restore`, `next_moments`, `store`, `started`, `before_rooms`, `after_rooms`) does not stop the other features, the timer, the stored state or the start of the integration, and is reported once (logged once, shown under `failing`, and gone from it when the hook works again). Each guarantee has a test that fails when the guard for it is removed.
- A feature added in a test as one module and one line of the list takes part in the configure, the timer, the stored state and the evaluation with no other change of `runtime.py`.
- A stored part that cannot be read still starts the integration with that feature's first-start value, and the other parts are restored.
- `make check` is green. The pipeline is green; the server rehearsal and the ARM64 run do not start, since `custom_components/` is not a trigger of either.
- A breakage table in the pull request: each guard broken on purpose, and the test that fails.

**Paths:**
- **Own:** `custom_components/cave_heating/features.py`, `tests/cave_heating/test_features.py`.
- **Shared:**
  - `custom_components/cave_heating/runtime.py`, `home_features.py`, `room_features.py`, `values.py` and `const.py`, with the modules of the moved features and their tests (`mould.py`, `window_reminder.py`, `window_guess.py`, `holiday.py`, `insights.py`);
  - `custom_components/cave_heating/README.md`;
  - `docs/concept.md` (section 11, one sentence), and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

### WP58 — One table of the optional integrations in the `cave` command

**Goal.** An optional integration is one row in `ops/`, and the health check, the update's pre-check, `restore`'s check, `apply`, `demo`, `status` and the dashboard's arguments read that row; one function answers "which release would be installed". This is the owner's decision (22 December 2026) on finding F1.2 of the architecture review. It is a refactoring: no message, exit status, file, order of steps or notification changes.

**Background.** The package that added the cooling changed seven files of the `cave` command and the Compose file. Each optional file is a block of its own in `health.py`, in the update's pre-check, in `restore.py`, in `apply.py`, in `demo.py`, in `status.py` and in `dashboard.py`, and the laundry added a fourth block to each. "The newest release that has not failed" is computed at four places of the update and the request service, and `status` reports "newer" by a fifth rule.

**Waits for:** nothing: the owner decided on finding F1.2, and the packages that added the cooling, the lamps, the laundry and the plan are merged.

**Deliverables**

- **The table** `ops/cave_ops/integrations.py`: a frozen dataclass `Integration` and the tuple `ROWS`, one row for each of `costs.yaml`, `garage.yaml`, `cooling.yaml`, `lamps.yaml`, `laundry.yaml` and `plan.yaml`, in the order every command does its steps today. A row holds its key, the file's name, its Home Assistant component (none for the lamps and the plan, which are no integration), the edited file and the applied copy (as `Paths` gives them), the checkout's demo file, its validator, the applied-copy check of a release, `store_applied`, the keys of the other files its validator reads (`needs`: the costs read the cooling, the lamps the garage door, the plan the lamps), the repair issues by which its component says it refused its copy, what `status` says stays in effect, the generator's option for its applied copy, and the one phrase in which `apply`'s refusal differs (the lamps' automations). The table imports the modules of the files only when a row's validator is first used, so that the health check, which `cave watch` runs, does not make the validators part of the watch's code (`tests/server/scope.py`). `update` and `restore`, which can replace their own checkout (`update --request` waits for the lock while another update does), load them when they are imported (`integrations.load_validators()`), as they imported the modules before the table; a test shows that a module loaded after the checkout changed would fail.
- **The readers**, each a loop over `ROWS` looked up when it runs: `health.py` (the components to ask about, the refusals, the applied names), `update.py` (the pre-check, and the file a rejection names) and `restore.py` (the check of the applied copies), `apply.py` (read, validate, say, store, reload, summary), `demo.py` (copy the demo files, validate and store each), `status.py` (the lines of the files that have one) and `dashboard.py` (the generator's arguments). What only one command does for one row stays in that command and is named by the row: `apply`'s and `demo`'s radio set-up after the costs, the reload of the lamps' automations.
- **One rule for the release** `_releases.installable(newer, failed, force=)`: the newest release on main that has not failed, or with `force` the newest. `cave update`, the judgement of a request, the reason a request is refused and the release file (`offer`) call it instead of each writing the rule.
- **The tests** `tests/ops/maintenance/test_integrations.py`: a made-up row, added to `ROWS`, reaches every reader (the health check asks its component and judges its refusals, the update's pre-check and `restore` run its check and name its file, `apply` validates, stores, reloads and reports it, `demo` copies, validates and stores its demo file (also through the whole command), `status` has its line, the dashboard gets its option); the table's own consistency (every row's `needs` names another row of the table, which may come after it: the costs need the cooling; every component is mounted by `compose.yaml`, every row has a `Paths` property for both files); the rule for the release, with a release that failed in the middle, with `force` and with none. The existing tests of `ops/` stay as they are.
- **The documents**: `ops/README.md` (the new module, and how an optional file is added) and the docstring of `ops/cave_ops/health.py`. `docs/operations.md` describes behaviour that does not change and stays as it is.

**What stays.** Every message, exit status and notification of the commands; the order of the steps (validations, stores, reloads, the lines of the summary); that each file is read once, without following a link (`nofollow`); the update running under its lock and the release's own code doing the switch; no value of a file in a message beyond what the validators say today.

**What does not move into the table.** `heating.yaml`, which is not optional and which every other file is judged against. The `MOUNT_DIRS` of `state.py`, which mirror `compose.yaml`. The message of `status` that a newer release is available, which today ignores releases that failed and so differs from what an update installs: making it follow the rule changes a message, so that is left to the owner's word.

**Acceptance**

- The output of `apply`, `status`, the health check, `update`'s pre-check, `restore`'s check and `demo`'s preparation is the same before and after, byte for byte, for a home with none, some and all of the optional files, each valid, invalid, removed and never applied. The pull request says how it was compared.
- The tests of `ops/` that existed pass unchanged; a test that had to change is a deviation, named and justified in the pull request.
- The made-up row reaches every reader, each with a test that fails when that reader stops reading the table.
- `make check` is green. The pipeline is green and the server rehearsal, which `ops/` triggers, is green on the latest commit.
- A breakage table in the pull request: a reader made to skip the table, and the test that fails.

**Paths:**
- **Own:** `ops/cave_ops/integrations.py`, `tests/ops/maintenance/test_integrations.py`.
- **Shared:**
  - `ops/cave_ops/health.py`, `dashboard.py` and `commands/update.py`, `restore.py`, `apply.py`, `demo.py`, `status.py`, `_releases.py` and `_update_button.py`;
  - `tests/ops/conftest.py` (the made-up row, as a fixture) and `tests/ops/test_demo.py` (the demo's tests of it);
  - `ops/README.md`;
  - this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

### WP59 — Provisioning in step with the release

**Waits for:** the owner's decision on finding F6.2 of the review.

**Goal.** A server whose units or host scripts are older than its checkout says so, and running the provisioning again undoes no decision of the owner.

**Outline.** `cave status` compares every unit of `scripts/systemd/` and every script of `scripts/host/` that is installed with the checkout's and names those that differ; `cave watch` raises it once. `scripts/provision-host.sh` leaves a timer disabled that the owner disabled, and says so. The guide's sentences of the kind "a server provisioned before ... gets this once the script is run again" are replaced by the status line. Whether an update may ever install a unit itself is not part of this package: it would let the checkout change what root runs.

### WP60 — The FRITZ! simulator against a live home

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

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

### WP61 — The planning documents' state and size

**Waits for:** the owner's decision on finding F11.1 of the review (with F2.1, F2.2 and F7.1).

**Goal.** A reader of the concept can tell what is built from what is planned, a contract can be read by a script, and two work packages in flight rarely change the same line.

**Outline.** Each section of the concept gets one line of state (planned, built by which work package, last changed by which), kept by the package that changes the section; the head of the document and the openings of sections 13, 14 and 17 are brought up to date, and the diagram and the layout of section 4 are drawn again. The contracts become tables of their own: the keys of each configuration file with their defaults (the `timing:` block among them), the entities, the actions. `tests/docs/contracts.py` then reads those tables and becomes a check of the job `lint`. The overview table of this document is split so that a work package changes its own row. Nothing the system does changes.

### WP71 — Airing reminder

**State:** built on 22 December 2026 on top of work package 57 and merged the same day (#232); the pull request records every deviation from this plan.

**Waits for:** work package 57 (one interface for the heating's features), which is merged. The owner decided the parameters of this package on 22 December 2026; the package is built as the first feature added through 57's interface, to show that a feature is one module and one line of a list. Should the owner want it before 57, the same module is built against today's `runtime.py` and moved later; that is a decision for him, not an assumption of this plan.

**Goal.** Once each morning, when someone is home and airing would really dry the rooms, one notification names the rooms whose walls are dampest, most at risk first. Airing helps only when the outdoor air holds less water than the room's: on a damp or foggy morning it brings moisture in, and the notification must stay quiet.

**Background.** The mould guard (concept section 5.12) already estimates, per room, the humidity on the coldest spot of the outer walls (`sensor.cave_<room>_mould_risk`, rules M1 to M5) and tells, with "Mould risk", of a room whose level stayed `high` for `high_for` (M7). It tells nothing about a room that is `elevated`, and nothing about when airing would help. The dew point, by the Magnus formula the guard uses (M4), is the right test of the second: air at a lower dew point than the room's takes up the room's moisture when it is let in and warmed, whatever the two relative humidities say. The home now has an outdoor temperature and humidity sensor; `outdoor_temperature` (sections 5.1 and 5.7) exists, an outdoor humidity does not, so this package adds it as an input. The window-open reminder (section 5.10) is the model for a feature that sends a message at a time of its own through `script.cave_notify` (section 6) with a switch and a pure module.

**Deliverables**

- **A pure module** `airing.py` in the integration's directory, tested without Home Assistant, and one entry in 57's list of features. It holds the dew point (the guard's function, imported, not copied), the room's qualification, the ranking, the text and the day's bookkeeping.
- **The configuration**, an optional block of `heating.yaml` (without it nothing of this package exists) and one optional top-level key:
  - `outdoor_humidity`: a `sensor` in %, beside `outdoor_temperature` and refused without it, since a dew point needs both. A value not above 0 % or above 100 %, or unavailable, unknown or older than `sensor_stale` (section 5.4), is no reading.
  - `airing_reminder:` with `time` (`"08:00"`, local time, any `HH:MM`), `dew_point_gap` (3.0 K, from 0.5 to 15.0), `catch_up_until` (`"11:00"`, any `HH:MM` not before `time` and before midnight: the latest moment a morning judgement held back because nobody was home can still be made), `surface_from` (70.0 %, from 50.0 to 95.0: a room is named only when its estimated surface humidity is at least this, which is where the guard's level `elevated` begins, M5; the owner kept it there), `max_rooms` (3, from 1 to 10: the most rooms named; the others are counted, not named) and `recipients` (a list of Home Assistant notify actions such as `notify.mobile_app_<phone>`; empty by default, which means what `script.cave_notify` does today, the owner's phone; a list replaces it, so every phone is named). `airing_reminder: {}` takes every default and needs `outdoor_humidity` and a `mould` block, since the guard supplies the rooms and the surface humidity. The validator refuses a value outside its bounds, a recipient that is not a `notify.` action, a key twice and a block without those two, each error naming its field (`airing_reminder.dew_point_gap`).
  - **A second recipient later** is one more line in `recipients`, with the first phone named too, since a list replaces the default phone: the feature calls `script.cave_notify` once per entry with a new optional field `notify_service` that overrides the script's own helper for that call; the text, the id and the button are the same for each. The field is added to the script in this package and to section 6, as a contract change. The buttons of the message follow section 6's rule that buttons go along only to `notify.mobile_app_*` targets: a recipient that is another notify action gets the text without them, and `notify_service` does not change that rule.
- **Which rooms take part**: those the guard covers (M1): the rooms of `heating.yaml` with a `temperature_sensor` and a `humidity_sensor` and without `mould: false`, and the `watched_rooms` with both sensors. The room's own `mould: false` leaves it out here too. The thermostats' readings are never used.
- **The rule**, judged at `time`, in local time, and, only when nobody was home then, once more when somebody arrives, as below. Never more than one judgement counts per day:
  1. **Somebody is home.** The home mode is not `away` and presence does not report nobody home for longer than the away delay (the test of row 5, section 5.3, read now); a holiday (section 5.11) is away. If nobody is home at `time`, the day is waiting: at the first evaluation before `catch_up_until` at which the home counts as occupied by this test, the rule is judged, with the readings of that moment. That judgement ends the day, whatever it finds, unless rule 2 leaves it waiting. If nobody comes before `catch_up_until`, nothing is sent that day, and a holiday sends nothing.
  2. **The outdoor dew point is known.** Computed by the Magnus formula from `outdoor_temperature` and `outdoor_humidity`, both fresh. Without either, nothing is sent, because the safe answer is not to claim that airing helps (a wrong claim costs a room's heat; a missing reminder costs nothing the guard does not already tell). A reading that is missing, unavailable, unknown, stale or out of range at `time`, or an exception of the feature, does not end the day: the day is waiting, and the next evaluations judge it again until `catch_up_until`, so that a brief dropout of the sensor does not lose the morning. Only a clean read that says airing does not help (rules 4 to 6 find no room, or the gap is too small) ends the day. A judgement in which no room qualifies while a room that takes part has no known reading is not a clean read either: the day waits, as for a missing outdoor reading (the sensors may return in any order). `outdoor_temperature` and `outdoor_humidity` must be measured at the same place; the documents say so and why. The first clean judgement ends it, sent or not, so the once-a-day guarantee holds.
  3. **Airing still helps at that moment.** The catch-up applies rules 2 to 5 to the readings of the arrival, not of `time`: a room whose gap has closed since, because the outdoor air turned damp or the room dried, is not named.
  4. **A room qualifies** when its readings are known (M2), its surface humidity (M4) is at least `surface_from`, its dew point is at least `dew_point_gap` above the outdoor dew point, and it has no mould notification in force: the guard has sent M7's notification for it and not yet replaced it with "the risk is over". Such a room is told of already, with a button and a way out; one humidity message, not two (M11's rule). A room whose notification ended qualifies again.
  5. **The ranking** is by surface humidity, highest first, ties in the order of the file, the rooms of `watched_rooms` after the others as in M11; at most `max_rooms` are named.
  6. **Nothing qualifies, nothing is sent**, and the day counts as judged, also after the catch-up.
- **The notification**, in English as every notification of the system, through `script.cave_notify` or as a persistent notification while that script does not exist, with the title "Airing" and the id `cave_heating_airing`, which the next day's replaces. For example "Air the rooms this morning, the walls are damp: Room A about 78 %, Room B about 72 % on the coldest spot. Outside the air is drier (dew point 1.2 °C against 9.8 °C inside at most). Open the windows wide for a few minutes." It carries the guard's button "Open dashboard" to the first room's page. Names are the rooms' `name`s, numbers rounded as the guard rounds them.
- **At most once a day, and across a restart**: the state file keeps the local date of the last judgement and the date of a day that is waiting. A restart or a reload sends nothing by itself and judges nothing for a moment that is already past: a `time` that passed while Home Assistant was down is not made up. A day that was waiting stays waiting across the restart and is judged at the next arrival before `catch_up_until`; a day not judged, not waiting and past `time` is lost. The same day sends nothing again once judged, even when no room was named (rule 6).
- **The entities**: `switch.cave_airing_reminder`, on the first time it appears and kept across restarts as `switch.cave_window_reminder` is: it only governs messages, so the owner does not need to switch it on. Off, nothing is sent and the day is not counted. Attribute `rooms`: the ids of the rooms that take part. The switch is shown on the dashboard beside the other reminder switches, in the same place and with the same card as `switch.cave_window_reminder`. No other entity: what the reminder judged last (the day, the rooms, the dew points) is the attribute `last` of the switch, so that the dashboard guide can show why a morning was quiet.
- **It changes nothing else**: no room's target, mode or schedule, no row of the decision table, no mould level; "Mould risk" and "High humidity" are as they were. A home without the block behaves and reads as before.
- **Failure**: an error in the feature is caught by 57's guarded helper; it never reaches the timer, the stored state or the guard.
- **The documents, with the build's pull request**: in `docs/concept.md` a new subsection 5.14 with rules A1 to A9 for the rules above (5.13 is the room-sensor correction), the keys in section 5.1, the switch in 5.2, the field `notify_service`, the message and the switch's place in the dashboard layout in section 6 and the list of notifications, the new input in section 5.7 (contracts, so the concept changes in the same pull request; section 4.1, the Compose services, does not change, as the package adds no service or variable); `custom_components/cave_heating/README.md` for the keys; `docs/dashboard-and-notifications.md` for what the morning message says and how to add a second recipient; the overview row and the outline of this package. 57's own page for the list of features gets one line.

**Acceptance**

- It sends exactly when the outdoor dew point is at least `dew_point_gap` below the room's: a test at the gap minus 0.1 K (nothing), at the gap (sent) and above; the dew point is the guard's, checked against the same table as the guard's tests.
- With `outdoor_humidity` (or the temperature) missing, unavailable, unknown, stale or out of range at `time`, nothing is sent then and the day is waiting, not judged: a reading that returns before `catch_up_until` is judged at the next evaluation and sends if airing helps; one that does not return sends nothing; an exception in the feature leaves the day waiting the same way. A clean read that says airing does not help ends the day, and a later evaluation the same day sends nothing even if the gap opens. Each is a test that fails when the rule is broken.
- No room qualifies and a participating room has no reading at `time`: the day waits and a return before `catch_up_until` is judged; if another room qualifies the message is sent; the outdoor humidity returning before the rooms' sensors does not lose the day.
- Buttons: the message to a `notify.mobile_app_*` target carries the button, to any other recipient it does not.
- With nobody home (presence, `away`, a holiday) nothing is sent; with somebody home it is.
- At most once a day: two judgements, a restart and a reload at or after `time` the same day send once; the next local day sends again; a clock change does not send twice or not at all.
- Catch-up: nobody home at `time` and somebody arriving before `catch_up_until` is judged once, at the arrival, and sends only if the gap still holds then (a test with it open at `time` and closed at the arrival, and the reverse); an arrival at or after `catch_up_until` sends nothing; a second arrival the same day sends nothing; a restart while waiting keeps the day waiting (also a day waiting for a reading), and a restart after `time` of an unjudged, not waiting day sends nothing; a holiday never catches up.
- The rooms are named by surface humidity, highest first, with the ties, the watched rooms after the others, and the cut at `max_rooms`; a room below `surface_from` or with unknown readings is not named.
- A room whose "Mould risk" notification is in force is not named, a room whose notification ended is, and a room that qualifies without one is, in the same message as another; if every qualifying room is under a notification, nothing is sent.
- Each recipient gets the message once; with two in `recipients` two calls with their `notify_service`, with none the one call as the other notifications go.
- The validator accepts each key at both bounds, `catch_up_until` equal to `time`, and refuses a value outside them, a `catch_up_until` before `time`, `outdoor_humidity` without `outdoor_temperature`, `airing_reminder` without `outdoor_humidity` or without `mould`, and a recipient that is not a notify action, naming the field.
- An error raised inside the feature leaves the timer, the stored state and the other features working.
- A home without the feature, without `outdoor_humidity`, behaves, reads and stores exactly as before: no entity, no state key, no message; the existing tests of the guard and the window reminder pass unchanged.
- No real room name, reading, date, time of day or presence of the owner's home is added to the repository, a commit or the pull request; the examples are neutral.
- The pipeline is green; the server rehearsal and the ARM64 run do not run unless the paths of their scope change.

**Paths:**
- **Own:** `airing.py` beside the integration's other modules, and the new tests `tests/cave_heating/test_airing*.py` (the pure module's, Home Assistant's and the schema's).
- **Shared:**
  - `custom_components/cave_heating/runtime.py` (the one line in 57's list), `schema.py`, `switch.py` and `stored.py`, with their tests;
  - `custom_components/cave_heating/mould.py` only to expose the dew point and a room's "notification in force" to the feature, behind a name the feature imports; no rule of the guard changes;
  - the notification package's `script.cave_notify` with its tests, for `notify_service`;
  - `tools/render_dashboard.py` with its golden files and tests under `tests/tools/`, for the switch on the dashboard;
  - `custom_components/cave_heating/README.md` and `docs/dashboard-and-notifications.md`;
  - `docs/concept.md` (sections 5.1, 5.2, 5.7, 6 and the new 5.14), and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium.

**Decided by the owner on 22 December 2026:** the catch-up (`catch_up_until`), `surface_from` at 70 %, and that the mould guard's M3 does not use `outdoor_humidity`: the wall's condensation depends on the room's moisture and the surface's temperature, not on how humid the outside is; the outdoor humidity only decides whether airing dries a room, which is this package's question and not the guard's.

**Open questions for the owner:** none.

### WP72 — Expected parcels

**State:** built on 22 December 2026; merged on 23 December 2026 (#238).

**Waits for:** work package 70 (the wall card, which gets one chip) and work package 58 (the table of the optional integrations, merged).

**Goal.** The dashboard shows which parcels are on their way to the household, of every carrier that writes an e-mail, with the expected day and, where the carrier tells it, the time window. It is a display only: the owner decided against a notification, because the carriers send their own.

**Background.** No carrier lists the parcels of an address or an account through a public interface, and a lookup by parcel number needs the number first. What every carrier does send is an e-mail to the recipient. So a mailbox of its own, used for nothing else, receives these messages through a forwarding filter in each person's own mailbox, and Home Assistant's own IMAP integration watches it. The filter keeps the original sender and subject. Which messages are forwarded is the owner's setting in his mailbox, not the system's.

What the messages hold, from the owner's examples (they stay private, see "Rules", P9):

| Carrier | Number | Day | Time window |
|---|---|---|---|
| DHL | yes | a weekday and a day without a year, or "heute" | none in the examples |
| Hermes | yes | a full date, also for a parcel shop ("Voraussichtlich abholbereit am") | on the day, "zwischen … und … Uhr" |
| DPD | yes | "in 1-2 Werktagen", later "heute" | on the day |
| UPS | yes | a full date, in German or English | sometimes, a window or a latest time |
| Amazon | an order number, no parcel number | "Arriving today" and similar, English or German | on the day, on a 12-hour clock in English |
| GLS | no example yet | — | — |

**What Home Assistant's IMAP integration does** (read in the source of the pinned version; the builder checks it again, because the design rests on it):

- It fires `imap_content` for the newest message only. Two messages that arrive together give one event, and the first of them is never announced.
- The value it calls `uid` in the event and in its actions is the message's sequence number in the folder, not a UID: it changes when an older message is removed. So it identifies nothing beyond the moment.
- `imap.fetch` returns sender, subject, date and the whole text of one message, preferring the plain-text part, and does not mark it as read. It returns no headers, so nothing about whether the sender is genuine.
- With the search `ALL`, the entry's sensor is the number of messages in the folder, which is also the number of the newest one.
- A malformed message (an unknown charset, broken base64 or bad UTF-8 in the subject) makes `imap.fetch` raise something other than `ServiceValidationError`, at every attempt. With push on, the default, the same message ends the integration's push loop without a sign: the sensor keeps its old number and no event comes. With push off the next poll recovers; only when Home Assistant restarts while that message is still the newest does the entry's set-up fail until a newer one arrives, which the guide says.
- The plain-text part wins even when it only says that the mail program shows no HTML; the HTML is then reached through `imap.fetch_part`, which does not mark as read either.

**Deliverables**

- **The integration** `custom_components/cave_parcels`, built as `cave_laundry` is: a pure module that turns one message (sender, subject, date, text) into at most one parcel report, a pure module that keeps the list of parcels, and a thin part for Home Assistant. Both pure modules are tested without Home Assistant.
- **The file** `cave/parcels.yaml` in the state directory, optional as `laundry.yaml` is, one row of the table in `ops/cave_ops/integrations.py`, version 1, validated by `./cave apply` with each error named by its field:
  - `mailbox`, required: the message sensor of the IMAP entry (a `sensor`), from which the integration finds the entry. The password stays in Home Assistant's own entry. The entity's default ID holds the mailbox's address, so the guide renames the entity first, and no error quotes the field's value.
  - `forget_after`, optional: how many days after the expected day an undelivered parcel is dropped (default 3, from 1 to 14).
- **The entity** `sensor.cave_parcels`: the number of parcels not delivered yet. Attributes: `parcels`, a list in the order of arrival, each with `carrier`, `status` (`announced`, `out_for_delivery`, `ready_for_pickup`, `not_delivered`, `delivered`), `day` and `day_latest` (dates, or none), `from` and `until` (times, or none) and `overdue`; and `mailbox` (`ok` or `unreachable`). `parcels` is not recorded. The action `cave_parcels.reload` is for administrators, as the other reloads are.
- **The dashboard:** one chip on the wall card, only while a parcel is expected or was delivered today, with the number and the next arrival ("2 Pakete · Hermes heute 14:00–16:00"); a tap opens the list. On the generated dashboard a card of built-in cards on the start view under the same condition, and in full on "More". Without a known day the line says only that a parcel is on its way. The mailbox unreachable for a day is said in the list, not in a banner.
- **The recorder:** `imap_content` joins the excluded `event_types` in `homeassistant/configuration.yaml`, because the event holds sender and subject, and a subject names what somebody ordered.
- **What every integration needs:** its read-only mount in `compose.yaml` and its entry in `MOUNT_DIRS` (`ops/cave_ops/state.py`), its `cave_parcels:` line in `homeassistant/configuration.yaml`, and its copy of `stored.py`, whose copies a test holds identical. The demo has no mailbox, so it gets no parcels file beside the others in `sim/demo/`; the row's `demo_source` names a file that is not there, which the demo allows.
- **A pin for `aioimaplib`**, as the other client libraries have it (`pyproject.toml`, `uv.lock`, `CLIENT_LIBRARIES`, Dependabot's ignore list), so that the tests import Home Assistant's IMAP integration and run the malformed messages through its real parser.
- **The documents:** a new concept section "Parcels" at the concept's end, with the rules below and the file and the entity as a contract (and that section in the contract list of `CLAUDE.md` and in `CONTRACT_SECTIONS`, `FILES` and `INTEGRATIONS` of `tests/docs/contracts.py`); the mailbox in R1's list of internet uses, as a read-only path that controls nothing; sections 4.2, 4.4 and 4.5; a guide for the mailbox, the app password, the filter, the IMAP entry's settings (the search `ALL`, push off, neither text nor headers in the event, and why), an example of the file and what each carrier tells; `docs/dashboard-and-notifications.md` for the chip.

**Rules**

- **P1 Read only.** The integration calls `imap.fetch`, and `imap.fetch_part` for the HTML part when no pattern of the carrier fits the text, and nothing else: it never marks, moves or deletes a message, opens no link of a message and asks no carrier. A test says so. It opens no connection of its own.
- **P2 Every message counts, once.** At an `imap_content` event of its entry, at the start, at a reload and once an hour, it reads from the newest message back to the first one it has read before, one after another, and then judges them oldest first. At the first start it reads at most 30, later at most 200, and logs when that limit cut it short. It stops only at three known messages in a row, so that a message moved back into the folder hides none. Steps never overlap; an event during a step starts one more after it. A message is known by a hash of its sender, date, subject and text, never by its number; the last 250 hashes are stored. Two failures are told apart. The mailbox does not answer (`ServiceValidationError`): the step ends, stores nothing and is made again. Anything else that goes wrong with one message leaves out that message alone, by its number for this step, and the step goes on, so that no message can block the ones after it. Judging a message twice changes nothing.
- **P3 Known senders only.** Each carrier has a list of full sender addresses in the code. A message of any other sender, and one that no pattern of its carrier fits, is left alone, and the log says at debug level only that one was left alone, without its sender, subject or text. A sender can be forged and Home Assistant does not tell, so a parcel in the list is a hint and never the condition of anything.
- **P4 Only a fixed vocabulary leaves the parser.** Carrier and status come from lists in the code, days and times are parsed into dates and times. No text, link, name, shop, product or number of a message reaches an entity, the dashboard or the log. What the shop was is not shown, because the display hangs where everybody sees it. HTML is stripped of its tags, styles and scripts with the standard library, and what is left is read up to 64 KiB.
- **P5 Days belong to the message.** "Heute", "morgen", "today" and "tomorrow" count from the message's date in local time, not from when it was read; a date without a zone is UTC. A day without a year is the one nearest to the message's date. A date in figures is read day first, and a weekday beside it must agree; if it does not, the day is unknown. "1-2 Werktage" gives a first and a last day, counting Monday to Saturday, and is shown with "bis"; public holidays are not known, so it can be a day early. A wrong day is worse than none: what is not clearly a day or a window stays unknown.
- **P6 One parcel, one entry.** A parcel is its carrier and its number. A later message (by its date) updates the entry; an older one changes nothing. A message that gives a day replaces the day, the last day and the window together, so that an old window never stands beside a new day; one that says the delivery failed or moved clears them; any other keeps them. Once the expected day has passed without a delivery, a parcel that is `announced` or `out_for_delivery` (never one that waits in a shop) stays in the list as "überfällig" (`overdue`, true, in `parcels`) without a window, and the chip takes the next arrival from today on. An order that Amazon sends in two parcels is one entry, because its messages hold the order's number only: a stated limit.
- **P7 Amazon and the carrier.** Amazon's messages hold an order number and the carrier's hold a parcel number, so one parcel delivered by DHL is reported by both. The two records are kept apart, and the pairs are worked out anew after each message: an Amazon record goes with at most one record of another carrier whose message names Amazon as the sender, the earliest with the earliest, when they were first reported within three days of each other and their known days do not contradict. A pair is one line and counts once. It shows the carrier and the carrier's status, and the window of whichever has one for that day. It is no pair any more once the days contradict, or once one half is delivered and a later message calls the other still under way. If only Amazon's half is delivered, the carrier's status stands, so that a wrong pair hides no parcel that is still on its way. The kept records of parcels that left the list (P8) still take part in the pairs, so a finished pair leaves as a whole and its other half does not come back alone. Stated limit: when the carrier comes on another day than Amazon expected, one parcel can be two lines until the next message.
- **P8 Nothing stays for ever.** A delivered parcel is shown until the end of the day of its message. An undelivered one is dropped `forget_after` days after its last expected day; one without a day, and one waiting in a shop, ten days after its last message. The number and the last message's date of a parcel that left the list are kept, not shown, for 30 days, so that a late or older message does not bring it back; a newer one that is not "delivered" does, except for a delivered parcel. A cancelled order needs no message of its own.
- **P9 Private.** The number and whether the sender was Amazon are kept in `.storage/cave_parcels` only. The repository holds no real message: the fixtures are written by hand after the structure of the real ones, with invented numbers, names, addresses and dates, and the real ones never enter a commit, a log or a pull request.
- **P10 It touches nothing else.** The mailbox unreachable or the IMAP entry missing leaves the parcels as last known with `mailbox: unreachable`; a message that breaks the parser is left out (P2). Neither changes anything about the heating or any other part. A restart keeps the list. An IMAP entry with another search than `ALL` or with push on, or a `mailbox` that belongs to no IMAP entry, raises a repair issue that says what to set.

**Acceptance**

- For each carrier with an example: an invented message of each kind gives the right carrier, status, day and window, in every language the examples have; and with one part of it changed (weekday, order of the date, a missing time) the part is unknown, not wrong.
- Two and five messages that arrive with one event are all read; the mailbox failing at the third of five loses none, and a third message that is malformed is left out while the other four are read; a message removed from the folder in between, so that the numbers shift, neither loses nor repeats one; a known message moved back on top hides none below it; a second start reads nothing twice.
- "Heute" read after midnight, and across the change of the year and of the clock, names the message's day.
- A new day without a window shows no window, "heute" after "1-2 Werktage" leaves no last day, and a day that has passed is overdue and not the chip's next arrival, but a parcel ready in a shop since yesterday is not overdue.
- The same Amazon parcel through DHL counts once, two of them count twice, and a parcel by Amazon's own delivery beside one by DHL is no pair when their days contradict, also when that shows only later. A delivered half of a wrong pair does not take the other parcel out of the list.
- Delivered, forgotten and waiting parcels leave the list when P8 says, and a late or older message does not bring a delivered one back. After the carrier's record of a pair was delivered and left, Amazon's half stays away, whether its own "Delivered" comes late or never.
- A message of an unknown sender, one of 1 MB, one with markup and script in the subject and the shop's name, one without a date, and one with an unknown charset, broken base64 and bad UTF-8 in the subject, the last three through Home Assistant's real parser so that `imap.fetch` raises, give no entry with foreign text, no exception and no line in the log above debug that holds any of it.
- A message whose plain-text part is a stub is read from its HTML part. Before the patterns are written, the builder is given the structure (the parts, not the content) of one message per carrier that came through the filter, because a message forwarded by hand has a new text part.
- A test fails if the integration calls any other action than `imap.fetch` and `imap.fetch_part`, or if an attribute holds a value outside P4's vocabulary.
- The recorder's test shows that `imap_content` is not recorded.
- With the mailbox unreachable at the start and later, the list stays and the heating's tests pass unchanged.
- A home without `parcels.yaml` changes nothing: no entity, no card, no chip; the golden files of the homes without it stay as they are.
- `apply`, `update`, `restore` and `status` know the file through the table alone.
- The chip renders in the real frontend at tablet and phone size with none, one and five parcels, and shows an entity's text as text.
- The pipeline, the server rehearsal and the ARM64 run are green.

**Paths:**
- **Own:** `custom_components/cave_parcels`, its tests, and a guide under `docs/` that holds an example of the file.
- **Shared:** `ops/cave_ops/integrations.py`, `ops/cave_ops/paths.py` and a validator module in `ops/cave_ops/`; `ops/cave_ops/state.py`, `ops/cave_ops/versioncheck.py`, `compose.yaml`, `pyproject.toml`, `uv.lock` and `.github/dependabot.yml`; `homeassistant/configuration.yaml`; the copies of `stored.py` with their test; the wall card of work package 70; `tools/render_dashboard.py` with its golden files; `tests/docs/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `CLAUDE.md` (the contract list), and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium, with a read of what a forged message can do.

**Decided by the owner on 22 December 2026:** a mailbox of its own; the parcels of everybody in the household in one list; the display only, no notification; the expected arrival where it is known.

**Open questions for the owner:** none. GLS and any further carrier are added once there is an example of a current message.

### WP92 — What is in the parcel

**State:** built, in review. The owner answered on 23 December 2026: the wall's device gets a user of its own, both people of the household may be named, texts in the server's own backups are accepted, "each only their own" is not part of this package. One pull request.

**Waits for:** work packages 72 (merged) and 84 (the way a card asks an action for its data), and for the page "Parcels" (`/cave-heating/parcels`, branch `feature/parcel-overview`), which gets one card more.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for every way by which a word of a message reaches somebody who is not named, and for what a forged message can show.

**Goal.** The page "Parcels" also says what is in a parcel or who sent it, but only to the people named in `cave/parcels.yaml`, and never on the wall.

**Decided by the owner on 23 December 2026:** the item or the sender is shown to chosen people on their phones, never on the wall display. This changes rules P4 and P9 of concept section 19.3 on purpose. The list, the chip and the start view's card stay as they are for everybody.

**Background, read in the source of Home Assistant 2026.12.2**

- **An entity is no place for it.** Every logged-in user, the wall's too, reads every state with its attributes. So the text is kept in the integration's own store and given out by an action that answers the caller alone, as `cave_heating.month` does.
- **Who calls is set by the server, not by the caller.** A dashboard's call and one through the REST interface carry the user of the login (`ActiveConnection.context`, `HomeAssistantView.context`), an administrator's or not, the wall's own user included. No field of the call can change it.

| Way of the call | `context.user_id` | Answer |
|---|---|---|
| A dashboard, REST | the user who is logged in | by the list |
| A script that somebody starts, or an `intent_script` their request sets off | that person's (`script/services.py` hands the context on) | by the list; the text is then in the script's hands |
| An automation, also one a person set off | none (a new context with a parent only) | refused |
| The phone app's own channel (webhook) | the user of that phone | none: it returns no answers, and an action that only answers refuses it |
| A template | cannot call an action | none |

- **What is kept of a call:** the recorder writes a `call_service` row with the action's name, its data (empty here) and the user, never the answer. So the database knows for 90 days when somebody opened the page, not what it said. The logbook lists such rows only to an administrator who asks for the calls of actions (`logbook/get_action_calls`). The integration has no diagnostics, and gets none.
- **What would hold the answer:** the trace of a script that calls the action (its variables; the last traces are also written to `.storage/trace.saved_traces` at a stop), and debug logging of `homeassistant.components.websocket_api`, which logs every answer it sends. Only an administrator can write a script, read a trace or switch that logging on. It stays off, as the IMAP integration's does (P9).

**Deliverables**

- **The key** `details_for` in `parcels.yaml`, optional: 1 to 10 `person` entities, none twice. Without it nothing of this package exists: no text is taken out of a message or stored, and there is no card.
- **The parser** returns, beside the report, the contents of X3; the ledger keeps them (X5 to X7).
- **The action** `cave_parcels.details`, without fields, `SupportsResponse.ONLY` (X1).
- **The card** `cave-parcels-card.js` with its entry in the cards' allow-list, on the page "Parcels" under the list, only with `details_for` (X2).
- **A repair notice** when a person of `details_for` does not exist or has no login. It names nobody.
- **The documents:** the concept (below), `docs/parcels.md`, `docs/operations.md` (what the backup holds), `docs/dashboard-and-notifications.md`.

**Changes to the concept**

- **Section 19.4 (a contract):** the key `details_for` and the action `cave_parcels.details` with its answer. `sensor.cave_parcels` does not change.
- **Section 19.3:** the rules below as P11, and two rules anew:
  - **P4 Only a fixed vocabulary reaches an entity.** Its text stays, with one exception at its end: "With `details_for`, the item, the shop and two counts of a message are also kept, cleaned and cut (P11). They reach nothing but the store and the answer to a person named there: no entity, event, log, notice or notification, not the TV and not the wall. Links, names of recipients, addresses and numbers of parcels stay out as before."
  - **P9 Private.** Its text stays; the store holds also the contents of P11 while the parcel is in the list, and so do the backups made in that time.
- **Section 10:** the card's row in the table of what each card may call, and who can read the texts all the same (X8).

**Rules**

- **X1 Who gets it.** The action compares `context.user_id` with the logins of the people in `details_for`, read from the `person` entities at every call, so a login that was removed counts no longer at once. Everybody else gets `{"allowed": false}` and nothing more: a call without a user, an administrator who is not named, a home without the key. It is an answer, not an error, because Home Assistant logs a refused call as an error at every visit of the page. The named ones get `{"allowed": true, "parcels": [...]}`, every parcel as in the entity's list, with `item`, `pieces`, `more`, `sender` and `maybe`. The list comes whole, so that no text is matched to a line that has moved meanwhile.
- **X2 The card.** It asks when the page is opened and when `sensor.cave_parcels` changes, keeps the answer in memory only and drops it when the page is left. It lists the parcels that have a text: "Blue Lamp… and 1 more", under it the carrier and the day. For everybody else, and after an error, it takes no room and says nothing. It calls this one action, makes no websocket call of its own and does not navigate. It is never on the wall and neon dashboards, but their chip leads to this page, so **the tablet needs a user of its own**, no administrator, who is not in `details_for`; the guide makes that the first step. Home Assistant does not tell an action which device calls, so nothing else can protect a tablet that is signed in as a named person.
- **X3 What is taken out,** by a pattern per form, after the same cleaning as the rest of the message; what fits no pattern is unknown (P5). `item` is Amazon's, `sender` everybody else's. A carrier's message that names Amazon (P7) gives the sender "Amazon" from the code.

| Carrier | Where | Form |
|---|---|---|
| Amazon | subject, after the status and the colon | a count or none (`pieces`), the item in straight or curly quotes (also „…“), then nothing or "and 1 more item", "and 2 more items" (`more`). From the first quote to the last one, so an apostrophe in the item does no harm. A rest of another form, such as a German one without an example yet, gives the item without `more` |
| DPD | text | between "Versender & Paketnummer:" and the number |
| Hermes | subject, else text | "Paket von" or "Sendung von", up to "ist", "liegt", "wurde", "wird", "dauert" or the end of the subject |
| DHL | subject | between "Ihre" and "Sendung"; "Ihre Sendung" names nobody |
| UPS | text | the present fixtures have a line "From" with a name in two kinds of message. Only the end of the line ends the name, so it is read from the plain text before the lines are joined, and not from HTML |

- **X4 A stranger wrote it.** A sender can be forged (P3), so the text is untrusted wherever it goes. The parser removes every control, format and direction character (Unicode category C), joins white space, leaves at most two combining marks in a row and cuts at 80 characters with "…". A text that is empty then, or holds `://` or `www.`, is dropped. The card writes it through its one escaping function inside `<bdi>`, so that writing from right to left moves nothing around it; no Markdown, no link, no picture. A forged message can therefore show up to 80 harmless characters to the named people. The guide says so.
- **X5 Which message's text wins.** As in P6: the later message's; one without a text keeps the one before, an older one changes nothing.
- **X6 Amazon and the carrier (P7).** A pair's line has Amazon's item with the carrier's status. The pairs are made by order of arrival, and a wrong one did not matter while both lines looked the same; with the item it does. So `maybe` is true when either half could go with another record too, and the card then says "maybe: Blue Lamp…". A carrier's line without a pair says "Amazon".
- **X7 How long.** The store holds a text only while a line of the list shows it. When the line leaves, the text goes at once; the record of 30 days (P8) keeps none. Amazon's half can leave before its carrier's, which waits in a shop: its text stays as long as that line. The cleaning runs at midnight and every hour, also while the mailbox is unreachable, when no message is read. Without `details_for`, or without the file, the next `apply` removes all texts.
- **X8 Who can read it all the same.** Whoever is an administrator (a script, debug logging, a backup downloaded from Home Assistant, a person's login changed or a person's state set through the API), whoever has the mailbox, and whoever can read the server's files. The backups on the server and the second place of `CAVE_BACKUP_COPY_TO` are **not encrypted**, only readable by the server's own users (mode 0600 on the server); the copy outside the home is encrypted with the owner's key. A backup keeps the texts of its day for as long as it is kept itself, by default up to three months on the server and six outside. The same holds for an update's snapshot and for a copy that is set aside because the store could not be read.
- **X9 The store and the update.** The contents are one optional field of a record in `.storage/cave_parcels`; the storage version stays 1. An older release leaves the field out and drops it at its next write, so a rollback works without a step. A field that cannot be read is no text, never a lost list and never a log line with its words. An older release does refuse the key `details_for` (an unknown field), as with every new key; the guide says to take it out before going back by hand. **Messages already read are not read again,** neither after the update nor when the key is added: a parcel gets its text with its next message. Reading them again would need rules of its own for older messages, to gain a few days once.
- **X10 Nowhere else.** The TV's message (F15) and the chips read the entity alone. Nothing of the repository calls the action but the card.

**Two people's messages.** Later a second person may forward messages too. The mailbox does not say whose a parcel is: `imap.fetch` returns sender, subject, date and text, not the recipient, and a name in a greeting or an address is missing in some messages and is not always the buyer's. So this package does not guess: everybody in `details_for` sees every text, presents included. The least that would work later is a folder of the mailbox per person, each with an IMAP entry of its own (Home Assistant allows several entries that differ in the folder), so that the folder says whose it is. That is a package of its own.

**Not chosen:** an entity per person or a hidden attribute (everybody reads it); a condition on the card for certain users (only the browser would hide it); a store of its own left out of the backup (one more file to keep in step, while the mailbox's password is in the same backup).

**Acceptance**

- **Every form** of X3 in each language that has an example, with invented words: each kind of quote, a count in front, "1 more" and "2 more", an apostrophe in the item, a cut item, a sender with a hyphen and a country, no sender, and each with one part broken: unknown, never a wrong piece of text.
- **The call,** through Home Assistant's real websocket and REST interfaces: a named person with and without administrator's rights gets the texts; the wall's user, an unnamed administrator, a call without a user and an automation set off by a named person get `{"allowed": false}`, and nothing is logged. A script started by a named person is answered, as X8 says. A person whose login is removed gets nothing at the next call.
- **The marked word.** Messages of every carrier and form carry one invented word in every free place (subject, item, sender, address, HTML, link). The test runs them through the integration, with a named person's and the wall's call and a restart, and then looks for the word in every state and attribute, every event, the recorder's database, every log line of the integration at debug level, every repair notice and notification, every other action's data and the generated wall, neon and plan dashboards. It is found in the store's field and in the named person's answer, which shows that the search works, and nowhere else.
- **A stranger's text:** markup, a Markdown link, direction marks, a zero byte, 10,000 characters, stacked marks and a web address, in the parser, and in the real frontend as plain text at phone size.
- **Pairs:** one Amazon and one DHL parcel: the item, no `maybe`. Two and two: `maybe`. Amazon's half gone while the carrier's waits in a shop: the item stays.
- **Gone:** after delivery, `forget_after` and a full list the store's file has no text of the parcel, also with the mailbox unreachable since the day before; the same after the key or the file was removed.
- A store of the release before loads whole; one with contents loads in the release before (its `Record.from_dict`); a broken field costs its text alone.
- A home without `details_for`: no card, unchanged golden files, no field in the store, `{"allowed": false}`.
- The cards' allow-list refuses the new card any other action. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the page opened on the wall tablet and with the phone of a person who is not named shows no text; one message per carrier that came through the filter gives its text.

**Risks**

- **The tablet is signed in as a named person.** Then the wall shows everything (X2). Hence question 1 and the checklist.
- **A wrong item** on a line when two Amazon parcels travel at the same time (X6), and one item for an order that comes in two parcels (P6).
- **A carrier changes its wording:** the text is missing; carrier, status and day are read as before.
- **Somebody looks over a shoulder,** or a phone's screen is shown on the TV. Nothing here prevents it.

**Paths**
- **Own:** `cave-parcels-card.js`, new in `homeassistant/www/`, and its tests.
- **Shared:** `parser.py`, `reader.py`, `ledger.py`, `runtime.py`, `schema.py`, `services.py`, `services.yaml`, `const.py`, `__init__.py` and `translations/` in `custom_components/cave_parcels/`, with their tests; `homeassistant/configuration.yaml` (the card's resource); `tests/tools/card_check.py`; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/parcels.md`, `docs/operations.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** one pull request: about 250 lines in the integration, 120 for the card, and twice as many tests.

**Open questions for the owner**

1. Is the wall tablet signed in with a user of its own? *Recommended: make one before `details_for` is set, without administrator's rights.*
2. Who is named? *Recommended: at first only the person whose messages are forwarded. Before a second person forwards messages, or is named, both agree that each sees the other's parcels, presents included.*
3. Should each see only their own later? *Recommended: decide when a second person forwards; then with a folder per person.*
4. Is it fine that backups on the server hold the texts unencrypted for up to three months? *Recommended: yes, they hold every password already.*

### WP73 — Messages in the household's language

**State:** planned on 22 December 2026; both steps merged (#241 on 22 and #240 on 23 December 2026).

**Waits for:** nothing; work package 71 (`notify_service`) is merged. It runs beside work package 72, which sends no message; both add to `docs/concept.md`.

**Goal.** Every message the system sends or shows through Home Assistant's notifications is in the language the owner chose, English or German. And the laundry's message goes to every phone named for it, not to the owner's alone.

**Background.** Every notification is in English, by rules W8 and A7 and the texts of section 6, while the entities' names have been in both languages from the start. The owner asked for German on 22 December 2026. The texts are written in five places: the Python of `cave_heating`, `cave_laundry`, `cave_costs`, `cave_cooling` and `cave_garage`; the templates of `homeassistant/packages/cave_notifications.yaml`; and the `cave` command, for the results of an update, a backup and a restore. Home Assistant's own language is no good switch: it names every new entity as well, and its translation files have no place for a notification's text.

**Deliverables**

- **The setting** `input_select.cave_message_language` in the notification package, beside `input_text.cave_notify_service`, with the options `English` and `Deutsch`, English the first time, kept across restarts. It is read when a message is made, so a change needs no restart. Missing, unknown or unavailable means English. No key in any file: a message has to find its language also in a home whose only file is `heating.yaml`. Without the package there is no `script.cave_notify` either, and English is right. The five integrations name `input_select` in `after_dependencies` of their manifests, because the garage door and the laundry make messages during their own set-up, before the setting would exist.
- **The texts as tables.** Each integration gets a `texts.py`: per message a key with one text per language and named placeholders, and one function that takes the key, the language and the values. No sentence of a message stays in the logic. The function falls back to English for a key or a language that is missing, and never raises. The numbers, times and durations are written by the language too: "20.5 °C" and "20,5 °C", "1 h 42 min" and "1 Std. 42 Min.", weekdays and dates. The function that reads the setting is in a small file of its own (`language.py`), the same in each integration and held identical by a test, as `stored.py` is. A value that is itself a piece of a sentence (why the garage door opened, what its contact said, the state of a cooled room's sensor) has keys of its own, so that no German sentence carries an English half.
- **The garage door's problems** are today known by their text: `_raise` skips a problem only when the same sentence is in the list, and the list is stored. They are stored and compared by a key and its values, and the sentence is made when it is shown. A problem that an older release stored as text is kept as it is, still blocks the door as before (section 13's rules do not change) and is cleared the same way; and the stored part still says, to an older release after a rollback, that a problem stands. The costs keep the problems they hold in memory as keys too.
- **A message shown again** after a restart (the window reminder's, the mould guard's, the attention sensors') keeps the text it was sent with.
- **The package's templates** take titles and texts from one table of the same shape in the file. The entries of the `sensor.cave_attention_*` sensors are texts, so they change with the language; an entry is compared by its key, not by its text, so that a change of the language neither sends nor ends a message.
- **The problem sensors' `messages`,** which "Heating problem" quotes, follow the language as well. Their number, order and meaning do not change, and nothing may match on their text: the builder looks for code, templates, dashboards and tests that do and gives them the state or a key instead.
- **The `cave` command** asks Home Assistant for the setting when it sends a message, with the token it sends the message with, and takes English when it gets no answer. `notify` takes the message as a key and its values, nested ones too, and makes the English sentence for the journal and the chosen one for the phone. The journal, the terminal, the exit codes and the record of the last update and check, which `cave status` prints and `cave_update` shows in Home Assistant's update entry, stay English. A technical cause (the text of an exception, the last lines of a command) is quoted as it is after a German sentence.
- **Recipients for the laundry:** an optional key `recipients` in `laundry.yaml`, as `airing_reminder` has it: a list of notify actions, absent or empty the one in `input_text.cave_notify_service`, given it replaces that one. "Done", "stopped", the reminder and the overload go to each of them once, the persistent notification shows once (one id), and "Emptied" on any of the phones empties the machine for all. The validator refuses what is no notify action, and a name twice.
- **The documents:** the setting, the rule and the language of the rules W8, W16, M7, A7 and L4 in the concept (sections 4.5, 5.10, 5.12, 5.14, 6, 13.3, 17.3 and 17.4), `ops/README.md`, the guide `docs/dashboard-and-notifications.md`, `docs/laundry.md`, and a page with every message in both languages, generated from the tables and compared by a test, on which the owner reads the German before the merge.

**Not part of it:** the alerts to `CAVE_ALERT_URL` (`ops/cave_ops/alert.py`), which stay English: they go out when Home Assistant may be down, so they cannot ask it for the setting; the dashboards' words (work packages 68 and 70), the log, the repair issues and the entities' names (they follow Home Assistant's language already), and any change of when a message is sent, of its id, tag, buttons' actions or recipient but for the laundry's.

**In two steps,** each a pull request: first the setting, the integrations, the package and the laundry's recipients; then the `cave` command, which brings the server rehearsal. Between the two, the results of updates and backups are still in English, which the guide says.

**Acceptance**

- With the setting on English, missing, unknown or unavailable, every message is what it was, to the letter: the English texts that the existing tests expect do not change; only where a test reads them from does (`tests/docs/` reads sentences and constants out of the modules).
- With `Deutsch`, every message of every integration and of the package, and with the second step every message that the `cave` command sends through Home Assistant, is German, but for one shown again and a quoted technical cause: a test goes through the tables and through each message a rig can cause, and fails on a sentence that is not from a table.
- Every key has both languages with the same placeholders; a missing key, language or value gives the English text or the text without the value, never an exception and never no message.
- A name of a room, a machine or a lamp appears as the file has it, with braces, percent signs, quotes and umlauts.
- Changing the setting while messages are shown sends nothing, ends nothing and starts no reminder again; the next message is in the new language.
- A standing garage problem, a change of the language, the same cause again and a restart send nothing and add nothing to the list; a problem stored by the release before still blocks the door and can be cleared; the release before reads the new store and still knows that a problem stands.
- A start with `Deutsch` and a standing garage problem shows it in German: the setting is there before the integrations are set up.
- A phone's button still works when the language was changed after the message was sent.
- Two recipients of the laundry get one message each, with the button; none or an empty list goes to the helper's phone; one that fails does not keep the message from the other; "Emptied" pressed twice, on two phones, does no harm.
- An update from a release without the setting shows it as English and sends what it did.
- The pipeline is green, and with the second step the server rehearsal.

**Paths:**
- **Own:** `texts.py` and `language.py` in each of the five integrations and in `ops/cave_ops/`, their tests, the generated page of all messages under `docs/`.
- **Shared:** the modules of the five integrations that make a message, and their manifests; `custom_components/cave_laundry/schema.py`; `homeassistant/packages/cave_notifications.yaml`; `ops/cave_ops/notify.py` and the commands that call it; their tests; `tests/docs/`; `docs/concept.md`, `ops/README.md`, the guides named above, and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium, who reads the German as well.

**Decided by the owner on 22 December 2026:** the messages in German; the dryer's message on both phones.

**Open questions for the owner:** none; he reads the German texts before the first step is merged.

### WP74 — The indoor camera

**State:** planned on 22 December 2026; built and merged on 23 December 2026 (#250).

**Waits for:** work package 70 (the wall card, which gets one tile) and the first step of work package 73 (the messages' language and how several phones are named). The real camera is needed for the owner's checklist only, not for the build.

**Goal.** While nobody is home, a movement in front of the indoor camera is told on the phones of the household; while somebody is home, the camera's motion detection is off. The live picture is one tap away on the dashboard.

**Background.** The owner has ordered a Ring Indoor Camera (2nd generation, mains-powered). It has no local interface: Home Assistant's own integration `ring` talks to Ring's cloud, with the account's login and second factor. So this is the first device in the home that works only with the internet and a maker's account, and the first that can see and hear. What the integration gives, read in its source at the pinned version:

- an event entity for motion, which arrives through Google's push service (`mtalk.google.com`, outgoing, TCP port 5228) and not by the poll once a minute; it does not tell a person from anything else;
- a switch for the camera's motion detection, a setting at Ring, not in Home Assistant;
- a camera entity for the live picture over WebRTC, between the browser and Ring, without `stream` or `go2rtc`. To set the connection up, each device that shows it also asks Home Assistant's default STUN server (`stun.home-assistant.io`);
- a second camera entity for the last recording, off by default and only with a Ring subscription;
- FFmpeg in both camera entities, which run the same code: with a subscription a still picture is made by FFmpeg from Ring's last recording, also for the live entity and while the second one is off; without a subscription a still picture is an error;
- a siren, where the model has one.

**It is no alarm system.** Without power, internet or Ring's servers it sees nothing and says nothing. The guide and the dashboard say so, and nothing else in the system relies on it.

**Deliverables**

- **The file** `cave/cameras.yaml` in the state directory, optional and applied as `lamps.yaml` is, a row of the table in `ops/cave_ops/integrations.py`, version 1. Any camera with such entities fits, not Ring's alone:
  - `cameras`, a list: `id`, `name`, `motion` (an `event` entity), `motion_type` (its event type, default `motion`), `detection` (the `switch` of the motion detection), `live` (a `camera` entity, optional) and `room` (optional, as a lamp's);
  - `wait_for_arrival`, how long a movement waits for somebody to be recognised as home (default 2 minutes, from 0 to 10);
  - `quiet_for`, the least time between two messages of one camera (default 10 minutes, from 1 to 120);
  - `recipients`, as `airing_reminder` has them.
  The file needs `presence` in `heating.yaml`; the validator refuses it without, and names every other error by its field.
- **The automations**, generated by `./cave apply` beside the lamps' into the same directory, by the rules below. No integration of its own: the rules are few and hold no state but what Home Assistant keeps.
- **The helper** `input_boolean.cave_camera_pause`, "Camera paused": on means no detection and no message, for a visitor who stays alone or a pet sitter. It says "paused" and not "armed" because a helper without `initial` is off the first time and keeps its state across restarts: so the camera works after the installation, and the nightly update does not end a pause. The tile shows a pause in effect.
- **The dashboard:** a tile per camera on "More" and on its room's page, with what the detection does and a tap to the live picture; on the start view and the wall dashboard, which the phones open too, only while nobody is home. The live picture is never opened by itself, and no card requests a picture, still or live, before the tap. The tap opens Home Assistant's own live view, which also requests one still picture as its poster: without a Ring subscription that request fails without a visible error, with one it runs FFmpeg once.
- **The security scan:** three entries of `security/accepted.yaml` are checked again at the pinned version, with Ring loaded, and their reasons written anew:
  - the ten FFmpeg findings, which rest on no code naming the affected filters and on this system running no FFmpeg. Ring can now run it, over a recording from Ring's servers: which arguments it passes, that none names one of the filters, and what remains;
  - Pillow's CVE-2026-137940, which says that this system has no cameras;
  - go2rtc's Go findings, which say that no integration this system loads depends on go2rtc.

  The comment "there are no cameras" in `homeassistant/configuration.yaml` is corrected. `stream` and `go2rtc` stay out, and `tests/ops/test_tracked_files.py` checks both (today only `go2rtc`).
- **The documents:** a concept section "The indoor camera" with the rules, the file and the entities as a contract; Ring's cloud, Google's push service and the STUN server in R1's list of internet uses, as optional and without any part in the heating; section 10 for what the camera means for the household's privacy, and that Ring's login token lies in Home Assistant's state and so in every backup: whoever has it can look into the home from anywhere, so the guide says how to end it (signing the device out in Ring's app); a guide from the box to the first message, with the owner's checklist.

**Rules**

- **C1 Off while somebody is home.** The wanted state of every camera's detection is: off while `binary_sensor.cave_home_occupied` is `on` or the helper is on; on while the sensor is `off` and the helper is off; none while the sensor is `unknown` or `unavailable`. The wanted state is set each time:
  - the sensor becomes `on` or `off`, also from `unknown` or `unavailable`;
  - the helper changes;
  - Home Assistant has started;
  - the detection switch comes back from `unavailable` or `unknown`, however long it was gone (a power cut, an internet outage, Ring's entry loading late).
- **C2 A change by hand stands** until the next of these moments. So a restart or a return of the switch undoes it, and the switch is gone for a moment whenever one of the integration's polls, about one a minute, fails. The guide says that this can happen often and names the helper for a lasting pause.
- **C3 It is checked that it worked.** The switch is a setting at Ring, so the call can fail, or be left out by the library without an error, and the entity shows the new state before Ring has confirmed it. So the state is read 90 seconds after the call, when Ring has been asked again. If it is as wanted, the check is over and later changes by hand stand (C2); if not, the call is repeated and read the same way, at most three times more. After that one message names the camera and says that its detection could not be set and to look in the maker's app. It does not say whether somebody is home (C5). A change by hand within the first 90 seconds is taken for a failure and undone.
- **Only the occupancy sensor counts,** not the home mode or the holiday as for the lamps (B3): both can be in effect while somebody is home, neither reliably ends when somebody comes back early, and a camera that watches a person at home is the worse mistake. Two limits follow, stated in the guide: after everybody left, also with "Leaving now", the detection begins only after the away delay (30 minutes by default); and a phone that is unavailable for longer than its grace time counts as home, so the detection goes off while the home may be empty. The tile therefore always says "watching", "not watching" or "paused", never only the camera's name.
- **C4 A movement is told** when the home is empty at that moment and still is after `wait_for_arrival`: whoever comes home passes the camera before the phone is recognised. If somebody was recognised meanwhile, or the helper was switched on, nothing is sent. A movement within `quiet_for` of the last message sends nothing. A wait or a quiet time in progress does not survive a restart of Home Assistant: a movement in those minutes may be missed or told twice. The guide states this limit.
- **C5 What the message says:** the camera's name, that it saw a movement, and when; with a button to the live picture's page. It does not say that nobody is home, because a locked phone shows it to anybody. It replaces the camera's earlier message on the phone.
- **C6 It only looks.** No automation sounds a siren, switches a lamp, records, or opens the live picture, and none calls anything of the camera but its detection switch. A test says so.
- **C7 It decides nothing.** A movement never counts as somebody being home, neither for the heating nor for the garage door or the lamps.
- **C8 What stays private.** The dashboard's users can all see the live picture, also while somebody is home, since Home Assistant has no rights per entity: the guide says so and recommends the camera's own cover while at home. The recorder leaves out the domain `camera` (a recording's address is among the attributes; the entity ids are the owner's, so none is listed). The motion event, the detection switch and Ring's "last activity" are presence data as in B8: they stay on the server, in the recorder, the logbook, the traces and the backups, and nothing of them goes into the repository. No picture is ever sent with a message or stored by the system.

**Acceptance**

- Occupied, empty, unknown, unavailable, the away delay, a start in each state and the helper on and off: each gives exactly the switch calls of C1 and none else. The helper switched while the home is empty acts at once. A new installation has the camera not paused, and a pause outlives a restart.
- The sensor going `on`, `unavailable`, `off` switches the detection on, and `off`, `unavailable`, `on` switches it off. A switch that comes back after two hours gets the wanted state of that moment.
- A change by hand after the check stays until the next moment of C1; no repeat undoes it.
- A switch call that fails twice is repeated and then works without a message; one the library leaves out silently is found by the later reading; one that never works gives one message, not one per try, and it does not say whether somebody is home.
- A movement while empty is told once after the wait; with an arrival during the wait it is not; ten movements in a row give one message; one after `quiet_for` gives another; one while occupied, with the helper on (paused), or with the occupancy unknown gives none.
- An event entity that comes back from unavailable, or gets its old state back after a restart, is no movement.
- The message is in the chosen language, goes to each recipient once and holds nothing that says the home is empty.
- A test fails on any action of the generated automations outside C6's list, and on any use of the camera's entities by the heating, the garage door or the lamps.
- A home without the file has no helper in use, no automation, no tile and unchanged golden files.
- The dashboard requests no picture before the tap: shown in the real frontend with a fake camera that counts the requests.
- The pipeline, the server rehearsal and the security scan are green.

**The owner's checklist** (with the real camera, the results stay private): the login with the second factor; motion told while away and not on coming home; the detection off within a minute of coming home, seen in Ring's app; the live picture in the browser, in the phone app and on the wall tablet; what happens with the router's internet off; whether Ring's end-to-end encryption, if switched on, still allows the live picture (not known today).

**Paths:**
- **Own:** a generator module and a validator module in `ops/cave_ops/` or `tools/`, as the lamps have them, their tests, a guide under `docs/`.
- **Shared:** `ops/cave_ops/integrations.py`, `ops/cave_ops/paths.py`; the notification package or a small package of its own for the helper; `homeassistant/configuration.yaml` (the recorder); `tools/render_dashboard.py` with its golden files and the wall card; `security/accepted.yaml`, `tests/ops/test_tracked_files.py`; `tools/lamps.py`, `ops/cave_ops/lamps.py` and `_update_dashboard.py`, whose messages speak of the lamps' automations only; `sim/demo/` (a camera made of helpers); `tests/docs/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `CLAUDE.md` (the contract list), and this file.

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium, with a read of what the camera and its account could be misused for.

**Decided by the owner on 22 December 2026:** a message on movement while nobody is home, to both phones; the detection off by itself while somebody is home; the live picture on the dashboard on a tap; no lamp switched by a movement.

**Open questions for the owner:** none before the build. A Ring subscription is his choice at any time; it brings the still picture through FFmpeg, which the security scan's new reason therefore covers from the start.

### WP75 — A backup outside the home

**State:** planned on 22 December 2026; built and merged on 22 December 2026 (#237).

**Goal.** Every night an encrypted copy of the newest backup goes to a storage place outside the home, and once a month the system proves by itself that such a copy can be read back. After a fire, a theft or a power surge the home can be set up again from it.

**Background.** `cave backup` writes an archive every night and copies it to `CAVE_BACKUP_COPY_TO`. In a small home that is a stick or a disk at the same server or in the same flat, so one event takes the server and both copies. The archive holds every password and the presence of 90 days, so it may leave the home only encrypted, with a key the storage provider never has.

**Deliverables**

- **A new `cave` command, `offsite`**, on its own with its own timer after the nightly backup, not a part of `cave backup`: an upload can take long, and it must neither hold the lock of section 4.5 nor make a good local backup look failed. It has a lock of its own, so that the timer and a run by hand do not overlap. The timer runs at 04:15, after the backup (02:30) and the update (03:30) and before the reboot (05:00). `--check` runs the monthly test at once. It does nothing while it is not configured.
- **The settings** in `.env`: `CAVE_OFFSITE_TO`, the target as `<remote>:<path>`, the plain name of a remote in `rclone`'s settings and a path. A connection string, a flag or anything else is refused, because it could carry a password into `.env`, the process list and every backup. Empty, as `init` writes it, nothing leaves the home. `cave restore` brings the archive's value back and names it among the settings to check, as it does with the others that steer a server; `CAVE_OFFSITE_KEEP_DAYS` (default 7) and `CAVE_OFFSITE_KEEP_MONTHS` (default 6). The provider is the owner's choice, the system knows none by name.
- **The tools** `age` (encryption) and `rclone` (transfer) from Debian 13: `rclone` is 1.60.1 there and stays so, and Go packages get their fixes mostly with a point release. The guide says so. They are installed by an option of `scripts/provision-host.sh`, `--offsite`, as `--bluetooth` does for its package; the option also makes the user and enables the timer.
- **`rclone`'s settings** in a private directory of that user outside `CAVE_DATA` and the checkout, so in no backup. The user can write there, because `rclone` renews an access token by replacing the file. For SFTP a file of known host keys is required, and an address with plain `http://` is refused. The guide's example is a provider whose access can be limited to one folder.
- **The key** in `/etc/cave/`, readable by root only and in no backup:
  - `--new-key` makes one and shows it once for the owner's password manager;
  - `--import-key` reads one from standard input, never from an argument, for the day after a fire;
  - an older key stays beside the new one until no file made for it is left at the provider.
- **The record** in `CAVE_DATA/.cave`: per uploaded file its name, size, SHA-256 and the archive it came from, and the last test. `cave status` and `cave watch`, which runs as the service user, read it. When it is lost, it is made anew from the names at the provider, and a file whose checksum is not known is told as such until it has been read back.
- **The documents:** the variables and the command in concept sections 4.2, 4.4 and 4.5, section 11, the internet use in R1, section 10. A guide: one provider as the example; the restore on a new machine step by step, from the password manager to the running home; what to do when the provider's access or the key is lost; and what to do when the server was stolen (end its access at the provider, change the passwords the archives hold, a new key).

**Rules**

- **O1 Only encrypted.** What leaves the home is one `age` file per archive. Its name is the archive's time stamp in UTC and nothing else, so two archives of one day do not collide. The part that talks to the internet runs as a user of its own that can read the encrypted file and `rclone`'s settings, and neither the archives, `.env` nor the key.
- **O2 No upload before the key is safe.** The key lies on the server for the monthly test and in the owner's password manager for the day the server is gone. The first upload with a key is refused until the owner has confirmed on the server that it is written down, by entering its last six characters. A new key asks again; an imported one does not.
- **O3 Finished archives only.** The newest complete archive of `CAVE_BACKUP_DIR` is taken; one already uploaded is not uploaded again. A night without a new archive uploads nothing and is no failure of this command: `cave watch` tells of a missing backup.
- **O4 An upload counts only when it was read back.** The file goes up under a temporary name, is downloaded again, compared by SHA-256, and only then renamed. The rename has to happen at the provider: one that can neither move nor copy a file on its side is refused at the first run, since `rclone` would upload the file a second time, unread. After the rename the name and the size are checked in the provider's list. Neither `rclone`'s exit status nor a checksum it reports is enough: with some providers that checksum is `rclone`'s own. Temporary files of an earlier run have a form of their own and are removed at the next one.
- **O5 What is kept:** the newest file of each of the last `KEEP_DAYS` days that have one, and the newest of each of the last `KEEP_MONTHS` calendar months, the current one included, both in UTC. Something is deleted only after a confirmed upload, only files whose name has the command's own form, and never the newest confirmed one.
- **O6 The monthly test is a real one.** Once a month the newest file is downloaded and compared with the SHA-256 kept at its upload, so that an older file put in its place is noticed too. It is then decrypted with the key and unpacked by the code `cave restore` uses, with its checks, into a private directory:
  - the databases the archive's manifest lists as copied are checked with SQLite's integrity check, Home Assistant's own is required, and one the backup named as unreadable is reported, not failed;
  - the home's files go through this release's validators from that directory: nothing is written into the live `cave/`. A validator that could not run makes the test "not finished", which is tried again the next night, not "failed";
  - too little free space is found before the download. The directory is removed also after a failure.
- **O7 It says when it does not work.** The command itself notifies and alerts: at once when a monthly test fails, when an archive has waited for three nights without a confirmed upload, and once when it works again. `cave watch`, with `CAVE_ALERT_URL` set, tells what the command cannot: that it has not run for three nights, or that no test has succeeded for 40 days. `cave status` shows the last confirmed upload, its size, and the last test.
- **O8 What it cannot do.** Whoever controls the server can delete the copies there, since the server may delete old ones; the guide names a provider's recycle bin or versions as the protection. Nothing is uploaded while the internet is gone, and nothing else waits for it.

**Acceptance**

- In the pipeline, with `rclone`'s local backend as the provider: a backup is encrypted, uploaded, downloaded, decrypted with only the key, and restored by `cave restore` on an empty machine, and the stack is healthy after it.
- A changed byte, a cut file, a wrong key and an archive without its database each make the monthly test fail with one alert that names the reason and no secret.
- The upload interrupted at any point leaves no file under the final name, and the next night succeeds and removes the rest.
- A provider that reports a right checksum for a wrong file is noticed. An older, valid file under the newest name is noticed by the monthly test.
- On a new machine the key is imported, the newest file fetched and restored with nothing but the guide, the key and the provider's access. After `--new-key` the monthly test still reads a file made for the old key.
- Three nights without a new archive give no message of this command; three nights with one waiting give one.
- The retention over 400 simulated nights, with nights missing and two archives on one day, keeps exactly the files of O5; files with other names in the target are never touched.
- The uploading process cannot open an archive, `.env` or the key: shown by a test as its user.
- Neither the key nor the provider's access appears in a log, a message, `cave status`, a process list or a backup.
- Without `--offsite` in the provisioning: no package, no user, no unit enabled. Without `CAVE_OFFSITE_TO`: nothing leaves the server.
- The provisioning's dry run, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** the provider's access set up on the server by himself; the key in the password manager; the first upload seen at the provider; the monthly test run once by hand; and once a year the newest file opened on another computer with the key from the password manager.

**Paths:**
- **Own:** the command's module `offsite` in `ops/cave_ops/commands/` with its helpers and tests, its units, a guide under `docs/`.
- **Shared:** `scripts/provision-host.sh`, `.env.example`, `init`, `status`, `watch`, `restore`, `tests/server/`, `docs/concept.md`, `docs/operations.md`, `ops/README.md` and this file.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, high, with a read of what the provider, a thief of the server and a man in the middle each can see and do.

**Open question for the owner:** the provider, needed only for the installation. About 13 files of 100 to 300 MB each have to fit.

### WP76 — Good night and everything off

**State:** planned on 22 December 2026; built and merged on 23 December 2026 (#248).

**Waits for:** work package 64 (the lamps, merged), work package 70 (the wall dashboard) and the first step of work package 73 (the language).

**Goal.** Two buttons on the dashboard: "Everything off" switches every lamp off, "Good night" switches the lamps off except those meant to stay on, and shows which windows are open.

**Deliverables**

- **The file:** an optional `good_night` in `cave/lamps.yaml`, `good_night: {}` for every default, with `stays_on`, a list of lamp ids that "Good night" leaves alone (default none; an unknown id is refused by its field). Without `good_night` that button does not exist. "Everything off" exists whenever the file has a lamp.
- **The buttons:** `input_button.cave_everything_off` and `input_button.cave_good_night`, and one generated automation for each beside the other lamps' automations, by the same generator and reload.
- **The open windows as an entity,** new in contract section 5.2: `sensor.cave_open_windows` of `cave_heating`. Its state is the number of rooms with an open window, its attribute `rooms` lists them (`id`, `name`, `source`: `contact`, `detection` or `guess`), and `watched` names the rooms that have any of the three. It covers the rooms, `other_rooms` and `watched_rooms`. Today a guess exists only inside `cave_heating` and in its notification. Section 5.2 says of it:
  - it exists in every home with a room that has one of the three sources, with or without `window_reminder`;
  - a contact counts wherever one is configured, also in a room with `window_reminder: false`; `window_detection` counts only with `detection: true`, the guess only with `guess: true`; with several, the source is named in the order of W13;
  - `watched` lists only rooms whose source has a value at that moment, so a room whose only contact is silent is not in it;
  - it follows the opening, not the message: neither W5 nor a switched-off reminder changes it, and a guess that W16a holds back is shown at once, because "maybe open" is true of every room that shares the air.
- **The dashboard:** both buttons on the start view and on the wall dashboard, and under them, without a tap, one line that names the lamps that are on or cannot be reached (wherever the file has a lamp) and one that names the open windows (only with `good_night`). The wall card may call a closed list of services (work package 70); `input_button.press` is added to it, in its contract text and its test.

**Rules**

- **B10 Off, and only lamps.** The buttons call `turn_off` of the lamps' own domain, for the lamps of the file, and nothing else: no heating, no cooling, no garage door. They never switch anything on. A machine's plug is no lamp (L1): the lamps' validator is given `laundry.yaml` too (`--laundry`, or `--no-laundry`, as the plan's has it) and refuses a lamp that is a machine's `switch`. A laundry file that leaves `switch` out hides the mistake, so the guide warns of it.
- **B11 Only a lamp that is on is switched.** One whose plug is unavailable is left alone; it is not switched off later by surprise, except by rule B3.
- **B12 Only a press acts.** A start, a reload and a restored state of the helper do nothing. The first press of all does.
- **B13 What is on is told as it is.** The line names the lamps that are on, those of `stays_on` marked as such, and those that cannot be reached. It needs no memory of a press, so it is right before one too.
- **B14 The windows are told as known.** A window open by its contact is named as open; one from a thermostat's detection or a guess as "maybe open", because both are often wrong (W4). The line never says "all windows closed": it says "no open window known", and with rooms that nothing watches how many of the rooms are watched.
- **B15 It holds no state.** "Good night" does not change the home mode, the heating's schedule or the dusk rule: a lamp with `dusk` can come on again by B9, at dusk after an early "Good night" or when somebody comes home later in the evening. The guide says so.
- **B16 No message.** Nothing is sent to a phone, because the other person may be asleep.

The remote stays as it is: a mapping of `remote` still names one lamp (B4). Whether a button may do "Good night" is a later decision of the owner.

**Acceptance**

- Each button with lamps on, off and unavailable, with `stays_on`, pressed twice quickly, and while the dusk rule's run is under way: exactly the calls of B10 and B11. A restart, a reload and a restored helper give none; the first press of a new installation works.
- A test fails on any other service in the two automations and on an entity that is not a lamp of the file.
- An open window by contact, by detection and by guess, one held back by W16a, one with the reminder switched off, one by contact without `window_reminder`, a silent contact and none each give the entity and the line of B14, in both languages.
- A home without `lamps.yaml`, and one without `good_night`, have unchanged golden files, the second except for the button "Everything off" and the lamps' line.
- Both dashboards in the real browser at phone and tablet size; `make check` and the pipeline are green.

**The owner's checklist:** both buttons pressed with all lamps on; one plug pulled and seen in the line; a window opened and seen in the line.

**Paths:**
- **Shared, for the validator:** `ops/cave_ops/lamps.py`, `apply`, `update` and `restore` where they call it, and concept section 4.5.
- **Own:** the two automations in the lamps' generator, the entity in `custom_components/cave_heating/`, and their tests.
- **Shared:** `tools/lamps.py`, `tools/render_dashboard.py` with its golden files, the wall card, a package for the helpers, `homeassistant/configuration.yaml`, `sim/demo/`, concept sections 5.2, 6, 18.3 and 18.4, the lamps' guide, `docs/dashboard-and-notifications.md` and this file.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium.

**Open questions for the owner:** none before the build; which lamp stays on at night, if any, is his file.

### WP77 — What the machines cost

**State:** planned on 22 December 2026; built and merged on 23 December 2026 (#246).

**Waits for:** the first step of work package 73 (the laundry's messages).

**Goal.** The costs view shows what each measured device used and cost, for the cooling's six periods from today to last year, and a machine's run says what it cost: "1 h 12 min, 0.8 kWh, 0.29 €".

**Background.** The plugs of the laundry and the lamps have an energy counter. `cave_costs` already counts such a counter hour by hour and prices it for the cooling (K8), with dips, resets, gaps and a price's change handled and tested. `cave_laundry` knows the energy of each run but no price.

**Deliverables**

- **The file:** an optional `electricity` in `cave/costs.yaml`:
  - `devices`, a list: `id`, `name`, `energy` (a `total_increasing` counter in kWh or Wh), `max_power` (W, the bound of K8's plausibility, with K8's default margin of 1.5). An `id` is different from every room's, radiator's and other device's and from the reserved `home` and `base`, and no counter is named twice, the cooling's included;
  - `prices` or `price_entity`, in the form `cooling` has them. The two are separate: `cooling` keeps its own, and nothing is shared or moved between them.
- **The entities** per device and for all devices together, for the periods the cooling has: kWh, with `euros` where a price covers every hour, in the names' pattern `sensor.cave_costs_<id>_electricity_<period>`; and `sensor.cave_costs_electricity_price`, the price of this moment in EUR/kWh, unavailable without one and while the owner's `price_entity` is unavailable (the hourly figures keep the last price then, K12; a run that ends then has no euros, K14).
- **The storage:** a file of its own beside the cooling's, whose version stays. So a release before this one still reads the cooling's.
- **The laundry:** an optional `price_entity` in `cave/laundry.yaml`: a `sensor`, `number` or `input_number` with the unit EUR/kWh. The validator refuses the system's own entities everywhere else; `sensor.cave_costs_electricity_price` is the one exception, and only for this key (section 17.4). A run that ended, done or stopped, then has the attributes `euros` and, without them, `not_priced` with the reason; the message and the card name the euros.
- **The view:** a part "Electricity" on "Costs" with a line per device, dearest first, and their sum. The basic charge of the contract and the cooling, which has its own part, are left out, and the view says so. The last run stays on the laundry's card, which a home without costs has too; earlier runs are in Home Assistant's history of the machine's sensor.

**Rules**

- **K12 One way to count.** Devices use K8's code, not a copy of it: the same bound, held hours, dips, resets, and a price entity's last value holding until the next. The cooling's figures stay as they are, to the digit. A plug's counter measures, so a device's kind is `read` from the start: it has no `verified`, and K2 says so.
- **K13 No price, no euros.** An hour before the first price, or outside every range, gives kWh only. A missing price never counts as zero.
- **K14 A run is priced at its end,** at the price of that moment. With a price that changes within the run it is an approximation, and the reference says so; the hourly figures are the exact ones. A run once priced does not change when a price is corrected later. A price entity that is unavailable at that moment, or a run whose energy is unknown, gives no euros: the reason is in the attribute, and the message is the one of today ("energy not known" where that is so).
- **K15 The laundry does not depend on the costs.** Without `price_entity`, or while it is unavailable, detection, messages and buttons are exactly as before.
- **K16 It says what it does not know.** The sum is named "measured devices", never "the flat's electricity".

**Acceptance**

- The tests of K8 run over a device as well: dip, reset, an outage of a day, a spike beyond the bound, a price that changes at midnight, one that starts in the middle of a month and a price entity that is gone for a day, the change to summer time.
- The cooling's golden figures are unchanged, with its own prices and without.
- A run with a price, without one, with an unknown energy, with a negative price and with a price entity that disappears during the run each give the message of K13 and K14, in both languages.
- A restart in the middle of a run prices it at its end. A release before this one, installed over the new storage, still has the cooling's history.
- A home without `electricity` has no new entity and unchanged golden files. A `costs.yaml` and a `laundry.yaml` of the release before are accepted unchanged.
- The demo has a dryer with a price; the view is checked in the real browser; `make check` and the pipeline are green.

**The owner's checklist:** the working price from his contract in the file; one run of the dryer compared with the counter in the plug's own page.

**Paths:**
- **Own:** none beside the two integrations, `custom_components/cave_costs/` and `custom_components/cave_laundry/`, and their tests.
- **Shared:** `tools/render_dashboard.py` with its golden files, `sim/demo/`, concept sections 15.6 (K2 too), 15.8, 15.9, 17.3 and 17.4, the costs' and the laundry's guides and references, and this file.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium.

**Open question for the owner:** the working price of his electricity contract in euros per kWh, needed only for his file.

### WP78 — Less history, and backups that always fit

**State:** planned on 22 December 2026 and revised the same day after two reviews; step 1 and step 2 built and merged on 23 December 2026 (#262). Two pull requests, built at the same time by two builders: step 1 the recorder, step 2 the backups. Each block below is complete in itself, and the two share no code.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium; for step 2 with a read of every way in which an archive can be deleted.

**Decided by the owner on 22 December 2026:** 30 days of exact history are enough, with consolidated data from day 30 to day 90; an archive of about 240 MB is fine; no new entity for the target, `climate.cave_<room>` is kept for 90 days instead.

**Open questions for the owner:** none.

**Files both steps touch.** Each changes its own lines only, and whichever merges second rebases:

| File | Step 1 | Step 2 |
|---|---|---|
| `docs/concept.md` | 5.2 (V1: how often the three entities are written), 11 (what is recorded and for how long) | 4.2 (the variables, `.cave/backup.json`), 4.4 (`backup`, `status`, `watch`), 4.5 (the watch's alert), 11 (the backups) |
| `docs/operations.md` | what the database holds and for how long | the section on backups, the message rows |
| `docs/dashboard-and-notifications.md` | the two places that name 90 days, the History page | nothing |
| `docs/install.md`, `ops/README.md`, `.env.example`, `init`, `status` | nothing | the variables, the record and the free space |
| This file | step 1's state | step 2's state |

#### Step 1: what the recorder keeps

**Waits for:** nothing. Work package 73 changes `custom_components/cave_heating/runtime.py` too; whichever merges second rebases.

**Goal.** Home Assistant's database records what somebody reads later and not every flicker of a sensor: numbers exactly for 30 days, what changes rarely for 90, the hourly figures for good.

**Background.** In one home about 235,000 state rows a day made the nightly archive grow from 17 to 143 MB in two weeks. The largest writers are `climate.cave_<room>` and `sensor.cave_<room>_mould_risk`, which write a row for every advertisement of a Bluetooth thermometer (5,000 to 8,000 a day each), then those thermometers' own sensors, the router's throughput, and one `device_tracker` per device in the Wi-Fi.

The recorder at the pinned version (2026.12.2), read in its source; the builder checks it again:

- Every `state_changed` event of a recorded entity is a row, also when only an attribute of `_unrecorded_attributes` changed. Only an entity that is written less often, or not recorded, saves rows.
- An excluded entity has no history, no logbook line and no long-term statistics.
- The nightly purge (04:12) deletes states, events and five-minute statistics older than `purge_keep_days`, never hourly statistics, and does not apply the filter to rows written before it.
- `recorder.purge_entities` deletes the states of the given entities, domains and patterns that are older than its `keep_days`, on the recorder's own thread. It leaves statistics alone, knows no "all except", and refuses a call that names nothing.
- The file shrinks only at the repack, which the recorder makes after the purge of the second Sunday of each month.

**Measured** with a synthetic day through the real recorder (an invented home with 13 rooms, 6 Bluetooth thermometers, 20 router trackers and 183 other entities, five-minute statistics; gzip level 9): V1 and V3 bring 272,000 rows, 65.9 MB and 18.6 MB compressed a day down to 75,000, 14.6 and 5.3. With V5 the compressed database settles at about 240 MB.

**Deliverables**

- **V1 and V2** in `cave_heating`, in one place that all three entities use.
- **V3 and V4** in `homeassistant/configuration.yaml`, each setting with its reason beside it, and **V5 and V6** as a package `cave_history.yaml` in `homeassistant/packages/`.
- **The synthetic day** as a test of the pipeline, with the settings read from `configuration.yaml` and the real entities' writing rule.
- **The documents** of the table above. The guide says:
  - how to look up day 60: open History, choose the last 90 days and the room's `climate.cave_<room>`, reason and window. They show to the minute when the target changed, why, when the room called for heat and when a window was open;
  - what is lost: after 30 days the exact course of every measured number, after 90 every state and the logbook. The hourly mean, lowest and highest value of every sensor with a state class stay for ever;
  - that a sensor whose value does not change for 30 days (a full battery, a cooling counter in winter) has an empty graph until its next change or a restart, while its hourly statistics go on;
  - that Developer tools › Statistics lists the sensors of V3 as no longer recorded, which is meant.

**Rules**

- **V1 Numbers alone wait.** `climate.cave_<room>`, `sensor.cave_<room>_temperature` and `sensor.cave_<room>_mould_risk` are written at once when anything but a measured number changes (the mode, the target, the preset, the action, the reason, an end time, the level, `high_since`, `protection`, the availability, or a number that appears or disappears), or when the temperature moved by 0.2 °C or the humidity by 2 % since the last write. Otherwise a changed number is written when 5 minutes have passed since the last write.
  - Compared are whole tenths, not floats (21.3 − 21.1 is less than 0.2 in floats).
  - A held value is written by a timer and not by the next reading, so the last value of a quiet room is always shown.
  - The three show one stored snapshot of the room, as `sensor.cave_<room>_preheat` does since work package 38, because Home Assistant can write an entity by itself.
  - The mould sensor of a watched room (`WatchedMouldRiskSensor`), which has neither of the other two, follows the same rule alone.
- **V2 Nothing that decides reads a held value.** The control, the pre-heat, the insights, the window guess, the mould guard and the airing reminder keep working on the runtime's own readings. Two outside readers see held values, which is accepted: the dashboard, and "High humidity" of the notification package, which can come and go up to 5 minutes later.
- **V3 What is not recorded,** by patterns that are right for any home, in English and in German, because Home Assistant makes an entity's ID from the name in the home's language:
  - the domain `device_tracker`;
  - radio quality: `sensor.*_signal_strength`, `sensor.*_signalstarke`, `sensor.*_rssi`, `sensor.*_linkquality`, `sensor.*_bluetooth_signal`, `sensor.*_wi_fi_signal`, `sensor.*_wlan_signal`;
  - the router's throughput: `sensor.*_throughput` and `sensor.*_durchsatz*`;
  - of the mould sensor the attributes `dew_point`, `surface_humidity`, `surface_temperature`, `temperature`, `humidity` and `outdoor` (`_unrecorded_attributes`).
- **V4 What stays recorded:** `person` entities and `binary_sensor.cave_home_occupied`, the rooms' own sensors for temperature and humidity, `sensor.cave_<room>_temperature`, the outdoor temperature, the climate entities, `sensor.cave_<room>_reason` and `_link_losses`, the mould sensor's level, `high_since` and `protection`, the insights, the thermostats, the contacts, the energy counters (the costs read the cooling's hourly statistics, K8), the plugs' power, the laundry, the lamps and the garage door.
- **V5 Numbers 30 days, the rest 90.** `purge_keep_days` stays at 90. An automation of the package calls `recorder.purge_entities` every night at 04:05, before Home Assistant's own purge, with `keep_days: 30` for every sensor with a `state_class` (found by a template, so a thermometer bought later is among them) and the mould sensors. `climate.cave_<room>` is not among them. A night missed is made up the next; if the automation never runs, everything stays for 90 days, so less is lost and the database is larger.
- **V6 The existing database** needs no migration. The automation's second call removes, with `keep_days: 0`, the old rows of what V3 leaves out; a test holds its list equal to the filter's. The rest ages out by itself, so the database is above its later size for up to 90 days (at most about 260 MB compressed after up to a month of the old kind). The guide gives the call that thins `climate.cave_*` at once, and what it costs. After a downgrade the older release reads the same database and keeps everything for 90 days again.

**Not part of it:** a shorter time for the thermometers' raw readings (one number in the package), excluding the owner's own entities by name, thinning the hourly statistics.

**Acceptance**

- The synthetic day: at most 80,000 rows, and the compressed database grows by at most 6 MB from one day to the next, of which at most 1.8 MB stay after the thinning. The database is measured once; that the limit breaks with today's settings, without V1 and without each group of V3 is counted in rows through the listener. The pull request states the size after 90 days from the same day repeated (at most 260 MB) and the peak of a database that starts with three weeks of the old kind.
- The writing rule, with simulated time: a flicker of 0.1 °C and 0.5 % every 10 seconds gives at most one row in 5 minutes per entity; 0.2 °C (from 21.1 to 21.3 as well), 2 %, a new target, reason, level or availability is written at once; the last held value is written after 5 minutes without a further reading; the three entities agree at every moment, also when Home Assistant writes one by itself; a watched room's mould sensor obeys the rule alone.
- "High humidity" begins and ends at most 5 minutes later than before; the existing tests of everything V2 names pass unchanged.
- The filter, through Home Assistant's own listener as `tests/packages/test_recorder.py` does it: every entity of V4 is written and none of V3, with English and with German IDs. Every entity in a `history-graph` or statistics card of the golden dashboards is recorded.
- The thinning against a real recorder with rows of 100 days: afterwards no number and no mould state is older than 30 days; every reason, window, mode, lamp and state of `climate.cave_<room>` of 89 days is there; hourly statistics are untouched; a sensor with a state class that was added since is thinned too. A second run changes nothing.
- A database of the release before is opened unchanged; the first night removes the excluded rows and keeps their hourly statistics; the release before opens the database after it.
- `make check`, the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** a room's last 90 days in History after two months, with the target and the reasons still there.

**Paths:**
- **Own:** the package `cave_history.yaml`, and the synthetic day under `tests/packages/`.
- **Shared:** `entity.py`, `climate.py`, `sensor.py` and `runtime.py` in `custom_components/cave_heating/`, with their tests; `homeassistant/configuration.yaml` (81: its component's line); `tests/packages/test_recorder.py`; the documents of the table above (79 to 81 as well).

#### Step 2: backups that always fit

**Waits for:** the second step of work package 73 (branch `wp/73-cave-messages`: the messages of `cave backup` are keys there).

**Goal.** The archives are rolling: old ones go by a rule, a place never runs full because of them, and the only good one is never deleted.

**Background.** `cave backup` keeps the newest `CAVE_BACKUP_KEEP` archives by count at `CAVE_BACKUP_DIR` and at `CAVE_BACKUP_COPY_TO`, and looks at no free space. One archive grew from 17 to 143 MB in two weeks; with step 1 it settles at about 240 MB. The outside copies' retention, `kept()` in `ops/cave_ops/offsite.py` (work package 75), is used here.

**Deliverables**

- **The rolling backups** (V7 to V11) in `ops/cave_ops/`.
- **Two variables in `.env`:** `CAVE_BACKUP_KEEP_WEEKS` (default 4) and `CAVE_BACKUP_KEEP_MONTHS` (default 3), from 0. `CAVE_BACKUP_KEEP` stays, default 14, and counts days from now on, not archives.
- **The documents** of the table above. The guide says:
  - that two homes must not share one directory for their copies, since the archives' names are alike;
  - how to find and remove copies that were written into the empty mount point of a stick that was not there: mounting the stick hides them, and they still take the server's room;
  - that an older release keeps 14 archives by count, so its first backup after a downgrade deletes the weekly and monthly ones.
- **The release note:** `CAVE_BACKUP_KEEP` counts days; a home that set 2 to save room keeps at least the last week's archives from now on, and about 12 with the defaults for weeks and months.

**Rules**

- **V7 The archive holds a compact copy.** Each SQLite database is copied with `VACUUM INTO` from the read-only connection instead of the online backup: also one consistent moment without stopping anything, but without the free pages. The check after it stays. A database that cannot be copied so is copied as today; a full disk is no such case but V10, never "archived as it is".
- **V8 What is kept,** at each of the two places for itself: the newest archive of each of the last `CAVE_BACKUP_KEEP` days that have one, of each of the last `CAVE_BACKUP_KEEP_WEEKS` ISO weeks (with the ISO year) and of each of the last `CAVE_BACKUP_KEEP_MONTHS` calendar months, in UTC, by the time in the name. It is `kept()`, moved to a module both use and given the weeks (0 for the copies outside the home, whose rule does not change), with its care for names dated ahead and for a jump of more than 45 days. Only names of the command's own form are touched.
  - **Kept in any case:** the archive just written; every archive whose file was written within the last 7 days, so that a fetched old one is there when it is to be restored; and the newest archive whose manifest lists no `unreadable_databases`, since a damaged database that lies in the state is in every later archive. The record of V11 names that one; without a record the archives are read for it, newest first. Otherwise an archive with an unreadable database counts as any other.
  - **Nothing is deleted before the new archive is whole:** `manifest.json` and `env` are there and the compression reads to its end. It is read through under its `.partial` name and renamed only then; otherwise it is removed, nothing else is deleted, and the alert says so.
  - **The copy is checked for itself:** after its `fsync` the command drops the file from the page cache (`posix_fadvise`, `DONTNEED`), reads it back and compares its checksum with the source's before the rename.
- **V9 Room is made before writing,** at each place for itself:
  - **First the leftovers** of a killed backup, `.cave-backup-*.partial` and `.cave-backup-spool-*`, are removed, under the lock and before anything is measured.
  - **What is needed.** At `CAVE_BACKUP_DIR` an upper bound: the newest archive's size and a quarter, the bytes the state has grown since it (never less than 0), the largest database (the spool) and 256 MB. The state's size at that archive comes from the record, else from the archive's unpacked size. For the copy: the new archive's real size and 256 MB.
  - **The sum comes first.** If less is free, the command adds up what it may delete. If that and the free space are not enough, it deletes nothing and V10 applies. Otherwise it deletes one at a time until it fits: first what V8 does not keep, then what V8 keeps, the oldest first, then those written within the last 7 days, and those dated ahead last.
  - **Never for room:** the three newest archives not dated ahead (fewer where V8 keeps fewer), and the newest without unreadable databases. Nothing is deleted before one of the three was read through and found whole; if none is, the alert says so.
  - **It is said.** When something that V8 would keep was deleted, the nightly notification and `cave status` say how many archives are left at that place and that room was the reason; the notification names an archive written within the last 7 days that had to go.
- **V10 When it does not fit,** or the disk fills up while writing, no archive and no partial file is left at that place, and what is there stays. The alert says so in fixed words and names the place by its role, "the backup directory" or "the second place", never its path; how much is needed and free is only in the notification and in `cave status`. The other place is served all the same, as far as there is an archive to copy.
- **V11 What is watched.**
  - **A record.** `cave backup` writes `CAVE_DATA/.cave/backup.json` (one more name in `NOT_STATE`, readable by the service user): the size of the state and of its largest database, and per place the number of archives, whether room was the reason, and the newest archive without unreadable databases. `cave status` and `cave watch` read it, so nothing measures the state every five minutes.
  - **The server's own disk.** `cave status` shows the free space of `CAVE_DATA` and of both places, and the newest archive's size. `cave watch` alerts once when the disk of `CAVE_DATA` or of `CAVE_BACKUP_DIR` has had less free than twice the state's size and 1 GB for an hour without a break, and once more when a quarter more than that is free. Without a record it judges nothing.
  - **A stick that is not there.** `CAVE_BACKUP_COPY_TO` on the same file system as `CAVE_DATA` or `CAVE_BACKUP_DIR` (its device number) is most likely an empty mount point. The copy is made as today, but the nightly notification and `cave status` say that it is on the server's own disk and protects against nothing there.

**Not part of it:** `restore` reading its archive before it takes the lock, a narrow window that exists today.

**Acceptance**

- The retention over 400 simulated nights, with nights missing, two archives in one night, a change of the ISO year, a clock that is a year ahead for one night and one set back by six hours, and all weeks and months at 0: exactly the files of V8. An archive a year old that was fetched yesterday stays for a week. `cave offsite` keeps exactly what it kept before.
- 60 nights with a damaged `home-assistant_v2.db.corrupt.*` in the state: the number of archives stays bounded, and the last one from before the damage is still there, also at a place that is too small and without a record.
- A place that is too small: the archives go oldest first, never below three, and the notification names the number left and a fetched archive that went. **With 16 archives and a foreign file so large that deleting would not help, all 16 are still there** and there is one alert. The foreign file is never touched.
- A disk that fills up while writing leaves no partial file and every archive that was there after V9, and alerts once. A state that has grown fivefold since the last archive ends in an archive the same night, with a record and without.
- A new archive that is damaged on the disk is never renamed, deletes nothing and alerts, and the same for the copy alone. A damaged newest archive and one without `env` do not count as whole. A left-over `.partial` and a left-over spool directory are gone before the free space is measured, a test for each.
- A full second place costs the server's own archive nothing, and a full backup directory costs the second place nothing.
- The alert's text contains no path, no size and no room. The low-space alert comes after an hour and not after a dip of 50 minutes. A second place on the server's own disk is named.
- An archive of a database that lost two fifths of its rows is smaller than with the online backup. An archive with the compact copy is restored by this release and by the one before.
- An `.env` of the release before, with `CAVE_BACKUP_KEEP=14` and without the new variables, works, and the new `.env` works under the release before.
- `make check`, the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** `cave status` the morning after (the free space of each place); the archive's size after a month.

**Paths:**
- **Own:** the retention's module in `ops/cave_ops/` with its tests.
- **Shared:** in `ops/cave_ops/` `offsite.py`, `alert.py` (the watch's memory), the message table `texts.py`, `commands/_archives.py`, `commands/_server.py` and the commands `backup`, `watch` and `offsite`; `status`, `init` and the message table also with 81; `.env.example`; `tests/server/`; the documents of the table above (79 to 81 as well).

### WP81 — A reminder of the bin day

**State:** planned on 22 December 2026 and revised the same day after two reviews. Both steps built and merged on 23 December 2026 (#265). Two pull requests; the builder of step 1 need not read step 2.

**Waits for:** work package 72 (branch `wp/72-parcels`: the pattern of the integration, and the wall card's chips) and both steps of work package 73 (the messages' language).

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the address can escape and, in step 2, what a hostile page can do.

**Decided by the owner on 22 December 2026:** the server fetches the calendar by itself (step 2); one message an evening, to one phone, and no second one.

**Open questions for the owner:** none.

#### Step 1: the calendar by hand, the message and the dashboard

**Goal.** The evening before a collection one message names the bins that go out, and the dashboard shows the next collection. The dates come from the city's calendar file, which the owner puts on the server.

**Background.** The calendar files seen, and so the invented test files, have these traits:

- about 60 all-day events (`DTSTART;VALUE=DATE`), one `VEVENT` per collection, none recurring, reaching about nine months ahead;
- `SUMMARY` is the bin's name in ASCII with a blank at its end, sometimes with an addition after an escaped comma ("Organic bin\, first collection of the seasonal bin");
- each bin has its own weekday and rhythm, and dates move around public holidays;
- one event is no collection but the notice that the next calendar is out, two weeks before the last date, on a day that has a real collection too;
- `LOCATION` holds the home's address in every event. Home Assistant's own calendar integrations would show it to every user, so they are not used.

**Deliverables**

- **The file** `cave/bins.yaml` in the state directory, optional, a row of the table in `ops/cave_ops/integrations.py`, version 1, each error named by its field:
  - `bins`, required, from 1 to 10: `id`, `name` (shown), `match` (the beginning of its entries, or a list of them) and `seasonal` (default `false`; `true` for a bin that is not collected all year);
  - `ignore`, optional: a list of beginnings of entries that are no collection. It does nothing else;
  - `time`, when the message is sent (default `"17:00"`, from 12:00 to 21:00).

  Any other field is refused as unknown, `form` of step 2 included.
- **The calendar** `cave/bins.ics` beside it, read by `./cave apply` only, never by Home Assistant, `update` or `restore`. The row's `store_applied` gives it to the validator on standard input and writes only dates and bin ids to `cave/.applied/bins-dates.json` (T5). Without `bins.yaml` it removes both.
- **What `apply` says:** how many dates of which bin the calendar holds, the first and the last, whether it ends earlier than the dates before it, and the date of every unknown entry (T2), never its text. If `bins.yaml` changed and there is no calendar, it says that a changed `match` or a new bin needs the calendar again.
- **The integration** `cave_bins`, built as `cave_parcels` is, with the reader of the calendar (standard library) and the decision what is due as pure modules. It reads the applied copy and `bins-dates.json` at every start and at `cave_bins.reload` (for administrators), which also notices a change of the dates alone. A missing or unreadable dates file means no dates, not a refused copy. Its store holds only what was sent.
- **The entity** `sensor.cave_bins`: the date of the next collection from today on (device class `date`), unknown when none is left. Attributes: `bins`, every bin in the file's order with its `name` and next `date` (or none), not recorded; and `last_date`, of any bin.
- **The dashboard:** on the start view and as a chip on the wall one line while a collection is today or tomorrow ("Tomorrow: paper, organic"); on "More" the next date of every bin and until when the dates reach. Without a date left, all three say so instead of showing nothing. A line of `cave status`, from the entity, says until when the dates reach.
- **The documents:** a new concept section at the concept's end with the rules, the file and the entity as a contract (also in the contract lists); sections 4.2, 4.4, 4.5 and 10; the page of all messages; a guide with an invented example, which says that `bins.ics` may be deleted once `cave status` shows its dates, and that a message is lost when the server, or the internet at the moment of sending, is down.
- **The demo** makes its `bins.ics` with dates relative to today, so that it never runs out.

**Rules**

- **T1 Dates come from the calendar only,** never from a rhythm. An all-day date is a local date, never converted between zones; an entry with a time counts on its local day; "tomorrow" is the next date, not 24 hours later. An entry that recurs, has no readable date or lies more than 18 months ahead is not taken and counts as unknown. A cancelled one (`STATUS:CANCELLED`) is none.
- **T2 The kind is the beginning of the title,** unfolded, unescaped and trimmed, case ignored, followed by the end or something that is no letter. The longest `match` wins, `ignore` wins over `match`, and the validator refuses the same word twice. Two entries of one bin on one day are one. An entry that fits nothing is unknown and is no reminder.
- **T3 One message an evening** names all bins of the next day in the order of the file: "Tomorrow: paper, organic." It goes through `script.cave_notify` to the phone of its helper. From `time` until 22:00, if this evening's message was not sent and T4 does not hold it back, it is sent, but never before Home Assistant has finished starting. The evening is stored before the message is sent, so a stop between the two loses it and never repeats it; a stored day that lies ahead is dropped. A fixed id and tag let a new message replace the old one.
- **T4 Not during a holiday.** While `sensor.cave_holiday` is `holiday` no message of this package is sent. The warm-up, the home mode, presence and an unknown holiday hold nothing back.
- **T5 Only a sound calendar is taken.** It is complete to its `END:VCALENDAR`, is UTF-8, has at most 2 MB, 2,000 entries and 10,000 characters a line, and holds a date from today on for every bin that is not `seasonal`. Its dates replace the stored ones from its own first date on; those before it, from today on, stay, because a new calendar may begin only where the old one ends. Any other calendar, a link included, is a warning that says which condition failed: the dates stay as they were, and `apply` does everything else as always.
- **T6 The dates run out.** On the first evening with 14 days or fewer until `last_date`, and once more on the evening of `last_date`, a message with an id of its own says what to do: fetch the calendar from the city's page, put it on the server as `cave/bins.ics`, run `./cave apply`. It follows T3's hours and order.
- **T7 The address stays in `bins.ics`.** The file has mode 0600; `apply` tightens a wider one and says so. No address, title or place of an entry appears in the dates file, the store, a log, message, attribute, diagnostics download, process argument or output. Errors in `bins.yaml` are told as the parcels' are: by field, or by line and column for broken YAML, never with a value.

**Acceptance**

- An invented calendar with all the traits gives exactly its collections; a folded line, `\,` and `\;`, CRLF, an umlaut, a name that begins like another bin's, a word in both `ignore` and `match`, and the notice on a day with a collection each do what T2 says.
- Two bins on one day are one message, and one bin twice is named once; the days of the clock change and the turn of the year are right.
- `time` 11:59 and 21:01 are refused. A start, a reload, new dates, a holiday's end and a jump of the clock into the hours of T3 each send the message once, and at 22:00 none; a stop between storing and sending repeats nothing. During `holiday` nothing is sent, during `warmup` and `away` it is.
- "More" shows a bin's next date also behind ten collections of others.
- A `match` or `seasonal` corrected with the same calendar gives the bin its dates, also when nothing but the dates file changed; without the calendar `apply` says that it is needed.
- With a changed `heating.yaml` and a `bins.ics` that lacks a bin, has only past dates, is empty, a web page, cut off, not UTF-8, over each limit or a link, `apply` warns, keeps the dates and applies the heating; `update` and `restore` pass.
- A calendar that begins in three weeks keeps the dates until then; one without the seasonal bin, and one that ends earlier, is taken, and `apply` says the latter.
- An entry of a known bin dated 2099 is reported, not taken, and leaves `last_date` as it is.
- No file ever, the last date passed, and 14 days left: the line, the state and the messages of T6, none of them twice after a restart.
- With an invented address in `bins.ics`, a search through every place of T7, logs at debug level, finds no part of it, in the good case, with every bad calendar and with a broken `bins.yaml`; the same search finds an address planted in each place.
- Every text in both languages. A home without `bins.yaml` has no entity, no chip and unchanged golden files. `apply`, `update`, `restore` and `status` know the file through the table.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): `./cave apply` with his file, and the counts compared with it; the first message.

**Paths:**
- **Own:** `cave_bins` below `custom_components/`, its tests, the module `bins` in `ops/cave_ops/`, a guide under `docs/`.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and the commands `apply`, `demo` and `status` in `ops/cave_ops/`; `compose.yaml`; `homeassistant/configuration.yaml`; the copies of `stored.py`, `texts.py` and `language.py` with their tests; `tools/render_dashboard.py` with its golden files; the wall card; `sim/demo/`; `tests/docs/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `CLAUDE.md` and this file.
- **Shared with 78 to 80,** beside which it can be built: `homeassistant/configuration.yaml` and `status` (78), the generator and the wall card (79: from its step 1 on, the texts of a new card go into its table, in both languages; a card merged before it is moved by it), the documents (all).

#### Step 2: the city's form

**Goal.** The server renews the calendar by itself. A home without `form` stays exactly as step 1 left it.

**Background.** Many cities offer no lasting address for the file but a web form that gives it out. This step supports one, which several cities use: the servlet `WasteManagementServlet` of "Athos". Its reader is one module behind one function, so that another kind can follow.

**Deliverables**

- **The field** `form` in `bins.yaml`, optional: `kind` (only `athos`), `url` (`https`, without a user, a query or a fragment), `street`, `house_number` and `addition` (optional).
- **The dates in the store.** With `form` the integration keeps its own dates, since two sources feed them: the form and `bins-dates.json` (T8). Without it `bins-dates.json` is the truth, as in step 1.
- **The change mark** in `bins-dates.json`: a random value, which `apply` makes anew when `form`, `ignore` or a bin's `id`, `match` or `seasonal` differs from the applied copy, before it replaces that copy. So a move is noticed and neither the address nor a hash of it is stored.
- **Attributes** `fetched` (the day of the last calendar taken from the form), `problem` (none, or a word of T11) and `unknown_entries` (how many lie ahead); "More" and `cave status` show the last two when there is something to show.
- **The documents:** the field, the attributes and the rules in the concept's section; the form in R1's list of internet uses, as optional and with no part in the heating; the guide: to read whether the city allows a program to use its form; that a shift published after the last monthly fetch can be missed; that after a move the old address's dates give reminders until the first calendar for the new one is taken; and that a calendar by hand that T8 refuses is forced by taking `form` out.

**Rules**

- **T8 A new calendar is compared with the stored dates.** Beside T5, the last date of every bin that is not `seasonal` may lie at most 7 days before that bin's last stored date; otherwise nothing changes. After a new change mark the form's calendar is not compared until one was taken. A calendar by hand is always compared, and each content of `bins-dates.json` is judged once, by a fingerprint of its dates in the store, so that an old one never replaces a newer one of the form.
- **T9 When it asks the city:** at a random minute between 09:00 and 17:00,
  - with more than 14 days of dates left 25 to 35 days after the last success, and a week after a failed try;
  - otherwise once a day, and after 14 failures in a row once a week until a try succeeds. A readable calendar is no failure, also when it is still the old one;
  - after a 403 or 429 not for a week, `apply` included;
  - never two tries in one day, counted before the try starts and kept across restarts. Only a new change mark starts one try at once, at most three a day.
- **T10 How it asks.** Five steps as a browser takes them: the first page, asked for with the fixed query `?SubmitAction=wasteDisposalServices` (in the reader's code), which sets the session; the form's hidden fields, which lie in a text of the page's script (`var text = '…'`) and are read as text, never run; the list of the streets of a letter; the address; the calendar. The bounds:
  - `https` with the certificate checked, and only the scheme, host and port of `url`. Every POST goes to `url` itself, never to an address in the page, and no redirect is followed;
  - 30 seconds a step, 2 minutes and 2 MB in all, counted after decompression; a new session each time;
  - pages and calendars are read outside the event loop, in a time that grows only linearly with their size (no backtracking pattern);
  - a `User-Agent` that is the same in every home, does not pretend to be a browser and names neither this system nor the home;
  - the street has to be in the city's list, compared without case, and is sent in the list's spelling and the page's declared encoding;
  - only fields of the known names are sent back, and nothing of a page is shown, stored or logged.
- **T11 What it says.** A success says nothing. A failed try or a calendar not taken is one word in `problem`: `unreachable` (also a wrong certificate or too slow), `refused` (403 or 429), `form_changed` (also a redirect or too large), `street_unknown`, `not_a_calendar`, `bin_missing` or `ends_earlier`. With `form` the first message of T6 comes at 10 days instead of 14. One more message, by T3's hours and order and with an id of its own, comes once when a calendar taken from the form brings unknown entries ahead that the one before did not have: it names their dates and says to add them to `match` or `ignore`.
- **T12 The address, now also in `bins.yaml`.** That file, its applied copy and the copy that is validated have mode 0600 as well. The address goes to the host of `url` and nowhere else. T7 holds for the street, the house number and `url`, which names the city; errors name the step and the kind of failure and quote no exception of the HTTP library, and no unknown field's name inside `form`.

**Acceptance**

- T8: a calendar of the form in which only paper ends 8 days earlier leaves the dates as they were; one that ends 7 days earlier and has a moved date is taken. After a changed street one that ends months earlier is taken, and the next is compared again.
- An old hand file, a newer calendar from the form, `ignore` changed and the form down: the dates stay. So they do at a restart with the old hand file.
- T9 over 400 simulated days with failures, restarts in the middle of a try and a clock that jumps: never two tries a day, about one a month above 14 days, one a day below, also for weeks while the city still gives out the old calendar, one a week after 14 failures, and none for a week after a 403 and a 429, also after `apply`. A changed street starts one try at once and none at the next restart, also when `bins.yaml` was taken out and put back while Home Assistant was down; a changed `time` starts none.
- T10 against an invented server on the test machine: the calendar is taken, the first request has the fixed query, and a street with an umlaut and ß arrives in the list's spelling and the page's encoding. A missing field, a changed script, an unknown street, a redirect to another host, another port and `http`, a page of 10 MB, a small one that unpacks to 10 MB, an endless answer and a wrong certificate each end the try with their word and leave the dates; an address in the page never gets the POST. The test hands the reader its own certificate authority; no option of the home weakens the check. A hostile page and a hostile calendar of 2 MB are each read within a time limit while the event loop goes on.
- A renamed seasonal bin gives one message, the number on "More" and in `cave status`, and no second message at the next fetch.
- Step 1's search for the address, with the form's address too, in every failure above and with a street as a field's name in `form`. Two addresses with the same calendar give the same store but for the mark. The modes are 0600.
- Step 1's tests pass unchanged for a home without `form`, except the one that refuses the field. No demo, test or rehearsal contacts a real form.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** one fetch through the form, and `cave status` a month later.

**Paths:** step 1's, without the dashboard's start view, the wall card and the demo, and with a module for the form's reader and its tests.

### WP80 — A lived-in look during a holiday

**State:** planned on 22 December 2026 and revised the same day after its review; built and merged on 23 December 2026 (#266).

**Waits for:** work package 74 (branch `wp/74-indoor-camera`). It can be built beside 78 and 81. If step 1 of 79 is merged first, its texts go into the table there.

**Goal.** While a holiday is in effect and nobody is home, chosen lamps go on and off in the evening at times that differ from day to day, and are off at a set time at the latest.

**Background.** An automation throws the dice once a minute among its **conditions**: a run whose conditions fail writes no event, state or logbook line, and the operating system seeds the filter `random` at each start (read at the pinned version).

**Deliverables**

- **The key `lived_in`** per lamp in `cave/lamps.yaml`, with its validation.
- **Two generated automations per such lamp,** after those of `dusk` in the same file: `cave_lamp_lived_in_<lamp id>` (B18) and `cave_lamp_lived_in_end_<lamp id>` (B19).
- **The helper** `input_boolean.cave_lived_in_pause` ("Holiday lamps paused") in the package `cave_lamps.yaml`, without `initial`.
- **The dashboard:** with the holiday's card on "More", only while a lamp has the key, a line per lamp (name, from when, until when) and the helper's tile. Nothing elsewhere.
- **The documents:** concept sections 4.5 ("Generated automations"), 5.11 (one bullet), 18.3 (B17 to B22, and B1 and B9, by which only B9 switches a lamp on), 18.4 and 20.3 (C4 and C5); `cameras.md` and `messages.md` (B21); a section of `docs/lamps.md` (below).

**The key**

| Key of `lived_in` | Meaning |
|---|---|
| `minutes_from_sunset` | A whole number from −60 to 180, default 0: from then on the lamp may go on. |
| `off_at` | Required: a time from `18:00` to `23:59`. Off by then at the latest. |

The time between the two is the lamp's **evening**. The validator refuses, naming the field, any other key, and `lived_in`

- without `presence` and `holiday` in the `heating.yaml` it is applied with;
- for a lamp with `off_when_away: false` or in a room with `follows_away: false`, which B3 leaves alone;
- beside a `dusk` whose `off_at` is from 12:00 on and earlier than that of `lived_in` (a fixed minute every evening).

**Rules**

- **B17 When a lamp may go on.** Only while `sensor.cave_holiday` is `holiday` or `warmup`, `binary_sensor.cave_home_occupied` is `off` and the pause is `off`; any other value switches nothing on. The home mode is not read.
- **B18 The dice.** The first automation has a `time_pattern` trigger every minute, the mode `single` and, as the automation's own and not in its actions, these conditions in this order:
  1. one template for B17 with `states()`, so that a missing entity is no log line each minute;
  2. the evening, as `evening_condition()` builds it for `dusk`;
  3. the lamp is `on` or `off`;
  4. the draw, here for an `off_at` of 22:30:

     ```jinja
     {% set left = 22 * 60 + 30 - (now().hour * 60 + now().minute) %}
     {% if is_state('switch.example_lamp', 'on') %}{{ range(90 if left > 40 else left) | random == 0 }}
     {% else %}{{ left > 40 and range(20) | random == 0 }}{% endif %}
     ```

  The action switches a lamp that is `on` off and one that is `off` on. So a lamp goes on some 20 minutes after its evening begins and goes off for good at a random moment of the last 40.
- **B19 The ends.** The second automation switches off a lamp that is `on`, in the mode `parallel`. Its conditions, too, are the automation's own: an `or` with one branch per trigger id. Holiday and presence are read with `states()`. While one is missing, `unavailable` or `unknown`, the edges that still switch off, once, are `off_at`, the pause, and the start after its wait; the holiday's end needs presence `off`, and the repeat every minute a holiday known to be in effect. The holiday is "over" only as `off` or `planned`.

  | Trigger | The lamp goes off if |
  |---|---|
  | `time` at `off_at` | the holiday is not over; or presence is not `on`; or the lamp's `last_changed` is older than the holiday sensor's (on since before the holiday's last change; changed after the review from the presence sensor's, which also caught a lamp switched on by hand shortly before a phone was recognised on an ordinary evening) |
  | `time_pattern`, every minute | the time is from `off_at` to 06:00, the holiday is `holiday` or `warmup` and presence is not `on` |
  | the holiday from `holiday` or `warmup` to `off` or `planned`, `for` 5 seconds | presence is `off` |
  | the pause from `off` to `on` | the holiday is not over and presence is not `on` |
  | the start of Home Assistant | presence is not `on` and it is not the lamp's evening, whatever the holiday says |

  - The 5 seconds: an arrival in the warm-up also ends the holiday (H5), and the entities are written one after the other.
  - At the start alone the check is in the actions, after a wait (at most 5 minutes) until lamp and presence are each `on` or `off`. There "the lamp is on" and "not its evening" are both judged after the wait, not among the automation's own conditions.
  - **An arrival does nothing to a lamp.** One that is off stays off unless B9 switches it on, which it does not in the phase `holiday`.
- **B20 Never on outside the evening,** whatever happens. A plug that comes back on by "restore last" (B2) is switched off by B3 as before.
- **B21 The camera.** A camera may take the change of light for a movement. It is told all the same, and if a lamp with `lived_in` changed in the 60 seconds before the movement, the message
  - ends with "A lamp was switched shortly before." ("Kurz davor wurde eine Lampe geschaltet.") and nothing else about it;
  - has a tag and a `notification_id` of its own, `cave_camera_motion_<camera id>-lamp` (no camera id has a `-`), so that it never replaces a real movement's;
  - does not begin the quiet time (`quiet_for`).

  This is worked out from the event's time and the lamps' `last_changed` in the first action, before `wait_for_arrival`. The generator gives the cameras' automations the lamps of the applied `lamps.yaml`. A movement during the wait is not told by itself, as today (C4).
- **B22 What stays private.** The package sends no other message and logs nothing itself. The repository, a commit and a pull request hold invented examples only, and nothing about when the look is needed or was tried.

**What the guide says**

- **Which lamps:** an LED lamp of a few watts (more than 25 W at the plug is a wrong choice) that no camera sees. Nothing that heats or moves, no halogen lamp, none near a curtain or bedding or that could be knocked over, none with a mains adapter.
- **Summer:** an evening of 40 minutes stays dark, one of 60 on about a third of the days. A late `off_at` helps.
- While the server or the Wi-Fi is down, a lamp stays as it was.
- The trace of a switch is gone after five minutes, since both automations run every minute.
- In an empty home "Good night" and "Everything off" hold only until the next draw; the pause holds.
- **Limits with somebody home:** a restart after the arrival can leave a lamp on past `off_at`; a reload or a failure of `cave_heating`, a phone that is not recognised or a holiday still in effect can switch one off once at `off_at`, a failure and such a phone also once after a start; during a holiday, one goes off every minute from `off_at` to 06:00 while the only phone at home is not recognised. If the phone's tracker fails during the warm-up for longer than its grace time and the plug drops out the same evening, a lamp can stay on until the tracker is back.

**Not part of it:** an evening away without a holiday, the mornings, shutters, a dimmer's brightness.

**Acceptance**

- In a real Home Assistant, over three simulated evenings of a holiday with chosen draws, the lamp goes on and off exactly where B18 says; restarts in the evening, at 02:00 and at 12:00 never light it outside its evening.
- **The dice:** the generated templates, rendered with a fixed seed over 300 evenings of five hours: never switched on in the last 40 minutes, never on at `off_at`; the first and the last switch each vary by more than 20 minutes from the 10th to the 90th percentile; two lamps with the same key share at most 5 % of the minutes in which one switches. An evening of 40 minutes stays dark.
- Every row of B19's table, met and not met, with the lamp on. In particular:
  - the holiday and presence `unavailable`, and missing: a lamp that is off stays off, one that is on goes off at `off_at`;
  - an arrival in the warm-up, whichever of the two entities changes first: the lamp stays on and goes off at `off_at`; with `dusk` as well there is no flicker;
  - an ordinary evening, somebody home, the lamp switched on by hand: it stays on past `off_at` and through the night. With `cave_heating` failed, or a phone that is not known, it goes off once at `off_at`, and switched on again it stays on; a start by day switches it off at most once;
  - the holiday ended from afar with nobody home: off; with somebody home: no lamp changes;
  - the server off from the evening until 10:00 with the lamp on, the holiday still on or over meanwhile: off after the start, also when the plug and the presence sensor come 2 minutes late;
  - a plug that does not answer at `off_at` and is back at 03:00;
  - a switch-off call that fails while the plug stays `on` and available: the lamp goes off a minute later.
- A real movement, and after its quiet time a lamp and a movement 10 seconds later: two messages side by side, the second with the sentence; a movement after it is told too. A lamp that switches only during the wait adds no sentence. A home without cameras gets the same lamps' file.
- A quiet minute writes no state, event or logbook line (counted through the recorder's listener); an evening writes at most 40 state rows for the lamp's switch and its two automations together.
- A file without the key gives, byte for byte, the automations and the dashboard of before. Each refusal of the validator names its field.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the power of each lamp with the key; a holiday set on the dashboard for one evening out (the heating follows it too), then the lamps' history and what the camera reported.

**Paths:**
- **Shared:** `tools/lamps.py`, `cameras.py` beside it, `tools/render_dashboard.py` with the golden files (also 79 and 81; whichever merges second makes them anew), the package `cave_lamps.yaml`, `ops/cave_ops/lamps.py`, the example of `lamps.yaml`, their tests, the documents above, `docs/dashboard-and-notifications.md` and this file.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of every way in which a lamp can go on in an empty home or stay on.

**Decided by the owner on 22 December 2026:** an arrival does nothing to a lamp; it stays on until its `off_at`. No question is open.

### WP82 — The TV

**State:** planned on 22 December 2026; step 1 built, in review; step 2 planned on 23 December 2026, after its gate, and built, in review. Three pull requests, one after the other. A builder reads this head and the block of his step.

**Waits for:** work packages 70, 72, 73 and 76, step 1 of 79 (the table of the dashboard's texts) and step 1 of 81 (the bins' message); step 2 also for step 1; step 3 also for 80, which changes the lamps' rules.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of every way in which the TV can go on or a stranger's text can reach a card, and of what can appear on the screen.

**Decided by the owner on 22 December 2026:** a tile; off with "Good night" and "Everything off"; relaxing music when somebody comes home and a lamp that follows a film, both as options that are off; short messages on the TV while it is on, through an app that he installed himself, knowing that it asks for no password. The music is one long video on YouTube.

**Decided by the owner on 23 December 2026,** for step 2:

- **It is built although the volume cannot be set** (point 4 of its gate): behind his receiver the music starts as loud as the receiver was last set. He knows that drawback.
- **Google may learn when somebody comes home,** because the TV's YouTube starts then. The option is off until a household sets it up, and the guide says what Google can see.
- **The music may be a playlist,** with another song first each time (added while step 2 was built).

**Background.** The TV, here a TCL C727 with Android TV 11, is reached by two of Home Assistant's own integrations on the home network. Read in their sources at the pinned version (`androidtvremote2` 0.3.3, `PyChromecast` 14.1.1), and tried on the real TV:

| | `androidtv_remote`, called **the TV** below | `cast` |
|---|---|---|
| On or off | Right | No measure: it said `off` while the TV showed its own TV app |
| What is playing | Only the app in front | Title, app, `playing` or `paused`, in apps that report it |
| Volume | A level to read, one step up or down | Can be set, unless the device reports a fixed volume |
| Who may control it | Whoever was paired with a code from the screen | Everybody on the home network |

- **On and off are one key.** Home Assistant sends `POWER`, which toggles, as long as its own state says the opposite. Two quick presses of "off" can switch the TV on again.
- **After an off the TV leaves the network,** unless "Screenless Service" is on (step 2's gate): first measured after 20 to 30 seconds, then, with networked standby and quick start on, within 10. Both integrations are then `unavailable`, and wake-on-LAN has no effect. Home Assistant leaves out a call to an unavailable entity without an error.
- **An off can get lost:** one sent while the connection was just being made, after the TV's start, did nothing and gave no error. The entity went `unavailable` and `on` again within the same second.
- **The TV's own volume** read 0.95 of its scale when it was measured. Where the TV itself makes the sound, nothing may be started before the volume is set; behind a receiver that level says nothing (step 2, F10).
- **Through `cast` the server itself would start a video on the internet:** `PyChromecast` sends it to `www.youtube.com/api/lounge`, which Google does not document. Through `androidtv_remote` the server hands the TV a link on the home network and the TV opens it, so this package does that.

**Messages on the TV** need an app of another maker, because neither integration can show a text over a running picture. The owner installed "Notifications for Android TV" himself and tried it: a message stood in the corner for about 12 seconds, over YouTube, without pausing it. Home Assistant's integration for it, `nfandroidtv`, read at the pinned version with `notifications-android-tv` 0.1.5:

- **No password.** The app takes messages from everybody on the network (port 7676, not encrypted). The owner knows this and accepts it.
- **A fixed address.** The integration keeps the address typed in and never looks for the TV again, as `androidtv_remote` does.
- **Its entity does not say whether the TV is on.** Once set up it stays available. Only if Home Assistant starts while the TV is away is it `unavailable`, and the set-up is tried again at growing intervals of up to 10 minutes.
- **A TV that is gone** costs up to 5 seconds for the connection and 5 for the answer, in a worker thread, so Home Assistant itself goes on; the calling run waits, then gets an error, and the library writes one to the log. `nfandroidtv.send_message` turns every failure into that error. `notify.send_message` lets a late answer through as an exception and does not notice a refusal, and the old action `notify.<name>` is deprecated, so neither is used.

**Not part of it either:** switching the TV off when nobody is home, except the music that step 2 itself started (F11), a full remote control, and any history of what was watched.

#### Step 1: the tile, off, and messages

**Goal.** The start view and the wall say whether the TV is on, what is playing and how loud, with play, pause, louder, quieter and off. "Good night" and "Everything off" switch it off. While it is on, it shows for a moment that a machine is done or which bins go out.

**Deliverables**

- **The file** `cave/tv.yaml` in the state directory, optional, a row of the table in `ops/cave_ops/integrations.py`, version 1, each error named by its field: `name`; `tv`, the `media_player` of `androidtv_remote`; `cast`, that of `cast`, optional; `notify`, the `notify` entity of `nfandroidtv`, optional: without it there are no messages on the TV. Refused are any other field, one entity named twice, one of the system's own and one that `heating.yaml` names.
- **The helper** `input_button.cave_tv_off` in a package, and one generated automation, `cave_tv_off`, in a file of its own beside the lamps'. No integration of its own.
- **The messages** (F14), only with `notify`: a second automation in that file, `cave_tv_message`. `script.cave_notify` gets an optional field `tv`, default `false`; it goes along in the event `cave_notify_copy`, which starts the automation when `tv` is `true`. That automation is separate from the phone's, so no failure and no waiting of the TV reaches the script or its caller. The laundry, the bins and the window reminder set the field, in the first call of a message only where they call once per phone. In `cave_heating`, `Message` gets a field `tv`, default `false`, set only where a reminder from contacts (W3, also one asked for with "Remind me in 15 min"), from the detection (W4) or the notice of a guess (W16) is made; `runtime.py` passes it on. The weather warnings set it in work package 83, whatever the order: the script ignores a field it does not know.
- **The parcels** (F15): the automation `cave_tv_parcels` and the helper `input_text.cave_tv_parcels`, generated with `notify` alone, so a new `parcels.yaml` needs no new automation.
- **The tile** (F3, F4). On the heating dashboard a markdown card shows F3's lines, since a tile card shows one entity and the title is on `cast`. Under it, only while the TV is `on`, stands Home Assistant's tile card with the feature `media-player-playback`, with the fixed `controls` `volume_down`, `media_play`, `media_pause` and `volume_up`. The feature's default and the dialog behind a tap have a power key past F1, so neither is used. The wall card's closed list gains the same four services, only on the entity `tv`, and `input_button.press` on the new helper.
- **Two exceptions that hold in every home:** the recorder leaves out the domains `media_player` and `remote` (F5) and `input_text.cave_tv_parcels`, and "Device unavailable" a device with an entity of `cast`, `androidtv_remote` or `nfandroidtv`, unless it has the label "Cave watch". The template finds it through the entity's config entry (`config_entry_id`, then `config_entry_attr` for the `domain`; an entity without a config entry is skipped first, since `config_entry_attr` raises an error on none and would break the whole sensor): `integration_entities` knows only entities loaded since the last start, and after a restart with the TV off there are none. The guide says that this silences every Cast speaker too.
- **The documents:** a concept section at its end with the rules, the file, the helper, the field `tv`, the event and the automations as a contract (also in the contract lists); sections 4.2, 4.4, 4.5, 6 and 10, and B10 in 18.3; section 19 ("a display only; the one message is the TV's, F15") and its P3 ("never the condition of anything but that message"); a guide: the integrations, the code, which entity is which. For the messages it says:
  - the app comes from the TV's own store and needs two permissions there, "Notification access" and "Display over other apps", and perhaps a restart of the TV;
  - whoever is on the home network can write on the screen and read what is sent, so a message there is no proof that it comes from this system, and guests belong in the router's guest Wi-Fi;
  - the TV gets a fixed address in the router. If it has a new one all the same, the messages stop without a word but in the log, while the tile goes on, and another device at the old address would get them: enter the new address with "Reconfigure" on the integration's page.

**Rules**

- **F1 One way to switch off.** The three buttons start the one automation, mode `single` with `max_exceeded: silent`, so that a second press logs no warning. If the TV is `on`, it calls `media_player.turn_off`. Off and on are one key of the TV, so the second key needs proof that `on` is current: the automation waits up to 20 seconds for the TV to report `on` anew and stay so for 5 seconds, and then calls once more only if the state is `on`; never a third time, and 5 seconds of rest follow. A lost off shows `unavailable` for an instant and then `on` anew; an `on` that lasts 20 seconds has a live connection, since the integration's library closes a silent one after 16. (Changed by the review of step 1: a second key 5 seconds after the first could switch a TV on again whose state came late.) A press during the run does nothing.
- **F2 Only a press acts,** as in B12. A TV that is `off` or `unavailable` is left alone, and nothing is made up for later. The lamps keep their own automations (B10), so a TV that fails holds back no lamp.
- **F3 What the tile says.** Only the TV's own state decides between on and off:

  | The TV | The tile |
  |---|---|
  | `on`, and `cast` is `playing`, `paused` or `buffering` | The title and the app |
  | `on` otherwise | The app in front, if the table of names has it, else "On" |
  | `off` | "Off" |
  | `unavailable`, `unknown` or missing | "Off", and under it "Not reachable. Switch it on with its own remote control." |

  Without "Screenless Service" the last line is the normal state after a switch-off. It is no fault: no message, no banner. The guide says what it can hide: a running TV that has lost the Wi-Fi, and a lost pairing. If a reconnect ends in a TLS error, `androidtvremote2` stops trying and Home Assistant asks for a new pairing under Settings.
- **F4 A title is a stranger's text.** It comes from a video's maker, and anybody on the network can cast one. It arrives at run time, so the escaping of names, which the generator does, does not cover it. On the heating dashboard a Jinja macro folds its white space, cuts it at 80 characters and escapes it, for Markdown and HTML; the wall card cuts it and shows it as text. Neither shows a picture: the browser would fetch it from wherever the title or `cast` says.
- **F5 What somebody watches is nobody's business.** No history of either entity is kept, and nothing of it is logged or sent. The automations' last traces hold a state each, as for the lamps (B8).
- **F6 It decides nothing.** The TV never counts as somebody being home, for the heating or anything else. The router may know it as a device too: the guide says never to list that under `presence`.
- **F7 It may fail.** Nothing waits for the TV: not the heating, a lamp, a phone's message, `apply`, an update or the health check.
- **F14 What the TV shows.** Anyone in the room reads it, so the list is closed:
  - **Which:** a machine is done, a machine may have stopped, the bins of the next day, the parcels expected today (F15), an open window (section 5.10: the reminder from a contact with its repeats, W3, or from a thermostat's detection, W4, and the notice of a guess from the room sensor, W16, the only source in a home without contacts; not the message when everybody leaves, W6), and an official weather warning of level 3 or 4 (work package 83; not its advance information). Not the laundry's reminder or overload, and nothing of the garage door, the camera, the heating or the system itself. A new kind is added here first.
  - **When** (F15 has its own rule)**:** only if the TV is `on` at that moment, checked in the actions just before sending, not when the message is queued. Otherwise it is dropped, never shown later; so is one that comes while the `notify` entity is still `unavailable` after a restart.
  - **Beside the phones, never instead.** What is sent to them, and when, does not change.
  - **The text** (F15 has its own) is the phones' own, in the household's language, without buttons: white space folded, `<`, `>` and `&` taken out because the app reads HTML, the title cut at 40 characters and the text at 160, after a whole word and with "…". Some are longer (a stopped machine, a window, a weather warning with several windows); what matters stands at their start.
  - **How:** `nfandroidtv.send_message`, top right, for 12 seconds, teal, not interactive. Once: one call per message, whatever the number of phones, and no second try. The mode is `queued`, so two machines at the same time both show.
- **F15 The parcels expected today** (the owner's wish of 23 December 2026), only with `notify`; without `parcels.yaml` nothing is shown. No phone gets a message for them, since the carriers send their own, so nothing goes through `script.cave_notify`. A third automation, `cave_tv_parcels`, reads `sensor.cave_parcels`.
  - **What:** one message, title "Pakete": "2 Pakete heute: DHL · Hermes 14:00–16:00". A parcel counts if its last expected day (`day_latest`, else `day`) is today, its status is `announced` or `out_for_delivery`, and it is not overdue. One without a day does not count: the sensor does not say when its message came. At most the first ten. Never a shop, a product or a number, which the sensor does not have (P4).
  - **When:** the same check runs when the TV has been `on` for 30 seconds, at any change of `sensor.cave_parcels`, at 07:00, and when the `notify` entity comes back from `unavailable`. It sends only if the TV has been `on` for 30 seconds, `notify` is available, `mailbox` is `ok` and it is between 07:00 and 22:00. The mode is `queued`.
  - **Once:** `input_text.cave_tv_parcels` (`max: 255`, no `initial`) holds the date and, per parcel shown, carrier and window ("2026-12-23|dhl|hermes 14:00-16:00"), never the text. A list of another day counts as empty.
    - If today's list has an entry that the helper lacks, counting equal ones, the helper is written first, then the message is sent. A failed call is not repeated.
    - An entry that is gone is taken out without a message, also while the TV is off, but not while the mailbox is unreachable.
    - Limits: after a crash a message can come twice, and so can a parcel that changes from Amazon to its carrier.

**Acceptance**

- The tests use a stand-in that behaves as measured: `POWER` toggles, the state follows 2 seconds later, and both entities are `unavailable` 10 seconds after an off. The tests of the buttons also run with 5 seconds, with a change from `on` straight to `unavailable`, and with a TV that stays `off` and reachable. For a message the stand-in accepts only the fields and options in `nfandroidtv/services.yaml` of the installed Home Assistant, read as a file. No test loads the three integrations, so nothing joins `uv.lock`.
- Each button alone, all three within a second, one pressed ten times in 2 seconds: exactly one `POWER`, and the TV is off, also when the state follows only after 4 seconds. A first `POWER` that is lost, with the entity `unavailable` for an instant: exactly two, and the TV is off. All of them lost: two and no more. With the TV off, unavailable or missing, and at a start, a reload and a restored helper: none.
- Every row of F3 on both cards, in both languages. A title with `<img src=…>`, `![](…)`, a link, a template, quotes, line breaks and 5,000 characters is shown as text and cut, and the browser requests nothing because of it.
- A TV that changes between `off` and `unavailable` every minute for a night gives no message, no banner and no recorder row.
- Home Assistant restarted while the TV is off, so that `androidtv_remote` cannot be set up, and left so for three days: no message, no banner, `cave status` healthy, an update not held up, and the tile as in F3.
- Each message of F14 with the TV `on`: one call with that text, in both languages, with no phone, one and two; with the TV `off`, `unavailable` or missing: none, also not when it goes on a minute later. The reminder of an open window, its repeat, the one from a detection and the notice of a guess are shown; the message to those who leave and a reminder shown again after a restart (W7) are not. Every other message of the system gives none: a test goes through all callers of `script.cave_notify`. Two messages queued and the TV switched off during the first: the second is not sent.
- With a TV that answers after 10 seconds, refuses, or raises an error, and with the `notify` entity missing: the phones get their message at the same moment and with the same content as without a TV, and the next message is shown.
- F15, the TV going on in the morning of a day with two parcels: one message, 30 seconds later; off and on again, and a restart of Home Assistant with the TV on: none. The TV on since 06:30: one at 07:00. A window that arrives at noon: one, with the TV off at its next start. The day after, with a new parcel: one.
- F15, none: no parcel today, one late, in a shop or out for delivery without a day, the mailbox unreachable, 23:00, no `parcels.yaml`, the language changed, two equal DHL of which one is delivered. One: DHL delivered and later another DHL; twelve parcels, and the helper is written; `notify` back five minutes after the TV went on. The call fails: no repeat. No phone ever gets anything.
- A machine whose name has markup, line breaks and 200 characters is shown cut and without markup.
- A test fails on any service in `cave_tv_off` but `media_player.turn_off`, in `cave_tv_message` but `nfandroidtv.send_message`, in `cave_tv_parcels` but that and `input_text.set_value` on its helper, on one of the wall card outside its list, and on any use of the file's entities by the heating, the garage door, the cooling or the lamps.
- A home without `tv.yaml` has no tile, no automation and unchanged golden files, and a press of the helper changes nothing. One without `notify` has no `cave_tv_message`, and each phone gets what it got.
- Both dashboards in the real browser at phone and tablet size; the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): on and off seen on the tile; each button; play, pause and volume in each app he uses, also with a soundbar; after a night off, the tile says "On" again without a new pairing; a message seen in the corner, also in an app with a film; the hand-made automation for the dryer deleted, or its message comes twice; and what `cast` calls each app and whether it says `playing` and `paused`, which step 3 needs.

**Paths:**
- **Own:** the module `tv` in `tools/` and in `ops/cave_ops/`, the helper's package, their tests, a guide under `docs/`.
- **Shared:** `ops/cave_ops/integrations.py` and `paths.py`; `window_reminder.py` and `runtime.py` of `cave_heating` with their tests (and section 5.10, W8: it also shows on the TV); `tools/render_dashboard.py` with its table of texts and golden files; the wall card; `homeassistant/configuration.yaml` (the recorder, the card's version); `homeassistant/packages/cave_notifications.yaml`; the modules of `cave_laundry` and `cave_bins` that call the script; `sim/demo/`; `tests/docs/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `CLAUDE.md` and this file.

#### Step 2: music when somebody comes home

**Waits for:** step 1, merged. One pull request, about half of step 1: some 250 lines of code, 500 of tests, and the documents.

**Implementer:** Sonnet 5.6, medium; the hard part is F8 to F11 as one automation, not the file. **Reviewer:** Opus 5.6, medium, with a read of every way in which the TV can go on, of every way in which "came home" can be wrong, and of where the video or an arrival leaves a trace.

**Goal.** When the home was empty and somebody comes home within the hours set, the TV goes on and plays one long video on YouTube, if the household set it up and switched it on.

**The gate,** measured on the real TV. Points 1 to 3 passed on 23 December 2026, point 4 failed, and the owner decided to build it all the same (head).

| Point | Result |
|---|---|
| 1. The TV can be woken | **Passed.** With Networked standby, Quick Start and "Screenless Service" on, and after one full shutdown, it was off for 12 hours and stayed `off`, apart from an instant of `unavailable`. `remote.turn_on` then gave the picture, `on` after 3 seconds. Four more rounds of off and on: `off` after 2.0 to 2.1 seconds, `on` after 1.7 to 3.5. Five out of five. It comes up in the app or input it was in last. Without "Screenless Service" it failed on 22 December 2026. |
| 2. The link plays | **Passed.** `vnd.youtube://<video>`: YouTube in front after 0.6 seconds, `cast` `playing` after 5.2. The form `https://www.youtube.com/watch?v=…` opened a window of the system and played nothing. |
| 3. Nothing stands in the way | **Passed.** At the first start after the night the music came at once: no "Who's watching?", no advertisement seen. Neither can be promised. |
| 4. The volume can be set before anything plays | **Failed here.** The sound goes through a receiver that is not on the network. `volume_down` on the TV and `volume_set` on `cast` (also while `cast` is `off`) change the level that Home Assistant reads, at once, but not what is heard; only the receiver's own remote control does. `volume_set` on the TV's entity is refused. |

**Measured on 23 December 2026,** which the builder's plan asked for first:

- **The app in front after a wake,** five wakes: once the TV's own app, unchanged for the 40 seconds watched; four times YouTube, unchanged for the 6 to 10 seconds watched. It never changed by itself. F10 reads the app 2 seconds after `on`, since the library names it in a message of its own.
- **The title that `cast` shows** stayed the same for 24 minutes of one long video, then changed when the next video began. It is empty for about 1 second after playing starts, so it is read a few seconds later (F11 reads it within 15 seconds of the link and again a minute after it).
- **A TV that was switched off while YouTube played** wakes in YouTube, and YouTube goes on with the last video by itself: `playing` on `cast` 1 to 2 seconds after `on`, before any link is sent. So for a few seconds the last video can be heard, at the receiver's (or the TV's) level. In consequence an app already in front and `playing` after the system's own wake is no hand; a configured `volume` is set as soon as the TV is `on` and `cast` answers; the end by F11 recognises the music by what was read after the link.

**A playlist, measured on the TV the same day:** `vnd.youtube://www.youtube.com/watch?v=<video>&list=<playlist>`, sent as the link is, starts that video at once, and "next" on `cast` then plays the next song of the list, so the list is loaded. The playlist must be public or unlisted. `cast` gives the title, the artist and the length, but no id of what plays. A list without a video was not tried and is not used.

- **The keys:** `welcome` takes `video` alone, or `playlist` (the id only) with `starts`, 1 to 50 videos of that list. Each run draws one at random; the one of the last run cannot be left out without a new store, so it can come twice in a row. `video` with `playlist`, `starts` without `playlist` and the reverse are refused.
- **The end:** the title changes with every song, so the music cannot be told from something a person chose. No time ends it, and `minutes` is refused. The home becoming away still does, but only if YouTube has stayed in front since the link was sent; the run waits for that for a day at most. So the music plays until somebody switches it off, everybody leaves, or the TV stops by itself.
- **Unchanged:** one key, the hours, once a day, F8 to F10, the traces, and no id in a log or message.

**Settled here, and the owner can overrule it:** the music ends after two hours at the latest and when the home becomes empty (F11); once a day (F9); the limit that remains in F8; the keys hidden behind a receiver.

**What it costs:** more standby power; no figure for the C727 was found, and TCL gives the later [C735](https://support-downloads.tcl.com/file/Manual/Product+Information+Sheet/01BTMKY5243S5WXDESEZFL6XKHL7UUMWKH/Fiche_1138052.pdf) 2.0 W in networked standby and 0.5 W otherwise.

**Deliverables**

- **Two optional keys of `tv.yaml`,** still version 1:
  - `receiver`, `true` or `false` (default): the sound goes through a device that the TV cannot turn up or down. With `true` "louder" and "quieter" are gone from the tile, the wall and the neon card, since they would do nothing. It is worth its few lines: a key without effect looks like a fault, and the file has to say who sets the volume anyway;
  - `welcome`, a mapping that needs `cast`, and `presence` in `heating.yaml`:

    | Key | Meaning |
    |---|---|
    | `video` | Required: the 11 characters (`A` to `Z`, `a` to `z`, `0` to `9`, `-`, `_`) that name a YouTube video, in quotes. No address: the generator writes `vnd.youtube://` before it, so the file can open nothing else on the TV. |
    | `from`, `until` | Required, `HH:MM`, from `12:00` to `22:00`, `until` after `from`. No default. |
    | `volume` | From 1 to 100, percent of the TV's own scale. Required without `receiver: true`, refused with it. |
    | `minutes` | Optional, from 15 to 360, default 120: the longest it plays (F11). |

- **The switch** `input_boolean.cave_tv_welcome`, "Music when coming home" ("Musik beim Heimkommen"), in the package `cave_tv.yaml`, without `initial`: off the first time, then as left. Its tile is on "More", only with `welcome`.
- **The automation** `cave_tv_welcome` in the TV's file, `single`, `max_exceeded: silent`, with a fixed alias, since the recorder leaves it out by its entity ID, and `stored_traces: 0`. `tools/tv.py` gets what it needs of `heating.yaml` (`presence`, `holiday`, the guest switches) and the lamps of B3. The conditions of F8 and F9 are the automation's own, not in its actions, so that an arrival that starts nothing leaves no event and does not count as the day's one.
- **The documents:** concept section 23 (F8 to F12, the keys, the switch, the automation; "Nothing switches the TV on" and F2 change) with 4.5, 6, 10 (beside "no vendor cloud is involved") and 11; `docs/tv.md`, `docs/dashboard-and-notifications.md`. The guide says, before it names the switch:
  - **how loud:** with `receiver: true` the music starts as loud as the receiver was last set, and this system can neither know nor change that. So turn it down before leaving, or do not use the option. A TV that makes the sound itself gets `volume`. In both cases the app or input that the TV was in last is heard for the first seconds;
  - **what Google sees** (F12);
  - **the TV's three settings,** the full shutdown, and the test: off for a night, then on from Home Assistant;
  - **what coming home cannot tell** (F8), to list the phone of everybody who lives there, and that after "Leaving now" the home stays `away` until "Back home", so no music comes;
  - **how to try it:** "Run actions" in the automation's menu skips the conditions and starts it at once. That counts as the day's one;
  - **going back:** a release from before this step refuses a `tv.yaml` with one of the new keys, by name, and changes nothing. Take them out and run `./cave apply` before you install an older release by hand. An update that fails and goes back needs none of this: the release before it already read the same file.

**Not part of it:** a key "On" on a dashboard. The way of F10 is the only one that switches the TV on.

**Rules**

- **F8 What coming home is.** The arrival of B9: `binary_sensor.cave_home_occupied` from `off` to `on`. A second person, a start, a reload and a return from `unavailable` are none. The TV makes noise, so all of this must hold too, or nothing happens:
  - **Somebody is seen.** An entity of `presence` itself says home, read as the heating reads it. A tracker that is unavailable for longer than its grace counts as home for the heating, and would otherwise start music in an empty home.
  - **The home was empty for an hour:** the sensor had been `off` for 60 minutes (`last_changed` of the trigger's old state). With the default away delay the last phone was gone for an hour and a half, so a phone that lost the Wi-Fi for less, or a router that restarted, starts nothing. Nor does an arrival in the first hour after a start of Home Assistant or a reload of `cave_heating`.
  - **Nobody was there without a phone:** no lamp that B3 switches off has been on for more than 15 minutes (less can be the person who just came in); in a holiday's warm-up, a lamp with `lived_in` says nothing, since the look (B17) may have left it on; every guest switch, derived as the plan card's is (a room's `schedule` that is an `input_boolean`), is `off`; "Good night" was not pressed since 12:00.

  **What remains:** a listed phone that was off or out of the Wi-Fi for longer than that, while its owner sat at home without a lamp on, looks like an arrival. Nothing this system measures tells the two apart. F9 bounds it to the hours, a TV that is `off`, and once a day.
- **F9 It starts only if,** at that moment, and is not made up for later:
  - the switch is on and the time is from `from` to `until`;
  - the TV is `off`: not `on`, because somebody uses it, and not `unavailable`, as at the mains;
  - the home mode is `auto` or `off` and, with `holiday`, `sensor.cave_holiday` is not `holiday`, as B9 has it. An arrival in the warm-up counts;
  - none of F1's three buttons was pressed in the last minute, since F1 may still be proving its off;
  - it has not run today, by its own `last_triggered`, which survives a restart. A second arrival on the same day is more often a phone than a wish for the same music.

  In F8 and F9 an entity that is `unavailable`, `unknown` or missing starts nothing, with two exceptions: a button that was never pressed is `unknown` and counts as not pressed, and a lamp counts only while it is `on`.
- **F10 On, proof, volume, link.** Each step once, and no message when one fails:
  1. **On:** `media_player.turn_on` on `tv`, and up to 20 seconds for `on`. On is the same toggle key as off, so there is never a second one, and 20 seconds are longer than the 16 after which the integration's library closes a silent connection: no key arrives later.
  2. **Proof:** the TV stays `on` for 5 seconds without a break, and no other app comes in front than the one that stood 2 seconds after `on` (the library names the app after `on`; a change from an empty or missing app counts for nothing). A change is somebody's hand: the run ends and leaves the TV alone.
  3. **Volume,** only with `volume`: `media_player.volume_set` on `cast`, and up to 10 seconds until the level that `tv` reports is at most 2 percent above it. If it is not, the TV is switched off again (as in F11) and nothing plays. With `receiver: true` nothing is set and nothing is claimed.
  4. **The link,** only if in the same moment the TV is `on`, the switch is on and none of F1's buttons was pressed since the run began: `media_player.play_media` on `tv` with the type `url`. It is the library's call that was measured as `remote.turn_on` with `activity`, but it never presses the key, so `tv.yaml` needs no `remote` entity.

  **Off wins over a start.** Once the TV is `on`, F1 switches it off and the run ends. Before that F1 finds no TV that is `on` and does nothing; so the run remembers the press, and when `on` comes it presses `input_button.cave_tv_off` once, instead of steps 2 to 4.

  **What is left:** somebody who presses the TV's own key in the same 2 to 4 seconds, before Home Assistant knows of it, can end with a TV that is off. One more press puts it right.
- **F11 What ends the music.** One tap: "Switch off", pause, "Everything off", "Good night" or the TV's own remote control. Nothing starts it again that day. Otherwise the run waits for the first of two, and then presses `input_button.cave_tv_off`, so that F1 stays the one way to switch off:
  - the home becomes away, by the three edges of B3;
  - `minutes` are over.

  It does so **only if the music is still what plays:** the TV `on`, YouTube in front, `cast` `playing`, `paused` or `buffering`, and its title the music's: the first one after the link that differs from the one before it, or the one that stands 15 seconds after the link (only this one where no title stood before the link), and in both cases the same one a minute after the link. Otherwise the run ends without a key: in every doubt the TV stays on. Anything else is somebody's choice and is left alone; so is a TV whose title could not be read then or cannot be now. The switch turned off ends no music. A restart of Home Assistant, or an `apply` that changes this automation, ends the run: the music goes on until somebody ends it.
- **F12 Who learns of it.**
  - **Google:** the TV opens YouTube with the account on it, so Google learns when the music starts, which is when somebody comes home. The server sends the link to the TV only, needs no internet for it (R1) and tells nobody else.
  - **This server:** when somebody comes home is recorded already (`binary_sensor.cave_home_occupied`). The recorder and the nightly thinning leave out the new automation, as they do F15's, and it keeps no trace. The calls stay in the `call_service` rows, as F5 says of every action, here with the video. The guide says so.
  - **The video** stands only in `cave/tv.yaml`, its applied copy, the automations made from them, those rows and the backups. An error names the field and never quotes the value, also when it is a whole address.

**What changes in step 1's rules and tests**

- **F1 stays the one way to switch off,** and the only automation that calls `turn_off`. The test that lists each automation's services gets a row, with each service on its one entity: `media_player.turn_on` and `media_player.play_media` on `tv`, `input_button.press` on `input_button.cave_tv_off`, and only with `volume` `media_player.volume_set` on `cast`. `turn_on` and `play_media` stand in no other automation, once each.
- **The stand-in TV,** which today fails at any `turn_on`, does so still without `welcome`; with it `POWER` toggles there too, and the state follows after 1.7 to 3.5 seconds.
- **The dashboards' check stays as strict:** no action switches a media player or remote on. Only the new switch's tile is added, and with `receiver: true` the tile's controls are `media_play` and `media_pause`.
- **F6 stays.** The music follows who is home; who is home never follows the TV. The test that no heating, garage door, cooling, lamp or camera names it is unchanged.

**Acceptance**

- With the real `cave_heating`, in fake time: the home empty for two hours, then an arrival within the hours: one `turn_on`, then one link, 5 seconds or more after `on`, and with `volume` the level set and read between the two. A TV at 0.95 gets no link before the level is down.
- **No call at all** for each condition of F8 and F9 broken alone, each of their entities `unavailable`, `unknown` and missing in turn (with the two exceptions of F9, which do start it), a minute before `from` and after `until`, and a second person coming home. None for a phone gone for 10, 45 and 80 minutes, a router that restarts, a tracker unavailable for two hours, and a start and a reload with somebody and with nobody at home. A phone gone for three hours: none with a lamp on for 20 minutes, one start without. This last one is F8's known limit, and the test says so.
- A second arrival on the same day, also after a restart and an `apply`: none. An arrival outside the hours and one within them on the same day: one. The next day: one.
- **Between the call and the link:** the TV never comes `on`; comes after 25 seconds; goes `off` or `unavailable` during the proof; shows another app; was switched on by hand just before; the level cannot be read, is not taken, or `cast` is away; the switch is turned off; `turn_on` raises an error: no link, never a second key, and a TV of another hand is left as it is.
- Each of the three buttons at every half second from the arrival to 10 seconds after the link: the TV ends off and stays off, and no link follows the press.
- F11: the home empty and "Leaving now" after half an hour: off. `minutes` over: off. Before either, another app, another video, a TV switched off and on by hand, `cast` unavailable or without a title: left alone. Off is always F1's: exactly one `POWER`.
- The validator refuses, each by its field: an address in place of the id, 10 and 12 characters, a number without quotes; an hour outside the bounds, `until` not after `from`; `volume` missing, with `receiver: true`, 0 and 101; `minutes` 14 and 361; `welcome` without `cast` or `presence`; any other key. `presence` taken out of `heating.yaml` later is refused by the next `apply` in the same way.
- No output, error, log or trace holds the video, also when a call fails. The new automation leaves no row and no `automation_triggered` event, started or not.
- `receiver: true` alone takes the two keys from the three views, in both languages, and changes nothing else.
- A file without the new keys gives step 1's automations and dashboards byte for byte, and step 1's validator refuses each new key by its name.
- A test goes through the repository: the only video in it is `example-id_`, which cannot be a real one, since the last of the 11 characters of a real id is never `_`. No text says that an hour in an example is anybody's.
- "More" with the switch in the real browser at phone and tablet size; the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): once by "Run actions", with the receiver off before: does the TV wake it, and how loud is it; one real arrival; "Good night" during a start; the end after `minutes`.

**Paths:** step 1's module, package, guide and tests; `tools/render_dashboard.py` with its table of texts and golden files; `cave-tv-card.js`; `homeassistant/configuration.yaml` (the recorder, the card's version); `homeassistant/packages/cave_history.yaml`; `docs/concept.md`, `docs/dashboard-and-notifications.md` and this file.

#### Step 3: a lamp follows the film

**Waits for:** step 1's checklist, which has to show that `cast` says `playing` and `paused` in the apps meant. It does not need step 2.

**Goal.** A lamp goes off when a film starts, and on again at a pause or the end.

**Deliverables:** the optional field `film_lamp` with `lamp` (an id of `lamps.yaml`, which the validator gets beside the file) and `apps` (at least one name, as `cast` shows it); the automation `cave_tv_film_lamp`; a rule in concept section 18.3 that points here, and B1, since one more rule switches a lamp on; the guide.

**Rule F13.** When `cast` becomes `playing` in one of the `apps` while the TV and the lamp are `on`, the lamp goes off. The same run then waits for the first of these:

| First comes | The lamp |
|---|---|
| `cast` is `paused`, `idle` or `off` for 3 seconds, or the TV goes `off` | On again, if somebody is home as B9 has it |
| Anything else changes the lamp; "Good night" or "Everything off"; the home becomes away; the `off_at` of the lamp's `dusk` | Is left alone |
| `cast` or the TV is `unavailable` for 3 seconds; 5 hours | Stays off |

A lamp that was off when the film began is never switched on. A restart or a reload ends the run, and the lamp stays off. The music of step 2 is no film: F13 does nothing in the first two minutes after `cave_tv_welcome` was triggered, or it would darken the home just when somebody comes in.

**Acceptance**

- Every row of F13; a pause of one second, buffering, and play and pause ten times in a minute; the next video of a list; an app that is not named; a lamp that was off; step 2's music starting with YouTube among the `apps`: the lamp stays on.
- "Good night" during a film: the TV and the lamp are off and stay off, whichever is slower.
- A file without the field changes nothing, byte for byte. The pipeline and the server rehearsal are green.

**The owner's checklist:** one film with a pause, in each app named.

**Paths:** step 1's module and guide, `ops/cave_ops/integrations.py`, `docs/concept.md`, `docs/lamps.md` and this file.

### WP83 — Official weather warnings

**State:** built, in review. Planned on 22 December 2026 and revised the same day after its review. One pull request.

**Waits for:** work packages 72 (the pattern of the integration), 73 (the messages' language) and 76 (`sensor.cave_open_windows`).

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the region can escape.

**Decided on 22 December 2026:** the warnings of the German weather service (DWD) on phone and dashboard, with a hint for this home; no frost warning for a cold room indoors; level 3 and 4 may send at night; slippery roads of level 1 only on the dashboard; no second message when a window is opened later.

**Goal.** Before severe weather one message says what comes, when, and which window to close. The dashboard shows every warning.

**Background.** The source is Home Assistant's own `dwd_weather_warnings` with the municipality's warn cell ID. Every 15 minutes the DWD learns that ID and the home's public IP address. A device tracker instead would send the phone's exact position and is refused (U10). Its source at 2026.12.2 with `dwdwfsapi` 1.2.0, to be checked again by the builder:

- Two sensors, current and advance. Their attributes hold `last_update` and per warning the event code, level, start, end and German texts.
- "Current" holds every firm warning, also tomorrow's; "advance" the advance information on possible severe weather.
- No message ID, no reference to an earlier warning and no mark of a cancellation or a test is passed on.
- By the DWD's profile a cancellation is a message whose end equals its start; whether the service lists them is not known.
- A failed request makes both sensors unavailable. A warning without an end (by the profile only coast, sea and lake ones) makes its sensor fail: it keeps its old state and looks available.
- The region is in the entry's title, the device's name, the entity IDs, the attributes and the integration's diagnostics download.

**Deliverables**

- **The file** `cave/dwd.yaml` in the state directory, a row of the table in `ops/cave_ops/integrations.py`, version 1. Its one key is optional: `recipients`, as the airing reminder's; without it the helper's one phone. Levels and hours are constants.
- **The integration** `cave_dwd`, built as `cave_parcels` is, reading and decision in pure modules. It finds the DWD's sensors through the entity registry.
- **The entity** `sensor.cave_weather_warnings`: the highest level of the firm warnings in force or ahead, 0 for none. Attributes: `warnings` (`kind`, `level`, `advance`, `start`, `end`, `text`), not recorded; `service` (`ok`, `unreachable`, `missing`) and `as_of` (U7).
- **The actions** `cave_dwd.reload` and `cave_dwd.test`, for administrators. `test` (`kind`, `level`, `advance`) sends such a warning's message at once, with the windows as they are, "Test" in the title and an id of its own.
- **The dashboard:** on the start view and as a chip on the wall one line per kind ("Storm, level 3, today 18:00 to 23:00") for advance information, level 2 and above, and level 1 of `ice` and `heat`; under `storm`, `thunderstorm` and `rain` the open windows, live. "More" shows all warnings with the DWD's text and "Source: Deutscher Wetterdienst", as its licence (CC BY 4.0) asks.
- **`script.cave_notify_clear`** gets the optional field `notify_service`, so that a message ends on every recipient's phone.
- **The recorder** leaves out `sensor.dwd_current` and `sensor.dwd_advance` (the guide's names), which change at every poll.
- **A pin for `dwdwfsapi`,** as for the other client libraries, for the tests.
- **The documents:** a new concept section at the end, a contract (also in the contract lists); R1's internet uses; sections 4.2, 4.4, 4.5, 6 and 10; the page of all messages; a guide: the DWD's integration with an invented example ID, names without the place for its entry, device and entities, and never to share its diagnostics download.

**Rules: which warnings count**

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

**Rules: from a warning to a message**

- **U3 The event.** Only warnings that reach their kind's level in U1 take part. Those of one kind are one event if they overlap or lie at most 6 hours apart, 24 hours for `heat` and `frost`. A stored event (U6) takes part in this with its times. Per event the system knows the level it has sent: none, advance, or 1 to 4, in this order.
- **U4 What is due.** Of an event's warnings that have not ended, those above the sent level are new. The message gives the highest level among them, their earliest start and their latest end; if the highest level begins later than the rest, also from when. It is due 6 hours before that earliest start, or at once if that has passed: a day ahead a hint about windows is worth nothing. Advance information counts as the level "advance", is due at once, and is new only while nothing was sent for the event. So an update, a split or a lower level sends nothing.
- **U5 The night** is from 22:00 to 07:00. From 21:00 on, every firm warning that falls due before 07:00 is sent. In the night U4 looks at warnings of level 3 and 4 only, and sends them when they fall due. Everything else, and all advance information, waits until 07:00 and is sent if it has not ended.
- **U6 The end and the store.** When a message is sent, the event is stored: kind, sent level, start and last known end. Each good read brings the end up to date. When it has passed, or two good reads in a row hold no warning of the event, the message is removed from phone and interface, without a new one. The stored event stays until the hours of U3 have passed after its last known end, also after a cancellation. It is written before the message is sent, so a stop between the two never repeats it. A kind has one id and tag, so a newer message replaces the older.
- **U7 Without the service.** A good read is one that brings a newer `last_update` from both sensors; `as_of` is the older of the two.
  - Until the next good read the known warnings are shown, sent and ended by the system's own clock.
  - After 3 hours the state is unknown, unless a known firm warning still holds, and the dashboard says since when nothing is known, never "no warnings". No message says so.
  - After a restart nothing is judged before Home Assistant has finished starting and a good read came. Until then the state is unknown, and only the ends of sent messages are acted on, from the store.

**Example,** a storm; the tests replay it:

| When | The DWD says | What happens |
|---|---|---|
| Monday 10:00 | Advance: Tuesday 12:00 to 23:00 | Sent at once |
| Tuesday 05:30 | Level 1 from 08:00 to 14:00, level 2 from 14:00 to 20:00 | Level 1 takes no part. Level 2 is due at 08:00 |
| 08:00 | | Sent: level 2, 14:00 to 20:00, with the open windows |
| 10:00 | Level 2 now from 13:00 to 23:00 | Only the dashboard changes |
| 16:00 | Also level 3, Wednesday 04:00 to 06:00 | 5 hours after the first: the same event. Due at 22:00 |
| 21:00 | | Sent: level 3, 04:00 to 06:00 |
| Wednesday 02:10 | Level 4 instead of 3 | Sent at once |
| 06:00 | Nothing more | The message is removed; the event is kept until 12:00 |
| 09:00 | Level 2 from 10:00 to 12:00 | Same event, lower level: only the dashboard |

**Rules: what is said**

- **U8 The message,** from the tables of work package 73 in both languages: kind, level in words, times in local time, and one hint. "Storm, severe weather, today 18:00 to 23:00. Close the window in Room A. A window in Room B may be open."
  - For `storm`, `thunderstorm` and `rain` the hint names the windows open when it is sent: "close" for a contact, "may be open" for a detection or a guess. With none it says that no open window is known, never that all are closed; without the entity, to check them.
  - The others have a fixed hint, such as shut windows and blinds by day for `heat`.
  - The first call of a firm warning's message of level 3 or 4 sets `tv: true` (rule F14 of work package 82); level 2 and below and advance information do not. `cave_dwd.test` does the same.
  - It holds no text of the DWD and no place, because it passes the phone makers' push services and lies on a locked screen. It is sent, home or away, without saying which.
- **U9 The DWD's text** is shown on "More" only, in German and marked as such: folded to one line, cut at 500 characters, and escaped so that no Markdown, HTML, link or template in it works.
- **U10 A wrong set-up** is a repair issue that names no region: no DWD entry or more than one, one with a device tracker or a name instead of an ID, a disabled sensor. `service` is then `missing` and nothing is read. Sensors under other names than the guide's are read, but raise one too.
- **U11 It only tells.** It calls `script.cave_notify` and `script.cave_notify_clear` and nothing else, and nothing that switches reads it.
- **U12 The region stays on the server,** in Home Assistant's own entry. Except for what the DWD's text itself says in `text`, it is in no file, store, log line, message, repair issue, attribute or diagnostics of `cave_dwd`, and in no output of `cave`.

**Limits, stated in the guide.** A warning arrives up to 15 minutes late, and the phone's silent mode still holds: this does not replace a warning app. Advance information sends nothing once a firm message of the event was sent, even if it is of a higher level.

**Acceptance.** All with invented warnings and an invented region; no test, demo or rehearsal contacts the DWD.

- Through the real integration, with answers in the service's format: every code of U1, an unknown one, and every level, firm and in advance, give the right line and message or none. A test code, a cancellation and an "AUFHEBUNG" that lies ahead give none, and the good warning beside each is shown.
- On the pure reader: an unreadable start or end and a level outside 1 to 4. Through the real integration, a missing end leads to U7, not to old data that looks fresh.
- The example, step by step. Besides: levels 3, 2, 3 give one message, 2, 3, 4 three; a split into two and back and a cancellation issued again none; five hot days one; two storms 7 hours apart two; at 23:30 a new level 2 for 01:00 waits and is dropped if it ended before 07:00; at 02:00 a new level 3 for 20:00 is sent at 14:00. The days of the clock change are right.
- The call has `tv: true` for a firm level 3 and 4, once with two phones, and not for level 2, for heat of level 1 or for advance information.
- Each case of U8's windows gives its sentence in both languages. A window opened after the message sends nothing and appears on the dashboard.
- A text of 10,000 characters with Markdown, HTML, a link and Jinja is cut and plain in the real browser.
- The service away for an hour, a day and during a warning: no message about it, never a false 0, nothing sent twice on its return. After a restart without it a sent message still ends on time.
- Each case of U10 gives its repair issue until corrected. A restart, a reload and a stop after storing repeat nothing. The end clears both of two phones, also when one fails.
- `cave_dwd.test` works for every kind and changes neither store nor entity. Any call but U11's two fails a test.
- A search for the region, planted in the DWD's entry, names and attributes but in no text, finds it in no place of U12, logs at debug level.
- A home without `dwd.yaml` has no entity, no chip and unchanged golden files, also with the DWD's integration set up.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): the set-up by the guide; `cave_dwd.test` with a window open; the first real warning compared with the DWD's page; whether a heat warning arrives in the first hot spell; after a year, the number of messages for thunderstorms and gusts of level 2.

**Paths:**
- **Own:** `cave_dwd` below `custom_components/`, its tests, the module `dwd` in `ops/cave_ops/`, a guide under `docs/`.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and `versioncheck.py` in `ops/cave_ops/`; `compose.yaml`; `pyproject.toml`, `uv.lock`, `.github/dependabot.yml`; `homeassistant/configuration.yaml`; `homeassistant/packages/cave_notifications.yaml`; the copies of `stored.py`, `texts.py` and `language.py` with their tests; `tools/render_dashboard.py` with its golden files; the wall card; `tests/docs/`; `CLAUDE.md`, the concept, the page of all messages, `docs/dashboard-and-notifications.md`, `docs/operations.md` and this file.
- From step 1 of work package 79 on, new dashboard texts go into its table.

### WP95 — Pollen

**State:** built, in review. Planned on 23 December 2026 and revised the same day after its review; the owner's go-ahead was given on 23 December 2026. One pull request. No hurry: the season often begins in January or February ([DWD](https://www.dwd.de/DE/leistungen/gefahrenindizespollen/gefahrenindexpollen.html)).

**Waits for:** work packages 83 (`cave_dwd`, which this extends), 71 and 87 (the two messages that gain a line) and 79 (the table of texts).

**Beside work package 94** (dry air), planned the same day. The two do not need each other. Work package 94 leaves the airing reminder and the summer hints alone; the second one built rebases, and what both touch is named under Paths.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the region and the chosen kinds can escape, and of what a bad answer from outside can do to the warnings beside it.

**Goal.** The dashboard shows today's and tomorrow's pollen load for the kinds the file names. The message "Airing" and the evening summer hint gain one short line on a day with a high load. If the file asks for it, one message in the morning says so.

**Background, read at the source on 23 December 2026**

- **The file.** The DWD publishes its pollen index as open data: [`s31fg.json`](https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json), 16 kB, one file for all of Germany, with its [description](https://opendata.dwd.de/climate_environment/health/alerts/Beschreibung_pollen_s31fg.pdf) (28 April 2025). No key, no account.
- **What is in it.** `last_update` and `next_update` (`"2026-12-23 11:00 Uhr"`), a legend, and `content`: 27 regions, each with `region_id`, `partregion_id` and `Pollen`. Eight kinds (`Hasel`, `Erle`, `Esche`, `Birke`, `Graeser`, `Roggen`, `Beifuss`, `Ambrosia`) with `today`, `tomorrow` and `dayafter_to`.
- **The scale** is seven texts: `0`, `0-1`, `1`, `1-2`, `2`, `2-3`, `3`, from no load to a high one. `-1` is a missing value. How many grains each level means differs by kind ([table](https://www.dwd.de/DE/leistungen/gefahrenindizespollen/erklaerungen.html)).
- **It changes once a day, about 11:00.** So in the morning the newest file is yesterday's, and its `today` is *yesterday*. A reader that takes the words as they stand is a day behind every morning (U14).
- **Regions.** A region with parts has its number in `partregion_id`. Two have none (20 and 50): their `partregion_id` is -1 and `region_id` counts.
- **Terms.** [CC BY 4.0 with a source note](https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise.html); for an extract ["Quelle: Deutscher Wetterdienst"](https://www.dwd.de/DE/service/rechtliche_hinweise/vorlagen_quellenangabe.html).
- **Home Assistant 2026.12.2 has no integration for it** (read in the installed package): `dwd_weather_warnings` reads warnings only. `accuweather`, `tomorrowio` and `iqvia` know pollen, but they are not the DWD's index.
- **Not known:** whether the file is also renewed at weekends (the description says "daily"), and how `-1` is used in practice. On the day it was read every value was `0`. U14 and U15 hold for any of these.

**Which advice is sound**

| Question | What the sources say | Here |
|---|---|---|
| At which hour to air | They disagree. The [Bundesinstitut für Öffentliche Gesundheit](https://www.klima-mensch-gesundheit.de/allergie-und-allergieschutz/tipps-fuer-menschen-mit-pollenallergie/) says in town in the morning, in the country in the evening. Measured in Berlin, mugwort peaks in the morning and grasses in the evening, at both sites; birch is high from 8 to 24 o'clock ([Allergieinformationsdienst](https://www.allergieinformationsdienst.de/krankheitsbilder/heuschnupfen/praevention), [the study](https://link.springer.com/article/10.1007/s40629-017-0012-4)) | No hour is named, and no message is moved |
| How to air | They agree: short, not tilted for long (both pages above; [measured for birch](https://pubmed.ncbi.nlm.nih.gov/27748969/) in one building in one spring) | This is what "Airing" says already. The line adds to shut the windows fully afterwards |

**Decided: `cave_dwd` is extended,** not a new integration. The service, its guide, the recipients and the source note are there, and `dwd.yaml` takes one optional block. Fetching is new to `cave_dwd`, so it gets a task and a store of its own (U13).

**Deliverables**

- **Two pure modules** in `cave_dwd`: `pollen.py` (an answer becomes values by date; what is shown; when a message is due) and `pollen_source.py` (the one request, with bounds in the manner of `form.py` of `cave_bins`), and `pollen_runtime.py`, which joins them to Home Assistant.
- **The entity** `sensor.cave_pollen`, only with the block. State: the highest level of the chosen kinds today as a number from 0 to 3 in half steps, unknown by U15. Attributes: `today` and `tomorrow`, each a list of `kind` and `level` (a number, or null when not known), the highest first, those not known last, ties in the order of `kinds`, both not recorded; `high_today` (U17); `service` (U16); `as_of`, the date of the DWD's file. A reload that drops the block removes the entity.
- **The action** `cave_dwd.test` takes `pollen` as a `kind`: the morning message with the level "high", with "Test" in the title and the id `cave_dwd_test`. It ignores `level` and `advance` and works without `message: true`. Without the block it is refused.
- **The dashboard.** Start view: one card, today and tomorrow by kind, without kinds at 0; hidden while every chosen kind is known to be 0 on both days. "More": every chosen kind for both days, the file's date and "Source: Deutscher Wetterdienst".
- **In `cave_heating`** a small module `pollen_line.py`, which reads `sensor.cave_pollen` at the moment a message is made and gives the line of U18, or nothing.
- **The documents:** concept 22.5 (the block and the entity, a contract), a new subsection 22.7 with the rules below, one sentence each in 5.14 (A7) and 5.15 (E3), and R1's internet uses; the guide `docs/weather-warnings.md`; the page of all messages; `docs/dashboard-and-notifications.md`; the README of `cave_heating`.
  - **Three sentences that become untrue** and say from now on which region they mean: U12 in 22.6 ("in no file, store ..."), the bullet on the weather warnings in section 10 ("The region stays in Home Assistant's own DWD entry") and in the guide "The system itself puts no place into its files". U12 is about the warn cell, U21 about the pollen region.
  - **`docs/operations.md`,** "Going back to an older release": `pollen` in `dwd.yaml` joins the keys to remove first.

**Configuration.** `cave/dwd.yaml`, still version 1:

```yaml
version: 1
pollen:
  # The first number that can be entered, an example. The guide has the whole list.
  region: 11
  # An example too: the first two kinds of the list.
  kinds: [hazel, alder]
```

| Key | Meaning | Refused, with the field's name and never its value |
|---|---|---|
| `pollen` | Optional; without it nothing of this exists | Not a mapping; an unknown field in it |
| `pollen.region` | Required: the number of the region, or of its part where it has parts | Missing, not a whole number, not in the table of the DWD's numbers. For a region with parts: "has parts: enter the number of the part" |
| `pollen.kinds` | Required: 1 to 8 of `hazel`, `alder`, `ash`, `birch`, `grasses`, `rye`, `mugwort`, `ragweed` | Missing, empty, an unknown kind (by its index), one twice |
| `pollen.from_level` | From which level a day counts as high: 1, 1.5, 2, 2.5 (default) or 3 | Anything else, also `true`, which Python takes for 1 |
| `pollen.message` | `true`: the morning message. Default `false` | Not `true` or `false` |

The message goes to the file's `recipients`. Hours are constants.

**Rules,** numbered on from section 22 of the concept

- **U13 The request.** One address, a constant, by HTTPS, without a redirect, with a generic client name and no cookie. At most 30 seconds and 256 KiB; `Accept-Encoding: identity` is sent, because aiohttp asks for gzip by itself, and an answer with a `Content-Encoding` is refused unread. (`form.py` accepts gzip; this differs.)
  - It asks only after Home Assistant has started, and at most once an hour while the file it holds is not the newest: from 11:10 that is the one dated today, before that yesterday's. On a normal day that is one request, also with a restart.
  - The DWD learns the home's IP address, and neither the region nor the kinds, because everybody fetches the same file.
  - It runs as a background task, cancelled on unload. Its store is read before `release()` (`stored.py`), and a failure in setting pollen up costs pollen only. Nothing in it can delay, stop or change a weather warning.
  - **The store** `.storage/cave_dwd.pollen` holds the file's date, the values of every region and kind of the table as numbers, the date of the last morning message and whether it still stands. So it says neither which region nor which kinds are chosen, and a changed `region` or `kinds` is right at once, without a request. The date alone allows no more than a guess.
- **U14 Values belong to a date,** never to the word "today". `today` of a file is the date in its `last_update`, `tomorrow` the day after, `dayafter_to` the one after that. So before 11:00 today's value is yesterday's `tomorrow`. The entity moves on at local midnight. An old file loses its days one by one, and a file dated ahead has no value for today until that date. A file older than the one held is not taken, unless the one held lies ahead of the clock.
- **U15 Not known is not none.** `-1`, a missing kind and any text outside the seven are not known, for that kind and day only. The state is the highest known level; it is unknown when no chosen kind is known, or when those known are 0 and another is not. Nothing says "no pollen" then.
- **U16 A bad answer changes nothing that is known.** No connection, a wrong status or a time-out is `unreachable`. Too large, compressed, no JSON (`ValueError`, `RecursionError`), another shape or no readable date is `changed`. The values held stay and run out by U14; the next request is an hour later.
  - An answer that only lacks regions is taken, so that the store does not depend on the choice. The missing ones are not known, and `service` is `changed` while the chosen one is among them.
  - `service` is `ok` otherwise, also when the file is old, which `as_of` tells. It is null while there is neither a file nor an ended request.
  - No repair issue and no message: "More" says it, and the log has one line per change of the word, without the region, the kinds, or anything of the answer. No text of the answer is ever shown, stored or logged; the system uses its own words.
- **U17 A high day** is one on which a chosen kind is known to reach `from_level` today.
- **U18 The line in two messages of `cave_heating`.** On a high day
  - "Airing" ends with "Pollen load today: medium to high. Shut the windows fully afterwards."
  - the evening hint "open the windows" ends with "Pollen load today: medium to high." and gives no advice, because short airing would contradict it.

  No other message changes. Without the entity, a known state or a high day there is no line, and no word about that. A failure in reading it costs the line, never the message.
- **U19 Pollen holds nothing back.** "Mould risk", "High humidity", "Airing" and the summer hints are judged, sent and timed as without this package, and a room's level, target or mode never depends on it. A damp wall is aired on a high day too.
- **U20 The morning message,** only with `message: true`: on a high day at 07:00, or at the first moment until 10:00 at which that is known. "Pollen load today: medium to high. The dashboard shows which kinds."
  - At most one a day, by the local date, which is stored before it is sent. A new file at 11:00 sends nothing.
  - Its id and tag are `cave_dwd_pollen`. It is removed from phone and interface when the day is over, also after a restart and when `message` was set to `false` meanwhile. When the block is taken out, one already sent stays until it is dismissed.
  - It is sent home or away without saying which, and never asks for the TV.
- **U21 What nobody else is told.** The region is in the owner's file and its applied copy, and so in the backups; it is in no entity, attribute, store, log line, message, error, repair issue, diagnostics or output of `cave`, and not in the generated dashboard. The chosen kinds may say something about a person. So no message names one, since a message passes the phone makers' push services and lies on a locked screen. They stand on the dashboard only, which everybody with a login can open; the wall dashboards show nothing of pollen, but their buttons lead to the settings, and from there the dashboard can be reached. The guide says so.

**Texts**

| English | German |
|---|---|
| hazel, alder, ash, birch | Hasel, Erle, Esche, Birke |
| grasses, rye, mugwort, ragweed | Gräser, Roggen, Beifuß, Ambrosia |
| none, none to low, low, low to medium | keine, keine bis gering, gering, gering bis mittel |
| medium, medium to high, high | mittel, mittel bis hoch, hoch |
| Pollen today: birch high, ash not known. Tomorrow: birch medium. | Pollen heute: Birke hoch, Esche nicht bekannt. Morgen: Birke mittel. |
| Pollen: not known. | Pollen: nicht bekannt. |
| Pollen: not known. The last forecast is of 3 March. | Pollen: nicht bekannt. Die letzte Vorhersage ist vom 3. März. |
| Pollen load today: high. Shut the windows fully afterwards. | Pollenbelastung heute: hoch. Schließe die Fenster danach ganz. |
| Pollen load today: high. The dashboard shows which kinds. | Pollenbelastung heute: hoch. Welche Arten, zeigt das Dashboard. |
| Pollen; Test: pollen (the message's title) | Pollen; Test: Pollen |
| The DWD's pollen forecast cannot be reached. ("More", `unreachable`) | Die Pollenvorhersage des DWD ist nicht erreichbar. |
| The DWD's pollen forecast cannot be read. ("More", `changed`) | Die Pollenvorhersage des DWD ist nicht lesbar. |

**Acceptance.** All with invented values and region 11; the fetch is tested against a local server. No test, demo or rehearsal contacts the DWD, and the demo has no `pollen` block.

- **The day before 11:00:** a file dated yesterday with 0, 3 and 1 gives 3 today and 1 tomorrow; after the new file its own values. The same file two days and three days later; one dated tomorrow; the nights of the clock change and of the new year.
- All seven texts, `-1`, `4`, `""`, a number and a missing kind, each beside a good one; the state and the order of the kinds in each case of U15.
- Every number of the DWD's list is taken, 20 and 50 among them; 10, 120, -1, 13, `"11"` and `true` are refused, and so is `from_level: true`. Each refusal of the table names its field and holds no value.
- Answers of 257 KiB, compressed, endless and slow, with a redirect, status 404 and 500, HTML, cut JSON, JSON nested 100,000 deep, a list for a mapping: each gives its word of U16, keeps the values, and leaves a warning that is due at that moment sent on time. A file without the chosen region, and one without another. `service` before the first request, after a restart with a stored file and with an old file.
- **Another region:** `region` and `kinds` changed by `reload` with the DWD down give the new region's values at once and never the old one's. The store's bytes are the same for two homes with different regions and kinds and no morning message.
- A damaged pollen store, and an exception while pollen is set up: the warnings load and send. An unload during a slow request ends it at once.
- The number of requests over three simulated days: normal, with a restart, with the service down, and with a file that stays old. None before Home Assistant has started.
- The line of U18 in both languages just below, at and above `from_level`; with the sensor missing, unavailable, unknown and with broken attributes the two messages are letter for letter as today. "Mould risk", "High humidity" and all moments of sending are the same on a high day as on one without pollen.
- The morning message: at 07:00; the value first known at 09:59 and at 10:01; a restart and a reload before and after it; a new file at 11:00; two recipients, one of which fails; removed after midnight, also when the system was off then. With `message: false` nothing is sent, and one that stands is still removed. The test action without `message: true`.
- The start view and "More" in both languages and in the real browser, with nothing in the air, with an unknown kind, with no file at all and with each word of `service`. The generated files of the wall and of the neon look are the same with the block as without it. Text planted in the answer's names and legend appears nowhere.
- A search for the region's number (another one of the list, planted for this test) and its name finds neither in any place U21 excludes, with logs at debug level; the kinds are in no message or log.
- A home without the block has no entity, no request and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): enter the region from the guide's list and the kinds; `./cave apply`; `cave_dwd.test` with `kind: pollen`; on the first day with pollen compare the dashboard with the DWD's page, once before 11:00 and once after; after some weeks, whether `from_level` fits.

**Risks**

- **It is a forecast for a large region,** not a measurement at the window. The guide says so, and that it is no medical advice.
- **The DWD changes the file.** Then the state becomes unknown within three days and "More" says so; the warnings go on.
- **Going back to an older release** with `pollen` in `dwd.yaml`: that release refuses the whole file, and with it the warnings. So the block is removed first and `./cave apply` run; `docs/operations.md` says so.
- **The file is for its owner only** (decided on 23 December 2026, after the plan): `apply` gives `dwd.yaml`, its applied copy and the copy that is validated mode 0600, as `bins.yaml` has it, and tightens a readable copy of an earlier release. A file of another user than its directory keeps its mode, and `apply` names the `chown` to run, so that no run as root locks the service user out; the applied copy that root writes belongs to the directory's owner. The region is coarse, a part of a federal state, but it stands there with the kinds. Accepted: the backups hold it.
- **A new kind or region number** needs a release, because both are tables in the code. That is the price of a check that tells a typing error at once.

**Not part of it:** anything on the wall; an hour to air, or moving a message (the sources disagree); measured pollen counts; other countries; a history or a season's calendar; anything on the TV; a switch for the message; pollen without the weather warnings (question 3).

**Rough size:** small to medium: about 450 lines of code in `cave_dwd`, 50 in `cave_heating`, 70 in the dashboard's generator, and about twice that in tests.

**Paths**
- **Own:** `pollen.py`, `pollen_source.py` and `pollen_runtime.py` in `custom_components/cave_dwd/`, `pollen_line.py` in `custom_components/cave_heating/`, and their tests.
- **Shared in `cave_dwd`:** `__init__.py`, `const.py`, `schema.py`, `sensor.py`, `services.py`, `services.yaml`, `texts.py`, `manifest.json` (`iot_class`) and `translations/`. `runtime.py`, `events.py` and `reader.py` keep their rules.
- **Shared in `cave_heating`:** `airing.py` and `summer_hints.py` (one field with the finished line in each `Inputs`, added at the end of the message), `builtin_features.py` (fills that field) and `texts.py` (new entries in a block of their own).
- **Shared elsewhere:** `tools/render_dashboard.py` with its table of texts and golden files; `tests/docs/` with `contracts.py`; the documents above, `docs/operations.md` among them, and this file.
- **Also touched by work package 94:** `builtin_features.py`, `texts.py`, the generator with its texts and golden files, `tests/docs/contracts.py` and the documents. It leaves `airing.py` and `summer_hints.py` alone. Neither package changes what the other adds.

**Open questions for the owner** (the builder takes the recommendations)

1. May the message name the kinds? *Recommended: no. They pass the push services and stand on the locked screen; the dashboard has them.*
2. From which level is a day high? *Recommended: "medium to high" (2.5). At 2 many more days count.*
3. Should pollen also work in a home without the weather warnings? *Recommended: not now. The DWD's warnings integration has to be set up as today, or its repair issue stays.*
4. Is the pollen line wanted in the evening hint too? *Recommended: yes, as a fact without advice.*
5. Morning message at 07:00? *Recommended: yes; it is off until the file asks for it.*

### WP84 — The month in numbers

**State:** planned on 22 December 2026 and revised the same day after its review; both steps built, in review. Two pull requests. Step 1 goes first: part of what it keeps is lost every day until it runs.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who reads every comparison of two periods.

**Decided by the owner on 22 December 2026:** a dashboard of the month, with an entry of its own in the sidebar, against the month before and the same month a year earlier; the runs of each machine too; no summary, no message, no mail.

**Background: what exists and what is lost**

| Figure | Where it is today | Kept |
|---|---|---|
| Heat demand, temperature, humidity, outdoor temperature | Hourly statistics of the sensors | For good |
| kWh and euros of the devices in `costs.yaml` and the cooling, the allocators' units | The costs' own storage (K10) | For good |
| **Runs of a machine** | The history of its sensor | **Lost** after 90 days |
| **Days with a mould risk** | `sensor.cave_<room>_mould_risk`, a word, so without statistics | **Lost** after 90 days, after 30 with work package 78 |
| **Openings from a contact or a thermostat** | The history of their entities | **Lost** after 90 days |
| **Openings guessed from the room sensor** | Attribute `rooms` of `sensor.cave_open_windows`, not recorded | **Lost** at once |
| **Hours not known, and when the system was not running** | The insights' last 21 days | **Lost** after that |

The last row spoils the good ones too: at a start Home Assistant compiles the statistics it missed from the last value before the stop, so an outage looks like a steady temperature (read in 2026.12.2; its statistics job, run over a gap, does so).

#### Step 1: the book of days

**Waits for:** work packages 76 (`sensor.cave_open_windows`) and 77 (the euros of a run). Not for 78.

**Goal.** The system keeps what nothing else keeps. Nothing is shown yet.

**Deliverables**

- **The book**, a store of its own of `cave_heating` (`.storage/cave_heating.days`), kept while `insights:` is configured, with its rules as a pure module. The insights count two more figures for it: the mould risk and the openings.
- **The runs**, a store of its own of `cave_laundry` (`.storage/cave_laundry.runs`).
- **The documents:** concept sections 5.8 and 17.3 (the rules), 17.4 (the store, a contract) and 11 (what is kept for how long).

**Rules**

- **Y1 One entry per completed local day,** with the time the system was running, and per room: the time it called for heat; the openings by source (`contact`, `guess`, `detection`) and, from contacts, the time open; the time the mould risk was `high`, and whether M7's condition (high for `high_for` without a break) held at any moment. Each with its time known, as in I4; without `mould:` the risk is missing, not zero. Watched rooms and `other_rooms` are in it too.
- **Y2 An opening** is a change from closed to open of the source that decides for the room in `sensor.cave_open_windows`. It counts on its first day. One that begins within 5 minutes of the last closing continues it, and so does a window still open after its source was silent or Home Assistant stopped. In a `guess_shared` group a guess that begins while another room of the group has one, or within `guess_shared_hold` after it, is the same opening and not counted again (W16a).
- **Y3 Written once a day,** and made whole at every start with the days that the insights still keep and the book lacks. From days before the book began it takes only the heat demand and the time running; windows and mould begin with it. A day in the book never changes and is never deleted, also when its room leaves the file.
- **Y4 Compact.** One line of numbers per day and room, and a room's last name once. Home Assistant's store writer indents: measured with it, a year of 15 rooms is 340 KB so, and 1.4 MB with named fields.
- **Y5 Only calendar days.** With a shortened `insights_day` (the demo) nothing is written.
- **Y6 Every run that ended,** done or stopped, once: the machine, the moment it finished, which gives its local day and tells it from every other run, minutes, kWh and euros, each of the last two missing where not known. The last run, which `cave_laundry` stores anyway, is added at a start if it is missing. Never deleted.
- **Y7 Quiet.** No entity, no message, no row in the recorder. The openings tell when somebody was home, so the diagnostics download leaves the book out.

**Acceptance**

- Simulated days with every source, a stop over midnight, a crash, the 23 and the 25 hour day and the turn of the year give the entries expected by hand; a figure of which nothing is known is missing, not zero.
- A door that swings for 4 minutes is one opening; a contact unavailable while open and a restart with an open window add none; a guess that W5 keeps silent counts; one that starts in two rooms of a group counts once, and again after the hold.
- A shower of 40 minutes marks no mould day; a risk from 23:00 to 01:30 marks the second day.
- The write at a day's end fails: the next start adds the day, once. An unreadable book or list of runs is set aside and reported as every store is (`stored.py`), and all else goes on.
- A run over midnight belongs to the day it finished; one shorter than `min_run` is none; a restart, also one between a run's end and its write, neither loses nor doubles it.
- A year of 15 rooms in Home Assistant's store is at most 500 KB.
- The release before starts with the new files beside it, and the way back up fills in the heat demand. The weekly summary and all entities are unchanged.
- `make check`, the pipeline and the server rehearsal are green.

**Paths:** `insights.py`, `builtin_features.py`, `runtime.py`, `diagnostics.py` and a new module in `custom_components/cave_heating/`; `runtime.py` and a new module in `custom_components/cave_laundry/`; both READMEs and tests; `docs/concept.md`, this file. (78 changes the heating's `runtime.py` too; whichever merges second rebases.)

#### Step 2: the dashboard

**Waits for:** step 1, issue #253 (the pattern of a third generated dashboard) and step 1 of work package 79 (the table of texts).

**Goal.** One page shows a month, how it differs from another one, and what it does not know.

**One card of our own, fed by three services.** Home Assistant's cards cannot do it: their date selection needs the `energy` integration, which this system leaves out, and none shows a second month or an outage. The arithmetic is in Python; the card only draws.

**Deliverables**

- **Three services** that change nothing, return an answer and are open to every user, as `cave_costs.calculate` is: `cave_heating.month` (weather, heat demand, climate, mould, windows), `cave_costs.month` (heating units and euros, devices, cooling) and `cave_laundry.month` (runs), each with `month: "2026-11"`. Each answers for the month and the two it is compared with: per figure the value, the days counted, and the difference or why there is none.
- **The card** `cave-month-card.js`, in the look of the wall card, for a phone first: the month with arrows to earlier ones, a switch to the year before once there is data for it, and the parts
  - weather: mean, lowest and highest outdoor temperature, degree-days;
  - heating: hours of heat demand, all rooms and each; units and euros with their kind; a bar per day, the outdoor temperature as a line, unknown days hatched;
  - rooms: temperature and humidity (mean, lowest, highest), days with a mould risk;
  - windows: how often per room, and how long where a contact tells;
  - measured devices, dearest first, and the cooling;
  - machines: runs, with their kWh and euros. A part of its own, since nothing links a machine to a device of `costs.yaml`.

  A part without a source is not there. A tap on a room opens its page; a link leads to "Costs".
- **The dashboard** `/cave-month`, generated as `month.yaml` by the pattern of #253, a panel view with an entry in the sidebar. Every home has the entry; without `insights:` the page says what is missing.
- **Its title** is "Trends", fixed in `configuration.yaml`; it reads in both languages.
- **The documents:** concept sections 5.2, 15.9 and 17.4 (the services) and 4.5 (the third file), all contracts; 5.8, 6, 10 (what the card may call); `docs/dashboard-and-notifications.md` with what each comparison can and cannot say, and that a new sensor needs the old one's entity ID to keep its past.
- **The demo** gets a book and runs of three invented months, relative to today.

**Rules**

- **Y8 Which days.** Months and days are the home's local ones. A month that is over counts whole. The running month counts up to yesterday, and the others stop at the same day of the month, or at their last; the card names both ranges. On the 1st the card opens the month before.
- **Y9 A day counts** for a figure when three quarters of it are known, as S1 has it. For temperature and humidity the system must have been running that long by the book, and the sensor have statistics for as many hours; the card says that before the book began an outage cannot be seen. An energy counter goes on during an outage and K8 books it afterwards, so all its days count, but a range with a held hour has no difference. Runs count from the day their store began. Heat demand comes from the book, not from the statistics, which do not know the hours missing.
- **Y10 Nothing is filled in.** A sum holds what was measured and is never scaled up. Beside a figure with days missing stands "26 of 30 days". Missing days are counted from the calendar, not from the book's entries, which a day in which the system did not run does not have. A missing day is "not known", never "the system was off".
- **Y11 Differences are per day.** Compared is the mean per counted day, so that a month of 28 days, or one with a gap, is not "less". There is a difference only when both sides have at least 7 counted days and three quarters of their range. Amounts differ in percent, but not against zero, and the card says "per day" at each percentage; temperature and humidity in °C and points, as the difference of the two values shown. Runs and days with a mould risk show the numbers alone. A sum of several rooms or devices is compared only when the same ones, counted for the same days, make up both sides.
- **Y12 Weather explains and corrects nothing.** Degree-days are the sum of 20 °C minus the day's mean over the days whose mean is below 15 °C (VDI 3807, as in 15.4). They stand beside the heating ("18 % more degree-days") and adjust none of its figures: hours of heat demand are no energy (I4), and estimated units are themselves made from the outdoor temperature.
- **Y13 The costs view stays right.** `cave_costs.month` calls the functions behind the costs' entities (`figure`, the days of K7, `period_sums`), so a month that is over shows the figure of "last month" to the cent. A month without readings at its edges, and the running one, are the sum of K7's days, *estimated*. Every euro has its kind and its reservation (K2), a difference has the weaker kind, and raw units are never compared with rated ones.
- **Y14 Windows say what their source can.** How often from every source, how long only from a contact. Rooms with different sources are not added up. A `guess_shared` group is one line with all its names, since the guess cannot tell whose window it was.
- **Y15 Light on the server.** An answer reads the hourly statistics of its three ranges and no others, one query at a time; the costs and the laundry answer from their own storage. A month before the first data or after the running one is refused.
- **Y16 Two languages.** The services return numbers, days, names and words of a fixed list; the costs' reservations come from their `texts.py` (N14). The card has a text for each word in both languages and takes its language as the wall card does (N12).

**Not part of it:** bills, a forecast, the calculator, a year's view, an export, targets, "good" and "bad" colours, and any message.

**Acceptance**

- Invented months, each difference worked out by hand: February against January; the running month on the 1st, 2nd and 31st; both clock changes; a leap year; the turn of the year; a gap of 10 days; the first month of all; a room added, taken out and renamed. A constant 1 kWh a day gives no difference in any pair.
- An outage of 20 hours within one day, compiled by the real recorder, takes its day out of the temperatures, and the statistics' steady line is in no mean.
- For a month that is over, every euro and kWh equals the matching "last month" entity, with a bill, a price, a rough scale, no price and a held hour.
- With two years of invented hourly statistics, an answer reads only the rows of its three ranges and sensors (counted).
- A user who is no administrator gets the answer. The card's test allows these three services, navigation below `/cave-heating`, and nothing else; every name is escaped.
- In a real browser at 360 pixels and at the tablet's size, in both languages: no word cut off, no scrolling sideways, a month without data, a service that fails. Pictures are in the pull request.
- Without `insights:` the note; without `costs.yaml` or `laundry.yaml` the page without that part. An update from the release before, a rollback and a restore on a new machine have the page, or the placeholder until `apply`, never an error.
- `make check`, the pipeline, the server rehearsal and the ARM64 run, where they start, are green.

**The owner's checklist** (results stay private): the last month against the costs view; the month on the phone after the 1st.

**Paths:**
- **Own:** `cave-month-card.js` in `homeassistant/www/`, a pure module for the month in each of `cave_heating`, `cave_costs` and `cave_laundry` below `custom_components/`, their tests.
- **Shared:** `services.py`, `services.yaml` and `runtime.py` of the three integrations; the heating's `manifest.json` (`recorder` in `after_dependencies`); `homeassistant/configuration.yaml` (the card and the dashboard); `tools/render_dashboard.py`, its table of texts and golden files; in `ops/cave_ops/` what #253 touches (`dashboard.py`, `paths.py`, `state.py`, and in `commands/` `_update_dashboard.py`, `init.py`, `apply.py`, `demo.py`), with its tests; `tests/tools/test_cards.py`, `tests/e2e/`, `tests/server/`; `sim/demo/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, the READMEs and this file.

### WP85 — The neon look of the wall dashboard

**State:** built on 23 December 2026, in review. The owner approved the design that day. One pull request.

**Waits for:** work package 70 (the wall card), and what its branch is built on (72, 74 and 76, which changed the wall card).

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a security read of the card and its check.

**Goal.** A second wall dashboard that shows and switches exactly what the first one does, drawn like the screen of a terminal: dark, red, yellow and cyan, cut corners, a narrow font. The first one does not change.

**Deliverables**

- **The card** `cave-neon-card.js` in `homeassistant/www/`: a subclass of the wall card, which it takes from the page's registry of custom elements.
- **The font** Rajdhani in three weights (Medium, SemiBold, Bold) in a directory `fonts/` beside it, with its licence (SIL Open Font License 1.1, `OFL.txt`).
- **The dashboard** `cave-neon`, title "Neon", with an entry in the sidebar, its file `neon.yaml` generated beside `wall.yaml` (`Look` in `tools/render_dashboard.py`). `init` and the demo write a placeholder; `apply` and the update make it, and the record in `dashboard.json` gets the key `neon`.
- **The documents:** concept sections 4.5 (contract: the address and the file), 4.2, 6 and 10; `docs/dashboard-and-notifications.md` with how a tablet opens it; `ops/README.md`.

**Rules**

- **D1 It draws, it does not act.** What may be switched, the service call, the taps, the dial's knob and the navigation stay the wall card's. The neon card neither names, overrides nor calls them, and `tests/tools/card_check.py` refuses it if it does.
- **D2 One configuration.** `neon.yaml` is `wall.yaml` but for the card's type, the title and the path. A later change of the wall card's content reaches both. With a plan, work package 86 adds the key `tabs` and a second view.
- **D3 Nothing from outside.** The font comes from Home Assistant itself (`/local/cave/fonts/`). If it does not load, the usual font is used and all still works.
- **D4 Calm.** Nothing moves for good: only short changes under half a second, and none for a user who asked his device for less motion. A state is never told by colour alone.
- **D5 The first look stays as it is.** `cave-wall`, its file and its place outside the sidebar do not change. If the wall card has to be split so that the look can take over a part of it, it draws the same as before.

**Acceptance**

- For every golden home the two dashboards differ only as in D2.
- The check refuses a neon card with a service call, a changed list, an own tap, a method with a computed name, an address outside `/local/cave/fonts/` or a second use of `document`, each tried.
- In a real browser, in both languages, at the tablet's size and on a phone: every room, lamp, dial and banner that the wall shows; no word cut off; the same calls for the same taps; a font that fails to load. Pictures of the invented home are in the pull request.
- An update from the release before, a rollback and a restore have the page or its placeholder, never an error, and Home Assistant serves the card and the fonts with the checkout's bytes (`tests/server/cards.sh`).
- `make check`, the pipeline and the server rehearsal are green, and the ARM64 run where it starts.

**Paths:**
- **Own:** `cave-neon-card.js` and `fonts/` in `homeassistant/www/`, the golden files `neon.yaml`.
- **Shared:** `homeassistant/configuration.yaml`, `tools/render_dashboard.py`; in `ops/cave_ops/` `dashboard.py`, `paths.py`, `state.py` and in `commands/` `_update_dashboard.py`, `apply.py`, `init.py`, `demo.py`; `tests/tools/`, `tests/ops/`, `tests/e2e/`, `tests/server/`; the comment in `compose.yaml`; the documents above and this file.

**Open questions for the owner:** none.

### WP86 — The floor plan in the neon look

**State:** built on 23 December 2026, in review. One pull request.

**Waits for:** work package 85 and issue #253, which generates the plan as a dashboard of its own.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a security read of the two cards and their check.

**Goal.** The floor plan in the same terminal style, one tap away from the rooms: the neon dashboard gets two tabs, "Rooms" and "Plan".

**Background.** The plan card (`cave-plan-card.js`) draws the floors from its configuration, which `plan_card` in `tools/render_dashboard.py` makes from the applied `plan.yaml`. On a touch screen the wall card covers Home Assistant's header (`_full`), so the header's own tabs cannot be seen there and the cards have to show the tabs themselves. Both cards go only to paths below `/cave-heating` (`_go` and its pattern `PATH`).

**Deliverables**

- **The card** `cave-neon-plan-card.js`, a subclass of the plan card in a file of its own. It uses the font that the neon card registers; every resource is loaded on every dashboard.
- **A second view** in `neon.yaml`, path `plan`, a panel with that card and the configuration of `plan_card`. The first view keeps its path `neon`.
- **The tabs** on both views of the neon dashboard, in the user's language, with the present one marked. The base cards hold their place (D7), the neon cards only style them.
- **The documents:** concept sections 4.5 (the new path), 6 and 10 (where the cards may go); `docs/dashboard-and-notifications.md`.

**Rules**

- **D6 D1 to D4 hold for this card too.** Its closed list stays the plan card's: `homeassistant.toggle` on the plan's lamps and guest-mode switches, nothing else. The check gets a list of what is the plan card's alone (`_may`, `_call`, `_go`, `_listen`, `_more`, `setConfig`, `hass`). `LOOK` becomes a table: look, its base card, the names that are the base's alone. `_full`, `_size` and the listeners stay the base's.
- **D7 A tab is a button with `data-go`,** as the gear on the wall is, so the base cards' own tap handlers and `_go` do the navigation and the neon cards still do not act. Each base card gets an empty place for the tabs and fills it only from an optional key `tabs` (a list of name key and path). `render_dashboard.py` writes that key only into `neon.yaml` and only with a plan. It is the one further difference that D2 allows, and only the two neon card types accept it in `ALLOWED_CARD_OPTIONS`.
- **D8 `PATH` takes two more addresses,** written out: `/cave-neon/neon` and `/cave-neon/plan`, beside everything below `/cave-heating`. The pattern changes in both base cards, and `card_check.py`, which holds it to the letter, with them. It opens nothing new: both are pages of the system that every user may open, and no configuration of the plain dashboards names them.
- **D9 The same screen.** On a touch device the plan covers the header as the rooms do, beside a docked sidebar, and scrolls inside if it is higher than the screen. In a browser with a mouse the header stays. The plan card takes over the wall's `_full` and `_size`, used only where `tabs` is set.
- **D10 No plan, no tab.** Without a `plan.yaml`, or with one of version 1, `neon.yaml` is as work package 85 makes it: no second view, no `tabs` key and so no tab. The note about a missing or old file stays on the plain dashboards.
- **D11 The plan must stay readable.** Rooms are lines and faint fills; the warmth of a room keeps its scale and its number. A lamp that is on, a machine that runs and an entity that cannot be reached differ by more than colour.

**Acceptance**

- The plan's configuration in `neon.yaml` equals the one on the heating dashboard but for the type, `grid_options` and `tabs`, in every golden home with a plan.
- In a real browser on a touch tablet and with a mouse: from "Rooms" to "Plan" and back; no other address is reached, tried with a changed configuration; a tap on a room opens its page; a lamp and the guest mode switch with the plain card's calls; a long press opens the details. A person, a machine in each state, a room without values and an unavailable lamp are shown.
- The checks of D1 fail for this card too when one of its names is used. The plain wall and plan look and act as before (pictures compared). Without `tabs` nothing of the new code runs.
- One, two and six floors, and a phone 360 pixels wide: no word cut off, no scrolling sideways. Pictures of the invented plan are in the pull request.
- A home without a plan has the `neon.yaml` of before, byte for byte.
- `make check`, the pipeline and the server rehearsal are green.

**Paths:**
- **Own:** `cave-neon-plan-card.js` in `homeassistant/www/`.
- **Shared:** the three other cards there (the tabs, `PATH`); `homeassistant/configuration.yaml` (the resource, the hashes); `tools/render_dashboard.py` with its golden files; `tests/tools/card_check.py`, `tests/tools/test_cards.py`, `tests/e2e/`; the documents above and this file. If the wall card would pass `MAX_BYTES` or `MAX_LINES`, the builder shortens it or raises that limit for this card alone, and says so in the pull request.

**Decided in this plan:** the tab is a view of the same dashboard, not a dashboard of its own, so the sidebar gets no further entry and one address stays on the tablet.

**Open question for the owner:** does the tablet go back to "Rooms" by itself after a while? *Default: no, it stays where it was left.* A return needs a timer that navigates, which D1 keeps out of the look.

### WP87 — Summer heat

**State:** built, in review. Planned on 23 December 2026. No hurry: it is useful from about May. One pull request.

**Waits for:** work packages 71 (the pattern: one module and one entry in the list of features), 73 (the messages' language) and 76 (`sensor.cave_open_windows`). It takes account of the cooling (25) and the weather warnings (83) where a home has them, and needs neither.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who asks of every sentence what happens to it when a reading is missing, old or taken in the sun.

**Goal.** On warm days two hints: in the evening "open the windows" once it is cooler outside than in the warm rooms, in the morning "close them" once it gets warmer outside than inside. And for a cool basement a warning when airing would bring damp in.

**Background, read in the code**

- `cave_heating` has the outdoor temperature and humidity (concept section 5.7), each room's sensors with their age (`fresh_reading`, `sensor_last_report`), who is home, and the days' measured means (S1): `DayMeans` in `summer.py` holds only the running day, and the completed days are in `SummerMode.days`, filled without a `summer:` block too (`record`). The dew point is `dew_point` in `mould.py`, the outdoor one `outdoor_dew_point` in `airing.py`; both are imported, not copied.
- **The guard's surface temperature is wrong for a basement in summer.** M4 puts the wall between the room's and the outdoor temperature, so on a hot day it makes it *warmer* than the room. A basement's walls take the ground's temperature and are colder. This package therefore has its own assumption (E9) and does not use the guard's surface. The guard is not changed here; that it may call a damp basement harmless in summer is worth an issue of its own.

**Deliverables**

- **A pure module** `summer_hints.py` and its feature in the controller's list.
- **The configuration,** an optional block `summer_hints:` in `heating.yaml`, which needs `outdoor_temperature`: `room_from` (25.0 °C), `cooler_by` (2.0 K), `day_from` (18.0 °C), `evening` (`"18:00-22:30"`), `morning` (`"06:30-12:00"`), `weather` (none: a second source, E5; the validator refuses one equal to `outdoor_temperature`), `wall_below` (2.0 K, from 0 to 6, E9), `recipients` (as the airing reminder's). And per room, also in `watched_rooms`, `damp_in_summer: true`, which needs both room sensors and `outdoor_humidity`.
- **The entities:** `switch.cave_summer_hints` (on at first; it governs messages only) with the attribute `last`, what each hint found, as the airing reminder's switch has it; and per marked room `binary_sensor.cave_<room>_airing_damp`, on while airing would bring damp in, unavailable while a reading is missing.
- **The dashboard:** the switch beside the other reminders on "More"; on a marked room's page and tile "Airing brings damp in now" or "Airing does no harm now", or that it is not known.
- **The documents:** concept sections 5.1, 5.2 (contracts), 6 and a new subsection at the end of 5; rules A6 and A8 in 5.14 (E7); one sentence in 14.4 (E6); the READMEs, the page of all messages, `docs/dashboard-and-notifications.md` with where to hang the outdoor sensor.

**Rules: the two hints**

- **E1 Which rooms.** Every room of `rooms` and `watched_rooms` with a `temperature_sensor`, but for those marked `damp_in_summer`. A thermostat's own reading is never used.
- **E2 Warm days** are told by what was measured, not by the calendar: the last completed day has a valid mean (S1) of at least `day_from`. Without a valid mean of yesterday there is no hint that day. So the first warm day of a spell has none; that is accepted.
- **E3 The evening hint** is due within `evening` when it is at least `cooler_by` cooler outside than in a room that is at `room_from` or above. It names those rooms, warmest first, at most five and the number of the others, without those where a contact says the window is open: "It is cooler outside (21.5 °C) than in Room A (26.4 °C) and Room B (25.2 °C). Open the windows to let the warmth out." Cooler only after 22:30, nothing is sent: no message at night.
- **E4 The morning hint.** Concerned are the rooms of `sensor.cave_open_windows`, and those named the evening before whose window no source watches, in both cases only rooms of E1 at 22 °C or above; below that the warmth is welcome. The hint is due within `morning` when it is warmer outside than in the coolest of these. None concerned, no hint. "It is now warmer outside (24.6 °C) than in Room A (24.1 °C). Close the windows: Room A. Perhaps still open: Room B." An open window is stated only from a contact; a guess, a detection and a room without a source are "perhaps".
- **E5 A sensor in the sun reads high,** by several kelvin. Three things are done:
  - the guide says where it belongs (north side, shade, free air) and how a sunny hour shows in its graph;
  - with `weather` set, such as `weather.cave_outdoor`, the hint to open needs *both* sources to be cooler, and the hint to close *both* to be warmer. So sun on the sensor can delay a hint but not cause a wrong one. If one of the two has no fresh value, the other decides alone. Where only the sensor decides, the text says what the outdoor sensor reads, not how warm it is;
  - the comparison must hold for 15 minutes without a break, which keeps a short gleam out.

  The dew point (E8) hardly suffers: temperature and humidity are measured in the same warmed air.
- **E6 When it stays silent.** The hint to open is not sent while a cooling unit cools or did in the last 30 minutes (`hvac_action` of `climate.cave_cooling_<room>`), for any room, since the cooled air would leave; while an official warning of storm, thunderstorm or rain holds or begins before 07:00 (`sensor.cave_weather_warnings`, if it exists); and while the window reminder would soon ask to close again (W5: below `colder_than` with the home mode not `off`). The morning hint leaves out a room whose unit cools, because its hose or line can keep the window ajar. A unit or a warning that is unavailable holds nothing back. No decision about heat depends on these states.
- **E7 Beside the airing reminder.** Once the morning hint was sent, the airing reminder no longer judges that day (its `last` says `warm_outside`, a new value in concept section 5.2 and in rule A6 of section 5.14). If "Airing" was sent first, the morning hint waits until an hour after it. The airing reminder also keeps the moment of its message in the state file.

**Rules: the basement**

- **E8 Airing brings damp in** while the outdoor dew point is at least 1.0 K above the room's dew point (the air outside holds more water) or at or above the assumed temperature of the coldest wall (water would settle on it). It ends when the outdoor dew point is at least 1.0 K below both limits. Between the limits the last state holds; with none stored it is on.
- **E9 The coldest wall is assumed** `wall_below` colder than the room's air. Nothing measures it: a message that rests on it says that water would "probably" settle on the walls.
- **E10 When it tells.** The system cannot know that somebody is about to air. So it tells
  - at the change to damp, between 07:00 and 21:00, at most once in 7 days: "Better not air the basement for now: the air outside is damper (dew point 17.2 °C) than the air in it (13.1 °C). The dashboard shows when airing does no harm again." Where only the assumed wall decides (E8), the message says instead that water would probably settle on the walls, and does not call the air outside damper.
  - when the room's window is open while it is damp, once a day, stated or as "perhaps" by its source as in E4;
  - nothing when it ends. The dashboard shows it.

  A change at night is told at 07:00 if it still holds. The second message keeps the same hours. Both share E15's id.

**Rules: for all three**

- **E11 At most one message of each kind a day, by the local date.** There are four kinds: the evening hint, the morning hint, and for each marked room the change to damp and the open window. If both of a room's are due at once, only the one about the open window is sent, and it counts as both.
- **E12 Fresh readings only.** For the two hints and the outdoor readings a reading counts while its sensor was heard from in the last 90 minutes, less than `sensor_stale` and `outdoor_stale` allow. For the marked rooms' own sensors `sensor_stale` applies (`fresh_reading`). A room without a fresh reading is not named, and no text says "all rooms" or "everywhere". Without a fresh outdoor temperature from the sensor or from `weather` nothing is sent; the basement uses the sensor only. Without the outdoor humidity nothing about damp is sent. Missing readings are no message of their own.
- **E13 Somebody is home,** by the airing reminder's test (A1). Otherwise a hint waits for the first arrival within its hours and is judged anew then. A holiday sends nothing.
- **E14 A restart sends nothing by itself.** The state file keeps the switch, the date of each kind's last message (for damp, of each room), the rooms of the last evening hint and the damp state. The date is stored before the message is sent. The 15 minutes of E5 begin anew. The diagnostics leave out this package's `last` and dates, as rule A9 of concept section 5.14 does for the airing reminder.
- **E15 It only tells.** Ids `cave_heating_summer_windows` for both hints, so the later one replaces the earlier, and `cave_heating_damp_<room id>`. None of them goes to the TV (F14 of work package 82). Nothing that heats, cools or switches changes. The evening hint, unless the morning hint has replaced it, is removed from interface and phone when it is warmer outside than in the rooms it named, at the latest at the end of `morning`. On the phone that is `script.cave_notify_clear`, once for each recipient with the field `notify_service` of work package 83. If work package 83 is not merged yet, this package adds that field as 83 describes it.
- **E16 One advice.** While `binary_sensor.cave_<room>_airing_damp` is on, "Mould risk" and "High humidity" for that room say "Do not air it now: airing would probably bring damp in." in place of the advice to air. The rest of the message stays, such as the advice to warm the room. This holds with `switch.cave_summer_hints` off too. Levels and limits do not change. A guarded room without the mark gets the same sentence in "Mould risk" while `outdoor_humidity` is configured and the outdoor dew point is at or above the room's (A4's two values), since airing dries nothing then; without the two values the message is as before.

**Decided in this plan: the forecast does not decide.** A room that is warm now is worth airing whatever tomorrow brings; a forecast could save one needless hint before a cold front, and S10 reads it only where `outdoor_temperature` is a `weather` entity, not a sensor.

**Acceptance**

- A simulated week with invented figures: a cool day, five hot ones, a cold front. The hints come on the evenings and mornings worked out by hand and on no other, and in a week of winter with one overheated room there is none.
- Each limit just below, at and above; a comparison that breaks after 14 minutes; an evening that cools only at 22:45.
- An outdoor sensor 8 K too high from 07:00 to 10:00: with `weather` no wrong hint, without it the hint comes and its text names the reading. Either source missing.
- A unit that cools, one that stopped 29 and 31 minutes ago, one unavailable, none configured. Each case of E6 and E7.
- Every source of an open window, and none, gives its sentence in both languages; nothing says "open" of a room without a contact that says so.
- The basement: the dew points against the guard's table; both limits of E8 and the way back; a dry hot day; a missing humidity on either side gives "not known" and no message. At 17 °C inside and 30 °C outside the wall is not taken as warmer than the room.
- The "Mould risk" and "High humidity" messages of a marked room give the one sentence of E16 (air briefly, but only while the dashboard shows that airing does no harm) in both languages, whether its sensor is on, off or unavailable, so no two messages of the room can advise the opposite; levels and limits are the same in all three. A guarded room without the mark, on a humid summer day (19 °C and 81 % inside, 28 °C and 60 % outside), gets its sentence of E16, and on a cold day the advice to air.
- Somebody home ten minutes later; a holiday; a restart before, during and after each hint; the days of the clock change: at most one message of each kind a day. A sensor silent for 91 minutes takes its room out.
- A home without the block has no entity, no text and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**Paths:**
- **Own:** `summer_hints.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), `schema.py`, `switch.py`, `binary_sensor.py`, `airing.py` (E7), `mould.py` (E16), `diagnostics.py`, `texts.py`, `translations/` and the README, with their tests; `homeassistant/packages/cave_notifications.yaml` (E16) with its tests; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. From which room temperature is a room too warm? *Default: 25 °C, and 2 K cooler outside.*
2. How late may the evening hint come? *Default: until 22:30; on an evening that cools later there is none.*
3. Is a message at the change to damp wanted, or only the dashboard and the warning at an open window? *Default: the message, at most once a week.*
4. While the unit cools and it is cooler outside: silent, or "switch it off and open the windows"? *Decided: the second (work package 98).*

### WP88 — Weak radiator check

**State:** planned on 23 December 2026; built, in review. One pull request.

**Waits for:** work packages 38 (the warm-ups), 73 (the messages' language), 76 (`sensor.cave_open_windows`) and step 1 of 84 (the store of the book of days).

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the healthy room that gets an alarm.

**Goal.** Tell when a room warms up clearly slower than it used to: air in the radiator, a stuck valve, a radiator that is covered or turned off. And tell it apart from a building whose heating is off, where every room is slow.

**Background: what is measured already**

- **The pre-heat records every warm-up** (`Warmup` in `preheat.py`, P4), also while it is switched off: the start, the temperature then, the comfort temperature, when each 0.1 K above the start was first reached, when the thermostats confirmed the target, the mean outdoor temperature, and what spoiled it (P5: an open window, an unreachable thermostat, a stop and more).
- **Its own model hides a weak radiator.** It drops slow warm-ups as outliers (P7), its median follows a slow change, and the level it calls "warm" sinks with the room (P4). After a while it only says `doubtful`. It keeps the last 60 samples, and of the others only the last 14.
- **The insights** (I1) count how long a room calls for heat, which a cold day raises as well: not used. **The book of days** has no warm-ups, but a store that is written once a day and kept for good.

**Deliverables**

- **A pure module** `radiator_check.py` and its feature in the controller's list. It reads the completed warm-ups and the one that runs (`RoomPreheat.warmups`, `samples`, `running`). While one runs, and for the 30 minutes before, the check itself notes the room's window by `open_windows.py` and the thermostats' own reading. These notes are in the state file until the line is written. The pre-heat's rules do not change, but for one message (Q9).
- **The memory:** in the book's store a list per room, one short line per warm-up that counts (Q2), kept for two years. At every start it adds the warm-ups whose start is not yet in the list, once each (the start is the key; a sample can be in both of the pre-heat's lists). One whose notes are in the state file gets its line as usual and is judged. Those without notes serve as comparison only, are never judged, and Q11 gives no hint until 8 later ones have the reading.
- **The configuration,** an optional block `radiator_check:` in `heating.yaml` with `slower` (1.6, from 1.3 to 3) and `recipients`. It needs `preheat`, `insights` and `outdoor_temperature`, and the validator says so.
- **The entities** per room that the pre-heat records: `sensor.cave_<room>_radiator` (`learning`, `ok`, `slow`, `unclear`) with the attributes `factor` (how many times as long as usual), `judged`, `compared_with`, `since` and `hint`; and `button.cave_<room>_radiator_reset`, "this is the new normal", for a room where the furniture was moved.
- **The dashboard:** a line per room in the maintenance view, and on the room's page while it is `slow`, with the button. No banner on the wall.
- **The documents:** concept sections 5.1, 5.2 (contracts), 5.8 (the store), 6 and a new subsection at the end of 5; the README, the page of all messages, and in `docs/dashboard-and-notifications.md` what to do about a weak radiator.

**Rules**

- **Q1 The figure** of a warm-up is the time from the thermostats' confirmation until the room is 1.0 K warmer than at its start. It does not depend on the target or on the level the room settles at. One that is cut off or gives up before that has the figure "at least" the time it ran. The figure is taken once the warm-up is no longer `tracking`; with a small `min_rise` it ends before +1.0 K.
- **Q2 Which warm-ups count.** Not one whose `flags` hold any cause of P5 but `reason`: a window, a changed comfort temperature, a thermostat, a change of sensor, a stop, the home mode, the heating's hours, a no-heat time. The `flags` decide, not the `result`, which names only the first cause and so hides the others. The results `sample`, `outlier`, `not_reached` and `rate` count. Nor one whose target the thermostats never confirmed. Nor one that started less than 1.5 K below the comfort temperature: near its target a thermostat closes and every room is slow. Nor one for which the check noted an open window, the guess too, from 30 minutes before its start (the pre-heat does not look at the guess, W19). Nor one in the home's no-heat time (P6).
  - Two kinds that the pre-heat discards can count. One that came late (`no_heat`) counts only if another room's warm-up that overlapped it had its first rise in its usual time. One that ended because the room's reason changed (`reason`), and holds no other flag, counts if its "at least" is already slow: until then heat was asked for.
- **Q3 Like with like.** A warm-up is compared with the room's earlier ones on the same basis (room sensor or thermostat) whose outdoor mean lay within 5 K of its own, that started at most 1 K colder and that began at most 90 minutes earlier or 10 minutes later in the day (many boilers run cooler at night, and one that began later had hot water sooner; changed by the review, since with 90 minutes on both sides healthy rooms were told). (From further down a radiator warms a room faster, so an earlier one that started warmer is a fair measure.) At least 8 are needed, else it is not judged. So the first weeks and a first cold spell are not judged. A warm-up without an outdoor mean (`outdoor()` is `None` below 3/4 coverage) is neither judged nor compared with.
- **Q4 Slow** is a warm-up that took at least `slower` times the median of its like ones and at least 15 minutes more. One in which the room did not rise by even 0.5 K in 4 hours is slow without like ones, once the room has 8 of any kind. An "at least" below the slow limit is not judged.
- **Q5 The room is `slow`** when 4 of its last 5 judged warm-ups, all from the last 21 days, were slow. It is `ok` again after 3 in a row that were not. The five, and all while the room is `slow`, are not part of what it is compared with. The verdict on a warm-up is fixed when given and stored in its line. The room is `learning` until 5 warm-ups were judged since the last new start. `unclear` is decided by the like ones of the newest warm-up: they scatter by more than half their median, by the pre-heat's measure (P8). It is never told, and it never ends `slow`.
- **Q6 All rooms slow is the building.** On a day on which more than half of the rooms judged were slow, and at least two, the day counts for the building and for no room. A day is judged when it is over. A building's day is taken out of every room's five and out of the comparison. So a room's message comes the next morning from 08:00. After 3 such days within 7 the message is: "All rooms warm up more slowly than they used to. That points to the building's heating, not to your radiators." Messages about a single room then wait for 28 days, except for a room of which 4 of the last 5 judged warm-ups were slow "at least" figures (it hardly ever warms).
- **Q7 No heat at all** is told the same morning. At least two rooms have warmed up for 2 hours without a rise of 0.5 K, and no room whose warm-up began in the last 4 hours has risen, although at least 5 earlier warm-ups of each of the named rooms at this time of day (started within 60 minutes of it) had risen in half that time. Only rooms whose room sensor, if it has one, was heard from at least an hour after the warm-up began, whose thermostats confirmed the target and whose running warm-up has no `flags`. "Nothing has warmed up since 06:10: Room A, Room B. The building's heating may be off. Feel a radiator; if it is cold, tell the building's management." So a boiler that always starts late raises nothing. When a room rises while the warm-ups run, the message is replaced by one that says so. If the warm-ups end without a rise, the message stays until a named room is 0.5 K above its start, at the latest until midnight, and is then removed without a text. At most once a day.
- **Q8 A home where only one room warms up** cannot tell the two apart, and its message names both. The same holds when no other room was judged on any of the slow days.
- **Q9 How often it tells.** Once when a room becomes `slow`, once more after 4 weeks if it still is. The second message only if a warm-up of the last 7 days was judged slow. It ends on the dashboard without a message. Between 08:00 and 21:00 only, except Q7, which may come from 07:00 on. While a room is `slow`, the pre-heat's "doubtful" for `not_reached`, `late` and `low_level` is not sent for it: one matter, one message. It is sent while the room's own message is held back (Q6, or the 4 weeks), so that one matter never gives none. A `doubtful` held back is not marked as told, and is sent if it still holds when the room is `ok`.
- **Q10 What it advises.** "Room A has taken about 2.1 times as long as usual to warm up, in 4 of its last 5 warm-ups. Feel the radiator while it heats: cold at the top means air in it; cold all over means a stuck valve or one that is turned off; hot means that something covers it or that cold air gets in." Then the way to the room's page.
- **Q11 The thermostat's own reading helps** where the room has a sensor of its own. It is measured at the radiator, so its rise in the first hour tells whether the radiator gets warm. If it rises as it used to while the room does not, the hint is "covered, or cold air"; if neither does, "the radiator stays cold". Only in rooms whose earlier warm-ups show the two apart: a FRITZ!Box that corrects the thermostat from a FRITZ!Smart Control 440 may make them equal, and then there is no hint.
- **Q12 It only tells.** It sends nothing to a thermostat and changes no target, lead or schedule.
- **Q13 A new start.** Another room sensor or thermostat (the pre-heat's `identity`), and the button, begin the comparison anew; the old lines stay but are not used. Each line carries the number of its comparison; the number and the `identity` are in the store. A restart loses and repeats nothing: what was told, and when, is kept in the state file.

**What stays uncertain, and the guide says so**

- No device here measures the radiator. A FRITZ! thermostat reports neither its valve nor whether water flows. The system knows only: heat was asked for, the thermostat confirmed the target, and the room was slow.
- Without a window contact a window left open looks like a weak radiator. So does a door that is now left open.
- A room without a sensor of its own is judged by the thermostat's reading, in steps of 0.5 K at the radiator. That shows a cold radiator, but not a covered one, which makes the reading rise faster.
- A radiator that was weak from the beginning is normal for this check, and so is one that weakens over a whole winter until it has become 1.6 times as slow.
- A room that is never set back, one without a schedule helper and one with `preheat: false` have no warm-ups and no entity here. A heating that fails at noon is noticed at the next warm-up, not at once.

**Acceptance**

- In the simulator's winter (`tests/cave_heating/preheat_season.py`, `sim/cave_sim/season.py`), with several seeds, cold spells and a boiler with a night: no healthy room is told in a whole winter; pre-heat switched on in mid-winter with a boiler that is lowered at night: no message; a radiator that drops to half its power is told within 10 mornings that can be judged; one that gives nothing within 5; one that sinks slowly is told once it is past `slower`. If 1.6 does not hold that, the builder changes the default and says so.
- All rooms at half power: the building's message and none for a room; one of two weak: that room's; the only room of a home: Q8. The boiler off one morning: Q7 after 2 hours, its end when heat comes, and nothing in a home whose comfort begins two hours before the boiler's day.
- Each exclusion of Q2, and each of the two kinds that count, by a warm-up that would otherwise turn the result. A guessed window on five mornings gives no message.
- Seven like warm-ups give no judgement, eight do; a colder start, a colder day and a change of basis are handled as in Q3.
- The taking over of the pre-heat's warm-ups at every start, each once; the button; a changed sensor; a restart in each state; a store that cannot be read (set aside, the check learns again, the heating goes on).
- The pre-heat's `doubtful` is held back only while the room is `slow`; its other tests and the book's pass unchanged. Two years of 15 rooms add at most 600 KB to the store.
- Every text in both languages; no text claims a cause as known.
- A home without the block has no entity and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the factors of the healthy rooms after some weeks; one radiator turned down on purpose for a week.

**Paths:**
- **Own:** `radiator_check.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), the module of the book of days, `preheat.py` (Q9 only), `schema.py`, `sensor.py`, `button.py`, `texts.py`, `translations/`, `diagnostics.py` (the warm-ups tell when somebody was home, so the list stays out, Y7) and the README, with their tests; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. How much slower before it tells? *Default: 1.6 times; lower tells earlier and is wrong more often.*
2. Should a room with `preheat: false` be measured for this check alone? *Default: no, it stays out as P10 says.*
3. Is "nothing warms up" wanted on the phone the same morning? *Default: yes; in winter it is the most urgent message of the package.*

### WP89 — What did it bring?

**State:** planned, waits for the owner's go-ahead (23 December 2026). One small pull request.

**Waits for:** nothing that is not built. It stands on work packages 27, 28 and 32 and on the table of sentences of 79. It gets better with the radio of 30 and does not need it.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the answer that claims a saving nobody made.

**Goal.** After a change (a thermostat on a radiator, a lower temperature, a new schedule) the costs view says whether the room's radiators counted fewer units at equal weather, as a range. Where that cannot be told, it says so and gives no percentage.

**Useful at once, without this package:** on the day of a change, read the allocators of that room and enter them with the form on the costs view. The comparison is computed from stored readings, so a change of today can be entered in the file months later. A reading not taken that day cannot be made up.

**Background: what exists and what is missing**

| Piece | Where | For this question |
|---|---|---|
| The units between two readings, across the reference date and an exchange | `Chain.units` in `model.py` (K3, K5) | Used as it is |
| The outdoor temperature of every hour, and whether it was real | The counters' hours (`counters.py`), kept for good | Used as it is; no recorder, no new store |
| What the heating wanted, hour by hour | The same hours: reason, target, comfort and eco temperature | Shows what else changed |
| Two chosen weeks (`sensor.cave_costs_week_comparison`) | The costs view | Knows no weather: a mild week looks like a saving |
| The month against the month before (work package 84) | `/cave-month` | Shows the degree-days beside it and corrects nothing (Y12), on purpose |
| The calculator (K9) | The costs view | Answers "what would it bring" from a model. It measures nothing |
| **The same radiators before and after a day, at equal weather, with a range** | Nowhere | **This package** |

**Two traps, both in the code of today**

- **The factor of 15.7 (units per degree-hour) must not be the measure.** Its degree-hours are the *target* minus the outdoor temperature. With a lower target they fall too, so the saving cancels out. The room's temperature minus the outdoor one fails the same way: a cooler room is the change itself. So only the weather may be in the divisor (K19).
- **The estimated days of K7 must not be compared.** Between two monthly readings they are made from the target. They would show a saving on the day of the change, whether there was one or not. Only whole intervals between readings count (K18).

**What can be seen at all**

Tried for this plan with the simulator's room (`sim/cave_sim/season.py`) and with a throw-away model of invented rooms with sun, habits and a building's ups and downs. The numbers are the model's, not a home's.

- A comfort temperature 1 °C lower, 16 hours a day, brings about 4 % in that room; an eco temperature 2 °C lower about 3 %; six comfort hours less a day about 6 %. A radiator held at 23 °C day and night that gets a schedule of 20 and 16 °C: about 20 %.
- How often the rules below then say "less":

| Truly less | After 28 days | After 56 days |
|---|---|---|
| nothing | 1 of 50 | 1 of 80 |
| 10 % | 1 of 9 | 1 of 5 |
| 20 % | 1 of 2 | 7 of 10 |
| 30 % | 9 of 10 | nearly always |

So **one degree less will nearly always end in "cannot tell"**, with daily readings too. For that question the calculator is the better tool, and the view says so. A thermostat on a radiator that used to run all day can be seen.

**Deliverables**

- **A pure module** `effect.py` in `custom_components/cave_costs/`: the pieces, the weather, the range and the result. It keeps nothing: every answer is computed again from the readings and the hours, so a corrected reading corrects it.
- **The key `changes`** in `costs.yaml`, optional, checked by `./cave apply`:

  ```yaml
  changes:
    - date: 2026-11-02
      rooms: [living_room]        # left out: the whole flat
      what: "Thermostat on the second radiator"
  ```

  `date` is a day, `rooms` are rooms of this file that have a radiator, `what` is one line of at most 80 characters. At most 50 entries. Refused, each by its field: an unknown room or one without a radiator, and a room named twice for one day. A home without the key has nothing new, but for the last deliverable.
- **One entity,** only with the key: `sensor.cave_costs_changes`. Its state is the newest change's result: `waiting`, `less`, `more` or `cannot_tell`. Its attribute `changes` holds the newest ten: date, rooms, `what`, result, the reason as a sentence, the range in percent, days, units and degree-days of both sides, each radiator, the other rooms, the share of the flat, what else changed, and the date of the next look. Not recorded.
- **A section "What did it bring?"** on the costs view, below the calculator: a paragraph per change, newest first. Not on the wall, not on the start view.
- **No message.** K11 stays as it is.
- **The week comparison** says the degree-days of both weeks beside its percentage (attributes `degree_days_a` and `degree_days_b`) and that it corrects nothing. Its percentage adds the raw units of different radiators, which is no fair sum while their factors differ (15.2); the note says so.
- **The documents:** concept sections 15.6 (the rules), 15.8, 15.9 (the key and the entities, a contract); the README; a section in `docs/costs.md`, with "read on the day" first and the table above; `docs/dashboard-and-notifications.md`.

**Rules** (they go on from K16)

- **K17 The owner names the change, the system checks it.** A change is an entry in the file. The system does not guess changes: it knows the targets, but not a thermostat turned by hand on a radiator it does not drive, a new curtain or a moved sofa. What it does know, it holds against the entry (K23). Changes of one room less than 28 days apart are one change: before the first, after the last, and the paragraph names both. A change without `rooms` is one of every room.
- **K18 Before and after are whole intervals between readings.**
  - *Before* ends at the last reading on or before the day of the change. *After* begins with the first reading 3 to 7 days after it, so that the walls have settled, else with the first on or after that day. An interval with the change inside it is in neither. With monthly readings and none on the day, up to a month is lost.
  - Each side takes the intervals nearest to the change until it has 56 days, and at most 100. It ends at the room's next or previous change. Readings closer together than a week are joined to pieces of at least 7 days, so weekdays weigh the same.
  - A piece counts only with at least 5 degree-days per day on average: near the heating limit the sun decides, not the weather. Pieces more than 180 days from the change are not used. So a change in summer is compared with spring, and the paragraph says how far apart the sides lie.
- **K19 The weather is taken out by degree-days, never by the room.** A day has 20 °C minus its mean outdoor temperature, if that mean is below 15 °C (VDI 3807, as K5 and Y12), a part of a day its share. The mean comes from the stored hours, of any room, and only from real values: the outdoor entity, or a month's real mean from `outdoor_temperatures.months`, also for the time before the counters began. The table's long-term means are never used here. A side of which less than nine tenths of the days are known gives `cannot_tell`; the days missing take the mean of the others of their piece.
- **K20 The figure** is units per degree-day after, divided by units per degree-day before. A radiator is compared with itself in raw units while its allocator, scale and factor are the same on both sides. So a wrong or later corrected factor does not move its percentage. When an exchange brought another factor or scale, rated units are compared, and without both factors the reason is "the radiator's factor is not known". A radiator that counted nothing before has no percentage.
- **K21 A room is judged as a whole,** with all its radiators, since one takes over when the other is turned down. Their units are added as rated units. A factor counts as confirmed when a bill's line for that serial number has the same one. One that is not confirmed is tried 1.3 times larger and smaller, and the range holds every result; where a radiator's sides hold different allocators, 1.5 times when no bill confirms any of them, and 2.25 times (1.5 by 1.5) for the one no bill confirms when a bill confirms the other, since how the new one counts beside the old one is only what the file says. With a factor unknown, the range goes from the lowest to the highest of the room's radiators: whatever the factors are, the room lies between them. Each radiator stands below with its own figure, as information only. A reading missing for one radiator of the room leaves the room without an answer, and the paragraph names the radiator.
- **K22 The range** holds all of this:
  - the weather computed twice, from 20 °C and from 13 °C inside (a day with heating counts at least 1 degree-day from there), because sun and people heat too. The more the weather of the two sides differs, the wider it gets by itself;
  - the display's whole units (one unit at each edge);
  - days in `away` or `holiday`: with a larger share of them *after*, the upper end is divided by one minus the difference; with more of them *before*, the lower end is multiplied by it;
  - the usual ups and downs of a home: 20 % from 14 days on, 15 % from 28, 13 % from 56, by the shorter side. When the home's own quiet pairs (neighbouring stretches of that length without a change, at least 10 of them) scatter more, the value that eight of ten stay below counts instead. It only ever gets wider.

  The view shows the range in whole percent, rounded outward, and no middle value.
- **K23 The other rooms are the witness.** The rooms without a change, over the same days, tell what the building, the wind or the caretaker did. A room is a witness when it has its readings (each at most 2 days from the room's own) and, by the stored hours, its mean target changed by less than 0.5 °C and its hours wanted on by less than one a day. With at least three witnesses, the middle one's figure counts. With fewer, or for a change of the whole flat, there is none: the ups and downs of K22 are then 10 points larger, and the paragraph says why.
- **K24 `less` or `more` is said only when it holds twice:** the whole range lies on one side of zero, and it still does after dividing by the witnesses' middle figure. If all rooms fell together, the answer is `cannot_tell`: "The other rooms used less too, so the building or the season may be the cause." The witnesses are not subtracted from the figure: a room next door gives heat to a cooler one and is no clean measure.
- **K25 When it looks, and when it stops.** At the first reading that gives *after* 14, 28 and 56 days, and at no other: whoever looks every day finds a saving by chance at some point. Between the looks the last result stands with its days.
  - Before the first look: `waiting`, with the date from which a reading helps. The same while a reference-date value is missing, with the name of the radiator.
  - `cannot_tell` before the last look adds "yet" and the next date. After it, it is final, and so it is when the next change of the room came first or 180 days are over.
  - *Before* needs 14 days as well. If it lacks them, no waiting helps, and it says `cannot_tell` at once.
- **K26 No number where there is no answer.** `waiting` and `cannot_tell` show no percentage, neither on the view nor in the attributes, but one reason: too small to be seen here ("a change of less than about 20 % does not show"), the other rooms too, a factor, the outdoor temperature, no heating before, too little before. The first one points to the calculator.
- **K27 What else was different** stands below: the room's mean target and hours wanted on, before and after; a comfort or eco temperature or the hours that were different after the change (said as it is, since the entry's text is not read); more days in `away` or `holiday` on one side, as "the heating was turned down on more days". If those days differ by more than a tenth of the time, it is a reservation; by more than a quarter, the result is `cannot_tell`. Below that the difference widens the range (K22).
- **K28 The flat's share,** only with `less` or `more`, and only with all scales and factors known: "that is about 2 to 5 of 100 units of the flat, if the other rooms stay as they are", widened as in K21. The witnesses' own change stands beside it as a figure. A change of the flat as a whole of a few percent cannot be seen and is never claimed.
- **K29 Units, not heat, and no euros.** An allocator counts a lukewarm radiator less than its heat. What is compared is what the bill counts. Euros wait for a price; the calculator has them then.

**The reference date and an exchange** need nothing new: `Chain.units` closes the old period with the reference-date value and adds the new one from zero. Without that value the units are unknown, not low. That is the most likely mistake in January.

**The shortest that says anything**

| Readings | Shortest | Useful |
|---|---|---|
| Monthly, with one on the day of the change | About 4 weeks before and after, for a large change (30 %) | Two months each: 20 % mostly shows |
| Monthly, none on the day | 5 to 9 weeks after the change | The same |
| Daily, by radio | 2 weeks each, for a very large change | 4 to 8 weeks each. The gain is the exact day, not a finer range |

**What it cannot take out, and the guide says so**

- The sun: a south room in December and in March are two rooms. The witnesses help only as far as they face the same way.
- The neighbours' heating, guests, cooking, a door that is now left open, a curtain in front of the radiator, windows open longer.
- Heat that moves between the rooms. The room's own saving is then larger than the flat's.
- An allocator with one sensor behind a cover or a curtain counts more, without more heat.
- A radiator without an allocator in the file: the system does not know that it took over.

**Not part of it:** finding changes by itself, comparing with the same weeks a year earlier (possible once there is a year of readings), single days, the cooling and the measured devices, euros, advice, "good" and "bad" colours, any message.

**Acceptance**

- The model of the season gets sun, a building's ups and downs and habits as options, off by default, so that its other tests stay as they are. Over at least 500 invented homes of eight radiators without a change, all looks together claim `less` or `more` in at most 1 of 20. With 30 % less, at least 9 of 10 say `less` after 28 days. With 4 % less, at least 9 of 10 say `cannot_tell` at the last look. If the numbers of K22 do not hold that, the builder changes them, here and in the concept, and says so.
- A target 3 °C lower in the simulator's room, without sun: the true saving at equal weather is in the range. The same test with the degree-hours of 15.7 as the divisor fails, which shows that it guards the first trap. The same schedule written into the heating's hours while the units per degree-day stay as they were gives no `less`: the second trap.
- *Before* in a mild October and *after* in a cold January without a change: no `less`, no `more`. The other way round too.
- All rooms 25 % lower on the same day, one of them named: `cannot_tell`, with the sentence about the other rooms. Only the named one: `less`. Two witnesses instead of three: the wider range. A witness whose comfort temperature moved by 1 °C is none.
- Two radiators, one 60 % less and one that takes all of it over: no `less`. With one factor unknown the range goes from one radiator to the other. A confirmed factor gives a narrower range than the same one unconfirmed. A corrected factor leaves each radiator's own percentage as it was.
- The reference date inside *before* and inside *after*: with its value the same result as without a reset, without it `waiting` and the radiator's name. An exchange with and without a new factor. A corrected reading.
- Monthly readings with and without one on the day; daily ones; the change on the day of a reading; two changes 20 and 40 days apart; a change in July; one on the first day of readings; both clock changes. With daily readings the result changes on no other day than the three looks.
- No outdoor entity and no month entered: `cannot_tell`, and the table's means are in no figure. An outage of 5 % of the hours still gives an answer, one of 15 % does not.
- With `waiting` and `cannot_tell` no attribute and no word of the view holds a percentage of the result (K26).
- Each rule K17 to K29 has a test that fails when it is broken; the pull request lists the breakages tried. K1 holds: no service call.
- Every sentence in both languages. `what` is escaped on the card: a text with HTML and with template marks shows as typed. A home without `changes` has no new entity, and its golden files change only in the week comparison.
- The demo gets two invented changes, one `less` and one `cannot_tell`. In a browser at 360 pixels no word is cut off.
- `make check` and the pipeline are green, and the server rehearsal and the ARM64 run where they start.

**The owner's checklist** (results stay private): the allocators of the room read on the day of the next change; the entry; the first look after about four weeks; then, for a radiator turned down on purpose, whether the answer agrees.

**Risks**

- **It mostly says "cannot tell".** That is the honest answer for small changes, but a section that never answers is a disappointment. The table of what can be seen therefore stands in the guide before the key.
- **The 20, 15 and 13 % are invented** until the home has quiet pairs of its own. They can only be widened by them.
- **Two changes at once.** If a thermostat and a new schedule come on one day, nobody can say which one it was. The guide asks for four weeks between two changes of a room.
- **The release before does not know the key** and refuses the file. Whoever goes back by hand takes `changes` out first. The update's own way back is not concerned, since it uses the file from before.

**Rough size:** one module of about 400 lines, about 200 lines in the schema, the report, the sentences and the dashboard, and more tests than code. A third to half of step 2 of work package 84.

**Paths:**
- **Own:** `effect.py` in `custom_components/cave_costs/` and its tests.
- **Shared:** there `schema.py`, `report.py`, `sensor.py`, `texts.py`, `translations/`, the README, with their tests; `sim/cave_sim/season.py`; `sim/demo/costs.yaml` and what gives the demo its past readings; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/costs.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. Is it worth building, knowing that one degree less will not show? *Recommended: yes, but not urgent. Nothing is lost by waiting as long as you read the room's allocators on the day of each change.*
2. A line in the file, or a form on the dashboard? *Recommended: the file. It is a few lines a year, and the day can be entered later. A form would need three or four more entities and a store.*
3. Four weeks between two changes of the same room, where you can choose? *Recommended: yes; otherwise both are judged as one.*
4. Should a finished answer come to the phone? *Recommended: no; it is on the costs view when you look.*
5. Are the rating factors in the file estimates? *Recommended: leave them. The system treats every factor as an estimate until a bill confirms it. The metering company can give the real ones before the bill.*

### WP90 — A note when everybody has left

**State:** step 1 built (23 December 2026), step 2 built (24 December 2026). Two pull requests; step 1 was a small correction of a message that exists.

**Is it worth it?** Step 1: yes, in every home with window contacts; it is built. Step 2: yes, but it is only as good as what the home measures. In a home without window contacts and without measuring plugs it can name little more than a guess, and a window opened shortly before leaving is not yet guessed then. If neither contacts nor plugs are planned, step 2 can wait for them.

**Waits for:** step 2 for work packages 71 (a module of its own and `recipients`), 73 (the messages' language) and 76 (`sensor.cave_open_windows`), all merged. It reads the laundry (55) where a home has it.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the message that comes while everybody sleeps, and for every word that tells a stranger that the home is empty.

**Goal.** When everybody has left, one message says what is still open or on. If nothing is, there is no message.

**Background, read in the code and the concept**

- **A message at leaving exists already** (W6 in concept section 5.10): once the home is away it names the rooms whose *contact* says open. It comes after the away delay (30 minutes by default) and only while W5 lets reminders through. It names no guess (W18) and no machine.
- **Until step 1 that message told the lock screen that the home is empty:** "Nobody is home, and a window is open: …" The camera's message avoids exactly this (C5 in concept section 20.3).
- **How leaving is seen.** The router's integration asks every 30 seconds and keeps a phone "home" for 180 seconds after it was last seen (`SCAN_INTERVAL` in `fritz/const.py`, `DEFAULT_CONSIDER_HOME` in `device_tracker/const.py`, Home Assistant 2026.12.2). How long the router itself lists a phone that has gone is not known here. A phone that sleeps can drop out for minutes; that is what the away delay is for. An unavailable tracker keeps its last reading for 30 minutes and then counts as home (section 5.4).
- **What settles itself or is told already:** the lamps go off (B3), the cooling ends (C7), the garage door reports a door that stays open (G8), the laundry reports a machine that is done or stopped (L4, L6).

#### Step 1 (built): the message at leaving no longer says that nobody is home

**Deliverable.** W6's text in `custom_components/cave_heating/texts.py` and wherever it is quoted (W8 in the concept, the README, `docs/messages.md`, `docs/dashboard-and-notifications.md`, the tests). Nothing else about W6 changes. The same change made the messages neutral that quoted the home mode or the heating's reason.

| Before | After |
|---|---|
| Nobody is home, and a window is open: {rooms}. | A window is still open: {rooms}. |
| Niemand ist zu Hause und ein Fenster ist offen: {rooms}. | Ein Fenster ist noch offen: {rooms}. |

**Acceptance.** A test goes through every text of every message table in both languages and fails on one that says that nobody is home, away or out (a short list of phrases, with exceptions named one by one, each with its reason). It fails with the old text put back. One exception is known: the message at a holiday's warm-up (H7) names the holiday's end. Its wording is the owner's decision of 11 December 2026 and stays unless the owner changes it (question 8).

**Size:** a few lines and one test.

#### Step 2: the note

**Deliverables**

- **A pure module** `leaving.py` and its feature in the controller's list.
- **The configuration,** an optional block `leaving_note:` in `heating.yaml` (below), and the validator's rules.
- **The entity** `switch.cave_leaving_note`, on at first. Attribute `last`, not recorded: `sent`, `nothing`, `came_back`, `switched_off` or `failed`. The diagnostics leave it out, as they do for the airing reminder.
- **The dashboard:** the switch on "More" beside the other reminders'. Nothing on the start view, nothing on the wall.
- **The documents:** concept sections 5.1 and 5.2 (contracts), 5.10 (W3, W6, W18: what changes while the block exists), 6 and a new subsection at the end of 5; section 23, where the TV's file refuses an entity of `heating.yaml` (J8); the README, the page of all messages, `docs/dashboard-and-notifications.md` with the phones' settings of J12.

**Configuration**

| Key of `leaving_note` | Meaning |
|---|---|
| `after` | `"00:10:00"`, or `away_delay` where that is shorter; from 10 seconds (for the demo) to `away_delay`: how long all phones have been gone before the note (J1). |
| `only_when_cold` | `false`. `true`: windows only while W5 lets reminders through, as W6 does today. W5's limit is `colder_than` of the window reminder, or its default of 15 °C in a home without that block. |
| `machines` | `true`: name machines that are running (J7). |
| `also` | None by default, at most 10: things that count as left on while their state is `on`, each with `entity` (`switch`, `binary_sensor`, `input_boolean` or `media_player`) and `name` (up to 40 characters). For example the TV. |
| `recipients` | As the airing reminder's: notify actions that each get the note; without it, the phone of the helper. |

`leaving_note: {}` takes every default. The block needs `presence`; the validator says so. Refused: any other key, an entity of the system's own (`cave_...`), one named twice, and an `after` longer than `away_delay`.

**Rules: when**

- **J1 Left.** The home is left when every `presence` entity has said "not home" for `after`, without a break and by the rules of section 5.4 (an unavailable one counts as home once its grace time is over). The time runs from the moment the trackers change, so the note comes about 13 minutes after the last phone was seen, plus what the router needs.
- **J2 At night only the away delay counts.** From 22:00 to 06:00 the longer time, `away_delay`, is used in place of `after`: then phones sleep beside their owners. A departure that begins at 21:55 is judged by the hour at which `after` ends.
- **J3 "Leaving now" is certain.** When the home mode changes to `away` from `auto` or `off`, the note is judged at once (J8 has the one exception). Whoever pressed the button is still at the door, so this is when the note helps most. The phones' departure afterwards gives no second one.
- **J4 Once per departure.** What is open or on is looked at one time, at that moment. Nothing found: no message, and the departure is over for this package. The next departure counts only after somebody was home for 10 minutes without a break, or after the home mode was taken back from `away`. After "Leaving now" these 10 minutes count only from a return, not from phones that have not left yet. So a phone that drops out again and again gives one note, not five.
- **J5 A holiday holds nothing back.** Leaving for a holiday is when the note matters most, and the holiday may already have begun (H2). The beginning or end of a holiday is no departure: nobody leaves an empty home.

**Rules: what**

- **J6 Windows.** One source decides for each room, as in `sensor.cave_open_windows`.
  - A contact that says open: "Window open". A contact that fell silent while it was open: "Maybe open"; this one case is not in the sensor, which lists no room whose contacts are all silent, and comes from the reminder's opening (W2).
  - A guess or a thermostat's detection: "Maybe open", never more. That is the word B14 uses on the dashboard, and it claims less than "probably": a door or another room's window gives the same readings.
  - A guess is named only while W5 lets it through, because it is weak in mild weather. Of rooms that share their air (W16a) only the one is named whose notice was sent.
  - A contact counts in every weather, unless `only_when_cold` is `true`: a window open in an empty home is not only a question of heat. It counts also in a room that is switched off, one with `window_reminder: false` excepted.
- **J7 Machines.** One whose `sensor.cave_laundry_<id>` is `running`, by its name. Not one that is done or stopped: the laundry has told that. The entities are found through the registry (integration `cave_laundry`), so nothing has to be named twice.
- **J8 What else is on:** the entries of `also`. For the TV only the name is said, never what is playing; F5 gets this one exception, and `tools/tv.py` lets its `tv` entity be named here and nowhere else in `heating.yaml`. Lamps do not belong here: B3 switches them off, and those it leaves on are meant to stay on. "Everything off" and the end of the music at leaving switch the TV off by themselves. So if an entry of `also` is `on` at "Leaving now", the whole note waits 30 seconds; windows, machines and `also` are all read then, and it stays one message. If none is `on`, the note goes out at once (J3). If the home mode is taken back from `away` within the 30 seconds, there is no note.
- **J9 No matter twice.** While the block exists,
  - W6 sends nothing, whatever `on_leaving` says; the note takes its place, also with the note's switch off;
  - for a room the note named, the next reminder of W3 is due at the earliest `repeat_every` after the note. It still counts as before, so the last one still says that it is the last;
  - without `recipients`, a room whose reminder or notice reached the same phone in the last 15 minutes is left out. With `recipients` it is named, because the other phone never got the reminder (W3 and W16 go to the helper's phone).

  A room whose reminders were stopped with the button (W12) is named: this is the last chance.
- **J10 What it never says.** Not that all windows are closed, not that all is well, not that something was not reachable. No message means "nothing known", and the guide says so. The stove, an iron and a tap are not known to the system unless a plug in `also` tells.

**Rules: the message**

- **J11 To whom.** To all `recipients`, the same text. The system could work out whose phone left last, but not whose phone belongs to which notify action, and the last to leave may be driving. The TV does not show it (F14).
- **J12 The lock screen.** The text never says that nobody is home, that somebody left or since when. Title and wording say only what is open or on. That is not enough for somebody who knows this system: the note comes only at leaving. So the guide also says how to hide the text on a locked phone, with the steps for both systems:
  - Android: the app's notifications follow the phone's setting for sensitive content, because their `visibility` is `private` unless set otherwise ([Companion app, basic notifications](https://companion.home-assistant.io/docs/notifications/notifications-basic/));
  - iPhone: Settings, Notifications, Show Previews, "When Unlocked" ([Apple's guide](https://support.apple.com/guide/iphone/change-notification-settings-iph7c3d96bab/ios)).

  Not chosen: `visibility: secret`, which hides the note from the lock screen altogether, so that it would be seen too late, and which the iPhone does not have.
- **J13 The text,** by the table below; a part without an entry is left out, at most five names a part and then the number of the others. Id and tag `cave_heating_leaving`, the button "Open dashboard" to the start view, `tv` not set.
- **J14 Somebody returns.** Home before the time is over: no note. Home afterwards, or the home mode taken back from `away`: the note is removed from the interface and from each phone (`script.cave_notify_clear` with `notify_service`). After "Leaving now" the phones are still home for a while; only a change from "all gone" to "home" counts as a return. The note is also removed once nothing it names holds any more, and after 12 hours. It is never sent again or extended.
- **J15 A restart repeats nothing.** The state file keeps the departure's start, whether it was judged, what the note named and the switch. The departure is marked as judged before the message is sent. If Home Assistant was stopped when the note was due, it is judged after the start, but only within an hour of the departure's start. A home that was already empty at the first start is no departure.
- **J16 It only tells.** It switches nothing, and no rule reads it.

| Part | English | German |
|---|---|---|
| Title | Open or on | Offen oder an |
| Contact | Window open: Room A. | Fenster offen: Zimmer A. |
| Guess, detection | Maybe open: Room B. | Vielleicht offen: Zimmer B. |
| Machine | Still running: Dryer. | Läuft noch: Trockner. |
| `also` | On: TV. | An: Fernseher. |
| More than five | and 2 more | und 2 weitere |
| The guide on J10 | No message does not mean that everything is closed. | Keine Nachricht heißt nicht, dass alles zu ist. Sieh im Zweifel auf dem Dashboard nach. |

**Acceptance**

- `after` just short of, at and past its end; a phone back for one minute in between; two phones of which one stays; a tracker unavailable for 29 and for 31 minutes.
- A simulated night with all phones dropping out for 25 minutes three times and a window open by its contact: no note. The same by day with 12 minutes: one note, and none for the second and third time within 10 minutes of being home.
- "Leaving now" with the phones still home: one note at once, or after 30 seconds with an entry of `also` on, not removed by the phones that are still there, none when they go, 15 minutes later neither; removed at the return. A TV in `also` that goes off within 30 seconds is not named, one that stays on is.
- Each source of a window gives its word, in both languages. No text says "open" of a room without a contact that says or last said so. A guess at 16 °C outside is not named, a contact is, and with `only_when_cold` neither.
- Each combination of parts, and nothing at all: no message. Six rooms.
- With a contact open for 25 minutes and the reminder due in the same minute: one message, the next reminder `repeat_every` later. W6 is silent with the block and works as before without it.
- A machine that is `idle`, `running`, `done`, `stopped`, unavailable; no laundry at all.
- A departure into a running holiday gives the note; a holiday that begins in an empty home does not.
- A restart before, at and after the moment, and one of two hours: never two notes, none about an old departure. A clock set back and the days of the clock change.
- Step 1's test covers these texts too. The text, title, id and button hold no time and no word about presence.
- Two recipients, one of which fails: the other gets the note, and both are cleared.
- A home without the block has no entity and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): one departure with a window open on purpose, and how long after the door the note came; the locked phones looked at.

**Risks**

- **A false alarm at home.** A phone asleep by day for more than 13 minutes gives a note while somebody is home. It costs a glance and is true all the same, since it claims nothing about who is home. A longer `after` makes it rarer.
- **Too late to turn back.** Without "Leaving now" nobody is at the door any more. What can still be done is to go back or to ask a neighbour. A shorter `after` helps little, because the router's part of the delay stays.
- **Somebody at home without a listed phone** (a visitor, a child): the note comes and the window is open on purpose.
- **Habit.** Whoever leaves with the dryer running every time gets a note every time and stops reading it. That is what `machines: false` is for.

**Paths**
- **Own:** `leaving.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), `schema.py`, `window_reminder.py` (J9), `switch.py`, `diagnostics.py`, `texts.py`, `translations/` and the README, with their tests; `tools/tv.py` and its test (J8); `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** step 2 is about as large as the airing reminder (work package 71): one module of 300 to 450 lines, more tests than code, one pull request.

**Open questions for the owner**

1. How soon: after 10 minutes, or safer and later? *Recommended: 10 minutes by day, the away delay at night, at once with "Leaving now".*
2. To whom? *Recommended: both phones, the same text.*
3. Should a running machine alone be worth a message? *Recommended: yes at first; switch it off if it comes with every load.*
4. An open window in summer too? *Recommended: yes, but only from a contact.*
5. May the note say that the TV is on? *Recommended: yes, only its name, by an entry in `also`.*
6. The lock screen: is the neutral text with the phones' own setting enough? *Recommended: yes. Set both phones so that the text shows only when unlocked.*
7. Answered: step 1 is built.
8. Answered on 24 December 2026: yes. The holiday's message (H7) says "The warm-up has begun." under the title "Heating", with the way to the dashboard and without the end of the holiday; when someone is home already it says "The rooms follow their schedule again."

### WP91 — A shared shopping list and the day's appointments

**State:** planned, waits for the owner's go-ahead. A guide that works without any code, and two steps, each one pull request.

**Is it worth it?** In three parts:

- **The list itself: nothing to build.** Home Assistant has it. The guide (step 0) is enough to try it for some weeks, and it should come first.
- **The list on the dashboards (step 1): worth it if the trial shows that both use the list.** It is small.
- **The appointments (step 2): not worth building now.** Appointments live in the phones' own calendars, which show them better and without the VPN. A calendar inside Home Assistant would be a second one to keep. An external one brings its titles into the home for every user, into the backups and near the wall. The only gain is the wall display. The step is planned below so that the decision can be made with its price known.

**Waits for:** the owner's trial of step 0. Step 1 for work packages 58 (the table of optional files), 70 and 79 (the wall card and the table of texts), all merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of what a visitor at the wall can see and do, and of every place an entry's text can end up.

**Goal.** Two people keep one shopping list, on both phones and on the wall. If wanted later, the wall and the dashboard also say what is on today.

**Background: what Home Assistant gives**

Read in Home Assistant 2026.12.2 and its frontend 20261125.5, and in the documentation, on 23 December 2026.

| Part | What it does | Source |
|---|---|---|
| Local to-do (`local_todo`) | Lists kept on the server, no account; add, change, tick, sort, delete, a due date and a note. One file per list, `.storage/local_todo.<name>.ics` | `local_todo/todo.py`, `__init__.py` |
| Shopping list (`shopping_list`) | The older kind, one list only; no advantage here | `shopping_list/manifest.json` |
| To-do lists in the sidebar | A page with every list, for every user | [To-do list](https://www.home-assistant.io/integrations/todo/) |
| The card `todo-list` | Add, tick, edit, clear; hides done entries on request | [To-do list card](https://www.home-assistant.io/dashboards/todo-list/) |
| Android widget | Shows a list and ticks entries; adding opens the app | [Android widgets](https://companion.home-assistant.io/docs/integrations/android-widgets/) |
| iPhone widget | Shows 2 to 12 open entries, ticks and adds; not on the lock screen; from iOS 17; iOS decides when it refreshes, every 15 minutes at best | [iOS widgets](https://companion.home-assistant.io/docs/integrations/ios-widgets/) |
| Share from another app | Both apps only fire the event `mobile_app.share` with a text or link; nothing puts it on a list by itself | [Sharing](https://companion.home-assistant.io/docs/integrations/sharing/) |
| Local calendar (`local_calendar`) | A calendar on the server, no account | `local_calendar/manifest.json` |
| Remote calendar (`remote_calendar`) | Reads a calendar from an address (`.ics`), read only, once a day | `remote_calendar/coordinator.py`, [Remote calendar](https://www.home-assistant.io/integrations/remote_calendar/) |
| Google Calendar, CalDAV | Need an account's access; ask every 15 minutes | `google/coordinator.py`, `caldav/coordinator.py` |
| The card `calendar` | Month, day, or the next 7 days as a list | [Calendar card](https://www.home-assistant.io/dashboards/calendar/) |

- **No rights per person.** The code of `todo`, `calendar`, `local_todo` and `local_calendar` asks nowhere for an administrator. Whoever has a login here can read, change and empty every list.
- **What is recorded.** The list's state is only the number of open entries; no entry is in an attribute (`todo/entity.py`). But each entry added, renamed or ticked is an action, and the recorder keeps the action with its text, up to 90 days (section 11). A calendar's attributes hold the title, place and times of the current or next appointment, and are recorded; only the description is not (`calendar/entity.py`).
- **Text on the cards.** The list card shows an entry's name as plain text, but its *note* as Markdown. The calendar's cards show title, place and description as plain text. (Read in the built frontend.)
- **What is missing:** the list on the system's own dashboards, a way to it from the wall, the recorder's exceptions and a guide.

**Local list or cloud list.** Recommended: local. It needs no account, no price and no provider that knows what a household buys. Its price is the shop: the phone needs the VPN there ([phone-and-remote.md](phone-and-remote.md)), and without a connection the list cannot be relied on. Lists such as Bring! or Todoist have apps of their own, with integrations in Home Assistant (`bring`, `todoist`); that way the provider sees the entries, and its login lies in Home Assistant and the backups. The file of step 1 takes any `todo` entity, so the choice can be changed later without a new release.

#### Step 0: the guide

**Deliverable.** A guide in `docs/` with, for both phones: create the list (Settings, Devices & services, Local to-do); find it in the sidebar; the widgets; the VPN by itself outside the home, with a test in a shop; "clear completed"; who can see it; what is kept and for how long; the trial's question at its end ("Did both of you use it in the shop?").

**Acceptance.** Each step tried on an Android phone and an iPhone by the owner. The names of buttons are those of the pinned version. The document check is green.

**Size:** one guide of about 100 lines, no code.

#### Step 1: the list on the dashboards

**Deliverables**

- **The file** `cave/household.yaml` in the state directory, optional, a row of the table in `ops/cave_ops/integrations.py` without an integration, as the plan's and the TV's. Keys: `version` (`1`), `shopping` (a `todo` entity) and `shopping_on_wall` (`true`). Any other key is refused; an error names the field.
- **The dashboard:** on the start view one tile with the number of open entries, which opens a page of its own, `/cave-heating/shopping`, with Home Assistant's `todo-list` card.
- **The wall card and the neon look:** one chip with the number, which opens the same page.
- **The recorder** leaves out the domains `todo` and `calendar`, in every home; the list in `cave_history.yaml` follows.
- **The documents:** a concept section at its end (the file, the page, the rules), also in the contract lists; sections 4.2, 4.4, 4.5, 6, 10 and 11; the guide.

No integration, no automation, no message and no entity of the system's own.

Decided against: a fixed entity id without a file. Every home would get the tile, and a cloud list or a second name would not fit.

**Rules**

- **X1 The list is Home Assistant's.** The system stores no entry, copies none and sends none.
- **X2 Everybody in the home may do everything:** see, add, tick, delete. Home Assistant has no rights per list, so the guide says: no surprise presents here, and nothing about health.
- **X3 The wall shows a number, no entry.** A visitor who taps it gets the page, and can read and change the list there; that is accepted for a shopping list, and `shopping_on_wall: false` takes the chip away. The wall's closed list of actions (section 10) does not grow: the chip only navigates, under `/cave-heating`.
- **X4 An entry is text.** The system's own cards and templates print the number only. The built-in card shows the entries, and a note there is Markdown; only somebody with a login can write one. Entries that come from outside are not taken: no automation listens to `mobile_app.share`, to a mail or to a message.
- **X5 What stays on the server.** The recorder keeps nothing of the list's state. The text of an added entry stays in the record of its action, up to 90 days, as every action of the home does (F5 says the same of the TV). Leaving out all actions would take the logbook's "who did it" from the whole home; that is not worth it for a shopping list.
- **X6 Backups.** The list is in every backup, the encrypted one outside the home included, and a deleted entry stays in the old ones. A restore brings back the list of that day.
- **X7 Nothing depends on it.** No list, a renamed one or one that cannot be read: the tile and the chip say so, and everything else goes on. The health check does not look at it.
- **X8 No message.** Nobody's phone rings because of an entry.

**Texts**

| English | German |
|---|---|
| Shopping list | Einkaufsliste |
| 5 to buy | 5 offen |
| Nothing to buy | Nichts offen |
| List not reachable. Look under Settings, Devices & services. | Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |

**Acceptance**

- The number for no entry, one, five and only ticked ones; the entity `unavailable`, `unknown` and missing; both languages; both dashboards and the neon look in the real browser at phone and tablet size.
- In a real Home Assistant with a local list: an entry added by one user appears on the open page of the other without a reload. Both tick the same entry within a second: it is ticked once, without an error that stays.
- An entry named `<img src=x onerror=…>`, `{{ states('sun.sun') }}` and one of 5,000 characters, and a note with a picture's address: no script runs, no template is rendered, the page stays usable. If the browser asks for the picture, the test records it and the guide says it.
- A test over the wall's configuration and markup finds no entry's text, and section 10's test shows the same closed list of actions as before.
- After ten entries were added and ticked, the database holds no state of the list, and the rows of the actions are the only place with their text.
- The list survives `cave backup` and `cave restore`. A list file cut off in the middle leaves Home Assistant, the heating and the dashboards working.
- A home without the file has unchanged golden files. `apply`, `update`, `restore` and `status` know the file through the table. `make check`, the pipeline and the server rehearsal are green.

**Risks**

- **The list is not reachable in the shop.** Then nobody uses it, however good the tile is. That is why the trial comes first.
- **A power cut while it is saved.** Home Assistant writes the list's file in place (`local_todo/store.py`), so a cut at that moment can leave half a file, and the list then fails to load. The way back is the file from the last backup; the guide says how.
- **Somebody empties the list by mistake.** There is no undo but the backup.

**Paths**
- **Own:** `household` in `ops/cave_ops/` and `tools/`, their tests, the guide of step 0.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and the commands `apply` and `demo` in `ops/cave_ops/`; `tools/render_dashboard.py`, its table of texts and golden files; the wall card; `homeassistant/configuration.yaml` and the package `cave_history.yaml` (the recorder); `sim/demo/`; `CLAUDE.md`, `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, this file.

**Size:** small, one pull request: a validator of about 100 lines, a view, a tile and a chip, and more tests than that.

#### Step 2: the appointments, an option that is off

Not recommended now (above). It is off until `household.yaml` names a calendar.

**Deliverables**

- **Two keys** in `household.yaml`: `calendars`, 1 to 6 `calendar` entities, and `appointments_on_wall`: `none` (default), `time` or `title`.
- **The dashboard:** a page `/cave-heating/appointments` with the `calendar` card as a list of the next 7 days, today first, and a tile on the start view that opens it.
- **The wall:** nothing (`none`), "Next at 15:00" (`time`) or that with the title (`title`), as a chip that opens the page.
- **One generated automation** that asks the calendars anew once an hour from 06:00 to 22:00 (`homeassistant.update_entity`), because a remote calendar is otherwise read once a day and an appointment made this morning would be missing until tomorrow.
- **The guide:** which calendar to choose, and the rules below in plain words.

**Rules**

- **X9 External is a choice, with a price.** A local calendar sends and fetches nothing. For an external one the guide recommends an address (`.ics`) of a calendar made for this purpose, which both people fill and which holds only what may be seen at home:

  | | What leaves the home | What comes in |
  |---|---|---|
  | An address | The secret address and the home's IP address, at each fetch: the provider sees that and when it is read | The whole calendar: titles, places, descriptions, past and future |
  | Google or CalDAV | The same, and an access that may reach more than this calendar | The calendars chosen |

  The address is a password: whoever has it reads the calendar. It lies in Home Assistant's own entry and so in every backup. It is never written into `household.yaml`, a log or the repository.
- **X10 Everybody in the home sees every appointment,** on the page and in Home Assistant's own calendar page. A calendar of work or health does not belong here.
- **X11 The wall shows nothing by itself.** A visitor who reads "Next at 15:00" learns when somebody goes out, so even `time` is a choice. With `none` there is no chip at all. The page can still be opened from the dashboard on that tablet; the guide says so.
- **X12 A title is a stranger's text,** because anybody can send an invitation. The wall card folds it, cuts it at 60 characters and shows it as text, as F4 does for the TV. No own card shows a place, a description or a link. No template and no message gets a title.
- **X13 No calendar of this kind steers the home.** `apply` refuses a calendar that `holiday` in `heating.yaml` names too (H1): otherwise an invitation with the right word in its title would cool the flat down. The files are checked together.
- **X14 The next one only.** A calendar's state knows one appointment, the current or the next, so an all-day one can hide a later one on the wall. The chip therefore never says "nothing today"; it is absent. The page has them all.
- **X15 No reminder.** The phones do that. The bins stay with work package 81, because their calendar names the address.
- **X16 Old news is marked.** If a calendar is unavailable, the tile says "Calendar not reachable", and never "no appointments".

**Texts**

| English | German |
|---|---|
| Appointments | Termine |
| Next at 15:00 | Nächster um 15:00 Uhr |
| Next today, all day | Heute, ganztägig |
| Calendar not reachable. Look under Settings, Devices & services. | Kalender nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |

**Acceptance**

- One and two calendars, a timed, an all-day, a running and a cancelled appointment, one over midnight, the days of the clock change, in both languages; `none`, `time` and `title` on the wall.
- With `none` and `time` no title is in the wall's configuration, markup or a request of the page. (Home Assistant sends every entity's state to every logged-in browser, the title among its attributes; the test and the guide name this limit.)
- Titles with markup, a template, a link and 5,000 characters: shown as text and cut on the wall; on the page no script runs.
- After a day with ten appointments the database holds no title and no place. A backup holds the address, and no log at the level of the installation does.
- A calendar named in `holiday` too is refused by its field. A server that gives an error, nothing, or 10 MB: the heating and the dashboards go on.
- The automation asks 17 times a day and not at a start or reload. A home without `calendars` has no automation and unchanged golden files.
- No test and no demo contacts a real calendar. The pipeline and the server rehearsal are green.

**Risks**

- **The secret address leaks** through a backup or a shared screen. It is ended by making a new one at the provider.
- **A very large or hostile calendar** is read by Home Assistant's own library, not by this system; the test above shows what happens and does not repair it.
- **Two truths.** With a local calendar the phones' own calendars do not know the appointments; with an external one a change shows up to an hour late.

**Paths:** step 1's, and the generator's automation with its tests.

**Size:** small to medium, one pull request; the wall's rules and tests are the larger part.

**Open questions for the owner**

1. Try the list with the guide first, and build step 1 only if both use it? *Recommended: yes.*
2. Local, or a cloud list with an app of its own? *Recommended: local, if the VPN on both phones switches itself on outside the home. If not, a cloud app is the better choice, and nothing needs building.*
3. May visitors open the list from the wall? *Recommended: yes.*
4. Should "Share" on the phone put a text on the list? *Recommended: no. It would need an automation that takes any text, and typing the entry is as quick.*
5. Are the appointments wanted on the wall at all? *Recommended: not now.*
6. If yes: whose calendar, and may its provider see when the home reads it? *Recommended: a shared calendar of its own, by its address, with nothing on the wall but the time.*

### WP93 — Care by use

**State:** planned on 23 December 2026; the owner's go-ahead was given on 23 December 2026. One pull request.

**Waits for:** work packages 25 (`cave_cooling`), 55 (`cave_laundry`), 73 (the messages' language), 79 (the dashboard's words) and 84 (the list of runs, Y6). All are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a count that is lost or begins again without a press, and for the message that comes twice.

**Goal.** A reminder that a machine needs care after real use, not after a date: "Dryer has run 30 times since this count began. Clean the heat exchanger." The laundry's machines count runs, the air conditioner counts hours. Somebody says "Done", and the count begins again.

**Background, read in the code**

- **Runs exist and are kept.** `cave_laundry` records every run that ended, done or stopped, once and for good in `.storage/cave_laundry.runs` (`runs.py`, Y6), also the last one before a stop (`_record_runs` at the start). Each line has the machine and the moment it finished. A run shorter than `min_run` is none (L3). So the count needs no counter: it is the number of the machine's lines after a moment.
- **The unit's hours do not exist in a usable form.** `cave_costs` records hours cooled (`CoolingHours`), but only in a home with cooling costs, only in the mode `cool`, and also the time while Home Assistant was stopped. A filter collects dust whenever the fan runs. `cave_cooling` hears every report of the unit (`unit_report`, `UnitReport.on`: any mode but `off`) and can count them itself. It stores no hours yet.
- **The measured devices of `cave_costs` have no count.** Their counters are read by the hour: that gives kWh, neither runs nor hours in use. They stay out, as does every machine without a plug or a climate entity: it gets nothing.
- **"Emptied" is the pattern for "Done"** (L4): a button entity, and a phone action that names the machine and the moment it belongs to, so that an old message does nothing. `cave_cooling` has neither a listener for `mobile_app_notification_action` nor buttons on its messages; it gets both.
- **No quiet hours exist for all messages.** Each feature has its own; this one takes 08:00 to 21:00, as work package 88 does (Q9).

**Decided in this plan: no new integration.** Each count stays where its use is measured. What both need is one small module `care.py`, the same file in both, held identical by a test as `month_days.py` is. An integration of its own would need a home file, a store, a card and a place in `apply`, `update` and `restore`, only to read what these two know.

**Deliverables**

- **The module** `care.py`, without Home Assistant: the entries of the file and their checks, one entry's stored state, whether it is due, whether and when to tell (L11), and the phone's action. And in `cave_cooling` a pure module `hours.py` for L10.
- **The key** `care` (below) in `laundry.yaml` per machine and in `cooling.yaml` per room.
- **Two entities per entry**, on the machine's or room's device: `binary_sensor.cave_laundry_<machine>_care_<id>` and `button.cave_laundry_<machine>_care_<id>_done`; for the cooling `binary_sensor.cave_cooling_<room>_care_<id>` and `button.cave_cooling_<room>_care_<id>_done`. The sensor is on while the care is due, has no device class, and carries `count`, `every`, `unit` (`runs` or `hours`) and `since` (the moment the count began). It is named by the task, the button "Done: `<task>`". Both leave the registry with their entry, and only then: `_remove_entities` of the laundry looks at the machine alone and has to look at the entry too, and `_remove_stale` in the cooling's `__init__.py` works from the fixed `ENTITY_KEYS` and has to keep the care entities.
- **The message** (L11, L12) with the button "Done".
- **The dashboard:** on "More", in the laundry's card and the cooled room's card, per entry a line "Clean the heat exchanger: 12 of 30 runs since 3 May", marked as due when it is, and the button "Done" behind a confirmation. On the start view a line per entry only while it is due; a tap opens "More". Nothing on the wall, the neon look and the plan.
- **The demo:** the dryer and the cooled room get one entry each, with numbers the demo does not reach.
- **The documents:** concept sections 14.3 (C13), 14.5, 17.3 (L9 to L14) and 17.4 (contracts); both READMEs; `docs/laundry.md` and `docs/cooling.md`, a section each "When it needs care"; `docs/messages.md`; `docs/dashboard-and-notifications.md`.

**Configuration**

```yaml
machines:
  - id: dryer
    # ...
    care:
      - id: heat_exchanger
        task: Clean the heat exchanger
        every_runs: 30        # an example; your number is in the machine's manual
```

In `cooling.yaml` the same under a room, with `every_hours`. `care` is a list of 1 to 5 entries; absent, nothing of this package exists for that machine or room. Refused, each with its field, `machines[0].care[1].every_runs`, or, for the cooling, the room and `care[1].every_hours`:

| Key | Required | Refused |
|---|---|---|
| `care` | no | anything but a list of 1 to 5 mappings |
| `id` | yes | anything but lower-case letters, digits and single underscores, beginning with a letter and not ending with an underscore, at most 30 characters; one used twice in the same `care` |
| `task` | yes | an empty text, one with a character that does not print, one longer than 60 characters. The owner writes it in the household's language; a full stop at its end is dropped |
| `every_runs` (laundry) | yes | anything but a whole number from 2 to 1000 (`true` is none) |
| `every_hours` (cooling) | yes | anything but a whole number from 10 to 10000 |
| any other key, the other file's `every_...` too | | as an unknown field |

There is no default number and no suggestion by kind of machine. **The guide says where the number is:** in the manual's chapter on care or cleaning, under the maker's name and the exact type from the rating label. Where the manual gives weeks, count a usual week's runs once and multiply. Where it says "when needed", choose a number, look at the part at the first message and correct it. A machine that shows its own reminder needs no entry.

**Rules** (L9 to L14 in concept section 17.3; C13 in 14.3 says that L9 and L11 to L14 hold for the cooling, and holds L10)

- **L9 What a run is.** Every run of Y6, done or stopped: a run cut short has used the machine too. The count is the number of the machine's lines with `since` < finished <= now. A line dated ahead of the clock does not count. So a run that is under way at "Done" belongs to the new count, and one that had finished but was not told yet belongs to the old one. Two programs closer together than `stop_after` are one run, as everywhere.
- **L10 What an hour is.** The time between two looks at the unit, when it was on at the first, in any mode. The runtime looks at every report and, while the unit is on, at least every 15 minutes. The look has a timer of its own in the runtime. It reads the unit's state and calls neither `_evaluate` nor `RoomLogic`; `next_wakeup` stays as it is. One interval counts at most 30 minutes and never less than nothing: a step of the clock forward adds at most 30 minutes, a step back nothing. While the unit cannot be reached or Home Assistant is stopped nothing is counted, and the first look after a start counts nothing backwards. Whole hours are shown, rounded down. Each entry keeps its own seconds, and "Done" sets them to zero.
- **L11 Told by use, not by the day.** A care is due from the moment the count reaches the number until "Done". With `told`, the count it was last told at, it is told when count >= number and (`told` is null, or `told` < number, or count >= `told` + number). With 30 that is at 30 and at 60; one that waited for 08:00 and was told at 31 comes next at 61. A changed number is judged by the same rule and sends no second message at once unless the rule says so. Only from 08:00 until before 21:00 local time; due outside, it is told at the next 08:00 with the count of that moment, if it is still due. Nothing before Home Assistant has started. `told` is stored, and the store awaited (`async_save`), before the message is sent, so a restart repeats nothing. A stop between the two loses that message; the sensor and the start view still show the care as due.
- **L12 The message** goes the way the integration's others go: the laundry's `recipients` or the helper's phone, the cooling's always to the helper's phone. Id `cave_laundry_<machine>_care_<id>` or `cave_cooling_<room>_care_<id>`, the button "Done", not on the TV (F14). It replaces nothing and does not touch "is done": right after a run there can be two messages, each with its own button. It holds no date and no time.
- **L13 "Done"** is said by the button on the dashboard or on the message, by everybody who sees one of them, as "Emptied" is. It begins the count at zero, also before the care is due, ends the sensor, and removes the message as `Dismiss` does in each integration. The phone's action is `CAVE_LAUNDRY_CARE:<machine>|<id>|<since>` or `CAVE_COOLING_CARE:<room>|<id>|<since>`, `<since>` in whole seconds: it acts only on the count it was sent for, so a second phone's press or an old message does nothing.
- **L14 What is kept.** Each integration has a store of its own, `.storage/cave_laundry.care` and `.storage/cave_cooling.care`, version 1, read through `stored.py`: per entry `since` and `told` (the count it was told at, or null), for the cooling also its seconds (L10). A `told` above the count is forgotten.
  - A new entry begins at zero at the first start with it. Runs from before are not counted, since nobody knows when the last care was. After an unreadable part, that entry begins anew, reported as every stored part is.
  - Another number or another `task` keeps the count; another `id` is a new entry at zero. Entries missing from the file are written back unchanged at each save. So one taken out and put back goes on: the laundry counts the runs in between, the cooling not its hours.
  - The laundry's count follows from the list of runs, and no count is kept beside the list; a run that ended while the clock was ahead can be listed twice after a restart (Y6), and is then counted twice at most once. Runs the list itself has lost are missing in the count. A `since` ahead of the clock at a start counts as now, as L7 has it. The cooling writes its seconds at least every 15 minutes while the unit is on, when it goes off, at "Done" and at a stop: a crash loses at most that.
  - An update and a restored backup bring both stores as they were; what ran after the backup is missing, in the list of runs too. An older release leaves the stores alone but does not know the key `care` and refuses the whole file: no laundry, or no cooling, until `care` is taken out. The guide names this and says to take it out before going back by hand.
- **It only tells.** L1 and C2 stay as they are: no machine and no unit is switched, held or slowed because care is due, and no other rule reads these entities.

| Text | English | German |
|---|---|---|
| Laundry | {name} has run {count} times since this count began. {task}. | {name} ist seit Beginn der Zählung {count}-mal gelaufen. {task}. |
| Cooling | {name}: the air conditioner was on for {count} hours since this count began. {task}. | {name}: Die Klimaanlage war seit Beginn der Zählung {count} Stunden an. {task}. |
| Button | Done | Erledigt |
| Card, runs | {task}: {count} of {every} runs since {day} | {task}: {count} von {every} Läufen seit {day} |
| Card, hours | {task}: {count} of {every} hours since {day} | {task}: {count} von {every} Stunden seit {day} |
| Card, due | due now | jetzt fällig |
| Confirmation | Is it done? The count begins at zero again. | Ist es erledigt? Die Zählung beginnt wieder bei null. |

**Built so that it stays cheap.** The laundry reads its list of runs for the count at a start, when a run is added and at "Done", not at every power reading; the entities show the kept number.

**Acceptance**

- **L9:** 29, 30 and 31 runs; a stopped one counts; one shorter than `min_run` and another machine's do not; "Done" during a run, and between a run's end and its message; a run dated a day ahead: "Done" still gives zero.
- **L10:** cooling, fan only and dry count, off does not; an interval of 29 and of 31 minutes; a clock put forward by a day adds at most 30 minutes, put back nothing; an outage, once reported, and a stop of Home Assistant add nothing; a unit that reports nothing for hours counts through the 15-minute look.
- **L11:** with 30, over 95 runs exactly three messages (30, 60, 90) and none more from days going by; due at 20:59, 21:00, 07:59 and 08:00; due at 22:00 and "Done" at 23:00: none in the morning; due at 22:00 with a run more before the morning: told at 31, next at 61; told at 30 and the count at 35, the number raised to 50: next at 50, lowered to 10: next at 40, neither at once; never told and the count at 25, lowered to 10: told at once; the two days of the clock change; a restart just before and just after the message: one message; a stop between the store and the message: none, and the sensor is on.
- **L12, L13:** each button; two phones, the second press does nothing; the message of the count before does nothing; a press before it is due; another app's action; with `recipients` one that fails does not keep it from the others; the notification is gone from Home Assistant afterwards. "Emptied" does not touch the count, and "Done" does not empty the machine.
- **L14:** first start with a list of 100 old runs: zero, no message; another `task`, another `id`; an entry out of the file, a save, and in again, in both integrations; the list of runs unreadable with `told` 30: told again at 30, not at 60; a restart, an unreadable store (kept aside, the rules of the laundry and the cooling go on), a store put back from before.
- Every line of the refusal table names its field, in both files. The files of the release before are accepted unchanged.
- `tests/cave_laundry/test_never_switches.py` passes with a home that has `care`; a test of the cooling shows that the commands to the unit are the same with and without `care`, due or not, over a time long enough for several looks (L10).
- Both copies of `care.py` are identical (`test_care.py`, new among the laundry's tests). All texts exist in both languages; the card, with a task that holds Markdown and template characters, shows them as plain text.
- The generated dashboard: the lines, the confirmation, the start view's line only while due, nothing on the wall. A home without `care` has no new entity, no new store and unchanged golden files.
- `make check`, the pipeline and, where it runs, the server rehearsal are green.

**The owner's checklist** (results stay private): the number from each manual; the part cleaned once and "Done" pressed, so that the first count begins with a clean machine; after some days of cooling, the hours compared with the unit's history in Home Assistant.

**Risks**

- **The count is a lower bound.** A run while the server or the plug was away is not known. A message can come late by that much, and early only after a clock that was ahead.
- **"Done" by mistake** costs one interval; there is no undo. The dashboard asks first, the phone does not.
- **A number that is too small** makes a message nobody reads. The guide says to correct it at the first look at the part.
- **Another machine behind the same plug** keeps the old count until "Done" is pressed; the guide says so.

**Not part of it:** care by date (a calendar does that), a list of past care, devices of `cave_costs`, the garage door, a wear estimate from kWh, ordering parts, and holding a machine until it was cleaned.

**Paths**

- **Own:** `care.py` in `custom_components/cave_laundry/` and `custom_components/cave_cooling/`, `hours.py` in the second, and their tests, among them `test_care.py` in `tests/cave_laundry/`, which holds the copies identical.
- **Shared:** in both integrations `__init__.py`, `schema.py`, `runtime.py`, `const.py`, `button.py`, `texts.py`, `translations/`, the README, and `binary_sensor.py`, with their tests (both `entity.py` stay unchanged: their base classes take any entity ID and key); `custom_components/cave_cooling/logic.py` (buttons on `Notify`, no rule); `tools/render_dashboard.py`, its table of texts and golden files; `sim/demo/laundry.yaml` and `sim/demo/cooling.yaml`; `docs/concept.md`, `docs/laundry.md`, `docs/cooling.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** one pull request: about 400 lines in the two integrations (`care.py` about 120 of them, twice), 60 in the generator, and twice as many tests.

**Open questions for the owner** (the builder takes the recommendations)

1. Tell again when it is forgotten? *Recommended: yes, after the same use once more, never by the day.*
2. A line on the wall display while a care is due? *Recommended: no. The start view on the phone has it.*
3. May everybody in the household press "Done"? *Recommended: yes, as with "Emptied".*
4. Does a run that was stopped count? *Recommended: yes.*
5. Count the air conditioner's hours in every mode, or only while it cools? *Recommended: in every mode, because the fan draws air through the filter in each.*

### WP94 — Air too dry

**State:** planned on 23 December 2026; the owner's go-ahead was given on 23 December 2026; built, in review. One pull request.

**Is it worth it?** A little, and only because it is small. No German authority sets a lower limit for a home, and the hint itself moistens nothing: what it can change is a window left open for long in the cold and a room kept warmer than needed, and both also save heat. Expect a few messages a winter, or none. A home that would not act on it should leave the block out.

**Waits for:** work packages 43 (the guard's rooms and readings), 71 (the pattern, `recipients`), 73 (the messages' language) and 87 (what the summer hints say, `script.cave_notify_clear`). All are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the room that is told "air" and "air less" at once, and for a missing reading that counts as dry.

**Goal.** In cold weather, when a room's air has been below a limit for days, one message names the dry rooms and says what helps.

**Background: the sources** (all read on 23 December 2026)

| What | Source |
|---|---|
| The humidity in homes should lie between 30 and 60 %. Where the air is too dry in winter, a lower setting of a ventilation system is mostly enough to raise it. | Umweltbundesamt, [Lüftungskonzeptionen, Teil II: Wohngebäude](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/fb_anforderungen_an_lueftungskonzeptionen_in_wohngebaeuden_bf.pdf), pages 14 and 38 of the PDF |
| For schools the same range; in winter it can drop to about 20 to 25 % for a short time. | Umweltbundesamt, [Lüftungskonzeptionen in Unterrichtsgebäuden](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/uba_empfehlungspapier_lueftung_unterrichtsgebaeude_final_bf.pdf), page 10 of the PDF |
| For workplaces there is no minimum and none is intended. In winter most offices without humidifiers are below 30 %. 2 K cooler air has about 5 points more humidity. | Bundesanstalt für Arbeitsschutz und Arbeitsmedizin, [Einfluss niedriger Luftfeuchten](https://www.baua.de/DE/Angebote/Publikationen/Fokus/Luftfeuchte.pdf?__blob=publicationFile&v=2), December 2024, pages 2 and 7 |
| Outdoor air of 80 %, warmed to 20 °C, has 9 % if it came in at -10 °C, 21 % at 0 °C and 42 % at 10 °C. Spun laundry gives off 50 to 200 g of water an hour, house plants 1 to 5 g, more with many. The guide advises against drying laundry in humid rooms in the cold season, and asks to air when it dries in a closed one. | Umweltbundesamt, [Schimmelleitfaden](https://www.umweltbundesamt.de/system/files/medien/4031/publikationen/240513_uba_fb_schimmelleitfaden_0.pdf), pages 56 to 58 and 77 of the PDF |

- **So 30 % has a source and 35 % has none.** 35 % is this plan's margin above it: a hint while something can still be done, and room for the error of a cheap sensor. "For days" has no source either; three days is a choice. The guide says both.
- **Plants are left out of the advice:** a few grams an hour do not show in a room.
- **Laundry is advice for dry rooms only,** as this message names them. The guide page says so, with the source's two warnings.

**Background: read in the code**

- `DayMeans` and `DayClock` in `summer.py` make a day's time-weighted mean with a coverage, days of 23 and 25 hours, a value that counts only until its sensor is stale, and a state that survives a stop, whose time counts as unknown. Nothing in them but words is about temperature: imported, not copied or changed.
- The completed outdoor days are in `SummerMode.days`, also without a `summer:` block. `SummerHintsFeature._warm_day` finds yesterday's there.
- The guard (`mould.py`) has each covered room's level, `risk` with the present readings, and `in_force`. `level` is kept for up to 3 hours without readings (M6), so whether it is known now is read from `risk`, which is then `None`. "High humidity" leaves its rooms out (M11). The airing reminder's `last` has the day, the result and the rooms it named.
- `_send_stored` in `runtime.py` first writes the state file and sends afterwards. A removal that falls in between would reach the phone before the message does (DA9).
- **Dry air and a damp wall can occur together:** at 21 °C and 34 % in the room and -20 °C outside, the guard's coldest wall is at about 75 %. So a rule has to say who wins (DA5).

**Deliverables**

- **A pure module** `dry_air.py`, tested without Home Assistant, and `DryAirFeature` in `builtin_features.py`, listed in `runtime.py` directly after the airing reminder (DA5 needs that order).
- **The configuration,** an optional block `dry_air:` (below).
- **The entity** `switch.cave_dry_air`, on at first, kept across restarts; it governs messages only. Attributes: `rooms` (the ids that take part), `dry` (the ids that are dry now, DA3) and `last` (`date` and `rooms` of the last message sent, or nothing).
- **A small helper** in `runtime.py`, yesterday's outdoor mean or `None`, which `_warm_day` then uses too, with the same result as before.
- **The dashboard:** the switch on "More" after the other reminders' (`_reminder_cards`). Nothing else: the rooms already show their humidity.
- **The documents:** concept sections 5.1 and 5.2 (contracts), 6 and a new subsection at the end of 5; the README, the page of all messages, `docs/dashboard-and-notifications.md` (the message, the sources, what helps and how little), and in `docs/operations.md` the key among those to remove before going back to an older release.

**Configuration**

| Key of `dry_air` | Meaning |
|---|---|
| `below` | 35 %, a number from 20 to 40: a day whose mean is below this is a dry day. |
| `days` | 3, a whole number from 2 to 7: how many dry days make a room dry. |
| `recipients` | As the airing reminder's (A7). |

`dry_air: {}` takes every default. The validator refuses, naming the field:

- `dry_air` without `mould` ("needs the mould guard, which supplies the rooms and says which are damp") and without `outdoor_temperature` ("needs outdoor_temperature, to know the cold days");
- `dry_air.below` and `dry_air.days` outside their bounds or of another type, `true` and 2.5 days among them;
- `dry_air.recipients` as `airing_reminder.recipients`; an unknown key.

**Rules**

- **DA1 Which rooms.** Those the guard covers (M1), heated and watched, but not one marked `damp_in_summer`, whose own message may say the opposite. So a bathroom or kitchen with `mould: false` is left out, and "High humidity" leaves out every room of this package (M11) while `cave_heating` runs.
- **DA2 The day's figure** is the mean of the room's humidity over a local calendar day, weighted by time (S1): `DayClock(ONE_DAY, ...)`, whatever `summer_day` says. It is valid when the sensor had a fresh reading (M2) for at least 75 % of the day. So half an hour of airing moves it by less than half a point, and an hour's shower by about two. The time Home Assistant was stopped or starting counts as unknown.
- **DA3 A room is dry** when yesterday is valid and its last `days` valid days, all among the last `days` + 2 calendar days, each have a mean below `below`. These days are counted by their date, not by the entries kept. A day that is not valid is skipped: it is neither dry nor humid. The room stays dry until a valid day has a mean of at least `below` + 3, or until none of the last `days` + 2 days is valid. A room with another humidity sensor in the file begins anew. The limits here and in DA4 are compared with the tolerance `airing.py` uses (`_TOLERANCE`, 1e-9), so that a mean of exactly 35.0 % is not dry, one of 38.0 % ends it and 10.0 °C is not cold.
- **DA4 Only on cold days.** The home mode is not `off`, and yesterday's outdoor mean is valid and below 10 °C, and below `day_from` where the summer hints are configured. (Outdoor air of 10 °C and more rarely makes a room this dry, see the table.) So on a day of the summer hints (E2) nothing is sent. Without yesterday's mean nothing is sent.
- **DA5 Damp wins.** When the message is sent, a room is held, which means not named, while one of these is true:
  - the guard's level for it is not `low`, or not known now;
  - its "Mould risk" message is in force;
  - today's "Airing" message named it.
- **DA6 One message a dry spell.** The home's spell begins when a room becomes dry and ends when none is. In each spell one message is sent, at the first evaluation between 08:00 and 21:00 at which somebody is home (A1), no holiday is in effect and DA4 and DA5 leave a room. It names every dry room not held whose mean of yesterday was below `below`, driest first, at most five and the number of the others. If every dry room is held, or was between `below` and `below` + 3 yesterday, nothing is sent and the spell stays untold. A room that becomes dry later in the spell is not told; the switch shows it. Between two messages lie at least 14 days, also across spells.
- **DA7 What it says.** Title "Dry air", id `cave_heating_dry_air`, the button "Open dashboard" as A7 has it, not on the TV. The figures are yesterday's means, in whole percent.
  - "The air has been dry for days: Room A about 31 %, Room B about 33 %. When it is cold outside, air only briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, or laundry drying in the room, raises the humidity a little."
  - "Seit Tagen ist die Luft trocken: Raum A etwa 31 %, Raum B etwa 33 %. Lüfte bei Kälte nur kurz und mit weit geöffnetem Fenster: Langes Lüften macht die Räume trockener. Ein Grad weniger oder Wäsche, die im Raum trocknet, erhöht die Feuchte etwas."

  It says nothing about health, names no time to air and asks nobody to open a window. So it needs no hold for a weather warning (A10) and cannot contradict advice about when to air (work package 95).
- **DA8 How it ends.** The message is removed without a sound from the interface and every recipient's phone (`script.cave_notify_clear`):
  - as soon as a room it named is no longer dry, is named by today's "Airing", has its "Mould risk" in force, or has left the file;
  - when the home mode is `off`, or yesterday's outdoor mean is known and not cold (DA4);
  - when the switch is turned off or the block is removed;
  - at the latest 7 days after it was sent.

  A level that is only `elevated`, or `high` for less than the guard's `high_for`, does not remove it: no message speaks against it yet, and one shower would otherwise take away the only message of the spell. No message tells the end, and it is not sent again in that spell. The check runs in the same evaluation as the guard's and the airing reminder's and after them, so for one room this message and one that asks to air never stand together from the same day. Yesterday's "Airing", which speaks of its own morning and which nothing removes, is not counted.
- **DA9 A restart sends nothing twice.** The state file keeps under `dry_air` the switch, each room's sensor, running day, the days of the last `days` + 2 dates and whether it is dry, whether this spell was told, `last`, and whether that message still stands. All this is stored before the message goes (`_send_stored`). A message removed between the storing and the sending is not sent: `_send_stored` takes an optional check for that, asked before it sends, and its other callers stay as they are. A date ahead of the clock counts as today. After a restart the message is not shown again in the interface; the copy on the phone stays, and DA8 still removes it. The diagnostics leave out `last`, whether the message stands and whether the spell was told, as A9 does.
- **DA10 It only tells.** No target, mode, schedule or level changes, and no rule of the guard, the airing reminder or the summer hints. While the switch is off the days are still counted. An error is caught by the interface's guarded helper and tried again after five minutes, as the airing reminder's.

**Acceptance** (invented figures; each rule a test that can fail)

- Three days at 34.9 % are dry, at 35.0 % not; two dry days are not enough. The end at a mean of 38.0 %, not at 37.9 %.
- Half an hour at 15 % on a day at 36 % (mean about 35.6 %) makes no dry day. An hour at 80 % on a day at 34 % (mean about 35.9 %) does not end a spell.
- An hour at 80 % in a named room leaves the message standing, though the guard's level is `high` meanwhile. After two hours of `high` (`high_for`) "Mould risk" comes and this message goes, in the same evaluation.
- A sensor silent for 7 hours beyond `sensor_stale` makes the day not valid, for 5 hours it stays valid. Dry, missing, dry, dry is dry, and so it is when a day has no entry at all; three dry days of which one is six days old are not; yesterday missing is not judged; no reading for a week ends the room's dry state. A humidity of 0 or 101 % is no reading.
- A restart on each day of the count, and one with a stop of 7 hours; one while the message stands, which shows nothing anew and after which DA8 still removes it from the phone; the 23 and 25 hour days; another sensor in the file.
- Yesterday's outdoor mean at 9.9 and 10.0 °C, missing, and `day_from: 5`; the home mode `off`.
- Every line of DA5, each with a room that would otherwise be named, and beside it a second dry room that is; a level kept from before with no reading now holds the room. Every dry room held: nothing is sent, and the message comes in the same spell once one is free. The case of -20 °C from the background: "Airing" may name the room, this package does not.
- **Never both:** a simulated winter with cold spells, showers, airings and drop-outs, where after every evaluation no room named by this message has a "Mould risk" in force or is named by an "Airing" of the same day. The test fails with DA8's check on the two taken out. And every room of `rooms` is one that "High humidity" leaves out (the attribute `rooms` of `switch.cave_mould_protection`).
- One message for two rooms dry on the same day; none for a third two days later; the first message on day 0, its spell ended on day 5, a new one on day 9 that lasts: the second message on day 14, not before.
- 07:59, 08:00, 21:00 and 21:01; nobody home until 10:00; a holiday; a stop between storing and sending; a removal between the two, after which nothing reaches the phone.
- Each way DA8 ends the message, once for each recipient, and that it does not come back in the same spell.
- Each refusal by its field; both bounds accepted. Both texts through the language setting, with one room, two, and more than five.
- A home without the block has no entity, no key in the state file and unchanged golden files; the tests of the guard, the airing reminder and the summer hints pass unchanged. `make check`, the pipeline and, when it runs, the server rehearsal are green.

**The owner's checklist** (results stay private)

1. Add `dry_air: {}` to `heating.yaml` and run `./cave apply`; the switch is on "More", and its `rooms` are the expected ones.
2. After four days, compare `dry` with the rooms' humidity graphs.
3. At the first message: is it right, and is it of use? If it comes too often, set `below: 30`.

**Risks**

- **It tells too often.** In a cold winter a flat may be below 35 % for weeks. DA6 keeps that to one message a spell and one in 14 days; `below: 30` is the sourced figure.
- **A sensor that reads low** makes a room dry that is not. Two sensors side by side for a day show it; the guide says so.
- **Laundry in a room raises mould's chance** where walls are cold. The room is named only while the guard calls it `low`, and the message goes when the guard or "Airing" tells of the room.

**Not part of it:** a sensor or card of its own for each room, a humidifier or its control, a second message in a long spell, the outdoor dew point (the advice says "when it is cold outside", which stays true), a change to any rule about damp.

**Rough size:** small, one pull request: about 300 lines of module and feature, 60 of schema, switch and texts, twice that in tests.

**Paths:**
- **Own:** `dry_air.py` in `custom_components/cave_heating/`; its tests `test_dry_air*.py` in `tests/cave_heating/` (the pure module's, Home Assistant's and the schema's); a golden home for the switch in `tests/tools/`.
- **Shared:** there `builtin_features.py`, `runtime.py`, `const.py`, `schema.py`, `switch.py`, `diagnostics.py`, `texts.py`, `translations/` and the README; `tools/render_dashboard.py` with its table of texts; `tests/cave_heating/test_schema.py` (the list of keys) and `tests/docs/contracts.py`; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, this file.
- **Beside work package 95** (pollen), which touches most of the same shared files: neither needs the other, and the order does not matter. This package only adds there (a class at the end of `builtin_features.py`, one line in the list, one block in the schema, one switch) and leaves `airing.py`, `summer_hints.py` and `mould.py` alone; its only changes to existing code are `_warm_day` and the optional check of `_send_stored`. The second to merge rebases, takes the next free subsection of concept section 5 and generates the golden files anew.

**Open questions for the owner** (the builder takes the recommendations)

1. 35 or 30 %? *Recommended: 35, as proposed, for an early hint; 30 is the figure with a source and the one to set if it comes too often.*
2. How many days? *Recommended: 3.*
3. Another message when a spell lasts for weeks? *Recommended: no.*
4. Should a room with `mould: false` take part? *Recommended: no; those are the rooms with steam, and "High humidity" speaks of them.*

### WP96 — A dryer's short run

**State:** built, in review. One pull request.

**Waits for:** work packages 55 (`cave_laundry`), 73 (the messages' language) and 84 (the list of runs, Y6). All are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message that claims a fault, and for one that comes twice.

**Goal.** The household hears of a dryer that probably needs a look (door not shut, water container full, lint filter), so that the laundry is not found wet hours later.

**Why the length proves nothing.** Runs differ several times over in length by program, so no average is compared. A dryer with a moisture sensor ends after a few minutes when the laundry is dry already: typically when somebody starts it again after a finished run, to be sure. A broken-off run looks the same, so the message never says that it broke off, and is calm after a done run.

**The missing turn, considered and dropped.** A second rule was to doubt a longer run after which the drum did not turn (crease protection), on a machine seen turning before. A complete program can end without a single turn, so a missing turn says nothing about a fault, and the rule was not built.

**Built**

- The key `tell_short_run`, per machine, a dryer's only, off unless `true` (concept sections 17.3, L15, and 17.4).
- L15: a run below `min_run` whose dryer is still switched on is told once, with one of two texts by whether it began within an hour of the end of a done run. An hour covers somebody who comes when told, finds the load not quite dry and starts again; longer, it is as likely a new load. It stays no run and the machine idle, so no card claims "done" or "stopped".
- No change to the dashboard. Nothing switches or holds a machine (L1). The simulator is unchanged.

**Acceptance**

- A short run of a dryer that stays on is told once, to the recipients and the TV, `stop_after` after it stood still (with turns of the drum, later); the next run withdraws it; it is in no list of runs; soon after a done run it says probably dry, also after a restart.
- Switched off, started again in time, readings missing or a restart during it: nothing.
- Without the key nothing changes. With it, a `start_after` not longer than `refresh` is refused.
- A limit, from L3 (unchanged): before `min_run` each turn begins the waiting anew, so a dryer that turns after a short program can be told with too long a time, or as done. A dryer below `off_power` when the message is due is not told.

**The owner's checklist:** look at the plug's history for the drum's turns and see that `start_power` lies above their peak; set `off_power`; with a slow plug `start_after` above `refresh`; then `./cave apply`.

**Paths:** `custom_components/cave_laundry/`, `tests/cave_laundry/`, `tests/docs/test_documentation.py`, `tests/docs/test_tv_callers.py`, concept sections 17.3 and 17.4 (a contract change: a key), `docs/laundry.md`, `docs/messages.md`, `docs/operations.md`, `docs/dashboard-and-notifications.md` and this file.

### WP97 — Batteries that run low soon

**State:** built, in review. One pull request.

**Waits for:** work packages 58 (the table of optional integrations), 73 (the messages' language) and 79 (the dashboard's words). All are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a forecast that is guessed, a message that comes twice, and a change to "Low battery".

**Goal.** "This battery lasts about 3 more weeks", and a shopping list by type, before "Low battery" says it is too late. Where the readings do not show it, the answer is "not known yet".

**Decided**

- **A small integration of its own, `cave_batteries`,** with the calculation in `forecast.py` without Home Assistant. A template in the notification package could not keep a history, and no existing integration reads batteries.
- **A history of its own:** one value per battery and day (the highest, so that a cold night lowers nothing) in `.storage`. The recorder keeps numbers for 30 days only, and reading its statistics would tie the integration to the recorder's internals. So it starts with no history.
- **The type is configuration.** Neither Home Assistant's device registry nor the entities of the integrations this system uses name one.
- **The dashboard** adds one card to the maintenance view's "Batteries"; the start view is unchanged.

**Rules and configuration:** concept section 6.1.

**Acceptance**

- A linear fall gives its weeks; steps of 5 and 10 need two falls; noise about a level, a cold spell that passes and a sudden fall give nothing; gaps count the days that passed; too little history, an old last reading and an unavailable sensor give "not known yet", never 0 %.
- A new battery confirmed on a second day starts anew, message and all; one high reading does not.
- Each battery is announced at most once, only at `time`, in the household's language. A message replaces the one before, so it also lists what is due or announced and not yet changed. A restart keeps the history and sends nothing by itself.
- A cell that holds its level and then ends within about 6 weeks is never said to last more than 2 months while it ends.
- A flag gets no forecast; phones and devices labelled "Cave ignore" are left out.
- Without the file: no entity, no text, unchanged golden files. Every refusal names its field.
- "Low battery" and its texts are unchanged.

**Open questions for the owner** (the builder took the recommendations)

1. How far ahead? *3 weeks; `ahead_weeks` changes it.*
2. A device without a type: listed without one? *Yes.*
3. Read the older history from Home Assistant's long-term statistics, for a forecast from the first day? *Not now.*
4. Pause the message in a holiday? *No: it goes to the phone and says nothing about who is at home.*

**Paths:** `custom_components/cave_batteries/`, `tests/cave_batteries/`, `ops/cave_ops/batteries.py`, and shared: `ops/cave_ops/integrations.py`, `paths.py`, `state.py`, `texts.py`, `commands/apply.py`, `compose.yaml`, `homeassistant/configuration.yaml`, `tools/render_dashboard.py` and `dashboard_texts.py`, the concept (6.1, 4.2, 4.4, 4.5), the documents and tests that list the integrations.

### WP99 — The server is silent

**State:** built on 24 December 2026, in review; not tried on a plug yet. One pull request.

**Waits for:** work package 64 (the plug and its guide). Merged.

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a false alarm, for a way to end in silence, and for anything that could switch the plug.

**Goal.** A message on the phone when the server is off, frozen or off the network. `cave watch` cannot tell that, since it runs on the server.

**Decided by the owner on 24 December 2026:** a script on the Shelly plug of a lamp. Not on a machine's plug, which must never be cut (L1).

**The other ways, in short**

- **A FRITZ!Box** has no message for an ordinary network device that goes offline. The detour over a routine that the server keeps switching off is a hack: hours late, and it changes the settings of the box that runs the thermostats. Sources in [server-silent.md](server-silent.md#why-the-plug-and-not-the-fritzbox).
- **A service outside** that expects a regular sign of life would also tell of a power cut and a lost internet connection, which the plug cannot. ntfy can do that itself: a [scheduled message that the server keeps postponing](https://docs.ntfy.sh/publish/#updating-scheduled-notifications). It could be added to `cave watch` later; the two do not exclude each other.

**Built**

- `shelly/server-silent.js`, pasted by hand on the plug's page; its two values are filled in there and never in the repository. Nothing on the server changes, and `cave` does not know of it: it has no password for the plug.
- The guide [server-silent.md](server-silent.md); one exception in rule B2 (concept section 18.3).

**Rules**

- **Z1 The question** is `GET /auth/providers`, which every login page asks: no login, no token on the plug, nothing newly open on the server. Its text must be Home Assistant's.
- **Z2 Seven misses in a row,** three minutes apart, so 18 to 21 minutes: later than `cave watch` (15), and long enough for the update and a restart. An answer that comes after its round is a miss. While the plug knows that it has no Wi-Fi, nothing counts.
- **Z3 One message for an outage, one when it is over.** What was told is stored on the plug and outlives its restart. An unsent message is tried again at every round; if the server is back first, one message says both.
- **Z4 It only asks and tells.** Two calls, `HTTP.GET` and `HTTP.Request`, no handler, no setting.
- **Z5 The addresses stay on the plug.** No console line and no message holds one, nor the text of an error.
- **Z6 The dry run** plays an outage with a page that does not exist, so the whole way is proven without stopping the server. Left on, it is repeated at each start, and the plug watches all the same.

**Acceptance**

- In a browser's JavaScript against a played plug: six misses, the seventh, the answer; the internet down before, during and after; a restart of the plug at each point; a power cut; late answers, answers that never come, error pages and a foreign device; the dry run passed and not passed. Each rule taken out of the script fails a test.
- Without a browser: only the two calls, no word that switches or sets, no address, nothing the plug's JavaScript lacks. Home Assistant of the pinned version answers the question without a login.
- **On the plug, by the owner:** the guide's install and dry run, the lamp and the remote as before, `mem_free` noted. Until then the script is not proven on the firmware.

**Paths:**
- **Own:** `shelly/`, `docs/server-silent.md`, `tests/shelly/`, `tests/e2e/test_server_silent_script.py`.
- **Shared:** `.github/workflows/e2e.yml` (one test file more), `tests/e2e/conftest.py` (its text), `tests/docs/test_documentation.py` (the new directory), concept sections 4.3 and 18.3, `docs/lamps.md`, `docs/operations.md`, `README.md` and this file.

**Open questions for the owner**

1. Is the message at 18 to 21 minutes right? *Default: yes; `MISSES` in the script changes it, not below 6.*
2. Is ntfy's own watch wanted as well, for a power cut and a lost internet connection? *Default: not now.*

### WP79 — The dashboard in the household's language

**State:** planned on 22 December 2026 and revised the same day after its review; step 1 built, in review; step 2 built, in review; step 3 built, in review. Three pull requests, one after the other. A builder reads this head and the block of his step.

**Goal.** The heating dashboard and the wall dashboard are in the language the household chose for its messages, English or German.

**Who decides which language:**

| What one reads | Its language |
|---|---|
| Every text the system writes into the two dashboards, the wall card and the plan card, and every sentence of an integration that a card prints | The setting `input_select.cave_message_language`, the same for everybody who looks |
| The name of an entity on a tile without a name of its own | Home Assistant's own language, taken anew whenever the entity is set up, so after a restart; or the name the owner gave it |
| What Home Assistant's own cards, graphs and dialogs draw: states, dates, numbers | The profile of the user who looks |
| Names from the home's files (rooms, lamps, machines, cameras, floors) | As the file has them |

**Decided:** the generator writes each dashboard's file in one language, and a change of the setting makes the file anew. View titles, headings and tile names take no template, and Home Assistant renders a template without knowing who looks.

**Order:** 73, 72, 77, 76 and 74 are merged; then step 1 at once; then 80 and 81 add their few texts to the table, as every later package does, in both languages; then steps 2 and 3. (78 does not touch the generator. A package that is merged before step 1 has its texts moved by it.)

**What stays English:** the terminal, the journal, `cave status`, Home Assistant's log, the alerts to `CAVE_ALERT_URL`, the release notes, the documents, entity IDs and addresses, the header comment of the generated files, the generated automations' names, the helpers' names outside the dashboards, the names of the costs' own statistics in the graphs ("... cooling energy"), the unit `units`, and the demo (`cave demo`). The two titles in `homeassistant/configuration.yaml` stay as they are.

**Not part of it:** a third language, a language per user or tablet, the wording of the messages, and any change of what the dashboards show or where.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who reads the German as well.

**Open questions for the owner:** none. He reads the German before steps 2 and 3 are merged, on the page of all messages (`messages.md`), which gets a part made from the table.

#### Step 1: one table, still in English

**Waits for:** work packages 72, 73, 74, 76 and 77. It moves every text of the generator, so no other branch changes that file beside it: it is built and merged quickly.

**Goal.** Every text the generator writes comes from one table, as a whole sentence, and a guard finds each one that does not. The dashboards show what they showed.

**Background.** `tools/render_dashboard.py` writes about 60 fixed texts and about 80 text cards, most of them templates that Home Assistant renders. In the templates, sentences are broken by the source's layout (`{#` and `#}` inside a sentence) and put together from scraps (`'by '`, `parcel{{ 's' if n > 1 }}`). Scraps cannot be translated.

**Rules**

- **N1 The table.** `dashboard_texts.py` beside the generator, of the shape of the table of the costs (`texts.py` in `custom_components/cave_costs/`): per key a text per language with named placeholders, `{name}`. `de` may be missing until step 2. `--language` chooses the language; without it the generator writes English, so `ops/` does not change.
- **N2 Whole sentences.** A key is a sentence or a complete label, never a scrap. Singular and plural, and each form of a sentence that depends on a state, are keys of their own.
- **N3 Placeholders.** The table knows one kind. Where the generator fills a text in, it gives either a value known now or an expression that Home Assistant renders later (the time of a state for `{since}`), wrapped in a helper of N6.
- **N4 Escaping is a helper's work.** A text gets into the file as a plain YAML value, as the raw text of a template, or as a string inside a Jinja expression, and each place escapes differently: an apostrophe in a Jinja string is an error of the whole card. A helper of the generator puts it in, never a hand. Whether raw text gets a helper of its own or is written as `{{ "..." }}` like a string is the builder's choice. Owner's names are never run through the texts' placeholders: they go in once, as `_template` does it today, with `json.dumps(markdown_text(name))`.
- **N5 No machine word on a card.** A text card never prints a raw state or attribute word ("running", "unresponsive", "billed", also `unknown` and `unavailable`): each has a word in the table, for now the one shown today, and an unknown one is shown as it comes. The same goes for the laundry card, the banner, the maintenance and battery lists and the calculator. States and attributes themselves do not change.
- **N6 Closed output.** Whatever a template prints that is not a text of the table goes through one of five helpers: a word (N5), a number, a date or time, a name or identifier shown as it is (an owner's name, a device, an entity ID, a carrier, a serial number, a bill's period), or a sentence from an integration's attribute.
  - A helper is a Jinja macro with a fixed name, which the generator puts in front of the templates that use it, as it does today with `_PARCEL_MACROS`. The guard knows it by that name. In this step the helpers write numbers, dates and words exactly as today.
  - **Printed** means: inside `{{ }}`, in the body of a macro, or put into a list or variable that is printed later. Most cards collect lines and print them joined at the end, so the helper stands where the value enters the text. Printing or joining such a variable, or calling such a macro, is then allowed.
- **N7 The guard** is static. It makes dashboards in a third language made up for the tests, parses each template with Jinja's parser, and requires that every raw text and every string in an output position is marked, and every other output is one of N6's helpers. Entity IDs and keys are exempt by pattern; a short list of plain words (`home`, `monday`) and the sort keys inside a row (the batteries, the electricity) by name. So it reaches every branch without a list of states. Fixed texts are checked in the same run.
  - **Its inputs** are all golden ones and some of its own, since no golden file has the holiday's card, the cameras' cards with their pause, the question of "Leaving now" for rooms with `follows_away: false` (three forms), the notice for a `plan.yaml` of version 1, or a home without a room with a thermostat. So: one home with everything, and these variants. A later package that adds a card adds its input.
  - **The mark** begins and ends with a plain sign and holds an apostrophe, a double quote, a backslash, a brace, a percent sign and an umlaut in the middle, where `markdown_text` may escape them. Every template made with it must parse and render: that proves N4 for each text.
  - Over all inputs together, every key is used. A key's languages have the same placeholders.

**The exceptions,** listed in the guard and removed by the later steps: the cards of work packages 74 and 76 that hold both languages already (step 2) and the helper for sentences from attributes (step 3).

The two JavaScript cards are left as they are until step 2.

**The remote's words** ("Button 1, long press") come from `tools/lamps.py` and also name the generated automations. The dashboard takes them from the table; the automations' names stay as they are.

**Acceptance**

- Everything outside text cards that hold a template or a `{#` break is byte for byte what it was in all golden files: titles, headings, names, questions, plain cards.
- Those text cards may change in their source. For the same states, the old and the new template **render the same text**, compared in a real Home Assistant for all states of the existing template tests and with the guard's inputs. This is done once, for the pull request, and not kept, since no old template is left after the merge. What stays: the existing template tests pass and the texts they expect are not edited.
- A text put past the table fails the guard, tried in a title, in the raw text of a branch that no test's state reaches, and in a string of an expression; so do a raw state printed on a card and a key nobody uses.
- A room whose name has braces, quotes, a percent sign, a backslash or an umlaut, or is called `{name}` like a placeholder, appears as the file has it.
- The generated automations are unchanged byte for byte.
- `make check`, the pipeline and the server rehearsal (which any change in `tools/` starts) are green.

**Paths:**
- **Own:** `dashboard_texts.py` in `tools/` and the guard under `tests/tools/`.
- **Shared:** `tools/render_dashboard.py`, `tools/lamps.py`, all golden files, the template tests and the others under `tests/tools/` that import a template (`test_weather_header.py` does), concept section 6 (one paragraph: the table, and that a new card brings its texts), and this file.

#### Step 2: German, and the change

**Waits for:** step 1. Texts of 80 and 81 that come later bring their German with them.

**Goal.** With the setting on `Deutsch`, both dashboards are German but for sentences that integrations write (step 3).

**Rules**

- **N8 The setting** is the messages' one, not a second: its name in the package becomes "Language of messages and dashboard". Its entity ID and options stay.
- **N9 The language stands in the file.** A dashboard that is not English has a second header line, `# Language: de`; an English one has none, so it stays as it is. `cave` reads the language from the existing `heating.yaml`, which the generator writes after `wall.yaml`, so a run cut off between the two stays owed. The language travels with every backup, snapshot and rollback, and `dashboard.json` gets no new key.
- **N10 When the file is made anew.** `cave` asks Home Assistant for the setting, once per run and with a short time limit. A dashboard in another language than the answer is **owed**, as one of another release is (section 4.5). Without an answer (Home Assistant down, no token, the setting missing, `unknown` or `unavailable`) the language of the existing file is kept, and English is used only without a file.
  - `./cave apply` makes it at once.
  - Otherwise the next run of the update's unit does, at 03:30: with `CAVE_AUTO_UPDATE=0` its `cave update --auto` returns without touching the dashboard, and `ExecStopPost`, `cave update --recover`, makes what is owed.
  - A release installed by a `cave` that does not know `--language` gets an English dashboard first, and the same `--recover` makes it German.
- **N11 The time in between is mixed, and the guide says so.** Until the next run the dashboards are in the old language, while sentences the integrations write (the problem sensors' `messages`, and with step 3 the others) are in the new one at once. An open page shows the new file when it is loaded again; the guide says how to do that on the wall tablet.
- **N12 The two JavaScript cards** take the language from their card's configuration (`language: en` or `language: de`), which the generator always writes: left out for English, a user with a German profile would see a German wall. A card without the key, as the release before wrote it, follows the profile as before. The bilingual templates and pairs of tiles of work packages 74 and 76 become single ones from the table.
- **N13 Numbers and dates** in the text cards are written by N6's helpers in the file's language: "20,5 °C", "07.01.2030", "3 Std. 20 Min.", and the names of months and weekdays from the table, never from `strftime('%B')` or `'%a'`, which give English ones.
- `{{ how | capitalize }}` in the estimate's card, which writes the rest of a sentence small, gives way to a capital first letter alone, before step 3 brings German nouns.

**Acceptance**

- Every key has both languages. The guard runs without step 2's exceptions. The English golden files change by the `language` line of N12 and by the cards that were bilingual, nothing else. One golden file in German (`every_feature`), kept within yamllint's 120 characters by the same `{#` breaks.
- In a real Home Assistant, every template renders in German with the values it has in English, for all states of the template tests and with the guard's inputs.
- Both languages in each JavaScript card's `TEXT` have the same keys, and in a browser each card follows its `language` key, whatever the profile.
- The word lists of N5 hold every state the integrations' own lists name, so a new state without a German word fails.
- The setting changed: `./cave apply` makes both dashboards German; without it, the unit's two commands one after the other do, with `CAVE_AUTO_UPDATE` at 1 and at 0. Back to English gives the bytes of before.
- Each case of N10 without an answer: a German dashboard stays German at an apply, an update, a rollback, and a **restore on a new machine** whose Home Assistant is not up yet. An update from the release before to this one, with `Deutsch` set, ends German.
- A second run makes nothing. A regeneration that fails leaves the old file and is told once, as today.
- Pictures of an invented home in the pull request, in both languages: the start view, "More" and a room on a phone 360 pixels wide, and the wall dashboard. No word is cut off.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist:** the setting, Home Assistant's language and the profile on German, Home Assistant restarted (for the entities' names), `./cave apply`; then each tab, a room and the tablet.

**Paths:**
- **Shared:** `tools/render_dashboard.py`, `dashboard_texts.py`, the wall card and the plan card with their version in `homeassistant/configuration.yaml`, `ops/cave_ops/dashboard.py`, `ops/cave_ops/commands/_update_dashboard.py`, `ops/cave_ops/commands/apply.py`, the notifications package (the setting's name), their tests and golden files, `tests/server/`, concept sections 4.4, 4.5 and 6, `docs/dashboard-and-notifications.md` (the head's table, how to change the language), `docs/operations.md` (when a dashboard is owed), the page of all messages, `ops/README.md` and this file.

#### Step 3: the integrations' sentences

**Waits for:** step 2.

**Goal.** The sentences that integrations put into attributes and a card prints are in the setting's language too, so nothing English is left on a German dashboard but what the head names.

**Background.** They are the notes, reservations, reasons and gaps of the costs and the cooling's costs (`note`, `caveats`, `how`, `missing`, `not_priced`), the garage door's `last_refusal`, and what a search through the generator's sentence helper (N6) finds besides. The problem sensors' `messages` follow the setting since work package 73.

**Rules**

- **N14 From `texts.py`.** Each such sentence is a key of its integration's `texts.py`, whole, with its values, and is written in the setting's language. The listeners that work package 73 put into the costs, the cooling and the garage door write the attributes anew when the setting changes.
- **N15 Nothing decides by a sentence.** The builder looks for code, templates, stored files and tests that compare one, and gives them a key. Attributes that are words for a state (`kind`, `basis`, `because`) stay as they are; the card has its word for them (N5).

**Acceptance**

- The guard's last exception is gone: the sentence helper is used only for attributes that a test knows to come from a `texts.py`.
- Every sentence that a card of the costs, the cooling or the garage door can show is German with `Deutsch`, and to the letter today's with English.
- A change of the setting writes each attribute once, without a message, a new reading or a changed number. Long-term statistics and stored files are untouched, and the release before reads them.
- `make check` and the pipeline are green.

**Paths:**
- **Shared:** `texts.py` and the modules that make a sentence in `custom_components/cave_costs/`, `custom_components/cave_cooling/` and `custom_components/cave_garage/`, their tests, the guard's list, the concept's sections 13.5, 14.5 and 15.9 where they quote a sentence, the page of all messages, `docs/dashboard-and-notifications.md` and this file.

### WP98 — Night air instead of cooling

**State:** built, in review. One small pull request.

**Waits for:** work packages 87 (the evening hint) and 25 (`cave_cooling`). Both are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the evening on which opening the windows is the worse advice.

**Goal.** While a unit cools and it is cooler outside, the owner is told to switch it off and open the windows instead, which saves electricity. It answers open question 4 of work package 87.

**Rules:** E17 of concept section 5.15, with the changes it makes to E6 and E15. The reason to speak is the cooling: a cooled room counts from 22 °C (E4's limit), not from `room_from`, since a unit holds its room below that. No new key and no new entity: it belongs to `summer_hints` and has an effect only in a home that cools. `switch.cave_summer_hints` turns it off with the other hints.

**Not part of it:** switching anything, a button, an opt-in, a key for the humidity limit. 

**Acceptance**

- The message in both languages, the switching off before the windows; the cooled room's 22 °C, `cooler_by` under it and the dew point, each just below, at and above; without a humidity it says so.
- Without a cooling unit, and in a home without the block, everything is as before and the golden files are unchanged.
- One message a day across a unit that pauses, stops and starts again, and across a restart.

**Paths:**
- **Shared:** in `custom_components/cave_heating/` `summer_hints.py`, `builtin_features.py`, `texts.py` and the README, with their tests; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

### WP100 — One daily summary

**State:** planned on 24 December 2026, revised the same day after a review. Steps 1 and 2 are built (24 December 2026), step 2 in a pull request of its own. Step 3 is an option for later.

**Waits for:** work packages 73 (the messages' language), 93, 94 and 97 (senders of messages that can wait), and `cave_push` (issue #263).

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message that is lost or late although it matters, and for a home without the setting in which anything changes.

**Goal.** What can wait arrives as one message at a time of day the owner chooses. What is urgent or tied to a moment comes at once, as today. Without the setting everything comes at once.

**Is it worth it?** Yes, with a limit. In a home with every option on, an ordinary week has the weekly summary and perhaps one to three other messages that can wait. So on most days the "one message" is a single one or none, and the gain is the hour: a buzz at any other time means something. It is not worth it in a home that uses two or three of the options. Without step 2 the message that comes most often, the nightly backup's at about 02:30, still comes at night.

**The simpler ways, weighed**

| Way | What it gives | Why not |
|---|---|---|
| **Quiet delivery on the phone:** the same mark on the sender, but the message goes at once without a sound (Android: a channel with `importance: low`; iPhone: `interruption-level: passive`, [Companion app](https://companion.home-assistant.io/docs/notifications/notifications-basic/), read on 24 December 2026) | The smallest: about 30 lines, nothing is held, so nothing can be lost | It keeps the phones quiet but gives neither one message nor a chosen time |
| The iPhone's own scheduled summary ([Apple](https://support.apple.com/guide/iphone/change-notification-settings-iph7c3d96bab/ios), read on 24 December 2026) | No code | It is set per app, so it would hold the urgent messages of the same app too |
| One delivery time shared by the daily messages | A few settings | They still arrive as several messages, and "Low battery", care and the bins' calendar are not daily |
| Each feature collects for itself | No common part | Several messages again, and the same code many times |

**Chosen:** the collector below, the smallest that fulfils the wish as it was said.

**Background, read in the code**

- **One way out.** Every message for a phone goes through `script.cave_notify`, which first creates the notification in Home Assistant and then starts "Cave: send a notification copy" by the event `cave_notify_copy`. Two exceptions: `cave_costs` calls the phone's action itself for all its messages, because the script drops the field for typing a value; and the group message "4 new: ..." starts the event itself.
- **`cave_push` already sees every copy for the phone app.** It knows the action, the tag and the notification's id, and hears when a notification is removed from the interface. It keeps nothing across a restart. An action that does not exist fails at the first attempt and is not repeated.
- **The helper names the phone at the moment of sending,** so a new phone gets every message from then on.
- **Most senders store "told" before they send** (batteries soon, the bins, care, dry air). "Low battery", the pre-heat, the weekly summary and the radiator check save it a little later, so a power cut can bring one of them twice (V4).
- **`cave_bins` and `cave_batteries` never remove their notification.**
- **A `Store` hides a failed write:** it logs the error and returns, and while Home Assistant stops it does not write at once (`helpers/storage.py`, Home Assistant 2026.12.2). `save_json` of `helpers/json.py` raises, and `load_json` of `util/json.py` raises for a file that cannot be read.
- **Notifications in the interface are in memory only.** A restart empties them, and the update at night restarts.
- **The package's settings are helpers** without `initial`: empty means the default, and they survive restarts and updates.
- **Size.** Apple and Google take a push of at most 4,096 bytes ([Apple](https://developer.apple.com/library/archive/documentation/NetworkingInternet/Conceptual/RemoteNotificationsPG/CreatingtheNotificationPayload.html), [Firebase](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type), read on 24 December 2026). What the app adds to it is not known here, so the plan stays well below.

**Decided**

- **The collector lives in `cave_push`,** the one place every sender passes. Rejected: a template sensor in the package (hard to test, and it cannot see whether a push failed); a new integration (a second place that sends).
- **The sender says that a message can wait,** with the optional field `later` of `script.cave_notify`. Rejected: a list of ids in the collector, where a room or machine with an unlucky name could delay an urgent message.
- **The setting is a helper,** not a file: no home needs a new block, validator or `apply`.
- **The text is made of the messages as they are,** never shortened.
- **Pollen comes at once.** It is true for one day and of use in the morning. Holding it needs a latest hour for this one message, which costs more rules than it saves buzzes.

**Every message and its class,** compared with `docs/messages.md` as of 24 December 2026. What is in doubt comes at once. The number is the step.

| Messages | Class | Reason |
|---|---|---|
| Low battery, by a percentage | **waits (1)** | Mostly days or weeks before the end; a device that does go silent is told at once |
| Low battery, by a low flag, or of a device that is charged | at once | How long it lasts is not known, or it is hours |
| "4 new: ..." of the package, also of batteries | at once | Many at once is a fault, not a chore |
| Device unavailable, Heating problem (the costs' problem sensor among them), Window left open, High humidity | at once | Something fails, or an act is asked for now |
| Batteries soon | **waits (1)** | It speaks of weeks |
| Window open, Window may be open, "A window is still open" | at once | A moment |
| Mould risk, and that it is over | at once | A risk; its end takes a warning off the phone that is no longer true |
| Airing | at once | This morning's advice |
| Summer heat, Airing brings damp in | at once | True only now |
| Dry air | **waits (1)** | Dry for days, and nothing to do at this minute |
| Holiday: the warm-up begins | at once | The home begins to heat |
| Heating: the summer mode, the season, a missing outdoor temperature and its return | at once | It tells whether the home heats. In doubt, so not delayed |
| Heating last week | **waits (1)** | It looks back |
| Heating pre-heat: ready, doubtful, ready again, no heat early in the morning | **waits (1)** | The rooms follow their schedules meanwhile |
| Radiator: one room, all rooms slower | **waits (1)** | Found over weeks |
| Radiator: nothing has warmed up, it is warming again | at once | The home is getting cold |
| Server clock changed | at once | Schedules may be wrong now |
| Cooling: everything but care | at once | It cools wrongly or not at all, or does again |
| Care of a machine or the air conditioner | **waits (1)** | Counted over weeks |
| Laundry done, the reminder, stopped, a dryer's short run, a plug over its limit | at once | A moment, or safety |
| Garage door: everything | at once | Safety |
| Bins: tomorrow's; the calendar ends today | at once | This evening |
| Bins: the calendar runs out, entries that fit no bin | **waits (1)** if the first date it names is at least two days away, else at once | An entry for tomorrow would be read on the day itself |
| Weather warnings, pollen, all tests by hand | at once | Safety; a morning's advice; a test wants its answer |
| Costs: readings due | at once; waits with step 3 | Any day will do |
| Costs: refused, held, the reference-date value | at once | The answer to somebody who has just typed |
| `cave backup` and `cave update`: a plain success (step 2 says exactly which) | **waits (2)** | Good news in the night |
| Everything else of `cave`: failed, any warning or remark, not updated, rolled back, restore, the copy outside | at once | A fault, or somebody is waiting for it |
| The camera, the note at leaving (work package 90) | at once | A moment |

**What stays out altogether:** the alerts of `CAVE_ALERT_URL` and `cave watch`, and the plug's script (work package 99). They exist for the time when Home Assistant is silent, so nothing in Home Assistant may hold them. The TV: a message for it is always one of the moment.

#### Step 1: the collector

**Configuration**

| Setting | Meaning |
|---|---|
| `input_text.cave_notify_summary_at`, "Notify: what can wait comes at, HH:MM (empty: at once)" | A time from 06:00 to 21:59, by the helper's pattern; at most 5 characters, so that a saved `unknown` is not taken for a value. Empty at first: off |
| `later`, a field of `script.cave_notify` | `true`: may wait for the next summary. Absent or anything else: at once |

**Rules: what waits**

- **V1 At once unless everything is right.** A message waits only if it carries `later`, the helper holds a valid time, its recipient is the phone app (`notify.mobile_app_...`) and the collector has taken it. In every other case it goes the way it goes today: `cave_push` missing or not ready, any error while taking it, more than 50 waiting for one recipient. A message whose line (V10) is longer than 3,000 bytes does not wait: the push service would refuse it every time, and it would hold up what waits behind it. A message with `tv` or `copy: false` never waits.
- **V2 In the interface nothing changes.** The notification appears in Home Assistant at once, with its full text. Only the copy on the phone waits.
- **V3 Taken means written.** The list is `.storage/cave_push.later` (version 1), written as a whole by `save_json(..., private=True, atomic_writes=True)`, which raises, and not by `Store`. The writes run in the executor, one at a time under a lock, and each writes the list as it is when it begins, so an older list never lands last. If the write fails, the message goes at once. Per message it holds a number of its own, the recipient, title, text, buttons, tag, id and when it came. The recipient is the action the sender named, or "the helper's phone". A message without a tag gets its own when it is taken, so that a second delivery replaces the first. Every change of the list is written, a removal too.
- **V4 What leaves the list.** "The same recipient" is that of V3, before it is looked up (V9).
  - A message whose notification is removed from the interface, by the system or by a person: dismissing it there counts as having read it, for every phone, as the repeats of `cave_push` have it already. A removal can come before the message is taken, while the queue of copies is slow. So a message with an id that has no notification in the interface is left out when it is taken, and again when the summary is made.
  - One with the tag of a clear for the same recipient. The clear still goes to the phone, where an earlier message of that tag may lie.
  - One with the tag of a newer message for the same recipient, which takes its place, or goes at once if it has no `later`.
  - One with the same id, title and text as a newer one for the same recipient. Different texts under one id both stay: the pre-heat tells of several rooms under one.
  - One that is older than 7 days, with one line in the log that holds only a number. It can come from a restored backup, or from a phone or server that was away as long.

  "Batteries soon" and the bins' two messages are never removed by their senders. A battery changed, or a calendar put in, before the summary is still named in it.
- **V5 After a restart** `cave_push` shows the notifications of the waiting messages in the interface again, silently, while it is set up; one without an id is not shown again. The senders judge and withdraw only once Home Assistant has started, or at its start trigger, so whatever ends the reason finds a notification to remove.

**Rules: when**

- **V6 In the chosen minute** of each day, by the clock, or the first minute after it in which the helper can be read (V7), and only once Home Assistant has started. If it has not, or does not run, in that minute, what waits goes at the next day's. So after an outage in the night it comes at the usual time, not in the night, and after one over the chosen minute a day later. Nothing is lost by that within the 7 days of V4. No clock change touches these hours.
- **V7 The setting changed.** Another time holds from the next minute. Emptied, or empty once Home Assistant has started: each waiting message is given back. A helper that is `unavailable` or absent (the package is being reloaded) is not empty: what waits stays, and the next minute looks again. The same holds for the helper that names the phone (V9).
- **V8 Given back** means: `cave_push` fires the event of the copy again, without `later`, and takes the message from the list. It then goes the way every message goes today, singly.
- **V9 The recipients are looked up first, when the summary is made;** then everything for the same action becomes one message, in the order it came. So a phone that the helper names and a file names too gets one summary, not two that replace each other. "The helper's phone" is the one the helper names then, so a new phone gets what was meant for the old one. If the helper names no phone app any more, its messages are given back. If a phone's action does not exist, its messages stay in the list, with one line a day in the log, and the attempt has failed (V13).

**Rules: the message**

- **V10 One message for each action.** Two people get what was meant for each.
  - **One waiting message is sent as it is,** with its own title, text, buttons and tag, so "Done" and its later removal work as today.
  - **Two or more** become one message with the title of the table below and the tag `cave_push_summary`, each a line "title: text", in the order they came, in the words they came with. Its one button is "Open dashboard", to the start view, on which low batteries, a due care and the ways to every other page are. "Done" beside other lines would not say what is done; care is then marked done on the dashboard.
  - Nothing waiting: nothing is sent.
- **V11 Its length** is at most 3,000 bytes of UTF-8 text. Lines are added while they fit; the rest stays in the list for the next day, and a last line, not counted in the 3,000, says how many. Nothing is cut.
- **V12 It carries its date,** since the phone may show it until tomorrow. A new summary replaces the old one; a single message does not. It is not changed when one of its lines ends: an iPhone would sound again.
- **V13 Forgotten only when it has arrived, as far as can be seen.** One minute after the call has returned, if neither an error nor a rate limit was heard, exactly the messages that were in it are taken from the list, by their numbers. One that came meanwhile stays for the next summary, also one that took an older one's place by its tag. The minute, failures and retries are counted for each action.
  - While an attempt's minute runs, no other attempt begins for that action and its messages are not given back. Afterwards what arrived is removed, and only the rest follows a setting that was changed meanwhile.
  - Only an attempt of a summary counts a warning of the app's integration, the rate limit, as a failure. For every other push nothing changes: a rate limit is not repeated.
  - After a failed attempt the list stays, and a summary of what waits then is tried again each hour until 21:59, afterwards at the next day's chosen minute. The repeats of `cave_push` after 1, 5, 15 and 30 minutes do not apply to it.
  - A restart forgets the minute and the hourly try: what is still in the list goes at the next day's chosen minute, which can send a summary a second time.
  - The minute is for a push over the local connection, which falls back to the push service after 10 seconds and gives that up after 10 more.
- **V14 If the list cannot be written,** after a summary or after any other change but a taking (V3), a removal too, the log says so once. The change holds in memory, and until a write succeeds, tried again each hour, nothing more is taken and everything comes at once (V1). A restart in that time can bring back what had left the list: a summary is sent again, or a message whose reason had ended is in the next one.
- **V15 If the summary's text cannot be made,** each of its messages is given back.
- **V16 No nagging.** What was in a summary is not in the next one. It comes again only when its sender would send it again.
- **V17 Nothing new is told.** The log names no title, text or phone. The collector calls no service but the phone app's notify action, through the one place `cave_push` has for it.

**Which "Low battery" waits.** The package marks an entry of a `sensor` (a percentage). It does not mark one of a `binary_sensor`, nor one of a device that is charged: the phone app's, one with a vacuum or lawn mower entity, or one with a binary sensor of the class `battery_charging` or `plug`.

**Texts** (a new `texts.py` in `cave_push`, with the copy of `language.py`)

| | English | German |
|---|---|---|
| Title | Daily summary, 2030-01-07 | Tagesübersicht, 07.01.2030 |
| Line | Low battery: Hall contact is at 12 % | Batterie schwach: Kontakt Flur: nur noch 12 % |
| The rest (V11) | and 3 more to come | und 3 weitere folgen |
| Button | Open dashboard | Dashboard öffnen |
| Helper | Notify: what can wait comes at, HH:MM (empty: at once) | (the helpers have English names) |

**Security and privacy.** A locked phone shows the lines that it shows today one by one; none says that nobody is home, and the test of work package 90 covers the new texts. The summary comes at a fixed time whether somebody is home or not, so it tells nothing about that. The list is in the backups like the other stores. No new port, login, address or right.

**How it fails, and what is seen**

- `cave_push` does not start, or the disk takes nothing: every message comes at once.
- The internet or the push service is down at the chosen time: the summary is tried again hourly that day, then at the chosen minute of the next (V13).
- A message is too long for a push: it comes at once and fails by itself, as today.
- The phone was replaced: V9. A recipient named in a file that no longer exists keeps its messages for 7 days.
- A damaged list is set aside under another name with a line in the log, and an empty one begins.
- An older release after a rollback does not know the list. What waited stays in the file and comes after the next upgrade, if it is not older than 7 days.
- **What can be lost is the copy on the phone of a message that was allowed to wait:** after 7 days without a summary, by a damaged list, or by a push that failed without a word (as today). That is why the class table decides more than the code does.

**The guide** (`docs/dashboard-and-notifications.md`) says what waits and what does not, and recommends **08:30**: care, the radiator check and the weekly summary are judged at 08:00, so 08:00 itself would make them wait a day. A message with a later time of its own (the batteries' `time`, 10:00 unless changed) comes the next morning.

**Acceptance** (each a test that can fail; the real `mobile_app` with a played push service, as in `tests/packages/test_push_repeat.py`)

- **Without the setting,** and with one that is `unknown`: for every sender with `later`, the calls to the phone are the same as before, byte for byte, and no list is written. The golden files are unchanged.
- **V1, V3:** each reason to send at once, one test each; an error thrown while taking the message; a write that fails while taking it; a removal while a write is held (it is not back after a restart); the 51st message; a line of 3,000 bytes, which waits, and one of 3,001, which comes at once; another notify action; a call with `tv` and `later`. A list that is no JSON, and one of another shape: set aside, and `cave_push` still sends and repeats.
- **The class table is closed:** a test lists the places that set `later`, as `tests/docs/test_tv_callers.py` does for `tv`, and none of them sets `tv`. No text of a waiting message says today or tomorrow. "Low battery" of a percentage, a flag, a vacuum and a device with a charging sensor. The bins' two messages with a first date tomorrow and in two days.
- **V4:** a low battery that is replaced, "Done" pressed, "Dry air" cleared, a notification dismissed: each before the summary, not in it, and not back after a restart. A notification removed while the copy still queued. Two recipients of one message with one tag: both get it. A clear that empties the list still reaches the phone. A newer "Batteries soon" takes the older one's place; two pre-heat messages of two rooms in one minute are both in it; the same low battery told twice is there once. A list from three weeks ago: nothing is sent or shown.
- **V5, V6:** a restart before, in and after the chosen minute; the server off from 08:00 to 09:00, and from 22:00 to 02:00; a reason that ended while it was off, withdrawn at the first check after the start; a message without an id; a start that ends within the chosen minute, before and after it; the clock set back and forward by a day; both days of the clock change.
- **V7 to V9:** the time moved and emptied while two wait; the helper changed to another phone, to another kind of action and to nothing while two wait; both helpers `unavailable` and absent for a minute while two wait: nothing is given back or lost; the helper and a named recipient that are the same phone: one summary with the messages of both; an action that is missing at the chosen time and back ten minutes later (sent an hour after the attempt), and one that stays missing for two days: two lines in the log.
- **V10, V11:** none, one and two messages; one keeps its buttons, tag and removal; two phones with different lists, one of which fails; 40 long messages with umlauts: every one arrives once over the next days, none above 3,000 bytes without its last line; a line of 3,000 bytes with two messages behind it goes out and holds up neither.
- **V12, V13:** the date in both languages; the second summary replaces the first; a message taken while the push service holds its answer is in the next summary, and so is one taken within the minute with the tag of one just sent; the helper emptied, and the time moved by one minute, within the minute: nothing is sent twice; the service down for three hours: one summary, with what came meanwhile; a local push that fails after 10 seconds; a rate limit: the summary is tried again an hour later, an ordinary message is not repeated, as before; a stop in the minute after sending: sent again once, at the next day's chosen minute; a restart after a failed attempt: sent at the next day's.
- **V14, V15:** a write that fails after sending, and one that fails after a removal: no second summary and no removed message while Home Assistant runs, new messages come at once, and wait again after a write that succeeds; an error in the text: every message comes singly, once.
- **V16:** a battery still low is not in the next day's summary.
- `cave_push` still calls services in one place and only of `notify` (`tests/cave_laundry/test_never_switches.py`, widened to every file of it). `make check`, the pipeline and the server rehearsal are green.

**Paths**
- **Own:** `later.py` (when, what is left, the text; without Home Assistant), `texts.py` and `language.py` in `custom_components/cave_push/`; `test_daily_summary.py` in `tests/packages/` and a test of the pure module.
- **Shared:** `custom_components/cave_push/__init__.py` and `services.yaml`; `homeassistant/packages/cave_notifications.yaml` (the helper, the field, the copy's automation, which also passes on whether the recipient was named, and "Low battery"); the senders, a mark each: `cave_batteries`, `cave_bins`, `cave_cooling`, `cave_laundry`, and in `cave_heating` `runtime.py`, `builtin_features.py` and `room_features.py`, with their tests; `tests/docs/test_messages.py`, `tests/docs/test_tv_callers.py` or a neighbour of it, `tests/cave_heating/test_language.py`; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Contracts:** concept section 4.5 (the script's field `later`, the helper), and section 6 (the field, the class table in short, V1 to V17); the implementer changes them in the same pull request.

**Size:** about 300 lines in `cave_push`, 60 at the senders, two to three times as much in tests.

#### Step 2: the night's good news

`cave` passes `later: true` with two results only:

- **a backup** whose message holds nothing but `backup.written` and, if they are there, `backup.pruned`, `backup.copied` and `backup.same_directory`. Every other key brings a warning or a remark and comes at once. The command's own choice between saying and warning is not enough: a copy on the server's own disk (`backup.same_disk`) and space that was not freed (`backup.room_held`) are warnings only in the text;
- **an update** that ended as `installed`, with neither `update.note` nor `update.record_unwritten` in its message. The second is the sign of a full disk.

Every other call of `notify` in `ops/` stays as it is, and so do the journal and `CAVE_ALERT_URL`. A Home Assistant without the field ignores it. The messages have no id, so they are not shown again after a restart (V5) and nothing withdraws them.

It means a line every morning, since the backup runs every night (question 2).

**Acceptance:** one case per text key that a backup's message can hold and per outcome of `cave update`, with whether it carries `later`, and a test that fails when a new key is in no list; on Python 3.11. The server rehearsal is green.

**Paths:** `ops/cave_ops/notify.py`, `commands/backup.py` and `commands/update.py`, `tests/ops/`, concept section 4.5, `ops/README.md`, `docs/operations.md`. **Size:** about 40 lines and the tests.

#### Step 3 (an option for later, not to be built now): the readings

Today each allocator sends a message of its own, with a field for its value. In a home whose helper holds a time **and** where `notify_target()` names a phone, the monthly reminder would be one message instead, through the script with `later: true`, under the id `cave_costs_readings_due` and with the button "Enter the value" to the costs view, whose form takes them all. Everywhere else, with `readings.by: dashboard` or another notify action, nothing changes. It names no allocator, so it stays true while some are entered; the notification in the interface lists them under the same id. Once every reading is in, that notification is removed, and with it the message that still waits. What follows a value typed on the phone stays as it is. The field for typing in the notification is what is lost.

| English | German |
|---|---|
| The allocators' readings are due. Enter them on the costs view. | Die Heizkostenverteiler sind abzulesen. Gib die Werte in der Kostenansicht ein. |

**Acceptance:** one, five and no radiator due; all entered before the summary; the helper set and emptied within the month: no second request; "Later" of an old message still works; `readings.by: dashboard`, another notify action, and a home without the helper's time: as today.

**Paths:** `custom_components/cave_costs/runtime.py`, `texts.py`, its tests, concept sections 15.3 and 15.6 (K11), `docs/costs.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`. **Size:** about 60 lines and the tests.

**Risks**

- **A message in the wrong class.** The table is the owner's to correct; a doubtful one is at once.
- **A charged device that does not say so** (a tablet with nothing but a percentage) waits although 20 % is hours. The label "Cave ignore" takes such a device out of "Low battery" altogether.
- **A summary every day is no longer read.** That is why V16 repeats nothing.

**Not part of it:** a summary at two times, one per person, a list of what waits on the dashboard (the interface's notifications are that list), "nothing to report", quiet hours for urgent messages, other notify actions than the phone app's.

**Open questions for the owner** (the builder takes the recommendations)

1. Is the class table right? Two are close: "Low battery" by a percentage waits, and the heating's own messages (season, summer mode) come at once, also at midnight. *Recommended: as in the table.*
2. The successful backup: a line every morning, or silence and only failures? *Recommended: the line, as it is told today. Silence would take away the daily sign that the backup ran.*

### WP101 — The home is silent

**State:** built on 24 December 2026. One pull request. Not yet proven against the real service: the test and the 80 minutes are the owner's.

**Is it worth it?** Yes, where a long power or internet cut matters while nobody notices it: a frozen flat, a fridge, a pump. It is small, costs nothing and needs no device. It is not worth it for whoever would only learn an hour later what they can do nothing about. The price is not money: an outside service hears from the home every 15 minutes, where today it hears only when something is wrong (see "Security and privacy").

**Waits for:** work package 11 (the alerts and `cave watch`), merged. It is independent of work package 99 (the plug) and goes with or without it.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a moment in which no alarm is pending, for a false alarm, for a second alarm that makes no sound, and for a way in which the alarm is off and nobody is told.

**Goal.** The phone says that the server has not reported, 60 to 75 minutes after the power or the internet went. When it reports again, one message says how long it was silent.

**Does ntfy do it? Yes.** Read in the server's code at v2.39.0 (22 December 2026), the Android app's (1.26.0) and the iPhone app's (1.10.0, both not released yet), and in [ntfy's documentation](https://docs.ntfy.sh/publish/#updating-scheduled-notifications), on 24 December 2026. No message was sent to ntfy.sh.

| Question | Answer | Where |
|---|---|---|
| Replace a scheduled message | Yes, by publishing again with the same sequence ID (header `X-Sequence-ID`), without an account. The documentation calls it a dead man's switch and shows it with ntfy.sh. | ntfy's `publish.md` |
| Is the old one really gone | Yes: `handlePublishInternal` deletes the undelivered rows with this topic and sequence ID, then stores the new one. | `server/server.go`, `message/cache.go` |
| Since when | Server v2.16.0 (19 January 2026); v2.15.0 lacks the code. ntfy.sh does not tell its version, but its status page says that v2.21.0 was installed there in March 2026. An older server ignores the header and would deliver **every** message. | tags of the repository, [status page](https://ntfy.statuspage.io) |
| Delay | 10 seconds to 3 days; an own server can set less. A duration counts on ntfy's clock, not on ours. | `server/config.go`, `util/time.go` |
| Daily limit | 250 messages a day on ntfy.sh for each public address (IPv6: each /64, by default). Every replacement counts, a refused one does not. **So not at each run of `cave watch`: that would be 288.** Homes that share an IPv4 address through their provider share the 250. | `publish.md` "Limitations", `limit/service.go`, `server/visitor.go` |
| Cancel | `DELETE /<topic>/<sequence id>`. It also sends an event to the phones; a replacement sends nothing until it is due. | `handleActionMessage` |
| Two replacements within a second | **Can leave both.** ntfy.sh writes new messages in batches, up to 1 second late, but deletes at once. The next replacement removes both. | `config.md` "Message cache", `Cache.AddMessage` |
| A replacement fails half way | The old one is deleted and the new one not stored: no alarm is pending until the next replacement. Since ntfy.sh stores late, its answer can say success all the same; the next report, 15 minutes later, repairs it. Never two messages, never a false one. | `handlePublishInternal`, `Cache.AddMessage` |
| ntfy restarts | Scheduled messages are in its database and survive. What came due meanwhile goes out about 10 seconds after the start, **so an outage of ntfy longer than an hour is a false alarm.** | `runDelayedSender`, `MessagesDue` |
| Who can read or cancel it | Whoever knows the topic: `scheduled=1` lists what is pending. | `subscribe/api.md` |
| Android | Shows the message when it is due. Same sequence ID as a notification that is still showing: replaced **without a sound** (`setOnlyAlertOnce`). | `NotificationService.kt` |
| iPhone | Shows it when it is due and replaces an older one of the same ID; it ignores the event of a cancellation. | `firebase/message.go`, the app's `NotificationService.swift` |

How often is ntfy.sh away for more than an hour? Its status page lists no such outage for 2026. A [third-party tracker](https://statusgator.com/services/ntfy) lists 35 minutes in August, maintenance of about 2 hours in March, and a "major incident" of nearly nine days from 25 February without a cause, which ntfy's page does not have. So expect a false alarm now and then; once or twice a year is a guess.

**The alternatives**

| | Reliability | What it learns | Account, cost | Effort |
|---|---|---|---|---|
| **ntfy, a postponed message** (recommended) | Good; its own long outage is a false alarm | Public address and time every 15 minutes, so when the home is offline; no name | None, free | One small module |
| [healthchecks.io](https://healthchecks.io/docs/) | Good, made for this; by its code (v5.1) its own long outage is a false alarm too | The same, with an e-mail address; it keeps the last 100 pings | Account; free up to 20 checks | About the same, and one more service, since its message comes through ntfy or mail anyway |
| A scheduled workflow on GitHub | Poor: [runs may be late or dropped](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), and end after 60 quiet days | **In a public repository everybody would see when the home is offline.** That rules it out; a private one needs a token with write access on the server | Account, free | More |
| A second device elsewhere | As good as that home's own power and internet | Nothing leaves the two homes | A device and its power | Most, and one more machine to look after |

healthchecks.io is the way out if ntfy ever drops the feature: only the module that sends would change.

**Background, read in the code**

- `cave-watch.timer` runs `cave watch` every five minutes as the service user, on the clock's marks and without catching up. `run` in `ops/cave_ops/commands/watch.py` returns at once without `CAVE_ALERT_URL`, and skips its work while another command holds the lock.
- `ops/cave_ops/alert.py` sends with `urllib`, for at most 10 seconds, through no proxy and after no redirect, and never prints the URL. It throws the answer away; this package needs it.
- `CAVE_ALERT_URL` is meant for an ntfy server on the home network (`docs/operations.md`). **Such a server falls silent with the home,** so the alarm needs an address of its own.
- `Memory` is written whole into `watch.json`: a new field would change that file in every home.
- `cave down` stops the containers. The server and its timers run on.
- The operating system may restart the server at 05:00 (`scripts/provision-host.sh`); that takes minutes.

**Decided, with what was rejected**

- **Postponed every 15 minutes, by 75 minutes.** 96 messages a day, which leaves 154 of the 250. *Rejected: every 30 minutes by 90 (the message comes after 60 to 90 minutes); every 5 minutes (over the limit).*
- **An own variable.** *Rejected: a yes or no beside `CAVE_ALERT_URL`, which is often in the home.*
- **An own small file,** `silence.json` beside `watch.json`. *Rejected: fields in `Memory`.*
- **In `cave watch`, by its timer. No unit changes, so nobody has to run the provisioning again.** *Rejected: a timer of its own.* It also covers what nobody tells today: a `cave watch` that no longer runs.
- **No command to cancel, and `DELETE` is never used.** Whoever switches the alarm off gets one last message, which is true. *Rejected: cancelling at `cave down` (the server still reports) or at shutdown (a server that does not come back would stay silent).*

**Rules**

- **HS1 Off without the variable.** `CAVE_SILENCE_URL` empty or missing: no request, no file, no line in `cave watch` or `cave status`. If `silence.json` is there from before, it is removed. The alarm does not need `CAVE_ALERT_URL`.
- **HS2 First in the run.** The report comes before `CAVE_ALERT_URL` and the lock are looked at, so an update, a backup or a restore does not hold it back. At most two sends of 10 seconds in a run; if the first fails, there is no second, so the run stays within its unit's 4 minutes. Of a name with several addresses, the first of each family (IPv6, IPv4) is tried, in the order the system lists them, and then the others, each for at most 3 seconds until the connection stands, TLS included, and the last one for what is left of the 10 seconds: today's way (`socket.create_connection`) tries every address in turn with the full time, so one dead IPv6 path would use up the 10 seconds before IPv4. Whatever goes wrong is said and changes neither the rest of the run nor its exit status.
- **HS3 When.** A report is due when the last successful one is 15 minutes old (with the watch's `TOLERANCE`), when there is none, when it was the probe (HS7), or when its time is ahead of the clock. After a failure the next run tries again. After any failure once the request had been sent, when the report may have arrived, it waits 10 minutes (a failure to connect, and an answer that refuses the report with a status 4xx, stay at the next run): such tries count at ntfy, and one every five minutes would exceed the 250. So there are at least five tries before the alarm goes out.
- **HS4 One report** is a POST with the alarm's title and text, `Delay: 75m`, `Priority: high` and `X-Sequence-ID`. The delay is a duration: a wrong clock at home moves nothing. All other messages here have the normal priority.
- **HS5 The sequence ID is random** (`secrets`), made on this server and kept in `silence.json`. It names neither server nor home, and two servers on one topic do not hide each other (only a copied disk brings its ID along). The file is written with `write_atomic` and `give_to_directory_owner`, as `watch.json` is, so a run as root does not take it away from the service user. A file that is there and cannot be read is reported and not replaced, and nothing is sent until it can be read; one that can be read and makes no sense counts as none.
- **HS6 The answer is checked.** A report counts only if the answer is JSON with our `sequence_id` and a `time`. A receiver that answers the probe with success but without them is **not suitable**, and so is an armed one after three such answers in a row (a proxy's page, an older server). Then the reports stop, or an old ntfy server would deliver 96 alarms a day. Instead a probe goes out under a new ID, **the first after an hour, then one a day**. If the alarm was already unarmed once within the last 24 hours, the first one waits a day too, so that a page that comes and goes does not cause an alert every hour. Only a foreign answer starts the wait for the next probe; a refusal, an error or no answer is tried again as in HS3. A receiver that holds the probe back is armed again; the old ID and its time are then forgotten and no "reports again" is sent. Any other receiver shows a true sentence each time. If `CAVE_ALERT_URL` is set, one alert goes there, once until it is armed again. A refusal, an error or no answer is a failed try, not this.
- **HS7 The first message is a probe.** Without a usable `silence.json`, or when the address has changed (the file keeps the SHA-256 of ID and address together, never the address), a new ID is made and the first report carries the probe's text and not the alarm's; the next run, five minutes later, replaces it. A receiver that shows messages at once then shows a sentence that is true. After a restore or on a new server the alarm arms itself this way, without the owner.
- **HS8 Whether the alarm went out** is decided on ntfy's clock alone: `silence.json` keeps the `time` of the last answer, which is when the alarm is due. If the next answer's `time` is 75 minutes or more after it, the alarm went out, and the difference is the length of the silence. A new ID is then made and stored in one write with the old one and the length; nothing more is sent in this run. The `time` of the last answer is kept when the ID changes. If a silence is found while an older ID still waits for its message, that one is dropped: its alarm has already gone out.
- **HS9 The new alarm first, then "reports again".** The next run sends a report under the new ID. Only once that was accepted, and in the same run if it was, comes the message that it is over, without a delay and under the **old** ID: on the phone it takes the alarm's place, and at ntfy it removes the old ID's pending alarm. The old ID is forgotten when that message was accepted; until then it is tried again as in HS3. If the server dies or an answer is lost in between, two alarms come, or "reports again" twice: **two rather than none.** The late writing does no harm here, since the two have different IDs and the old one's last report is five minutes old.
- **HS10 Why a new ID, and a second silence.** Under the old ID a second alarm would replace a notification that is still on the phone, without a sound. If the home falls silent again before the new ID was accepted, the old ID's alarm comes again, and the message that follows names the last silence only. Lengths are never added.
- **HS11 It says what it knows.** Failed tries are counted. If they cover at least half of the silence, the server ran and the connection or ntfy was gone; otherwise the server was off or not working.
- **HS12 Without a file that can be written** (a full disk): reports go on with the stored ID, only at the first run of each quarter of an hour, since the time of the last one cannot be kept. No "reports again" is sent, or it would repeat; one may come when the disk has room again, which is why its text names the record. Without a stored ID nothing is sent, and `cave watch` and `cave status` say so. A disk that fills right after the run that found a silence leaves the old ID's alarm pending, so that "has not reported" comes once more although the server reports.
- **HS13 The test,** an option `--silence-test` of `cave watch`: a message due in 3 minutes, "must not arrive", replaced after 15 seconds by one due in 1 minute. Both answers are checked as in HS6: exit status 0 if both are right, else 1, also without the variable. It does nothing else of `cave watch`, uses an ID of its own, and neither reads nor writes `silence.json`. It warns when the address is `http` and not `https`, or the receiver is on a home network.
- **HS14 The address is a secret,** as `CAVE_ALERT_URL` is: never printed, logged, shown by `cave status`, put into an error text or into `silence.json` (mode 0600). Of an exception only its type and the system's own words for the error are used, as `alert.py` does, never the exception itself: those of `urlsplit` and `http.client` can quote the address.
- **HS15 What the journal gets.** A report that worked prints `Silence alarm: reported.` and nothing goes to `journalctl -t cave`, or 96 lines a day there would read as alarms. A change of the state (armed, not suitable, "reports again" sent) and the first failure in a row are written there.
- **HS16 In the home?** When a report is sent, `silence.json` keeps whether the address it reached is a private one (`ipaddress`). `cave status` then says that the alarm falls silent with the home. It is no error: the server may be reached through a VPN. An own ntfy server at home that is reached over a public IPv6 address is not recognised as private; the guide says so.

**What gives a message, and what does not**

| What happens | Messages |
|---|---|
| Server restarts, the nightly update, a router that reconnects at night | None: a silence of up to about 50 minutes never gives one, one of more than 75 minutes always. In between it depends on when the last report was. |
| Power cut in the home, longer than that | The alarm, and one when it is over. Nothing from the plug, which is off too. A server with a battery runs on for a while without the router and cannot report either. |
| Internet cut | The same. The plug says nothing: the server answers it. |
| Only the server is off | The plug's after 18 to 21 minutes, then this alarm, and one each when it is over. **Two messages for one cause; that the plug spoke first tells that it is the server.** The plug could cancel the alarm if it used the same topic and ID. Rejected: a plug is easier to get into than the server, and its password would then switch off this alarm. |
| Home Assistant or Docker is down, the server runs | None here. `cave watch` and the plug tell it as today. |
| `cave down` | None: the server runs and reports. |
| The server is switched off on purpose, for more than an hour | The alarm. It is true, and nothing has to be prepared. |
| The alarm is switched off, or its address changed | One last alarm at the old address, within 75 minutes; its text says that this is possible. |
| `cave-watch.timer` stopped, or `cave watch` fails before it reports | The alarm: nobody watches any more. |
| The clock jumps | None. A report too many at most. A clock wrong by years also fails the certificate's dates: over `https` no report goes out until the time is set, and the alarm comes if that lasts. |
| A line on which reports arrive and their answers are lost | None while the reports arrive, except once more right after a silence. If it lasts over an hour, or a silence of about an hour follows, "reports again" may come without an alarm before it, with a length that is too long. |
| `cave restore` | None by itself: `silence.json` is in no backup, so the running alarm goes on. If the restored `.env` has another value or none, the message of `cave restore` says so, as for `CAVE_ALERT_URL`; the old address then gets one last alarm. |
| Moving to another server | The new one arms itself. The old one's last alarm comes once, unless the old one still runs. |
| A backup restored on a machine for a trial | That machine arms itself too, with the restored address, and its alarm comes when it is switched off. The restore guide says: empty `CAVE_SILENCE_URL` there first. |
| `silence.json` damaged or lost | One false alarm from the lost ID, and no "reports again" for it. The server arms itself anew. A file that is there and cannot be read is not replaced: nothing is sent, and the pending alarm comes once although the server runs. |
| ntfy is away for more than an hour, or refuses for as long (429) | **A false alarm,** and after it the message that the server ran and could not reach the service. |

**Configuration.** One line in `.env`, by hand; an update does not write it.

| Variable | Default | Meaning |
|---|---|---|
| `CAVE_SILENCE_URL` | empty: off | A topic on an ntfy server **outside the home** (v2.16.0 or newer), such as `https://ntfy.sh/<a long random name>`. A token as in `CAVE_ALERT_URL`. An own server needs `cache-file`, or its restart loses the pending alarm, and a `cache-duration` other than 0, or nothing is ever delivered although its answers look right: only the test shows that. It may be the same topic as `CAVE_ALERT_URL` if that one is outside; never the plug's. |

The 15 and the 75 minutes are constants, not keys.

**The texts.** English, as every alert of the `cave` command (decided). `<server>` is the server's name, as in the titles today.

| Message | Text |
|---|---|
| Alarm, title | `<server>: has not reported` |
| Alarm | No report has come in for this alarm for about 75 minutes. Most likely the power or the internet is down, or the server is off. It also comes once after the alarm was switched off, moved or set up anew. If the server reports here again, a message usually follows. |
| Over, title | `<server>: reports again` |
| Over, the server ran (HS11) | The server reports again after about 2 h 10 min. It was running, but could not reach the message service: the internet connection was down, the router had no power, or the service could not be used. |
| Over, it did not | The server reports again after about 2 h 10 min. For most of that time it was off, not working, or could not keep its record. |
| Probe, title | `<server>: silence alarm not armed` |
| Probe | This message should have been replaced before it arrived. Either this receiver cannot hold messages back, or the server fell silent within minutes of switching the alarm on. `cave status` says which. |
| Alert to `CAVE_ALERT_URL`, title | `<server>: the silence alarm is off` |
| Alert to `CAVE_ALERT_URL` | The receiver of the silence alarm does not answer as ntfy does, so no new alarm is kept there. An alarm that is still pending may come once. The server tries again after an hour, then once a day; `cave status` says when the alarm is armed again. |
| Test, first | TEST, part 1: this must not arrive. If it does, the alarm cannot be used with this receiver. |
| Test, second | TEST passed, if this is the only test message within five minutes. |

No text says anything about who is at home, and none names a room, a device or a place.

`cave watch` without `CAVE_ALERT_URL` prints today that nothing is watched and nothing leaves the server. With only `CAVE_SILENCE_URL` set it prints instead: `CAVE_ALERT_URL is not set: only the silence alarm reports; nothing else is watched.` With both empty the line stays as it is.

**`cave status`,** only with the variable set, never with the address and without a change of the exit status:

- `Silence alarm: armed; last report 5 min ago`
- `Silence alarm: armed; last report 40 min ago, 5 tries failed since (the receiver answered 429)`
- `Silence alarm: NOT ARMED: no report has worked yet (…)`
- `Silence alarm: NOT ARMED: this receiver does not answer as ntfy does, so no new alarm is kept there; tried again after an hour, then once a day`
- `Silence alarm: NOT ARMED: its record cannot be read (…); nothing is sent until it can`
- `Silence alarm: NOT ARMED: its record cannot be written, and nothing is sent without one`
- `Silence alarm: armed, but its receiver has a private address: in this home it falls silent with it`

**Switching it on** (about five minutes, a new part of `docs/server-silent.md`): a new topic with a long random name in the ntfy app; the line in `.env`; the test, after which exactly one message arrives; ten minutes later `cave status` says "armed". Once, when it suits: take the server off the network for 80 minutes and see both messages. **Switching it off:** empty the variable. The alarm that is still pending comes once, within 75 minutes. The guide says two things more: a phone that is only on the home's Wi-Fi gets nothing while the internet is down, and on Android "reports again" makes no sound while the alarm is still showing.

**Security and privacy**

- **What the service learns.** ntfy.sh gets the topic, the home's public address and the time every 15 minutes, and keeps its logs for up to 60 days ([privacy policy](https://docs.ntfy.sh/privacy/), 21 December 2026). So it can tell when the home was offline. It also gets the server's name, in the title. Whether that is all right is decided when the alarm is switched on. Google or Apple get only what is delivered.
- **Whoever knows the topic** can read the pending alarm and so see that the home is online, can cancel it and can send false ones. A long random name is the protection; on a server with accounts, a token.
- **No new way in:** the server only sends. Of the answer it uses two fields, `sequence_id` for a comparison and `time` as a number within bounds. No text from outside is printed, stored or run.
- **An own ntfy server** works if it stands elsewhere. For iPhones it needs `upstream-base-url`, so ntfy.sh is involved again.

**Acceptance.** Against a played ntfy in `tests/ops`, with a clock of its own, that keeps, replaces and delivers scheduled messages by the rules of the first table, the late writing included.

- A day of runs: at most 98 requests, nothing delivered, one message pending at every moment after the first run.
- A silence of 50 minutes delivers nothing, wherever it begins; one of 76 minutes delivers exactly one alarm and, after it, exactly one "reports again" with the right length. After it exactly one alarm is pending, under a new ID. The report under the new ID is accepted before "reports again" is sent, never after.
- The same with the home's clock years behind, years ahead and jumping during the silence.
- A lock held for three hours, `cave down`, and an empty `CAVE_ALERT_URL` do not stop the reports.
- The service away for 40 minutes: nothing. For 90: one false alarm, then the text that the server ran. Refused with 429: the same, and never more than one try a run. Every answer lost for a day: at most 150 requests.
- A name whose first address swallows the connection or hangs in its TLS handshake: the report gets out through the other family within the 10 seconds. Two families that both swallow it: over within them.
- An answer without `sequence_id`, one that is no JSON, a page of a foreign server: to the probe, one message sent; once armed, three; then one probe after an hour and one a day, one alert to `CAVE_ALERT_URL` in all, and `cave status` says why. A page that comes and goes: at most one early probe in 24 hours. When the receiver becomes suitable, the next probe arms it. Another address starts with the probe at once.
- **Each point of a run at which the process can die, and each answer that is lost: a silence of more than 75 minutes that begins right there delivers at least one alarm,** the runs after a silence included. Exceptions, named in the test: until the first report after a probe was accepted (the probe's text comes instead), a receiver that is not suitable, and an ntfy that lost what it had accepted. No alarm comes without a silence; at worst two alarms or two "reports again" for one.
- A second silence before the new ID was accepted, and one after it: an alarm each, and the length of the last one, not a sum, except where the first report after the silence was not recorded.
- A run as root leaves a file that the service user can read and write. A file that cannot be read is neither replaced nor followed by a probe.
- A full disk, with and without a stored ID: at most 98 requests a day and no repeated message. A damaged `silence.json`: a new probe, at worst one false alarm from the lost ID.
- The test: exit status 0 and 1 as in HS13, `silence.json` untouched. A receiver on a private address: the note in `cave status`.
- The variable emptied: no more requests, the file gone. `cave restore` with another value says so.
- The address and its token appear in no output, journal line, error or file of any test, also when the address is malformed or an exception quotes it.
- Without the variable: no request, no file, and the output of `cave watch` and `cave status`, `watch.json` and `CAVE_ALERT_URL`'s messages byte for byte as before.
- Every rule taken out makes a test fail. `make check`, the pipeline and the server rehearsal are green, its part `watch` included, since `watch.py` changes.
- **By the owner:** the test, and the 80 minutes. Until then it is not proven against the real service.

**A trial before the build** is optional: the code leaves little open, and the test of HS13 does the same later. If the owner wants it, these commands and nothing else, from any computer, with the topic subscribed on the phone and a new random part in the name:

```
curl -H "Delay: 3m" -H "X-Sequence-ID: trial" -d "first, must not arrive" https://ntfy.sh/example-4f9c27d1b8e3
sleep 15
curl -H "Delay: 1m" -H "X-Sequence-ID: trial" -d "second, arrives alone" https://ntfy.sh/example-4f9c27d1b8e3
sleep 5
curl "https://ntfy.sh/example-4f9c27d1b8e3/json?poll=1&scheduled=1"
```

The last one must list one message, "second", and the phone must get only that one within five minutes.

**Contracts that change** (in the implementer's pull request): concept 4.2 (the variable), 4.4 (what `watch` does, and its option), 4.5 (the row "Alerts without Home Assistant": the alarm, its file, its limits) and section 10 (what the service learns).

**Paths**
- **Own:** `silence.py` in `ops/cave_ops/` and its tests in `tests/ops/`.
- **Shared:** in `ops/cave_ops/` `alert.py` (a send that takes headers and returns the answer; `send` stays as it is), `envfile.py`, `paths.py`, `texts.py`, `commands/watch.py`, `commands/status.py`, `commands/restore.py`; `tests/ops/conftest.py`; `.env.example`, `docs/concept.md`, `docs/operations.md`, `docs/install.md`, `docs/server-silent.md`, `ops/README.md` and this file.
- **Known mismatch:** the comment in `cave-watch.service` says that the watch returns at once without `CAVE_ALERT_URL`. It stays: changing the unit would make every server ask for the provisioning.
- No unit, no provisioning, nothing in Home Assistant.

**Size:** one module of 250 to 350 lines, about twice as many of tests, one pull request.

**Risks**

- **A false alarm** when ntfy is away for over an hour. The message after it says so.
- **Going back to an older release** ends the reports: the alarm comes once and nothing follows. Empty the variable first.
- **ntfy changes the feature or its limits.** HS6 notices the first, `cave status` shows both, and the alarm that is still pending comes: it does not end in silence.
- **A receiver that is never suitable** shows the probe after an hour and then once a day until the variable is emptied or changed. That is meant.

**Settled on 24 December 2026**

1. The messages are in English, as all alerts of the server.
2. The alarm has high priority, at night too; the phone's own rules for the night decide.
3. Whether ntfy.sh may hear from the home every 15 minutes is decided when the alarm is switched on. It does not change the build.

### WP102 — Extras: what is on and where it is set

**State:** planned on 24 December 2026, revised the same day after a review; built. One pull request.

**Decided by the owner on 24 December 2026:** build the page, as an overview only: what there is, whether it is on, and where it is set. No switches on it.

**Is it worth it?** A little. Without it nobody can see in one place what the system can do and what of it is on: that is spread over the concept and a dozen guides. A home whose owner asks an assistant for such changes can do without it. It has a running price: every later option needs a row in its table, and a test insists on it.

**Waits for:** work packages 58 (the table of optional files), 79 (the table of the dashboard's texts) and 84 (the pattern of a generated dashboard of its own). All are merged.

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a state that is wrong, for anything on the page that switches, and for any value of the home's files on it.

**Goal.** One page lists every optional feature in one sentence each, says whether it is set up and whether it acts, and names the file, key, helper or variable that sets it.

**Background, read in the code**

- **The generator knows the state.** `tools/render_dashboard.py` gets the applied copy of `heating.yaml` and of every other file there is, after each `apply` and each update.
- **A block in `heating.yaml` decides that a feature exists; its switch decides whether it acts.** The pre-heat's switch off still learns and shows, the mould guard's off still warns (concept section 5.2, P10, M9).
- **The window reminder's switch off silences "Window left open" for its rooms too** (W10), and while `leaving_note` exists the reminder's message at leaving is not sent (J9).
- **Administrators only.** Home Assistant leaves a dashboard with `require_admin: true` out of the panels it tells anybody else (`websocket_get_panels`, Home Assistant 2026.12.2). `lovelace/config` still answers any user, and `lovelace/dashboards/list` gives every user the title and address. It hides the page and is no lock, so nothing private may be on it.

#### Deliverables

- **The table** `tools/features.py`, without Home Assistant: one row per optional part, with its file and key, what it needs first, its switch, the entity that shows its integration runs and its guide; beside it, for every key set of every validator, every `input_*` helper of the packages and every variable of `ops/cave_ops/envfile.py`, the row it belongs to or why it is no option.
- **The names and sentences** in `tools/dashboard_texts.py`, in both languages.
- **The page** `/cave-extras`, written by the generator as `extras.yaml`, with `require_admin: true` and an entry "Extras" in the sidebar.
- **The places a generated file needs:** its path, its placeholder from `init` and `cave_update`, its checksum in the record of the dashboards.
- **The documents:** concept sections 4.2 and 4.5 (contracts), 6 and 10; `docs/dashboard-and-notifications.md`, `docs/install.md`, `docs/operations.md`, `docs/demo.md`, `sim/README.md`, `custom_components/cave_update/README.md`, "Adding a feature" in `custom_components/cave_heating/README.md`, the part on an optional file in `ops/README.md`.

#### Rules

- **FE1 Where the state comes from.** The page is made from the applied copies, so it shows what was last applied, and says so. Whether something runs or acts it reads live, in its templates. It adds no entity, attribute, service or template sensor.
- **FE2 The words.** "Set up" or "Not set up" for the file. Beside them for a switch: "acts", "switched off", "learns only" (pre-heat) or "warns only" (mould protection). "Set up, but not running: see Settings → Repairs" when a switch is neither on nor off, or an integration's entity is missing or only restored: not loaded, or its applied copy refused. A device out of reach is not that. The holiday's switch is not shown: on means a holiday runs.
- **FE3 What to do.** Each row names what it needs first. Where `key: {}` is enough and nothing is missing, it shows that one line; a key that is there without a value is named. No other lines and no placeholders.
- **FE4 It only shows.** Markdown cards only. No action but one, which opens "More" of the heating dashboard, where the switches are. No card feature and no link in a text.
- **FE5 Rooms.** The pre-heat and the mould guard name the rooms that take part and those that do not, with the reason, and say when none can. No other row says "nothing to do". A per-room option names the rooms that have it.
- **FE6 What it never shows.** No value of a file, of a helper or of `.env`. Room names are the only words of the home on it.
- **FE7 Persons.** Rows about persons (who gets a message, the pollen forecast, what is in a parcel) carry the name, the sentence, the place and the guide, never a state. Homes that differ only in `recipients`, `details_for` or `pollen` give the same bytes.
- **FE8 Classes.** Options of an absent file are not listed. Set in Home Assistant (the helpers for messages to the phone and for the daily summary): set up or not, never the value. Set on the server or a device (`.env`, the plug, Bluetooth): no state, and the page says it cannot see it.
- **FE9 It cannot drift.** A test compares the table with every `*_KEYS` set and config class of the validators, every `input_*` helper and every variable of `.env`; a made-up one of each fails it.
- **FE10 No date on the page.** The same files give the same bytes.
- **FE11 Its own errors stay its own.** The generator makes the page after every other file, in its own `try`. On any error the page says that it could not be made, one line goes to standard error without the error's words, and everything else is written.

**What changes in a home at the update.** No feature is switched on, and there is no new entity, automation or message. The other generated files stay byte for byte the same. New in every home: `dashboards/extras.yaml` and one entry in the sidebar of administrators, which each of them can hide.

**How it fails.** The page is older than the files: it says so. The generator fails for another dashboard: as before, nothing is written. An update from a release without the page: the placeholder until the new generator has run. After going back the entry is gone and the file lies unused.

#### Acceptance

- A walk over `extras.yaml` of every test home finds no action but `none` and `navigate`, no feature, no entity card and no link.
- In a real Home Assistant: a switch on, off, missing and only restored; an integration not loaded; a device out of reach; a helper empty and set; each in its own words, never the helper's value.
- For every block where the line is shown: `heating.yaml` with what it needs and the line is accepted by the real validator, and refused without any one of its needs.
- A made-up key, key set, helper and variable each fail FE9's test.
- Homes whose entities and texts are marked words: none is on the page. Homes that differ only in what is about persons: the same bytes.
- A forced error, and a page that cannot be written, leave every other file as it would be.
- A mould guard without a room that can; a room left out; a pre-heat room without a schedule; `mould:` without a value; room names with markup, a template, quotes and a backtick.
- Golden files in both languages; every existing golden file unchanged.
- An update from the release before and a recovery: the page or the placeholder; a second run writes nothing.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): compare the page with the files; look at the sidebar of an account that is no administrator's; look at it on a phone.

**Not part of it:**
- Switching from the page, writing a file, running a command, an editor, thresholds, a history.
- A second step, `starts_on: false` for the airing reminder, the summer hints and "Dry air", so that they can be added silent and chosen by their switches later. Not planned; a plan of its own if the owner asks.

**Paths**
- **Own:** `tools/features.py`, its tests and golden files in `tests/tools/`.
- **Shared:** `tools/render_dashboard.py`, `tools/dashboard_texts.py`; `homeassistant/configuration.yaml`; `custom_components/cave_update/__init__.py`; in `ops/cave_ops/` `paths.py`, `dashboard.py`, `state.py`, `commands/_update_dashboard.py`, `commands/init.py`, `commands/demo.py`, with their tests; `tests/e2e/test_dashboard_browser.py`; the documents above and this file.
- **Beside other packages:** whoever adds a key, a helper or a variable after this package adds its row and its two sentences here.
