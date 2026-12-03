"""``cave bootstrap``: first-run setup of Home Assistant (concept sections 4.5 and 8).

Waits until the stack is healthy, then runs ``tools/bootstrap.py`` in a one-off Home Assistant
container against the running Home Assistant. That tool creates the owner account, sets Home
Assistant's time zone, units, country and currency, finishes onboarding, sets up MQTT (and the
FRITZ! integrations when ``.env`` names a FRITZ!Box), creates the rooms' schedule helpers and the
script token, and Met.no when ``CAVE_WEATHER_LOCATION`` is set. Everything it does is skipped when
it is already done, so a second run changes nothing.

``CAVE_WEATHER_LOCATION`` is read here, before anything runs: a value that does not parse is
refused with nothing changed, and only its rounded values go to the tool (concept section 5.7).

The settings, passwords included, go to the tool as JSON on its standard input: never as
arguments or environment options, which a process listing would show. Afterwards this command
checks that the script token can be read by the user running ``./cave``, has mode 0600, and is
accepted by Home Assistant.

The tool's output reaches the terminal directly; this command sees only its exit status, which
says how the run ended (``tools/bootstrap.py``, module docstring). Statuses 3 to 7, and 9, mean that
everything is set up except presence from the FRITZ!Box (FRITZ!Box Tools), each for one reason in
``PRESENCE_MISSING``: heating does not need it, so the command still exits 0, and its last line says
why. Status 8 means that everything is set up except FRITZ!SmartHome, which the FRITZ! thermostats
need: the checks afterwards are made all the same, and the command exits 1.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..container import run_in_homeassistant
from ..context import Context
from ..errors import CaveError
from ..health import check_health, wait_healthy
from ..lock import LockBusy
from ..paths import CONTAINER_TOOLS
from ._common import require_initialised
from ._update_state import maintenance_pending

HELP = "First-run setup of Home Assistant: owner, settings, integrations, schedules, script token"

TOOL = f"{CONTAINER_TOOLS}/bootstrap.py"
# Home Assistant runs on the host network and reaches the broker there (concept section 4.1).
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
REQUIRED = (
    "CAVE_HA_OWNER_NAME",
    "CAVE_HA_OWNER_USER",
    "CAVE_HA_OWNER_PASSWORD",
    "CAVE_MQTT_USER",
    "CAVE_MQTT_PASSWORD",
)
FRITZ = ("CAVE_FRITZ_HOST", "CAVE_FRITZ_USER", "CAVE_FRITZ_PASSWORD")
# How long cave lets the tool run: twice --timeout, because the tool waits up to --timeout for
# Home Assistant to answer and again up to --timeout for it to finish starting, plus RUN_MARGIN.
# RUN_MARGIN is the worst path through the tool's config flows and waits, in seconds, from the
# tool's own limits (tools/bootstrap.py; tests/bootstrap keeps the copies equal), so that cave never
# stops the tool in the middle of a flow, which would leave the flow open in Home Assistant:
# - the one-off container's start (CONTAINER_START);
# - the wait for onboarding's integrations (ONBOARDING_WAIT);
# - four config flows, each its start request, its steps of up to FLOW_STEP_TIMEOUT each (MQTT
#   two, a menu and the broker; Met.no, FRITZ!SmartHome and FRITZ!Box Tools one each), and the
#   request that removes it when it fails;
# - the options form of the Met.no entry, which is opened only to read its location and closed
#   again unanswered (READ_FLOWS): its start and the request that closes it;
# - four waits for an entry to load (MQTT, Met.no, FRITZ!SmartHome, FRITZ!Box Tools);
# - the name resolution for Home Assistant's discoveries, which has one budget for the whole run.
# Not counted: the requests that only read or write Home Assistant's state (logins, the token,
# the schedules, listing and removing entries and flows, naming an entry or an entity), each
# bounded by REQUEST_TIMEOUT. Once Home Assistant runs they take milliseconds, and none of them is
# inside a flow, so a run stopped there leaves nothing open; adding each at its limit would make
# the margin hours long.
CONTAINER_START = 120.0
ONBOARDING_WAIT = 60.0
REQUEST_TIMEOUT = 60.0
FLOW_STEP_TIMEOUT = 150.0
ENTRY_TIMEOUT = 90.0
RESOLVE_BUDGET = 10.0
FLOW_STEPS = {"mqtt": 2, "met": 1, "fritzbox": 1, "fritz": 1}
READ_FLOWS = 1
RUN_MARGIN = (
    CONTAINER_START
    + ONBOARDING_WAIT
    + sum(2 * REQUEST_TIMEOUT + steps * FLOW_STEP_TIMEOUT for steps in FLOW_STEPS.values())
    + READ_FLOWS * 2 * REQUEST_TIMEOUT
    + len(FLOW_STEPS) * ENTRY_TIMEOUT
    + RESOLVE_BUDGET
)

# CAVE_WEATHER_LOCATION (concept section 5.7): `<latitude>,<longitude>,<elevation>`, all three.
WEATHER = "CAVE_WEATHER_LOCATION"
WEATHER_GUIDE = 'docs/install.md, "The weather location"'
# The elevations it may have, in metres: from below the lowest land (the shore of the Dead Sea,
# about 430 m below sea level) to above the highest mountain (Mount Everest, 8849 m). The tool
# checks the same range (tools/bootstrap.py; tests/bootstrap keeps the two equal).
ELEVATION_MIN = -500
ELEVATION_MAX = 9000
# A number written in decimal notation: digits, perhaps a point and more digits. No exponent, no
# comma, no "nan" or "inf", which Decimal would accept.
_DECIMAL = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")

# The tool's exit statuses (tools/bootstrap.py; tests/bootstrap keeps the two tables equal).
PRESENCE_MISSING: dict[int, str] = {
    3: "Home Assistant cannot reach the FRITZ!Box's TR-064 interface "
    "(access for apps switched off in the box, or not the box's address)",
    4: "the FRITZ!Box refused the user CAVE_FRITZ_USER for FRITZ!Box Tools "
    "(its password, or a missing permission FRITZ!Box Settings)",
    5: "the FRITZ!Box does not transmit status information over UPnP",
    6: "its setup in Home Assistant ended in a way the bootstrap does not know",
    7: "its entry exists, but Home Assistant does not load it",
    9: "the FRITZ!Box that Home Assistant discovered is ignored there",
}
SMARTHOME_FAILED = 8
FRITZ_GUIDE = 'docs/install.md, "The FRITZ!Box user"'


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        metavar="SECONDS",
        help="how long to wait for the stack to be healthy and Home Assistant to answer "
        "(default 300)",
    )


def settings_from_env(env: dict[str, str], timeout: float) -> dict[str, Any]:
    """The tool's settings from ``.env``. Fails, naming the variables, when one is missing or
    ``CAVE_WEATHER_LOCATION`` does not parse."""
    missing = [name for name in REQUIRED if not env.get(name)]
    if missing:
        raise CaveError(
            f"{', '.join(missing)} not set in .env; run `./cave init`, which adds missing variables"
        )
    settings: dict[str, Any] = {
        "owner_name": env["CAVE_HA_OWNER_NAME"],
        "owner_user": env["CAVE_HA_OWNER_USER"],
        "owner_password": env["CAVE_HA_OWNER_PASSWORD"],
        "time_zone": env.get("TZ") or "Europe/Berlin",
        "mqtt_host": MQTT_HOST,
        "mqtt_port": MQTT_PORT,
        "mqtt_user": env["CAVE_MQTT_USER"],
        "mqtt_password": env["CAVE_MQTT_PASSWORD"],
        "timeout": timeout,
    }
    if env.get("CAVE_FRITZ_HOST"):
        missing = [name for name in FRITZ if not env.get(name)]
        if missing:
            raise CaveError(
                f"CAVE_FRITZ_HOST is set, but {', '.join(missing)} is not: the FRITZ! "
                "integrations need the FRITZ!Box's address, user and password. Set them in .env, "
                "or empty CAVE_FRITZ_HOST to leave the FRITZ! integrations out."
            )
        settings.update(
            fritz_host=env["CAVE_FRITZ_HOST"],
            fritz_user=env["CAVE_FRITZ_USER"],
            fritz_password=env["CAVE_FRITZ_PASSWORD"],
        )
    weather = weather_location(env.get(WEATHER, ""))
    if weather is not None:
        settings["weather"] = weather
    return settings


def weather_location(value: str) -> dict[str, Any] | None:
    """``CAVE_WEATHER_LOCATION``, rounded as concept section 5.7 says; ``None`` when it is empty.

    Latitude and longitude are rounded to two decimals and the elevation to 10 m, half away from
    zero on the number as written, not on a float (52.525 becomes 52.53, 45 m becomes 50 m). Only
    the rounded values leave this function. A value that does not parse, lacks one of the three
    or is out of range raises ``CaveError``, which names the variable and what is wrong but never
    the value: it may be the home's exact location.
    """
    text = value.strip()
    if not text:
        return None
    parts = [part.strip() for part in text.split(",")]
    advice = f"Correct it, or empty it to leave Met.no out ({WEATHER_GUIDE}). Nothing was changed."
    expected = "<latitude>,<longitude>,<elevation in metres>, for example 52.52,13.40,34"
    if len(parts) == 2:
        raise CaveError(
            f"{WEATHER} in .env has two values, but needs three: {expected}. The elevation is "
            f"required: without it Met.no gives the temperature at sea level. {advice}"
        )
    if len(parts) != 3:
        raise CaveError(
            f"{WEATHER} in .env has {len(parts)} values, but needs three: {expected}, each with a "
            f"point as its decimal separator. {advice}"
        )
    for name, part in zip(("latitude", "longitude", "elevation"), parts, strict=True):
        if not part:
            sea_level = " Without it Met.no gives the temperature at sea level." * (
                name == "elevation"
            )
            raise CaveError(f"{WEATHER} in .env: the {name} is missing.{sea_level} {advice}")
        if not _DECIMAL.fullmatch(part):
            raise CaveError(
                f"{WEATHER} in .env: the {name} is not a number written like 52.52 (digits, and a "
                f"point as the decimal separator). {advice}"
            )
    latitude, longitude, elevation = (Decimal(part) for part in parts)
    for name, number, low, high, unit in (
        ("latitude", latitude, -90, 90, ""),
        ("longitude", longitude, -180, 180, ""),
        ("elevation", elevation, ELEVATION_MIN, ELEVATION_MAX, " m"),
    ):
        if not low <= number <= high:
            raise CaveError(
                f"{WEATHER} in .env: the {name} must be between {low}{unit} and {high}{unit}. "
                f"{advice}"
            )
    return {
        "latitude": _rounded(latitude, "0.01"),
        "longitude": _rounded(longitude, "0.01"),
        "elevation": int(_rounded(elevation, "10")),
    }


def _rounded(number: Decimal, step: str) -> float:
    """``number`` to the nearest multiple of ``step``, a half away from zero."""
    unit = Decimal(step)
    multiple = (number / unit).quantize(Decimal(1), rounding=ROUND_HALF_UP) * unit
    return float(multiple) + 0.0  # + 0.0 turns -0.0 into 0.0


def check_token_file(ctx: Context) -> None:
    """The script token is there, mode 0600, the invoking user's, and Home Assistant takes it."""
    path = ctx.paths.token
    try:
        info = path.stat()
    except FileNotFoundError:
        raise CaveError(f"the bootstrap did not leave the script token at {path}") from None
    problems = []
    if info.st_mode & 0o777 != 0o600:
        problems.append(f"its mode is {info.st_mode & 0o777:04o}, not 0600")
    euid = os.geteuid()
    if euid != 0 and info.st_uid != euid:
        problems.append(f"it belongs to user ID {info.st_uid}, not to you ({euid})")
    if problems:
        raise CaveError(
            f"the script token {path} cannot be used: {'; '.join(problems)}. The bootstrap gives "
            f"it to the owner of {path.parent}, which `./cave init` creates as the user who runs "
            f"./cave. Fix it with `sudo chown {euid}: {path.parent} {path}` and "
            f"`chmod 600 {path}`, then run `./cave bootstrap` again."
        )
    client = ctx.ha()  # raises when the file cannot be read
    if client is None:
        raise CaveError(f"the script token {path} is empty")
    client.config()  # raises when Home Assistant does not accept it


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    # The home's state changes here (the owner account, integrations, the script token), so it
    # holds the lock of concept section 4.5 like apply, update, backup and restore, and does not
    # run into an interrupted update or a half-done restore.
    try:
        with ctx.lock("bootstrap"):
            pending = maintenance_pending(ctx)
            if pending is not None:
                raise CaveError(f"not bootstrapping: {pending}. Nothing was changed")
            return set_up_home_assistant(
                ctx, settings_from_env(ctx.env, args.timeout), args.timeout
            )
    except LockBusy as error:
        ctx.warn(f"{error}. Nothing was changed.")
        return 1


