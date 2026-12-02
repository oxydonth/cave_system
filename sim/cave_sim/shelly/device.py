"""A simulated Shelly 1 Gen4 (S4SW-001X16EU): one relay, one input, Gen2+ RPC over a WebSocket.

What it answers, and where it comes from (all cited in ``sim/README.md``):

* The device's description, configuration and status are the fixture
  ``fixtures/S4SW-001X16EU.json``, transcribed from Shelly's API documentation
  (shelly-api-docs.shelly.cloud/gen2: the Shelly 1 Gen4 page for its components; ``Shelly``,
  ``Sys``, ``WiFi``, ``Cloud``, ``BLE``, ``Mqtt``, ``Ws``, ``Input`` and ``Switch`` for their
  fields).
  Values the documentation does not give (firmware, application name, the ID's prefix, memory
  figures) are assumed and listed in ``sim/README.md``; a recording of a real device
  (``python -m cave_sim.shelly.record``) replaces the fixture.
* The RPC frames, the digest authentication and the notifications follow Shelly's "General"
  pages (RPC protocol, Authentication, Notifications) and what ``aioshelly`` 14.0.1 sends and
  expects (``rpc_device/wsrpc.py``, ``rpc_device/device.py``): a request frame has ``id``,
  ``src``, ``method``, optionally ``params`` and ``auth``; the answer has ``id``, ``src`` (the
  device's ID), ``dst`` (the request's ``src``) and ``result`` or ``error``. Notifications
  (``NotifyStatus``, ``NotifyEvent``) go to every connection that has sent a request with a
  ``src``, addressed to it.
* With a password, every method but ``Shelly.GetDeviceInfo`` needs the ``auth`` object: a request
  without a valid one is answered with error 401 whose message is the JSON challenge
  (``auth_type`` digest, ``nonce``, ``nc``, ``realm`` = the device's ID, ``algorithm`` SHA-256).
  ``response`` must be ``SHA256(ha1:nonce:nc:cnonce:auth:ha2)`` with
  ``ha1 = SHA256(admin:realm:password)`` and ``ha2 = SHA256("dummy_method:dummy_uri")``, and
  ``nc`` must grow for a nonce. ``nc`` is taken as ``aioshelly`` sends it (a number); the
  documentation describes eight hex digits.

The relay and the input, as the ``Switch`` and ``Input`` components describe them:

* ``in_mode`` ``follow`` (the switch has the input's state), ``flip`` (a change of the input
  toggles it), ``detached`` (the input does not touch it), ``activate`` (the input switches it on)
  and ``momentary`` (each push of a ``button`` input toggles it; assumed, the documentation gives
  no description). ``cycle`` is for devices with two outputs and refused.
* ``initial_state`` when power returns: ``off``, ``on``, ``restore_last``, ``match_input``.
* ``auto_off`` with ``auto_off_delay``: the relay switches itself off that many seconds after it
  went on; the status shows ``timer_started_at`` and ``timer_duration`` meanwhile.
* The input: ``type`` ``switch`` (its ``state`` is the contact, inverted with ``invert``) or
  ``button`` (``state`` is ``null``; a press emits ``btn_down``, a release ``btn_up`` and
  ``single_push``; the timing of the push events is assumed).

What can go wrong: the device loses its Wi-Fi (every connection closes, none is accepted) or its
power (the same, and the relay drops; when power returns, ``initial_state`` decides the relay),
and a ``Switch.Set`` can meet a connection that drops, carried out or not.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal, get_args

from cave_sim.clock import Clock, Timer
from cave_sim.shelly.door import GarageDoor

_LOGGER = logging.getLogger(__name__)

MODEL: Final = "S4SW-001X16EU"
FIXTURE_DIR: Final = Path(__file__).resolve().parent / "fixtures"
USERNAME: Final = "admin"  # Shelly.SetAuth: "Must be admin"
HA2: Final = hashlib.sha256(b"dummy_method:dummy_uri").hexdigest()
UNAUTHENTICATED: Final = frozenset({"Shelly.GetDeviceInfo"})
NOTIFY_STATUS: Final = "NotifyStatus"
NOTIFY_EVENT: Final = "NotifyEvent"

# Error codes. 401 and its challenge are documented (General, Authentication); the others are
# what Shelly's RPC error list uses for a missing handler (404), an invalid argument (-103) and a
# missing instance (-105), assumed for this device.
ERROR_UNAUTHORIZED: Final = 401
ERROR_NO_HANDLER: Final = 404
ERROR_INVALID_ARGUMENT: Final = -103
ERROR_NOT_FOUND: Final = -105

type InputType = Literal["switch", "button"]
type InMode = Literal["follow", "flip", "detached", "activate", "momentary"]
type InitialState = Literal["off", "on", "restore_last", "match_input"]
type DropMode = Literal["executed", "not_executed"]

INPUT_TYPES: Final = get_args(InputType.__value__)
IN_MODES: Final = get_args(InMode.__value__)
INITIAL_STATES: Final = get_args(InitialState.__value__)
DROP_MODES: Final = get_args(DropMode.__value__)


class RpcError(Exception):
    """An RPC call answered with an error frame."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def ha1(device_id: str, password: str) -> str:
    """``SHA256(admin:<device ID>:<password>)``, as Shelly.SetAuth defines it."""
    return hashlib.sha256(f"{USERNAME}:{device_id}:{password}".encode()).hexdigest()


