"""The security scan's own parts (docs/operations.md, "The security scan"; work package 53).

    python -m security.scan dependencies [--output FILE]
        pip-audit over every package uv.lock locks, then the verdict on its findings.
    python -m security.scan digests
        Each image pinned in compose.yaml: its digest is still its tag's, and it is the
        multi-platform index with x86-64 and ARM64 (asks the registries).
    python -m security.scan verdict [--pip-audit FILE] [--grype WHERE=FILE ...] [--codeql FILE ...]
        The findings of the scanners that ran, against security/accepted.yaml.

``make scan`` runs the first two; .github/workflows/security-scan.yml runs all three. Each asks
the network, so none of them is part of ``make check`` or of the pipeline's ``ci-ok``.

The verdict fails on a finding that the accepted list does not name, on an entry past its review
date or with a review date more than 90 days after its date, and on an identifier of an entry
that matches no finding of a scanner that ran (as a line of tests/server/known-findings.tsv
does). Entries of a scanner that did not run are not judged. A known vulnerability of a public
package or image (pip-audit, Grype) is public knowledge and is printed with its identifier; a
finding in the system's own code (CodeQL) is counted only: it is in GitHub's code scanning.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
ACCEPTED = ROOT / "security" / "accepted.yaml"
SCANNERS = ("pip-audit", "grype", "codeql")
PUBLIC = frozenset({"pip-audit", "grype"})
"""The scanners whose findings are known vulnerabilities of public packages and images."""
SEVERITIES = frozenset({"High", "Critical"})
"""Grype's severities that count: "high" upwards on its own scale."""
LONGEST_ACCEPTANCE = timedelta(days=90)
PLATFORMS = ("linux/amd64", "linux/arm64")


@dataclass(frozen=True, order=True)
class Finding:
    """One finding: which scanner, where (a package, an image's repository, a file), what."""

    scanner: str
    where: str
    id: str


@dataclass(frozen=True)
class Entry:
    """One entry of the accepted list."""

    scanner: str
    where: str
    ids: tuple[str, ...]
    reason: str
    accepted: date
    review: date


# --------------------------------------------------------------------------- reading the results
def pip_audit_findings(report: Mapping[str, Any]) -> set[Finding]:
    """The findings of a pip-audit JSON report: each advisory of each package."""
    return {
        Finding("pip-audit", str(dependency["name"]).lower(), str(vulnerability["id"]))
        for dependency in report.get("dependencies", [])
        for vulnerability in dependency.get("vulns", [])
    }


def grype_findings(where: str, report: Mapping[str, Any]) -> set[Finding]:
    """The findings of a Grype JSON report of the image ``where``, "High" and "Critical" only."""
    return {
        Finding("grype", where, str(match["vulnerability"]["id"]))
        for match in report.get("matches", [])
        if match["vulnerability"].get("severity") in SEVERITIES
    }


def codeql_findings(sarif: Mapping[str, Any]) -> set[Finding]:
    """The findings of a CodeQL SARIF file: each rule once per file it reports."""
    found: set[Finding] = set()
    for run in sarif.get("runs", []):
        for result in run.get("results", []):
            locations = result.get("locations") or [{}]
            uri = locations[0].get("physicalLocation", {}).get("artifactLocation", {}).get("uri")
            found.add(Finding("codeql", str(uri or "?"), str(result.get("ruleId", "?"))))
    return found


# ------------------------------------------------------------------------ the accepted findings
def load_accepted(text: str) -> list[Entry]:
    """The entries of an accepted list; ``ValueError`` names the first that is malformed."""
    document = yaml.safe_load(text) or {}
    entries: list[Entry] = []
    for number, raw in enumerate(document.get("accepted") or [], start=1):
        keys = {"scanner", "where", "ids", "reason", "date", "review"}
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError(f"entry {number}: it needs exactly the keys {sorted(keys)}")
        scanner, ids = raw["scanner"], raw["ids"]
        if scanner not in SCANNERS:
            raise ValueError(f"entry {number}: the scanner {scanner!r} is not one of {SCANNERS}")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError(f"entry {number}: ids must be a list of identifiers")
        if not isinstance(raw["date"], date) or not isinstance(raw["review"], date):
            raise ValueError(f"entry {number}: date and review must be dates (YYYY-MM-DD)")
        if not str(raw["reason"]).strip():
            raise ValueError(f"entry {number}: the reason is empty")
        entries.append(
            Entry(
                scanner,
                str(raw["where"]),
                tuple(ids),
                str(raw["reason"]),
                raw["date"],
                raw["review"],
            )
        )
    return entries


@dataclass
class Verdict:
    """What the verdict found; ``ok`` when there is nothing to do."""

    unaccepted: list[Finding]
    accepted: list[Finding]
    problems: list[Finding]
    """What is wrong with the accepted list, per scanner and place, as a ``Finding``."""

    @property
    def ok(self) -> bool:
        return not self.unaccepted and not self.problems


