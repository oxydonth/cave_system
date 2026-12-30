# A secret has leaked, or a phone is lost

Find your case and do its numbered steps.

**Nobody on the internet can simply open your home's system:** it takes your home network or your VPN. What
does work from anywhere comes first: camera account, parcels' mailbox, outside storage, message topics,
GitHub.

`<server>` is the server's address on your network; commands run there.

## What happened?

### A phone is lost or stolen

A signed-in phone can do all its login can do: heating, lamps, camera, garage door.

**First lock or erase the phone with its maker's service.** That works from anywhere, and protects your
e-mail and passwords too. *Not at home?* For the steps below use a phone with the VPN, or ask somebody at home.

1. **[End its login in Home Assistant](#end-the-login-of-a-phone-or-tablet)**, at once. Do both of its
   parts.
2. **Delete its VPN connection** in the FRITZ!Box: **Internet**, **Permit Access** (German: **Internet**,
   **Freigaben**), tab **VPN (WireGuard)**, the connection with the phone's name.

Then do [the rest for a lost phone](#the-rest-for-a-lost-phone). [The sign-in code was on
it?](#the-code-for-signing-in-was-on-the-lost-phone)

### A tablet or computer is lost or stolen

**First lock or erase it with its maker's service**, if you set that up.

1. **[End its login in Home Assistant](#end-the-login-of-a-phone-or-tablet)**. A browser has a sign-in
   too, also a tablet on the wall that only shows the dashboard.
2. **Delete its VPN connection**, if it has one, as for a phone.
3. **A computer that can reach the server over SSH:** remove its key from the server
   ([row "Login of the server"](#every-secret-and-how-to-change-it)).

Then see [the list for a phone](#the-rest-for-a-lost-phone).

### Somebody knows a password

1. **Change it.** [The table](#every-secret-and-how-to-change-it) says where.
2. **A login of Home Assistant? End its sign-ins too.** A new password alone signs nobody out. See
   [after a new password](#after-a-new-password).
3. **An administrator's login? Look for what was left behind.** Under **Settings** (**Einstellungen**),
   **People** (**Personen**), tab **Users** (**Benutzer**), delete users you do not know
   (system users belong to Home Assistant). Under **Devices & services** (**Geräte & Dienste**),
   **Mobile App**, delete entries you do not know. Both stay after a new password.

### The server or its disk is gone

The disk holds backups and the server's secrets. **Do these now.** None needs the server.

1. **At the provider, revoke the access to the outside storage**, if you have
   [a backup outside the home](offsite.md). Do it before you fetch anything from there.
2. **[Sign the camera out](#every-secret-and-how-to-change-it), and change the mailbox's password**, if
   you have them.
3. **Change the password of the garage door's Shelly**, on its page, at home: **Settings**, **Device
   settings**, **Authentication**. The FRITZ!Box shows its address. Do this
   before step 5, which takes the Shelly off the Wi-Fi.
4. **Give the system's FRITZ!Box user a new password**: **System**, **FRITZ!Box Users**
   (**FRITZ!Box-Benutzer**).
5. **[Change the Wi-Fi password](#every-secret-and-how-to-change-it)**, if the server was on Wi-Fi.

Then restore [from the outside copy](offsite.md#after-a-loss-restore-on-a-new-machine) or [a backup you
have](operations.md#onto-a-new-server), and change the rest in [this order](#after-a-stolen-disk-or-backup).

### A backup copy fell into the wrong hands

1. **Look at its name.** A file that ends in `.age` is the encrypted outside copy. Without your key nobody
   can read it. If the key is safe, you are done. `cave-backup-….tar.gz` is **not** encrypted and holds
   every password of its day.
2. **Not encrypted? [Sign the camera out](#every-secret-and-how-to-change-it), and change the mailbox's
   password**, if you have them.

Then change the rest, in [this order](#after-a-stolen-disk-or-backup).

### A secret was shown to somebody, or posted

A chat, an issue, a screenshot, a log.

1. **Change the secret**, as [the table](#every-secret-and-how-to-change-it) says. Do this first: what was
   seen stays seen.
2. **Then delete the post** or the picture.

If a whole `.env` was shown, change every row whose name begins with `CAVE_`.

## End the login of a phone or tablet

On another device, open `http://<server>:8123`. German names are in brackets (Home Assistant 2026.12.4).

**Part 1: the sign-in.** Sign in as the person who used the lost device.

1. Click your name at the bottom left, then **Security** (**Sicherheit**).
2. In the list **Refresh tokens** (**Refresh-Token**), press **Delete all tokens** (**Alle Token
   löschen**). It ends all sign-ins but this browser's; your other devices just sign in again. Do not pick
   single lines: a browser's line does not say **Android app** or **iOS app**, so it is easy to miss.
   **Was the code app on the lost phone?** Stay signed in in this browser until you have
   [set the code up anew](#the-code-for-signing-in-was-on-the-lost-phone).
3. Look at **Long-lived access tokens** (**Langlebige Zugriffstoken**) below. Delete what you do not know.
   **Leave `cave-scripts`**: it is the server's own.

*You cannot sign in as this person?* An administrator can end all their sign-ins; the password stays.

1. **Settings**, **People**, tab **Users**, the person's user.
2. Switch **Active** (**Aktiv**) off and **Save** (**Speichern**). Open the user again, switch it on, save.

Do not use **Allow login** (**Anmeldung erlauben**) in the tab **People**: it deletes the user. The owner
cannot be switched off: sign in as the owner. [The owner's code was on the lost
phone?](#the-code-for-signing-in-was-on-the-lost-phone)

**Part 2: the phone app's own entry.** Part 1 does **not** end it, not even with the login switched off.
As an administrator:

1. **Settings**, **Devices & services**, **Mobile App** (**Mobile-App**).
2. The entry with the device's name, its three-dot menu, **Delete** (**Löschen**), and confirm.

**A device shows "403: Forbidden"?** It kept trying the ended sign-in, and Home Assistant may have
[blocked its address](operations.md#a-device-is-blocked-after-wrong-passwords).

Phone found again? [Sign in as on the first day](phone-and-remote.md#1-install-the-app).

### After a new password

Change your own password in the profile: **Security**, **Change password** (**Passwort ändern**). Then
Home Assistant asks **Do you want to log out from all devices?** (**Möchtest du dich von allen Geräten
abmelden?**)

- **You are not the owner: answer Yes** (**Ja**). It ends every sign-in of yours, this one too, and your
  long-lived access tokens, which the question does not say.
- **You are the owner: answer No** (**Nein**). Yes would also end `cave-scripts`. Press **Delete all
  tokens** instead, and check the long-lived tokens as in part 1.
- **Owner, and you said Yes?** At once, first write the new password into `.env`
  ([how](#the-owners-password)). Then make [a new script token](#the-script-token). Until then the server
  keeps trying the dead token, and Home Assistant may block it.

Neither answer ends the phone app's own entry. Do part 2 for each phone you do not trust. If the owner
changes another person's password, Home Assistant does not ask: end their sign-ins as under "You cannot
sign in as this person?".

## The rest for a lost phone

- **The camera's app:** from another device, sign the phone out in the camera account and change its
  password. Home Assistant then has to sign in again ([cameras.md](cameras.md#if-something-leaks)).
- **E-mail on the phone:** change its password. Password resets arrive there.
- **The password manager:** end the phone's access. If it was open, or easy to open, change the passwords in
  it, important ones first.
- **Other apps** (FRITZ!Box, MyFRITZ!, air conditioner, Shelly, GitHub): change the password of each
  account the phone was signed in to.
- **The ntfy app** can read the alert topics. Make new ones:
  [rows "Alert topic"](#every-secret-and-how-to-change-it),
  ["Silence alarm's topic"](#every-secret-and-how-to-change-it) and
  ["Topic in the plug's script"](#every-secret-and-how-to-change-it).
- **The Wi-Fi password** is on every phone. Change it if a stranger could come near your home with the
  phone ([row "Wi-Fi password"](#every-secret-and-how-to-change-it)).

**Then for the home itself:**

- **Presence.** If the phone is under `presence` in `heating.yaml`, the home counts as empty when you are
  there without it: the heating is set back and the camera watches. Switch [guest
  mode](phone-and-remote.md#6-guests) on if you have it. Or take the phone out of `presence` and run
  `sudo -u cave ./cave apply`, which says so if another part needs it. Add the new phone later.
- **Messages** for the lost phone go nowhere. Enter the new phone in the helper **Notify service**
  ([how](phone-and-remote.md#2-notifications-on-the-phone)) and wherever a file names the old one
  (`recipients`).
- **The new phone** gets [a new VPN connection](phone-and-remote.md#42-set-it-up).

## The code for signing in was on the lost phone

Try in this order.

1. Use the code app on a second device, or the setup code if you printed it.
2. Is a browser still signed in as you? Open your profile, **Security**, **Multi-factor authentication
   modules** (**Multi-Faktor-Authentifizierungsmodule**), **Disable** (**Deaktivieren**). Then set it up
   anew.
3. Otherwise remove it on the server, for **everybody**: each person sets it up again. For a few minutes the
   heating is not controlled; radiators keep their last setting. (From Home Assistant's code, not tried yet.)

```sh
cd /opt/cave
sudo -u cave ./cave down
sudo rm /var/lib/cave/homeassistant/.storage/auth_module.totp
sudo -u cave ./cave up
```

## After a stolen disk or backup

In this order, leaving out what you do not have.

1. **From anywhere:** the outside storage's access, the outside copy's key (a disk holds these two, a backup
   does not), the camera account, the parcels' mailbox, the three topics.
2. **At home:** the garage door's Shelly, the system's FRITZ!Box user, and the Wi-Fi password (only for the
   disk of a server on Wi-Fi).
3. **On the server:**
   1. every person's password and sign-ins, every phone's entry
      ([how](#end-the-login-of-a-phone-or-tablet)), then the script token;
   2. the broker's passwords and the Zigbee2MQTT token
      ([all at once](#the-passwords-the-server-made-for-itself));
   3. the other Shellies' passwords;
   4. the rest of the table.

If the server is gone, its topics, the new outside key and step 3 wait for the new server.

**A restore brings back the passwords and sign-ins of the backup's day.**

- **Change again** what you have changed since in Home Assistant or on the server. End a lost phone's sign-in
  again.
- **Enter again, do not change again,** what you changed at the FRITZ!Box, a device or a provider. The
  FRITZ!Box password goes [into `.env` and Home Assistant](#the-fritzbox-user-of-the-system); until then the
  FRITZ! thermostats stay away. For Shellies, mailbox and camera, Home Assistant asks. New topics go into
  `.env`.

A backup also holds who was at home and when (90 days), and what was in parcels. No new password changes
that.

## Every secret, and how to change it

Skip what you do not use. A `CAVE_` name is in `/opt/cave/.env`. "Yes, of no use": old backups hold the old
value, which opens nothing once changed.

| Secret | Where it lies | What it opens | How to change it | What stops meanwhile, what to restart | In old backups and the outside copy? |
|---|---|---|---|---|---|
| **Home Assistant login**, the owner's (`CAVE_HA_OWNER_PASSWORD`) and each person's | Password manager; owner's also on server | All this person may do | Profile, **Security**, **Change password**; another's: **Settings**, **People**, **Users**. Owner's: [`.env` too](#the-owners-password). Then [end sign-ins](#after-a-new-password) | Nothing | Yes, of no use |
| **Signed-in phone, tablet or browser** | Device and server | Same as its login | [End its login](#end-the-login-of-a-phone-or-tablet) | This device | Yes; a restore brings it back: end it again |
| **Second factor** | Code app and server | Nothing alone | Profile, **Security**, **Multi-factor authentication modules**: **Disable**, **Enable** (**Aktivieren**). [Phone lost?](#the-code-for-signing-in-was-on-the-lost-phone) | Nothing | Yes, of no use |
| **Script token** (`cave-scripts`) | Server, `/var/lib/cave/homeassistant/.cave/token` | Home Assistant, as owner | [Two commands](#the-script-token) | Server's messages, briefly | Yes, of no use |
| **Broker passwords**: Home Assistant's (`CAVE_MQTT_PASSWORD`), Zigbee2MQTT's (`CAVE_MQTT_Z2M_PASSWORD`), radio receiver's (`CAVE_MQTT_WMBUS_PASSWORD`), health check's (`CAVE_MQTT_HEALTH_PASSWORD`) | Server | Device and allocator messages; not on your network | [All at once](#the-passwords-the-server-made-for-itself) | All services, some minutes | Yes, of no use |
| **Zigbee2MQTT token** (`CAVE_Z2M_FRONTEND_TOKEN`) | Server | Zigbee2MQTT's page, at home | [With the broker's](#the-passwords-the-server-made-for-itself) | As above | Yes, of no use |
| **Zigbee network key** | Server, Zigbee devices | Their radio, near your home | Only if somebody near you has it: [pair everything anew](pairing.md#a-new-zigbee-network-key) | Devices until paired | Yes, of no use |
| **FRITZ!Box user of the system** (`CAVE_FRITZ_PASSWORD`) | Server and FRITZ!Box | Box settings and smart home | [Box, `.env`, Home Assistant](#the-fritzbox-user-of-the-system) | FRITZ! thermostats and presence stand still | Yes, of no use |
| **FRITZ!Box password and MyFRITZ!** | Password manager | The router, and backups stored on it (**not** encrypted) | **System**, **FRITZ!Box Users**; MyFRITZ! on its page | Nothing | No |
| **Login of the second place for backups** (`CAVE_BACKUP_COPY_TO`) | Server's mount settings, and that device | Those backups, **not** encrypted | On that device, then in the mount settings; mount again | The copy | No |
| **VPN of a phone** | Phone and FRITZ!Box | Your home network, from anywhere | **Internet**, **Permit Access**, **VPN (WireGuard)**: delete, [make anew](phone-and-remote.md#42-set-it-up) | This phone's way home | No |
| **Wi-Fi password** | All Wi-Fi devices | Your network, near your home | **Wi-Fi**, **Security** (**WLAN**, **Sicherheit**; **not confirmed**), then each device. [Read first](#the-wi-fi-password) | Each device until updated; a server on Wi-Fi too, so no heating control | No |
| **Guest Wi-Fi password** | FRITZ!Box, guests; Home Assistant can show it as a QR code (FRITZ!Box Tools) | The guest network | **Wi-Fi**, **Guest Access** (**WLAN**, **Gastzugang**; **not confirmed**) | Guests | No |
| **Alert topic** (`CAVE_ALERT_URL`) | Server, ntfy app | Reading and faking alerts | New long random name (or a new token on your own ntfy server) into `.env`; subscribe, leave the old one | Nothing | Yes, of no use |
| **Silence alarm's topic** (`CAVE_SILENCE_URL`) | Server, ntfy app | Seeing whether the home is online, faking or stopping the alarm | As above, then `cd /opt/cave && sudo -u cave ./cave watch --silence-test` ([more](server-silent.md#the-whole-home-is-silent)) | Old topic gives one last alarm | Yes, of no use |
| **Topic in the plug's script** | Script on the plug, ntfy app | Reading and faking "server silent" | New name in the script: Stop, change, Save, Start ([more](server-silent.md)) | This watch, briefly | No, but the plug's password is |
| **Shelly passwords** (plugs, garage door) | Shelly, server, password manager | Switching and settings, at home | Its page: **Settings**, **Device settings**, **Authentication**. Home Assistant then asks | This device | Yes, of no use |
| **Air conditioner's key** | Server | The unit, at home | [Better leave it](#the-air-conditioners-key) | A new one: cooling may stop for good | Yes |
| **Camera account** | The maker; a login on the server | Picture and sound, from anywhere | In the camera's app sign Home Assistant out, change the password, sign in again ([more](cameras.md#if-something-leaks)) | Camera messages | Yes; of no use once signed out |
| **Parcels' mailbox** | Mail provider; a login on the server | The mailbox, from anywhere | Replace the app password at the provider; Home Assistant asks ([more](parcels.md#1-the-mailbox)) | Parcel list | Yes, of no use |
| **Key of the lamps' remote or a Bluetooth sensor** | Device, server, password manager | Its buttons or readings, near your home | New encryption in the maker's app, enter it in Home Assistant ([more](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb)) | Remote or sensor | Yes, of no use |
| **Allocators' radio keys** | Server, `cave/costs.yaml` | Allocator readings, near your home | The metering company's: ask it | Nothing | Yes |
| **Pairing with the TV** | Server, TV | The TV, at home | Remove the remote "Home Assistant" on the TV (**not confirmed** where), pair again ([more](tv.md#1-set-up-the-tv-in-home-assistant)) | TV's tile | Yes, of no use |
| **Key of the outside copy** | Server `/etc/cave/offsite`, password manager | The copies, together with them | [A new key](#the-outside-copy) | Nothing | No. Old key opens old copies |
| **Access to the outside storage** | Server `/var/lib/cave-offsite`, password manager | Fetching or deleting the copies | Revoke at the provider, [enter a new one](offsite.md#2-tell-rclone-about-your-storage) | Nightly copy | No |
| **Login of the server** (SSH, `sudo`) | Password manager, or a key on your computer | All of the server | `passwd`; or delete the key's line in `~/.ssh/authorized_keys` once a new one works (else keyboard and screen) | Nothing | No |
| **GitHub account** of the releases, if yours | Password manager | What the server installs at night | [Stop the nightly update first](#the-github-account) | Updates | No. A server from before 23 November 2026 may have [an old read-only key](install.md#4-get-the-code-and-install-the-timers) |
| **Old copies after a restore** (`.env.before-restore-…`, `before-restore-…`) | Server | What that day's passwords open | [Delete them](#old-copies-after-a-restore) | Nothing | No |
| **Logins of other integrations** you added | Home Assistant, maybe `secrets.yaml` | That account | At the service; Home Assistant asks | That integration | Yes, of no use |

## The changes that take more than one step

After each change, check:

```sh
cd /opt/cave
sudo -u cave ./cave status
```

Edit `.env` with `sudo -u cave editor /opt/cave/.env`. A value with `$` or `#` goes in single quotes. At
the end, make a fresh backup: `sudo ./cave backup`.

### The owner's password

Change it in the profile, answering [as the owner](#after-a-new-password). Then write it into `.env` as
`CAVE_HA_OWNER_PASSWORD`. No restart.

### The script token

The owner's password in `.env` must be right. If the owner has a second factor, switch it off for this, and
set it up again afterwards.

```sh
sudo rm /var/lib/cave/homeassistant/.cave/token
cd /opt/cave
sudo -u cave ./cave bootstrap
```

Do not delete `cave-scripts` in the browser instead: [Home Assistant may then block the
server](operations.md#a-device-is-blocked-after-wrong-passwords).

### The passwords the server made for itself

The broker's four and the Zigbee2MQTT token. In `.env`, delete what stands behind the `=` of each one to
change, not the names. Then:

```sh
cd /opt/cave
sudo chown -R cave: /var/lib/cave/mosquitto
sudo -u cave ./cave init
sudo -u cave ./cave up
sudo -u cave ./cave bootstrap
```

`init` makes new passwords. `up` restarts all services: **the heating is not controlled meanwhile**, and
the radiators keep their last setting. `bootstrap` gives Home Assistant its new password; until then the
Zigbee devices are missing there. The new Zigbee2MQTT token is in `.env`.

### The FRITZ!Box user of the system

1. In the FRITZ!Box: **System**, **FRITZ!Box Users**, the user you made for Home Assistant, a new password.
2. The same into `.env`, as `CAVE_FRITZ_PASSWORD`.
3. `cd /opt/cave && sudo -u cave ./cave restart homeassistant`
4. In Home Assistant: **Settings**, **Devices & services**. **FRITZ!Box Tools** and **FRITZ!SmartHome** each
   ask to sign in again (**Reconfigure**, **Neu konfigurieren**). Enter the new password in both.
   `./cave bootstrap` does not do this.

### The Wi-Fi password

**Server on Wi-Fi?** It loses the network, and the heating is not controlled until it is back. You need
its keyboard and screen: once the FRITZ!Box has the new password, write it into `/etc/network/interfaces`
([more](install.md#a-laptop)) and restart the server. A cable alone may not work: a server installed over
Wi-Fi is often not set up for one, and has another address there.

### The air conditioner's key

**Best for nearly everybody: leave the key and change the Wi-Fi password.** The key only works on your home
network.

**A new key may never come.** It needs the unit reset or removed from the maker's account, and the maker may
give none. Then this system can never cool with the unit again, and old backups do not help. Read
[what goes to Midea](cooling.md#31-what-goes-to-midea-and-what-home-assistant-keeps) first. If you still
want it: reset the unit, delete its entry in Home Assistant, and [add it as on the first
day](cooling.md#3-add-the-unit-in-home-assistant).

### The outside copy

```sh
cd /opt/cave
sudo ./cave offsite --new-key
sudo ./cave offsite --confirm-key
sudo ./cave backup
sudo ./cave offsite
```

Put the new key, shown once, into your password manager. **The old copies still open
with the old key.** If somebody could have both, also make a new access, and delete the old copies at the
provider once `sudo ./cave offsite --list` shows a new one. Keep the old key as long as you keep an old copy.

### The GitHub account

Only if the releases come from your own account.

1. Set `CAVE_AUTO_UPDATE=0` in `.env`, so nothing installs at night. Do not press **Install** in Home
   Assistant either.
2. At GitHub: change the password, end unknown sessions, delete unknown access tokens and keys, check the
   second factor.
3. Check the last changes on `main`, the releases, and the settings
   [your checklist](hardware-acceptance.md#security) names.
4. When all of it is yours, set `CAVE_AUTO_UPDATE=1` again.

Was a release that is not yours installed? Treat the server like [a stolen
disk](#after-a-stolen-disk-or-backup), and install it anew.

### Old copies after a restore

When all runs well and `sudo -u cave ./cave status` shows no unfinished restore:

```sh
sudo sh -c 'ls -d /opt/cave/.env.before-restore-* /var/lib/cave/.cave/ops/before-restore-*'
sudo sh -c 'rm -r /opt/cave/.env.before-restore-* /var/lib/cave/.cave/ops/before-restore-*'
```

The first only shows them. After the second, the restore [cannot be
undone](operations.md#restoring-a-backup).

## What not to do

- **Do not delete backups in haste.** They are your way back, and old ones go by themselves (after about
  three months on the server, six outside).
- **Do not go back to an old backup "from before".** It brings the old passwords and sign-ins back.
- **Do not reset or reinstall everything.** That ends no sign-in.
- **Do not post a log, a screenshot, `.env`, a backup or Home Assistant's diagnostics files**, not even to
  ask for help. Describe what you see in your own words.
- **Do not send the new password the way the old one leaked.** Put it into a password manager.

A weakness in this system caused it? Report it privately: [SECURITY.md](../SECURITY.md).
