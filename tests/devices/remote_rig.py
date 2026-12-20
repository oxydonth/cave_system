"""The remote (concept section 18, rules B4 to B6) through Home Assistant: the simulated Shelly BLU
RC Button 4 ZB (``cave_sim.bthome.remote``), received through Home Assistant's real Bluetooth and
BTHome integrations.

``Radio`` is the remote and what Home Assistant hears of it; on its own it serves the device's
rows (``tests/devices/test_bthome_remote.py``). ``RemoteRig`` adds the lamps of
``tests/devices/lamp_rig.py`` and the automations the generator writes from the ``remote`` of the
lamps' file (``tests/devices/test_remote_rules.py``).

The pipeline's runners have no Bluetooth, so each advertisement is handed to Home Assistant's
Bluetooth manager in-process, through the test library's helper, from a source of its own (the
server's adapter, ``SOURCE``) and with the time of the test's own Bluetooth clock, which moves
with Home Assistant's. The BTHome entry is the one Home Assistant makes when the remote is added
with its key: its address as the unique ID and the key as ``bindkey``. The key is made for each
test (``secrets``); the addresses are in the range kept for documentation (RFC 7042,
``00-00-5E-00-53-00`` to ``-FF``); every time is invented.
"""

from __future__ import annotations

import secrets
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any, Final

from bleak.backends.device import BLEDevice
from homeassistant.components.bluetooth import MONOTONIC_TIME
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.bluetooth import (
    generate_advertisement_data,
    inject_advertisement_with_time_and_source_connectable,
)

from cave_sim.bthome.remote import Advertisement, Remote
from cave_sim.testing import async_advance
from tests.devices.lamp_rig import GARDEN, LAMPS, LIVING, NIGHT, LampRig, switch

ADDRESS: Final = "00:00:5E:00:53:B4"
SOURCE: Final = "00:00:5E:00:53:01"
DEVICE: Final = "bthome_sensor_53b4"
TITLE: Final = "BTHome sensor 53B4"
BATTERY: Final = f"sensor.{DEVICE}_battery"
BTHOME: Final = "bthome"


def button(number: int) -> str:
    """The event entity of a button, as Home Assistant's BTHome integration names it."""
    return f"event.{DEVICE}_button_{number}"


class Radio:
    """The remote, and what Home Assistant's Bluetooth hears of it."""

    remote: Remote
    entry: MockConfigEntry
    key: bytes | None

    def __init__(self, hass: HomeAssistant, advance: Callable[[float], Awaitable[None]]) -> None:
        self.hass = hass
        self._advance = advance
        self.clock = MONOTONIC_TIME()
        """The time of the next advertisement, in Bluetooth's monotonic seconds."""

    async def add(self, *, encrypted: bool = True, sleepy: bool = False) -> None:
        """The remote, with a key made for the test, added to Home Assistant as the guide adds
        it: a BTHome entry with its address and the key."""
        self.key = secrets.token_bytes(16) if encrypted else None
        self.remote = Remote(ADDRESS, self.key, sleepy=sleepy)
        self.entry = MockConfigEntry(
            domain=BTHOME,
            unique_id=ADDRESS,
            title=TITLE,
            data={"bindkey": self.key.hex()} if self.key is not None else {},
        )
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()

    async def advance(self, seconds: float) -> None:
        """Move Home Assistant's clock and the Bluetooth clock."""
        self.clock += seconds
        await self._advance(seconds)

    async def quiet(self, rounds: int = 50) -> None:
        for _ in range(rounds):
            await self.hass.async_block_till_done()

    def send(self, advertisement: Advertisement, *, after: float = 0.0) -> None:
        """The server's Bluetooth hears ``advertisement``, ``after`` seconds of the Bluetooth
        clock from the last one, without moving Home Assistant's clock and without waiting for
        what it starts."""
        self.clock += after
        device = BLEDevice(advertisement.address, advertisement.name, {})
        data = generate_advertisement_data(
            local_name=advertisement.name, service_data=dict(advertisement.service_data), rssi=-60
        )
        inject_advertisement_with_time_and_source_connectable(
            self.hass, device, data, self.clock, SOURCE, False
        )

    async def hear(self, advertisement: Advertisement, *, after: float = 0.0) -> None:
        """``send``, then wait until what it started has run."""
        self.send(advertisement, after=after)
        await self.quiet()

    async def push(
        self, number: int, kind: str = "press", *, plain: bool = False, after: float = 1.0
    ) -> Advertisement:
        """A person presses a button ``after`` seconds from now: one advertisement, heard three
        times in the 1.5 s the remote repeats it."""
        if after:
            await self.advance(after)
        advertisement = self.remote.press(number, kind, plain=plain)
        for copy in range(3):
            await self.hear(advertisement, after=0.5 if copy else 0.0)
        return advertisement

    async def first_presses(self) -> None:
        """Each button pressed once after pairing, as the guide says: their entities exist."""
        for number in range(1, 5):
            await self.push(number, after=5)
        assert all(self.hass.states.get(button(number)) for number in range(1, 5))

    def event_type(self, number: int) -> str | None:
        found = self.hass.states.get(button(number))
        return None if found is None else found.attributes.get("event_type")

    def encryption_removed(self) -> bool:
        issue = ir.async_get(self.hass).async_get_issue(
            BTHOME, f"encryption_removed_{self.entry.entry_id}"
        )
        return issue is not None

    def registered(self) -> list[str]:
        """The remote's entities in the entity registry, sorted."""
        registry = er.async_get(self.hass)
        return sorted(
            entry.entity_id
            for entry in er.async_entries_for_config_entry(registry, self.entry.entry_id)
        )


