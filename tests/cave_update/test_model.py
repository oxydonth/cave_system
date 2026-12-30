"""The pure rules of cave_update (``model.py``), without Home Assistant: the two files, the
request, and what the entry shows (concept section 4.6)."""

from __future__ import annotations

import json
import os
import re
import string
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from custom_components.cave_update import model
from tests.cave_update.fakes import as_read

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
INSTALLED = "v2026.12.03.1"
LATEST = "v2026.12.03.2"
COMMAND = "sudo /opt/cave/scripts/provision-host.sh"
RESTARTS = "Installing restarts Home Assistant for about a minute; this page reconnects by itself."


def utc(moment: datetime) -> datetime:
    """Local time for the summary, here UTC, so that the texts are fixed."""
    return moment.astimezone(UTC)


def release_data(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "format": 1,
        "written": NOW.isoformat(),
        "checked": NOW.isoformat(),
        "installed": INSTALLED,
        "latest": LATEST,
        "failed": [],
        "notes": ["WP34: the update in Home Assistant (#74)"],
        "notes_url": "https://github.com/oxydonth/cave_system/releases/tag/v2026.12.03.2",
        "auto_update": True,
        "button": {"state": "ready", "concerned": []},
        "run": None,
        "restarts": ["homeassistant", "mosquitto"],
    }
    data.update(changes)
    return data


def release(**changes: Any) -> model.Release:
    return model.parse_release(json.dumps(release_data(**changes)).encode())


def last(**fields: Any) -> model.LastRequest:
    data: dict[str, Any] = {
        "format": 1,
        "id": "a" * 32,
        "kind": "install",
        "release": LATEST,
        "taken": NOW.isoformat(),
        "waiting": None,
        "outcome": "accepted",
        "message": "",
        "newer": None,
        "ended": None,
        "written": NOW.isoformat(),
    }
    data.update(fields)
    found = model.parse_last_request(json.dumps(data).encode())
    assert found is not None
    return found


def run(stage: str, since: datetime = NOW) -> dict[str, Any]:
    return {"kind": "nightly", "id": None, "stage": stage, "since": since.isoformat()}


# --- the release file -------------------------------------------------------------------------


def test_a_complete_release_file_is_read_with_every_key() -> None:
    found = release(
        failed=[{"release": "v2026.12.03.3", "time": "2026-12-03 09:00 UTC"}],
        button={"state": "missing", "concerned": ["cave-update-request.path"]},
        run=run("preparing"),
    )
    assert found.installed == INSTALLED
    assert found.latest == LATEST
    assert found.failed == ("v2026.12.03.3",)
    assert found.notes == ("WP34: the update in Home Assistant (#74)",)
    assert found.notes_url.endswith("/v2026.12.03.2")
    assert found.auto_update is True
    assert found.button == "missing"
    assert found.concerned == ("cave-update-request.path",)
    assert found.run == model.Run("nightly", None, "preparing", NOW)
    assert found.written == NOW


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        (b"\xff\xfe", "not JSON"),
        (b"{", "not JSON"),
        (b"[]", "not one JSON object"),
        (json.dumps(release_data(format=2)).encode(), "of an unknown format"),
        (json.dumps(release_data(format=True)).encode(), "of an unknown format"),
        (json.dumps(release_data(format="1")).encode(), "of an unknown format"),
        (
            json.dumps({k: v for k, v in release_data().items() if k != "run"}).encode(),
            "incomplete: no run",
        ),
        (json.dumps(release_data(auto_update="yes")).encode(), "incomplete"),
        (json.dumps(release_data(button={"state": "fine"})).encode(), "incomplete"),
        (json.dumps(release_data(installed="main")).encode(), "incomplete"),
        (json.dumps(release_data(latest="v2026.12.03.2\n")).encode(), "incomplete"),
        # Digits of another script, which ``\d`` would take (review N5).
        (json.dumps(release_data(latest="v2026.12.03.2\u0662")).encode(), "incomplete"),
        (json.dumps(release_data(notes=[1])).encode(), "incomplete"),
        (json.dumps(release_data(notes_url=None)).encode(), "incomplete"),
        (json.dumps(release_data(failed=["v2026.12.03.3"])).encode(), "incomplete"),
        (json.dumps(release_data(written="2026-12-03T10:00:00")).encode(), "incomplete"),
        (json.dumps(release_data(run=run("dancing"))).encode(), "incomplete"),
        (json.dumps(release_data(run={**run("starting"), "id": "x"})).encode(), "incomplete"),
    ],
)
def test_a_release_file_that_is_not_complete_is_a_problem(raw: bytes, problem: str) -> None:
    with pytest.raises(model.FileProblem, match=f"^{re.escape(problem)}"):
        model.parse_release(raw)


