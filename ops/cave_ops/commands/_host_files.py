"""What ``scripts/provision-host.sh`` installed on the host, against the checkout's own copy
(docs/operations.md, "The host's files").

An update changes the checkout and nothing on the host: the units of ``scripts/systemd/`` (the
drop-ins below it too) and the scripts of ``scripts/host/`` are installed by the provisioning, by
hand, as root. ``cave status`` shows one line about it and ``cave watch`` alerts once; both through
``look`` and ``describe`` here. Nothing is ever installed from here: whether an update may install
a unit itself is not decided, because it would let the checkout change what root runs.

It applies only where the provisioning sets up (Debian or Raspberry Pi OS run by systemd, as for
``_os_updates.py``), below ``Context.host``. Each file the checkout has is compared with the one at
the place the provisioning installs it, byte for byte, as the provisioning would write it (a unit as
``_update_button.unit_text`` makes it: the service user's name and the state directory in place).
A file that is not installed is not compared: the Bluetooth drop-in is there only when the owner
asked for it. A file that is installed and is a link, is not a regular file or has another text
differs: the provisioning puts a regular file back. A file the reader may not read makes the whole
comparison unknown, which is said and alerts nothing. A unit file that is exactly one of an earlier
release that ``cave update`` renews itself (``EARLIER_UNITS``) is the release's as far as this goes,
as for the Install button.

Both sides are read without following a link (``nofollow``): the installed file from its
directory (``/etc/systemd/system``, ``/usr/local/sbin``), the checkout's from the checkout.
Nothing is written.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import nofollow
from ..context import Context
from . import _os_updates as os_updates
from . import _update_button as button

PROVISION = button.PROVISION
UNITS_BELOW = Path("scripts") / "systemd"
SCRIPTS_BELOW = Path("scripts") / "host"
SYSTEM_UNITS = "etc/systemd/system"
SBIN = "usr/local/sbin"
SCRIPT_SUFFIX = ".sh"
SHOWN = 8
"""At most this many names are listed; the rest are counted."""


@dataclass(frozen=True)
class Found:
    """What ``look`` found. ``applies`` is false where nothing is compared (see the module)."""

    applies: bool
    compared: int = 0
    """How many installed files were compared."""
    differ: tuple[str, ...] = ()
    """The installed files that are not the checkout's, by the name the owner knows: a unit's
    name below ``/etc/systemd/system`` (a drop-in as ``docker.service.d/cave-wait-for-dns.conf``),
    a script's name below ``/usr/local/sbin``."""
    unknown: str | None = None
    """Why the comparison could not be made, in words; ``differ`` is then empty."""


def _files(root: Path) -> list[Path]:
    """The regular files below ``root``, as paths relative to it, sorted; none when it is not
    there. A link is not followed: it is listed only when it is a file's name, so that it is
    refused when read."""
    found: list[Path] = []
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = sorted(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir() and not entry.is_symlink():
                stack.append(entry)
            elif entry.is_file() or entry.is_symlink():
                found.append(entry.relative_to(root))
    return sorted(found)


def _same(
    installed_below: Path, installed: Path, released: bytes, earlier: tuple[bytes, ...]
) -> tuple[bool, bool]:
    """(installed, as released): whether the file is there, and whether it is the release's or
    one that counts as it."""
    try:
        text = nofollow.read_bytes(installed, installed_below)
    except FileNotFoundError:
        return False, True
    except PermissionError:
        raise
    except OSError:
        return True, False
    return True, text == released or text in earlier


def look(ctx: Context) -> Found:
    """The host's files against the checkout's (see the module). Never raises."""
    host = ctx.host
    if not os_updates.applies(host):
        return Found(applies=False)
    try:
        return _look(ctx)
    except Exception as error:  # a line of the status and the watch, never more
        return Found(applies=True, unknown=repr(error))


def _look(ctx: Context) -> Found:
    root = ctx.paths.root
    system = ctx.host / SYSTEM_UNITS
    sbin = ctx.host / SBIN
    user = button.service_user(ctx.paths)
    data = ctx.paths.data
    compared = 0
    differ: list[str] = []

    for name in _files(root / UNITS_BELOW):
        try:
            released = nofollow.read_bytes(root / UNITS_BELOW / name, root)
        except OSError as error:
            return Found(
                applies=True, unknown=f"{UNITS_BELOW / name} cannot be read: {error.strerror}"
            )
        text = button.unit_text(released.decode("utf-8"), user, data).encode()
        earlier = tuple(
            button.unit_text(old, user, data).encode()
            for old in button.EARLIER_UNITS.get(name.as_posix(), ())
        )
        there, same = _same(system, system / name, text, earlier)
        if there:
            compared += 1
            if not same:
                differ.append(name.as_posix())

    for name in _files(root / SCRIPTS_BELOW):
        if name.suffix != SCRIPT_SUFFIX or len(name.parts) != 1:
            continue
        try:
            released = nofollow.read_bytes(root / SCRIPTS_BELOW / name, root)
        except OSError as error:
            return Found(
                applies=True, unknown=f"{SCRIPTS_BELOW / name} cannot be read: {error.strerror}"
            )
        installed = name.with_suffix("").name
        there, same = _same(sbin, sbin / installed, released, ())
        if there:
            compared += 1
            if not same:
                differ.append(installed)
    return Found(applies=True, compared=compared, differ=tuple(differ))


def describe(found: Found) -> str:
    """The line ``cave status`` shows and the text the alert's body builds on."""
    if found.unknown:
        return f"could not be compared: {found.unknown}"
    if not found.differ:
        return f"the installed units and scripts are the checkout's ({found.compared} compared)"
    shown = ", ".join(found.differ[:SHOWN])
    if len(found.differ) > SHOWN:
        shown += f" and {len(found.differ) - SHOWN} more"
    return (
        f"{len(found.differ)} of {found.compared} installed differ from the checkout's: {shown}. "
        f"`{PROVISION}` installs the checkout's; it leaves a timer you disabled disabled"
    )