async def standalone(hass: HomeAssistant, freezer: Any, **options: Any) -> Radio:
    """The remote alone, with Home Assistant's Bluetooth (the test library's ``enable_bluetooth``
    must be active)."""

    async def advance(seconds: float) -> None:
        await async_advance(hass, freezer, seconds, step=seconds)

    radio = Radio(hass, advance)
    await radio.add(**options)
    return radio


# The owner's two mappings (concept section 18.4), and one more kind of button 2, for the rule
# that another kind of a mapped button does only what it is mapped to.
MAPPINGS: Final[list[dict[str, str]]] = [
    {"event": button(1), "press": "press", "lamp": LIVING},
    {"event": button(2), "press": "press", "lamp": GARDEN},
    {"event": button(2), "press": "hold_press", "lamp": NIGHT},
]


class RemoteRig(LampRig):
    """The lamps, the heating, the remote and the automations of both. ``toggles`` counts the
    ``toggle`` calls through Home Assistant per lamp, where they arrive; each plug counts the relay
    commands it received (``set_commands``)."""

    radio: Radio

    def __init__(self, hass: HomeAssistant, freezer: Any, simulated_home: Any) -> None:
        super().__init__(hass, freezer, simulated_home)
        self.toggles: Counter[str] = Counter()

    async def start_remote(
        self,
        *,
        mappings: list[dict[str, str]] = MAPPINGS,
        on: tuple[str, ...] = (),
        first_presses: bool = True,
    ) -> Radio:
        """The home of the lamps with ``mappings`` as the remote of its file, and the remote added
        to Home Assistant with its key. With ``first_presses``, each button has been pressed once,
        as the guide says, so that its event entity exists."""
        await self.start(lamps={**LAMPS, "remote": mappings}, on=on)
        self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._toggled)
        self.radio = Radio(self.hass, self._move)
        await self.radio.add()
        if first_presses:
            await self.radio.first_presses()
        self.toggles.clear()
        return self.radio

    async def _move(self, seconds: float) -> None:
        await self.advance(seconds, step=seconds)

    @callback  # in the event loop, in order, as in LampRig
    def _toggled(self, event: Event[Any]) -> None:
        data = event.data
        if data.get("service") != "toggle":
            return
        entities = (data.get("service_data") or {}).get("entity_id") or []
        for entity in [entities] if isinstance(entities, str) else entities:
            self.toggles[entity] += 1

    def toggled(self, *slugs: str) -> list[int]:
        return [self.toggles[switch(slug)] for slug in slugs]

    def commands(self, *slugs: str) -> list[int]:
        return [self.plug(slug).set_commands for slug in slugs]
