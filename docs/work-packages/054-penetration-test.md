# WP54 — Penetration test

**State:** partly built: stage 1 with its public documents and the table of the services ([threat model](../security.md), [report](../reviews/pentest.md)). The rest is not built.

**Depends on:** 52, 53

**Reads:** 4, 5, 6, 7, 9, 10, 11, 13, 14, 15, 17, 18, 19, 20, 21, 22, 23

**Implementer:** Fable 5.2, extra-high. **Reviewer:** Fable 5.2, high. **Why this level:** An attacker's view of a system that opens a door and installs its own releases: it needs every boundary understood, rules that keep the test on a copy and off the owner's home, and findings that stay private until their fix is installed

**Goal.** Someone who thinks as an attacker tries to make the system do what it must never do: open the garage door, leave the flat without heating in frost, tell when the home is empty, take over the server, or install a release that is not the owner's. Every way that works is closed, and a test keeps it closed.

**Background.** Asked for by the owner on 11 December 2026. Concept section 10 says what protects the system, and each of its statements was reviewed with the package that built it. Three places were attacked in tests already, and the test starts from them:

- The request directory: the rehearsal's part `update-button` (`tests/server/10-update-button.sh`) gives the server a request that is too large, a link to `/etc/shadow`, a FIFO, a directory 1,500 levels deep and a device.
- The release: the update's tests (`tests/ops/maintenance/`) offer a release tag on a commit that is not on `main`.
- The backup: `cave restore` checks every member of an archive (its path, its type, which may only be a directory, a regular file or a link, a path that occurs twice, anything below a link, the reserved paths), with tests in the same directory.

The rest was never attacked. Two statements carry most of the weight: whoever can log in to Home Assistant can open the garage door, and the server installs, every night and with nobody watching, whatever release the public repository offers.

**Waits for:** the architecture review (52), whose map of trust boundaries is this test's starting point, and the vulnerability scan (53), so that the test does not spend its time on what a tool finds.

**Rules of engagement.** They bind the implementer and the reviewer, and the pull request says how each was kept.

