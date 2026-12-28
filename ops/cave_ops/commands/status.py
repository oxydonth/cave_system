"""``cave status``: what is installed, whether it is healthy, how the last update and backup went,
and whether ``heating.yaml``, and ``lamps.yaml``, ``laundry.yaml``, ``cameras.yaml``,
``tv.yaml``, ``household.yaml`` and ``plan.yaml`` in a home with lamps, laundry, cameras, a TV,
a list or calendar, or a floor plan, has
changes that were not applied.

Read-only and without the lock, so it also answers while an update runs, and as the service user
(``sudo -u cave ./cave status``) as well as root. It does not fetch: "newer release" means newer
than the installed one among the releases the last ``update`` fetched. Exit status 0 when the
stack is healthy and no update was interrupted, else 1.

``Last backup`` is the newest archive that is not dated ahead of the server's clock; those that are
(``records.ahead_of_clock``), or that ``cave watch`` saw dated so, are counted apart, as ``cave
watch`` does not count them either.

Three lines are about the update in Home Assistant (concept section 4.6): ``Available`` (what the
release file offers and when it was checked), ``Install button`` (whether the server can take a
request, asked of systemd itself) and ``Last request`` (or a request that waits). None of them
changes the exit status: a button that is not set up leaves the home as healthy as before.

The line ``OS updates`` says whether the server's own operating-system updates are switched on,
when unattended-upgrades last finished a run, and whether a reboot is pending, for which packages
(``_os_updates.py``). It does not change the exit status either: ``cave watch`` alerts when they
are stuck.

With ``CAVE_SILENCE_URL`` set, the line ``Silence alarm`` says whether the alarm of a silent home
is armed, and when the last report was (``silence.py``); never the address, and without a change
of the exit status.

With ``CAVE_OFFSITE_TO`` set, the line ``Offsite`` shows the last confirmed upload of ``cave
offsite``, its size and the last test.

With ``CAVE_FRITZ_HOST`` set, the line ``FRITZ!Box`` appears when an entry of the FRITZ!
integrations in Home Assistant has another address than ``.env``, and names both; it does not
change the exit status. A name and the number it resolves to are the same address.

The line ``Raw packets`` appears when Home Assistant has an entry of an integration that sends raw
network packets and its container, as Compose merges it, has no ``NET_RAW``: such a tracker says
``not_home`` without an error. It does not change the exit status either.

The line ``Host files`` says whether the units of ``scripts/systemd/`` and the scripts of
``scripts/host/`` that ``scripts/provision-host.sh`` installed are the checkout's, and names those
that differ (``_host_files.py``); an update changes the checkout and nothing on the host. It does
not change the exit status either: ``cave watch`` alerts once.
"""

from __future__ import annotations

import argparse
import contextlib
import ipaddress
import json
import socket
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .. import alert, envfile, integrations, nofollow, offsite, retention, silence
from ..context import Context
from ..errors import CaveError
from ..health import DOCKER_TIMEOUT, check_health
from ..lock import held_by
from ..records import ahead_of_clock, stopped
from . import _archives, _places, _releases, _server
from . import _host_files as host_files
from . import _os_updates as os_updates
from . import _update_button as button
from . import _update_state as state
from ._common import require_initialised
from .backup import settings

HELP = "Show the installed release, health, the last update and backup, unapplied heating.yaml"

WIDTH = 13


def _line(ctx: Context, label: str, text: str) -> None:
    ctx.say(f"{label + ':':<{WIDTH}} {text}")


