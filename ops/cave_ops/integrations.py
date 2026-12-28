"""The optional files and integrations of a home, in one table (concept sections 4.2, 4.4, 4.5).

Beside ``heating.yaml`` a home may have ``costs.yaml``, ``garage.yaml``, ``cooling.yaml``,
``lamps.yaml``, ``laundry.yaml``, ``parcels.yaml``, ``cameras.yaml``, ``bins.yaml``,
``dwd.yaml``, ``batteries.yaml``, ``tv.yaml``, ``household.yaml`` and ``plan.yaml``. Each is one
row of ``ROWS``:
the file a person edits, its applied copy, the validator that judges both, what that validator
reads beside the file, and, for the eight that are Home Assistant integrations, the component
and the repair issues by which it says that it refused its applied copy. The health check,
``update``'s check of a new release,
``restore``'s check of the applied copies, ``apply``, ``demo``, ``status`` and the dashboard's
arguments each read the rows in order; none of them names a file. A new optional integration is a
row here, plus its ``cave/<name>.yaml`` and ``.applied`` properties in ``paths.py``, its module
(``validate``, ``validation_result``, ``store_applied``) and the server rehearsal's file for it
(``tests/server/options/``). The validators' modules are imported
when a row first uses them, not here: the health check, which the watch runs, reads this table,
and the validators are not the watch's code.

The order of ``ROWS`` is the order in which every command does its steps: validations, stores
and reloads. A reader looks ``ROWS`` up when it runs, never when it is imported.

Not in the table: ``heating.yaml``, which is not optional and which every other file is judged
against, and what only one command does for one row (``apply``'s and ``demo``'s radio set-up
for the costs, the lamps', cameras', TV's and household's automations).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from .paths import CONTAINER_CONFIG, Paths
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

Verdict = tuple[Result, tuple[str, ...]]
Others = Mapping[str, bytes | None]
"""The edited bytes of the files a validator needs (``Integration.needs``), by row key; ``None``
for a file the home does not have."""


def _module(name: str) -> Any:
    """The module of a row's validator, imported when it is first used. The health check, which
    ``cave watch`` runs, reads this table; the validators are not the watch's code
    (``tests/server/scope.py`` follows imports), so the table does not import them."""
    return import_module(f"{__package__}.{name}")


def load_validators() -> None:
    """Import the validators' modules of every row now. The commands that can replace their own
    checkout (``update`` and ``restore``, also the one that rolls back) call this when they are
    imported, as they imported the modules before this table: a module loaded after the checkout
    changed would be the other release's, written against other helpers of ``cave_ops``."""
    for row in ROWS:
        _module(row.key)


def _validator(
    name: str, *, with_heating: bool
) -> Callable[[Context, bytes, str, bytes, Others], Verdict]:
    """The row's ``validate``: the module's ``validate(ctx, content, [heating,] label, *needs)``,
    with the edited bytes of the files in ``needs``, in their order, after the label."""

    def validate(
        ctx: Context, content: bytes, label: str, heating: bytes, others: Others
    ) -> Verdict:
        module = _module(name)
        if with_heating:
            return cast(Verdict, module.validate(ctx, content, heating, label, *others.values()))
        return cast(Verdict, module.validate(ctx, content, label, *others.values()))

    return validate


def _result(name: str) -> Callable[[Context], Verdict]:
    return lambda ctx: cast(Verdict, _module(name).validation_result(ctx))


def _store(name: str) -> Callable[[Context, bytes | None], bool]:
    return lambda ctx, content: cast(bool, _module(name).store_applied(ctx, content))


HEATING_VALIDATOR = "validator"
"""What ``update`` calls the heating's validator; every row's is ``"<key> validator"``."""
HEATING_EDITED = "cave/heating.yaml"


