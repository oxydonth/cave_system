"""The optional files and integrations of a home, in one table (concept sections 4.2, 4.4, 4.5).

Beside ``heating.yaml`` a home may have the files of ``ROWS``, such as ``costs.yaml``. Each is one
row: the file a person edits and its applied copy, both named after the row's key; what the
validator that judges both reads beside the file; the mode of the copies; and, for a file that is
read by a Home Assistant integration, the component and the repair issues by which it says that
it refused its applied copy. The health check, ``update``'s check of a new release,
``restore``'s check of the applied copies, ``apply``, ``demo``, ``status`` and the dashboard's
arguments each read the rows in order; none of them names a file.

Every row is validated and stored by ``optional_file.py``. A file that needs more names a module
of its own (``Integration.module``) with the same three functions. The modules are imported
when a row first uses them, not here: the health check, which the watch runs, reads this table,
and the validators are not the watch's code.

A new optional file is a row here. What else has to name it, such as ``compose.yaml`` and the
tests' and documents' lists, ``tests/docs/test_optional_file_places.py`` says for every row.

The order of ``ROWS`` is the order in which every command does its steps: validations, stores
and reloads. A reader looks ``ROWS`` up when it runs, never when it is imported (but for two
constants, ``apply``'s help and ``state.MOUNT_DIRS``).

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

from .paths import CONTAINER_CONFIG, CONTAINER_TOOLS, Paths
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

Verdict = tuple[Result, tuple[str, ...]]
"""The validator's result and its messages."""
Others = Mapping[str, bytes | None]
"""The bytes of the files a validator needs (``Integration.needs``), by row key; ``None`` for a
file the home does not have."""


def _module(name: str) -> Any:
    """A module that validates and stores a row's file, imported when it is first used. The health
    check, which ``cave watch`` runs, reads this table; the validators are not the watch's code
    (``tests/server/scope.py`` follows imports), so the table does not import them."""
    return import_module(f"{__package__}.{name}")


def load_validators() -> None:
    """Import the modules of every row now. The commands that can replace their own
    checkout (``update`` and ``restore``, also the one that rolls back) call this when they are
    imported, as they imported the modules before this table: a module loaded after the checkout
    changed would be the other release's, written against other helpers of ``cave_ops``."""
    for row in ROWS:
        _module(row.module)


HEATING_VALIDATOR = "validator"
"""What ``update`` calls the heating's validator; every row's is ``"<key> validator"``."""
HEATING_EDITED = "cave/heating.yaml"


@dataclass(frozen=True)
class Integration:
    """One optional file of a home, and everything the commands do with it."""

    key: str
    """The row's name, ``costs``: the file is ``costs.yaml``, and the option by which another
    file's validator gets it is ``--costs``."""
    component: str | None
    """The Home Assistant integration that reads the applied copy (``cave_costs``), or ``None``
    for a file that is no integration (the lamps', the cameras', the TV's and the plan's): nothing
    is asked of Home Assistant about it, and nothing reloaded."""
    against_heating: bool = False
    """Whether the validator judges the file against ``heating.yaml`` (``--heating``)."""
    needs: tuple[str, ...] = ()
    """The keys of the rows whose file the validator reads too, where the home has it."""
    told_without: tuple[str, ...] = ()
    """Those of ``needs`` whose absence the validator is told, with ``--no-<key>``."""
    mode: int = 0o644
    """The mode of the applied copy and of the copies made for the validator."""
    module: str = "optional_file"
    """The module of ``cave_ops`` with ``validate``, ``validation_result`` and ``store_applied``
    for this file."""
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
    def name(self) -> str:
        """The file's name, in ``cave/`` and in ``cave/.applied/``: ``costs.yaml``."""
        return f"{self.key}.yaml"

    def edited(self, paths: Paths) -> Path:
        """The file as a person edits it."""
        return paths.edited(self.key)

    def applied(self, paths: Paths) -> Path:
        """The last version that passed validation, which the integration or the dashboard
        generator reads."""
        return paths.applied(self.key)

    @property
    def demo_source(self) -> Path:
        """The checkout's file that ``demo`` takes as the edited one; a demo goes without a file
        that is not there."""
        return Path("sim") / "demo" / self.name

    @property
    def validator_command(self) -> list[str]:
        """The validator, as arguments for the container's Python: the integration's module, or
        for a file that is none the tool beside the dashboard generator."""
        if self.component is not None:
            return ["-m", f"custom_components.{self.component}.validate"]
        return [f"{CONTAINER_TOOLS}/{self.key}.py"]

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

    def validate(
        self, ctx: Context, content: bytes, label: str, heating: bytes, others: Others
    ) -> Verdict:
        """Validate these bytes of the file (labelled with ``label``) against the bytes of
        ``heating.yaml`` and of the files in ``needs``."""
        return cast(
            Verdict, _module(self.module).validate(ctx, self, content, label, heating, others)
        )

    def validation_result(self, ctx: Context) -> Verdict:
        """The applied copy against the applied copies it needs, with the checked-out release's
        validator (``update``'s and ``restore``'s check)."""
        return cast(Verdict, _module(self.module).validation_result(ctx, self))

    def store_applied(self, ctx: Context, content: bytes | None) -> bool:
        """Store the copy atomically, or remove it for ``None``; whether anything changed."""
        return cast(bool, _module(self.module).store_applied(ctx, self, content))


