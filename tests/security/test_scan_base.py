"""What a pull request brings against what its base has (security/scan.py; docs/operations.md,
"The security scan"): the verdict, the base from git, each scanner's way to the base's findings,
and what a public log names."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest

from security import scan
from security.scan import (
    Base,
    BaseUnknown,
    Finding,
    Grype,
    dependencies,
    digests,
    images,
    load_accepted,
    main,
    main_alerts,
    repository_of,
    verdict_command,
)

ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 11)
OLD = Finding("grype", "broker", "CVE-OLD")
NEW = Finding("grype", "broker", "CVE-NEW")
OWN = Finding("codeql", "ops/example.py", "py/example-rule")
NOTHING = "accepted: []\n"


@pytest.fixture(autouse=True)
def outside_a_workflow(monkeypatch):
    """These tests run in a workflow too, whose environment is not theirs."""
    for name in ("GITHUB_STEP_SUMMARY", "GITHUB_EVENT_NAME", "GITHUB_ACTIONS", "GITHUB_SHA"):
        monkeypatch.delenv(name, raising=False)


def entry(scanner: str, where: str, identifier: str, review: str = "2027-03-01") -> str:
    return (
        f"  - scanner: {scanner}\n    where: {where}\n    ids: [{identifier}]\n"
        f"    reason: a reason\n    date: 2026-12-01\n    review: {review}\n"
    )


def accepted_file(tmp_path: Path, text: str = NOTHING) -> Path:
    path = tmp_path / "accepted-now.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def base_of(findings: set[Finding], text: str = NOTHING):
    return lambda: (findings, load_accepted(text))


def unknown():
    raise BaseUnknown("made up")


def run_verdict(tmp_path, capsys, findings, text=NOTHING, **options) -> tuple[int, str]:
    ran = sorted({f.scanner for f in findings}) or ["grype"]
    status = verdict_command(findings, ran, accepted_file(tmp_path, text), TODAY, **options)
    return status, capsys.readouterr().out


# --- the verdict on a pull request --------------------------------------------------------------
def test_what_the_base_has_too_is_counted_and_does_not_fail(tmp_path, capsys):
    status, out = run_verdict(tmp_path, capsys, {OLD}, base=base_of({OLD}), public_log=True)

    assert status == 0
    assert "grype: 0 finding(s) this pull request brings, 1 that main has too" in out
    assert "CVE-OLD" not in out
    assert "`make scan-images`" in out


def test_what_the_pull_request_brings_fails_and_is_named(tmp_path, capsys):
    status, out = run_verdict(tmp_path, capsys, {OLD, NEW}, base=base_of({OLD}), public_log=True)

    assert status == 1
    assert "1 finding(s) this pull request brings, 1 that main has too" in out
    assert "not accepted: broker CVE-NEW" in out
    assert "CVE-OLD" not in out


def test_without_a_base_everything_fails_and_a_public_log_names_nothing(tmp_path, capsys):
    status, out = run_verdict(tmp_path, capsys, {OLD}, base=unknown, public_log=True)

    assert status == 1
    assert "the base cannot be determined (made up): every finding counts" in out
    assert "grype: 1 finding(s) not accepted" in out
    assert "CVE-OLD" not in out


@pytest.mark.parametrize(("public_log", "named"), [(True, False), (False, True)])
def test_on_main_a_finding_fails_and_only_ones_own_machine_names_it(
    tmp_path, capsys, public_log, named
):
    status, out = run_verdict(tmp_path, capsys, {OLD}, public_log=public_log)

    assert status == 1
    assert ("CVE-OLD" in out) is named
    assert ("`make scan-images`" in out) is not named


def test_an_accepted_finding_taken_off_the_list_is_the_pull_request_s(tmp_path, capsys):
    base = base_of({OLD}, "accepted:\n" + entry("grype", "broker", "CVE-OLD"))

    status, out = run_verdict(tmp_path, capsys, {OLD}, base=base)

    assert status == 1
    assert "not accepted: broker CVE-OLD" in out


def test_the_base_s_expired_entry_does_not_fail_a_pull_request_but_its_own_stale_one_does(
    tmp_path, capsys
):
    expired = "accepted:\n" + entry("grype", "broker", "CVE-OLD", review="2026-12-10")
    status, out = run_verdict(tmp_path, capsys, {OLD}, expired, base=base_of({OLD}, expired))
    assert status == 0
    assert "1 problem(s) that main has too" in out

    # The base finds it, the pull request does not any more: the entry is now its to remove.
    stale = "accepted:\n" + entry("grype", "broker", "CVE-OLD")
    status, out = run_verdict(tmp_path, capsys, set(), stale, base=base_of({OLD}, stale))
    assert status == 1
    assert "CVE-OLD matches nothing any more" in out


def test_the_base_is_not_asked_when_nothing_fails(tmp_path, capsys):
    status, out = run_verdict(tmp_path, capsys, set(), base=unknown)

    assert status == 0
    assert "cannot be determined" not in out


def test_the_commands_that_name_findings_exist():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for command in scan.HOW_TO_SEE.values():
        assert re.search(rf"^{command.removeprefix('make ')}:", makefile, re.MULTILINE), command


# --- the base, from git -------------------------------------------------------------------------
def git(root: Path, *arguments: str) -> str:
    environment = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    done = subprocess.run(
        ["git", "-C", str(root), *who, *arguments],
        capture_output=True,
        text=True,
        check=True,
        env=environment,
    )
    return done.stdout.strip()


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def pull_request(root: Path, base: dict[str, str], head: dict[str, str]) -> Base:
    """A repository checked out as GitHub checks a pull request out: the merge of ``head`` into
    the branch that holds ``base``."""
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    write(root, {"security/accepted.yaml": NOTHING, **base})
    git(root, "add", ".")
    git(root, "commit", "--quiet", "-m", "base")
    git(root, "switch", "--quiet", "-c", "topic")
    write(root, head)
    git(root, "add", ".")
    git(root, "commit", "--quiet", "--allow-empty", "-m", "head")
    git(root, "switch", "--quiet", "main")
    git(root, "merge", "--quiet", "--no-ff", "-m", "merge", "topic")
    return Base(root, git(root, "rev-parse", "HEAD"), "main")


def test_the_base_is_the_first_parent_of_the_merge(tmp_path):
    base = pull_request(tmp_path / "r", {"uv.lock": "old\n"}, {"uv.lock": "new\n", "x/y": "1\n"})

    assert base.show("uv.lock") == "old\n"
    assert sorted(base.changed()) == ["uv.lock", "x/y"]
    target = tmp_path / "base"
    target.mkdir()
    base.unpack(target)
    assert (target / "uv.lock").read_text() == "old\n"
    assert not (target / "x").exists()


@pytest.mark.parametrize("merge", ["", "0" * 40, "HEAD^2"])
def test_a_checkout_that_is_not_that_merge_has_no_base(tmp_path, merge):
    base = pull_request(tmp_path / "r", {"a": "1\n"}, {"a": "2\n"})
    if merge == "HEAD^2":
        merge = git(base.root, "rev-parse", merge)

    with pytest.raises(BaseUnknown):
        Base(base.root, merge, "main").show("a")


def test_a_commit_that_is_no_merge_has_no_base(tmp_path):
    base = pull_request(tmp_path / "r", {"a": "1\n"}, {"a": "2\n"})
    git(base.root, "switch", "--quiet", "topic")

    with pytest.raises(BaseUnknown):
        Base(base.root, git(base.root, "rev-parse", "HEAD"), "main").show("a")


@pytest.mark.parametrize("branch", ["release", "refs/heads/main", ""])
def test_only_main_is_a_base(tmp_path, branch):
    merged_ = pull_request(tmp_path / "r", {"a": "1\n"}, {"a": "2\n"})
    base = Base(merged_.root, merged_.merge, branch)

    for ask in (lambda: base.show("a"), base.changed, base.accepted):
        with pytest.raises(BaseUnknown, match="not main"):
            ask()


@pytest.mark.parametrize("branch", ["release", None])
def test_into_another_branch_the_images_are_scanned_and_everything_counts(
    tmp_path, monkeypatch, capsys, branch
):
    base = pull_request(tmp_path / "r", {"compose.yaml": compose("a:1")}, {"docs/x.md": "text\n"})
    sarif = tmp_path / "python.sarif"
    sarif.write_text(json.dumps(sarif_of(1)))
    fake_gh(tmp_path, monkeypatch, [row("open", OWN.id, OWN.where)])
    monkeypatch.setattr(scan, "ROOT", base.root)
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_SHA", base.merge)
    if branch is None:
        monkeypatch.delenv("GITHUB_BASE_REF", raising=False)
    else:
        monkeypatch.setenv("GITHUB_BASE_REF", branch)
    scanner = Scanner(tmp_path, {"a:1": {"CVE-1"}})
    monkeypatch.setattr(scan, "Grype", lambda scratch: scanner)

    assert main(["images"]) == 1
    assert scanner.asked == ["a:1", "cave-sim:local"]
    assert main(["verdict", "--codeql", str(sarif)]) == 1
    assert "the pull request's base is not main" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name", ["sim/demo/ä/x", "sim/demo/a\tb", 'sim/demo/"q"', "sim/demo/line\nbreak", "sim/ x "]
)
def test_an_unusual_name_is_still_a_path_of_the_images(tmp_path, monkeypatch, name):
    status, scanner = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:1"], {"a:1": set()}, changes={name: "1\n"}
    )

    assert status == 0
    assert scanner.asked == ["a:1", "cave-sim:local"]
    merge = git(tmp_path / "r", "rev-parse", "HEAD")
    assert Base(tmp_path / "r", merge, "main").changed() == [name]


def test_an_unusual_name_beside_the_lock_does_not_change_what_pip_audit_compares(
    tmp_path, monkeypatch
):
    result, asked = audit_case(
        tmp_path, monkeypatch, "1", "1", {"thing==1": {"A-1"}}, {"sim/demo/ä\t": "1\n"}
    )

    assert result == 0
    assert asked == [["thing==1"]]


def test_a_file_renamed_away_from_the_images_still_counts(tmp_path, monkeypatch):
    base = pull_request(
        tmp_path / "r",
        {"compose.yaml": compose("a:1"), "sim/demo/x": "the same text\n" * 20},
        {},
    )
    git(base.root, "reset", "--quiet", "--hard", "HEAD^1")
    git(base.root, "switch", "--quiet", "-c", "renames")
    (base.root / "elsewhere").mkdir()
    git(base.root, "mv", "sim/demo/x", "elsewhere/x")
    git(base.root, "commit", "--quiet", "-m", "rename")
    git(base.root, "switch", "--quiet", "main")
    git(base.root, "merge", "--quiet", "--no-ff", "-m", "merge", "renames")
    renamed = Base(base.root, git(base.root, "rev-parse", "HEAD"), "main")
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    scanner = Scanner(tmp_path, {"a:1": set()})

    assert images(scanner, renamed, True, base.root) == 0
    assert scanner.asked == ["a:1", "cave-sim:local"]


def image_inputs() -> list[str]:
    """What the images and their scan are made of, read from the files that say so."""
    dockerfile = (ROOT / "sim" / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        source
        for line in re.findall(r"^COPY (?!--)(.+)$", dockerfile, re.MULTILINE)
        for source in line.split()[:-1]
    ]
    composed = [
        path.name
        for path in ROOT.glob("compose*.yaml")
        if re.search(r"^ +(image|build):", path.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    workflow = (ROOT / ".github" / "workflows" / "security-scan.yml").read_text(encoding="utf-8")
    module = (ROOT / "security" / "scan.py").read_text(encoding="utf-8")
    read = ["security/scanners.Dockerfile", "security/accepted.yaml", "security/scan.py"]
    assert "scanners.Dockerfile" in module
    assert "retry.sh" in module
    assert "python -m security.scan images" in workflow
    return [
        "sim/Dockerfile",
        "sim/Dockerfile.dockerignore",
        ".github/workflows/security-scan.yml",
        ".github/actions/retry.sh",
        *copied,
        *composed,
        *read,
    ]


def test_the_image_inputs_cover_what_the_images_are_made_of():
    inputs = image_inputs()
    assert {"pyproject.toml", "uv.lock", "compose.yaml", "compose.sim.yaml"} <= set(inputs)
    for path in inputs:
        assert (ROOT / path).exists(), path
        name = f"{path}/x" if (ROOT / path).is_dir() else path
        assert any(
            name == part or (part.endswith("/") and name.startswith(part))
            for part in scan.IMAGE_INPUTS
        ), path


@pytest.mark.parametrize(
    "path", [p for p in image_inputs() if p not in ("security/accepted.yaml", "compose.yaml")]
)
def test_a_change_of_each_input_is_scanned(tmp_path, monkeypatch, path):
    name = f"{path}/x" if (ROOT / path).is_dir() else path
    status, scanner = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:1"], {"a:1": set()}, changes={name: "changed\n"}
    )

    assert status == 0
    assert scanner.asked == ["a:1", "cave-sim:local"]


# --- pip-audit ----------------------------------------------------------------------------------
def lock(version: str) -> str:
    return (
        f'[[package]]\nname = "thing"\nversion = "{version}"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
    )


def audit_case(
    tmp_path,
    monkeypatch,
    old: str,
    new: str,
    advisories: dict[str, set[str] | None],
    also: dict[str, str] | None = None,
):
    head = {"uv.lock": lock(new), **(also or {})}
    base = pull_request(tmp_path / "r", {"uv.lock": lock(old)}, head)
    asked: list[list[str]] = []

    def audit(requirements, output):
        asked.append(requirements)
        found = advisories[requirements[0]]
        return None if found is None else {Finding("pip-audit", "thing", i) for i in found}

    monkeypatch.setattr(scan, "ROOT", base.root)
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    monkeypatch.setattr(scan, "audit", audit)
    return dependencies(tmp_path / "out.json", base, public_log=True), asked


@pytest.mark.parametrize(
    ("old_has", "status"), [({"A-1"}, 0), (set(), 1), (None, 1)], ids=["too", "brought", "broken"]
)
def test_a_changed_lock_is_compared_with_the_base_s_audit(tmp_path, monkeypatch, old_has, status):
    result, asked = audit_case(
        tmp_path, monkeypatch, "1", "2", {"thing==2": {"A-1"}, "thing==1": old_has}
    )

    assert result == status
    assert asked == [["thing==2"], ["thing==1"]]


def test_a_base_audit_that_fails_names_nothing(tmp_path, monkeypatch, capsys):
    audit_case(tmp_path, monkeypatch, "1", "2", {"thing==2": {"A-1"}, "thing==1": None})

    out = capsys.readouterr().out
    assert "the base cannot be determined" in out
    assert "A-1" not in out


def test_an_unchanged_lock_is_audited_once_and_its_findings_are_the_base_s(tmp_path, monkeypatch):
    result, asked = audit_case(tmp_path, monkeypatch, "1", "1", {"thing==1": {"A-1"}})

    assert result == 0
    assert asked == [["thing==1"]]


@pytest.mark.parametrize(("status", "found"), [(0, True), (1, True), (2, False), (-9, False)])
def test_pip_audit_s_report_counts_only_when_it_ran_through(tmp_path, monkeypatch, status, found):
    output = tmp_path / "out.json"
    report_ = {"dependencies": [{"name": "thing", "vulns": [{"id": "A-1"}]}]}

    def run(command, **options):
        output.write_text(json.dumps(report_))
        return subprocess.CompletedProcess(command, status)

    monkeypatch.setattr(scan.subprocess, "run", run)

    expected = {Finding("pip-audit", "thing", "A-1")} if found else None
    assert scan.audit(["thing==1"], output) == expected


# --- the images ---------------------------------------------------------------------------------
def compose(*references: str) -> str:
    return "services:\n" + "".join(
        f"  s{n}:\n    image: {reference}\n" for n, reference in enumerate(references)
    )


class Scanner:
    """Grype's stand-in: the identifiers of each image and of each build of the simulator."""

    def __init__(self, scratch: Path, images_: dict[str, set[str] | None], sim=None) -> None:
        self.scratch = scratch
        self.images = images_
        self.sim = sim or {"cave-sim:local": set(), "cave-sim:base": set()}
        self.asked: list[str] = []

    def image(self, reference):
        self.asked.append(reference)
        found = self.images[reference]
        if found is None:
            raise subprocess.CalledProcessError(1, "docker pull")
        return {Finding("grype", repository_of(reference), i) for i in found}

    def built(self, context, tag):
        self.asked.append(tag)
        return {Finding("grype", "cave-sim", i) for i in self.sim[tag]}


