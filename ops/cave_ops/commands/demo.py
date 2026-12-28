"""``cave demo``: the whole system with simulated devices, started with one command.

The demo is a stack of its own next to the home's: Compose project ``cave-demo``, the overlay
``compose.sim.yaml`` (the ``sim`` service: the Zigbee2MQTT stand-in, the fake FRITZ!Box and the
control API), and a state directory of its own with its own generated secrets in ``demo.env``.
That directory is ``$XDG_STATE_HOME/cave/demo`` (``~/.local/state/cave/demo``) unless ``--data``
names another; it may not be, contain or lie inside the home's state directory, and a directory
that is not empty must be a demo's. The demo needs no ``./cave init`` and never touches the
home's ``.env`` or state. Because Home Assistant runs on the host network, the demo and the
home's stack use the same ports and cannot run at the same time.

``cave demo`` (or ``cave demo up``):

1. checks the state directory, then prepares it and ``demo.env``;
2. builds the simulator image;
3. validates ``sim/demo/heating.yaml`` and stores it as the demo's applied copy through the shared
   ``validate_and_store``, before Home Assistant starts, then ``sim/demo/costs.yaml`` against it
   (concept section 15.9), writing wmbusmeters' meter files for its allocator received by
   radio from the simulator (work package 30), the garage door's ``sim/demo/garage.yaml``
   (section 13.5), the cooling's ``sim/demo/cooling.yaml`` against the heating (section 14.5)
   the lamps' ``sim/demo/lamps.yaml`` against the heating (section 18.4) and the laundry's
   ``sim/demo/laundry.yaml`` (section 17.4) and the floor plan's ``sim/demo/plan.yaml`` against
   the heating, the lamps and the laundry (work package 68), and the bins' ``sim/demo/bins.yaml``
   (section 21) with a calendar it writes into the demo's state itself, its dates counted from
   today, the batteries' ``sim/demo/batteries.yaml`` (section 6.1) and the camera's, the TV's and
   the household's ``sim/demo/cameras.yaml``, ``tv.yaml`` and ``household.yaml`` (sections 20, 23
   and 24); invented past for the month in numbers and, around the two changes of
   ``sim/demo/costs.yaml``, invented readings of the allocators (work package 89); it generates
   the heating dashboard, with its costs view, the door's card, the cooling card, the lamps'
   tiles, the laundry's card and the plan view, and the automations of the lamps, the camera, the
   TV and the household from them with
   ``tools/render_dashboard.py``, as ``apply`` does for the home;
4. starts the stack and runs the first-run setup against the simulators, as ``cave bootstrap``
   does: FRITZ!SmartHome at the fake FRITZ!Box (FRITZ!Box Tools needs TR-064, which it does not
   have), the switches that stand in for presence, for the phone's arrival and car
   connection, for the cooled room's schedule and quiet hours and for the guest mode, the Shelly
   integration for the simulated Shelly of the garage door and the two simulated plugs of the
   lamps, each through its config flow with the device's address and port, the Midea integration
   for the simulated PortaSplit, through its manual config flow with the unit's appliance ID,
   address, port, token and key, and the local to-do list, the local calendar and the template
   helpers that stand in for the camera and the TV.

Run again, it starts the demo afresh with the same state. ``cave demo down`` stops the demo's
containers and keeps the state.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .. import dashboard, integrations, logins, radio
from ..container import run_in_homeassistant
from ..context import Context
from ..envfile import (
    NAMES,
    VARIABLES,
    Variable,
    fresh_values,
    generate_secret,
    load_env,
    render,
    write_private,
)
from ..errors import CaveError
from ..heating import validate_and_store
from ..paths import Paths
from ..state import (
    HA_FILES,
    MOUNT_DIRS,
    PLACEHOLDER_DASHBOARD,
    PLACEHOLDER_EXTRAS,
    PLACEHOLDER_FLOOR_PLAN,
    PLACEHOLDER_MONTH,
    PLACEHOLDER_NEON,
    PLACEHOLDER_WALL,
    home_assistant_directories,
)
from ._update_button import create_directories
from .bootstrap import set_up_home_assistant, settings_from_env

HELP = "Start (or `down`: stop) a demo with simulated devices in a stack of its own"

PROJECT = "cave-demo"
HOME_PROJECT = "cave"  # the name in compose.yaml
OVERLAY = "compose.sim.yaml"
HEATING = Path("sim") / "demo" / "heating.yaml"
# The demo's file of each optional row, by the names the tests know (`integrations.ROWS`).
COSTS = integrations.COSTS.demo_source
GARAGE = integrations.GARAGE.demo_source
COOLING = integrations.COOLING.demo_source
LAMPS = integrations.LAMPS.demo_source
LAUNDRY = integrations.LAUNDRY.demo_source
PLAN = integrations.PLAN.demo_source
ENV_FILE = "demo.env"
FRITZ_URL = "http://127.0.0.1:8480"  # the fake FRITZ!Box (concept section 4.1)
FRITZ_USER = "cave"
CONTROL_API = "http://127.0.0.1:8481"
# The simulated Shelly 1 Gen4 of the demo's garage door and the two Shelly Plug M Gen3 of its
# lamps (concept section 4.1, sim/demo/home.yaml). None has a password.
SHELLY = {"host": "127.0.0.1", "port": 8482}
PLUGS = ({"host": "127.0.0.1", "port": 8483}, {"host": "127.0.0.1", "port": 8484})
# The simulated PortaSplit (sim/demo/home.yaml, portasplit; concept section 4.1): what a person
# types into the Midea integration's manual step. Invented values: the token and key are the
# simulator's own and open nothing else.
# The token and key are derived from the appliance ID as the simulator derives them when the
# home description gives none (cave_sim.home, PortaSplitSpec); tests/demo checks that they agree.
MIDEA_DEVICE_ID = 150673205697265
MIDEA = {
    "device_id": MIDEA_DEVICE_ID,
    "host": "127.0.0.1",
    "port": 6444,
    "model": "00000Q16",
    "subtype": 44204,
    "token": hashlib.sha512(f"token:{MIDEA_DEVICE_ID}".encode()).hexdigest(),
    "key": hashlib.sha256(f"key:{MIDEA_DEVICE_ID}".encode()).hexdigest(),
}
PRESENCE_SWITCH = ("input_boolean.demo_someone_home", "Demo: someone is home")
# Guest mode's helper (sim/demo/heating.yaml), created off: on, it would count as somebody home.
GUEST_SWITCH = ("input_boolean.demo_guest_mode", "Demo: guest mode")
# The household's list and calendar (sim/demo/household.yaml), Home Assistant's own local ones:
# the entity IDs follow from the names.
TODO_LIST = "Demo shopping"
CALENDAR = "Demo home"
# The camera and the TV (sim/demo/cameras.yaml, tv.yaml): no simulator has either, so they are
# Home Assistant's template helpers, which decide nothing. Name -> the entity ID it gets.
CAMERA_MOTION = "Demo camera motion"  # event.demo_camera_motion
CAMERA_DETECTION = "Demo camera motion detection"  # switch.demo_camera_motion_detection
DEMO_TV = "Demo TV"  # media_player.demo_tv
# What the template helpers are made of. The event fires once when Home Assistant starts, while
# somebody is home, so it tells nobody; the TV is off and its two actions do nothing.
TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "type": "event",
        "options": {
            "name": CAMERA_MOTION,
            "event_type": "motion",
            "event_types": "{{ ['motion'] }}",
        },
    },
    {"type": "switch", "options": {"name": CAMERA_DETECTION}},
    {
        "type": "media_player",
        "options": {
            "name": DEMO_TV,
            "state": "off",
            "turn_on": [{"delay": 0}],
            "turn_off": [{"delay": 0}],
        },
    },
)
# The garage door's arrival entity and its condition (sim/demo/garage.yaml).
ARRIVAL_SWITCHES = (
    ("input_boolean.demo_phone_home", "Demo: the phone is home"),
    ("input_boolean.demo_phone_in_car", "Demo: the phone is connected to the car"),
)
# The cooled room's schedule and quiet hours (sim/demo/cooling.yaml), as switches: the first-run
# setup creates them switched on.
COOLING_SWITCHES = (
    ("input_boolean.demo_cooling_schedule", "Demo: cooling schedule"),
    ("input_boolean.demo_quiet_hours", "Demo: quiet hours"),
)
# The simulator's broker login (`logins.DEMO_LOGINS`): in the demo's and the pipeline's password
# file only, never in a home's.
SIM_PASSWORD = Variable(
    logins.DEMO_LOGINS[0].variable, "", "The simulator's broker login, generated.", generated=True
)
ENV_HEADER = (
    "# The demo's settings and generated secrets, written by `./cave demo` (mode 0600). Only the\n"
    "# demo reads this file; the home's stack uses .env in the checkout.\n"
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "action", nargs="?", choices=("up", "down"), default="up", help="start (default) or stop"
    )
    parser.add_argument(
        "--data",
        metavar="DIR",
        help="the demo's state directory (default: ~/.local/state/cave/demo)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        metavar="SECONDS",
        help="how long to wait for the stack and Home Assistant (default 300)",
    )


def default_data() -> Path:
    """``$XDG_STATE_HOME/cave/demo``: outside the checkout, its linters and the home's state."""
    state_home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state_home) / "cave" / "demo"


