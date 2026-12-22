""" "Healthy", as defined in concept section 4.5.

Every container of the active profiles is running and its Docker health check passes. Home
Assistant's own check (compose.yaml) needs its frontend to answer and the line "Home Assistant
initialized" in its log, so it is not healthy while it is still starting; it cannot tell recovery
mode from normal operation without a login. If the script token exists, additionally
``GET /api/config`` returns 200 and reports ``state`` RUNNING and neither ``recovery_mode`` nor
``safe_mode``, and ``GET /api/config/config_entries/entry?domain=cave_heating`` lists at least one
config entry and every one of them in the state ``loaded``; while costs are configured (the
applied ``cave/.applied/costs.yaml`` exists), the same for ``cave_costs``, while a garage door is
configured (the applied ``cave/.applied/garage.yaml`` exists), for ``cave_garage``, while
cooling is configured (the applied ``cave/.applied/cooling.yaml`` exists), for ``cave_cooling``,
and while laundry is configured (the applied ``cave/.applied/laundry.yaml`` exists), for
``cave_laundry``: every row of ``integrations.ROWS`` with a component, in order.
Of those integrations whose entries are loaded, none may have refused its applied copy: none may
have one of the repair issues in ``refusals()`` (``POST /api/template`` with
``ha.REPAIR_ISSUES_TEMPLATE``, ``HAClient.repair_issues``), and ``cave_heating`` may not miss its
applied copy: it may not have the repair issue in ``MISSING``.

Home Assistant lists a domain among ``/api/config``'s ``components`` as soon as the integration's
``async_setup`` has run, also when the set-up of its entry then fails (``setup_error``): only the
entry's state tells that the integration runs. An entry that is still starting
(``setup_in_progress``, ``not_loaded``) or waiting to try again (``setup_retry``) is not healthy
yet; ``wait_healthy`` waits for it like for anything else.

An integration that refuses its applied copy (invalid, or naming a room the applied heating does
not have) still loads its entry: ``cave_heating`` without rooms, or with the rooms of the copy it
had before when a reload was refused; the others with nothing. Only its repair issue tells.

A missing heating copy is not healthy either (the owner's decision of 14 December 2026): without
it ``cave_heating`` loads its entry without rooms and raises ``applied_file_missing``, and the
problem names the file and the remedy. It is no refusal and has its own message. Every way to a
home's or a demo's state writes the copy before Home Assistant starts (``cave init``, ``cave
demo``, a restore of a backup, which holds the copy of the state it was taken of; an update
refuses without it, so its snapshot holds it), so a missing copy was removed by hand or lost.
Home Assistant raises the issue when it sets the entry up, so a copy that goes missing while it
runs counts from its next start. The optional integrations raise nothing without their file, and
they are asked about only while their applied copy exists.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import integrations
from .errors import CaveError, worded
from .texts import Text, join, msg, word

if TYPE_CHECKING:
    from .context import Context

HEATING_COMPONENT = "cave_heating"
ENTRY_LOADED = "loaded"  # the one state of a config entry whose set-up succeeded
# The repair issues by which ``cave_heating`` says that it refused its applied copy (concept
# section 4.5, "Healthy"); those of the optional integrations are in their rows of
# ``integrations.ROWS``, which ``refusals`` adds.
HEATING_REFUSALS = ("applied_file_invalid", "reload_invalid")
# The repair issue by which ``cave_heating`` says that its applied copy does not exist, which is
# not healthy as well (the owner's decision of 14 December 2026), and what that means for the home,
# which the message says. The optional integrations raise none: they are asked about only while
# their applied copy exists.
MISSING: dict[str, tuple[str, Text]] = {
    HEATING_COMPONENT: ("applied_file_missing", msg("health.no_room")),
}


def refusals() -> dict[str, tuple[str, ...]]:
    """The repair issues by which each integration says that it refused its applied copy."""
    return {
        HEATING_COMPONENT: HEATING_REFUSALS,
        **{row.component: row.refusals for row in integrations.components() if row.component},
    }


def applied_names() -> dict[str, str]:
    """The name of each integration's applied copy in ``cave/.applied/``."""
    return {
        HEATING_COMPONENT: "heating.yaml",
        **{row.component: row.name for row in integrations.components() if row.component},
    }


DOCKER_TIMEOUT = 60.0  # seconds for each Docker question; a hung daemon is "not healthy"


