# cave_system

Local-first home automation on Home Assistant, heating first. Before changing anything, read:

- [docs/work-packages.md](docs/work-packages.md) (how the work is split and delivered) and your package's own file in
  [docs/work-packages/](docs/work-packages/);
- of [docs/concept.md](docs/concept.md) (what and why) the sections 1, 2, 5.6 and 10, the list "Contract sections" at
  its head, and the sections under your package's **Reads:**.

Then search the concept for every entity, key, command and variable you change, and read what you find. Without a
package file, read the sections about what you change. Whoever writes or reviews a plan reads more than its **Reads:**,
because they judge whether that line is complete.

Do not edit any of them to make your work fit; describe a mismatch in the pull request. The exception is a contract
change (a name in one of the sections listed under "Contract sections" at the head of the concept), which updates the
concept in the same pull request.

## Commands

| Command | Does |
|---|---|
| `make setup` | Install Python 3.14 and all dependencies from `uv.lock` (uv only; no Homebrew, pip or system packages) |
| `make check` | Everything that can run locally: `lint`, `typecheck`, `test`, `test-py311`, `versions`. Run it before every push |
| `make lint` | Ruff check and format check, yamllint, ShellCheck, actionlint, zizmor (offline, `.github/zizmor.yml`) |
| `make format` | Apply Ruff fixes and formatting |
| `make typecheck` | mypy `--strict` on `custom_components`, `sim`, `tools` and `security`; `ops/` and `cave` against Python 3.11 |
| `make test` | pytest with coverage, in parallel: one process per CPU, or `PYTEST_WORKERS=<n>` (`0`: none). `TEST_PART=<k>/<n>` runs one part of the suite, as the pipeline does |
| `make test-py311` | `tests/ops` on Python 3.11 without Home Assistant, in parallel the same way (needs network once, for uv to fetch Python 3.11) |
| `make versions` | The Home Assistant version in `uv.lock`, `compose.yaml` and `ci.yml` agree; the client libraries `paho-mqtt`, `pyfritzhome`, `fritzconnection`, `aiohasupervisor`, `aioshelly`, `PyMetno`, `midea-local`, `bthome-ble`, `aioimaplib`, `dwdwfsapi`, `ring-doorbell` and `ha-ffmpeg`, and those of the integrations the Shelly integration needs that are pinned by hand (`bleak`, `dbus-fast`, `pyturbojpeg`, `numpy`; `CLIENT_LIBRARIES` in `ops/cave_ops/versioncheck.py`), match Home Assistant; every image of `compose.yaml` is pinned by tag and digest, no digest twice, wmbusmeters at 3.1.1 or newer |
| `make scan` | The security scan's parts without Docker, over the network: pip-audit over `uv.lock` and the verdict against `security/accepted.yaml`, and the digest pins against the registries (`docs/operations.md`, "The security scan"). Not part of `make check` |
| `make scan-images` | The scan's part with Docker: Grype over the images of `compose.yaml` and the simulator image. Not part of `make check` |

The pipeline's `lint` job, its three jobs `test 1/3` to `3/3` and `test`, which puts them together, run what `make check` runs, plus the provision-host dry run, hassfest and the
device matrix; these, the tests that need Docker and the job `e2e` (the stack, the simulator image, the end-to-end tests) run only in the pipeline. The `cave` command (`ops/`, see `ops/README.md`) is standard library only and runs on Python 3.11; run it here with `uv run python cave ...`. Run any tool by hand with `uv run <tool>`.

## Delivery rules

- One branch `wp/<number>-<slug>` from the current `main` per work package, one pull request, squash merge.
  Nobody merges their own work. No direct pushes to `main`.
- The repository is public since 23 November 2026. Since 7 December 2026 two rulesets enforce part of these rules:
  `main` (no deletion or force push; changes only through a pull request, squash merge only, with `ci-ok` green on a
  branch up to date with `main`; nobody can bypass it) and `release tags` (a `v*` tag cannot be deleted or moved).
  The review is a convention GitHub does not enforce: one account cannot approve its own pull request. Workflow runs
  of a pull request from an outside contributor wait for the owner's approval.
