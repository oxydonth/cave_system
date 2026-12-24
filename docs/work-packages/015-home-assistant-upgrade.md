# WP15 — Home Assistant upgrade

**State:** built (#56).

**Depends on:** —; all others

**Implementer:** Sonnet 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Mechanical, proven by the whole pipeline. Done in December 2026

**Done.** It waited for a release of the test library `pytest-homeassistant-custom-component` that pins a newer Home Assistant; on 22 November 2026 its newest release, 0.13.375, pinned 2026.10.4. That release never came: on 3 November 2026 the library was declared broken and retired in favour of Home Assistant's own `pytest-homeassistant`, built from Home Assistant's repository with release numbers that follow Home Assistant's. On 2 December 2026 the package moved the system to Home Assistant 2026.11.3, the newest stable release, and replaced the test library with `pytest-homeassistant` 2026.11.3 in the same pull request.

**Goal.** The system runs on the current Home Assistant, and the upgrade is shown to work end to end, including the self-update with its rollback.

**Outline.** The version moves in the three places `make versions` checks, in one pull request; `paho-mqtt` and `pyfritzhome` follow Home Assistant's own requirements; the whole pipeline, including the device tests, the end-to-end job and the browser check, decides. Whatever the upgrade breaks is fixed in the same pull request, and the frontend's element names used by the browser check are read again from the new frontend.
