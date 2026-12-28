"""tests/server/options.py and options.sh: the home with options of the server rehearsal. That
the files of options/ are valid, load and keep their stores is home/test_home.py."""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cave_ops import integrations

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("rehearsal_options_judge", HERE / "options.py")
assert _spec is not None
assert _spec.loader is not None
options = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(options)

NAMES = [row.name for row in integrations.ROWS]


def test_every_optional_file_has_a_sample_and_a_way_to_judge_it() -> None:
    """A new row of the table fails here until the rehearsal has its file."""
    assert sorted(path.name for path in options.OPTIONS.glob("*.yaml")) == sorted(
        [*NAMES, "heating.yaml"]
    )
    components = {row.key for row in integrations.components()}
    others = {row.key for row in integrations.ROWS} - components
    assert set(options.MARKS) == components
    assert others == {*options.AUTOMATIONS, "plan"}
    assert f"name: {options.PLAN_FLOOR}" in (options.OPTIONS / "plan.yaml").read_text()


def stores() -> dict[str, Any]:
    return {
        "cave_costs.readings": {
            "ledger": {"readings": [{"radiator": "office_window", "value": "1234"}]}
        },
        "cave_garage.arrival_opening": {"on": True},
        "cave_cooling.care": {"care": {"office": {"filter": {"since": 5.0}}}},
        "cave_laundry.care": {"care": {"washing_machine": {"drum": {"since": 6.0}}}},
        "cave_parcels": {"mailbox_since": "2026-01-02T03:04:05+00:00"},
        "cave_bins": {"evening": "2020-01-01"},
        "cave_dwd": {"events": [{"start": "2099-01-01T00:00:00+00:00"}]},
        "cave_batteries": {
            "batteries": {"sensor.hallway_motion_battery": {"days": [["2026-01-02", 73.0]]}}
        },
    }


def home() -> tuple[dict[str, Any], str]:
    """A home in which everything is in effect, and its cave status."""
    snapshot = {
        "files": {name: {"edited": "a", "applied": "a"} for name in NAMES},
        "entries": {row.component: ["loaded"] for row in integrations.components()},
        "entities": [
            {"platform": row.component, "unique_id": "x", "state": "off"}
            for row in integrations.components()
        ]
        + [
            {"platform": "automation", "unique_id": f"of_{k}", "state": "on"}
            for k in options.AUTOMATIONS
        ],
        "automations": {key: [f"of_{key}"] for key in options.AUTOMATIONS},
        "plan": f"title: {options.PLAN_FLOOR}",
        "stores": stores(),
    }
    status = "\n".join(
        f"{row.name}:  applied, no changes since" for row in integrations.ROWS if row.stay
    )
    return snapshot, status


def test_a_home_with_everything_has_no_problem() -> None:
    snapshot, status = home()

    assert options.judge(snapshot, status, copy.deepcopy(snapshot)) == []


@pytest.mark.parametrize("row", integrations.ROWS, ids=lambda row: row.key)
def test_each_row_is_judged_for_itself(row: integrations.Integration) -> None:
    """Without its applied copy, and without what shows that it is in effect."""
    snapshot, status = home()
    del snapshot["files"][row.name]["applied"]
    assert [p.split(":")[0] for p in options.judge(snapshot, status)] == [row.name]

    snapshot, status = home()
    if row.component is not None:
        snapshot["entries"][row.component] = ["setup_error"]
    elif row.key in options.AUTOMATIONS:
        snapshot["entities"] = [
            {**e, "state": "unavailable"} if e["unique_id"] == f"of_{row.key}" else e
            for e in snapshot["entities"]
        ]
    else:
        snapshot["plan"] = ""
    assert [p.split(":")[0] for p in options.judge(snapshot, status)] == [row.name]


@pytest.mark.parametrize("row", integrations.components(), ids=lambda row: row.key)
def test_an_integration_needs_an_entity_that_is_available(row: integrations.Integration) -> None:
    snapshot, status = home()
    for entity in snapshot["entities"]:
        if entity["platform"] == row.component:
            entity["state"] = "unavailable"

    assert options.judge(snapshot, status) == [
        f"{row.name}: no entity of {row.component} is available"
    ]


def test_an_automation_file_that_was_not_made_is_a_problem() -> None:
    snapshot, status = home()
    del snapshot["automations"]["tv"]

    assert options.judge(snapshot, status) == ["tv.yaml: the generator made no automation"]


