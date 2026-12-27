"""``cave update`` in a home with a garage door: the applied garage.yaml is checked by the new
release too (concept sections 4.4, 9 and 13.5), and a home without one has nothing to check."""

from __future__ import annotations

NEW = "v2026.11.15.1"
GARAGE = "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"


def with_garage(server, fake_ha):
    """A garage door applied, and cave_garage set up as "Healthy" then requires."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "garage.yaml"
    applied.write_text(GARAGE)
    fake_ha.components.append("cave_garage")
    return applied


def test_a_home_with_a_garage_door_has_it_validated_before_the_switch(server, run_cave, fake_ha):
    with_garage(server, fake_ha)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [
        ("pull", NEW),
        ("check_config", NEW),
        ("validate", NEW),
        ("validate_garage", NEW),
        ("down", "v2026.11.14.1"),
        ("up", NEW),
    ]
    staged = next(
        call.args
        for call in server.runner.fake.calls
        if "custom_components.cave_garage.validate" in call.args
    )
    # Exactly the applied copy's bytes, staged under a name of its own.
    assert staged[-1].startswith("/config/cave/.validating-")


def test_a_release_that_refuses_the_applied_garage_door_is_not_installed(
    server, run_cave, notifications, state_tree, fake_ha
):
    with_garage(server, fake_ha)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_garage"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert "down" not in server.stack.names()
    assert server.checked_out() == "v2026.11.14.1"
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied garage.yaml" in message
    # The advice names the garage door's file, not heating.yaml.
    assert "Adapt cave/garage.yaml as the messages say" in message
    assert "heating.yaml as the messages say" not in message
    assert NEW in server.record()["failed"]


def test_a_home_without_a_garage_door_has_nothing_to_check(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert "validate_garage" not in server.stack.names()


def test_a_refused_heating_yaml_still_names_heating_yaml(server, run_cave, notifications, fake_ha):
    with_garage(server, fake_ha)
    server.release(NEW)
    server.stack.fail["validate"] = 1

    assert run_cave("update").code == 1
    message = notifications()[0]
    assert "Adapt cave/heating.yaml as the messages say" in message
    assert "validate_garage" not in server.stack.names()


def test_with_a_garage_door_applied_a_stack_without_cave_garage_is_not_healthy(
    server, run_cave, notifications
):
    """Concept section 4.5, "Two levels": while a garage door is configured, a missing
    cave_garage is not healthy, which an update names; missing before it, it does not hold a
    release back."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "garage.yaml"
    applied.write_text(GARAGE)
    server.release(NEW)

    assert run_cave("status").code == 1
    assert run_cave("update").code == 0
    [message] = notifications()
    assert f"Installed {NEW}" in message
    assert "not in order, but the heating does not need it: " in message
    assert "Home Assistant has not set up cave_garage" in message


def test_with_costs_and_a_garage_door_each_refusal_names_its_own_file(
    server, run_cave, notifications, fake_ha
):
    with_garage(server, fake_ha)
    costs = server.data / "homeassistant" / "cave" / ".applied" / "costs.yaml"
    costs.write_text("version: 1\nreference_date: '12-31'\nradiators: []\n")
    fake_ha.components.append("cave_costs")
    server.release(NEW)
    server.stack.fail["validate_costs"] = 1

    assert run_cave("update").code == 1
    message = notifications()[0]
    assert "it does not accept the applied costs.yaml" in message
    assert "Adapt cave/costs.yaml as the messages say" in message
    assert "validate_garage" not in server.stack.names()
