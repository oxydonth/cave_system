# WP17 — Server rehearsal

**State:** built (#42).

**Depends on:** 8, 11, 16

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Runs the operations commands for real, as root, on a throw-away machine

**Goal.** What the reviews of the operations commands could not verify without root, systemd and a real Docker is verified on a real Debian machine before the owner installs.

**Where it runs.** GitHub's runners are Ubuntu, the provisioning script accepts only Debian 13 and Raspberry Pi OS 64-bit (which is Debian 13 too), on purpose, and a runner cannot reboot. So the rehearsal starts a Debian 13 virtual machine on the runner (QEMU with KVM, from Debian's official cloud image, whose published checksum is verified) and does everything inside it over SSH. The provisioning script's check of the operating system is never switched off, and no check of any command is weakened for the rehearsal. Before anything else is built, the first step shows that the runner offers KVM; without it the rehearsal is not feasible, and the work package says so and stops. Raspberry Pi OS is not covered and stays for the owner's server.

**Deliverables**

- A rehearsal, as a workflow of its own that the ordinary pipeline does not call: it starts on demand, once a week, on a push to `main` that changes the operations commands or the provisioning, and on a pull request that changes the rehearsal itself. It uses the `pull_request` event only, never `pull_request_target`, and no secrets.
- In the virtual machine it provisions the host with the provisioning script for real, installs from a local Git remote that carries releases, and then goes through what an owner does and what happens to a server: `init`, `check`, `up`, `bootstrap`, `apply`; a backup by its systemd unit; an update to a newer release; an update to a release that does not become healthy, and its way back; a restore onto the same state directory and onto a new one; `restore --undo`; a reboot of the machine, after which the stack runs again and the recovery unit has done its part; the machine switched off hard in the middle of an update's switch and started again, after which the update is finished or rolled back and nothing is left half-done; `down`, `up`; and the watch with an alert receiver in the machine: the stack is made unhealthy and left so, in real time, until the alert arrives after its fifteen minutes, and the all-clear after the stack is healthy again.
- After each step it asserts what `docs/operations.md` promises: who owns which file, that the service user can still `apply` after root has run, what `cave status` says, which timers are enabled, which containers run, which images remain, what the receiver got.
- It answers the points of section 6 of `docs/hardware-acceptance.md` that a virtual machine can answer, among them what Docker really prints when images are listed with digests, that Docker refuses to remove an image a stopped container uses, Git run for the service user by root, the timers and the boot order, and a power cut as far as a hard switch-off shows it. That section then says for each point whether the rehearsal covers it or whether it stays for the owner's server.
- A time budget: the whole rehearsal finishes within an hour, the job has a timeout, and the log says how long each part took.
- A step whose failure is a known finding is named in one list, with its issue. The summary reports it as a finding, the job still fails for every other failed step, and a finding that starts to pass fails the job too, as in the device tests. No step is allowed to fail silently.
- Defects the rehearsal finds in the operations commands are fixed in the same pull request when the fix is small, each with a test in the ordinary suite; otherwise they become issues and known findings.
- The rehearsal is documented where the operations commands are: what it proves, how to start it, how long it takes.

**Acceptance**

- The rehearsal has run green on the pull request, and its log shows each step and each assertion by name.
- It fails when it should: shown for three assertions chosen from different steps.
- A table of the points of section 6 with "rehearsal" or "owner's server" for each, and the evidence for the first kind.

**Paths:** a new workflow under `.github/workflows/` and its scripts under `tests/`, `docs/operations.md`, `docs/hardware-acceptance.md` (section 6), and in `ops/` and `scripts/` only the fixes of what it finds.
