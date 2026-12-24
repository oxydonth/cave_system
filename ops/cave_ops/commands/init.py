"""``cave init``: create the state, the secrets and ``.env``. Run again, it changes nothing.

Everything is create-if-missing, so a second run changes nothing and says so. The two things
that must stay in step are repaired when they are not: ``.env`` gets a value for every variable
that lacks a usable one (and mode 0600), and the broker's password file is made to accept the
login that ``.env`` names.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
from pathlib import Path

from .. import logins as logins_module
from .. import nofollow
from ..context import Context
from ..envfile import (
    HEADER,
    apply_updates,
    fresh_values,
    load_env,
    missing_names,
    parse_env,
    render,
    write_private,
)
from ..errors import CaveError
from ..logins import resolve, write_stamp
from ..paths import Paths, default_data_dir
from ..records import note_stopped
from ..state import (
    HA_FILES,
    MOUNT_DIRS,
    PLACEHOLDER_DASHBOARD,
    PLACEHOLDER_EXTRAS,
    PLACEHOLDER_FLOOR_PLAN,
    PLACEHOLDER_MONTH,
    PLACEHOLDER_NEON,
    PLACEHOLDER_WALL,
    home_assistant_directories,
)
from . import _update_button as button

HELP = "Create the state directories, secrets and .env (changes nothing when run again)"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data",
        metavar="DIR",
        help="state directory for a new .env (default: /var/lib/cave on a server, else ./data)",
    )


class _Report:
    """Counts what init changed, so that "nothing to do" is only said when it is true."""

    def __init__(self, ctx: Context) -> None:
        self._ctx = ctx
        self.changes = 0

    def _shown(self, what: Path | str) -> Path | str:
        if isinstance(what, Path) and what.is_relative_to(self._ctx.paths.root):
            return what.relative_to(self._ctx.paths.root)
        return what

    def made(self, what: Path | str) -> None:
        self.changes += 1
        self._ctx.say(f"created  {self._shown(what)}")

    def updated(self, what: Path | str, why: str) -> None:
        self.changes += 1
        self._ctx.say(f"updated  {self._shown(what)} ({why})")


def _make_dir(report: _Report, path: Path, mode: int = 0o755) -> None:
    if path.is_dir():
        return
    try:
        path.mkdir(parents=True, mode=mode)
    except OSError as error:
        raise CaveError(
            f"cannot create {path}: {error.strerror}. Run scripts/provision-host.sh first, "
            "or choose a directory you can write: `./cave init --data DIR` for a new .env, "
            "or CAVE_DATA in an existing one."
        ) from error
    report.made(path)


def _write_new(report: _Report, path: Path, content: str | bytes, mode: int = 0o644) -> None:
    if path.exists():
        return
    data = content.encode() if isinstance(content, str) else content
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    report.made(path)


def _ensure_env(ctx: Context, report: _Report, requested_data: Path | None) -> Paths:
    """Create or complete ``.env``; return the paths for the state directory it names.

    A variable that is missing, or empty where it cannot work (a generated secret, the state
    directory), gets a value. Everything else the owner set is kept.
    """
    env_file = ctx.paths.env_file
    default_data = requested_data or default_data_dir(ctx.paths.root, os.environ)
    root = ctx.paths.root
    env_text = logins_module.read_text(env_file, root)  # never through a link
    if env_text is None:
        # Check that the state directory can be made before .env names it: a failed init must
        # not leave a .env that points at a directory that cannot exist.
        _make_dir(report, default_data)
        values = fresh_values(default_data)
        write_private(env_file, HEADER + "\n" + render(values))
        report.made(f"{env_file} (mode 0600)")
        ctx.env.update(values)
        return Paths(root=ctx.paths.root, data=Path(values["CAVE_DATA"]))

    existing = parse_env(env_text)
    named = existing.get("CAVE_DATA")
    if requested_data is not None and named and Path(named).expanduser() != requested_data:
        raise CaveError(
            f"{env_file} already sets CAVE_DATA={named}, so --data {requested_data} would be "
            "ignored. Edit CAVE_DATA in .env, or remove .env to start again."
        )
    needed = missing_names(existing)
    if needed:
        added = fresh_values(default_data, names=needed)
        logins_module.replace_file(env_file, root, apply_updates(env_text, added), 0o600)
        report.updated(env_file, "set " + ", ".join(needed))
        existing.update(added)
    fd = nofollow.open_file(env_file, root)
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) != 0o600:
            os.fchmod(fd, 0o600)
            report.updated(env_file, "mode set to 0600, it holds secrets")
    finally:
        os.close(fd)
    ctx.env.update(existing)
    return Paths(root=ctx.paths.root, data=Path(existing["CAVE_DATA"]).expanduser())


def _ensure_broker_logins(ctx: Context, report: _Report, paths: Paths) -> None:
    """Make the broker's password file accept every login that ``.env`` names (``logins``).

    Once the broker has run, its container owns the file and the user of ``./cave`` cannot read
    it; a stamp of every login stands in for the check then. When the file has to change but
    cannot be written, stop with the command that fixes it.
    """
    passwd = paths.mosquitto_passwd
    existed = passwd.exists()
    logins = resolve(ctx.env)
    _, changed = logins_module.broker_file(paths, logins)
    if changed:
        if existed:
            report.updated(passwd, "now holds every login of .env")
            ctx.say("The broker reads its password file at start: run `./cave up` to apply it.")
        else:
            report.made(passwd)
    write_stamp(paths, logins)  # bookkeeping, not a change the user sees


def run(ctx: Context, args: argparse.Namespace) -> int:
    requested = Path(args.data).expanduser().resolve() if args.data else None
    for template in (ctx.paths.heating_example, ctx.paths.z2m_template):
        if not template.is_file():
            raise CaveError(f"{template} is missing; run ./cave from a complete checkout")

    report = _Report(ctx)
    paths = _ensure_env(ctx, report, requested)
    ctx.paths = paths
    ctx.env.update(load_env(paths.env_file))
    # A state directory without `.cave` has never been started by cave: until the first `up`, a
    # stack that does not run is not something `cave watch` reports.
    fresh = not paths.lock_file.parent.exists()

    for directory in (
        paths.data,
        *home_assistant_directories(paths),
        paths.z2m_data,
        paths.mosquitto_data,
        paths.lock_file.parent,
        # compose.yaml mounts it into Home Assistant. If it were missing, the Docker daemon
        # would create it as root inside the checkout, and the next update of the checkout to
        # a release that tracks files in it would fail with "Permission denied".
        paths.root / "tools",
    ):
        _make_dir(report, directory)
    _make_dir(report, paths.token.parent, 0o700)
    # The directories Home Assistant and the update exchange files in (concept section 4.6).
    try:
        for made in button.create_directories(paths):
            report.made(made)
    except OSError as error:
        ctx.warn(f"The directories of the Install button in Home Assistant were not made: {error}.")
    if fresh:
        note_stopped(
            paths, "`./cave init` created the state, and it has not been started yet", ctx.wall()
        )
    for relative in MOUNT_DIRS:
        _make_dir(report, paths.ha_config / relative)

    for name, content in HA_FILES.items():
        _write_new(
            report, paths.ha_config / name, content, 0o600 if name == "secrets.yaml" else 0o644
        )
    _write_new(report, paths.ha_config / "configuration.yaml", "", 0o644)  # single-file mount point

    starter = paths.heating_example.read_bytes()
    _write_new(report, paths.heating, starter)
    # The starter is stored as the applied copy directly: it is tracked and known to be valid,
    # and init must not depend on the validator, which needs the Home Assistant image.
    _write_new(report, paths.heating_applied, starter)
    _write_new(report, paths.dashboard, PLACEHOLDER_DASHBOARD)
    _write_new(report, paths.wall_dashboard, PLACEHOLDER_WALL)
    _write_new(report, paths.floor_plan_dashboard, PLACEHOLDER_FLOOR_PLAN)
    _write_new(report, paths.neon_dashboard, PLACEHOLDER_NEON)
    _write_new(report, paths.month_dashboard, PLACEHOLDER_MONTH)
    _write_new(report, paths.extras_dashboard, PLACEHOLDER_EXTRAS)

    if not paths.z2m_config.exists():
        shutil.copyfile(paths.z2m_template, paths.z2m_config)
        report.made(paths.z2m_config)

    _ensure_broker_logins(ctx, report, paths)
    button.report_directories(ctx)

    if report.changes == 0:
        ctx.say("Nothing to do: already initialised.")
    else:
        ctx.say("Done. Next: review .env, then `./cave up`.")
    return 0
