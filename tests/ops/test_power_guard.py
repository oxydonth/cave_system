"""``scripts/host/cave-power-guard.sh``: a machine on its battery shuts down cleanly before the
battery is empty, and nothing else does (work package 35; docs/operations.md, "A server with a
battery").

Each test builds a fake ``/sys/class/power_supply`` and ``/proc/uptime`` and runs the guard as
its timer does, with ``systemctl`` replaced by a stub that records its arguments.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

ADAPTER = {"type": "Mains", "online": "0"}
UPTIME_PAST_GRACE = "300.27 512.40"


class Machine:
    """A fake power supply tree, an uptime, and a recording ``systemctl``."""

    def __init__(self, root: Path, guard: Path) -> None:
        self.guard = guard
        self.supplies = root / "power_supply"
        self.supplies.mkdir()
        self.uptime = root / "uptime"
        self.uptime.write_text(UPTIME_PAST_GRACE)
        self.bin = root / "bin"
        self.bin.mkdir()
        self.calls = root / "systemctl-calls"
        stub = self.bin / "systemctl"
        stub.write_text(f'#!/bin/sh\necho "$*" >> "{self.calls}"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    def supply(self, name: str, **attributes: str) -> None:
        directory = self.supplies / name
        directory.mkdir()
        for key, value in attributes.items():
            (directory / key).write_text(f"{value}\n")

    def laptop(self, percent: int, status: str = "Discharging", online: str = "0") -> None:
        """An IdeaPad as the owner's: ADP0 and BAT0."""
        self.supply("ADP0", type="Mains", online=online)
        self.supply(
            "BAT0", type="Battery", present="1", status=status, capacity=str(percent), scope=""
        )

    def run(self, *args: str, low: str | None = None, journal: bool | str = False):
        """Run the guard. ``journal``: its output goes to the journal, as systemd says by
        ``JOURNAL_STREAM`` with the device and inode of the stream (``True``), or the variable
        has this value, inherited from elsewhere (a string)."""
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in ("JOURNAL_STREAM", "CAVE_POWER_GUARD_LOW")
        }
        env |= {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "CAVE_POWER_SUPPLY_DIR": str(self.supplies),
            "CAVE_UPTIME_FILE": str(self.uptime),
        }
        if low is not None:
            env["CAVE_POWER_GUARD_LOW"] = low
        read_end, write_end = os.pipe()
        if journal is True:
            stream = os.fstat(write_end)
            env["JOURNAL_STREAM"] = f"{stream.st_dev}:{stream.st_ino}"
        elif journal:
            env["JOURNAL_STREAM"] = journal
        try:
            done = subprocess.run(
                ["sh", str(self.guard), *args],
                stdout=write_end,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                check=False,
                timeout=30,
            )
        finally:
            os.close(write_end)
        with os.fdopen(read_end, encoding="utf-8") as output:
            done.stdout = output.read()
        return done

    @property
    def shut_down(self) -> bool:
        return self.calls.exists() and self.calls.read_text() == "poweroff\n"

    @property
    def systemctl_called(self) -> bool:
        return self.calls.exists()


@pytest.fixture
def machine(tmp_path, repo_root):
    return Machine(tmp_path, repo_root / "scripts/host/cave-power-guard.sh")


# ----------------------------------------------------------------------------- the decision
@pytest.mark.parametrize("percent", [8, 7, 1, 0])
def test_on_battery_at_or_below_the_threshold_it_shuts_down(machine, percent):
    machine.laptop(percent)

    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert machine.shut_down
    assert f"battery BAT0: {percent} % (Discharging)" in done.stdout
    assert "shutting down" in done.stdout


def test_on_battery_above_the_threshold_it_does_nothing(machine):
    machine.laptop(9)

    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert not machine.systemctl_called
    assert "not down to the threshold" in done.stdout


@pytest.mark.parametrize("status", ["Not charging", "Charging", "Full", "Discharging"])
def test_with_the_adapter_online_it_does_nothing_however_low(machine, status):
    """The owner's IdeaPad holds its battery at 60 % and reports "Not charging" on its adapter;
    a battery near empty that is charging must not shut the machine down either."""
    machine.laptop(3, status=status, online="1")

    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert not machine.systemctl_called
    assert "Not on battery" in done.stdout


@pytest.mark.parametrize("status", ["Charging", "Not charging", "Full", "Unknown"])
def test_beside_an_offline_usb_supply_only_a_discharging_battery_counts(machine, status):
    """A laptop charged over USB-C may list no supply of the type Mains, only USB ones."""
    machine.supply("ucsi-source-psy-USBC000:001", type="USB", online="0")
    machine.supply("BAT1", type="Battery", status=status, capacity="4")

    done = machine.run()

    assert not machine.systemctl_called
    assert "Not on battery" in done.stdout


