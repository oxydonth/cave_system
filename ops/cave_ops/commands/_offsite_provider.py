"""``rclone``, the one part of ``cave offsite`` that talks to the internet.

It runs as the user ``cave-offsite`` when the command runs as root, with an environment of its
own: it can read its settings and the encrypted file it is given, and neither the archives,
``.env`` nor the keys. What it prints is data from outside: only the listing is read, only names
of the command's own forms are taken from it, and nothing of its messages is ever shown, because
they may hold the provider's access (an address with a token).

The flags are those of rclone 1.60.1, Debian 13's.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import offsite
from ..context import Context
from ..errors import CaveError
from ..runner import Result
from . import _server

SHORT = 600.0
TRANSFER = 8 * 3600.0
"""One transfer: 1 GB over a slow home uplink (0.5 Mbit/s) takes under five hours. A stalled
connection is ended by rclone's own ``--timeout`` long before. A run that the 05:00 reboot cuts
off leaves only a temporary file, which the next night removes before it starts again."""
NOT_FOUND = 3
"""rclone's exit status for a directory that is not there."""


def spool(ctx: Context) -> Path:
    return ctx.host / offsite.SPOOL_BELOW


def config_file(ctx: Context) -> Path:
    return spool(ctx) / "config" / "rclone.conf"


def command(ctx: Context, *args: str) -> list[str]:
    """``rclone args`` as it is run: as ``cave-offsite`` when root, with nothing of this
    process's environment."""
    drop = (
        [
            "setpriv",
            f"--reuid={offsite.USER}",
            f"--regid={offsite.USER}",
            "--clear-groups",
            "--no-new-privs",
            "--",
        ]
        if _server.is_root()
        else []
    )
    return [
        *drop,
        "env",
        "-i",
        f"HOME={spool(ctx)}",
        "PATH=/usr/local/bin:/usr/bin:/bin",
        "LANG=C.UTF-8",
        "rclone",
        f"--config={config_file(ctx)}",
        "--ask-password=false",
        "--retries=2",
        "--low-level-retries=10",
        "--contimeout=30s",
        "--timeout=5m",
        # One transfer, one part at a time: a large file is held in memory in parts, not more
        # than one of them for a provider that sends it in parts (B2's are 96 MiB).
        "--transfers=1",
        *args,
    ]


def _run(
    ctx: Context,
    *args: str,
    timeout: float = SHORT,
    sink: Callable[[bytes], None] | None = None,
) -> Result:
    argv = command(ctx, *args)
    if sink is None:
        # No standard input: run by hand, it must not read the terminal's.
        result = ctx.runner.run(argv, cwd=spool(ctx), timeout=timeout, input_text="")
    else:
        result = ctx.runner.run(argv, cwd=spool(ctx), timeout=timeout, sink=sink)
    if result.returncode == 127:
        raise CaveError(
            "rclone could not be run: `sudo /opt/cave/scripts/provision-host.sh --offsite` "
            "installs it and makes its user"
        )
    return result


def _failed(what: str, result: Result) -> CaveError:
    """Never rclone's own words: they can name the access."""
    return CaveError(
        f"{what} failed (rclone's exit status {result.returncode}); docs/offsite.md says how to "
        "look at the provider by hand"
    )


def check_config(ctx: Context, target: offsite.Target) -> None:
    """Refuse settings of rclone's that would send the access or the files in clear, or SFTP
    without known host keys. Every remote is checked, so that one which wraps another cannot
    hide it. A value is never shown: the settings hold the access."""
    if not config_file(ctx).is_file():
        raise CaveError(
            f"{config_file(ctx)} is missing: set up the remote {target.remote!r} there "
            "(docs/offsite.md)"
        )
    result = _run(ctx, "config", "dump")
    if not result.ok:
        raise _failed("reading rclone's settings", result)
    try:
        remotes: Any = json.loads(result.stdout)
        sections = {str(name): dict(values) for name, values in remotes.items()}
    except (ValueError, TypeError, AttributeError):
        # Without the cause: its words could hold the access.
        raise CaveError("rclone's settings could not be read") from None
    if target.remote not in sections:
        raise CaveError(
            f"{offsite.TO} names the remote {target.remote!r}, which rclone's settings in "
            f"{config_file(ctx)} do not have"
        )
    for name, values in sections.items():
        problem = _problem(values)
        if problem is not None:
            raise CaveError(
                f"the remote {name!r} in rclone's settings {problem}. Nothing was sent."
            )


