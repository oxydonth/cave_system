"""What a switch from the checked-out release to another one has to restart (work package 47).

A service runs its image, its definition as Compose resolves it from ``compose.yaml``,
``compose.override.yaml`` and ``.env``, and the files of the checkout that are bind-mounted into
it (concept section 4.2). A switch changes the checkout and nothing else: the state in
``CAVE_DATA`` is changed only by the services that run. So a service for which the switch changes
none of these runs exactly the same whether it is recreated or not, and keeps running.

``plan`` compares, by content, for every service of the active profiles:

``definition``
    ``docker compose config --format json`` of the checkout against the same for the exported
    release (under a project name of its own, as the update's checks), with the directory of
    each written as ``<checkout>`` and the names Compose derives from the project's name left
    out. Nothing else of the two may differ (networks, volumes, ...): else the whole stack.
``files``
    Every path below the project's directory that its definition names (its bind mounts, and
    anything else): Git's entry for it, mode, type and object id, in the installed commit
    against the release's. A file Git does not track there is the same before and after: a
    checkout leaves it alone. Git's object ids are hashes of the content; a file name in a diff
    decides nothing.
``image``
    The image its running container was created from against the image the release's reference
    names after the pull: a tag moved by its publisher is a change.
``container``
    Compose's hash of the definition, which Compose writes on a container when it creates it,
    against ``docker compose config --hash`` of the checkout now: a ``.env`` or
    ``compose.override.yaml`` edited since the last start is a change, as it was for the full
    restart before.

Paths are compared as the kernel reads them: ``CAVE_DATA=/var/lib/cave/`` makes Compose write
``/var/lib/cave//homeassistant``, which is ``/var/lib/cave/homeassistant``, and a path through a
link is its target's. Both sides are normalised (``os.path.normpath``, and for the state
directory ``os.path.realpath`` too) before they are compared.

Conservative whenever it cannot be sure:

- a service that depends on a restarted one (``depends_on``, in either release) is restarted too,
  and so is every service that mounts a state entry (``_server.state_entries``) that a restarted
  one mounts, so that no running service writes into what the snapshot copies;
- the whole stack, as every switch did before, when: ``CAVE_UPDATE_RESTART`` in ``.env`` is set
  (``all``, or any value but empty); a service is added or removed; anything outside
  ``services`` differs; the stack uses what the comparison does not follow (top-level
  ``configs`` or ``secrets``, ``volumes_from``, ``network_mode``, ``ipc`` or ``pid`` of another
  service or container, a named volume of more than one service, a project ``name:`` that the
  release changes in ``compose.yaml``, a path a service names that is, or lies in or below, a
  symbolic link or submodule in Git); a ``compose.override.yaml`` that is a link into the
  checkout whose target the release changes (the export would have read the old one); a state
  directory inside the checkout (``./data`` of a development checkout: its mounts would read as
  the checkout's, and the snapshot would not know them); a service without exactly one container
  of its own that runs and carries Compose's hash label; an image that cannot be inspected; a
  service to restart that mounts a path that is neither in the checkout nor a state entry or a
  record of the commands (``_server.NOT_STATE``) that exists, or whose restart would leave the
  snapshot nothing to copy; or anything else that cannot be found out. A read-only bind mount
  of a host path that is apart from the checkout and the state directory (neither in, nor at,
  nor above either, its links followed), such as ``/run/dbus`` of ``compose.bluetooth.yaml``,
  does not count: no snapshot holds it, of some services or of the whole stack, and the
  service cannot write into it.

The snapshot then copies the state entries that the restarted services mount; with the whole
stack, every state entry as before; with nothing to restart, none is taken (``update``).

``forecast`` answers the same question for the release file (concept section 4.6) before
anything is pulled: from the release's ``compose.yaml`` in Git, without the image and the
container, which only the install can look at. It may name fewer services than the install
restarts (a tag moved by its publisher, a ``.env`` edited since the last start), never more.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..context import Context
from . import _server

CHECKOUT = "<checkout>"
"""The project's directory in a normalised definition."""
CHECKOUT_DATA = "CAVE_DATA"
"""How a path of the state directory is shown in a reason."""
OVERRIDE = "compose.override.yaml"
DOCKER_TIMEOUT = 120.0
ONE_OFF = "com.docker.compose.oneoff"
SERVICE_LABEL = "com.docker.compose.service"
HASH_LABEL = "com.docker.compose.config-hash"
RESTART_KEY = "CAVE_UPDATE_RESTART"
"""The ``.env`` key that makes every update restart the whole stack (``all``); empty, or not set,
restarts only what the release changes (concept section 4.2)."""
LINK_MODES = ("120000", "160000")
"""Git's modes of a symbolic link and a submodule: what they point to is not in the entry."""
RELEASE_PROJECT = "cave-update"
"""The project of a release's Compose files outside the checkout, as for the update's checks
(``update.UPDATE_PROJECT``): never the home's. ``config`` reads and creates nothing anyway."""


