"""The scenarios in parts that run side by side, each on its own demo (``CAVE_E2E_SHARD``).

The pipeline runs the scenarios of ``test_scenarios.py`` in parallel jobs, each with a demo of its
own (``e2e.yml``). ``CAVE_E2E_SHARD=K/N`` keeps the K-th of N parts: every N-th scenario, starting
with the K-th, in the order written. Each scenario leaves the home as it found it, so any part of
them runs as well as all of them; together the N parts are every scenario, each exactly once,
including those added later, without a list to keep up to date. Without the variable every
scenario runs.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

VARIABLE = "CAVE_E2E_SHARD"


def parse(spec: str) -> tuple[int, int]:
    """``"K/N"`` as ``(K, N)``, with 1 <= K <= N; anything else is an error."""
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", spec)
    if not match:
        raise ValueError(f"{VARIABLE} must be K/N, such as 1/2; got {spec!r}")
    part, parts = int(match[1]), int(match[2])
    if not 1 <= part <= parts:
        raise ValueError(f"{VARIABLE}={spec}: the part must be from 1 to {parts}")
    return part, parts


def select[T](items: Sequence[T], spec: str) -> tuple[list[T], list[T]]:
    """The items of part ``spec`` and the others, each in the order given."""
    part, parts = parse(spec)
    kept = [item for index, item in enumerate(items) if index % parts == part - 1]
    dropped = [item for index, item in enumerate(items) if index % parts != part - 1]
    return kept, dropped