def demo_data(args: argparse.Namespace) -> Path:
    return (Path(args.data).expanduser() if args.data else default_data()).resolve()


def check_data(ctx: Context, data: Path) -> None:
    """Refuse a directory that would mix the demo with the home's state or anything else.

    Runs before anything is written.
    """
    home = ctx.paths.data.expanduser().resolve()
    if data == home or data.is_relative_to(home) or home.is_relative_to(data):
        raise CaveError(
            f"the demo's state directory {data} would be the home's state directory {home}, "
            "lie inside it or contain it; choose another with `--data DIR`"
        )
    if data.is_dir() and any(data.iterdir()) and not (data / ENV_FILE).is_file():
        raise CaveError(
            f"{data} is not empty and holds no {ENV_FILE}, so it is not a demo's state directory, "
            "or its secrets were lost and no longer match its state. Choose another with "
            f"`--data DIR`, or remove it (`./cave demo down`, then `sudo rm -rf {data}`: Home "
            "Assistant and the broker write files there as root)."
        )


def demo_env(data: Path) -> dict[str, str]:
    """The demo's variables from ``demo.env``, which is created or completed as needed."""
    path = data / ENV_FILE
    values = load_env(path)
    wanted = fresh_values(data, existing=values)
    if not values.get(SIM_PASSWORD.name):
        wanted[SIM_PASSWORD.name] = generate_secret()
    for name in ("CAVE_FRITZ_HOST", "CAVE_FRITZ_USER", "CAVE_FRITZ_PASSWORD"):
        if not values.get(name):
            wanted[name] = {
                "CAVE_FRITZ_HOST": FRITZ_URL,
                "CAVE_FRITZ_USER": FRITZ_USER,
                "CAVE_FRITZ_PASSWORD": generate_secret(),
            }[name]
    if wanted or not path.exists():
        values.update(wanted)
        values["CAVE_DATA"] = str(data)
        values["COMPOSE_PROFILES"] = ""  # no Zigbee2MQTT: the stand-in replaces it
        data.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        write_private(path, ENV_HEADER + "\n" + render(values, (*VARIABLES, SIM_PASSWORD)))
    return values


