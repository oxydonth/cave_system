"""check-ha-log.sh leaves out aiohttp's known error (issue 14060) and nothing else.

Runs the script itself against a fake ``docker`` that prints a log, so it needs neither Docker nor
a stack and runs in the ``test`` job too. It runs with every awk it finds besides the default one
(mawk on GitHub's Ubuntu runners, BSD awk on a Mac), because the filter must not depend on the
dialect.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check-ha-log.sh"

# Home Assistant's log around the error, as the ARM64 run of 28 November 2026 logged it (run
# 46186532709, the artifact e2e-logs), with the colours removed, and with the offset from UTC
# that Home Assistant writes after the time since 2026.11.
BEFORE = "\n".join(
    f"2026-11-28 21:31:{second:02d}.000+01:00 INFO (MainThread) [homeassistant.setup] "
    f"Setup {second}"
    for second in range(10, 22)
)
MESSAGE = (
    "2026-11-28 21:31:26.219+01:00 ERROR (MainThread) [homeassistant] Error doing job: "
    "Task exception was never retrieved (task: None)"
)
WRITER = "/usr/local/lib/python3.14/site-packages/aiohttp/_websocket/writer.py"
EXCEPTION = (
    "aiohttp.client_exceptions.ClientConnectionResetError: Cannot write to closing transport"
)
TRACEBACK = f"""Traceback (most recent call last):
  File "{WRITER}", line 247, in _send_compressed_frame_async_locked
    self._write_websocket_frame(
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~^
        (
        ^
    ...<8 lines>...
        0x40,
        ^^^^^
    )
    ^
  File "{WRITER}", line 158, in _write_websocket_frame
    raise ClientConnectionResetError("Cannot write to closing transport")
{EXCEPTION}"""
AFTER = "2026-11-28 21:31:30.000+01:00 INFO (MainThread) [homeassistant.setup] Setting up todo"
KNOWN = f"{MESSAGE}\n{TRACEBACK}"

# What the container printed after the error on 23 December 2026 (run 51208748987): it restarted,
# and Home Assistant's next log line came eleven minutes later.
RESTART = """s6-rc: info: service legacy-services: stopping
[00:46:10] INFO: Home Assistant Core finish process exit code 0
[00:46:10] INFO: Home Assistant Core service shutdown
s6-rc: info: service legacy-cont-init: stopping
/package/admin/s6-overlay/libexec/preinit: info: container permissions: uid=0 (root)
s6-rc-compile: warning: source /etc/s6-overlay/s6-rc.d is empty
services-up: info: copying legacy longrun home-assistant (no readiness notification)"""

OWN_FRAME = """Traceback (most recent call last):
  File "/config/custom_components/cave_heating/controller.py", line 10, in update
    rooms[room_id]
KeyError: 'office'"""


Run = Callable[[str], subprocess.CompletedProcess[str]]


def _awks() -> list[str]:
    found = ["awk"]
    found += [name for name in ("mawk", "gawk", "original-awk", "nawk") if shutil.which(name)]
    return found


@pytest.fixture(params=_awks())
def run(request: pytest.FixtureRequest, tmp_path: Path) -> Run:
    """Run the script on a log, with ``awk`` being the implementation named by the parameter."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text('#!/bin/sh\ncat "$FAKE_LOG"\n')
    docker.chmod(0o755)
    if request.param != "awk":
        (bin_dir / "awk").symlink_to(shutil.which(request.param) or request.param)

    def _run(log: str) -> subprocess.CompletedProcess[str]:
        path = tmp_path / "ha.log"
        path.write_text(log + "\n")
        env = {
            **os.environ,
            "FAKE_LOG": str(path),
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        }
        return subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, check=False
        )

    return _run


def test_the_known_error_is_left_out(run: Run) -> None:
    result = run(f"{BEFORE}\n{KNOWN}\n{AFTER}")
    assert result.returncode == 0, result.stdout
    assert "not counted: 1" in result.stderr
    assert "no unexpected errors" in result.stdout


def test_twice_is_left_out_twice(run: Run) -> None:
    result = run(f"{BEFORE}\n{KNOWN}\n{AFTER}\n{KNOWN}")
    assert result.returncode == 0, result.stdout
    assert "not counted: 2" in result.stderr


def test_the_known_error_right_before_a_restart_is_left_out(run: Run) -> None:
    result = run(f"{BEFORE}\n{KNOWN}\n{RESTART}\n{AFTER}")
    assert result.returncode == 0, result.stdout
    assert "not counted: 1" in result.stderr


def test_an_error_printed_after_a_restart_still_counts(run: Run) -> None:
    result = run(f"{BEFORE}\n{KNOWN}\n{RESTART}\n{OWN_FRAME}\n{AFTER}")
    assert result.returncode == 1, result.stdout
    assert "Traceback" in result.stdout


def test_a_clean_log_passes(run: Run) -> None:
    result = run(f"{BEFORE}\n{AFTER}")
    assert result.returncode == 0, result.stdout
    assert "not counted" not in result.stderr


