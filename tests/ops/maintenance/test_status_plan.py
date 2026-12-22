"""``cave status`` and the floor plan (concept section 4.5, work package 68): the line
``plan.yaml`` appears only in a home that has the file or its applied copy, and says what the
other edited files' lines say.
"""

from __future__ import annotations

PLAN = "version: 2\nfloors: []\nsize: 20\n"


def plan_line(output: str) -> str | None:
    found = [line for line in output.splitlines() if line.startswith("plan.yaml:")]
    return found[0].split(":", 1)[1].strip() if found else None


def test_status_names_the_plan_only_in_a_home_with_a_plan(server, run_cave, fake_ha):
    cave = server.data / "homeassistant/cave"
    edited, applied = cave / "plan.yaml", cave / ".applied/plan.yaml"

    assert plan_line(run_cave("status").out) is None  # a home without a plan, as before

    edited.write_text(PLAN)
    assert plan_line(run_cave("status").out) == "never applied: run `./cave apply`"

    applied.parent.mkdir(parents=True, exist_ok=True)
    applied.write_text(PLAN)
    assert plan_line(run_cave("status").out) == "applied, no changes since"

    edited.write_text(PLAN.replace("20", "25"))
    assert plan_line(run_cave("status").out).startswith("CHANGED since the last `./cave apply`")

    edited.unlink()
    assert plan_line(run_cave("status").out).endswith(
        "was removed, but the plan's rooms stay in effect until `./cave apply` takes them out"
    )


def test_status_says_that_an_applied_plan_of_version_1_is_not_drawn(server, run_cave, fake_ha):
    """What an update leaves behind in a home that had the picture plan."""
    cave = server.data / "homeassistant/cave"
    old = "version: 1  # the picture\npicture: plan.png\n"
    (cave / "plan.yaml").write_text(old)
    (cave / ".applied").mkdir(parents=True, exist_ok=True)
    (cave / ".applied/plan.yaml").write_text(old)

    line = plan_line(run_cave("status").out)

    assert "version 1, which is not drawn" in line
    assert "rewrite cave/plan.yaml as version 2" in line
    assert "./cave apply" in line