def test_beside_an_offline_usb_supply_a_discharging_battery_shuts_down(machine):
    machine.supply("ucsi-source-psy-USBC000:001", type="USB", online="0")
    machine.supply("BAT1", type="Battery", status="Discharging", capacity="4")

    machine.run()

    assert machine.shut_down


@pytest.mark.parametrize("kind", ["Mains", "USB"])
def test_any_adapter_online_counts(machine, kind):
    machine.laptop(4)
    machine.supply("AC", type=kind, online="1")

    done = machine.run()

    assert not machine.systemctl_called
    assert "Not on battery" in done.stdout


@pytest.mark.parametrize(
    "battery",
    [
        # Firmware of cheap mini PCs: an ACPI battery that is not there.
        {"status": "Discharging", "capacity": "0"},
        # A UPS's or a peripheral's battery whose driver writes no scope.
        {"status": "Discharging", "capacity": "3", "model_name": "Back-UPS"},
    ],
)
def test_a_discharging_low_battery_without_any_adapter_does_nothing(machine, battery):
    """Found in the review of WP35: without an adapter beside it, the battery is not taken for
    the machine's own, or the machine would shut down two minutes after every boot."""
    machine.supply("BAT0", type="Battery", **battery)

    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert not machine.systemctl_called
    assert "No adapter (Mains or USB)" in done.stdout


def test_an_adapter_of_another_type_is_no_adapter(machine):
    machine.supply("wireless-charger", type="Wireless", online="0")
    machine.supply("BAT0", type="Battery", status="Discharging", capacity="3")

    machine.run()

    assert not machine.systemctl_called


# ----------------------------------------------------------------- machines without a battery
def test_a_machine_without_power_supplies_does_nothing(machine):
    """A Raspberry Pi or a mini PC: the directory is empty."""
    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert not machine.systemctl_called
    assert "No battery" in done.stdout


def test_a_machine_without_the_directory_does_nothing(machine):
    machine.supplies.rmdir()

    done = machine.run()

    assert done.returncode == 0, done.stderr
    assert not machine.systemctl_called


def test_a_desktop_with_a_wireless_mouse_does_nothing(machine):
    """A desktop has no Mains supply in sysfs; the mouse's empty battery is a Device's."""
    machine.supply(
        "hidpp_battery_0", type="Battery", scope="Device", status="Discharging", capacity="2"
    )

    done = machine.run()

    assert not machine.systemctl_called
    assert "No battery" in done.stdout


def test_a_bay_without_its_battery_does_not_count(machine):
    machine.supply("BAT1", type="Battery", present="0", status="Discharging", capacity="0")

    done = machine.run()

    assert not machine.systemctl_called
    assert "No battery" in done.stdout


def test_a_battery_of_the_machine_beside_a_device_battery_counts(machine):
    machine.laptop(5)
    machine.supply("hid-mouse", type="Battery", scope="Device", status="Discharging", capacity="90")

    machine.run()

    assert machine.shut_down


# ------------------------------------------------------------------------- the boot's grace
@pytest.mark.parametrize(
    ("uptime", "shuts_down"),
    [("0.51 0.10", False), ("119.99 100.00", False), ("120.00 100.00", True), ("86400.00 1", True)],
)
def test_in_the_first_two_minutes_after_the_boot_it_does_nothing(machine, uptime, shuts_down):
    machine.laptop(5)
    machine.uptime.write_text(uptime)

    done = machine.run()

    assert machine.shut_down is shuts_down
    if not shuts_down:
        assert "nothing to do in its first 120 s" in done.stdout


# --------------------------------------------------------------------- reading the charge
@pytest.mark.parametrize("kind", ["energy", "charge"])
def test_without_capacity_the_charge_is_now_against_full(machine, kind):
    charge = {f"{kind}_now": "3000000", f"{kind}_full": "40000000"}
    machine.supply("ADP0", **ADAPTER)
    machine.supply("BAT0", type="Battery", status="Discharging", **charge)

    done = machine.run()

    assert "battery BAT0: 7 %" in done.stdout
    assert machine.shut_down


def test_energy_above_the_threshold_does_nothing(machine):
    machine.supply("ADP0", **ADAPTER)
    machine.supply("BAT0", type="Battery", status="Discharging", energy_now="9", energy_full="100")

    machine.run()

    assert not machine.systemctl_called


@pytest.mark.parametrize(
    "attributes",
    [{}, {"capacity": ""}, {"capacity": "n/a"}, {"energy_now": "5", "energy_full": "0"}],
)
def test_a_charge_that_cannot_be_read_does_nothing(machine, attributes):
    machine.supply("ADP0", **ADAPTER)
    machine.supply("BAT0", type="Battery", status="Discharging", **attributes)

    done = machine.run()

    assert not machine.systemctl_called
    assert "charge unknown" in done.stdout


