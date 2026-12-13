"""``cave restart``: restart services without recreating them.

It refuses while an update is interrupted or a restore stopped half-way, as ``apply`` and ``up``
do (``_update_state.maintenance_pending``).
"""

from __future__ import annotations

import argparse

from ..context import Context
from ..health import wait_healthy
from ._common import require_initialised
from ._update_state import refused_while_pending

HELP = "Restart services (all by default) and wait until healthy (`up` picks up a new checkout)"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("services", nargs="*", help="services to restart (default: all)")
    parser.add_argument("--no-wait", action="store_true", help="return without waiting for healthy")


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if refused_while_pending(ctx, "Not restarted"):
        return 1
    restarted = ctx.compose("restart", *args.services, capture=False)
    if not restarted.ok:
        return restarted.returncode
    if args.no_wait:
        return 0
    health = wait_healthy(ctx)
    ctx.say(health.describe())
    return 0 if health.healthy else 1
