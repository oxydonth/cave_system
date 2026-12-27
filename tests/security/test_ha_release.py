"""The weekly comparison of the pinned Home Assistant with the newest release
(security/ha_release.py): when the one issue is opened, updated, closed or left alone."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from security import ha_release
from security.ha_release import TITLE, Unusable, body, due, parse, pinned_version, run

ROOT = Path(__file__).resolve().parents[2]


class FakeGh:
    def __init__(self, newest: str, issues: Sequence[dict[str, Any]] = ()) -> None:
        self.newest = newest
        self.issues = list(issues)
        self.writes: list[list[str]] = []

    def __call__(self, arguments: Sequence[str]) -> str:
        if arguments[0] == "api":
            return self.newest + "\n"
        if list(arguments[:2]) == ["issue", "list"]:
            asked = dict(zip(arguments[2::2], arguments[3::2], strict=True))
            # Another name of the bot finds nothing on GitHub, and without "all" a closed issue
            # is not listed. What is listed may still hold anybody's issue.
            assert asked["--author"] == "github-actions[bot]"
            assert set(asked["--json"].split(",")) >= {"number", "title", "state", "body", "author"}
            every = asked.get("--state") == "all"
            return json.dumps([i for i in self.issues if every or i["state"] == "OPEN"])
        self.writes.append(list(arguments))
        return ""


BOT = {"login": "app/github-actions", "is_bot": True}


def issue(
    state: str, text: str, number: int = 7, title: str = TITLE, author: dict[str, Any] = BOT
) -> dict[str, Any]:
    return {"number": number, "title": title, "state": state, "body": text, "author": author}


def test_of_the_daily_runs_only_mondays_ask() -> None:
    week = [date(2026, 11, day) for day in range(2, 9)]  # Monday to Sunday

    assert [due("schedule", day) for day in week] == [
        True,
        False,
        False,
        False,
        False,
        False,
        False,
    ]
    assert all(due("workflow_dispatch", day) for day in week)


def test_versions_are_compared_as_numbers() -> None:
    assert parse("2026.9.3") < parse("2026.10.0") < parse("2026.10.10") < parse("2027.1.0")


# The last but one is a version in the digits of another script.
NOT_VERSIONS = [
    "",
    "2026.13.0",
    "2026.1",
    "2026.12.0b1",
    "v2026.12.1",
    "2026.12.1; id",
    "2026.12.1\nx",
    "\u0662\u0660\u0662\u0666.1.1",
    "@someone",
]


@pytest.mark.parametrize("tag", NOT_VERSIONS)
def test_a_tag_that_is_not_a_version_writes_nothing_and_is_not_repeated(tag: str) -> None:
    fake = FakeGh(tag)

    with pytest.raises(Unusable) as refused:
        run(fake, "2026.12.2")

    assert fake.writes == []
    assert not tag or tag not in str(refused.value)


@pytest.mark.parametrize("newest", ["2026.12.2", "2026.9.9"])
def test_nothing_is_opened_while_the_pin_is_the_newest(newest: str) -> None:
    fake = FakeGh(newest)

    run(fake, "2026.12.2")

    assert fake.writes == []


def test_a_newer_release_opens_one_issue() -> None:
    # Another issue of the workflow's is not the one.
    fake = FakeGh("2027.1.0", [issue("OPEN", "other", title="something else")])

    run(fake, "2026.12.2")

    assert fake.writes == [
        ["issue", "create", "--title", TITLE, "--body", body("2026.12.2", "2027.1.0")]
    ]


def test_the_open_issue_is_updated_and_not_doubled() -> None:
    fake = FakeGh("2027.2.0", [issue("OPEN", body("2026.12.2", "2027.1.0"))])

    run(fake, "2026.12.2")

    assert fake.writes == [
        ["issue", "edit", "7", "--body", body("2026.12.2", "2027.2.0")],
    ]


def test_an_issue_that_says_it_already_is_left_alone() -> None:
    edited_on_the_web = body("2026.12.2", "2027.1.0").replace("\n", "\r\n")
    fake = FakeGh("2027.1.0", [issue("OPEN", edited_on_the_web)])

    run(fake, "2026.12.2")

    assert fake.writes == []


def test_an_issue_closed_by_hand_comes_back_only_for_a_newer_release() -> None:
    closed = [issue("CLOSED", body("2026.12.2", "2027.1.0"))]
    same = FakeGh("2027.1.0", closed)
    newer = FakeGh("2027.1.1", closed)

    run(same, "2026.12.2")
    run(newer, "2026.12.2")

    assert same.writes == []
    assert [write[1] for write in newer.writes] == ["create"]


@pytest.mark.parametrize(
    "author",
    [
        {"login": "somebody", "is_bot": False},
        {"login": "app/some-other-app", "is_bot": True},
        {"login": "app/github-actions", "is_bot": False},
    ],
)
@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_an_issue_of_anybody_else_is_never_taken_for_ours(
    state: str, author: dict[str, Any]
) -> None:
    theirs = issue(state, body("2026.12.2", "2027.1.0"), number=8, author=author)
    newer = FakeGh("2027.1.0", [theirs])
    caught_up = FakeGh("2027.1.0", [theirs])

    run(newer, "2026.12.2")
    run(caught_up, "2027.1.0")

    assert [write[1] for write in newer.writes] == ["create"]
    assert caught_up.writes == []


def test_a_failure_of_gh_is_one_line_with_what_gh_said(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fails(arguments: Sequence[str]) -> str:
        raise subprocess.CalledProcessError(1, "gh", stderr="HTTP 403: no\nrate limit\n")

    monkeypatch.setattr(ha_release, "gh", fails)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)

    assert ha_release.main() == 1

    said = capsys.readouterr().err
    assert said.count("\n") == 1
    assert "HTTP 403: no rate limit" in said


def test_the_issue_is_closed_once_the_pin_has_caught_up() -> None:
    fake = FakeGh("2027.1.0", [issue("OPEN", body("2026.12.2", "2027.1.0"))])

    run(fake, "2027.1.0")

    assert fake.writes == [["issue", "close", "7", "--comment", "2027.1.0 is pinned now."]]


def test_the_pin_of_compose_yaml_is_read() -> None:
    text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    image = yaml.safe_load(text)["services"]["homeassistant"]["image"]

    assert image.startswith(f"ghcr.io/home-assistant/home-assistant:{pinned_version(text)}@")


def test_only_the_job_that_writes_issues_may_and_never_on_a_pull_request() -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "security-scan.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    assert [name for name, job in jobs.items() if "issues" in job.get("permissions", {})] == [
        "home-assistant"
    ]
    job = jobs["home-assistant"]
    assert job["if"] == "github.event_name != 'pull_request'"
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert job["steps"][-1]["run"] == f"python3 -m {ha_release.__name__}"
