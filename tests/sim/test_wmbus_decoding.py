"""The simulator's telegrams decoded by the pinned wmbusmeters, as the service runs at home (work
package 30).

One run of the image named in ``compose.yaml``, with the service's own entry point
(``wmbusmeters/entrypoint.sh``) and the configuration and meter files that ``./cave apply`` writes
(``cave_ops.radio``), reading generated telegrams through ``rtlwmbus:CMD(...)`` as the simulated
home does, and publishing through a stand-in for ``mosquitto_pub`` that records what it is asked
to publish. Every serial number and key is invented:

* ``10000001`` sends plain telegrams and has no key, ``10000002`` encrypts and its meter file has
  the right key: over a season that crosses the reference date, wmbusmeters decodes exactly the
  values the simulator encoded, and the integration reads them so;
* ``10000003`` encrypts and its meter file has a wrong key, ``10000004`` encrypts and has none,
  ``10000005`` is plain and its meter file has a key: no value is published, and the retained
  problem names the reason;
* neighbours in range: another flat's allocators ``91000001`` (plain) and ``91000002``
  (encrypted), and a device of another make with the number ``10000001``: no trace of them in
  the log or among the published messages.

It needs Docker and pulls the image, so it runs in the pipeline and is skipped where Docker is
missing. No bind mount: the files are copied into the container, which works with every Docker.
"""

from __future__ import annotations

import itertools
import json
import shutil
import subprocess
import uuid
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml

from cave_ops import radio as ops_radio
from cave_sim.wmbus.allocator import AllocatorSpec, SimulatedAllocator
from custom_components.cave_costs import radio

REPOSITORY = Path(__file__).resolve().parents[2]
TIMEOUT = 300  # seconds, the image pull included
BERLIN = ZoneInfo("Europe/Berlin")
KEY = "000102030405060708090A0B0C0D0E0F"
WRONG_KEY = "F0E0D0C0B0A090807060504030201000"
PASSWORD = "test-password-not-on-argv"
# Records what it was asked to publish and the options file it was given, in one line written at
# once: the service publishes values and problems from two processes at the same time.
FAKE_PUBLISH = """#!/bin/sh
tab="$(printf '\\t')"
line="$(tr '\\n' ' ' < "$XDG_CONFIG_HOME/mosquitto_pub")"
for argument in "$@"; do line="$line$tab$argument"; done
printf '%s\\n' "$line" >> /cave/out/published
"""


def _docker() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        result = subprocess.run(["docker", "info"], capture_output=True, timeout=30, check=False)
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0


pytestmark = pytest.mark.skipif(not _docker(), reason="needs Docker (runs in the pipeline)")


def image() -> str:
    compose = yaml.safe_load((REPOSITORY / "compose.yaml").read_text(encoding="utf-8"))
    return str(compose["services"]["wmbusmeters"]["image"])


def device(serial: str, key: str | None = None, manufacturer: str = "QDS") -> SimulatedAllocator:
    spec = AllocatorSpec(
        serial,
        date(2025, 10, 1),
        units_per_day=12.0,
        key=bytes.fromhex(key) if key else None,
        manufacturer=manufacturer,
    )
    return SimulatedAllocator(spec, BERLIN)


class Run:
    """What one run of the service left: its log and what it published."""

    def __init__(self, log: str, published: list[tuple[list[str], str]]) -> None:
        self.log = log
        self.published = published

    def messages(self, topic: str) -> list[str]:
        found = []
        for args, _options in self.published:
            if "-t" in args and args[args.index("-t") + 1] == topic:
                found.append(args[args.index("-m") + 1])
        return found


