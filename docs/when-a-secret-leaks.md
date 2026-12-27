# A secret has leaked, or a phone is lost

Find your case, do its two steps, then read on. You do not have to do everything today.

**Nobody on the internet can simply open your home's system.** It has no open door to the internet:
who wants to use it must be on your home network, or have your VPN. A few things do work from
anywhere, and so they come first below: the camera's account, the parcels' mailbox, the storage of
the outside copy, the message topics, and GitHub.

`<server>` is the server's address on your network. The commands run on the server.

## What happened?

### A phone is lost or stolen

A phone that is signed in may do whatever its login may do: heating, lamps, the camera's picture, the
garage door. So:

1. **[End its login in Home Assistant](#end-the-login-of-a-phone-or-tablet)**, at once. It has two
   parts, and both are needed.
2. **Delete its VPN connection** in the FRITZ!Box: **Internet**, **Permit Access** (German:
   **Internet**, **Freigaben**), tab **VPN (WireGuard)**, the connection with the phone's name.

Then [the rest for a lost phone](#the-rest-for-a-lost-phone). In the table:
[row "Signed-in phone, tablet or browser"](#every-secret-and-how-to-change-it),
[row "VPN of a phone"](#every-secret-and-how-to-change-it).

**You are not at home?** Use another phone that has the VPN, or ask somebody at home to do both steps.
Lock or erase the phone with its maker's service as well.

### A tablet is lost or stolen

1. **[End its login in Home Assistant](#end-the-login-of-a-phone-or-tablet)**, both parts. If the tablet
   has a user of its own, only this user is concerned.
2. **Delete its VPN connection**, if it has one, as for a phone.

Then look at [the list for a phone](#the-rest-for-a-lost-phone): it holds for every account the tablet
was signed in to. In the table:
[row "Signed-in phone, tablet or browser"](#every-secret-and-how-to-change-it).

### Somebody knows a password

1. **Change it.** Find it in [the table](#every-secret-and-how-to-change-it): it says where, and what
   to do afterwards.
2. **If it is a login of Home Assistant, end its sign-ins too.** A new password alone does not sign anybody
   out. Home Assistant asks about it afterwards: [what to answer](#after-a-new-password). In the table:
   [row "Home Assistant login"](#every-secret-and-how-to-change-it).

### The server or its disk is gone

The disk holds every secret of the table that says "on the server", and backups.

1. **Revoke the access to the outside storage**, at its provider, if you have
   [a backup outside the home](offsite.md). Do it before you fetch anything from there. In the table:
   [row "Access to the outside storage"](#every-secret-and-how-to-change-it).
2. **Sign the camera out, and change the mailbox's password**, if you have them. In the table:
   [row "Camera account"](#every-secret-and-how-to-change-it),
   [row "Parcels' mailbox"](#every-secret-and-how-to-change-it).

Then get the home running again: [after a loss](offsite.md#after-a-loss-restore-on-a-new-machine), or
[onto a new server](operations.md#onto-a-new-server) with a backup you have. After that change the rest,
in [this order](#after-a-stolen-disk-or-backup).

### A backup copy fell into the wrong hands

1. **Look at its name.** A file that ends in `.age` is the encrypted outside copy: without your key
   nobody can read it. If the key is safe, you are done. `cave-backup-….tar.gz` is **not** encrypted and
   holds every password of its day.
2. **For one that is not encrypted: sign the camera out, and change the mailbox's password**, if you have
   them. In the table: [row "Camera account"](#every-secret-and-how-to-change-it),
   [row "Parcels' mailbox"](#every-secret-and-how-to-change-it).

Then the rest, in [this order](#after-a-stolen-disk-or-backup).

### A secret was shown to somebody, or posted

A chat, an issue, a picture of the screen, a log sent to somebody.

1. **Change the secret**, as [the table](#every-secret-and-how-to-change-it) says. First this: what was
   seen stays seen, also when you delete it.
2. **Then delete the post** or the picture.

If a whole `.env` was shown, change every row of the table with a name that begins with `CAVE_`.

## End the login of a phone or tablet

Do this in a browser on another device, at `http://<server>:8123`. The names are Home Assistant's
English ones, with the German ones in brackets. The names, and what each step does, were read in Home
Assistant 2026.12.2.

**Part 1: the sign-in.** Sign in as the person whose phone it is.

1. Click your name at the bottom left, then **Security** (**Sicherheit**).
2. Find the list of sign-ins, **Refresh tokens** (**Refresh-Token**). The app's lines are called **Android
   app** or **iOS app** (**Android-App**, **iOS-App**). Each line says when it was last used and from which
   address. Delete the phone's line. If you are not sure which it is, press **Delete all tokens** (**Alle Token
   löschen**): it ends all but the browser you are using. The other devices then have to sign in again,
   nothing more.
3. Look at the list below it, **Long-lived access tokens** (**Langlebige Zugriffstoken**). Delete what you do
   not know. **Leave `cave-scripts`**: that is the server's own
   ([row "Script token"](#every-secret-and-how-to-change-it)).

*You cannot sign in as this person?* An administrator can end all sign-ins of this person; the password
stays:

1. **Settings** (**Einstellungen**), **People** (**Personen**), tab **Users** (**Benutzer**), the person's user.
2. Switch **Active** (**Aktiv**) off, **Save** (**Speichern**). Open the user again, switch it on, save.

Do not use the switch **Allow login** (**Anmeldung erlauben**) of the tab **People** for this: it deletes the
user. The owner's account cannot be switched off: sign in as the owner.

**Part 2: the phone's own entry.** The phone app has a connection of its own, which part 1 does **not**
end, also not with the login switched off. As an administrator:

1. **Settings** (**Einstellungen**), **Devices & services** (**Geräte & Dienste**), **Mobile App**
   (**Mobile-App**).
2. The entry with the phone's name, its three-dot menu, **Delete** (**Löschen**), and once more to confirm.

If the phone turns up again, sign in with the app as on the first day
([phone-and-remote.md](phone-and-remote.md#1-install-the-app)).

**The code for signing in was on the lost phone?** With a second factor, Home Assistant asks for the code
of an app. If the code app is on a second device too, or you printed its setup code, use that. If another
browser is still signed in as you, open your profile's **Security** page there, **Multi-factor
authentication modules** (**Multi-Faktor-Authentifizierungsmodule**), **Disable** (**Deaktivieren**), then set
it up anew. If neither helps, take it off on the server. That takes it off for **everybody**; each person
sets it up again. The heating is not controlled for these few minutes, and the radiators keep what was last
set. (From Home Assistant's code; not tried yet.)

```sh
cd /opt/cave
sudo -u cave ./cave down
sudo rm /var/lib/cave/homeassistant/.storage/auth_module.totp
sudo -u cave ./cave up
```

### After a new password

You change your own password in the profile, **Security**, **Change password** (**Passwort ändern**). Then
Home Assistant asks: **Do you want to log out from all devices?** (**Möchtest du dich von allen Geräten
abmelden?**)

- **Yes** (**Ja**) ends every sign-in of this person, also the one you are using, and all the person's
  long-lived access tokens, which the question does not say. Right for everybody but the owner.
- **You are the owner: answer No** (**Nein**). Yes would also end `cave-scripts`, the server's own. Press
  **Delete all tokens** (**Alle Token löschen**) on the same page instead: it leaves `cave-scripts` alone. Then
  look through the long-lived access tokens yourself, as in part 1. You said yes already? Make
  [a new script token](#the-script-token).

**Neither ends the phone app's own entry.** For each phone you do not trust, do part 2 as well.

If the owner changes another person's password, Home Assistant does not ask: end that person's sign-ins as
under "You cannot sign in as this person?".

## The rest for a lost phone

Only what your phone had. The first four do not need the server.

- **The camera's app:** sign the phone out in the camera account, from another device, and change its password.
  Home Assistant has to sign in again then ([cameras.md](cameras.md#if-something-leaks)).
- **The e-mail on the phone:** change its password. Parcel messages come there, and new passwords for
  other accounts too.
- **The password manager:** end the phone's access as its maker says. If it was open, or its password was
  easy, change what is in it, the most important first.
- **Other apps of your devices:** the FRITZ!Box's apps and MyFRITZ!, the air conditioner's, Shelly's, GitHub.
  Change the password of each account the phone was signed in to.
- **The app for alerts (ntfy):** whoever has the phone can read the topics. Take new ones:
  [rows "Alert topic"](#every-secret-and-how-to-change-it),
  ["Silence alarm's topic"](#every-secret-and-how-to-change-it) and
  ["Topic in the plug's script"](#every-secret-and-how-to-change-it).
- **The Wi-Fi password** is on every phone. Change it if a stranger could come near your home with
  the phone: [row "Wi-Fi password"](#every-secret-and-how-to-change-it).

**Then for the home itself:**

- **Presence.** If the phone is listed under `presence` in `heating.yaml`, the home counts as empty when
  you are there without it: the heating is set back, and the camera watches. Switch
  [guest mode](phone-and-remote.md#6-guests) on if you have it, or take the phone out of `presence` and run
  `sudo -u cave ./cave apply`, which says so if another part needs it. Put the new phone in when you have it.
- **Messages.** Those meant for the lost phone go nowhere now. Enter the new phone in the helper
  **Notify service** ([phone-and-remote.md](phone-and-remote.md#2-notifications-on-the-phone)) and wherever a
  file names the old one (`recipients`).
- **The new phone** gets a new VPN connection ([phone-and-remote.md](phone-and-remote.md#42-set-it-up)).

## After a stolen disk or backup

Change these, in this order. Leave out what you do not have. The first group works from anywhere, so
it is urgent; the second is of use only to somebody on your home network or near your home.

1. **From anywhere:** access to the outside storage and the outside copy's key (only a disk holds them, a
   backup does not), camera account, parcels' mailbox, the three topics.
2. **At home:**
   1. the Wi-Fi password, if the disk was that of a server on Wi-Fi;
   2. the FRITZ!Box user of the system;
   3. Home Assistant: every person's password and sign-ins, every phone's entry
      ([how](#end-the-login-of-a-phone-or-tablet)), then the script token;
   4. the broker's passwords and the Zigbee2MQTT token, [all at once](#the-passwords-the-server-made-for-itself);
   5. the Shellies' passwords;
   6. the rest of the table.

A backup also holds the home's history: who was at home and when, for the 90 days before it was made, and with
parcels what was in them. No new password changes that.

**The server itself is gone?** Do the first group now, and the second on the new server, after the restore. A
restore brings back the logins and passwords of the backup's day, also the sign-in of a lost phone that you
ended later. End it again.

## Every secret, and how to change it

Only the rows of parts you use concern you. "On the server" means in `/opt/cave/.env` for a name that
begins with `CAVE_`, and in Home Assistant's own state for the rest. "In old backups: yes, of no use" means:
the old value is still in there, but opens nothing once you have changed it.

| Secret | Where it lies | What it opens | How to change it | What stops meanwhile, what to restart | In old backups and the outside copy? |
|---|---|---|---|---|---|
| **Home Assistant login**, the owner's (`CAVE_HA_OWNER_PASSWORD`) and each person's | In your head or password manager; the owner's also on the server | Everything this person may do in Home Assistant; an administrator's: all of it | Your own: profile, **Security**, **Change password** (**Passwort ändern**). Another person's: the owner, under **Settings**, **People**, tab **Users**. The owner's: [also into `.env`](#the-owners-password). Then [end the sign-ins](#after-a-new-password) | Nothing; no restart | Yes, of no use |
| **Signed-in phone, tablet or browser** | On the device, and on the server | The same as its login, without the password | [End its login](#end-the-login-of-a-phone-or-tablet), both parts | Only this device; no restart | Yes; a restore of an older backup brings it back: end it again |
| **Second factor** of a login | In the code app on your phone, and on the server | Nothing alone; it is asked for beside the password | Profile, **Security**, **Multi-factor authentication modules**: **Disable** (**Deaktivieren**), then **Enable** (**Aktivieren**). [If the phone is lost](#end-the-login-of-a-phone-or-tablet) | Nothing; no restart | Yes, of no use |
| **Script token** (`cave-scripts`) | On the server, `/var/lib/cave/homeassistant/.cave/token` | Home Assistant, as the owner | [Two commands](#the-script-token) | For a minute no messages from the server's own commands; no restart | Yes, of no use |
| **Broker passwords**: Home Assistant's (`CAVE_MQTT_PASSWORD`), Zigbee2MQTT's (`CAVE_MQTT_Z2M_PASSWORD`), the radio receiver's (`CAVE_MQTT_WMBUS_PASSWORD`), the health check's (`CAVE_MQTT_HEALTH_PASSWORD`) | On the server | The messages of the Zigbee devices and the allocators; only on the server itself, the broker is not on your network | [All at once](#the-passwords-the-server-made-for-itself) | All services start anew: some minutes | Yes, of no use |
| **Zigbee2MQTT token** (`CAVE_Z2M_FRONTEND_TOKEN`) | On the server | Zigbee2MQTT's page on the home network: its devices and settings | [With the broker's](#the-passwords-the-server-made-for-itself) | As above | Yes, of no use |
| **Zigbee network key** | On the server, in Zigbee2MQTT's state, and in each Zigbee device | The Zigbee devices' radio, near your home | [By hand](#the-zigbee-network-key): every device is paired anew | Every Zigbee device until it is paired again | Yes, of no use |
| **FRITZ!Box user of the system** (`CAVE_FRITZ_PASSWORD`) | On the server, and in the FRITZ!Box | The FRITZ!Box's settings and its smart home devices | [In the box, `.env` and Home Assistant](#the-fritzbox-user-of-the-system) | FRITZ! thermostats keep their last target, presence stands still; Home Assistant restarts | Yes, of no use |
| **FRITZ!Box password and MyFRITZ! account** | In your password manager; not on the server | The whole router: Wi-Fi, VPN, smart home | In the FRITZ!Box: **System**, **FRITZ!Box Users**; the account on MyFRITZ!'s page | Nothing here; the FRITZ!Box's apps ask again | No |
| **VPN of a phone** | On the phone, and in the FRITZ!Box | Your home network, from anywhere | FRITZ!Box, **Internet**, **Permit Access**, **VPN (WireGuard)**: delete the connection, [make a new one](phone-and-remote.md#42-set-it-up) | Only this phone's way home; no restart | No |
| **Wi-Fi password** | On every device in the Wi-Fi; on the server only if it is on Wi-Fi | Your home network, near your home | In the FRITZ!Box: **Wi-Fi**, **Security** (**WLAN**, **Sicherheit**; **not confirmed**). Then in each device; a [server on Wi-Fi](install.md#a-laptop) first gets the new one, or a cable | Every device in the Wi-Fi until it has the new one: phones, plugs, camera, garage door, TV | No |
| **Alert topic** (`CAVE_ALERT_URL`) | On the server, and in the ntfy app | Reading the server's alerts, and sending false ones | Choose a new long random name (or a new token on your own ntfy server), write it into `.env`, subscribe to it in the app, leave the old one | Nothing; no restart | Yes, of no use |
| **Silence alarm's topic** (`CAVE_SILENCE_URL`) | On the server, and in the ntfy app | Seeing whether the home is online, stopping the alarm, sending a false one | As above, then `cd /opt/cave && sudo -u cave ./cave watch --silence-test` ([server-silent.md](server-silent.md#the-whole-home-is-silent)) | The old topic gives one last alarm; no restart | Yes, of no use |
| **Topic in the plug's script** | In the script on the plug, and in the ntfy app | Reading that the server is silent, and sending false messages | A new name in the script: Stop, change, Save, Start ([server-silent.md](server-silent.md)) | This watch, for a minute; no restart | No, but the plug's password is |
| **Shelly passwords** (plugs, garage door) | On each Shelly, on the server, and in your password manager | The Shelly's page on the home network: switching, and the settings | On its page: **Settings**, **Device settings**, **Authentication**. Home Assistant then asks to sign in again | This device in Home Assistant until you have entered it; no restart | Yes, of no use |
| **Air conditioner's key** | On the server | Operating the unit, on the home network | [Only by adding the unit anew](#the-air-conditioners-key) | The cooling, until the unit is back | Yes; of no use once the unit has a new one |
| **Camera account** | At the camera's maker, with a login of its own on the server | The camera's picture and sound, from anywhere | Sign Home Assistant out in the camera's app, change the account's password, sign in again in Home Assistant ([cameras.md](cameras.md#if-something-leaks)) | The camera sends no messages until then; no restart | Yes; of no use once signed out |
| **Parcels' mailbox** | At the mail provider, with a login on the server | Reading and changing the mailbox, from anywhere | At the provider delete the app password and make a new one. Home Assistant's IMAP entry then asks to sign in again ([parcels.md](parcels.md#1-the-mailbox)) | The list of parcels stands still; no restart | Yes, of no use |
| **Key of the lamps' remote or a Bluetooth sensor** | In the device, on the server, and in your password manager | Near your home: pressing the remote's buttons, reading the sensor | Set the encryption anew in the maker's app, enter the new key when Home Assistant asks ([bluetooth-sensors.md](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb)) | The remote or the sensor until then; no restart | Yes, of no use |
| **Allocators' radio keys** | On the server, in `cave/costs.yaml` | Reading the allocators' radio, near your home | You cannot: they belong to the metering company. Ask it | Nothing | Yes |
| **Pairing with the TV** | On the server, and in the TV | Operating the TV, on the home network | Remove the paired remote "Home Assistant" on the TV (**not confirmed** where yours has it), then pair again in Home Assistant ([tv.md](tv.md#1-set-up-the-tv-in-home-assistant)) | The TV's tile; no restart | Yes, of no use |
| **Key of the outside copy** | On the server, in `/etc/cave/offsite`, and in your password manager | Reading the copies, for somebody who has them too | [A new key](#the-outside-copy) | Nothing; no restart | Not in them. The old key still opens the old copies |
| **Access to the outside storage** | On the server, in `/var/lib/cave-offsite`, and in your password manager | The encrypted copies at the provider: fetching, perhaps deleting | At the provider revoke it and make a new one, then [enter it](offsite.md#2-tell-rclone-about-your-storage) | The nightly copy until then; no restart | No |
| **Login of the server** (SSH, `sudo`) | In your password manager, or a key on your computer | Everything on the server | A password: `passwd` on the server. A key: delete its line in `~/.ssh/authorized_keys` there, after a new one works in a second window | Nothing; no restart | No |
| **GitHub account** the releases come from, if it is yours | In your password manager | The releases, which the server installs at night | [First stop the nightly update](#the-github-account) | Updates, until you switch them on again | No; the server has no login there. A server from before 23 November 2026 may have [an old read-only key](install.md#4-get-the-code-and-install-the-timers) |
| **Old copies of `.env` and the state** (`.env.before-restore-…`, `before-restore-…`) | On the server, after a restore | What the passwords of that day open | Do not change, [delete them](#old-copies-after-a-restore) | Nothing | No |
| **Key of the question about a new device** | On the server, in the heating's state | Checking whether a device you know was once on your Wi-Fi | Take `ask_new_devices` out of `heating.yaml`, `sudo -u cave ./cave apply`, put it back, apply again | It forgets which devices it asked about; no restart | Yes, with the days of that time |
| **Logins of other integrations** you added yourself | In Home Assistant, perhaps in its `secrets.yaml` | What the account opens | At the service; Home Assistant asks to sign in again | This integration | Yes, of no use |

Private, but nothing to change: your address in the bin days' files, the weather location in `.env`, the costs
and the readings. They are in the backups as well.

## The changes that take more than one step

Do one after the other, and look after each whether all is well:

```sh
cd /opt/cave
sudo -u cave ./cave status
```

You edit `.env` with `sudo -u cave editor /opt/cave/.env`. A value with `$` or `#` goes in single quotes.

At the very end make a fresh backup with the new passwords: `sudo ./cave backup`.

### The owner's password

Change it in Home Assistant, in the profile. Answer **No** when it asks about all devices, and end the
sign-ins [as described above](#after-a-new-password). Then write the same password into `.env` as
`CAVE_HA_OWNER_PASSWORD`: the server signs in with it when it needs a new script token. No restart.

### The script token

The owner's password in `.env` must be right. If the owner has a second factor, switch it off in the
profile for this, and set it up again afterwards.

```sh
sudo rm /var/lib/cave/homeassistant/.cave/token
cd /opt/cave
sudo -u cave ./cave bootstrap
```

It ends the old token and makes a new one. Do not delete `cave-scripts` in the browser instead: the server would
go on trying the old one, and [Home Assistant may block it](operations.md#a-device-is-blocked-after-wrong-passwords).

### The passwords the server made for itself

The broker's four and the Zigbee2MQTT token. In `.env` delete what stands behind the `=` of each one you want
to change (`CAVE_MQTT_PASSWORD`, `CAVE_MQTT_Z2M_PASSWORD`, `CAVE_MQTT_WMBUS_PASSWORD`,
`CAVE_MQTT_HEALTH_PASSWORD`, `CAVE_Z2M_FRONTEND_TOKEN`). Leave the names. Then:

```sh
cd /opt/cave
sudo chown -R cave: /var/lib/cave/mosquitto
sudo -u cave ./cave init
sudo -u cave ./cave up
sudo -u cave ./cave bootstrap
```

`init` makes new passwords and names those it set. `up` starts all services anew. `bootstrap` gives Home
Assistant its new one; until then the Zigbee devices are missing there. The new Zigbee2MQTT token is in
`.env`.

### The FRITZ!Box user of the system

1. In the FRITZ!Box: **System**, **FRITZ!Box Users** (**FRITZ!Box-Benutzer**), the user you made for Home
   Assistant, a new password.
2. The same into `.env`, as `CAVE_FRITZ_PASSWORD`.
3. `cd /opt/cave && sudo -u cave ./cave restart homeassistant`
4. In Home Assistant: **Settings**, **Devices & services**. **FRITZ!Box Tools** and **FRITZ!SmartHome** each
   ask to sign in again: **Reconfigure** (**Neu konfigurieren**). Enter the new password in both. `./cave bootstrap` does not do this for you.

### The Zigbee network key

It is of use only to somebody near your home, and a new one means pairing **every** Zigbee device again. So do
it only if you believe that somebody near you has the key. **Not tried yet with this system.**

1. `cd /opt/cave && sudo ./cave backup`, then `sudo -u cave ./cave down`.
2. `sudo nano /var/lib/cave/zigbee2mqtt/configuration.yaml`: below `advanced`, replace the whole value of
   `network_key` by `GENERATE`; the same for `pan_id` and `ext_pan_id`. A value can be a list over several
   lines: delete all of them.
3. If there is a `coordinator_backup.json` in the same directory, move it out: it holds the old key.
   `sudo mv /var/lib/cave/zigbee2mqtt/coordinator_backup.json /root/`
4. `sudo -u cave ./cave up`. Zigbee2MQTT makes a new key.
5. Pair each device again, with the same name as before ([pairing.md](pairing.md)). Until then a radiator
   thermostat goes on by itself, with its last setting.

### The air conditioner's key

The key alone is of no use from outside: whoever has it must also be on your home network. So if you worry
about somebody near you, change the Wi-Fi password first. The unit's maker gives a new key only when the unit is
set up from the beginning: reset it, or take it out of your account in the maker's app and add it again. Then
delete the unit's entry in Home Assistant and add it as on the first day
([cooling.md](cooling.md#3-add-the-unit-in-home-assistant)). Read
[what can go wrong there](cooling.md#31-what-goes-to-midea-and-what-home-assistant-keeps) before you begin.

### The outside copy

```sh
cd /opt/cave
sudo ./cave offsite --new-key
sudo ./cave offsite --confirm-key
sudo ./cave backup
sudo ./cave offsite
```

The first command shows the new key once: put it into your password manager. New copies are encrypted for it.
**The old copies still open with the old key.** If somebody could have both the old key and the copies, also
make a new access, and delete the old copies at the provider, after `sudo ./cave offsite --list` shows a new one.
Keep the old key for as long as you keep an old copy.

### The GitHub account

This concerns you only if your server's releases come from your own account.

1. Set `CAVE_AUTO_UPDATE=0` in `.env`: the server installs nothing at night. Do not press **Install** in
   Home Assistant either.
2. At GitHub: change the password, end the sessions you do not know, delete the access tokens and keys you do
   not know, check the second factor.
3. Look at the repository: the last changes on `main`, the releases, and the settings that
   [your checklist](hardware-acceptance.md#security) names.
4. When all of it is yours, set `CAVE_AUTO_UPDATE=1` again.

If a release that is not yours was installed, treat the server like
[a stolen disk](#after-a-stolen-disk-or-backup), and install it anew.

### Old copies after a restore

A restore keeps what was there before. When the restored home runs well and `sudo -u cave ./cave status` shows no
unfinished restore, delete it:

```sh
sudo sh -c 'ls -d /opt/cave/.env.before-restore-* /var/lib/cave/.cave/ops/before-restore-*'
sudo sh -c 'rm -r /opt/cave/.env.before-restore-* /var/lib/cave/.cave/ops/before-restore-*'
```

The first command only shows them. After the second, this restore can no longer be undone ([Restoring a backup](operations.md#restoring-a-backup)).

## What not to do

- **Do not delete backups in haste.** They are your way back if a step goes wrong. The passwords in them are of no
  use once you have changed them. Old ones go by themselves, after about three months on the server and six
  outside.
- **Do not go back to an old backup "from before".** It brings the old passwords and sign-ins back.
- **Do not restart, reset or install everything anew.** That changes no password and ends no sign-in. Restart only
  what the table names.
- **Do not post a log, a screenshot, `.env` or a backup**, also not to ask for help. Describe in your own words what
  you see. Do not send Home Assistant's diagnostics files either.
- **Do not change everything at the same time.** One, look, then the next. Otherwise you do not know which one
  went wrong.
- **Do not write the new password where the old one leaked.** Put it into a password manager.

If the cause is a weakness in this system, please report it privately, as [SECURITY.md](../SECURITY.md) says.
