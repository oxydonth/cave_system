"""The update in Home Assistant (concept section 4.6): the two directories, the release file, the
last request, the request, and whether the Install button is set up.

Home Assistant and the server exchange files in two directories below ``CAVE_DATA/.cave/update``,
mounted into the Home Assistant container:

``status/`` (``/cave/update/status``, read-only in the container)
    ``release.json``, what is installed and what an Install would install, written by every run
    of ``cave update`` that holds the lock and by the release check; ``last-request.json``, what
    became of the last request, written by the request service, and by the recovery, which ends a
    request that was interrupted.
``request/`` (``/cave/update/request``, writable by the container)
    ``request.json``, which ``cave_update`` writes and ``cave update --request`` takes.

Both belong to the owner of ``CAVE_DATA`` (the service user); ``.cave/update`` and ``status/``
mode 0755, ``request/`` 0700. Like the lock and ``.cave/ops`` they are records of the commands, in
no snapshot and no backup (``_server.NOT_STATE``). Root never follows a link in them: it opens
each directory from its parent with ``O_NOFOLLOW`` and works through the descriptor.

The request is the first input to a root command that another program writes, the Home Assistant
container. ``take_request`` and ``parse_request`` are the rules of concept section 4.6, steps 1
and 2: the request is renamed out of the container's reach before anything else, only a regular
file is ever opened, at most 1 KiB and one byte of it is read, and every rule broken is named in
fixed words, never with the content.
"""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import pwd
import re
import stat
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import records
from ..context import Context
from ..errors import CaveError
from ..paths import Paths
from ..shown import cleaned, cut
from ..texts import Text, msg
from . import _releases, _server
from . import _update_plan as planning

UPDATE_DIR = Path(".cave") / "update"
STATUS = "status"
REQUEST = "request"
RELEASE_FILE = "release.json"
LAST_REQUEST_FILE = "last-request.json"
REQUEST_FILE = "request.json"
FORMAT = 1

DIRECTORIES = (
    (UPDATE_DIR, 0o755),
    (UPDATE_DIR / STATUS, 0o755),
    (UPDATE_DIR / REQUEST, 0o700),
)
"""The directories below ``CAVE_DATA``, parents first, with their modes."""

PROVISION = "sudo /opt/cave/scripts/provision-host.sh"
"""The one command that sets the button up (concept section 4.6, the owner's decision 5)."""

PATH_UNIT = "cave-update-request.path"
REQUEST_SERVICE = "cave-update-request.service"
CHECK_TIMER = "cave-release-check.timer"
CHECK_SERVICE = "cave-release-check.service"
UNITS = (PATH_UNIT, REQUEST_SERVICE, CHECK_TIMER, CHECK_SERVICE)
ENABLED_UNITS = (PATH_UNIT, CHECK_TIMER)
UNIT_DIR = Path("scripts") / "systemd"
DEFAULT_DATA = "/var/lib/cave"
"""The state directory the units name; ``provision-host.sh`` puts ``CAVE_DATA`` in its place."""

NOTES_MAX = 30
NOTE_LENGTH = 120
REQUEST_MAX = 1024
REQUEST_MAX_AGE = 600.0
REQUEST_MAX_AHEAD = 60.0
ID_MEMORY = REQUEST_MAX_AGE + REQUEST_MAX_AHEAD
"""How long an id is remembered: a request whose time is a minute ahead is not too old until 11
minutes after it was taken, so an id kept for 10 would let its request be taken twice."""
INSTALL_SPACING = 300.0
CHECK_SPACING = 60.0
NESTING_MAX = 16
REQUEST_KEYS = ("format", "kind", "release", "id", "requested_at", "user")
_TAG = re.compile(r"v[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[1-9][0-9]*")
_HEX32 = re.compile(r"[0-9a-f]{32}")
TAKEN = "taken"
TREE = "tree-"
"""The start of the name a directory gets in ``taken/`` when it is moved up out of a taken tree."""
MEMORY_FILE = "requests.json"
RUN_FILE = "request-run.lock"
"""``CAVE_DATA/.cave/ops/request-run.lock``: its ``flock`` is held by a request run for its whole
life, and the kernel lets go of it however the run ends, a kill or a power cut included."""
RUN_RETRY = 0.05
NOTIFIED_FILE = "button.json"


# ---------------------------------------------------------------------------------------- times
def iso(seconds: float) -> str:
    """``seconds`` since the epoch in ISO 8601, UTC, to the second."""
    moment = datetime.datetime.fromtimestamp(seconds, datetime.UTC)
    return moment.isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------- directories
def directories(paths: Paths) -> list[tuple[Path, int]]:
    """The two directories and their parent, as paths on the server, with their modes."""
    return [(paths.data / relative, mode) for relative, mode in DIRECTORIES]


def create_directories(paths: Paths) -> list[Path]:
    """Create those of the directories that do not exist, as the calling user, with their modes;
    return the ones created. One that exists is left as it is, whatever it is."""
    made: list[Path] = []
    for path, mode in directories(paths):
        if os.path.lexists(path):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir(mode=mode)
        os.chmod(path, mode)  # mkdir's mode is subject to the umask
        made.append(path)
    return made


def data_owner(paths: Paths) -> tuple[int, int]:
    """The owner of ``CAVE_DATA``: the service user, on a server."""
    info = paths.data.stat()
    return info.st_uid, info.st_gid