- A local pre-push hook on the owner's machine may refuse a push whose new lines contain a private value of the
  owner. Never bypass it (`--no-verify`): remove the value from the commits.
- The pull request description states what was built, how it was verified, and every deviation.
  A change to a contract (the list "Contract sections" at the head of the concept) updates the concept in the same pull request.
- Done means: acceptance criteria demonstrated, review verdict `VERDICT: APPROVE`, and the branch rebased on the
  current `main` with the pipeline (`ci-ok`) green on its latest commit.
- The server rehearsal (`.github/workflows/server-rehearsal.yml`, `docs/operations.md`, "The server rehearsal") is
  not part of `ci-ok`. It runs on a pull request that changes `ops/`, `cave`, `scripts/`, `compose.yaml`,
  `compose.bluetooth.yaml`, `homeassistant/`, `mosquitto/`, `tools/`, `custom_components/cave_update/` or the rehearsal, and when it ran, it
  has to be green on the latest commit before the merge, with one exception: after a catch-up with `main` (a
  rebase), the green rehearsal of the commit before it still counts when `git range-diff` shows the pull request's
  own commits unchanged and no commit on `main` since the old base touched anything but documents and tests the
  rehearsal does not use (`docs/operations.md`, "The server rehearsal", "After a catch-up with main"). On a pull
  request its part `watch` (about 26 minutes of real-time waiting) runs only when the
  pull request changes a path that `tests/server/scope.py` names (the watch's and `cave up`'s code, the watch's
  units, the provisioning, the rehearsal's own files); it has a machine of its own; otherwise that machine is
  not started, and the summary says so. A push to `main`,
  the weekly run and a run on demand always run it. Every push to `main` runs it from `ci.yml`, and the release
  waits for it (`docs/operations.md`, "When a release is made"). It also runs weekly; GitHub turns off scheduled
  workflows in a public repository after 60 days without activity, so after a quiet spell check that it still runs
  (`gh workflow enable server-rehearsal.yml`).
- The ARM64 run (`.github/workflows/arm64.yml`, `docs/operations.md`, "The ARM64 run") is not part of `ci-ok`
  either. It runs on a pull request that changes `compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile` or its ignore
  file, `uv.lock`, `pyproject.toml`, `scripts/provision-host.sh`, `.github/workflows/e2e.yml`, `.github/actions/`,
  `tests/e2e/` or the run itself, and when it ran, it has to be green on the latest commit before the merge. A push to
  `main` does not run it and the release does not wait for it (the owner's decision of 28 December 2026). It also
  runs weekly (`gh workflow enable arm64.yml` after a quiet spell, as above); a red weekly run is fixed at once.
- The security scan (`.github/workflows/security-scan.yml`, `docs/operations.md`, "The security scan") is not
  part of `ci-ok` or the release either: its scans ask vulnerability databases. It runs daily, on demand and on a
  pull request that changes `uv.lock`, `pyproject.toml`, `compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile`, Python code, `cave`,
  `scripts/`, `.github/` or `security/`; when it ran, read it before the merge: what the pull request brings is
  fixed or accepted in `security/accepted.yaml` in it, what `main` has as well does not hold it. Run every new
  scanner locally over the existing code before pushing its step: a public log must not be the first to show a
  finding, and a weakness that works goes to a private report (`SECURITY.md`), never into a log. After a quiet
  spell check that it still runs (`gh workflow enable security-scan.yml`). Its job `home-assistant` scans nothing: it
  keeps one issue that says when a Home Assistant newer than the pinned one is out.
- After the merge the run on `main` has to be green. When it is red for a reason outside the change, run its failed
  jobs again, and fix the reason at once or give it an issue; a second run that turns green does not settle it.
- Tests assert behaviour; a test that cannot fail does not count.
- No secrets, no commented-out code, no `TODO` without saying what is missing and why.
- Nothing about the owner's presence goes into the repository, a commit message, a pull request or an issue: no
  dates or times when the home is empty (a holiday, a trip, a daily routine), nothing that tells when the flat can be
  entered unnoticed. Write "later" or a date of a decision instead.
- Every new command, variable or configuration key is documented where a user would look for it.
- Touch only the work package's own paths plus its named shared files.

## Conventions and traps

- Dependencies live in the `dev` group of `pyproject.toml`. After editing it run `uv lock`; after a rebase
  regenerate `uv.lock` instead of merging it by hand.
- The pipeline is `.github/workflows/ci.yml`; its jobs are listed at the top of that file and in "Shared files" of
  `docs/work-packages.md`. Standard GitHub-hosted runners, `ubuntu-24.04-arm` included, are free and unlimited for a
  public repository ([GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
  read on 3 December 2026), so a job costs no money, but each spends about a minute setting up and the account runs a
  limited number at once (20 on the Free plan, [Actions limits](https://docs.github.com/en/actions/reference/limits)).
  So a new check is a step in the job that already has what it needs (`lint` for static checks, a
  test into the suite, a check of the integration with Docker, such as hassfest, into the last part of the tests, `test`
  for what reads the results of the whole suite, `e2e` for checks with containers: `.github/actions/stack/`,
  `.github/actions/sim/` or a job of `e2e.yml`),
  with `if: ${{ !cancelled() }}` when it is not the first check of its job, except in `e2e.yml`, whose parts depend on
  the one before (each needs the runner the previous part left clean) and keep the default. A new job is the last
  resort, for wall time only (as the three parts of the tests, whole files balanced by their measured times,
  `tests/pipeline/shard.py`, and `e2e.yml`'s three demo jobs, scenarios balanced the same way, `tests/e2e/shard.py`, beside
  the home's stack); in `ci.yml` it goes into `needs` of `ci-ok`, in `e2e.yml` the calling job `e2e` stands for it. `ci-ok` is the one check to look at: it fails when a job failed, was cancelled, or was skipped
  when it should have run. `stack.yml` and `sim.yml` run one check alone on demand (`gh workflow run`).
- A pull request that changes only Markdown files runs `lint` (with the document check, `tests/docs`) and skips the
  other jobs. So no test outside `tests/docs` may read a Markdown file. A push to `main` runs everything.
- Pin GitHub Actions to a full commit hash with the version in a comment; look the hash up, never guess.
  The repository's Actions settings enforce it (since 7 December 2026) and allow only GitHub's own actions plus
  `astral-sh/setup-uv` and `docker/login-action`: another third-party action fails until the owner allows it.
- A job that pulls from ghcr.io logs in with its own token first (not on a pull request from a fork) and pulls through
  `.github/actions/retry.sh`; see "Shared files" in `docs/work-packages.md`.
- Do not create `custom_components/__init__.py`: Home Assistant's loader needs a namespace package.
- The root `tests/conftest.py` must stay free of Home Assistant, so that tests which do not need it (and the
  Python 3.11 tests of the planned `ops/` package) neither load nor pay for it. A test directory that uses the
  `hass` fixture has a `conftest.py` like `tests/cave_heating/conftest.py`, with its import of
  `custom_components.cave_heating` and the autouse `enable_custom_integrations` fixture. Keep both, or the loader
  reports "Integration not found".
- The Home Assistant version appears in `uv.lock` (through `pytest-homeassistant`, whose version is Home Assistant's), in the hassfest
  image tag in `ci.yml` and in the image tag in `compose.yaml`, which carries the tag's digest too (its multi-platform index,
  `docker buildx imagetools inspect`; the same for Zigbee2MQTT's bump by hand). They are bumped together by hand, in one pull
  request; Dependabot ignores them and `make versions` enforces it. See the comment at `HASSFEST_IMAGE` in `ci.yml`.
- Linters skip `.venv`, `.claude` and the root `data/`, anchored to the repository root so that nested directories
  named `data` are still linted. Keep the virtualenv out of every linter's path: it is about 650 MB.
- Shared lint settings, including per-directory Ruff ignores for `tests/`, `sim/`, `ops/` and `tools/`, are in `pyproject.toml`.