def image_case(tmp_path, monkeypatch, old, new, found, sim=None, listed=NOTHING, changes=None):
    head = changes if changes is not None else {"compose.yaml": compose(*new), "security/x": "1\n"}
    before = {"compose.yaml": compose(*old), "security/accepted.yaml": listed}
    base = pull_request(tmp_path / "r", before, head)
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    (tmp_path / "scratch").mkdir()
    scanner = Scanner(tmp_path / "scratch", found, sim)
    return images(scanner, base, True, base.root), scanner


def test_a_pull_request_that_changes_nothing_of_the_images_is_not_scanned(
    tmp_path, monkeypatch, capsys
):
    status, scanner = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:1"], {}, changes={"docs/x.md": "text\n"}
    )

    assert status == 0
    assert scanner.asked == []
    assert "not scanned" in capsys.readouterr().out


@pytest.mark.parametrize(
    "path", ["compose.yaml", "uv.lock", "sim/Dockerfile", "security/scan.py", ".github/x.yml"]
)
def test_a_change_of_what_the_images_are_made_of_is_scanned(tmp_path, monkeypatch, path):
    text = compose("a:1") + "# changed\n"
    status, scanner = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:1"], {"a:1": set()}, changes={path: text}
    )

    assert status == 0
    assert scanner.asked == ["a:1", "cave-sim:local"]


