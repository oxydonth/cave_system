"""Bluetooth for room sensors (work package 36; docs/bluetooth-sensors.md).

What runs here without a radio: the overlay that gives Home Assistant's container Bluetooth and
what ``compose.yaml`` keeps without it; ``scripts/host/cave-bluetooth.sh`` on a fake
``/sys/class``; and the Bluetooth step of ``scripts/provision-host.sh``, in its dry run and run
for real with every program that changes the system replaced by a stub that keeps its state in
files. Real Bluetooth, BlueZ talking to an adapter and Home Assistant reading a sensor, is on the
owner's checklist (docs/hardware-acceptance.md, section 8).
"""

from __future__ import annotations

import grp
import os
import pwd
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

DROP_IN = "bluetooth.service.d/cave-passive-scanning.conf"


def _load(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- the overlay


def test_the_overlay_gives_exactly_what_home_assistants_bluetooth_documentation_asks(repo_root):
    """https://www.home-assistant.io/integrations/bluetooth/, "Additional details for Container"
    (read on 5 December 2026): the host's D-Bus read-only, NET_ADMIN and NET_RAW. Nothing more:
    no other mount, no device, no privileged mode, no other service."""
    overlay = _load(repo_root / "compose.bluetooth.yaml")

    assert overlay == {
        "services": {
            "homeassistant": {
                "volumes": ["/run/dbus:/run/dbus:ro"],
                "cap_add": ["NET_ADMIN", "NET_RAW"],
            }
        }
    }


def test_without_the_overlay_home_assistant_gets_no_bluetooth(repo_root):
    """A server that reads no Bluetooth sensor, the pipeline, the rehearsal and the ARM64 run start
    Home Assistant with no D-Bus, neither of the two capabilities, and no device nodes."""
    ha = _load(repo_root / "compose.yaml")["services"]["homeassistant"]

    assert not [volume for volume in ha["volumes"] if "dbus" in volume]
    assert not {"NET_ADMIN", "NET_RAW", "MKNOD"} & set(ha["cap_add"])
    assert "privileged" not in ha
    assert "devices" not in ha
    assert ha["cap_drop"] == ["ALL"]


def test_the_overlay_is_not_in_any_file_compose_reads_by_itself(repo_root):
    """Compose reads compose.yaml and compose.override.yaml unasked; the overlay is neither, and no
    tracked compose.override.yaml exists that would turn it on everywhere."""
    assert not (repo_root / "compose.override.yaml").exists()
    gitignore = (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "compose.override.yaml" in gitignore
    assert "compose.bluetooth.yaml" not in gitignore


# --- scripts/host/cave-bluetooth.sh on a fake /sys/class


class Host:
    """A fake ``/sys/class``, a checkout and stubs of dpkg-query, systemctl and iw."""

    def __init__(self, root: Path, script: Path) -> None:
        self.script = script
        self.sys = root / "sys"
        (self.sys / "bluetooth").mkdir(parents=True)
        (self.sys / "rfkill").mkdir()
        (self.sys / "net").mkdir()
        self.checkout = root / "opt-cave"
        self.checkout.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.state = root / "state"
        self.state.mkdir()
        self._stub(
            "dpkg-query",
            f'[ -e "{self.state}/bluez" ] || exit 1\nprintf "install ok installed 5.82-1.1"\n',
        )
        self._stub(
            "systemctl",
            'case "$1" in\n'
            f'  is-enabled) cat "{self.state}/enabled" 2>/dev/null || echo disabled ;;\n'
            f'  is-active) cat "{self.state}/active" 2>/dev/null || echo inactive ;;\n'
            f'  show) cat "{self.state}/execstart" 2>/dev/null ;;\n'
            "esac\n",
        )

    def _stub(self, name: str, body: str) -> None:
        stub = self.bin / name
        stub.write_text("#!/bin/sh\n" + body)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    def adapter(self, name: str, product: str | None = "8087/a2a/1") -> None:
        device = self.sys / "bluetooth" / name / "device"
        device.mkdir(parents=True)
        lines = ["DEVTYPE=usb_interface"] + ([f"PRODUCT={product}"] if product else [])
        (device / "uevent").write_text("\n".join(lines) + "\n")

    def rfkill(self, name: str, kind: str, soft: str = "0", hard: str = "0") -> None:
        switch = self.sys / "rfkill" / name
        switch.mkdir()
        (switch / "type").write_text(f"{kind}\n")
        (switch / "soft").write_text(f"{soft}\n")
        (switch / "hard").write_text(f"{hard}\n")

    def wifi(self, name: str, frequency: str | None) -> None:
        (self.sys / "net" / name / "phy80211").mkdir(parents=True)
        link = f"\tfreq: {frequency}\n" if frequency else "Not connected.\n"
        self._stub("iw", f"printf '%b' 'Connected to 00:11:22:33:44:55 (on {name})\\n{link}'\n")

    def bluez(self, *, enabled: str = "enabled", active: str = "active", execstart: str) -> None:
        (self.state / "bluez").write_text("")
        (self.state / "enabled").write_text(f"{enabled}\n")
        (self.state / "active").write_text(f"{active}\n")
        (self.state / "execstart").write_text(f"{execstart}\n")

    def env(self) -> dict[str, str]:
        return {
            **os.environ,
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "CAVE_BLUETOOTH_SYS_DIR": str(self.sys),
            "CAVE_DIR": str(self.checkout),
        }

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(self.script), *args],
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )

    def lines(self, *args: str) -> dict[str, str]:
        done = self.run(*args)
        assert done.returncode == 0, done.stderr
        return {
            key.strip(): value.strip()
            for key, _, value in (line.partition(":") for line in done.stdout.splitlines())
        }