class Unknown(Exception):
    """Something that ``plan`` or ``forecast`` needs could not be found out."""


@dataclass(frozen=True)
class Plan:
    """The services of the active profiles, which of them the switch restarts and why, and the
    state entries the snapshot copies (``None``: all of them, as for the whole stack)."""

    services: tuple[str, ...]
    restart: tuple[str, ...]
    reasons: dict[str, str] = field(default_factory=dict)
    entries: tuple[str, ...] | None = None

    @property
    def whole(self) -> bool:
        """The whole stack is stopped, snapshotted and started, as before work package 47."""
        return self.entries is None

    def describe(self) -> str:
        """What is restarted and why, for the output and the journal."""
        if self.reasons.get("*"):
            return f"the whole stack, because {self.reasons['*']}."
        said = []
        for name in self.services:
            if name in self.restart:
                said.append(f"{name}, because {self.reasons.get(name, 'it changes')}")
            else:
                said.append(f"not {name}, which runs nothing the release changes")
        return "; ".join(said) + "."


def whole(services: Iterable[str], reason: str) -> Plan:
    names = tuple(services)
    return Plan(names, names, {"*": reason}, None)


def data_in_checkout(ctx: Context) -> bool:
    """Whether ``CAVE_DATA`` is the checkout or below it, as in a development checkout."""
    data = Path(os.path.realpath(ctx.paths.data))
    root = Path(os.path.realpath(ctx.paths.root))
    return data == root or root in data.parents


# ------------------------------------------------------------------------------- definitions
def _normal(text: str) -> str:
    """An absolute path as the kernel reads it, by its letters: ``//``, ``/./`` and ``..`` and a
    trailing ``/`` taken out (``/var/lib//cave/`` is ``/var/lib/cave``)."""
    path = os.path.normpath(text)
    return "/" + path.lstrip("/") if path.startswith("//") else path


def _below(text: str, directories: tuple[str, ...], resolve: bool = False) -> str | None:
    """Where the path ``text`` is relative to the first of ``directories`` (normalised) that it is
    or lies below: ``""`` for the directory itself; ``None`` when it is none of them or no
    absolute path. With ``resolve``, also as ``os.path.realpath`` reads it."""
    if not text.startswith("/"):
        return None
    candidates = [_normal(text)]
    if resolve:
        candidates.append(os.path.realpath(text))
    for candidate in candidates:
        for directory in directories:
            if candidate == directory:
                return ""
            if candidate.startswith(directory.rstrip("/") + "/"):
                return candidate[len(directory.rstrip("/")) + 1 :]
    return None