@pytest.mark.parametrize("row", integrations.components(), ids=lambda row: row.key)
def test_a_store_that_lost_or_changed_its_value_is_a_problem(
    row: integrations.Integration,
) -> None:
    before, status = home()
    changed = copy.deepcopy(before)
    values = changed["stores"]
    {
        "costs": lambda: values["cave_costs.readings"]["ledger"]["readings"].append(
            {"radiator": "office_window", "value": "1235"}
        ),
        "garage": lambda: values["cave_garage.arrival_opening"].update(on=False),
        "cooling": lambda: values["cave_cooling.care"]["care"]["office"]["filter"].update(since=9),
        "laundry": lambda: values["cave_laundry.care"]["care"]["washing_machine"]["drum"].update(
            since=9
        ),
        "parcels": lambda: values["cave_parcels"].update(mailbox_since="2027-01-01"),
        "bins": lambda: values["cave_bins"].update(evening="2027-01-01"),
        "dwd": lambda: values["cave_dwd"]["events"][0].update(start="2027-01-01"),
        "batteries": lambda: values["cave_batteries"]["batteries"][
            "sensor.hallway_motion_battery"
        ].update(days=[["2027-01-01", 1.0]]),
    }[row.key]()

    assert [p.split(":")[0] for p in options.judge(changed, status, before)] == [row.name]

    lost = copy.deepcopy(before)
    lost["stores"] = {}
    assert f"{row.name}: the store has no mark" in options.judge(lost, status)


def test_after_a_restore_the_arrival_switch_is_off_and_nothing_else_differs() -> None:
    before, status = home()
    restored = copy.deepcopy(before)
    del restored["stores"]["cave_garage.arrival_opening"]

    assert options.judge(restored, status, before, restored=True) == []
    assert options.judge(before, status, before, restored=True) == [
        "garage.yaml: arrival opening is still on after a restore"
    ]


@pytest.mark.parametrize("row", [r for r in integrations.ROWS if r.stay], ids=lambda r: r.key)
def test_cave_status_has_to_say_applied_for_each_file(row: integrations.Integration) -> None:
    snapshot, status = home()
    changed = status.replace(
        f"{row.name}:  applied, no changes since",
        f"{row.name}:  changed since it was last applied",
    )

    assert options.judge(snapshot, changed) == [
        f"{row.name}: cave status does not say: applied, no changes since"
    ]


def test_taking_the_options_out_removes_every_file_and_puts_the_one_room_back(
    tmp_path: Path,
) -> None:
    """take_out_the_options of options.sh, with the machine stood in for."""
    script = f"""
      set -eu
      SERVER_TESTS={HERE}
      state_dir() {{ echo /state; }}
      vm() {{ printf '%s\\n' "$1"; }}
      . {HERE / "options.sh"}
      take_out_the_options
    """
    said = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=True, cwd=tmp_path
    ).stdout

    removed = next(line for line in said.splitlines() if " rm -f -- " in line).split(" -- ")[1]
    assert removed.split() == [f"/state/homeassistant/cave/{name}" for name in NAMES]
    assert "golden/one_room/heating.yaml /state/homeassistant/cave/heating.yaml" in said


def shell(tmp_path: Path, body: str) -> subprocess.CompletedProcess[str]:
    """``body`` with options.sh sourced, the machine stood in for."""
    script = f"""
      set -u
      SERVER_TESTS={HERE} FACTS={tmp_path}
      wait_until() {{ echo waited "$@"; }}
      . {HERE / "options.sh"}
      {body}
    """
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=tmp_path)


def test_without_a_baseline_the_check_says_so_at_once(tmp_path: Path) -> None:
    done = shell(tmp_path, "the_options_hold --restored")

    assert done.returncode == 1
    assert done.stdout == "no baseline: the check in part backup failed\n"


def test_with_a_baseline_the_check_judges_against_it(tmp_path: Path) -> None:
    (tmp_path / "options-before.json").write_text("{}")

    done = shell(tmp_path, "the_options_hold --restored")

    assert done.stdout == (
        f"waited 120 5 options_judged --before {tmp_path}/options-before.json --restored\n"
    )


@pytest.mark.parametrize(("readings", "status"), [(1, 1), (2, 0), (0, 1)])
def test_a_later_reading_has_to_be_in_the_store(tmp_path: Path, readings: int, status: int) -> None:
    def written(name: str, count: int) -> Path:
        ledger = {
            "readings": [{"radiator": "office_window", "value": str(n)} for n in range(count)]
        }
        path = tmp_path / name
        path.write_text(json.dumps({"stores": {"cave_costs.readings": {"ledger": ledger}}}))
        return path

    before, now = written("before.json", 1), written("now.json", readings)

    assert options.main(["changed", str(before), str(now)]) == status


@pytest.mark.parametrize(("recorded", "status"), [("yes", 0), ("no", 1)])
def test_a_later_reading_needs_nothing_of_the_part_backup(
    tmp_path: Path, recorded: str, status: int
) -> None:
    """There is no options-before.json here, as after a failed check in that part."""
    for count in (0, 1):
        readings = [{"radiator": "office_window", "value": "1"}] * count
        (tmp_path / f"home-{count}.json").write_text(
            json.dumps({"stores": {"cave_costs.readings": {"ledger": {"readings": readings}}}})
        )

    done = shell(
        tmp_path,
        f"""REHEARSAL_DIR={tmp_path}/run; mkdir "$REHEARSAL_DIR"; home=home-0.json
        ha() {{
          if [ "$1" = options ]; then cat "$home"
          elif [ {recorded} = yes ]; then home=home-1.json; fi
        }}
        record_a_later_reading""",
    )

    assert done.returncode == status, done.stderr
    assert "Traceback" not in done.stderr
