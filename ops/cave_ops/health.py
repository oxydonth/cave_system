""" "Healthy", as defined in concept section 4.5.

Every container of the active profiles is running and its Docker health check passes. Home
Assistant's own check (compose.yaml) needs its frontend to answer and the line "Home Assistant
initialized" in its log, so it is not healthy while it is still starting; it cannot tell recovery
mode from normal operation without a login. If the script token exists, additionally
``GET /api/config`` returns 200 and reports ``state`` RUNNING, neither ``recovery_mode`` nor
``safe_mode``, and ``cave_heating`` among its ``components``; while costs are configured (the
applied ``cave/.applied/costs.yaml`` exists), ``cave_costs`` as well, and while a garage door
is configured (the applied ``cave/.applied/garage.yaml`` exists), ``cave_garage``, and while
cooling is configured (the applied ``cave/.applied/cooling.yaml`` exists), ``cave_cooling``.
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
    components = config.get("components", [])
    if HEATING_COMPONENT not in components:
        problems.append(f"Home Assistant has not set up {HEATING_COMPONENT}")
    if ctx.paths.costs_applied.is_file() and COSTS_COMPONENT not in components:
        problems.append(f"Home Assistant has not set up {COSTS_COMPONENT}")
    if ctx.paths.garage_applied.is_file() and GARAGE_COMPONENT not in components:
        problems.append(f"Home Assistant has not set up {GARAGE_COMPONENT}")
    if ctx.paths.cooling_applied.is_file() and COOLING_COMPONENT not in components:
        problems.append(f"Home Assistant has not set up {COOLING_COMPONENT}")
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
