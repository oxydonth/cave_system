"""The keys of ``cave offsite``: ``age`` identities in ``/etc/cave/offsite`` (``offsite.KEYS_BELOW``
below ``Context.host``), root's, mode 0600, in no backup.

``<digest of the public key>.key`` is one identity, with the public key in a comment, so that
neither half is in a program's arguments; ``state.json`` names the current one, which new files are
encrypted for, and whether the owner has confirmed that it is written down. An older key stays
until no file at the provider may need it (``commands/offsite.py``). The secret part is read by
``age`` from its file only: it is never an argument of a program, never logged, and printed once,
by ``--new-key``, to a terminal.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .. import offsite, records
from ..context import Context
from ..errors import CaveError

_SECRET = re.compile(r"AGE-SECRET-KEY-1[0-9A-Z]{58}")
_STATE = "state.json"
_COMMENT = "# public key: "
SUFFIX = ".key"


@dataclass(frozen=True)
class Current:
    recipient: str
    confirmed: bool


def directory(ctx: Context) -> Path:
    return ctx.host / offsite.KEYS_BELOW


def _ensure(ctx: Context) -> None:
    keys = directory(ctx)
    try:
        keys.mkdir(parents=True, exist_ok=True, mode=0o700)
        keys.chmod(0o700)
    except OSError as error:
        raise CaveError(
            f"cannot use {keys} ({error.strerror}): run it with sudo. The keys are root's."
        ) from error


def current(ctx: Context) -> Current | None:
    """The key new files are encrypted for, or ``None``."""
    try:
        raw = json.loads((directory(ctx) / _STATE).read_bytes())
        recipient = raw["current"]
        if not offsite.RECIPIENT.fullmatch(recipient) or not identity(ctx, recipient).is_file():
            return None
        return Current(recipient, raw.get("confirmed") is True)
    except PermissionError as error:
        raise _not_root(ctx) from error
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _not_root(ctx: Context) -> CaveError:
    return CaveError(f"cannot read {directory(ctx)}: run it with sudo. The keys are root's.")


def identity(ctx: Context, recipient: str) -> Path:
    name = hashlib.sha256(recipient.encode()).hexdigest()[:32]
    return directory(ctx) / f"{name}{SUFFIX}"


def _recipient(path: Path) -> str | None:
    try:
        with open(path, encoding="ascii") as handle:
            line = handle.readline().strip()
    except (OSError, ValueError):
        return None
    found = line.removeprefix(_COMMENT)
    return found if line.startswith(_COMMENT) and offsite.RECIPIENT.fullmatch(found) else None


def identities(ctx: Context) -> dict[str, Path]:
    """Every key there is, by its public key."""
    keys = directory(ctx)
    try:
        names = sorted(os.listdir(keys))
    except FileNotFoundError:
        return {}
    except PermissionError as error:
        raise _not_root(ctx) from error
    found = {}
    for name in names:
        if name.endswith(SUFFIX) and (recipient := _recipient(keys / name)) is not None:
            found[recipient] = keys / name
    return found


def _set_current(ctx: Context, recipient: str, confirmed: bool) -> None:
    text = json.dumps({"current": recipient, "confirmed": confirmed}) + "\n"
    records.write_atomic(directory(ctx) / _STATE, text.encode(), 0o600)


def new(ctx: Context) -> str:
    """Make a new key and the current one, not yet confirmed; return the secret, to be shown
    once."""
    _ensure(ctx)
    made = ctx.runner.run(["age-keygen"], cwd=directory(ctx), timeout=60)
    secrets = [line for line in made.stdout.splitlines() if _SECRET.fullmatch(line)]
    if not made.ok or len(secrets) != 1:
        raise CaveError(
            f"age-keygen did not make a key (exit status {made.returncode}); is `age` installed "
            "(`provision-host.sh --offsite`)?"
        )
    _store(ctx, secrets[0], confirmed=False)
    return secrets[0]


def import_secret(ctx: Context, secret: str) -> str:
    """Store a key the owner kept, as the current and confirmed one; return its public key."""
    if not _SECRET.fullmatch(secret):
        raise CaveError(
            "that is not an age secret key: one line that starts with AGE-SECRET-KEY-1 and has "
            "74 characters. Nothing was stored."
        )
    _ensure(ctx)
    return _store(ctx, secret, confirmed=True)


def _store(ctx: Context, secret: str, confirmed: bool) -> str:
    keys = directory(ctx)
    staged = keys / ".new"
    staged.unlink(missing_ok=True)
    try:
        records.write_atomic(staged, (secret + "\n").encode(), 0o600)
        made = ctx.runner.run(["age-keygen", "-y", str(staged)], cwd=keys, timeout=60)
        recipient = made.stdout.strip()
        if not made.ok or not offsite.RECIPIENT.fullmatch(recipient):
            raise CaveError("age-keygen does not accept that key. Nothing was stored.")
        records.write_atomic(staged, f"{_COMMENT}{recipient}\n{secret}\n".encode(), 0o600)
        os.replace(staged, identity(ctx, recipient))
    finally:
        staged.unlink(missing_ok=True)
    _set_current(ctx, recipient, confirmed)
    return recipient


def confirm(ctx: Context, typed: str) -> bool:
    """Whether ``typed`` is the last six characters of the current key; if so it counts as
    written down."""
    now = current(ctx)
    if now is None:
        raise CaveError("there is no key yet: `sudo ./cave offsite --new-key` makes one")
    secret = identity(ctx, now.recipient).read_text(encoding="ascii").strip()
    if typed.strip().upper() != secret[-6:]:
        return False
    _set_current(ctx, now.recipient, True)
    return True


def remove(ctx: Context, recipient: str) -> None:
    identity(ctx, recipient).unlink(missing_ok=True)