@pytest.fixture
def host(tmp_path, repo_root):
    return Host(tmp_path, repo_root / "scripts/host/cave-bluetooth.sh")


def test_adapters_are_named_with_their_usb_ids(host):
    """The owner's laptop: an Intel Wireless-AC 3165, whose Bluetooth is USB 8087:0a2a."""
    host.adapter("hci0")
    host.adapter("hci1", product="a12/1/88")  # a USB stick
    host.adapter("hci2", product=None)  # on a UART, as a Raspberry Pi's
    (host.sys / "bluetooth" / "hci0:11").mkdir()  # a connection, not an adapter

    done = host.run("--adapters")

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["hci0 (USB 8087:0a2a)", "hci1 (USB 0a12:0001)", "hci2"]


def test_a_machine_without_an_adapter_lists_none(host):
    assert host.run("--adapters").stdout == ""
    assert host.lines()["Adapters"] == "none"


def test_the_report_of_a_server_not_set_up(host):
    """What the laptop shows today: the adapter is there, BlueZ was removed, Home Assistant has
    no Bluetooth; every line names what to do."""
    host.adapter("hci0")
    host.rfkill("rfkill0", "wlan")
    host.rfkill("rfkill1", "bluetooth")
    host.wifi("wlp2s0", "2437")

    lines = host.lines()

    assert lines["Adapters"] == "hci0 (USB 8087:0a2a)"
    assert lines["Switched off by rfkill"] == "no"
    assert lines["BlueZ"] == (
        f"not installed (sudo {host.checkout}/scripts/provision-host.sh --bluetooth)"
    )
    assert "bluetooth.service" not in lines
    assert "Passive scanning" not in lines
    assert lines["Home Assistant's container"] == (
        "not given Bluetooth (docs/bluetooth-sensors.md)"
    )
    assert lines["Wi-Fi"] == "wlp2s0, 2.4 GHz (2437 MHz), the band Bluetooth uses"


def test_the_report_of_a_server_set_up(host, repo_root):
    host.adapter("hci0")
    host.bluez(
        execstart="{ path=/usr/libexec/bluetooth/bluetoothd ; argv[]=/usr/libexec/"
        "bluetooth/bluetoothd --experimental ; ignore_errors=no }"
    )
    (host.checkout / "compose.bluetooth.yaml").write_text(
        (repo_root / "compose.bluetooth.yaml").read_text()
    )
    (host.checkout / "compose.override.yaml").symlink_to("compose.bluetooth.yaml")
    host.wifi("wlp2s0", "5180")

    lines = host.lines()

    assert lines["BlueZ"] == "5.82-1.1"
    assert lines["bluetooth.service"] == "enabled, active"
    assert lines["Passive scanning"] == "offered (bluetoothd --experimental)"
    assert lines["Home Assistant's container"] == (
        f"given Bluetooth ({host.checkout}/compose.override.yaml)"
    )
    assert lines["Wi-Fi"] == "wlp2s0, 5 GHz (5180 MHz)"


