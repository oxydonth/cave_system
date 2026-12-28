# Official weather warnings

Before severe weather, one message says what comes, when, and which window to close. The dashboard shows every
warning of the German weather service (DWD) for your municipality (concept section 22). A home without
`cave/dwd.yaml` has none of this.

It does not replace a warning app. A warning arrives up to 15 minutes late, and the phone's silent mode still holds.
If the phone's push service cannot be reached at that moment, the message is sent again for about 51 minutes and then
given up ([A push that could not be delivered](dashboard-and-notifications.md#a-push-that-could-not-be-delivered), for the
Home Assistant app); the dashboard shows the warning.

## Set it up

1. In Home Assistant, under **Settings → Devices & services**, add **Deutscher Wetterdienst (DWD) Weather
   Warnings**. Enter the **warn cell ID** of your municipality, a number of nine digits (an invented example:
   `899999999`). Do not choose a device tracker: it would send the phone's exact position. Every 15 minutes the DWD
   learns the ID and your public IP address.
2. The entry, its device and its two sensors are named after your place. Give them names without it: rename the
   entry and the device, for example to "DWD", and the two entities to `sensor.dwd_current` and
   `sensor.dwd_advance`.
3. Write `cave/dwd.yaml` in the state directory:

```yaml
version: 1
# Optional: without it, the one phone of the helper "Notify: notify action".
recipients:
  - notify.mobile_app_pixel_8
  - notify.mobile_app_sm_a556b
```

4. Run `./cave apply`.
5. Try it, with a window open: under **Developer tools → Actions** run `cave_dwd.test` with `kind: storm`.

| Field | Meaning |
|---|---|
| `version` | Required, `1`. |
| `recipients` | Optional: up to 10 notify actions, as the airing reminder's. |
| `pollen` | Optional: the pollen forecast ("Pollen" below). |

**Never share the DWD integration's diagnostics download** or a screenshot of its entry: they name your
municipality. The system itself puts no municipality into its files, logs, messages or repair issues (the pollen
region, if you set one, is in `dwd.yaml`; see "Pollen" below). The DWD's own text on
the dashboard may name an area.

## What you get

- **A message** before severe weather, 6 hours ahead, with the kind, the level, the times and one hint. Before a
  storm, a thunderstorm or heavy rain the hint names the open windows.
- **On the start view and on the wall** one line per kind, for advance information, level 2 and above, and level 1
  of slippery ice and heat.
- **On "More"** every warning with the DWD's text (German) and "Source: Deutscher Wetterdienst".
- `sensor.cave_weather_warnings`: the highest level of the firm warnings in force or ahead, 0 for none.
- **No advice to open windows against a warning** of storm, thunderstorm or rain, advance information included.
  While one is in force, "Airing" is not newly sent (any level), nor, for at most 24 hours, are "Mould risk" and
  "High humidity" (level 2 and above). The evening summer hint is not sent, and one already sent is removed, for a
  warning of any level in force or starting before 07:00.

| Kind | A message from level |
|---|---|
| Storm, thunderstorm, heavy rain, slippery ice | 2 |
| Severe frost | 2 |
| Heat | 1 |
| Snow, thaw, everything else (such as fog or UV) | 3 |

- One event, one message. A new one comes for a higher level. For level 3 and 4 also when the message no longer
  says enough: a further period (one that starts when the named one ends counts too) or an earlier start is told 6 hours after the last such message and one hour before
  it begins at the latest, a longer end 6 hours after it and when the named end is reached at the latest. From 22:00
  to 07:00 only if that time is at most 6 hours away. A warning whose end is moved on again and again is told each
  time the named end is reached.
- When level 3 is lowered to 2, the message keeps saying "severe weather" until it ends.
- A level 3 or 4 warning that was taken back, or had ended, and comes again is told again, an hour later or an hour
  before it begins. You may then get the same warning twice; that is meant.
- Each event has a message of its own, at most 5 per kind side by side. Warnings of one kind that lie at most 6 hours
  apart (heat and severe frost: 24 hours) are one event.
- From 22:00 to 07:00 only level 3 and 4 send. From 21:00 on, what would fall due in the night is sent early.
  Everything else waits until 07:00 and is sent if it has not ended.
- When a warning has ended or the DWD takes it back, its message disappears from the phone. No new message comes.
- A message of level 3 or 4 also asks for the TV.
- If the notification script is missing or fails for every recipient, the message is shown in Home Assistant's own
  notifications instead. A warning's is removed there when the warning ends, the pollen message's when its day is
  over. The message of `cave_dwd.test` is never removed: it stays until you dismiss it or Home Assistant restarts.
  A restart of Home Assistant removes each of them there; the dashboard still shows the warning. A warning of level
  3 or 4 is tried again after the next restart of Home Assistant or reload of the integration while it is in force; a
  lesser one, and the pollen message, is not sent to the phones later. One of level 3 or 4 that was being sent while
  Home Assistant stopped is sent again too, so it can come twice.
- Advance information sends nothing once a firm message of the same event was sent.

## Pollen

Optional: today's and tomorrow's pollen load of the German weather service on the dashboard, for the kinds you name
(concept section 22.7). It is a forecast for a large region, not a measurement at your window, and no medical advice.
It needs the weather warnings set up as above.

Add to `cave/dwd.yaml` and run `./cave apply`:

```yaml
version: 1
pollen:
  # An example: the first number that can be entered. The list is below.
  region: 11
  # An example too: the first two of the eight kinds.
  kinds: [hazel, alder]
```

| Field | Meaning |
|---|---|
| `pollen.region` | Required: the number of your region, or of your part of it (the list below). |
| `pollen.kinds` | Required: 1 to 8 of `hazel`, `alder`, `ash`, `birch`, `grasses`, `rye`, `mugwort`, `ragweed`. |
| `pollen.from_level` | From which level a day counts as high: 1, 1.5, 2, 2.5 (default, "medium to high") or 3. |
| `pollen.message` | `true`: one message in the morning of a high day. Default `false`. |

Try the message with **Developer tools → Actions**: `cave_dwd.test` with `kind: pollen`.

**What you get**

- **On the start view** today and tomorrow by kind, without the kinds at 0; nothing while all of yours are 0.
  "Not known" is said as such and is never "none".
- **On "More"** every kind of yours for both days, the date of the DWD's file, what is wrong with the service if
  something is, and "Source: Deutscher Wetterdienst" (CC BY 4.0).
- `sensor.cave_pollen`: today's highest level of your kinds, 0 to 3 in half steps.
- **On a high day** the messages "Airing" and the evening summer hint end with one line. Nothing is held back or
  moved.
- **With `message: true`** one message at 07:00 (or when first known, until 10:00), removed when the day is over. It
  names the level and no kind.

**What is told to whom.** The file is fetched once a day, after 11:00, the same from every home: the DWD learns your
public IP address, neither your region nor your kinds. The region stays in `cave/dwd.yaml` and its applied copy,
which `apply` makes readable for their owner only (mode 0600), and so in your backups. The kinds you chose may say
something about a person: no message names one, but they stand on the dashboard, which everybody with a login can
open, and from a wall tablet's buttons one gets to it. Home Assistant's own log at debug level writes every state,
the kinds among them.

**Going back to a release without pollen:** remove the `pollen` block and run `./cave apply` first. That release
refuses the whole file, and with it the warnings.

| Number | Region, or part of one |
|---|---|
| 11 | Schleswig-Holstein und Hamburg: Inseln und Marschen |
| 12 | Schleswig-Holstein und Hamburg: Geest |
| 20 | Mecklenburg-Vorpommern |
| 31 | Niedersachsen und Bremen: westliches Niedersachsen und Bremen |
| 32 | Niedersachsen und Bremen: östliches Niedersachsen |
| 41 | Nordrhein-Westfalen: Rheinisch-Westfälisches Tiefland |
| 42 | Nordrhein-Westfalen: Ostwestfalen |
| 43 | Nordrhein-Westfalen: Mittelgebirge |
| 50 | Brandenburg und Berlin |
| 61 | Sachsen-Anhalt: Tiefland |
| 62 | Sachsen-Anhalt: Harz |
| 71 | Thüringen: Tiefland |
| 72 | Thüringen: Mittelgebirge |
| 81 | Sachsen: Tiefland |
| 82 | Sachsen: Mittelgebirge |
| 91 | Hessen: Nordhessen und hessische Mittelgebirge |
| 92 | Hessen: Rhein-Main |
| 101 | Rheinland-Pfalz und Saarland: Rhein, Pfalz, Nahe und Mosel |
| 102 | Rheinland-Pfalz und Saarland: Mittelgebirge Rheinland-Pfalz |
| 103 | Rheinland-Pfalz und Saarland: Saarland |
| 111 | Baden-Württemberg: Oberrhein und unteres Neckartal |
| 112 | Baden-Württemberg: Hohenlohe, mittlerer Neckar, Oberschwaben |
| 113 | Baden-Württemberg: Mittelgebirge |
| 121 | Bayern: Allgäu, Oberbayern, Bayerischer Wald |
| 122 | Bayern: Donauniederungen |
| 123 | Bayern: nördlich der Donau, ohne Bayerischen Wald und Mainfranken |
| 124 | Bayern: Mainfranken |

## When the service cannot be reached

The dashboard keeps showing what it knows. After 3 hours without a newer answer the state is unknown, unless a known
firm warning still holds, and the dashboard says since when there is no news. It never says "no warnings" then: it
says "No warnings as of" the last time it knew. No message says so, and "Device unavailable" never names the DWD.

A warning without an end (coast, sea and lake warnings) stops Home Assistant's DWD integration from updating the
sensor that carries it. This shows as a service that cannot be reached, after 45 minutes at the latest. If it is
advance information, new warnings are still read and told, also after a restart or a short outage of the service, but
none is taken away until the endless one is gone. If it is a firm warning, new warnings are not seen.

If Home Assistant restarts, or the DWD integration is reloaded, while the endless warning is there, Home Assistant
drops the sensor that carries it (its log says "Error adding entity"). It does not come back by itself when the
warning is gone. With the advance sensor dropped, current warnings are still told, but the dashboard's state stays
unknown after a restart of Home Assistant, no advance information is read and no warning that is taken back
disappears. What to do, once the warning is gone: open Settings, Devices & services, the DWD Weather Warnings
integration, and choose Reload on its entry, or restart Home Assistant.

## Repair issues

| Issue | What to do |
|---|---|
| The DWD integration is not set up, or more than once | Keep exactly one entry. |
| The DWD entry has a device tracker or a name | Set it up again with the warn cell ID. |
| A DWD sensor is disabled | Enable it and its entry. |
| The DWD's device has no name of its own | Open the device and give it a name without your place, such as "DWD". |
| The DWD sensors have other names | Rename them to `sensor.dwd_current` and `sensor.dwd_advance`. They are read all the same. |

## Take it out

Remove `cave/dwd.yaml` and run `./cave apply`. The DWD's own integration stays; delete its entry if you want the
DWD to stop learning your warn cell ID.