def judge(
    findings: Iterable[Finding], ran: Iterable[str], entries: Iterable[Entry], today: date
) -> Verdict:
    """The findings of the scanners in ``ran`` against the accepted ``entries``."""
    found = set(findings)
    scanners = set(ran)
    accepted: dict[Finding, Entry] = {}
    problems: list[Finding] = []
    for entry in entries:
        if entry.review - entry.accepted > LONGEST_ACCEPTANCE:
            problems.append(
                Finding(
                    entry.scanner,
                    entry.where,
                    f"review date {entry.review} is more than 90 days after",
                )
            )
        if entry.scanner not in scanners:
            continue
        if entry.review < today:
            problems.append(
                Finding(
                    entry.scanner,
                    entry.where,
                    f"past its review date {entry.review}: {', '.join(entry.ids)}",
                )
            )
        for identifier in entry.ids:
            finding = Finding(entry.scanner, entry.where, identifier)
            if finding in found:
                accepted[finding] = entry
            else:
                problems.append(
                    Finding(
                        entry.scanner,
                        entry.where,
                        f"{identifier} matches nothing any more; remove it",
                    )
                )
    unaccepted = sorted(f for f in found if f.scanner in scanners and f not in accepted)
    return Verdict(unaccepted, sorted(accepted), problems)


def report(verdict: Verdict, ran: Iterable[str]) -> list[str]:
    """The verdict as lines for the log and the job summary. A finding of the system's own code
    (not in ``PUBLIC``) appears as a count only."""
    lines: list[str] = []
    for scanner in sorted(set(ran)):
        new = [f for f in verdict.unaccepted if f.scanner == scanner]
        old = [f for f in verdict.accepted if f.scanner == scanner]
        lines.append(f"{scanner}: {len(new)} finding(s) not accepted, {len(old)} accepted")
        if scanner in PUBLIC:
            lines.extend(f"  not accepted: {f.where} {f.id}" for f in new)
        elif new:
            lines.append("  (the system's own code: see the repository's code scanning alerts)")
    for scanner in sorted({problem.scanner for problem in verdict.problems}):
        problems = [p for p in verdict.problems if p.scanner == scanner]
        if scanner in PUBLIC:
            lines.extend(f"accepted list: {p.scanner} {p.where}: {p.id}" for p in problems)
        else:
            lines.append(
                f"accepted list: {len(problems)} problem(s) with {scanner}'s entries (past the "
                "review date, or matching nothing any more): see security/accepted.yaml"
            )
    lines.append("verdict: ok" if verdict.ok else "verdict: failed")
    return lines


def verdict_command(
    findings: set[Finding], ran: list[str], accepted: Path = ACCEPTED, today: date | None = None
) -> int:
    entries = load_accepted(accepted.read_text(encoding="utf-8"))
    result = judge(findings, ran, entries, today or date.today())
    lines = report(result, ran)
    print("\n".join(lines))  # noqa: T201 - the command's output
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("```\n" + "\n".join(lines) + "\n```\n")
    return 0 if result.ok else 1


# ------------------------------------------------------------------------- Python dependencies
def locked_requirements(lock_text: str) -> list[str]:
    """``name==version`` for every package uv.lock takes from a registry, on every platform."""
    return sorted(
        f"{package['name']}=={package['version']}"
        for package in tomllib.loads(lock_text).get("package", [])
        if "registry" in package.get("source", {}) and "version" in package
    )


def dependencies(output: Path) -> int:
    """pip-audit over uv.lock into ``output`` (JSON), then the verdict on it."""
    requirements = locked_requirements((ROOT / "uv.lock").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="cave-scan-") as scratch:
        listed = Path(scratch) / "requirements.txt"
        listed.write_text("\n".join(requirements) + "\n", encoding="utf-8")
        audit = [sys.executable, "-m", "pip_audit", "--requirement", str(listed), "--no-deps"]
        done = subprocess.run(  # noqa: S603 - fixed arguments, the file made just above
            [*audit, "--disable-pip", "--progress-spinner=off", "--format=json", f"-o{output}"],
            check=False,
        )
    if done.returncode not in (0, 1) or not output.is_file():
        print(f"pip-audit failed (exit status {done.returncode})", file=sys.stderr)  # noqa: T201
        return 2
    found = pip_audit_findings(json.loads(output.read_text(encoding="utf-8")))
    print(f"pip-audit: {len(requirements)} locked packages audited")  # noqa: T201
    return verdict_command(found, ["pip-audit"])


# ---------------------------------------------------------------------------------- the digests
Fetch = Callable[[str, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]]
"""(url, headers) -> (status, response headers with lower-case names, body)."""

_IMAGE_LINE = re.compile(r"^[ \t]*image:[ \t]*(\S+)", re.MULTILINE)
_PIN = re.compile(r"(?P<name>[^\s@]+):(?P<tag>[\w][\w.-]*)@(?P<digest>sha256:[0-9a-f]{64})")
_CHALLENGE = re.compile(r'(\w+)="([^"]*)"')
_ACCEPT = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)