def _replace_dir(value: Any, directories: tuple[str, ...]) -> Any:
    """``value`` with every string that is one of ``directories`` or below it written from
    ``CHECKOUT``."""
    if isinstance(value, dict):
        return {key: _replace_dir(item, directories) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_dir(item, directories) for item in value]
    if isinstance(value, str):
        relative = _below(value, directories)
        if relative is not None:
            return CHECKOUT + ("/" + relative if relative else "")
    return value


def _spellings(directory: Path) -> tuple[str, ...]:
    """The ways ``directory`` may be written, normalised, longest first: as given and with its
    links resolved."""
    names = {_normal(str(directory)), os.path.realpath(directory)}
    return tuple(sorted(names, key=len, reverse=True))


def _without_derived_names(config: dict[str, Any]) -> None:
    """Leave out the project's name and the names Compose derives from it for networks and
    volumes (``<project>_<key>``), which differ between the home's project and the release's."""
    project = str(config.pop("name", "") or "")
    for section in ("networks", "volumes"):
        entries = config.get(section)
        if not isinstance(entries, dict):
            continue
        for key, entry in entries.items():
            if isinstance(entry, dict) and entry.get("name") == f"{project}_{key}":
                del entry["name"]


def configuration(ctx: Context, directory: Path) -> dict[str, Any]:
    """``docker compose config --format json`` for ``ctx``'s Compose files, normalised: the
    project's directory ``directory`` written as ``CHECKOUT``, the project's name and the names
    derived from it left out."""
    result = ctx.compose("config", "--format", "json", timeout=DOCKER_TIMEOUT)
    if not result.ok:
        raise Unknown(f"`docker compose config` failed: {_tail(result.output)}")
    try:
        loaded = json.loads(result.stdout)
    except ValueError:
        raise Unknown("`docker compose config` printed no JSON") from None
    if not isinstance(loaded, dict) or not isinstance(loaded.get("services"), dict):
        raise Unknown("`docker compose config` printed no services")
    normalised = _replace_dir(loaded, _spellings(directory))
    if not isinstance(normalised, dict):
        raise Unknown("`docker compose config` printed no object")
    _without_derived_names(normalised)
    return normalised


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def checkout_paths(definition: Any) -> set[str]:
    """The paths of the checkout, relative to its root (``""`` for the root itself), that a
    normalised definition names."""
    found = set()
    for text in _strings(definition):
        if text == CHECKOUT:
            found.add("")
        elif text.startswith(CHECKOUT + "/"):
            path = os.path.normpath(text[len(CHECKOUT) + 1 :])
            found.add("" if path == "." else path)
    return found


def state_paths(definition: Any, data: Path) -> set[str]:
    """The paths of ``CAVE_DATA``, relative to it (``""`` for all of it), that a definition
    names: its bind mounts of the state."""
    directories = _spellings(data)
    found = set()
    for text in _strings(definition):
        relative = _below(text, directories, resolve=True)
        if relative is not None:
            found.add(relative)
    return found


def _a_record(path: str) -> bool:
    """Whether a path of ``CAVE_DATA`` is one of the commands' records or lies in one
    (``_server.NOT_STATE``): no snapshot holds them, and no switch needs them in one."""
    parts = path.split("/")
    return len(parts) >= 2 and parts[0] == ".cave" and parts[1] in _server.NOT_STATE


def _apart(source: str, directories: tuple[str, ...]) -> bool:
    """Whether the absolute path ``source`` is none of ``directories``, lies below none of them
    and contains none of them, as written (normalised) and with its links resolved."""
    if not source.startswith("/"):
        return False
    for candidate in (_normal(source), os.path.realpath(source)):
        above = candidate.rstrip("/") + "/"
        for directory in directories:
            if (
                candidate == directory
                or candidate.startswith(directory.rstrip("/") + "/")
                or directory.startswith(above)
            ):
                return False
    return True