def _owner_name(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return f"uid {uid}"


def directory_problems(paths: Paths) -> list[tuple[Path, str]]:
    """What is wrong with the directories, as ``(path, what)``; empty when all are right.

    Right means: a directory, not a link, owned (user and group) by the owner of ``CAVE_DATA``,
    with its mode. A directory below one that is wrong is not looked at.
    """
    try:
        owner = data_owner(paths)
    except OSError as error:
        return [(paths.data, f"cannot be read ({error.strerror})")]
    problems: list[tuple[Path, str]] = []
    for path, mode in directories(paths):
        try:
            info = path.lstat()
        except FileNotFoundError:
            problems.append((path, "is missing"))
            break
        except OSError as error:
            problems.append((path, f"cannot be read ({error.strerror})"))
            break
        if stat.S_ISLNK(info.st_mode):
            problems.append((path, "is a symbolic link"))
            break
        if not stat.S_ISDIR(info.st_mode):
            problems.append((path, "is not a directory"))
            break
        wrong = []
        if (info.st_uid, info.st_gid) != owner:
            wrong.append(f"belongs to {_owner_name(info.st_uid)}, not {_owner_name(owner[0])}")
        if stat.S_IMODE(info.st_mode) != mode:
            wrong.append(f"has mode {stat.S_IMODE(info.st_mode):04o}, not {mode:04o}")
        if wrong:
            problems.append((path, " and ".join(wrong)))
    return problems


_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def _opened(base: Path, parts: tuple[str, ...]) -> Iterator[int]:
    """A descriptor of ``base/parts...``, each part opened from its parent without following a
    link: a link anywhere below ``base`` raises ``OSError`` instead of being followed."""
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts:
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def put_right(paths: Paths) -> list[str]:
    """As root: create the missing directories and give each to the owner of ``CAVE_DATA`` with its
    mode, by ``fchown`` and ``fchmod`` on the directory itself, never on anything inside, so that
    the inode, which a running container's bind mount holds, stays. A path that is a link or not a
    directory is refused and left as it is; the messages say so. Returns them."""
    uid, gid = data_owner(paths)
    refused: list[str] = []

    def opened(parent: int, path: Path, mode: int) -> int | None:
        name = path.name
        with suppress(FileExistsError):
            os.mkdir(name, mode, dir_fd=parent)
        try:
            fd = os.open(name, _DIRECTORY, dir_fd=parent)
        except OSError:
            refused.append(
                f"{path} is a symbolic link or not a directory; it must be a directory. It was "
                "left as it is, and the Install button in Home Assistant does not work until it "
                f"is one: remove it, then run `{PROVISION}`."
            )
            return None
        info = os.fstat(fd)
        if (info.st_uid, info.st_gid) != (uid, gid):
            os.fchown(fd, uid, gid)
        if stat.S_IMODE(info.st_mode) != mode:
            os.fchmod(fd, mode)
        return fd

    try:
        cave = os.open(paths.data / ".cave", _DIRECTORY)
    except OSError as error:
        return [f"{paths.data / '.cave'} cannot be opened as a directory ({error.strerror})"]
    try:
        (_, top_mode), *below = DIRECTORIES
        top = opened(cave, paths.data / UPDATE_DIR, top_mode)
        if top is None:
            return refused
        try:
            for relative, mode in below:
                fd = opened(top, paths.data / relative, mode)
                if fd is not None:
                    os.close(fd)
        finally:
            os.close(top)
    finally:
        os.close(cave)
    return refused


def make_directories(ctx: Context) -> None:
    """Create the missing directories; as root, also put them right (``put_right``). What cannot
    be done is a warning: no command depends on the button."""
    try:
        if _server.is_root():
            for message in put_right(ctx.paths):
                ctx.warn(message)
                ctx.journal(f"cave: {message}")
        else:
            create_directories(ctx.paths)
    except OSError as error:
        ctx.warn(f"The directories of the Install button in Home Assistant were not made: {error}.")


def report_directories(ctx: Context) -> None:
    """For ``init`` and ``up``, run as the service user: say which directories are not right and
    the command that puts them right (they cannot: Docker made them root's)."""
    problems = directory_problems(ctx.paths)
    if not problems:
        return
    listed = "; ".join(f"{path} {what}" for path, what in problems)
    ctx.say(
        f"The Install button in Home Assistant is not set up: {listed}. "
        f"`{PROVISION}` puts that right; the next `sudo ./cave update` does too."
    )


# ------------------------------------------------------------------------------ the status files
def write_status_file(paths: Paths, name: str, data: dict[str, Any]) -> None:
    """Replace ``status/<name>`` with ``data`` as JSON, atomically.

    The directory is opened from ``CAVE_DATA`` without following a link; the temporary file is
    created in it with ``O_EXCL`` and ``O_NOFOLLOW``, flushed, given to the directory's owner when
    root writes it, and renamed into place. Raises ``OSError``.
    """
    text = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    temporary = f".{name}.tmp"
    with _opened(paths.data, (*UPDATE_DIR.parts, STATUS)) as directory:
        with suppress(FileNotFoundError):
            os.unlink(temporary, dir_fd=directory)  # left by a writer that was killed
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644,
            dir_fd=directory,
        )
        try:
            try:
                os.write(fd, text)
                os.fsync(fd)
                os.fchmod(fd, 0o644)
                if os.geteuid() == 0:
                    owner = os.fstat(directory)
                    os.fchown(fd, owner.st_uid, owner.st_gid)
            finally:
                os.close(fd)
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            with suppress(OSError):
                os.unlink(temporary, dir_fd=directory)
            raise
        os.fsync(directory)


