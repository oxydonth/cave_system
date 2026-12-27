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

**Two levels.** "Healthy" is all of the above, and what ``status``, ``watch``, ``up`` and a restore
go by. An update decides by less, ``Health.heating``: nothing the heating needs is wrong. What it
does not need is each optional integration (``integrations.ROWS``: a file refused, an entry that
did not load) and the services in ``NOT_FOR_THE_HEATING``. A problem of theirs is told like every
other, with its key in ``Health.aside``, but it neither holds an update back nor makes one fail,
unless the part was in order before the update (``Health.blocking``).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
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


NOT_FOR_THE_HEATING = frozenset({"wmbusmeters"})
"""Services of the active profiles that the heating runs without: the radio reads the allocators
for the costs, and nothing else."""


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

    ``aside`` has, for each problem, the part it belongs to when the heating does not need that
    part (the component, or the service), else ``None``; without it every problem counts as one of
    the heating's.
    """

    healthy: bool
    problems: tuple[Text, ...] = ()
    running: int | None = None
    aside: tuple[str | None, ...] = ()
    up: tuple[str, ...] = ()
    """The services the heating needs whose container runs, one that Docker is starting again
    after an exit among them: whether that shows as running is chance."""
    restarting: tuple[str, ...] = ()
    """Those of ``up`` that Docker is starting again after an exit."""
    starting: tuple[str, ...] = ()
    """Those of ``up`` that have not passed their health check since their start."""

    @property
    def heating(self) -> bool:
        """Whether nothing the heating needs is wrong (see the module, "Two levels")."""
        return self.healthy or (bool(self.problems) and not self.blocking(None))

    @property
    def parts(self) -> list[str]:
        """The parts the heating does not need that are not in order."""
        return sorted({part for part in self.aside if part is not None})

    def blocking(self, known: Collection[str] | None) -> tuple[Text, ...]:
        """The problems an update may not end with: the heating's, and those of the other parts
        that are not among ``known``, the parts that were not in order before it (``None``: none
        of them counts, since what was in order before is not known)."""
        aside = (
            self.aside if len(self.aside) == len(self.problems) else (None,) * len(self.problems)
        )
        return tuple(
            problem
            for problem, part in zip(self.problems, aside, strict=True)
            if part is None or (known is not None and part not in known)
        )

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


def check_health(ctx: Context, *, api: bool = True, without: Collection[str] = ()) -> Health:
    """Ask Docker, and Home Assistant if a script token exists, whether the stack is healthy.

    ``api=False`` asks Docker only. ``cave bootstrap`` waits that way, because it must be able to
    repair a script token that Home Assistant no longer accepts. ``without`` names services that
    are known not to run: they count as parts apart, so that the verdict on the rest is a whole one.
    """
    problems: list[Problem] = []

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
    up, restarting, starting = [], [], []
    for service in services:
        part = service if service in NOT_FOR_THE_HEATING or service in without else None
        container = containers.get(service)
        if container is None:
            problems.append((part, msg("health.no_container", service=service)))
            continue
        state = container.get("State", "")
        health = container.get("Health", "")
        if service not in NOT_FOR_THE_HEATING and state in ("running", "restarting"):
            up.append(service)
            if state == "restarting":
                restarting.append(service)
            elif health == "starting":
                starting.append(service)
        if state != "running":
            said = (
                msg("health.state", service=service, state=word("docker", state))
                if state
                else msg("health.not_running", service=service)
            )
            problems.append((part, said))
            continue
        running += 1
        if health not in ("", "healthy"):
            said = msg("health.check", service=service, health=word("docker", health))
            problems.append((part, said))

    if api and all(part is not None for part, _said in problems):
        problems.extend(_check_api(ctx))
    return Health(
        not problems,
        tuple(said for _part, said in problems),
        running,
        tuple(part for part, _said in problems),
        tuple(up),
        tuple(restarting),
        tuple(starting),
    )


Problem = tuple[str | None, Text]
"""A problem, after the part it belongs to when the heating does not need that part."""


def _check_api(ctx: Context) -> list[Problem]:
    try:
        client = ctx.ha()
        if client is None:
            return []
        config = client.config()
    except CaveError as error:
        return [(None, msg("health.api", cause=worded(error)))]
    problems: list[Problem] = []
    if config.get("state") != "RUNNING":
        current = config.get("state", msg("health.unknown_state"))
        problems.append((None, msg("health.starting", state=current)))
    if config.get("recovery_mode") or config.get("safe_mode"):
        problems.append((None, msg("health.recovery")))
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
            # The next would fail the same way.
            return [*problems, (None, msg("health.api", cause=worded(error)))]
        problem = _entries_problem(domain, [entry["state"] for entry in entries])
        if problem is None:
            loaded.append(domain)
        else:
            problems.append((_part(domain), problem))
    if loaded:
        try:
            issues = client.repair_issues()
        except CaveError as error:
            return [*problems, (None, msg("health.api", cause=worded(error)))]
        for domain in loaded:
            problems += [(_part(domain), said) for said in copy_problems([domain], issues)]
    return problems


def _part(domain: str) -> str | None:
    return None if domain == HEATING_COMPONENT else domain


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
    ctx: Context,
    *,
    timeout: float = 300.0,
    interval: float = 5.0,
    api: bool = True,
    enough: Callable[[Health], bool] | None = None,
    without: Collection[str] = (),
) -> Health:
    """Poll ``check_health`` until it passes, or ``enough`` says that the verdict will do, or
    ``timeout`` seconds pass; return the verdict."""
    deadline = ctx.monotonic() + timeout
    while True:
        health = check_health(ctx, api=api, without=without)
        done = health.healthy or (enough is not None and enough(health))
        if done or ctx.monotonic() >= deadline:
            return health
        ctx.sleep(interval)