def test_a_missing_release_file_is_no_problem_but_nothing_set_up(tmp_path: Path) -> None:
    files = model.read_files(tmp_path, tmp_path)
    assert files == model.Files()
    assert model.needs_repair(files) is True
    assert model.not_set_up_reason(files) == "no release file"


def test_an_unreadable_release_file_is_a_problem(tmp_path: Path) -> None:
    (tmp_path / "release.json").mkdir()
    files = model.read_files(tmp_path, tmp_path)
    assert files.problem is not None
    assert files.problem.startswith("cannot be read")
    assert model.summary(files, model.Memory(), NOW, utc) is None
    assert model.needs_repair(files) is None


@pytest.mark.parametrize(
    "raw",
    [b"{}", b"[]", b"nonsense", b'{"format": 1, "kind": "install", "outcome": "x"}'],
)
def test_a_last_request_that_cannot_be_read_counts_as_none(raw: bytes) -> None:
    assert model.parse_last_request(raw) is None


# --- the request ------------------------------------------------------------------------------


def test_a_request_has_exactly_its_keys() -> None:
    install = model.new_request("install", LATEST, "b" * 32, NOW)
    assert set(install) == {"format", "kind", "release", "id", "requested_at", "user"}
    assert install["format"] == 1
    assert type(install["format"]) is int
    assert install["kind"] == "install"
    assert install["release"] == LATEST
    assert re.fullmatch(r"[0-9a-f]{32}", install["id"])
    assert install["requested_at"] == "2026-12-03T10:00:00+00:00"
    assert install["user"] == "b" * 32
    check = model.new_request("check", LATEST, "not a user id", NOW)
    assert check["release"] is None
    assert check["user"] is None
    assert check["id"] != install["id"]


def test_a_request_is_written_whole_and_never_over_another(tmp_path: Path) -> None:
    first = model.new_request("check", None, None, NOW)
    assert model.write_request(tmp_path, first) is True
    assert os.listdir(tmp_path) == ["request.json"]  # the temporary name is gone
    assert json.loads((tmp_path / "request.json").read_text()) == first
    second = model.new_request("install", LATEST, None, NOW)
    assert model.write_request(tmp_path, second) is False
    assert json.loads((tmp_path / "request.json").read_text()) == first
    assert os.listdir(tmp_path) == ["request.json"]


def test_withdrawal_is_exact(tmp_path: Path) -> None:
    mine = model.new_request("install", LATEST, None, NOW)
    model.write_request(tmp_path, mine)
    assert model.withdraw(tmp_path, "c" * 32) is None  # another's: left alone
    assert (tmp_path / "request.json").exists()
    assert model.withdraw(tmp_path, mine["id"]) is True
    assert not (tmp_path / "request.json").exists()
    assert model.withdraw(tmp_path, mine["id"]) is False  # taken: the server renamed it


