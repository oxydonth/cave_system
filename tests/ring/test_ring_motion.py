"""A movement from Ring's push to the household's message (concept section 20.3, C4 and C5): the
installed ``ring`` integration, its event entity and the automations of ``tools/cameras.py``."""

from __future__ import annotations

import pytest
from homeassistant.util import dt as dt_util

from tests.ring import push
from tests.ring.names import MOTION
from tests.ring.rig import RECIPIENTS, Ring, cameras_yaml

pytestmark = pytest.mark.usefixtures("freezer")


async def test_a_movement_while_nobody_is_home_is_told_once_to_each_recipient(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="off")

    sent = await ring.pushed()
    seen = dt_util.as_local(dt_util.utcnow()).strftime("%H:%M")
    assert ring.google.acknowledged == [sent]
    assert ring.sent == []  # it waits for somebody to be recognised
    await ring.minutes(3)

    assert [message["notify_service"] for message in ring.sent] == RECIPIENTS
    assert set(ring.messages()) == {f"Hall saw a movement at {seen}."}


async def test_a_movement_in_the_older_form_of_a_push_is_told_too(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="off")

    ring.google.push(push.older_message(dt_util.utcnow(), 7001))
    await ring.settle()
    await ring.minutes(3)

    assert len(ring.sent) == len(RECIPIENTS)


async def test_a_movement_while_somebody_is_home_says_nothing(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="on")

    await ring.pushed()
    await ring.occupied("off")
    await ring.minutes(5)

    assert "T" in ring.state(MOTION)  # it did arrive
    assert ring.sent == []


async def test_a_movement_while_paused_says_nothing(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="off")
    await ring.pause(True)

    await ring.pushed()
    await ring.minutes(5)

    assert "T" in ring.state(MOTION)
    assert ring.sent == []


async def test_somebody_recognised_in_time_stops_the_message(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="off")

    await ring.pushed()
    await ring.minutes(1)
    await ring.occupied("on")
    await ring.minutes(5)

    assert "T" in ring.state(MOTION)
    assert ring.sent == []


async def test_the_quiet_time_holds_for_real_movements(ring: Ring) -> None:
    await ring.start()
    await ring.automate(cameras_yaml(quiet_for=10), occupied="off")
    for _ in range(4):
        await ring.pushed()
        await ring.minutes(2)
    assert len(ring.sent) == len(RECIPIENTS)

    await ring.minutes(5)
    await ring.pushed()
    await ring.minutes(3)

    assert len(ring.sent) == 2 * len(RECIPIENTS)


@pytest.mark.parametrize("category", [push.LIVE_VIEW, push.DING])
async def test_a_push_of_another_kind_is_no_movement(ring: Ring, category: str) -> None:
    await ring.start()
    await ring.automate(occupied="off")

    sent = await ring.pushed(category)
    await ring.minutes(5)

    assert ring.google.acknowledged == [sent]
    assert ring.state(MOTION) == "unknown"
    assert ring.sent == []

    await ring.pushed()
    await ring.minutes(3)
    assert len(ring.sent) == len(RECIPIENTS)


async def test_another_push_right_after_a_movement_makes_no_second_message(ring: Ring) -> None:
    """Within three minutes of a movement any push about the camera makes the integration fire the
    movement again; with the default times that falls into the wait and the quiet time."""
    await ring.start()
    await ring.automate(occupied="off")
    await ring.pushed()
    first = ring.state(MOTION)
    for _ in range(2):
        await ring.minutes(1)
        await ring.pushed(push.LIVE_VIEW)
    assert ring.state(MOTION) != first
    await ring.minutes(30)

    assert len(ring.sent) == len(RECIPIENTS)


async def test_a_push_that_only_adds_to_a_movement_is_no_second_one(ring: Ring) -> None:
    """Ring may send the same movement again, with a description of what it saw."""
    await ring.start()
    await ring.automate(cameras_yaml(wait_for_arrival=0, quiet_for=1), occupied="off")
    moment = dt_util.utcnow()
    ring.google.push(push.message(push.MOTION, moment, 7001))
    await ring.settle()
    first = ring.state(MOTION)
    await ring.minutes(2)

    ring.google.push(push.message(push.MOTION, moment, 7001, "A person"))
    await ring.settle()
    await ring.minutes(2)

    assert len(ring.google.acknowledged) == 2
    assert ring.state(MOTION) == first
    assert len(ring.sent) == len(RECIPIENTS)
