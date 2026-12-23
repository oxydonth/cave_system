# The TV

The dashboard and the wall say whether the TV is on and what is playing, with play, pause, louder, quieter and off. "Good night" and "Everything off" switch it off. While it is on, it can show for a moment that a machine is done, which bins go out, an open window, a severe weather warning and the parcels of the day. Nothing switches the TV on. The rules are in [concept section 23](concept.md#23-the-tv).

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
tv: media_player.living_room_tv          # from Android TV Remote
cast: media_player.living_room_cast      # optional, from Google Cast
notify: notify.living_room_tv            # optional, from Android TV notifications
```

Both `media_player` entities often have the same name. Open each entity and look at its integration: `tv` is the one of Android TV Remote, `cast` the one of Google Cast. Then run `./cave apply`. It names every field that is wrong. No entity of `heating.yaml` and no `cave_...` entity is accepted.

## 3. What you see

- **The dashboard and the wall:** the name of the TV and what is playing, or the app in front, or "On" or "Off". "Not reachable. Switch it on with its own remote control." is the normal state after a switch-off when the TV leaves the network. It can also hide a TV that lost its Wi-Fi, and a lost pairing. If a reconnect ends in a TLS error, Home Assistant stops and asks for a new pairing under Settings.
- **Off:** "Switch off" on the card, "Everything off" or "Good night". Only a TV that is `on` is switched off. If it still says `on` afterwards, the off is sent once more, up to 20 seconds later; a TV switched on again in those seconds, after it was off for a moment, may be switched off once more. There is no power key on the card and no tap on the tile: on and off are one key of the TV, so pressing twice can switch it on again.
- **Messages:** top right, for about 12 seconds, only while the TV is on. A message that arrives while the TV is off is not shown later. The phones get theirs as before.
- **Parcels:** once a day per parcel list, between 07:00 and 22:00, when the TV has been on for 30 seconds: "2 parcels today: DHL · Hermes 14:00–16:00". It needs [`parcels.yaml`](parcels.md). Never a shop or a product.

## Who can write on the screen

The app for messages has no password, and its traffic is not encrypted. Everybody on your home network can write on the screen and read what is sent. So a message on the TV does not prove that it comes from this system. Put guests into the router's guest Wi-Fi. If the TV gets a new address, the messages stop without a word except in the log, while the tile goes on: enter the new address with "Reconfigure" on the integration's page. Another device at the old address would get the messages.

## Good to know

- Never list the TV under `presence` in `heating.yaml`, even if the router knows it as a device.
- "Device unavailable" leaves out every device with an entity of Android TV Remote, Google Cast or Android TV notifications, so it says nothing about any Cast speaker either. Give a device the label "Cave watch" to be told about it.
- The recorder keeps no history of any media player, remote or `notify` entity, none of the parcels' helper and none of the parcels' automation.
- A message that is shown leaves the record of its call, as every action of the home does. So after a parcel message the database holds the carrier and the time window in its `call_service` rows, for as long as it keeps history (90 days). To keep them out you would have to leave out the event type `call_service` for the whole home; the logbook then no longer says what an action was triggered by. That is your choice; the system does not do it.
- If a message cannot be sent, Home Assistant's log can hold the TV's address on your home network. Look before you share a log.
- If you made an automation by hand that announces the dryer on the TV, switch it off, wait for a machine to finish with the TV on, and delete it only when the new message was there. Otherwise the message comes twice.
