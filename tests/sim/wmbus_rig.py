"""Running the pinned wmbusmeters as the service runs at home, on telegrams of the simulator (work
package 30); used by ``tests/sim/test_wmbus_decoding.py`` and the device matrix.

One run of the image named in ``compose.yaml``, with the service's own entry point
(``wmbusmeters/entrypoint.sh``), its capabilities and security options, and the configuration and
meter files that ``./cave apply`` writes (``cave_ops.radio``). It reads the telegram lines through
``rtlwmbus:CMD(...)``, as the simulated home does with the control API's stream, and publishes
through a stand-in for ``mosquitto_pub`` that records what it is asked to publish and the options
file it was given. No bind mount: the files are copied into the container, which works with every
Docker. It needs Docker and the image (pulled before the tests in the pipeline, through
``.github/actions/retry.sh``), so the tests that use it are skipped where Docker is missing
(``requires_docker``).
"""

from __future__ import annotations

import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from cave_ops import radio as ops_radio

REPOSITORY = Path(__file__).resolve().parents[2]
TIMEOUT = 300  # seconds, the image pull included
PASSWORD = "test-password-not-on-argv"
# One line per call, written at once: the service publishes values and problems from two
# processes at the same time.
FAKE_PUBLISH = """#!/bin/sh
tab="$(printf '\\t')"
line="$(tr '\\n' ' ' < "$XDG_CONFIG_HOME/mosquitto_pub")"
for argument in "$@"; do line="$line$tab$argument"; done
printf '%s\\n' "$line" >> /cave/out/published
"""


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        result = subprocess.run(["docker", "info"], capture_output=True, timeout=30, check=False)
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0


requires_docker = pytest.mark.skipif(
    not docker_available(), reason="needs Docker (runs in the pipeline)"
)


def service() -> dict[str, Any]:
    """The wmbusmeters service of compose.yaml."""
    compose = yaml.safe_load((REPOSITORY / "compose.yaml").read_text(encoding="utf-8"))
    return dict(compose["services"]["wmbusmeters"])


def image() -> str:
    """The wmbusmeters image of compose.yaml, tag and digest."""
    return str(service()["image"])


def hardening() -> list[str]:
    """``docker create`` options for the service's capabilities and security options."""
    spec = service()
    options: list[str] = []
    for key, flag in (("cap_drop", "--cap-drop"), ("cap_add", "--cap-add")):
        for value in spec.get(key, []):
            options += [flag, str(value)]
    for value in spec.get("security_opt", []):
        options += ["--security-opt", str(value)]
    return options


@dataclass
class Run:
    """What one run of the service left: its log and what it published."""

    log: str
    published: list[tuple[list[str], str]]
    """Per call of ``mosquitto_pub``: its arguments and the options file's content."""

    def messages(self, topic: str) -> list[str]:
        return [
            args[args.index("-m") + 1]
            for args, _options in self.published
            if "-t" in args and args[args.index("-t") + 1] == topic
        ]

    def topics(self) -> set[str]:
        return {args[args.index("-t") + 1] for args, _ in self.published if "-t" in args}


def run_wmbusmeters(workdir: Path, meters: list[ops_radio.Meter], lines: list[str]) -> Run:
    """Run the service once over ``lines`` (rtl_wmbus format) with these meter files."""
    root = workdir / "cave"
    ops_radio.write_files(root / "wmbusmeters", ops_radio.render("qcaloric", meters))
    shutil.copytree(REPOSITORY / "wmbusmeters", root / "bin")
    (root / "fake").mkdir()
    (root / "fake" / "mosquitto_pub").write_text(FAKE_PUBLISH)
    (root / "fake" / "mosquitto_pub").chmod(0o755)
    # docker cp keeps the owner of the copied files (the user running the tests). The container's
    # root, without DAC_OVERRIDE like the service, may read the meter files (DAC_READ_SEARCH) but
    # not write into a directory of another user, so the stand-in's output directory is open to
    # all. The service itself writes no file: it publishes over the network.
    (root / "out").mkdir()
    (root / "out").chmod(0o777)
    (root / "test").mkdir()
    (root / "test" / "telegrams.txt").write_text("\n".join(lines) + "\n")

    name = f"cave-wmbus-test-{uuid.uuid4().hex[:8]}"
    path = "/cave/fake:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    # The pause lets the problem reports of the last telegrams be published before the service
    # ends with its input.
    receiver = "rtlwmbus:CMD(cat /cave/test/telegrams.txt; sleep 3)"
    environment = {
        "PATH": path,
        "TZ": "Europe/Berlin",
        "CAVE_MQTT_USER": "cave",
        "CAVE_MQTT_PASSWORD": PASSWORD,
        "CAVE_WMBUS_RECEIVER": receiver,
    }
    create = ["docker", "create", "--name", name, "--entrypoint", "/bin/sh", *hardening()]
    for variable, value in environment.items():
        create += ["-e", f"{variable}={value}"]
    subprocess.run(
        [*create, image(), "/cave/bin/entrypoint.sh"],
        check=True,
        capture_output=True,
        timeout=TIMEOUT,
    )
    out = workdir / "out"
    try:
        subprocess.run(["docker", "cp", f"{root}/.", f"{name}:/cave"], check=True, timeout=60)
        started = subprocess.run(
            ["docker", "start", "--attach", name],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
        subprocess.run(["docker", "cp", f"{name}:/cave/out/.", str(out)], check=True, timeout=60)
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
    recorded = (out / "published").read_text().splitlines() if (out / "published").exists() else []
    published = []
    for line in recorded:
        options, *args = line.split("\t")
        published.append((args, options))
    return Run(started.stdout + started.stderr, published)
