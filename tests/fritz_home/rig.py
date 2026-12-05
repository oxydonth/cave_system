"""A home with three FRITZ!Smart Thermo 302 and nothing else, with ``cave_heating`` on top.

The simulated home is ``home.yaml``: one fake FRITZ!Box with one thermostat per room, reached by
Home Assistant's real FRITZ!SmartHome integration, and no Zigbee device at all. The heating is
``heating.yaml``, the example of the pairing guide, applied as on the server. Built on the rig of
the device tests (``tests/devices/rig.py``), whose clock handling it shares; what differs is that
there are three rooms, and that every ``sethkrtsoll`` is recorded with the thermostat it was for.

Presence is ``device_tracker.phone``, which FRITZ!Box Tools would make for the household's phone.
The fake box has no TR-064, so a test sets that entity's state itself; it is the one stand-in.
``home_with_sensors.yaml`` and ``heating_with_sensors.yaml`` are the same home with FRITZ!Smart
Control 440 and 350 sensors (work package 19, ``test_sensors.py``); ``start_home(home=...)`` and
``heating(...)`` take them.

The schedules are helpers with fixed timetables, made here as ``cave bootstrap`` would make them
in the UI: the living room's and the bedroom's are on from 08:00 to 09:00, the bathroom's from
06:00 to 07:00. A test starts at 10:00 local time, when every schedule is off until the next
morning, or at 07:50, so that at 08:00 two rooms change and one does not.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import yaml
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import HomeAssistant, State
from homeassistant.setup import async_setup_component

from cave_sim.home import parse_home
from cave_sim.testing import SimulatedHomeHandle
from tests.devices.rig import HKR_OFF, HKR_ON, MIN, SEC, Rig

HERE: Final = Path(__file__).parent
HOME: Final = HERE / "home.yaml"
HEATING: Final = HERE / "heating.yaml"
HOME_WITH_SENSORS: Final = HERE / "home_with_sensors.yaml"
HEATING_WITH_SENSORS: Final = HERE / "heating_with_sensors.yaml"
PRESENCE: Final = "device_tracker.phone"


@dataclass(frozen=True)
class Room:
    """One room of the home and its thermostat."""

    id: str
    name: str
    device: str  # the simulator's control-API ID, also the thermostat's object ID
    ain: str
    schedule: tuple[str, str]

    @property
    def schedule_id(self) -> str:
        """The object ID of the room's schedule helper, as heating.yaml names it."""
        return f"{self.id}_heating"

    @property
    def climate(self) -> str:
        """The room thermostat of cave_heating."""
        return f"climate.cave_{self.id}"

    @property
    def thermostat(self) -> str:
        """The FRITZ! thermostat."""
        return f"climate.{self.device}"

    @property
    def problem(self) -> str:
        return f"binary_sensor.cave_{self.id}_problem"

    @property
    def window_pause(self) -> str:
        return f"binary_sensor.cave_{self.id}_window_open"

    @property
    def open_window_detected(self) -> str:
        """The FRITZ!SmartHome integration's sensor of the thermostat's own window detection."""
        return f"binary_sensor.{self.device}_open_window_detected"


EIGHT_TO_NINE: Final = ("08:00:00", "09:00:00")
LIVING: Final = Room(
    "living_room", "Wohnzimmer", "wohnzimmer_heizung", "13979 0000011", EIGHT_TO_NINE
)
BEDROOM: Final = Room(
    "bedroom", "Schlafzimmer", "schlafzimmer_heizung", "13979 0000012", EIGHT_TO_NINE
)
BATHROOM: Final = Room("bathroom", "Bad", "bad_heizung", "13979 0000013", ("06:00:00", "07:00:00"))
ROOMS: Final = (LIVING, BEDROOM, BATHROOM)
DAYS: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
COMFORT, ECO, AWAY, BOOST = 21.0, 17.5, 16.0, 25.0

type Command = tuple[str, Any]


def description(path: Path) -> dict[str, Any]:
    """A simulated home's description, ``home.yaml`` or ``home_with_sensors.yaml``."""
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def heating(path: Path = HEATING) -> dict[str, Any]:
    """The applied heating.yaml of this home, or of the one with sensors."""
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


