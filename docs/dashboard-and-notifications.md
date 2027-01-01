# Heating dashboard and notifications

Two things a person sees of the heating system: the dashboard at `/cave-heating`, generated from the
room description, and the notifications that tell you when something needs attention. The
concept (section 6) says what they contain; this page says how to use and change them.

## The dashboard

### What it shows

The dashboard is laid out for a phone (work package 68): its first tab shows what matters at a
glance on one screen, and every detail is one tap away. Its tabs are **Home** (the start view),
**Costs** (only with a cost configuration, below), **Plan** (only with `cave/plan.yaml`, below)
and **More**. Maintenance, the insights (only with `insights:` in `heating.yaml`) and each room's
page are subviews, not tabs: each has a back arrow, maintenance and the insights to "More", a
room's page to the start view. With parcels there is one more subview, the parcels' page
(`/cave-heating/parcels`), whose back arrow leads back to where it was opened. Every address stays
as it was: `/cave-heating/rooms` (the start view), `/cave-heating/maintenance`,
`/cave-heating/costs`, `/cave-heating/insights` and
`/cave-heating/room-<room id>`, so bookmarks and the notifications' buttons keep their targets;
"More" is `/cave-heating/more` and the plan `/cave-heating/plan`. On a phone the cards stand in
one column; on a wider screen the sections stand side by side. The rooms are in the order of
`cave/heating.yaml`.

**The start view** (`/cave-heating/rooms`), in this order:

| Part | Cards |
|---|---|
| The banner | A yellow box "Needs attention", shown only while something does (below); a tap on it opens the maintenance view |
| Who is home | A heading "Who is home" with a row of chips: whether the home counts as occupied ("Detected"), and, if `presence` is set in the file, each entity that says who is home, as a chip with the entity's name and its icon: coloured while the entity is at home, grey while it is away (a `device_tracker` or `person` counts as away only in the state `not_home`; the chip shows no state text). Under it a tile with the home mode (`auto`, `away`, `off`; a tap opens its dialog, which sets it; a chip would be lower than a finger needs), then **Leaving now**, shown while the home mode is `auto`, sets it to `away`; **Back home**, shown while it is `away`, sets it to `auto`. Each first asks "Set the home to away?" or "Set the home to auto?" and does nothing unless confirmed, the first naming the rooms with `follows_away: false` in `heating.yaml`, which keep their schedule while the home is away; neither is shown while the home mode is `off`. `away` set this way holds, also when someone comes home, until Back home or the home mode's dialog sets `auto` again (concept section 5.3). With `presence` in the file, only while the home is set back (nobody home, `away`, or a holiday): **On our way**, which warms the rooms before you arrive, at once and without a question. While it runs a sentence stands there that says until when, and a tap on it stops it ([on the way home](phone-and-remote.md#44-warm-the-rooms-on-the-way-home)). Only with `guest_mode` in the file: a tile of its helper, with a sentence under it while it is on; **Leaving now** is hidden meanwhile, and the holiday's card says that the holiday waits ([guests](phone-and-remote.md#6-guests)) |
| The rooms | The heading "Rooms" and **one line per room**: the room's name, then its temperature, the reason it is at its target and the target, for example "20.5 °C · Comfort · 21 °C". While one of the room's window contacts is open, its line shows the icon of an open window instead of the thermostat's, straight from the contacts (not after the window pause's delay), so no room's page has to be opened to see it. A tap on the line opens the room's page; a tap on its icon opens the thermostat's dialog, with the target, the modes and the presets. After them, a room without a thermostat (`watched_rooms` in `heating.yaml`) is a line of its own that only shows: its temperature sensor, named like the room, and its humidity sensor ("Humidity") beside it; a tap opens the sensor's dialog. It has no page and nothing that heats. A home without rooms says here that no rooms are configured yet |
| Lamps | Only with lamps: the heading "Lamps", **a tile per lamp**, the button **Everything off** (and **Good night**) with what is on and open under them, and, with a remote, what its buttons do (below) |
| Cameras | Only with `cameras.yaml`, and **only while nobody is home** or while a camera's detection is still on: a card per indoor camera with what its detection does, a tap for the live picture (below) |
| What has something to say | A line for the garage door while it is not closed or has a problem, one per cooled room while it cools or has a problem, and one per machine while it runs, is done or stopped (until "Emptied") or has a problem, and a line per care of `care` only while it is due (work package 93); a tap opens "More", where each has its full card. The garage door's line never opens the door's dialog, whose open button does not ask |
| Shopping list | Only with `cave/household.yaml` ([shopping-list.md](shopping-list.md)): a card with the number of open entries, with the cards above; a tap opens the list's page |
| Appointments | Only with `calendars` in `cave/household.yaml` ([shopping-list.md](shopping-list.md#7-the-days-appointments-optional)): a card that says when a calendar cannot be reached; a tap opens the week's page |
| More | One card that says what "More" holds; a tap opens it |

The start view shows no costs; they are on the Costs tab.

**More** (`/cave-heating/more`) has what is looked at less often, each section as it was on the
rooms view before:

| Section | Cards |
|---|---|
| The ways on | **Maintenance** (a tap opens the maintenance view, below), with `insights:` **Insights** (the insights view, below) and, with `cave/parcels.yaml`, **Parcels** (the parcels' page, below) |
| Home | The away temperature; the outdoor temperature and the season with since when and whether a hand change holds, and the switches of the window reminder and of the airing reminder, each only while it is configured (below); the pre-heat's switch, only with `preheat:` (below); and last the holiday's card, only with `holiday:` (below) |
| Mould risk | Only with `mould:` (below) |
| Week plan | Only for the rooms whose `schedule` is a schedule helper (`schedule.…`): per room its comfort times, Monday to Sunday, consecutive days with the same times on one line ("Mon–Fri: 06:00–08:00, 17:00–22:00", "Sun: eco all day"), and where to change them. A room without a schedule, or whose schedule is an `input_boolean` or a binary sensor, is left out; without any such room there is no week plan. With `days_off` the switches for a day off stand with it (below) |
| Garage door | Only with a garage door (`cave/garage.yaml`, concept section 13): a heading with the door's state and its problem as badges; the sentence that opening is for a person who sees the door; **Open**, which asks for confirmation before it opens; **Close** the same way, only with a light barrier in the configuration; the switch for arrival opening, behind a confirmation, only with an arrival rule; **Clear problem**, which asks for confirmation; and a text with the problem and how to clear it ("No problem." otherwise) and why the last command was refused. A tap on the door's badge does nothing, because the dialog it would open has an open button that does not ask. `custom_components/cave_garage/README.md` has the entities and the rules |
| Cooling | Only with cooling (`cave/cooling.yaml`, concept section 14), one per cooled room in the order of the file: a heading "Cooling: " and the room's name, with the room's problem as a badge; the room's thermostat (`climate.cave_cooling_<room>`) with the cooling target, the deciding temperature and its modes, of which off switches the room's cooling off; a text with the deciding temperature and where it comes from (the room's sensor or the air conditioner's own reading), whether the air conditioner cools and at which target (and the target it shows, when it rounded what it was sent), until when a change made at the air conditioner holds and the compressor rests, and the problem with its messages ("No problem." otherwise); a list with the reason and the resume button; with `care`, per entry a line "Clean the filter: 12 of 200 hours since 3 May", marked "due now" when it is, and a button **Done** that asks first. A home without a cooled room has no such section. `custom_components/cave_cooling/README.md` has the entities and the rules |
| Laundry | Only with laundry (`cave/laundry.yaml`, concept section 17): a heading "Laundry" with each machine's problem as a badge, per machine a tile of its state and a tile **Emptied**, and a text with each machine's state, since when, and for a run that ended its minutes and energy (and euros, with `price_entity`); with `care`, per entry a line "Clean the lint screen: 12 of 30 runs since 3 May", marked "due now" when it is, and a button **Done** that asks first. Nothing on it switches a plug. `custom_components/cave_laundry/README.md` has the entities and the rules |
| Bins | Only with bin days (`cave/bins.yaml`, concept section 21, [bins.md](bins.md)): the heading "Bins", every bin's next date and until when the dates reach, or that no date is left; with the city's form also what asking it came to and the number of unknown entries, when there is something |
| Weather warnings | Only with weather warnings (`cave/dwd.yaml`, concept section 22, [weather-warnings.md](weather-warnings.md)): the heading "Weather warnings" ("Wetterwarnungen" with the message language Deutsch), every warning with its kind, level and times, the weather service's text in German, and its source; or since when there is no news, or that the warnings are not set up |
| Pollen | Only with `pollen:` in `cave/dwd.yaml` (concept section 22.7): the heading "Pollen", every chosen kind for today and tomorrow, the date of the DWD's file, what is wrong with the service, and "Source: Deutscher Wetterdienst" |
| TV | Only with a TV (`cave/tv.yaml`, concept section 23, [tv.md](tv.md)): what is on, or "Off", and while it is on its play, pause and volume keys (no volume keys with `receiver: true`) and "Switch off" |
| Temperatures, 24 hours | The flat's temperatures over the last 24 hours (below) |

**Where each thing went.** Work package 68 moved, and removed, these parts of the rooms view;
nothing else changed, and no entity, setting or notification:

| Before | Now |
|---|---|
| The banner | First on the start view, as before |
| "At a glance": the list of the rooms' temperatures | Removed: each room's line shows the same number |
| "At a glance": the 24-hour graph | "More", "Temperatures, 24 hours" |
| The lamps' tiles and the remote's mapping | The start view, after the rooms |
| The rooms' lines | The start view, with an open window shown on the line |
| "Quick actions": Leaving now and Back home | The start view, under "Who is home" |
| The home's section: the home mode, occupied and "Who is home" | The start view, as the home mode's tile and the chips of "Who is home" |
| The home's section: the away temperature, the season, the switches, the holiday | "More", "Home" |
| Mould risk, week plan | "More" |
| Garage door, cooling, laundry | "More", complete; on the start view a line only while each has something to say |
| Parcels (work package 72) | Their own page, reached from "More"; on the start view a card only while a parcel is expected or was delivered today |
| Bin days (work package 81) | "More", complete; on the start view a line only while a collection is today or tomorrow, or no date is left |
| Weather warnings (work package 83) | "More", complete; on the start view a card only while a line is due, or there is no news |
| The Maintenance and Insights tabs | Subviews with the same addresses, reached from "More" (and maintenance from the banner) |
| The rooms' pages | Unchanged |

**A room's page** has a back arrow to the start view and the room's full card: a heading with
the room's name and two badges (window pause, problem); the room thermostat with its modes and
presets; a list with the reason the room is at its target, the room's pre-heat (only with
`preheat:`, below), the window pause, the comfort and eco temperatures, the button that resumes
the schedule, the room's schedule and window contacts if the file names them; a history graph of
the room thermostat and the room's temperature and humidity sensors if the file names them. The
graph shows the last 24 hours; the entity's dialog and Home Assistant's History reach back 30
days for measured numbers and 90 days for everything else (`purge_keep_days` in
`homeassistant/configuration.yaml`), and the hourly long-term statistics longer ([Looking
back](#looking-back)). A
room without window contacts has neither the window pause row nor its badge (below). Beside it,
only for a room that a lamp of `cave/lamps.yaml` names, the heading "Lamps" with that room's lamp
tiles (below); then **Warm up now**: three buttons, **30 min**, **1 h** and **2 h**, each a boost
of the room for that long (below), which act at once, without a question, and only when tapped;
and the room's week plan. Its address is `/cave-heating/room-<room id>`.

The comfort, eco and away temperatures are changed on the room's page and the home's section,
and not in `heating.yaml` (concept section 5.1). Each offers only what the thermostats it reaches
accept: a room of FRITZ! thermostats 8 to 28 °C in half degrees, the away and holiday temperatures
what every room accepts (concept section 5.2, "What the thermostats accept").

**Temperatures, 24 hours.** On "More", one graph of the last 24 hours with one line per room, in
the order of `cave/heating.yaml`, and last one for outdoor while `outdoor_temperature` is
configured, and nothing else: no targets, no times of heating. A room's temperature is the one its
line on the start view shows: its room sensor, or the average of its thermostats' own readings. It
comes from the room's `sensor.cave_<room>_temperature`, which carries the number
`climate.cave_<room>` shows as its current temperature (concept section 5.2). A room without a
thermostat (`watched_rooms`) comes after the heated rooms, with its own `temperature_sensor`. A
tap on a name in the graph's legend hides that line, a second tap shows it again. A home without
rooms and without watched rooms has no graph, and there is nothing to switch on or off.

**The lamps' tiles.** Only with `cave/lamps.yaml` (concept section 18, [lamps.md](lamps.md)): on
the start view, after the rooms' lines, the heading "Lamps" and a tile per lamp, in the order of the file, each named as the file names the lamp and showing whether
it is on; and on the page of the room a lamp names (its `room`), the same tiles of that room's
lamps. A lamp without `room` is on the start view only. A tap on the tile, or on its icon, switches
the lamp on or off at once, without a question; holding the tile opens the lamp's dialog. A double
tap does nothing. The tile shows the plug's `switch` (or its `light`), so it follows the plug
whoever switched it: the dashboard, the phone app, the plug's own button, rule B3, which
switches the lamps off when nobody is home, or rule B9, which switches a lamp with `dusk` on at
dusk and off at its time. While the plug cannot be reached the tile shows it
unavailable and switches nothing. A home without `lamps.yaml` has neither the heading nor a tile.

**The cameras' cards.** Only with `cave/cameras.yaml` (concept section 20,
[cameras.md](cameras.md)): on "More", the heading "Cameras" with a card per camera saying
"watching", "not watching", "paused", "reports nothing" (the detection is on, but the motion entity
is unavailable, so no movement can arrive) or "not reachable" (also while the camera's `network`
tracker says it is away), the tile "Camera paused" and the sentence
that it is no alarm system; on the page of the room a camera names, the same; on the start view,
each camera's card while nobody is home, and also while somebody is home as long as its detection
is on. A tap on a card opens the live view of the camera's
`live` entity; no card asks for a picture, still or live, before that. Every user of the dashboard
can open it, also while somebody is home. A home without `cameras.yaml` has none of this.

**The laundry's card.** Only with `cave/laundry.yaml` (concept section 17, [laundry.md](laundry.md)):
on "More" after the cooled rooms, the heading "Laundry" with each machine's problem sensor
(the plug carries more than its limit, L8), per machine a tile of its state
(`sensor.cave_laundry_<id>`: idle, running, done or stopped) and a tile "Emptied", which makes a
done or stopped machine idle and removes its notification, and a text with each machine's state,
since when, and for a run that ended its minutes and energy (and, with `price_entity` in
`laundry.yaml`, what it cost). Nothing on the card switches a plug:
the plugs' switches are not on it, and the only action is the press of "Emptied". A home without
`laundry.yaml` has no such card.

**The parcels' cards.** Only with `cave/parcels.yaml` (concept section 19, [parcels.md](parcels.md)):
on the start view, only while a parcel is expected or was delivered today, a card with the number
of parcels and the next arrival (a tap opens the parcels' page); on "More" the card **Parcels**,
which opens the same page and is there also while nothing is expected. All are built-in cards. With
`details_for` the parcels' page has one card of the system's own under the list
(`cave-parcels-card.js`): what is in each parcel or who sent it, and a button "Got it" that takes it
off the list, only to the named people
([parcels.md](parcels.md#6-what-is-in-a-parcel-and-got-it-for-named-people)). For everybody else it
takes no room.

**The parcels' page** (`/cave-heating/parcels`) has one block per parcel: the carrier, then the
expected day and time window ("today 14:00–16:00", "by Fri 25.12.", "no day known yet") and
"announced" or "out for delivery"; or "ready for pickup", "could not be delivered", "overdue" (with
the day it was expected) or "delivered today". When the carrier wrote something about it that the
system does not know, the block also says "New message from DHL, please look at the mail."
([parcels.md](parcels.md#5-what-you-see)). What comes next stands first: today's with a time
window, today's without one, "by" a day whose first day has come, out for delivery without a day,
waiting in a shop, later days, no day known, not delivered, overdue and last delivered. The start
view's card and the wall card's chip name the first of these that is still to come (the chip says
"on the way" for one out for delivery without a day). Without a parcel the page says "No parcel is
expected."; while the parcels are not known (the sensor missing or unavailable) it says "Nothing is
known about the parcels at the moment.", and the card and the chip are not shown. It also says when
the mailbox has been unreachable for more than a day. Its back arrow leads back to where it was opened (the start view,
"More" or a wall dashboard), and to the start view when it was opened by its address.

**The bin days' cards.** Only with `cave/bins.yaml` (concept section 21, [bins.md](bins.md)): on the
start view, only while a collection is today or tomorrow, a line such as "Tomorrow: paper, organic"
(a tap opens "More"), and "No bin dates left" once none is; on "More" every bin's next date and until
when the dates reach. Built-in cards.

**The weather warnings' cards.** Only with `cave/dwd.yaml` (concept section 22.6,
[weather-warnings.md](weather-warnings.md)): on the start view one line per kind, such as "Storm, level 3,
today 18:00 to 23:00", one per event, and the open windows once while a storm, a thunderstorm or heavy rain has a line (a tap opens "More");
on "More" every warning with the weather service's text and "Source: Deutscher Wetterdienst".
Built-in cards.

**The pollen cards.** Only with `pollen:` in `cave/dwd.yaml` (concept section 22.7,
[weather-warnings.md](weather-warnings.md#pollen)): on the start view today and tomorrow by kind, without the kinds
at 0, such as "Pollen today: birch high, ash not known. Tomorrow: birch medium.", hidden while every chosen kind is 0
on both days (a tap opens "More"); on "More" every chosen kind. The wall dashboards show nothing of pollen. Built-in
cards.

**The shopping list's card.** Only with `cave/household.yaml` ([shopping-list.md](shopping-list.md)): on the start view the number of open entries ("5 to buy", "Nothing to buy"), a tap opens `/cave-heating/shopping`; the wall and the neon look have the number as a chip.

**The appointments' card.** Only with `calendars` ([shopping-list.md](shopping-list.md#7-the-days-appointments-optional)): a tap opens `/cave-heating/appointments`; with `appointments_on_wall` `time` or `title` the wall and the neon look have a chip with the next appointment of today.

**The TV's card.** Only with `cave/tv.yaml` (concept section 23, [tv.md](tv.md)): on the start view the TV's name and what is on, in the dashboard's language. While the TV is `on`, a tile with volume down, play, pause and volume up (with `receiver: true` play and pause only), and "Switch off". No tap or hold action: the dialog behind them has a power key. The wall card has the same. With `welcome` in `tv.yaml`, "More" also has the switch "Music when coming home" ("Musik beim Heimkommen"), in the home's section: a tap turns it on or off ([tv.md](tv.md#4-music-when-coming-home)). A home without `tv.yaml` has none of this.

**Everything off and Good night.** With a lamp in `cave/lamps.yaml`, after the tiles: the button
"Everything off" and, with the key `good_night`, "Good night"; a tap acts at once. Under them one
line names the lamps that are on or cannot be reached and, with `good_night`, one the open windows
([lamps.md](lamps.md#7-everything-off-and-good-night)).

**The remote's mapping.** Only while `cave/lamps.yaml` maps a button of the lamps' remote (its key
`remote`, concept section 18.4, rule B7,
[bluetooth-sensors.md](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb)): under
the lamps' tiles on the start view, a card **Remote** with a line per mapping in the order of the
file, "Button 1: Living room lamp", and the kind of press where it is not a single press,
"Button 2, long press: Winter garden lamp". A button whose event entity is not named
`…_button_<n>` is shown by its entity ID. It only tells; nothing on it can be tapped. A room's page
shows no mapping.

**The banner.** It lists, in this order: each room whose problem sensor is not `off`, with the
sensor's messages, each entity in them by its name ("**Wohnzimmer**: Heizung Tür is
unavailable");
then the low batteries and the devices unavailable for too long, as the notifications judge them,
with the thresholds of their helpers ("Notify: battery at or below", "Notify: device unavailable
for", below): it shows the entries of `sensor.cave_attention_battery` and
`sensor.cave_attention_unavailable`. So a battery appears in the banner when it is pushed to the
phone, and a device once it has been unavailable for the helper's time, not after a short
dropout, and only a device that matters: not a guest's phone ("Which devices are watched", below). Those two sensors are evaluated only while the automation "Cave: notify about what needs
attention" is on, and keep what they last found while it is off; so the banner shows batteries
and devices only while that automation is on, and the rooms' problems always. While nothing needs
attention the banner is not there at all. The garage door, the cooled rooms and the machines show
their problems on their own lines and cards.

**The warm-up buttons** call `cave_heating.boost` on the room with the duration and no
temperature, so the room heats to its `boost_temperature` (25 °C unless `heating.yaml` sets
another, in `defaults` or for the room), as the preset "Boost" does; the button "Resume schedule"
on the room's page ends it early. The dashboard cannot put the room's comfort temperature into the
action, because that is set in the UI, and a fixed temperature in the dashboard would differ from
the preset and ignore the file. A room whose radiators make it too warm in two hours at 25 °C gets
a lower `boost_temperature` in `heating.yaml`. While the home mode is `off` or the room is switched
off, the boost is refused with a message (concept section 5.3).

**The week plan** comes from the attribute `week` of each room's `sensor.cave_<room>_reason`,
which the integration reads from the schedule helper whenever the helper is written
(`custom_components/cave_heating/README.md`): Home Assistant's templates cannot read a schedule
helper's week. An edit of the helper therefore shows within a moment. "Not known: the schedule
helper cannot be read." means that the helper does not exist (yet) or `cave_heating` is not
running. The times are changed in the helper itself, under Settings › Devices & services ›
Helpers, which the text links to; the week plan only shows them. With pre-heat on, a room may
start to warm up before its comfort time (below).

**A day off, and public holidays.** A schedule helper knows weekdays only, so on a public holiday
the heating starts as for work. With `days_off` in `heating.yaml` (concept section 5.20) the rooms
follow the Sunday of their schedule helper on such a day.

- **Day off today** and **Day off tomorrow**, two switches with the week plan on "More", do it for one
  day of leave at home. Each goes off by itself: at midnight "tomorrow" becomes "today", and a day
  later it is over. After midnight, "Day off today" is the one for the morning that comes.
- **Public holidays** count from Monday to Friday; a Saturday stays a Saturday. They come from a
  calendar. Add the integration **Holiday** (Settings › Devices & services › Add integration), choose
  your country and region in its dialog, look up its calendar's entity ID, and name it:

  ```yaml
  days_off:
    public_holidays: calendar.public_holidays   # your calendar's entity ID
  ```

  It works without the internet. Do not take the calendar of the integration **Workday**: it lists the
  days that are worked, so it is not read, and a repair notice says so. A day the integration does not
  count as a public holiday, often 24 and 31 December, has the switch.
- `days_off: {}` gives the two switches alone.

Above the week a sentence then says that today or tomorrow is a public holiday or a day off, also on
the room's page; the week itself stays the helper's. A room without a schedule helper does not
change, and neither does the cooling, which has schedules of its own. A holiday away from home is
the holiday's card (below). Who works on a public holiday sets the rooms by hand.

**The outdoor temperature and the season.** With the outdoor temperature and the automatic summer
mode (concept section 5.7) the home's section on "More" has, after the away temperature:

| Configured in `heating.yaml` | Shown |
|---|---|
| `outdoor_temperature` | A tile of `sensor.cave_outdoor_temperature`: the outdoor temperature as the heating sees it, whichever source the file names (Met.no's `weather.cave_outdoor` or a sensor). "Unavailable" while the source is missing, unavailable or older than `outdoor_stale` |
| `summer` (also `summer: {}`) | A tile of `sensor.cave_season` with the season (`heating`, `summer` or `unknown`, in the words of the integration's translations), and a text under it: since when the season is what it is ("Since 3 June 2026, 00:01.", in the home's time zone, or "Not judged yet." before the first judgement), that the summer mode changes nothing while the season is unknown, and what the summer mode leaves alone: an `off` set by hand ("**The home mode off was set by hand**: the summer mode never switches it to auto."), `away` ("**The home mode is away**: the summer mode never changes it."), or a hand change that holds ("**A hand change holds**: the summer mode leaves the home mode as it is until the season changes."); otherwise "No hand change holds.". Before `cave_heating` has created the sensor, and while it is unavailable, the text says "The season is not available." |

Neither appears without its key (`summer:` left empty counts as absent), so a home without them
has the dashboard it had before. Both tiles are named by the entity's own name, as the home's
other tiles are (below). A tap on either opens Home Assistant's dialog with its history. The
season changes the home mode by itself only as rule S5 says; a change in the home mode's dialog is
a hand change (rule S6).

**The learning pre-heat.** With `preheat:` in `heating.yaml` (also `preheat: {}`; concept
section 5.9) the home's section has, after the outdoor temperature, the season and the window
reminder's switch, a tile of `switch.cave_preheat` ("Pre-heat"): on,
a room that has learnt is warmed before its comfort period; off, the rooms go on learning and
show when they would have started, and nothing starts early. It is off the first time it
appears. Each room that takes part has the line of `sensor.cave_<room>_preheat` right under its
reason: `Learning`, `Doubtful`, `Waiting`, `Planned`, `Pre-heating` or `Off (shows only)`; a tap
on it opens its dialog, whose attributes say why (`because`), when it starts or would start
(`start`), the minutes per kelvin it learnt, the times without heat it found (`no_heat`,
`earliest_start`) and its last warm-ups (`custom_components/cave_heating/README.md`, "The
learning pre-heat"). A room with `preheat: false`, or whose schedule is not a `schedule` entity,
has no line. Without the key there is neither the tile nor a line, so a home without it has the
dashboard it had before.

**The window reminder's switch.** With `window_reminder` in `heating.yaml` (also
`window_reminder: {}`; concept section 5.10) the home's section has, after the outdoor temperature
and the season, a tile of `switch.cave_window_reminder`, named by the
entity's own name ("Window reminder"); a tap switches it. Off, it sends no reminder, no leaving
message and no guess's notification (below). Without the key there is no tile.

**The airing reminder's switch.** With `airing_reminder` in `heating.yaml` (also
`airing_reminder: {}`; concept section 5.14) the home's section has, right after the window
reminder's tile (or in its place without one), a tile of `switch.cave_airing_reminder`, named by
the entity's own name ("Airing reminder"); a tap switches it. Off, nothing is sent and no morning
is counted. The tile's dialog (hold the tile) shows the attribute `last`, which says what the
reminder judged last: the day, the result, the rooms named and the dew points. That is where to
look when a morning was quiet. Without the key there is no tile.

**The note's switch.** With `leaving_note` in `heating.yaml` (concept section 5.18) the home's
section has a tile of `switch.cave_leaving_note` after the other reminders'; a tap switches it. Off,
no note is sent (and the window reminder's message at leaving stays replaced). Without the key there
is no tile.

**The summer hints.** With `summer_hints` in `heating.yaml` (concept section 5.15) the home's section
has a tile of `switch.cave_summer_hints` after the airing reminder's. It governs the messages only;
the tile's dialog shows the attribute `last`, which says what each hint found. A room marked
`damp_in_summer` has a line on the start view, and on its page if it is heated: "Airing brings damp
in now", "Airing does no harm now" or that it is not known. Like the other words of the dashboard
the line is in the language of the dashboard's file.

**The "Dry air" hint's switch.** With `dry_air` in `heating.yaml` (concept section 5.17) the home's
section has a tile of `switch.cave_dry_air` after the other reminders'. It governs the message only;
the tile's dialog shows `rooms`, the rooms that take part, `dry`, those that are dry now, and
`last`, the day and rooms of the last message.

**The holiday's card.** With `holiday` in `heating.yaml` (also `holiday: {}`; concept section
5.11) the home's section on "More" ends with a heading "Holiday" and:

- a tile of `sensor.cave_holiday`: `Off`, `Planned`, `Holiday` or `Warm-up`;
- the holiday in words, in local time: "**Planned** from 12:00 on 9 January to 15:00 on 11
  January.", "**On holiday** until 15:00 on 11 January." or "**Warming up for the return** until
  someone is home, at the latest until 17:00 on 11 January." (without `presence` in the file "until
  17:00 on 11 January"), then when the warm-up begins, with
  `preheat` in the file "at the latest", since cold rooms begin it earlier (or "No warm-up: the
  holiday temperature holds until the end."), and whether the holiday is "Set on this dashboard."
  or "From the calendar."; "No holiday is set or planned." without one;
- a list, each row named by the entity's own name: the switch "Holiday", "Holiday start",
  "Holiday end", "Holiday temperature", the switch "Warm-up before the return", "Warm-up lead"
  and the button "End holiday".

To set a holiday, set its start and end, then switch "Holiday" on. Switching it on is refused,
with a message saying why, without both dates, with the end not after the start, or with an end
already past. It switches itself off when the holiday is over, and "End holiday" ends it, or one
from the calendar, at once. Holidays from a calendar need one of their own, without invitations
added by themselves. When it cannot be read for a day, a repair notice says so
([operations.md](operations.md#a-calendar-of-the-heating-cannot-be-read)): the holidays last read
from it still count, also one that was deleted there since.
`custom_components/cave_heating/README.md`, "Holiday mode", has every rule. Without the key there is
no card.

**The lamps during a holiday.** Only while a lamp of `cave/lamps.yaml` has `lived_in`
([lamps.md](lamps.md#8-a-lived-in-look-during-a-holiday)): after the holiday's card a line per such
lamp (its name, from when and until when) and the switch **Holiday lamps paused**. Nothing of it is on another view or on the wall
dashboard.

**The mould guard.** With `mould` in `heating.yaml` (also `mould: {}`; concept section 5.12)
"More" has a section of its own right after the home's: the heading "Mould risk", one tile
per room that takes part (a room with a `temperature_sensor` and a `humidity_sensor`, unless it
says `mould: false`), named by the room and showing `low`, `elevated` or `high`; the tile of
`switch.cave_mould_protection`, named "Mould protection", which switches the protection; and
`number.cave_mould_protection_temperature` with buttons to change it. The page of each such room
has one more card, "Mould risk": the risk, the estimated humidity at the coldest wall and the dew
point. The mould guard's notification opens that page on the phone (below). Without the key there
is neither the section nor the card.

**Maintenance** (`/cave-heating/maintenance`, a subview whose back arrow leads to "More") has
three sections, and a fourth once the file has rooms.

| Section | Shows |
|---|---|
| Batteries | Every battery sensor Home Assistant knows, lowest first: percentage sensors and low-battery flags. The generator knows no device names; the card asks Home Assistant, so a newly paired device appears without regenerating. With `cave/batteries.yaml`, a second card says what to buy and how long each battery still lasts ("When a battery will be low") |
| Unavailable devices | Every device all of whose entities are unavailable, also the network clients and devices with the label "Cave ignore" that the notifications leave out ("Which devices are watched", below) |
| Rooms needing attention | The rooms whose problem sensor is not `off`: `needs attention` with the sensor's `messages` and the state of each thermostat from its `thermostats` attribute. "All rooms are ok." when there is none |
| Thermostat link losses, 7 days | One row per room, under its name: `sensor.cave_<room>_link_losses`, how often the room's thermostats lost their link in the last 7 days (work package 49; the hub's losses, when a whole FRITZ!Box dropped, are not in it). A tap shows the attributes: the 30 days, the hub's losses, the minutes, the last loss and, for a room with several thermostats, each one's, and the history of the count. A count that keeps rising for one room while the others stay at 0 points at that room's thermostat: closer to the box, or a DECT repeater. What a loss is: the heating's README, "Thermostat link losses". Nothing is notified |

A home without rooms still has the start view, "More" and maintenance; the start view says that
no rooms are configured yet.

The texts of the dashboard are English. Room names are the `name` from the file.

**How rows are named.** Home Assistant names an entity after its device and then itself, which
in a room's list repeats the room: "Wohnzimmer Comfort temperature", cut to "Wohnzimmer Comf..."
on a phone. So:

- The room's own entities (reason, window pause, comfort and eco temperature, resume button) and
  the tiles of the home are named by the entity's own name alone: "Comfort temperature",
  "Away temperature". The frontend reads it from Home Assistant, so it is in the language the
  integration names it in, and a name you give the entity in Home Assistant is shown instead.
- The window pause row reads "Window pause: Paused" or "Window pause: Not paused" (in German
  "Fensterpause: Pausiert" and "Nicht pausiert"), and so does the badge in the room's heading,
  which shows just "Paused" or "Not paused". It is the heating's pause, not a window: it starts
  only after the room's open delay and ends after its close delay, so for that time it differs from
  the state of the window contact below it. The contact's own row says "Open" or "Closed".
- A window contact is named "Window contact", or "Window contact 1", "Window contact 2", ... in
  the order of `windows` when the room has several. Home Assistant's own name for it comes from
  the device and its device class, "Wohnzimmer Fenster Door" for a Zigbee contact on a window.
  The generator knows a contact only by its entity ID, and the device's name alone would leave
  the row empty for a contact without a device (a group helper, an `input_boolean`), so the row
  says what the file says it is. A contact on a balcony door is a window contact to the heating
  and is shown as one: "Window contact 2" next to the window's "Window contact 1". Its state
  says "Open" or "Closed".
- The schedule keeps the name of its helper, and the history graphs and the chips of "Who is
  home" show Home Assistant's names.
- A room and a lamp are called by the `name` of their file on every view and on the plan: the
  room's line, its page, the maintenance list and the plan's label; the lamp's tile and the
  plan's toggle.

**A room without window contacts**, such as one with a FRITZ! thermostat and nothing else, has a
window pause that can never start: it is started only by a contact. Its card leaves out the
window pause row and the badge in its heading, so the card shows nothing the room does not have;
`binary_sensor.cave_<room>_window_open` exists all the same, and stays off. The card's temperature
is then the thermostat's own reading, and its history graph has the room thermostat only.

### The costs view

With a cost configuration (`cave/costs.yaml`, [costs.md](costs.md)) the dashboard has a third
view, **Costs**, at `/cave-heating/costs` (concept section 15.8); a home without one has no such
view. It is generated from the applied `costs.yaml` by the same `./cave apply`, with built-in
cards only:

- **Enter a reading**: the form, an entities card with the radiator (`select`), the value and the
  reference-date value (number boxes) and the buttons to record, correct and confirm; and the
  problem sensor as a badge. A phone shows it full width.
- **Allocators**: per radiator its newest reading, when it was taken and the units of this
  billing period, what is held or missing; and the exchanges from `costs.yaml`.
- **Units**: last month per room, each room's share of the flat (marked as raw units while a
  scale or factor is unknown) and the month before; a statistics graph of the units read per
  month and radiator, and a statistic card per radiator for the last calendar month, both from
  the long-term statistics `cave_costs:<radiator>_units`.
- **Two weeks**: the first day of each week, and the two compared from the readings taken at
  their edges, with the degree-days of each week: the percentage corrects nothing, neither for
  the weather nor between radiators of different rating factors.
- **Euros**: per room and for the flat, last month, this billing period and the previous one,
  each with its kind (billed, read, provisional, rough, not priced), and the rough scale's
  sentence that rough euros add up to the advance payment and cannot foretell a refund or a back
  payment.
- **Days and weeks**: per room and for the flat, today, yesterday, this week and last week,
  estimated (rule K7), with euros where there is a price, and the flat's last seven days; how
  the days were estimated and what is missing.
- **Cooling electricity**, only with `cooling` in `costs.yaml` and a `cooling.yaml` that cools
  those rooms: per cooled room and for the flat, today, yesterday, this month, last month, this
  year and last year in kWh, with euros where every hour has a price, the hours held as
  implausible, why there are no euros, and whether the counter is unverified (rule K8); a bar
  chart of the last 31 days from the long-term statistics `cave_costs:<room>_cooling_energy`.
- **Electricity**, only with `electricity` in `costs.yaml`: a line per measured device, the
  dearest of this year first, and their sum, in two tables (today, yesterday, this month; last
  month, this year, last year), in kWh with euros where every hour has a price, and **-** for a
  period in which no hour was counted (rules K12 to K16). The contract's basic charge and the
  cooling are left out.
- **Calculator**: what changes, for which room, by how much and over which period (`select`,
  number box and dates), the button that calculates, and the answer with its range and what the
  model leaves out, or what readings are missing (rule K9); with `cooling`, also the cooling
  target, answered in kWh.
- **What did it bring?**, only with `changes` in `costs.yaml`, below the calculator: a paragraph
  per change, newest first, with whether the room's radiators counted fewer units at equal
  weather, as a range, or why that cannot be told; with `waiting` and "cannot tell" no
  percentage ([costs.md](costs.md#13-what-did-it-bring)). Not on the wall, not on the start view,
  and no message.
- **Bills**: each bill against the readings, per allocator and for the heating total (rule K6),
  and the monthly information against the radiators.

### The insights view

With `insights:` in `cave/heating.yaml` (concept section 5.8; `insights: {}` takes the defaults)
the dashboard has **Insights**, at `/cave-heating/insights`, a subview after maintenance whose
back arrow leads to "More", which has the way to it; without it there is no such view. It is generated from the applied
`heating.yaml` by the same `./cave apply`, with built-in cards only:

- **Called for heat**: a statistics graph with a bar per day and room for the last 14 days, the
  hours each room called for heat, from the long-term statistics of
  `sensor.cave_<room>_heat_call_time`.
- **Windows open**: the same for the hours with a window open, for the rooms that have `windows`
  or `window_detection` only (`sensor.cave_<room>_window_open_time`); a home where no room has
  either has no such section.
- **Last days**: a table per room of today so far, yesterday, the last seven days and the hours
  with windows open in the last seven days. A figure that is not known says "not known", never 0;
  a star marks a figure for which some hours were not known (Home Assistant stopped, a
  thermostat unavailable); a room without a window source says "no source". Below it, what the
  figures mean.

These are **durations, not energy**: no figure here is in kWh, because how much heat a radiator
gave while its room called for heat is not known. A room calls for heat while one of its
thermostats says it heats, or, where none says what it does (a FRITZ! thermostat), while the room's
temperature is below its target; a FRITZ! thermostat's own reading sits next to the radiator, so a
thermostat that reads high counts less time than the room needs. Windows are open while a contact
says so, or a thermostat's own window detection: that one stays on for the window mode's minutes
set in the FRITZ!Box, so it counts how often a window was opened rather than how long.
`custom_components/cave_heating/README.md`, "The heating insights", has the details.

### The wall dashboard

A home with at least one room (`rooms` or `watched_rooms`) has a second dashboard at `/cave-wall`:
one card that fills the screen, for a tablet on the wall. `./cave apply` and `cave update` write it
to `dashboards/wall.yaml` from the applied files. It is not in the sidebar, unless a user makes it
their default dashboard (it is then listed as **Dashboard**), it has no key to
switch it off, and a home without rooms gets a note there instead.

| Part | What it shows and does |
|---|---|
| Top left | A chip per `presence` entity (its friendly name and "home" or "out"), a chip per machine of `laundry.yaml` (off, running with the time since its start, done, interrupted or not reachable; a tap opens its details, nothing switches it), and, with `cave/parcels.yaml`, one chip for the parcels while one is expected or was delivered today, with the number and the next arrival ("2 Pakete · Hermes heute 14:00–16:00"; a tap opens the parcels' page, whose back arrow leads back to the wall), and, with `cave/bins.yaml`, one chip while a collection is today or tomorrow ("Tomorrow: paper, organic") or no date is left (a tap opens "More") |
| Top middle | Time and date |
| Top right | With `cave/dwd.yaml`, a chip per weather warning line as on the start view, one for the open windows, or since when there is no news (a tap opens "More"); a chip per kind of attention that is not zero (`sensor.cave_attention_*`, a tap opens the maintenance view), the weather and the outdoor values (below) |
| Room tiles | Per room, in the order of `heating.yaml` with the watched rooms last: temperature, humidity, the last 24 hours as a line, and the target with its reason, "Window open", "High mould risk" or "Not reachable". A tap puts the room into the dial |
| The dial | A heated room's target: drag it by its knob only (a swipe over the ring scrolls), or use minus and plus; the presets Comfort, Eco and Boost; "Back to the schedule" after a change by hand. Where the screen makes the dial so small that the presets or "Back to the schedule" would reach minus and plus, they are left out; the room's page has them. Its title opens the room's page. A room without a thermostat shows its temperature and humidity of the last 24 hours. After two minutes without a touch the first room is shown again |
| Lamps | A button per lamp of `lamps.yaml`, above the other buttons: up to three in one row (one wide, two halves or three thirds), four as two pairs, and from five on rows of three with the rest as above |
| Buttons | "We are leaving" or "Back home" (the home mode; each asks first), "Heating off" or "not reachable" while the mode is `off` or unknown, and "Settings", which opens the start view. While the home is set back, "On our way" above them, as on the start view: a tap warms the rooms at once, a second one takes it back ([phone-and-remote.md](phone-and-remote.md#44-warm-the-rooms-on-the-way-home)). It is hidden while somebody is home, unless the home mode is `away` or a holiday is on. Its time is in the time zone of the phone or tablet, as the clock is |
| Everything off, Good night | With a lamp in `lamps.yaml` ("Good night" with its key `good_night`), and under them what is on and what is open: under the right-hand rooms on a wide screen, under the other buttons on a narrow one ([lamps.md](lamps.md#7-everything-off-and-good-night)) |
| Cameras | With `cameras.yaml`, always, also while somebody is home: a button per camera with what its detection does; a tap opens the live view ([cameras.md](cameras.md)) |

The dial has a smallest size; where the lamps and buttons leave less than that, the card scrolls.

On a touch device in landscape the card covers Home Assistant's header and sidebar;
`/cave-wall?edit=1` leaves them in place. A computer, and a tablet held upright, keep them. Its texts are in the language of the dashboard ([The language of messages and
dashboard](#the-language-of-messages-and-dashboard)).

**The outdoor values** are those the heating works with: with `outdoor_temperature` in
`heating.yaml` the card shows `sensor.cave_outdoor_temperature`, which mirrors the named sensor
or weather entity in °C and is unavailable while the reading is stale, and beside it the entity of
`outdoor_humidity`, if set, as it reports it (no stale check). Set both from the same place, so
that the two values belong together. Without `outdoor_temperature` there is no outdoor value. The
weather chip shows the weather entity `outdoor_temperature` names, else `weather.cave_outdoor`,
and only while that entity exists.

#### The wall tablet

1. **Give the tablet a login of its own**, before you sign in on it: **Settings**, **People**, a new
   person with **Allow login**. Leave **Administrator** off, and switch **Can only log in from the
   local network** on. A tablet on the wall is used by everybody in the room, also with the rights
   of the login it has; its own can be ended without touching yours, and it is no person of
   `details_for` ([parcels](parcels.md)).
2. Open `http://<server>:8123/cave-wall` on the tablet, sign in with that login, and set the address
   as the start page of the browser or of the app. Each user can also choose it as their default
   dashboard in their profile. Nothing else has to be registered on the tablet.
3. **Keep the tablet on this one page** with its own means: on Android **Pin app** (or a kiosk
   browser), on an iPad **Guided Access**, with a code of its own.

The tablet's login controls what the dashboards show, as every login does.

#### The neon look

The same home has a second view of the wall dashboard, **Neon** in the sidebar, at `/cave-neon`:
a screen like a glowing terminal. It is a choice beside `/cave-wall`, which stays as it is, and it is
made from the same files (`dashboards/neon.yaml`), so there is nothing to configure. To use it on
the tablet, set `/cave-neon` as the start page instead. After an update from a release without
this look, the entry says that the page is not made yet until the update has made the file, a
moment later, or, if the generator failed, until the next run or `./cave apply`.

A dashboard that you made by hand in Home Assistant at exactly the address `/cave-neon` has to get
another address before the update. To remove it: **Settings**, **Dashboards**, its row, **Delete**.

With a [floor plan](#the-plan-view) (`cave/plan.yaml`, version 2) the look has two tabs, **Rooms**
and **Plan** (`/cave-neon/plan`): the same plan as the Plan tab, drawn in the neon look, with the
same taps (a tap on a room opens its page, a tap on a lamp or the guest mode switches it, a long
press shows its details). The rooms stay where they are left: nothing goes back by itself. On a
touch screen both views cover Home Assistant's header, so the tabs at the top are the way between
them; on a computer the header stays. A plan of one floor, or of two, fits a landscape screen; a
higher one scrolls. A lamp that is on is filled and ringed, a machine that runs has a double edge,
one that is done is filled, an interrupted one has a dashed edge; what cannot be reached has the
signs of [the plan view](#the-plan-view). A camera is always on this plan, as on the Plan tab: the floor plan and the
neon look show the same things. Without a plan the look has no tabs for it. The plan of a home with one
of version 1 stays on the plain dashboards, with their note.

The rooms view shows and switches what the wall dashboard does, arranged differently:

- tabs for the rooms, the settings and maintenance (the settings button among the other buttons is
  the tab instead);
- an odd camera button stands beside the heating's ("We are leaving"), after the TV's buttons,
  where the settings button is on the wall dashboard;
- the rooms as a list with their last 24 hours; the chosen room as a record with its name (a tap
  opens its page), status, target and humidity;
- minus and plus and a gauge instead of the dial, the presets, "Schedule" (only after a change by
  hand or a boost), and the day's temperature as bars.

A watched room's status is "OK" only while its values are there, otherwise "Not reachable". Where
it does not fit, the screen scrolls. Nothing on it moves for longer than a moment, and nothing
moves where the device asks for reduced motion. The font is Rajdhani by the Indian Type Foundry,
under the [SIL Open Font License](../homeassistant/www/fonts/OFL.txt), served by your own Home
Assistant; if it does not load, the usual font is used.

### The plan view

With `cave/plan.yaml` (work packages 68 and 70, concept sections 4.2 and 6) the dashboard has the
tab **Plan**, at `/cave-heating/plan`: your home's floor plan, drawn by the system's own card from
the geometry you write into the file, with no picture. A home without the file has no such tab.

- A room of `heating.yaml` shows its name, temperature, humidity and, if heated, its target; its
  fill is warmer the warmer the room (12 to 24 °C). A tap on a heated room opens its page, on a
  watched room the sensor's details.
- A lamp is a round button: a tap switches it, holding it opens its details.
- A machine of `laundry.yaml` is a symbol with its state, as on the wall; a tap opens its details.
  While it is done or interrupted, the tap opens a small window instead, with **Emptied** (the
  machine is idle again and its notification goes, as with the button on "More"), **Details** and
  **Close**. Nothing on the plan switches a machine or its plug. While it cannot be reached it has
  a dashed edge.
- **Not reachable**, on this plan and in the neon look alike: a lamp, the guest mode's button, the
  TV and a camera have a dashed edge and are struck through, and their accessible name says it.
- The TV of [`tv.yaml`](tv.md) is a round button with a TV icon, lit and with a different icon while
  it is on. A tap switches it on or off; while it cannot be reached a tap only says so.
- A camera of [`cameras.yaml`](cameras.md#5-the-dashboard) is a round button with a camera icon that
  says the same as the camera's card: filled with an eye while it is **watching**, plain while it is
  not, with a pause sign while it is paused. While it is not reachable it is struck through, and
  while it reports nothing it has a "!" and is not struck through; both have a dashed edge and the
  words under them. A tap, also a long one, opens the live view and never switches anything;
  nothing asks the camera for a picture before that. A camera without `live` shows its state only.
- **Guest mode** is derived, not configured: a room of the plan whose `schedule` in `heating.yaml`
  is an `input_boolean` gets a "Guest mode" button that toggles exactly that helper
  (`guest_switch_at` moves it). No other `input_boolean` can be switched from the card.
- Above the floors: who is home, the outdoor values and the weather, as on the wall. Below the
  card, Home Assistant's own map card, only if a `presence` entity is a `person` or
  `device_tracker`; its map tiles come from the internet, everything else does not. It draws the
  trail of the last 6 hours for a `person` only: a `device_tracker`'s past positions are not
  recorded ([operations](operations.md), "What the database holds"), so it shows where it is now.

**The file**, version 2 (`homeassistant/plan.example.yaml` is an example to copy). Coordinates are
numbers in the floor's own units, `x` to the right and `y` down; centimetres work well.

```yaml
version: 2
floors:
  - id: ground                      # a-z, 0-9, _ and -, each once
    name: Ground floor              # shown above the floor
    view_box: [0, 0, 1000, 800]     # x, y, width, height of the drawing
    rooms:
      - id: living_room             # a room of rooms or watched_rooms in heating.yaml
        shape: {rect: [20, 20, 500, 400]}
        label_box: [20, 20, 500, 220]   # optional: where name and values stand
      - id: hall
        shape: {polygon: [[520, 20], [760, 20], [760, 420], [520, 420]]}
      - name: Kitchen               # a room without a thermostat or sensor
        shape: {rect: [20, 420, 500, 360]}
    outside:                        # optional: not yours, drawn hatched
      - {shape: {rect: [760, 20, 220, 400]}, label: Neighbour}
    lamps:                          # optional, only with cave/lamps.yaml
      - {id: reading_lamp, at: [260, 320]}
    machines:                       # optional, only with cave/laundry.yaml
      - {id: dryer, at: [640, 620]}
    tv: {at: [460, 60]}             # optional, only with cave/tv.yaml, on one floor
    cameras:                        # optional, only with cave/cameras.yaml
      - {id: hall, at: [720, 60]}
    labels:
      - {at: [560, 460], text: Entrance}
    arrows:
      - {points: [[600, 520], [600, 470]]}
    walls_open:                     # gaps in a wall
      - [[520, 100], [520, 220]]
    curtains:
      - [[200, 420], [340, 420]]
```

| Key | Meaning |
|---|---|
| `version` | `2`. Required |
| `floors` | Required: 1 to 6 floors. The first is drawn large, the others beside it on a wide screen |
| `id`, `name`, `view_box` | Required per floor. The `view_box` needs a positive width and height; every coordinate of the floor has to lie inside it, or at most 5 % of its longer side outside |
| `rooms` | Per room either `id` (each once in the file) or `name` (only drawn, with no values), and `shape`: `rect: [x, y, width, height]` or `polygon` with 3 to 40 points that does not cross itself. Optional `label_box`, a rectangle for name and values (default: around the shape; make it smaller to keep place for a lamp), and `guest_switch_at` |
| `outside` | A `shape` and an optional `label` |
| `lamps`, `machines`, `cameras` | `id` (a lamp of `lamps.yaml`, a machine of `laundry.yaml`, a camera of `cameras.yaml`, each once in the file) and `at: [x, y]` |
| `tv` | `at: [x, y]`, on one floor; only with `cave/tv.yaml` |
| `labels`, `arrows`, `walls_open`, `curtains` | A text at a point; an arrow along at least two points; segments of two points |

Texts have at most 40 characters and no control characters; a `|` in a room's name is a place where
a narrow room may break it. No other key is accepted. A floor takes at most 40 rooms and 40 of
each kind of mark. A room, lamp, machine or camera you leave out is not on the plan.

`./cave apply` validates the file with `tools/plan.py` against the `heating.yaml`, `lamps.yaml`,
`laundry.yaml`, `tv.yaml` and `cameras.yaml` applied with it, before anything is stored, adds the
line `Applied plan:` and stores
the applied copy `cave/.applied/plan.yaml`; an invalid file changes nothing, and each message names
the floor, room or lamp and the field. A room, lamp, machine or camera that you remove from its file
has to leave `plan.yaml` in the same `apply`. Removing `cave/plan.yaml` and applying removes the tab.
The file is private to your home: do not commit it anywhere public. To try positions, change them,
`./cave apply`, and open the tab again.

**Going back to an older release.** A release from before the plan's `cameras` refuses a `plan.yaml`
with that key, by name, and changes nothing. Take the lines out and run `./cave apply` before you
install an older release by hand. An update that fails and goes back needs none of this.

#### The plan in the sidebar

The sidebar has an entry **Plan**, at `/cave-plan`: the same floor plan alone, without the map,
one tap away. The tab stays. Without `cave/plan.yaml` the entry says that there is no floor plan
yet and what to do; with a version-1 file it says what the Plan tab says. It cannot be switched
off for the whole home; each user can hide it in their profile, **Change the order and hide items
from the sidebar**.

`./cave apply` and `cave update` write it to `dashboards/floor_plan.yaml`. After an update from a
release without this entry, it says that the page is not made yet until the update has made the file,
a moment later, or, if the generator failed, until the next run or `./cave apply`.

A dashboard for the plan that you made by hand in Home Assistant keeps working beside this one,
unless its address is exactly `/cave-plan`; then give it another address before the update. To
remove it: **Settings**, **Dashboards**, its row, **Delete**.

#### From version 1

Version 1 (a picture and positions in percent) is not drawn any more.

- **After the update** a home with an applied version-1 plan still updates. Its Plan tab says that
  the plan is not shown and what to do, and `./cave status` says the same on the plan's line.
- **Until you act, `./cave apply` refuses**, because `cave/plan.yaml` is version 1. Rewrite it as
  version 2, or move it away (the tab disappears), then `./cave apply`.
- The picture in `www/` is no longer used and can be deleted. There is no converter.

### The page Extras

**Extras** in the sidebar of an administrator, at `/cave-extras`, lists everything the system can
optionally do, in one sentence each, with where it is set. It is an overview: nothing on it switches
anything. The switches stay on **More** of the heating dashboard, to which its one link leads.

- **Set up / Not set up** is what the files said at the last `./cave apply` (the page says so).
- Beside a part with a switch of its own: **acts**, **switched off**, **learns only** (pre-heat) or
  **warns only** (mould protection). **Set up, but not running** means that the integration does not
  provide its entity: look at Settings, Repairs.
- **Needs first** names what has to be there before the part can be added. Where one line is enough,
  it shows it, such as `mould: {}`. Then run `sudo -u cave ./cave apply` in `/opt/cave`.
- The pre-heat and the mould protection name the rooms that take part and why the others do not.
- The helpers for messages to the phone and for the daily summary show only whether something is in
  them. What is set in `.env`, on the server or on a device shows no state, and neither does anything
  about persons.

Home Assistant keeps the page out of the sidebar of anybody who is no administrator. That hides it and
is no lock, so it holds no value of your files; room names are the only words of the home on it. An
administrator can hide the entry in their own sidebar. A file that is named `dashboards/extras.yaml`
by you would be overwritten, and a dashboard made by hand at the address `/cave-extras` needs
another one.

### The month in numbers

**Trends** in the sidebar, at `/cave-month`, puts a month beside the month before or the same month a
year earlier. The arrows go from the first month with data to the running one. A month that is still
running counts up to yesterday and is compared with the same days; both ranges are named at the top.

It needs `insights` in `heating.yaml` (without it the page says so). With costs it adds units, euros,
measured devices and cooling; with a laundry the machines. It asks when you open it or change the
month, not on a timer. A tap on a day of the chart, or the arrows under it, reads out that day's
values.

A dashboard that you made by hand in Home Assistant at exactly the address `/cave-month` has to get
another address before the update. To remove it: **Settings**, **Dashboards**, its row, **Delete**.

What a comparison can say, and what it cannot:

- **A figure** is what was measured. Days of which less than three quarters are known are left out,
  and the card says how many days count ("26 of 28 days"). Nothing is filled in or scaled up.
- **A change** (▲ ▼ =) stands under its figure. A percentage is "per day": it compares the average
  per counted day, so months of different length can be compared, and can say "= 0 % per day" beside
  two different totals. Temperatures and humidity change by the difference of the two values shown.
  A change is left out, with the reason, when a side has fewer than 7 days, too many gaps, a zero to
  compare with, raw beside rated units, hours held back, other devices or rooms, or windows told by
  another source. Lowest and highest, runs and days with a mould risk have no change.
- **A sum** of all devices, of the cooling or of all rooms is compared only when the same ones,
  counted for the same days, make up both months. So a new plug or room leaves the sum without a
  change until both sides have it.
- **It does not say why.** A colder month, a changed schedule, a holiday and a new radiator all
  change the figures. The degree-days show how cold it was; nothing is corrected by them.
- **Temperatures** of a room without a sensor are the thermostat's, which sits at the radiator; the
  card says so.
- **A new or renamed sensor** starts without a past. To keep it, give the new sensor the entity ID
  of the old one; its statistics go on under that name.
- **An outage** shows as missing days. Days older than the book of days cannot be checked for one,
  and the card says when it used any.
- **Euros** are those of the costs: a month that is over equals "last month" there; the running
  month is estimated. The notes below the figures name what they cannot tell.

**Who may see it:** everyone who can log in. A month's figures can tell when somebody was away. The
page gives no time of day and no value per day except heat demand and outdoor temperature.

### Looking back

Home Assistant keeps the exact course of measured numbers for 30 days, every state for 90 days
and the hourly figures for good ([what the database holds](operations.md#what-the-database-holds)).

**What happened in a room on a day two months ago:** open History, choose the last 90 days and the
room's `climate.cave_<room>`, `sensor.cave_<room>_reason` and
`binary_sensor.cave_<room>_window_open`. They show to the minute when the target changed, why,
when the room called for heat and when a window was open.

**What is gone:** after 30 days the exact course of every measured number, after 90 days every
state and the logbook. The hourly mean, lowest and highest value of every sensor with a state
class stay for ever.

**An empty graph** does not mean a broken sensor: one whose value does not change for 30 days (a
full battery, a cooling counter in winter) has an empty graph until its next change or a restart
of Home Assistant, while its hourly statistics go on.

**Developer tools › Statistics** lists sensors that are no longer recorded, such as the signal
strength or the router's throughput. That is meant; deleting their statistics there is not needed.

### Coming from the hand-made cards

If you installed your own cards through the UI or the websocket API before this release:

1. Update. From then on Home Assistant takes the list of card files from the release's
   `configuration.yaml` and **ignores every resource added in the UI**, also those of other cards
   you added: their dashboards show "Custom element doesn't exist".
2. Write `cave/plan.yaml` (version 2) on the server if you want the plan, and run
   `sudo -u cave ./cave apply`.
3. The tablet: open `/cave-wall` and set it as the start page. Look at both screens.
4. When satisfied, delete your own storage dashboards (Settings › Dashboards) and your old card
   files in `www/`. Your old resource entries stay in Home Assistant's storage, unused.

`www/cave` belongs to the release's cards, which are mounted there: `./cave apply` refuses while
your own `www/cave` holds anything (a Mac's `.DS_Store` aside), and names the first entry. Move it
elsewhere in `www/`. If `www/cave` is a **file** of yours, move it away before you update: the
cards cannot be mounted on a file, so the new release would not start.

### Why a custom card, and what it may do

The built-in cards cannot draw a dial that only its knob moves, or a floor plan from geometry, so
the release carries cards of its own, `homeassistant/www/cave-wall-card.js`,
`cave-plan-card.js`, `cave-neon-card.js` and `cave-neon-plan-card.js` (the wall card and the plan
card drawn in [the neon look](#the-neon-look)), `cave-month-card.js`
([the month in numbers](#the-month-in-numbers)) and `cave-tv-card.js` (the TV's part of the wall
card and of the neon look).
They are plain JavaScript without a dependency, served from the release (no
internet, no HACS, no build step), and they run in your browser with your session, so what they may
do is fixed and checked:

- services: on the wall `climate.set_temperature` and `climate.set_preset_mode` on the rooms'
  `climate.cave_*`, `button.press` on their resume buttons, `input_button.press` on the helpers of
  "Everything off" and "Good night", `homeassistant.toggle` on the lamps and
  `select.select_option` on `select.cave_home_mode`; on the plan `homeassistant.toggle` on the
  lamps and the guest-mode helper, `input_button.press` on the TV's two buttons and `button.press`
  on the machines' "Emptied". Each only on an entity of the card's own generated configuration;
- on the TV only `cave-tv-card.js`: `media_player.volume_down`, `media_play`, `media_pause` and
  `volume_up` on the TV's entity and `input_button.press` on "Switch off". The wall card hands it
  Home Assistant's object and its own configuration; without that file, or if it fails, the wall
  card is drawn without the TV;
- on the month card only `cave_heating.month`, `cave_costs.month` and `cave_laundry.month`, which
  change nothing;
- one websocket call, the 24 hours of history of the wall's rooms;
- navigation only to pages of `/cave-heating`, and to `/cave-neon/neon` and `/cave-neon/plan`;
- no `fetch`, WebSocket, `eval`, storage or anything from another host, and every name and state is
  escaped;
- the neon cards only draw: they may not override, assign or call what calls a service, holds the
  list of what may be switched or handles a tap; nor listen for an event, press an element, write
  markup other than through their base card's one way, navigate, set a timer or name another
  element. The plan card keeps its listeners, its whole-screen rule and the
  window of a machine that is done. The neon card loads the
  font from `/local/cave/fonts/`.

`tests/tools/test_cards.py` reads the files and fails on a line that uses a way to these things
it knows: it allows the few forms the cards use (a member named by an expression, `window`,
`location`, `hass`, the list of services, events) and refuses every other. It reads text, so it
is a net for mistakes beside the review of every change to a card, not a sandbox: code written to
get past it can. The tests under `tests/e2e/` run the cards in a browser. Each card is listed in `configuration.yaml` with the
first 12 digits of its SHA-256, so a changed file is loaded anew; the same test keeps them in step.
`resource_mode: yaml` is read when Home Assistant starts; the cards' files change only with a
release, which recreates the container.

### Generating it

`./cave apply` does three things, in this order, after you have edited `cave/heating.yaml`:

1. It validates the file and stores it as the applied copy. An invalid file stops here: the
   errors name the room and field, and nothing changes, not the applied copy, not the dashboard
   and not Home Assistant.
2. It regenerates `dashboards/heating.yaml` from the applied copy, in a one-off Home Assistant
   container.
3. It tells Home Assistant to reload `cave_heating`. Without a script token (before
   `./cave bootstrap`) it says that Home Assistant has to be restarted instead
   (`./cave restart homeassistant`).

It ends with three lines that say what state each thing is in, for example:

```text
Applied copy:    updated
Dashboard:       regenerated (dashboards/heating.yaml, shown at /cave-heating)
Home Assistant:  cave_heating reloaded
```

With `cave/lamps.yaml` it validates that file too, before anything is stored, adds the line
`Applied lamps:` and has Home Assistant reload its automations as well
(`Home Assistant:  cave_heating reloaded; automation reloaded`): the same run of the generator
writes the lamps' automations of rules B3 and B9 ([lamps.md](lamps.md#4-describe-the-lamps-and-apply)).
With `cave/cameras.yaml` it validates that file too, adds the line `Applied cameras:` and writes
the cameras' automations ([cameras.md](cameras.md#3-describe-it-and-apply)).
With `cave/plan.yaml` it validates that file too, after the lamps' and the laundry's files, and
adds the line `Applied plan:` ([the plan view](#the-plan-view)). The same run writes
`dashboards/wall.yaml` ([the wall dashboard](#the-wall-dashboard)) and `dashboards/neon.yaml`
([the neon look](#the-neon-look)), `dashboards/month.yaml` ([the month in numbers](#the-month-in-numbers))
and `dashboards/floor_plan.yaml`
([the plan in the sidebar](#the-plan-in-the-sidebar)) and `dashboards/extras.yaml`
([the page Extras](#the-page-extras)).

Once the applied copy is stored, a later failure cannot undo it, so the command carries on and
reports exactly what is left, and exits with status 1:

| What failed | State afterwards | What to do |
|---|---|---|
| The dashboard could not be generated | The applied copy is new and the heating follows it. The dashboard file is untouched: it is the previous one and does not match. The generator's message is shown | Fix the cause it names and run `./cave apply` again |
| Home Assistant is not running, or has no `cave_heating.reload` | Applied copy and dashboard are new. Home Assistant loads the applied copy when it starts | `./cave up`, or `./cave restart homeassistant` |
| Home Assistant refused the reload | Applied copy and dashboard are new; the running configuration stays in effect, and its answer is shown | Fix what it names, or restart Home Assistant |
| Home Assistant did not accept the script token | Applied copy and dashboard are new; Home Assistant was not told | `./cave bootstrap` creates a new token; or restart Home Assistant |

`apply` holds the one lock of `update`, `backup` and `restore` for its whole run, so two runs
cannot interleave and `apply` cannot change the applied copy between an update's check of it and
the restart that follows. When another command holds the lock, `apply` says which one and
changes nothing. When the state directory cannot be read or written, it says so in one line and
changes nothing.

Running `./cave apply` again with an unchanged file regenerates the dashboard and reloads
anyway, which repairs a dashboard that went missing or was edited; a dashboard file that is
already right is left untouched.

The generator can also be run by hand:

```sh
# On the server, in the Home Assistant container:
python /cave/tools/render_dashboard.py /config/cave/.applied/heating.yaml /config/dashboards/heating.yaml

# In a development checkout; `-` prints to the terminal instead of writing a file:
uv run python tools/render_dashboard.py path/to/heating.yaml -
```

With `--language de` it writes the dashboards in German, with German numbers and dates; without it,
or with `--language en`, in English. `apply` and the update pass the household's language (below,
"The language of messages and dashboard").

The output is the same for the same input, byte for byte, so a changed dashboard file always
means a changed `heating.yaml` or a release with another generator. The file is replaced in one
step, and when the input cannot be used the existing file stays as it was. A file that already
holds exactly the output (with mode 0644) is not written again: Home Assistant reads a dashboard
file again whenever it is newer than what it read, and then reloads the dashboard in every open
browser. The generator prints one line, for example
`render_dashboard: heating.yaml: room living_room, humidity_sensor: 'x' is not an entity ID`, and
exits with status 1.

A programming error in the generator while it makes the cards of one optional file does not cost
the whole dashboard: "The cards for garage.yaml could not be made. Everything else is not
affected." (with the file's name, in the dashboards' language) stands where those cards would be,
and every other card is written. On the wall and the floor plan, whose one card draws several
files, the notice stands above the card; on a touch device in landscape the cards of the wall and
its neon look cover the whole screen and so the notice too. The run succeeds, so that an update is
not held to have failed; the update also notifies it in Home Assistant, once per release, naming
what is missing, and `apply` and the update show the line
`render_dashboard: the cards for garage.yaml could not be made: KeyError`. It is a fault of the
release, not of the file. An error in the heating's own part writes nothing, as before.

It reads only `presence`, and per room `id`, `name`, `temperature_sensor`, `humidity_sensor`,
`windows` and `schedule`. Everything else in the file, including keys of later releases, is ignored.
With `--lamps /config/cave/.applied/lamps.yaml`, which `apply` and the update add while there is
an applied `lamps.yaml`, it adds the lamps' tiles; with `--plan /config/cave/.applied/plan.yaml`,
added while there is an applied `plan.yaml`, the plan view, after checking the file with the rules
of `tools/plan.py`. With `--automations /config/cave/.automations`,
which they always add, it writes the automations of rule B3, of the remote's mappings and of rule
B9 for each lamp with `dusk` from that
`lamps.yaml` into the directory,
which only it writes, and without `--lamps` it removes what it wrote there (concept section 18.4).
With `--cameras /config/cave/.applied/cameras.yaml`, added while there is an applied `cameras.yaml`,
it adds the cameras' cards and writes their automations there too (concept section 20.4).
It checks the lamps' file with the rules of `tools/lamps.py`, the validator `apply` runs, and for
B3 it also reads the rooms' `follows_away`, `watched_rooms` and whether `holiday` is configured.
Entity IDs of the cave entities (`climate.cave_<room>` and the others of concept section 5.2)
come from the room `id`. Do not edit `dashboards/heating.yaml`; the next `apply` overwrites it,
and so does the next update run.

### After an update

The dashboard also follows the release. Once `cave update` (the nightly run, the Install button
or `sudo ./cave update`) has installed a release and recorded it, the release's own generator
makes the dashboard from the applied copies, the same way as step 2 above: a release that
changes the dashboard shows it without `./cave apply`. It never applies anything: an edit of
`cave/heating.yaml` that you have not applied does not reach the dashboard (nor the heating)
until you run `./cave apply`. Nothing is reloaded; open the page again to see the new dashboard.
A dashboard that comes out the same is left untouched, so open pages are not reloaded for
nothing.

If the generator fails, the release stays installed, the dashboard stays as it was, and a
notification `The heating dashboard was not regenerated with v… (…)` says why, once per release.
The heating is not affected. `sudo -u cave ./cave apply` on the server regenerates the dashboard
and shows the generator's message; otherwise the following update runs try again by themselves.
A regeneration cut off by a power cut is made by the recovery at the next boot. A rollback puts
back the dashboard from before the update with the rest of the state.
[How an update works](operations.md#how-an-update-works), step 5, has the details.

### Built-in cards, and the release's own

The heating dashboard uses Home Assistant's own cards (`heading`, `thermostat`, `tile`,
`entities`, `history-graph`, `markdown`, the costs' `statistics-graph` and `statistic`, and `map`
on the plan; `vertical-stack` only around a wall's card and the notice of a failure above it) and
the release's own cards
([why](#why-a-custom-card-and-what-it-may-do)); no third-party frontend code is loaded. The generator checks
what it produces against a list of card types, features, badge types and options
(`ALLOWED_CARD_OPTIONS` and its companions in `tools/render_dashboard.py`), taken from the
Home Assistant 2026.10 dashboard documentation, and refuses to write anything else. To use
another built-in card, add it to those lists from the documentation of that card, and to the
list in `tests/tools/test_render_dashboard.py`, which exists so that widening the list is
deliberate. A card option that does not exist shows as an error card in the browser, so add only
what the documentation lists. A `name` that is not a text is a name item the frontend fills in
from Home Assistant (`{type: entity}`, the entity's own name); the item types it may use are
listed in `ALLOWED_NAME_ITEM_OPTIONS`, checked against the frontend of Home Assistant 2026.11.3
(`home-assistant-frontend` 20261028.8) and again of 2026.12.4 (20261125.7), which knows `entity`, `device`, `parent_device`,
`area`, `floor` and `text`.

### Changing the generator

Every text the generator writes is in the table of `tools/dashboard_texts.py`, whose docstring says
how to add one. `tests/tools/test_dashboard_texts.py` fails on a text past the table and on a
state shown without a word.

### Golden files

The golden homes are `tests/tools/golden/<home>/` and `tests/tools/golden_<name>/`: a home's
input files and, beside them, what the generator makes of them. `tests/tools/golden_files.py`
names every expected file, and `tests/tools/test_golden.py` compares each byte for byte. After a
deliberate change, rewrite them, review the diff, and commit it:

```sh
UPDATE_GOLDEN=1 uv run pytest tests/tools/test_golden.py
```

This also removes expected files that no test reads any more. Without `UPDATE_GOLDEN` a
differing file fails with a unified diff, and so does a file that no test reads.

Most cards of a dashboard are the same in every home, so only `every_feature` (also in German),
`demo_home` and `one_room` have a whole `dashboard.yaml`. Every other home has a
`dashboard.diff.yaml`: the home it stands against (`against`) and the `changes` to that home's
dashboard. Each change names the part it follows (`after`), the parts of the other dashboard it
leaves out (`without`) and the parts it puts there (`with`), in full. The test puts both together
into the home's whole dashboard and compares that. So a new card that all homes get usually
changes the whole files only. A diff changes with what its home has of its own, and also when a new
part lands right before such a thing, or a part it follows or leaves out is renamed. The update
writes every diff anew: after a merge conflict in one, run it.

A new golden home needs an entry in `golden_files.py`: in `BASES` the home whose dashboard is
nearest to it, and in `_OTHER_FILES` what else it pins. Give a home a whole dashboard only with a
reason. A test that needs a golden home's dashboard calls `golden_dashboard(<home>)`.

The maintenance cards are templates that Home Assistant runs; `tests/tools/templates/` renders
them in a real Home Assistant against stand-in entities.

### Home Assistant's own dashboards

Home Assistant also generates dashboards of its own: the Overview, the area pages, and the
Climate and Security pages in the sidebar. The system stands in for some of the devices' own
entities, so it hides those there (work package 46): each radiator thermostat named in
`heating.yaml`, each cooling unit named in `cooling.yaml`, the garage door's relay, and each
laundry plug's switch named in `laundry.yaml`, which nothing may switch while a machine runs. On the
Climate page each room then shows once, as `climate.cave_<room>` in its area (and a cooled room
as `climate.cave_cooling_<room>`), and not also as its FRITZ! thermostat under "Other devices" with
a target of its own; a change made there would be taken for a turned dial, and the relay would
move the door past every rule. Hidden entities keep working, this dashboard's maintenance view
still lists their batteries, and the notifications still report them. To see one in Home
Assistant's dashboards anyway, open it under **Settings**, **Devices & services**, **Entities**
(remove any filter that leaves hidden entities out), its settings, and switch **Visible** on: it
then stays shown. Do not give the devices an area to bring them back; they would then show beside
the room. The rules are in `custom_components/cave_heating/README.md`, "Entities".

### Hiding Home Assistant's own dashboards

Home Assistant's default dashboard, **Overview**, and the **Map** stay in the sidebar beside
`/cave-heating`, and the phone opens the Overview first. Hide both and make the heating dashboard
the one that opens (the owner's decision on work package 68). These are settings in Home
Assistant, made by hand once: `cave` writes nothing to Home Assistant's storage, not even through
its API. Nothing is deleted; both stay reachable by their address (`/lovelace` and `/map`).

1. **The Map out of the sidebar.** **Settings**, **Dashboards**, the row **Map**: switch
   **Show in sidebar** off and save. (At the pinned Home Assistant version the Map is a dashboard
   stored in Home Assistant, which this setting belongs to.)
2. **The heating dashboard first.** On each phone and browser you use, your **profile** (the
   circle with your initials at the bottom of the sidebar), **Dashboard**: choose **Heizung**
   (the heating dashboard's title in the sidebar, `homeassistant/configuration.yaml`).
   This is a setting per user and browser, so make it on each phone of the household too.
3. **The sidebar's order.** In the profile, **Change the order and hide items from the sidebar**
   (or a long press on the sidebar's title): drag **Heizung** to the top and hide **Overview**
   (and **Map**, if it is still there). This too is kept per browser.

To undo it, switch **Show in sidebar** on again, choose **Overview** as the dashboard and show the
items again in the same places.

## Notifications

### script.cave_notify

Everything that tells a person something goes through `script.cave_notify`. It always creates a
persistent notification (the bell in the Home Assistant sidebar), and when the helper
**Notify service** (`input_text.cave_notify_service`) is not empty it sends the same title and
message to that notify action as well.

| Field | Meaning |
|---|---|
| `title` | Headline |
| `message` | What happened |
| `notification_id` | Optional. A later call with the same id replaces the earlier notification |
| `ui_message` | Optional. What the notification in the UI says instead of `message`: for a text from outside, escaped there, because the UI reads Markdown |
| `copy` | Optional, true by default. `false` shows the notification in the UI only |
| `actions` | Optional. Buttons for the Home Assistant phone app, at most three, each with `action` and `title`, and with `action: URI` also `uri`; see "Buttons on the phone" below |
| `tag` | Optional. A tag for the Home Assistant phone app: a later notification with the same tag replaces this one on the phone, and `script.cave_notify_clear` removes it there; see "Removing a notification from the phone" below |
| `notify_service` | Optional. A notify action, with or without the `notify.` prefix, that gets the copy instead of the one in **Notify service**; see "Sending a copy to a second phone" below |
| `later` | Optional, false by default. `true` lets the copy on the phone wait for the daily summary; see "One daily summary" below |

From an automation or script in Home Assistant:

```yaml
- action: script.cave_notify
  data:
    title: Backup
    message: The nightly backup finished
```

From a shell on the server, with the script token of concept section 4.5:

```sh
curl -sS -X POST \
  -H "Authorization: Bearer $(cat "$CAVE_DATA/homeassistant/.cave/token")" \
  -H "Content-Type: application/json" \
  -d '{"title": "Backup", "message": "The nightly backup finished"}' \
  http://127.0.0.1:8123/api/services/script/cave_notify
```

### The language of messages and dashboard

The helper **Language of messages and dashboard** (Settings, Devices and services, Helpers;
`input_select.cave_message_language`) is `English` or `Deutsch`. It is read whenever a message is
made, so a change needs no restart, sends nothing and ends nothing. It covers the titles, texts and
buttons of every notification of the heating, the cooling, the laundry, the garage door, the costs,
this package and the `cave` command (the results of an update, a backup and a restore, and the copy
outside the home), the `messages` of the problem sensors, and the sentences the cards show from
the costs and the garage door (notes, reasons, reservations and the last refusal), which change
at once. A notification that is shown again after a
restart keeps the words it was sent with; the exception is the garage door's standing problem and its
alert for a door left open, which are shown in the language set now. Entity names, the
log, repair issues and the alerts to `CAVE_ALERT_URL` stay as they are; the `cave` command sends
English when Home Assistant does not tell it the setting. Every message and every dashboard text in
both languages: [messages.md](messages.md).

**The dashboards.** The heating dashboard, the wall dashboard, the neon look and the floor plan are
written in one language, the same for everybody who looks, whatever their profile says. Names that
come from your own files (rooms, lamps, machines) are shown as you wrote them. Home Assistant's own
words on a dashboard, such as those of its cards' dialogs, follow each user's profile: set the
profile to German as well. Unlike a message, the change is not at once:

1. Choose the language in the helper.
2. Run `./cave apply` on the server. Without it, the next night's run makes the dashboards (also
   with automatic updates off, `CAVE_AUTO_UPDATE=0`).
3. Reload the page that shows a dashboard. On a wall tablet: in a browser, reload the page; in the
   Home Assistant app, pull down on the dashboard, or close the app and open it again.

Between steps 1 and 3 the messages are already in the new language and the dashboards, or an open
page, still in the old one. When `cave` gets no answer from Home Assistant (it is down or starting,
the token is refused, or the setting is missing), a dashboard keeps the language it has; a home with
no dashboard yet gets English. A backup restored onto another machine therefore stays German.

### Sending a copy to the phone

Install the Home Assistant app on the phone, then open **Settings, Devices & services,
Helpers**, choose **Notify service** and enter the name of the phone's notify action, which
you find under **Developer tools, Actions** by searching for `notify.mobile_app`. For example
`notify.mobile_app_pixel_8`; the part before the dot may be left out. Leave the helper empty to
send nothing but the persistent notification.

Only a notify action is ever called. Any other name (`script.cave_notify`, which would notify
for ever, or `homeassistant.restart`) is written to the log as a warning and ignored. A notify
action that does not exist or fails does not stop anything either: the persistent notification is
created first, the script finishes normally, and the failed attempt is written to the log as an
error of the automation "Cave: send a notification copy", or, for the phone app, by the app's
integration.

### A push that could not be delivered

A message or a clear for the phone app (`notify.mobile_app_...`) that could not be handed to the
app's push service (the internet or the service is down, it does not answer within 10 seconds, or
it answers with an error) is sent again after 1 minute, then 5, 15 and 30 minutes after each
further failure, about 51 minutes in all. After the fourth repeat it is given up, with one warning
in the log. A waiting repeat holds up no other message. A repeat that is being posted at that
moment can hold a new message of the same tag or id, and what waits behind it, for up to about 10
seconds.

- Only the newest message of a tag or of a `notification_id` is repeated: a newer one, or a clear,
  takes the older one's place. A clear that fails is repeated like a message.
- A message is not repeated once its notification in the bell is removed, by the system or by
  `script.cave_notify_clear`, **and also when you dismiss it there yourself**.
- A message without a tag gets one of its own, so that a repeat of a push that did arrive (the
  answer came too late) replaces it on the phone instead of showing it twice. A phone may still
  sound a second time.
- A rate limit of the push service is not repeated.
- **What waits is lost when Home Assistant restarts**, as at an update. The bell keeps what it
  always keeps.
- The cost requests for one allocator and their answers, which `cave_costs` sends itself (with
  their text field), are repeated the same way. A request that could not leave at all (the app is
  not there) is tried again after 30 minutes, 2 hours and 6 hours, not between 22:00 and 06:00;
  one whose call failed in another way may have arrived and is not asked again. In both cases,
  once no more is tried, the bell lists the allocators ("Heating costs: readings due").
- Not repeated: other notify actions than the phone app's; a push that the service accepted and
  the phone never received; and a push to an app
  connected to Home Assistant at home whose connection broke before it confirmed. In that last
  case the app's integration still tries the push service once, but its failure may go unnoticed,
  or be taken for that of another message sent just before, which is then sent a second time under
  its own tag.
- It rests on the app's integration logging an error for a failed push. Should a Home Assistant
  release change that, the test of this repository fails before the release is used.

### One daily summary

What can wait arrives as **one message** at a time of day you choose. What is urgent or tied to a
moment comes at once, as before. It is off until you set a time: under **Settings, Devices &
services, Helpers**, the helper **Notify: what can wait comes at, HH:MM (empty: at once)**
(`input_text.cave_notify_summary_at`), from 06:00 to 21:59. **08:30** is a good choice: care, the
radiator check and the weekly summary are judged at 08:00, so 08:00 itself would make them wait a
day. A message with a later time of its own (the batteries' `time`, 10:00 unless changed) comes the
next morning. Empty the helper to switch it off; what waits is then sent one by one.

| Waits | Comes at once |
|---|---|
| **Low battery** given as a percentage | Low battery by a low flag, or of a device that is charged (the phone, a vacuum or lawn mower, one with a charging or plug sensor) |
| Batteries soon; "Dry air"; care of a machine or the air conditioner; the allocators' readings being due | Device unavailable, heating problem, window open or left open, humidity, mould, airing |
| The weekly summary, the pre-heat's messages, the radiator check of a room or of all rooms slower | "Nothing has warmed up" and "warm again"; heating season, summer mode; weather warnings, pollen |
| The bin calendar running out, or with entries that fit no bin, while the first date named is two or more days away | Tomorrow's bins, the calendar ending today; laundry, garage door, cooling |
| | The note of what is open or on when everybody has left; the holiday's messages |
| A plain success of the nightly `cave backup` and of an installed `cave update` | Every other result of `cave backup` and `cave update` (failed, not updated, rolled back, or with any warning or remark), restore, the copy outside the home |
| | The costs' other messages; everything with `tv`; the alerts of `CAVE_ALERT_URL`, `cave watch` and the plug's script |

- The backup runs every night, so its line is in the summary every morning. It waits also when you
  started the backup or the update yourself; the terminal and Home Assistant show the result at once.
- The bell shows every message at once, with its full text. Only the phone waits. Dismissing one
  there counts as having read it: it is not sent. Clearing it, or a newer one taking its place, has
  the same effect.
- One waiting message is sent as it is, with its buttons. Two or more become one, **Daily summary,
  <date>**, with a line per message and a button **Open dashboard**; "Done" of a care is then given
  on the dashboard. A summary longer than a push allows says how many more follow the next day.
- Nothing waiting: nothing is sent.
- If the push service cannot be reached at the chosen time, it is tried again every hour until
  21:59, then at the chosen time of the next day. A phone that was replaced gets what was meant for
  the old one. A message that waited 7 days is dropped, with a line in the log.
- If Home Assistant is off at the chosen time, it comes at the next day's.
- The list is kept in `.storage/cave_push.later`, inside the state directory and so in the backups.
  A damaged list is set aside beside it as `cave_push.later.damaged-<number>`; it holds the texts of
  its messages, so only the newest one is kept.
  When in doubt, `cave_push` sends at once: without the integration, on a disk that takes nothing,
  and for a message too long for one push.

### Sending a copy to a second phone

A call may name its own notify action in the field `notify_service`, and the copy then goes
there instead of to **Notify service** (a value that is given and is not a notify action, such as
an empty text or a number, is logged and ignored; the copy does not go to **Notify service** then): the same text, the buttons and the tag (the app's notify
action shows them, any other notify action does not), and the persistent notification in the bell
as always. Left out, **Notify service** decides, which is how every notification went before the
field existed; given but empty it is refused like any other value that is not a notify action. As for the helper, only a notify action is called: any other name is
written to the log as a warning and ignored, and **Notify service** is not used in its place.

```yaml
- action: script.cave_notify
  data:
    title: Garden
    message: The gate is open
    notify_service: notify.mobile_app_pixel_8
```

The airing reminder (below) uses it: each action in its `recipients` gets the message. A list
**replaces** the default phone, so name every phone, the first one too. To add a second person,
find their phone's action under **Developer tools, Actions** by searching for `notify.mobile_app`,
list both in `heating.yaml` and run `./cave apply`:

```yaml
airing_reminder:
  recipients:
    - notify.mobile_app_pixel_8        # the first phone, named too
    - notify.mobile_app_second_phone
```

With `recipients` empty (the default) the message goes to **Notify service** like every other
notification. As soon as the list has an entry, **Notify service** is not used for this message:
an action left out of the list does not get it.

### What a locked phone shows

A phone shows a message on its lock screen to anybody who sees it, unless you set it otherwise.
The messages are written for that: none says that nobody is home, that somebody left, or until when
a holiday lasts. Even so a message tells something of the home, by its text or by the moment it
comes. So hide the texts on every phone that gets messages, best before the first one:

- **Android:** the app's notifications follow the phone's setting for sensitive content, since their
  visibility is `private` unless set otherwise. In the phone's settings for notifications, set the
  lock screen to hide sensitive content
  ([Companion app, basic notifications](https://companion.home-assistant.io/docs/notifications/notifications-basic/)).
- **iPhone:** Settings, Notifications, Show Previews, "When Unlocked"
  ([Apple's guide](https://support.apple.com/guide/iphone/change-notification-settings-iph7c3d96bab/ios)).

To see that it works, lock the phone and run `script.cave_notify` from **Developer tools, Actions**
with a `title` and a `message`: the phone says that there is a message, not what it says. A watch or
a car that repeats the phone's messages has a setting of its own.

### Buttons on the phone

When **Notify service** names the Home Assistant app's notify action (`notify.mobile_app_...`),
some notifications arrive on the phone with buttons; on Android pull the notification down, on an
iPhone press and hold it to see them. Any other notify action, a notify group for example, gets
the same title and message without buttons, and the bell in Home Assistant never shows them.
Nothing has to be set up: the buttons come with the app's notify action.

| Notification | Buttons | What a press does |
|---|---|---|
| Low battery, Device unavailable, Heating problem, and the summary of many of one kind | **Open dashboard** | Opens the maintenance view of the heating dashboard (`/cave-heating/maintenance`) in the app. It changes nothing |
| Mould risk (the mould guard, below), when the risk has stayed high | **Open dashboard** | Opens the room's page of the heating dashboard (`/cave-heating/room-<room id>`), with its risk and the protection's switch. It changes nothing |
| Window open (the window reminder, below), each reminder from a window contact | **Remind me in 15 min**, **Stop reminding**; the last reminder of an opening only the first | See the window reminder below |
| Heating costs: reading (`cave_costs`, [the costs guide](costs.md)) | **Enter the value**, **Later** | Records the reading, or asks again after three hours |
| Heating costs: readings due (the one request, with a time for the daily summary) | **Enter the value** | Opens the costs view, whose form takes the readings |
| Airing (the airing reminder, below) | **Open dashboard** | Opens the page of the first room it names, with its risk. It changes nothing |
| Camera: a movement (below), for a camera with a `live` entity | **Open live picture** | Opens the heating dashboard's "More" (`/cave-heating/more`), where the camera's card opens the live view. It changes nothing |
| Holiday (holiday mode, below) | **Open dashboard** | Opens the start view of the heating dashboard (`/cave-heating/rooms`), whose entry to "More" leads to the holiday card, which moves the end of a late return and ends a holiday. It changes nothing |

No other notification carries a button, and no button switches the heating, the cooling or the
garage door: a change of the summer mode is undone on the dashboard, and the garage door never
moves from a notification.

From your own automation, buttons look like this; `action` is what the event
`mobile_app_notification_action` carries back when the button is pressed, or `URI` with a `uri`
to open. The format is the one the app reads on both Android and iOS
([actionable notifications](https://companion.home-assistant.io/docs/notifications/actionable-notifications/),
read on 7 December 2026). Android shows three buttons at most, so the script sends at most
three, and only `action`, `title` and `uri` of each.

```yaml
- action: script.cave_notify
  data:
    title: Backup
    message: The nightly backup failed
    actions:
      - action: URI
        title: Open dashboard
        uri: /cave-heating/maintenance
```

### Removing a notification from the phone

`script.cave_notify_clear` removes a notification that `script.cave_notify` sent: the one in the
bell by its `notification_id`, and, when **Notify service** (or the field `notify_service`) names
the Home Assistant app's notify action (`notify.mobile_app_...`), the copy on the phone by its
`tag`. The app gets the message
`clear_notification` with the tag, which shows nothing and removes the notification
([Clearing](https://companion.home-assistant.io/docs/notifications/notifications-basic/#clearing),
read on 20 December 2026; on an iPhone the app needs version 2021.5 or later). Any other notify
action, a notify group for example, gets nothing, since it would show that message as text, and
never sees the tag either; its copy stays until you swipe it away.

| Field | Meaning |
|---|---|
| `notification_id` | Optional. The notification to remove from the bell |
| `tag` | Optional. The tag it was sent with; the phone app removes its copy |
| `notify_service` | Optional. A notify action, with or without the `notify.` prefix, whose phone loses the copy, instead of the one in **Notify service**; given but no notify action, it is logged and nothing is removed from any phone |

The window reminder and the window guess of `cave_heating` use both scripts: each of their
notifications carries its id as the tag, so a repeat replaces the last one on the phone, and the
closing removes it from the phone as well as from the bell (below). The laundry with `recipients`
tags its messages and removes them from each listed phone ([laundry.md](laundry.md#who-is-told)).
The airing reminder's tag only lets the next one replace it. The other notifications carry no tag,
and their copy on the phone stays until you swipe it away.

```yaml
- action: script.cave_notify
  data:
    title: Garden
    message: The gate is open
    notification_id: garden_gate
    tag: garden_gate
- action: script.cave_notify_clear
  data:
    notification_id: garden_gate
    tag: garden_gate
```

### What notifies, and when

Five sensors named `sensor.cave_attention_*` check once a minute what needs attention, so a
notification appears within a minute of its condition being met. Each notification appears once,
is dismissed again when the condition ends, and does not return while Home Assistant keeps
running once you have dismissed it, unless the condition ends and starts again. A restart is
different: see "Restarts" below, where what you dismissed comes back.

**After the server's clock was put back** while Home Assistant ran, the check of every minute waits
until the clock has caught up with the time it had reached (issue #255). Until then these five kinds
of notification do not appear and do not end. Home Assistant has no trigger that repeats at an
interval without following the clock, so this is accepted. **Restart Home Assistant after a large
correction**; the checks then run again at once. The heating tells you when to: a repair notice and
one notification ("Server clock changed", id `cave_heating_clock_step`) after a step of more than
five minutes, also after the server slept. Check that the server's clock is right before the
restart.

**A first install pushes nothing** for conditions that already exist when the package starts
for the first time: a battery that is already low, a device that is already gone. They have
nothing to be compared with, so they appear in the bell only, and the phone hears of what
happens from then on. The same holds for a kind of notification that a new release adds.

| Notification | Condition | Default |
|---|---|---|
| Low battery | A battery sensor of a device in the home, in percent or as a low-battery flag, is at or below the limit. It ends when the level is at or above the clearing level. The battery of a phone with the Home Assistant app is not checked, nor that of a device with the label "Cave ignore"; "Cave watch" has it checked (see "Which devices are watched", below) | 20 %, clears at 30 % |
| Device unavailable | Every entity of a device that matters has been unavailable for this long: not a guest's phone or a PC that the FRITZ!Box tracks (see "Which devices are watched", below). Zigbee2MQTT itself waits 25 hours before it marks a battery device unavailable | 60 minutes |
| Window left open | A room's `binary_sensor.cave_<room>_window_open` has been on for this long. That sensor turns on only after the room's window delay. While `switch.cave_window_reminder` is on or off, not for the rooms named in its attribute `rooms`: the window reminder (below) tells of those | 30 minutes |
| High humidity | The humidity of a room is above the limit; it ends, and may notify again, only when it is below the second value. The room's humidity is the `current_humidity` of `climate.cave_<room>`, which is the reading of the `humidity_sensor` named for the room in `heating.yaml`, so no area has to be assigned to the sensor. A room without a thermostat (`watched_rooms` in `heating.yaml`) is told in the same way, by its name, from the reading of its own `humidity_sensor`, which the package finds in the attribute `rooms` of `sensor.cave_watched_rooms`. A room without a `humidity_sensor`, a sensor that belongs to no room (the garden, the cellar) and an unavailable sensor give no notification. A notification whose room has had no reading for an hour ends, also across a restart: the sensor was taken out of the room in `heating.yaml`, or its battery is dead. A shorter gap, such as a Zigbee sensor that reports a minute or two after a start, keeps it. While `switch.cave_mould_protection` is on or off, not for the rooms named in its attribute `rooms`: the mould guard (below) tells of those, judged by the temperature of the coldest wall. A new one waits, for at most 24 hours, while a weather warning of storm, thunderstorm or rain of level 2 or above is in force (`sensor.cave_weather_warnings`) | 70 %, ends below 65 % |
| Heating problem | A room's `binary_sensor.cave_<room>_problem` has been on for this long; the message lists what is wrong. `held` and `pending` thermostats do not turn that sensor on, except that one that refused a command, or left two calls in a row without an answer, keeps it on until it confirms one. The garage door's `binary_sensor.cave_garage_problem`, a cooled room's `binary_sensor.cave_cooling_<room>_problem` and a laundry plug's `binary_sensor.cave_laundry_<id>_problem` are not a heating room's and are left out: their integrations notify them themselves (below) | 10 minutes |

Texts are in English and name the room by its Home Assistant area where the entity has one. On the
phone app, Low battery, Device unavailable and Heating problem carry the button **Open dashboard**
("Buttons on the phone", above).

**Check not working.** Each of the five sensors is checked on its own. Should one of them fail
(a fault in the package, or an entity whose attributes it cannot read), the other four go on, the
failing one keeps what it last listed, and after about three minutes the UI shows "Check not
working" with its name. It is not sent to the phone. The log (Settings, System, Logs) says why.
Dismissed while the fault lasts, it comes back within a minute. Once the check works again,
dismiss it for good.

**The garage door** (only with `cave/garage.yaml`) notifies through the same script, with the
title "Garage door", but from its integration `cave_garage` and at once, not through these
sensors (concept section 13.3, rule G8): the door opened by the arrival rule; an arrival for
which everything held that did not open it, with the reason; a command that did not do what it
should, or the Shelly doing something of its own (the door's problem, until a person clears it);
the door not closed for longer than `open_alert_after` (10 minutes unless configured), once per
opening; the Shelly unreachable for longer than `unreachable_alert_after`. None carries a
button. A problem, and a door left open, are shown again in the bell after a restart without a
second push. The Shelly's device can also appear under **Device unavailable** after an hour.
`custom_components/cave_garage/README.md` lists the notification ids.

**Camera** (only with `cave/cameras.yaml`, concept section 20.3): while nobody is home, "Hall saw a
movement at 14:30.", once somebody has had `wait_for_arrival` to be recognised and has not been, at
most one per `quiet_for` and camera (C4, C5); and, when a camera's motion detection could not be
switched, one message naming it (C3); and, with `network`, one
when the camera is off the network while nobody is home, taken off again silently when it is back
(C10, tag `cave_camera_offline_<id>`); and one when its motion entity has been unavailable for 15
minutes while nobody is home, so that no movement can be told, taken off in the same way (C11, tag
`cave_camera_silent_<id>`). Title "Camera", tags `cave_camera_motion_<id>` and
`cave_camera_detection_<id>`, to the helper's phone or to each of the file's `recipients`. No
message says whether anybody is home ([cameras.md](cameras.md#4-what-it-does)).

**Laundry** (only with `cave/laundry.yaml`) notifies through the same script, with the title
"Laundry", from its integration `cave_laundry` (concept section 17.3): a machine done ("Waschmaschine
is done: 1 h 42 min, 0.9 kWh."), with the button **Emptied**, and with `remind_after` a reminder at
most three times; a machine that may have stopped before its program ended, because its plug was
switched off or could not be reached; with `tell_short_run`, a dryer's run that ended before
`min_run` (probably dry already, or check the dryer; no button, see
[laundry.md](laundry.md#a-dryers-short-run)); and a plug that carries more than its limit. With `care` (work package 93) also a care that is due
("Trockner has run 30 times since this count began. Clean the heat exchanger."), with the button
**Done**, only from 08:00 until before 21:00, with the id `cave_laundry_<id>_care_<entry>`. The
ids are
`cave_laundry_<id>` and `cave_laundry_<id>_overload`; `custom_components/cave_laundry/README.md`
has every text. With `recipients`, a done or stopped message leaves those phones once the machine
is emptied, switched off (with `off_power`) or runs again ([laundry.md](laundry.md#who-is-told)). Its problem sensors are told apart from a heating room's by their integration, as
the cooling's are. A plug that stays unavailable is reported as **Device unavailable**, like every
device that matters.

**Cooling** (only with `cave/cooling.yaml`) notifies through the same script as well, with the title "Cooling", from its integration `cave_cooling` (concept section 14.3, rule C12). Its problem sensors are told apart from a heating room's by the integration that provides them, so a heating room whose id begins with `cooling_` is still reported as **Heating problem**. `custom_components/cave_cooling/README.md` lists what it says.

What each says, with its notification id `cave_cooling_<room>_<what>`; … stands for the room's name
or the details, and the entity IDs are those of your file. Nothing is notified when cooling simply
starts or ends. What to do about each is in [the cooling guide](cooling.md#5-living-with-it).

| `<what>` | When | The message starts |
|---|---|---|
| `heating` | The room should cool but a radiator that could warm it is not confirmed off (rule C1); once a day per room | "… should cool but does not: the radiators are not confirmed off (…)." |
| `thermostats` | A thermostat that is `blocked`, `unavailable` or `missing` keeps the room from cooling; once per thermostat, instead of `heating` | "… does not cool because of …. Check the named thermostats: their batteries, whether they are paired, and whether the FRITZ!Box's own summer mode or the key lock refuses commands." |
| `stopped` | The unit stopped while the system was cooling, by itself or at the remote, panel or app | "…: the air conditioner stopped while the system was cooling, by itself or by a person. If nobody switched it off, its water tank may be full (P1 or EH44 on its display)." |
| `hand_cooling` | Someone cools by hand while the radiators are not confirmed off; once per change at the unit | "…: the air conditioner cools by hand while the radiators are not confirmed off (…). It and the heating may work against each other." |
| `unreachable` | The unit unreachable for longer than `unreachable_grace` (15 minutes), and back | "…: the air conditioner (…) cannot be reached since …. Nothing is sent to it meanwhile." and "…: the air conditioner (…) can be reached again." |
| `unresponsive` | The unit did not confirm a command and its resends | "…: the air conditioner (…) did not confirm … commands in a row. The system tries again every … minutes." |
| `sensor` | The room sensor is stale or unavailable; removed when it reports again | "…: the room sensor … is …; the air conditioner's own reading decides meanwhile." |
| `care_<entry>` | With `care`: the hours reached the number; again after as many more; only from 08:00 until before 21:00; with the button **Done** | "…: the air conditioner was on for … hours since this count began. …." |

What each says, so that you recognise it (… stands for a time or the details):

| When | The message starts |
|---|---|
| The arrival rule opened the door | "The garage door was opened because a phone arrived home (…). This system does not close it by itself." |
| An arrival for which every condition held did not open it | "An arrival did not open the garage door: …", with the reason: a problem that has not been cleared, Home Assistant still starting, the contact or the relay that cannot be read, a running travel time or the wait after a start, a door that is not closed, or the repeat lock |
| A problem (G2, G7), until a person clears it | What happened, for example "The command to … the garage door at … did not do what it should: …" or "The Shelly's relay switched on without a command from this system, …", then "Until a person has looked at the door and cleared the problem (the button “Clear problem” on the dashboard), no command is carried out and the door does not open on arrival." |
| The door not closed for longer than `open_alert_after` | "The garage door has not been closed for more than … min (since …). This system never closes it by itself." |
| The Shelly unreachable for longer than `unreachable_alert_after` | "The garage door's Shelly has not been reachable since …. While it is not, the door is not opened, neither by command nor on arrival." |

Times in these messages are the server's local time. A command refused on the card is not a
notification: the card's text shows it under **Last refused**. One message can say more than
happened: an arrival's impulse that a problem stopped in the last moment is still reported as
opened, while the problem's own notification says why nothing moved
([the garage door's guide](garage-door.md#what-to-know-afterwards), its known shortcomings).

**The summer mode** (only with `summer:` in `heating.yaml`) notifies through the same script, with
the title "Heating", from `cave_heating` itself and at its judgement just after the end of a day,
not through these sensors (concept section 5.7, rule S9):

| Notification id | When |
|---|---|
| `cave_heating_summer_mode` | It switched the home mode: to `off` after a warm spell, or back to `auto` after a cold one or when the forecast gives today and tomorrow means below `heating_below` (rule S10; the message then says so and gives the forecast's dated means). The message gives the days' mean outdoor temperatures that caused it and how to undo it (set the home mode by hand; that holds until the season changes). Also when `summer` was removed from `heating.yaml` while its own `off` was in effect: that `off` is back to `auto`. A later one replaces it |
| `cave_heating_season_unknown` | The outdoor temperature was missing for `missing_days` days in a row: the season is unknown, and the message says whether the heating went back to `auto` (only the summer mode's own `off` does). Once per outage |
| `cave_heating_outdoor_temperature` | A day whose outdoor temperature covered too little of it to count, once, and the first valid day after it. The first day after the summer mode's first start is not reported |
| `cave_heating_heating_season` | Once, a heating season that begins while an `off` set by hand holds: the flat stays unheated until someone sets `auto` |

A change of the home mode by hand is not notified. While `script.cave_notify` does not exist, each
appears as a persistent notification in the UI only.

**A changed server clock** (issue #259) is told by `cave_heating` itself, with the title "Server
clock changed" (concept section 5.4):

| Notification id | When |
|---|---|
| `cave_heating_clock_step` | The server's clock was changed by more than five minutes, or the server slept. Once until Home Assistant starts again |

**The learning pre-heat** (only with `preheat:` in `heating.yaml`) notifies through the same
script, titled "Heating pre-heat", with the id `cave_heating_preheat`, from `cave_heating` itself
(concept section 5.9, rule P9):

| When | Message |
|---|---|
| A room has learnt, the first time | "Wohnzimmer: pre-heat has learnt the room from 8 warm-ups, about 20 minutes per kelvin. For its usual rise of 2.0 K it starts 65 minutes before the comfort period.", and while `switch.cave_preheat` is off, that it only shows when it would start and how to switch it on |
| A room becomes doubtful, once per cause | "Wohnzimmer: pre-heat is doubtful (scatter): …", with the cause (its warm-ups scatter, too many did not get warm, its last three pre-heats came late, or it settles too far below its comfort temperature, with how far), and that the room runs its plain schedule meanwhile and goes on learning |
| It is ready again | "Wohnzimmer: pre-heat is ready again; its warm-ups predict it once more." |
| A time without heat in the morning first applies to a room, or the time from which the radiators heat moved by 15 minutes or more since the last message | "The radiators give no heat early in the morning, as the pre-heat learnt from the warm-ups; it starts no earlier than the time from which they heat.", then per room "Wohnzimmer: from 05:00" or "now from 04:45 (was 05:00)": one message for every room it concerns |

A single pre-heat, a probe of the time without heat and a step of 5 minutes are not notified. Each
replaces the one before in the bell.

**The weekly summary of the heating insights** (only with `insights:` in `heating.yaml`, and not
with `summary: false`) comes from `cave_heating` through the same script, titled "Heating last
week", with the id `cave_heating_insights_week`, on Monday at `summary_time` (08:00 unless
configured; concept section 5.8, rule I6). It covers Monday to Sunday: per room the hours it called
for heat, beside the week before, and the hours its windows were open, each with the hours not
known; the hours the home mode was `off`; and the sentence "These are durations, not energy: how
much heat a radiator gave while its room called for heat is not known." It is sent once per week,
the next one replacing it in the bell; one that fell due while Home Assistant was stopped comes at
the next start within the same week. There is none for a week of which nothing is known, nor for a
week that the home mode spent entirely `off`, as in summer.

**The window reminder** (only with `window_reminder:` in `heating.yaml`) comes from `cave_heating`
through the same script, titled "Window open", when a window has stayed open while it is cold
(concept section 5.10; `custom_components/cave_heating/README.md`, "The window-open reminder", has
every rule). With the defaults: 20 minutes after a window contact of a room opened, then every 30
minutes, at most three times for one opening, the last saying so; nothing while the outdoor
temperature is 15 °C or warmer (with no outdoor temperature every day counts as cold), while the
home mode is `off`, while the room is switched `off`, or while `switch.cave_window_reminder` is
off. A reminder held back so goes out at once when nothing holds it any more and the window is
still open, so a window left open after a long airing with the room switched off is still told.
Closing the window removes the notification from the bell and, on the Home Assistant app, from the
phone (only when one was sent; see "Removing a notification from the phone" above); it pushes no
message of its own. A room without a thermostat is covered through `other_rooms`.

| Notification id | When | Text, with ", and it is 3 °C outside" left out while there is no outdoor temperature |
|---|---|---|
| `cave_heating_window_<room id>` | A window contact of the room has been open for `delay`, then every `repeat_every` | `Bad: a window has been open for 20 minutes, since 07:12, and it is 3 °C outside. Close it once the room is aired.`; the last ends `This is the last reminder until it has been closed.` |
| `cave_heating_window_<room id>` | The same for a window found open when Home Assistant started, whose real start is not known | `Bad: a window has been open since at least 07:12, when Home Assistant started, and it is 3 °C outside. Close it once the room is aired.` |
| `cave_heating_window_<room id>` | Only with `detection: true`, in a room without contacts: once, `delay` after the thermostat's window detection began, unless the room's sensor shows it warming again | `Bad: the thermostat noticed an open window at 07:12, 20 minutes ago, and it is 3 °C outside. It cannot tell whether the window has been closed since: if it is still open, close it.` |
| `cave_heating_windows_away` | The home becomes away while a contact shows a window open (`on_leaving`); not sent while `heating.yaml` has `leaving_note` (below) | `A window is still open: Badezimmer since 07:12, Bad since 09:40.` |

Each repeat replaces the room's notification in the bell and goes to the phone again, where on
the Home Assistant app it replaces the last one too. After a restart the last reminder of a window
still open is shown in the bell again, without a push; closing the window then still removes the
copy the phone got before the restart.

**The window guessed from the room sensor** (only with `guess: true` in the `window_reminder:`
block; concept section 5.10, W13 to W20; `custom_components/cave_heating/README.md`, "The window
guessed from the room sensor") comes through the same script, titled "Window may be open", under
the same id as the room's reminders, for a room with a temperature and a humidity sensor and no
window contact, a heated room or a watched one. It is sent once, at once, when the room's dew
point has fallen 1.1 K below its highest of the last 90 minutes, as when a window is open, and it
is also at least 0.3 K below the room's level before that rise or has fallen 2.5 K (a door that
only lets a shower's moisture out is no window: concept section 5.10, W14b), and it
is removed from the bell, and on the Home Assistant app from the phone, without a message of its
own, when the dew point turns up again (the window closed), when the sensor stops reporting, or
when the room is no longer guessed for. It asks rather than
states: a door to a cold room can be guessed as a window; a shower's moisture leaving through an
open door, as a rule, is not, and a window opened after a shower is guessed later than one opened
in a room that had no rise. The same checks as the reminders' hold it back (15 °C or warmer outside, the
home mode `off`, the room switched `off`, the switch off), and a guess held back sends nothing
later; no room gets a second within 30 minutes of its last. It has no buttons, no repeats and no
line in the leaving message, and it is not kept across a restart (so one sent before a restart
stays on the phone until you swipe it away).

**Rooms that share their air** (`guess_shared` in the `window_reminder:` block, only with
`guess: true`; concept section 5.10, W16a). Two rooms joined by an open passage share their air: when
a window is opened in one, the same dry air reaches the other some minutes later and its guess would
notify too, though its window is shut. List such rooms as a group, by the ids of `rooms` or
`watched_rooms`, for example `guess_shared: [[kitchen, dining_room]]` (an id in one group only).
While one room of the group has sent a notification of the guess, and for `guess_shared_hold`
(20 minutes, 1 minute to 2 hours) after that opening ended, an opening that begins in another room
of the group is followed but not notified. If it closes in that time nothing is ever sent for it; if
its window is still open when nothing holds it any more, it is notified then, with the fall as
it is then: the level minus the lowest median since the opening began. The checks above (outdoor temperature, home mode, room, switch) are judged
for it only at that moment: if they hold it back then, nothing is sent for it, ever, but a short
time in which they did, while it waited, loses nothing. A second window opened in the group while
the first is open, or within the hold, is therefore told late, and not at all when it is closed in
that time or the checks hold it back when it would be told. The text of a room in a group names
the others, since the room sensors cannot tell which window it is: "... This is a guess from the
room sensor: if a window is open here or in Dining Room, close it once the room is aired."; a room
in no group keeps the text above.

| Notification id | When | Text, with ", and it is 3 °C outside" left out while there is no outdoor temperature |
|---|---|---|
| `cave_heating_window_<room id>` | With `guess: true`: the room's air has become drier, as when a window is open; the minutes are from the last moment its dew point was at the level it fell from (for a room in a `guess_shared` group the last sentence names the group's other rooms) | `Bad: the air in the room has become drier, its dew point 1.2 K lower than 52 minutes ago, as when a window is open, and it is 3 °C outside. This is a guess from the room sensor: if a window is open, close it once the room is aired.` |

**Its buttons**, on the phone app only (concept section 5.10, W12): each reminder from a window
contact offers **Remind me in 15 min** and **Stop reminding**, the last one of an opening only
**Remind me in 15 min**. **Remind me in 15 min** brings the room's next reminder 15 minutes after
the press, instead of `repeat_every` (30 minutes by default) after the last one; pressed on the last reminder it brings one
more. **Stop reminding** sends no more reminders until the window has been closed and opened
again. The later press wins, and both hold across a restart. A press does nothing once the window
has been closed, and nothing to a later opening of the same window. The thermostat's detection,
the leaving message and a reminder shown again after a restart have no buttons; the leaving
message still names a window whose reminders you stopped. The buttons send no command: to air a
room for a long time without reminders, switch it off as before. Any phone registered with the
app, by any user of this Home Assistant, can send such a press; the most it can do is put off or
stop the reminders of a window open now, as a cost reminder's buttons can only record a reading.
While `switch.cave_window_reminder` is on or off, **Window left open** leaves out the rooms in its
attribute `rooms` (the rooms of `heating.yaml` the reminder covers), so that a room is not told
twice; while the switch is unavailable, or without `window_reminder`, every room gets **Window
left open** as before.

**Holiday mode** (only with `holiday:` in `heating.yaml`) sends a notification through the same
script, titled "Heating", with the id `cave_heating_holiday`, when a holiday's warm-up for the
return begins (concept section 5.11; `custom_components/cave_heating/README.md`, "Holiday
mode"): "The warm-up has begun." When someone is home as it begins it says "The rooms follow their
schedule again." When a holiday from the calendar begins while somebody is home, it says
"Somebody is home, but the rooms are being kept cooler. If you do not want that, end
it on the heating dashboard under "More"."; there, on the holiday's card, is the button "End
holiday". One that begins in the night, as an all-day event does, is told at 08:00, if somebody is
home then. A locked phone shows them to anybody, so they name no holiday and no time; the
holiday's card shows them. Neither is sent again for the same holiday, also not after a restart. On
the phone app it carries the button **Open dashboard** ("Buttons on the phone", above).

**The mould guard** (only with `mould:` in `heating.yaml`) comes from `cave_heating` through the
same script, titled "Mould risk", when a room's air is so damp for its temperature that the
coldest spot of its outer walls is at 80 % humidity or more, and has stayed so for `high_for`
(2 hours), so that a shower or cooking does not count (concept section 5.12;
`custom_components/cave_heating/README.md`, "The mould guard", has every rule and the physics).
The coldest wall is estimated from the room's temperature and humidity sensors and the outdoor
temperature; without `outdoor_temperature`, the month's long-term mean less 5 K is assumed, and
the text says so ("an assumed -4.1 °C outside"). That assumption errs on the cold side (in
January 20 °C and 51 % in a room are already high), so configure `outdoor_temperature` with the
guard. Once the risk is no longer high, one more notification says so, pushed as the first was.

| Notification id | When | Text |
|---|---|---|
| `cave_heating_mould_<room id>` | The room's risk has been high for `high_for` | `Schlafzimmer: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room briefly with the window wide open, and heat it to at least 16 °C.`; with the protection switched on it ends `the mould protection heats it to at least 16 °C until the risk is low.` |
| `cave_heating_mould_<room id>` | The risk is no longer high (below 75 % at the wall) | `Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the humidity is about 74 % now.` |
| `cave_heating_mould_<room id>` | A room without a thermostat (`watched_rooms`) has been high for `high_for` | As the first, with the switch on or off, ending `and warm it to at least 16 °C by other means: the heating has no thermostat in it.`; its **Open dashboard** opens the start view (`/cave-heating/rooms`), whose entry to "More" leads to the mould risk |

While a weather warning of storm, thunderstorm or rain of level 2 or above is
in force (`docs/weather-warnings.md`), neither "Mould risk" nor **High humidity** is newly sent,
since both ask you to open a window. They come afterwards if their reason still holds, and at the
latest 24 hours after they were first due; one that already stands stays. While the warnings cannot be read
(after a start, or while `cave_dwd` reloads) they wait up to 5 minutes. The warning changes nothing of the risk, the dashboard or the heating.

After a restart a notification whose risk is not over is shown in the bell again, without a
push. **Mould protection** (`switch.cave_mould_protection`, off until you switch it on) keeps a
room whose risk has been high for `high_for` (2 hours) from being set back below **Mould
protection temperature** (16 °C) by eco, away, the schedule or a holiday, until the risk is low;
the room's reason is then "Mould protection".
A boost, a temperature set by hand, an open window's pause, a room switched off and the home mode
`off` win. While the switch is on or off, **High humidity** leaves out the rooms in its attribute
`rooms`; while it is unavailable, or without `mould`, every room gets **High humidity** as before.
A room without a thermostat (`watched_rooms`) with a humidity sensor is in the guard and in the
switch's `rooms` as a heated room is, but the protection never applies to it: nothing can heat it.

**The note of what is open or on** (only with `leaving_note:` in `heating.yaml`; concept section
5.18; `custom_components/cave_heating/README.md`, "The note of what is open or on"). When the home
has been left, one message says what is still open or on. If there is nothing, there is no message.
**No message does not mean that everything is closed.** (German: "Keine Nachricht heißt nicht, dass
alles zu ist. Sieh im Zweifel auf dem Dashboard nach.") It knows only what the home measures: not a
stove, an iron or a tap, unless a plug in `also` tells.

| Notification id | When | Text |
|---|---|---|
| `cave_heating_leaving` | All phones gone for 10 minutes (from 22:00 to 06:00 the away delay), or at once with "Leaving now"; once a departure | `Window open: Room A. Maybe open: Room B. Still running: Dryer. On: TV.` |
| `cave_heating_guest_mode` | Only with `guest_mode`: the residents gone for 10 minutes while it is on (from 22:00 to 06:00 the away delay). At most one a day, never lost, only later: if the day's message has been used and the residents are still gone while guest mode is on, it comes at 08:00 the next morning, once, and never between 22:00 and 08:00; a phone that is back or guest mode going off cancels it. After `remind_after` days, from 18:00 to 21:00, and again after as many days ([guests](phone-and-remote.md#6-guests)) | `Guest mode is on: the home keeps running.` |
| `cave_heating_guest_question` | Only with `guest_mode.ask_new_devices`: ten minutes after a phone joins the Wi-Fi that the router had not listed before, from 08:00 to 22:00, once a day at most; removed when guest mode goes on, or after a day ([guests](phone-and-remote.md#6-guests)) | `A new phone (Pixel-9a) is on the Wi-Fi. Is a guest staying?` |

The text does not say that somebody left, but whoever knows this system can tell from the fact that
the note came. So hide its text on a locked phone
([what a locked phone shows](#what-a-locked-phone-shows)).

It goes to `recipients`, or without them to the phone of the helper; the message is removed, from the
interface and each phone, when somebody returns, the mode is taken back from `away`, nothing it named
holds any more, or after 12 hours.

**The airing reminder** (only with `airing_reminder:` and `outdoor_humidity:` in `heating.yaml`;
the outdoor temperature and humidity must be measured at the same place, best by one device: a
humidity read on a warmer wall than the temperature makes the dew point too low, 3 K for a sensor
3 K warmer, which uses up the default gap of 3 K. If they are not one device, make a template
sensor that gives the humidity at the temperature of `outdoor_temperature`)
comes from `cave_heating` through the same script, titled "Airing", once on a morning, when
someone is home and the outdoor air is drier than a room's, so that airing would dry it and not
bring moisture in (concept section 5.14; `custom_components/cave_heating/README.md`, "The airing
reminder", has every rule). With the defaults it judges at 08:00 local time; if nobody is home or
a reading is missing then, it tries again until 11:00, with the readings of that moment, and
then gives up for the day. It names at most three rooms, the ones whose walls are dampest (the
mould guard's estimate on the coldest spot of the outer walls, at least 70 %) and whose air holds
at least 3 K more water, as a dew point, than the outdoor air; a room whose "Mould risk" is
being told is left out, since that message names it already. It says nothing on a damp or foggy
morning, in a holiday, with the home mode `away`, or while **Airing reminder** is off. The text
is made from the readings at the moment it is sent:

| Notification id | When | Text |
|---|---|---|
| `cave_heating_airing` | Once a morning, as above | `Air the rooms this morning, the walls are damp: Room A about 78 %, Room B about 72 % on the coldest spot. Outside the air is drier (dew point 1.2 °C against 9.8 °C inside at most). Open the windows wide for a few minutes.`; rooms beyond `max_rooms` are counted: `2 more rooms are damp too.` |

While a weather warning of storm, thunderstorm or rain is in force, the reminder waits: it is
sent when the warning ends, if that is before 11:00, and otherwise not that day. Every level of
warning counts here, and a message already sent stays.

The next morning's replaces it in the bell and on the phone. A quiet morning is explained by the
attribute `last` of `switch.cave_airing_reminder` (the dashboard's "More"): `no_room` (airing
would not have dried a room, or none was damp enough), `holiday`, `nobody_home` (nobody came
before 11:00), `no_outdoor_reading` (the outdoor temperature or humidity was missing or stale and
did not return before 11:00), `no_room_reading` (no room qualified and a room's sensors had no reading, until 11:00), `warning` (a weather warning was in force until 11:00), or the same behind `waiting_` while it still tries. To send it to a
second phone, see "Sending a copy to a second phone" above.

**The "Dry air" hint** (only with `dry_air:` in `heating.yaml`; concept section 5.17) comes from
`cave_heating` through the same script, to `dry_air.recipients` or to the one phone of
`input_text.cave_notify_service`. In cold weather (yesterday's mean outdoors below 10 °C), when a
room's air has been below `below` (35 %) for `days` (3) days, one message names the dry rooms:

| Notification id | When | Text |
|---|---|---|
| `cave_heating_dry_air` | From 08:00 to 21:00, somebody home; once in a dry spell, at least 14 days apart | `The air has been dry for days: Room A about 31 %, Room B about 33 %. When it is cold outside, air only briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, or laundry drying in the room, raises the humidity a little.` |

A room is not named while its mould risk is not `low` or not known, while "Mould risk" is told of it
or when today's "Airing" names it. The message is removed, from the interface and each phone, when a
named room is no longer dry, "Mould risk" or "Airing" tells of it, the home mode is `off`, a day was
not cold, the switch is turned off, `dry_air` or a named room leaves the file, the recipients change,
or after seven days.

**What helps, and how little.** Short airing with the window wide open in place of a window left
tilted, a degree less in the room, and laundry drying in a room that is named (the Umweltbundesamt
advises against that in humid rooms in the cold season, and to air when it dries in a closed one).
Each raises the humidity by a few points at most. Plants do little: a few grams of water an hour do
not show in a room. The system moistens nothing.

**The figures** (read on 23 December 2026): the Umweltbundesamt gives 30 to 60 % as the humidity of
a home ([Lüftungskonzeptionen](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/fb_anforderungen_an_lueftungskonzeptionen_in_wohngebaeuden_bf.pdf)).
No German authority sets a lower limit for a home; the default 35 % and the three days are this
system's own choice, and `below: 30` is the figure with a source. If the message comes too often, set
it. A sensor that reads low makes a room dry that is not: two sensors side by side for a day show it.

**The summer hints** (only with `summer_hints:` in `heating.yaml`; concept section 5.15) come from
`cave_heating` through the same script. They go to `summer_hints.recipients`, or to the one phone of
`input_text.cave_notify_service`. Each at most once a day:

| Notification id | When | Text |
|---|---|---|
| `cave_heating_summer_windows` | Evening, 18:00 to 22:30, after a warm day | `The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C) and Room B (25.2 °C). Open the windows to let the warmth out.` With `weather` set: `It is cooler outside (21.5 °C) than in …` |
| `cave_heating_summer_windows` | Evening, as above, while a cooling unit cools (in place of the one above) | `The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C). Switch the cooling off on the dashboard first, then open the windows. That saves electricity.` A cooled room is named from 22 °C. Not sent while the outdoor dew point is 16 °C or above, or a cooled room is not 2 K (`cooler_by`) warmer than outside. After a unit cooled that day, the dew point limit holds for the plain hint too |
| `cave_heating_summer_windows` | Morning, 06:30 to 12:00 (replaces the evening's) | `The outdoor sensor reads 24.6 °C, now warmer than in Room A (24.1 °C). Close the windows: Room A. Perhaps still open: Room B.` With `weather` set: `It is now warmer outside (24.6 °C) than in …` |
| `cave_heating_damp_<room>` | A marked room turns damp (at most once a week), or its window is open while it is | `Better not air Cellar for now: the air outside is damper (dew point 17.2 °C) than the air in it (13.1 °C). The dashboard shows when airing does no harm again.` |

A message that is no longer true is removed, from the interface and the phone: the evening hint
when it gets warmer outside than in the coolest room it named, or at once when a cooling unit
starts (not the one that says to switch the cooling off) or a storm, thunderstorm or rain warning
comes for the night (it is not sent again that evening), the morning hint when it is no
longer warmer outside than in the room it named (at the latest at midnight), a damp room's when
airing has done no harm for 15 minutes or its window is closed (at the latest, a window's at the
end of its day, the other after 7 days). The "Mould risk" and "High humidity" messages of a marked
room always say to air briefly only while the dashboard shows that airing does no harm.

**Where to hang the outdoor sensor:** on the north side, in the shade, in free air. A sensor in the
sun reads several degrees high; in its graph a sunny hour shows as a sharp rise that a shaded one
does not have. **If your sensor gets any sun, set `summer_hints.weather`**, so that both sources
must agree; without it you are told to close the windows while it is still cool outside.

**A home with FRITZ! thermostats only** gets from this list: **Low battery**, from each
thermostat's `sensor.<name>_battery`, its level in percent (the FRITZ!SmartHome integration also
has a low-battery flag, `binary_sensor.<name>_battery`, but Home Assistant creates it disabled, so
it plays no part unless you enable it); **Device unavailable**, for a thermostat the FRITZ!Box has
lost for an hour, which also turns its room's problem sensor on and so gives **Heating problem**
after ten minutes; and **Heating problem** for anything else the controller reports. Without
FRITZ!Smart Control devices it never gets **Window left open** (no room has a contact, so no window
pause starts) nor **High humidity** (no room has a humidity sensor). A FRITZ!Smart Control 350
under a room's `windows:` brings **Window left open**, and a FRITZ!Smart Control 440 as its
`humidity_sensor` brings **High humidity**, or with `mould:` the mould guard (above), as their
Zigbee counterparts do; both also report a
**Low battery** from `sensor.<name>_battery`, and **Device unavailable** after an hour out of reach
(a 350 that is unavailable while its window is closed turns no problem sensor on). With
`window_reminder:` such a home gets **the window reminder** (above) instead of **Window left open**
for every room with a contact: a Shelly BLU Door/Window over Bluetooth
([the Bluetooth sensors](bluetooth-sensors.md)) or a 350 under the room's `windows:`, and through
`other_rooms` for a room without a thermostat. The thermostat's own window detection notifies
nothing, unless `window_reminder` has `detection: true`, which gives a room without a contact one
reminder that asks whether its window is still open. With `guess: true` a room with a FRITZ!Smart
Control 440 as its room sensor (or a Bluetooth one) and no contact gets the guess's notification
(above) instead of the detection's reminder. A restart of
the FRITZ!Box makes every thermostat unavailable for its length, and longer: if the box refuses
connections while it restarts, or does not accept them in time, Home Assistant connects again by
itself within up to ten minutes after it is back; if it accepts them and answers with errors, or
not at all, Home Assistant gives FRITZ!SmartHome up until it is reloaded (which of the two a real box does is not confirmed; [point 1.8 of the hardware
acceptance](hardware-acceptance.md#18-the-fritzbox-restarting) says how to reload it). Either way
that is **Heating problem** for every room after ten minutes, and **Device unavailable** for every
thermostat after an hour; both end by themselves once the thermostats are back. The tests in `tests/fritz_home/test_notifications.py` run the package on such a home, and those
at the end of `tests/fritz_home/test_sensors.py` on such a home with a 440 and 350s.

**Changing the limits.** Under **Settings, Devices & services, Helpers** there is one helper per
number, named `Notify: ...`, with the default in its name. Type a number to change it; leave it
empty to use the default. The helpers have no `initial` value, so what you enter survives
restarts and updates, and the package itself, which every update replaces, is never edited. The
defaults are the first block of `homeassistant/packages/cave_notifications.yaml`.

| Helper | Default | Meaning |
|---|---|---|
| `input_text.cave_notify_battery_below` | 20 | Battery at or below this percentage notifies |
| `input_text.cave_notify_battery_clear_above` | 30 | A battery notification ends at or above this |
| `input_text.cave_notify_unavailable_minutes` | 60 | Minutes before an unavailable device notifies |
| `input_text.cave_notify_window_open_minutes` | 30 | Minutes of window pause before it notifies |
| `input_text.cave_notify_humidity_above` | 70 | Humidity above this percentage notifies |
| `input_text.cave_notify_humidity_clear_below` | 65 | A humidity notification ends below this |
| `input_text.cave_notify_problem_minutes` | 10 | Minutes of room problem before it notifies |
| `input_text.cave_notify_summary_at` | empty: at once | The time, `HH:MM` from 06:00 to 21:59, at which what can wait comes; see "One daily summary" |

**Many at once.** When more than three new entries of one kind appear in the same minute, which
is what a Zigbee coordinator going offline looks like, the phone gets one summary
("12 new: ...") and the UI still gets one notification per entry. Recoveries are never sent to
the phone.

**Restarts.** Home Assistant keeps persistent notifications in memory only, so every restart,
and with it every nightly update, empties the bell. What happens next:

- The sensors remember what they had reported. When Home Assistant has started, the
  notifications of everything that is still reported are created again, in the UI only: the
  phone is not told a second time. This includes a notification you had dismissed: the bell
  shows everything that still holds after every restart, and so after every nightly update,
  until the condition ends. Dismissals are not remembered across a restart.
- An entry that was reported stays while its entity is `unknown` or `unavailable`, which every
  Zigbee device is for a minute or two after a start, and a window pause or a room problem that
  was reported stays while its sensor is on, however young its state looks after the restart.
  So a problem that goes on is not announced again because the restart made it look new.
- A condition that ended while Home Assistant was down is dismissed at the first check. A new
  condition is announced as usual, with the full time limit counted from the start; a condition
  that began while Home Assistant was down is pushed once.
- After a restart, a device that was silent before the restart counts its hour from the start
  again if it was not reported before.
- All of this holds wherever in its minute the start lands. The minute is counted by the
  automation "Cave: notify about what needs attention" itself, which fires the event
  `cave_attention_check` that the sensors check on, and their check at the start runs only
  while that automation is on, so the sensors are never checked while it is not listening to
  them (issue #31). If that automation is off across a restart, see "Entities of the package".

**Reloading.** Reloading the template entities (Developer tools, YAML) removes and adds the five
sensors. That is treated like a start: what they list is shown, nothing is dismissed and nothing
is sent to the phone.

### A weak radiator

With `radiator_check:` in `heating.yaml` (concept section 5.16) the maintenance view has a line per
room: `learning`, `ok`, `slow` or `unclear`. A `slow` room also shows on its page, with a button.
The message says how many times as long as usual the room took.

**What to do.** Feel the radiator while it heats.

- Cold at the top: there is air in it. Bleed it.
- Cold all over: the valve is stuck or turned off. Check the valve and the thermostat's fit. If
  that does not help, tell the building's management.
- Hot: something covers it (a curtain, a sofa), or cold air gets in (a window or a door).

Has the room changed for good, so that this is the new normal? Press **the button** on the room's
page. The comparison begins anew.

**"All rooms warm up more slowly"** points to the building's heating. **"Nothing has warmed up"**
means the heating may be off: feel a radiator, and if it is cold, tell the building's management.

**`unclear`** means that the room's comparable warm-ups differ too much among themselves to say
what is usual. Nothing is told then.

**What it cannot know.** No device measures the radiator, so it misses some weak ones and can be
wrong about others.

- A window left open that no contact reports, or a door that is now left open, looks like a weak
  radiator.
- A room without a sensor of its own is judged by the thermostat's reading. That shows a cold
  radiator, not a covered one.
- A radiator that was weak from the beginning counts as normal, and so does one that weakens very
  slowly.
- A radiator at half its power in a room that warms up quickly (about half an hour) is often not
  told, and so is a building whose heating gives half its heat to such rooms. `slower: 1.5` in
  `heating.yaml` finds such a radiator sooner. It also needs less to call a healthy room slow, so
  set it only after a few weeks in which the factors of your rooms stayed near 1.
- After the building's message a single room is held for four weeks, so a radiator that really is
  weak may be told late. A radiator that hardly warms at all is told anyway, but not while the
  building is still weak. The hold only postpones: if the building stays weak, a single room can
  be told after four weeks. A room's message can also come before the building's, or alone, when
  the building's heating is the cause.
- A room's first weeks, and a first cold spell, are not judged.

| Notification id | When |
|---|---|
| `cave_heating_radiator_<room id>` | A room became `slow`; again after four weeks if it still is. No sooner than four weeks after the last one, and not in the four weeks after the building's, unless the radiator hardly ever warms. Removed when it is `ok` or the button is pressed, also after a restart, from the phones named at that moment (`recipients`, or else the helper's); a phone no longer named keeps it. For a room with the id `building` or `no_heat` the id is `cave_heating_radiator__<room id>`. |
| `cave_heating_radiator_building` | Three days within seven on which most rooms were slow. Removed when the last seven days hold judged mornings and none of them was such a day. |
| `cave_heating_radiator_no_heat` | Nothing has warmed up two hours after several rooms began. |

### When a battery will be low

Optional: a home without `cave/batteries.yaml` has nothing of this. The file, in the state
directory (`/var/lib/cave/homeassistant/cave/batteries.yaml` on a server), then `./cave apply`:

```yaml
version: 1
time: "10:00"        # optional: when the message goes out, 08:00 to 20:00
ahead_weeks: 3       # optional: 1 to 8
types:               # optional: what to buy; the entity ID of the battery sensor
  - sensor: sensor.hallway_motion_battery
    type: CR2032
    count: 1
  - sensor: sensor.shed_door_battery
    type: AA
    count: 2
```

A type that is only a number goes in quotes: `type: "18650"`. The time may be written with or
without quotes. `version: 1` alone is enough. The
entity IDs are under Developer tools, States. Home Assistant knows no battery type, so without
`types` a battery is listed without one.

**What you get.** A card under "Batteries" on the maintenance view ("to buy: 2 x CR2032, 4 x
AA", and "about 3 weeks", "more than 2 months" or "not known yet" per battery), and once a day at
`time` a message when a battery will be low within `ahead_weeks`, each announced once per
battery. A new message replaces the one before and lists what is still to be done. "Low battery"
(below) stays exactly as it is.

**What it cannot do.** It reads the percentage a device reports, which is a rough guess of the
device itself:

- It starts with no history: the first forecast comes after four weeks at the earliest, and often
  much later, since it needs a fall of 10 points in at least two steps.
- A device that reports in steps of 25 % or only "low" or "ok" gets no forecast.
- A battery's voltage falls unevenly, mostly faster at the end. The weeks are a rough figure. Some
  cells, lithium ones above all, hold their level for months and then end within days: such a one is
  named only a few days ahead, or not at all, and "Low battery" is then the first word.
- Cold lowers the percentage. A spell that passes is not counted, a slow one over weeks looks like
  wear.
- A new battery is noticed when the level jumps (25 points, or 15 up to 95 %) and stays there a
  second day. A change that shows no such jump is not noticed: the message about that battery is
  then not repeated until one is.
- A rechargeable device looks like a new battery at every charge.
- A sensor that stops reporting is only noticed when Home Assistant marks it unavailable. Zigbee
  (battery devices after 25 hours), FRITZ! and most Bluetooth sensors become unavailable by
  themselves. Bluetooth buttons, window contacts and motion sensors that sleep (BTHome's sleepy
  flag) keep their last value: it is read as a level that holds, and the forecast grows longer.
- A device that is replaced gets a new entity ID and starts with no history; a sensor renamed in
  Home Assistant keeps its history, but change its ID in `types` too.

The rules in numbers: concept section 6.1.

### Which devices are watched

**Device unavailable** never names the German weather service's device (the dashboard says since when there is
no news, and its name is your place). Otherwise it names only devices that matter to the home. Without any setting, that is
every device except a **network client of a router**: the FRITZ!Box Tools integration adds each
phone, PC, television or console the FRITZ!Box has seen as a device of its own (model "FRITZ!Box
Tracked device", under the FRITZ!Box), with its device tracker and its switch for internet
access. When a guest leaves, or the box forgets a device, those become unavailable; that is no
news. The package recognises such a device by what Home Assistant knows of it, whichever router
integration added it: no identifiers of an integration, a MAC address, nothing but device trackers,
switches and buttons, and linked to the router or with a tracker of its own. Everything else is
watched as before: the thermostats, sensors and contacts, the FRITZ!Box itself, the Zigbee
coordinator, the Shelly, the air conditioner, the lamps' plugs, and the devices of any other
integration. A lamp's plug without power or Wi-Fi is unavailable in Home Assistant, and
**Device unavailable** names it after the helper's time (concept section 18.4). The lamps' remote
is watched too, but **Device unavailable** never names it: its buttons' event entities never become
unavailable, and the message needs every entity of a device to be. Only its battery tells of a
remote that is gone (**Low battery** at 20 %).

A network client is still watched while one of its device trackers is one the home relies on:

- a tracker of a **person** (Settings, People, a person, "Track device");
- a tracker listed under `presence` in `heating.yaml`, which the heating shows in the attribute
  `presence` of `binary_sensor.cave_home_occupied`;
- a tracker of the garage door's `phones` or its `arrival.entity` in `garage.yaml`, which the
  door shows in the attributes `phones` and `arrival_entity` of `cover.cave_garage_door`.

So when the FRITZ!Box forgets your phone, which stops presence from working, you hear of it as
before. While the heating or the garage door is not loaded (its entity unavailable), a network
client keeps a notification it already has and gets no new one, until it is back.

**Deciding yourself, with labels.** Home Assistant's labels on a device override the rule. Create
them once, on any device: Settings, Devices & services, Devices, open the device, the pencil at the
top, **Labels**, type the name and choose "Add" to create it; the next device picks it from the
list.

| Label | Effect |
|---|---|
| `Cave ignore` | The device never raises **Device unavailable** or **Low battery**: a device you unplugged for the summer, a guest's phone you once added to a person, a lamp's plug added to Home Assistant before it is in use ([lamps.md](lamps.md#3-add-the-plug-to-home-assistant); take the label off once it is) |
| `Cave watch` | The device is always watched, also a network client (your PC, which should be on) or a phone with the Home Assistant app whose battery you want to hear of (a tablet on the wall). It wins over `Cave ignore` |

The name is matched in any case and spacing (`cave watch`, `Cave Watch`); `cave: ignore` works too,
because Home Assistant gives it the same ID, `cave_ignore`, and a label you rename later keeps
its ID and keeps working. Labels are stored by Home Assistant, not in a file, so updates keep
them. A change takes effect at the next minute's check: a notification of a device that no longer
counts is dismissed, and nothing is sent to the phone.

**The maintenance view** still lists every unavailable device, the ones above included, so that
you can see everything Home Assistant has lost; the start view's banner shows what the
notifications report.

### The system's own update

Not on the dashboard, but under **Settings › Updates**: the entry `cave_system`
(`update.cave_system`, integration `cave_update`) shows the installed release against the one the
server would install now, with the titles of the pull requests in between as its release notes.
**Install**, for administrators only, starts the same update as `sudo ./cave update`, with its
checks, snapshot and rollback (concept section 4.6). **Check for updates**, in the menu of
Settings or of Settings › Updates, asks the server to look for a new release now; so does the
button `button.cave_system_check_for_updates`, which any user may press and which can be put on a
dashboard. [operations.md](operations.md#the-install-button-in-home-assistant) says what each does
on the server, what it refuses and why; `custom_components/cave_update/README.md` lists the
entities and their attributes.

What the update notifies goes through `script.cave_notify` with the title `cave update`, as the
nightly update's messages do, and so also to the phone when a notify service is set:

* **Every outcome of an Install pressed in Home Assistant**, because someone pressed and waits:
  `Installed v…`; `Not updated: Home Assistant asked for v…, but …` (it is installed already, it
  failed before and is skipped, or a newer release has appeared since the button was shown);
  `Not updated: … held the lock for 30 minutes`; and a rollback, which the server also sends as an
  alert.
* **The Install button not set up**: `The Install button in Home Assistant is not set up: …` with
  the command that sets it up, once per installed release. Settings › Repairs shows the same as a
  repair, which goes away by itself once the server is provisioned.
* **A check notifies nothing.** The entry's summary says what it found ("Checked at …"), or that
  the server was busy, the check failed or it was interrupted.
* **A request cut off** by a kill or a power cut notifies nothing either: the entry's summary says
  `Install of v… at … was interrupted` once the server's recovery has run, and Install can be
  pressed again.

An Install or a check that Home Assistant or the server refuses at once is an error in the dialog
where it was pressed, not a notification: while an update runs or a request waits, within the
minute after a check, when nothing is newer, or when the button is not set up. An Install that the
server does not take within 60 seconds (150 more while the server runs a check) fails the same way,
with the message that names its path unit, and nothing is installed later.

### The reading reminder of the costs

With a cost configuration, `cave_costs` asks for the allocators' readings on the 1st of each
month at 09:00 (`reminder` in `costs.yaml` changes both), and on no other occasion (rule K11).
The requests with a text field do not go through `script.cave_notify`, because that script
carries no field for typing:

- When `input_text.cave_notify_service` names a companion app's notify action
  (`notify.mobile_app_<phone>`), the phone gets one notification per radiator, with a text field
  for the value and **Later**. Answers, refusals and the request for a reference-date value are
  described in [costs.md](costs.md#7-entering-readings).
- With a time for the daily summary as well ("One daily summary"), the month's requests are one
  message instead, which waits for that time: it names no allocator, and its button **Enter the
  value** opens the costs view. It is removed once every reading is in.
- A request that cannot be sent is tried again after 30 minutes, 2 hours and 6 hours (by day only).
  If it still fails, the persistent notification *Heating costs: readings due* lists the radiator.
- Otherwise one persistent notification, *Heating costs: readings due*, lists the radiators due
  and links to the costs view, and is dismissed when the readings are in.

The costs' problem sensor, `binary_sensor.cave_costs_problem`, is reported like a room's (*Heating
problem*, below), after the same delay: a held reading, readings that go down, a bill that differs
from the readings, a value answered on the phone that could not be recorded; for the cooling, an
hour of its counter held as implausible (for 31 days), a counter that cannot be counted, a price
entity that does not exist or is in another unit than EUR/kWh, and a costed room that the cooling
does not cool.

### Entities of the package

Besides `script.cave_notify`, `script.cave_notify_clear`, `input_text.cave_notify_service` and the
seven limit helpers above, the package creates the sensors `sensor.cave_attention_battery`,
`_unavailable`, `_windows`, `_humidity` and `_problems` (state: how many entries; attribute
`entries`: key to sentence; `sensor.cave_attention_humidity` also has `missing_since`, since when
each reported room has had no reading), and three automations: "Cave: notify about what needs
attention", which also fires the event `cave_attention_check` once a minute that the sensors check
on, "Cave: show reported notifications again after a restart" and "Cave: send a notification copy",
which listens for the events `cave_notify_copy` and, for a clear on the phone, `cave_notify_clear`.
The last one sends one copy after the other, those for the phone app through the action
`cave_push.send` of the integration `cave_push` ([above](#a-push-that-could-not-be-delivered)),
which is not meant to be called by hand. Up to 100 copies and clears wait for it, ten messages
at once for ten phones. What comes beyond that while a phone is slow is dropped, with the warning
"Maximum number of runs exceeded" in the log. The ten messages at once are an assumption. A long
queue costs time: a push may take up to 10 seconds, so while phones do not answer, a full queue
takes up to about 17 minutes (about 3 with room for 20). A late message is better than a lost one.

**Turning "Cave: notify about what needs attention" off** stops the checks as well, also the
one at a start. Meanwhile the bell keeps what it showed: nothing new appears, nothing that ended
is dismissed, and after a restart it shows what was reported before the restart, as after any
restart. At the first check after you turn it on again, within a minute, what began meanwhile
and still holds is announced and pushed as usual, and what ended is dismissed. So what still
needs attention is not missed, only delayed. A condition that came and went while the automation
was off is never announced, as it would not be had Home Assistant been down for that time.
"Cave: send a notification copy" is a separate automation: while it is off, or in the moment it
is reloaded, a copy to the phone is lost, and the notification in the bell is still created.

**What is recorded.** Every check is a run of "Cave: notify about what needs attention", once a
minute. Recorded, each run would add four rows to Home Assistant's database (two changes of the
automation's state, `automation_triggered` and `cave_attention_check`, 5,760 a day kept for 90 days)
and a logbook line. `homeassistant/configuration.yaml` leaves that automation and the event
`cave_attention_check` out of the recorder, so a minute in which nothing changes writes nothing.
What is still recorded: the history of the five `sensor.cave_attention_*` sensors (when an entry
appeared or went), `script.cave_notify`, and "Cave: send a notification copy", whose logbook line
"triggered by event cave_notify_copy" marks each copy, whether or not a phone is set. The automation
itself has no history and no logbook lines, so when it was turned off or on cannot be looked up
afterwards. Its traces (Settings, Automations, the automation, Traces) keep its last 120 runs, at
most two hours of checks (exactly two hours only when every minute ran), so the run that pushed can
be found there for at most two hours. For a push in the night, look in the morning at "Cave: send a
notification copy". It runs for every copy that `script.cave_notify` sends, an update's message
included, and also when no phone is set, so it keeps its last five runs of anything, not the last
five pushes. It holds the message. The 120 traces take about 700 kB, held in memory and written to
Home Assistant's storage when it stops.

### Testing it

`tests/packages/test_cave_notifications.py` loads the package into a Home Assistant test
instance, creates stand-in entities with the IDs of concept section 5.2, changes their states and
moves the clock, and asserts which notifications appear and which do not.
`tests/packages/test_restarts_and_limits.py` does the same across simulated restarts (entities
`unknown`, restored sensors, young `last_changed`, an empty UI), with thirty devices at once, and
with the helpers:

```sh
uv run pytest tests/packages
```

`tests/packages/test_real_integration.py` does the same with the real `cave_heating` on a small
`heating.yaml`: the window and problem notifications come from the integration's own
`binary_sensor.cave_<room>_window_open` and `_problem`, every `cave_*` entity of the generated
dashboard exists in the integration, and the maintenance card shows the real `messages` and
`thermostats` attributes. `tests/packages/test_relevant_devices.py` registers devices the way FRITZ!Box Tools and other integrations do and shows which are reported, the labels, the banner with the real `cave_heating`, and the start after the update that brought the rule. `tests/packages/test_window_reminder.py` shows **Window left open**
with `switch.cave_window_reminder` on, off, unavailable and missing, and once with the real
`cave_heating` and its reminder. The stack check of the pipeline's `e2e` job runs `./cave apply` with the real validator
and generator: the starter configuration, a valid file with a room, a well-formed invalid file,
and a held lock.