@pytest.mark.parametrize("what", ["fifo", "link", "directory"])
def test_whatever_waits_is_looked_at_without_following_or_waiting(
    tmp_path: Path, what: str
) -> None:
    """A FIFO put there from inside the container must not hold the reading thread (which an
    open for reading would, until a writer came), and a link must not be followed."""
    target = tmp_path / "request.json"
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"id": "d" * 32}))
    if what == "fifo":
        os.mkfifo(target)
    elif what == "link":
        target.symlink_to(other)
    else:
        target.mkdir()
    # In a thread of its own, so that a reading that waits fails the test instead of holding it.
    found: list[str | None] = []
    reader = threading.Thread(
        target=lambda: found.append(model.waiting_request(tmp_path)), daemon=True
    )
    reader.start()
    reader.join(5)
    assert found == [""]
    assert model.withdraw(tmp_path, "e" * 32) is None  # not this integration's: left alone


def test_only_the_start_of_a_large_request_is_read(tmp_path: Path) -> None:
    (tmp_path / "request.json").write_text(json.dumps({"id": "f" * 32, "pad": "x" * 4096}))
    assert model.waiting_request(tmp_path) == ""
    (tmp_path / "request.json").write_text(json.dumps({"id": "f" * 32}))
    assert model.waiting_request(tmp_path) == "f" * 32


def test_a_request_older_than_ten_minutes_is_removed_and_a_younger_one_left(
    tmp_path: Path,
) -> None:
    target = tmp_path / "request.json"
    target.write_text("{}")
    young = NOW - timedelta(minutes=9)
    os.utime(target, (young.timestamp(), young.timestamp()))
    assert model.remove_old_request(tmp_path, NOW) is False
    assert target.exists()
    old = NOW - timedelta(minutes=11)
    os.utime(target, (old.timestamp(), old.timestamp()))
    stray = tmp_path / ".request-abc.tmp"
    stray.write_text("{")
    os.utime(stray, (old.timestamp(), old.timestamp()))
    other = tmp_path / "something.json"
    other.write_text("{}")
    os.utime(other, (old.timestamp(), old.timestamp()))
    assert model.remove_old_request(tmp_path, NOW) is True
    assert sorted(os.listdir(tmp_path)) == ["something.json"]


# --- progress ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stage", "percent"),
    [
        ("checking", 10),
        ("preparing", 30),
        ("switching", 60),
        ("starting", 80),
        ("rolling-back", 90),
    ],
)
def test_a_run_shows_its_stage_and_percentage(stage: str, percent: int) -> None:
    files = model.Files(release(run=run(stage, NOW - timedelta(minutes=3))))
    memory = model.Memory()
    assert model.in_progress(files, memory, NOW) is True
    assert model.stage(files, memory, NOW) == stage
    assert model.percentage(files, memory, NOW) == percent


def moving(**changes: Any) -> dict[str, Any]:
    """A run at ``preparing`` whose step takes the bar from 20 to 60 in about 100 seconds."""
    progress = {"from": 20, "to": 60.0, "since": NOW.isoformat(), "seconds": 100} | changes
    return {**run("preparing", NOW - timedelta(minutes=1)), "progress": progress}


@pytest.mark.parametrize(
    ("seconds", "percent"), [(-5, 20), (0, 20), (25, 30), (50, 40), (80, 52), (100, 57), (4000, 60)]
)
def test_the_bar_moves_with_the_time_and_never_past_the_end_of_the_step(
    seconds: int, percent: int
) -> None:
    files = model.Files(release(run=moving()))
    assert model.percentage(files, model.Memory(), NOW + timedelta(seconds=seconds)) == percent


