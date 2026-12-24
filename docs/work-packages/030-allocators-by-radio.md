# WP30 — Allocators by radio

**State:** built (#80).

**Depends on:** 27

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** A container of its own with a receiver, a simulator that replays telegrams with and without encryption, and the neighbours' telegrams to discard. Built in December 2026

**Optional.** Built only when the owner has answered question 4 of concept section 15.11 with yes, knowing that the legal question of § 5 TDDDG is open (concept section 15.3). The phone notification and the dashboard stay the default and keep working beside it.

**Goal.** The readings of the owner's QUNDIS Q caloric 5.5 allocators arrive by themselves every 7.5 minutes, per radiator, with the reference-date value at the reference date, and are tested like everything else: against a simulator that replays telegrams, with and without encryption.

**Background.** The owner's allocators are the C-mode variant (article HCA5xxx8) and send OMS telegrams every 450 seconds (concept section 15.2). wmbusmeters decodes them with its `qcaloric` driver from tag 3.1.1 on (concept section 15.3). Whether the owner's devices encrypt is not known until they are received; if they do, the key can only come from the metering company, and without it the path ends there. Telegrams received at home carry the devices' serial numbers and the household's consumption, and the receiver hears the neighbours' devices too: none of it goes into this repository.

**Deliverables**

- **wmbusmeters as a service** in `compose.yaml`, under a profile of its own so that the stack starts without it, with the image pinned to a release that has the `qcaloric` detection of version 0x3a (`release-3.1.1` or newer, by digest) for x86-64 and ARM64, the receiver passed through (an RTL-SDR stick through `rtlwmbus`, or a wireless M-Bus USB receiver), and its output to Mosquitto with the broker login of concept section 4.2. A contract change of concept section 4.1, made in the same pull request.
- **Its meter files**: `./cave apply` writes wmbusmeters' configuration and one meter file per allocator in service, with its serial number, driver and key if any, from the applied cost configuration into a directory of the state directory (concept section 4.2), never into the checkout, with the keys readable only by the service, and restarts the service when they change; an exchange (K3) replaces the device's file. The keys are secrets: kept in the state directory, never printed, in every backup. wmbusmeters listens for these devices only and is configured so that telegrams of other devices are neither logged, stored nor passed on (concept section 10); the package finds the settings at wmbusmeters' source and proves them with a foreign device's telegrams in a test.
- **Into the costs**: the integration reads the decoded telegrams from an MQTT topic that the pull request writes into concept section 15.9 as part of the contract. Each becomes a reading of the source radio (K3): one per allocator and day in the integration's storage, the finer values in long-term statistics only, with the reference-date value and date taken from the telegram, and last month's value as a check of the readings before it. A telegram that cannot be decoded (a missing or wrong key, an unknown version) turns the costs' problem sensor on with the reason; the other ways go on working.
- **The simulator**: a telegram source in `sim/` that replays telegrams into wmbusmeters through the input its README documents for this (`stdin:rtlwmbus` or a telegram file), so that the demo, the device tests and the end-to-end job run the real wmbusmeters with the same configuration as at home except the device. Its telegrams are generated for invented serial numbers in the format of the driver's own test telegrams (cited), unencrypted and encrypted with a key of the demo's own (OMS security mode 5), with values that change over a simulated season and cross a reference date, plus telegrams of a foreign device. Recordings of the owner's real allocators stay on the server; the hardware acceptance checklist says how to record a few there, compare them with the displays, and decide from them whether a key is needed.
- **Tests**: the generated telegrams decoded by wmbusmeters at the pinned version into exactly the values the simulator encoded, with and without the key, and a wrong key refused; the meter files written by `apply` for a configuration with an exchange; the foreign device's telegrams leave no trace in logs, MQTT or the costs; readings from radio and by hand for the same allocator agree; the device matrix gains the allocator with its capabilities.
- **The guide** of work package 27 gains the radio path: which receiver, where it goes, setting the profile, what to do when the first telegrams turn out encrypted (ask the metering company, or stay with the phone notification), and the legal question as concept section 15.3 states it, without answering it.

**Acceptance**

- Each behaviour above has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without the profile is unchanged, shown by the stack check; the pipeline is green with the end-to-end job, and so are the ARM64 run and the server rehearsal, which start because `compose.yaml` changes.
- The repository contains no telegram, serial number or reading of the owner's devices; the reviewer checks the fixtures.

**Paths:** `compose.yaml`, `sim/` with `tests/sim/`, `compose.sim.yaml`, the integration of work package 27 and its tests, `ops/cave_ops/commands/apply.py` (the meter files) with `tests/ops/`, `tests/devices/`, `tests/e2e/`, `sim/demo/`, `.github/dependabot.yml` (the image), `ops/cave_ops/` otherwise only if `init` or `up` has to know the profile. Shared: `docs/concept.md` (sections 4.1, 4.2, 15.3 and 15.9), the guide of work package 27, `docs/hardware-acceptance.md` (the one new point), `sim/README.md`, `docs/devices.md`, `.env.example` only if a variable is needed.
