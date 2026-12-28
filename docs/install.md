# Installing the system

This guide takes a bare machine, a mini PC, a Raspberry Pi or an old laptop, to a running Home Assistant with its
Zigbee broker, set up and ready for devices. Plan an hour, most of it waiting for downloads. Do
the steps in order, once. What to buy is in [hardware.md](hardware.md). If you want to see the
system work before you buy anything, start with [the demo](demo.md), which needs no server.

When you are done, you can log in at `http://<server>:8123`, the nightly update and backup are
scheduled, and the heating dashboard exists but has no rooms yet. Pairing the devices and describing
the rooms is the next guide, [pairing.md](pairing.md).

## What you need

| | |
|---|---|
| The server | A mini PC (Intel N100 or N150, 8 GB or more, SSD), a Raspberry Pi 4 or 5 with 4 GB or more, or an old 64-bit laptop with 4 GB or more ([a laptop](#a-laptop)), on an Ethernet cable or, for a laptop, Wi-Fi. About 2 GB of memory is used. |
| A second computer | With a checkout of this repository, for the one file you copy to the server. The repository is public: no GitHub account is needed. |
| The FRITZ!Box | Its login, to give the server a fixed address and, if you use FRITZ! thermostats or presence, to create a user. |
| A Zigbee coordinator | The SLZB-06MG24 or another. It is not needed to install: without it the system starts without Zigbee2MQTT. |

**A home with FRITZ! thermostats only** (no coordinator, no Zigbee sensor or contact) follows this
guide with three differences:

* In [step 6](#6-fill-in-env) leave `CAVE_Z2M_SERIAL_PORT`, `CAVE_Z2M_ADAPTER` and
  `COMPOSE_PROFILES` empty: Zigbee2MQTT then never starts, and its web page, its token
  (`CAVE_Z2M_FRONTEND_TOKEN`, generated anyway) and the USB passage below do not concern you.
* `CAVE_FRITZ_HOST`, `CAVE_FRITZ_USER` and `CAVE_FRITZ_PASSWORD` are not optional for you: the
  thermostats come into Home Assistant only through the FRITZ!Box.
* Create [the FRITZ!Box user](#the-fritzbox-user) **before** [step 8](#8-first-run-setup):
  `./cave bootstrap` sets up both FRITZ! integrations with that login.

## 1. Put the operating system on the machine

The server runs Debian 13, which on a Raspberry Pi is Raspberry Pi OS Lite 64-bit. No desktop.

**Mini PC.** Install Debian 13 from the installer image on a USB stick. In the step "Software
selection", untick the desktop environment and the print server, and keep "SSH server" and
"standard system utilities". **Leave the root password empty** when the installer asks for it: that
disables the root account and makes the user you create next an administrator who can use `sudo`,
which every command of this guide does. If you set a root password, the installer does not install
`sudo` and your user cannot use it. To fix that afterwards, log in as that user and run `su -`, then
`apt-get install sudo` and `usermod -aG sudo <your user>`, `exit`, and log in again. The system uses
a separate service user, which a later step creates.

**Raspberry Pi.** Write Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. In its options set a
host name, your user name and password (that user can use `sudo`), and switch on SSH. Write it to an SSD if you can: an SD card
works for a trial but wears out under the database writes (see
[the server section of hardware.md](hardware.md#the-server)). If you stay on a card, use a high-endurance one. The first start takes several minutes.

**Laptop.** As the mini PC, and then the settings under [a laptop](#a-laptop), below.

Connect the machine to the FRITZ!Box with an Ethernet cable (a laptop may use Wi-Fi). Its address is in the FRITZ!Box under
**Home Network** (Heimnetz), **Network** (Netzwerk); on the machine itself `ip -4 addr` shows it.
Then log in over SSH and bring the system up to date:

```sh
sudo apt-get update
sudo apt-get full-upgrade
uname -m                 # x86_64 on a mini PC, aarch64 on a Raspberry Pi
python3 --version        # 3.11 or newer; Debian 13 has it
```

If `apt-get` says that it "Could not get lock", Debian's own daily update is running, which it
may do right after the first start: wait a few minutes and run it again. The provisioning script
of the next step waits for the lock by itself.

### A laptop

An old laptop you already own is a good server: a 64-bit processor (`uname -m` says `x86_64`),
4 GB of memory or more, and its battery bridges short power cuts. For a long one, the provisioning
of [step 4](#4-get-the-code-and-install-the-timers) installs a guard that shuts the laptop down
cleanly at 8 % instead of letting it crash when the battery is empty. It does not switch it on
again: after a long cut, press the power button, unless the laptop's firmware has a setting that
starts it when the adapter gets power (often "Power on AC attach"; the tested IdeaPad 110-15IBR has none).
[operations.md](operations.md#a-server-with-a-battery) says how to check the guard and how to
change its threshold. An SSD is better than a hard
disk, but a healthy hard disk works too. Install Debian as for the mini PC; these are the
differences.

**Wi-Fi.** Ethernet is more reliable, but Wi-Fi is enough: the system sends little. The installer
asks for the network and its password and writes them to `/etc/network/interfaces`, which only
root can read. If after the first start `ip -4 addr` shows no address but `127.0.0.1`, start the
Wi-Fi interface again (its name is in `ip link`, for example `wlp2s0`):

```sh
sudo ifdown wlp2s0
sudo ifup wlp2s0
```

If it says `Operation not possible due to RF-kill`, Wi-Fi is switched off. Press the laptop's
flight-mode key once (on a Lenovo IdeaPad it is F7, which works without a desktop) and run `ifup`
again; Debian keeps that state across restarts. Where the key does nothing without a desktop,
switch Wi-Fi on in software instead, as root; this unblocks every entry whose `type` is `wlan`
(the card's own and the laptop's):

```sh
for d in /sys/class/rfkill/rfkill*; do [ "$(cat "$d/type")" = wlan ] && echo 0 > "$d/soft"; done
```

An entry whose `hard` file reads `1` is blocked by a hardware switch, which software cannot lift. Without `sudo`
(a root password was set), run the commands as root after `su -`.

**Settings for a server.** Run these once, after the installation, in a root shell: `sudo -i`
(or `su -` if you set a root password). Prefixing each line with `sudo` does not work, because the
`>` redirections would still run as your user. The lid does nothing when closed, the machine never
suspends, Wi-Fi does not save power (which otherwise makes it drop out now and then), and the
screen goes dark after two minutes:

```sh
apt-get install -y iw smartmontools
mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\nHandleSuspendKey=ignore\nHandleHibernateKey=ignore\nIdleAction=ignore\n' \
  > /etc/systemd/logind.conf.d/cave-laptop.conf
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target
printf '#!/bin/sh\ncase "$IFACE" in wl*) /usr/sbin/iw dev "$IFACE" set power_save off || true ;; esac\n' \
  > /etc/network/if-up.d/cave-wifi-powersave
chmod 755 /etc/network/if-up.d/cave-wifi-powersave
echo 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT consoleblank=120"' > /etc/default/grub.d/cave-laptop.cfg
update-grub
```

Check the disk's own health: `smartctl -H /dev/sda` (an NVMe disk is `/dev/nvme0n1`; `lsblk`
lists the disks). It should say `PASSED`. If it does not, replace the disk before you rely on the
machine.

A Lenovo IdeaPad can keep a battery that is always plugged in at about 60 %, which makes it last
longer. If the file `/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode` exists,
still in the root shell:

```sh
echo 'w /sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode - - - - 1' > /etc/tmpfiles.d/cave-battery.conf
systemd-tmpfiles --create /etc/tmpfiles.d/cave-battery.conf
```

That sets it now. At boot the line may run before the laptop's driver has loaded and is then
skipped. On the tested machine the file read `1` after a restart, but whether the laptop kept the
setting or the line set it was not established: `cat` the file after a restart. If it reads
`0`, the line runs too early on that laptop; it then needs a udev rule that sets the file when the
driver loads, which this guide does not cover.

Then restart with `reboot`, and check that Wi-Fi came up by itself (`ip -4 addr`) and that
`iw dev wlp2s0 get power_save` says `off`. The settings were made on a Lenovo IdeaPad
110-15IBR with Debian 13 on 2 December 2026 and checked after a restart; the commands above
write the same files. Other laptops may name their flight-mode key and battery setting
differently.

**Bluetooth.** Many laptops' Wi-Fi cards have Bluetooth too, on the same antenna. The system does
not use it unless you set up [Bluetooth room sensors](bluetooth-sensors.md), and the provisioning
installs nothing for it until then. Before you use it, read [Wi-Fi and Bluetooth on one
card](bluetooth-sensors.md#7-wi-fi-and-bluetooth-on-one-card).

## 2. Give the server a fixed address

Everything reaches the server by its address: your browser, the phone app, and later the
VPN. In the FRITZ!Box open **Home Network**, **Network**, the tab **Network Connections** (German
interface: **Heimnetz**, **Netzwerk**, **Netzwerkverbindungen**), click the edit button (Bearbeiten)
beside the server and tick "Always assign this network device the same IPv4 address" (German: "Diesem
Netzwerkgerät immer die gleiche IPv4-Adresse zuweisen"). AVM's help page
[Netzwerkgerät immer die gleiche IP-Adresse von FRITZ!Box zuweisen lassen](https://ch.fritz.com/service/wissensdatenbank/dok/FRITZ-Box-4020/201_Netzwerkgerat-immer-die-gleiche-IP-Adresse-von-FRITZ-Box-zuweisen-lassen/)
has this for several models, and notes that the box gives a device the same address by default as long
as there are addresses left; the setting makes it a promise. If you intend to change the
FRITZ!Box's address range, do it now, before the install: [phone-and-remote.md](phone-and-remote.md#41-preparation)
explains why. Give the coordinator a fixed address too, once you have it.

## 3. Provision the host

The repository is not on the server yet, so copy one script there from your own checkout, and run
it as root. It installs what the system needs and creates the service user and directories. Look at
what it would do first:

```sh
scp scripts/provision-host.sh <your user>@<server>:
ssh <your user>@<server>
sudo ./provision-host.sh --dry-run   # prints what would be done, changes nothing
sudo ./provision-host.sh
```

It installs Docker Engine and the Compose plugin from Docker's package repository (checking its
signing key against the fingerprint Docker publishes, `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`),
Git, an SSH client and Python. It creates the service user `cave` (`--user NAME` chooses another;
its home is `/var/lib/cave-home`) and the directories `/opt/cave` (the checkout), `/var/lib/cave`
(the state, where everything the system keeps lives) and `/var/backups/cave`. It stops on a system
other than Debian 13 or Raspberry Pi OS 64-bit.

It also switches on the operating system's own updates: Debian's `unattended-upgrades` installs
the updates of Debian and of Docker's repository every morning, and reboots the server at 05:00
when one of them needs it. Its settings are in `/etc/apt/apt.conf.d/52cave-unattended-upgrades`;
[operations.md](operations.md#the-servers-own-updates) says why, what that means for the home, and
how to change it.

At its end it lists what follows. The nightly update and backup are not installed yet, and that is
expected: their units come with the repository, which you clone next, and **you run the script a
second time after that**. Run again, it only does what is still missing. The commands below use the user
name `cave`; use yours if you gave `--user`.

## 4. Get the code, and install the timers

The repository is public, so the server needs no key and no GitHub account: clone it over HTTPS,
as the service user, into the empty `/opt/cave`. The nightly update fetches its releases the same
way.

```sh
sudo -u cave -H git clone https://github.com/oxydonth/cave_system.git /opt/cave
cd /opt/cave
```

A server cloned before 23 November 2026, while the repository was private, fetches over SSH with
its deploy key. That keeps working while the key is listed on GitHub. To do without it, switch the
checkout to HTTPS, check that a fetch works, then delete the deploy key on GitHub (the
repository's **Settings**, **Deploy keys**) and on the server:

```sh
sudo -u cave git -C /opt/cave remote set-url origin https://github.com/oxydonth/cave_system.git
sudo -u cave -H git -C /opt/cave fetch --tags
sudo rm /var/lib/cave-home/.ssh/id_ed25519 /var/lib/cave-home/.ssh/id_ed25519.pub
```

Now the second run of the script, this time from the checkout. It finds the units in
`scripts/systemd/` and installs and starts the timers: the backup at 02:30 and the update at 03:30
(each with a few minutes of random delay), the recovery of an interrupted update at every
boot, and the watch every five minutes, which alerts you when the stack is down once you set
`CAVE_ALERT_URL` (step 6) and does nothing until then. It also installs the two parts of the
Install button in Home Assistant: the release check every 15 minutes, day and night, which tells
Home Assistant what an update would install and installs nothing, and the path unit
`cave-update-request.path`, which takes the requests Home Assistant leaves
([operations.md](operations.md#the-install-button-in-home-assistant)). The watch and the release
check run as the service user (the one given with `--user`), the others as root. The units do nothing until `.env` exists, which [creating the configuration](#5-create-the-configuration) does. [operations.md](operations.md) explains
what they do and what to do when one reports a failure.

The same run prepares the machine itself, on every server
([operations.md](operations.md#the-host-name-resolution-at-boot-and-the-battery)): from the next
boot on, Docker waits up to five minutes for a nameserver before it starts the stack, so that Home
Assistant does not start without name resolution on a server whose Wi-Fi comes up late or that
starts before the FRITZ!Box after a power cut; and `cave-power-guard.timer` looks every minute
whether the machine runs on its battery at 8 % or less, and if so shuts it down cleanly. On a
machine without a battery, a Raspberry Pi or a mini PC, the guard does nothing. The script's
line `battery guard: …` says what the guard sees: on a mini PC or a Pi it should not say `On
battery`; if it does, read [operations.md](operations.md#a-server-with-a-battery) before you go on.

Bluetooth it leaves alone. Its last part, `[9/9] Bluetooth`, says `adapter hci0 (USB 8087:0a2a): left alone` on a
machine with a Bluetooth adapter and `no adapter: nothing to do` on one without, and installs
nothing for it: Bluetooth is set up only for [Bluetooth room
sensors](bluetooth-sensors.md#2-bluetooth-on-the-server), when you run the script with
`--bluetooth`. It installs the command `cave-bluetooth` on every server, which says what the
machine has of Bluetooth.

Nothing of [a backup outside the home](offsite.md) is set up either: that is the option `--offsite`,
now or later.

```sh
sudo /opt/cave/scripts/provision-host.sh
systemctl list-timers 'cave-*'       # cave-backup, cave-power-guard, cave-release-check, cave-update and cave-watch
systemctl is-active cave-update-request.path   # active
```

A server installed before the watch or the Install button existed gets them the same way: run the
script again from the checkout after an update; it installs only what is missing. Until then
`./cave status` says `Install button: NOT SET UP` with what is missing, and Home Assistant shows a
repair with the same command.

The nightly update starts to install releases only after [the first-run setup](#8-first-run-setup): it needs the script token that
the first-run setup creates, and says so in the journal until then.

## 5. Create the configuration

```sh
cd /opt/cave
sudo -u cave ./cave init
```

`./cave init` needs only Python 3.11 or newer. It creates:

* the state directory (`/var/lib/cave`; `./cave init --data DIR` chooses another for a new install)
  with Home Assistant's `/config`, Zigbee2MQTT's and Mosquitto's data;
* `.env` (mode 0600) with every variable, generating the passwords and tokens;
* the broker's password file, kept in step with `.env`: one login for Home Assistant, one for Zigbee2MQTT, one for
  wmbusmeters and one for the broker's health check, each client given its own and the broker's access control
  list letting it use its own topics only ([The broker's logins](operations.md#the-brokers-logins)); the update
  completes the file when a release adds a login;
* an empty `tools/` directory, which Home Assistant mounts (Docker would otherwise create it as
  root, and a later update of the checkout would fail);
* a starter `cave/heating.yaml` with no rooms, and its applied copy.

It changes nothing that already exists, so it is safe to run again; a variable missing from `.env`
is appended.

## 6. Fill in `.env`

Edit it as the service user, who owns it: `sudo -u cave editor /opt/cave/.env`. Most of it you
leave alone.

| Variable | What to do |
|---|---|
| `CAVE_DATA`, `TZ` | Leave. `TZ` is `Europe/Berlin`. |
| `CAVE_MQTT_USER`, `CAVE_MQTT_PASSWORD`, `CAVE_MQTT_Z2M_PASSWORD`, `CAVE_MQTT_WMBUS_PASSWORD`, `CAVE_MQTT_HEALTH_PASSWORD`, `CAVE_Z2M_FRONTEND_TOKEN` | Leave; generated. `CAVE_MQTT_USER` stays `cave`: the broker's access control list names that login, and `./cave check` and `./cave up` refuse another. |
| `CAVE_HA_OWNER_NAME`, `CAVE_HA_OWNER_USER`, `CAVE_HA_OWNER_PASSWORD` | Change the name and user name if you like; the password is generated. This is the account you log in with. |
| `CAVE_FRITZ_HOST`, `CAVE_FRITZ_USER`, `CAVE_FRITZ_PASSWORD` | Set them if you use FRITZ! thermostats or want presence from the FRITZ!Box: the box's address, best its name `fritz.box`, and a user you created for Home Assistant: [the FRITZ!Box user](#the-fritzbox-user), below, says how. Do it first, because the setup in step 8 needs it. Leave them empty otherwise; both integrations are then left out. |
| `CAVE_Z2M_SERIAL_PORT`, `CAVE_Z2M_ADAPTER` | The coordinator, once you have one: `tcp://<address>:6638` for a network coordinator, and the driver `ember` (the default, for the SLZB-06MG24) or `zstack`. The coordinator itself has to be set up first, following its maker's manual, to serve Zigbee over Ethernet on that port; that is not verified here. |
| `COMPOSE_PROFILES` | `zigbee` once the coordinator is connected and its address is in; empty before. |
| `CAVE_AUTO_UPDATE` | `1`: the nightly timer installs new releases. `0`: manual only. |
| `CAVE_UPDATE_RESTART` | Empty: an update restarts only the services that run something the release changes. `all`: every update stops and starts the whole stack ([operations.md](operations.md#what-an-update-restarts)). |
| `CAVE_BACKUP_DIR`, `CAVE_BACKUP_KEEP`, `CAVE_BACKUP_KEEP_WEEKS`, `CAVE_BACKUP_KEEP_MONTHS`, `CAVE_BACKUP_COPY_TO` | Where backups go, how many days', weeks' and months' newest ones are kept (14, 4, 3), and an optional second place. Set the last one: a backup on the same disk does not survive the disk. [operations.md](operations.md#backups) says how. |
| `CAVE_ALERT_URL` | Optional, empty by default: then nothing leaves the server. Set it to a topic of an [ntfy](https://ntfy.sh) server, `http://<ntfy server>/<topic>`, and the server posts a short alert there when the stack has been down for 15 minutes (and when it is back), or an update, backup or restore needs you, or the server has not followed the releases for three days, also while Home Assistant is down. An ntfy server on the home network keeps everything local; a public one (ntfy.sh) receives the server's name and the stack's state, and anyone who knows the topic can read them. A token goes into the URL, `http://:<token>@<ntfy server>/<topic>`; write the value in single quotes if it contains `#` or `$`. [operations.md](operations.md#alerts-without-home-assistant) says what is sent and when. |
| `CAVE_SILENCE_URL` | Optional, empty by default: no alarm. A topic on an ntfy server **outside the home**, such as `https://ntfy.sh/<a long random name>`; the server reports there every 15 minutes, and your phone is told 60 to 75 minutes after the power or the internet went. Test it with `./cave watch --silence-test`. What it does, what the service learns: [server-silent.md](server-silent.md#the-whole-home-is-silent). |
| `CAVE_WEATHER_LOCATION` | Optional, empty by default: then no weather, and nothing is sent. Set it to `<latitude>,<longitude>,<elevation>` for the outdoor temperature from Met.no, which the summer mode and the costs use; `./cave bootstrap` rounds it to about a kilometre before anything is stored or sent. [The weather location](#the-weather-location), below, says how to find the three values and what goes to Met.no. |

`.env.example` lists every variable with its documentation.

### The FRITZ!Box user

Home Assistant reaches the FRITZ!Box with one login, the one in `.env`, for two integrations:
**FRITZ!SmartHome**, through which the FRITZ! thermostats come in, and **FRITZ!Box Tools**, which
tells the heating whose phone is at home. Heating needs only the first. Do this before
`./cave bootstrap`, in the FRITZ!Box's web interface (usually `http://fritz.box`). The steps are
those of Home Assistant's documentation for the two integrations
([FRITZ!SmartHome](https://www.home-assistant.io/integrations/fritzbox/),
[FRITZ!Box Tools](https://www.home-assistant.io/integrations/fritz/)), which gives the menu names in
English; the German interface names them differently, and that is not checked here.

1. Create a user for Home Assistant: **System**, **FRITZ!Box Users**, **Users**, **Add User**.
   Give it the permission **Smart Home** (FRITZ!SmartHome needs it) and **FRITZ!Box Settings**
   (FRITZ!Box Tools needs it). Put its name and password into `CAVE_FRITZ_USER` and
   `CAVE_FRITZ_PASSWORD`, and the box's address into `CAVE_FRITZ_HOST`: best its name,
   `fritz.box`, which stays right when the box gets another number. An address such as
   `192.168.178.1` or a URL works too; take the address when the server uses another name server
   than the box.
2. For FRITZ!Box Tools only: **Home Network**, **Network**, **Network settings**, **Access Settings
   in the Home Network**, switch on **Permit access for apps** (TR-064) and **Transmit status
   information over UPnP**.

`./cave bootstrap` sets up FRITZ!SmartHome first and FRITZ!Box Tools after it, both after every
other step, so that a box that refuses costs nothing else. It never removes either integration,
because you may have added one yourself, and on every run it looks again at what exists.

The entries keep the address you gave: this system switches Home Assistant's own search for such
devices (`ssdp`) off. `sudo -u cave ./cave status` shows a line `FRITZ!Box` when an entry has another
address than `.env`. If the box ever gets another address, change it in both places: in `.env`, and
under **Settings**, **Devices & services**, the integration, the entry's menu, **Reconfigure**.

Some integrations that you may add yourself, those of several televisions and loudspeakers, switch
that search on again. If Home Assistant has then discovered the box by itself (a "Discovered" card
under **Settings**, **Devices & services**), the bootstrap removes the box's
cards once both integrations are set up from `.env`, and says so: setting a card up as well would
add the box a second time. It recognises the box's FRITZ!Box Tools card by its address, which it
compares with `CAVE_FRITZ_HOST` after resolving both (a name such as `fritz.box`, an address or a
URL), and the FRITZ!SmartHome card by the device ID that card shares with it. Another FRITZ!
device that Home Assistant discovered, such as a second FRITZ!Box or a repeater, keeps its card,
and the bootstrap says so in a note on every run: set it up yourself if you want it in Home
Assistant, or ignore it there. A card it cannot tell (when `CAVE_FRITZ_HOST` does not resolve, or
there is no FRITZ!Box Tools card of the box to tell a FRITZ!SmartHome card by) is left alone with
the same note; if it is your box, dismiss it. The cards are looked at only in a run in which
FRITZ!SmartHome, and FRITZ!Box Tools unless you left it out, are set up; in any other run they
stay, without a note. With FRITZ!Box Tools left out, its card stays without a note (it is yours to
set up or dismiss), and the box's FRITZ!SmartHome card is still recognised by it and removed.

When FRITZ!Box Tools cannot be set up, `./cave bootstrap` exits 0, and its last line is

``Presence from the FRITZ!Box is not set up: FRITZ!Box Tools is missing, because <reason>. Heating works without it. What to change in the box: docs/install.md, "The FRITZ!Box user". The next `./cave bootstrap` looks again.``

| `<reason>` | What to change |
|---|---|
| `Home Assistant cannot reach the FRITZ!Box's TR-064 interface (access for apps switched off in the box, or not the box's address)` | **Permit access for apps** (step 2), and the address. The line above it says whether Home Assistant answered at all: a box that does not answer is this case too |
| `the FRITZ!Box refused the user CAVE_FRITZ_USER for FRITZ!Box Tools (its password, or a missing permission FRITZ!Box Settings)` | The password, and the user's permission **FRITZ!Box Settings** |
| `the FRITZ!Box does not transmit status information over UPnP` | **Transmit status information over UPnP** (step 2) |
| `its setup in Home Assistant ended in a way the bootstrap does not know` | Home Assistant's own words, in the line above; then add FRITZ!Box Tools under **Settings**, **Devices & services** to see the form |
| `its entry exists, but Home Assistant does not load it` | Home Assistant's own message on the integration's page |
| `the FRITZ!Box that Home Assistant discovered is ignored there` | Someone clicked "Ignore" on the discovered box. Show the ignored integrations on the integrations page (its filter), stop ignoring FRITZ!Box Tools, and run `./cave bootstrap` again (the labels are not checked here) |

When FRITZ!SmartHome cannot be set up, `./cave bootstrap` exits 1. Its last line is

``cave: FRITZ!SmartHome is not set up, so Home Assistant has no FRITZ! thermostats; why, and what to check in the FRITZ!Box, is above and in docs/install.md, "The FRITZ!Box user". Everything else is set up. Running `./cave bootstrap` again tries again.``

and the reason is in the line above it, which starts
`bootstrap failed: everything else is done (...), but FRITZ!SmartHome is not set up: <reason>`:

| `<reason>` | What to change |
|---|---|
| `the FRITZ!Box refused the user CAVE_FRITZ_USER or its password` | The user name and password in `.env` against the user in the box |
| `the FRITZ!Box let the user in, but not to its Smart Home devices` | The user's permission **Smart Home** |
| `Home Assistant cannot reach the FRITZ!Box at CAVE_FRITZ_HOST` | The address in `CAVE_FRITZ_HOST` |
| `the FRITZ!Box at CAVE_FRITZ_HOST did not answer Home Assistant in time` | The address, and whether the box is up |
| `its entry exists, but` ... `not loaded` (with Home Assistant's state of it) | Home Assistant's own message, under **Settings**, **Devices & services**, FRITZ!SmartHome |
| `Home Assistant discovered the FRITZ!Box and someone chose to ignore it` ... | As for FRITZ!Box Tools above: stop ignoring FRITZ!SmartHome, then run `./cave bootstrap` again |

Which of these a real FRITZ!Box gives for which mistake is read in Home Assistant's code
(the `config_flow.py` of its `fritzbox` and `fritz` integrations), not confirmed
without a real box: a wrong password for FRITZ!Box Tools, for instance, reaches Home Assistant as
an error of its own, which the bootstrap reads as a refused login. In every case everything else is
set up (the rooms' schedules, the script token, MQTT), and `./cave bootstrap` run again after the
change looks again. Without presence the heating treats the home as always occupied; with
FRITZ!SmartHome missing there are no thermostats, which is why that one is an error.

A **USB** coordinator also has to be passed into the Zigbee2MQTT container. Create
`compose.override.yaml` next to `compose.yaml` (Compose merges it automatically; it is not tracked):

```yaml
services:
  zigbee2mqtt:
    devices:
      - /dev/serial/by-id/usb-EXAMPLE-if00:/dev/serial/by-id/usb-EXAMPLE-if00
```

### The weather location

`CAVE_WEATHER_LOCATION` gives the system the outdoor temperature, from Met.no, the Norwegian
Meteorological Institute, through Home Assistant's own Met.no integration. The heating's automatic
summer mode uses it once `heating.yaml` names it as `outdoor_temperature`, and so can the costs'
estimate ([concept section 5.7](concept.md#57-outdoor-temperature-and-the-automatic-summer-mode)).
It is optional, and the heating works without it. Leave it empty, the default, and no Met.no entry
is made and nothing is sent.

It is three numbers, separated by commas, each with a point as its decimal separator: the latitude
and the longitude in degrees, and the elevation in metres above sea level. All three are required:

```sh
CAVE_WEATHER_LOCATION=52.52,13.40,34
```

(That is the centre of Berlin; write your own.)

* **Latitude and longitude:** right-click your home on a map. On
  [openstreetmap.org](https://www.openstreetmap.org) choose "Show address"; the coordinates are
  at the top of the result, latitude first. Two decimals are enough.
* **Elevation:** the elevation matters. Met.no corrects its temperature with it, and without it
  would give the temperature at sea level, about 0.65 °C warmer for every 100 m that the home lies
  higher (concept section 5.7); for most of Germany that is 1 to 3 °C, as wide as the band between
  the summer mode's two thresholds. In a flat town the town's elevation is close enough: German
  Wikipedia gives it for every municipality as "Höhe", in metres above sea level ("m ü. NHN"). In
  a hilly town read it at your street on a topographic map, such as
  [OpenTopoMap](https://opentopomap.org), whose contour lines are in metres.

`./cave bootstrap` reads the variable before it changes anything. A value that is not three
numbers (a missing elevation, a comma as decimal separator), a latitude outside -90 to 90, a
longitude outside -180 to 180 or an elevation outside -500 to 9000 m is refused with a message
that names the variable and what is wrong, but not the value; nothing is changed then.

Before anything goes to Home Assistant, the bootstrap rounds latitude and longitude to two
decimals, about 1.1 km north to south and 0.7 km east to west in Germany, and the elevation to
10 m; a half is rounded away from zero, on the number as written (52.525 becomes 52.53, 45 m
becomes 50 m). Only the rounded values are passed on, stored and printed. The value as you wrote
it stays in `.env`, which is in every backup; write the rounded values there yourself if nothing
more precise should be kept at all. Then the bootstrap

* creates a Met.no entry titled `cave_system Met.no` through the integration's own form, with the
  rounded values; that title is how it recognises its own entry;
* waits for it to load, as long as it waits for every other integration (90 s), and names its
  entity `weather.cave_outdoor`. Run again, it makes sure of that name. If the entity ID is taken
  by another entity, the bootstrap leaves it and says so;
* when the variable changed, removes its entry, which removes the entity, and creates it again
  for the new location. It never moves the entry: Met.no derives the entity's unique ID from the
  location, so a moved entry would get a second entity and leave `weather.cave_outdoor` behind.

**What is sent.** Home Assistant asks Met.no for the forecast when the entry is set up or reloaded,
and then about every three to four hours: it refreshes the entity every 55 to 65 minutes, but asks
Met.no only once the answer it holds is three hours old and Met.no's `Expires` time has passed
(`PyMetno` 0.14); the refreshes in between read the answer it holds. Each request is an HTTPS
request to Home Assistant's own address at Met.no,
`https://aa015h6buqvih86i1.api.met.no/weatherapi/locationforecast/2.0/complete`, with the
parameters `lat`, `lon` and `altitude`, the rounded values, and Home Assistant's user agent.
Nothing else of the home. Met.no stores the request in its logs with the home's public IP
address, so together with the coordinates it learns where the request came from; Met.no
recommends a proxy to anyone who must not show the address, and this system builds none. The
current temperature is Met.no's forecast for the present hour at that place and elevation: a
model value, not a measurement.

**When a request fails** later, the entity `weather.cave_outdoor` is unavailable until one
succeeds. The heating then asks Home Assistant every five minutes to update it, and each time
Home Assistant asks Met.no again if its wait after the last failure is over: a minute after the
first failure, doubling with each further one up to about an hour. So after a short outage the
outdoor temperature is back within minutes instead of about an hour.

**When Met.no cannot be reached** while the bootstrap runs, the entry is made all the same, but it
does not load and has no entity yet. The bootstrap says so in a warning and still ends without an
error, because the heating does not need it. Home Assistant tries again by itself, after 5 seconds
and then twice as long each time up to every 10 minutes, each time asking Met.no; once it loads,
its entity is `weather.cave_system_met_no`, named after the entry's title, and the next
`./cave bootstrap` renames it to `weather.cave_outdoor`.

**When the bootstrap is interrupted** (the connection drops, or it is stopped) just after Home
Assistant made the entry and before the bootstrap gave it its title, the entry keeps the title
Home Assistant gave it, `Met.no (<latitude>, <longitude>)` with the rounded values. It sends only
the rounded location, but the next run takes it for an entry added by hand: it leaves it, reports
it, and reports that Home Assistant refused its own entry as `already_configured`. The weather then
comes from that entry under its own entity ID, not `weather.cave_outdoor`, so the heating does not
see it. To put it right, delete the entry `Met.no (…)` under Settings, Devices & services, Met.no,
and run `./cave bootstrap` again.

**What the rounding does not cover.** Home Assistant lets you move the entry on its map (Settings,
Devices & services, Met.no, the entry's options) and add another Met.no entry by hand. Either sends
the location as typed, not rounded, and the bootstrap cannot prevent it; it reports both on every
run, without printing their locations. (The labels of Home Assistant's pages are not checked here.)

* An entry moved on the map: its location has more than two decimals, or its elevation is not a
  multiple of 10 m, so the bootstrap knows it was not its own values and leaves it. The move also
  left `weather.cave_outdoor` without its entity, so the outdoor temperature is unavailable and the
  summer mode switches nothing. To put it right, delete the entry `cave_system Met.no` under
  Settings, Devices & services, Met.no, and run `./cave bootstrap`: it creates the entry again,
  rounded.
* An entry with another title was added by hand, or by Home Assistant's onboarding when that was
  completed in the browser with a home location: then it follows the home's exact location. (The
  bootstrap completes onboarding before any home location exists, so that this entry is never
  made.) The bootstrap never touches such an entry. If one sits at the same rounded location as
  `CAVE_WEATHER_LOCATION`, Home Assistant refuses the bootstrap's own as `already_configured`, and
  the bootstrap says so and creates nothing. Delete the hand-made entry to stop it sending, and
  run `./cave bootstrap` to have the bootstrap's own.

**To leave it empty**, or to stop it later: empty the variable (`CAVE_WEATHER_LOCATION=`) and run
`./cave bootstrap`. It removes its entry `cave_system Met.no`, and with it the requests; entries
added by hand stay, and are reported.

## 7. Check and start

```sh
cd /opt/cave
sudo -u cave docker compose pull    # fetches the images; about 2 GB the first time
sudo -u cave ./cave check           # validates compose.yaml, the radio settings and Home Assistant's configuration
sudo -u cave ./cave up              # creates the containers and waits until they are healthy
sudo -u cave ./cave ps
```

`./cave up` recreates the containers every time, because the code is mounted from the checkout and
a changed checkout takes effect only that way. "Healthy" means every container of the active profiles
runs and passes its Docker health check; Home Assistant's check also needs its log to say that it
finished starting, so `./cave up` does not report healthy while Home Assistant is still starting.
The first start of a Raspberry Pi takes several minutes. Home Assistant is then at
`http://<server>:8123`. On ARM64 the images, the stack, first-run setup and the demo are tested once
a week and before every change of an image (operations.md, [The ARM64 run](operations.md#the-arm64-run)), on GitHub's ARM64
machine rather than on a Pi; if `./cave up` gives up while Home Assistant is still starting on a
Pi, run it again with `--timeout 900` and report how long it took.

Without a coordinator the stack starts without Zigbee2MQTT. Once you have one, set
`CAVE_Z2M_SERIAL_PORT`, `CAVE_Z2M_ADAPTER` and `COMPOSE_PROFILES=zigbee` in `.env`, run
`./cave up` again, and open Zigbee2MQTT's web page at `http://<server>:8080`: it asks for
`CAVE_Z2M_FRONTEND_TOKEN`.

## 8. First-run setup

Until the owner account exists, anyone on the network who opens `http://<server>:8123` can
complete Home Assistant's onboarding and become its owner. So run this right after the first
`./cave up`, and do not open the page in a browser before:

```sh
sudo -u cave ./cave bootstrap
```

It waits until the stack is healthy (`--timeout SECONDS`, default 300), then sets Home Assistant up
without a browser:

* the owner account from `CAVE_HA_OWNER_NAME`, `CAVE_HA_OWNER_USER` and `CAVE_HA_OWNER_PASSWORD`,
  and the rest of onboarding, so the web UI opens with a normal login;
* Home Assistant's time zone (from `TZ`), metric units, country Germany and currency euro, once:
  later changes in the UI are kept, and a time zone that differs from `TZ` is pointed out;
* the MQTT integration, connected to the broker with `CAVE_MQTT_USER` and `CAVE_MQTT_PASSWORD`;
* FRITZ!SmartHome and FRITZ!Box Tools, if `CAVE_FRITZ_HOST`, `CAVE_FRITZ_USER` and
  `CAVE_FRITZ_PASSWORD` are set (the host as `fritz.box`, an address, or a URL), last, after
  everything else: [the FRITZ!Box user](#the-fritzbox-user) says what its last line means when the
  box refuses one of them;
* Met.no, if `CAVE_WEATHER_LOCATION` is set, rounded to about a kilometre, with its entity
  `weather.cave_outdoor`; [the weather location](#the-weather-location) says what it makes, what
  is sent, and what it reports;
* a schedule helper for every room in the applied `cave/heating.yaml` that names one, with a default
  week (Monday to Friday 06:00-08:00 and 17:00-22:00, Saturday and Sunday 08:00-22:00; on means
  comfort), which you edit in the UI under Settings, Devices & services, Helpers. It never touches a
  schedule that exists. There are no rooms yet, so none is made now: after you describe rooms in
  [pairing.md](pairing.md), run `./cave apply`, then `./cave bootstrap` again;
* the script token, a long-lived access token named `cave-scripts` of the owner account, in
  `CAVE_DATA/homeassistant/.cave/token` (mode 0600), which `apply`, `status`, `update` and the
  health check use;
* and it removes the integrations Home Assistant's onboarding adds by itself (Radio Browser, Google
  Translate text-to-speech, Shopping list): this system keeps nothing that reaches the internet
  when used. Only the entries onboarding created; the same integration added by you later stays.
* and it removes the example areas its onboarding creates (Living Room, Kitchen, Bedroom) while
  they are unused, so that only the rooms' own areas remain (the heating places each room in an
  area named like the room). An example area stays when you changed it (its name or icon, or gave
  it a floor, alias, picture, label, or temperature or humidity sensor), or when Home Assistant's
  search finds something that uses it: a device or entity in it, or an automation or script aimed
  at it. A dashboard card that names the area does not count, because the search does not look at
  dashboards. An example area you empty later goes at the next run.

It takes the one lock that `apply`, `update`, `backup` and `restore` also take. If it says that another
command holds the lock (the nightly backup or update is running), wait for it and run it again; if it
says "not bootstrapping" because an update is interrupted or a restore stopped half-way, that is
something [operations.md](operations.md#a-notification-arrived-what-now) describes. Nothing was changed
either way. On a fresh install neither happens.

Run it again whenever you like: it changes only what is missing, and an interrupted run is finished
by the next. It repairs a deleted or revoked script token and changes the MQTT login to the one in
`.env` if that changed. The owner's password in `.env` is used to create the account and, later,
only to log in when the script token has to be renewed. If you change the password in Home
Assistant, put the same into `.env`, or a token renewal stops with a message saying so.

**If you already created the owner account in the browser**, set `CAVE_HA_OWNER_NAME`,
`CAVE_HA_OWNER_USER` and `CAVE_HA_OWNER_PASSWORD` in `.env` to that account's name, user name and
password first: the bootstrap logs in with them, and stops with a message naming the user name
when Home Assistant refuses the login. It then also removes the Radio Browser, Google Translate and
Shopping list entries your onboarding created. Its unused example areas go only if the browser was
set to English: onboarding names them in the browser's language (Wohnzimmer, Küche, Schlafzimmer in
German), and the bootstrap knows only the English names its own onboarding uses. Delete an unused
one yourself under **Settings**, **Areas, labels & zones**.

## 9. Log in and look around

Open `http://<server>:8123` and log in with `CAVE_HA_OWNER_USER` and `CAVE_HA_OWNER_PASSWORD`:

```sh
sudo -u cave grep '^CAVE_HA_OWNER' /opt/cave/.env
```

Save the password in your password manager. The sidebar has **Heizung**, the heating dashboard at
`/cave-heating`. At this point it is only a placeholder: one view with the text "No rooms yet.
Describe them in `cave/heating.yaml` and run `./cave apply`." That is right. The real dashboard, with
a Rooms and a Maintenance view, appears when [pairing.md](pairing.md#apply-it) has you run
`./cave apply` for the first rooms. Run
`sudo -u cave ./cave status` to see the state in one place: the installed release, whether the
stack is healthy, the last update and backup, and whether `heating.yaml` has changes that were not
applied.

## What to do next

| | Guide |
|---|---|
| Pair the thermostats and sensors, describe the rooms, apply them | [pairing.md](pairing.md) |
| The phone app, notifications, presence, access from outside | [phone-and-remote.md](phone-and-remote.md) |
| Before the first message comes: hide the messages' texts on a locked phone | [dashboard-and-notifications.md](dashboard-and-notifications.md#what-a-locked-phone-shows) |
| Check what only real hardware can show | [hardware-acceptance.md](hardware-acceptance.md) |
| Updates, backups, restoring, what to do when one fails | [operations.md](operations.md) |
| The dashboard and the notifications | [dashboard-and-notifications.md](dashboard-and-notifications.md) |
| What else there is to set up: **Extras** in the sidebar of an administrator lists every optional part, whether it is on and where it is set | [dashboard-and-notifications.md](dashboard-and-notifications.md#the-page-extras) |
| Optional: what the heating costs, from the allocators' readings and the bill; note the readings from the first month on | [costs.md](costs.md) |
| Optional, and deprecated for the moment: the garage door, opened from the dashboard and on arrival. Without `cave/garage.yaml` nothing of it exists; do not add a Shelly in Home Assistant before its guide says so | [garage-door.md](garage-door.md) |
| Optional: cooling with a Midea PortaSplit, by the room's temperature and a schedule, quiet at night, off while nobody is home. Without `cave/cooling.yaml` nothing of it exists; add the unit in Home Assistant only as its guide says, because the one cloud login has a fallback that is easy to get wrong | [cooling.md](cooling.md) |
| Optional: lamps on Shelly Plug M Gen3 plugs, switched from the dashboard and the phone, and off when nobody is home. Without `cave/lamps.yaml` nothing of it exists; set each plug up on its own page, as its guide says, before you add it in Home Assistant | [lamps.md](lamps.md) |
| Optional: a notification when the washing machine or the dryer is done, from a smart plug that measures its power, which nothing switches. Without `cave/laundry.yaml` nothing of it exists; switch off the plug's own timers and standby switch-off first, as its guide says | [laundry.md](laundry.md) |

## The other commands

| Command | Does |
|---|---|
| `./cave down` | Stops and removes the containers; the state is kept |
| `./cave restart [service...]` | Restarts services and waits until healthy |
| `./cave ps` | Shows the containers and their health |
| `./cave logs [-f] [--tail N] [service...]` | Shows service logs |
| `./cave version` | Prints the release that is checked out and the image versions |
| `./cave help [command]` | Lists the commands |

## Things to know

* The broker listens on `127.0.0.1:1883` and on the Compose network only; its password file is
  `CAVE_DATA/mosquitto/passwd`, with a login for every client ([The broker's
  logins](operations.md#the-brokers-logins)). To change Home Assistant's password, edit
  `CAVE_MQTT_PASSWORD` in `.env` (or
  empty it, to have a new one generated), run `sudo chown -R cave: /var/lib/cave/mosquitto` (the
  broker's container takes ownership of its data directory), then `./cave init`, which writes the
  password file again, `./cave up`, and `./cave bootstrap`, which gives Home Assistant's MQTT
  integration the new login. Change the broker login only this way: once the broker has started,
  `init` cannot read the password file and relies on a record of what it wrote, so a file changed by
  hand would go unnoticed. Each other client has a login of its own, which `compose.yaml` gives it
  alone, and the access control list `mosquitto/acl` lets each login use only its client's topics
  ([The broker's logins](operations.md#the-brokers-logins), which also says how a new client gets one).
* Zigbee2MQTT generates this home's network key the first time it starts and keeps it in
  `CAVE_DATA/zigbee2mqtt/configuration.yaml`. The nightly backup contains it. Without the key every
  Zigbee device has to be paired again.
* Files that containers create in the state directory belong to root.
* `./cave init` never overwrites `cave/heating.yaml`, and `./cave apply` is the only way a change
  to it takes effect.
