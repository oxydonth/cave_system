"""The rehearsal on its machines: every part runs in one job of server-rehearsal.yml, the setup on
every one, each part after what it needs, and the job ``server rehearsal`` (verdict.py) is red when
one did not run."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from tests.server import verdict

SERVER = Path(__file__).resolve().parent
ROOT = SERVER.parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "server-rehearsal.yml"
JOBS = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
ORDER = verdict.parts_named("PARTS_IN_ORDER")
SETUP = verdict.parts_named("SETUP_PARTS")
ON_DEMAND = verdict.parts_named("ON_DEMAND_PARTS")
OLDER = "from-older-release"
PARTS_OF = {
    "updates": [
        "backup",
        "update",
        "update-broken",
        "restore",
        "reboot",
        "unplugged",
        "power-cut",
        "down-up",
        "offsite",
        "from-release",
        OLDER,
    ],
    "button": ["used-home", "update-button", "repair"],
    "watch": ["watch"],
}
"""The parts of each machine after the setup."""
PULL_REQUEST = "the pull request changes no path the part tests"


def scripts() -> dict[str, str]:
    """Each part's script by the name the script gives itself (``part NAME``), in their order."""
    found = {}
    for path in sorted(SERVER.glob("[0-9][0-9]-*.sh")):
        [name] = re.findall(r"^part ([a-z-]+)$", path.read_text(encoding="utf-8"), re.M)
        found[name] = f"tests/server/{path.name}"
    return found


def scripts_of(job: str) -> list[str]:
    """The part scripts that the steps of a job run, in order."""
    return [
        run
        for step in JOBS[job]["steps"]
        if re.fullmatch(r"tests/server/\d\d-.*\.sh", run := step.get("run", "").strip())
    ]


def test_lib_lists_every_part_script_in_order():
    assert list(scripts()) == ORDER
    assert ORDER[: len(SETUP)] == SETUP


def test_every_part_runs_on_one_machine_and_the_setup_on_every_one():
    of = scripts()

    assert {job: scripts_of(job) for job in JOBS if scripts_of(job)} == {
        job: [of[name] for name in [*SETUP, *parts]] for job, parts in PARTS_OF.items()
    }
    assert set(PARTS_OF) == set(verdict.MACHINES)
    assert sorted(part for parts in PARTS_OF.values() for part in parts) == sorted(
        set(ORDER) - set(SETUP)
    )
    for parts in PARTS_OF.values():
        assert parts == sorted(parts, key=ORDER.index)


# ------------------------------------------------------------- what a part needs of an earlier one
SOURCED = re.compile(r'^\. "\$\(dirname "\$0"\)/([a-z-]+\.sh)"$', re.M)
FUNCTION = re.compile(r"^(\w+)\(\) \{\n(.*?)^\}", re.M | re.S)
REMEMBER = re.compile(r'\bremember "?([\w-]+)(\$1)?"? ')
RECALL = re.compile(r'\brecall "?([\w-]+)(\$1)?"?\)')


def code_of(script: Path) -> str:
    """The script and the files it sources, without the comments."""
    own = script.read_text(encoding="utf-8")
    texts = [(SERVER / name).read_text(encoding="utf-8") for name in SOURCED.findall(own)]
    return re.sub(r"^\s*#.*$", "", "\n".join([*texts, own]), flags=re.M)


def facts(code: str, pattern: re.Pattern[str]) -> set[str]:
    """The facts the pattern finds where the code gets to: in a function only when something calls
    it. One a function names by its argument (``remember "tag$1"``) is there once for each argument
    it is called with."""
    functions = [(match[1], *match.span(2)) for match in FUNCTION.finditer(code)]

    def arguments(at: int, within: tuple[str, ...] = ()) -> Iterator[str]:
        """The first argument of each call by which the code gets to a place, or nothing for a
        place in no function."""
        inside = [name for name, start, end in functions if start <= at < end]
        if not inside:
            yield ""
        elif inside[0] not in within:
            for call in re.finditer(rf"(?<![\w-]){inside[0]}(?![\w(-])(?: (\w+))?", code):
                if any(True for _ in arguments(call.start(), (*within, inside[0]))):
                    yield call[1] or ""

    return {
        match[1] + (argument if match[2] else "")
        for match in pattern.finditer(code)
        for argument in arguments(match.start())
    }


