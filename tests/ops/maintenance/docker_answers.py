"""The rig's ``docker compose ps`` answering with a value no Docker should give."""

from __future__ import annotations

import json
from typing import Any

from cave_ops.runner import Result


def answer(stack: Any, monkeypatch: Any, field: str, value: object, releases: set[str]) -> None:
    """``field`` of every container is ``value`` while a release of ``releases`` runs; the set
    may be filled later."""
    real = stack.handle

    def handle(args: tuple[str, ...], cwd: Any, env: Any) -> Result:
        result = real(args, cwd, env)
        if "ps" not in args or "--format" not in args or stack.running not in releases:
            return result
        items = [{**json.loads(line), field: value} for line in result.stdout.splitlines()]
        return Result(args, 0, "\n".join(map(json.dumps, items)))

    monkeypatch.setattr(stack, "handle", handle)
