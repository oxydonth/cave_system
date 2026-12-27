"""``cave up``: start the stack and wait until it is healthy.

Once Compose has started the containers, it removes the record of a stack stopped on purpose
(``records.py``), which ``down``, a ``--no-start`` and a fresh ``init`` write: from then on a stack
that is not running or not healthy is something ``cave watch`` reports, and ``cave status`` no
longer says it was stopped on purpose. An ``up`` that fails before anything is started leaves the
record as it was.

It refuses while an update is interrupted or a restore stopped half-way, as ``apply`` does
(``_update_state.maintenance_pending``): the stack would start on a state that is half switched or
half restored. The way out it names finishes that and starts the stack itself. While an update only
waits for a service that does not start, it runs, and starts the others by themselves.

It also refuses a ``CAVE_MQTT_USER`` other than the login the broker's access control list gives
Home Assistant's topics (``logins.home_assistant_user_problem``): the stack would start, and Home
Assistant would receive nothing from the broker.
"""

from __future__ import annotations

import argparse

from .. import logins, radio, starting
from ..context import Context
from ..errors import CaveError
from ..records import clear_stopped
from ..runner import Result
from ..signals import outlives_the_terminal
from . import _update_button as button
from . import _update_state as state
from ._common import require_initialised
from ._update_state import refused_while_pending

HELP = "Create and start the containers of the active profiles, then wait until healthy"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--no-wait", action="store_true", help="return as soon as the containers are started"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        metavar="SECONDS",
        help="how long to wait for healthy (default 300)",
    )


@outlives_the_terminal()
def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if refused_while_pending(ctx, "Not started"):
        return 1
    # Home Assistant's broker login is the one the access control list names (mosquitto/acl):
    # with another, the stack would start and Home Assistant would get none of its topics.
    problem = logins.home_assistant_user_problem(ctx.env)
    if problem is not None:
        raise CaveError(f"Not started: {problem}")
    # Before Compose, which would make a missing bind-mount source itself, as root.
    button.make_directories(ctx)
    # wmbusmeters' configuration, which apply writes as the user who runs it (work package 30).
    radio.prepare(ctx)
    # Always recreate: the code is bind-mounted, so Compose cannot see that a checkout changed
    # (concept section 4.2: "a changed checkout takes effect when the containers are recreated").
    no_wait = args.no_wait
    started, not_started = starting.up(ctx, capture=False)
    if not started.ok and state.waited_for(ctx, state.load(ctx)):
        # An update waits for a service that does not start: it must not keep the others down.
        some, failed, aside = starting.each(ctx)
        if some:
            started, not_started = Result((), 0), {**failed, **aside}
            no_wait = True
    if not started.ok:
        return started.returncode
    try:
        clear_stopped(ctx.paths, ctx.wall())
    except OSError as error:
        ctx.warn(
            f"Could not remove the record of a stack stopped on purpose ({error}); `cave status` "
            "may still say so, and `cave watch` removes it once the containers have run five "
            "minutes."
        )
    button.report_directories(ctx)
    if no_wait:
        for service, cause in not_started.items():
            ctx.warn(f"{service} did not start: {cause}.")
        return 1 if not_started else 0
    ctx.say("Waiting until healthy ...")
    health = starting.wait(ctx, not_started, args.timeout)
    ctx.say(health.describe())
    return 0 if health.healthy else 1