def demo_context(ctx: Context, data: Path, env: dict[str, str]) -> Context:
    """A context for the demo: its paths, its variables, its Compose project and the overlay."""
    compose_env = {name: env[name] for name in (*NAMES, SIM_PASSWORD.name) if name in env}
    compose_env.update(COMPOSE_PROJECT_NAME=PROJECT, CAVE_DATA=str(data), COMPOSE_PROFILES="")
    return dataclasses.replace(
        ctx,
        paths=Paths(root=ctx.paths.root, data=data),
        env=dict(env),
        compose_files=(OVERLAY,),
        compose_env=compose_env,
    )


def _write_if_missing(path: Path, content: str | bytes, mode: int = 0o644) -> None:
    if path.exists():
        return
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    path.chmod(mode)


def prepare_state(ctx: Context) -> None:
    """The demo's state directory: what ``init`` creates for the home, without Zigbee2MQTT."""
    paths = ctx.paths
    for directory in (
        *home_assistant_directories(paths),
        paths.mosquitto_data,
        paths.lock_file.parent,
        *(paths.ha_config / relative for relative in MOUNT_DIRS),
    ):
        directory.mkdir(parents=True, exist_ok=True)
    create_directories(paths)  # the update's two directories (concept section 4.6)
    paths.token.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, content in HA_FILES.items():
        _write_if_missing(
            paths.ha_config / name, content, 0o600 if name == "secrets.yaml" else 0o644
        )
    _write_if_missing(paths.ha_config / "configuration.yaml", "")  # single-file mount point
    _write_if_missing(paths.dashboard, PLACEHOLDER_DASHBOARD)
    _write_if_missing(paths.wall_dashboard, PLACEHOLDER_WALL)
    _write_if_missing(paths.floor_plan_dashboard, PLACEHOLDER_FLOOR_PLAN)
    _write_if_missing(paths.neon_dashboard, PLACEHOLDER_NEON)
    _write_if_missing(paths.month_dashboard, PLACEHOLDER_MONTH)
    _write_if_missing(paths.extras_dashboard, PLACEHOLDER_EXTRAS)
    # The broker's container takes the directory over at its first start. A demo started before
    # the per-client logins has a password file that only the container can replace.
    try:
        logins.write_passwords(paths, ctx.env, logins.DEMO_LOGINS)
    except CaveError as error:
        raise CaveError(
            f"the demo's broker password file lacks a login of this release and cannot be "
            f"replaced ({error}). Remove the demo's state and start it again: `./cave demo down`, "
            f"then `sudo rm -rf {paths.data}`."
        ) from error
    # The edited copy is the demo's description too, so that it agrees with the applied one.
    heating = (paths.root / HEATING).read_bytes()
    if not paths.heating.is_file() or paths.heating.read_bytes() != heating:
        paths.heating.write_bytes(heating)
    for row in integrations.ROWS:
        source = paths.root / row.demo_source
        target = row.edited(paths)
        if source.is_file() and (
            not target.is_file() or target.read_bytes() != source.read_bytes()
        ):
            target.write_bytes(source.read_bytes())
    if (paths.root / integrations.BINS.demo_source).is_file():
        paths.bins_calendar.write_bytes(demo_calendar(dt.date.today()))
        paths.bins_calendar.chmod(0o600)
    if (problem := write_demo_history(paths, dt.date.today())) is not None:
        ctx.warn(f"The demo's invented past could not be written and is left out: {problem}")


