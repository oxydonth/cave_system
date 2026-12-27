# Threat model

What the system protects, from whom, and what each boundary rests on. It belongs to
[work package 54](work-packages/054-penetration-test.md); what was tried and found is in
[the report](reviews/pentest.md), and what you check at home is in
[your checklist](hardware-acceptance.md#security). What protects each part in detail is
[concept section 10](concept.md#10-security-and-privacy). What to do when a secret has leaked or a phone is
lost, and where every secret lies, is in [when-a-secret-leaks.md](when-a-secret-leaks.md).

If you find a weakness, report it privately, as [SECURITY.md](../SECURITY.md) says, and not in an
issue. The report describes a weakness only once its fix is installed.

## What is protected

An attacker must not be able to

- open the garage door,
- leave the flat without heating in frost,
- learn when the home is empty,
- take over the server,
- have the server install a release that is not the owner's,
- get the secrets: `.env`, and the logins, tokens and keys in Home Assistant's state.

## The attackers

They are the table "The attackers and their ways" of
[work package 54](work-packages/054-penetration-test.md): from a device on the home network without
a login to someone who only watches.

## The boundaries

The map is the architecture review's
([area 12](reviews/architecture.md#12-trust-boundaries-and-data-flows)); a
[second review](reviews/architecture-2.md) followed on 27 December 2026. What each boundary rests on:

| Boundary | Rests on |
|---|---|
| The internet to the server | No port is opened; remote access is the FRITZ!Box VPN |
| The server to GitHub | The server installs only a release tag whose commit is on `main`; `main` takes a change only through a pull request with `ci-ok` |
| The server to the image registries | Every image is pinned by tag and digest |
| People to Home Assistant | A login, on the home network or through the VPN. Installing an update and the integrations' administrative services require an administrator |
| Devices to Home Assistant | How long a state counts is set per rule (concept sections 5.4, 13.3 and 14.3) |
| The broker | A login per client and an access control list; it listens on localhost and the Compose network only |
| The allocators' radio | Only the flat's own numbers are kept; the rest is discarded unread |
| The containers to the server | Each has only the capabilities it needs and can gain none ([operations.md](operations.md#the-containers-rights)) |
| Home Assistant's container to the server | Besides its own state, one request directory: the server takes a request by renaming it, opens only a regular file, checks it strictly and runs nothing named in it |
| A person's edits to the integrations | The integrations read only the applied copy, which a validator accepted |

### Sources outside the system

What somebody or something outside the system can write into it, and what follows from that at most.
How each is checked is in the second table of
[concept section 10.1](concept.md#101-what-leaves-the-home-and-what-comes-in). A package that adds a
source, or an optional file, adds its row.

| Source | Who can write to it | What it can change at most | What bounds it |
|---|---|---|---|
| The parcels' mailbox (`parcels.yaml`) | Whoever sends a mail to it or forwards one | The list of parcels, and its line on the TV | Known senders, closed patterns, a fixed vocabulary; it opens no link and is the condition of nothing else (P2 to P5) |
| The calendar of the holidays (`heating.yaml`) | Whoever has the calendar, or may write to it | The holiday: rooms at the holiday temperature, and the warm-up | A title that must match, a calendar of its own, a message when one begins with somebody home, the end button, frost and mould protection as ever (H1 to H7) |
| The calendar of the public holidays (`heating.yaml`) | Home Assistant's own Holiday integration, on the server | On a weekday the rooms follow the Sunday of their schedule | All-day events only, sixty days ahead (DO1, DO2) |
| The bin days' calendar and the city's form (`bins.yaml`) | The city | The dates in the messages about the bins | One host, bounds on time and size, a complete calendar that agrees with the dates before it (T2, T5, T8, T10) |
| Weather warnings and pollen (`dwd.yaml`) | The German weather service | A message, a chip and a line in two other messages | A table of codes and regions, plausible times; nothing that switches reads them (U1, U9, U11, U13 to U19) |
| The outdoor temperature and the forecast (`heating.yaml`) | Met.no, or a sensor of the home | The season: the heating goes off for summer | A sustained warm spell, a reading that is not old, a change by hand that holds, frost protection of the thermostats (section 5.7) |
| The camera maker's cloud (`cameras.yaml`) | The maker, and whoever has the account | A message about a movement; the system switches its detection there | A movement decides nothing else and never counts as somebody home (C5 to C7) |
| The TV and its app for messages (`tv.yaml`) | The TV; the app takes messages from every device on the home network | A title on the dashboards; the lamp that a film dims | Titles are cut and shown as text, the TV decides nothing about who is home (F4, F6, F13); the screen shows only a closed list of texts of this system (F14) |
| The Wi-Fi's list of devices (`heating.yaml`) | Whoever joins the Wi-Fi | One question a day, whether a guest is staying, which shows the phone's name as its owner chose it | It switches nothing; only listed entities count as presence; the name is one line of at most 40 characters, escaped where Markdown is read (G13 to G17) |
| The phones' app (`heating.yaml`, `garage.yaml`) | Whoever has a phone that is signed in | Who counts as at home; the answer to a message; and whatever its login may do (concept 10.1) | The phone's login, which Home Assistant can end; the door opens by itself only under every condition of its rule (sections 5.4 and 13.4); an answer counts only for a message that was sent (15.3) |
| The ntfy servers (`CAVE_ALERT_URL`, `CAVE_SILENCE_URL`, the plug's script) | Whoever knows the topic | What the ntfy app shows; nothing in the system | A long random topic or a token; of an answer only two values are used (section 10) |
| The lamps' remote and plugs (`lamps.yaml`) | Whoever has the remote, or the plugs' password | The lamps | The remote's key, the plugs' password; a lamp is never the garage door (B4, B6) |
| The door's relay and contact (`garage.yaml`) | Whoever has the relay's password | The door | A password, no cloud; the rules sit in the controller (sections 13.3 and 13.4) |
| The air conditioner (`cooling.yaml`) | Whoever has the unit's key or stands at it | What the unit does | The key; a change at the unit holds for a bounded time (section 14.3) |
| The plugs of the machines (`laundry.yaml`) | Whoever has the plugs' password | The laundry's messages | The laundry only reads and never switches a plug (L1) |
| The allocators' radio and their readings (`costs.yaml`) | Every transmitter in range; whoever types a reading | The costs shown | Only the flat's own numbers with their key, plausible readings; the costs write nothing to the heating (K1) |
| Batteries' levels (`batteries.yaml`) | The devices | A message and a list | It only reads |
| The shopping list and the appointments (`household.yaml`) | Everybody with a login; for an appointment whoever may write to the calendar or send an invitation to it | An entry or an appointment on the dashboards; a picture in a note is fetched by the browser | Shown as text, a note as Markdown; on the wall only the list's number, and an appointment only if the file says so; no calendar of the heating; it decides nothing (section 24) |
| The floor plan (`plan.yaml`) | Nobody but the household | What the page shows | It has no source outside |

## What the design trusts

| Trusted | Source |
|---|---|
| Every logged-in user with the heating | The owner's decision; concept section 10 |
| Every logged-in user with the garage door | By design, concept section 10 |
| Every logged-in user with every other entity: cooling, lamps, the TV, the camera's live picture | By design, concept section 10.1: Home Assistant has no rights per entity |
| Home Assistant and Zigbee2MQTT with the Zigbee topics and the discovery prefix they share | By design, concept section 10 |
| The server's service user, like root | By design, [operations.md](operations.md), "What this means for security" |
| Home Assistant's container, like root, where the owner links the Bluetooth override | By design, concept section 10 |
| The owner's account at GitHub | It is protected by its own login ([your checklist](hardware-acceptance.md#security)) |

Which service outside the home learns what is listed in
[concept section 10.1](concept.md#101-what-leaves-the-home-and-what-comes-in).

Which services of the integrations require an administrator is the table
`security/service-access.yaml`; a test compares it with the code. The table also holds the actions
`imap.*` of Home Assistant's own IMAP integration (`imap.fetch`, `imap.fetch_part`, `imap.seen`,
`imap.move`, `imap.delete`), which `cave_parcels` limits to administrators and calls without a
user. That holds in every home that has the integration, with or without parcels, and for every
IMAP entry, also one used for something else ([parcels.md](parcels.md)).

## Severities

They say what a weakness lets an attacker do. They are neither the scanners' scale (work package
53) nor the architecture review's.

| Severity | Meaning |
|---|---|
| high | A door that opens, root on the server, or a release installed without the owner's account |
| medium | No heating in frost, a sign of when the home is empty, a stolen secret, or an administrator's action by somebody who is none |
| low | Everything else |
