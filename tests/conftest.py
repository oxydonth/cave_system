"""Shared fixtures for the whole test suite.

Keep this file free of Home Assistant: it is loaded for every test, including the ones that
must run without it (the Python 3.11 tests of the planned ops/ package, and the
Home Assistant-free unit tests). Home Assistant's fixtures are set up in the conftest.py of
each directory that needs them, for example tests/cave_heating/conftest.py.
"""

import asyncio
import math
import os
from pathlib import Path
from typing import Any

import pytest

from tests.pipeline import shard


def pytest_addoption(parser: pytest.Parser) -> None:
    """``--part=K/N``: the K-th of N parts of the tests, for the pipeline (tests/pipeline)."""
    parser.addoption(
        shard.OPTION,
        metavar="K/N",
        default="",
        help="run only the K-th of N parts of the tests, balanced by time; by default all of them",
    )


def pytest_configure(config: pytest.Config) -> None:
    if spec := config.getoption(shard.OPTION):
        try:
            shard.parse(spec)
        except ValueError as error:
            raise pytest.UsageError(str(error)) from error


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """With ``--part=K/N``, only the tests of the files in the K-th of N parts (``shard.py``)."""
    spec = config.getoption(shard.OPTION)
    if not spec:
        return
    files = [item.nodeid.split("::", 1)[0] for item in items]
    kept, others = shard.select(items, files, spec)
    if others:
        config.hook.pytest_deselected(items=others)
        items[:] = kept


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """Home Assistant's configuration directory: a fresh, empty one for every test.

    Overrides the fixture of the test library ``pytest-homeassistant``, which would otherwise use
    ``tests/testing_config`` in this repository and let every test write into it (the automation
    and script integrations copy their example blueprints there). A test directory may override it
    again. Only a test that uses the ``hass`` fixture asks for it, so nothing of Home Assistant is
    loaded here.
    """
    return str(tmp_path)


@pytest.fixture(autouse=True)
async def enable_event_loop_debug() -> None:
    """asyncio's debug mode for every test: its checks, without what only its messages need.

    Overrides the fixture of the test library ``pytest-homeassistant``, which turns the whole mode
    on. The checks stay on: a callback scheduled from another thread, one that is a coroutine or
    not callable, a socket that blocks. Left out are two things that no test looks at, and that
    took about half the time of many tests that lead a simulated home through days:

    * The stack that made each task, future, callback and timer, kept for the message about one
      that is left over or fails (whoever asks ``get_debug`` keeps it: asyncio and aiohttp). Such
      a test fails as before; to see where the thing was made, run it with
      ``PYTHONASYNCIODEBUG=1``, asyncio's own variable.
    * The warning of a callback that took 0.1 seconds or more by the loop's clock. That clock is
      the one the tests hold and move, so each step of simulated time was a "slow callback".
    """
    loop: Any = asyncio.get_running_loop()
    loop.set_debug(True)
    loop.slow_callback_duration = math.inf
    if not os.environ.get("PYTHONASYNCIODEBUG"):
        loop.get_debug = lambda: False