def https_fetch(url: str, headers: Mapping[str, str]) -> tuple[int, Mapping[str, str], bytes]:
    """The real ``Fetch``: HTTPS only, an error status returned, not raised."""
    if not url.startswith("https://"):
        raise ValueError(f"not an https URL: {url}")
    request = urllib.request.Request(url, headers=dict(headers))  # noqa: S310 - https only
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - as above
            return (
                response.status,
                {k.lower(): v for k, v in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


def registry_of(name: str) -> tuple[str, str]:
    """``(registry host, repository)`` of an image name, Docker Hub's defaults filled in."""
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        return first, rest
    return "registry-1.docker.io", name if rest else f"library/{name}"


def _manifest(fetch: Fetch, host: str, repository: str, tag: str) -> tuple[str | None, bytes]:
    """The tag's Docker-Content-Digest and manifest, with an anonymous token if one is asked for."""
    url = f"https://{host}/v2/{repository}/manifests/{tag}"
    status, headers, body = fetch(url, {"Accept": _ACCEPT})
    if status == 401:
        challenge = dict(_CHALLENGE.findall(headers.get("www-authenticate", "")))
        query = f"service={challenge.get('service', '')}&scope=repository:{repository}:pull"
        token_status, _, token_body = fetch(f"{challenge.get('realm', '')}?{query}", {})
        if token_status != 200:
            raise RuntimeError(f"{host} gave no token ({token_status})")
        token = json.loads(token_body)
        bearer = token.get("token") or token.get("access_token")
        status, headers, body = fetch(url, {"Accept": _ACCEPT, "Authorization": f"Bearer {bearer}"})
    if status != 200:
        raise RuntimeError(f"{host}/{repository}:{tag} answered {status}")
    return headers.get("docker-content-digest"), body


def check_digest(fetch: Fetch, reference: str) -> list[str]:
    """``reference`` (``name:tag@sha256:…``) still names its tag's digest, and that is an index
    with every platform of ``PLATFORMS``."""
    pin = _PIN.fullmatch(reference)
    if pin is None:
        return [f"{reference}: not pinned as name:tag@sha256:<digest>"]
    host, repository = registry_of(pin["name"])
    try:
        digest, body = _manifest(fetch, host, repository, pin["tag"])
    except (OSError, RuntimeError, ValueError) as error:
        return [f"{reference}: the registry could not be asked: {error}"]
    problems = []
    if digest != pin["digest"]:
        problems.append(
            f"{pin['name']}:{pin['tag']} is {digest} in the registry, not the pinned one"
        )
    manifests = json.loads(body).get("manifests")
    if not isinstance(manifests, list):
        problems.append(
            f"{reference}: the digest is one platform's image, not a multi-platform index"
        )
    else:
        offered = {
            f"{m.get('platform', {}).get('os')}/{m.get('platform', {}).get('architecture')}"
            for m in manifests
        }
        problems.extend(
            f"{reference}: the index has no image for {platform}"
            for platform in PLATFORMS
            if platform not in offered
        )
    return problems


def digests(fetch: Fetch = https_fetch, compose: Path = ROOT / "compose.yaml") -> int:
    references = [
        reference
        for reference in _IMAGE_LINE.findall(compose.read_text(encoding="utf-8"))
        if "@" in reference
    ]
    problems = [problem for reference in references for problem in check_digest(fetch, reference)]
    for reference in references:
        print(f"digest: {reference}")  # noqa: T201
    for problem in problems:
        print(f"digest: {problem}", file=sys.stderr)  # noqa: T201
    print("digests: ok" if not problems else "digests: failed")  # noqa: T201
    return 1 if problems else 0


# ------------------------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m security.scan", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    deps = commands.add_parser("dependencies", help="pip-audit over uv.lock, then the verdict")
    deps.add_argument("--output", type=Path, default=Path("pip-audit.json"))
    commands.add_parser("digests", help="the digest pins of compose.yaml against the registries")
    verdict = commands.add_parser("verdict", help="scan results against security/accepted.yaml")
    verdict.add_argument("--pip-audit", type=Path)
    verdict.add_argument("--grype", action="append", default=[], metavar="WHERE=FILE")
    verdict.add_argument("--codeql", action="append", default=[], type=Path, metavar="SARIF")
    arguments = parser.parse_args(argv)

    if arguments.command == "dependencies":
        return dependencies(arguments.output)
    if arguments.command == "digests":
        return digests()
    findings: set[Finding] = set()
    ran: list[str] = []
    if arguments.pip_audit:
        ran.append("pip-audit")
        findings |= pip_audit_findings(json.loads(arguments.pip_audit.read_text(encoding="utf-8")))
    for given in arguments.grype:
        where, _, file = given.partition("=")
        ran.append("grype")
        findings |= grype_findings(where, json.loads(Path(file).read_text(encoding="utf-8")))
    for sarif in arguments.codeql:
        ran.append("codeql")
        findings |= codeql_findings(json.loads(sarif.read_text(encoding="utf-8")))
    if not ran:
        parser.error("give the results of at least one scanner")
    return verdict_command(findings, ran)


if __name__ == "__main__":
    sys.exit(main())