def test_an_image_the_base_has_too_is_not_pulled_again(tmp_path, monkeypatch):
    status, scanner = image_case(tmp_path, monkeypatch, ["a:1"], ["a:1"], {"a:1": {"CVE-1"}})

    assert status == 0
    assert scanner.asked == ["a:1", "cave-sim:local", "cave-sim:base"]


@pytest.mark.parametrize(("before", "status"), [({"CVE-1"}, 0), (set(), 1)])
def test_a_bumped_image_is_compared_with_the_base_s(tmp_path, monkeypatch, before, status):
    result, scanner = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:2"], {"a:2": {"CVE-1"}, "a:1": before}
    )

    assert result == status
    assert "a:1" in scanner.asked


def test_a_new_image_of_a_known_repository_brings_its_findings(tmp_path, monkeypatch):
    status, _ = image_case(
        tmp_path, monkeypatch, ["a:1"], ["a:1", "a:2"], {"a:1": set(), "a:2": {"CVE-1"}}
    )

    assert status == 1


def test_an_entry_left_behind_by_a_removed_image_is_the_pull_request_s(
    tmp_path, monkeypatch, capsys
):
    listed = "accepted:\n" + entry("grype", "gone", "CVE-1")

    status, _ = image_case(
        tmp_path,
        monkeypatch,
        ["a:1", "gone:1"],
        ["a:1"],
        {"a:1": set(), "gone:1": {"CVE-1"}},
        listed=listed,
    )

    assert status == 1
    assert "CVE-1 matches nothing any more" in capsys.readouterr().out


