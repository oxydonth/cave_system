"""``cave update``, ``cave restore`` and ``cave status`` in a home with laundry: the applied
laundry.yaml is checked by the new release too (concept sections 4.4, 9 and 17.4), and a home
without it, as the owner's is, has nothing to check, nothing to say and nothing that changes."""

from __future__ import annotations

NEW = "v2026.11.15.1"
LAUNDRY = (
    "version: 1\nmachines:\n  - id: dryer\n    name: Trockner\n    power: sensor.trockner_power\n"
    "    max_power: 3680\n"
)


def with_laundry(server, fake_ha):
    """Laundry applied, and cave_laundry set up as "Healthy" then requires."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "laundry.yaml"
    applied.write_text(LAUNDRY)
    fake_ha.components.append("cave_laundry")
    return applied


def test_a_home_with_laundry_has_it_validated_before_the_switch(server, run_cave, fake_ha):
    with_laundry(server, fake_ha)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [
        ("pull", NEW),
        ("check_config", NEW),
        ("validate", NEW),
        ("validate_laundry", NEW),
        ("down", "v2026.11.14.1"),
        ("up", NEW),
    ]
    staged = next(
        call.args
        for call in server.runner.fake.calls
        if "custom_components.cave_laundry.validate" in call.args
    )
    assert staged[-1].startswith("/config/cave/.validating-")


def test_a_release_that_refuses_the_applied_laundry_is_not_installed(
    server, run_cave, notifications, state_tree, fake_ha
):
    with_laundry(server, fake_ha)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_laundry"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert "down" not in server.stack.names()
    assert server.checked_out() == "v2026.11.14.1"
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied laundry.yaml" in message
    assert "Adapt cave/laundry.yaml as the messages say" in message
    assert NEW in server.record()["failed"]


def test_a_home_without_laundry_updates_as_before(server, run_cave, state_tree):
    """The owner's home: no laundry.yaml, so nothing of the laundry is checked or written."""
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert "validate_laundry" not in server.stack.names()
    assert "laundry" not in result.out.lower()
    cave = server.data / "homeassistant" / "cave"
    assert not (cave / "laundry.yaml").exists()
    assert not (cave / ".applied" / "laundry.yaml").exists()


def test_with_laundry_applied_a_stack_without_cave_laundry_is_not_healthy(
    server, run_cave, notifications
):
    """Concept section 4.5, "Two levels": while laundry is configured, a missing cave_laundry is not
    healthy, which an update names; missing before it, it does not hold a release back."""
    applied = server.data / "homeassistant" / "cave" / ".applied" / "laundry.yaml"
    applied.write_text(LAUNDRY)
    server.release(NEW)

    assert run_cave("status").code == 1
    assert run_cave("update").code == 0
    [message] = notifications()
    assert f"Installed {NEW}" in message
    assert "not in order, but the heating does not need it: " in message
    assert "Home Assistant has not set up cave_laundry" in message


def status_line(output: str) -> str | None:
    found = [line for line in output.splitlines() if line.startswith("laundry.yaml:")]
    return found[0].split(":", 1)[1].strip() if found else None


def test_status_names_the_laundry_file_only_in_a_home_with_laundry(server, run_cave, fake_ha):
    assert status_line(run_cave("status").out) is None  # a home without laundry, as before
    cave = server.data / "homeassistant/cave"
    (cave / "laundry.yaml").write_text(LAUNDRY)
    assert status_line(run_cave("status").out) == "never applied: run `./cave apply`"
    with_laundry(server, fake_ha)
    assert status_line(run_cave("status").out) == "applied, no changes since"
    (cave / "laundry.yaml").write_text(LAUNDRY.replace("Trockner", "Dryer"))
    assert status_line(run_cave("status").out).startswith("CHANGED since the last `./cave apply`")
    (cave / "laundry.yaml").unlink()
    assert status_line(run_cave("status").out).endswith(
        "was removed, but the machines stay in effect until `./cave apply` takes them out"
    )
