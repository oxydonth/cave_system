"""The optional files and integrations of a home, in one table (concept sections 4.2, 4.4, 4.5).

Beside ``heating.yaml`` a home may have ``costs.yaml``, ``garage.yaml``, ``cooling.yaml``,
``lamps.yaml``, ``laundry.yaml`` and ``plan.yaml``. Each is one row of ``ROWS``: the file a person
edits, its applied copy, the validator that judges both, what that validator reads beside the
file, and, for the four that are Home Assistant integrations, the component and the repair issues
by which it says that it refused its applied copy. The health check, ``update``'s check of a new
release, ``restore``'s check of the applied copies, ``apply``, ``demo``, ``status`` and the
dashboard's arguments each read the rows in order; none of them names a file. A new optional
integration is a row here, plus its ``cave/<name>.yaml`` and ``.applied`` properties in
``paths.py`` and its module (``validate``, ``validation_result``, ``store_applied``).

The order of ``ROWS`` is the order in which every command does its steps: validations, stores
and reloads. A reader looks ``ROWS`` up when it runs, never when it is imported.

Not in the table: ``heating.yaml``, which is not optional and which every other file is judged
against, and what only one command does for one row (``apply``'s and ``demo``'s radio set-up
for the costs, the lamps' automations).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import cooling, costs, garage, lamps, laundry, plan
from .paths import CONTAINER_CONFIG, Paths
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

Verdict = tuple[Result, tuple[str, ...]]
Others = Mapping[str, bytes | None]
"""The edited bytes of the files a validator needs (``Integration.needs``), by row key; ``None``
for a file the home does not have."""

HEATING_VALIDATOR = "validator"
"""What ``update`` calls the heating's validator; every row's is ``"<key> validator"``."""
HEATING_EDITED = "cave/heating.yaml"


@dataclass(frozen=True)
class Integration:
    """One optional file of a home, and everything the commands do with it."""

    key: str
    """The row's name: ``costs``. Also the name of the file's keys in ``Others``."""
    name: str
    """The file's name, in ``cave/`` and in ``cave/.applied/``: ``costs.yaml``."""
    component: str | None
    """The Home Assistant integration that reads the applied copy (``cave_costs``), or ``None``
    for a file that is no integration (the lamps' and the plan's): nothing is asked of Home
    Assistant about it, and nothing reloaded."""
    edited: Callable[[Paths], Path]
    """The file as a person edits it."""
    applied: Callable[[Paths], Path]
    """The last version that passed validation, which the integration reads."""
    demo_source: Path
    """The checkout's file that ``demo`` takes as the edited one."""
    validate: Callable[[Context, bytes, str, bytes, Others], Verdict]
    """Validate these bytes of the file (labelled with the second argument) against the bytes of
    ``heating.yaml`` and of the files in ``needs``."""
    validation_result: Callable[[Context], Verdict]
    """The applied copy against the applied copies it needs, with the checked-out release's
    validator (``update``'s and ``restore``'s check)."""
    store_applied: Callable[[Context, bytes | None], bool]
    """Store the copy atomically, or remove it for ``None``; whether anything changed."""
    needs: tuple[str, ...] = ()
    """The keys of the rows whose edited file the validator reads beside ``heating.yaml``."""
    refusals: tuple[str, ...] = ()
    """The repair issues of ``component`` that say it refused its applied copy (concept 4.5)."""
    stay: str | None = None
    """What stays in effect when only the applied copy is left, for ``status``'s line of the
    file; ``None``: ``status`` has no line for it."""
    generator_flag: str | None = None
    """The dashboard generator's option that takes the applied copy; ``None``: none does."""
    also_untouched: str = ""
    """What else is left as it was when ``apply`` refuses this file, after "the dashboard"."""

    @property
    def validator(self) -> str:
        """What ``update`` and ``restore`` call this file's validator in their messages."""
        return f"{self.key} validator"

    @property
    def edited_name(self) -> str:
        """The file a person edits, as the messages name it."""
        return f"cave/{self.name}"

    @property
    def applied_in_container(self) -> str:
        return f"{CONTAINER_CONFIG}/cave/.applied/{self.name}"


