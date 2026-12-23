"""The server's own operating-system updates (docs/operations.md, "The server's own updates").

``scripts/provision-host.sh`` switches on Debian's unattended-upgrades, which installs the updates
of Debian and of Docker's repository every morning and reboots at 05:00 when one of them needs it.
``cave watch`` alerts when that is stuck, ``cave status`` shows one line about it; both through
``look`` and ``describe`` here.

It applies only where the provisioning sets it up: Debian or Raspberry Pi OS (``ID`` in
``/etc/os-release``) run by systemd. Anywhere else (a development machine, a container) nothing is
asked and nothing is alerted. What is read, all of it readable by the service user, below
``Context.host``:

- ``/usr/bin/unattended-upgrade``: the package is installed;
- ``apt-config shell`` for ``APT::Periodic::Update-Package-Lists`` and
  ``APT::Periodic::Unattended-Upgrade``, unset or ``0`` is off, and ``APT::Periodic::Enable``,
  ``0`` is off;
- ``/var/lib/apt/periodic/upgrade-stamp``, whose time is when unattended-upgrade last finished a
  run without an error. Debian's ``apt.systemd.daily install``, which ``apt-daily-upgrade.service``
  runs every morning, touches it only then, at most once a calendar day. The service's own result
  in systemd says less: the script ends successfully also when unattended-upgrade failed, and when
  it did not run at all because the package is missing;
- ``/var/run/reboot-required`` and ``reboot-required.pkgs``: an installed package asks for a
  reboot. The file's time is when the last such package was installed, so a reboot is pending
  since at least then. The file is on a ``tmpfs`` and gone after a reboot;
- ``/proc/stat``, whose ``btime`` is when the machine booted: an alerted reboot is made when the
  machine booted after the alert, also when a newer update has asked for the next one since.

Nothing here raises for a file that is missing or cannot be read, nor for ``apt-config`` failing:
what could not be read is said, and decides no alert either way.
"""

from __future__ import annotations

import datetime
import math
import shlex
from dataclasses import dataclass
from pathlib import Path

from ..context import Context
from ..records import ahead_of_clock

MAX_AGE = 3 * 24 * 60 * 60
"""How long a reboot may be pending, and how long unattended-upgrades may go without a finished
run, before ``cave watch`` alerts. A run is due every morning and the reboot at the next 05:00:
three days are two misses in a row, not one."""
DISTRIBUTIONS = ("debian", "raspbian")
"""What the provisioning supports (``ID`` of ``/etc/os-release``); Raspberry Pi OS 64-bit says
``debian``."""
OS_RELEASE = "etc/os-release"
SYSTEMD = "run/systemd/system"
INSTALLED = "usr/bin/unattended-upgrade"
STAMP = "var/lib/apt/periodic/upgrade-stamp"
REBOOT = "var/run/reboot-required"
REBOOT_PACKAGES = "var/run/reboot-required.pkgs"
BOOT = "proc/stat"
SETTINGS = (
    ("LISTS", "APT::Periodic::Update-Package-Lists"),
    ("UPGRADE", "APT::Periodic::Unattended-Upgrade"),
)
"""The two switches that must be on: unset or ``0`` is off."""
MASTER = ("ENABLE", "APT::Periodic::Enable")
"""The switch above them, with which ``apt.systemd.daily`` ends at once: only ``0`` is off, unset
is on."""
PROVISION = "sudo /opt/cave/scripts/provision-host.sh"
APT_CONFIG_TIMEOUT = 30.0
SHOWN_PACKAGES = 8
"""At most this many packages are named; the rest are counted."""


@dataclass(frozen=True)
class Found:
    """What ``look`` found. ``applies`` is false where nothing is watched (see the module)."""

    applies: bool
    off: str | None = None
    """Why unattended-upgrades is not switched on, in fixed words; ``None``: it is, or not known."""
    unknown: tuple[str, ...] = ()
    """What could not be read, for the output; none of it is alerted."""
    settings_known: bool = True
    """Whether ``apt-config`` answered (``off`` is then the whole truth)."""
    last_run: float | None = None
    """When unattended-upgrade last finished a run; ``None``: no run recorded."""
    run_known: bool = True
    """Whether the stamp could be read: missing counts as known (no run yet)."""
    reboot_since: float | None = None
    """When a reboot was asked for (the file's time); ``None``: none pending."""
    reboot_known: bool = True
    packages: tuple[str, ...] = ()
    """The packages that asked for the reboot."""
    booted: float | None = None
    """When the machine booted; ``None``: not known."""