def test_the_facts_of_a_part_are_found_where_the_code_gets_to_them():
    code = """publish() {
  forge publish "r$1"
  remember "tag$1" x
}
never() {
  echo $(recall in-no-call)
}
both() {
  publish 9b
}
step "release 9b" both
remember data y
check $(recall tag9b) $(recall tag8)
"""

    assert facts(code, REMEMBER) == {"tag9b", "data"}
    assert facts(code, RECALL) == {"tag9b", "tag8"}


@pytest.mark.parametrize("machine", PARTS_OF)
def test_what_a_part_recalls_its_own_machine_remembered_before(machine):
    """A part recalls release tags, archives and counts that an earlier one left. On another
    machine they are not there: the file is missing, and a check on its empty text shows
    nothing."""
    known: set[str] = set()
    missing = {}
    for script in scripts_of(machine):
        code = code_of(ROOT / script)
        known |= facts(code, REMEMBER)
        missing[script] = facts(code, RECALL) - known

    assert missing == {script: set() for script in scripts_of(machine)}
    assert {"tag1", "alert-token"} <= known


@pytest.mark.parametrize("part", ["down-up", "repair"])
def test_each_machine_with_updates_lists_all_its_alerts_images_and_journal(part):
    """After the updates and rollbacks of its parts: an alert between two parts, an image the
    clean-up left without a digest and a token in the journal show only here."""
    code = code_of(ROOT / scripts()[part])
    checks = " ".join(re.findall(r"^check .*?[^\\]$", code, re.M | re.S))

    assert "alert_titles_after 0" in checks
    assert "image_listing_as_documented" in checks
    assert "equals 0 token_in_the_journal" in checks


@pytest.mark.parametrize("job", verdict.MACHINES)
def test_a_failed_part_does_not_keep_the_later_steps_from_running(job):
    """The step after a failed one runs: it records its part as not run, for the summary."""
    first, *later = [
        step for step in JOBS[job]["steps"] if step.get("name", "").startswith("Part ")
    ]

    assert "if" not in first
    assert {step["if"] for step in later} == {"${{ !cancelled() }}"}
    assert [step["name"].split(":")[0] for step in [first, *later]] == [
        f"Part {name}" for name, script in scripts().items() if script in scripts_of(job)
    ]


def test_every_machine_is_set_up_and_collected_the_same_way():
    def around_the_parts(job: str) -> list[dict]:
        own = {scripts()[name] for name in PARTS_OF[job]}
        return [step for step in JOBS[job]["steps"] if step.get("run") not in own]

    first, *others = verdict.MACHINES
    for job in others:
        assert around_the_parts(job) == around_the_parts(first)
        assert JOBS[job]["permissions"] == JOBS[first]["permissions"]
        assert JOBS[job]["outputs"] == JOBS[first]["outputs"]
    # Each job keeps its journals under a name of its own.
    assert JOBS[first]["steps"][-1]["with"]["name"] == "${{ env.REHEARSAL_LOGS }}"
    assert {job: JOBS[job]["env"]["REHEARSAL_LOGS"] for job in verdict.MACHINES} == {
        job: f"server-rehearsal-logs-{job}" for job in verdict.MACHINES
    }
    assert len({JOBS[job]["env"]["REHEARSAL_MACHINE"] for job in verdict.MACHINES}) == 3


def test_one_job_named_server_rehearsal_stands_for_all_of_them():
    [last] = [job for job in JOBS.values() if job["name"] == "server rehearsal"]

    assert last["if"] == "always()"
    assert {JOBS[name]["name"] for name in last["needs"]} == {
        job["name"] for job in JOBS.values() if job is not last
    }
    assert last["steps"][-1]["run"] == "python3 tests/server/verdict.py"
    assert last["env"]["NEEDS"] == "${{ toJSON(needs) }}"
    assert set(last["needs"]) == {verdict.SCOPE, *verdict.MACHINES}


# ---------------------------------------------------------------------------------- the verdict
def passed(*parts: str, outcome: str = "PASS") -> str:
    return " ".join(f"{part}={outcome}" for part in parts)


def good() -> dict:
    """``needs`` of a run in which everything ran and passed."""
    return {
        "scope": {"result": "success", "outputs": {"skip": ""}},
    } | {
        machine: {"result": "success", "outputs": {"parts": passed(*SETUP, *parts)}}
        for machine, parts in PARTS_OF.items()
    }


def skipped_watch() -> dict:
    needs = good()
    needs["scope"]["outputs"]["skip"] = PULL_REQUEST
    needs["watch"] = {"result": "skipped", "outputs": {}}
    return needs


