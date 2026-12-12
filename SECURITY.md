# Security

This repository runs a home: its heating and, where they are set up, a garage door and an air conditioner. A
weakness in it can open a door or leave a flat cold, so please report one privately and not in a public issue.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: on this repository, open **Security**, **Advisories**, **Report a
vulnerability**, or go straight to <https://github.com/oxydonth/cave_system/security/advisories/new>. Only you and
the owner see the report. Say what is affected, how to reproduce it, and what an attacker
could do with it.

There is no bug bounty and no promised response time; this is one person's home project. Only the newest release
on `main` is supported: servers install it by themselves every night.

## What is in scope

- The code in this repository: the integrations in `custom_components/`, the `cave` command in `ops/`, the server
  scripts in `scripts/`, the configuration in `compose.yaml` and `homeassistant/`, and the GitHub Actions workflows.
- How the server installs a release (`cave update`, [docs/operations.md](docs/operations.md)).

Home Assistant itself and the other images and libraries the system uses are out of scope: report those to their
projects.

## How the repository is scanned

Every week, and on each pull request that changes what they read, `.github/workflows/security-scan.yml`
runs pip-audit over the locked Python packages, Grype over the container images, and GitHub's
CodeQL over the code and the workflows; the pipeline's `lint` runs zizmor over the workflows and
Ruff's security rules over the code. Every image is pinned by tag and digest. Findings that stay
are listed with a reason and a review date in `security/accepted.yaml`.
[docs/operations.md](docs/operations.md#the-security-scan) says what runs when and who sees what.
A finding of the scans that could be used against a running server is handled like a report
above: privately, and fixed before it is described.

## Private data

The repository holds no secrets, serial numbers, readings or locations of the owner's home: those stay in `.env`, which git
ignores, and in the state directory `CAVE_DATA` on the server, outside the checkout. If you find something that looks private
in this repository or its history, report it the same way.
