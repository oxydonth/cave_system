"""Which published release the server rehearsal updates from (tests/server/published.sh), with a
stand-in for ``gh`` and a repository made here: no network and no machine."""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent


def git(cwd: Path, *args: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@invalid")
    signing = ("-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
    hooks = ("-c", "core.hooksPath=/dev/null")
    return subprocess.run(
        ["git", *identity, *signing, *hooks, *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A main branch with the releases v1 to v4 and the commit under test on top, and a release
    ``aside`` that is no ancestor of it."""
    here = tmp_path / "repository"
    here.mkdir()
    git(here, "init", "--quiet", "--initial-branch=main")
    for name in ("v1", "v2", "v3", "v4"):
        git(here, "commit", "--quiet", "--allow-empty", "-m", name)
        git(here, "tag", name)
    git(here, "switch", "--quiet", "-c", "branch", "v2")
    git(here, "commit", "--quiet", "--allow-empty", "-m", "aside")
    git(here, "tag", "aside")
    git(here, "switch", "--quiet", "main")
    git(here, "commit", "--quiet", "--allow-empty", "-m", "under test")
    return here


def release(tag: str, days_old: float, **more: bool) -> dict:
    """A release as GitHub's API lists it."""
    published = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days_old)
    return {
        "tag_name": tag,
        "published_at": published.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "draft": False,
        "prerelease": False,
        **more,
    }


def choose(
    tmp_path: Path, repository: Path, ask: str, *pages: list[dict], gh_status: int = 0
) -> tuple[int, str | None, list[str]]:
    """Run the choice with a ``gh`` that answers with these pages, as ``gh api --paginate`` prints
    them (one array after the other). Returns the exit status, the tag chosen and ``gh``'s
    arguments; ``ask`` is what follows the function's name, "" or "DAYS BOUND"."""
    (tmp_path / "pages.json").write_text("".join(json.dumps(page) for page in pages))
    stand_in = tmp_path / "bin" / "gh"
    stand_in.parent.mkdir(exist_ok=True)
    stand_in.write_text(
        f'#!/bin/sh\nprintf \'%s\\n\' "$@" > "{tmp_path}/args"\n'
        f'cat "{tmp_path}/pages.json"\nexit {gh_status}\n'
    )
    stand_in.chmod(0o755)
    facts = tmp_path / "run" / "facts"
    facts.mkdir(parents=True, exist_ok=True)
    (facts / "published-tag").unlink(missing_ok=True)
    (tmp_path / "run" / "results.tsv").unlink(missing_ok=True)
    done = subprocess.run(
        [
            "bash",
            "-c",
            f". '{SERVER / 'lib.sh'}'; . '{SERVER / 'published.sh'}'\n"
            f"REPOSITORY='{repository}'; find_the_published_release {ask}",
        ],
        env={
            **os.environ,
            "PATH": f"{stand_in.parent}{os.pathsep}{os.environ['PATH']}",
            "REHEARSAL_DIR": str(tmp_path / "run"),
            "GITHUB_REPOSITORY": "owner/name",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    (tmp_path / "said").write_text(done.stdout)
    chosen = facts / "published-tag"
    tag = chosen.read_text() if chosen.exists() else None
    if tag is not None:
        assert (facts / "published-commit").read_text() == git(repository, "rev-parse", tag)
    return done.returncode, tag, (tmp_path / "args").read_text().split()


def note(tmp_path: Path) -> str:
    """The line the choice left for the machine's summary, as summary.sh prints it."""
    summary = subprocess.run(
        ["bash", str(SERVER / "summary.sh")],
        env={
            **{key: value for key, value in os.environ.items() if not key.startswith("GITHUB_")},
            "REHEARSAL_DIR": str(tmp_path / "run"),
        },
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    [line] = summary.split("### Notes\n")[1].strip().splitlines()
    return line


def test_the_newest_release_at_least_that_old_is_chosen_over_all_pages(tmp_path, repository):
    # The one to choose is on the second page, and the list is not in the order of age.
    status, tag, args = choose(
        tmp_path,
        repository,
        "30 v1",
        [release("v4", 1), release("v3", 29.9)],
        [release("v1", 90), release("v2", 30.1)],
    )

    assert (status, tag) == (0, "v2")
    assert "--paginate" in args
    assert "repos/owner/name/releases?per_page=100" in args
    # The bound did not decide, and the summary does not say it did.
    assert note(tmp_path) == "- : to update from v2"


def test_without_an_age_it_is_the_newest_release(tmp_path, repository):
    releases = [release("v3", 2), release("v4", 0), release("v1", 90)]

    assert choose(tmp_path, repository, "", releases)[:2] == (0, "v4")


@pytest.mark.parametrize(
    "older",
    [[release("v1", 90), release("v2", 40)], []],
    ids=["releases before the bound are old enough", "no release is old enough"],
)
def test_the_bound_is_taken_while_it_is_younger_than_that(tmp_path, repository, older):
    releases = [release("v4", 1), release("v3", 6), *older]

    assert choose(tmp_path, repository, "30 v3", releases)[:2] == (0, "v3")
    assert note(tmp_path).startswith(
        "- : to update from v3; the bound decided: no release from v3 on was published 30 days ago"
    )
    assert "ops/update-steps.txt" in note(tmp_path)
    assert "the bound decided" in (tmp_path / "said").read_text()


def test_the_bound_does_not_decide_once_a_release_after_it_is_that_old(tmp_path, repository):
    releases = [release("v4", 1), release("v3", 31), release("v2", 90)]

    assert choose(tmp_path, repository, "30 v2", releases)[:2] == (0, "v3")
    assert "bound" not in note(tmp_path)


def test_the_bound_itself_when_old_enough_is_an_ordinary_choice(tmp_path, repository):
    releases = [release("v4", 1), release("v3", 40), release("v1", 90)]

    assert choose(tmp_path, repository, "30 v3", releases)[:2] == (0, "v3")
    assert "bound" not in note(tmp_path)


@pytest.mark.parametrize(
    ("releases", "bound", "said"),
    [
        ([release("v1", 90)], "v2", "v2 (ops/update-steps.txt), is not published"),
        ([release("v1", 90), release("v2", 80, draft=True)], "v2", "is not published"),
        ([release("v1", 90), release("aside", 80)], "aside", "is not an ancestor"),
        ([release("v1", 90), release("gone", 80)], "gone", "is not an ancestor"),
    ],
    ids=["not listed", "a draft", "on a side branch", "without a tag"],
)
def test_a_bound_that_is_no_published_ancestor_fails_and_says_so(
    tmp_path, repository, releases, bound, said
):
    status, tag, _ = choose(tmp_path, repository, f"30 {bound}", releases)

    assert (status, tag) == (1, None)
    assert said in (tmp_path / "said").read_text()


@pytest.mark.parametrize("field", ["draft", "prerelease"])
def test_a_draft_and_a_pre_release_are_no_releases(tmp_path, repository, field):
    releases = [release("v3", 40, **{field: True}), release("v2", 50), release("v1", 90)]

    assert choose(tmp_path, repository, "30 v1", releases)[:2] == (0, "v2")


def test_only_an_ancestor_other_than_the_commit_under_test_is_chosen(tmp_path, repository):
    git(repository, "tag", "itself")
    releases = [release("aside", 40), release("itself", 41), release("v1", 50)]

    assert choose(tmp_path, repository, "", releases)[:2] == (0, "v1")
    assert choose(tmp_path, repository, "30 v1", releases)[:2] == (0, "v1")


def test_a_list_cut_short_by_a_failing_gh_chooses_nothing(tmp_path, repository):
    # One page arrived before the failure; what it names is not the answer to the question.
    status, tag, _ = choose(tmp_path, repository, "", [release("v1", 90)], gh_status=1)

    assert status != 0
    assert tag is None


def test_without_any_such_release_the_choice_fails(tmp_path, repository):
    status, tag, _ = choose(tmp_path, repository, "", [release("aside", 40)])

    assert status != 0
    assert tag is None


def bound_of(published: Path) -> str:
    said = subprocess.run(
        ["bash", "-c", f"set -euo pipefail; . '{published}'; echo \"${{OLDEST_DIRECT_RELEASE}}\""],
        check=True,
        capture_output=True,
        text=True,
    )
    return said.stdout.strip()


def test_the_part_on_an_older_release_asks_for_30_days_and_the_tracked_bound(tmp_path):
    """The bound is the newest release that must not be jumped over, from the servers' own list."""
    part = (SERVER / "16-from-older-release.sh").read_text(encoding="utf-8")
    assert '\nupdate_from_the_published_release 30 "${OLDEST_DIRECT_RELEASE}"\n' in part

    listed = SERVER.parents[1] / "ops" / "update-steps.txt"
    assert re.fullmatch(r"v\d{4}\.\d\d\.\d\d\.\d+", bound_of(SERVER / "published.sh"))
    last = listed.read_text(encoding="utf-8").splitlines()[-1]
    assert last.startswith(f"{bound_of(SERVER / 'published.sh')} ")

    copy = tmp_path / "tests" / "server" / "published.sh"
    copy.parent.mkdir(parents=True)
    shutil.copy(SERVER / "published.sh", copy)
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops" / "update-steps.txt").write_text(
        "# v2026.12.31.1 a comment\nv2026.12.21.4 One.\nv2026.12.30.2 Another, after v1.\n"
    )
    assert bound_of(copy) == "v2026.12.30.2"


@pytest.mark.parametrize("installed", [True, False])
def test_the_published_install_is_stopped_and_removed_before_the_next(tmp_path, installed):
    """The command the machine gets, run here: ``sudo`` is a stand-in that only removes."""
    home, data = tmp_path / "published", tmp_path / "data"
    home.mkdir()
    data.mkdir()
    if installed:
        (home / ".env").write_text("")
    said = tmp_path / "said"
    script = f"""
. '{SERVER / "lib.sh"}'; . '{SERVER / "published.sh"}'
DIR='{home}'; DATA='{data}'
sudo() {{ echo "$*" >> '{said}'; if [ "$1" = rm ]; then "$@"; fi; }}
vm() {{ (eval "$1"); }}
remove_the_published_install
"""
    subprocess.run(
        ["bash", "-c", script],
        env={**os.environ, "REHEARSAL_DIR": str(tmp_path / "run")},
        check=True,
        capture_output=True,
    )

    recorded = [f"cat {data}/.cave/ops/update.json", "-u cave ./cave status"]
    stopped = ["-u cave ./cave down"] if installed else []
    assert said.read_text().splitlines() == [*recorded, *stopped, f"rm -rf {home} {data}"]
    assert (tmp_path / "run" / "logs" / "from-release.txt").is_file()
    assert not home.exists()
    assert not data.exists()


def test_the_forge_replaces_published_git_also_with_an_older_release(tmp_path, repository):
    """forge.sh for real, its directories moved here; ``runuser``, ``systemctl`` and the question
    whether the daemon answers are stand-ins."""
    forge = tmp_path / "forge"
    script = tmp_path / "forge.sh"
    text = (SERVER / "forge.sh").read_text()
    for there, here in (
        ("FORGE=/srv/forge", f"FORGE='{forge}'"),
        ("/etc/systemd/system/forge.service", f"{tmp_path}/forge.service"),
    ):
        assert there in text
        text = text.replace(there, here)
    script.write_text(text)
    forge.mkdir()
    git(tmp_path, "clone", "--quiet", "--bare", str(repository), str(forge / "staging.git"))
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir()
    real_git = shutil.which("git")
    for name, body in (
        ("runuser", 'shift 3\nexec "$@"'),
        ("systemctl", "exit 0"),
        ("git", f'[ "$1" = ls-remote ] && exit 0\nexec "{real_git}" "$@"'),
    ):
        (stand_ins / name).write_text(f"#!/bin/sh\n{body}\n")
        (stand_ins / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{stand_ins}{os.pathsep}{os.environ['PATH']}"}

    for tag in ("v4", "v1"):  # the newest release first, then an older one, as the parts do
        subprocess.run(
            ["bash", str(script), "published", tag, tag], env=env, check=True, capture_output=True
        )

        published = forge / "published.git"
        assert git(published, "rev-parse", "main") == git(repository, "rev-parse", tag)
        assert git(published, "tag", "--list") == tag
