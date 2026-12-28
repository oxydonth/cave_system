"""A simulated home: rooms, the Zigbee2MQTT stand-in, the fake FRITZ!Box, the garage door, the
lamps' plugs, the outdoor temperature sensor, the allocators' radio telegrams, and their control.

:class:`SimulatedHome` holds everything and offers the control functions. The HTTP control API
(:mod:`cave_sim.control_api`) and ``cave_sim.testing`` both call these; they are the one place where
the simulators are steered.
"""

import dataclasses
import os
from collections.abc import Callable
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any, Final, Literal, cast, get_args
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cave_sim.clock import Clock, PeriodicTask
from cave_sim.fritz.box import (
    DOWN_REPLIES,
    HKR_OFF,
    HKR_ON,
    FakeFritzBox,
    FritzPlug,
    FritzRoomSensor,
    FritzThermostat,
    FritzWindowContact,
    temperature_to_hkr,
)
from cave_sim.fritz.cycles import CYCLES, Cycle
from cave_sim.home import (
    FRITZ_CONTROL_350,
    FRITZ_CONTROL_440,
    HomeSpec,
    LockedCommand,
    PortaSplitSpec,
    WindowTarget,
)
from cave_sim.midea.server import Identity
from cave_sim.midea.unit import MODES, PortaSplit, UnitState, settings_from_dict
from cave_sim.mqtt import MqttTransport
from cave_sim.outdoor import OutdoorSensor
from cave_sim.room import Room
from cave_sim.shelly.device import DROP_MODES, DropMode, ShellyOne, ShellySettings
from cave_sim.shelly.door import ContactFault, GarageDoor
from cave_sim.shelly.plug import PlugSettings, ShellyPlugM
from cave_sim.wmbus.allocator import TelegramSource
from cave_sim.zigbee import fixtures
from cave_sim.zigbee.bridge import Zigbee2Mqtt
from cave_sim.zigbee.devices import (
    ContactSensor,
    SonoffTrv,
    Thermostat,
    ZigbeeDevice,
    create_device,
)
from cave_sim.zigbee.discovery import Settings
from cave_sim.zigbee.models import MODELS

STEP_SECONDS: Final = 60.0

type FritzDevice = FritzThermostat | FritzRoomSensor | FritzWindowContact
type Device = ZigbeeDevice | FritzDevice


def local_zone() -> tzinfo:
    """The home's time zone: ``TZ`` as Compose sets it, Europe/Berlin otherwise."""
    try:
        return ZoneInfo(os.environ.get("TZ") or "Europe/Berlin")
    except ZoneInfoNotFoundError, ValueError:
        return ZoneInfo("Europe/Berlin")


class ControlError(ValueError):
    """A control request that cannot be carried out."""


class UnknownTarget(ControlError):
    """The room or device does not exist."""


