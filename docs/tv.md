# The TV

The dashboard and the wall say whether the TV is on and what is playing, with play, pause, louder, quieter and off. "Good night" and "Everything off" switch it off, and so does [leaving](#6-off-when-everybody-leaves), where you set that up. While it is on, it can show for a moment that a machine is done, which bins go out, an open window, a severe weather warning and the parcels of the day. Nothing switches the TV on, except you (with [the TV in its room](#the-tv-in-its-room-and-on-the-floor-plan)) and the [music when coming home](#4-music-when-coming-home), which is off until you set it up and switch it on. A [lamp can follow a film](#5-a-lamp-follows-the-film): off while it plays, on at a pause; also off until you set it up. The rules are in [concept section 23](concept.md#23-the-tv).

A home without `cave/tv.yaml` has none of this.

## 1. Set up the TV in Home Assistant

Give the TV a fixed address in the router first. Then add these under Settings > Devices & services:

| Integration | What it gives | Needed |
|---|---|---|
| Android TV Remote (`androidtv_remote`) | on or off, the app in front, the keys. It asks for the code that the TV shows. | yes |
| Google Cast (`cast`) | the title, the app, `playing` or `paused` | no |
| Android TV notifications (`nfandroidtv`) | messages on the TV; asks for the TV's address | no |

The TV's own app for messages, "Notifications for Android TV", comes from the TV's app store. It needs two permissions there, "Notification access" and "Display over other apps", and perhaps a restart of the TV.

## 2. Write `cave/tv.yaml`

```yaml
version: 1
name: Living room TV
room: living_room                        # optional: the room of heating.yaml it stands in
tv: media_player.living_room_tv          # from Android TV Remote
cast: media_player.living_room_cast      # optional, from Google Cast
notify: notify.living_room_tv            # optional, from Android TV notifications
receiver: false                          # optional: true if the sound goes through another device
off_when_leaving: false                  # optional: true switches it off when everybody leaves
```

Both `media_player` entities often have the same name. Open each entity and look at its integration: `tv` is the one of Android TV Remote, `cast` the one of Google Cast. Then run `./cave apply`. It names every field that is wrong. No entity of `heating.yaml` is accepted, except that `leaving_note.also` may name the `tv` entity, and no `cave_...` entity.

Set `receiver: true` when the sound comes out of a receiver or soundbar that the TV cannot turn up or down. Then "louder" and "quieter" are gone from the dashboards, because they would do nothing.

## 3. What you see

- **The dashboard and the wall:** the name of the TV and what is playing, or the app in front, or "On" or "Off". "Not reachable. Switch it on with its own remote control." is the normal state after a switch-off when the TV leaves the network. It can also hide a TV that lost its Wi-Fi, and a lost pairing. If a reconnect ends in a TLS error, Home Assistant stops and asks for a new pairing under Settings.
- **Off:** "Switch off" on the card, "Everything off" or "Good night". Only a TV that is `on` is switched off. If it still says `on` afterwards, the off is sent once more, up to 20 seconds later; a TV switched on again in those seconds, after it was off for a moment, may be switched off once more. There is no power key on the card and no tap on the tile: on and off are one key of the TV, so pressing twice can switch it on again.
- **Messages:** top right, for about 20 seconds, only while the TV is on. A message that arrives while the TV is off is not shown later. The phones get theirs as before.
- **Parcels:** once a day per parcel list, between 07:00 and 22:00, when the TV has been on for 30 seconds: "2 parcels today: DHL · Hermes 14:00–16:00". It needs [`parcels.yaml`](parcels.md). Never a shop or a product.

### The TV in its room and on the floor plan

Two optional lines, each on its own:

```yaml
# cave/tv.yaml
room: living_room             # a room of rooms in heating.yaml: a tile on that room's page
```

```yaml
# cave/plan.yaml, under one floor, beside lamps
    tv: {at: [300, 80]}       # a symbol on every form of the floor plan
```

Then run `./cave apply`. The TV shows on or off in words or by its icon, and is lit while on. A tap switches it, without a question, as a lamp. "Switch on" also appears on the start view and the wall while the TV is off. While the TV cannot be reached, a tap says "The TV cannot be reached. Switch it on with its remote." On the room's page there is then only that sentence.

- **Try on your TV first.** Switching on works only if the TV stays reachable when off: see [the TV's settings](#4-music-when-coming-home). Switch it off, wait a minute, then look at the tile. If it says it cannot be reached, only the TV's own remote can switch it on.
- **Once.** On and off are one key, so for 20 seconds after "Switch on" a second tap does nothing. Just after "Switch off" the switch-on waits until the off is finished, up to about half a minute.
- **A release from before this** refuses a `tv.yaml` with `room` and a `plan.yaml` with `tv`. Take the lines out and run `./cave apply` before you install one by hand.

## 4. Music when coming home

Optional. When the home was empty and somebody comes home within the hours you set, the TV goes on and plays one long video, or a playlist, on YouTube.

```yaml
cast: media_player.living_room_cast      # needed for it
welcome:
  video: "example-id_"                   # the 11 characters that name the video, in quotes
  from: "17:00"                          # from 12:00 to 22:00
  until: "21:00"
  volume: 25                             # percent; not with receiver: true
  minutes: 120                           # optional, 15 to 360, default 120
```

`video` is the part after `watch?v=` in the video's address, never the whole address. It needs `presence` in `heating.yaml`. Run `./cave apply`, then switch on "Music when coming home" on "More". The switch is off the first time and stays as you leave it.

**A playlist instead of one video.** Then each time another song may come first:

```yaml
welcome:
  playlist: "example-playlist_"          # the part after list= in the playlist's address
  starts: ["example-id_", "example-2__", "example-3__"]   # 1 to 50 videos of that playlist
  from: "17:00"
  until: "21:00"
  volume: 25
```

The playlist must be public or unlisted. Leave out `video` and `minutes`. Each time one of `starts` is drawn at random and the list goes on from there; the system does not remember the last one, so the same song can come twice in a row.

**Read this before you switch it on.**

- **How loud.** With `receiver: true` the music starts as loud as the receiver was last set, and this system can neither know nor change that. So turn it down before you leave, or do not use the option. A TV that makes the sound itself gets `volume`.
- **The first seconds.** A TV that was switched off while YouTube played wakes in YouTube, and YouTube goes on with the last video by itself. So for a few seconds you hear what was watched last, at the receiver's or the TV's level, until the music starts. With `volume` the level is set as soon as the TV answers, not only before the music.
- **What Google sees.** The TV opens YouTube with the account on it. So Google learns when the music starts, which is when somebody comes home. The server itself asks nothing of the internet for this.
- **A playlist has no end by time.** Its title changes with every song, so the system cannot tell its music from what somebody chose. It plays until somebody switches it off, everybody leaves, or the TV stops by itself. When everybody leaves, it is switched off only if YouTube stayed in front since the music started. After a day the system stops watching for that.
- **Choose a video that is long enough,** longer than `minutes`. When it ends, YouTube goes on with another one, and that one is somebody's choice to the system: it is not switched off by time, and when the home is empty only with [`off_when_leaving`](#6-off-when-everybody-leaves).

**The TV's settings.** Switch on "Networked standby", "Quick Start" and "Screenless Service", then switch the TV off completely once (unplug it). Test it: leave it off for a night, then switch it on from Home Assistant.

**What it does.** It switches the TV on once, with the same key as "off", so never twice. It waits 5 seconds after the TV reports on, and if somebody uses the TV in that time it leaves it alone. An app you open in the first 2 seconds after the TV is on is not noticed, and the music starts over it. It sets the level, checks it, and only then sends the link. If the level cannot be set, the TV is switched off again. So with `volume`, turning the volume up by hand in the first seconds switches the TV off.

If you switch "Music when coming home" off, or run an `apply` that changes it, within the first seconds of a start, the start breaks off and the TV stays on. Nothing switches it off then.

**It ends** with "Switch off", a pause, "Good night", "Everything off" or the TV's own remote control, and on its own when the home becomes away or, with one video, after `minutes`. With one video it switches off only while the music it started is still what plays; for a playlist see above. With [`off_when_leaving`](#6-off-when-everybody-leaves) the TV goes off when everybody leaves, whatever plays.

**How it knows its music.** By the title that `cast` shows. It takes the first title after the link that differs from the one before, or the one that stands 15 seconds after the link, and the same title has to stand after a minute. If another one stands then, the system switches nothing off, and the music does not end by itself. It errs towards leaving the TV on: when the music shows later than 15 seconds, or an advert stands at one of these moments, the music does not end by itself. One case it cannot tell: you choose something else within 15 seconds after the link. It may take that for the music and switch it off later. With a playlist no title is compared: the system knows only that YouTube stayed in front. A video you pick inside YouTube looks like the next song, and is switched off when everybody leaves. Another app in front it can tell. A restart of Home Assistant, or an `apply` that changes it, leaves the music running.

**When it starts nothing.** All of this must be true:

- the switch is on, the time is between `from` and `until`, and the TV is off;
- somebody is seen (a `presence` entity says home, and every one of them can be read);
- the home was empty for an hour, the home mode is `auto` or `off`, and no holiday is on;
- no lamp that goes off when you leave has been on for more than 15 minutes (in a holiday's warm-up, lamps with the lived-in look do not count), no guest switch is on (a room's `schedule` helper, or the helper of [guest mode](phone-and-remote.md#6-guests), so switching guest mode on starts no music), "Good night" was not pressed since 12:00, and no "off" button in the last minute;
- it has not run today. Once a day.

**What coming home cannot tell.** A phone on the list that was off or out of the Wi-Fi for more than an hour and a half, while its owner sat at home without a lamp on, looks like an arrival. List the phone of everybody who lives there, so that nobody is at home without being seen. After "Leaving now" the home stays away until "Back home", so no music comes then.

**Try it.** "Run actions" in the automation's menu (Settings > Automations, "Cave: TV music when coming home") skips the conditions and starts it at once, also while somebody watches, so use it only when nobody does. The switch must be on; with it off the TV goes on and nothing plays. That counts as the day's one start.

**Going back to an older release.** A release from before this step refuses a `tv.yaml` with `receiver` or `welcome`, by name, and changes nothing. Take them out and run `./cave apply` before you install an older release by hand. An update that fails and goes back needs none of this.

## 5. A lamp follows the film

Optional. A lamp goes off when a film starts on the TV, and on again when you pause it or it ends.

**This has not been seen on a real TV yet.** It is built on what Home Assistant's Google Cast says, `playing` and `paused`. Whether your apps say so is for you to find out before you rely on it.

```yaml
# cave/tv.yaml
cast: media_player.living_room_cast      # needed for it
film_lamp:
  lamp: reading_lamp                     # the id of a lamp in cave/lamps.yaml
  apps: ["YouTube", "Prime Video"]       # the apps in which a film plays
```

The names of the apps must be exactly what `cast` calls them. Play something, open Developer tools > States in Home Assistant, and read `app_name` of the `cast` entity. Netflix does not work well: Home Assistant shows it as `playing` whenever it is open, menus included, so the lamp probably goes off when you open it and stays off at a pause. It needs `lamps.yaml`. Run `./cave apply`; taking `film_lamp` out and applying again switches it off.

**What it does.** When `cast` starts `playing` in one of the apps while the TV and the lamp are on, the lamp goes off. Then:

| What comes first | The lamp |
|---|---|
| Paused, stopped or off for 3 seconds, or the TV goes off | On again, if somebody is home |
| You switch the lamp (or something else does); "Good night" or "Everything off"; everybody leaves, "Leaving now" or a holiday; the lamp's `off_at` at dusk | Left as it is |
| The TV or `cast` cannot be reached for 3 seconds; 5 hours | Stays off |

A lamp that was off when the film began is never switched on. A restart of Home Assistant, or an `apply` that changes it, leaves the lamp off. A short pause, buffering and the next video of a list change nothing. The [music when coming home](#4-music-when-coming-home) is no film for two minutes after it starts. After that, the next song of its playlist can look like the start of a film: if YouTube is among the apps, the lamp can go off then and stay off while the music plays. So leave YouTube out if you use a playlist there. If the dusk rule switches the lamp on during a film, it stays on for that film. A film that starts just as `cast` comes back from being unreachable is not noticed, and the lamp stays on.

**Check it on your TV.** For each app you named, play one film with a pause: does the lamp go off when it starts, on at the pause, off when it goes on, and on at the end? If an app's lamp stays on, look at `app_name` and at the state of the `cast` entity while it plays and while it is paused: an app that never says `paused` cannot bring the lamp back at a pause.

**Going back to an older release.** A release from before this refuses a `tv.yaml` with `film_lamp`, by name, and changes nothing. Take it out and run `./cave apply` before you install an older release by hand.

## 6. Off when everybody leaves

Optional. The TV is switched off when the home becomes away.

```yaml
# cave/tv.yaml
off_when_leaving: true
```

Run `./cave apply`. Taking the line out, or `false`, and applying again switches it off.

**When.** At the moments at which the [lamps](lamps.md) go off:

- the last phone has been gone for the away delay, so not at the moment you shut the door;
- the home mode changes to `away`, by "Leaving now" for instance;
- a holiday begins.

**What it does.** It presses "Switch off", once at each of these moments, and nothing else, so the rules of [section 3](#3-what-you-see) hold: only a TV that is `on` is switched off. A TV that is off or cannot be reached is left alone, also when it comes back later. A phone that drops out, a restart of Home Assistant and an `apply` switch nothing off. While [guest mode](phone-and-remote.md#6-guests) is on the home does not become away, so the TV stays.

**Each moment counts on its own.** After "Leaving now", the phones going for the away delay is another one, and so is a holiday that begins while you are away. It switches off a TV that somebody has switched on again by then.

**What it cannot know.** Somebody without a listed phone is not seen: the TV goes off while they watch. Switch guest mode on, or list their phone. "Leaving now" and the start of a holiday switch it off even while somebody is still there. To go on watching, use "Switch on", or wait half a minute before you take the TV's remote control: in the first 20 seconds the system takes a TV that is on again for one that missed the key, and switches it off a second time.

The note at leaving can still name the TV if it is in `leaving_note.also`, when it comes before the away delay has run. It is removed once nothing it names holds any more.

**If you made an automation by hand that does this,** switch it off first, under Settings > Automations. Delete it when you have seen the TV go off by itself.

**Going back to an older release.** A release from before this refuses a `tv.yaml` with `off_when_leaving`, by name, and changes nothing. Take the line out and run `./cave apply` before you install an older release by hand.

## Who can write on the screen

The app for messages has no password, and its traffic is not encrypted. Everybody on your home network can write on the screen and read what is sent. So a message on the TV does not prove that it comes from this system. Put guests into the router's guest Wi-Fi. If the TV gets a new address, the messages stop without a word except in the log, while the tile goes on: enter the new address with "Reconfigure" on the integration's page. Another device at the old address would get the messages.

## Good to know

- Never list the TV under `presence` in `heating.yaml`, even if the router knows it as a device.
- "Device unavailable" leaves out every device with an entity of Android TV Remote, Google Cast or Android TV notifications, so it says nothing about any Cast speaker either. Give a device the label "Cave watch" to be told about it.
- The recorder keeps no history of any media player, remote or `notify` entity, none of the parcels' helper, none of the parcels' automation and none of the music's and the film lamp's automations, which also keep no trace. The lamp's own states are recorded as every lamp's.
- The music's calls leave a record, as every action of the home does: the `call_service` rows hold the link with the video, and when it was sent, for as long as the database keeps history.
- A message that is shown leaves the record of its call, as every action of the home does. So after a parcel message the database holds the carrier and the time window in its `call_service` rows, for as long as it keeps history (90 days). To keep them out you would have to leave out the event type `call_service` for the whole home; the logbook then no longer says what an action was triggered by. That is your choice; the system does not do it.
- If a message cannot be sent, Home Assistant's log can hold the TV's address on your home network. Look before you share a log.
- If you made an automation by hand that announces the dryer on the TV, switch it off, wait for a machine to finish with the TV on, and delete it only when the new message was there. Otherwise the message comes twice.