# The demo's bins (sim/demo/bins.yaml): the title of the entries, the days from today to the
# first and between two.
DEMO_COLLECTIONS = (
    ("Paper", 1, 28),
    ("Organic bin", 1, 14),
    ("Recycling bag", 4, 14),
    ("Residual waste", 8, 14),
    ("New calendar is out", 252, 0),
)
DEMO_DAYS = 270


def demo_calendar(today: dt.date) -> bytes:
    """An invented calendar with dates counted from ``today``, so that the demo's never runs
    out."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//cave//demo//EN"]
    for title, first, step in DEMO_COLLECTIONS:
        for days in range(first, DEMO_DAYS, step or DEMO_DAYS):
            day = today + dt.timedelta(days=days)
            lines += [
                "BEGIN:VEVENT",
                f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                f"SUMMARY:{title} ",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("ascii")


# The demo's book of days and list of runs (work package 84): three invented months up to
# yesterday, so that the month in numbers has something to show and to compare. The demo's days are
# an hour long (``insights_day``), so it writes no day of its own (rule Y5). The ids are those of
# sim/demo/heating.yaml and laundry.yaml (tests/ops/test_demo.py).
DEMO_HISTORY_DAYS = 92
DEMO_ROOMS = {
    "living_room": "Wohnzimmer",
    "bedroom": "Schlafzimmer",
    "bathroom": "Bad",
    "hall": "Flur",
}
DEMO_CONTACTS = ("living_room", "bedroom")  # the others have their thermostat's detection
# The rooms whose invented past has humid hours. The mould guard watches the winter garden too,
# a watched room, which has no past here.
DEMO_HUMID = ("living_room", "bedroom", "bathroom")
DEMO_MACHINES = ("washing_machine", "dryer")


def demo_book(today: dt.date) -> dict[str, Any]:
    """An invented book of days, the same for the same day."""
    days: dict[str, Any] = {}
    for back in range(DEMO_HISTORY_DAYS, 0, -1):
        day = today - dt.timedelta(days=back)
        lines = {}
        for index, room in enumerate(DEMO_ROOMS):
            number = day.toordinal() * 7 + index * 13
            heat = 3600 + (number % 11) * 1200 + back * 40
            opened = number % 4
            contact, humid = room in DEMO_CONTACTS, room in DEMO_HUMID
            figures: list[object] = [
                heat,
                86400,
                86400,
                opened if contact else 0,
                0,
                0 if contact else opened,
                opened * 600 if contact else "",
                86400 if contact else "",
                3600 if room == "bathroom" else 0 if humid else "",
                86400 if humid else "",
                (1 if room == "bathroom" and number % 17 == 0 else 0) if humid else "",
            ]
            lines[room] = ",".join(str(figure) for figure in figures)
        days[day.isoformat()] = {"run": 86400, "rooms": lines}
    return {"rooms": dict(DEMO_ROOMS), "days": days}


def demo_runs(today: dt.date) -> dict[str, Any]:
    """An invented list of runs: the washing machine every other day, the dryer every third."""
    lines = []
    since = today - dt.timedelta(days=DEMO_HISTORY_DAYS)
    for back in range(DEMO_HISTORY_DAYS, 0, -1):
        day = today - dt.timedelta(days=back)
        noon = int(dt.datetime.combine(day, dt.time(12), tzinfo=dt.UTC).timestamp())
        for index, machine in enumerate(DEMO_MACHINES):
            if day.toordinal() % (index + 2) == 0:
                kwh = 0.7 + index * 0.9 + (day.toordinal() % 5) / 20
                lines.append(
                    f"{machine},{noon + index * 3600},{75 + index * 20},{kwh:.3f},{kwh * 0.34:.2f}"
                )
    return {"since": since.isoformat(), "runs": lines}


# The demo's readings of past winters, so that "What did it bring?" (work package 89) has something
# to answer about sim/demo/costs.yaml's two changes: weekly readings of three of its allocators
# around them, whose temperatures are that file's `outdoor_temperatures.months`. The 2025 values of
# the reference date are the readings of the demo's bill. The ids, the dates of the changes and the
# temperatures are those of sim/demo/costs.yaml (tests/cave_costs/test_demo_readings.py).
# Radiator: units per degree-day before its change, that day, and the share it counts after it.
DEMO_ALLOCATORS = {
    "living_window": (0.6, dt.date(2025, 2, 3), 0.5),
    "bedroom_wall": (0.4, dt.date(2025, 2, 24), 0.96),
    "bathroom_towel": (0.25, None, 1.0),
}
DEMO_MEANS = {11: 5.0, 12: 3.0, 1: 1.5, 2: 2.5, 3: 6.0, 4: 10.0}
DEMO_FIRST_READING = dt.date(2024, 11, 4)  # a Monday, as the changes' days are
DEMO_LAST_WEEKLY = dt.date(2025, 4, 28)
# What the display shows on the first reading, and on the one of autumn 2025.
DEMO_OPENING = {"living_window": 900.0, "bedroom_wall": 500.0, "bathroom_towel": 300.0}
DEMO_AUTUMN = {"living_window": 1200, "bedroom_wall": 820, "bathroom_towel": 520}
DEMO_BILL_2025 = {"living_window": 1500, "bedroom_wall": 900, "bathroom_towel": 600}
# The first reading of each later year, and the reference-date value entered with it.
DEMO_NEW_YEAR = {"living_window": 20, "bedroom_wall": 12, "bathroom_towel": 8}


def demo_readings(today: dt.date) -> dict[str, Any]:
    """An invented ledger (concept section 15.9) up to ``today``: the winter of the demo's changes,
    and at the start of each later year one reading with the reference-date value of the year
    before, so that no reference date is left without its value."""
    readings: list[dict[str, Any]] = []

    def record(radiator: str, day: dt.date, value: int, reference: int | None = None) -> None:
        moment = dt.datetime.combine(day, dt.time(7), tzinfo=dt.UTC).isoformat()
        entry: dict[str, Any] = {
            "id": len(readings) + 1,
            "radiator": radiator,
            "time": moment,
            "value": str(value),
            "source": "dashboard",
            "recorded_at": moment,
        }
        if reference is not None:
            entry["reference_value"] = str(reference)
        readings.append(entry)

    for radiator, (rate, change, after) in DEMO_ALLOCATORS.items():
        counted = DEMO_OPENING[radiator]
        day = DEMO_FIRST_READING
        record(radiator, day, round(counted))
        while day < DEMO_LAST_WEEKLY:
            reference = None
            for _ in range(7):
                units = rate * (20 - DEMO_MEANS[day.month])
                if change is not None and day >= change:
                    units *= after
                if (day.month, day.day) == (1, 1):  # the display starts again from zero
                    reference, counted = round(counted), 0.0
                counted += units
                day += dt.timedelta(days=1)
            record(radiator, day, round(counted), reference)
        record(radiator, dt.date(2025, 10, 6), DEMO_AUTUMN[radiator])
        before = DEMO_BILL_2025[radiator]
        for year in range(2026, today.year + 1):
            day = dt.date(year, 1, 5)
            if day >= today:
                break
            record(radiator, day, DEMO_NEW_YEAR[radiator], before)
            before = DEMO_AUTUMN[radiator]
    return {"ledger": {"readings": readings, "monthly_information": []}}


def _write_whole_if_missing(path: Path, content: str) -> None:
    """A store appears complete or not at all: what is there stays for good, so half of one (a
    full disk) would never be replaced."""
    if path.exists():
        return
    partial = path.with_name(f".{path.name}.new")
    try:
        partial.write_bytes(content.encode())
        partial.chmod(0o600)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def write_demo_history(paths: Paths, today: dt.date) -> str | None:
    """The stores, written once: what is there stays. They are only there to have something
    to show: ``None``, or why they could not be written (``.storage`` belongs to Home Assistant's
    container, which may run as another user)."""
    storage = paths.ha_config / ".storage"
    try:
        storage.mkdir(parents=True, exist_ok=True)
        for key, data in (
            ("cave_heating.days", demo_book(today)),
            ("cave_laundry.runs", demo_runs(today)),
            ("cave_costs.readings", demo_readings(today)),
        ):
            wrapped = {"version": 1, "minor_version": 1, "key": key, "data": data}
            _write_whole_if_missing(storage / key, json.dumps(wrapped))
    except OSError as error:
        return str(error)
    return None


def home_stack_running(ctx: Context) -> bool:
    found = ctx.docker(
        "ps", "--quiet", "--filter", f"label=com.docker.compose.project={HOME_PROJECT}"
    )
    return found.ok and bool(found.stdout.strip())


def bootstrap_settings(env: dict[str, str], timeout: float) -> dict[str, Any]:
    settings = settings_from_env(env, timeout)
    settings["fritz_tools"] = False  # the fake FRITZ!Box has no TR-064
    settings["switches"] = [
        {"entity_id": entity, "name": name}
        for entity, name in (PRESENCE_SWITCH, *ARRIVAL_SWITCHES, *COOLING_SWITCHES)
    ]
    settings["switches"].append(
        {"entity_id": GUEST_SWITCH[0], "name": GUEST_SWITCH[1], "off": True}
    )
    # Only the demo: a real home adds its lists, camera and TV in the UI.
    settings["local_todo"] = TODO_LIST
    settings["local_calendar"] = CALENDAR
    settings["templates"] = [dict(template) for template in TEMPLATES]
    # Only the demo: a real home adds its Shellies in the UI.
    settings["shelly"] = [dict(SHELLY), *(dict(plug) for plug in PLUGS)]
    settings["midea"] = dict(MIDEA)  # only the demo: a real home adds its unit in the UI
    return settings


def _apply_row(demo: Context, row: integrations.Integration) -> bool:
    """Validate the row's ``sim/demo`` file against the demo's heating and the files it needs and
    store it as the demo's applied copy; a checkout without the file gives a demo without it."""
    source = demo.paths.root / row.demo_source
    if not source.is_file():
        row.store_applied(demo, None)
        return True
    demo.say(f"Validating {row.demo_source} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    others = {
        key: (demo.paths.root / _row(key).demo_source).read_bytes()
        if (demo.paths.root / _row(key).demo_source).is_file()
        else None
        for key in row.needs
    }
    result, messages = row.validate(
        demo, content, str(row.demo_source), (demo.paths.root / HEATING).read_bytes(), others
    )
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    row.store_applied(demo, content)
    if row is integrations.COSTS:
        _radio(demo, messages)
    return True


