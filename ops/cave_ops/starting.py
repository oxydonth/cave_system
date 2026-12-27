"""Start the stack so that a part the heating does not need cannot keep it down.

``docker compose up`` starts nothing more once one container does not start, and a service whose
device is gone (a receiver unplugged, or under another number after a restart of the server) does
not start. So whoever starts the stack (``up``, ``update``, a restore) starts the services the
heating needs first and by themselves, and then each of the others (``health.NOT_FOR_THE_HEATING``)
alone: when one of those does not start, that is told, and nothing else depends on it.

``each`` is the last resort of the update's way back, after ``up`` has failed: every service by
itself, without waiting for those it depends on, so that whatever can run does.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from .health import DOCKER_TIMEOUT, NOT_FOR_THE_HEATING, Health, wait_healthy
from .runner import Result, tail

if TYPE_CHECKING:
    from .context import Context

UP = ("up", "--detach", "--force-recreate")
BROKER = "mosquitto"
DOCKER_WAIT = 600.0
"""How long ``await_docker`` waits for Docker's daemon, which may be starting again."""
DOCKER_POLL = 5.0

NotStarted = dict[str, str]
"""Services whose container did not start, and why."""


def await_docker(ctx: Context) -> bool:
    """Wait until Docker's daemon answers, at most ``DOCKER_WAIT``. Whether it does: what is
    stopped or started while it is away is not, and nothing would do it once it is back."""
    deadline = ctx.monotonic() + DOCKER_WAIT
    told = False
    while True:
        asked = ctx.runner.run(
            ["docker", "version", "--format", "{{.Server.Version}}"], timeout=DOCKER_TIMEOUT
        )
        if asked.ok:
            return True
        if ctx.monotonic() >= deadline:
            ctx.warn(f"Docker did not answer for {DOCKER_WAIT:.0f} seconds: {tail(asked)}.")
            return False
        if not told:
            ctx.warn(f"Docker does not answer ({tail(asked)}). Waiting for it ...")
            told = True
        ctx.sleep(DOCKER_POLL)


def services(ctx: Context) -> list[str]:
    """The services of the active profiles; none when Compose does not say, and then ``up``
    without names says why."""
    listed = ctx.compose("config", "--services", timeout=DOCKER_TIMEOUT)
    if not listed.ok:
        return []
    return [line.strip() for line in listed.stdout.splitlines() if line.strip()]


def up(
    ctx: Context,
    only: Sequence[str] | None = None,
    *,
    capture: bool = True,
    timeout: float | None = None,
) -> tuple[Result, NotStarted]:
    """Create and start the stack, or ``only`` these services of it, leaving the others alone.
    The result is that of the services the heating needs; the others are tried once those run."""
    wanted = services(ctx) if only is None else list(only)
    aside = [name for name in wanted if name in NOT_FOR_THE_HEATING]
    needed = [name for name in wanted if name not in NOT_FOR_THE_HEATING]
    alone = () if only is None else ("--no-deps",)
    if needed or not aside:
        # All of them are named only when something is left out.
        named = needed if aside or only is not None else []
        started = ctx.compose(*UP, *alone, *named, capture=capture, timeout=timeout)
        if not started.ok:
            return started, {}
    else:
        started = Result((), 0)
    return started, alone_each(ctx, aside, capture=capture, timeout=timeout)


def each(ctx: Context, *, timeout: float | None = None) -> tuple[bool, NotStarted, NotStarted]:
    """Every service by itself. Whether any that the heating needs started, those of them that did
    not, and the others that did not."""
    names = services(ctx)
    needed = [name for name in names if name not in NOT_FOR_THE_HEATING]
    failed = alone_each(ctx, needed, timeout=timeout)
    aside = [name for name in names if name in NOT_FOR_THE_HEATING]
    return len(failed) < len(needed), failed, alone_each(ctx, aside, timeout=timeout)


def alone_each(
    ctx: Context, names: Sequence[str], *, capture: bool = True, timeout: float | None = None
) -> NotStarted:
    """These services one after the other, the broker first, leaving every other container as it
    is. Those that did not start."""
    failed = {}
    for name in sorted(names, key=lambda name: name != BROKER):
        started = ctx.compose(*UP, "--no-deps", name, capture=capture, timeout=timeout)
        if not started.ok:
            failed[name] = tail(started, 2)
    return failed


def wait(ctx: Context, not_started: NotStarted, timeout: float) -> Health:
    """Say which services did not start, and wait until the stack is healthy: with one that did not
    start it does not become so, and the wait ends when nothing the heating needs is wrong."""
    for name, cause in not_started.items():
        ctx.warn(f"{name} did not start: {cause}. The heating does not need it.")
    return wait_healthy(
        ctx, timeout=timeout, enough=lambda found: bool(not_started) and found.heating
    )


def missing_now(ctx: Context) -> dict[str, str]:
    """``missing_devices`` of the checkout as it is; none when Compose does not say."""
    asked = ctx.compose("config", "--format", "json", timeout=DOCKER_TIMEOUT)
    try:
        config = json.loads(asked.stdout) if asked.ok else {}
    except ValueError:
        return {}
    known = isinstance(config, dict) and isinstance(config.get("services"), dict)
    return missing_devices(ctx, config) if known else {}


def missing_devices(ctx: Context, config: Mapping[str, Any]) -> dict[str, str]:
    """The services of a Compose configuration (``config --format json``) whose device the host
    does not have, and which: Docker does not start such a container, whatever the release."""
    missing = {}
    for name, definition in config["services"].items():
        devices = definition.get("devices") if isinstance(definition, dict) else None
        for device in devices if isinstance(devices, list) else []:
            source = device.get("source") if isinstance(device, dict) else device.split(":")[0]
            # Anything but a path (a CDI name) is Docker's to find.
            if str(source).startswith("/") and not (ctx.host / str(source).lstrip("/")).exists():
                missing[str(name)] = str(source)
                break
    return missing