def test_the_bar_still_moves_in_a_step_that_takes_longer_and_never_goes_back() -> None:
    files = model.Files(release(run=moving()))
    shown = [
        model.percentage(files, model.Memory(), NOW + timedelta(seconds=at)) or 0
        for at in range(0, 300, 5)
    ]
    assert shown == sorted(shown)
    assert shown[80 // 5] < shown[100 // 5] < shown[140 // 5]


def test_a_run_under_way_is_never_shown_as_finished() -> None:
    files = model.Files(release(run=moving(**{"from": 100, "to": 100})))
    assert model.percentage(files, model.Memory(), NOW) == 99


@pytest.mark.parametrize(
    "changes",
    [
        {"from": None},
        {"from": True},
        {"from": -1},
        {"from": 61},
        {"to": 101},
        {"to": "60"},
        {"to": float("nan")},
        {"seconds": 0},
        {"seconds": float("inf")},
        {"seconds": 10**400},
        {"since": "yesterday"},
        {"since": None},
    ],
)
def test_a_progress_that_is_none_leaves_the_stage_and_the_entry(changes: dict[str, Any]) -> None:
    files = model.Files(release(run=moving(**changes)))
    assert model.percentage(files, model.Memory(), NOW) == 30


def test_an_install_that_waits_for_the_lock_is_in_progress_at_zero() -> None:
    files = model.Files(release(), last=last(outcome="accepted", waiting="a backup"))
    memory = model.Memory()
    assert model.in_progress(files, memory, NOW) is True
    assert model.stage(files, memory, NOW) == "waiting"
    assert model.percentage(files, memory, NOW) == 0
    text = model.summary(files, memory, NOW, utc)
    assert text is not None
    assert "Install of v2026.12.03.2 waits for a backup." in text


def test_an_own_install_that_waits_to_be_taken_is_in_progress() -> None:
    files = model.Files(release(), waiting_id="d" * 32)
    memory = model.Memory(pending_install="d" * 32)
    assert model.in_progress(files, memory, NOW) is True
    assert model.stage(files, memory, NOW) == "waiting"


def test_a_check_is_a_stage_but_no_progress() -> None:
    files = model.Files(release(), last=last(kind="check", release=None, outcome="checking"))
    memory = model.Memory()
    assert model.in_progress(files, memory, NOW) is False
    assert model.percentage(files, memory, NOW) is None
    assert model.stage(files, memory, NOW) == "checking"
    assert model.busy(files, memory, NOW) is True


def test_idle_is_not_in_progress_and_false_not_none() -> None:
    files = model.Files(release())
    assert model.in_progress(files, model.Memory(), NOW) is False
    assert model.stage(files, model.Memory(), NOW) is None
    assert model.busy(files, model.Memory(), NOW) is False


def test_a_run_unchanged_for_five_hours_has_ended_without_a_word() -> None:
    files = model.Files(release(run=run("switching", NOW - timedelta(hours=5, seconds=1))))
    memory = model.Memory()
    assert model.in_progress(files, memory, NOW) is False
    assert model.stage(files, memory, NOW) is None
    text = model.summary(files, memory, NOW, utc)
    assert text is not None
    assert "An update stopped reporting: see cave status on the server." in text


def test_an_accepted_install_older_than_five_hours_has_ended() -> None:
    files = model.Files(release(), last=last(taken=(NOW - timedelta(hours=6)).isoformat()))
    assert model.update_running(files, model.Memory(), NOW) is False


def test_an_interrupted_install_has_ended_at_once_and_says_so() -> None:
    """Review N3: the server's ``--recover`` ends a request a kill left ``accepted``; Install is
    possible again at once, not after five hours."""
    ended = (NOW - timedelta(minutes=1)).isoformat()
    files = model.Files(release(), last=last(outcome="interrupted", ended=ended))
    memory = model.Memory()
    assert model.update_running(files, memory, NOW) is False
    assert model.in_progress(files, memory, NOW) is False
    assert model.summary(files, memory, NOW, utc) == (
        f"Automatic updates at night. {RESTARTS} Install of v2026.12.03.2 at 09:59 was "
        "interrupted: press Install again if it is still offered."
    )


def test_an_interrupted_check_answers_an_own_check_and_says_so() -> None:
    ended = NOW - timedelta(seconds=30)
    memory = model.Memory(pending_check="e" * 32, check_written=NOW - timedelta(minutes=2))
    files = model.Files(
        release(),
        last=last(
            id="e" * 32, kind="check", release=None, outcome="interrupted", ended=ended.isoformat()
        ),
    )
    model.remember(files, memory, NOW)
    assert memory.pending_check is None
    assert model.check_under_way(files, memory, NOW) is False
    assert model.next_check(files, memory) == ended + timedelta(minutes=1)
    assert model.summary(files, memory, NOW, utc) == (
        f"Automatic updates at night. {RESTARTS} Check at 09:59 was interrupted."
    )


# --- the check's spacing ----------------------------------------------------------------------


def test_a_check_is_spaced_from_the_end_of_the_last_one() -> None:
    ended = NOW - timedelta(seconds=20)
    files = model.Files(
        release(),
        last=last(
            kind="check", release=None, outcome="checked", newer=False, ended=ended.isoformat()
        ),
    )
    memory = model.Memory(check_written=NOW - timedelta(seconds=50))
    assert model.next_check(files, memory) == ended + timedelta(minutes=1)


def test_a_check_not_ended_is_spaced_from_its_own_request() -> None:
    written = NOW - timedelta(seconds=10)
    files = model.Files(release(), last=last(kind="check", release=None, outcome="checking"))
    assert model.next_check(files, model.Memory(check_written=written)) == written + timedelta(
        minutes=1
    )
    assert model.next_check(model.Files(release()), model.Memory()) is None


def test_the_answer_to_an_own_check_ends_it() -> None:
    memory = model.Memory(pending_check="e" * 32, check_written=NOW)
    taken = model.Files(release(), last=last(id="e" * 32, kind="check", outcome="checking"))
    model.remember(taken, memory, NOW)
    assert memory.pending_check == "e" * 32
    ended = (NOW + timedelta(seconds=5)).isoformat()
    answered = model.Files(
        release(), last=last(id="e" * 32, kind="check", outcome="busy", ended=ended)
    )
    model.remember(answered, memory, NOW)
    assert memory.pending_check is None
    assert memory.check_ended == NOW + timedelta(seconds=5)


# --- the summary ------------------------------------------------------------------------------


def test_the_summary_says_whether_updates_are_automatic() -> None:
    nothing_offered = model.Files(release(latest=INSTALLED))
    assert model.summary(nothing_offered, model.Memory(), NOW, utc) == (
        "Automatic updates at night."
    )
    manual = model.Files(release(latest=INSTALLED, auto_update=False))
    assert model.summary(manual, model.Memory(), NOW, utc) == "Manual updates only."


def test_the_summary_after_a_check() -> None:
    ended = (NOW - timedelta(minutes=2)).isoformat()
    nothing = model.Files(
        release(latest=INSTALLED, auto_update=False),
        last=last(kind="check", release=None, outcome="checked", newer=False, ended=ended),
    )
    assert model.summary(nothing, model.Memory(), NOW, utc) == (
        "Manual updates only. Checked at 09:58: no newer release."
    )
    newer = model.Files(
        release(auto_update=False),
        last=last(kind="check", release=None, outcome="checked", newer=True, ended=ended),
    )
    assert model.summary(newer, model.Memory(), NOW, utc) == (
        f"Manual updates only. {RESTARTS} Checked at 09:58: v2026.12.03.2 is available."
    )


def test_the_summary_after_a_rollback() -> None:
    failed = [{"release": LATEST, "time": "2026-12-03 09:40 UTC"}]
    files = model.Files(
        release(latest=INSTALLED, failed=failed),
        last=last(outcome="rolled-back", ended=(NOW - timedelta(minutes=5)).isoformat()),
    )
    assert model.summary(files, model.Memory(), NOW, utc) == (
        "Automatic updates at night. Failed and skipped: v2026.12.03.2. "
        "Install of v2026.12.03.2 at 09:55 failed and was rolled back."
    )


def test_the_summary_of_a_refusal_and_of_a_request_not_taken() -> None:
    refused = model.Files(
        release(), last=last(outcome="refused", message="an install within 5 minutes")
    )
    text = model.summary(refused, model.Memory(), NOW, utc)
    assert text is not None
    assert text.endswith("Install at 10:00 refused: an install within 5 minutes")
    memory = model.Memory(not_taken={"install": NOW + timedelta(minutes=1)})
    text = model.summary(model.Files(release()), memory, NOW + timedelta(minutes=1), utc)
    assert text is not None
    assert text.endswith("Install at 10:01: the server did not take the request.")


def test_a_request_taken_in_the_same_second_as_a_withdrawal_is_the_newer() -> None:
    """The server writes ``taken`` to the whole second; the withdrawal's time has fractions."""
    withdrawn = NOW + timedelta(microseconds=400_000)
    memory = model.Memory(not_taken={"check": withdrawn})
    ended = (NOW + timedelta(seconds=2)).isoformat()
    same_second = model.Files(
        release(latest=INSTALLED, auto_update=False),
        last=last(kind="check", release=None, outcome="checked", newer=False, ended=ended),
    )
    assert model.summary(same_second, memory, NOW + timedelta(seconds=3), utc) == (
        "Manual updates only. Checked at 10:00: no newer release."
    )
    before = model.Files(
        release(latest=INSTALLED, auto_update=False),
        last=last(
            kind="check",
            release=None,
            outcome="checked",
            newer=False,
            taken=(NOW - timedelta(seconds=1)).isoformat(),
            ended=ended,
        ),
    )
    assert model.summary(before, memory, NOW + timedelta(seconds=3), utc) == (
        "Manual updates only. Check at 10:00: the server did not take the request."
    )


def test_the_summary_forgets_a_request_older_than_a_day_and_says_the_file_is_old() -> None:
    later = NOW + timedelta(days=1, minutes=1)
    files = model.Files(
        release(latest=INSTALLED, auto_update=False), last=last(outcome="installed")
    )
    assert model.summary(files, model.Memory(), later, utc) == (
        "Manual updates only. The server last wrote this on 2026-12-03 10:00."
    )


@pytest.mark.parametrize("state", ["missing", "disabled", "failed", "outdated", "directories"])
def test_the_summary_names_the_command_when_the_button_is_not_set_up(state: str) -> None:
    files = model.Files(release(button={"state": state, "concerned": ["cave-release-check.timer"]}))
    text = model.summary(files, model.Memory(), NOW, utc)
    assert text is not None
    assert COMMAND in text
    assert f"({state}: cave-release-check.timer)" in as_read(text)
    assert model.needs_repair(files) is True


def test_the_summary_names_the_command_without_a_release_file() -> None:
    assert model.summary(model.Files(), model.Memory(), NOW, utc) == (
        f"Install button not set up: run {COMMAND} on the server (no release file)."
    )


def test_without_systemd_the_summary_says_so_and_nothing_needs_repair() -> None:
    files = model.Files(release(button={"state": "no-systemd", "concerned": []}))
    text = model.summary(files, model.Memory(), NOW, utc)
    assert text is not None
    assert "need the server's systemd units" in text
    assert model.needs_repair(files) is False
    assert model.set_up(files) is False


def test_the_summary_stays_within_255_characters_and_keeps_the_command() -> None:
    failed = [{"release": f"v2026.12.{day:02}.1", "time": "x"} for day in range(1, 29)]
    concerned = [f"/srv/cave/data/.cave/update/directory-{n}" for n in range(10)]
    files = model.Files(
        release(failed=failed, button={"state": "directories", "concerned": concerned}),
        last=last(outcome="not-updated", message="m" * 300, ended=NOW.isoformat()),
    )
    text = model.summary(files, model.Memory(), NOW, utc)
    assert text is not None
    assert len(text) <= 255
    assert COMMAND in text


def test_what_the_server_wrote_is_plain_text_in_the_summary() -> None:
    said = "Not installed: *a* [x](y) <b>two</b>\n`git fetch` failed."
    button = {"state": "missing", "concerned": ["*a*.timer"]}
    files = model.Files(
        release(button=button),
        last=last(outcome="not-updated", release="*v*", message=said, ended=NOW.isoformat()),
    )
    text = model.summary(files, model.Memory(), NOW, utc)
    assert text is not None
    assert r"(missing: \*a\*\.timer)" in text
    assert r"Install of \*v\* at" in text
    assert r"Not installed\: \*a\* \[x\]\(y\) \<b\>t" in text
    assert COMMAND in text, "the module's own words are as they were"
    restarting = model.summary(model.Files(release(restarts=["*b*"])), model.Memory(), NOW, utc)
    assert restarting is not None
    assert r"restart only \*b\*; Home" in restarting


@pytest.mark.parametrize("sign", ["*", "\\", "a*", "ab\\"])
@pytest.mark.parametrize("before", range(6))
def test_no_escape_is_cut_in_half_in_the_summary(sign: str, before: int) -> None:
    """Every backslash still has its sign, and the text is as long as it may be, but for that
    one."""
    message = "x" * before + sign * 200
    files = model.Files(release(), last=last(kind="check", outcome="failed", message=message))
    text = model.summary(files, model.Memory(), NOW, utc)
    assert text is not None
    assert len(text) <= 255
    assert re.fullmatch(r"(?s)(?:[^\\]|\\[!-/:-@\[-`{-~])*", text)
    assert "\N{HORIZONTAL ELLIPSIS}" in text


@pytest.mark.parametrize("ending", [":", ": ", ":\N{ZERO WIDTH SPACE}", ": \N{ZERO WIDTH SPACE} "])
@pytest.mark.parametrize(("kind", "outcome"), [("check", "failed"), ("install", "refused")])
def test_a_message_ends_without_its_colon_and_without_half_an_escape(
    kind: str, outcome: str, ending: str
) -> None:
    asked = last(kind=kind, outcome=outcome, message="No answer" + ending)
    text = model.summary(model.Files(release(), last=asked), model.Memory(), NOW, utc)
    assert text is not None
    assert f"{outcome}: No answer" in text
    assert "\\" not in text


def test_release_notes_are_plain_text() -> None:
    notes = ["Fix *bold* [link](x) <b>", "y" * 200]
    text = model.release_notes(release(notes=notes))
    assert text is not None
    heading, blank, restart, blank_too, first, second = text.split("\n")
    assert (
        as_read(heading) == f"What {LATEST} brings, since the installed {INSTALLED}, newest first:"
    )
    assert blank == blank_too == ""
    assert as_read(restart) == RESTARTS
    assert first == r"- Fix \*bold\* \[link\]\(x\) \<b\>"
    assert second == "- " + "y" * 119 + "\N{HORIZONTAL ELLIPSIS}"
    assert model.release_notes(release(notes=[])) is None


def test_no_sign_of_the_notes_is_read_as_markdown_or_html() -> None:
    signs = string.punctuation
    text = model.release_notes(release(notes=[signs, "&copy; www.x.invalid"]))
    assert text is not None
    assert text.split("\n")[-2:] == [
        "- " + "".join(f"\\{sign}" for sign in signs),
        r"- \&copy\; www\.x\.invalid",
    ]


def _note(subject: str) -> str:
    """The one note with this ``subject``, as it is written in the dialog's Markdown."""
    text = model.release_notes(release(notes=[subject]))
    assert text is not None
    return text.split("\n")[-1].removeprefix("- ")


def test_characters_that_do_not_show_vanish_from_the_notes() -> None:
    assert _note("dash\N{SOFT HYPHEN}bo\N{ZERO WIDTH SPACE}ard") == "dashboard"
    assert _note("a\n- b\t \N{RIGHT-TO-LEFT OVERRIDE} c") == r"a \- b c"
    assert _note("e" + "\u0301" * 5) == "e\u0301\u0301"


def test_the_notes_own_sentences_are_cleaned_and_escaped_and_never_cut() -> None:
    services = ["mos\N{ZERO WIDTH SPACE}quitto", "*" * 200]
    text = model.release_notes(release(restarts=services))
    assert text is not None
    assert text.split("\n")[2] == (
        rf"Installing should restart only mosquitto\, {'\\*' * 200}\; "
        r"Home Assistant should keep running\."
    )


def test_a_note_is_cleaned_then_cut_then_escaped() -> None:
    assert _note("y" * 120) == "y" * 120
    # Cut after the escaping, a note would be shorter and could end in half an escape.
    assert _note("*" * 121) == "\\*" * 119 + "\N{HORIZONTAL ELLIPSIS}"
    # Cut before it is cleaned, what does not show would use up the room.
    assert _note("\N{ZERO WIDTH SPACE}" * 120 + "Fix") == "Fix"


def test_a_note_the_server_has_cut_already_is_not_cut_or_escaped_again() -> None:
    """``cave`` cleans and cuts a subject to the same length and escapes nothing."""
    cut = "*" * 119 + "\N{HORIZONTAL ELLIPSIS}"
    assert as_read(_note(cut)) == cut


def test_the_notes_name_the_release_they_belong_to_from_the_same_reading() -> None:
    """Home Assistant's dialog keeps the notes it fetched when it opened: their first line says
    which offer they are, so that notes that are no longer the offer's say so themselves."""
    text = model.release_notes(release(latest="v2026.12.04.1", notes=["v2026.12.04.1: x"]))
    assert text is not None
    assert as_read(text.splitlines()[0]) == (
        f"What v2026.12.04.1 brings, since the installed {INSTALLED}, newest first:"
    )
    without = model.release_notes(release(installed=None, notes=["x"]))
    assert without is not None
    assert as_read(without.splitlines()[0]) == f"What {LATEST} brings, newest first:"


# --- what installing restarts (work package 47) ---------------------------------------------


@pytest.mark.parametrize(
    ("restarts", "text"),
    [
        (
            [],
            "Installing should not restart Home Assistant: the release changes nothing it runs.",
        ),
        (["homeassistant"], RESTARTS),
        (["homeassistant", "mosquitto"], RESTARTS),
        (
            ["mosquitto"],
            "Installing should restart only mosquitto; Home Assistant should keep running.",
        ),
        (
            None,
            "Installing may restart Home Assistant for about a minute; this page then reconnects "
            "by itself.",
        ),
    ],
)
def test_the_dialog_says_beforehand_what_installing_restarts(
    restarts: list[str] | None, text: str
) -> None:
    offered = release(restarts=restarts)
    assert model.restart_text(offered) == text
    notes = model.release_notes(offered)
    assert notes is not None
    assert as_read(notes).split("\n")[1:5] == [
        "",
        text,
        "",
        "- WP34: the update in Home Assistant (#74)",
    ]
    summary = model.summary(model.Files(offered), model.Memory(), NOW, utc)
    assert summary == f"Automatic updates at night. {text}"


@pytest.mark.parametrize("value", ["homeassistant", [1], {"homeassistant": True}, 7])
def test_a_restarts_key_that_is_not_a_list_of_names_counts_as_unknown(value: object) -> None:
    offered = release(restarts=value)
    assert offered.restarts is None
    assert model.restart_text(offered) == (
        "Installing may restart Home Assistant for about a minute; this page then reconnects by "
        "itself."
    )


def test_a_release_file_without_the_key_is_read_and_says_it_may_restart() -> None:
    data = release_data()
    del data["restarts"]
    offered = model.parse_release(json.dumps(data).encode())
    assert offered.restarts is None
    restart = model.restart_text(offered)
    assert restart is not None
    assert restart.startswith("Installing may restart Home Assistant")


def test_nothing_is_said_about_restarts_when_nothing_is_offered_or_a_run_is_under_way() -> None:
    assert model.restart_text(None) is None
    assert model.restart_text(release(latest=INSTALLED)) is None
    assert model.restart_text(release(latest=None)) is None
    under_way = model.Files(release(restarts=[], run=run("switching")))
    text = model.summary(under_way, model.Memory(), NOW, utc)
    assert text is not None
    assert "restart" not in text