@pytest.mark.parametrize(("before", "status"), [({"CVE-S"}, 0), (set(), 1)])
def test_the_simulator_image_is_compared_with_the_base_s_build(
    tmp_path, monkeypatch, before, status
):
    sim = {"cave-sim:local": {"CVE-S"}, "cave-sim:base": before}

    result, _ = image_case(tmp_path, monkeypatch, ["a:1"], ["a:1"], {"a:1": set()}, sim)

    assert result == status


def test_a_base_image_that_cannot_be_pulled_leaves_everything_failing(
    tmp_path, monkeypatch, capsys
):
    status, _ = image_case(tmp_path, monkeypatch, ["a:1"], ["a:2"], {"a:2": {"CVE-1"}, "a:1": None})

    assert status == 1
    out = capsys.readouterr().out
    assert "the base cannot be determined" in out
    assert "CVE-1" not in out


def test_on_main_every_image_is_scanned_and_fails(tmp_path, monkeypatch):
    write(tmp_path, {"compose.yaml": compose("a:1")})
    monkeypatch.setattr(scan, "ACCEPTED", accepted_file(tmp_path))
    scanner = Scanner(tmp_path, {"a:1": {"CVE-1"}})

    assert images(scanner, None, True, tmp_path) == 1
    assert scanner.asked == ["a:1", "cave-sim:local"]


