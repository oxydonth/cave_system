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
   the heating and the lamps, with its invented picture copied to the demo's ``/config/www``
   (work package 68), and generates the heating dashboard, with its costs view, the door's card,
   the cooling card, the lamps' tiles, the laundry's card and the plan view, and rule
   B3's automations from them with ``tools/render_dashboard.py``, as ``apply`` does for the home;
4. starts the stack and runs the first-run setup against the simulators, as ``cave bootstrap``
   does: FRITZ!SmartHome at the fake FRITZ!Box (FRITZ!Box Tools needs TR-064, which it does not
   have), the switches that stand in for presence, for the phone's arrival and car
   connection and for the cooled room's schedule and quiet hours, the Shelly integration for
   the simulated Shelly of the garage door and the two simulated plugs of the lamps, each
   through its config flow with the device's address and port, and the Midea integration for
   the simulated PortaSplit, through its manual config flow with the unit's appliance ID,
   address, port, token and key.

Run again, it starts the demo afresh with the same state. ``cave demo down`` stops the demo's
containers and keeps the state.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import os
from pathlib import Path
from typing import Any

from .. import cooling, costs, dashboard, garage, lamps, laundry, logins, plan, radio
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
from ..state import HA_FILES, MOUNT_DIRS, PLACEHOLDER_DASHBOARD, home_assistant_directories
from ._update_button import create_directories
from .bootstrap import set_up_home_assistant, settings_from_env

HELP = "Start (or `down`: stop) a demo with simulated devices in a stack of its own"

PROJECT = "cave-demo"
HOME_PROJECT = "cave"  # the name in compose.yaml
OVERLAY = "compose.sim.yaml"
HEATING = Path("sim") / "demo" / "heating.yaml"
COSTS = Path("sim") / "demo" / "costs.yaml"
GARAGE = Path("sim") / "demo" / "garage.yaml"
COOLING = Path("sim") / "demo" / "cooling.yaml"
LAMPS = Path("sim") / "demo" / "lamps.yaml"
LAUNDRY = Path("sim") / "demo" / "laundry.yaml"
PLAN = Path("sim") / "demo" / "plan.yaml"
# The invented picture of the demo's floor plan, served by Home Assistant from /config/www as
# /local/cave-demo-plan.svg (sim/demo/plan.yaml names it).
PLAN_PICTURE = Path("sim") / "demo" / "plan.svg"
PLAN_PICTURE_NAME = "cave-demo-plan.svg"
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
    source = paths.root / COSTS
    if source.is_file() and (
        not paths.costs.is_file() or paths.costs.read_bytes() != source.read_bytes()
    ):
        paths.costs.write_bytes(source.read_bytes())
    if (paths.root / GARAGE).is_file():
        door = (paths.root / GARAGE).read_bytes()
        if not paths.garage.is_file() or paths.garage.read_bytes() != door:
            paths.garage.write_bytes(door)
    if (paths.root / COOLING).is_file():
        rooms = (paths.root / COOLING).read_bytes()
        if not paths.cooling.is_file() or paths.cooling.read_bytes() != rooms:
            paths.cooling.write_bytes(rooms)
    if (paths.root / LAMPS).is_file():
        lit = (paths.root / LAMPS).read_bytes()
        if not paths.lamps.is_file() or paths.lamps.read_bytes() != lit:
            paths.lamps.write_bytes(lit)
    if (paths.root / LAUNDRY).is_file():
        machines = (paths.root / LAUNDRY).read_bytes()
        if not paths.laundry.is_file() or paths.laundry.read_bytes() != machines:
            paths.laundry.write_bytes(machines)
    if (paths.root / PLAN).is_file():
        placed = (paths.root / PLAN).read_bytes()
        if not paths.plan.is_file() or paths.plan.read_bytes() != placed:
            paths.plan.write_bytes(placed)
    if (paths.root / PLAN_PICTURE).is_file():
        picture = paths.ha_config / "www" / PLAN_PICTURE_NAME
        picture.parent.mkdir(parents=True, exist_ok=True)
        drawn = (paths.root / PLAN_PICTURE).read_bytes()
        if not picture.is_file() or picture.read_bytes() != drawn:
            picture.write_bytes(drawn)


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
    # Only the demo: a real home adds its Shellies in the UI.
    settings["shelly"] = [dict(SHELLY), *(dict(plug) for plug in PLUGS)]
    settings["midea"] = dict(MIDEA)  # only the demo: a real home adds its unit in the UI
    return settings