def _row(key: str) -> integrations.Integration:
    return next(row for row in integrations.ROWS if row.key == key)


def _radio(demo: Context, messages: tuple[str, ...]) -> None:
    """The demo's allocator is received by radio from the simulator (work package 30): its meter
    files are written as `apply` writes the home's, before wmbusmeters starts."""
    if any(line.startswith(radio.VALIDATOR_MARK) for line in messages):
        try:
            driver, meters = radio.export(demo)
        except radio.RadioError as error:
            raise CaveError(f"the demo's radio configuration: {error}") from None
        if driver is not None:
            radio.write_files(demo.paths.wmbusmeters, radio.render(driver, meters))
    else:
        radio.remove_files(demo.paths.wmbusmeters)


def up(ctx: Context, args: argparse.Namespace) -> int:
    data = demo_data(args)
    check_data(ctx, data)
    if home_stack_running(ctx):
        raise CaveError(
            "the home's stack is running; the demo uses the same ports (8123, 1883). "
            "Stop it with `./cave down` first."
        )
    env = demo_env(data)
    demo = demo_context(ctx, data, env)
    prepare_state(demo)
    demo.say(f"Demo state: {data}")

    demo.say("Building the simulator image ...")
    if not demo.compose("build", "sim", capture=False, timeout=args.timeout + 300).ok:
        raise CaveError("building the simulator image failed; its output is above")

    demo.say(f"Validating {HEATING} and storing it as the demo's applied copy ...")
    applied = validate_and_store(demo, demo.paths.root / HEATING)
    for line in applied.messages:
        (demo.say if applied.ok else demo.warn)(line)
    if not applied.ok:
        return 1
    for row in integrations.ROWS:
        if not _apply_row(demo, row):
            return 1

    # The heating dashboard and the lamps' automations for the demo home, generated from the
    # applied copies with the arguments `apply` gives for the home (which works on the home's
    # state only), before Home Assistant starts and loads them.
    demo.say("Generating the heating dashboard and the lamps' automations for the demo home ...")
    generated = run_in_homeassistant(demo, dashboard.generator_arguments(demo.paths))
    if not generated.ok:
        for line in generated.output.splitlines():
            if line.strip():
                demo.warn(line.rstrip())
        raise CaveError(
            f"generating the demo's dashboard failed (exit status {generated.returncode}); "
            "its messages are above"
        )

    started = demo.compose("up", "--detach", "--force-recreate", capture=False)
    if not started.ok:
        return started.returncode
    code = set_up_home_assistant(
        demo,
        bootstrap_settings(env, args.timeout),
        args.timeout,
        again="./cave demo",
        start="./cave demo",
    )
    if code != 0:
        return code
    demo.say(
        "\nThe demo is running.\n"
        f"  Home Assistant: http://<this machine>:8123, login {env['CAVE_HA_OWNER_USER']!r}; the "
        f"password is CAVE_HA_OWNER_PASSWORD in {data / ENV_FILE}\n"
        f"  The simulators' control API: {CONTROL_API} (see sim/README.md)\n"
        "  Stop it with `./cave demo down`; until then it keeps the ports busy, also after a "
        "reboot. See docs/demo.md."
    )
    return 0


def down(ctx: Context, args: argparse.Namespace) -> int:
    """Stop the demo's project, also when its ``demo.env`` is gone (with stand-in values then)."""
    data = demo_data(args)
    env = load_env(data / ENV_FILE)
    if not env:
        ctx.say(f"No {ENV_FILE} in {data}; stopping project {PROJECT} anyway.")
        env = fresh_values(data)
        env.update(CAVE_FRITZ_USER=FRITZ_USER, CAVE_FRITZ_PASSWORD=generate_secret())
    return demo_context(ctx, data, env).compose("down", capture=False).returncode


def run(ctx: Context, args: argparse.Namespace) -> int:
    return up(ctx, args) if args.action == "up" else down(ctx, args)