def set_up_home_assistant(
    ctx: Context,
    settings: dict[str, Any],
    timeout: float,
    *,
    again: str = "./cave bootstrap",
    start: str = "./cave up",
) -> int:
    """Wait for the stack, run the tool with ``settings``, check the token and the health.

    ``cave demo`` calls this with its own context and settings; ``again`` is the command that
    continues an interrupted run, ``start`` the one that starts the stack.
    """
    # init creates it; if it went missing, recreate it as the user who runs ./cave, because the
    # tool gives the token file to the directory's owner.
    ctx.paths.token.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    health = check_health(ctx, api=False)
    if not health.healthy:
        ctx.say(f"Waiting until the stack is healthy (now {health.describe()}) ...")
        health = wait_healthy(ctx, timeout=timeout, api=False)
    if not health.healthy:
        raise CaveError(
            f"the stack is {health.describe()} after {timeout:.0f} s; "
            f"start it with `{start}` and look at Home Assistant's log"
        )

    result = run_in_homeassistant(
        ctx,
        [TOOL],
        capture=False,
        input_text=json.dumps(settings),
        timeout=2 * timeout + RUN_MARGIN,
    )
    code = result.returncode
    if code not in (0, SMARTHOME_FAILED, *PRESENCE_MISSING):
        raise CaveError(
            f"the first-run setup failed (exit status {code}); "
            f"its messages are above. Running `{again}` again continues where it stopped."
        )

    check_token_file(ctx)
    health = wait_healthy(ctx, timeout=timeout)
    ctx.say(f"Stack {health.describe()}.")
    if not health.healthy:
        return 1
    ctx.say(f"Script token: {ctx.paths.token}. Home Assistant: {ctx.ha_url}")
    if code == SMARTHOME_FAILED:
        raise CaveError(smarthome_missing(again))
    if code in PRESENCE_MISSING:
        ctx.say(presence_missing(PRESENCE_MISSING[code], again))
    return 0


def presence_missing(reason: str, again: str) -> str:
    """The last line after a run without FRITZ!Box Tools (docs/install.md quotes it)."""
    return (
        f"Presence from the FRITZ!Box is not set up: FRITZ!Box Tools is missing, because "
        f"{reason}. Heating works without it. What to change in the box: "
        f"{FRITZ_GUIDE}. The next `{again}` looks again."
    )


def smarthome_missing(again: str) -> str:
    """The error after a run without FRITZ!SmartHome (docs/install.md quotes it)."""
    return (
        "FRITZ!SmartHome is not set up, so Home Assistant has no FRITZ! thermostats; why, and "
        f"what to check in the FRITZ!Box, is above and in {FRITZ_GUIDE}. Everything else is "
        f"set up. Running `{again}` again tries again."
    )