def read_only_from_outside(volume: Any, data: Path, checkout: Path) -> bool:
    """Whether ``volume`` is a read-only bind mount of a host path that neither lies in, nor is,
    nor contains the checkout or ``CAVE_DATA`` (``/run/dbus`` of ``compose.bluetooth.yaml``).
    No snapshot holds such a path, of some services or of the whole stack, and the service
    cannot write into it, so it does not decide what the snapshot copies. A link is followed."""
    if not isinstance(volume, dict) or volume.get("type") != "bind":
        return False
    if volume.get("read_only") is not True:
        return False
    source = str(volume.get("source", ""))
    if source == CHECKOUT or source.startswith(CHECKOUT + "/"):
        return False
    return _apart(source, _spellings(data) + _spellings(checkout))


def unaccounted(definition: Any, data: Path, present: Iterable[str], checkout: Path) -> list[str]:
    """What a service's definition mounts or names that a snapshot of its state entries would
    not account for: a path of ``CAVE_DATA`` that is no state entry that exists (nor lies at,
    below or above one) and no record of the commands, and the source of a bind mount that is
    neither in the checkout nor in ``CAVE_DATA``, unless it is read-only and apart from both
    (``read_only_from_outside``); also a mount of a kind other than a bind, a named volume or a
    tmpfs. ``checkout`` is the home's checkout."""
    listed = list(present)
    found = [
        f"{CHECKOUT_DATA}/{path}" if path else CHECKOUT_DATA
        for path in sorted(state_paths(definition, data))
        if not entries_of([path], listed) and not _a_record(path)
    ]
    volumes = definition.get("volumes") if isinstance(definition, dict) else None
    directories = _spellings(data)
    for volume in volumes if isinstance(volumes, list) else []:
        kind = volume.get("type") if isinstance(volume, dict) else None
        if kind in ("volume", "tmpfs"):
            continue
        source = str(volume.get("source", "")) if isinstance(volume, dict) else str(volume)
        in_checkout = source == CHECKOUT or source.startswith(CHECKOUT + "/")
        if kind != "bind":
            found.append(f"{source} ({kind or 'a mount of no known kind'})")
        elif in_checkout or read_only_from_outside(volume, data, checkout):
            continue
        elif _below(source, directories, resolve=True) is None:
            found.append(source)
    return found


def entries_of(paths: Iterable[str], entries: Iterable[str]) -> set[str]:
    """The state entries that the paths of ``CAVE_DATA`` overlap: an entry at, below or above
    one of them."""
    listed = list(entries)
    found = set()
    for path in paths:
        for entry in listed:
            if path in ("", entry) or path.startswith(entry + "/") or entry.startswith(path + "/"):
                found.add(entry)
    return found


def depends_on(definition: Any) -> set[str]:
    raw = definition.get("depends_on") if isinstance(definition, dict) else None
    if isinstance(raw, dict | list):
        return {str(name) for name in raw}
    return set()


def _first_difference(before: Any, after: Any) -> str:
    """The first key of two definitions that differs, for the reason."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return "its definition"
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            return str(key)
    return "its definition"


# ----------------------------------------------------------------------------------- Git
def git_entries(ctx: Context, commit: str, paths: Iterable[str]) -> dict[str, str]:
    """Git's entry (``mode type object``) for each path in ``commit``; a path that ``commit``
    does not have is missing from the answer. The root is its tree."""
    wanted = sorted(set(paths))
    found: dict[str, str] = {}
    if "" in wanted:
        tree = _server.git(ctx, "rev-parse", "--verify", f"{commit}^{{tree}}")
        if not tree.ok:
            raise Unknown(f"the tree of {commit} could not be read: {_tail(tree.output)}")
        found[""] = f"040000 tree {tree.stdout.strip()}"
        wanted.remove("")
    if not wanted:
        return found
    listed = _server.git(ctx, "ls-tree", "-z", "--full-tree", commit, "--", *wanted)
    if not listed.ok:
        raise Unknown(f"`git ls-tree {commit}` failed: {_tail(listed.output)}")
    for record in listed.stdout.split("\0"):
        if "\t" in record:
            entry, path = record.split("\t", 1)
            found[path] = entry
    return found


def changed_paths(ctx: Context, before: str, after: str, paths: Iterable[str]) -> list[str]:
    """The paths whose content differs between the two commits, by Git's object ids."""
    wanted = set(paths)
    if not wanted:
        return []
    old, new = git_entries(ctx, before, wanted), git_entries(ctx, after, wanted)
    return sorted(path for path in wanted if old.get(path) != new.get(path))


