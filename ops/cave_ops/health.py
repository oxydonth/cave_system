""" "Healthy", as defined in concept section 4.5.

Every container of the active profiles is running and its Docker health check passes. Home
Assistant's own check (compose.yaml) needs its frontend to answer and the line "Home Assistant
initialized" in its log, so it is not healthy while it is still starting; it cannot tell recovery
mode from normal operation without a login. If the script token exists, additionally
``GET /api/config`` returns 200 and reports ``state`` RUNNING and neither ``recovery_mode`` nor
``safe_mode``, and ``GET /api/config/config_entries/entry?domain=cave_heating`` lists at least one
config entry and every one of them in the state ``loaded``; while costs are configured (the
applied ``cave/.applied/costs.yaml`` exists), the same for ``cave_costs``, while a garage door is
configured (the applied ``cave/.applied/garage.yaml`` exists), for ``cave_garage``, and while
cooling is configured (the applied ``cave/.applied/cooling.yaml`` exists), for ``cave_cooling``.
Of those integrations whose entries are loaded, none may have refused its applied copy: none may
have one of the repair issues in ``REFUSALS`` (``POST /api/template`` with
``ha.REPAIR_ISSUES_TEMPLATE``, ``HAClient.repair_issues``).

Home Assistant lists a domain among ``/api/config``'s ``components`` as soon as the integration's
``async_setup`` has run, also when the set-up of its entry then fails (``setup_error``): only the
entry's state tells that the integration runs. An entry that is still starting
(``setup_in_progress``, ``not_loaded``) or waiting to try again (``setup_retry``) is not healthy
yet; ``wait_healthy`` waits for it like for anything else.

An integration that refuses its applied copy (invalid, or naming a room the applied heating does
not have) still loads its entry: ``cave_heating`` without rooms, or with the rooms of the copy it
had before when a reload was refused; the others with nothing. Only its repair issue tells. A
missing copy is no refusal: ``cave_heating``'s ``applied_file_missing`` (the applied copy, which
``cave init`` already writes, is gone, and the heating runs no room) does not count, and the
others raise nothing without their file. Whether a missing heating copy should count as not
healthy too is an open decision of the owner; until then it counts as before.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .errors import CaveError

if TYPE_CHECKING:
    from .context import Context

HEATING_COMPONENT = "cave_heating"
COSTS_COMPONENT = "cave_costs"
GARAGE_COMPONENT = "cave_garage"
COOLING_COMPONENT = "cave_cooling"
ENTRY_LOADED = "loaded"  # the one state of a config entry whose set-up succeeded
# The repair issues by which each integration says that it refused its applied copy (concept
# section 4.5, "Healthy"), and the applied copy's name in ``cave/.applied/``.
REFUSALS: dict[str, tuple[str, ...]] = {
    HEATING_COMPONENT: ("applied_file_invalid", "reload_invalid"),
    COSTS_COMPONENT: ("applied_file_invalid",),
    GARAGE_COMPONENT: ("applied_file_invalid",),
    COOLING_COMPONENT: ("applied_file_invalid",),
}
APPLIED_NAMES = {
    HEATING_COMPONENT: "heating.yaml",
    COSTS_COMPONENT: "costs.yaml",
    GARAGE_COMPONENT: "garage.yaml",
    COOLING_COMPONENT: "cooling.yaml",
}
DOCKER_TIMEOUT = 60.0  # seconds for each Docker question; a hung daemon is "not healthy"


@dataclass(frozen=True)
class Health:
    """The verdict and, when it is negative, what is wrong, one problem per entry.

    ``running`` counts the services of the active profiles whose container runs; ``None`` when
    Docker could not be asked. ``0`` means the stack is stopped.
    """

    healthy: bool
    problems: tuple[str, ...] = ()
    running: int | None = None

    def describe(self) -> str:
        return "healthy" if self.healthy else "not healthy: " + "; ".join(self.problems)

    @property
    def stopped(self) -> bool:
        """No container of the stack runs (``False`` when Docker could not be asked)."""
        return self.running == 0

    def state(self) -> str:
        """The stack's state in a few fixed words, for alerts: nothing else goes into them."""
        if self.healthy:
            return "running and healthy"
        if self.running is None:
            return "unknown (Docker did not answer)"
        if self.running == 0:
            return "stopped: nothing runs"
        return "running, but NOT healthy"


