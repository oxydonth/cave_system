# The window guess and the home's recorded airings

| | |
|---|---|
| Work package | 56 ([work-packages.md](../work-packages.md#wp56--open-window-guessed-from-the-room-sensor)) |
| Rules | Concept section 5.10, "A guess from the room sensor", W13 to W20 ([concept.md](../concept.md#510-window-open-reminder)) |
| Data | 18 events of the owner's home, exported by the owner in his own session and handed over as readings by seconds from each event's start, without a date or a time of day. The readings are not in the repository; the build adds them as test data (work package 56) |
| State | The analysis behind the plan of 16 December 2026. The build repeats it with its own module and updates the table where its evaluation, once a minute and at every change, moves a time by more than a minute |

This document says what the recordings show, which rule and defaults the plan takes from them, how much room the
defaults leave, and what no defaults can do. Every number below is derived from the recordings: falls and gaps in
kelvin, times in seconds from the event's start.

## The recordings

Each event has the room sensor's temperature and relative humidity as Home Assistant wrote them (a new state at
every change, every few seconds to a minute; the humidity in steps of 0.1 %, the temperature in steps of 0.1 K),
the outdoor temperature and humidity of the weather service (coarse), and the hallway's sensor for comparison, from
45 minutes before the start to 90 minutes after the end. The kinds:

| Kind | Events | What happened |
|---|---|---|
| tilted | e01, e04 | A bathroom window tilted for 25 and 43 minutes, the door shut, the radiator's hand valve open |
| left open | e02, e03, e10, e11, e12 | A bathroom window tilted for 50 minutes or more (84 minutes to almost 3 hours; e11's end is not known, it was still open 85 minutes after the start) |
| shower, then a window | e07, e09 | A shower with the window shut, then the window tilted (e07: from 3728 s, with 13 minutes wide open in between; e09: for about 7 hours) |
| wide open | e06, e13, e14 | A big window opened wide for 5 to 8 minutes in the living room or the bedroom, which have thermostats |
| door to a cold room | e05 | The living room's door to the unheated winter garden open for 83 minutes, a person in the room |
| cross draught | e08 | The living room while the bathroom's window was wide open |
| no window | n01, n02, n03 | A room's schedule going from comfort to eco, windows shut |
| no window | n04 | The bathroom after e03, window shut, while the boiler lowered its supply: the room cools by itself |

Not every kind has two events in a heated and an unheated room, as section 5.10 asked: the bathroom, where the
owner airs most, has no thermostat of the system, and the rooms with thermostats have only wide-open airings, the
door, the draught and the eco changes. The table says what that leaves open.

## How the numbers were computed

- **Dew point.** From each pair of the latest temperature and humidity, with the Magnus formula and coefficients of
  the mould guard (concept section 5.12, M4; `custom_components/cave_heating/mould.py`). The absolute humidity in
  g/m³ was computed too; its falls stand in the same proportions as the dew point's (n04 against e02: 0.52 and
  0.66 g/m³, 0.88 and 1.35 K), so the plan keeps the dew point, which the guard already shows.
- **States as held.** Each reading holds until the next one, evaluated on a grid of 10 seconds.
- **Smoothing.** The median of the dew points held over the last 5 minutes, each weighted by how long it was held.
- **The rule.** A guessed opening begins when that median is `guess_fall` or more below its highest value within the
  last `guess_within`, counting only the time since the last guessed closing in the room; it ends when the median has
  risen `guess_recover` above its lowest since the opening began.
- **Counting.** An opening counts for a window when it begins between the window's opening (e07: its tilting, at
  3728 s) and its closing, with 2 minutes' grace before the start (10 minutes for e11, whose start was estimated
  from the data, and 5 for e13 and e14, whose starts were approximate). For n01 to n04 every opening that begins
  between the start and the end is a false one.

## The result with the proposed defaults

`guess_fall` 1.1 K, `guess_within` 90 minutes, `guess_recover` 0.3 K, the 5-minute median. Columns:

- **Open**: how long the window (or door) was open, in seconds; for n01 to n04 the span looked at.
- **Dew point fall**: the largest fall of the median below its highest within 90 minutes while the window was open
  (for n01 to n04, within the span), in K. The guess begins where this reaches 1.1.
- **Temperature fall**: the same for the room temperature, in K.
- **Gap**: the room's dew point at the start minus the outdoor dew point, in K: how much drier the outdoor air was.
- **Begins** and **level held at**: when the guess begins, and when the highest value it fell from was held, in
  seconds from the start.
- **Ends** and **after the closing**: when the guess sees the window closed, and how long after the real closing.
- **Notification**: whether the first stage notifies (all events were below 15 °C outside, so W5 lets it through).

| Event | Kind | Room | Thermostat | Open | Dew point fall | Temperature fall | Gap | Begins | Level held at | Ends | After the closing | Notification |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e01 | tilted | bathroom | no | 1496 | 0.81 | 0.10 | 4.8 | none | | | | no |
| e02 | left open | bathroom | no | 5400 | 1.35 | 0.00 | 2.8 | 3270 | 150 | 5450 | 50 | yes |
| e03 | left open | bathroom | no | 9700 | 3.27 | 1.10 | 5.2 | 1030 | 110 | 9990 | 290 | yes |
| e04 | tilted | bathroom | no | 2582 | 1.37 | 0.00 | 4.8 | 2030 | 140 | 2850 | 268 | yes |
| e05 | door to a cold room | living room | yes | 4980 | 1.57 | 0.50 | 5.1 | 310 | before −2700 | 810 | ended 4170 s before the door was shut | yes |
| e06 | wide open | living room | yes | 360 | 0.37 | 0.10 | 4.4 | none | | | | no |
| e07 | shower, then tilted | bathroom | no | 10260 | 4.16 | 1.00 | 12.1 | 4170 | 2870 | 14590 | 602 | yes |
| e08 | cross draught | living room | yes | 770 | 0.57 | 0.10 | 4.2 | none | | | | no |
| e09 | shower, then tilted | bathroom | no | 26840 | 3.30 | 1.10 | 4.2 | 2010 | 580 | 26930 | 90 | yes |
| e10 | left open | bathroom | no | 5040 | 1.80 | 0.50 | 3.4 | 2910 | 500 | 5550 | 510 | yes |
| e11 | left open | bathroom | no | 5100 or more | 1.43 | 0.50 | 3.0 | 4070 | 1670 | not recorded | | yes |
| e12 | left open | bathroom | no | 10020 | 3.42 | 0.90 | 7.2 | 2550 | 590 | 10060 | 40 | yes |
| e13 | wide open | bedroom | yes | 480 | 0.16 | 0.10 | 5.3 | none | | | | no |
| e14 | wide open | living room | yes | 287 | 1.94 | 0.00 | 4.9 | 230 | −320 | not recorded | | yes |
| n01 | eco, no window | living room | yes | 7200 | 0.13 | 0.20 | 5.6 | none | | | | no |
| n02 | eco, no window | bedroom | yes | 7200 | 0.08 | 0.40 | 4.7 | none | | | | no |
| n03 | eco, no window | living room | yes | 7200 | 0.45 | 0.60 | 5.3 | none | | | | no |
| n04 | supply drop, window shut | bathroom | no | 8860 | 0.88 | 0.60 | 1.9 | none | | | | no |

Notes on single rows:

- e03, e09: the temperature fell by about 1 K, from the boiler's lower supply (e03, marked at 2960 s) and from a
  closed valve (e09), not from the window alone.
- e07: its row counts from the tilting at 3728 s; the gap is large because the shower had raised the room's dew
  point. The level was held during the shower's plateau, before the tilting.
- e09: its start is the shower's; when the window was tilted after it is not recorded.
- e14: the window was opened about 100 s before the reported start; the recording ends at 290 s, 3 s after the
  closing, so the guess's end is not in it.
- e02, e10, e11: the level the guess fell from was held while a person was in the bathroom (at 150, 500 and 1670 s),
  which raised the dew point by up to 1 K. Measured from the level before the person came in, e02 fell about 0.75 K
  and e11 about 0.6 K: below `guess_fall`. The guess catches these left-open windows partly because someone was in
  the room when they were opened.
- n02: its eco change began nothing (0.08 K); 15 minutes before it, outside the event, a fall in the bedroom and the
  hallway began one (below).

**Summary.** Every window left open 50 minutes or more (e02, e03, e07, e09, e10, e11, e12) begins a guess and is
notified, the earliest 442 s (e07, after its tilting) and the latest 4070 s (e11) after the opening. The guess ends 40 to 602 s after each recorded
closing, well within the reminder's `delay` of 20 minutes. None of n01 to n04 begins one. The door to the winter
garden (e05) begins one, which ends after 810 s while the door is still open. Not begun: the 25-minute tilt e01 and
the two short wide-open airings e06 and e13.

## How much room the defaults leave

| | Value | Against 1.1 K |
|---|---|---|
| Smallest dew point fall among the windows left open 50 minutes or more (e02) | 1.35 K | 0.25 K to spare |
| Largest fall among the events without a window (n04) | 0.88 K | 0.22 K to spare |
| Largest rise of the median above its running low while a guessed window was still open (e03) | 0.19 K | 0.11 K below `guess_recover` |
| Smallest rise of the median within 20 minutes after a closing (e10) | 0.32 K | 0.02 K above `guess_recover` |

The same events, with other values of `guess_within` and `guess_fall` (the 5-minute median and `guess_recover`
0.3 K kept): windows begun of 12, then windows left open 50 minutes or more begun of 7, and in bold an event without
a window that begins one.

| `guess_within` | 0.8 K | 0.9 K | 1.0 K | 1.1 K | 1.2 K | 1.3 K |
|---|---|---|---|---|---|---|
| 30 min | 9, 6 of 7 | 7, 5 of 7 | 7, 5 of 7 | 6, 4 of 7 | 5, 4 of 7 | 5, 4 of 7 |
| 45 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 8, 6 of 7 | 7, 5 of 7 | 7, 5 of 7 |
| 60 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 8, 6 of 7 | 8, 6 of 7 |
| 75 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 |
| 90 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | **9, 7 of 7** (proposed) | 9, 7 of 7 | 9, 7 of 7 |
| 120 min | 10, 7 of 7, **n04** | 9, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 |

The proposed values lie inside a block (75 to 120 minutes, 1.0 to 1.3 K) where the result is the same, so a
small change in the home does not turn it over at once. Within 30 minutes or less, the windows
left open in mild weather (e02, e10, e11) fall too slowly; the plan before this one had 10 minutes.

The smoothing matters more than the two keys. With the median over 2 to 4 minutes, n04 begins a guess: a burst of
moisture lasting about a minute passes such a median, and its fall then exceeds 1.1 K. With 5 or 6 minutes it does not. With 7 minutes or more, e14 is not begun
within the 290 s its recording covers, and with 6 minutes e10's end comes 2560 s after its closing. So the plan fixes
the median at 5 minutes, as part of the rule, not as a key.

`guess_recover` between 0.2 and 0.5 K gives the same openings; 0.1 K ends e07 and e12 early and begins them again (two
notifications for one window); 0.7 K sees e09's closing 1670 s late and e10's not at all within its recording.

## What no defaults can do

The owner decided on 16 December 2026 to accept these misses, and a door to a cold room guessed as a window
(concept section 5.10, "What the owner decided").

- **The short wide-open airings e06 and e13.** Their dew point fell by 0.37 and 0.16 K: in e06 a person was in the
  room and the radiator heated against the window, in e13 the winter garden's outer door was open at the same time
  and the bedroom's sensor barely moved. Any `guess_fall` that low begins a guess in n03 (0.45 K, an eco change),
  n04 (0.88 K) and e08 (0.57 K, a draught from another room). They are accepted as misses: the guess is for
  windows left open, and both were closed within 8 minutes.
- **The 25-minute tilt e01** fell by 0.81 K, below n04's 0.88 K. It was closed after 25 minutes, 5 minutes after a
  contact's first reminder would have come.
- **The door to the winter garden (e05)** dries the living room as a window does and begins a guess after 310 s. It
  ends after 810 s, when the room's air has mixed, while the door stays open. No rule on the room's own sensor tells
  the two apart; the notification asks. Accepted.

## Signals looked at and not proposed

- **The temperature.** The rule planned before, a fall of 1.0 K within 10 minutes, begins nothing in any of the 18
  events, not even in the wide-open airings: the radiator heats against the window, and the temperature at the
  sensor fell by at most 0.1 K in every tilted window shorter than an hour and every wide-open airing. Where it fell
  more (e03, e07, e09, up to 1.1 K over hours), it fell as much without a window (n03 and n04: 0.6 K). It is not used
  in the first stage, not even as a support.
- **The flicker of the humidity reading.** The number of times per 10 minutes the reading turns from rising to
  falling or back rose with some tilted windows (e09, e11, e12: 35 to 44, against 18 to 28 before them) but fell with
  others (e01: 24 against 35, e10: 34 against 48), and was as high in n04 with the window shut (37). Not a signal
  that holds.
- **The outdoor dew point.** The gap between the room's dew point and the outdoor air's was 2.8 K or more for every
  window in the recordings, so it explains nothing here. A window cannot dry a room whose air is no wetter than the
  outdoor air; the system reads the outdoor temperature only (section 5.7), which bounds the outdoor dew point from
  above, and W5 already holds notifications back at 15 °C and above. The guess does not use it.
- **Another room's sensor as a reference.** The hallway's dew point would cancel what the whole flat does, but it
  also falls with an airing elsewhere (by 2.8 K in the unlabelled airing before n02), not every home has such a room,
  and it would make one room's guess depend on another's sensor. Not used.

## Falls outside the recorded events

The recordings run from 45 minutes before each event to 90 minutes after it. Five falls outside the labelled spans
begin a guess. The owner's notes explain two of them (16 December 2026). The other three are not known: the table
leaves them unlabelled, and they count as neither a right nor a wrong guess.

| Event | Begins | Ends | Fall | What the readings show | Label |
|---|---|---|---|---|---|
| e14 | −2020 | −1640 | 1.53 K | The living room's dew point fell fast 34 minutes before e14's window was opened | The winter garden's door to the garden open, e13's other opening, reaching the living room: a door to a cold room, guessed as a window, accepted as for e05 |
| e07 | 16460 | not recorded | 2.67 K | The second shower of that day, followed by a tilted window | e09's window (the same opening as e09's at 2010 s): right |
| n02 | −830 | −250 | 1.40 K | The bedroom's and the hallway's dew points fell at the same moment (the hallway's by 2.8 K) 14 minutes before the eco change | Not known: unlabelled |
| e02 | 8480 | not recorded | 4.87 K | The fall after a shower 30 minutes after the window was closed | Not known: unlabelled |
| e09 | 29320 | not recorded | 1.76 K | A fall after a rise 33 minutes after the window was closed | Not known: unlabelled |

A shower's moisture leaving through an opened door while the window stays shut would fall as e09's window does, and
would probably be guessed as a window. No such event was recorded: every recorded shower was followed by a tilted
window.