class SimulatedHome:
    """The simulated devices of one home, on one clock."""

    def __init__(
        self,
        spec: HomeSpec,
        clock: Clock,
        transport: MqttTransport,
        *,
        fritz_username: str,
        fritz_password: str,
        settings: Settings | None = None,
        fixture_dir: Path = fixtures.FIXTURE_DIR,
        step_seconds: float = STEP_SECONDS,
        connected: Callable[[], bool] = lambda: True,
        tz: tzinfo | None = None,
    ) -> None:
        self.spec = spec
        self.clock = clock
        self.outdoor_temperature = spec.outdoor_temperature
        self.step_seconds = step_seconds
        self.started = False
        self._connected = connected
        settings = dataclasses.replace(
            settings or Settings(), passive_timeout=spec.zigbee2mqtt.passive_timeout_minutes * 60
        )
        if spec.zigbee2mqtt.device_options is not None:
            settings = dataclasses.replace(
                settings, device_options=dict(spec.zigbee2mqtt.device_options)
            )
        self.zigbee = Zigbee2Mqtt(transport, clock, settings)
        self.fritzbox = FakeFritzBox(
            clock, fritz_username, fritz_password, report_delay=spec.fritzbox.report_delay
        )
        self.fritzbox.window_target = spec.fritzbox.window_target
        self.fritzbox.locked_command = spec.fritzbox.locked_command
        self.fritzbox.power_refresh = spec.fritzbox.power_refresh
        self.rooms: dict[str, Room] = {}
        self.devices: dict[str, Device] = {}
        loaded: dict[str, fixtures.Fixture] = {}
        zone = tz or local_zone()
        for room_spec in spec.rooms:
            room = Room(
                room_spec.room_id,
                room_spec.name,
                room_spec.temperature,
                room_spec.humidity,
                room_spec.parameters,
                radiator_bias=room_spec.radiator_bias,
            )
            if spec.heat_hours is not None:
                # The building's boiler day (work package 38): no heat outside it.
                room.heat_available = lambda: spec.heats(datetime.fromtimestamp(clock.now(), zone))
            self.rooms[room.room_id] = room
            room_devices: list[Device] = []
            for device_spec in room_spec.devices:
                device: Device
                if device_spec.model == FRITZ_CONTROL_440:
                    device = self.fritzbox.add_room_sensor(device_spec, room)
                elif device_spec.model == FRITZ_CONTROL_350:
                    device = self.fritzbox.add_contact(device_spec, room)
                elif device_spec.family == "fritz":
                    device = self.fritzbox.add_thermostat(device_spec, room)
                else:
                    model = MODELS[device_spec.model]
                    if model.model not in loaded:
                        loaded[model.model] = fixtures.load(model.model, fixture_dir)
                    device = create_device(
                        self.zigbee, device_spec, model, loaded[model.model], room
                    )
                    self.zigbee.add(device)
                self.devices[device_spec.device_id] = device
                room_devices.append(device)
            self._link_external_sensors(room_devices)
        self.garage_door: GarageDoor | None = None
        self.shelly: ShellyOne | None = None
        self.shelly_powered_by_opener = False
        if (garage := spec.garage_door) is not None:
            self.garage_door = GarageDoor(
                clock,
                travel_time=garage.travel_time,
                locked=garage.locked,
                contact_fault=garage.contact,
                position=1.0 if garage.open else 0.0,
                opens_after_power_cut=garage.opens_after_power_cut,
            )
            self.shelly = ShellyOne(
                clock,
                self.garage_door,
                mac=garage.mac_address,
                name=garage.name,
                password=garage.password,
                settings=garage.shelly,
            )
            self.shelly_powered_by_opener = garage.shelly_powered_by_opener
        # The laundry's FRITZ! plugs (work package 55), by control-API ID.
        self.fritz_plugs: dict[str, FritzPlug] = {
            plug.device_id: self.fritzbox.add_plug(plug) for plug in spec.fritz_plugs
        }
        # The lamps' plugs, by slug, in the order of the home description.
        self.plugs: dict[str, ShellyPlugM] = {
            plug.slug: ShellyPlugM(
                clock,
                mac=plug.mac_address,
                name=plug.name,
                password=plug.password,
                load=plug.power,
                on=plug.on,
                settings=plug.settings,
            )
            for plug in spec.plugs
        }
        self.portasplit: PortaSplit | None = None
        self.portasplit_identity: Identity | None = None
        if (unit := spec.portasplit) is not None:
            self.portasplit = PortaSplit(
                clock,
                self.rooms[unit.room],
                outdoor_temperature=lambda: self.outdoor_temperature,
                settings=unit.settings,
                state=UnitState(power=unit.power, mode=MODES[unit.mode], target=unit.target),
            )
            self.portasplit_identity = portasplit_identity(unit)
        self.outdoor_sensor: OutdoorSensor | None = None
        if spec.outdoor_sensor is not None:
            self.outdoor_sensor = OutdoorSensor(
                transport,
                clock,
                spec.outdoor_sensor.name,
                lambda: self.outdoor_temperature,
                discovery_prefix=self.zigbee.settings.discovery_topic,
                humidity=spec.outdoor_sensor.humidity,
            )
        # The allocators' telegrams, which wmbusmeters reads from the control API (work package
        # 30); they do not use MQTT.
        self.allocators: TelegramSource | None = None
        if (allocators := spec.allocators) is not None:
            self.allocators = TelegramSource(
                clock,
                zone,
                list(allocators.devices),
                list(allocators.neighbours),
                interval=allocators.interval,
            )
        self._ticker = PeriodicTask(clock, step_seconds, self.step)

    def _link_external_sensors(self, room_devices: list[Device]) -> None:
        """The box's automatic offset: each thermostat of a room with an ``external_sensor`` to
        the 440 of that name among the devices of its own room (the home checked that it is
        there), never to one of another room."""
        sensors = {
            device.spec.name: device
            for device in room_devices
            if isinstance(device, FritzRoomSensor)
        }
        for device in room_devices:
            if isinstance(device, FritzThermostat) and device.spec.external_sensor:
                self.fritzbox.use_external_sensor(device, sensors[device.spec.external_sensor])

    # --- running ----------------------------------------------------------------------------

    def start(self) -> None:
        """Publish everything and start the room model."""
        self.fritzbox.tick()
        self.fritzbox.start_refreshing()
        self.zigbee.start()
        if self.outdoor_sensor is not None:
            self.outdoor_sensor.start()
        if self.allocators is not None:
            self.allocators.start()
        self._ticker.start()
        self.started = True

    def healthy(self) -> tuple[bool, str]:
        """Whether the simulator has published its devices and is connected to the broker."""
        if not self.started:
            return False, "not started: waiting for the MQTT broker"
        if not self._connected():
            return False, "disconnected from the MQTT broker"
        return True, "ok"

    def stop(self) -> None:
        """Stop the room model, the PortaSplit's timers, the plugs' timers and the allocators."""
        self._ticker.stop()
        self.fritzbox.stop_refreshing()
        for plug in self.plugs.values():
            plug.stop()
        if self.portasplit is not None:
            self.portasplit.stop()
        if self.allocators is not None:
            self.allocators.stop()

    def republish_states(self) -> None:
        """Every state again, as after Home Assistant's birth message: the Zigbee2MQTT stand-in's
        bridge and devices, and the outdoor sensor's temperature."""
        self.zigbee.republish_states()
        if self.outdoor_sensor is not None:
            self.outdoor_sensor.publish_state()

    def step(self) -> None:
        """One step of the room model, after which every device measures and reports."""
        if self.portasplit is not None:
            self.portasplit.account_energy()
        for room in self.rooms.values():
            room.step(self.step_seconds, self.outdoor_temperature)
        if self.portasplit is not None:
            self.portasplit.tick()
        self.fritzbox.tick()
        for device in self.zigbee.devices.values():
            device.tick()
        if self.outdoor_sensor is not None:
            self.outdoor_sensor.publish_state()

    def _refresh(self, room: Room) -> None:
        """Let the devices of ``room`` see a change at once instead of at the next step."""
        if self.portasplit is not None and self.portasplit.room is room:
            self.portasplit.regulate()
        self.fritzbox.tick()
        for device in self.zigbee.devices.values():
            if device.room is room:
                device.tick()

    # --- lookup -----------------------------------------------------------------------------

    def room(self, room_id: str) -> Room:
        """The room with ``room_id``."""
        try:
            return self.rooms[room_id]
        except KeyError:
            raise UnknownTarget(f"no room {room_id!r}") from None

    def device(self, device_id: str) -> Device:
        """The device with ``device_id``."""
        try:
            return self.devices[device_id]
        except KeyError:
            raise UnknownTarget(f"no device {device_id!r}") from None

    def _typed[T](self, device_id: str, kind: type[T], what: str) -> T:
        device = self.device(device_id)
        if not isinstance(device, kind):
            raise ControlError(f"{device_id!r} is not {what}")
        return device

    # --- control ----------------------------------------------------------------------------

    def set_window(self, device_id: str, is_open: bool) -> None:
        """Open or close the window a contact sensor sits on."""
        device = self.device(device_id)
        if isinstance(device, FritzWindowContact):
            self.fritzbox.set_window(device, is_open)
            return
        self._typed(device_id, ContactSensor, "a window contact").set_window(is_open)

    def set_room_temperature(self, room_id: str, temperature: float) -> None:
        """Set a room's air temperature."""
        room = self.room(room_id)
        room.temperature = temperature
        self._refresh(room)

    def set_room_humidity(self, room_id: str, humidity: float) -> None:
        """Set a room's relative humidity."""
        room = self.room(room_id)
        room.humidity = humidity
        self._refresh(room)

    def set_outdoor_temperature(self, temperature: float) -> None:
        """Set the outdoor temperature the rooms lose heat to; the outdoor sensor reports it."""
        self.outdoor_temperature = temperature
        if self.outdoor_sensor is not None:
            self.outdoor_sensor.publish_state()

    def _outdoor(self) -> OutdoorSensor:
        if self.outdoor_sensor is None:
            raise UnknownTarget("this home has no outdoor sensor")
        return self.outdoor_sensor

    def set_outdoor_sensor_online(self, online: bool) -> None:
        """Take the outdoor sensor offline (unavailable and silent), or bring it back."""
        self._outdoor().set_online(online)

    def outdoor_sensor_state(self) -> dict[str, Any]:
        """The outdoor sensor, as the control API shows it."""
        return self._outdoor().snapshot()

    # --- the allocators (work package 30) ---------------------------------------------------

    def _telegrams(self) -> TelegramSource:
        if self.allocators is None:
            raise UnknownTarget("this home has no allocators")
        return self.allocators

    def _allocator_serial(self, serial: str) -> str:
        if serial not in self._telegrams().allocators:
            raise UnknownTarget(f"no allocator {serial!r}")
        return serial

    def listen_telegrams(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """Call ``listener`` with every telegram line from now on, after one round of all
        devices for this listener alone; returns how to stop."""
        source = self._telegrams()
        for line in source.lines():
            listener(line)
        return source.listen(listener)

    def send_telegrams(self, serial: str | None = None) -> None:
        """One telegram of an allocator now, or of every device in range."""
        source = self._telegrams()
        if serial is None:
            source.send_all()
        else:
            source.send(self._allocator_serial(serial))

    def add_allocator_units(self, serial: str, units: int) -> None:
        """Let an allocator count ``units`` more, as if its radiator had heated."""
        if units < 0:
            raise ControlError("an allocator never counts backwards")
        self._telegrams().add_units(self._allocator_serial(serial), units)

    def set_allocator_key(self, serial: str, key: bytes | None) -> None:
        """Encrypt an allocator's telegrams from now on with ``key``, or not at all."""
        self._telegrams().set_key(self._allocator_serial(serial), key)

    def allocators_state(self) -> dict[str, Any]:
        """The allocators and neighbours with what their displays show now."""
        return self._telegrams().snapshot()

    def set_online(self, device_id: str, online: bool) -> None:
        """Make a device unavailable at once (and silent), or bring it back.

        For a Zigbee device this is a shortcut past Zigbee2MQTT's availability timeout; use
        :meth:`set_silent` for a device that stops answering while it still shows as available.
        """
        if device_id in self.fritz_plugs:
            self.fritzbox.set_present(self.fritz_plugs[device_id], online)
            return
        device = self.device(device_id)
        if isinstance(device, FritzThermostat | FritzRoomSensor | FritzWindowContact):
            self.fritzbox.set_present(device, online)
            return
        device.set_answering(online)
        if not online:
            self.zigbee.make_unavailable(device)

    def set_silent(self, device_id: str, silent: bool) -> None:
        """Let a Zigbee device stop answering (dead battery, out of range), or answer again.

        A silent device stays available in Zigbee2MQTT until its passive timeout has passed since
        its last message; commands to it fail without a trace; it keeps working, and what changes
        on it meanwhile (a dial, a window) is reported when it answers again.
        """
        self._typed(device_id, ZigbeeDevice, "a Zigbee device").set_answering(not silent)

    def configure_zigbee2mqtt(self, *, passive_timeout_minutes: float | None = None) -> None:
        """Change Zigbee2MQTT's ``availability.passive.timeout``, counted from each last message."""
        if passive_timeout_minutes is not None:
            if passive_timeout_minutes <= 0:
                raise ControlError("passive_timeout_minutes must be positive")
            self.zigbee.set_passive_timeout(passive_timeout_minutes * 60)

    def set_device_mode(self, device_id: str, mode: str) -> None:
        """Change a Zigbee thermostat's mode on the device itself.

        TRV-ZBT and TRVZB: ``system_mode`` (off, auto, heat). BTH-RA: ``operating_mode`` (schedule,
        manual, pause), from which Home Assistant's climate mode is derived.
        """
        thermostat = self._typed(device_id, Thermostat, "a Zigbee thermostat")
        try:
            thermostat.set_mode(mode)
        except ValueError as error:
            raise ControlError(str(error)) from None

    def detect_open_window(self, device_id: str, minutes: float) -> None:
        """Let a FRITZ! thermostat's own detection start its window open mode for ``minutes``."""
        if minutes <= 0:
            raise ControlError("minutes must be positive")
        thermostat = self._typed(device_id, FritzThermostat, "a FRITZ! thermostat")
        self.fritzbox.detect_open_window(thermostat, minutes)

    def turn_dial(self, device_id: str, target: float | Literal["on", "off"]) -> None:
        """Turn a thermostat's dial: to a temperature, or for FRITZ! all the way to off or on."""
        device = self.device(device_id)
        if isinstance(device, FritzThermostat):
            if target == "off":
                value = HKR_OFF
            elif target == "on":
                value = HKR_ON
            else:
                value = temperature_to_hkr(float(target))
            self.fritzbox.dial(device, value)
        elif isinstance(device, Thermostat):
            if isinstance(target, str):
                raise ControlError(f"{device_id!r} has no dial position {target!r}")
            device.dial(float(target))
        else:
            raise ControlError(f"{device_id!r} is not a thermostat")

    def set_battery(self, device_id: str, level: int, low: bool | None = None) -> None:
        """Change a device's battery level."""
        device = self.device(device_id)
        if isinstance(device, FritzThermostat | FritzRoomSensor | FritzWindowContact):
            device.battery = level
            if low is not None:
                device.battery_low = low
        else:
            device.set_battery(level, low)

    def configure_fritzbox(
        self,
        *,
        report_delay: float | None = None,
        summer: bool | None = None,
        holiday: bool | None = None,
        txbusy_while_pending: bool | None = None,
        window_target: WindowTarget | None = None,
        locked_command: LockedCommand | None = None,
        down: bool | None = None,
        down_reply: str | None = None,
        power_refresh: float | None = None,
    ) -> None:
        """Change the fake FRITZ!Box's behaviour; ``None`` leaves a setting as it is.

        ``down`` takes the box down, as while it restarts: every request fails, and when it is
        brought up again every session is gone (``FakeFritzBox.set_down``). ``down_reply`` is how
        a request fails meanwhile: ``none`` (no answer) or ``error`` (HTTP 503).
        ``power_refresh`` is the seconds between two readings of a plug's power; the next reading
        is taken at once.
        """
        box = self.fritzbox
        if power_refresh is not None:
            if not 1 <= power_refresh <= 600:
                raise ControlError("power_refresh must be 1 to 600 seconds")
            box.set_power_refresh(power_refresh)
        if window_target is not None:
            if window_target not in get_args(WindowTarget.__value__):
                raise ControlError("window_target must be 'unchanged' or 'off'")
            box.window_target = window_target
        if locked_command is not None:
            if locked_command not in get_args(LockedCommand.__value__):
                raise ControlError("locked_command must be 'refuse' or 'ignore'")
            box.locked_command = locked_command
        if report_delay is not None:
            if report_delay < 0:
                raise ControlError("report_delay must not be negative")
            box.report_delay = report_delay
        if summer is not None:
            box.summer_active = summer
        if holiday is not None:
            box.holiday_active = holiday
        if txbusy_while_pending is not None:
            box.txbusy_while_pending = txbusy_while_pending
        if down_reply is not None:
            if down_reply not in DOWN_REPLIES:
                raise ControlError("down_reply must be 'none' or 'error'")
            box.down_reply = down_reply
        if down is not None:
            box.set_down(down)

    def set_fritz_lock(
        self, device_id: str, *, lock: bool | None = None, device_lock: bool | None = None
    ) -> None:
        """Set a FRITZ! thermostat's key lock "via UI/API" and its lock on the device."""
        thermostat = self._typed(device_id, FritzThermostat, "a FRITZ! thermostat")
        if lock is not None:
            thermostat.lock = lock
        if device_lock is not None:
            thermostat.device_lock = device_lock

    def set_returns_on_feed(self, device_id: str, returns: bool) -> None:
        """Whether a Sonoff goes back to the external sensor by itself when values arrive again."""
        self._typed(device_id, SonoffTrv, "a Sonoff thermostat").returns_on_feed = returns

    # --- the garage door --------------------------------------------------------------------

    def _garage(self) -> tuple[GarageDoor, ShellyOne]:
        if self.garage_door is None or self.shelly is None:
            raise UnknownTarget("this home has no garage door")
        return self.garage_door, self.shelly

    def garage_remote(self) -> None:
        """An impulse from the opener's remote (or its wall button): the Shelly does not see it."""
        door, _ = self._garage()
        door.impulse("remote")

    def configure_garage_door(
        self,
        *,
        locked: bool | None = None,
        contact: ContactFault | None = None,
        travel_time: float | None = None,
        opens_after_power_cut: bool | None = None,
    ) -> None:
        """Lock the door, break or repair its contact, change its travel time."""
        door, _ = self._garage()
        try:
            if travel_time is not None:
                door.set_travel_time(travel_time)
            if contact is not None:
                door.set_contact_fault(contact)
        except ValueError as error:
            raise ControlError(str(error)) from None
        if locked is not None:
            door.set_locked(locked)
        if opens_after_power_cut is not None:
            door.opens_after_power_cut = opens_after_power_cut

    def set_opener_power(self, on: bool) -> None:
        """Cut the opener's mains, or bring it back; the Shelly's too if the opener powers it.

        When power returns, the opener is on before the Shelly sets its relay, so a relay that
        ``initial_state`` switches on is an impulse the opener carries out.
        """
        door, shelly = self._garage()
        if on:
            door.set_power(True)
            if self.shelly_powered_by_opener:
                shelly.set_power(True)
        else:
            if self.shelly_powered_by_opener:
                shelly.set_power(False)
            door.set_power(False)

    def configure_shelly(self, settings: ShellySettings) -> None:
        """Change the Shelly's settings, as the owner does in its web page."""
        _, shelly = self._garage()
        try:
            shelly.configure(settings)
        except ValueError as error:
            raise ControlError(str(error)) from None

    def set_shelly_wifi(self, connected: bool) -> None:
        """The Shelly loses its Wi-Fi, or has it again."""
        self._garage()[1].set_wifi(connected)

    def set_shelly_power(self, on: bool) -> None:
        """The Shelly alone loses its power, or has it again."""
        self._garage()[1].set_power(on)

    def drop_next_shelly_command(self, mode: str | None) -> None:
        """Let the Shelly's next relay command meet a connection that drops.

        ``executed`` (carried out, the answer lost), ``not_executed`` or ``None`` (disarmed).
        """
        shelly = self._garage()[1]
        if mode is not None and mode not in DROP_MODES:
            raise ControlError(f"mode must be one of {', '.join(DROP_MODES)}, or null")
        shelly.drop_next_command(cast(DropMode | None, mode))

    def set_shelly_password(self, password: str | None) -> None:
        """Set or remove the Shelly's device password."""
        try:
            self._garage()[1].set_password(password)
        except ValueError as error:
            raise ControlError(str(error)) from None

    def garage_state(self) -> dict[str, Any]:
        """The door and the Shelly, as the control API shows them."""
        door, shelly = self._garage()
        return {
            "door": door.snapshot(),
            "shelly": shelly.snapshot(),
            "shelly_powered_by_opener": self.shelly_powered_by_opener,
        }

    # --- the laundry's FRITZ! plugs -----------------------------------------------------------

    def fritz_plug(self, device_id: str) -> FritzPlug:
        """The FRITZ! plug with that control-API ID."""
        try:
            return self.fritz_plugs[device_id]
        except KeyError:
            raise UnknownTarget(f"no FRITZ! plug {device_id!r}") from None

    def start_cycle(
        self, device_id: str, name: str | None = None, steps: list[list[float]] | None = None
    ) -> None:
        """The machine behind the plug starts a cycle: one of ``CYCLES`` by name, or ``steps`` of
        [seconds from the start, watts]."""
        plug = self.fritz_plug(device_id)
        if (name is None) == (steps is None):
            raise ControlError("give either a cycle's name or its steps")
        if name is not None:
            if name not in CYCLES:
                raise ControlError(f"cycle must be one of {', '.join(CYCLES)}")
            cycle = CYCLES[name]
        else:
            try:
                cycle = Cycle(
                    "steps", tuple((float(at), float(watts)) for at, watts in steps or ())
                )
            except (TypeError, ValueError) as error:
                raise ControlError(f"steps: {error}") from None
        if not plug.switch_on:
            raise ControlError(f"{device_id!r} is switched off: the machine has no power")
        self.fritzbox.start_cycle(plug, cycle)

    def switch_fritz_plug(self, device_id: str, on: bool) -> None:
        """Switch the plug on its own button (or in the FRITZ!Box): off ends the machine's cycle.
        A plug whose button is locked does not switch."""
        plug = self.fritz_plug(device_id)
        if plug.device_lock:
            raise ControlError(f"{device_id!r} has its button locked")
        self.fritzbox.switch_plug(plug, on)

    def configure_fritz_plug(
        self,
        device_id: str,
        *,
        lock: bool | None = None,
        device_lock: bool | None = None,
        reset_energy: bool = False,
    ) -> None:
        """The box's lock of manual switching, the lock of the button, and a reset of the
        plug's energy counter (as after it was reset or paired again)."""
        plug = self.fritz_plug(device_id)
        if lock is not None:
            plug.lock = lock
        if device_lock is not None:
            plug.device_lock = device_lock
        if reset_energy:
            self.fritzbox.reset_plug_energy(plug)

    def fritz_plugs_state(self) -> dict[str, Any]:
        """Every FRITZ! plug, by control-API ID, as the control API shows it."""
        now = self.clock.now()
        return {
            device_id: {
                "id": device_id,
                "family": "fritz",
                "model": plug.spec.model,
                "name": plug.spec.name,
                "ain": plug.ain,
                "available": plug.present,
                "on": plug.switch_on,
                "lock": plug.lock,
                "device_lock": plug.device_lock,
                "cycle": plug.cycle.name if plug.cycle is not None else None,
                "cycle_seconds": (
                    round(now - plug.cycle_start, 1) if plug.cycle is not None else None
                ),
                "power": round(plug.power(now), 3),
                "reported_power": plug.reported_mw / 1000,
                "reported_energy": plug.reported_wh / 1000,
                "switch_commands": plug.switch_commands,
            }
            for device_id, plug in self.fritz_plugs.items()
        }

    # --- the lamps' plugs -------------------------------------------------------------------

    def plug(self, slug: str) -> ShellyPlugM:
        """The plug of that slug (its name as the start of an entity ID)."""
        try:
            return self.plugs[slug]
        except KeyError:
            raise UnknownTarget(f"no plug {slug!r}") from None

    def press_plug_button(self, slug: str) -> None:
        """A person presses the plug's own button: the relay toggles at the device."""
        self.plug(slug).press_button()

    def set_plug_wifi(self, slug: str, connected: bool) -> None:
        """The plug loses its Wi-Fi, or has it again."""
        self.plug(slug).set_wifi(connected)

    def set_plug_power(self, slug: str, on: bool) -> None:
        """The plug loses its power (it is pulled, or the mains fail), or has it again."""
        self.plug(slug).set_power(on)

    def configure_plug(self, slug: str, settings: PlugSettings) -> None:
        """Change the plug's settings, as the owner does in its web page."""
        plug = self.plug(slug)
        try:
            plug.configure(settings)
        except ValueError as error:
            raise ControlError(str(error)) from None

    def plugs_state(self) -> dict[str, Any]:
        """Every plug, by slug, as the control API shows it."""
        return {slug: plug.snapshot() for slug, plug in self.plugs.items()}

    # --- the PortaSplit ---------------------------------------------------------------------

    def _portasplit(self) -> PortaSplit:
        if self.portasplit is None:
            raise UnknownTarget("this home has no PortaSplit")
        return self.portasplit

    def portasplit_remote(
        self,
        *,
        power: bool | None = None,
        mode: str | None = None,
        target: float | None = None,
        fan: str | None = None,
        swing: str | None = None,
        preset: str | None = None,
        out_silent: bool | None = None,
    ) -> None:
        """A change at the unit's remote, its panel or the app: the system sees only the report."""
        try:
            self._portasplit().person(
                power=power,
                mode=mode,
                target=target,
                fan=fan,
                swing=swing,
                preset=preset,
                out_silent=out_silent,
            )
        except ValueError as error:
            raise ControlError(str(error)) from None

    def configure_portasplit(self, settings: dict[str, Any]) -> None:
        """Change the unit's behaviour (``cave_sim.midea.unit.UnitSettings``); a setting left out
        stays as it is."""
        unit = self._portasplit()
        try:
            unit.configure(settings_from_dict(settings, unit.settings))
        except ValueError as error:
            raise ControlError(str(error)) from None

    def set_portasplit_tank(self, full: bool) -> None:
        """Fill the unit's water tank (it stops) or empty it."""
        self._portasplit().set_tank_full(full)

    def set_portasplit_power(self, on: bool) -> None:
        """Cut the unit's mains, or bring it back."""
        self._portasplit().set_powered(on)

    def set_portasplit_network(self, network: str) -> None:
        """The unit's Wi-Fi: ``online``, ``silent`` or ``refused``."""
        try:
            self._portasplit().set_network(network)  # type: ignore[arg-type]
        except ValueError as error:
            raise ControlError(str(error)) from None

    def portasplit_refuse_for(self, seconds: float) -> None:
        """Close the unit's connections and refuse new ones for ``seconds``."""
        try:
            self._portasplit().refuse_for(seconds)
        except ValueError as error:
            raise ControlError(str(error)) from None

    def portasplit_counter(
        self, action: str, *, kwh: float | None = None, seconds: float | None = None
    ) -> None:
        """The unit's energy counter: ``reset`` (to ``kwh``, default 0), ``glitch`` (off by
        ``kwh`` for ``seconds``: a dip, a misdecoded drop or a spike) or ``silent`` (the power
        query unanswered for ``seconds``)."""
        unit = self._portasplit()
        try:
            if action == "reset":
                unit.reset_counter(kwh or 0.0)
            elif action == "glitch":
                if kwh is None or seconds is None:
                    raise ValueError("a glitch needs kwh and seconds")
                unit.glitch_counter(kwh, seconds)
            elif action == "silent":
                if seconds is None:
                    raise ValueError("silent needs seconds")
                unit.silence_counter(seconds)
            else:
                raise ValueError("action must be one of reset, glitch, silent")
        except ValueError as error:
            raise ControlError(str(error)) from None

    def portasplit_state(self) -> dict[str, Any]:
        """The unit and who it is on the network, as the control API shows it."""
        unit = self._portasplit()
        spec = self.spec.portasplit
        return {
            **unit.snapshot(),
            "device_id": spec.appliance_id if spec is not None else None,
            "model": spec.model if spec is not None else None,
            "subtype": spec.subtype if spec is not None else None,
        }

    # --- state ------------------------------------------------------------------------------

    def device_state(self, device_id: str) -> dict[str, Any]:
        """A device's state as the control API shows it."""
        device = self.device(device_id)
        if isinstance(device, FritzThermostat):
            return self._fritz_state(device)
        if isinstance(device, FritzRoomSensor | FritzWindowContact):
            return self._fritz_sensor_state(device)
        return device.snapshot()

    @staticmethod
    def _fritz_sensor_state(device: FritzRoomSensor | FritzWindowContact) -> dict[str, Any]:
        state: dict[str, Any] = {"battery": device.battery, "battery_low": device.battery_low}
        if isinstance(device, FritzRoomSensor):
            state |= {"temperature": device.reading(), "humidity": device.humidity()}
            ains = {"ain": device.ain}
        else:
            state |= {"window_open": device.is_open, "reported_open": device.alert_open}
            ains = {"ain": device.ain, "unit_ain": device.unit_ain}
        return {
            "id": device.device_id,
            "family": "fritz",
            "model": device.product_name,
            "name": device.spec.name,
            **ains,
            "room": device.room.room_id,
            "answering": device.present,
            "available": device.present,
            "state": state,
        }

    def _fritz_state(self, thermostat: FritzThermostat) -> dict[str, Any]:
        def temperature(raw: int) -> float | str:
            return {HKR_OFF: "off", HKR_ON: "on"}.get(raw, raw / 2)

        return {
            "id": thermostat.device_id,
            "family": "fritz",
            "model": thermostat.product_name,
            "name": thermostat.spec.name,
            "ain": thermostat.ain,
            "room": thermostat.room.room_id,
            "answering": thermostat.present,
            "available": thermostat.present,
            "state": {
                "target_temperature": temperature(thermostat.device_tsoll),
                "reported_target_temperature": temperature(thermostat.tsoll),
                "comfort_temperature": thermostat.komfort / 2,
                "eco_temperature": thermostat.absenk / 2,
                "temperature": round(thermostat.measured(), 2),
                "offset": thermostat.offset,
                "external_sensor": (
                    thermostat.external_sensor.device_id if thermostat.external_sensor else None
                ),
                "battery": thermostat.battery,
                "battery_low": thermostat.battery_low,
                "lock": self.fritzbox.locked(thermostat),
                "device_lock": thermostat.device_lock,
                "window_open_until": thermostat.window_open_end or None,
            },
            "valve_opening": round(thermostat.opening, 3),
            "set_commands": thermostat.set_commands,
        }

    def state(self) -> dict[str, Any]:
        """Everything: outdoor temperature and sensor, rooms, devices, the FRITZ!Box's settings,
        the garage door, the plugs and the allocators."""
        return {
            "time": self.clock.now(),
            "outdoor_temperature": self.outdoor_temperature,
            "fritzbox": {
                "report_delay": self.fritzbox.report_delay,
                "summer": self.fritzbox.summer_active,
                "holiday": self.fritzbox.holiday_active,
                "txbusy_while_pending": self.fritzbox.txbusy_while_pending,
                "window_target": self.fritzbox.window_target,
                "locked_command": self.fritzbox.locked_command,
                "down": self.fritzbox.down,
                "down_reply": self.fritzbox.down_reply,
                "power_refresh": self.fritzbox.power_refresh,
            },
            "zigbee2mqtt": {
                "passive_timeout_minutes": self.zigbee.passive_timeout / 60,
                "device_options": dict(self.zigbee.settings.device_options),
            },
            "rooms": {
                room.room_id: {
                    "name": room.name,
                    "temperature": round(room.temperature, 2),
                    "humidity": round(room.humidity, 2),
                    "open_windows": room.open_windows(),
                    "devices": [
                        device_id
                        for device_id, device in self.devices.items()
                        if device.room is room
                    ],
                }
                for room in self.rooms.values()
            },
            "devices": {device_id: self.device_state(device_id) for device_id in self.devices},
            "garage_door": self.garage_state() if self.garage_door is not None else None,
            "plugs": self.plugs_state(),
            "fritz_plugs": self.fritz_plugs_state(),
            "outdoor_sensor": (
                self.outdoor_sensor.snapshot() if self.outdoor_sensor is not None else None
            ),
            "portasplit": self.portasplit_state() if self.portasplit is not None else None,
            "allocators": self.allocators.snapshot() if self.allocators is not None else None,
        }


def portasplit_identity(spec: PortaSplitSpec) -> Identity:
    """Who the unit of ``spec`` is on the network."""
    return Identity(
        device_id=spec.appliance_id,
        serial_number=spec.serial_number,
        ssid=f"net_ac_{spec.mac_address[-4:].upper()}",
        subtype=spec.subtype,
        mac=bytes.fromhex(spec.mac_address),
        token=bytes.fromhex(spec.token_hex),
        key=bytes.fromhex(spec.key_hex),
    )
