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
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import nofollow
from .envfile import apply_updates, fresh_values, missing_names, parse_env
from .errors import CaveError
from .mosquitto import accepts, password_line
from .paths import Paths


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
HOME_ASSISTANT_USER = DEFAULT_USER
"""The name the broker's access control list (``mosquitto/acl``) gives Home Assistant's rights."""
HOME_VARIABLES = tuple(login.variable for login in HOME_LOGINS)


def home_assistant_user_problem(env: Mapping[str, str]) -> str | None:
    """Why Home Assistant's login would get none of its topics, or ``None``.

    The access control list is a tracked file and names Home Assistant's login ``cave``; a home
    whose ``CAVE_MQTT_USER`` names another would start, and its Home Assistant would receive
    nothing and send nothing through the broker.
    """
    user = env.get("CAVE_MQTT_USER") or DEFAULT_USER
    if user == HOME_ASSISTANT_USER:
        return None
    return (
        f"CAVE_MQTT_USER is {user}, but the broker's access control list (mosquitto/acl) gives "
        f"Home Assistant's topics to the login {HOME_ASSISTANT_USER} alone, so Home Assistant "
        f"would get none. Set CAVE_MQTT_USER={HOME_ASSISTANT_USER} in .env, run "
        "`sudo ./cave update` (it writes the broker's password file), `./cave up` and "
        "`./cave bootstrap`, which gives Home Assistant's MQTT entry the login of .env."
    )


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
                f"CAVE_MQTT_USER={user} is the login of another client; Home Assistant's login is "
                f"fixed at {HOME_ASSISTANT_USER}: set CAVE_MQTT_USER={HOME_ASSISTANT_USER} in .env"
            )
        logins.append((user, password))
    return logins


def stamp_of(logins: list[tuple[str, str]]) -> str:
    """The stamp for a set of logins: a key derived from every name and password, in a fixed
    order. It only has to change when a login does; it is never the password."""
    text = "\n".join(f"{user}\0{password}" for user, password in sorted(logins))
    return hashlib.pbkdf2_hmac("sha256", text.encode(), b"cave-mqtt-credentials", 10_000).hex()


def _refused(error: nofollow.NotRegularFile) -> CaveError:
    return CaveError(f"{error}. Nothing was changed.")


def _exists(path: Path, top: Path) -> bool:
    """Whether the regular file ``path`` below ``top`` exists, every directory on the way opened
    without following a link. Something that is not a regular file is a ``CaveError``."""
    try:
        directory = nofollow.open_directory(path.parent, top)
    except FileNotFoundError:
        return False
    except nofollow.NotRegularFile as error:
        raise _refused(error) from error
    try:
        info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return False
    finally:
        os.close(directory)
    if not stat.S_ISREG(info.st_mode):
        raise CaveError(f"{path} is not a regular file (a link or something else): not touched")
    return True


def read_text(path: Path, top: Path) -> str | None:
    """The text of the regular file ``path`` below ``top``, read without following a link;
    ``None`` when it does not exist. A file that is not a regular file is a ``CaveError``; one
    that cannot be read is a ``PermissionError``."""
    try:
        return nofollow.read_bytes(path, top).decode("utf-8")
    except FileNotFoundError:
        return None
    except nofollow.NotRegularFile as error:
        raise _refused(error) from error


def replace_file(
    path: Path, top: Path, text: str, mode: int, *, keep_owner: bool = False, make: bool = False
) -> None:
    """Write ``text`` to the regular file ``path`` below ``top`` atomically (``nofollow.replace``):
    every directory on the way opened without following a link, a fresh temporary file set up on
    its open descriptor, then renamed into place. As root with ``keep_owner`` the file keeps the
    owner of the one it replaces (else of its directory), so that the container that owns it can
    still read it. A ``path`` that is not a regular file is a ``CaveError``."""
    try:
        nofollow.replace(
            path,
            top,
            text.encode("utf-8"),
            mode,
            f".{path.name}-",
            keep_owner=keep_owner,
            regular_only=True,
            make=make,
        )
    except nofollow.NotRegularFile as error:
        raise _refused(error) from error


def complete_env(paths: Paths, env: dict[str, str]) -> list[str]:
    """Generate the passwords of ``HOME_VARIABLES`` that ``.env`` lacks, nothing else; ``env`` (the
    command's variables) is updated. Returns the names set.

    Without a ``.env`` nothing is done: ``init`` makes it. As root the file keeps its owner.
    """
    env_file = paths.env_file
    text = read_text(env_file, paths.root)
    if text is None:
        return []
    existing = parse_env(text)
    env.update({name: existing[name] for name in HOME_VARIABLES if existing.get(name)})
    needed = [name for name in missing_names(existing) if name in HOME_VARIABLES]
    if needed:
        added = fresh_values(paths.data, names=needed)
        text = apply_updates(text, added)
        replace_file(env_file, paths.root, text, 0o600, keep_owner=True)
        env.update(added)
    return needed


def broker_file(paths: Paths, logins: list[tuple[str, str]]) -> tuple[bool, bool]:
    """Make the password file accept every login. Returns ``(existed, changed)``.

    Reads the file where it can: every login that it accepts keeps its line, a missing one gets
    a line, a name that is no login of this home goes. Where it cannot be read (the container
    owns it), the stamp says whether it was written for exactly these logins.

    Raises ``CaveError`` when it has to change and cannot.
    """
    passwd = paths.mosquitto_passwd
    wanted = stamp_of(logins)
    existed = _exists(passwd, paths.data)
    kept: dict[str, str] = {}
    if existed:
        try:
            text = read_text(passwd, paths.data) or ""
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
        replace_file(passwd, paths.data, content, 0o600, keep_owner=True)
    except PermissionError as error:
        raise _cannot_write(paths, error) from error
    return existed, True


def _stamp(paths: Paths) -> str:
    try:
        return (read_text(paths.mqtt_stamp, paths.data) or "").strip()
    except (OSError, CaveError):
        return ""


def write_stamp(paths: Paths, logins: list[tuple[str, str]]) -> bool:
    """Record that the password file was written for ``logins``. Returns whether it changed."""
    wanted = stamp_of(logins)
    if _stamp(paths) == wanted:
        return False
    replace_file(paths.mqtt_stamp, paths.data, wanted + "\n", 0o600, keep_owner=True, make=True)
    return True


def _cannot_write(paths: Paths, error: OSError) -> CaveError:
    passwd = paths.mosquitto_passwd
    return CaveError(
        f"the broker's password file {passwd} does not hold every login of .env, and cannot be "
        f"replaced: {error.strerror}. The broker's container owns it. "
        "`sudo ./cave update` writes it as root; or "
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
    result = broker_file(paths, logins)
    write_stamp(paths, logins)
    return result


def ensure(paths: Paths, env: dict[str, str]) -> list[str]:
    """Complete ``.env`` and the password file; return what changed, in words (empty: nothing).

    ``env`` is the command's variables, updated with what was generated. Without a ``.env``
    nothing is done: ``init`` makes it.
    """
    if not _exists(paths.env_file, paths.root):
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
