"""Every row of ``integrations.ROWS`` with its real validator (concept sections 4.4 and 4.5).

The other tests of ``cave apply`` give invented answers for the one-off Home Assistant container.
Here ``cave apply`` and the check of ``update`` and ``restore`` run each validator as a process,
with the command line ops builds, so that a validator that crashes on a real file, or that ops
calls wrongly, fails a test instead of holding a home's updates. The container is stood in for by
a directory that holds what ``compose.yaml`` mounts, and the test environment's Python, so a
validator that imports a package only the tests have is not found here. The validators need Home
Assistant's Python, so ``make test-py311`` skips this file. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest
import yaml

from cave_ops import integrations
from cave_ops.runner import Result

pytestmark = pytest.mark.skipif(
    find_spec("homeassistant") is None, reason="the validators need Home Assistant"
)

REPO = Path(__file__).resolve().parents[2]
SAMPLES = Path("tests", "ops", "samples")
DEMO = Path("sim", "demo")
GOLDEN = Path("tests", "tools", "golden")
PLAN_HOME = GOLDEN / "plan"
DEMO_HEATING = DEMO / "heating.yaml"

# For each row: a home of valid files, which are the row's own, heating.yaml and every file its
# validator reads beside them, and what the validator says of the row's own file.
HOMES: dict[str, tuple[dict[str, Path], tuple[str, ...]]] = {
    "costs": (
        {"heating": DEMO_HEATING, "costs": DEMO / "costs.yaml", "cooling": DEMO / "cooling.yaml"},
        (
            "{file} is valid: version 1, 4 radiators, 4 allocators, 1 bills.",
            "Received by radio: 4 allocators in service, 1 with a key (driver qcaloric).",
        ),
    ),
    "garage": (
        {"heating": DEMO_HEATING, "garage": DEMO / "garage.yaml"},
        (
            "{file} is valid: version 1, a light barrier, travel time 12 s, arrival opening "
            "configured.",
        ),
    ),
    "cooling": (
        {"heating": DEMO_HEATING, "cooling": DEMO / "cooling.yaml"},
        ("{file} is valid: version 1, 1 cooled room (bedroom).",),
    ),
    "lamps": (
        {
            "heating": DEMO_HEATING,
            "lamps": DEMO / "lamps.yaml",
            "garage": DEMO / "garage.yaml",
            "laundry": DEMO / "laundry.yaml",
        },
        (
            "{file} is valid: version 1, 2 lamps (wohnzimmer_lampe, wintergarten_lampe), 2 "
            "switched off when the home is away. Good night leaves 1 on.",
        ),
    ),
    "laundry": (
        {"heating": DEMO_HEATING, "laundry": DEMO / "laundry.yaml"},
        (
            "{file} is valid: version 1, 2 machines: Waschmaschine (washing_machine), "
            "Trockner (dryer); refresh 10 s.",
        ),
    ),
    "parcels": (
        {"heating": DEMO_HEATING, "parcels": SAMPLES / "parcels.yaml"},
        ("{file} is valid: version 1, forget_after 3 days.",),
    ),
    "cameras": (
        {
            "heating": PLAN_HOME / "heating.yaml",
            "cameras": PLAN_HOME / "cameras.yaml",
            "garage": DEMO / "garage.yaml",
            "lamps": PLAN_HOME / "lamps.yaml",
            "laundry": DEMO / "laundry.yaml",
        },
        ("{file} is valid: version 1, 2 cameras (door_camera, cellar_camera).",),
    ),
    "bins": (
        {"heating": DEMO_HEATING, "bins": SAMPLES / "bins.yaml"},
        ("{file} is valid: version 1, 3 bins, message at 17:00.",),
    ),
    "dwd": (
        {"heating": DEMO_HEATING, "dwd": SAMPLES / "dwd.yaml"},
        ("{file} is valid: version 1, 2 recipients.",),
    ),
    "batteries": (
        {"heating": DEMO_HEATING, "batteries": SAMPLES / "batteries.yaml"},
        ("{file} is valid: version 1, 2 battery types, message at 10:00.",),
    ),
    "tv": (
        {"heating": DEMO_HEATING, "tv": SAMPLES / "tv.yaml", "lamps": DEMO / "lamps.yaml"},
        (
            "{file} is valid: version 1, with messages on the TV, music when coming home, a "
            "lamp follows a film, off when everybody leaves.",
        ),
    ),
    "household": (
        {"heating": DEMO_HEATING, "household": SAMPLES / "household.yaml"},
        (
            "{file} is valid: version 1, a shopping list, with its number on the wall; 2 "
            "calendars, on the wall: title.",
        ),
    ),
    "plan": (
        {
            "heating": PLAN_HOME / "heating.yaml",
            "plan": PLAN_HOME / "plan.yaml",
            "lamps": PLAN_HOME / "lamps.yaml",
            "laundry": DEMO / "laundry.yaml",
            "tv": Path("tests", "tools", "golden_tv", "tv.yaml"),
            "cameras": PLAN_HOME / "cameras.yaml",
        },
        ("{file} is valid: version 2, 2 floors, 5 rooms, 2 lamps and 1 machine.",),
    ),
}

# The same files judged in a home without any file in ``needs``: the exit code, and what the
# validator says, which for a refusal names the missing file.
ALONE: dict[str, tuple[int, str]] = {
    "costs": (1, "no cooling.yaml is applied with the costs"),
    "lamps": (0, "is valid: version 1, 2 lamps"),
    "cameras": (0, "is valid: version 1, 2 cameras"),
    "tv": (1, "needs a cave/lamps.yaml with the lamp"),
    "plan": (1, "the home has no laundry.yaml"),
}


class Container:
    """The runner of the test: a one-off Python of the Home Assistant container is really run,
    everything else (Compose, git, the dashboard generator) is the fake runner's."""

    def __init__(self, fake_runner, top: Path, ha_config: Path) -> None:
        self.fake = fake_runner
        self.ran: list[str] = []
        compose = yaml.safe_load((REPO / "compose.yaml").read_text(encoding="utf-8"))
        self.places = {"/config": ha_config, "/cave/tools": top / "cave" / "tools"}
        # What compose.yaml mounts of the checkout's code, and nothing else of it.
        for volume in compose["services"]["homeassistant"]["volumes"]:
            source, target = volume.removesuffix(":ro").rsplit(":", 1)
            if target == "/cave/tools" or target.startswith("/config/custom_components/"):
                link = self.on_host(target)
                link.parent.mkdir(parents=True, exist_ok=True)
                if link.is_dir():
                    link.rmdir()  # the empty mount point `init` made
                # A copy: through a link a tool that resolves its own path would find the checkout.
                shutil.copytree(REPO / source, link, ignore=shutil.ignore_patterns("__pycache__"))

    def on_host(self, text: str) -> Path:
        for inside, outside in self.places.items():
            if text == inside or text.startswith(f"{inside}/"):
                return Path(f"{outside}{text.removeprefix(inside)}")
        return Path(text)

    def in_container(self, text: str) -> str:
        for inside, outside in self.places.items():
            text = text.replace(str(outside), inside)
        return text

    def run(self, args, **kwargs) -> Result:
        args = tuple(args)
        if args[:3] != ("docker", "compose", "run") or "homeassistant" not in args:
            return self.fake.run(args, **kwargs)
        command = args[args.index("homeassistant") + 1 :]
        if "/cave/tools/render_dashboard.py" in command:
            return self.fake.run(args, **kwargs)
        assert args[args.index("--entrypoint") + 1] == "python3"
        self.ran.append(command[1] if command[0] == "-m" else command[0])
        done = subprocess.run(
            [sys.executable, *(str(self.on_host(arg)) for arg in command)],
            cwd=self.on_host(args[args.index("--workdir") + 1]),
            env={name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
            | {"PYTHONDONTWRITEBYTECODE": "1"},
            input=kwargs.get("input_text"),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return Result(
            args, done.returncode, self.in_container(done.stdout), self.in_container(done.stderr)
        )


@pytest.mark.parametrize("row", integrations.ROWS, ids=lambda row: row.key)
def test_the_rows_real_validator_judges_its_file(
    row, ctx, run_cave, fake_runner, fake_ha, write_token, tmp_path
):
    assert row.key in HOMES, (
        f"integrations.ROWS has the row {row.key!r} without a sample file: add one to HOMES"
    )
    files, said = HOMES[row.key]
    assert set(files) == {"heating", row.key, *row.needs}, f"the sample home of {row.key!r}"
    assert run_cave("init").code == 0
    write_token()
    for component in ["cave_heating", *(other.component for other in integrations.components())]:
        fake_ha.components.append(component)
        fake_ha.services[component] = ["reload"]
    fake_ha.services["automation"] = ["reload"]

    def generate(call):
        if "/cave/tools/render_dashboard.py" in call.args:
            ctx.paths.dashboard.write_text("# generated\n")

    fake_runner.on(["docker", "compose"], side_effect=generate)
    fake_runner.on(["git"], out="v1\n")
    container = Container(fake_runner, tmp_path / "container", ctx.paths.ha_config)
    ctx.runner = container
    by_key = {other.key: other for other in integrations.ROWS}
    for key, source in files.items():
        target = ctx.paths.heating if key == "heating" else by_key[key].edited(ctx.paths)
        target.write_bytes((REPO / source).read_bytes())
    edited, applied = row.edited(ctx.paths), row.applied(ctx.paths)
    validator = (
        f"custom_components.{row.component}.validate"
        if row.component is not None
        else f"/cave/tools/{row.key}.py"
    )

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    assert validator in container.ran
    shown = result.out.split(f"{edited} is valid.\n", 1)[1]
    assert shown.startswith("".join(f"  {line.format(file=edited)}\n" for line in said)), shown
    assert applied.read_bytes() == edited.read_bytes()

    # update's and restore's check, of the applied copies just stored.
    checked, messages = row.validation_result(ctx)
    assert checked.returncode == 0, messages
    assert messages == tuple(line.format(file=applied) for line in said)

    valid = applied.read_bytes()
    edited.write_bytes(valid + b"\nbogus: 1\n")

    result = run_cave("apply")

    assert result.code == 1, result.out
    assert f"{edited} is not valid:\n  {edited} is not valid (1 problem):\n  " in result.err
    assert "bogus" in result.err
    assert applied.read_bytes() == valid

    applied.write_bytes(valid + b"\nbogus: 1\n")
    checked, messages = row.validation_result(ctx)
    assert checked.returncode == 1, messages
    assert messages[0] == f"{applied} is not valid (1 problem):"
    assert "bogus" in messages[1]


@pytest.mark.parametrize(
    "row", [row for row in integrations.ROWS if row.needs], ids=lambda row: row.key
)
def test_the_rows_real_validator_runs_without_the_files_it_needs(
    row, ctx, run_cave, fake_runner, tmp_path
):
    """A home need not have the files in ``needs``: ops says so on the command line instead."""
    assert row.key in ALONE, (
        f"integrations.ROWS has the row {row.key!r} with needs: add it to ALONE"
    )
    assert run_cave("init").code == 0
    container = Container(fake_runner, tmp_path / "container", ctx.paths.ha_config)
    ctx.runner = container
    files, _said = HOMES[row.key]

    checked, messages = row.validate(
        ctx,
        (REPO / files[row.key]).read_bytes(),
        "the file",
        (REPO / files["heating"]).read_bytes(),
        dict.fromkeys(row.needs),
    )

    code, said = ALONE[row.key]
    assert checked.returncode == code, messages
    assert said in "\n".join(messages)
