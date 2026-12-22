"""A made-up row of the table of optional integrations (``cave_ops/integrations.py``): a "pump",
a file ``cave/pump.yaml`` read by an integration ``cave_pump``. Its validator is an object of this
file that records what it was asked and accepts or refuses on demand, so that a test can show that
a reader of the table reaches a row it has never heard of, without Docker or Home Assistant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cave_ops import integrations
from cave_ops.runner import Result

PUMP = "version: 1\npump: yes\n"
BAD = "pump field wrong"


class Pump:
    """The pump's validator: what it was asked, and whether it accepts."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple[str, ...]]] = []
        self.accepts = True

    def verdict(self, what: str) -> tuple[Result, tuple[str, ...]]:
        if self.accepts:
            return Result((what,), 0, "", ""), (f"pump {what} fine",)
        return Result((what,), 1, BAD, ""), (BAD,)

    def validate(
        self, ctx: Any, content: bytes, label: str, heating: bytes, others: Any
    ) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validate", (label, content.decode(), *sorted(others))))
        return self.verdict("validate")

    def validation_result(self, ctx: Any) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validation_result", (str(ctx.paths.root),)))
        return self.verdict("check")

    def store_applied(self, ctx: Any, content: bytes | None) -> bool:
        target = ctx.paths.ha_config / "cave" / ".applied" / "pump.yaml"
        if content is None:
            existed = target.exists()
            target.unlink(missing_ok=True)
            return existed
        changed = not target.exists() or target.read_bytes() != content
        target.write_bytes(content)
        return changed

    def row(self) -> integrations.Integration:
        return integrations.Integration(
            key="pump",
            name="pump.yaml",
            component="cave_pump",
            edited=lambda paths: paths.ha_config / "cave" / "pump.yaml",
            applied=lambda paths: paths.ha_config / "cave" / ".applied" / "pump.yaml",
            demo_source=Path("sim") / "demo" / "pump.yaml",
            validate=self.validate,
            validation_result=self.validation_result,
            store_applied=self.store_applied,
            needs=("garage",),
            refusals=("applied_file_invalid", "pump_broken"),
            stay="the pump stays",
            generator_flag="--pump",
        )