def judge(
    needs: dict, wanted: str = "all", event: str = "push", older: bool = False
) -> verdict.Verdict:
    return verdict.judge(needs, wanted, event, ORDER, SETUP, ON_DEMAND, older)


def older_skipped() -> dict:
    """``needs`` of a good run that did not ask for the parts on demand."""
    needs = good()
    parts = needs["updates"]["outputs"]["parts"]
    needs["updates"]["outputs"]["parts"] = parts.replace(f"{OLDER}=PASS", f"{OLDER}=SKIPPED")
    return needs


@pytest.mark.parametrize("event", ["push", "pull_request", "workflow_dispatch"])
def test_a_run_that_did_not_ask_for_the_older_release_is_good_and_says_it_skipped_it(event):
    result = judge(older_skipped(), event=event)
    summary = verdict.render(result)

    assert result.problems == []
    assert summary.startswith(f"## Server rehearsal: passed (skipped: {OLDER})\n")
    assert f"| {OLDER} | skipped |" in summary
    assert f"- {OLDER}: only the weekly run and a run on demand with older=true run it" in summary


@pytest.mark.parametrize(("event", "older"), [("schedule", False), ("workflow_dispatch", True)])
def test_a_run_that_asked_for_the_older_release_may_not_skip_it(event, older):
    assert judge(older_skipped(), event=event, older=older).problems == [
        f"the part {OLDER} on the machine updates: SKIPPED"
    ]


def test_naming_the_part_on_demand_as_the_last_part_asks_for_it():
    assert judge(older_skipped(), wanted=OLDER, event="workflow_dispatch").problems == [
        f"the part {OLDER} on the machine updates: SKIPPED"
    ]


def test_a_part_that_is_not_on_demand_may_not_be_skipped():
    needs = good()
    parts = needs["updates"]["outputs"]["parts"]
    needs["updates"]["outputs"]["parts"] = parts.replace("reboot=PASS", "reboot=SKIPPED")

    assert judge(needs).problems == ["the part reboot on the machine updates: SKIPPED"]


