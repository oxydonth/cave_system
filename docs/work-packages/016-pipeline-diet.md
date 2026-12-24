# WP16 — Pipeline diet

**State:** built (#37).

**Depends on:** 9

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Pipeline structure, where a mistake lets a broken change through

**Goal.** A pipeline run costs clearly less than it does now, and checks exactly what it checked before.

**Background.** In November 2026 the pipeline used more than the 2,000 Actions minutes a private repository gets for free. A run billed about 21 minutes, 22 on `main`: GitHub bills every job rounded up to the minute, five jobs take seconds, and the test job had grown to nearly seven minutes. The repository is public since 23 November 2026, so runs on GitHub's runners are free: the diet now buys time, not money.

**Deliverables**

- Fewer, fuller jobs: checks that take seconds share a job with others instead of each billing a minute. What is checked, and that a failing check fails the pipeline, does not change.
- A faster test job, for example by running the tests in parallel, with the same tests and the same coverage report.
- Nothing downloaded twice that can be cached: the browser of the dashboard check, tool and package caches.
- A change that touches only documents does not start the stack, the simulator or the end-to-end checks; the document check still runs. A push to `main` always runs everything, so that every release has passed the whole pipeline.
- `ci-ok` stays the one check that says a commit is good, and it fails when any check it stands for failed or was cancelled. A check that was skipped on purpose under the rule above does not fail it.
- `CLAUDE.md` and the "Shared files" section of this document describe the pipeline as it is afterwards.

**Acceptance**

- A table in the pull request with the billed minutes per job of a run before and after, taken from GitHub's own job data, for a pull request that changes code and for one that changes only a document. The run for a code change bills at most 14 minutes.
- For every check the pipeline made before, the pull request says where it runs now. Each is shown to still fail the pipeline: by a deliberately failing change for each job that was restructured, in as few pipeline runs as possible, and by the workflow's logic for the rest.
- A run on `main` still ends with a release.

**Paths:** `.github/workflows/`, `Makefile`, `pyproject.toml` and `uv.lock` (only for what the faster test job needs), `CLAUDE.md`, the "Shared files" section of `docs/work-packages.md`.