def links(ctx: Context, commit: str) -> set[str]:
    """The paths that are symbolic links or submodules in ``commit``: Git's entry for them does
    not change when what they point to does."""
    listed = _server.git(ctx, "ls-tree", "-r", "-z", "--full-tree", commit)
    if not listed.ok:
        raise Unknown(f"`git ls-tree -r {commit}` failed: {_tail(listed.output)}")
    found = set()
    for record in listed.stdout.split("\0"):
        if "\t" in record:
            entry, path = record.split("\t", 1)
            if entry.split(" ", 1)[0] in LINK_MODES:
                found.add(path)
    return found


def _overlaps(path: str, other: str) -> bool:
    """Whether two paths of the checkout are the same, or one lies below the other."""
    return (
        path in ("", other)
        or other == ""
        or other.startswith(path + "/")
        or (path.startswith(other + "/"))
    )


def project_names(ctx: Context, commit: str) -> list[str]:
    """The top-level ``name:`` lines of ``compose.yaml`` in ``commit``: the project's name, which
    the comparison of the definitions leaves out."""
    shown = _server.git(ctx, "show", f"{commit}:compose.yaml")
    if not shown.ok:
        raise Unknown(f"compose.yaml of {commit} could not be read: {_tail(shown.output)}")
    return [line.rstrip() for line in shown.stdout.splitlines() if re.match(r"name\s*:", line)]


def _unfollowed(config: dict[str, Any]) -> str | None:
    """What the comparison does not follow in a normalised configuration, as the reason for the
    whole stack; ``None`` when there is nothing of the kind."""
    for section in ("configs", "secrets"):
        if config.get(section):
            return f"the stack uses top-level {section}, whose files are not compared"
    users: dict[str, set[str]] = {}
    for name, definition in config["services"].items():
        if not isinstance(definition, dict):
            return f"the definition of {name} is no mapping"
        if definition.get("volumes_from"):
            return f"{name} uses volumes_from"
        for key in ("network_mode", "ipc", "pid"):
            value = str(definition.get(key) or "")
            if value.startswith(("service:", "container:")):
                return f"{name} has {key} {value}"
        volumes = definition.get("volumes")
        for volume in volumes if isinstance(volumes, list) else []:
            if isinstance(volume, dict) and volume.get("type") == "volume" and volume.get("source"):
                users.setdefault(str(volume["source"]), set()).add(str(name))
    for volume, names in sorted(users.items()):
        if len(names) > 1:
            return f"{', '.join(sorted(names))} share the named volume {volume}"
    return None


def override_target(ctx: Context) -> str | None:
    """The path, relative to the checkout, of the file that ``compose.override.yaml`` links to
    inside the checkout (``compose.bluetooth.yaml``, docs/install.md), or ``None`` when it is no
    such link: then the switch does not change it."""
    override = ctx.paths.root / OVERRIDE
    if not override.is_symlink():
        return None
    target = Path(os.path.realpath(override))
    root = Path(os.path.realpath(ctx.paths.root))
    try:
        return str(target.relative_to(root))
    except ValueError:
        return None


# ---------------------------------------------------------------------------- the decision
@dataclass
class _Comparison:
    """The two sides, and what was found to differ per service."""

    before: dict[str, Any]
    after: dict[str, Any]
    reasons: dict[str, str] = field(default_factory=dict)

    def services(self) -> tuple[str, ...]:
        return tuple(self.before["services"])

    def mark(self, name: str, reason: str) -> None:
        self.reasons.setdefault(name, reason)


