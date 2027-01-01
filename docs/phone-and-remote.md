# Phone, presence and access from outside

This guide gets the Home Assistant app onto your phone, makes the heating set back when nobody is home, and lets you reach the system from outside without any cloud service. Do the parts in this order. It assumes the system already runs at home and you can open it in a browser on port 8123. If you have not installed it yet, read part 4.1 first: one FRITZ!Box setting is much easier to change before the install than after.

Menu paths are from the Home Assistant documentation as of November 2026 and from AVM's knowledge base articles of early 2025. Menus differ slightly between FRITZ!OS versions and phone systems; if a label differs, look for the closest one.

## 1. Install the app

The official Home Assistant app is free and open source. It needs iOS 16.4 or newer, or Android 6 or newer. Download it for your phone from the [companion app page](https://companion.home-assistant.io/) (App Store or Google Play).

1. Connect the phone to your home Wi-Fi.
2. Open the app and choose **Connect to my Home Assistant server**.
3. The app searches the network. If it finds your server, pick it. If not, tap **Enter address manually** and enter `http://<server address>:8123`, where the address is the server's IP address or name on your home network.
4. Log in with your Home Assistant account.
5. Name the phone. The field is filled in with the phone's own name; keep it or change it. Home Assistant builds the phone's entities and its notify action from this name (part 2).
6. Grant the permissions. Android: location "all the time" and "Nearby devices". iOS: "Allow While Using the App", then "Allow always". Allow notifications when asked.
7. If you entered an `http://` address, the app asks for a connection security level. What you choose decides whether the app works over the VPN of part 4:
   - **Android:** choose **Most secure** and confirm your home Wi-Fi. After part 4, also open **Settings**, **Companion app**, your server, **Home network** in the app and tick **VPN connected**.
   - **iPhone:** iOS recognises "home" only by the Wi-Fi name, so **Most secure** would show a block screen whenever you are not on your home Wi-Fi, also over the VPN. Choose **Less secure**. The app's unencrypted connection is then allowed on every network, so in part 4 you make sure that away from home it only ever goes through the VPN tunnel.

Away from home the app needs the VPN of part 4; until you set it up it works only on the home network.

**A phone or tablet is lost?** It stays signed in until you end its login: [when-a-secret-leaks.md](when-a-secret-leaks.md#a-phone-is-lost-or-stolen).

## 2. Notifications on the phone

The system sends every notification through one script, `script.cave_notify`. It always creates a notification inside Home Assistant. It also sends one to your phone when the helper `input_text.cave_notify_service` holds the name of the phone's notify action. The helper holds one name, so only one phone receives notifications; a second phone sees them only inside Home Assistant.

To find the name:

1. In Home Assistant, open **Developer tools**, **Actions**.
2. Type `notify.mobile_app` in the action field. The list shows one action per phone with the app installed, for example `notify.mobile_app_pixel_8`. Copy that name.

The name is `notify.mobile_app_` followed by the phone's device ID, which is the name from step 5 of part 1, pre-filled with the phone's own name (iOS: **Settings**, **General**, **About**; Android: **Settings**, **About phone**) with spaces and special characters replaced by underscores. The action exists only if you allowed notifications when you set up the app.

To enter it:

1. Open **Settings**, **Devices & services**, **Helpers**.
2. Search for `input_text.cave_notify_service` and open it. Enter the full name, for example `notify.mobile_app_pixel_8`, and save. What you enter stays across restarts and updates.
3. To test, run `script.cave_notify` from **Developer tools**, **Actions** with a `title` and a `message`. The phone should show it within seconds.
4. Hide the messages' texts on the locked phone: [what a locked phone shows](dashboard-and-notifications.md#what-a-locked-phone-shows). A second phone that gets messages needs it too.

Because the helper names the app's own notify action, some notifications arrive with buttons, on Android and on an iPhone alike: **Open dashboard** on a low battery, a device unavailable and a heating problem, and **Remind me in 15 min** and **Stop reminding** on the window reminder. A press travels from the app to Home Assistant as the app's own requests do, so away from home only while the VPN is connected (part 4). [Buttons on the phone](dashboard-and-notifications.md#buttons-on-the-phone) lists them all. Any other notify action in the helper, a notify group for example, gets the same notifications without buttons.

Notifications to a phone away from home pass through Apple's or Google's push service. If it is down, the notification still appears in Home Assistant, and the push is [sent again for a while](dashboard-and-notifications.md#a-push-that-could-not-be-delivered).

## 3. Presence: setting the heating back when nobody is home

Your FRITZ!Box knows which devices are on the Wi-Fi. The **FRITZ!Box Tools** integration in Home Assistant reads this locally and exposes each device as a device tracker, `home` while it is connected. The heating uses the trackers you list under `presence`.

### 3.1 Prepare the FRITZ!Box

Do this before `./cave bootstrap`, because the integration's setup needs it.

1. In the FRITZ!Box interface go to **Home Network**, **Network**, **Network settings**, then **Access Settings in the Home Network**, and switch on both **Permit access for apps** (TR-064) and **Transmit status information over UPnP**.
2. Create a separate user for Home Assistant: **System**, **FRITZ!Box Users**, **Users**, **Add User**. Give it both the **FRITZ!Box Settings** permission (FRITZ!Box Tools needs it) and the **Smart Home** permission (the FRITZ!SmartHome integration needs it; without it a FRITZ!Smart Thermo never appears). The two integrations share one login, the one in `.env` (`CAVE_FRITZ_USER`, `CAVE_FRITZ_PASSWORD`).

If you gave the credentials in `.env`, `./cave bootstrap` adds the integration. If the box refuses it, the bootstrap still sets up everything else and exits 0, and its last line says that presence from the FRITZ!Box is not set up and why; [install.md](install.md#the-fritzbox-user) says what to change for each reason. Then run `./cave bootstrap` again: it looks at FRITZ!Box Tools on every run. If you gave no credentials, add FRITZ!Box Tools yourself under **Settings**, **Devices & services**, **Add integration**, with the name `fritz.box` as its host rather than a number.

### 3.2 Keep the phone's Wi-Fi address fixed

The FRITZ!Box recognises a phone by its Wi-Fi hardware address (MAC). If the phone uses a changing "private" address for your home network, presence breaks. This is Home Assistant community advice, not documentation: for your home Wi-Fi only, on iOS set **Private Wi-Fi Address** to **Fixed** or off (Wi-Fi settings, the (i) next to the network); on Android choose **Privacy**, **Use device MAC** in the network's settings. Do this before the next step: a new address creates a new tracker.

### 3.3 Enable the phone's tracker

Your phone's tracker may have been created disabled; from Home Assistant 2026.11 every new network tracker is. To enable it:

1. Make sure the phone has been on the Wi-Fi so the FRITZ!Box has seen it.
2. Open **Settings**, **Devices & services**, **Entities**. Remove any filter that hides disabled entities, and search for `device_tracker`.
3. Open your phone's tracker, then its settings (the cog), and switch **Enabled** on. Wait for Home Assistant to reload it.
4. Note the entity ID, for example `device_tracker.max_phone`. Check that it shows `home`; turn the phone's Wi-Fi off and on to see it change (it can take a few minutes to show `not_home`).

If the tracker is already enabled, skip step 3.

### 3.4 Tell the heating

Edit `cave/heating.yaml` in the server's state directory (`/var/lib/cave/homeassistant/cave/heating.yaml` on a standard install). Add or change these two keys at the top level and leave the rest of the file as it is; do not replace the file:

```yaml
presence:
  - device_tracker.max_phone
  - device_tracker.anna_phone
away_delay: "00:30:00"
```

List the phones of everybody who lives there. Then run `./cave apply` in the repository on the server. It validates the file and, if it is valid, puts it into effect; if not, it shows the errors, names the room and field, and changes nothing, so fix the line it names and run it again. Someone counts as home if any listed tracker says so. With no `presence` entry, the heating treats the home as always occupied.

### 3.5 What the away delay does

When every listed phone is gone, nothing happens at once. Only after nobody has been home for the whole `away_delay` (30 minutes in the example) does the home count as empty and every room drop to the away temperature, except a room with `follows_away: false` in `heating.yaml`, such as a guest room, which keeps its schedule (also during a holiday). The moment a phone returns, the rooms go back to their schedule.

The delay is there because phones drop off the Wi-Fi when they sleep, and the FRITZ!Box then reports them as gone. The FRITZ!Box Tools integration has its own option, **consider home** (seconds before a disconnected device counts as not at home), under the integration's options; the two together decide how long a phone can be quiet. A phone that sleeps for ten minutes therefore does not set the heating back. A boost or an override you set by hand is not cancelled when presence turns to away, for the same reason.

**Coming home late to a building whose boiler rests at night.** Rooms that were set back all afternoon cannot warm up any more once the building's heating has gone down for the night. With

```yaml
heat_while_away: "17:00-22:00"
```

in `heating.yaml` the rooms follow their schedule in these hours although nobody is home, so they are warm when you come. Let the hours begin some four hours before the radiators turn cold in the evening, and end when they do. It costs the heat of these hours in an empty home. It does not apply when you have been away for longer than a day at their beginning (after leaving at 18:00 the next evening is still heated), when you pressed "Leaving now", or during a holiday.

If the tracker is unavailable or missing, the system assumes you are home.

While a guest stays, [guest mode](#6-guests) keeps the home from being set back when you leave.

## 4. Access from outside: the FRITZ!Box VPN

No port is opened to the internet and no cloud is involved. You connect the phone to your FRITZ!Box with its built-in WireGuard VPN, and the app then uses the same address as at home. The AVM articles this part follows are listed under Sources as archived copies, because the live AVM knowledge base needs JavaScript; labels on your box may differ slightly.

### 4.1 Preparation

**Check that your FRITZ!Box offers WireGuard.** Open **Internet**, **Permit Access**. If there is no tab **VPN (WireGuard)**, update FRITZ!OS; if it is still missing, your model does not support WireGuard (the cable models 6490 and 6590 are reported not to).

**Register with MyFRITZ!.** AVM states that the FRITZ!Box supports WireGuard only together with a MyFRITZ! or dynamic DNS address. If both are set up, the MyFRITZ! address is used.

1. Open **Internet**, **MyFRITZ! Account**.
2. Enter your email address and click **Apply**.
3. Open the email from MyFRITZ!Net and click **Register Your FRITZ!Box**. If no email arrives, look in the spam folder.

**Change the FRITZ!Box's address range, if needed. Do it before you install the system.** Both ends of the VPN must be in different IP networks. All FRITZ!Boxes ship with 192.168.178.x. If the phone is in a network that uses the same range (another FRITZ!Box, a friend's home), the VPN does not work. AVM's advice is to change your own range to another private one with subnet mask 255.255.255.0, for example 192.168.20.1:

1. Open **Home Network**, **Network**, the tab **Network Settings**.
2. In the section LAN Settings, click **Additional Settings**, then **IPv4 Settings**.
3. Enter the new address and subnet mask, click **Apply**, and confirm on the FRITZ!Box if asked.

On a cable box do not use 192.168.100.x: it is reserved for the provider.

Changing the range renumbers every device in the home. Before you install, do it first and then give the server and the coordinator fixed addresses. If the system is already running, find the new addresses in the FRITZ!Box under **Home Network**, **Network**, and update:

- the coordinator address in `.env` (`CAVE_Z2M_SERIAL_PORT=tcp://<address>:6638`); otherwise every Zigbee device is lost;
- `CAVE_FRITZ_HOST` in `.env`;
- the FRITZ!Box Tools and FRITZ!SmartHome integrations, under **Settings**, **Devices & services** (three-dot menu of the integration, **Reconfigure**, new host);
- the server address saved in the phone app, and any bookmark;
- then recreate the containers with `./cave up` so they read `.env` again.

### 4.2 Set it up

On the FRITZ!Box, in your browser:

1. Open **Internet**, **Permit Access** (German interface: **Internet**, **Freigaben**), and the tab **VPN (WireGuard)**.
2. Click **Add Connection** (**Verbindung hinzufügen**), then **Connect a single device** (**Einzelgerät verbinden**), then **Next**.
3. Enter a name for the connection, for example `Annas iPhone`, and click **Finish**.
4. If the FRITZ!Box asks you to confirm the procedure, confirm it on the box (press a button or confirm by phone), then click **OK**. Until you do, the page waits for you.

The box shows a QR code. Scan it before you close the page; if you closed it too early, delete the connection and create it again. Make one connection per phone.

On the phone:

1. Install the free **WireGuard** app.
2. Open it, tap the plus, and choose scanning a QR code. Scan the code. If you cannot scan it, the box also offers **Download Settings**, and the app can import that file. Name the tunnel and tap **Create Tunnel** or **Save**.
3. Tap the on/off switch of the tunnel. A VPN symbol appears in the status bar.
4. Open the Home Assistant app on mobile data. Then:
   - **Android:** if it shows a block screen, check that **VPN connected** is ticked under **Settings**, **Companion app**, your server, **Home network** (part 1, step 7).
   - **iPhone:** in the WireGuard app, edit the tunnel and switch on **On-Demand activation** for mobile data and for every Wi-Fi except your own, so that away from home the app's unencrypted connection goes only through the tunnel. If the Home Assistant app still does not connect, enter the same address as the **External URL** in the app (**Settings**, **Companion app**, your server). Whether iOS needs that with **Less secure** is not documented; try it only if it fails.

### 4.3 If your provider gives no public IPv4 (DS-Lite)

Many cable and fibre lines in Germany use DS-Lite: your FRITZ!Box has no public IPv4 address of its own, so nothing can reach it over IPv4. AVM states the VPN needs the FRITZ!Box to have an IPv4 or IPv6 address reachable from the internet, and the phone to be able to reach that address. On a DS-Lite line that means IPv6:

- the FRITZ!Box has a public IPv6 address (normally it does), and
- the phone has IPv6 on the network it is in. Mobile networks that moved from IPv4 to IPv6 work (AVM names Deutsche Telekom as an example). A Wi-Fi hotspot or company network that offers only IPv4 does not: from there the VPN cannot connect.

The MyFRITZ! address from 4.1 is what the phone connects to. To find out whether your line is DS-Lite, look at the connection type on the FRITZ!Box overview page.

### 4.4 Warm the rooms on the way home

You are coming home, perhaps earlier than planned, and the home is set back: nobody is there, the home mode is `away`, or you are on holiday. One tap warms it before you arrive:

1. Switch the VPN on (4.2). Without it the app does not reach your home.
2. Open the Home Assistant app. On the start view, under "Who is home", tap **On our way**. It does not ask. The same button is on the page "Dashboard" and on "Neon", among the buttons under the dial.
3. A sentence takes the button's place and says until when the rooms warm up. If the button is still there after a few seconds, the tap did not reach your home: check the VPN and tap again. A second tap does no harm.

Then:

- **Every room goes to its own comfort temperature at once,** also in a holiday that ends days later. A room with `follows_away: false` keeps its schedule, and a room whose window is open stays off. A flat that has cooled for days needs hours: tap when you set off, not when you are nearly there.
- **When the first of the phones listed under `presence` that were away is back on the Wi-Fi, it ends,** and the rooms follow their schedule. The holiday is over then, and `away` is `auto` again. If you come back only for an hour, set the holiday again before you leave.
- **If nobody arrives, it ends after six hours,** and everything is as before: away, or the holiday with its own end and warm-up. On a longer journey tap later, or tap again. That holds also when a phone was at home all the time: a telephone left there does not keep the home warm, and it does not count as your arrival when it loses the Wi-Fi for less than `away_delay` and comes back. If you are at home, or have only just left, in a holiday or with `away`, use **End holiday** or **Back home** instead.
- **Changed your mind?** Tap the sentence, or the same button on "Dashboard" or "Neon", which says until when it runs. "Leaving now" takes it back as well.
- **Nothing else notices.** Lamps, camera and TV behave as in an empty home until you are there. No message comes, also not when it ends without you.

The button is missing while somebody counts as home (unless the home mode is `away` or you are on holiday), while guest mode is on (nothing is set back then) and while the heating is off for the summer. A home without `presence` does not have it: "Back home", or "End holiday" on the holiday's card, does the same from afar, without an end.

**Check once** whether your FRITZ!Box shows a phone on its VPN as at home: away, on mobile data with the VPN on, look at the phone's chip under "Who is home". If it is coloured, switching the VPN on counts as coming home, and this button is not for you: normally it is not there then, because the home counts as occupied. In a holiday or with `away` it is there all the same, but switching the VPN off and on again after the tap would count as your arrival, end the holiday for good and set `away` to `auto`. Use **End holiday** or **Back home** then. AVM does not say which it is ([the check](hardware-acceptance.md#41-on-our-way-from-outside)).

## 5. What depends on the internet

| Works with the internet unplugged | Needs the internet |
|---|---|
| Every heating control: schedules, window pause, away, boost | Updating the system (the server pulls releases from GitHub) |
| The web UI and the phone app at home | Push notifications to a phone outside the home (through Apple's or Google's service) |
| Presence through the FRITZ!Box | The VPN from outside, and MyFRITZ! name lookup |
| Notifications inside Home Assistant | Optional parts, such as the weather, the parcels and the camera |
| Radiators keep their last setpoint and frost protection even if the server is off | |

Every connection that leaves the home, and who learns what by it, is in [the concept's table](concept.md#101-what-leaves-the-home-and-what-comes-in).

## 6. Guests

If somebody stays with you, one switch keeps the home running after you have left: heating, lamps and cooling go on as with somebody home. It needs a helper of yours and one block in `heating.yaml`.

**The Wi-Fi first.** Give guests the router's guest Wi-Fi and not the password of yours: in the FRITZ!Box **Wi-Fi**, **Guest Access**. Their devices then have the internet and nothing of the home network: not the server, the plugs or the TV. A guest needs none of these: the lamps and rooms go on by themselves, and what a guest should switch, switch for them or on the wall tablet.

1. In Home Assistant: **Settings > Devices & services > Helpers > Create helper > Toggle**, name it for example "Guest mode". A helper that already is a guest room's `schedule` does as well.
2. In `cave/heating.yaml`, at the top level, then `sudo -u cave ./cave apply`:

   ```yaml
   guest_mode:
     entity: input_boolean.guest_mode
     # remind_after: 3                  # days from 1 to 14
     # recipients: [notify.mobile_app_phone]   # without it, the phone of input_text.cave_notify_service
     # ask_new_devices: true            # a new phone on the Wi-Fi asks (below)
   ```

   The helper must not stand in `presence` as well. If it does today, install the release first, then take it out of `presence` and add the block in one edit.

Switch it on before you leave, on the start view under "Who is home". A guest needs no account.

While it is on:

- the home is not set back: rooms follow their schedules, dusk lamps go on, the cooling goes on, the lamps and the TV do not go off when you leave, and the note at leaving does not come;
- "Leaving now" is hidden, and the home mode `away` is refused. `off` stays possible;
- a holiday waits, shown as planned. It begins when you switch guest mode off; if you return during it, the card says so beforehand. A warm-up runs only with every listed phone gone;
- **the camera does not watch**, so that a guest is not watched for movement; the live picture stays available;
- the TV's music does not start by itself.

**Rooms your guest does not use** may cool down all the same. Nothing is needed for a guest to be warm: by default every room keeps its schedule. To let a room follow your phones, write `guest_mode: false` in that room in `heating.yaml`, then `sudo -u cave ./cave apply`:

```yaml
rooms:
  - id: study
    # ... as before
    guest_mode: false
```

Once every listed phone has been gone for `away_delay`, that room is at the away temperature, also while a holiday waits, and it follows its schedule again when one of you is back. A temperature you set in it meanwhile stays until then. It needs `presence`, and it is refused together with `follows_away: false`. Only its heating follows your phones: its lamps and cooling go on. The start view's sentence under the switch still says that the heating goes on. Before going back to a release without this key, take it out.

**Messages.** Ten minutes after you have left (from 22:00 to 06:00 after `away_delay`) one message says that guest mode is on. At most one a day, never lost, only later: if the day's message has been used and the residents are still gone while guest mode is on, it comes at 08:00 the next morning, once, and never between 22:00 and 08:00; a phone that is back or guest mode going off cancels it. After `remind_after` days a reminder comes in the evening, and again after as many days. They also stand in the notification list of everybody signed in, the wall tablet too. To hide the texts on a locked phone, see [what a locked phone shows](dashboard-and-notifications.md#what-a-locked-phone-shows).

**Forgotten on**, the home is heated and cooled, the camera does not watch and a holiday's warm-up does not run, until somebody acts on a message. **Forgotten off**, everything is set back after the away delay; you can switch it on from afar over the VPN.

**A new phone on the Wi-Fi asks** (`ask_new_devices: true`). If you tend to forget the switch: when a phone joins that the router has not listed before, one message asks "A new phone (Pixel-9a) is on the Wi-Fi. Is a guest staying?", with a button that opens the dashboard, where the switch is. It switches nothing and listens for no answer. The name, yours if you renamed the device and else the one it gives the router, is seen by whoever gets the message (the push services carry it) and by everybody signed in to Home Assistant, in its notifications, until the question goes.

It needs FRITZ!Box Tools with "Enable network device tracking" on (**Settings > Devices & services > FRITZ!Box Tools > Configure**; on unless it was switched off), or another router integration that adds a device and a tracker for each client. Do not enable the trackers: the question does not need them.

**What asks and what does not.** A device whose name says it is a phone asks (iPhone, Android, Galaxy, Pixel, OnePlus, Fairphone, "Handy" and the like). A device whose name says nothing, such as the router's own "PC-..." or a person's name, and which uses a private Wi-Fi address is taken for a phone, whatever it is: phones use such an address by default, and so do many tablets, watches and computers. A device whose name says computer, tablet, television, camera, printer, watch, console, plug or the like does not ask. Nor does a phone the router or the app already knows under the same name, as when a phone takes a new address, or an address another router integration has listed before. For a name many phones share, such as "iPhone", the same name counts only while the known one is away, which Home Assistant can tell only where its tracker is enabled; otherwise it asks.

The limits; the switch still works by hand:

- A guest whose phone has the same specific name as a known one is not asked about.
- Nor is a guest's phone with a common name ("iPhone") that joins while a resident's phone of that name is known to be away, and it is not asked about later either.
- Nor is a phone with no telling name and no private address.
- A thing with its maker's own address whose name holds a phone's word, such as a solar inverter, a desk telephone or a television box with "Huawei", "Phone" or "Android" in its name, can ask.

When it asks:

- It asks ten minutes after the phone joins, from 08:00 to 22:00, else the next morning; once a day at most, and once for several phones that come together. The message is removed when you switch guest mode on, or after a day.
- It does not ask while guest mode is on, about a phone it asked about in the last 12 months, about what joins while Home Assistant starts or in the first hour after adding the router's integration, or when more than five devices come at once (a new or reset router).
- Not every guest is asked about: not one who does not use the Wi-Fi, nor one whose phone the router still knows, nor one whose phone the box lists before it has given it an address, nor one who arrives while an earlier question stands (their phone is taken as part of it, and not asked about for 12 months). A phone of your own that the box had forgotten asks.
- On the guest Wi-Fi: the FRITZ!Box lists its devices as well. Whether the question comes for them has not been tried; see it once with a phone of your own.
- Away from home the message arrives, but the dashboard opens only over the VPN.

To see that it works, join a phone that has never been on the Wi-Fi.

**Fair to tell the guest:** while guest mode is on, the camera does not watch for movement, and heating and lamps follow their schedules.
With `ask_new_devices` also say: "When your phone joins our Wi-Fi, our system asks us once whether a guest is staying, and the message shows your phone's name. It does not record when you come and go. It keeps a coded form of your phone's address and the day it asked, for up to a year, so that it does not ask again; the message itself stays in our system's history for up to 90 days." With or without it, the router and Home Assistant's registry hold the names and addresses of the devices that joined, and when they were first seen, and so do the backups.

**Going back by hand** to a release without guest mode: take the block out first, such a release refuses it by name. To a release that has guest mode without the question about a new phone, take out the key `ask_new_devices` first, for the same reason.

## Sources

- [Home Assistant Companion App: getting started](https://companion.home-assistant.io/docs/getting_started/)
- [Companion App: connection security level](https://companion.home-assistant.io/docs/getting_started/connection-security-level/)
- [Companion App: basic notifications](https://companion.home-assistant.io/docs/notifications/notifications-basic/)
- [Home Assistant: FRITZ!Box Tools integration](https://www.home-assistant.io/integrations/fritz/) and [FRITZ!SmartHome integration](https://www.home-assistant.io/integrations/fritzbox/)
- [Home Assistant developer blog: ScannerEntity, 28 October 2026](https://contributors.home-assistant.io/blog/2026/10/28/scanner-entity-devices/)
- [Home Assistant community: private addresses and presence](https://community.home-assistant.io/t/presence-with-ios-private-address/436628)
- AVM knowledge base, archived copies from the Wayback Machine:
  - [3684, Setting up a WireGuard VPN to the FRITZ!Box on a smartphone or tablet](https://web.archive.org/web/20250217015418/https://en.avm.de/service/knowledge-base/dok/FRITZ-Box-6690-Cable/3684_Setting-up-a-WireGuard-VPN-to-the-FRITZ-Box-on-a-smartphone-or-tablet/)
  - [3711, WireGuard-VPN mit fester IP-Adresse nutzen](https://web.archive.org/web/20250126130101/https://avm.de/service/wissensdatenbank/dok/FRITZ-Box-7590/3711_WireGuard-VPN-mit-fester-IP-Adresse-nutzen/)
  - [3718, WireGuard kann keine VPN-Verbindung zur FRITZ!Box herstellen](https://web.archive.org/web/20250211172659/https://avm.de/service/wissensdatenbank/dok/FRITZ-Box-7590-AX/3718_WireGuard-kann-keine-VPN-Verbindung-zur-FRITZ-Box-herstellen/)
