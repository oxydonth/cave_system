"""The security scan's own parts (security/scan.py): reading the scanners' results, the verdict
against the accepted list, the requirements made from uv.lock and the digest check."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest

from security.scan import (
    ACCEPTED,
    Finding,
    check_digest,
    codeql_findings,
    grype_findings,
    judge,
    load_accepted,
    locked_requirements,
    pip_audit_findings,
    registry_of,
    report,
    verdict_command,
)

TODAY = date(2026, 12, 11)
ADVISORY = Finding("pip-audit", "orjson", "PYSEC-2026-1")
IMAGE_CVE = Finding("grype", "eclipse-mosquitto", "CVE-2026-2")
OWN_CODE = Finding("codeql", "ops/cave_ops/example.py", "py/example-rule")


def accepted_list(*entries: str) -> str:
    return "accepted:\n" + "".join(entries)


def entry(scanner: str, where: str, ids: list[str], accepted: str, review: str) -> str:
    listed = "".join(f"      - {i}\n" for i in ids)
    return (
        f"  - scanner: {scanner}\n    where: {where}\n    ids:\n{listed}"
        f"    reason: a reason\n    date: {accepted}\n    review: {review}\n"
    )


def verdict(findings, ran, text):
    return judge(findings, ran, load_accepted(text), TODAY)


# --- the verdict --------------------------------------------------------------------------------
def test_a_finding_the_list_accepts_passes():
    text = accepted_list(entry("pip-audit", "orjson", ["PYSEC-2026-1"], "2026-12-11", "2027-03-11"))
    result = verdict({ADVISORY}, ["pip-audit"], text)
    assert result.ok
    assert result.accepted == [ADVISORY]


def test_a_finding_the_list_does_not_name_fails():
    result = verdict({ADVISORY, IMAGE_CVE}, ["pip-audit", "grype"], accepted_list())
    assert not result.ok
    assert result.unaccepted == [IMAGE_CVE, ADVISORY]


def test_an_entry_past_its_review_date_fails():
    text = accepted_list(entry("pip-audit", "orjson", ["PYSEC-2026-1"], "2026-10-01", "2026-12-10"))
    result = verdict({ADVISORY}, ["pip-audit"], text)
    assert not result.ok
    assert result.problems == [
        Finding("pip-audit", "orjson", "past its review date 2026-12-10: PYSEC-2026-1")
    ]


def test_an_entry_that_matches_nothing_fails():
    text = accepted_list(
        entry("pip-audit", "orjson", ["PYSEC-2026-1", "PYSEC-2025-9"], "2026-12-11", "2027-03-11")
    )
    result = verdict({ADVISORY}, ["pip-audit"], text)
    assert not result.ok
    assert result.problems == [
        Finding("pip-audit", "orjson", "PYSEC-2025-9 matches nothing any more; remove it")
    ]


def test_a_review_date_more_than_90_days_after_fails():
    text = accepted_list(entry("pip-audit", "orjson", ["PYSEC-2026-1"], "2026-12-11", "2027-03-12"))
    assert not verdict({ADVISORY}, ["pip-audit"], text).ok


def test_entries_of_a_scanner_that_did_not_run_are_not_judged():
    text = accepted_list(entry("grype", "eclipse-mosquitto", ["CVE-1"], "2026-01-01", "2026-02-01"))
    assert verdict({ADVISORY}, ["codeql"], text).ok


def test_the_same_identifier_elsewhere_is_not_accepted():
    text = accepted_list(entry("grype", "cave-sim", ["CVE-2026-2"], "2026-12-11", "2027-03-11"))
    result = verdict({IMAGE_CVE}, ["grype"], text)
    assert result.unaccepted == [IMAGE_CVE]


def test_the_report_names_public_findings_and_only_counts_the_own_codes():
    stale = entry("codeql", "ops/cave_ops/stale.py", ["py/stale-rule"], "2026-12-11", "2027-03-11")
    old = entry("pip-audit", "pyyaml", ["PYSEC-2020-1"], "2026-12-11", "2027-03-11")
    result = verdict(
        {ADVISORY, IMAGE_CVE, OWN_CODE}, ["pip-audit", "grype", "codeql"], accepted_list(stale, old)
    )
    text = "\n".join(report(result, ["pip-audit", "grype", "codeql"]))
    assert "accepted list: pip-audit pyyaml: PYSEC-2020-1 matches nothing any more" in text
    assert "accepted list: 1 problem(s) with codeql's entries" in text
    assert "stale" not in text
    assert "not accepted: orjson PYSEC-2026-1" in text
    assert "not accepted: eclipse-mosquitto CVE-2026-2" in text
    assert "codeql: 1 finding(s) not accepted, 0 accepted" in text
    assert "example" not in text
    assert text.endswith("verdict: failed")


def test_the_command_writes_the_job_summary_and_fails_on_a_new_finding(
    tmp_path, monkeypatch, capsys
):
    accepted = tmp_path / "accepted.yaml"
    accepted.write_text(accepted_list(), encoding="utf-8")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert verdict_command({OWN_CODE}, ["codeql"], accepted, TODAY) == 1
    assert "codeql: 1 finding(s) not accepted" in summary.read_text(encoding="utf-8")
    assert "example" not in capsys.readouterr().out + summary.read_text(encoding="utf-8")
    assert verdict_command(set(), ["codeql"], accepted, TODAY) == 0


@pytest.mark.parametrize(
    "text",
    [
        "accepted:\n  - scanner: pip-audit\n    where: x\n",
        accepted_list(entry("trivy", "x", ["CVE-1"], "2026-12-11", "2027-01-11")),
        accepted_list(entry("grype", "x", [], "2026-12-11", "2027-01-11")),
        accepted_list(entry("grype", "x", ["CVE-1"], "soon", "2027-01-11")),
    ],
)
def test_a_malformed_entry_is_refused(text):
    with pytest.raises(ValueError, match="entry 1"):
        load_accepted(text)


def test_the_repository_s_accepted_list_is_well_formed():
    entries = load_accepted(ACCEPTED.read_text(encoding="utf-8"))
    assert entries
    for accepted in entries:
        assert (accepted.review - accepted.accepted).days <= 90, accepted


# --- the scanners' results ----------------------------------------------------------------------
def test_pip_audit_s_report_gives_each_advisory_of_each_package():
    report_ = {
        "dependencies": [
            {"name": "OrJSON", "version": "3", "vulns": [{"id": "PYSEC-2026-1"}, {"id": "GHSA-x"}]},
            {"name": "ruff", "version": "1", "vulns": []},
        ]
    }
    assert pip_audit_findings(report_) == {
        ADVISORY,
        Finding("pip-audit", "orjson", "GHSA-x"),
    }


def test_grype_counts_high_and_critical_only():
    matches = [
        {"vulnerability": {"id": f"CVE-{severity}", "severity": severity}}
        for severity in ("Critical", "High", "Medium", "Low", "Negligible", "Unknown")
    ]
    assert grype_findings("cave-sim", {"matches": matches}) == {
        Finding("grype", "cave-sim", "CVE-Critical"),
        Finding("grype", "cave-sim", "CVE-High"),
    }


def test_codeql_counts_a_rule_once_per_file():
    def result(uri: str, rule: str) -> dict[str, object]:
        location = {"physicalLocation": {"artifactLocation": {"uri": uri}, "region": {}}}
        return {"ruleId": rule, "locations": [location]}

    sarif = {
        "runs": [{"results": [result("a.py", "r1"), result("a.py", "r1"), result("b.py", "r1")]}]
    }
    assert codeql_findings(sarif) == {
        Finding("codeql", "a.py", "r1"),
        Finding("codeql", "b.py", "r1"),
    }


def test_every_package_uv_lock_takes_from_a_registry_is_audited_on_every_platform():
    lock = """
