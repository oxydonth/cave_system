"""``cave update`` in a home with costs: the applied costs.yaml is checked by the new release too
(concept sections 4.4, 9 and 15.9), and a home without costs has nothing to check."""

from __future__ import annotations

NEW = "v2026.11.15.1"
COSTS = "version: 1\nreference_date: '12-31'\nradiators: []\n"


def with_costs(server, fake_ha):
    """Costs applied, and cave_costs set up in Home Assistant as "Healthy" then requires."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "costs.yaml"
    applied.write_text(COSTS)
    fake_ha.components.append("cave_costs")
    return applied


def test_a_home_with_costs_has_its_costs_validated_before_the_switch(server, run_cave, fake_ha):
    with_costs(server, fake_ha)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [
        ("pull", NEW),
        ("check_config", NEW),
        ("validate", NEW),
        ("validate_costs", NEW),
        ("down", "v2026.11.14.1"),
        ("up", NEW),
    ]
    staged = next(
        call.args
        for call in server.runner.fake.calls
        if "custom_components.cave_costs.validate" in call.args
    )
    # Exactly the applied copies' bytes, staged, the costs against the heating's rooms, and
    # against no cooling in a home without it.
    assert staged[-4].startswith("/config/cave/.validating-")
    assert staged[-3] == "--heating"
    assert staged[-2].startswith("/config/cave/.validating-")
    assert staged[-1] == "--no-cooling"


def test_the_applied_costs_are_validated_against_the_applied_cooling(server, run_cave, fake_ha):
    """Issue #90: a costed room must be a cooled room of the applied cooling.yaml."""
    with_costs(server, fake_ha)
    cooling = "version: 1\nrooms: []\n"
    applied = server.data / "homeassistant" / "cave" / ".applied" / "cooling.yaml"
    applied.write_text(cooling)
    fake_ha.components.append("cave_cooling")
    staged: list[str] = []

    def read_staged(_release):
        cave = server.data / "homeassistant" / "cave"
        staged.extend(sorted(path.read_text() for path in cave.glob(".validating-*")))

    server.stack.before["validate_costs"] = read_staged
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    call = next(
        call.args
        for call in server.runner.fake.calls
        if "custom_components.cave_costs.validate" in call.args
    )
    assert call[-2] == "--cooling"
    assert call[-1].startswith("/config/cave/.validating-")
    assert cooling in staged
    assert len(staged) == 3  # the costs, the heating and the cooling


def test_a_release_that_refuses_the_applied_costs_is_not_installed(
    server, run_cave, notifications, state_tree, fake_ha
):
    with_costs(server, fake_ha)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_costs"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert "down" not in server.stack.names()
    assert server.checked_out() == "v2026.11.14.1"
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied costs.yaml" in message
    assert "Adapt cave/costs.yaml as the messages say" in message
    assert NEW in server.record()["failed"]


def test_a_home_without_costs_has_nothing_to_check(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert "validate_costs" not in server.stack.names()


def test_with_costs_applied_a_stack_without_cave_costs_is_not_healthy(
    server, run_cave, notifications
):
    """Concept section 4.5, "Two levels": while costs are configured, a missing cave_costs is not
    healthy, which an update names; missing before it, it does not hold a release back."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "costs.yaml"
    applied.write_text(COSTS)
    server.release(NEW)

    assert run_cave("status").code == 1
    assert run_cave("update").code == 0
    [message] = notifications()
    assert f"Installed {NEW}" in message
    assert "not in order, but the heating does not need it: " in message
    assert "Home Assistant has not set up cave_costs" in message
