"""``cave check``: validate the Compose file, the radio receiver's settings in ``.env`` (when
there are any) and the Home Assistant configuration.

Home Assistant's ``check_config`` runs on a copy of ``/config``, never on the live one: it loads
the stored registries, and a Home Assistant newer than the one that wrote them (the checked-out
release's, before ``up``) writes a stored file it reads back in its own format. The copy is made
as the update's is (``_update_precheck.config_copy``), while the command holds the lock, and
removed when the check is over: as root in its own ``CAVE_DATA/.cave/ops/check``, as the service
user in ``CAVE_DATA/.cave/check`` (``_update_precheck.check_dir``). Run as the service user, the
command cannot read what root's containers keep to themselves (Home Assistant's
``.storage/auth``, for example): it leaves those files out and names them; run as root, it
copies them too.
"""

from __future__ import annotations

import argparse
import dataclasses

from .. import envfile, logins, radio
from ..container import run_in_homeassistant
from ..context import Context
from ..errors import CaveError
from ..lock import LockBusy
from ..paths import CONTAINER_CONFIG
from . import _server
from . import _update_precheck as precheck
from ._common import require_initialised

HELP = (
    "Validate the Compose file, the radio receiver's settings and the Home Assistant "
    "configuration in the pinned image"
)


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    failed = False

    ctx.say("Compose file ...")
    compose = ctx.compose("config", "--quiet")
    if compose.ok:
        ctx.say("  ok")
    else:
        failed = True
        ctx.warn(compose.output.strip())

    # Home Assistant's broker login is the one the access control list names (mosquitto/acl).
    problem = logins.home_assistant_user_problem(ctx.env)
    if problem is not None:
        failed = True
        ctx.warn(problem)

    # A word to the owner, not a failure: the stack runs with it as with `1`.
    unclear = envfile.auto_update_problem(ctx.env)
    if unclear is not None:
        ctx.warn(unclear)

    # Only where the radio is used: a home without it sees nothing of this.
    if any(ctx.env.get(name) for name in ("CAVE_WMBUS_RECEIVER", radio.PPM_VARIABLE)):
        ctx.say("Radio receiver settings ...")
        problems = radio.receiver_problems(ctx.env)
        if problems:
            failed = True
            for receiver_problem in problems:
                ctx.warn(f"  {receiver_problem}")
        else:
            ctx.say("  ok")

    ctx.say("Home Assistant configuration, on a copy of the state ...")
    try:
        with ctx.lock("check"):
            rejected: str | None = _check_config(ctx)
    except LockBusy as error:
        rejected = str(error)
    if rejected is None:
        ctx.say("  ok")
    else:
        failed = True
        ctx.warn(rejected)

    return 1 if failed else 0


def _check_config(ctx: Context) -> str | None:
    """Home Assistant's ``check_config`` on a copy of the state: ``None`` when it passes, else
    what to show. A one-off container of the pinned image with the service's mounts over the
    copy: it works while Home Assistant is down, and does not touch a running one."""
    try:
        if _server.is_root():  # the copy goes into root's own .cave/ops, as the update's
            _server.require_own_ops(ctx)
        with precheck.config_copy(ctx, for_check=True) as stand_in:
            copy_ctx = dataclasses.replace(
                ctx, compose_env={**ctx.compose_env, "CAVE_DATA": str(stand_in)}
            )
            result = run_in_homeassistant(
                copy_ctx,
                ["-m", "homeassistant", "--script", "check_config", "--config", CONTAINER_CONFIG],
            )
    except (CaveError, OSError) as error:
        return f"The copy of the state for the configuration check could not be made: {error}"
    return None if result.ok else result.output.strip()