def digest_response(ha1_hex: str, nonce: object, nc: object, cnonce: str) -> str:
    """The ``response`` of an ``auth`` object, as aioshelly computes it."""
    return hashlib.sha256(f"{ha1_hex}:{nonce}:{nc}:{cnonce}:auth:{HA2}".encode()).hexdigest()


@dataclass(frozen=True)
class ShellySettings:
    """The settings that matter for a garage door; ``None`` keeps the fixture's (factory) value."""

    input_type: InputType | None = None
    input_invert: bool | None = None
    in_mode: InMode | None = None
    initial_state: InitialState | None = None
    auto_off: bool | None = None
    auto_off_delay: float | None = None

    def validate(self) -> None:
        """Raise ``ValueError`` for a value the device does not take."""
        if self.input_type is not None and self.input_type not in INPUT_TYPES:
            raise ValueError(f"input_type must be one of {', '.join(INPUT_TYPES)}")
        if self.in_mode is not None and self.in_mode not in IN_MODES:
            raise ValueError(
                f"in_mode must be one of {', '.join(IN_MODES)} (cycle needs two outputs)"
            )
        if self.initial_state is not None and self.initial_state not in INITIAL_STATES:
            raise ValueError(f"initial_state must be one of {', '.join(INITIAL_STATES)}")
        if self.auto_off_delay is not None and self.auto_off_delay <= 0:
            raise ValueError("auto_off_delay must be positive")


@dataclass(frozen=True)
class Fixture:
    """What a device of the model answers, with ``@MAC@``, ``@ID@`` and ``@NAME@`` placeholders."""

    source: str
    device_info: dict[str, Any]
    config: dict[str, Any]
    status: dict[str, Any]
    methods: tuple[str, ...]

    def fill(self, *, mac: str, device_id: str, name: str | None) -> Fixture:
        """The fixture for one device."""
        text = json.dumps(
            {
                "device_info": self.device_info,
                "config": self.config,
                "status": self.status,
            }
        )
        text = text.replace('"@NAME@"', json.dumps(name)).replace("@NAME@", name or "")
        text = text.replace("@MAC@", mac).replace("@ID@", device_id)
        data = json.loads(text)
        return Fixture(
            self.source, data["device_info"], data["config"], data["status"], self.methods
        )


def load_fixture(model: str = MODEL, directory: Path = FIXTURE_DIR) -> Fixture:
    """Read ``<directory>/<model>.json``."""
    data = json.loads((directory / f"{model}.json").read_text(encoding="utf-8"))
    return Fixture(
        source=str(data["source"]),
        device_info=dict(data["device_info"]),
        config=dict(data["config"]),
        status=dict(data["status"]),
        methods=tuple(data["methods"]),
    )