@dataclass(frozen=True)
class Integration:
    """One optional file of a home, and everything the commands do with it."""

    key: str
    """The row's name: ``costs``. Also the name of the file's keys in ``Others``, and of the
    module of its validator (``load_validators`` imports it by this name)."""
    name: str
    """The file's name, in ``cave/`` and in ``cave/.applied/``: ``costs.yaml``."""
    component: str | None
    """The Home Assistant integration that reads the applied copy (``cave_costs``), or ``None``
    for a file that is no integration (the lamps', the cameras', the TV's and the plan's): nothing
    is asked of Home Assistant about it, and nothing reloaded."""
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
    note: Callable[[Context], str | None] | None = None
    """What ``status`` adds to this file's line, if anything."""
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
    edited=lambda paths: paths.edited("costs"),
    applied=lambda paths: paths.applied("costs"),
    demo_source=Path("sim") / "demo" / "costs.yaml",
    validate=_validator("costs", with_heating=True),
    validation_result=_result("costs"),
    store_applied=_store("costs"),
    needs=("cooling",),
    refusals=("applied_file_invalid",),
    generator_flag="--costs",
)
GARAGE = Integration(
    key="garage",
    name="garage.yaml",
    component="cave_garage",
    edited=lambda paths: paths.edited("garage"),
    applied=lambda paths: paths.applied("garage"),
    demo_source=Path("sim") / "demo" / "garage.yaml",
    validate=_validator("garage", with_heating=False),
    validation_result=_result("garage"),
    store_applied=_store("garage"),
    refusals=("applied_file_invalid",),
    generator_flag="--garage",
)
COOLING = Integration(
    key="cooling",
    name="cooling.yaml",
    component="cave_cooling",
    edited=lambda paths: paths.edited("cooling"),
    applied=lambda paths: paths.applied("cooling"),
    demo_source=Path("sim") / "demo" / "cooling.yaml",
    validate=_validator("cooling", with_heating=True),
    validation_result=_result("cooling"),
    store_applied=_store("cooling"),
    refusals=("applied_file_invalid",),
    generator_flag="--cooling",
)
LAMPS = Integration(
    key="lamps",
    name="lamps.yaml",
    component=None,
    edited=lambda paths: paths.edited("lamps"),
    applied=lambda paths: paths.applied("lamps"),
    demo_source=Path("sim") / "demo" / "lamps.yaml",
    # Against the garage door applied with it: its relay is no lamp, and against the laundry: a
    # machine's switch is none either.
    validate=_validator("lamps", with_heating=True),
    validation_result=_result("lamps"),
    store_applied=_store("lamps"),
    needs=("garage", "laundry"),
    stay="the lamps stay",
    generator_flag="--lamps",
    also_untouched=", the lamps' automations",
)
LAUNDRY = Integration(
    key="laundry",
    name="laundry.yaml",
    component="cave_laundry",
    edited=lambda paths: paths.edited("laundry"),
    applied=lambda paths: paths.applied("laundry"),
    demo_source=Path("sim") / "demo" / "laundry.yaml",
    validate=_validator("laundry", with_heating=False),
    validation_result=_result("laundry"),
    store_applied=_store("laundry"),
    refusals=("applied_file_invalid",),
    stay="the machines stay",
    generator_flag="--laundry",
)
PARCELS = Integration(
    key="parcels",
    name="parcels.yaml",
    component="cave_parcels",
    edited=lambda paths: paths.edited("parcels"),
    applied=lambda paths: paths.applied("parcels"),
    # The demo has no mailbox, so there is no such file: the demo goes without parcels.
    demo_source=Path("sim") / "demo" / "parcels.yaml",
    validate=_validator("parcels", with_heating=False),
    validation_result=_result("parcels"),
    store_applied=_store("parcels"),
    refusals=("applied_file_invalid",),
    stay="the parcels stay",
    generator_flag="--parcels",
)
CAMERAS = Integration(
    key="cameras",
    name="cameras.yaml",
    component=None,
    edited=lambda paths: paths.edited("cameras"),
    applied=lambda paths: paths.applied("cameras"),
    demo_source=Path("sim") / "demo" / "cameras.yaml",
    # Against the files whose entities no camera may name: the garage door's relay would be
    # switched as a detection, and a movement must decide nothing (rules C6 and C7).
    validate=_validator("cameras", with_heating=True),
    validation_result=_result("cameras"),
    store_applied=_store("cameras"),
    needs=("garage", "lamps", "laundry"),
    stay="the cameras stay",
    generator_flag="--cameras",
    also_untouched=", the cameras' automations",
)
BINS = Integration(
    key="bins",
    name="bins.yaml",
    component="cave_bins",
    edited=lambda paths: paths.edited("bins"),
    applied=lambda paths: paths.applied("bins"),
    # The demo makes its calendar itself (``commands/demo.py``).
    demo_source=Path("sim") / "demo" / "bins.yaml",
    validate=_validator("bins", with_heating=False),
    validation_result=_result("bins"),
    store_applied=_store("bins"),
    refusals=("applied_file_invalid",),
    stay="the bin days stay",
    note=lambda ctx: cast("str | None", _module("bins").note(ctx)),
    generator_flag="--bins",
)
TV = Integration(
    key="tv",
    name="tv.yaml",
    component=None,
    edited=lambda paths: paths.edited("tv"),
    applied=lambda paths: paths.applied("tv"),
    # The demo's TV is a template helper that ``demo`` makes.
    demo_source=Path("sim") / "demo" / "tv.yaml",
    validate=_validator("tv", with_heating=True),
    validation_result=_result("tv"),
    store_applied=_store("tv"),
    # ``film_lamp`` names a lamp of the file.
    needs=("lamps",),
    stay="the TV stays",
    generator_flag="--tv",
    also_untouched=", the TV's automations",
)
HOUSEHOLD = Integration(
    key="household",
    name="household.yaml",
    component=None,
    edited=lambda paths: paths.edited("household"),
    applied=lambda paths: paths.applied("household"),
    # The demo's list and calendar are Home Assistant's local ones, which ``demo`` makes.
    demo_source=Path("sim") / "demo" / "household.yaml",
    # Against heating.yaml: a calendar that steers the home is refused (concept 24, X13).
    validate=_validator("household", with_heating=True),
    validation_result=_result("household"),
    store_applied=_store("household"),
    stay="the shopping list and appointments stay",
    generator_flag="--household",
    also_untouched=", the calendars' automation",
)
PLAN = Integration(
    key="plan",
    name="plan.yaml",
    component=None,
    edited=lambda paths: paths.edited("plan"),
    applied=lambda paths: paths.applied("plan"),
    demo_source=Path("sim") / "demo" / "plan.yaml",
    # It places the heating's rooms, the lamps, the machines, the TV and the cameras.
    validate=_validator("plan", with_heating=True),
    validation_result=_result("plan"),
    store_applied=_store("plan"),
    needs=("lamps", "laundry", "tv", "cameras"),
    stay="the plan's rooms stay",
    note=lambda ctx: cast("str | None", _module("plan").note(ctx)),
    generator_flag="--plan",
)