[[package]]
name = "cave-system"
version = "0.1.0"
source = { virtual = "." }

[[package]]
name = "dbus-fast"
version = "5.0.22"
source = { registry = "https://pypi.org/simple" }
resolution-markers = ["sys_platform == 'linux'"]

[[package]]
name = "orjson"
version = "3.13.0"
source = { registry = "https://pypi.org/simple" }
"""
    assert locked_requirements(lock) == ["dbus-fast==5.0.22", "orjson==3.13.0"]
    repository = Path(__file__).resolve().parents[2] / "uv.lock"
    assert "homeassistant==" in "\n".join(locked_requirements(repository.read_text("utf-8")))


# --- the digests --------------------------------------------------------------------------------
DIGEST = "sha256:" + "a" * 64
INDEX = {
    "manifests": [
        {"digest": "sha256:" + "1" * 64, "platform": {"os": "linux", "architecture": "amd64"}},
        {"digest": "sha256:" + "2" * 64, "platform": {"os": "linux", "architecture": "arm64"}},
        {"digest": "sha256:" + "3" * 64, "platform": {"os": "unknown", "architecture": "unknown"}},
    ]
}


class Registry:
    """A registry that asks for an anonymous token first, as Docker Hub and ghcr.io do."""

    def __init__(self, digest: str, manifest: Mapping[str, object]) -> None:
        self.digest, self.manifest, self.urls = digest, manifest, []

    def __call__(self, url, headers):
        self.urls.append(url)
        if url.startswith("https://auth.example/token"):
            return 200, {}, json.dumps({"token": "t"}).encode()
        if headers.get("Authorization") != "Bearer t":
            challenge = 'Bearer realm="https://auth.example/token",service="registry.example"'
            return 401, {"www-authenticate": challenge}, b""
        return 200, {"docker-content-digest": self.digest}, json.dumps(self.manifest).encode()


def test_a_pinned_digest_that_is_the_tag_s_multi_platform_index_passes():
    registry = Registry(DIGEST, INDEX)
    assert check_digest(registry, f"eclipse-mosquitto:2.0.23@{DIGEST}") == []
    assert (
        registry.urls[0]
        == "https://registry-1.docker.io/v2/library/eclipse-mosquitto/manifests/2.0.23"
    )
    assert "scope=repository:library/eclipse-mosquitto:pull" in registry.urls[1]


def test_a_digest_that_is_not_the_tag_s_fails():
    registry = Registry("sha256:" + "b" * 64, INDEX)
    problems = check_digest(registry, f"ghcr.io/koenkk/zigbee2mqtt:2.14.3@{DIGEST}")
    assert len(problems) == 1
    assert "ghcr.io/koenkk/zigbee2mqtt:2.14.3 is sha256:bbbb" in problems[0]


def test_a_digest_of_one_platform_s_image_fails():
    single = {"config": {}, "layers": []}
    problems = check_digest(Registry(DIGEST, single), f"eclipse-mosquitto:2.0.23@{DIGEST}")
    assert problems == [
        f"eclipse-mosquitto:2.0.23@{DIGEST}: the digest is one platform's image, "
        "not a multi-platform index"
    ]


def test_an_index_without_arm64_fails():
    amd64_only = {"manifests": INDEX["manifests"][:1]}
    problems = check_digest(Registry(DIGEST, amd64_only), f"eclipse-mosquitto:2.0.23@{DIGEST}")
    assert problems == [
        f"eclipse-mosquitto:2.0.23@{DIGEST}: the index has no image for linux/arm64"
    ]


def test_a_reference_without_a_tag_and_digest_fails_without_asking():
    registry = Registry(DIGEST, INDEX)
    assert check_digest(registry, "eclipse-mosquitto:2.0.23")
    assert registry.urls == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("eclipse-mosquitto", ("registry-1.docker.io", "library/eclipse-mosquitto")),
        ("wmbusmeters/wmbusmeters", ("registry-1.docker.io", "wmbusmeters/wmbusmeters")),
        ("ghcr.io/home-assistant/home-assistant", ("ghcr.io", "home-assistant/home-assistant")),
    ],
)
def test_registry_of(name, expected):
    assert registry_of(name) == expected
