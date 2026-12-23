"""The event loop the tests run on (``enable_event_loop_debug`` in tests/conftest.py): the checks
of asyncio's debug mode are on, and a step of the simulated clock raises no false alarm."""

from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant


async def test_a_callback_from_another_thread_is_refused(hass: HomeAssistant) -> None:
    with pytest.raises(RuntimeError, match="other than the current one"):
        await hass.async_add_executor_job(hass.loop.call_soon, print)


async def test_a_coroutine_as_a_callback_is_refused(hass: HomeAssistant) -> None:
    async def wrong() -> None: ...

    callback: Any = wrong
    with pytest.raises(TypeError, match="coroutines cannot be used"):
        hass.loop.call_soon(callback)


async def test_a_step_of_the_simulated_clock_is_no_slow_callback(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    before = hass.loop.time()
    hass.loop.call_soon(freezer.tick, timedelta(minutes=1))
    await hass.async_block_till_done()

    assert hass.loop.time() - before >= 60  # the loop's clock is the simulated one
    assert not [line for line in caplog.messages if line.startswith("Executing ")]