def _git_lines(ctx: Context, *args: str) -> list[str] | None:
    result = _server.git(ctx, *args)
    return result.stdout.split() if result.ok else None


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    healthy = _release(ctx)

    health = check_health(ctx)
    _line(ctx, "Stack", health.describe())
    healthy = healthy and health.healthy

    record = state.load(ctx)
    if record.problem:
        _line(ctx, "Update record", record.problem)
    holder = held_by(ctx.paths.lock_file)
    if holder:
        _line(ctx, "Running now", holder)
    if record.switch is not None and not (holder and "update" in holder):
        healthy = False
        _line(
            ctx,
            "INTERRUPTED",
            f"the update to {record.switch.to_release} did not go through, and the state from "
            "before it is not back. What runs stays until you decide: `sudo ./cave update --back`."
            if record.switch.phase == state.ASKED
            else f"an update from {record.switch.from_label} to {record.switch.to_release} "
            f"({record.switch.phase}, started {record.switch.started}) was interrupted. "
            "`sudo ./cave update --recover` finishes it; it also runs at boot."
            if not record.switch.waits_for
            else f"the update to {record.switch.to_release} did not go through, and "
            f"{', '.join(record.switch.waits_for)} did not start again on "
            f"{record.switch.from_label}. The nightly update tries again, or `sudo ./cave update` "
            "now.",
        )
    restoring = _server.restore_in_progress(ctx)
    if restoring is not None and not (holder and "restore" in holder):
        healthy = False
        _line(
            ctx,
            "INTERRUPTED",
            f"a restore of {restoring} was interrupted; the state may be half restored. Run the "
            "same `sudo ./cave restore` again, restore another archive, or `sudo ./cave restore "
            "--undo`.",
        )
    owed = _server.restore_start_owed(ctx)
    if owed is not None and not (holder and "restore" in holder):
        healthy = False
        _line(
            ctx,
            "NOT STARTED",
            f"{owed} put the state in place but did not start the stack. "
            "`sudo ./cave update --recover` starts it (the boot does too)"
            + (
                "."
                if _server.restore_start_owed_after_undo(ctx)
                else "; `sudo ./cave restore --undo` puts the state from before the restore "
                "back instead."
            ),
        )
    unconfirmed = _server.restore_unconfirmed(ctx)
    if unconfirmed is not None and not (holder and "restore" in holder):
        # Not a failure of its own: the stack's line says whether it is healthy now.
        _line(
            ctx,
            "RESTORED",
            f"the restore of {unconfirmed} started the stack, which was not healthy when the "
            "restore ended. `sudo ./cave restore --undo` puts the state from before the restore "
            "back; once the stack is healthy, the next `cave update` forgets that restore.",
        )
    deliberately = stopped(ctx.paths)
    # The record says what was meant; only a stack of which nothing runs is stopped. Over running
    # containers it is stale (a start without `cave`), and the stack's line says what is wrong.
    if deliberately is not None and health.stopped:
        _line(
            ctx,
            "NOT STARTED",
            f"{deliberately.what} ({deliberately.since}), so the stack was not started: on "
            "purpose, which `cave watch` does not report. `sudo -u cave ./cave up` starts it.",
        )
    if record.last_result:
        last = record.last_result
        _line(ctx, "Last update", f"{last.get('time')}: {last.get('message')}")
    else:
        _line(ctx, "Last update", "none recorded")
    if record.last_check and record.last_check.get("message") != (record.last_result or {}).get(
        "message"
    ):
        _line(
            ctx,
            "Last check",
            f"{record.last_check.get('time')}: {record.last_check.get('message')}",
        )
    step = button.next_step(ctx, _server.git) if record.failed else None
    for tag, failure in sorted(record.failed.items()):
        _line(
            ctx,
            "Failed",
            f"{tag} on {failure.get('time')}; must not be jumped over, so nothing after it is "
            "installed; `sudo ./cave update --force` tries it again"
            if step is not None and tag == step[0].tag
            else f"{tag} on {failure.get('time')}; skipped until a newer release or "
            "`sudo ./cave update --force`",
        )
    _line(
        ctx,
        "Updates",
        "manual only (CAVE_AUTO_UPDATE=0)"
        if button.auto_updates_off(ctx.env)
        else envfile.auto_update_problem(ctx.env) or "nightly, automatic (CAVE_AUTO_UPDATE=1)",
    )

    _button_lines(ctx)

    _line(ctx, "heating.yaml", _heating(ctx))
    for row in integrations.ROWS:
        if row.stay is not None:
            line = _optional(ctx, row.edited(ctx.paths), row.applied(ctx.paths), row.stay)
            if line is not None:
                note = row.note(ctx) if row.note is not None else None
                _line(ctx, row.name, line if note is None else f"{line}; {note}")
    _line(ctx, "Last backup", _last_backup(ctx))
    _backup_places(ctx)
    if offsite.configured(ctx.env):
        # It does not change the exit status: the command and `cave watch` alert.
        _line(ctx, "Offsite", offsite.describe(offsite.read_summary(ctx.paths)))
    alarm = _silence(ctx)
    if alarm is not None:
        _line(ctx, "Silence alarm", alarm)
    box = _fritz(ctx)
    if box is not None:
        _line(ctx, "FRITZ!Box", box)
    raw = _raw_packets(ctx)
    if raw is not None:
        _line(ctx, "Raw packets", raw)
    _line(ctx, "OS updates", _os_updates(ctx))
    files = _host_files(ctx)
    if files is not None:
        _line(ctx, "Host files", files)
    return 0 if healthy else 1