def _compare(
    ctx: Context, before: dict[str, Any], after: dict[str, Any], commits: tuple[str, str]
) -> _Comparison | str:
    """Compare definitions and files; the reason for the whole stack instead, as a string."""
    old_services, new_services = before["services"], after["services"]
    if set(old_services) != set(new_services):
        added = sorted(set(new_services) - set(old_services))
        removed = sorted(set(old_services) - set(new_services))
        words = []
        if added:
            words.append(f"adds {', '.join(added)}")
        if removed:
            words.append(f"removes {', '.join(removed)}")
        return "the release " + " and ".join(words)
    for config in (before, after):
        unfollowed = _unfollowed(config)
        if unfollowed is not None:
            return unfollowed
    rest_before = {k: v for k, v in before.items() if k != "services"}
    rest_after = {k: v for k, v in after.items() if k != "services"}
    if rest_before != rest_after:
        return f"the release changes the stack's {_first_difference(rest_before, rest_after)}"
    if project_names(ctx, commits[0]) != project_names(ctx, commits[1]):
        return "the release changes the project's name in compose.yaml"
    target = override_target(ctx)
    if target is not None and changed_paths(ctx, *commits, [target]):
        return f"the release changes {target}, which {OVERRIDE} links to"
    named = set()
    for name in old_services:
        named |= checkout_paths(old_services[name]) | checkout_paths(new_services[name])
    linked = links(ctx, commits[0]) | links(ctx, commits[1])
    for link in sorted(linked):
        if any(_overlaps(path, link) for path in named):
            return f"{link} is a symbolic link or submodule in Git, which a service reads through"
    comparison = _Comparison(before, after)
    for name in comparison.services():
        old, new = old_services[name], new_services[name]
        if old != new:
            comparison.mark(name, f"its Compose definition changes ({_first_difference(old, new)})")
            continue
        changed = changed_paths(ctx, *commits, checkout_paths(old))
        if changed:
            shown = ", ".join(path or "the whole checkout" for path in changed[:3])
            more = f" and {len(changed) - 3} more" if len(changed) > 3 else ""
            comparison.mark(name, f"the release changes what it reads: {shown}{more}")
    return comparison


def _close(ctx: Context, comparison: _Comparison) -> Plan:
    """Add what depends on a restarted service or shares a state entry with one; the plan."""
    services = comparison.services()
    old, new = comparison.before["services"], comparison.after["services"]
    present = _server.state_entries(ctx.paths.data)
    data = ctx.paths.data
    mounts = {
        name: entries_of(state_paths(old[name], data) | state_paths(new[name], data), present)
        for name in services
    }
    restart = set(comparison.reasons)
    while True:
        grown = set(restart)
        for name in services:
            if name in grown:
                continue
            needs = (depends_on(old[name]) | depends_on(new[name])) & grown
            if needs:
                comparison.mark(name, f"it depends on {', '.join(sorted(needs))}")
                grown.add(name)
                continue
            shared = sorted(other for other in grown if mounts[name] & mounts[other])
            if shared:
                comparison.mark(name, f"it shares state with {', '.join(shared)}")
                grown.add(name)
        if grown == restart:
            break
        restart = grown
    ordered = tuple(name for name in services if name in restart)
    reasons = {name: comparison.reasons[name] for name in ordered}
    if len(ordered) == len(services):
        return Plan(services, ordered, reasons, None)
    if not ordered:
        return Plan(services, (), {}, ())
    # Some services: the snapshot copies their state entries alone, so each of them must mount
    # nothing that it would not account for.
    for name in ordered:
        root = ctx.paths.root
        loose = unaccounted(old[name], data, present, root) + unaccounted(
            new[name], data, present, root
        )
        if loose:
            return whole(
                services,
                f"{name} mounts {loose[0]}, which is neither in the checkout nor a state entry "
                "that a snapshot of it would hold",
            )
    entries: set[str] = set()
    for name in ordered:
        entries |= mounts[name]
    if not entries:
        return whole(services, f"{', '.join(ordered)} mount no state entry a snapshot could hold")
    return Plan(services, ordered, reasons, tuple(sorted(entries)))