def test_bluez_without_the_experimental_interfaces_offers_no_passive_scanning(host):
    host.bluez(
        execstart="{ path=/usr/libexec/bluetooth/bluetoothd ; argv[]=/usr/libexec/"
        "bluetooth/bluetoothd ; ignore_errors=no }"
    )

    assert host.lines()["Passive scanning"] == (
        f"not offered (sudo {host.checkout}/scripts/provision-host.sh --bluetooth)"
    )


@pytest.mark.parametrize(
    ("soft", "hard", "expected"),
    [
        ("1", "0", "soft: sudo rfkill unblock bluetooth"),
        ("0", "1", "hard: a switch or the firmware has it off"),
        ("1", "1", "hard: a switch or the firmware has it off"),
    ],
)
def test_an_adapter_switched_off_by_rfkill_is_reported_with_what_to_do(host, soft, hard, expected):
    host.adapter("hci0")
    host.rfkill("rfkill0", "wlan", soft="1", hard="1")  # the Wi-Fi's switch does not count
    host.rfkill("rfkill1", "bluetooth", soft=soft, hard=hard)

    assert host.lines()["Switched off by rfkill"] == expected


@pytest.mark.parametrize(
    ("frequency", "expected"),
    [
        (None, "wlp2s0, not connected"),
        ("2412", "wlp2s0, 2.4 GHz (2412 MHz), the band Bluetooth uses"),
        ("5745", "wlp2s0, 5 GHz (5745 MHz)"),
        ("5955", "wlp2s0, 6 GHz (5955 MHz)"),
    ],
)
def test_the_wifi_band_comes_from_iw(host, frequency, expected):
    host.wifi("wlp2s0", frequency)
    (host.sys / "net" / "eth0").mkdir()  # wired: not Wi-Fi

    assert host.lines()["Wi-Fi"] == expected


def test_without_iw_the_band_is_unknown_and_how_to_see_it_is_said(host):
    (host.sys / "net" / "wlp2s0" / "phy80211").mkdir(parents=True)

    assert host.lines()["Wi-Fi"] == "wlp2s0, band unknown (sudo apt-get install iw shows it)"


def test_an_unknown_option_is_refused(host):
    done = host.run("--enable")

    assert done.returncode == 2
    assert "unknown option: --enable" in done.stderr


# --- the provisioning's dry run


CHANGING = ("apt-get", "curl", "install", "chmod", "useradd", "usermod", "systemctl", "tee")