def _silence(ctx: Context) -> str | None:
    """The line about the silence alarm, or ``None`` without it; whatever goes wrong is said
    there and changes nothing else."""
    try:
        return silence.describe(ctx)
    except Exception as error:  # the type only: an exception's text could quote the address
        return f"could not be looked at: {type(error).__name__}"


# The integrations that `cave bootstrap` sets up with CAVE_FRITZ_HOST.
_FRITZ = {"fritz": "FRITZ!Box Tools", "fritzbox": "FRITZ!SmartHome"}
RESOLVED_WITHIN = 2.0


def _host(address: str) -> str:
    """The host alone: ``fritz.box`` of ``fritz.box``, ``http://fritz.box`` or a login's URL."""
    return urlsplit(address if "://" in address else f"//{address}").hostname or address


def _is_number(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _numbers_of(name: str) -> set[str]:
    """The numbers the server's resolver gives for ``name`` within ``RESOLVED_WITHIN``; none when it
    does not answer in time or not at all. In a thread, since a look-up knows no time limit."""
    found: set[str] = set()

    def look_up() -> None:
        with contextlib.suppress(Exception):
            found.update(str(row[4][0]) for row in socket.getaddrinfo(name, None))

    thread = threading.Thread(target=look_up, name="cave-status-name", daemon=True)
    thread.start()
    thread.join(RESOLVED_WITHIN)
    return set(found)


def _same_box(one: str, other: str) -> bool:
    """Whether one of the two is a name and the other a number that the name gives."""
    if _is_number(one) == _is_number(other):
        return False
    name, number = (other, one) if _is_number(one) else (one, other)
    return number in _numbers_of(name)


def _fritz(ctx: Context) -> str | None:
    """The line about an entry of the FRITZ! integrations whose address is not that of ``.env``;
    ``None`` when they agree, also as a name and its number, without an entry or without
    ``CAVE_FRITZ_HOST``. Whatever goes wrong in looking is said there and changes nothing else."""
    if not ctx.env.get("CAVE_FRITZ_HOST"):
        return None
    try:
        wanted = _host(ctx.env["CAVE_FRITZ_HOST"])
        stored = json.loads(nofollow.read_bytes(ctx.paths.config_entries, ctx.paths.data))
        other = [
            (_FRITZ[entry["domain"]], host)
            for entry in stored["data"]["entries"]
            if entry["domain"] in _FRITZ and entry.get("source") != "ignore"
            if (host := _host(str(entry["data"]["host"]))) != wanted
        ]
        other = [(name, host) for name, host in other if not _same_box(host, wanted)]
    except FileNotFoundError:
        return None  # Home Assistant has not run yet
    except Exception as error:  # the type only: an exception's text could quote the entry
        return f"its entries in Home Assistant could not be read: {type(error).__name__}"
    if not other:
        return None
    uses = " and ".join(f"{name} uses {host}" for name, host in other)
    mixed = any(_is_number(host) != _is_number(wanted) for _, host in other)
    hint = " A name and a number can be the same box; the name is better." if mixed else ""
    return (
        f"{uses} in Home Assistant, and .env says CAVE_FRITZ_HOST={wanted}.{hint} Set the "
        "right one there: Settings, Devices & services, the integration, the entry's menu, "
        "Reconfigure"
    )


# The integrations with an entry that send raw packets. Wake on LAN is not among them: its entry
# is a button that pings nothing; only its switch in YAML does.
_RAW = {"ping": "Ping (ICMP)", "nmap_tracker": "Nmap Tracker"}
PING_GROUPS = Path("/proc/sys/net/ipv4/ping_group_range")


def _root_may_ping() -> bool:
    """Whether the kernel lets root's group send pings without ``NET_RAW``. Home Assistant is on the
    host's network, so the host's setting is its container's."""
    try:
        lowest, highest = map(int, PING_GROUPS.read_text(encoding="ascii").split())
    except (OSError, ValueError):
        return False
    return lowest <= 0 <= highest


def _raw_packets(ctx: Context) -> str | None:
    """The line about integrations that need ``NET_RAW`` in a container without it; ``None`` when
    there is none. Whatever goes wrong in looking is said there and changes nothing else."""
    try:
        stored = json.loads(nofollow.read_bytes(ctx.paths.config_entries, ctx.paths.data))
        used = {
            entry["domain"]
            for entry in stored["data"]["entries"]
            if entry.get("source") != "ignore" and not entry.get("disabled_by")
        }
        if _root_may_ping():
            used.discard("ping")
        names = [name for domain, name in _RAW.items() if domain in used]
        if not names:
            return None
        merged = ctx.compose("config", "--format", "json", timeout=DOCKER_TIMEOUT)
        if not merged.ok:
            return "could not be looked at: `docker compose config` failed"
        service = json.loads(merged.stdout)["services"]["homeassistant"]
        if service.get("privileged"):
            return None
        added = service.get("cap_add") or []
    except FileNotFoundError:
        return None  # Home Assistant has not run yet
    except Exception as error:  # the type only: an exception's text could quote the entry
        return f"could not be looked at: {type(error).__name__}"
    if {"NET_RAW", "CAP_NET_RAW", "ALL"} & {str(name).upper() for name in added}:
        return None
    return (
        f"Home Assistant uses {' and '.join(names)}, but its container has no NET_RAW: what it "
        "tracks can show as away although it is there. docs/operations.md, \"The containers' "
        'rights", says how to give it'
    )


def _os_updates(ctx: Context) -> str:
    """The line about the operating system's own updates; whatever goes wrong in looking is said
    there and changes nothing else."""
    try:
        return os_updates.describe(os_updates.look(ctx), ctx.wall())
    except Exception as error:  # a line of the status, never the status itself
        return f"could not be looked at: {error!r}"


def _host_files(ctx: Context) -> str | None:
    """The line about what the provisioning installed, or ``None`` where nothing is compared;
    whatever goes wrong is said there and changes nothing else."""
    try:
        found = host_files.look(ctx)
    except Exception as error:  # a line of the status, never the status itself
        return f"could not be compared: {error!r}"
    return host_files.describe(found) if found.applies else None


def _button_lines(ctx: Context) -> None:
    release = button.read_status_file(ctx.paths, button.RELEASE_FILE)
    if release is None:
        _line(ctx, "Available", "not known: no release file (the release check writes it)")
    else:
        latest, installed = release.get("latest"), release.get("installed")
        offered = (
            f"{latest}, which Install in Home Assistant installs"
            if latest and latest != installed
            else "no newer release"
        )
        _line(ctx, "Available", f"{offered}; checked {release.get('checked') or 'never'}")
    found = button.button_state(ctx)
    wrong = button.directory_problems(ctx.paths) if found.needs_provisioning else []
    _line(ctx, "Install button", found.describe(wrong))
    if button.request_waits(ctx.paths):
        _line(ctx, "Request", "one waits for cave-update-request.path to take it")
    last = button.read_status_file(ctx.paths, button.LAST_REQUEST_FILE)
    if last is not None:
        what = str(last.get("kind") or "a request")
        if last.get("release"):
            what += f" of {last.get('release')}"
        text = f"{last.get('taken')}: {what}, {last.get('outcome')}"
        if last.get("waiting"):
            text += f", waiting for {last.get('waiting')}"
        if last.get("message"):
            text += f". {last.get('message')}"
        _line(ctx, "Last request", text)


def _release(ctx: Context) -> bool:
    described = _server.git(ctx, "describe", "--tags", "--always", "--dirty")
    merged = _git_lines(ctx, "tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
    known = _git_lines(ctx, "tag", "--list", _releases.TAG_PATTERN)
    if not described.ok or merged is None or known is None:
        _line(ctx, "Release", f"unknown: {ctx.paths.root} is not a Git checkout")
        return False
    today = _releases.day(ctx.wall())
    installed = _releases.newest(merged, today)
    newest = _releases.newest(known, today)
    checked_out = described.stdout.strip()
    text = str(installed or "no release")
    if checked_out != text:
        text += f" (checked out: {checked_out})"
    _line(ctx, "Release", text)
    if newest is not None and (installed is None or newest > installed):
        _line(ctx, "Newer", f"{newest} is available and not installed")
    ahead = [version.tag for version in _releases.split_ahead(known, today)[1]]
    if ahead:
        _line(ctx, "Left out", f"{', '.join(ahead)}: dated ahead of the server's clock")
    return True


def _heating(ctx: Context) -> str:
    edited, applied = ctx.paths.heating, ctx.paths.heating_applied
    try:
        edited_bytes = nofollow.read_bytes(edited, ctx.paths.data)
    except FileNotFoundError:
        return f"{edited} is missing"
    except OSError as error:
        return f"cannot read {edited}: {error}"
    try:
        applied_bytes = nofollow.read_bytes(applied, ctx.paths.data)
    except FileNotFoundError:
        return "never applied: run `./cave apply`"
    except OSError as error:
        return f"cannot read {applied}: {error}"
    if edited_bytes == applied_bytes:
        return "applied, no changes since"
    return "CHANGED since the last `./cave apply`; the changes are not in effect until it runs"


def _optional(ctx: Context, edited: Path, applied: Path, stay: str) -> str | None:
    """An optional file as ``_heating`` says the heating's; ``None`` without the file and its
    applied copy. ``stay`` says what stays in effect when only the applied copy is left."""
    try:
        edited_bytes: bytes | None = nofollow.read_bytes(edited, ctx.paths.data)
    except FileNotFoundError:
        edited_bytes = None
    except OSError as error:
        return f"cannot read {edited}: {error}"
    try:
        applied_bytes: bytes | None = nofollow.read_bytes(applied, ctx.paths.data)
    except FileNotFoundError:
        applied_bytes = None
    except OSError as error:
        return f"cannot read {applied}: {error}"
    if edited_bytes is None and applied_bytes is None:
        return None
    if applied_bytes is None:
        return "never applied: run `./cave apply`"
    if edited_bytes is None:
        return f"{edited} was removed, but {stay} in effect until `./cave apply` takes them out"
    if edited_bytes == applied_bytes:
        return "applied, no changes since"
    return "CHANGED since the last `./cave apply`; the changes are not in effect until it runs"


def _last_backup(ctx: Context) -> str:
    try:
        directory = settings(ctx).directory
    except CaveError as error:
        return str(error)
    try:
        names = _archives.archives(directory)
    except OSError as error:
        return f"cannot read {directory}: {error.strerror}"
    if not names:
        return f"none in {directory}"
    now = ctx.wall()
    ahead = 0
    seen = alert.load_memory(ctx.paths, now).ahead
    # Oldest first: what is dated ahead of the clock is at the end, and is no backup of today.
    for name in reversed(names):
        newest = Path(directory) / name
        try:
            info = newest.stat()
        except OSError:
            size = ""
            break
        if ahead_of_clock(info.st_mtime, now) or name in seen:
            ahead += 1
            continue
        size = f", {info.st_size / 2**20:.1f} MiB, {_archives.age(now - info.st_mtime)}"
        break
    else:
        return f"none but {ahead} dated ahead of the server's clock in {directory}"
    note = f", {ahead} dated ahead of the server's clock and not counted" if ahead else ""
    return f"{newest}{size}; {len(names)} kept{note}"


def _gib(size: int) -> str:
    return f"{size / 2**30:.1f} GiB" if size >= 2**30 else f"{size / 2**20:.0f} MiB"


def _backup_places(ctx: Context) -> None:
    """The free space of the state's disk and of both places of the backups, and what the last
    ``cave backup`` recorded about them. It does not change the exit status: the backup notifies
    and alerts, and ``cave watch`` alerts on a disk that is short."""
    try:
        wanted = settings(ctx)
    except CaveError:
        return  # said by the line "Last backup"
    record = retention.read_record(ctx.paths) or retention.Record()
    places = [(wanted.directory, retention.DIRECTORY)]
    if wanted.copy_to is not None:
        places.append((wanted.copy_to, retention.COPY))
    free = []
    for path in (ctx.paths.data, *(place for place, _key in places)):
        room = _places.free_and_count(path)[0]
        free.append(f"{_gib(room) if room is not None else 'unknown'} on {path}")
    _line(ctx, "Free space", "; ".join(free))
    for path, key in places:
        place = record.places.get(key)
        said = []
        if key == retention.COPY:
            count = _places.free_and_count(path)[1]
            if _places.denied(path):
                said.append(f"{path}: this user may not read it: run `sudo ./cave status`")
            elif count is None or not _places.is_directory(path):
                said.append(f"{path}: cannot be read (not mounted?)")
            else:
                said.append(f"{path}: {count} archive(s)")
            if _places.is_directory(path) and _places.on_own_disk(
                path, ctx.paths.data, wanted.directory
            ):
                said.append("ON THE SERVER'S OWN DISK: it protects against nothing there")
        if place is not None and place.room:
            said.append(
                f"{place.count} archive(s) left in {path}: the last backup deleted some that "
                "would have been kept, for room"
            )
        if place is not None and place.needed is not None:
            said.append(f"the last backup did not fit in {path}: about {_gib(place.needed)} needed")
        if said:
            _line(ctx, "Second place" if key == retention.COPY else "Backup room", "; ".join(said))
