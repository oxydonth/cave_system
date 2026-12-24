# The window guess and the home's recorded airings

| | |
|---|---|
| Work package | 56 ([work-packages.md](../work-packages/056-window-guess.md#wp56--open-window-guessed-from-the-room-sensor)) |
| Rules | Concept section 5.10, "A guess from the room sensor", W13 to W20 ([concept.md](../concept.md#510-window-open-reminder)) |
| Data | 18 events of the owner's home, exported by the owner in his own session and handed over as readings by seconds from each event's start, without a date or a time of day. Of them, the room sensors' temperature and humidity are in the repository as test data since work package 56, by seconds from each event's start only; the outdoor and hallway readings are not |
| State | The analysis behind the plan of 16 December 2026, revised after the plan's review on the same day. The build (work package 56) repeats it with its own module, `custom_components/cave_heating/window_guess.py`, on the recorded readings, which it adds as test data (`tests/cave_heating/fixtures/window_guess/events.json`, `tests/cave_heating/test_window_guess_recordings.py`): every row below and every fall outside the events comes out the same, each time within 18 s of the table's, so no time of the table is moved (section "The build's run" below) |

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

**Readings that were not known.** In all 18 recordings one state was unavailable: in e01 at 5898 s, after the
window was closed, both sensors of the room and the hallway's at once, for 37 s. No state was unknown or out of
range. The analysis held the dew point before it through it, as W14 now does for a gap shorter than 10 minutes.
Home Assistant writes a state only when the value changes, so long spans without a state are not gaps: the longest
was 655 s of the humidity in e13, and the temperature, in steps of 0.1 K, often stood longer.

**History.** Each recording begins 45 minutes before its event, while the rule looks back 90 minutes
(`guess_within`). For a fall in the first 45 minutes after an event's start, the analysis had less history than the
rule will have in the home: a higher level 45 to 90 minutes before the start would make a fall larger. e05's
highest value was held near the recording's first moment, and n01 to n04 had only these 45 minutes before their
spans. The margins and the grid below hold for the recordings as they are.

## How the numbers were computed

- **Dew point.** From each pair of the latest temperature and humidity, with the Magnus formula and coefficients of
  the mould guard (concept section 5.12, M4; `custom_components/cave_heating/mould.py`). The absolute humidity in
  g/m³ was computed too; its falls stand in about the same proportions as the dew point's, so the plan keeps the dew
  point, which the guard already shows.
- **The median.** As W14 defines it: at each moment, the dew points held within the last 5 minutes, each weighted by
  the part of its holding that lies inside those 5 minutes; the median is the lowest dew point whose weight, with
  that of all lower ones, reaches half of the total. It was evaluated every 10 seconds. With the mean of the two
  values at an exact half, or the higher one, every event gives the same result; only e11's begin moves (to 4090 s).
  A first version of the analysis used the median of 30 samples taken every 10 seconds instead: with the mean of the
  two middle samples it gives the same openings, with the lower one n04 begins a guess. So the rule defines the
  median by time, as above, and the build tests it.
- **The rule.** A guessed opening begins when the median is `guess_fall` or more below its highest value within the
  last `guess_within`, counting only medians since the last guessed closing in the room (W14a); it ends when the
  median has risen `guess_recover` above its lowest since the opening began (W15). The level's time is the last
  moment the median had its highest value.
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
- **Begins** and **level held at**: when the guess begins, and the last moment its level, the highest value it fell
  from, was held, in seconds from the start.
- **Ends** and **after the closing**: when the guess sees the window closed, and how long after the real closing.
- **Notification**: whether the first stage notifies (all events were below 15 °C outside, so W5 lets it through).

| Event | Kind | Room | Thermostat | Open | Dew point fall | Temperature fall | Gap | Begins | Level held at | Ends | After the closing | Notification |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e01 | tilted | bathroom | no | 1496 | 0.81 | 0.10 | 4.8 | none | | | | no |
| e02 | left open | bathroom | no | 5400 | 1.32 | 0.00 | 2.8 | 3480 | 310 | 5610 | 210 | yes |
| e03 | left open | bathroom | no | 9700 | 3.28 | 1.10 | 5.2 | 1000 | 220 | 9990 | 290 | yes |
| e04 | tilted | bathroom | no | 2582 | 1.38 | 0.00 | 4.8 | 2030 | 280 | 2860 | 278 | yes |
| e05 | door to a cold room | living room | yes | 4980 | 1.57 | 0.50 | 5.1 | 310 | −2650 | 820 | ended 4160 s before the door was shut | yes |
| e06 | wide open | living room | yes | 360 | 0.37 | 0.10 | 4.4 | none | | | | no |
| e07 | shower, then tilted | bathroom | no | 10260 | 4.18 | 1.00 | 12.1 | 4180 | 3050 | 14610 | 622 | yes |
| e08 | cross draught | living room | yes | 770 | 0.57 | 0.10 | 4.2 | none | | | | no |
| e09 | shower, then tilted | bathroom | no | 26840 | 3.31 | 1.10 | 4.2 | 2010 | 900 | 26940 | 100 | yes |
| e10 | left open | bathroom | no | 5040 | 1.80 | 0.50 | 3.4 | 2900 | 560 | 5600 | 560 | yes |
| e11 | left open | bathroom | no | 5100 or more | 1.42 | 0.50 | 3.0 | 4160 | 1820 | not recorded | | yes |
| e12 | left open | bathroom | no | 10020 | 3.43 | 0.90 | 7.2 | 2540 | 710 | 10070 | 50 | yes |
| e13 | wide open | bedroom | yes | 480 | 0.18 | 0.10 | 5.3 | none | | | | no |
| e14 | wide open | living room | yes | 287 | 1.92 | 0.00 | 5.0 | 230 | −50 | not recorded | | yes |
| n01 | eco, no window | living room | yes | 7200 | 0.13 | 0.20 | 5.6 | none | | | | no |
| n02 | eco, no window | bedroom | yes | 7200 | 0.06 | 0.40 | 4.7 | none | | | | no |
| n03 | eco, no window | living room | yes | 7200 | 0.46 | 0.60 | 5.3 | none | | | | no |
| n04 | supply drop, window shut | bathroom | no | 8860 | 0.84 | 0.60 | 1.9 | none | | | | no |

Notes on single rows:

- e03, e09: the temperature fell by about 1 K, from the boiler's lower supply (e03, marked at 2960 s) and from a
  closed valve (e09), not from the window alone.
- e05: its level was held 2650 s before the start, near the recording's first moment; with more history it might
  have been held earlier still.
- e07: its row counts from the tilting at 3728 s; the gap is large because the shower had raised the room's dew
  point. The level was held during the shower's plateau, before the tilting.
- e09: its start is the shower's; when the window was tilted after it is not recorded, so its guess at 2010 s, from
  a level held at 900 s, may have begun from the shower's decay before the window was tilted.
- e14: the window was opened about 100 s before the reported start; the recording ends at 290 s, 3 s after the
  closing, so the guess's end is not in it.
- e02, e10, e11: the level the guess fell from was held while a person was in the bathroom (at 310, 560 and 1820 s),
  which raised the dew point by up to 1 K. Measured from the level before the person came in, e02 fell about 0.75 K
  and e11 about 0.6 K: below `guess_fall`.
- n02: its eco change began nothing (0.06 K); 14 minutes before it, outside the event, a fall in the bedroom and the
  hallway began one (below).

**Summary.** Every window left open 50 minutes or more (e02, e03, e07, e09, e10, e11, e12) begins a guess and is
notified, the earliest 452 s (e07, after its tilting) and the latest 4160 s (e11) after the opening. The guess ends
50 to 622 s after each recorded closing, within the reminder's `delay` of 20 minutes. None of the four events
without a window (n01 to n04) begins one. The door to the winter garden (e05) begins one, which ends after 820 s
while the door is still open. Not begun: the 25-minute tilt e01 and the two short wide-open airings e06 and e13.

**How clean the seven are.** Only e03 and e12 were caught by the window alone. e02, e10 and e11 were helped by a
person who raised the dew point when the window was opened (above). e07 and e09 fell mostly from a shower's peak:
e07's guess came 452 s after its tilting, and e09's may have come before its tilting. So "7 of 7" says that every
window left open was notified in these recordings, not that the window alone would always have been enough.

## How much room the defaults leave

| | Value | Against the default |
|---|---|---|
| Smallest dew point fall among the windows left open 50 minutes or more (e02) | 1.32 K | 0.22 K above `guess_fall` 1.1 K |
| Largest fall among the events without a window (n04) | 0.84 K | 0.26 K below `guess_fall` |
| Largest rise of the median above its running low while a guessed window was still open (e02, 80 s before its closing) | 0.20 K | 0.10 K below `guess_recover` 0.3 K |
| Smallest rise of the median within 20 minutes after a closing (e10) | 0.32 K | 0.02 K above `guess_recover` |

These margins hold for the recordings, with their 45 minutes of history before each event (above). The smallest
fall among the windows left open, e02's, also relies on a person's moisture at the start.

The same events, with other values of `guess_within` and `guess_fall` (the 5-minute median and `guess_recover`
0.3 K kept): windows begun of 12, then windows left open 50 minutes or more begun of 7, and in bold an event without
a window that begins one.

| `guess_within` | 0.8 K | 0.9 K | 1.0 K | 1.1 K | 1.2 K | 1.3 K |
|---|---|---|---|---|---|---|
| 30 min | 9, 6 of 7 | 7, 5 of 7 | 7, 5 of 7 | 6, 4 of 7 | 5, 4 of 7 | 5, 4 of 7 |
| 45 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 8, 6 of 7 | 7, 5 of 7 | 7, 5 of 7 |
| 60 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 8, 6 of 7 | 8, 6 of 7 |
| 75 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 8, 6 of 7 |
| 90 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | **9, 7 of 7** (proposed) | 9, 7 of 7 | 9, 7 of 7 |
| 120 min | 10, 7 of 7, **n04** | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 | 9, 7 of 7 |

The proposed values lie inside a block (75 to 120 minutes, 0.9 to 1.2 K) where the result on the recordings is the
same, so a small change does not turn it over at once. Beyond 45 minutes the grid compares a longer look back than
the recordings' 45 minutes of history can fully show (above). Within 30 minutes or less, the windows left open in
mild weather (e02, e10, e11) fall too slowly; the plan before this one had 10 minutes.

The smoothing matters more than the two keys. With the median over 2 to 4 minutes, n04 begins a guess: a burst of
moisture lasting about a minute passes such a median, and its fall then exceeds 1.1 K. With 5 minutes it does not.
With 6 minutes e10's end comes 2550 s after its closing, and with 7 minutes or more e14 is not begun within the
290 s its recording covers. So the plan fixes the median at 5 minutes, as part of the rule, not as a key.

`guess_recover` between 0.2 and 0.5 K gives the same openings; 0.1 K ends e07 and e12 early and begins them again (two
notifications for one window); 0.7 K sees e09's closing 1680 s late and e10's not at all within its recording.

## The build's run

The module evaluates the median at each state of either sensor and once a minute, as the controller does (W14),
where this analysis evaluated it every 10 seconds; the moment a level was held is the last evaluation at which
the median had it (W14a). Run through it with the defaults, each event begins, is seen closed and notifies as the
table above says, and so do the six falls outside the events (below). The times move by at most 18 s: e09 begins
at 2028 s instead of 2010, e07's fall after the event at 16476 s instead of 16460, n02's fall before the eco
change ends at −347 s instead of −360, and every other time by 11 s or less. The acceptance allows 60 s, so the
table stands as it is.

## What no defaults can do

The owner decided on 16 December 2026 to accept these misses, and a door to a cold room guessed as a window
(concept section 5.10, "What the owner decided").

- **The short wide-open airings e06 and e13.** Their dew point fell by 0.37 and 0.18 K: in e06 a person was in the
  room and the radiator heated against the window, in e13 the winter garden's outer door was open at the same time
  and the bedroom's sensor barely moved. Any `guess_fall` that low begins a guess in n03 (0.46 K, an eco change),
  n04 (0.84 K) and e08 (0.57 K, a draught from another room). They are accepted as misses: the guess is for windows
  left open, and both were closed within 8 minutes. The owner reported one more airing of the same pattern, after
  these recordings: about 5 minutes through two doors and a window, in which the living
  room's dew point barely fell and the rule begins no guess. It is not in the recordings handed over and adds no
  numbers here.
- **The 25-minute tilt e01** fell by 0.81 K, below n04's 0.84 K. It was closed after 25 minutes, 5 minutes after a
  contact's first reminder would have come.
- **The door to the winter garden (e05)** dries the living room as a window does and begins a guess after 310 s. It
  ends after 820 s, when the room's air has mixed, while the door stays open. No rule on the room's own sensor tells
  the two apart; the notification asks. Accepted.

## A person coming in while a guessed window is open

A person raises the dew point by up to 1 K, and `guess_recover` needs 0.3 K: someone who comes into a bathroom whose
guessed window is still open ends the guess, its notification is removed, and once the room has dried again below
the new level a second guess and notification can follow. In the recordings this did not happen: the largest rise
while a guessed window was open was 0.20 K, 80 s before e02's closing, when someone came to close it. The plan
accepts the case (concept section 5.10, "What the guess cannot know") and limits how often it can repeat: no room
gets a second notification within 30 minutes of its last one (W16). The shortest time between two notifications of
the same room in the recordings was 2240 s (e14: the winter garden's door to the garden, then the window), so the
limit loses none of them; a limit of 60 minutes would have dropped e14's window.

## A shower with the window shut

A shower raises the dew point by several kelvin, and the guess measures from the highest value within 90 minutes, so
the question is how the shower's own decay falls with the window shut. What the recordings show, as the median's
fall below the shower's peak after 5, 10, 20 and 30 minutes, and when a guess began:

| Event | Rise to the peak | 5 min | 10 min | 20 min | 30 min | Guess after the peak | Window |
|---|---|---|---|---|---|---|---|
| e07, the shower | 8.3 K | 0.04 K | 0.08 K | 0.58 K | 1.59 K | 1320 s | shut until 868 s after the peak, then tilted |
| e09, the shower | 6.0 K | 0.00 K | 0.41 K | 1.00 K | 1.36 K | 1420 s | tilted at a time not recorded |
| e02, after the closing (unlabelled) | 7.4 K | 0.15 K | 0.44 K | 1.94 K | 2.84 K | 840 s | not known |
| e01, after the closing (unlabelled) | 3.2 K | 0.67 K | 0.67 K | 1.12 K | not recorded | 1140 s | not known |
| n04, a burst of a minute | 3.3 K | 0.09 K | 0.15 K | 0.51 K | 0.66 K | none | shut |

- The one labelled shower with the window shut, e07 before its tilting, held its peak: 0.08 K in 10 minutes. The
  door is not recorded; with the door shut the moisture has nowhere to go. That rests on 868 s only, until
  the window was tilted: over that span the shower alone began no guess, and what it would have done later is not
  recorded.
- A shower with the window shut and the door open is not labelled in the recordings. The unlabelled falls after e02
  and e01 may be such showers, or a window opened after them; their first 10 minutes (0.44 and 0.67 K) are not told
  apart from e09's (0.41 K), whose window was tilted at some point.
- A rule "no guess within X minutes after the median rose by more than Y K" (say Y 2 K) keeps e07 and e09 only with X
  below 22 minutes: their guesses came 1320 and 1420 s after the peak. With X 20 minutes it would hold back the
  unlabelled guesses after e02 (840 s) and e01 (1140 s), and a shower's decay that reaches 1.1 K only after 20
  minutes would still be guessed. The recordings cannot say how many showers with the window shut such a rule would
  catch, and with X 20 minutes e07 would keep exactly 2 minutes to spare and e09 under 4.

The owner decided on 16 December 2026 (concept section 5.10, decision 6): no rule of its own for a shower. A notification after a shower with the window shut and the door open is accepted for the first stage, a window opened after a shower is still notified, and the owner labels his showers from now on, so that a hold-off rule can be judged later on real numbers.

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
  also falls by itself (by 2.8 K in the unexplained fall before n02), not every home has such a room, and it would
  make one room's guess depend on another's sensor. Not used.

## Falls outside the recorded events

The recordings run from 45 minutes before each event to 90 minutes after it. Six falls outside the labelled spans
begin a guess. The owner's notes explain two of them (16 December 2026). The others are not known: the table leaves
them unlabelled, and they count as neither a right nor a wrong guess. The one after e01 appeared only with the
median defined by time and was not put to the owner; it is unlabelled as the others.

| Event | Begins | Ends | Fall | What the readings show | Label |
|---|---|---|---|---|---|
| e14 | −2010 | −1640 | 1.53 K | The living room's dew point fell fast 34 minutes before e14's window was opened | The winter garden's door to the garden open, e13's other opening, reaching the living room: a door to a cold room, guessed as a window, accepted as for e05 |
| e07 | 16460 | not recorded | 2.80 K | A later shower, followed by a tilted window | e09's window (the same opening as e09's at 2010 s): right |
| n02 | −830 | −360 | 1.42 K | The bedroom's and the hallway's dew points fell at the same moment (the hallway's by 2.8 K) 14 minutes before the eco change | Not known: unlabelled |
| e02 | 8490 | not recorded | 4.86 K | The fall after a shower 30 minutes after the window was closed | Not known: unlabelled |
| e09 | 29330 | not recorded | 1.85 K | A fall after a rise 33 minutes after the window was closed | Not known: unlabelled |
| e01 | 6630 | not recorded | 1.30 K | The fall after a shower 66 minutes after the window was closed | Not known: unlabelled |
