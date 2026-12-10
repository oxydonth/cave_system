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
    restart before. A service without exactly one running container of its own is restarted.

Conservative whenever it cannot be sure:

- a service that depends on a restarted one (``depends_on``, in either release) is restarted too,
  and so is every service that mounts a state entry (``_server.state_entries``) that a restarted
  one mounts, so that no running service writes into what the snapshot copies;
- a service added or removed, a ``compose.override.yaml`` that is a link into the checkout whose
  target the release changes (the export would have read the old one), a state directory inside
  the checkout (``./data`` of a development checkout: its mounts would read as the checkout's,
  and the snapshot would not know them), or anything that cannot be found out: the whole stack,
  as every switch did before.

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
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..context import Context
from . import _server

CHECKOUT = "<checkout>"
"""The project's directory in a normalised definition."""
OVERRIDE = "compose.override.yaml"
DOCKER_TIMEOUT = 120.0
ONE_OFF = "com.docker.compose.oneoff"
SERVICE_LABEL = "com.docker.compose.service"
HASH_LABEL = "com.docker.compose.config-hash"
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
def _replace_dir(value: Any, directories: tuple[str, ...]) -> Any:
    """``value`` with every string that is one of ``directories`` or below it written from
    ``CHECKOUT``."""
    if isinstance(value, dict):
        return {key: _replace_dir(item, directories) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_dir(item, directories) for item in value]
    if isinstance(value, str):
        for directory in directories:
            if value == directory or value.startswith(directory + "/"):
                return CHECKOUT + value[len(directory) :]
    return value


def _spellings(directory: Path) -> tuple[str, ...]:
    """The ways Compose may write ``directory``, longest first."""
    names = {str(directory), os.path.realpath(directory)}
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
    found = set()
    for text in _strings(definition):
        for directory in _spellings(data):
            if text == directory:
                found.add("")
            elif text.startswith(directory + "/"):
                found.add(os.path.normpath(text[len(directory) + 1 :]))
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
    rest_before = {k: v for k, v in before.items() if k != "services"}
    rest_after = {k: v for k, v in after.items() if k != "services"}
    if rest_before != rest_after:
        return f"the release changes the stack's {_first_difference(rest_before, rest_after)}"
    target = override_target(ctx)
    if target is not None and changed_paths(ctx, *commits, [target]):
        return f"the release changes {target}, which {OVERRIDE} links to"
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
    entries: set[str] = set()
    for name in ordered:
        entries |= mounts[name]
    return Plan(services, ordered, reasons, tuple(sorted(entries)))


def _running(ctx: Context) -> dict[str, dict[str, Any]]:
    """The running container of each service of the home's project: its image and the hash of
    its definition. A service with none, or with more than one, is missing."""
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
        if not (container.get("State") or {}).get("Running"):
            continue
        service = labels.get(SERVICE_LABEL)
        if service:
            found.setdefault(str(service), []).append(
                {"image": container.get("Image"), "hash": labels.get(HASH_LABEL)}
            )
    return {name: items[0] for name, items in found.items() if len(items) == 1}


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


def _image_id(ctx: Context, reference: str) -> str | None:
    result = ctx.docker(
        "image", "inspect", "--format", "{{.Id}}", reference, timeout=DOCKER_TIMEOUT
    )
    return (result.stdout.strip() or None) if result.ok else None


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
        if data_in_checkout(ctx):
            return whole(services, "the state directory is inside the checkout")
        after = configuration(release_ctx, release_dir)
        compared = _compare(ctx, before, after, (installed, release))
        if isinstance(compared, str):
            return whole(services, compared)
        running = _running(ctx)
        hashes = _hashes(ctx)
        for name in services:
            container = running.get(name)
            if container is None:
                compared.mark(name, "it has no running container of its own")
                continue
            if not container.get("hash") or container.get("hash") != hashes.get(name):
                compared.mark(
                    name,
                    "its container was made from another definition than the checkout's (.env "
                    "or compose.override.yaml changed since it started)",
                )
                continue
            reference = after["services"][name].get("image")
            wanted = _image_id(release_ctx, str(reference)) if reference else None
            if wanted is None or wanted != container.get("image"):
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
        if data_in_checkout(ctx):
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
    except Exception:  # the release file is written without it
        return None


def _tail(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines()[-3:]]
    return " / ".join(line for line in lines if line) or "no output"