@pytest.fixture
def provision(tmp_path, repo_root, host):
    """``provision-host.sh --dry-run`` on the fake host, with every changing program a stub that
    records, except systemctl, which answers as on a system with nothing enabled."""
    record = tmp_path / "calls"
    for name in CHANGING:
        if name == "systemctl":
            continue
        stub = host.bin / name
        stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{record}"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    systemctl = host.bin / "systemctl"
    systemctl.write_text(f'#!/bin/sh\necho "systemctl $*" >> "{record}.systemctl"\nexit 1\n')
    systemctl.chmod(0o755)
    dpkg = host.bin / "dpkg"
    dpkg.write_text("#!/bin/sh\nexit 1\n")
    dpkg.chmod(0o755)

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        env = host.env() | {"PATH": f"{host.bin}:{os.environ['PATH']}"}
        done = subprocess.run(
            ["bash", str(repo_root / "scripts/provision-host.sh"), "--dry-run", *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        assert not record.exists(), f"the dry run called: {record.read_text()}"
        return done

    return run


def _step7(output: str) -> list[str]:
    lines = output.splitlines()
    start = lines.index("[9/9] Bluetooth, only for Bluetooth room sensors")
    end = lines.index("Dry run finished: nothing was changed.")
    return lines[start + 1 : end]


def test_without_the_option_an_adapter_is_left_alone(provision, host):
    """The decision of work package 36: an adapter is no reason to install BlueZ."""
    host.adapter("hci0")

    step = _step7(provision().stdout)

    assert step == [
        "  adapter hci0 (USB 8087:0a2a): left alone",
        "  (for Bluetooth room sensors: --bluetooth, docs/bluetooth-sensors.md)",
    ]


def test_without_the_option_and_without_an_adapter_nothing_is_to_do(provision):
    assert _step7(provision().stdout) == ["  no adapter: nothing to do"]


def test_with_the_option_the_dry_run_shows_the_whole_plan(provision, host, repo_root):
    host.adapter("hci0")

    step = _step7(provision("--bluetooth").stdout)

    source = repo_root / "scripts/systemd" / DROP_IN
    assert step[:6] == [
        "  would run: apt-get update",
        "  would run: apt-get install -y bluez",
        f"  would run: install -D -m 0644 {source} /etc/systemd/system/{DROP_IN}",
        "  would run: systemctl daemon-reload",
        "  would run: systemctl enable bluetooth.service",
        "  would run: systemctl restart bluetooth.service",
    ]
    assert "  Adapters:                    hci0 (USB 8087:0a2a)" in step
    assert step[-2:] == [
        "  Home Assistant reads the sensors once its container is given Bluetooth",
        '  (docs/bluetooth-sensors.md, "Bluetooth for Home Assistant")',
    ]


def test_the_script_copied_on_its_own_asks_for_the_option_again(tmp_path, repo_root, host):
    """The first run of install.md is the script copied to the server alone, which has neither the
    drop-in nor cave-bluetooth beside it; given --bluetooth, it says that the run from the
    checkout needs it again, since that run is the one that sets Bluetooth up."""
    alone = tmp_path / "alone" / "provision-host.sh"
    alone.parent.mkdir()
    alone.write_text((repo_root / "scripts/provision-host.sh").read_text())

    def step(*args: str) -> list[str]:
        done = subprocess.run(
            ["bash", str(alone), "--dry-run", *args],
            capture_output=True,
            text=True,
            env=host.env() | {"PATH": os.environ["PATH"]},
            check=True,
        )
        return _step7(done.stdout)

    skipped = (
        "  skipped: the script was copied on its own; the run from the checkout looks at Bluetooth"
    )
    assert step() == [skipped]
    assert step("--bluetooth") == [
        skipped,
        "  --bluetooth was given: give it again to the run from the checkout,",
        "  /opt/cave/scripts/provision-host.sh --bluetooth",
    ]


def test_the_option_is_in_the_usage(repo_root):
    done = subprocess.run(
        ["bash", str(repo_root / "scripts/provision-host.sh"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "--bluetooth  also set up Bluetooth for Bluetooth room sensors" in done.stdout


# --- the provisioning's Bluetooth step, run for real against stubs


def _function(script: str, name: str) -> str:
    body = script[script.index(f"{name}() {{") :]
    return body[: body.index("\n}\n") + 3]


class Provisioning:
    """``bluetooth_step`` and ``install_file`` of provision-host.sh, run by bash on their own, not
    as a dry run. apt-get, dpkg, install and systemctl are stubs that record their calls and keep
    what they did in files, so that a second run sees the first one's work."""

    def __init__(self, root: Path, repo_root: Path, host: Host) -> None:
        self.host = host
        self.repo_root = repo_root
        self.units = root / "etc-systemd-system"
        self.record = root / "provision-calls"
        state = host.state
        stubs = {
            "apt-get": f'echo "apt-get $*" >> "{self.record}"\n'
            f'[ "$1" = install ] && : > "{state}/bluez"\nexit 0\n',
            "dpkg": f'[ -e "{state}/bluez" ]\n',
            "install": f'echo "install $*" >> "{self.record}"\n'
            'mkdir -p "$(dirname "$5")" && cp "$4" "$5" && chmod "$3" "$5"\n',
            "systemctl": 'case "$1" in\n'
            # As systemd's: the state on stdout unless --quiet, success only for "enabled".
            f'  is-enabled) s=$(cat "{state}/enabled" 2>/dev/null || echo disabled)\n'
            '     [ "$2" = --quiet ] || echo "$s"\n'
            '     [ "$s" = enabled ] ;;\n'
            f'  is-active) [ "$(cat "{state}/active" 2>/dev/null)" = active ] ;;\n'
            f'  show) cat "{state}/execstart" 2>/dev/null ;;\n'
            f'  *) echo "systemctl $*" >> "{self.record}"\n'
            '     case "$1" in\n'
            # systemctl enable refuses a masked unit (masked or masked-runtime), and so fails the
            # step under set -e.
            f'       enable) case "$(cat "{state}/enabled" 2>/dev/null)" in\n'
            "                 masked*) exit 1 ;;\n"
            "               esac\n"
            f'               echo enabled > "{state}/enabled" ;;\n'
            f'       restart) echo active > "{state}/active" ;;\n'
            "     esac ;;\n"
            "esac\n",
        }
        for name, body in stubs.items():
            stub = host.bin / name
            stub.write_text("#!/bin/sh\n" + body)
            stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    def run(self, *, asked: bool) -> tuple[list[str], list[str]]:
        script = (self.repo_root / "scripts/provision-host.sh").read_text()
        mine = f"{pwd.getpwuid(os.getuid()).pw_name}:{grp.getgrgid(os.getgid()).gr_name}"
        prelude = (
            f"set -euo pipefail\nDRY_RUN=0\nBLUETOOTH={1 if asked else 0}\nchanged=0\n"
            f"HOST_OWNER={mine}\n"
            f"UNITS_DIR={self.repo_root}/scripts/systemd\nHOST_DIR={self.repo_root}/scripts/host\n"
            f"SYSTEM_UNITS={self.units}\nBLUETOOTH_DROP_IN={DROP_IN}\n"
            "say() { printf '%s\\n' \"$*\"; }\n"
            'run() { "$@"; }\n'
            # macOS's stat has no -c: GNU's format (the server's) translated to BSD's.
            "if ! command stat -c %a / >/dev/null 2>&1; then\n"
            "  stat() {\n"
            "    local format=${2//%U/%Su}; format=${format//%G/%Sg}; format=${format//%a/%Lp}\n"
            '    command stat -f "$format" "$3"\n'
            "  }\n"
            "fi\n"
        )
        body = _function(script, "install_file") + _function(script, "bluetooth_step")
        if self.record.exists():
            self.record.unlink()
        done = subprocess.run(
            ["bash", "-c", prelude + body + "bluetooth_step\n"],
            capture_output=True,
            text=True,
            env=self.host.env() | {"PATH": f"{self.host.bin}:{os.environ['PATH']}"},
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        calls = self.record.read_text().splitlines() if self.record.exists() else []
        return done.stdout.splitlines(), calls

    @property
    def drop_in(self) -> Path:
        return self.units / DROP_IN


@pytest.fixture
def provisioning(tmp_path, repo_root, host):
    return Provisioning(tmp_path, repo_root, host)


def _install_calls(provisioning: Provisioning) -> list[str]:
    source = provisioning.repo_root / "scripts/systemd" / DROP_IN
    return [
        "apt-get update",
        "apt-get install -y bluez",
        f"install -D -m 0644 {source} {provisioning.drop_in}",
        "systemctl daemon-reload",
        "systemctl enable bluetooth.service",
        "systemctl restart bluetooth.service",
    ]


def test_an_adapter_without_the_option_changes_nothing(provisioning, host):
    host.adapter("hci0")

    output, calls = provisioning.run(asked=False)

    assert calls == []
    assert output[0] == "  adapter hci0 (USB 8087:0a2a): left alone"
    assert not provisioning.drop_in.exists()


def test_asked_it_installs_bluez_and_starts_it_with_passive_scanning_then_has_nothing_to_do(
    provisioning, host, repo_root
):
    host.adapter("hci0")

    output, calls = provisioning.run(asked=True)

    assert calls == _install_calls(provisioning)
    source = repo_root / "scripts/systemd" / DROP_IN
    assert provisioning.drop_in.read_text() == source.read_text()
    assert "--experimental" in provisioning.drop_in.read_text()

    output, calls = provisioning.run(asked=True)

    assert calls == []
    assert output[:4] == [
        "  bluez: installed",
        f"  {provisioning.drop_in}: up to date",
        "  bluetooth.service: enabled",
        "  bluetooth.service: running",
    ]


def test_once_set_up_a_run_without_the_option_keeps_it_and_puts_a_changed_drop_in_back(
    provisioning, host
):
    host.adapter("hci0")
    provisioning.run(asked=True)

    output, calls = provisioning.run(asked=False)
    assert calls == []
    assert f"  {provisioning.drop_in}: up to date" in output

    provisioning.drop_in.write_text("[Service]\nExecStart=\nExecStart=/usr/sbin/bluetoothd\n")
    _output, calls = provisioning.run(asked=False)

    assert calls == [
        f"install -D -m 0644 {provisioning.repo_root}/scripts/systemd/{DROP_IN} "
        f"{provisioning.drop_in}",
        "systemctl daemon-reload",
        "systemctl restart bluetooth.service",  # so that the experimental interfaces count
    ]
    assert "--experimental" in provisioning.drop_in.read_text()


def test_asked_without_an_adapter_it_installs_and_enables_but_starts_nothing(provisioning):
    output, calls = provisioning.run(asked=True)

    assert "systemctl enable bluetooth.service" in calls
    assert not [call for call in calls if "restart" in call or "start " in call]
    assert (
        "  no adapter: bluetooth.service starts once one is there (a USB adapter plugged in)"
        in output
    )


def test_a_stopped_bluetooth_service_is_started(provisioning, host):
    host.adapter("hci0")
    provisioning.run(asked=True)
    (host.state / "active").write_text("inactive\n")

    _output, calls = provisioning.run(asked=False)

    assert calls == ["systemctl restart bluetooth.service"]


def test_a_disabled_bluetooth_service_is_enabled_again(provisioning, host):
    host.adapter("hci0")
    provisioning.run(asked=True)
    (host.state / "enabled").write_text("disabled\n")

    _output, calls = provisioning.run(asked=True)

    assert calls == ["systemctl enable bluetooth.service"]


def test_switched_off_as_the_guide_says_a_run_without_the_option_leaves_it_off(provisioning, host):
    """docs/bluetooth-sensors.md, part 7, way 3: the service disabled and stopped, and the drop-in
    removed. A later run without the option then neither enables nor starts it; one with the
    option sets it up again."""
    host.adapter("hci0")
    provisioning.run(asked=True)
    (host.state / "enabled").write_text("disabled\n")
    (host.state / "active").write_text("inactive\n")
    provisioning.drop_in.unlink()

    output, calls = provisioning.run(asked=False)

    assert calls == []
    assert output[0] == "  adapter hci0 (USB 8087:0a2a): left alone"

    _output, calls = provisioning.run(asked=True)

    assert calls == _install_calls(provisioning)[2:]  # bluez is still there


def test_a_masked_bluetooth_service_is_left_masked_and_provisioning_goes_on(provisioning, host):
    """systemctl enable fails on a masked unit; under set -e that would end provisioning with no
    word of why. The step says so instead, changes nothing and finishes."""
    host.adapter("hci0")
    provisioning.run(asked=True)
    (host.state / "enabled").write_text("masked\n")
    (host.state / "active").write_text("inactive\n")

    for asked in (False, True):
        output, calls = provisioning.run(asked=asked)

        assert calls == []
        assert "  bluetooth.service is masked: left as it is, neither enabled nor started" in output
        assert output[-1] == '  (docs/bluetooth-sensors.md, "Bluetooth for Home Assistant")'


def test_a_service_masked_until_the_next_boot_is_left_masked_too(provisioning, host):
    """``systemctl mask --runtime`` makes ``is-enabled`` say ``masked-runtime``, and enable fails
    on it as on ``masked``."""
    host.adapter("hci0")
    provisioning.run(asked=True)
    (host.state / "enabled").write_text("masked-runtime\n")
    (host.state / "active").write_text("inactive\n")

    for asked in (False, True):
        output, calls = provisioning.run(asked=asked)

        assert calls == []
        assert (
            "  bluetooth.service is masked until the next boot: left as it is, neither enabled "
            "nor started" in output
        )
        hint = "  (to use Bluetooth: sudo systemctl unmask --runtime bluetooth.service, or reboot,"
        assert hint in output
        assert output[-1] == '  (docs/bluetooth-sensors.md, "Bluetooth for Home Assistant")'


def test_the_step_ends_with_the_report_and_what_is_left(provisioning, host):
    host.adapter("hci0")

    output, _calls = provisioning.run(asked=True)

    assert any(line.startswith("  Adapters:") and "hci0 (USB 8087:0a2a)" in line for line in output)
    assert any(line.startswith("  Home Assistant's container:") for line in output)
    assert output[-1] == '  (docs/bluetooth-sensors.md, "Bluetooth for Home Assistant")'


def test_the_drop_in_switches_on_the_experimental_interfaces_and_nothing_else(repo_root):
    """BlueZ 5.82 creates org.bluez.AdvertisementMonitorManager1, which Home Assistant's passive
    scanning needs, only with its experimental interfaces (src/adapter.c); the drop-in replaces
    ExecStart and sets nothing else."""
    lines = [
        line
        for line in (repo_root / "scripts/systemd" / DROP_IN).read_text().splitlines()
        if line and not line.startswith("#")
    ]

    assert lines == [
        "[Service]",
        "ExecStart=",
        "ExecStart=/usr/libexec/bluetooth/bluetoothd --experimental",
    ]