@pytest.mark.parametrize(
    ("reference", "where"),
    [
        ("eclipse-mosquitto:2.0.23@sha256:ab", "eclipse-mosquitto"),
        ("ghcr.io/a/b:1", "ghcr.io/a/b"),
        ("localhost:5000/b", "localhost:5000/b"),
        ("cave-sim:local", "cave-sim"),
    ],
)
def test_repository_of(reference, where):
    assert repository_of(reference) == where


def test_grype_pulls_and_builds_tried_again_and_gets_no_docker_socket(tmp_path):
    commands: list[list[str]] = []

    def run(command, stdout):
        commands.append(command)
        if stdout is not None:
            match = {"vulnerability": {"id": "CVE-1", "severity": "High"}}
            stdout.write_text(json.dumps({"matches": [match]}))

    grype = Grype(tmp_path, run)

    assert grype.image("ghcr.io/a/b:1@sha256:ab") == {Finding("grype", "ghcr.io/a/b", "CVE-1")}
    assert grype.built(ROOT, "cave-sim:local") == {Finding("grype", "cave-sim", "CVE-1")}
    downloads = [c for c in commands if "pull" in c or "build" in c]
    assert [c[1].endswith(".github/actions/retry.sh") for c in downloads] == [True, True, True]
    assert [c[2:4] for c in downloads] == [
        ["docker", "pull"],
        ["docker", "pull"],
        ["docker", "build"],
    ]
    assert downloads[1][-1].startswith("anchore/grype:")
    scans = [c for c in commands if c[:2] == ["docker", "run"]]
    assert len(scans) == 2
    assert not any("docker.sock" in part for c in scans for part in c)


