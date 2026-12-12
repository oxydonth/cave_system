"""The update record's commits reach Git only as full hashes.

``update`` writes into the record only what ``git rev-parse --verify`` printed, and only root
writes the record; a value that is anything else means a damaged record. It is then read as a
damaged file is (``could not be read ...; starting afresh``), so that no such value ever reaches
``git checkout``, ``git show`` or ``git diff``, where one beginning with ``-`` would be an option.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from cave_ops.commands import _update_state

GOOD = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def record(**changes: Any) -> dict[str, Any]:
    """A record as ``update`` writes it in the middle of a switch, with ``changes`` applied by
    place (``switch.from_commit`` and so on)."""
    raw: dict[str, Any] = {
        "switch": {
            "phase": _update_state.SWITCHING,
            "from_commit": GOOD,
            "from_label": "v2026.11.14.1",
            "to_release": "v2026.11.15.1",
            "to_commit": OTHER,
        },
        "failed": {},
        "previous": {"release": "v2026.11.13.1", "commit": OTHER},
        "last_switch": {"release": "v2026.11.14.1", "commit": GOOD},
    }
    for place, value in changes.items():
        outer, inner = place.split(".")
        raw[outer][inner] = value
    return raw


def write(ctx: Any, raw: dict[str, Any]) -> None:
    path = _update_state.state_file(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw), encoding="utf-8")


def test_a_record_with_full_hashes_is_read_as_it_is(ctx):
    write(ctx, record())

    loaded = _update_state.load(ctx)

    assert loaded.problem is None
    assert loaded.switch is not None
    assert (loaded.switch.from_commit, loaded.switch.to_commit) == (GOOD, OTHER)
    assert loaded.previous == {"release": "v2026.11.13.1", "commit": OTHER}
    assert loaded.last_switch == {"release": "v2026.11.14.1", "commit": GOOD}


def test_a_record_without_a_switch_or_a_previous_release_needs_no_commit(ctx):
    write(ctx, {"failed": {}, "previous": {"release": "v2026.11.13.1"}})

    loaded = _update_state.load(ctx)

    assert loaded.problem is None
    assert loaded.switch is None
    assert loaded.previous == {"release": "v2026.11.13.1"}


PLACES = ["switch.from_commit", "switch.to_commit", "previous.commit", "last_switch.commit"]
NOT_COMMITS = [
    "--orphan=planted",
    "-p",
    "HEAD",
    "v2026.11.15.1",
    GOOD[:7],
    GOOD + "0",
    GOOD.upper(),
    f"{GOOD}\n",
    f" {GOOD}",
    None,
    40,
]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("value", NOT_COMMITS, ids=repr)
def test_a_commit_that_is_not_a_full_hash_makes_the_record_unreadable(ctx, place, value):
    write(ctx, record(**{place: value}))

    loaded = _update_state.load(ctx)

    assert loaded.problem is not None
    assert f"({place} is not a full commit hash); starting afresh" in loaded.problem
    assert loaded.switch is None
    assert loaded.previous is None
    assert loaded.last_switch is None


def test_a_switch_without_its_commit_is_unreadable_too(ctx):
    raw = record()
    del raw["switch"]["to_commit"]
    write(ctx, raw)

    loaded = _update_state.load(ctx)

    assert loaded.problem is not None
    assert "switch.to_commit is not a full commit hash" in loaded.problem
    assert loaded.switch is None


def test_an_option_in_the_record_never_reaches_git(server, run_cave, ctx, fake_runner):
    """The whole run: a switch in flight whose commit is an option of ``git checkout``."""
    head_before = server.runner.run(["git", "rev-parse", "HEAD"], cwd=server.root).stdout
    write(ctx, record(**{"switch.from_commit": "--orphan=planted"}))

    result = run_cave("update", "--recover")

    planted = [call.args for call in fake_runner.calls if "--orphan=planted" in call.args]
    assert planted == []
    assert "switch.from_commit is not a full commit hash" in result.err
    branches = server.runner.run(["git", "branch", "--list", "planted"], cwd=server.root)
    assert branches.stdout.strip() == ""
    head_after = server.runner.run(["git", "rev-parse", "HEAD"], cwd=server.root).stdout
    assert head_after == head_before