def read_status_file(paths: Paths, name: str) -> dict[str, Any] | None:
    """``status/<name>`` as an object, or ``None`` when it is missing or not one JSON object."""
    try:
        raw = json.loads((paths.data / UPDATE_DIR / STATUS / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def request_waits(paths: Paths) -> bool:
    """Whether a request lies in the request directory, waiting to be taken."""
    return os.path.lexists(paths.data / UPDATE_DIR / REQUEST / REQUEST_FILE)


# ---------------------------------------------------------------------------- the button's state
@dataclass(frozen=True)
class ButtonState:
    """Whether the server can take a request (concept section 4.6, "When the button is not set
    up"): ``state`` and the units or directories ``concerned``."""

    state: str
    concerned: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    @property
    def needs_provisioning(self) -> bool:
        """Not set up, on a machine where ``provision-host.sh`` would set it up."""
        return self.state not in ("ready", "no-systemd")

    def as_json(self) -> dict[str, Any]:
        return {"state": self.state, "concerned": list(self.concerned)}

    def problem(self) -> Text:
        """What is wrong: the units or directories concerned, and how."""
        states = ("missing", "disabled", "failed", "outdated", "directories")
        state = self.state if self.state in states else "other"
        return msg(f"button.problem.{state}", units=", ".join(self.concerned), state=self.state)

    def describe(self, directories: Sequence[tuple[Path, str]] = ()) -> str:
        """The button's state in words, with the command where one helps (``cave status``);
        ``directories``, what is wrong with the directories as ``directory_problems`` says it, is
        named as well when the state is about the units."""
        if self.state == "ready":
            return "ready"
        if self.state == "no-systemd":
            return "not available: this machine has no systemd, which takes the requests"
        also = "".join(
            f"; {path} {what}" for path, what in directories if self.state != "directories"
        )
        return f"NOT SET UP: {self.problem()}{also}. `{PROVISION}` sets it up."


def has_systemd() -> bool:
    """Whether systemd runs this machine (a function, so that tests can pretend)."""
    return Path("/run/systemd/system").is_dir()


def service_user(paths: Paths) -> str:
    """The service user: the owner of the checkout, whose name ``provision-host.sh`` puts in."""
    return _owner_name(paths.root.stat().st_uid)


def unit_text(text: str, user: str, data: Path) -> str:
    """A unit file as ``provision-host.sh`` installs it: the service user's name in ``User=cave``
    and the state directory in place of ``/var/lib/cave`` in ``PathExists=`` (a ``%`` doubled, as
    systemd reads it)."""
    lines = []
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\n")
        if bare == "User=cave":
            line = f"User={user}\n" if line.endswith("\n") else f"User={user}"
        elif bare.startswith(f"PathExists={DEFAULT_DATA}/"):
            rest = bare.removeprefix(f"PathExists={DEFAULT_DATA}")
            target = str(data).replace("%", "%%")
            line = f"PathExists={target}{rest}" + ("\n" if line.endswith("\n") else "")
        lines.append(line)
    return "".join(lines)


SYSTEM_UNITS = Path("/etc/systemd/system")
"""Where ``provision-host.sh`` installs the units."""

EARLIER_UNITS: dict[str, tuple[str, ...]] = {
    CHECK_TIMER: (
        '# Installed and enabled by scripts/provision-host.sh. See docs/operations.md, "The '
        "Install button\n"
        '# in Home Assistant".\n'
        "[Unit]\n"
        "Description=cave_system: look for a new release every hour from 06:00 to 23:00\n"
        "\n"
        "[Timer]\n"
        "# By day, away from the backup (02:30) and the nightly update (03:30), whatever "
        "CAVE_AUTO_UPDATE\n"
        "# says: it installs nothing. A run missed while the server was off is not made up.\n"
        "OnCalendar=*-*-* 06..23:00:00\n"
        "RandomizedDelaySec=5min\n"
        "Persistent=false\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n",
    ),
}
"""Unit files of earlier releases, as the release had them, that a run of ``cave update`` as root
replaces with this release's own (``renew_units``): the release check's hourly timer of work
package 34, which work package 44 changed to every 15 minutes. Until then ``button_state`` counts
such a file as up to date: it works as before, only less often."""

RENEW_LIMIT = 64 * 1024
"""Bytes of an installed unit file read to compare it: a unit file is a few hundred."""


def is_earlier(unit: str, installed: str, user: str, data: Path) -> bool:
    """Whether ``installed`` is ``unit`` exactly as ``provision-host.sh`` installed it from an
    earlier release (``EARLIER_UNITS``)."""
    return any(installed == unit_text(text, user, data) for text in EARLIER_UNITS.get(unit, ()))


def _installed_text(path: Path) -> str | None:
    """The text of the regular file ``path``, read without following a link; ``None`` when it is
    missing, a link, not a regular file, too large or not UTF-8."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = os.read(fd, RENEW_LIMIT + 1)
    finally:
        os.close(fd)
    if len(data) > RENEW_LIMIT:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def renew_units(ctx: Context) -> list[str]:
    """As root, with systemd: replace each unit file in ``SYSTEM_UNITS`` that is exactly one an
    earlier release installed (``EARLIER_UNITS``) with this release's, as ``provision-host.sh``
    writes it, then reload systemd and restart a renewed timer that runs, so that its new schedule
    counts at once. So a changed schedule reaches a server with its update, without provisioning.
    Any other file (changed by hand, a link, missing) is left as it is, and ``button_state`` says
    what it says of it. Returns the units renewed; raises ``OSError`` or ``CaveError``."""
    if not _server.is_root() or not has_systemd():
        return []
    user = service_user(ctx.paths)
    renewed: list[str] = []
    for unit in EARLIER_UNITS:
        path = SYSTEM_UNITS / unit
        installed = _installed_text(path)
        if installed is None or not is_earlier(unit, installed, user, ctx.paths.data):
            continue
        released = _installed_text(ctx.paths.root / UNIT_DIR / unit)
        if released is None:
            raise OSError(f"this release's {UNIT_DIR / unit} is not a regular file it can read")
        data = unit_text(released, user, ctx.paths.data).encode()
        # Two root runs at once (a recovery and `sudo ./cave update`) each have their own file.
        records.write_atomic(path, data, 0o644, writer=str(os.getpid()))
        renewed.append(unit)
    if not renewed:
        return []
    names = ", ".join(renewed)
    reloaded = ctx.runner.run(["systemctl", "daemon-reload"], timeout=60.0)
    if not reloaded.ok:
        raise CaveError(
            f"{names} renewed, but `systemctl daemon-reload` failed: systemd keeps running the "
            "earlier schedule until it reloads its units (at the next boot, with `sudo systemctl "
            f"daemon-reload`, or with `{PROVISION}`)"
        )
    for unit in renewed:
        if unit.endswith(".timer"):
            restarted = ctx.runner.run(["systemctl", "try-restart", unit], timeout=60.0)
            if not restarted.ok:
                raise CaveError(
                    f"{unit} renewed and systemd reloaded, but `systemctl try-restart {unit}` "
                    f"failed: the timer starts afresh at the next boot, or with `{PROVISION}`"
                )
    return renewed


def renew_quietly(ctx: Context) -> None:
    """``renew_units``, saying what it renewed in the output and the journal; what goes wrong is a
    warning and changes nothing else: no command depends on it."""
    try:
        renewed = renew_units(ctx)
    except (OSError, CaveError) as error:
        message = (
            f"The units of an earlier release were not renewed: {error}. They work as before; "
            f"`{PROVISION}` renews them."
            if isinstance(error, OSError)
            else f"{error}."
        )
        ctx.warn(message)
        ctx.journal(f"cave update: {message}")
        return
    for unit in renewed:
        message = f"{unit} renewed: systemd now runs it as this release's {UNIT_DIR / unit} says."
        ctx.say(message)
        ctx.journal(f"cave update: {message}")


def _unit_properties(ctx: Context, unit: str) -> dict[str, str]:
    result = ctx.runner.run(
        [
            "systemctl",
            "show",
            unit,
            "--property=LoadState,UnitFileState,ActiveState,FragmentPath",
        ],
        timeout=30.0,
    )
    if not result.ok:
        raise CaveError(f"`systemctl show {unit}` failed")
    properties: dict[str, str] = {}
    for line in result.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            properties[key.strip()] = value.strip()
    if "LoadState" not in properties:
        raise CaveError(f"`systemctl show {unit}` said nothing about it")
    return properties


def button_state(ctx: Context) -> ButtonState:
    """The one answer ``cave update`` and ``cave status`` share: the first that applies of
    ``no-systemd``, ``missing``, ``disabled``, ``failed``, ``outdated``, ``directories``, else
    ``ready``. An error while asking systemd counts as ``missing``, never as ``ready``."""
    if not has_systemd():
        return ButtonState("no-systemd")
    try:
        units = {unit: _unit_properties(ctx, unit) for unit in UNITS}
    except Exception:  # whatever goes wrong while asking, it is not ready
        return ButtonState("missing", UNITS)
    missing = [unit for unit, found in units.items() if found.get("LoadState") != "loaded"]
    if missing:
        return ButtonState("missing", tuple(missing))
    disabled = [unit for unit in ENABLED_UNITS if units[unit].get("UnitFileState") != "enabled"]
    if disabled:
        return ButtonState("disabled", tuple(disabled))
    if units[PATH_UNIT].get("ActiveState") == "failed":
        return ButtonState("failed", (PATH_UNIT,))
    try:
        user = service_user(ctx.paths)
    except OSError:
        return ButtonState("missing", UNITS)
    outdated: list[str] = []
    for unit, found in units.items():
        try:
            installed = Path(found.get("FragmentPath", "")).read_text(encoding="utf-8")
            released = (ctx.paths.root / UNIT_DIR / unit).read_text(encoding="utf-8")
        except (OSError, ValueError):
            outdated.append(unit)
            continue
        current = installed == unit_text(released, user, ctx.paths.data)
        # An earlier release's file works, only differently: the next root run renews it.
        if not found.get("FragmentPath") or not (
            current or is_earlier(unit, installed, user, ctx.paths.data)
        ):
            outdated.append(unit)
    if outdated:
        return ButtonState("outdated", tuple(outdated))
    problems = directory_problems(ctx.paths)
    if problems:
        return ButtonState("directories", tuple(str(path) for path, _ in problems))
    return ButtonState("ready")


# ----------------------------------------------------------------------------- what is offered
def auto_updates_off(env: dict[str, str]) -> bool:
    """Whether ``CAVE_AUTO_UPDATE`` leaves installing a release to the owner."""
    return env.get("CAVE_AUTO_UPDATE", "1").strip().lower() in ("0", "false", "no", "off")


def git_lines(ctx: Context, git: Callable[..., Any], *args: str) -> list[str]:
    result = git(ctx, *args)
    if not result.ok:
        raise CaveError(f"`git {' '.join(args)}` failed")
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


MAIN = "refs/remotes/origin/main"


def installed_release(
    ctx: Context, git: Callable[..., Any], head: str = "HEAD"
) -> _releases.Version | None:
    """The release checked out at ``head``: the newest whose commit is in its history, leaving out
    a tag dated ahead of the server's clock (``_releases.dated_ahead``), also one on that very
    commit."""
    merged = git_lines(ctx, git, "tag", "--list", _releases.TAG_PATTERN, "--merged", head)
    return _releases.newest(merged, _releases.day(ctx.wall()))


def tags_ahead(ctx: Context, git: Callable[..., Any]) -> list[str]:
    """The release tags here that are dated ahead of the server's clock, oldest first."""
    names = git_lines(ctx, git, "tag", "--list", _releases.TAG_PATTERN)
    _good, ahead = _releases.split_ahead(names, _releases.day(ctx.wall()))
    return [version.tag for version in ahead]


def left_out(tags: Sequence[str]) -> str:
    """What a run says of ``tags_ahead``: a sentence that names them."""
    one = len(tags) == 1
    return (
        f"Leaving out {', '.join(tags)}: {'it is' if one else 'they are'} dated more than a day "
        f"ahead of this server's clock, so {'it counts' if one else 'they count'} as no release."
    )


def describe(ctx: Context, git: Callable[..., Any], *options: str, timeout: float = 120.0) -> Any:
    """``git describe --tags --always`` of the checkout, without the tags dated ahead: of two tags
    on one commit Git may name either."""
    try:
        ahead = tags_ahead(ctx, git)
    except CaveError:
        ahead = []
    exclude = [f"--exclude={tag}" for tag in ahead]
    return git(ctx, "describe", "--tags", "--always", *options, *exclude, timeout=timeout)


def newer_on_main(
    ctx: Context,
    git: Callable[..., Any],
    installed: _releases.Version | None,
    ignored: Callable[[_releases.Version], None] | None = None,
) -> list[_releases.Version]:
    """The release tags newer than ``installed`` whose commit is on ``origin/main``, newest first
    (concept section 9: only the pipeline creates release tags, and only on ``main``), without
    those dated ahead of the server's clock (``tags_ahead``)."""
    candidates, _ahead = _releases.split_ahead(
        git_lines(ctx, git, "tag", "--list", _releases.TAG_PATTERN), _releases.day(ctx.wall())
    )
    found: list[_releases.Version] = []
    for version in reversed(candidates):
        if installed is not None and version <= installed:
            break
        on_main = git(ctx, "merge-base", "--is-ancestor", f"{version.tag}^{{commit}}", MAIN)
        if on_main.returncode == 0:
            found.append(version)
        elif on_main.returncode == 1:
            if ignored is not None:
                ignored(version)
        else:
            raise CaveError(f"cannot tell whether {version} is on main")
    return found


def reachable(
    ctx: Context,
    git: Callable[..., Any],
    newer: list[_releases.Version],
    installed: _releases.Version | None,
) -> list[_releases.Version]:
    """Those of ``newer`` that an update may install without jumping over a release that must not
    be jumped over (``_releases.reachable``). The newest release says which those are, also when
    it is not the one to install: it knows what was found out last. One without the file names
    none. A file that Git cannot give, or that is no text, raises ``CaveError``, as every question
    that Git does not answer: nothing is installed until a release puts it right."""
    if not newer:
        return []
    newest, path = newer[0].tag, _releases.STEPS_FILE
    if not git_lines(ctx, git, "ls-tree", "--name-only", newest, "--", path):
        return newer
    try:
        text = "\n".join(git_lines(ctx, git, "cat-file", "blob", f"{newest}:{path}"))
    except UnicodeDecodeError as error:
        raise CaveError(f"{path} of {newest} is not text") from error
    return _releases.reachable(newer, installed, _releases.steps(text))


def next_step(
    ctx: Context, git: Callable[..., Any], head: str = "HEAD"
) -> tuple[_releases.Version, _releases.Version] | None:
    """For the release checked out at ``head``: the one that no update jumps over, and the newest,
    when that is a later one. ``None`` when nothing holds an update back, or Git cannot say: this
    is for what a message tells, never for what is installed."""
    try:
        installed = installed_release(ctx, git, head)
        newer = newer_on_main(ctx, git, installed)
        within = reachable(ctx, git, newer, installed)
    except CaveError:
        return None
    return (within[0], newer[0]) if len(within) < len(newer) else None


_GITHUB = re.compile(
    r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def release_url(origin: str, tag: str | None) -> str:
    """GitHub's page of release ``tag`` for an ``origin`` on GitHub; ``""`` for any other."""
    found = _GITHUB.fullmatch(origin.strip())
    if found is None or not tag:
        return ""
    return f"https://github.com/{found['owner']}/{found['repo']}/releases/tag/{tag}"


def _note(subject: str) -> str:
    """Plain text: ``cave_update`` escapes it where it is shown."""
    return cut(cleaned(subject), NOTE_LENGTH)


def release_notes(log: str, between: set[str], latest: str) -> list[str]:
    """The notes of an offer from ``git log --first-parent --format=%D%x00%s`` over the installed
    release to ``latest``, newest first: each subject after the release that brought it, the
    oldest of ``between`` (the releases on main newer than the installed one, up to ``latest``)
    whose tag is on its commit or on a newer one of the span, ``vYYYY.MM.DD.N: subject``, at most
    ``NOTE_LENGTH`` characters, the last one "…" when something is missing. At most ``NOTES_MAX``:
    beyond that the last note counts the earlier subjects and names the releases they came in, so
    that every release in between is named."""
    entries: list[tuple[str, str]] = []
    release = latest
    for line in log.splitlines():
        decoration, _, subject = line.partition("\0")
        tags = [
            name.removeprefix("tag: ")
            for name in decoration.split(", ")
            if name.startswith("tag: ") and name.removeprefix("tag: ") in between
        ]
        found = _releases.releases(tags)
        if found:
            release = found[0].tag
        if subject.strip():
            entries.append((release, subject))
    notes = [_note(f"{release}: {subject}") for release, subject in entries]
    if len(notes) <= NOTES_MAX:
        return notes
    rest = entries[NOTES_MAX - 1 :]
    newest, oldest = rest[0][0], rest[-1][0]
    releases = newest if newest == oldest else f"{oldest} to {newest}"
    return [*notes[: NOTES_MAX - 1], _note(f"and {len(rest)} earlier changes, in {releases}")]


@dataclass
class Offer:
    """What is installed and what an Install would install (concept section 4.6, release file)."""

    installed: str | None = None
    latest: str | None = None
    failed: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    notes_url: str = ""
    newer_listed: list[str] = field(default_factory=list)
    """Every release on main newer than the installed one, newest first (failed ones included)."""
    restarts: list[str] | None = None
    """The services that installing ``latest`` restarts, as far as the release's files tell
    (``_update_plan.forecast``); ``None`` when there is nothing to install or it cannot be told."""


def offer(
    ctx: Context,
    git: Callable[..., Any],
    failed: dict[str, Any],
    head: str = "HEAD",
    forecast: bool = True,
) -> Offer:
    """The releases as the tags this server has fetched show them, for the checkout at ``head``:
    ``latest`` is what ``cave update`` without ``--force`` would install now, the installed release
    when there is none. Raises ``CaveError`` when Git cannot say. With ``forecast``, also which
    services installing ``latest`` restarts (``restarts``); without, while a switch is in flight
    and the checkout may be half the new release's, that is left unknown."""
    installed = installed_release(ctx, git, head)
    newer = newer_on_main(ctx, git, installed)
    chosen = _releases.installable(reachable(ctx, git, newer, installed), failed)
    latest = chosen or installed
    found = Offer(
        installed=installed.tag if installed else None,
        latest=latest.tag if latest else None,
        failed=[
            {"release": version.tag, "time": str((failed.get(version.tag) or {}).get("time"))}
            for version in newer
            if version.tag in failed
        ],
        newer_listed=[version.tag for version in newer],
    )
    if latest is not None and latest != installed:
        span = f"{installed.tag}..{latest.tag}" if installed else latest.tag
        subjects = git(
            ctx,
            "log",
            "--first-parent",
            f"--decorate-refs=refs/tags/{_releases.TAG_PATTERN}",
            "--format=%D%x00%s",
            span,
        )
        if subjects.ok:
            between = {version.tag for version in newer if version <= latest}
            found.notes = release_notes(subjects.stdout, between, latest.tag)
    origin = git(ctx, "remote", "get-url", "origin")
    if origin.ok:
        found.notes_url = release_url(origin.stdout, found.latest)
    if forecast and latest is not None and latest != installed:
        found.restarts = planning.forecast(ctx, head, latest.tag)
    return found


def release_document(
    offered: Offer,
    *,
    written: float,
    checked: str | None,
    auto_update: bool,
    button: ButtonState,
    run: dict[str, Any] | None,
) -> dict[str, Any]:
    """The release file's content (format 1)."""
    return {
        "format": FORMAT,
        "written": iso(written),
        "checked": checked,
        "installed": offered.installed,
        "latest": offered.latest,
        "failed": offered.failed,
        "notes": offered.notes,
        "notes_url": offered.notes_url,
        "auto_update": auto_update,
        "button": button.as_json(),
        "run": run,
        "restarts": offered.restarts,
    }


def last_checked(paths: Paths) -> str | None:
    """When the tags were last fetched, as the release file says."""
    current = read_status_file(paths, RELEASE_FILE) or {}
    checked = current.get("checked")
    return checked if isinstance(checked, str) else None


def last_checked_at(paths: Paths, now: float) -> float | None:
    """``last_checked`` in seconds since the epoch; ``None`` when there is none, or it is ahead of
    ``now`` (``records.ahead_of_clock``)."""
    moment = _when(last_checked(paths) or "")
    if moment is None or records.ahead_of_clock(moment.timestamp(), now):
        return None
    return moment.timestamp()


# ------------------------------------------------------------------------- taking a request
@dataclass(frozen=True)
class Taken:
    """What the request service took: the bytes of a regular file (at most ``REQUEST_MAX + 1``),
    or ``None`` with what it was instead."""

    data: bytes | None
    what: str = "a regular file"


SWAPPED = "replaced between being looked at and being opened"
"""What a request was when the descriptor's ``fstat`` disagrees with the ``lstat`` before it."""


def _what(mode: int) -> str:
    if stat.S_ISLNK(mode):
        return "a symbolic link"
    if stat.S_ISFIFO(mode):
        return "a FIFO"
    if stat.S_ISCHR(mode):
        return "a character device"
    if stat.S_ISBLK(mode):
        return "a block device"
    if stat.S_ISSOCK(mode):
        return "a socket"
    if stat.S_ISDIR(mode):
        return "a directory"
    return "not a regular file"


def taken_dir(ctx: Context) -> Path:
    return ctx.paths.data / ".cave" / "ops" / TAKEN


def _remove_at(name: str, directory: int) -> None:
    """Remove ``name`` in ``directory`` (``taken/``) through descriptors, following no link and
    without recursion: anything but a directory is unlinked (a link, not what it points to); a
    directory's own directories are first moved up into ``directory``, under names of their own,
    and removed in turn. So a tree as deep as the container cares to make costs at most three
    descriptors and no recursion (``shutil.rmtree`` raises ``RecursionError`` on Python 3.11 and
    runs out of descriptors on 3.14)."""
    stamp = time.time_ns()
    pending = [name]
    moved = 0
    while pending:
        current = pending.pop()
        info = os.stat(current, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode):
            os.unlink(current, dir_fd=directory)
            continue
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(current, flags, dir_fd=directory)
        try:
            for entry in os.listdir(fd):
                if stat.S_ISDIR(os.stat(entry, dir_fd=fd, follow_symlinks=False).st_mode):
                    moved += 1
                    hoisted = f"{TREE}{stamp}-{moved}"
                    os.rename(entry, hoisted, src_dir_fd=fd, dst_dir_fd=directory)
                    pending.append(hoisted)
                else:
                    os.unlink(entry, dir_fd=fd)
        finally:
            os.close(fd)
        os.rmdir(current, dir_fd=directory)


def _remove_or_leave(ctx: Context, name: str, directory: int) -> None:
    """``_remove_at``; what cannot be removed now is said and left for the next run. The names in
    ``taken/`` are unique, so a leftover never stands in the way of the next request. The error
    is said without its file name, which the container chose."""
    try:
        _remove_at(name, directory)
    except OSError as error:
        reason = os.strerror(error.errno) if error.errno else type(error).__name__
        message = (
            f"What was taken could not all be removed ({reason}); it is left in "
            f"{taken_dir(ctx)}, and the next request tries again."
        )
        ctx.warn(message)
        ctx.journal(f"cave update: {message}")


def clear_taken(ctx: Context) -> None:
    """Remove whatever an earlier run left in ``taken/``: a request service that was killed, or a
    removal that failed. One entry that cannot be removed stops neither the others nor the run."""
    folder = taken_dir(ctx)
    if not folder.is_dir():
        return
    with _opened(folder.parent, (TAKEN,)) as directory:
        for name in os.listdir(directory):
            _remove_or_leave(ctx, name, directory)


def take_request(ctx: Context) -> Taken | None:
    """Step 1 of concept section 4.6: rename ``request.json`` into the root-only ``taken/`` with
    one ``rename(2)``, then look at it without opening it, open only a regular file, read at most
    ``REQUEST_MAX`` and one byte, and remove what was taken. ``None``: there was nothing to take.
    """
    folder = taken_dir(ctx)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    clear_taken(ctx)
    name = f"request-{time.time_ns()}"
    with (
        _opened(ctx.paths.data, (*UPDATE_DIR.parts, REQUEST)) as source,
        _opened(folder.parent, (TAKEN,)) as target,
    ):
        try:
            os.rename(REQUEST_FILE, name, src_dir_fd=source, dst_dir_fd=target)
        except FileNotFoundError:
            return None
        try:
            info = os.stat(name, dir_fd=target, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                return Taken(None, _what(info.st_mode))
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=target)
            try:
                opened = os.fstat(fd)
                if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
                    info.st_dev,
                    info.st_ino,
                ):
                    return Taken(None, SWAPPED)
                chunks: list[bytes] = []
                size = 0
                while size <= REQUEST_MAX:
                    chunk = os.read(fd, REQUEST_MAX + 1 - size)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                return Taken(b"".join(chunks))
            finally:
                os.close(fd)
        finally:
            _remove_or_leave(ctx, name, target)


@contextmanager
def request_run(ctx: Context, *, wait: float) -> Iterator[bool]:
    """Hold the ``flock`` of ``RUN_FILE`` while the block runs; whether it was taken within
    ``wait`` seconds. A request run holds it for its whole life; ``--recover`` takes it for an
    instant to know that no request run is alive (``end_interrupted_request`` in ``update``)."""
    path = ctx.paths.data / ".cave" / "ops" / RUN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        deadline = ctx.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if ctx.monotonic() < deadline:
                    ctx.sleep(RUN_RETRY)
                    continue
                yield False
            else:
                yield True
            return
    finally:
        os.close(fd)


# ------------------------------------------------------------------------ checking a request
class Refused(Exception):
    """A request broke a rule. ``rule`` says which, in fixed words; ``id``, ``kind`` and
    ``release`` are the request's own where they were valid, else ``None``."""

    def __init__(
        self,
        rule: str,
        *,
        id: str | None = None,
        kind: str | None = None,
        release: str | None = None,
    ) -> None:
        super().__init__(rule)
        self.rule = rule
        self.id = id
        self.kind = kind
        self.release = release


@dataclass(frozen=True)
class Request:
    """A request that passed every rule of step 2."""

    kind: str
    release: str | None
    id: str
    requested_at: str
    user: str | None


@dataclass
class Memory:
    """What the request service remembers in ``CAVE_DATA/.cave/ops/requests.json``: the ids taken
    in the last ``ID_MEMORY`` seconds, when the server last accepted an install, and when the last
    check it accepted ended."""

    taken: dict[str, float] = field(default_factory=dict)
    install: float | None = None
    check_ended: float | None = None

    def forget_old(self, now: float) -> None:
        self.taken = {key: when for key, when in self.taken.items() if now - when <= ID_MEMORY}


def memory_file(ctx: Context) -> Path:
    return ctx.paths.data / ".cave" / "ops" / MEMORY_FILE


def load_memory(ctx: Context) -> Memory:
    try:
        raw = json.loads(memory_file(ctx).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Memory()
    if not isinstance(raw, dict):
        return Memory()
    taken = raw.get("taken")
    install = raw.get("install")
    check = raw.get("check_ended")
    return Memory(
        taken={
            str(key): float(value)
            for key, value in (taken.items() if isinstance(taken, dict) else ())
            if isinstance(value, int | float)
        },
        install=float(install) if isinstance(install, int | float) else None,
        check_ended=float(check) if isinstance(check, int | float) else None,
    )


def save_memory(ctx: Context, memory: Memory) -> None:
    data = {"taken": memory.taken, "install": memory.install, "check_ended": memory.check_ended}
    records.write_atomic(memory_file(ctx), (json.dumps(data, indent=2) + "\n").encode(), 0o644)


class _Twice(Exception):
    pass


class _NotANumber(Exception):
    pass


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in items:
        if key in found:
            raise _Twice
        found[key] = value
    return found


def _not_a_number(name: str) -> Any:
    raise _NotANumber


def _nesting(text: str) -> int:
    """How deep arrays and objects nest in ``text``, outside strings."""
    depth = deepest = 0
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif char in "]}":
            depth -= 1
    return deepest


def _when(text: str) -> datetime.datetime | None:
    """An ISO 8601 time with the UTC offset (``+00:00`` or ``Z``), else ``None``."""
    try:
        moment = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None or moment.utcoffset() != datetime.timedelta(0):
        return None
    return moment


def parse_request(taken: Taken, now: float, memory: Memory) -> Request:
    """Step 2 of concept section 4.6: every rule, in order; ``Refused`` names the first broken."""
    if taken.data is None:
        if taken.what == SWAPPED:
            raise Refused(f"it was {SWAPPED}")
        raise Refused(f"it was {taken.what}, not a regular file")
    if len(taken.data) > REQUEST_MAX:
        raise Refused("it was larger than 1 KiB")
    try:
        text = taken.data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("it was not UTF-8") from None
    if _nesting(text) > NESTING_MAX:
        raise Refused("it was nested too deeply")
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_not_a_number)
    except _Twice:
        raise Refused("a key occurred twice") from None
    except _NotANumber:
        raise Refused("it contained NaN or Infinity") from None
    except RecursionError:
        raise Refused("it was nested too deeply") from None
    except ValueError:
        raise Refused("it was not JSON") from None
    if not isinstance(value, dict):
        raise Refused("it was not one JSON object")
    if set(value) != set(REQUEST_KEYS):
        raise Refused("its keys were not exactly format, kind, release, id, requested_at and user")
    if type(value["format"]) is not int or value["format"] != FORMAT:
        raise Refused("its format was not the JSON integer 1")
    kind = value["kind"]
    if kind not in ("install", "check") or not isinstance(kind, str):
        raise Refused("its kind was neither install nor check")
    release = value["release"]
    if kind == "install":
        if (
            not isinstance(release, str)
            or _TAG.fullmatch(release) is None
            or _releases.parse_tag(release) is None
        ):
            raise Refused("its release was not a whole release tag", kind=kind)
    elif release is not None:
        raise Refused("a check names no release", kind=kind)
    request_id = value["id"]
    if not isinstance(request_id, str) or _HEX32.fullmatch(request_id) is None:
        raise Refused(
            "its id was not 32 lower-case hexadecimal characters", kind=kind, release=release
        )
    known = {"id": request_id, "kind": kind, "release": release}
    memory.forget_old(now)
    if request_id in memory.taken:
        raise Refused("its id was taken in the last 11 minutes", **known)
    memory.taken[request_id] = now
    requested_at = value["requested_at"]
    moment = _when(requested_at) if isinstance(requested_at, str) else None
    if moment is None:
        raise Refused("its time was not ISO 8601 with a UTC offset", **known)
    age = now - moment.timestamp()
    if age > REQUEST_MAX_AGE:
        raise Refused("it was older than 10 minutes", **known)
    if -age > REQUEST_MAX_AHEAD:
        raise Refused("its time was more than a minute ahead of the server's clock", **known)
    user = value["user"]
    if user is not None and (not isinstance(user, str) or _HEX32.fullmatch(user) is None):
        raise Refused("its user was neither null nor a Home Assistant user id", **known)
    if kind == "install":
        last = memory.install
        if last is not None and records.ahead_of_clock(last, now):
            last = None
        if last is not None and now - last < INSTALL_SPACING:
            raise Refused(
                "it came less than 5 minutes after the last install the server accepted", **known
            )
    elif (
        memory.check_ended is not None
        and not records.ahead_of_clock(memory.check_ended, now)
        and now - memory.check_ended < CHECK_SPACING
    ):
        raise Refused("it came less than a minute after the last check ended", **known)
    return Request(kind, release, request_id, requested_at, user)


# ---------------------------------------------------------------- the notification, once a release
def notified_release(ctx: Context) -> str | None:
    """The installed release for which "not set up" was last notified."""
    try:
        raw = json.loads((ctx.paths.data / ".cave" / "ops" / NOTIFIED_FILE).read_text())
    except (OSError, ValueError):
        return None
    value = raw.get("notified") if isinstance(raw, dict) else None
    return value if isinstance(value, str) else None


def remember_notified(ctx: Context, release: str | None) -> None:
    path = ctx.paths.data / ".cave" / "ops" / NOTIFIED_FILE
    if release is None:
        path.unlink(missing_ok=True)
        return
    records.write_atomic(path, (json.dumps({"notified": release}) + "\n").encode(), 0o644)