# --- CodeQL -------------------------------------------------------------------------------------
def fake_gh(tmp_path, monkeypatch, rows: list[str], status: int = 0) -> Path:
    asked = tmp_path / "asked"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    printed = "".join(f"{row}\n" for row in rows)
    gh.write_text(f"#!/bin/sh\necho \"$@\" > {asked}\nprintf '%s' '{printed}'\nexit {status}\n")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
    return asked


def row(state: str, rule: str, path: str) -> str:
    return f"{state}\t{rule}\t{path}"


def sarif_of(places: int) -> dict:
    results = [
        {
            "ruleId": OWN.id,
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": OWN.where}}}],
            "partialFingerprints": {"primaryLocationLineHash": f"{n}:1"},
        }
        for n in range(places)
    ]
    return {"runs": [{"results": results}]}


@pytest.mark.parametrize(
    ("states", "places", "status"),
    [
        (["open"], 1, 0),
        (["open"], 2, 1),
        (["dismissed"], 2, 1),
        (["open", "dismissed"], 2, 0),
        (["open", "fixed"], 2, 1),
        (["open", "open"], 1, 0),
    ],
)
def test_a_rule_at_one_place_more_than_main_has_alerts_there_fails(
    tmp_path, monkeypatch, states, places, status
):
    fake_gh(tmp_path, monkeypatch, [row(state, OWN.id, OWN.where) for state in states])
    findings = scan.codeql_findings(sarif_of(places))

    result = verdict_command(
        findings,
        ["codeql"],
        accepted_file(tmp_path),
        TODAY,
        base=lambda: (main_alerts("o/r", "main"), []),
    )

    assert result == status


def test_a_place_is_a_fingerprint_or_else_a_region():
    def result(fingerprint=None, line=1):
        physical = {"artifactLocation": {"uri": "a.py"}, "region": {"startLine": line}}
        found = {"ruleId": "r", "locations": [{"physicalLocation": physical}]}
        if fingerprint:
            found["partialFingerprints"] = {"primaryLocationLineHash": fingerprint}
        return found

    def places(*results):
        [finding] = scan.codeql_findings({"runs": [{"results": list(results)}]})
        return finding.places

    assert places(result("a:1"), result("a:1"), result("b:1")) == 2
    assert places(result(line=1), result(line=1), result(line=2)) == 2


def grype_report(*packages: str) -> dict:
    return {
        "matches": [
            {
                "vulnerability": {"id": "CVE-1", "severity": "High"},
                "artifact": {"name": name, "type": "apk"},
            }
            for name in packages
        ]
    }


@pytest.mark.parametrize(
    ("head", "base", "status"),
    [(["x"], ["x"], 0), (["x"], ["x", "y"], 0), (["x", "y"], ["x"], 1), (["y"], ["x"], 1)],
)
def test_a_known_vulnerability_in_another_package_is_the_pull_request_s(
    tmp_path, head, base, status
):
    theirs = scan.grype_findings("a", grype_report(*base))
    found = scan.grype_findings("a", grype_report(*head))

    result = verdict_command(
        found, ["grype"], accepted_file(tmp_path), TODAY, base=lambda: (theirs, [])
    )

    assert result == status


def test_two_images_of_a_repository_keep_each_other_s_packages():
    one = scan.grype_findings("a", grype_report("x"))
    two = scan.grype_findings("a", grype_report("y"))

    [finding] = scan.merged(one, two)

    assert finding.packages == {"apk:x", "apk:y"}


