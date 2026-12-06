"""wmbusmeters' configuration, written by ``apply`` from the applied cost configuration.

Work package 30, concept sections 4.1, 4.2 and 15.3. When ``cave/costs.yaml`` has a ``radio``
block, ``apply`` asks the integration's own reader which allocator is in service on each radiator
(``python -m custom_components.cave_costs.meters``, in a one-off Home Assistant container, because
this package reads no YAML) and writes into ``CAVE_DATA/wmbusmeters``, mounted read-only into the
service ``wmbusmeters``:

* ``wmbusmeters.conf``: no device (the service's entry point passes the receiver of ``.env``), the
  decoded telegrams as JSON to Mosquitto through ``mosquitto_pub`` on
  ``cave/radio/telegram/<serial>`` (concept section 15.9), no telegram logged
  (``logtelegrams=false``), no meter file of values written (no ``meterfiles``);
* ``wmbusmeters.d/<radiator>``: one meter file per radiator, with the serial number restricted to
  the manufacturer QDS and the device type 0x08 (heat cost allocator), the driver and the key, if
  the allocator encrypts. An exchange replaces the radiator's file with the new allocator's.

wmbusmeters handles only the telegrams of the meters in these files; with at least one meter it
ignores every other telegram without a word at the log level ``normal`` (only ``verbose`` would
name them), and with none it would print the number of every device it hears, which is why the
entry point refuses to start without a meter file (``wmbusmeters/entrypoint.sh``).

The keys are secrets: the directory is 0700 and the files 0600, the integration's answer is never
shown, and nothing here prints a key. The directory is in the state directory and so in every
backup. When a file changes and the service runs, it is restarted, so that it reads them; when the
radio block is removed, the files are removed and a running service is stopped.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .container import run_in_homeassistant
from .paths import CONTAINER_CONFIG, COSTS_APPLIED_IN_CONTAINER

if TYPE_CHECKING:
    from .context import Context

SERVICE = "wmbusmeters"
PROFILE = "radio"
EXPORT_MODULE = "custom_components.cave_costs.meters"
HEATING_APPLIED_IN_CONTAINER = f"{CONTAINER_CONFIG}/cave/.applied/heating.yaml"
CONFIG_NAME = "wmbusmeters.conf"
METERS_DIR = "wmbusmeters.d"
TOPIC = "cave/radio/telegram"
PROBLEM_TOPIC = "cave/radio/problem"
MANUFACTURER = "QDS"
DEVICE_TYPE = "08"
# What the validator says of a cost configuration with a radio block; apply runs the export only
# then, or when there are files to remove.
VALIDATOR_MARK = "Received by radio:"

CONFIG = (
    "# Written by ./cave apply from cave/costs.yaml (work package 30); changes here are lost.\n"
    "loglevel=normal\n"
    "logtelegrams=false\n"
    "format=json\n"
    "ignoreduplicates=true\n"
    f'shell=mosquitto_pub -t "{TOPIC}/$METER_ID" -m "$METER_JSON"\n'
    # A telegram decoded: the allocator's retained problem, if any, is over (concept 15.9).
    f'shell=mosquitto_pub -r -t "{PROBLEM_TOPIC}/$METER_ID" -m ""\n'
)


PPM_VARIABLE = "CAVE_WMBUS_PPM"
PPM_LIMIT = 1000
"""The largest correction accepted, in ppm: about 0.87 MHz at 868.95 MHz. A cheap stick without a
temperature-compensated crystal can be tens of ppm off (rtl-wmbus's author tuned 50 kHz, about
58 ppm, below 868.95 MHz); a value beyond this is a typing error, not a stick."""
RTL_SDR = "rtlwmbus"


def receiver_problems(env: dict[str, str]) -> list[str]:
    """What is wrong with the receiver's frequency correction in ``.env``, for ``./cave check``.

    ``CAVE_WMBUS_PPM`` is optional: a whole number of ppm from -1000 to 1000 that the service's
    entry point passes to an RTL-SDR stick as ``rtlwmbus(ppm=<n>)`` (``wmbusmeters/receiver.sh``,
    which refuses the same values, because wmbusmeters puts it on a shell command line). It
    corrects nothing else, so it needs ``CAVE_WMBUS_RECEIVER=rtlwmbus``."""
    ppm = env.get(PPM_VARIABLE, "")
    if not ppm:
        return []
    digits = ppm[1:] if ppm.startswith("-") else ppm
    # Without leading zeros, as receiver.sh counts them, and the length first: int() refuses
    # more than 4300 digits with a ValueError.
    valid = digits.isascii() and digits.isdigit()
    significant = digits.lstrip("0") or "0"
    if not valid or len(significant) > len(str(PPM_LIMIT)) or int(significant) > PPM_LIMIT:
        return [
            f'{PPM_VARIABLE} is "{ppm}"; it must be a whole number of ppm from -{PPM_LIMIT} to '
            f"{PPM_LIMIT}, such as 17 or -5 (docs/costs.md)."
        ]
    receiver = env.get("CAVE_WMBUS_RECEIVER", "")
    if receiver != RTL_SDR:
        return [
            f"{PPM_VARIABLE} is set, but it corrects only an RTL-SDR stick, "
            f'CAVE_WMBUS_RECEIVER={RTL_SDR}; it is "{receiver}" (docs/costs.md).'
        ]
    return []


class RadioError(Exception):
    """The meters could not be read from the cost configuration; the message holds no key."""


@dataclass(frozen=True)
class Meter:
    radiator: str
    serial: str
    key: str | None

    def render(self, driver: str) -> str:
        lines = [
            "# Written by ./cave apply from cave/costs.yaml (work package 30).",
            f"name={self.radiator}",
            f"id={self.serial}.M={MANUFACTURER}.T={DEVICE_TYPE}",
            f"driver={driver}",
        ]
        if self.key:
            lines.append(f"key={self.key}")
        return "\n".join(lines) + "\n"


def parse_export(text: str) -> tuple[str | None, list[Meter]]:
    """The driver and meters of the integration's answer. Raises ``RadioError`` without quoting
    it, because it holds the keys."""
    try:
        data = json.loads(text)
        driver = data["radio"]
        meters = [
            Meter(str(item["radiator"]), str(item["serial"]), item["key"])
            for item in data["meters"]
        ]
    except (ValueError, KeyError, TypeError) as error:
        raise RadioError(
            f"the list of allocators could not be read ({type(error).__name__})"
        ) from None
    if driver is not None and not isinstance(driver, str):
        raise RadioError("the list of allocators names no driver")
    for meter in meters:
        if not (meter.serial.isdigit() and len(meter.serial) == 8):
            raise RadioError(f"radiator {meter.radiator}: the serial number is not eight digits")
        if not meter.radiator.replace("_", "").isalnum() or not meter.radiator.isascii():
            raise RadioError(f"radiator {meter.radiator!r} is not a valid id")
        if meter.key is not None and not (
            isinstance(meter.key, str)
            and len(meter.key) == 32
            and all(c in "0123456789ABCDEFabcdef" for c in meter.key)
        ):
            raise RadioError(f"radiator {meter.radiator}: the key is not 32 hexadecimal digits")
    return driver, meters


def render(driver: str, meters: list[Meter]) -> dict[str, str]:
    """The files of the directory, by their path relative to it."""
    files = {CONFIG_NAME: CONFIG}
    for meter in meters:
        files[f"{METERS_DIR}/{meter.radiator}"] = meter.render(driver)
    return files


def _write_private(path: Path, content: str) -> None:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(name, 0o600)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_MODE = 0o700
_NOT_A_DIRECTORY = "a symbolic link or not a directory; it must be a directory"


class NotADirectory(OSError):
    """wmbusmeters' directory or its meters directory is a symbolic link or no directory."""


