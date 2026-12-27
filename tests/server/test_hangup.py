"""The rehearsal's cut SSH connection (tests/server/hangup.sh), without its machine.

``ssh``, ``sudo`` and ``pgrep`` are stand-ins. The one for ``ssh -tt`` runs the command on a real
pseudo-terminal, so killing it hangs up as a dropped connection does. The update is a stand-in too:
what is tested is that the check passes only when the connection was cut while an update was under
way that then finished, and fails otherwise.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
BEFORE, TAG = "v2026.12.1", "v2026.12.2"
FINISHED = f"nothing in flight; last: installed {TAG} 0"

SSH = """\
import os, pty, sys
command = sys.argv[-1].replace("/opt/cave", os.environ["CHECKOUT"])
if "-tt" not in sys.argv:
    with open(os.environ["PROCESSES"], "a") as file:  # the shell that asks runs in the machine too
        file.write(f"{os.getpid()} bash -c " + command.replace("\\n", " ") + "\\n")
    os.execvp("bash", ["bash", "-c", command])
if os.environ["CONNECTION"] == "ends":
    sys.exit(255)
pid, terminal = pty.fork()
if pid == 0:
    os.execvp("bash", ["bash", "-c", command])
if os.environ["CONNECTION"] == "stays" and os.fork() == 0:
    # The machine does not notice: something keeps the terminal open after the client's end.
    import time
    time.sleep(8)
    os._exit(0)
while True:
    try:
        data = os.read(terminal, 4096)
    except OSError:
        break
    if not data:
        break
    os.write(1, data)
os.waitpid(pid, 0)
"""

PGREP = """\
import os, re, sys
found = False
for line in open(os.environ["PROCESSES"]):
    pid, _, command = line.rstrip("\\n").partition(" ")
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        continue
    if re.search(sys.argv[-1], command):
        print(line, end="")
        found = True
sys.exit(0 if found else 1)
"""

CAVE = """\
import json, os, signal, sys, time
how, record = os.environ["UPDATE"], os.environ["RECORD"]
def save(switch, last):
    with open(record + ".new", "w") as file:
        json.dump({"switch": switch, "last_result": last}, file)
    os.replace(record + ".new", record)
def say(text):
    try:
        print(text, flush=True)
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
with open(os.environ["PROCESSES"], "a") as file:
    file.write(f"{os.getpid()} python3 ./cave update\\n")
if how == "nothing to install":
    say("Nothing newer")
    sys.exit(0)
if how == "waits":
    time.sleep(8)
    sys.exit(0)
if how != "dies":
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
installed = {"outcome": "installed", "release": TAG, "status": 0}
save({"phase": "before-switch", "to_release": TAG}, {"outcome": "went-back"})
if how == "over already":
    save(None, installed)
say(f"Stopping homeassistant to switch from {BEFORE} to {TAG} (the others keep running) ...")
for _ in range(400):  # until the test has looked at the switch in flight
    if os.path.exists(os.environ["GO_ON"]):
        break
    time.sleep(0.1)