def applies(host: Path) -> bool:
    """Debian or Raspberry Pi OS, run by systemd: what the provisioning sets up."""
    try:
        text = (host / OS_RELEASE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    found = ""
    for line in text.splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "ID":
            found = value.strip().strip("\"'").lower()
    try:
        return found in DISTRIBUTIONS and (host / SYSTEMD).is_dir()
    except OSError:
        return False


def _settings(ctx: Context) -> tuple[str | None, bool, str | None]:
    """Whether the settings switch it on: (why not, whether apt-config answered, what went
    wrong)."""
    args = ["apt-config", "shell"]
    for variable, name in (MASTER, *SETTINGS):
        args += [variable, name]
    result = ctx.runner.run(args, timeout=APT_CONFIG_TIMEOUT)
    if not result.ok:
        detail = result.output.strip().splitlines()[-1:] or [f"exit status {result.returncode}"]
        return None, False, f"apt-config could not be asked ({detail[0].strip()})"
    values: dict[str, str] = {}
    try:
        for line in result.stdout.splitlines():
            for word in shlex.split(line):
                variable, _, value = word.partition("=")
                values[variable] = value
    except ValueError:
        return None, False, "apt-config's answer could not be read"
    if values.get(MASTER[0], "").strip() == "0":
        return f"{MASTER[1]} is 0", True, None
    for variable, name in SETTINGS:
        if values.get(variable, "").strip() in ("", "0"):
            return f"{name} is not switched on", True, None
    return None, True, None


def _mtime(path: Path) -> tuple[float | None, bool]:
    """The file's time and whether that is known: a missing file is known to be missing."""
    try:
        return path.stat().st_mtime, True
    except FileNotFoundError:
        return None, True
    except OSError:
        return None, False


def _packages(path: Path) -> tuple[str, ...]:
    try:
        with path.open("rb") as file:
            text = file.read(64 * 1024).decode("utf-8", errors="replace")
    except OSError:
        return ()
    names: list[str] = []
    for line in text.splitlines():
        name = line.strip()
        if name and name.isprintable() and name not in names:
            names.append(name)
    return tuple(names)


def _booted(path: Path) -> float | None:
    try:
        text = path.read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        name, _, value = line.partition(" ")
        if name == "btime":
            try:
                return float(value.strip())
            except ValueError:
                return None
    return None


def look(ctx: Context) -> Found:
    """The state of the operating system's updates on this host (see the module)."""
    host = ctx.host
    if not applies(host):
        return Found(applies=False)
    unknown: list[str] = []
    off: str | None = None
    settings_known = True
    try:
        installed = (host / INSTALLED).exists()
    except OSError:
        installed = True
        unknown.append("whether unattended-upgrades is installed")
    if not installed:
        off = "unattended-upgrades is not installed"
    else:
        off, settings_known, problem = _settings(ctx)
        if problem is not None:
            unknown.append(problem)
    last_run, run_known = _mtime(host / STAMP)
    if not run_known:
        unknown.append(f"/{STAMP} could not be read")
    elif last_run is not None and ahead_of_clock(last_run, ctx.wall()):
        unknown.append(f"/{STAMP} is dated ahead of the clock and not counted")
        last_run = None
    reboot_since, reboot_known = _mtime(host / REBOOT)
    if not reboot_known:
        unknown.append(f"/{REBOOT} could not be read")
    packages = _packages(host / REBOOT_PACKAGES) if reboot_since is not None else ()
    return Found(
        True,
        off,
        tuple(unknown),
        settings_known,
        last_run,
        run_known,
        reboot_since,
        reboot_known,
        packages,
        _booted(host / BOOT),
    )


def when(seconds: float) -> str:
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


def ago(seconds: float) -> str:
    """How long ago, in words: minutes, hours or days."""
    seconds = max(seconds, 0.0)
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 48 * 3600:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} days ago"


def package_list(packages: tuple[str, ...]) -> str:
    shown = ", ".join(packages[:SHOWN_PACKAGES])
    more = len(packages) - SHOWN_PACKAGES
    return f"{shown} and {more} more" if more > 0 else shown


