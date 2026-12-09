# Security

This repository runs a home: its heating, and planned its garage door and air conditioner. A weakness in it can open
a door or leave a flat cold, so please report one privately and not in a public issue.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: on this repository, open **Security**, **Advisories**, **Report a
vulnerability**. Only the owner sees the report. Say what is affected, how to reproduce it, and what an attacker
could do with it.

There is no bug bounty and no promised response time; this is one person's home project.

## What is in scope

- The code in this repository: the integrations in `custom_components/`, the `cave` command in `ops/`, the server
  scripts in `scripts/`, the configuration in `compose.yaml` and `homeassistant/`, and the GitHub Actions workflows.
- How the server installs a release (`cave update`, [docs/operations.md](docs/operations.md)).

Home Assistant itself and the other images and libraries the system uses are out of scope: report those to their
projects.

## Private data

The repository holds no secrets, serial numbers, readings or locations of the owner's home: those stay in `.env`,
`heating.yaml` and the other files on the server, which git ignores. If you find something that looks private
in this repository or its history, report it the same way.
