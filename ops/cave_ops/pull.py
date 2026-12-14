"""Pulling the stack's images, tried again after a failure that may pass.

One reset connection to a registry fails ``docker compose pull`` as a whole; tried again a few
seconds later it usually works, and Docker keeps the layers it already has, so the next try
fetches only what is missing. ``pull`` therefore tries up to ``len(WAITS) + 1`` times, waiting
``WAITS`` seconds between the tries, and logs each failed try with its output. It does not try
again when the output names an image or tag that the registry does not have (``PERMANENT``): that
does not change within a minute. The output is read by its words, and either guess can be wrong.
A missing image that is not recognised (Docker's words changed) is tried again all the same, which
costs only the waits. A passing failure taken for a missing image is not tried again: the caller
reports it as it did before there were retries (the update: the next run tries again).

All tries together, waits included, take at most ``budget`` seconds: each try is given what is
left of it, and a try starts only if it would have more time than the wait before it. So a
caller's time bound stays what it was with a single pull. The result is that of the last try.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .runner import Result, tail

if TYPE_CHECKING:
    from .context import Context

WAITS = (10.0, 30.0)
"""Seconds before the second and the third try: a dropped connection or a registry's moment of
trouble is usually over after a few seconds, and three tries add less than a minute to a pull
that fails for good (no internet), against the hours its caller may take."""
PERMANENT = (
    re.compile(r"manifest unknown"),
    re.compile(r"no matching manifest"),
    re.compile(r"repository does not exist"),
    re.compile(r"name unknown"),
    re.compile(r"repository \S+ not found"),
    re.compile(r'failed to resolve reference "[^"]+": \S+: not found'),
)
"""Docker's words for an image, tag or digest that the registry does not have
(or not for this processor): a tag or digest unknown (``manifest unknown``), no build for this
processor (``no matching manifest``), a repository that does not exist (Docker Hub's ``pull
access denied ..., repository does not exist``, the registry's ``name unknown`` and Docker's
``repository ... not found``), and the containerd image store's ``failed to resolve reference
"...": ...: not found``. Trying again does not help."""


def permanent(result: Result) -> bool:
    """Whether the failed pull named an image that is not there, so that a retry cannot help."""
    return any(pattern.search(result.output) for pattern in PERMANENT)


def pull(ctx: Context, what: str, *, budget: float) -> Result:
    """``docker compose pull`` for ``ctx`` (its files, project and environment), tried again as
    the module says. ``what`` names the images in the log, as in "the images of v2026.11.15.1"."""
    deadline = ctx.monotonic() + budget
    tries = len(WAITS) + 1
    number = 1
    while True:
        result = ctx.compose("pull", timeout=max(deadline - ctx.monotonic(), 1.0))
        if result.ok:
            return result
        failed = f"Pulling {what} failed (try {number} of {tries}): {tail(result)}."
        if number == tries:
            ctx.warn(f"{failed} Giving up.")
            return result
        if permanent(result):
            ctx.warn(f"{failed} Not trying again: the registry does not have an image it names.")
            return result
        wait = WAITS[number - 1]
        if deadline - ctx.monotonic() - wait <= wait:
            ctx.warn(f"{failed} Not trying again: the time for the pull is up.")
            return result
        ctx.warn(f"{failed} Trying again in {wait:.0f} seconds.")
        ctx.sleep(wait)
        number += 1
