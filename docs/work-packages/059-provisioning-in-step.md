# WP59 — Provisioning in step with the release

**State:** built (#219).

**Depends on:** 52

**Implementer:** not recorded.

**Waits for:** the owner's decision on finding F6.2 of the review.

**Goal.** A server whose units or host scripts are older than its checkout says so, and running the provisioning again undoes no decision of the owner.

**Outline.** `cave status` compares every unit of `scripts/systemd/` and every script of `scripts/host/` that is installed with the checkout's and names those that differ; `cave watch` raises it once. `scripts/provision-host.sh` leaves a timer disabled that the owner disabled, and says so. The guide's sentences of the kind "a server provisioned before ... gets this once the script is run again" are replaced by the status line. Whether an update may ever install a unit itself is not part of this package: it would let the checkout change what root runs.