# Concept section 15.9. A radiator belongs to a room of the heating's file, and a costed cooled
# room to a room of the cooling's (issue #90). With allocators received by radio the file holds
# their keys (work package 30); Home Assistant's container reads the copies as root.
COSTS = Integration(
    key="costs",
    component="cave_costs",
    against_heating=True,
    needs=("cooling",),
    told_without=("cooling",),
    mode=0o600,
    refusals=("applied_file_invalid",),
    generator_flag="--costs",
)
# Concept section 13.5.
GARAGE = Integration(
    key="garage",
    component="cave_garage",
    refusals=("applied_file_invalid",),
    generator_flag="--garage",
)
# Concept section 14.5. A cooled room's heating room is a room of the heating's file.
COOLING = Integration(
    key="cooling",
    component="cave_cooling",
    against_heating=True,
    refusals=("applied_file_invalid",),
    generator_flag="--cooling",
)
# Concept section 18.4. A lamp's room is a room of the heating's file; the garage door's relay is
# no lamp, and a machine's switch is none either.
LAMPS = Integration(
    key="lamps",
    component=None,
    against_heating=True,
    needs=("garage", "laundry"),
    told_without=("laundry",),
    stay="the lamps stay",
    generator_flag="--lamps",
    also_untouched=", the lamps' automations",
)
# Concept section 17.4.
LAUNDRY = Integration(
    key="laundry",
    component="cave_laundry",
    refusals=("applied_file_invalid",),
    stay="the machines stay",
    generator_flag="--laundry",
)
# Concept section 19.4. The demo has no mailbox, so it has no such file.
PARCELS = Integration(
    key="parcels",
    component="cave_parcels",
    refusals=("applied_file_invalid",),
    stay="the parcels stay",
    generator_flag="--parcels",
)
# Concept section 20.4. Against the files whose entities no camera may name: the garage door's
# relay would be switched as a detection, and a movement must decide nothing (rules C6 and C7).
CAMERAS = Integration(
    key="cameras",
    component=None,
    against_heating=True,
    needs=("garage", "lamps", "laundry"),
    stay="the cameras stay",
    generator_flag="--cameras",
    also_untouched=", the cameras' automations",
)
# Concept section 21. The file may hold the home's address (rule T12), and beside it is the city's
# calendar. The demo makes its calendar itself (``commands/demo.py``).
BINS = Integration(
    key="bins",
    component="cave_bins",
    mode=0o600,
    module="bins",
    refusals=("applied_file_invalid",),
    stay="the bin days stay",
    note=lambda ctx: cast("str | None", _module("bins").note(ctx)),
    generator_flag="--bins",
)
# Concept section 23.3. The TV names no entity of the heating, and ``film_lamp`` names a lamp of
# the file. The demo's TV is a template helper that ``demo`` makes.
TV = Integration(
    key="tv",
    component=None,
    against_heating=True,
    needs=("lamps",),
    stay="the TV stays",
    generator_flag="--tv",
    also_untouched=", the TV's automations",
)
# Concept section 24. A calendar that steers the home, in heating.yaml, is refused (X13). The
# demo's list and calendar are Home Assistant's local ones, which ``demo`` makes.
HOUSEHOLD = Integration(
    key="household",
    component=None,
    against_heating=True,
    stay="the shopping list and appointments stay",
    generator_flag="--household",
    also_untouched=", the calendars' automation",
)
# Concept sections 4.2 and 6. It places the heating's rooms, the lamps, the machines, the TV and
# the cameras.
PLAN = Integration(
    key="plan",
    component=None,
    against_heating=True,
    needs=("lamps", "laundry", "tv", "cameras"),
    module="plan",
    stay="the plan's rooms stay",
    note=lambda ctx: cast("str | None", _module("plan").note(ctx)),
    generator_flag="--plan",
)
# Concept section 22.5. The file may name a region and kinds of pollen (rule U21). No demo, test or
# rehearsal asks the weather service, so the demo has no such file.
DWD = Integration(
    key="dwd",
    component="cave_dwd",
    mode=0o600,
    module="dwd",
    refusals=("applied_file_invalid",),
    stay="the weather warnings stay",
    generator_flag="--dwd",
)
# Concept section 6.1. The demo's batteries have no history, so its sensor shows nothing due.
BATTERIES = Integration(
    key="batteries",
    component="cave_batteries",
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
