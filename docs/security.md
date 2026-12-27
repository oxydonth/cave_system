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
([area 12](reviews/architecture.md#12-trust-boundaries-and-data-flows)). What each boundary rests on:

| Boundary | Rests on |
|---|---|
| The internet to the server | No port is opened; remote access is the FRITZ!Box VPN |
| The server to GitHub | The server installs only a release tag whose commit is on `main`; `main` takes a change only through a pull request with `ci-ok` |
| The server to the image registries | Every image is pinned by tag and digest |
| People to Home Assistant | A login, on the home network or through the VPN. Installing an update and the integrations' administrative services require an administrator |
| Devices to Home Assistant | How long a state counts is set per rule (concept sections 5.4, 13.3 and 14.3) |
| The broker | A login per client and an access control list; it listens on localhost and the Compose network only |
| The allocators' radio | Only the flat's own numbers are kept; the rest is discarded unread |
| Home Assistant's container to the server | Besides its own state, one request directory: the server takes a request by renaming it, opens only a regular file, checks it strictly and runs nothing named in it |
| A person's edits to the integrations | The integrations read only the applied copy, which a validator accepted |

## What the design trusts

| Trusted | Source |
|---|---|
| Every logged-in user with the heating | The owner's decision; concept section 10 |
| Every logged-in user with the garage door | By design, concept section 10 |
| Home Assistant and Zigbee2MQTT with the Zigbee topics and the discovery prefix they share | By design, concept section 10 |
| The server's service user, like root | By design, [operations.md](operations.md), "What this means for security" |
| Home Assistant's container, like root, where the owner links the Bluetooth override | By design, concept section 10 |
| The owner's account at GitHub | It is protected by its own login ([your checklist](hardware-acceptance.md#security)) |

Which service outside the home learns what is listed in concept section 10.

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