def _apply_costs(demo: Context) -> bool:
    """Validate ``sim/demo/costs.yaml`` against the demo's heating and cooling and store it as
    the demo's applied copy; a checkout without it gives a demo without costs."""
    source = demo.paths.root / COSTS
    if not source.is_file():
        costs.store_applied(demo, None)
        return True
    demo.say(f"Validating {COSTS} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    cooling_source = demo.paths.root / COOLING
    result, messages = costs.validate(
        demo,
        content,
        (demo.paths.root / HEATING).read_bytes(),
        str(COSTS),
        cooling_source.read_bytes() if cooling_source.is_file() else None,
    )
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    costs.store_applied(demo, content)
    # The demo's allocator is received by radio from the simulator (work package 30): its meter
    # files are written as `apply` writes the home's, before wmbusmeters starts.
    if any(line.startswith(radio.VALIDATOR_MARK) for line in messages):
        try:
            driver, meters = radio.export(demo)
        except radio.RadioError as error:
            raise CaveError(f"the demo's radio configuration: {error}") from None
        if driver is not None:
            radio.write_files(demo.paths.wmbusmeters, radio.render(driver, meters))
    else:
        radio.remove_files(demo.paths.wmbusmeters)
    return True


def _apply_cooling(demo: Context) -> bool:
    """Validate ``sim/demo/cooling.yaml`` against the demo's heating and store it as the demo's
    applied copy; a checkout without it gives a demo without cooling."""
    source = demo.paths.root / COOLING
    if not source.is_file():
        cooling.store_applied(demo, None)
        return True
    demo.say(f"Validating {COOLING} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    result, messages = cooling.validate(
        demo, content, (demo.paths.root / HEATING).read_bytes(), str(COOLING)
    )
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    cooling.store_applied(demo, content)
    return True


def _apply_lamps(demo: Context) -> bool:
    """Validate ``sim/demo/lamps.yaml`` against the demo's heating and store it as the demo's
    applied copy; a checkout without it gives a demo without lamps."""
    source = demo.paths.root / LAMPS
    if not source.is_file():
        lamps.store_applied(demo, None)
        return True
    demo.say(f"Validating {LAMPS} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    door = demo.paths.root / GARAGE
    result, messages = lamps.validate(
        demo,
        content,
        (demo.paths.root / HEATING).read_bytes(),
        str(LAMPS),
        door.read_bytes() if door.is_file() else None,
    )
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    lamps.store_applied(demo, content)
    return True


def _apply_laundry(demo: Context) -> bool:
    """Validate ``sim/demo/laundry.yaml`` and store it as the demo's applied copy; a checkout
    without it gives a demo without laundry."""
    source = demo.paths.root / LAUNDRY
    if not source.is_file():
        laundry.store_applied(demo, None)
        return True
    demo.say(f"Validating {LAUNDRY} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    result, messages = laundry.validate(demo, content, str(LAUNDRY))
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    laundry.store_applied(demo, content)
    return True


def _apply_plan(demo: Context) -> bool:
    """Validate ``sim/demo/plan.yaml`` against the demo's heating and lamps and store it as the
    demo's applied copy; a checkout without it gives a demo without the plan view."""
    source = demo.paths.root / PLAN
    if not source.is_file():
        plan.store_applied(demo, None)
        return True
    demo.say(f"Validating {PLAN} and storing it as the demo's applied copy ...")
    content = source.read_bytes()
    lit = demo.paths.root / LAMPS
    result, messages = plan.validate(
        demo,
        content,
        (demo.paths.root / HEATING).read_bytes(),
        str(PLAN),
        lit.read_bytes() if lit.is_file() else None,
    )
    for line in messages:
        (demo.say if result.ok else demo.warn)(line)
    if not result.ok:
        return False
    plan.store_applied(demo, content)
    return True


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
    if not _apply_costs(demo):
        return 1

    # The garage door, validated and stored the same way before Home Assistant starts.
    door_file = demo.paths.root / GARAGE
    if door_file.is_file():
        demo.say(f"Validating {GARAGE} and storing it as the demo's applied copy ...")
        door = door_file.read_bytes()
        checked, messages = garage.validate(demo, door, str(GARAGE))
        for line in messages:
            (demo.say if checked.ok else demo.warn)(line)
        if not checked.ok:
            return 1
        garage.store_applied(demo, door)
    else:
        garage.store_applied(demo, None)
    if not _apply_cooling(demo):
        return 1
    if not _apply_lamps(demo):
        return 1
    if not _apply_laundry(demo):
        return 1
    if not _apply_plan(demo):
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