def test_result_files_say_nothing_about_the_base(tmp_path, monkeypatch, capsys):
    base = pull_request(tmp_path / "r", {"a": "1\n"}, {"a": "2\n"})
    fake_gh(tmp_path, monkeypatch, [row("open", OWN.id, OWN.where)])
    report_ = tmp_path / "grype.json"
    report_.write_text(json.dumps(grype_report("x")))
    sarif = tmp_path / "python.sarif"
    sarif.write_text(json.dumps(sarif_of(1)))
    monkeypatch.setattr(scan, "ROOT", base.root)
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    for name, value in {
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_SHA": base.merge,
        "GITHUB_BASE_REF": "main",
        "GITHUB_ACTIONS": "true",
    }.items():
        monkeypatch.setenv(name, value)

    assert main(["verdict", "--grype", f"a={report_}", "--codeql", str(sarif)]) == 1
    out = capsys.readouterr().out
    assert "result files say nothing about the base" in out
    assert "CVE-1" not in out


def test_main_s_alerts_are_the_open_and_dismissed_ones_of_its_branch(tmp_path, monkeypatch):
    rows = [row("open", "r1", "a.py"), row("dismissed", "r2", "b.py"), row("fixed", "r3", "c.py")]
    asked = fake_gh(tmp_path, monkeypatch, rows)

    assert main_alerts("o/r", "main") == {
        Finding("codeql", "a.py", "r1"),
        Finding("codeql", "b.py", "r2"),
    }
    assert "repos/o/r/code-scanning/alerts?ref=refs/heads/main" in asked.read_text()


@pytest.mark.parametrize(("rows", "status"), [([], 0), ([row("open", "r1", "a.py")], 1)])
def test_alerts_that_are_not_there_or_cannot_be_read_are_no_base(
    tmp_path, monkeypatch, rows, status
):
    fake_gh(tmp_path, monkeypatch, rows, status)

    with pytest.raises(BaseUnknown):
        main_alerts("o/r", "main")


@pytest.mark.parametrize(("event", "status"), [("pull_request", 0), ("schedule", 1)])
def test_the_command_compares_only_on_a_pull_request(tmp_path, monkeypatch, capsys, event, status):
    base = pull_request(tmp_path / "r", {"a": "1\n"}, {"a": "2\n"})
    fake_gh(tmp_path, monkeypatch, [row("open", OWN.id, OWN.where)])
    location = {"physicalLocation": {"artifactLocation": {"uri": OWN.where}}}
    sarif = tmp_path / "python.sarif"
    sarif.write_text(
        json.dumps({"runs": [{"results": [{"ruleId": OWN.id, "locations": [location]}]}]})
    )
    monkeypatch.setattr(scan, "ROOT", base.root)
    monkeypatch.setattr(scan, "ACCEPTED", base.root / "security" / "accepted.yaml")
    for name, value in {
        "GITHUB_EVENT_NAME": event,
        "GITHUB_SHA": base.merge,
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_BASE_REF": "main",
        "GITHUB_ACTIONS": "true",
    }.items():
        monkeypatch.setenv(name, value)

    assert main(["verdict", "--codeql", str(sarif)]) == status
    assert "example" not in capsys.readouterr().out


# --- the digests --------------------------------------------------------------------------------
PIN = "broker:1@sha256:" + "a" * 64
OTHER = "broker:2@sha256:" + "c" * 64


def registry(status: int):
    """Every tag names another digest than the pinned one."""

    def fetch(url, headers):
        body = json.dumps({"manifests": []}).encode()
        return status, {"docker-content-digest": "sha256:" + "b" * 64}, body

    return fetch


@pytest.mark.parametrize(
    ("head", "answers", "status"),
    [(PIN, 200, 0), (OTHER, 200, 1), (PIN, 500, 1)],
    ids=["main-has-it-too", "brought", "not-asked"],
)
def test_a_pin_the_base_has_too_does_not_fail_a_pull_request(tmp_path, head, answers, status):
    base = pull_request(
        tmp_path / "r", {"compose.yaml": compose(PIN)}, {"compose.yaml": compose(head)}
    )

    assert digests(registry(answers), base.root / "compose.yaml", base) == status
    assert digests(registry(answers), base.root / "compose.yaml") == 1
