"""Which of the laundry's messages also go to the TV (concept section 23.2, F14): a machine that
is done or may have stopped, once however many phones; not the reminder, not the overload.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_mock_service

from tests.cave_laundry.rig import T0, Rig, machine
from tests.cave_laundry.test_integration import (
    FILE,
    Home,
    home,  # noqa: F401  (a fixture)
)

MIN = 60.0


def test_done_and_stopped_go_to_the_tv_and_reminders_and_overload_do_not() -> None:
    done = Rig(machine(remind_after=20 * MIN))
    done.power(T0, 200.0)
    done.power(T0 + 30 * MIN, 0.5)
    done.at(T0 + 5 * 3600)
    sent = [note.tv for _, note in done.notifications()]
    assert sent[0] is True
    assert len(sent) > 1
    assert not any(sent[1:])

    stopped = Rig()
    stopped.power(T0, 200.0)
    stopped.power(T0 + 20 * MIN, None)
    stopped.power(T0 + 22 * MIN + 1, 200.0)
    stopped.power(T0 + 40 * MIN, 0.5)
    stopped.at(T0 + 50 * MIN)
    assert stopped.state == "stopped"
    ((_, note),) = stopped.notifications()
    assert note.tv is True

    hot = Rig(replace(machine(), max_power=2300.0))
    hot.power(T0, 2450.0)
    hot.at(T0 + 10 * MIN)
    ((_, overload),) = hot.notifications("washing_machine_overload")
    assert overload.tv is False


@pytest.mark.parametrize(
    "recipients",
    [None, ["notify.mobile_app_one"], ["notify.mobile_app_one", "notify.mobile_app_two"]],
)
async def test_the_field_is_set_in_one_call_of_a_message(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    recipients: list[str] | None,
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.start(FILE if recipients is None else {**FILE, "recipients": recipients})

    await home.run_to_done()

    assert len(sent) == len(recipients or [None])
    assert [call.data.get("tv", False) for call in sent] == [True, *[False] * (len(sent) - 1)]