@pytest.mark.parametrize(
    "log",
    [
        pytest.param(
            f"{BEFORE}\n{KNOWN.replace(EXCEPTION, 'ValueError: something else')}",
            id="other-exception",
        ),
        pytest.param(
            f"{BEFORE}\n{KNOWN.replace('_websocket/writer.py', 'web_protocol.py')}",
            id="other-aiohttp-file",
        ),
        pytest.param(f"{BEFORE}\n{KNOWN}\n{TRACEBACK}", id="second-traceback"),
        pytest.param(
            f"{BEFORE}\n{MESSAGE}\n{OWN_FRAME}\n\n"
            "During handling of the above exception, another exception occurred:\n\n"
            f"{TRACEBACK}",
            id="chained-after-own-frame",
        ),
        pytest.param(
            f"{BEFORE}\n{MESSAGE}\n{OWN_FRAME}\n\n"
            "The above exception was the direct cause of the following exception:\n\n"
            f"{TRACEBACK}",
            id="caused-by-own-frame",
        ),
        pytest.param(
            # `raise ... from KeyError(...)` with a cause that was never raised: the cause has no
            # traceback, so the block holds one "Traceback" line only; the chain still counts.
            f"{BEFORE}\n{MESSAGE}\nKeyError: 'office'\n\n"
            "The above exception was the direct cause of the following exception:\n\n"
            f"{TRACEBACK}",
            id="caused-by-an-exception-never-raised",
        ),
        pytest.param(
            f"{BEFORE}\n{MESSAGE}\n"
            + TRACEBACK.replace(
                "Traceback (most recent call last):\n",
                "Traceback (most recent call last):\n"
                '  File "/config/custom_components/cave_heating/climate.py", line 5, in send\n'
                "    await ws.send_str(text)\n",
            ),
            id="frame-of-this-system",
        ),
        pytest.param(
            f"{BEFORE}\n{KNOWN.replace(' ERROR ', ' WARNING ')}", id="same-traceback-on-a-warning"
        ),
    ],
)
def test_anything_else_still_fails(run: Run, log: str) -> None:
    result = run(f"{log}\n{AFTER}")
    assert result.returncode == 1, result.stdout
    assert "not on the allow-list" in result.stdout
    assert "not counted" not in result.stderr


def test_an_error_after_the_known_one_still_fails(run: Run) -> None:
    boom = "2026-11-28 21:31:27.000+01:00 ERROR (MainThread) [cave_heating] boom"
    result = run(f"{BEFORE}\n{KNOWN}\n{boom}\n{AFTER}")
    assert result.returncode == 1, result.stdout
    assert boom in result.stdout
    assert "not counted: 1" in result.stderr


# Home Assistant's Bluetooth integration in a container without NET_ADMIN and NET_RAW, as the
# demo logged it once the Shelly integration set Bluetooth up (run 46910152926, the artifact
# e2e-logs), with the colours removed.
BLUETOOTH = """2026-12-02 16:09:15.448+01:00 ERROR (MainThread) [habluetooth.manager] Missing \
required permissions for Bluetooth management. Automatic adapter recovery is unavailable. Add \
NET_ADMIN and NET_RAW capabilities to the container to enable it
Traceback (most recent call last):
  File "src/habluetooth/manager.py", line 460, in habluetooth.manager.BluetoothManager.async_setup
  File "src/habluetooth/channels/bluez.py", line 750, in setup
PermissionError: Missing NET_ADMIN/NET_RAW capabilities for Bluetooth management"""


def test_the_known_bluetooth_error_is_left_out(run: Run) -> None:
    result = run(f"{BEFORE}\n{BLUETOOTH}\n{AFTER}\n{KNOWN}")
    assert result.returncode == 0, result.stdout
    assert "known Bluetooth error without NET_ADMIN/NET_RAW, not counted: 1" in result.stderr
    assert "aiohttp issue 14060), not counted: 1" in result.stderr


@pytest.mark.parametrize(
    "log",
    [
        pytest.param(
            BLUETOOTH.replace("PermissionError: Missing", "OSError: Missing"),
            id="other-exception",
        ),
        pytest.param(
            BLUETOOTH.replace(
                "Traceback (most recent call last):\n",
                "Traceback (most recent call last):\n"
                '  File "/config/custom_components/cave_heating/__init__.py", line 3, in setup\n',
            ),
            id="frame-of-this-system",
        ),
        pytest.param(
            BLUETOOTH.replace("src/habluetooth/channels/bluez.py", "src/habluetooth/scanner.py"),
            id="not-the-bluez-channel",
        ),
        pytest.param(f"{BLUETOOTH}\n{OWN_FRAME}", id="second-traceback"),
    ],
)
def test_anything_else_about_bluetooth_still_fails(run: Run, log: str) -> None:
    result = run(f"{BEFORE}\n{log}\n{AFTER}")
    assert result.returncode == 1, result.stdout
    assert "not on the allow-list" in result.stdout
    assert "Bluetooth error" not in result.stderr