def _running(ctx: Context) -> dict[str, list[dict[str, Any]]]:
    """The containers of each service of the home's project, but one-off ones: whether each
    runs, its image and the hash of its definition (``None`` without Compose's label)."""
    listed = ctx.compose("ps", "--all", "--format", "json", timeout=DOCKER_TIMEOUT)
    if not listed.ok:
        raise Unknown(f"`docker compose ps` failed: {_tail(listed.output)}")
    ids = []
    for line in listed.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            raise Unknown("`docker compose ps` printed no JSON") from None
        for one in item if isinstance(item, list) else [item]:
            if isinstance(one, dict) and one.get("ID"):
                ids.append(str(one["ID"]))
    if not ids:
        return {}
    inspected = ctx.docker("inspect", *ids, timeout=DOCKER_TIMEOUT)
    if not inspected.ok:
        raise Unknown(f"`docker inspect` failed: {_tail(inspected.output)}")
    try:
        containers = json.loads(inspected.stdout)
    except ValueError:
        raise Unknown("`docker inspect` printed no JSON") from None
    found: dict[str, list[dict[str, Any]]] = {}
    for container in containers if isinstance(containers, list) else []:
        labels = (container.get("Config") or {}).get("Labels") or {}
        if str(labels.get(ONE_OFF, "")).lower() == "true":
            continue
        service = labels.get(SERVICE_LABEL)
        if service:
            found.setdefault(str(service), []).append(
                {
                    "running": bool((container.get("State") or {}).get("Running")),
                    "image": container.get("Image"),
                    "hash": labels.get(HASH_LABEL) or None,
                }
            )
    return found


def _container(name: str, containers: list[dict[str, Any]]) -> dict[str, Any]:
    """The one container of service ``name`` as Compose made it, running; ``Unknown`` for
    anything else: the stack is not as an update expects it, so it does not guess."""
    if len(containers) != 1:
        raise Unknown(f"{name} has {len(containers)} containers, not one")
    container = containers[0]
    if not container["running"]:
        raise Unknown(f"the container of {name} does not run")
    if not container["hash"]:
        raise Unknown(f"the container of {name} has no label {HASH_LABEL}")
    return container


def _hashes(ctx: Context) -> dict[str, str]:
    """``docker compose config --hash '*'`` of the checkout: a service and its hash per line."""
    result = ctx.compose("config", "--hash", "*", timeout=DOCKER_TIMEOUT)
    if not result.ok:
        raise Unknown(f"`docker compose config --hash` failed: {_tail(result.output)}")
    found = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            found[parts[0]] = parts[1]
    return found


def _image_id(ctx: Context, reference: str) -> str:
    """The id of the image ``reference`` names now; ``Unknown`` when Docker cannot say."""
    result = ctx.docker(
        "image", "inspect", "--format", "{{.Id}}", reference, timeout=DOCKER_TIMEOUT
    )
    found = result.stdout.strip() if result.ok else ""
    if not found:
        raise Unknown(f"the image {reference} could not be inspected: {_tail(result.output)}")
    return found


def images_here(release_ctx: Context, release_dir: Path) -> bool:
    """Whether every image that the release in ``release_dir`` names is on this server."""
    try:
        services = configuration(release_ctx, release_dir)["services"].values()
        for service in services:
            _image_id(release_ctx, str(service["image"]))
    except (Unknown, KeyError, TypeError):
        return False
    return True