@dataclass(frozen=True)
class Health:
    """The verdict and, when it is negative, what is wrong, one problem per entry.

    ``running`` counts the services of the active profiles whose container runs; ``None`` when
    Docker could not be asked. ``0`` means the stack is stopped.
    """

    healthy: bool
    problems: tuple[Text, ...] = ()
    running: int | None = None

    def describe(self) -> Text:
        if self.healthy:
            return msg("healthy")
        return msg("unhealthy", problems=join(self.problems, "; "))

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
    problems: list[Text] = []

    expected = ctx.compose("config", "--services", timeout=DOCKER_TIMEOUT)
    if not expected.ok:
        return Health(False, (msg("health.compose_config", cause=expected.output.strip()),))
    services = [line.strip() for line in expected.stdout.splitlines() if line.strip()]

    listing = ctx.compose("ps", "--all", "--format", "json", timeout=DOCKER_TIMEOUT)
    if not listing.ok:
        return Health(False, (msg("health.compose_ps", cause=listing.output.strip()),))
    try:
        containers = {item.get("Service"): item for item in parse_compose_ps(listing.stdout)}
    except ValueError:
        return Health(False, (msg("health.compose_json"),))

    running = 0
    for service in services:
        container = containers.get(service)
        if container is None:
            problems.append(msg("health.no_container", service=service))
            continue
        state = container.get("State", "")
        health = container.get("Health", "")
        if state != "running":
            problems.append(
                msg("health.state", service=service, state=word("docker", state))
                if state
                else msg("health.not_running", service=service)
            )
            continue
        running += 1
        if health not in ("", "healthy"):
            problems.append(msg("health.check", service=service, health=word("docker", health)))

    if not problems and api:
        problems.extend(_check_api(ctx))
    return Health(not problems, tuple(problems), running)


def _check_api(ctx: Context) -> list[Text]:
    try:
        client = ctx.ha()
        if client is None:
            return []
        config = client.config()
    except CaveError as error:
        return [msg("health.api", cause=worded(error))]
    problems: list[Text] = []
    if config.get("state") != "RUNNING":
        current = config.get("state", msg("health.unknown_state"))
        problems.append(msg("health.starting", state=current))
    if config.get("recovery_mode") or config.get("safe_mode"):
        problems.append(msg("health.recovery"))
    if problems:
        return problems  # its integrations' entries say nothing more while it starts or recovers
    domains = [HEATING_COMPONENT]
    domains.extend(
        row.component
        for row in integrations.components()
        if row.component and row.applied(ctx.paths).is_file()
    )
    loaded = []
    for domain in domains:
        try:
            entries = client.config_entries(domain)
        except CaveError as error:
            return [
                *problems,
                msg("health.api", cause=worded(error)),
            ]  # the next would fail the same way
        problem = _entries_problem(domain, [entry["state"] for entry in entries])
        if problem is None:
            loaded.append(domain)
        else:
            problems.append(problem)
    if loaded:
        try:
            issues = client.repair_issues()
        except CaveError as error:
            return [*problems, msg("health.api", cause=worded(error))]
        problems.extend(copy_problems(loaded, issues))
    return problems


def _entries_problem(domain: str, states: list[str]) -> Text | None:
    """What is wrong with an integration whose config entries are in ``states``, or ``None``."""
    if not states:
        return msg("health.no_entry", domain=domain)
    wrong = sorted({state for state in states if state != ENTRY_LOADED})
    if not wrong:
        return None
    return msg("health.entry_state", domain=domain, states=", ".join(wrong))


def copy_problems(domains: list[str], issues: set[tuple[str, str]]) -> list[Text]:
    """One problem for each of ``domains`` that misses or refused its applied copy, by the repair
    ``issues`` (``(domain, issue_id)`` pairs) Home Assistant has open."""
    problems: list[Text] = []
    refused, names = refusals(), applied_names()
    for domain in domains:
        name = f"cave/.applied/{names[domain]}"
        missing = MISSING.get(domain)
        if missing is not None and (domain, missing[0]) in issues:
            problems.append(
                msg("health.copy_missing", domain=domain, name=name, consequence=missing[1])
            )
        elif any((domain, issue_id) in issues for issue_id in refused[domain]):
            problems.append(msg("health.copy_refused", domain=domain, name=name))
    return problems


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
