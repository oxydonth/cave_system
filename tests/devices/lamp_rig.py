"""Rule B3 (concept section 18.3) through Home Assistant: the lamps' automations as the generator
writes them, loaded through the include of the repository's own ``configuration.yaml``, with the
real ``cave_heating`` and an ``input_boolean`` as its presence, on simulated Shelly Plug M Gen3
reached by Home Assistant's real Shelly integration (``cave_sim.testing``).

``LampRig.start`` builds a home of two heated rooms, the guest room with ``follows_away: false``,
and four plugs with a lamp each; writes the applied ``heating.yaml`` and ``lamps.yaml`` into Home
Assistant's configuration directory; runs ``tools/render_dashboard.py`` on them as ``./cave
apply`` does, with ``--lamps`` and ``--automations``; puts the repository's
``homeassistant/configuration.yaml`` there; and sets up ``cave_heating`` and the ``automation``
integration from that file, read by Home Assistant's own loader. The test library replaces that
loader with one that returns an empty configuration (``mock_hass_config``); the rig gives the
replacement Home Assistant's real loader back, so that a reload of the automations reads the
file and the include again.

What reached a plug is counted where it arrives: ``switch.turn_off`` and ``switch.turn_on``
calls through Home Assistant per entity (``offs`` and ``ons``), and the plug's own count of the
relay commands it received (``set_commands``). Time is the test's: ``advance`` moves Home
Assistant's clock, which the simulators share. Every time is invented.
"""

from __future__ import annotations

import asyncio
import shutil
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final

import yaml
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CALL_SERVICE, EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from cave_sim.home import parse_home
from cave_sim.shelly.plug import ShellyPlugM
from cave_sim.testing import SimulatedHomeHandle, async_advance
from custom_components.cave_heating.const import DOMAIN as HEATING
from homeassistant import config as conf_util
from tools import render_dashboard

REPO: Final = Path(__file__).resolve().parents[2]
# Home Assistant's own loader, before the test library replaces it for each test.
REAL_LOADER: Final = conf_util.load_yaml_config_file

LIVING: Final = "wohnzimmer_lampe"  # in the living room
GARDEN: Final = "wintergarten_lampe"  # in no room
GUEST: Final = "gaestezimmer_lampe"  # in the guest room, which keeps its schedule while away
NIGHT: Final = "nachtlicht"  # kept on by the file (off_when_away: false)
SWITCHED: Final = (LIVING, GARDEN)
KEPT: Final = (GUEST, NIGHT)
PLUG_NAMES: Final = {
    LIVING: "Wohnzimmer Lampe",
    GARDEN: "Wintergarten Lampe",
    GUEST: "Gaestezimmer Lampe",
    NIGHT: "Nachtlicht",
}
PRESENCE: Final = "input_boolean.someone_home"
OCCUPIED: Final = "binary_sensor.cave_home_occupied"
HOME_MODE: Final = "select.cave_home_mode"
HOLIDAY: Final = "sensor.cave_holiday"
AWAY_DELAY: Final = 60  # seconds
PRESENCE_GRACE: Final = 30  # seconds

LAMPS: Final[dict[str, Any]] = {
    "version": 1,
    "lamps": [
        {"id": LIVING, "name": "Living room lamp", "entity": f"switch.{LIVING}", "room": "living"},
        {"id": GARDEN, "name": "Winter garden lamp", "entity": f"switch.{GARDEN}"},
        {"id": GUEST, "name": "Guest room lamp", "entity": f"switch.{GUEST}", "room": "guest"},
        {
            "id": NIGHT,
            "name": "Night light",
            "entity": f"switch.{NIGHT}",
            "room": "living",
            "off_when_away": False,
        },
    ],
}


def switch(slug: str) -> str:
    return f"switch.{slug}"