def _open_directory(parent: int | None, path: Path, owner: tuple[int, int] | None) -> int:
    """Open the directory ``path`` (made first, when missing) without following a link, and give
    it mode 0700, and ``owner`` when given, through the descriptor: a link put in its place,
    say to /etc, is refused and never changed, also when root runs this."""
    name = path.name if parent is not None else str(path)
    with suppress(FileExistsError):
        os.mkdir(name, _MODE, dir_fd=parent)
    try:
        fd = os.open(name, _DIRECTORY, dir_fd=parent)
    except OSError as error:
        raise NotADirectory(error.errno, _NOT_A_DIRECTORY, str(path)) from error
    try:
        if owner is not None:
            os.fchown(fd, *owner)
        if stat.S_IMODE(os.fstat(fd).st_mode) != _MODE:
            os.fchmod(fd, _MODE)
    except BaseException:
        os.close(fd)
        raise
    return fd


def make_directory(directory: Path, owner: tuple[int, int] | None = None) -> None:
    """The directory, 0700, and its meters directory: before Compose would make them as root.
    With ``owner`` (as root), both and every file in them are given to it, a file by ``chown``
    on its name in the opened directory without following a link. A directory that is a link
    raises ``NotADirectory`` and is left as it is."""
    directory.parent.mkdir(parents=True, exist_ok=True)
    top = _open_directory(None, directory, owner)
    try:
        meters = _open_directory(top, directory / METERS_DIR, owner)
        try:
            if owner is not None:
                for fd in (top, meters):
                    for name in os.listdir(fd):
                        if fd != top or name != METERS_DIR:
                            os.chown(name, *owner, dir_fd=fd, follow_symlinks=False)
        finally:
            os.close(meters)
    finally:
        os.close(top)