@pytest.mark.parametrize(("asked", "status"), [("true", 1), ("false", 0)])
def test_the_command_reads_whether_the_run_asked_for_the_older_release(asked, status):
    env = {**os.environ, "NEEDS": json.dumps(older_skipped()), "EVENT": "workflow_dispatch"}
    env.pop("GITHUB_STEP_SUMMARY", None)
    done = subprocess.run(
        [sys.executable, "-I", str(SERVER / "verdict.py")],
        env={**env, "REHEARSAL_PARTS": "all", "REHEARSAL_OLDER": asked},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == status, done.stdout + done.stderr


def test_only_the_weekly_run_and_the_input_older_ask_for_the_older_release():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = workflow[True]  # YAML reads the key `on` as true
    asked = triggers["workflow_dispatch"]["inputs"]["older"]

    assert workflow["env"] == {
        "REHEARSAL_OLDER": "${{ github.event_name == 'schedule' || inputs.older == true"
        f" || inputs.parts == '{OLDER}' }}}}"
    }
    assert (asked["type"], asked["default"]) == ("boolean", False)
    assert "schedule" in triggers
    # A push to main comes through ci.yml, which must neither run on a schedule nor pass the input.
    pipeline = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    assert "schedule" not in pipeline[True]
    assert "older" not in pipeline["jobs"]["rehearsal"].get("with", {})


@pytest.mark.parametrize("asked", ["true", "false", None])
def test_lib_runs_a_part_on_demand_only_when_asked_and_hands_on_that_it_skipped_it(tmp_path, asked):
    env = {**os.environ, "REHEARSAL_DIR": str(tmp_path), "REHEARSAL_PARTS": "all"}
    env.pop("REHEARSAL_OLDER", None)
    env.pop("GITHUB_STEP_SUMMARY", None)
    env.pop("GITHUB_OUTPUT", None)
    if asked is not None:
        env["REHEARSAL_OLDER"] = asked
    done = subprocess.run(
        ["bash", "-c", f". '{SERVER / 'lib.sh'}'\npart {OLDER}\necho ran"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    output = tmp_path / "output"
    summary = subprocess.run(
        ["bash", str(SERVER / "summary.sh")],
        env={**env, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    ran = asked == "true"
    assert ("ran" in done.stdout.splitlines()) is ran
    assert output.read_text() == f"parts={OLDER}={'PASS' if ran else 'SKIPPED'}\n"
    assert (f"| {OLDER} | skipped |" in summary) is not ran
    assert (f"- {OLDER}: only the weekly run" in summary) is not ran


def test_a_run_in_which_every_part_passed_is_good():
    result = judge(good())

    assert result.problems == []
    assert [part for part, _ in result.rows] == ORDER


def test_a_watch_a_pull_request_skips_is_good_and_said_with_its_reason():
    result = judge(skipped_watch(), event="pull_request")
    summary = verdict.render(result)

    assert result.problems == []
    assert summary.startswith("## Server rehearsal: passed (skipped: watch)\n")
    assert "| watch | skipped |" in summary
    assert f"- watch: {PULL_REQUEST}" in summary


@pytest.mark.parametrize("event", ["push", "schedule", "workflow_dispatch"])
def test_any_other_event_may_not_skip_the_watch(event):
    assert judge(skipped_watch(), event=event).problems


def test_a_watch_skipped_without_a_reason_is_bad():
    needs = skipped_watch()
    needs["scope"]["outputs"]["skip"] = ""

    problems = judge(needs, event="pull_request").problems
    assert "the job watch: skipped" in problems
    assert "the part watch ran in no job" in problems


@pytest.mark.parametrize("job", ["scope", *verdict.MACHINES])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", "missing"])
def test_a_job_that_did_not_succeed_is_bad(job, result):
    needs = good()
    if result == "missing":
        del needs[job]
    else:
        needs[job]["result"] = result

    assert f"the job {job}: {result}" in judge(needs).problems


@pytest.mark.parametrize("part", ORDER)
def test_a_part_that_ran_in_no_job_is_bad_when_every_job_is_green(part):
    needs = good()
    for machine in verdict.MACHINES:
        ran = needs[machine]["outputs"]["parts"].split()
        needs[machine]["outputs"]["parts"] = " ".join(
            entry for entry in ran if entry != f"{part}=PASS"
        )

    assert f"the part {part} ran in no job" in judge(needs).problems


@pytest.mark.parametrize("machine", verdict.MACHINES)
@pytest.mark.parametrize("part", SETUP)
def test_the_setup_has_to_run_on_every_machine(machine, part):
    needs = good()
    parts = needs[machine]["outputs"]["parts"]
    needs[machine]["outputs"]["parts"] = parts.replace(f"{part}=PASS", "")

    assert judge(needs).problems == [f"the setup part {part} did not run on the machine {machine}"]


def test_a_part_on_two_machines_is_bad():
    needs = good()
    needs["watch"]["outputs"]["parts"] += " offsite=PASS"

    assert judge(needs).problems == [
        "the part offsite ran on more than one machine: updates, watch"
    ]


@pytest.mark.parametrize("outcome", ["FAIL", "NOT-RUN", "LEFT-OUT"])
def test_a_part_that_did_not_pass_is_bad(outcome):
    needs = good()
    parts = needs["updates"]["outputs"]["parts"]
    needs["updates"]["outputs"]["parts"] = parts.replace("reboot=PASS", f"reboot={outcome}")

    assert judge(needs).problems == [f"the part reboot on the machine updates: {outcome}"]


def test_the_input_may_leave_out_the_parts_after_the_one_it_names():
    needs = good()
    needs["scope"]["outputs"]["skip"] = "the workflow's input leaves it out"
    needs["watch"] = {"result": "skipped", "outputs": {}}
    needs["updates"]["outputs"]["parts"] = " ".join(
        [
            passed(*ORDER[: ORDER.index("restore") + 1]),
            passed("reboot", "unplugged", "power-cut", "down-up", outcome="LEFT-OUT"),
        ]
    )
    needs["button"]["outputs"]["parts"] = " ".join(
        [passed(*SETUP), passed(*PARTS_OF["button"], outcome="LEFT-OUT")]
    )

    result = judge(needs, wanted="restore", event="workflow_dispatch")
    assert result.problems == []
    assert dict(result.rows)["watch"] == "left out by the input"
    # The same results when every part was asked for are not good.
    assert judge(needs, event="workflow_dispatch").problems


@pytest.mark.parametrize(
    "wanted", ["all", "runner", "restore", "watch", "from-release", OLDER, "a typo"]
)
def test_lib_and_the_verdict_agree_on_what_the_input_leaves_out(tmp_path, wanted):
    done = subprocess.run(
        [
            "bash",
            "-c",
            f". '{SERVER / 'lib.sh'}'\n"
            'for p in ${PARTS_IN_ORDER}; do if selected "$p"; then echo "$p"; fi; done',
        ],
        env={**os.environ, "REHEARSAL_DIR": str(tmp_path), "REHEARSAL_PARTS": wanted},
        capture_output=True,
        text=True,
        check=True,
    )

    assert done.stdout.split() == [part for part in ORDER if verdict.selected(part, wanted, ORDER)]


@pytest.mark.parametrize("bad", [False, True])
def test_the_command_writes_the_summary_and_its_exit_status_is_the_verdict(tmp_path, bad):
    needs = good()
    if bad:
        needs["watch"]["outputs"]["parts"] = passed(*SETUP)
    summary = tmp_path / "summary.md"
    done = subprocess.run(
        [sys.executable, "-I", str(SERVER / "verdict.py")],
        env={
            **os.environ,
            "NEEDS": json.dumps(needs),
            "EVENT": "push",
            "REHEARSAL_PARTS": "all",
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == (1 if bad else 0), done.stderr
    assert done.stdout == summary.read_text()
    assert ("- the part watch ran in no job" in done.stdout) is bad


# ------------------------------------------------------------------- whether the watch's job starts
def scope_step(cwd: Path, event: str, wanted: str) -> str:
    """The output ``skip`` of the step of the job ``scope``, run in ``cwd``."""
    [step] = [step for step in JOBS["scope"]["steps"] if step.get("id") == "watch"]
    output = cwd / "output"
    output.write_text("")
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=cwd,
        env={
            **os.environ,
            "EVENT": event,
            "REHEARSAL_PARTS": wanted,
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    [line] = output.read_text().splitlines()
    return line.removeprefix("skip=")


@pytest.fixture
def merge(tmp_path: Path):
    """A checkout as GitHub makes it of a pull request that changes the files given."""
    here = tmp_path / "checkout"

    def git(*args: str) -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@invalid")
        signing = ("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
        subprocess.run(
            ["git", *identity, *signing, *args], cwd=here, check=True, capture_output=True
        )

    def make(*changed: str) -> Path:
        shutil.copytree(SERVER, here / "tests" / "server", ignore=shutil.ignore_patterns("*.pyc"))
        shutil.copytree(ROOT / "ops", here / "ops", ignore=shutil.ignore_patterns("*.pyc"))
        git("init", "--quiet", "--initial-branch=main")
        git("add", "--all")
        git("commit", "--quiet", "-m", "base")
        git("switch", "--quiet", "-c", "topic")
        for name in changed:
            (here / name).parent.mkdir(parents=True, exist_ok=True)
            with (here / name).open("a") as file:
                file.write("\n")
        git("add", "--all")
        git("commit", "--quiet", "-m", "topic")
        git("switch", "--quiet", "main")
        git("merge", "--quiet", "--no-ff", "-m", "merge", "topic")
        return here

    return make


def test_the_watchs_job_starts_only_without_a_reason_to_skip_it():
    assert JOBS["watch"]["needs"] == "scope"
    assert JOBS["watch"]["if"] == "needs.scope.outputs.skip == ''"
    assert JOBS["scope"]["outputs"] == {"skip": "${{ steps.watch.outputs.skip }}"}
    assert "needs" not in JOBS["updates"]
    assert "needs" not in JOBS["button"]


def test_a_pull_request_that_changes_nothing_the_watch_tests_starts_no_machine_for_it(merge):
    checkout = merge("compose.yaml", "ops/cave_ops/commands/backup.py")

    assert scope_step(checkout, "pull_request", "all").startswith(PULL_REQUEST)
    # Any other event runs it, whatever the last commit changed.
    assert scope_step(checkout, "push", "all") == ""


def test_a_pull_request_that_changes_the_watch_starts_its_machine(merge):
    checkout = merge("compose.yaml", "ops/cave_ops/commands/watch.py")

    assert scope_step(checkout, "pull_request", "all") == ""


@pytest.mark.parametrize(
    ("wanted", "starts"), [("restore", False), ("down-up", False), ("watch", True), ("all", True)]
)
def test_the_input_decides_whether_a_run_on_demand_starts_the_watchs_machine(merge, wanted, starts):
    assert (scope_step(merge("compose.yaml"), "workflow_dispatch", wanted) == "") is starts