save({"phase": "switching", "to_release": TAG}, {"outcome": "went-back"})
say("Waiting until healthy ...")
save(None, installed)
"""


@pytest.fixture
def machine(tmp_path: Path) -> Iterator[dict[str, str]]:
    """The environment of a script of the rehearsal whose machine is ``tmp_path``."""
    programs, checkout, data = tmp_path / "bin", tmp_path / "checkout", tmp_path / "data"
    (data / ".cave" / "ops").mkdir(parents=True)
    for directory in (programs, checkout, tmp_path / "run"):
        directory.mkdir()
    names = f"BEFORE, TAG = {BEFORE!r}, {TAG!r}\n"
    for path, text in (
        (programs / "ssh", SSH),
        (programs / "pgrep", PGREP),
        (checkout / "cave", names + CAVE),
    ):
        path.write_text(f"#!{sys.executable}\n{text}")
        path.chmod(0o755)
    (programs / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (programs / "sudo").chmod(0o755)
    processes = tmp_path / "processes"
    processes.touch()
    yield {
        **os.environ,
        "PATH": f"{programs}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "REHEARSAL_DIR": str(tmp_path / "run"),
        "CHECKOUT": str(checkout),
        "DATA": str(data),
        "RECORD": str(data / ".cave" / "ops" / "update.json"),
        "PROCESSES": str(processes),
        "GO_ON": str(tmp_path / "go-on"),
        "CONNECTION": "drops",
        "UPDATE": "finishes",
    }
    for line in processes.read_text().splitlines():
        try:
            os.kill(int(line.split()[0]), signal.SIGKILL)
        except ProcessLookupError:
            continue


def script(machine: dict[str, str], commands: str, **changed: str) -> subprocess.CompletedProcess:
    # macOS's bash 3.2 has no mapfile.
    mapfile = (
        'type mapfile > /dev/null 2>&1 || mapfile() { while read -r l; do options+=("$l"); done; }'
    )
    return subprocess.run(
        ["bash", "-c", f". '{HERE}/lib.sh'\n. '{HERE}/hangup.sh'\n{mapfile}\n{commands}"],
        capture_output=True,
        text=True,
        env={**machine, **changed},
        timeout=60,
        check=False,
    )


DROP = f'update_and_drop_the_connection "$DATA" {BEFORE} {TAG}'


def test_an_update_that_is_cut_off_from_its_terminal_and_finishes_passes(machine):
    done = script(
        machine,
        f"""{DROP} || exit 9
        no_command_left && exit 8
        touch "$GO_ON"
        wait_until 20 0.2 no_command_left
        update_record "$DATA" """,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"the update's record after that: before-switch {TAG}\n" in done.stdout
    assert "Waiting until healthy" not in done.stdout
    assert "ended: " not in done.stdout  # the shell did not outlive the hangup
    assert done.stdout.endswith(f"{FINISHED}\n")
    assert not (Path(machine["REHEARSAL_DIR"]) / "update-over-ssh.keys").exists()


def test_an_update_that_the_hangup_ends_leaves_its_switch_in_flight(machine):
    done = script(
        machine,
        f'{DROP} || exit 9\nwait_until 20 0.2 no_command_left\nupdate_record "$DATA"',
        UPDATE="dies",
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.endswith(f"before-switch {TAG}\n")


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"UPDATE": "over already"}, f"the update's record after that: {FINISHED}"),
        (
            {"UPDATE": "nothing to install"},
            "the connection ended before the update said that it stops something",
        ),
        (
            {"UPDATE": "waits", "STOPPING_DEADLINE": "1"},
            "the update has not said that it stops something",
        ),
        ({"CONNECTION": "ends"}, "the connection ended before the update said"),
        ({"CONNECTION": "stays", "HANGUP_DEADLINE": "1"}, "still not so after"),
    ],
    ids=["after its end", "nothing to install", "before the switch", "no connection", "not cut"],
)
def test_a_connection_that_was_not_cut_during_the_switch_fails(machine, changed, said):
    done = script(machine, DROP, **changed)

    assert done.returncode == 1, done.stdout + done.stderr
    assert said in done.stdout


@pytest.mark.parametrize(
    ("command", "left"),
    [
        ("sudo ./cave update", True),
        ("python3 /opt/cave/cave update --recover", True),
        ("docker compose --project-name cave stop homeassistant", True),
        ("/usr/libexec/docker/cli-plugins/docker-compose compose up", True),
        ("/usr/bin/git daemon --base-path=/srv/forge", False),
        ("python3 -m homeassistant --config /config", False),
        ("/usr/bin/dockerd -H fd://", False),
    ],
)
def test_which_processes_count_as_left(machine, command, left):
    with subprocess.Popen(["sleep", "60"]) as alive:
        Path(machine["PROCESSES"]).write_text(f"{alive.pid} {command}\n")
        done = script(machine, "no_command_left")
        alive.kill()

    assert done.returncode == (1 if left else 0)


def test_a_look_at_the_processes_that_fails_is_not_taken_for_none(machine):
    (Path(machine["HOME"]) / "bin" / "pgrep").write_text("#!/bin/sh\nexit 3\n")

    assert script(machine, "no_command_left").returncode == 1


def test_the_record_of_a_failed_update_is_told_as_it_is(machine):
    last = {"outcome": "rolled-back", "release": TAG, "status": 2}
    Path(machine["RECORD"]).write_text(json.dumps({"switch": None, "last_result": last}))

    done = script(machine, 'update_record "$DATA"')

    assert done.stdout == f"nothing in flight; last: rolled-back {TAG} 2\n"