class FritzHome(Rig):
    """The FRITZ!-only home, the heating on top, and what each thermostat received."""

    def __init__(
        self,
        hass: HomeAssistant,
        freezer: Any,
        factory: Callable[..., Awaitable[SimulatedHomeHandle]],
    ) -> None:
        super().__init__(hass, freezer, factory)
        self._sent: list[tuple[str, int, int]] = []  # (AIN, HTTP status, param)
        self._sent_mark = 0

    async def start_home(
        self,
        *,
        home: Path = HOME,
        fritzbox: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
        before_heating: Callable[[FritzHome], Awaitable[None]] | None = None,
        at: tuple[int, int] = (10, 0),
    ) -> None:
        """Start the simulated home of ``home`` at ``at`` local time, then the heating from
        ``config`` (by default the heating.yaml that goes with ``home``)."""
        self._move_to_local_time(*at)
        raw = description(home)
        raw["fritzbox"] = {**raw.get("fritzbox", {}), **(fritzbox or {})}
        self._sim = await self._factory(parse_home(raw))
        self._record_sent()
        self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._on_service_call)
        self.hass.states.async_set(PRESENCE, "home")
        assert await async_setup_component(
            self.hass,
            "schedule",
            {
                "schedule": {
                    room.schedule_id: {
                        "name": f"{room.name} heating schedule",
                        **{
                            day: [{"from": room.schedule[0], "to": room.schedule[1]}]
                            for day in DAYS
                        },
                    }
                    for room in ROOMS
                }
            },
        )
        await self.hass.async_block_till_done()
        if before_heating is not None:
            await before_heating(self)
        default = HEATING_WITH_SENSORS if home == HOME_WITH_SENSORS else HEATING
        await self.start_heating(config or heating(default))

    def _record_sent(self) -> None:
        box = self.sim.home.fritzbox
        original = box.homeautoswitch

        def recording(params: dict[str, str]) -> Any:
            response = original(params)
            if params.get("switchcmd") == "sethkrtsoll":
                self._sent.append(
                    (params.get("ain", ""), response.status, int(params.get("param", "0")))
                )
            return response

        box.homeautoswitch = recording  # type: ignore[method-assign]

    # --- what the thermostats received ------------------------------------------------------

    def mark_sent(self) -> None:
        """From now on, :meth:`sent` counts only what follows."""
        self._sent_mark = len(self._sent)

    def sent(self, room: Room) -> list[Command]:
        """The commands the box received for the room's thermostat since the last mark."""
        commands: list[Command] = []
        for ain, _status, param in self._sent[self._sent_mark :]:
            if ain != room.ain:
                continue
            if param == HKR_OFF:
                commands.append(("mode", "off"))
            elif param == HKR_ON:
                commands.append(("mode", "on"))
            else:
                commands.append(("target", param / 2))
        return commands

    def sent_everywhere(self) -> dict[str, list[Command]]:
        """:meth:`sent` for every room."""
        return {room.id: self.sent(room) for room in ROOMS}

    # --- reading Home Assistant -------------------------------------------------------------

    def at(self, room: Room) -> tuple[float | None, str | None, str | None]:
        """The room thermostat's target, preset and reason."""
        attributes = self.state(room.climate).attributes
        return (
            attributes.get("temperature"),
            attributes.get("preset_mode"),
            attributes.get("reason"),
        )

    def thermostat_status(self, room: Room) -> str:
        return str(self.state(room.problem).attributes["thermostats"][room.thermostat])

    def problem_of(self, room: Room) -> tuple[str, list[str]]:
        problem = self.state(room.problem)
        return problem.state, list(problem.attributes.get("messages", []))

    def device_target(self, room: Room) -> float | str:
        """What the thermostat itself regulates to, as the control API shows it."""
        value = self.sim.home.device_state(room.device)["state"]["target_temperature"]
        return value if isinstance(value, str) else float(value)

    def entry_state(self) -> ConfigEntryState:
        entry = self.sim.fritz_entry
        assert entry is not None
        return entry.state

    async def refresh_fritzbox(self) -> None:
        """Poll the box now, if the entry is loaded (it is not while the box restarts)."""
        if self.entry_state() is ConfigEntryState.LOADED:
            await self.sim.async_refresh_fritzbox()

    async def settle(self) -> None:
        """Past the start window (no report is a hand change for confirm_timeout after a start),
        with every command confirmed."""
        await self.advance(5 * MIN + 5 * SEC)

    async def set_presence(self, state: str) -> None:
        self.hass.states.async_set(PRESENCE, state)
        await self.hass.async_block_till_done()

    async def turn_dial(self, room: Room, target: float | str) -> None:
        await self.device(lambda: self.sim.home.turn_dial(room.device, target))  # type: ignore[arg-type]

    def state(self, entity_id: str) -> State:
        state = self.hass.states.get(entity_id)
        assert state is not None, f"{entity_id} does not exist"
        return state


def attention(home: FritzHome, what: str) -> dict[str, str]:
    """The ``entries`` of the notification package's ``sensor.cave_attention_<what>``."""
    entries: Any = home.state(f"sensor.cave_attention_{what}").attributes.get("entries") or {}
    return dict(entries)


async def with_package(home: FritzHome, description: Path = HOME) -> Any:
    """The home of ``description`` started at 10:00 with the notification package loaded as
    ``tests/packages`` loads it; returns its ``Shown``."""
    from tests.packages.helpers import load_package

    await home.start_home(home=description)
    # The package's time pattern fires at second 0 of a minute; stay clear of it (check_clock).
    home.freezer.tick(timedelta(seconds=30))
    shown = await load_package(home.hass)
    await home.settle()
    return shown
