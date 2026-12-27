"""Home Assistant's ``ring`` integration on the played cloud, and the automations that
``tools/cameras.py`` makes of a ``cameras.yaml`` beside it (work package 115)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import yaml
from freezegun.api import FrozenDateTimeFactory, real_perf_counter
from homeassistant.config import merge_packages_config
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from tests.packages.helpers import _fail
from tests.ring import push
from tests.ring.cloud import USERNAME, Cloud
from tests.ring.names import CAMERA_NAME, DETECTION, LIVE, MOTION
from tools import cameras, lamps

HOMEASSISTANT: Final = Path(__file__).resolve().parents[2] / "homeassistant"
OCCUPIED: Final = "binary_sensor.cave_home_occupied"
PAUSE: Final = "input_boolean.cave_camera_pause"
RECIPIENTS: Final = ["notify.mobile_app_one", "notify.mobile_app_two"]
#: Half the time between two of the integration's polls, so that no poll falls together with a
#: reading that in a real home comes after it.
STEP: Final = timedelta(seconds=30)
HARDWARE: Final = "00000000-0000-4000-8000-000000000002"


def cameras_yaml(**extra: Any) -> dict[str, Any]:
    """The guide's example, without the keys a camera does not need."""
    return {
        "version": 1,
        "cameras": [
            {
                "id": "hall",
                "name": CAMERA_NAME,
                "motion": MOTION,
                "detection": DETECTION,
                "live": LIVE,
            }
        ],
        "recipients": RECIPIENTS,
        **extra,
    }


def automations(source: dict[str, Any]) -> list[dict[str, Any]]:
    heating = lamps.heating_of({"version": 1, "rooms": [], "presence": ["device_tracker.phone"]})
    found = cameras.automations(cameras.parse(source, heating))
    loaded: list[dict[str, Any]] = yaml.safe_load(cameras.render_automations(found))
    return loaded


class _Loader(yaml.SafeLoader):
    """Reads configuration.yaml without its includes."""


_Loader.add_multi_constructor("!", lambda _loader, _tag, _node: None)


def ffmpeg_configuration() -> dict[str, Any]:
    """What the system's own configuration.yaml says of FFmpeg (rule C9)."""
    text = (HOMEASSISTANT / "configuration.yaml").read_text(encoding="utf-8")
    loaded = yaml.load(text, Loader=_Loader)  # noqa: S506  (a SafeLoader)
    return {"ffmpeg": loaded["ffmpeg"]}


