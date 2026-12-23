"""docs/offsite.md gives the steps after a loss in the order a person needs them, and says how to
switch the option off; README.md lists the guide as a paragraph of its own."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def section(title: str) -> str:
    text = (ROOT / "docs" / "offsite.md").read_text()
    assert f"\n## {title}\n" in text
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_the_worst_day_is_told_in_the_order_it_is_done_in():
    text = section("After a loss: restore on a new machine")
    steps = [
        "revoke the old access",
        "do **not** run\n`./cave init`",
        "Prepare the hardware, before the restore",
        "Bluetooth",
        "provision-host.sh --offsite",
        "--import-key",
        "offsite --list",
        "offsite --fetch",
        "./cave restore",
        "sudo -u cave ./cave init",
        "--new-key",
    ]

    positions = [text.index(step) for step in steps]

    assert positions == sorted(positions)
    assert "**current one last**" in text
    assert "--name" in text
    assert "do not simply take the newest file" in text


def test_switching_off_removes_what_the_provisioning_keeps_up():
    text = section("Switching it off")
    script = (ROOT / "scripts" / "provision-host.sh").read_text()
    units = script.split('OFFSITE_UNIT_FILES="', 1)[1].split('"', 1)[0].split()

    assert units
    for unit in units:
        assert f"/etc/systemd/system/{unit}" in text
    assert "systemctl disable --now cave-offsite.timer" in text
    assert "daemon-reload" in text


def test_the_guide_has_a_paragraph_of_its_own_in_the_readme():
    lines = (ROOT / "README.md").read_text().split("\n")
    at = next(number for number, line in enumerate(lines) if "(docs/offsite.md)" in line)
    while lines[at - 1] and not lines[at].startswith("Optional"):
        at -= 1

    assert lines[at - 1] == ""