def device_id_for(mac: str) -> str:
    """The device's ID: ``shelly1g4-`` and the MAC in lower case (the prefix is assumed)."""
    return f"shelly1g4-{mac.lower()}"


@dataclass(eq=False)
class Connection:
    """One WebSocket client of the device; the HTTP side supplies how to send and to close."""

    send: Callable[[dict[str, Any]], None]
    close: Callable[[], None]
    src: str | None = None
    closed: bool = False
    nonces: dict[str, int] = field(default_factory=dict)


class ShellyOne:
    """The device: its relay, its input wired to the door's contact, and its RPC methods."""

    def __init__(
        self,
        clock: Clock,
        door: GarageDoor,
        *,
        mac: str,
        name: str | None,
        password: str | None = None,
        settings: ShellySettings = ShellySettings(),
        fixture: Fixture | None = None,
    ) -> None:
        settings.validate()
        self._clock = clock
        self.door = door
        self.mac = mac.upper()
        self.device_id = device_id_for(self.mac)
        base = (fixture or load_fixture()).fill(mac=self.mac, device_id=self.device_id, name=name)
        self.source = base.source
        self._device_info = base.device_info
        self.config = copy.deepcopy(base.config)
        self._status = copy.deepcopy(base.status)
        self.methods = base.methods
        self.password = password
        self._apply_settings(settings)
        self.powered = True
        self.wifi = True
        self._booted = clock.now()
        self.connections: list[Connection] = []
        self._drop_next: DropMode | None = None
        self._nonce_counter = 0
        # The relay's own timer: auto_off, or the flip-back of Switch.Set's toggle_after.
        self._timer = Timer(clock, self._timer_fired)
        self._timer_value = False
        self._reboot = Timer(clock, self._reboot_fired)
        # Counters for tests: what reached the device, and what its relay did.
        self.set_commands = 0
        self.relay_on_count = 0
        self.output = False
        self.output_source = "init"
        self._output_before_loss = False
        self._raw = door.contact_closed
        self._timer_started: float | None = None
        self._timer_duration = 0.0
        door.on_contact_change(self._contact_changed)
        self._power_up()

    # --- what the device knows --------------------------------------------------------------

    @property
    def reachable(self) -> bool:
        """Whether the device answers on the network: powered and on the Wi-Fi."""
        return self.powered and self.wifi

    @property
    def input_config(self) -> dict[str, Any]:
        return dict(self.config["input:0"])

    @property
    def switch_config(self) -> dict[str, Any]:
        return dict(self.config["switch:0"])

    def _input_type(self) -> InputType:
        kind = self.config["input:0"]["type"]
        return "button" if kind == "button" else "switch"

    def _active(self) -> bool:
        """The input's logical level: the contact's circuit, inverted if so configured."""
        return self._raw != bool(self.config["input:0"]["invert"])

    def input_state(self) -> bool | None:
        """The input's ``state``: the level for a switch input, ``null`` for a button."""
        return self._active() if self._input_type() == "switch" else None

    def device_info(self) -> dict[str, Any]:
        """``Shelly.GetDeviceInfo``, also served at ``GET /shelly``."""
        info = copy.deepcopy(self._device_info)
        info["name"] = self.config["sys"]["device"].get("name")
        info["auth_en"] = self.password is not None
        info["auth_domain"] = self.device_id if self.password is not None else None
        return info

    def switch_status(self) -> dict[str, Any]:
        status: dict[str, Any] = {"id": 0, "source": self.output_source, "output": self.output}
        if self._timer_started is not None:
            status["timer_started_at"] = round(self._timer_started, 2)
            status["timer_duration"] = self._timer_duration
        return status

    def status(self) -> dict[str, Any]:
        """``Shelly.GetStatus``."""
        status = copy.deepcopy(self._status)
        now = self._clock.now()
        sys = status["sys"]
        sys["uptime"] = int(now - self._booted)
        sys["unixtime"] = int(now)
        sys["time"] = datetime.fromtimestamp(now, tz=UTC).strftime("%H:%M")
        sys["cfg_rev"] = self.config["sys"]["cfg_rev"]
        # What the fixture has beyond what is simulated (a recording may have more) stays.
        base = {
            key: value
            for key, value in status.get("switch:0", {}).items()
            if key not in ("timer_started_at", "timer_duration")
        }
        status["switch:0"] = {**base, **self.switch_status()}
        status["input:0"] = {**status.get("input:0", {}), "id": 0, "state": self.input_state()}
        return status

    # --- settings ---------------------------------------------------------------------------

    def _apply_settings(self, settings: ShellySettings) -> list[str]:
        """Write the settings into the configuration; return the components that changed."""
        changes: dict[str, dict[str, Any]] = {
            "input:0": {"type": settings.input_type, "invert": settings.input_invert},
            "switch:0": {
                "in_mode": settings.in_mode,
                "initial_state": settings.initial_state,
                "auto_off": settings.auto_off,
                "auto_off_delay": (
                    None if settings.auto_off_delay is None else float(settings.auto_off_delay)
                ),
            },
        }
        changed = []
        for component, values in changes.items():
            for key, value in values.items():
                if value is not None and self.config[component][key] != value:
                    self.config[component][key] = value
                    if component not in changed:
                        changed.append(component)
        return changed

    def configure(self, settings: ShellySettings) -> None:
        """Change settings, as the owner does in the device's web page.

        Each changed component emits ``config_changed`` (Notifications: it carries
        ``restart_required`` and ``cfg_rev``), on which Home Assistant reloads the entry.
        """
        settings.validate()
        before_active = self._active()
        before_type = self._input_type()
        changed = self._apply_settings(settings)
        if not changed:
            return
        self.config["sys"]["cfg_rev"] += 1
        self._notify_event(
            [
                {
                    "component": component,
                    "id": 0,
                    "event": "config_changed",
                    "restart_required": False,
                    "cfg_rev": self.config["sys"]["cfg_rev"],
                }
                for component in changed
            ]
        )
        if "input:0" in changed:
            self._notify_status({"input:0": {"id": 0, "state": self.input_state()}})
            # The documentation: after `invert` is set, the switch must be toggled once before
            # the state follows. The simulator applies the new level at once (a difference).
            if self._input_type() == before_type == "switch" and self._active() != before_active:
                self._input_level_changed(self._active())
        if self.output and not self.config["switch:0"]["auto_off"]:
            self._clear_auto_off()

    def set_password(self, password: str | None) -> None:
        """Set or remove the device password (Shelly.SetAuth); open connections stay."""
        if password == "":
            raise ValueError("an empty password is not a password; use null to remove it")
        self.password = password
        for connection in self.connections:
            connection.nonces.clear()

    # --- the relay --------------------------------------------------------------------------

    def _set_output(self, on: bool, source: str) -> None:
        was = self.output
        self.output = on
        self.output_source = source
        if on and self.config["switch:0"]["auto_off"]:
            # Assumed: a switch-on while on starts the timer again.
            self._start_timer(float(self.config["switch:0"]["auto_off_delay"]), False)
        elif self._timer_started is not None and self._timer_value == on:
            # The output is already where the timer would put it.
            self._clear_auto_off(notify=False)
        changed = self.switch_status()
        if self._timer_started is None:
            changed.update(timer_started_at=None, timer_duration=None)
        self._notify_status({"switch:0": changed})
        if on and not was:
            # Last: the door may move, its contact change, and the input switch the relay again
            # (in_mode follow, flip or activate), which then comes after this change.
            self.relay_on_count += 1
            self.door.impulse("relay")

    def _start_timer(self, seconds: float, value: bool) -> None:
        self._timer_started = self._clock.now()
        self._timer_duration = seconds
        self._timer_value = value
        self._timer.start(seconds)

    def _clear_auto_off(self, *, notify: bool = True) -> None:
        self._timer.cancel()
        if self._timer_started is not None:
            self._timer_started = None
            if notify:
                self._notify_status(
                    {"switch:0": {"id": 0, "timer_started_at": None, "timer_duration": None}}
                )

    def _timer_fired(self) -> None:
        self._timer_started = None
        # Assumed: the status names the timer as the source of the change.
        self._set_output(self._timer_value, "timer")

    # --- the input --------------------------------------------------------------------------

    def _contact_changed(self, closed: bool) -> None:
        if not self.powered:
            self._raw = closed
            return
        before = self._active()
        self._raw = closed
        if self._active() != before:
            self._input_level_changed(self._active())

    def _input_level_changed(self, active: bool) -> None:
        mode = self.config["switch:0"]["in_mode"]
        if self._input_type() == "switch":
            self._notify_status({"input:0": {"id": 0, "state": active}})
            if mode == "follow":
                self._set_output(active, "switch")
            elif mode == "flip":
                self._set_output(not self.output, "switch")
            elif mode == "activate" and active:
                self._set_output(True, "switch")
            return
        # A button input: a press and a release (assumed: the push is reported at the release).
        if active:
            self._notify_event([{"component": "input:0", "id": 0, "event": "btn_down"}])
            if mode in ("momentary", "flip"):
                self._set_output(not self.output, "button")
            elif mode in ("follow", "activate"):
                self._set_output(True, "button")
        else:
            self._notify_event(
                [
                    {"component": "input:0", "id": 0, "event": "btn_up"},
                    {"component": "input:0", "id": 0, "event": "single_push"},
                ]
            )
            if mode == "follow":
                self._set_output(False, "button")

    # --- power and Wi-Fi --------------------------------------------------------------------

    def set_wifi(self, connected: bool) -> None:
        """The device loses its Wi-Fi (connections close, none is accepted) or has it again."""
        self.wifi = connected
        if not connected:
            self._close_all()

    def set_power(self, on: bool) -> None:
        """The device loses its power or has it again; ``initial_state`` then sets the relay."""
        if on == self.powered:
            return
        if not on:
            self._close_all()
            self._output_before_loss = self.output
            self._timer.cancel()
            self._reboot.cancel()
            self._timer_started = None
            # The relay drops with the power: its contact opens, which is no impulse.
            self.output = False
            self.powered = False
            return
        self.powered = True
        self._booted = self._clock.now()
        self._raw = self.door.contact_closed
        self._power_up()

    def _power_up(self) -> None:
        initial = self.config["switch:0"]["initial_state"]
        if initial == "on":
            on = True
        elif initial == "restore_last":
            on = self._output_before_loss
        elif initial == "match_input":
            on = bool(self.input_state())
        else:
            on = False
        self.output = False
        self.output_source = "init"
        if on:
            self._set_output(True, "init")

    def _reboot_fired(self) -> None:
        self.set_power(False)
        self.set_power(True)

    def drop_next_command(self, mode: DropMode | None) -> None:
        """Let the next ``Switch.Set`` or ``Switch.Toggle`` meet a connection that drops.

        ``executed``: the relay does what was asked, and the answer is lost with the connection.
        ``not_executed``: the connection drops before the request is carried out. ``None``
        disarms it.
        """
        if mode is not None and mode not in DROP_MODES:
            raise ValueError(f"drop must be one of {', '.join(DROP_MODES)}")
        self._drop_next = mode

    @property
    def drop_armed(self) -> DropMode | None:
        return self._drop_next

    # --- connections and RPC ----------------------------------------------------------------

    def connect(self, connection: Connection) -> None:
        """A client connected over the WebSocket."""
        if not self.reachable:
            raise ConnectionRefusedError("the device is not reachable")
        self.connections.append(connection)

    def disconnect(self, connection: Connection) -> None:
        """The client's connection ended."""
        connection.closed = True
        if connection in self.connections:
            self.connections.remove(connection)

    def _close_all(self) -> None:
        for connection in list(self.connections):
            self.disconnect(connection)
            connection.close()

    def handle_frame(self, connection: Connection, frame: Mapping[str, Any]) -> None:
        """A frame from a client: answer it (or drop the connection, if armed)."""
        if connection.closed:
            return
        if isinstance(frame.get("src"), str) and frame["src"]:
            connection.src = frame["src"]
        frame_id = frame.get("id")
        method = frame.get("method")
        if frame_id is None or not isinstance(method, str):
            return  # a notification or a response from the client: nothing to answer
        params = frame.get("params")
        reply: dict[str, Any] = {"id": frame_id, "src": self.device_id}
        if connection.src is not None:
            reply["dst"] = connection.src
        try:
            if method not in UNAUTHENTICATED:
                self._check_auth(connection, frame.get("auth"))
            if method in ("Switch.Set", "Switch.Toggle") and self._drop_next is not None:
                mode, self._drop_next = self._drop_next, None
                if mode == "executed":
                    with contextlib.suppress(RpcError):
                        self._call(method, params if isinstance(params, dict) else {})
                else:
                    self.set_commands += 1  # it reached the device, which did nothing
                self.disconnect(connection)
                connection.close()
                return
            reply["result"] = self._call(method, params if isinstance(params, dict) else {})
        except RpcError as error:
            reply["error"] = {"code": error.code, "message": error.message}
        connection.send(reply)

    def _check_auth(self, connection: Connection, auth: Any) -> None:
        if self.password is None:
            return
        expected = ha1(self.device_id, self.password)
        if isinstance(auth, dict):
            nonce = str(auth.get("nonce", ""))
            nc = auth.get("nc")
            last = connection.nonces.get(nonce)
            valid = (
                last is not None
                and isinstance(nc, int)
                and not isinstance(nc, bool)
                and nc > last
                and auth.get("username") == USERNAME
                and auth.get("realm") == self.device_id
                and auth.get("algorithm") == "SHA-256"
                and auth.get("response")
                == digest_response(expected, nonce, nc, str(auth.get("cnonce", "")))
            )
            if valid and isinstance(nc, int):
                connection.nonces[nonce] = nc
                return
        self._nonce_counter += 1
        nonce_value = int(self._clock.now()) * 1000 + self._nonce_counter
        connection.nonces[str(nonce_value)] = 0
        challenge = {
            "auth_type": "digest",
            "nonce": nonce_value,
            "nc": 1,
            "realm": self.device_id,
            "algorithm": "SHA-256",
        }
        raise RpcError(ERROR_UNAUTHORIZED, json.dumps(challenge))

    def _call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method not in self.methods:
            raise RpcError(ERROR_NO_HANDLER, f"No handler for {method}")
        if method == "Shelly.GetDeviceInfo":
            return self.device_info()
        if method == "Shelly.GetConfig":
            return copy.deepcopy(self.config)
        if method == "Shelly.GetStatus":
            return self.status()
        if method == "Shelly.ListMethods":
            return {"methods": list(self.methods)}
        if method == "Shelly.GetComponents":
            return {
                "components": [],
                "cfg_rev": self.config["sys"]["cfg_rev"],
                "offset": 0,
                "total": 0,
            }
        if method == "Shelly.Reboot":
            delay = params.get("delay_ms", 1000)
            if not isinstance(delay, int) or delay < 0:
                raise RpcError(ERROR_INVALID_ARGUMENT, "delay_ms must be a non-negative number")
            self._reboot.start(delay / 1000)
            return {}
        if method == "Sys.GetConfig":
            return copy.deepcopy(self.config["sys"])
        if method == "Sys.GetStatus":
            return dict(self.status()["sys"])
        if method in ("Switch.Set", "Switch.Toggle"):
            return self._switch_set(method, params)
        if method in ("Switch.GetConfig", "Input.GetConfig", "Switch.GetStatus", "Input.GetStatus"):
            component = "switch" if method.startswith("Switch") else "input"
            self._instance(params)
            if method.endswith("Config"):
                return copy.deepcopy(self.config[f"{component}:0"])
            return dict(self.status()[f"{component}:0"])
        if method in ("Switch.SetConfig", "Input.SetConfig"):
            return self._set_config(method, params)
        if method == "Script.List":
            return {"scripts": []}
        # Script.Create/GetCode/PutCode/Start/Stop: no script exists, and none is created here.
        raise RpcError(ERROR_NOT_FOUND, f"{method} is not simulated: the device has no script")

    @staticmethod
    def _instance(params: Mapping[str, Any]) -> None:
        if params.get("id") != 0:
            raise RpcError(ERROR_NOT_FOUND, f"Argument 'id', value {params.get('id')} not found!")

    def _switch_set(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        self._instance(params)
        self.set_commands += 1
        was_on = self.output
        if method == "Switch.Toggle":
            on = not was_on
        else:
            requested = params.get("on")
            if not isinstance(requested, bool):
                raise RpcError(ERROR_INVALID_ARGUMENT, "Argument 'on' must be a boolean")
            on = requested
        toggle_after = params.get("toggle_after")
        if toggle_after is not None and (
            isinstance(toggle_after, bool) or not isinstance(toggle_after, int | float)
        ):
            raise RpcError(ERROR_INVALID_ARGUMENT, "Argument 'toggle_after' must be a number")
        self._set_output(on, "WS_in")
        if toggle_after is not None and toggle_after > 0:
            # Switch.Set's flip-back timer; it takes the place of an auto_off timer.
            self._start_timer(float(toggle_after), not on)
            self._notify_status({"switch:0": self.switch_status()})
        return {"was_on": was_on}

    def _set_config(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        self._instance(params)
        config = params.get("config")
        if not isinstance(config, dict):
            raise RpcError(ERROR_INVALID_ARGUMENT, "Argument 'config' must be an object")
        allowed = (
            {"type": "input_type", "invert": "input_invert"}
            if method == "Input.SetConfig"
            else {
                "in_mode": "in_mode",
                "initial_state": "initial_state",
                "auto_off": "auto_off",
                "auto_off_delay": "auto_off_delay",
            }
        )
        unknown = set(config) - set(allowed) - {"id"}
        if unknown:
            raise RpcError(ERROR_INVALID_ARGUMENT, f"not simulated: {', '.join(sorted(unknown))}")
        try:
            self.configure(
                ShellySettings(**{allowed[key]: config[key] for key in allowed if key in config})
            )
        except (TypeError, ValueError) as error:
            raise RpcError(ERROR_INVALID_ARGUMENT, str(error)) from None
        return {"restart_required": False}

    # --- notifications ----------------------------------------------------------------------

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        params = {"ts": round(self._clock.now(), 2), **params}
        for connection in list(self.connections):
            if connection.src is None:
                continue  # notifications go only to a client that has sent a request
            connection.send(
                {"src": self.device_id, "dst": connection.src, "method": method, "params": params}
            )

    def _notify_status(self, changed: dict[str, Any]) -> None:
        self._notify(NOTIFY_STATUS, changed)

    def _notify_event(self, events: list[dict[str, Any]]) -> None:
        ts = round(self._clock.now(), 2)
        self._notify(NOTIFY_EVENT, {"events": [{**event, "ts": ts} for event in events]})

    # --- the control API's view -------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """The device's state as the control API shows it."""
        return {
            "id": self.device_id,
            "mac": self.mac,
            "name": self.config["sys"]["device"].get("name"),
            "powered": self.powered,
            "wifi": self.wifi,
            "reachable": self.reachable,
            "connections": len(self.connections),
            "auth": self.password is not None,
            "output": self.output,
            "input_state": self.input_state(),
            "settings": {
                "input_type": self.config["input:0"]["type"],
                "input_invert": self.config["input:0"]["invert"],
                "in_mode": self.config["switch:0"]["in_mode"],
                "initial_state": self.config["switch:0"]["initial_state"],
                "auto_off": self.config["switch:0"]["auto_off"],
                "auto_off_delay": self.config["switch:0"]["auto_off_delay"],
            },
            "set_commands": self.set_commands,
            "relay_on_count": self.relay_on_count,
            "drop_next_command": self._drop_next,
        }
