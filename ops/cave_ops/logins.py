"""The broker's logins: one per client, created without Mosquitto or Docker (concept section 4.2).

A home has four: Home Assistant's (``CAVE_MQTT_USER`` with ``CAVE_MQTT_PASSWORD``, which the MQTT
entry stored by ``cave bootstrap`` already holds), Zigbee2MQTT's, wmbusmeters' and the broker's
own health check. Each of the others has a fixed login name and a password variable of its own,
generated on the server and never committed. The demo and the pipeline add the simulator's
(``DEMO_LOGINS``); it is never in a home's password file.

``ensure`` is what ``init``, every run of ``update`` as root, ``restore`` and ``demo`` call. It
completes ``.env`` with the logins' passwords that are missing and makes the password file accept
every login, and it changes nothing when both are right already. A new client gets a login by a
row in ``HOME_LOGINS`` (or ``DEMO_LOGINS``) and its variable in ``envfile.VARIABLES``.

The password file is read by the broker's container, which makes the data directory its own at
its start; once it has, the service user can neither read nor replace the file. A stamp (a hash
of every login's name and password, in ``CAVE_DATA/.cave``) stands in for the check then, and
root, which can do both, keeps the file's owner when it replaces it.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .envfile import apply_updates, fresh_values, load_env, missing_names
from .errors import CaveError
from .mosquitto import accepts, password_line
from .paths import Paths
from .records import give_to_directory_owner


@dataclass(frozen=True)
class Login:
    """One client's login: its name (``None``: the value of ``CAVE_MQTT_USER``) and the variable
    that holds its password."""

    user: str | None
    variable: str


HOME_LOGINS = (
    Login(None, "CAVE_MQTT_PASSWORD"),
    Login("zigbee2mqtt", "CAVE_MQTT_Z2M_PASSWORD"),
    Login("wmbusmeters", "CAVE_MQTT_WMBUS_PASSWORD"),
    Login("healthcheck", "CAVE_MQTT_HEALTH_PASSWORD"),
)
DEMO_LOGINS = (Login("simulator", "CAVE_MQTT_SIM_PASSWORD"),)
DEFAULT_USER = "cave"  # what Compose uses for an unset or empty CAVE_MQTT_USER
HOME_VARIABLES = tuple(login.variable for login in HOME_LOGINS)


def resolve(env: Mapping[str, str], extra: tuple[Login, ...] = ()) -> list[tuple[str, str]]:
    """Every login as ``(name, password)``, from the variables of ``env``.

    Raises ``CaveError`` for a login without a password and for a name used twice (an owner who
    set ``CAVE_MQTT_USER`` to another client's name).
    """
    logins: list[tuple[str, str]] = []
    for login in (*HOME_LOGINS, *extra):
        user = login.user or env.get("CAVE_MQTT_USER") or DEFAULT_USER
        password = env.get(login.variable, "")
        if not user or not password:
            raise CaveError(
                f"the broker login for {login.variable} has no password: run `./cave init`, "
                "which generates it"
            )
        if any(user == name for name, _ in logins):
            raise CaveError(
                f"CAVE_MQTT_USER={user} is the login of another client; choose another name in .env"
            )
        logins.append((user, password))
    return logins


def stamp_of(logins: list[tuple[str, str]]) -> str:
    """The stamp for a set of logins: a hash of every name and password, in a fixed order."""
    text = "\n".join(f"{user}\0{password}" for user, password in sorted(logins))
    return hashlib.sha256(text.encode()).hexdigest()


def legacy_stamp(env: Mapping[str, str]) -> str:
    """What releases before the per-client logins wrote: the one login's hash."""
    user, password = env.get("CAVE_MQTT_USER") or DEFAULT_USER, env.get("CAVE_MQTT_PASSWORD", "")
    return hashlib.sha256(f"{user}\0{password}".encode()).hexdigest()


def replace_file(path: Path, text: str, mode: int, *, keep_owner: bool = False) -> None:
    """Write ``text`` to ``path`` atomically (a temporary file in the same directory).

    As root with ``keep_owner``, the file keeps the owner of the one it replaces (else of its
    directory), so that the container that owns it can still read it.
    """
    owner: tuple[int, int] | None = None
    if keep_owner and os.geteuid() == 0:
        info = (path if path.exists() else path.parent).stat()
        owner = (info.st_uid, info.st_gid)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp_name, mode)
        if owner is not None:
            os.chown(tmp_name, *owner)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def complete_env(paths: Paths, env: dict[str, str]) -> list[str]:
    """Generate the passwords of ``HOME_VARIABLES`` that ``.env`` lacks, nothing else; ``env`` (the
    command's variables) is updated. Returns the names set.

    Without a ``.env`` nothing is done: ``init`` makes it. As root the file keeps its owner.
    """
    env_file = paths.env_file
    if not env_file.is_file():
        return []
    existing = load_env(env_file)
    env.update({name: existing[name] for name in HOME_VARIABLES if existing.get(name)})
    needed = [name for name in missing_names(existing) if name in HOME_VARIABLES]
    if needed:
        added = fresh_values(paths.data, names=needed)
        text = apply_updates(env_file.read_text(encoding="utf-8"), added)
        replace_file(env_file, text, 0o600, keep_owner=True)
        env.update(added)
    return needed