def describe(found: Found, now: float) -> str:
    """One line for ``cave status`` and the watch's output: whether the updates are on, their
    last run, and a pending reboot with its packages."""
    if not found.applies:
        return "not watched here (Debian or Raspberry Pi OS with systemd only)"
    parts: list[str] = []
    if found.off is not None:
        parts.append(f"NOT switched on: {found.off} ({PROVISION} switches them on)")
    elif found.settings_known:
        parts.append("switched on")
    if found.last_run is not None:
        parts.append(f"last run {when(found.last_run)} ({ago(now - found.last_run)})")
    elif found.run_known:
        parts.append("no run recorded yet")
    if found.reboot_since is not None:
        reboot = f"reboot pending since {when(found.reboot_since)}"
        if found.packages:
            reboot += f" for {package_list(found.packages)}"
        parts.append(reboot)
    elif found.reboot_known:
        parts.append("no reboot pending")
    parts += found.unknown
    return "; ".join(parts)


@dataclass(frozen=True)
class Stuck:
    """What ``cave watch`` alerts, in fixed words, or ``None`` for each part."""

    reboot: tuple[str, str] | None
    updates: tuple[str, str] | None


REBOOT_HEADLINE = "a reboot is pending for 3 days"
UPDATES_HEADLINE = "no OS updates for 3 days"
OFF_HEADLINE = "OS updates are not switched on"


def stuck(found: Found, now: float, watching: float | None) -> Stuck:
    """The alerts due, as (headline, text): a reboot pending for more than ``MAX_AGE``, and
    unattended-upgrades switched off or without a finished run for more than ``MAX_AGE``.

    ``watching`` is when the watch began to look at the operating system's updates (``None``: not
    known, because its memory cannot be written): neither is measured from before it, so that a
    server switched on after a long break, or the first release with this watch, hears of it only
    after three days. Without it, the times alone decide, and with no run recorded nothing is
    alerted."""
    if not found.applies:
        return Stuck(None, None)
    days = MAX_AGE // 86400
    reboot: tuple[str, str] | None = None
    if found.reboot_since is not None:
        asked = -math.inf if ahead_of_clock(found.reboot_since, now) else found.reboot_since
        since = asked if watching is None else max(asked, watching)
        if now - since > MAX_AGE:
            reboot = (
                REBOOT_HEADLINE,
                f"An installed update has waited for a reboot for more than {days} days, since "
                f"{when(found.reboot_since)}: the automatic reboot at 05:00 did not happen. "
                "`./cave status` names the packages; `sudo reboot` when it suits.",
            )
    updates: tuple[str, str] | None = None
    if found.off is not None:
        updates = (
            OFF_HEADLINE,
            f"The operating system installs no updates by itself: {found.off}. Running the "
            f"provisioning again switches them on: `{PROVISION}`.",
        )
    elif found.run_known and not (watching is None and found.last_run is None):
        since = found.last_run if found.last_run is not None else float("-inf")
        if watching is not None:
            since = max(since, watching)
        if now - since > MAX_AGE:
            last = (
                f"the last on {when(found.last_run)}"
                if found.last_run is not None
                else "none since cave watch began to look"
            )
            updates = (
                UPDATES_HEADLINE,
                f"unattended-upgrades has not finished a run for more than {days} days ({last}): "
                "the operating system's and Docker's updates are not installed. "
                "`journalctl -u apt-daily-upgrade.service` and /var/log/unattended-upgrades/ "
                "say why.",
            )
    return Stuck(reboot, updates)


def reboot_made(found: Found, alerted: float) -> bool:
    """The reboot alerted at ``alerted`` was made: the machine booted since, or, when its boot time
    is not known, no reboot is pending. A newer update that asks for a reboot again rewrites the
    file, which says nothing about whether the machine rebooted."""
    if found.booted is not None:
        return found.booted > alerted
    return found.reboot_known and found.reboot_since is None


def updates_run_again(found: Found, alerted: float) -> bool:
    """Since the alert at ``alerted``, unattended-upgrades is on and has finished a run."""
    return (
        found.off is None
        and found.settings_known
        and found.last_run is not None
        and found.last_run > alerted
    )