class Ring:
    """The camera's home. With a frozen clock (the fixture ``freezer``) ``passes`` moves it."""

    def __init__(
        self,
        hass: HomeAssistant,
        cloud: Cloud,
        google: push.Google,
        freezer: FrozenDateTimeFactory | None,
    ) -> None:
        self.hass = hass
        self.cloud = cloud
        self.google = google
        self.freezer = freezer
        self.entry: MockConfigEntry
        self.sent: list[dict[str, Any]] = []
        self._events = 0
        hass.services.async_register("script", "cave_notify", self._notify)

    async def _notify(self, call: ServiceCall) -> None:
        self.sent.append(dict(call.data))

    # ---- Set-up ----------------------------------------------------------------------------------

    async def prepare(self) -> None:
        """What Home Assistant has before anybody adds the camera: the system's FFmpeg setting."""
        assert await async_setup_component(self.hass, "ffmpeg", ffmpeg_configuration())

    async def start(self, *, loads: bool = True) -> None:
        """The integration, logged in, with its push receiver."""
        self.entry = MockConfigEntry(
            domain="ring",
            title=USERNAME,
            unique_id=USERNAME,
            version=1,
            minor_version=3,
            data={
                "username": USERNAME,
                "token": self.cloud.new_token(),
                "device_id": HARDWARE,
            },
        )
        self.entry.add_to_hass(self.hass)
        await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.connected()
        assert (self.entry.state is ConfigEntryState.LOADED) is loads

    async def connected(self) -> None:
        """After a set-up: the push receiver has had the time to log in."""
        await self.settle()
        if self.freezer is None:
            await asyncio.sleep(0.12)
        else:
            await self._noticed()

    async def automate(self, source: dict[str, Any] | None = None, *, occupied: str) -> None:
        """The camera package and the generated automations, with the occupancy as given."""
        self.hass.states.async_set(OCCUPIED, occupied)
        package = load_yaml_dict(str(HOMEASSISTANT / "packages" / "cave_cameras.yaml"))
        config = await merge_packages_config(self.hass, {}, {"cave_cameras": package}, _fail)
        assert await async_setup_component(self.hass, "input_boolean", config)
        assert await async_setup_component(self.hass, "input_text", config)
        found = {"automation": automations(source or cameras_yaml())}
        assert await async_setup_component(self.hass, "automation", found)
        await self.settle()

    async def stop(self) -> None:
        if hasattr(self, "entry") and self.entry.state is ConfigEntryState.LOADED:
            await self.hass.config_entries.async_unload(self.entry.entry_id)
        await self.settle()

    # ---- Time ------------------------------------------------------------------------------------

    async def settle(self) -> None:
        """Until nothing moves any more: neither a request nor a run that is not waiting for time.

        ``async_block_till_done`` would wait for the automations' waits. The requests go through
        real sockets of this machine, so rounds of the loop are counted from the last of them."""
        until = real_perf_counter() + 10
        quiet = 0
        seen = -1
        while quiet < 60:
            assert real_perf_counter() < until, "it does not settle"
            await asyncio.sleep(0)
            busy = (
                self.cloud.busy
                or self.google.connecting > 0
                or self.cloud.progress != seen
                or self._setting_up()
            )
            seen = self.cloud.progress
            quiet = 0 if busy else quiet + 1

    def _setting_up(self) -> bool:
        entry = getattr(self, "entry", None)
        return entry is not None and entry.state is ConfigEntryState.SETUP_IN_PROGRESS

    async def leaps(self, **delta: float) -> None:
        """A long time at once, for what happens once in it."""
        assert self.freezer is not None
        self.freezer.tick(timedelta(**delta))
        async_fire_time_changed(self.hass)
        await self.settle()

    async def passes(self, **delta: float) -> None:
        if self.freezer is None:
            await asyncio.sleep(timedelta(**delta).total_seconds())
            return
        left = timedelta(**delta)
        while left > timedelta(0):
            logins = self.google.logins
            step = min(left, STEP)
            left -= step
            self.freezer.tick(step)
            async_fire_time_changed(self.hass)
            await self.settle()
            if self.google.logins != logins:
                await self._noticed()

    async def _noticed(self) -> None:
        """``ring-doorbell`` looks every 0.05 seconds whether the push receiver is logged in; a
        whole minute at once would look to it like a login that takes too long."""
        assert self.freezer is not None
        for _ in range(2):
            self.freezer.tick(timedelta(seconds=0.05))
            await self.settle()

    async def minutes(self, count: float) -> None:
        await self.passes(minutes=count)

    async def checked(self) -> None:
        """Past every check that a call of the detection switch can start."""
        for _ in range(cameras.TRIES + 1):
            await self.passes(seconds=cameras.CHECK_SECONDS + 1)

    # ---- What happens at home --------------------------------------------------------------------

    def state(self, entity: str) -> str:
        found = self.hass.states.get(entity)
        assert found is not None, entity
        return found.state

    async def occupied(self, state: str) -> None:
        self.hass.states.async_set(OCCUPIED, state)
        await self.settle()

    async def pause(self, on: bool) -> None:
        await self.hass.services.async_call(
            "input_boolean", "turn_on" if on else "turn_off", {"entity_id": PAUSE}
        )
        await self.settle()

    async def pushed(
        self, category: str = push.MOTION, *, identity: int | None = None, ago: float = 0
    ) -> str:
        """Google delivers a message of Ring's; the id it was sent with."""
        await self.passes(seconds=1)
        if identity is None:
            self._events += 1
            identity = 7000 + self._events
        at = dt_util.utcnow() - timedelta(seconds=ago)
        sent = self.google.push(push.message(category, at, identity))
        await self.settle()
        return sent

    def messages(self) -> list[str]:
        return [str(message["message"]) for message in self.sent]