def parse_compose_ps(text: str) -> list[dict[str, Any]]:
    """Parse ``docker compose ps --format json``: one JSON object per line, or one JSON array."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        loaded = json.loads(text)
        return [item for item in loaded if isinstance(item, dict)]
    return [json.loads(line) for line in text.splitlines() if line.strip().startswith("{")]


def check_health(ctx: Context, *, api: bool = True) -> Health:
    """Ask Docker, and Home Assistant if a script token exists, whether the stack is healthy.

    ``api=False`` asks Docker only. ``cave bootstrap`` waits that way, because it must be able to
    repair a script token that Home Assistant no longer accepts.
    """
    problems: list[str] = []

    expected = ctx.compose("config", "--services", timeout=DOCKER_TIMEOUT)
    if not expected.ok:
        return Health(False, (f"docker compose config failed: {expected.output.strip()}",))
    services = [line.strip() for line in expected.stdout.splitlines() if line.strip()]

    listing = ctx.compose("ps", "--all", "--format", "json", timeout=DOCKER_TIMEOUT)
    if not listing.ok:
        return Health(False, (f"docker compose ps failed: {listing.output.strip()}",))
    try:
        containers = {item.get("Service"): item for item in parse_compose_ps(listing.stdout)}
    except ValueError:
        return Health(False, ("docker compose ps gave output that is not JSON",))

    running = 0
    for service in services:
        container = containers.get(service)
        if container is None:
            problems.append(f"{service}: no container")
            continue
        state = container.get("State", "")
        health = container.get("Health", "")
        if state != "running":
            problems.append(f"{service}: {state or 'not running'}")
            continue
        running += 1
        if health not in ("", "healthy"):
            problems.append(f"{service}: health check {health}")

    if not problems and api:
        problems.extend(_check_api(ctx))
    return Health(not problems, tuple(problems), running)


def _check_api(ctx: Context) -> list[str]:
    try:
        client = ctx.ha()
        if client is None:
            return []
        config = client.config()
    except CaveError as error:
        return [f"Home Assistant API: {error}"]
    problems = []
    if config.get("state") != "RUNNING":
        problems.append(
            f"Home Assistant is {config.get('state', 'in an unknown state')}, not RUNNING"
        )
    if config.get("recovery_mode") or config.get("safe_mode"):
        problems.append("Home Assistant is in recovery or safe mode: its configuration is broken")
    if problems:
        return problems  # its integrations' entries say nothing more while it starts or recovers
    domains = [HEATING_COMPONENT]
    if ctx.paths.costs_applied.is_file():
        domains.append(COSTS_COMPONENT)
    if ctx.paths.garage_applied.is_file():
        domains.append(GARAGE_COMPONENT)
    if ctx.paths.cooling_applied.is_file():
        domains.append(COOLING_COMPONENT)
    loaded = []
    for domain in domains:
        try:
            entries = client.config_entries(domain)
        except CaveError as error:
            return [*problems, f"Home Assistant API: {error}"]  # the next would fail the same way
        problem = _entries_problem(domain, [entry["state"] for entry in entries])
        if problem is None:
            loaded.append(domain)
        else:
            problems.append(problem)
    if loaded:
        try:
            issues = client.repair_issues()
        except CaveError as error:
            return [*problems, f"Home Assistant API: {error}"]
        problems.extend(refusals(loaded, issues))
    return problems


def _entries_problem(domain: str, states: list[str]) -> str | None:
    """What is wrong with an integration whose config entries are in ``states``, or ``None``."""
    if not states:
        return f"Home Assistant has not set up {domain}: it has no config entry of it"
    wrong = sorted({state for state in states if state != ENTRY_LOADED})
    if not wrong:
        return None
    return f"Home Assistant's config entry of {domain} is {', '.join(wrong)}, not {ENTRY_LOADED}"


def refusals(domains: list[str], issues: set[tuple[str, str]]) -> list[str]:
    """One problem for each of ``domains`` that refused its applied copy, by the repair
    ``issues`` (``(domain, issue_id)`` pairs) Home Assistant has open."""
    return [
        f"{domain} refused its applied file cave/.applied/{APPLIED_NAMES[domain]}: "
        "Home Assistant's repair notice of it says why"
        for domain in domains
        if any((domain, issue_id) in issues for issue_id in REFUSALS[domain])
    ]


def wait_healthy(
    ctx: Context, *, timeout: float = 300.0, interval: float = 5.0, api: bool = True
) -> Health:
    """Poll ``check_health`` until it passes or ``timeout`` seconds pass; return the verdict."""
    deadline = ctx.monotonic() + timeout
    while True:
        health = check_health(ctx, api=api)
        if health.healthy or ctx.monotonic() >= deadline:
            return health
        ctx.sleep(interval)
