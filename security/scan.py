"""The security scan's own parts (docs/operations.md, "The security scan"; work package 53).

    python -m security.scan dependencies [--output FILE]
        pip-audit over every package uv.lock locks, then the verdict on its findings.
    python -m security.scan digests
        Each image pinned in compose.yaml: its digest is still its tag's, and it is the
        multi-platform index with x86-64 and ARM64 (asks the registries).
    python -m security.scan images
        Grype over every image of compose.yaml and the simulator image built from
        sim/Dockerfile, then the verdict (needs Docker).
    python -m security.scan verdict [--pip-audit FILE] [--grype WHERE=FILE ...] [--codeql FILE ...]
        The findings of the scanners that ran, against security/accepted.yaml.

``make scan`` runs the first two, ``make scan-images`` the third;
.github/workflows/security-scan.yml runs all. Each asks the network, so none of them is part of
``make check`` or of the pipeline's ``ci-ok``.

The verdict fails on a finding that the accepted list does not name, on an entry past its review
date or with a review date more than 90 days after its date, and on an identifier of an entry
that matches no finding of a scanner that ran (as a line of tests/server/known-findings.tsv
does). Entries of a scanner that did not run are not judged.

On a pull request (GitHub's event ``pull_request``) only what the pull request brings fails: the
same verdict is taken of its base, and what the base's verdict says as well is counted, not
failed on. When the base cannot be determined, everything fails.

The log of a run is public. A known vulnerability of a public package or image (pip-audit, Grype)
is named there when a pull request brings it; one that is not accepted and not known to be a pull
request's is counted only, and the same command on one's own machine names it. A finding in the
system's own code (CodeQL) is always counted only: it is in GitHub's code scanning.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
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
HOW_TO_SEE = {"pip-audit": "make scan", "grype": "make scan-images"}
"""The command that names a public scanner's findings on one's own machine (Makefile)."""
IMAGE_INPUTS = (
    "compose.yaml",
    "compose.sim.yaml",
    "pyproject.toml",
    "uv.lock",
    "sim/",
    "security/",
    ".github/",
)
"""What the images, or the scan of them, are made of: a pull request that changes none of these
has the images of its base."""


@dataclass(frozen=True, order=True)
class Finding:
    """One finding: which scanner, where (a package, an image's repository, a file), what."""

    scanner: str
    where: str
    id: str
    places: int = field(default=1, compare=False)
    """CodeQL: at how many places of the file the rule reports."""
    packages: frozenset[str] = field(default=frozenset(), compare=False)
    """Grype: the image's packages that have the vulnerability."""

    def covers(self, other: Finding) -> bool:
        """``other``, the same scanner, place and identifier, brings nothing more than this."""
        return other.places <= self.places and other.packages <= self.packages


def merged(*groups: Iterable[Finding]) -> set[Finding]:
    """The union of findings; of two that are equal, the places and packages of both."""
    found: dict[Finding, Finding] = {}
    for finding in (f for group in groups for f in group):
        known = found.get(finding, finding)
        found[finding] = replace(
            finding,
            places=max(known.places, finding.places),
            packages=known.packages | finding.packages,
        )
    return set(found.values())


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
    """The findings of a Grype JSON report of the image ``where``, "High" and "Critical" only,
    each with the packages that have it."""

    def packages(match: Mapping[str, Any]) -> frozenset[str]:
        artifact = match.get("artifact") or {}
        name = artifact.get("name")
        return frozenset({f"{artifact.get('type', '')}:{name}"}) if name else frozenset()

    return merged(
        Finding("grype", where, str(match["vulnerability"]["id"]), packages=packages(match))
        for match in report.get("matches", [])
        if match["vulnerability"].get("severity") in SEVERITIES
    )


def codeql_findings(sarif: Mapping[str, Any]) -> set[Finding]:
    """The findings of a CodeQL SARIF file: each rule once per file it reports, with the number
    of places there. A place is one alert of code scanning: it has its own fingerprint."""
    places: dict[tuple[str, str], set[str]] = {}
    for run in sarif.get("runs", []):
        for result in run.get("results", []):
            locations = result.get("locations") or [{}]
            physical = locations[0].get("physicalLocation", {})
            uri = physical.get("artifactLocation", {}).get("uri")
            fingerprint = result.get("partialFingerprints", {}).get("primaryLocationLineHash")
            places.setdefault((str(uri or "?"), str(result.get("ruleId", "?"))), set()).add(
                str(fingerprint or sorted(physical.get("region", {}).items()))
            )
    return {Finding("codeql", uri, rule, places=len(seen)) for (uri, rule), seen in places.items()}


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
    inherited: list[Finding] = field(default_factory=list)
    """Findings not accepted that the base of the pull request has as well."""
    inherited_problems: list[Finding] = field(default_factory=list)
    compared: bool = False
    """The base was taken into account: ``unaccepted`` and ``problems`` are the pull request's
    own."""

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


# ------------------------------------------------------------------- the base of a pull request
class BaseUnknown(Exception):
    """What the pull request's base has cannot be told."""


@dataclass(frozen=True)
class Base:
    """The base of the pull request that is checked out in ``root``: GitHub checks out the merge
    of the pull request into its base, the commit ``merge``, whose first parent is the base, the
    head of ``branch``. Only ``main`` counts as a base: what another branch has is not main's,
    and a pull request moved to ``main`` later starts no new run."""

    root: Path
    merge: str
    branch: str

    def _git(self, *arguments: str) -> str:
        try:
            done = subprocess.run(  # noqa: S603 - git with this module's own arguments
                ["git", "-C", str(self.root), *arguments],  # noqa: S607
                capture_output=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as error:
            raise BaseUnknown(f"git {arguments[0]} failed") from error
        return done.stdout.decode("utf-8", "surrogateescape")

    def _require_merge(self) -> None:
        if self.branch != "main":
            raise BaseUnknown("the pull request's base is not main")
        # Any other commit's first parent is not the base: a branch's own merge of main would
        # pass the branch's earlier findings off as main's.
        if not self.merge or self._git("rev-parse", "HEAD").strip() != self.merge:
            raise BaseUnknown("the checkout is not the pull request's merge commit")
        self._git("rev-parse", "--verify", "--quiet", "HEAD^2")

    def show(self, path: str) -> str:
        self._require_merge()
        return self._git("show", f"HEAD^1:{path}")

    def changed(self) -> list[str]:
        self._require_merge()
        # -z: without it git quotes unusual names, which then match no path.
        names = self._git("diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD")
        return [name for name in names.split("\0") if name]

    def unpack(self, target: Path) -> None:
        """The base's files into the directory ``target``."""
        self._require_merge()
        archive = target.with_suffix(".tar")
        self._git("archive", "--format=tar", f"--output={archive}", "HEAD^1")
        with tarfile.open(archive) as opened:
            opened.extractall(target, filter="data")
        archive.unlink()

    def accepted(self) -> list[Entry]:
        try:
            return load_accepted(self.show("security/accepted.yaml"))
        except (ValueError, yaml.YAMLError) as error:
            raise BaseUnknown("the base's security/accepted.yaml cannot be read") from error


BaseFindings = Callable[[], tuple[set[Finding], list[Entry]]]
"""The base's findings and accepted list; ``BaseUnknown`` when they cannot be told."""


def subtract(verdict: Verdict, base: Verdict) -> Verdict:
    """``verdict`` with what ``base`` says as well set apart. A finding at more places, or in
    more packages, than the base has it is not the base's."""
    theirs = {f: f for f in base.unaccepted}
    inherited = [f for f in verdict.unaccepted if f in theirs and theirs[f].covers(f)]
    return Verdict(
        unaccepted=[f for f in verdict.unaccepted if f not in inherited],
        accepted=verdict.accepted,
        problems=[p for p in verdict.problems if p not in base.problems],
        inherited=inherited,
        inherited_problems=[p for p in verdict.problems if p in base.problems],
        compared=True,
    )


def report(
    verdict: Verdict, ran: Iterable[str], pull_request: bool = False, public_log: bool = False
) -> list[str]:
    """The verdict as lines for the log and the job summary. A finding of the system's own code
    (not in ``PUBLIC``) appears as a count only; in a public log, so does every finding that is
    not accepted and not known to be the pull request's."""
    named = not public_log or verdict.compared
    lines: list[str] = []
    for scanner in sorted(set(ran)):
        new = [f for f in verdict.unaccepted if f.scanner == scanner]
        old = [f for f in verdict.accepted if f.scanner == scanner]
        theirs = [f for f in verdict.inherited if f.scanner == scanner]
        if pull_request and verdict.compared:
            lines.append(
                f"{scanner}: {len(new)} finding(s) this pull request brings, "
                f"{len(theirs)} that main has too, {len(old)} accepted"
            )
        else:
            lines.append(f"{scanner}: {len(new)} finding(s) not accepted, {len(old)} accepted")
        if scanner not in PUBLIC:
            if new or theirs:
                lines.append("  (the system's own code: see the repository's code scanning alerts)")
            continue
        if named:
            lines.extend(f"  not accepted: {f.where} {f.id}" for f in new)
        if (new and not named) or theirs:
            lines.append(
                f"  (not named in this public log: `{HOW_TO_SEE[scanner]}` on your own machine "
                "names them)"
            )
    for scanner in sorted({problem.scanner for problem in verdict.problems}):
        problems = [p for p in verdict.problems if p.scanner == scanner]
        if scanner in PUBLIC:
            lines.extend(f"accepted list: {p.scanner} {p.where}: {p.id}" for p in problems)
        else:
            lines.append(
                f"accepted list: {len(problems)} problem(s) with {scanner}'s entries (past the "
                "review date, or matching nothing any more): see security/accepted.yaml"
            )
    if verdict.inherited_problems:
        lines.append(
            f"accepted list: {len(verdict.inherited_problems)} problem(s) that main has too"
        )
    lines.append("verdict: ok" if verdict.ok else "verdict: failed")
    return lines


def announce(lines: list[str]) -> None:
    """The lines to the log, and into the job summary when there is one."""
    print("\n".join(lines))  # noqa: T201 - the command's output
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("```\n" + "\n".join(lines) + "\n```\n")


def verdict_command(
    findings: set[Finding],
    ran: list[str],
    accepted: Path | None = None,
    today: date | None = None,
    base: BaseFindings | None = None,
    public_log: bool = False,
) -> int:
    """The verdict on ``findings``, printed. ``base`` is given on a pull request, and asked only
    when there is something that might be the base's."""
    day = today or date.today()
    entries = load_accepted((accepted or ACCEPTED).read_text(encoding="utf-8"))
    result = judge(findings, ran, entries, day)
    lines: list[str] = []
    if base is not None:
        if result.ok:
            result.compared = True
        else:
            try:
                theirs, listed = base()
                result = subtract(result, judge(theirs, ran, listed, day))
            except BaseUnknown as error:
                lines.append(f"the base cannot be determined ({error}): every finding counts")
    lines += report(result, ran, pull_request=base is not None, public_log=public_log)
    announce(lines)
    return 0 if result.ok else 1


# ------------------------------------------------------------------------- Python dependencies
def locked_requirements(lock_text: str) -> list[str]:
    """``name==version`` for every package uv.lock takes from a registry, on every platform."""
    return sorted(
        f"{package['name']}=={package['version']}"
        for package in tomllib.loads(lock_text).get("package", [])
        if "registry" in package.get("source", {}) and "version" in package
    )


def audit(requirements: list[str], output: Path) -> set[Finding] | None:
    """pip-audit over ``requirements`` into ``output`` (JSON); ``None`` when it failed."""
    with tempfile.TemporaryDirectory(prefix="cave-scan-") as scratch:
        listed = Path(scratch) / "requirements.txt"
        listed.write_text("\n".join(requirements) + "\n", encoding="utf-8")
        command = [sys.executable, "-m", "pip_audit", "--requirement", str(listed), "--no-deps"]
        done = subprocess.run(  # noqa: S603 - fixed arguments, the file made just above
            [*command, "--disable-pip", "--progress-spinner=off", "--format=json", f"-o{output}"],
            check=False,
        )
    if done.returncode not in (0, 1) or not output.is_file():
        print(f"pip-audit failed (exit status {done.returncode})", file=sys.stderr)  # noqa: T201
        return None
    return pip_audit_findings(json.loads(output.read_text(encoding="utf-8")))


def dependencies(output: Path, base: Base | None = None, public_log: bool = False) -> int:
    """pip-audit over uv.lock, then the verdict on it."""
    requirements = locked_requirements((ROOT / "uv.lock").read_text(encoding="utf-8"))
    found = audit(requirements, output)
    if found is None:
        return 2
    print(f"pip-audit: {len(requirements)} locked packages audited")  # noqa: T201

    def of_the_base(pull: Base) -> tuple[set[Finding], list[Entry]]:
        entries = pull.accepted()
        theirs = locked_requirements(pull.show("uv.lock"))
        if theirs == requirements:
            return found, entries
        with tempfile.TemporaryDirectory(prefix="cave-scan-base-") as scratch:
            audited = audit(theirs, Path(scratch) / "pip-audit.json")
        if audited is None:
            raise BaseUnknown("pip-audit of the base's uv.lock failed")
        return audited, entries

    return verdict_command(
        found,
        ["pip-audit"],
        base=None if base is None else lambda: of_the_base(base),
        public_log=public_log,
    )


# ----------------------------------------------------------------------------------- the images
def image_references(compose_text: str) -> list[str]:
    services = yaml.safe_load(compose_text)["services"]
    return list(dict.fromkeys(str(service["image"]) for service in services.values()))


def repository_of(reference: str) -> str:
    """An image reference without its tag and digest: where its findings are."""
    name = reference.partition("@")[0]
    head, colon, tag = name.rpartition(":")
    return head if colon and "/" not in tag else name


Command = Callable[[list[str], Path | None], None]
"""Run a command, its output into the given file if there is one; raise when it fails."""


def run_command(command: list[str], stdout: Path | None) -> None:
    if stdout is None:
        subprocess.run(command, check=True)  # noqa: S603 - this module's own commands
        return
    with open(stdout, "wb") as handle:
        subprocess.run(command, stdout=handle, check=True)  # noqa: S603 - as above


@dataclass
class Grype:
    """Grype over images. Each image is saved to an archive that Grype reads from a read-only
    mount: it gets neither Docker's socket nor a registry login. Its vulnerability database is
    downloaded once, into a volume of its own."""

    scratch: Path
    run: Command = run_command
    _image: str = ""

    def _retried(self, *command: str) -> None:
        self.run(["bash", str(ROOT / ".github" / "actions" / "retry.sh"), *command], None)

    def image(self, reference: str) -> set[Finding]:
        """The findings of a published image."""
        self._retried("docker", "pull", "--quiet", reference)
        return self._scan(reference, repository_of(reference))

    def built(self, context: Path, tag: str) -> set[Finding]:
        """The findings of the simulator image built from ``context``. The build pulls the base
        images, so it is retried as a pull is."""
        dockerfile = str(context / "sim" / "Dockerfile")
        self._retried(
            "docker", "build", "--quiet", "--file", dockerfile, "--tag", tag, str(context)
        )
        return self._scan(tag, repository_of(tag))

    def _scan(self, reference: str, where: str) -> set[Finding]:
        if not self._image:
            pins = (ROOT / "security" / "scanners.Dockerfile").read_text(encoding="utf-8")
            [image] = re.findall(r"^FROM (\S+) AS grype$", pins, re.MULTILINE)
            self._retried("docker", "pull", "--quiet", image)
            self._image = image
        name = where.replace("/", "__").replace(":", "__")
        archives = self.scratch / "archives"
        archives.mkdir(parents=True, exist_ok=True)
        archive, found = archives / f"{name}.tar", self.scratch / f"{name}.json"
        self.run(["docker", "save", "--output", str(archive), reference], None)
        scan = [
            *("docker", "run", "--rm", "--volume", f"{archives}:/archives:ro"),
            *("--volume", "cave-grype-db:/db", "--env", "GRYPE_DB_CACHE_DIR=/db"),
            *(self._image, f"docker-archive:/archives/{name}.tar", "--output", "json", "--quiet"),
        ]
        self.run(scan, found)
        archive.unlink(missing_ok=True)
        return grype_findings(where, json.loads(found.read_text(encoding="utf-8")))


def images(
    scanner: Grype, base: Base | None = None, public_log: bool = False, root: Path | None = None
) -> int:
    """Grype over every image of compose.yaml and the simulator image, then the verdict."""
    root = root or ROOT
    if base is not None:
        try:
            changed = base.changed()
        except BaseUnknown:
            changed = None
        if changed is not None and not any(
            path == part or (part.endswith("/") and path.startswith(part))
            for path in changed
            for part in IMAGE_INPUTS
        ):
            announce(
                [
                    "images: not scanned. This pull request changes nothing they are made of, so "
                    "their findings are main's, which the daily run judges."
                ]
            )
            return 0
    of_image = {
        reference: scanner.image(reference)
        for reference in image_references((root / "compose.yaml").read_text(encoding="utf-8"))
    }
    found = merged(*of_image.values(), scanner.built(root, "cave-sim:local"))

    def of_the_base(pull: Base) -> tuple[set[Finding], list[Entry]]:
        entries = pull.accepted()
        compose = pull.show("compose.yaml")
        try:
            theirs: list[set[Finding]] = []
            for reference in image_references(compose):
                # The same pinned reference is the same image: its findings are known already.
                known = of_image.get(reference)
                theirs.append(scanner.image(reference) if known is None else known)
            context = scanner.scratch / "base"
            context.mkdir()
            pull.unpack(context)
            theirs.append(scanner.built(context, "cave-sim:base"))
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            yaml.YAMLError,
            tarfile.TarError,
            subprocess.SubprocessError,
        ) as error:
            raise BaseUnknown("the base's images could not be scanned") from error
        return merged(*theirs), entries

    return verdict_command(
        found,
        ["grype"],
        base=None if base is None else lambda: of_the_base(base),
        public_log=public_log,
    )


# ------------------------------------------------------------------------------- code scanning
def main_alerts(repository: str, branch: str) -> set[Finding]:
    """The CodeQL findings of ``branch`` from the repository's code scanning (``gh``, which needs
    ``GH_TOKEN``), the dismissed ones included and the fixed ones not; each rule once per file,
    with the number of its alerts there."""
    url = (
        f"repos/{repository}/code-scanning/alerts"
        f"?ref=refs/heads/{branch}&tool_name=CodeQL&per_page=100"
    )
    row = ".[] | [.state, .rule.id, .most_recent_instance.location.path] | @tsv"
    try:
        done = subprocess.run(  # noqa: S603 - gh reading this repository's own alerts
            ["gh", "api", "--paginate", url, "--jq", row],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise BaseUnknown("main's code scanning alerts could not be read") from error
    rows = [line.split("\t") for line in done.stdout.splitlines() if line]
    if not rows:
        raise BaseUnknown("main has no code scanning alerts to compare with")
    alerts = Counter((path or "?", rule) for state, rule, path in rows if state != "fixed")
    return {Finding("codeql", path, rule, places=n) for (path, rule), n in alerts.items()}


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


def digests(
    fetch: Fetch = https_fetch,
    compose: Path = ROOT / "compose.yaml",
    base: Base | None = None,
) -> int:
    def pinned(text: str) -> list[str]:
        return [reference for reference in _IMAGE_LINE.findall(text) if "@" in reference]

    references = pinned(compose.read_text(encoding="utf-8"))
    theirs: list[str] = []
    if base is not None:
        try:
            theirs = pinned(base.show("compose.yaml"))
        except BaseUnknown as error:
            print(f"digest: the base cannot be determined ({error})")  # noqa: T201
    failed: list[str] = []
    inherited = 0
    for reference in references:
        print(f"digest: {reference}")  # noqa: T201
        problems = check_digest(fetch, reference)
        # A pin that main has too is main's; a registry that did not answer says nothing.
        if reference in theirs and not any("could not be asked" in p for p in problems):
            inherited += len(problems)
        else:
            failed += problems
    for problem in failed:
        print(f"digest: {problem}", file=sys.stderr)  # noqa: T201
    if inherited:
        print(f"digest: {inherited} problem(s) that main has too (`make scan` names them)")  # noqa: T201
    print("digests: ok" if not failed else "digests: failed")  # noqa: T201
    return 1 if failed else 0


# ------------------------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m security.scan", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    deps = commands.add_parser("dependencies", help="pip-audit over uv.lock, then the verdict")
    deps.add_argument("--output", type=Path, default=Path("pip-audit.json"))
    commands.add_parser("digests", help="the digest pins of compose.yaml against the registries")
    commands.add_parser("images", help="Grype over the images, then the verdict (Docker)")
    verdict = commands.add_parser("verdict", help="scan results against security/accepted.yaml")
    verdict.add_argument("--pip-audit", type=Path)
    verdict.add_argument("--grype", action="append", default=[], metavar="WHERE=FILE")
    verdict.add_argument("--codeql", action="append", default=[], type=Path, metavar="SARIF")
    arguments = parser.parse_args(argv)

    pull = None
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        sha, branch = os.environ.get("GITHUB_SHA", ""), os.environ.get("GITHUB_BASE_REF", "")
        pull = Base(ROOT, sha, branch)
    public_log = os.environ.get("GITHUB_ACTIONS") == "true"

    if arguments.command == "dependencies":
        return dependencies(arguments.output, pull, public_log)
    if arguments.command == "digests":
        return digests(base=pull)
    if arguments.command == "images":
        with tempfile.TemporaryDirectory(
            prefix="cave-images-",
            dir=os.environ.get("RUNNER_TEMP"),
            ignore_cleanup_errors=True,
        ) as scratch:
            try:
                return images(Grype(Path(scratch)), pull, public_log)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(f"the image scan failed: {error}", file=sys.stderr)  # noqa: T201
                return 2
    findings: set[Finding] = set()
    ran: list[str] = []
    if arguments.pip_audit:
        ran.append("pip-audit")
        findings |= pip_audit_findings(json.loads(arguments.pip_audit.read_text(encoding="utf-8")))
    for given in arguments.grype:
        where, _, file = given.partition("=")
        ran.append("grype")
        report_ = json.loads(Path(file).read_text(encoding="utf-8"))
        findings = merged(findings, grype_findings(where, report_))
    for sarif in arguments.codeql:
        ran.append("codeql")
        findings |= codeql_findings(json.loads(sarif.read_text(encoding="utf-8")))
    if not ran:
        parser.error("give the results of at least one scanner")

    def of_the_base(base: Base) -> tuple[set[Finding], list[Entry]]:
        if set(ran) != {"codeql"}:
            raise BaseUnknown("result files say nothing about the base")
        entries = base.accepted()
        repository = os.environ.get("GITHUB_REPOSITORY", "")
        return main_alerts(repository, base.branch), entries

    return verdict_command(
        findings,
        ran,
        base=None if pull is None else lambda: of_the_base(pull),
        public_log=public_log,
    )


if __name__ == "__main__":
    sys.exit(main())