def forced(ctx: Context) -> str | None:
    """Why ``.env`` makes every update restart the whole stack (``RESTART_KEY``), or ``None``."""
    value = ctx.env.get(RESTART_KEY, "").strip()
    if not value:
        return None
    if value == "all":
        return f"{RESTART_KEY}=all in .env"
    return f"{RESTART_KEY}={value} in .env, which is not `all` but not empty either"


def plan(
    ctx: Context, release_ctx: Context, release_dir: Path, installed: str, release: str
) -> Plan:
    """What switching from the checked-out commit ``installed`` to ``release`` restarts, with the
    release exported to ``release_dir`` and its images pulled (``release_ctx`` runs Compose with
    its files). Never raises: what cannot be found out restarts the whole stack."""
    services: tuple[str, ...] = ()
    try:
        before = configuration(ctx, ctx.paths.root)
        services = tuple(before["services"])
        if not services:
            return whole(services, "the checkout's Compose file names no service")
        reason = forced(ctx)
        if reason is not None:
            return whole(services, reason)
        if data_in_checkout(ctx):
            return whole(services, "the state directory is inside the checkout")
        after = configuration(release_ctx, release_dir)
        compared = _compare(ctx, before, after, (installed, release))
        if isinstance(compared, str):
            return whole(services, compared)
        running = _running(ctx)
        hashes = _hashes(ctx)
        for name in services:
            container = _container(name, running.get(name, []))
            if name not in hashes:
                raise Unknown(f"`docker compose config --hash` names no {name}")
            if container["hash"] != hashes[name]:
                compared.mark(
                    name,
                    "its container was made from another definition than the checkout's (.env "
                    "or compose.override.yaml changed since it started)",
                )
                continue
            reference = after["services"][name].get("image")
            if not reference:
                raise Unknown(f"the release names no image for {name}")
            if _image_id(release_ctx, str(reference)) != container.get("image"):
                compared.mark(name, f"its image {reference} is not the one it runs")
        return _close(ctx, compared)
    except Unknown as error:
        return whole(services, f"what the release changes could not be found out: {error}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return whole(
            services,
            f"what the release changes could not be found out: {type(error).__name__}: {error}",
        )


def forecast(ctx: Context, installed: str, release: str) -> list[str] | None:
    """The services that installing ``release`` over the checked-out ``installed`` restarts, as
    far as the release's files in Git tell (module docstring); ``None`` when that cannot be found
    out. Runs Compose only for ``config``, which reads and changes nothing."""
    try:
        before = configuration(ctx, ctx.paths.root)
        services = tuple(before["services"])
        shown = _server.git(ctx, "show", f"{release}:compose.yaml")
        if not shown.ok or not services:
            return None
        if forced(ctx) is not None or data_in_checkout(ctx):
            return list(services)
        with tempfile.TemporaryDirectory(prefix="cave-forecast-") as folder:
            directory = Path(folder)
            (directory / "compose.yaml").write_text(shown.stdout, encoding="utf-8")
            files = [str(directory / "compose.yaml")]
            override = ctx.paths.root / OVERRIDE
            if override.is_file():
                files.append(str(override))
            release_ctx = dataclasses.replace(
                ctx,
                compose_files=(),
                compose_env={
                    **ctx.compose_env,
                    **ctx.env,
                    "COMPOSE_FILE": os.pathsep.join(files),
                    "COMPOSE_PROJECT_NAME": RELEASE_PROJECT,
                },
            )
            after = configuration(release_ctx, directory)
        compared = _compare(ctx, before, after, (installed, release))
        if isinstance(compared, str):
            return list(services)
        return list(_close(ctx, compared).restart)
    except (Unknown, OSError, ValueError, KeyError, TypeError, AttributeError):
        # The release file is written without it. Nothing broader: the release check's alarm
        # (``update._CheckTooLong``) has to end the check.
        return None


def _tail(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines()[-3:]]
    return " / ".join(line for line in lines if line) or "no output"