def _is_root() -> bool:
    """The effective user is root; a function so that tests can pretend."""
    return os.geteuid() == 0


def _owner_hint(ctx: Context, directory: Path) -> str:
    info = ctx.paths.data.stat()
    return f"`sudo chown -R {info.st_uid}:{info.st_gid} {directory}`"


def prepare(ctx: Context) -> None:
    """Before Compose starts the stack (``up``, ``update``, ``restore``): with ``radio`` in
    COMPOSE_PROFILES, make wmbusmeters' directory, which Compose would otherwise make as root's,
    where ``apply``, run as the service user, could not write. As root (the nightly update, a
    restore), also give the directory and what it holds to the owner of ``CAVE_DATA``, as Docker or
    an earlier command run as root may have left them root's. What cannot be done is a warning:
    the service then refuses to start, and ``apply`` says the command that puts it right."""
    if PROFILE not in ctx.env.get("COMPOSE_PROFILES", "").split(","):
        return
    directory = ctx.paths.wmbusmeters
    try:
        owner = None
        if _is_root():
            info = ctx.paths.data.stat()
            owner = (info.st_uid, info.st_gid)
        make_directory(directory, owner)
    except NotADirectory as error:
        ctx.warn(
            f"{error.filename} is {error.strerror}. It was left as it is, and wmbusmeters cannot "
            "start until it is one: remove it, then `./cave apply`."
        )
    except OSError as error:
        ctx.warn(
            f"wmbusmeters' directory {directory} could not be made ready ({error.strerror}); "
            "wmbusmeters cannot start until it is. Put it right with "
            f"{_owner_hint(ctx, directory)}, then `./cave apply`."
        )


def write_files(directory: Path, files: dict[str, str]) -> bool:
    """Make the directory hold exactly ``files``; returns whether anything changed."""
    changed = False
    make_directory(directory)
    for relative, content in files.items():
        target = directory / relative
        # A link in place of a file is replaced (os.replace swaps the link itself), never
        # followed: its target is neither read nor given another mode.
        if (
            not target.is_symlink()
            and target.is_file()
            and target.read_text(encoding="utf-8") == content
        ):
            if target.stat().st_mode & 0o777 != 0o600:
                target.chmod(0o600)
            continue
        _write_private(target, content)
        changed = True
    for existing in sorted((directory / METERS_DIR).iterdir()):
        if f"{METERS_DIR}/{existing.name}" not in files and existing.is_file():
            existing.unlink()
            changed = True
    return changed