COSTS = Integration(
    key="costs",
    name="costs.yaml",
    component="cave_costs",
    edited=lambda paths: paths.costs,
    applied=lambda paths: paths.costs_applied,
    demo_source=Path("sim") / "demo" / "costs.yaml",
    validate=lambda ctx, content, label, heating, others: costs.validate(
        ctx, content, heating, label, others["cooling"]
    ),
    validation_result=costs.validation_result,
    store_applied=costs.store_applied,
    needs=("cooling",),
    refusals=("applied_file_invalid",),
    generator_flag="--costs",
)
GARAGE = Integration(
    key="garage",
    name="garage.yaml",
    component="cave_garage",
    edited=lambda paths: paths.garage,
    applied=lambda paths: paths.garage_applied,
    demo_source=Path("sim") / "demo" / "garage.yaml",
    validate=lambda ctx, content, label, heating, others: garage.validate(ctx, content, label),
    validation_result=garage.validation_result,
    store_applied=garage.store_applied,
    refusals=("applied_file_invalid",),
    generator_flag="--garage",
)
COOLING = Integration(
    key="cooling",
    name="cooling.yaml",
    component="cave_cooling",
    edited=lambda paths: paths.cooling,
    applied=lambda paths: paths.cooling_applied,
    demo_source=Path("sim") / "demo" / "cooling.yaml",
    validate=lambda ctx, content, label, heating, others: cooling.validate(
        ctx, content, heating, label
    ),
    validation_result=cooling.validation_result,
    store_applied=cooling.store_applied,
    refusals=("applied_file_invalid",),
    generator_flag="--cooling",
)
LAMPS = Integration(
    key="lamps",
    name="lamps.yaml",
    component=None,
    edited=lambda paths: paths.lamps,
    applied=lambda paths: paths.lamps_applied,
    demo_source=Path("sim") / "demo" / "lamps.yaml",
    # Against the garage door applied with it: its relay is no lamp.
    validate=lambda ctx, content, label, heating, others: lamps.validate(
        ctx, content, heating, label, others["garage"]
    ),
    validation_result=lamps.validation_result,
    store_applied=lamps.store_applied,
    needs=("garage",),
    stay="the lamps stay",
    generator_flag="--lamps",
    also_untouched=", the lamps' automations",
)
LAUNDRY = Integration(
    key="laundry",
    name="laundry.yaml",
    component="cave_laundry",
    edited=lambda paths: paths.laundry,
    applied=lambda paths: paths.laundry_applied,
    demo_source=Path("sim") / "demo" / "laundry.yaml",
    validate=lambda ctx, content, label, heating, others: laundry.validate(ctx, content, label),
    validation_result=laundry.validation_result,
    store_applied=laundry.store_applied,
    refusals=("applied_file_invalid",),
    stay="the machines stay",
    generator_flag="--laundry",
)
PLAN = Integration(
    key="plan",
    name="plan.yaml",
    component=None,
    edited=lambda paths: paths.plan,
    applied=lambda paths: paths.plan_applied,
    demo_source=Path("sim") / "demo" / "plan.yaml",
    # It places the heating's rooms and the lamps.
    validate=lambda ctx, content, label, heating, others: plan.validate(
        ctx, content, heating, label, others["lamps"]
    ),
    validation_result=plan.validation_result,
    store_applied=plan.store_applied,
    needs=("lamps",),
    stay="the plan's rooms stay",
    generator_flag="--plan",
)

ROWS: tuple[Integration, ...] = (COSTS, GARAGE, COOLING, LAMPS, LAUNDRY, PLAN)


def components() -> tuple[Integration, ...]:
    """The rows that are Home Assistant integrations, in order."""
    return tuple(row for row in ROWS if row.component is not None)


def edited_file(validator: str) -> str | None:
    """The file a person edits for the validator ``update`` calls ``validator``, or ``None``."""
    if validator == HEATING_VALIDATOR:
        return HEATING_EDITED
    return next((row.edited_name for row in ROWS if row.validator == validator), None)