DWD = Integration(
    key="dwd",
    name="dwd.yaml",
    component="cave_dwd",
    edited=lambda paths: paths.edited("dwd"),
    applied=lambda paths: paths.applied("dwd"),
    # No demo, test or rehearsal asks the weather service, so there is no such file.
    demo_source=Path("sim") / "demo" / "dwd.yaml",
    validate=_validator("dwd", with_heating=False),
    validation_result=_result("dwd"),
    store_applied=_store("dwd"),
    refusals=("applied_file_invalid",),
    stay="the weather warnings stay",
    generator_flag="--dwd",
)

BATTERIES = Integration(
    key="batteries",
    name="batteries.yaml",
    component="cave_batteries",
    edited=lambda paths: paths.edited("batteries"),
    applied=lambda paths: paths.applied("batteries"),
    # The demo's batteries have no history, so its sensor shows nothing due.
    demo_source=Path("sim") / "demo" / "batteries.yaml",
    validate=_validator("batteries", with_heating=False),
    validation_result=_result("batteries"),
    store_applied=_store("batteries"),
    refusals=("applied_file_invalid",),
    stay="the battery forecast stays",
    generator_flag="--batteries",
)

ROWS: tuple[Integration, ...] = (
    COSTS,
    GARAGE,
    COOLING,
    LAMPS,
    LAUNDRY,
    PARCELS,
    CAMERAS,
    BINS,
    DWD,
    BATTERIES,
    TV,
    HOUSEHOLD,
    PLAN,
)


def components() -> tuple[Integration, ...]:
    """The rows that are Home Assistant integrations, in order."""
    return tuple(row for row in ROWS if row.component is not None)


def edited_file(validator: str) -> str | None:
    """The file a person edits for the validator ``update`` calls ``validator``, or ``None``."""
    if validator == HEATING_VALIDATOR:
        return HEATING_EDITED
    return next((row.edited_name for row in ROWS if row.validator == validator), None)