def remove_files(directory: Path) -> bool:
    """Remove the configuration and every meter file; returns whether there were any. A link
    in place of either directory raises ``NotADirectory``: nothing it points to is removed."""
    changed = False
    meters = directory / METERS_DIR
    for path in (directory, meters):
        if path.is_symlink():
            raise NotADirectory(errno.ELOOP, _NOT_A_DIRECTORY, str(path))
    if meters.is_dir():
        for existing in meters.iterdir():
            if existing.is_file():
                existing.unlink()
                changed = True
    config = directory / CONFIG_NAME
    if config.is_file():
        config.unlink()
        changed = True
    return changed


def configured(directory: Path) -> bool:
    return (directory / CONFIG_NAME).is_file()


def export(ctx: Context) -> tuple[str | None, list[Meter]]:
    """Ask the integration which allocators to listen for, from the applied copies."""
    result = run_in_homeassistant(
        ctx,
        [
            "-m",
            EXPORT_MODULE,
            COSTS_APPLIED_IN_CONTAINER,
            "--heating",
            HEATING_APPLIED_IN_CONTAINER,
        ],
        workdir=CONTAINER_CONFIG,
    )
    if not result.ok:
        # Standard error only: standard output would hold the keys.
        reason = " ".join(result.stderr.split()) or f"exit status {result.returncode}"
        raise RadioError(f"the list of allocators could not be made: {reason}")
    return parse_export(result.stdout)


def running(ctx: Context) -> bool:
    """Whether the service's container runs."""
    result = ctx.compose(
        "--profile", PROFILE, "ps", "--quiet", "--status", "running", SERVICE, timeout=60.0
    )
    return result.ok and bool(result.stdout.strip())


def sync(ctx: Context, *, wanted: bool) -> tuple[str, bool]:
    """Write or remove the files for the applied cost configuration, and restart or stop the
    service. Returns what happened, for apply's summary, and whether it needs attention."""
    directory = ctx.paths.wmbusmeters
    try:
        return _sync(ctx, directory, wanted=wanted)
    except NotADirectory as error:
        return (
            f"NOT written: {error.filename} is {error.strerror}. It was left as it is: remove "
            "it, then run `./cave apply` again",
            True,
        )
    except OSError as error:
        return (
            f"NOT written: {directory} cannot be changed ({error.strerror}); Docker or a command "
            f"run as root may have made it root's. Put it right with {_owner_hint(ctx, directory)}"
            ", then run `./cave apply` again",
            True,
        )


def _sync(ctx: Context, directory: Path, *, wanted: bool) -> tuple[str, bool]:
    if not wanted:
        if not remove_files(directory):
            return "", False
        message = "configuration removed: cave/costs.yaml has no radio block any more"
        if running(ctx):
            stopped = ctx.compose("--profile", PROFILE, "stop", SERVICE, timeout=120.0)
            if not stopped.ok:
                return f"{message}; wmbusmeters could NOT be stopped: `./cave down`", True
            message += "; wmbusmeters stopped"
        return (
            f"{message}. Remove `{PROFILE}` from COMPOSE_PROFILES in .env (docs/costs.md)",
            False,
        )
    try:
        driver, meters = export(ctx)
    except RadioError as error:
        return f"NOT written: {error}. Run `./cave apply` again", True
    if driver is None:
        return _sync(ctx, directory, wanted=False)
    if not meters:
        return "NOT written: no allocator is configured", True
    changed = write_files(directory, render(driver, meters))
    count = f"{len(meters)} allocator{'s' if len(meters) != 1 else ''}"
    if not changed:
        return f"unchanged ({count}, {directory})", False
    message = f"written for {count} ({directory})"
    if running(ctx):
        restarted = ctx.compose("--profile", PROFILE, "restart", SERVICE, timeout=120.0)
        if not restarted.ok:
            return (
                f"{message}; wmbusmeters could NOT be restarted: `./cave restart {SERVICE}`",
                True,
            )
        return f"{message}; wmbusmeters restarted", False
    if PROFILE not in ctx.env.get("COMPOSE_PROFILES", "").split(","):
        message += (
            f"; wmbusmeters runs once `{PROFILE}` is in COMPOSE_PROFILES in .env and the stack is "
            "started with `./cave up` (docs/costs.md)"
        )
    return message, False
