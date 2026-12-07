"""The version check of concept section 4.5."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import yaml

from cave_ops.versioncheck import (
    CLIENT_LIBRARIES,
    check,
    check_repository,
    check_wmbusmeters,
    locked_versions,
)

LOCK = """
version = 1
[[package]]
name = "homeassistant"
version = "2026.10.4"

[[package]]
name = "pytest"
version = "9.0.0"
"""
COMPOSE = (
    "services:\n  homeassistant:\n    image: ghcr.io/home-assistant/home-assistant:2026.10.4\n"
)
CI = "  HASSFEST_IMAGE: ghcr.io/home-assistant/hassfest:2026.10.4@sha256:abc\n"


def manifest(**requirements):
    return lambda integration, library: requirements.get(library)


def lock_with(**extra):
    return LOCK + "".join(
        f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
        for name, version in extra.items()
    )


def test_all_places_agree():
    assert check(LOCK, COMPOSE, CI) == []


def test_locked_versions_reads_package_tables():
    assert locked_versions(LOCK) == {"homeassistant": "2026.10.4", "pytest": "9.0.0"}


def test_compose_tag_that_differs_is_reported():
    problems = check(LOCK, COMPOSE.replace("2026.10.4", "2026.11.1"), CI)

    assert len(problems) == 1
    assert "compose.yaml image tag is 2026.11.1" in problems[0]
    assert "2026.10.4" in problems[0]


def test_hassfest_tag_that_differs_is_reported():
    problems = check(LOCK, COMPOSE, CI.replace("2026.10.4", "2026.9.0"))

    assert len(problems) == 1
    assert "hassfest" in problems[0]


def test_digest_after_the_tag_is_ignored():
    assert check(LOCK, COMPOSE.rstrip() + "@sha256:abc\n", CI) == []


def test_missing_image_or_lock_entry_is_reported():
    assert "not found" in check(LOCK, "services: {}\n", CI)[0]
    assert "not locked" in check("version = 1\n", COMPOSE, CI)[0]


def test_client_libraries_are_ignored_while_they_are_not_locked():
    assert check(LOCK, COMPOSE, CI, manifest(**{"paho-mqtt": "2.1.0"})) == []


def test_client_libraries_must_match_what_home_assistant_asks_for():
    lock = lock_with(**{"paho-mqtt": "2.1.0", "pyfritzhome": "0.6.21"})

    assert (
        check(lock, COMPOSE, CI, manifest(**{"paho-mqtt": "2.1.0", "pyfritzhome": "0.6.21"})) == []
    )

    problems = check(lock, COMPOSE, CI, manifest(**{"paho-mqtt": "2.2.0", "pyfritzhome": "0.6.21"}))
    assert len(problems) == 1
    assert "paho-mqtt is locked at 2.1.0" in problems[0]
    assert "mqtt integration asks for exactly 2.2.0" in problems[0]

    problems = check(lock, COMPOSE, CI, manifest(**{"paho-mqtt": "2.1.0"}))
    assert len(problems) == 1
    assert "pyfritzhome" in problems[0]
    assert "cannot be read" in problems[0]


def test_the_supervisor_client_is_held_to_the_hassio_manifest():
    lock = lock_with(aiohasupervisor="0.8.1")

    assert check(lock, COMPOSE, CI, manifest(aiohasupervisor="0.8.1")) == []

    problems = check(lock, COMPOSE, CI, manifest(aiohasupervisor="0.9.0"))
    assert len(problems) == 1
    assert "aiohasupervisor is locked at 0.8.1" in problems[0]
    assert "hassio integration asks for exactly 0.9.0" in problems[0]


def test_the_shelly_client_is_held_to_the_shelly_manifest():
    lock = lock_with(aioshelly="14.0.1")

    assert check(lock, COMPOSE, CI, manifest(aioshelly="14.0.1")) == []

    problems = check(lock, COMPOSE, CI, manifest(aioshelly="13.34.1"))
    assert len(problems) == 1
    assert "aioshelly is locked at 14.0.1" in problems[0]
    assert "shelly integration asks for exactly 13.34.1" in problems[0]


def test_the_midea_client_is_held_to_the_midea_manifest():
    lock = lock_with(**{"midea-local": "15.2.1"})

    assert check(lock, COMPOSE, CI, manifest(**{"midea-local": "15.2.1"})) == []

    problems = check(lock, COMPOSE, CI, manifest(**{"midea-local": "12.2.0"}))
    assert len(problems) == 1
    assert "midea-local is locked at 15.2.1" in problems[0]
    assert "midea integration asks for exactly 12.2.0" in problems[0]


def test_the_libraries_of_the_shellys_dependencies_are_held_to_their_manifests():
    asked = {
        "bleak": ("bluetooth", "3.0.2"),
        "dbus-fast": ("bluetooth", "5.0.22"),
        "pyturbojpeg": ("camera", "1.8.3"),
        "numpy": ("stream", "2.3.2"),
    }
    # Each is on the list, under the integration whose manifest asks for it.
    assert {library: CLIENT_LIBRARIES.get(library) for library in asked} == {
        library: integration for library, (integration, _) in asked.items()
    }
    lock = lock_with(**{library: version for library, (_, version) in asked.items()})

    def requirement(integration: str, library: str) -> str | None:
        wanted_integration, version = asked[library]
        assert integration == wanted_integration, library
        return version

    assert check(lock, COMPOSE, CI, requirement) == []

    asked["numpy"] = ("stream", "2.4.0")
    problems = check(lock, COMPOSE, CI, requirement)
    assert problems == [
        "numpy is locked at 2.3.2, but Home Assistant's stream integration asks for exactly 2.4.0"
    ]


def _exact_pins(pyproject: Path) -> set[str]:
    """The packages of the dev group pinned with ``==``, by their normalised names."""
    groups = tomllib.loads(pyproject.read_text(encoding="utf-8"))["dependency-groups"]
    pins = set()
    for requirement in groups["dev"]:
        if isinstance(requirement, str) and "==" in requirement:
            name = requirement.split("==", 1)[0].split("[", 1)[0].strip()
            pins.add(re.sub(r"[-_.]+", "-", name).lower())
    return pins


# Pinned exactly in the dev group, but not a client library held to an integration's manifest:
# the test library itself (it pins Home Assistant) and the browser of the dashboard check.
NOT_CLIENT_LIBRARIES = {"pytest-homeassistant", "playwright"}


def test_every_pin_by_hand_is_checked_and_every_checked_library_is_pinned(repo_root):
    # A library dropped from CLIENT_LIBRARIES would go unchecked, and one checked but no longer
    # pinned would be checked against whatever the resolution picked.
    pins = _exact_pins(repo_root / "pyproject.toml") - NOT_CLIENT_LIBRARIES
    assert pins == set(CLIENT_LIBRARIES)


def test_dependabot_ignores_every_checked_library(repo_root):
    config = yaml.safe_load((repo_root / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    (uv,) = (entry for entry in config["updates"] if entry["package-ecosystem"] == "uv")
    ignored = {item["dependency-name"] for item in uv["ignore"]}
    assert ignored == set(CLIENT_LIBRARIES) | {"pytest-homeassistant", "homeassistant"}


def test_dependabot_proposes_every_tool_that_nothing_else_pins(repo_root):
    """A name of the dev group without an exact pin that the test library does not bring either
    gets no update unless Dependabot's `allow` names it (pytest-timeout and pytest-cov had none)."""
    config = yaml.safe_load((repo_root / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    (uv,) = (entry for entry in config["updates"] if entry["package-ecosystem"] == "uv")
    allowed = {item["dependency-name"] for item in uv["allow"]}
    lock = {
        package["name"]: package
        for package in tomllib.loads((repo_root / "uv.lock").read_text(encoding="utf-8"))["package"]
    }
    brought: set[str] = set()
    pending = ["pytest-homeassistant"]
    while pending:
        package = lock[pending.pop()]
        needed = [*package.get("dependencies", [])]
        for extra in package.get("optional-dependencies", {}).values():
            needed += extra
        for dependency in needed:
            if dependency["name"] not in brought:
                brought.add(dependency["name"])
                pending.append(dependency["name"])
    project = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    chosen = {
        re.split(r"[\[=<>~!; ]", requirement, maxsplit=1)[0].lower().replace("_", "-")
        for requirement in project["dependency-groups"]["dev"]
        if isinstance(requirement, str) and "==" not in requirement
    } - brought

    assert {"pytest-cov", "pytest-timeout", "ruff"} <= chosen
    assert chosen == {name.lower() for name in allowed}


def test_the_repository_agrees_with_itself(repo_root):
    # The three places of the Home Assistant version; the client libraries depend on what is
    # installed, which `make versions` covers.
    problems = [
        p
        for p in check_repository(repo_root)
        if not any(p.startswith(f"{library} ") for library in CLIENT_LIBRARIES)
    ]

    assert problems == []


def test_every_occurrence_is_checked_not_only_the_first():
    stale_comment = "  # was ghcr.io/home-assistant/hassfest:2026.9.0\n"

    problems = check(LOCK, COMPOSE, CI + stale_comment)
    assert len(problems) == 1
    assert "2026.9.0" in problems[0]

    two_services = COMPOSE + "  other:\n    image: ghcr.io/home-assistant/home-assistant:2026.9.0\n"
    assert any("2026.9.0" in problem for problem in check(LOCK, two_services, CI))


# --- the wmbusmeters image (work package 30) ----------------------------------------------------
DIGEST = "sha256:" + "0123456789abcdef" * 4


def wmbusmeters(reference: str) -> str:
    return f"services:\n  wmbusmeters:\n    image: wmbusmeters/wmbusmeters{reference}\n"


def test_the_wmbusmeters_image_is_pinned_at_3_1_1_or_newer():
    assert check_wmbusmeters(wmbusmeters(f":release-3.1.1@{DIGEST}")) == []
    assert check_wmbusmeters(wmbusmeters(f":release-3.10.0@{DIGEST}")) == []
    assert check_wmbusmeters(wmbusmeters(f":release-4.0.0@{DIGEST}")) == []


def test_an_older_or_loosely_pinned_wmbusmeters_image_is_reported():
    older = check_wmbusmeters(wmbusmeters(f":release-3.1.0@{DIGEST}"))
    assert len(older) == 1
    assert "older than release-3.1.1" in older[0]
    for loose in (":release-3.1.1", ":latest", f"@{DIGEST}", ":release-3.1.1@sha256:abc", ""):
        problems = check_wmbusmeters(wmbusmeters(loose))
        assert len(problems) == 1
        assert "is not pinned" in problems[0]
    assert check_wmbusmeters("services: {}\n") == [
        "compose.yaml: the wmbusmeters image is not found"
    ]