- **The target is a copy.** The stack with the simulators on a development machine that has Docker, and the provisioned server of the rehearsal's machine. A test may break the copy.
- **A development machine stands in the owner's home network.** There every attempt targets `127.0.0.1` or the Compose network of the copy, and nothing else: no scan and no discovery on the machine's own network, where the real FRITZ!Box, the real devices and the owner's server answer. What discovery tells about the home is tried among the copy's containers, and on the real network it is a point of the owner's checklist.
- **The attempts are not public.** An attempt that might work is never pushed to the public repository, whose logs anyone can read. What needs a runner (the rehearsal's machine, the end-to-end job) runs in a private copy of the repository that the owner creates for the test: `main` without its releases, which no server follows. It holds the full record and is deleted when the last fix of the test is installed.
- **The private copy has limits, and they are found out first.** Its workflows may be changed for the test, and only so: runs are started by hand, and no release is made. The first run there is the unchanged server rehearsal: a private repository's runners may be smaller than a public one's, and the rehearsal's machine needs four processors, 6 GB and KVM. The record states before that run how many minutes the test may spend, within what the owner's plan includes. A way that cannot run in the copy, or for which the minutes do not reach, is recorded as "cannot be tried" and goes on the owner's checklist. It is never tried anywhere else.
- **The real repository and the owner's account are read, not used.** No agent pushes, tags, releases, opens a pull request from a fork, opens or edits an issue, writes a comment, changes a setting or a ruleset, or tries what a token can do there for the test: the owner's server installs from that repository every night. Two things are written there, as the rule of work package 52 asks: the draft advisories, and the pull requests of the fixes. The settings, the rulesets and the tokens' scopes are read and compared with what concept section 10 says. Ways through the forge are tried on the rehearsal's stand-in for GitHub (`tests/server/forge.sh`) and in the private copy. What neither has (the rulesets, which the Free plan does not offer a private repository; the approval for a first-time contributor's runs) is read from the settings and goes on the owner's checklist.
- **The owner's server, home network and public address** are not touched by an agent. What only they can show (which ports answer on the home network, on the guest network and from the internet; which settings the devices really have) is a checklist for the owner, or a step he starts himself at a time he chooses. That step only reads and asks; it changes and breaks nothing.
- **Nothing is sent by radio.** Bluetooth, Zigbee, wM-Bus and DECT exist for the test as the simulators' data only.
- **Out of bounds:** the services of GitHub, Met.no, Midea, the FRITZ!Box's maker and the sensors' makers; other people's devices and networks; denial of service against anything but the copy; deceiving people; and anything that sends the owner's data anywhere.
- **Firmware is not attacked.** For the FRITZ!Box, the thermostats, the Shelly and the air conditioner the test checks the configuration the guides ask for: the passwords, the cloud switched off, the rights of the FRITZ!Box user.
- **Findings stay private** as the rule of work package 52 says: in a draft advisory until the fix is installed.

**The attackers and their ways.** The test covers at least these; the map of work package 52 adds to them.

| Attacker | What is tried |
|---|---|
| A device on the home network without a login: a guest's phone, a gadget that was taken over | Home Assistant's login and what it answers without one, guessing a password and what limits it; the Zigbee2MQTT page on port 8080 and its token; the broker, which should answer on the server only; SSH; the Shelly, the air conditioner and the FRITZ!Box directly, past cave; what discovery on the network tells about the home |
| A web page opened in a browser on the home network | Requests the page makes the browser send to Home Assistant, the Zigbee2MQTT page and the Shelly: forged requests with the user's session, and a name that resolves to an address of the home |
| A device that lies: a Zigbee device through MQTT, anyone in radio range of the Bluetooth sensors, a forged allocator telegram, a forged answer of the FRITZ!Box or of Met.no | Values out of range, not numbers, floods and repeats against every reader; what a forged room temperature, humidity or window contact can make a room do through the correction (work package 13), the mould guard, the pre-heat and the reminders, and whether the bounds the concept names hold; a device that joins the Zigbee network unasked; whether the FRITZ!Box's login crosses the network unprotected |
| A user of Home Assistant who is not an administrator | Everything an administrator alone should do: the update's Install and its request, the settings of the heating, the holiday, the garage door's services, the costs; calling services and firing events directly, a notification's button press among them |
| Home Assistant's container, taken over | The request directory beyond what the rehearsal sends today (a changing file, a name with a path, a race with the server's rename); what else the container can write or read on the server; the script token; the way from the container to root on the server, with and without the Bluetooth override; whether an update, a rollback or a restore carries the intruder along |
| A backup that is not the owner's | A crafted archive beyond what `cave restore` refuses today (sizes, names, where a link may point); and a well-formed backup of another home, whose `.env`, users and tokens a restore would trust |
| The supply chain | A pull request from a fork against every workflow (its token, its secrets, its caches and artefacts); a tag moved, deleted or set on a commit that is not on `main`, an older release offered as new, a tag of a tag, odd names; a release that the pipeline did not make; an image behind a tag that changed; a development tool or a scanner that was taken over and runs in the pipeline; what the account's tokens can do, and what an attacker with the account can do to a server |
| Text that steers an agent | The agents that build this system read issues, pull requests, comments, dependencies and web pages. Judged by reading: what access an agent works with, what such a text could make it do, and what stops it (the review, the rulesets, the rules the agents are given). If it is tried, then only with an agent whose access ends at the copy, on text that never reaches the real repository |
| From the internet | That nothing answers; what remote access rests on; what a push notification shows on a locked phone |
| With the hardware in hand | What the backup on another disk or on the FRITZ!Box's storage gives away (`.env`, Home Assistant's logins and tokens, the air conditioner's key), and the server's disk |
| Someone who only watches | What tells when the home is empty: the repository and its history, a notification, a log, a diagnostics download, the timing of anything the server sends |

**Deliverables**

- **The threat model**, a new document `security.md` in `docs/`: what is protected, the attackers above, the trust boundaries, what protects each, and the risks that remain and that the owner accepts, as a list of his decisions. It defines three severities of a weakness; the highest is a door that opens, root on the server, or a release installed without the owner's account. (They are not the scanners' scale of work package 53, which is the databases', nor the architecture review's, which rates what a finding costs to live with.)
- **The record:** per way what was tried, with which commands, and the result: works, does not work, or cannot be tried on the copy and is on the owner's checklist. The full record is in the private copy, and each way that works has its draft advisory. A new report `pentest.md`, beside the architecture review's, holds the ways that do not work, and the others once their fix is installed.
- **The fixes.** Every way that works and is of the two higher severities is fixed in a pull request of its own, on a branch `fix/<slug>` as the fixes of December 2026 were, with a test in the suite, the end-to-end job or the server rehearsal that fails without the fix. It is built, shown to fail without the fix and reviewed in the private copy; then it goes to the public repository as the rule of work package 52 says, and is reviewed and merged there as every change is.
- **What holds today is kept by tests** too, so that a later work package cannot open it: that every address of the system asks for a login, and what a user who is not an administrator can do, as a table beside the accepted list of work package 53 that a test reads. The sockets that listen on a provisioned server are work package 53's check; this package adds to its list only.
- **The owner's checklist**, a new section "Security" of `docs/hardware-acceptance.md`: a port scan from the home network, from the guest network and from outside; the FRITZ!Box user's rights; the Shelly's password and cloud; Home Assistant's users, administrators and second factor; where the backups lie; the repository's rulesets, Actions settings and tokens.
- **Concept section 10.** Where the test shows one of its statements to be wrong, the fix makes the statement true, and the report says so once the fix is installed. Its text changes only together with a fix that changes what protects the system.

**Acceptance**

- Every way of the table and every boundary of work package 52's map has its record.
- Every statement of concept section 10 is matched by at least one attempt, in a table.
- Every way that works and is of the two higher severities is fixed, with a test shown to fail without the fix, or carries the owner's recorded decision to accept it.
- No detail of a way that works is public before its fix is pushed, and nothing but the fix, its test and their runs' logs before the fix is installed. The threat model, the report and the checklist hold no private value of the owner and nothing about his presence.
- The rules of engagement were kept: the record names every target, and none was outside the copy.
- The reviewer repeats a third of the attempts, chosen by the reviewer, and tries at least ten ways of its own that the record does not have.
- The pipeline is green, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** the threat model and the report under `docs/`; the table of what a user who is not an administrator can do, in work package 53's `security/` directory, with its test beside that package's tests. Shared: `tests/server/` and `tests/e2e/` (the checks that keep a way closed), `docs/hardware-acceptance.md`, `docs/concept.md` (section 10, with a fix only), `SECURITY.md`, this file. The fixes are pull requests of their own with their own paths.