@pytest.fixture(scope="module")
def season(tmp_path_factory: pytest.TempPathFactory) -> tuple[Run, dict[str, list[dict[str, Any]]]]:
    """The run, and per allocator that decodes what it showed at each telegram."""
    root = tmp_path_factory.mktemp("wmbus") / "cave"
    meters = [
        ops_radio.Meter("plain", "10000001", None),
        ops_radio.Meter("encrypted", "10000002", KEY),
        ops_radio.Meter("wrong_key", "10000003", WRONG_KEY),
        ops_radio.Meter("no_key", "10000004", None),
        ops_radio.Meter("needless_key", "10000005", KEY),
    ]
    ops_radio.write_files(root / "wmbusmeters", ops_radio.render("qcaloric", meters))
    shutil.copytree(REPOSITORY / "wmbusmeters", root / "bin")
    (root / "fake").mkdir()
    (root / "fake" / "mosquitto_pub").write_text(FAKE_PUBLISH)
    (root / "fake" / "mosquitto_pub").chmod(0o755)
    (root / "out").mkdir()
    (root / "test").mkdir()

    ours = {"10000001": device("10000001"), "10000002": device("10000002", KEY)}
    failing = [
        device("10000003", KEY),
        device("10000004", KEY),
        device("10000005"),
    ]
    neighbours = [
        device("91000001"),
        device("91000002", KEY),
        device("10000001", manufacturer="LSE"),
    ]
    lines: list[str] = []
    shown: dict[str, list[dict[str, Any]]] = {serial: [] for serial in ours}
    at = datetime(2025, 10, 1, 12, tzinfo=BERLIN)
    # The failing ones first: the service's problem messages are written while it runs.
    for allocator in failing:
        lines += [allocator.telegram(at), allocator.telegram(at + timedelta(minutes=8))]
    while at < datetime(2026, 3, 1, tzinfo=BERLIN):
        for serial, allocator in ours.items():
            lines.append(allocator.telegram(at))
            shown[serial].append(allocator.snapshot(at))
        lines += [neighbour.telegram(at) for neighbour in neighbours]
        at += timedelta(days=9, hours=7)
    (root / "test" / "telegrams.txt").write_text("\n".join(lines) + "\n")

    name = f"cave-wmbus-test-{uuid.uuid4().hex[:8]}"
    path = "/cave/fake:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    receiver = "rtlwmbus:CMD(cat /cave/test/telegrams.txt; sleep 3)"
    subprocess.run(
        [
            "docker",
            "create",
            "--name",
            name,
            "--entrypoint",
            "/bin/sh",
            "-e",
            f"PATH={path}",
            "-e",
            "TZ=Europe/Berlin",
            "-e",
            "CAVE_MQTT_USER=cave",
            "-e",
            f"CAVE_MQTT_PASSWORD={PASSWORD}",
            "-e",
            f"CAVE_WMBUS_RECEIVER={receiver}",
            image(),
            "/cave/bin/entrypoint.sh",
        ],
        check=True,
        capture_output=True,
        timeout=TIMEOUT,
    )
    try:
        subprocess.run(["docker", "cp", f"{root}/.", f"{name}:/cave"], check=True, timeout=60)
        started = subprocess.run(
            ["docker", "start", "--attach", name],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
        out = root.parent / "out"
        subprocess.run(["docker", "cp", f"{name}:/cave/out/.", str(out)], check=True, timeout=60)
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
    published = []
    recorded = (out / "published").read_text().splitlines() if (out / "published").exists() else []
    for line in recorded:
        options, *args = line.split("\t")
        published.append((args, options))
    return Run(started.stdout + started.stderr, published), shown


def expected(snapshot: dict[str, Any], serial: str) -> radio.Telegram:
    return radio.Telegram(
        serial=serial,
        current=Fraction(snapshot["current"]),
        reference_date=(
            date.fromisoformat(snapshot["reference_date"]) if snapshot["reference_date"] else None
        ),
        reference_value=(
            Fraction(snapshot["reference_value"]) if snapshot["reference_date"] else None
        ),
        month_date=date.fromisoformat(snapshot["month_date"]) if snapshot["month_date"] else None,
        month_value=Fraction(snapshot["month_value"]) if snapshot["month_date"] else None,
    )


@pytest.mark.parametrize("serial", ["10000001", "10000002"])
def test_every_telegram_is_decoded_into_exactly_the_values_encoded(season, serial):
    run, shown = season
    messages = run.messages(f"cave/radio/telegram/{serial}")

    assert len(messages) == len(shown[serial]), run.log
    decoded = [radio.parse_telegram(serial, message) for message in messages]
    assert decoded == [expected(snapshot, serial) for snapshot in shown[serial]]
    # The season crosses the reference date 2025-12-31: before it there is none, after it its
    # value, and the current value started again from zero.
    assert decoded[0] is not None
    assert decoded[0].reference_date is None
    assert decoded[-1] is not None
    assert decoded[-1].reference_date == date(2025, 12, 31)
    assert any(
        a is not None and b is not None and b.current < a.current
        for a, b in itertools.pairwise(decoded)
    )
    assert json.loads(messages[-1])["id"] == serial


@pytest.mark.parametrize(
    ("serial", "reason"),
    [("10000003", "key_wrong"), ("10000004", "key_missing"), ("10000005", "not_encrypted")],
)
def test_a_telegram_that_cannot_be_decrypted_publishes_no_value_but_the_reason(
    season, serial, reason
):
    run, _shown = season

    assert run.messages(f"cave/radio/telegram/{serial}") == []
    problems = run.messages(f"cave/radio/problem/{serial}")
    # wmbusmeters warns once per allocator and start, except for a plain telegram where it
    # expected an encrypted one, which it names every time.
    assert problems, run.log
    assert all(radio.parse_problem(problem) is not None for problem in problems)
    assert {json.loads(problem)["reason"] for problem in problems} == {reason}
    retained = [args for args, _ in run.published if f"cave/radio/problem/{serial}" in args]
    assert all("-r" in args for args in retained)


def test_the_neighbours_leave_no_trace(season):
    run, shown = season
    topics = {args[args.index("-t") + 1] for args, _ in run.published}

    assert topics == {
        "cave/radio/telegram/10000001",
        "cave/radio/telegram/10000002",
        "cave/radio/problem/10000003",
        "cave/radio/problem/10000004",
        "cave/radio/problem/10000005",
    }
    for trace in ("91000001", "91000002", "LSE"):
        assert trace not in run.log
        assert all(trace not in " ".join(args) for args, _ in run.published)
    # The other make's device with our number added no telegram to ours.
    assert len(run.messages("cave/radio/telegram/10000001")) == len(shown["10000001"])


def test_the_broker_login_is_in_the_options_file_never_on_the_command_line(season):
    run, _shown = season

    assert run.published
    for args, options in run.published:
        assert PASSWORD not in " ".join(args)
        assert options.split() == ["-h", "mosquitto", "-p", "1883", "-u", "cave", "-P", PASSWORD]
    assert PASSWORD not in run.log