def broker_file(paths: Paths, logins: list[tuple[str, str]], legacy: str) -> tuple[bool, bool]:
    """Make the password file accept every login. Returns ``(existed, changed)``.

    Reads the file where it can: every login that it accepts keeps its line, a missing one gets
    a line, a name that is no login of this home goes. Where it cannot be read (the container
    owns it), the stamp says whether it was written for exactly these logins.

    Raises ``CaveError`` when it has to change and cannot.
    """
    passwd = paths.mosquitto_passwd
    wanted = stamp_of(logins)
    existed = passwd.exists()
    kept: dict[str, str] = {}
    if existed:
        try:
            text = passwd.read_text(encoding="utf-8")
        except PermissionError:
            if _stamp(paths) == wanted:
                return True, False
            text = ""  # unreadable and not the stamp's: written again below, or refused
        for user, password in logins:
            for line in text.splitlines():
                if line.partition(":")[0] == user and accepts(line + "\n", user, password):
                    kept[user] = line + "\n"
                    break
        if len(kept) == len(logins):
            return True, False
    content = "".join(kept.get(user) or password_line(user, password) for user, password in logins)
    try:
        replace_file(passwd, content, 0o600, keep_owner=True)
    except PermissionError as error:
        raise _cannot_write(paths, legacy, error) from error
    return existed, True


def _stamp(paths: Paths) -> str:
    try:
        return paths.mqtt_stamp.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_stamp(paths: Paths, logins: list[tuple[str, str]]) -> bool:
    """Record that the password file was written for ``logins``. Returns whether it changed."""
    wanted = stamp_of(logins)
    if _stamp(paths) == wanted:
        return False
    paths.mqtt_stamp.parent.mkdir(parents=True, exist_ok=True)
    replace_file(paths.mqtt_stamp, wanted + "\n", 0o600)
    give_to_directory_owner(paths.mqtt_stamp)
    return True


def _cannot_write(paths: Paths, legacy: str, error: OSError) -> CaveError:
    passwd = paths.mosquitto_passwd
    first = _stamp(paths) == legacy
    return CaveError(
        f"the broker's password file {passwd} does not hold every login of .env, and cannot be "
        f"replaced: {error.strerror}. The broker's container owns it. "
        + ("`sudo ./cave update` writes it as root; or " if first else "")
        + f'run `sudo chown -R "$(id -un)": {passwd.parent}`, then `./cave init` and `./cave up`.'
    )


def write_passwords(
    paths: Paths, env: Mapping[str, str], extra: tuple[Login, ...] = ()
) -> tuple[bool, bool]:
    """The password file and its stamp for the logins of ``env``: ``(existed, changed)``.

    The demo uses it with ``.env``-less variables of its own (``demo.env``) and the simulator's
    login as ``extra``.
    """
    logins = resolve(env, extra)
    result = broker_file(paths, logins, legacy_stamp(env))
    write_stamp(paths, logins)
    return result


def ensure(paths: Paths, env: dict[str, str]) -> list[str]:
    """Complete ``.env`` and the password file; return what changed, in words (empty: nothing).

    ``env`` is the command's variables, updated with what was generated. Without a ``.env``
    nothing is done: ``init`` makes it.
    """
    if not paths.env_file.is_file():
        return []
    changes: list[str] = []
    names = complete_env(paths, env)
    if names:
        changes.append(f"{paths.env_file}: set {', '.join(names)}")
    existed, changed = write_passwords(paths, env)
    if changed:
        changes.append(
            f"{paths.mosquitto_passwd}: " + ("now holds every login" if existed else "created")
        )
    return changes
