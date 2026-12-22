"""``cave demo`` with a made-up row of the table of optional integrations (``made_up_row.py``):
the whole command copies the row's demo file, validates it against the demo's heating and stores
it, and a file the validator refuses stops the demo before Home Assistant starts. The fixtures are
those of ``test_demo.py``."""

# ruff: noqa: F811
# The fixtures of test_demo.py are imported, so each test names them again as arguments.
from __future__ import annotations

import pytest

from cave_ops import integrations

from .made_up_row import BAD, PUMP, Pump
from .test_demo import checkout_with_demo, demo_data, docker_works  # noqa: F401


@pytest.fixture
def pump(checkout_with_demo, monkeypatch, fake_ha):
    fake = Pump()
    monkeypatch.setattr(integrations, "ROWS", (*integrations.ROWS, fake.row()))
    (checkout_with_demo / "sim" / "demo" / "pump.yaml").write_text(PUMP)
    fake_ha.components.append("cave_pump")  # the demo waits for it to be set up
    return fake


def test_demo_validates_and_stores_the_demo_file_of_a_made_up_row(
    pump,
    run_cave,
    docker_works,
    demo_data,
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    assert (
        "Validating sim/demo/pump.yaml and storing it as the demo's applied copy ..." in result.out
    )
    assert (demo_data / "homeassistant/cave/pump.yaml").read_text() == PUMP
    assert (demo_data / "homeassistant/cave/.applied/pump.yaml").read_text() == PUMP
    assert pump.asked == [("validate", ("sim/demo/pump.yaml", PUMP, "garage"))]


def test_demo_stops_at_a_file_of_a_made_up_row_that_its_validator_refuses(
    pump,
    run_cave,
    docker_works,
    demo_data,
    fake_runner,
):
    pump.accepts = False

    result = run_cave("demo")

    assert result.code == 1
    assert BAD in result.err
    assert not (demo_data / "homeassistant/cave/.applied/pump.yaml").exists()
    assert not any(
        call.args[-1:] == ("up",) or "up" in call.args[4:5] for call in fake_runner.calls
    )


def test_demo_without_the_file_of_a_made_up_row_validates_nothing_of_it(
    pump,
    run_cave,
    docker_works,
    checkout_with_demo,
):
    (checkout_with_demo / "sim" / "demo" / "pump.yaml").unlink()

    assert run_cave("demo").code == 0
    assert pump.asked == []
