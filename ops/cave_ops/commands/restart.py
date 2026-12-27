"""``cave restart``: restart services without recreating them.

It refuses while an update is interrupted or a restore stopped half-way, as ``apply`` and ``up``
do (``_update_state.maintenance_pending``). While an update waits for a service that does not start,
"all" are the others: Compose stops at one it cannot start.
"""

from __future__ import annotations

import argparse

from .. import starting
from ..context import Context
from ..health import wait_healthy
from ..signals import outlives_the_terminal
from . import _update_state as state
from ._common import require_initialised
from ._update_state import refused_while_pending

HELP = "Restart services (all by default) and wait until healthy (`up` picks up a new checkout)"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("services", nargs="*", help="services to restart (default: all)")
    parser.add_argument("--no-wait", action="store_true", help="return without waiting for healthy")


@outlives_the_terminal()
def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if refused_while_pending(ctx, "Not restarted"):
        return 1
    services = args.services
    waited = state.waited_for(ctx, state.load(ctx))
    if waited and not services:
        services = [name for name in starting.services(ctx) if name not in waited]
    restarted = ctx.compose("restart", *services, capture=False)
    if not restarted.ok:
        return restarted.returncode
    if args.no_wait:
        return 0
    health = wait_healthy(ctx)
    ctx.say(health.describe())
    return 0 if health.healthy else 1
