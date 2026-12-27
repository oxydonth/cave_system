"""``cave update`` in a home with cooling: the applied cooling.yaml is checked by the new release
too, against the applied heating.yaml (concept sections 4.4, 9 and 14.5), and a home without
cooling has nothing to check."""

from __future__ import annotations

from pathlib import Path

NEW = "v2026.11.15.1"
COOLING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    unit: climate.air_conditioner\n"
)


def with_cooling(server, fake_ha):
    """Cooling applied, and cave_cooling set up as "Healthy" then requires."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "cooling.yaml"
    applied.write_text(COOLING)
    fake_ha.components.append("cave_cooling")
    return applied


def test_a_home_with_cooling_has_it_validated_before_the_switch(server, run_cave, fake_ha):
    with_cooling(server, fake_ha)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [
        ("pull", NEW),
        ("check_config", NEW),
        ("validate", NEW),
        ("validate_cooling", NEW),
        ("down", "v2026.11.14.1"),
        ("up", NEW),
    ]
    staged = next(
        call.args
        for call in server.runner.fake.calls
        if "custom_components.cave_cooling.validate" in call.args
    )
    # The applied copy against the applied heating.yaml, each staged under a name of its own.
    assert staged[-3].startswith("/config/cave/.validating-")
    assert staged[-2] == "--heating"
    assert staged[-1].startswith("/config/cave/.validating-")
    cave = server.data / "homeassistant" / "cave"
    assert not list(cave.glob(".validating-*"))
    assert Path(cave / ".applied" / "cooling.yaml").read_text() == COOLING


def test_a_release_that_refuses_the_applied_cooling_is_not_installed(
    server, run_cave, notifications, state_tree, fake_ha
):
    with_cooling(server, fake_ha)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_cooling"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert "down" not in server.stack.names()
    assert server.checked_out() == "v2026.11.14.1"
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied cooling.yaml" in message
    # The advice names the cooling's file, not heating.yaml.
    assert "Adapt cave/cooling.yaml as the messages say" in message
    assert "heating.yaml as the messages say" not in message
    assert NEW in server.record()["failed"]


def test_a_home_without_cooling_has_nothing_to_check(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert "validate_cooling" not in server.stack.names()


def test_with_cooling_applied_a_stack_without_cave_cooling_is_not_healthy(
    server, run_cave, notifications
):
    """Concept section 4.5, "Two levels": while cooling is configured, a missing cave_cooling is not
    healthy, which an update names; missing before it, it does not hold a release back."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "cooling.yaml"
    applied.write_text(COOLING)
    server.release(NEW)

    assert run_cave("status").code == 1
    assert run_cave("update").code == 0
    [message] = notifications()
    assert f"Installed {NEW}" in message
    assert "not in order, but the heating does not need it: " in message
    assert "Home Assistant has not set up cave_cooling" in message