def _problem(values: dict[str, Any]) -> str | None:
    for key, value in values.items():
        text = str(value)
        if "http://" in text.lower():
            return f"has a plain http:// address in {key!r}; only https:// is used"
        if key in ("remote", "upstreams", "upstream") and re.search(
            r"(^|[\s='\"])(:[a-z0-9]+[,:]|[\w.-]+,)", text
        ):
            return f"has a connection string in {key!r}; name a remote of the settings instead"
    kind = values.get("type")
    if kind == "sftp":
        hosts = str(values.get("known_hosts_file") or "")
        if not hosts.startswith("/") or not _has_content(Path(hosts)):
            return (
                "is SFTP without a file of known host keys: set known_hosts_file to the full "
                "path of a file that holds the server's key"
            )
    if kind == "ftp" and "true" not in (values.get("tls"), values.get("explicit_tls")):
        return "is FTP without TLS, which sends the password in clear"
    return None


def _has_content(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def listing(ctx: Context, target: offsite.Target) -> dict[str, int | None]:
    """The files in the target whose names have the command's own forms, with their sizes.
    ``None`` for a size that cannot be trusted (two entries of one name, as some providers
    allow). Other names are not looked at further and never touched. A target that is not there
    yet is empty."""
    result = _run(ctx, "lsjson", "--files-only", str(target))
    if result.returncode == NOT_FOUND:
        return {}
    if not result.ok:
        raise _failed("listing the files at the provider", result)
    found: dict[str, int | None] = {}
    try:
        for entry in json.loads(result.stdout):
            name, size = entry["Name"], entry["Size"]
            if not isinstance(name, str) or not (
                offsite.is_final(name) or offsite.is_temporary(name)
            ):
                continue
            good = isinstance(size, int) and size >= 0 and name not in found
            found[name] = size if good else None
    except (ValueError, TypeError, KeyError, RecursionError):
        raise CaveError("the provider's list of files could not be read") from None
    return found


def require_server_side_rename(ctx: Context, target: offsite.Target) -> None:
    """A provider that can neither move nor copy on its side would get the file a second time,
    unread, when it is renamed."""
    result = _run(ctx, "backend", "features", str(target))
    if not result.ok:
        raise _failed("asking what the provider can do", result)
    try:
        features = json.loads(result.stdout)["Features"]
        able = features.get("Move") is True or features.get("Copy") is True
    except (ValueError, TypeError, KeyError, AttributeError):
        raise CaveError("rclone did not say what the provider can do") from None
    if not able:
        raise CaveError(
            "this provider can neither move nor copy a file on its side, so a file cannot be "
            "renamed there after it was read back. Choose another one (docs/offsite.md)."
        )


def upload(ctx: Context, source: Path, target: offsite.Target, name: str) -> None:
    result = _run(ctx, "copyto", str(source), target.file(name), timeout=TRANSFER)
    if not result.ok:
        raise _failed("the upload", result)


def download(
    ctx: Context, target: offsite.Target, name: str, sink: Callable[[bytes], None]
) -> None:
    """The file into ``sink``, as it comes through a pipe: the user of rclone never holds the
    file that is checked and decrypted."""
    result = _run(ctx, "cat", target.file(name), timeout=TRANSFER, sink=sink)
    if not result.ok:
        raise _failed("the download", result)


def rename(ctx: Context, target: offsite.Target, old: str, new: str) -> None:
    result = _run(
        ctx, "moveto", "--ignore-times", target.file(old), target.file(new), timeout=TRANSFER
    )
    if not result.ok:
        raise _failed("renaming the file at the provider", result)


def delete(ctx: Context, target: offsite.Target, name: str) -> bool:
    return _run(ctx, "deletefile", target.file(name)).ok