class LampRig:
    """The simulated plugs, the heating, and B3's automations as the generator writes them."""

    def __init__(self, hass: HomeAssistant, freezer: Any, simulated_home: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self._simulated_home = simulated_home
        self.sim: SimulatedHomeHandle
        self.offs: Counter[str] = Counter()
        self.ons: Counter[str] = Counter()
        self.drops: Counter[str] = Counter()
        """How often each lamp's switch became ``unavailable``: only where the test cuts the
        plug's Wi-Fi or power, or unloads its entry."""
        self.automations: Path = Path(hass.config.path("cave", ".automations"))

    # --- building it ------------------------------------------------------------------------

    async def start(
        self,
        *,
        presence: bool = True,
        holiday: bool = False,
        lamps: dict[str, Any] = LAMPS,
        on: tuple[str, ...] = (),
        at: datetime | None = None,
    ) -> LampRig:
        """Start the home; the plugs in ``on`` have their lamp on, the others off. With ``at``,
        the clock is moved forward to that moment first."""
        if at is not None:
            assert at > dt_util.utcnow(), "the clock only moves forward"
            self.freezer.move_to(at)
        spec = parse_home(
            {
                "rooms": [
                    room("living", "Wohnzimmer", "Wohnzimmer Heizung"),
                    room("guest", "Gaestezimmer", "Gaestezimmer Heizung"),
                ],
                "plugs": [
                    {"name": name, "on": slug in on, "initial_state": "restore_last"}
                    for slug, name in PLUG_NAMES.items()
                ],
            }
        )
        self.sim = await self._simulated_home(spec)
        self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._count)
        self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._dropped)
        if presence:
            assert await async_setup_component(
                self.hass, "input_boolean", {"input_boolean": {"someone_home": {"initial": True}}}
            )
        heating: dict[str, Any] = {
            "version": 1,
            "away_delay": AWAY_DELAY,
            "rooms": [
                {"id": "living", "name": "Wohnzimmer", "trvs": [trv("Wohnzimmer Heizung")]},
                {
                    "id": "guest",
                    "name": "Gaestezimmer",
                    "follows_away": False,
                    "trvs": [trv("Gaestezimmer Heizung")],
                },
            ],
            "timing": {"presence_unavailable_grace": PRESENCE_GRACE},
        }
        if presence:
            heating["presence"] = [PRESENCE]
        if holiday:
            heating["holiday"] = {}
        await self.hass.async_add_executor_job(self._write, heating, lamps)
        # The real loader, for the setup below and for every reload of the automations.
        conf_util.load_yaml_config_file.side_effect = REAL_LOADER  # type: ignore[attr-defined]
        assert await async_setup_component(self.hass, HEATING, {HEATING: None})
        await self.hass.async_block_till_done()
        configuration = await conf_util.async_hass_config_yaml(self.hass)
        assert await async_setup_component(self.hass, "automation", configuration)
        await self.hass.async_block_till_done()
        await self.advance(3)
        return self

    def _write(self, heating: dict[str, Any], lamps: dict[str, Any]) -> None:
        """The applied copies, the generator's output, and Home Assistant's configuration as
        ``./cave init`` and the checkout give it."""
        config = Path(self.hass.config.config_dir)
        applied = config / "cave" / ".applied"
        applied.mkdir(parents=True, exist_ok=True)
        (applied / "heating.yaml").write_text(yaml.safe_dump(heating, sort_keys=False))
        (applied / "lamps.yaml").write_text(yaml.safe_dump(lamps, sort_keys=False))
        status = render_dashboard.main(
            [
                str(applied / "heating.yaml"),
                str(config / "dashboards" / "heating.yaml"),
                "--lamps",
                str(applied / "lamps.yaml"),
                "--automations",
                str(self.automations),
            ]
        )
        assert status == 0
        shutil.copyfile(REPO / "homeassistant/configuration.yaml", config / "configuration.yaml")
        for name in ("automations.yaml", "scripts.yaml", "scenes.yaml"):
            (config / name).write_text("[]\n" if name == "automations.yaml" else "{}\n")

    # Callbacks: they run in the event loop as the event fires, in order. A plain method would run
    # in the executor, later, and a count read right after a change could miss it.
    @callback
    def _count(self, event: Event[Any]) -> None:
        data = event.data
        if data.get("domain") != "switch":
            return
        entities = (data.get("service_data") or {}).get("entity_id") or []
        for entity in [entities] if isinstance(entities, str) else entities:
            if entity.removeprefix("switch.") not in PLUG_NAMES:
                continue  # not a lamp: switch.cave_holiday and the like
            if data.get("service") == "turn_off":
                self.offs[entity] += 1
            elif data.get("service") == "turn_on":
                self.ons[entity] += 1

    @callback
    def _dropped(self, event: Event[Any]) -> None:
        entity, new = event.data["entity_id"], event.data["new_state"]
        if entity.startswith("switch.") and new is not None and new.state == "unavailable":
            self.drops[entity.removeprefix("switch.")] += 1

    # --- looking at it ----------------------------------------------------------------------

    def plug(self, slug: str) -> ShellyPlugM:
        found: ShellyPlugM = self.sim.home.plug(slug)
        return found

    def state(self, entity_id: str) -> str | None:
        found = self.hass.states.get(entity_id)
        return None if found is None else found.state

    def lamp(self, slug: str) -> str | None:
        return self.state(switch(slug))

    def entry(self, slug: str) -> ConfigEntry:
        return self.sim.plug_entries[slug]

    def heating_entry(self) -> ConfigEntry:
        [entry] = self.hass.config_entries.async_entries(HEATING)
        return entry

    # --- time and the network -----------------------------------------------------------------

    async def advance(self, seconds: float, step: float = 30) -> None:
        """Move the clock in steps of ``step`` seconds. After each, the event loop runs until
        what the plugs sent has arrived: the integration's connections answer a heartbeat over
        their sockets, and a step that came first would count that answer as missing and drop a
        plug that never left its Wi-Fi."""
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            await async_advance(self.hass, self.freezer, delta, step=delta)
            await self.quiet(20)
            remaining -= delta

    async def settle(self, condition: Callable[[], bool], what: str, rounds: int = 2000) -> None:
        """Let the event loop run, without moving the clock, until ``condition`` holds: a plug's
        answer comes through a socket, which ``async_block_till_done`` does not wait for."""
        for _ in range(rounds):
            if condition():
                return
            await asyncio.sleep(0)
            await self.hass.async_block_till_done()
        raise AssertionError(f"{what}: not within {rounds} rounds of the event loop")

    async def quiet(self, rounds: int = 200) -> None:
        """Let whatever is under way finish, for an assertion that nothing happened."""
        for _ in range(rounds):
            await asyncio.sleep(0)
            await self.hass.async_block_till_done()

    # --- what a person does -----------------------------------------------------------------

    async def call(self, domain: str, service: str, **data: Any) -> None:
        await self.hass.services.async_call(domain, service, data, blocking=True)
        await self.hass.async_block_till_done()

    async def switch_on(self, slug: str) -> None:
        """From the dashboard or the phone."""
        await self.call("switch", "turn_on", entity_id=switch(slug))
        await self.settle(lambda: self.lamp(slug) == "on", f"{slug} on")

    async def press(self, slug: str) -> None:
        """At the plug's own button: by hand."""
        self.sim.home.press_plug_button(slug)
        await self.settle(lambda: self.lamp(slug) == self.on_or_off(slug), f"{slug} pressed")

    def on_or_off(self, slug: str) -> str:
        return "on" if self.plug(slug).output else "off"

    async def nobody_home(self) -> None:
        """The presence entity says nobody is home, and the away delay passes."""
        await self.call("input_boolean", "turn_off", entity_id=PRESENCE)
        await self.advance(AWAY_DELAY + 5)
        assert self.state(OCCUPIED) == "off"

    async def someone_home(self) -> None:
        await self.call("input_boolean", "turn_on", entity_id=PRESENCE)
        await self.advance(5)
        assert self.state(OCCUPIED) == "on"

    async def home_mode(self, mode: str) -> None:
        """ "Leaving now" (``away``), "Back home" (``auto``)."""
        await self.call("select", "select_option", entity_id=HOME_MODE, option=mode)

    async def plan_holiday(self, starts_in: timedelta, lasts: timedelta) -> None:
        """On the dashboard: the two dates, then the switch."""
        start = dt_util.now() + starts_in
        await self.call(
            "datetime", "set_value", entity_id="datetime.cave_holiday_start", datetime=start
        )
        await self.call(
            "datetime",
            "set_value",
            entity_id="datetime.cave_holiday_end",
            datetime=start + lasts,
        )
        await self.call("switch", "turn_on", entity_id="switch.cave_holiday")

    async def wifi(self, slug: str, connected: bool) -> None:
        """The plug's Wi-Fi drops, or is back; back, the integration finds it within a minute."""
        self.sim.home.set_plug_wifi(slug, connected)
        if connected:
            await self.advance(65)
            await self.settle(lambda: self.lamp(slug) != "unavailable", f"{slug} back")
        else:
            await self.settle(lambda: self.lamp(slug) == "unavailable", f"{slug} unavailable")

    async def power(self, slug: str, on: bool) -> None:
        """The plug's power is cut, or returns; "restore last" decides its relay then."""
        self.sim.home.set_plug_power(slug, on)
        if on:
            await self.advance(65)
            await self.settle(lambda: self.lamp(slug) != "unavailable", f"{slug} back")
        else:
            await self.settle(lambda: self.lamp(slug) == "unavailable", f"{slug} unavailable")

    async def restart_plug_entry(self, slug: str) -> None:
        """What a restart of Home Assistant does to a plug whose Shelly entry loads after the
        automations: its switch is ``unavailable`` (restored from the registry) until the entry
        is set up, then shows the plug's relay."""
        entry = self.entry(slug)
        assert await self.hass.config_entries.async_unload(entry.entry_id)
        await self.hass.async_block_till_done()
        assert self.lamp(slug) == "unavailable"
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.settle(lambda: self.lamp(slug) != "unavailable", f"{slug} loaded again")


def room(room_id: str, name: str, thermostat: str) -> dict[str, Any]:
    return {
        "id": room_id,
        "name": name,
        "temperature": 20.0,
        "humidity": 50,
        "devices": [{"model": "TRVZB", "name": thermostat}],
    }


def trv(name: str) -> dict[str, str]:
    return {"entity": f"climate.{'_'.join(name.lower().split())}"}
