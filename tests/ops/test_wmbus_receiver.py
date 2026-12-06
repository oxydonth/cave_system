"""The radio receiver's settings (issue #94): ``CAVE_WMBUS_PPM``, an RTL-SDR stick's frequency
correction, from ``.env`` to wmbusmeters' device ``rtlwmbus(ppm=<n>)``.

``wmbusmeters/receiver.sh`` makes the device the service's entry point hands to wmbusmeters; it
runs here under the machine's ``/bin/sh`` (BusyBox's in the image, where ``tests/sim`` runs the
whole entry point with Docker). ``./cave check`` refuses the same values before the service
starts (``cave_ops.radio.receiver_problems``). Nothing here imports Home Assistant.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from cave_ops.radio import receiver_problems

REPOSITORY = Path(__file__).resolve().parents[2]
RECEIVER = REPOSITORY / "wmbusmeters" / "receiver.sh"


def device(**env: str) -> tuple[int, str]:
    """``receiver_device``'s exit status and output for these variables, and no others."""
    done = subprocess.run(
        ["/bin/sh", "-c", '. "$1" && receiver_device', "sh", str(RECEIVER)],
        env={"PATH": "/usr/bin:/bin", **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.stderr == ""
    return done.returncode, done.stdout.strip()


@pytest.mark.parametrize(
    "ppm",
    [
        "17",
        "-5",
        "0",
        "1000",
        "-1000",
        "017",
        pytest.param("0" * 5000 + "17", id="17-after-5000-zeros"),
    ],
)
def test_an_rtl_sdr_stick_gets_its_correction(ppm: str) -> None:
    assert device(CAVE_WMBUS_RECEIVER="rtlwmbus", CAVE_WMBUS_PPM=ppm) == (
        0,
        f"rtlwmbus(ppm={ppm})",
    )
    assert receiver_problems({"CAVE_WMBUS_RECEIVER": "rtlwmbus", "CAVE_WMBUS_PPM": ppm}) == []


def test_without_a_correction_the_devices_are_as_before() -> None:
    assert device(CAVE_WMBUS_RECEIVER="rtlwmbus") == (0, "rtlwmbus")
    assert device(CAVE_WMBUS_RECEIVER="rtlwmbus", CAVE_WMBUS_PPM="") == (0, "rtlwmbus")
    assert device(CAVE_WMBUS_RECEIVER="im871a", CAVE_WMBUS_DEVICE="/dev/serial/by-id/usb-x") == (
        0,
        "/dev/serial/by-id/usb-x:im871a:c1",
    )
    # The simulated home's command, unchanged.
    command = "rtlwmbus:CMD(curl --silent --no-buffer http://sim:8481/api/wmbus/rtlwmbus)"
    assert device(CAVE_WMBUS_RECEIVER=command) == (0, command)
    assert receiver_problems({"CAVE_WMBUS_RECEIVER": "rtlwmbus"}) == []
    assert receiver_problems({}) == []


@pytest.mark.parametrize(
    "ppm",
    [
        "17.5",
        "+17",
        "1001",
        "-1001",
        "99999999999999999999999",
        pytest.param("1" * 5000, id="5000-digits"),  # longer than int() reads since 3.11
        "-",
        "--5",
        "17 -d 1",
        "17;reboot",
        "$(reboot)",
        "1e3",
        "\u0661\u0667",  # Arabic-Indic 17: digits to Python, not to rtl_sdr
    ],
)
def test_anything_but_a_whole_number_of_ppm_is_refused(ppm: str) -> None:
    """wmbusmeters puts the value on a shell command line for rtl_sdr: nothing else reaches it."""
    status, output = device(CAVE_WMBUS_RECEIVER="rtlwmbus", CAVE_WMBUS_PPM=ppm)
    message = (
        f'CAVE_WMBUS_PPM is "{ppm}"; it must be a whole number of ppm from -1000 to 1000, such '
        "as 17 or -5 (docs/costs.md)."
    )
    assert (status, output) == (1, message)
    assert receiver_problems({"CAVE_WMBUS_RECEIVER": "rtlwmbus", "CAVE_WMBUS_PPM": ppm}) == [
        message
    ]


@pytest.mark.parametrize(
    "receiver", ["im871a", "", "rtlwmbus:CMD(rtl_sdr -f 868.95M -s 1600000 - | rtl_wmbus)"]
)
def test_a_correction_for_another_receiver_is_refused(receiver: str) -> None:
    """Only the plain RTL-SDR receiver takes it; a command line of one's own sets its own -p."""
    env = {
        "CAVE_WMBUS_RECEIVER": receiver,
        "CAVE_WMBUS_DEVICE": "/dev/serial/by-id/usb-x",
        "CAVE_WMBUS_PPM": "17",
    }
    message = (
        "CAVE_WMBUS_PPM is set, but it corrects only an RTL-SDR stick, "
        f'CAVE_WMBUS_RECEIVER=rtlwmbus; it is "{receiver}" (docs/costs.md).'
    )
    assert device(**env) == (1, message)
    assert receiver_problems(env) == [message]


def test_the_entry_point_hands_wmbusmeters_the_device_receiver_sh_makes() -> None:
    entry = (REPOSITORY / "wmbusmeters" / "entrypoint.sh").read_text()
    assert ". /cave/bin/receiver.sh\n" in entry
    assert 'device=$(receiver_device) || fail "$device"\n' in entry
    assert '--overridedevice="$device"' in entry


# --- ./cave check -------------------------------------------------------------------------------


@pytest.fixture
def checking(run_cave, fake_runner):
    assert run_cave("init").code == 0
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(["docker", "compose", "run"], out="Testing configuration at /config\n")


def _env(ctx, **values: str) -> None:
    """As ``.env`` would set them (``Context.env``)."""
    ctx.env.update(values)


def test_check_accepts_a_correction_for_an_rtl_sdr_stick(checking, ctx, run_cave) -> None:
    _env(ctx, CAVE_WMBUS_RECEIVER="rtlwmbus", CAVE_WMBUS_PPM="-17")

    result = run_cave("check")

    assert result.code == 0, result.err
    assert "Radio receiver settings ...\n  ok\n" in result.out


def test_check_refuses_a_correction_that_is_not_a_number_and_checks_the_rest(
    checking, ctx, run_cave, fake_runner
) -> None:
    _env(ctx, CAVE_WMBUS_RECEIVER="rtlwmbus", CAVE_WMBUS_PPM="17.5")

    result = run_cave("check")

    assert result.code == 1
    assert 'CAVE_WMBUS_PPM is "17.5"; it must be a whole number of ppm' in result.err
    assert fake_runner.ran("docker", "compose", "run")  # Home Assistant's check still ran


def test_check_refuses_a_correction_for_another_receiver(checking, ctx, run_cave) -> None:
    _env(ctx, CAVE_WMBUS_RECEIVER="im871a", CAVE_WMBUS_PPM="17")

    result = run_cave("check")

    assert result.code == 1
    assert "it corrects only an RTL-SDR stick" in result.err


def test_check_says_nothing_of_the_radio_in_a_home_without_it(checking, run_cave) -> None:
    result = run_cave("check")

    assert result.code == 0, result.err
    assert "Radio" not in result.out
