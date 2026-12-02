"""The version check of concept section 4.5."""

from __future__ import annotations

from cave_ops.versioncheck import CLIENT_LIBRARIES, check, check_repository, locked_versions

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


def test_the_libraries_of_the_shellys_dependencies_are_held_to_their_manifests():
    asked = {
        "bleak": ("bluetooth", "3.0.2"),
        "dbus-fast": ("bluetooth", "5.0.22"),
        "aiousbwatcher": ("usb", "1.1.2"),
        "serialx": ("usb", "1.15.1"),
        "pyturbojpeg": ("camera", "1.8.3"),
        "numpy": ("stream", "2.3.2"),
        "infrared-protocols": ("infrared", "10.5.0"),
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