def test_a_critical_level_counts_when_the_charge_is_unknown(machine):
    machine.supply("ADP0", **ADAPTER)
    machine.supply("BAT0", type="Battery", status="Discharging", capacity_level="Critical")

    machine.run()

    assert machine.shut_down


def test_two_batteries_shut_down_only_when_both_are_low(machine):
    """A laptop with two batteries drains one after the other."""
    machine.laptop(5)
    machine.supply("BAT1", type="Battery", status="Unknown", capacity="40")

    machine.run()
    assert not machine.systemctl_called

    (machine.supplies / "BAT1" / "capacity").write_text("6\n")
    machine.run()
    assert machine.shut_down


# --------------------------------------------------------------------------- the threshold
@pytest.mark.parametrize(("low", "percent", "shuts_down"), [("15", 15, True), ("15", 16, False)])
def test_the_threshold_comes_from_the_environment(machine, low, percent, shuts_down):
    machine.laptop(percent)

    done = machine.run(low=low)

    assert machine.shut_down is shuts_down
    assert "threshold 15 %" in done.stdout


@pytest.mark.parametrize("low", ["0", "100", "-5", "8.5", "abc", " 9"])
def test_a_threshold_that_is_no_percentage_is_reported_and_8_is_used(machine, low):
    machine.laptop(9)

    done = machine.run(low=low, journal=True)

    assert done.stdout.startswith(
        f"<4>CAVE_POWER_GUARD_LOW={low} is not a whole number from 1 to 99"
    )
    assert not machine.systemctl_called
    assert "threshold 8 %" in machine.run(low=low).stdout


def test_an_empty_threshold_is_the_default(machine):
    machine.laptop(8)

    machine.run(low="")

    assert machine.shut_down


# --------------------------------------------------------------- what it says, and where
@pytest.mark.parametrize(
    "quiet_minute",
    ["no battery", "no adapter", "on the adapter", "above the threshold", "just booted"],
)
def test_in_the_journal_a_quiet_minute_writes_nothing(machine, quiet_minute):
    """Issue #93: the unit's LogLevelMax=notice did not always hide a line of info. journald
    reads the limit from a file that systemd removes once the unit has ended, so a line it reads
    after a run of a few milliseconds was kept. The guard writes no such line under the timer."""
    if quiet_minute == "no adapter":
        machine.supply("BAT0", type="Battery", status="Discharging", capacity="0")
    elif quiet_minute == "on the adapter":
        machine.laptop(3, status="Not charging", online="1")
    elif quiet_minute == "above the threshold":
        machine.laptop(50)
    elif quiet_minute == "just booted":
        machine.laptop(5)
        machine.uptime.write_text("30.00 10.00")

    quiet = machine.run(journal=True)

    assert quiet.returncode == 0, quiet.stderr
    assert not machine.systemctl_called
    assert quiet.stdout == ""
    # The same minute, in a terminal and in the dry run under the journal, says what it saw.
    assert "nothing to do" in machine.run().stdout
    assert machine.run("--dry-run", journal=True).stdout.startswith("<6>")


def test_in_the_journal_the_shutdown_is_a_warning(machine):
    machine.laptop(8)

    acting = machine.run(journal=True)

    assert machine.shut_down
    assert acting.stdout.startswith("<4>")
    assert "Press the power button once the power is back." in acting.stdout


def test_in_a_terminal_it_prints_no_level(machine):
    machine.laptop(50)

    done = machine.run()

    assert not done.stdout.startswith("<")


def test_an_inherited_journal_stream_that_is_not_its_output_is_a_terminal(machine):
    """A shell started from a systemd user service inherits JOURNAL_STREAM; it names the
    service's stream, not this run's output, so the guard writes as in a terminal."""
    machine.laptop(50)
    assert machine.run(journal=True).stdout == ""

    done = machine.run(journal="8:12345")

    assert done.stdout.endswith("On battery, not down to the threshold: nothing to do.\n")
    assert not done.stdout.startswith("<")


def test_the_dry_run_says_what_it_would_do_and_never_shuts_down(machine):
    machine.laptop(3)

    done = machine.run("--dry-run")

    assert done.returncode == 0, done.stderr
    assert "would run systemctl poweroff" in done.stdout
    assert not machine.systemctl_called


def test_an_unknown_option_is_refused(machine):
    machine.laptop(3)

    done = machine.run("--now")

    assert done.returncode == 2
    assert "unknown option" in done.stderr
    assert not machine.systemctl_called


def test_help_describes_the_guard(machine):
    done = machine.run("--help")

    assert done.returncode == 0
    assert "CAVE_POWER_GUARD_LOW" in done.stdout
    assert not done.stdout.startswith("#")


def test_a_failing_poweroff_fails_the_run(machine):
    machine.laptop(3)
    (machine.bin / "systemctl").write_text("#!/bin/sh\nexit 1\n")

    done = machine.run()

    assert done.returncode == 1
