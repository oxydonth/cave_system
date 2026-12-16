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
* The RPC frames, the digest authentication, the notifications, the relay's timers, the Wi-Fi and
  the power are what every simulated Shelly shares (:mod:`cave_sim.shelly.rpc`).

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

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, get_args

from cave_sim.clock import Clock
from cave_sim.shelly.door import GarageDoor
from cave_sim.shelly.rpc import (
    DROP_MODES,
    ERROR_INVALID_ARGUMENT,
    FIXTURE_DIR,
    Connection,
    DropMode,
    Fixture,
    RpcError,
    ShellyRpcDevice,
    digest_response,
    ha1,
)
from cave_sim.shelly.rpc import load_fixture as _load_fixture

__all__ = [
    "DROP_MODES",
    "FIXTURE_DIR",
    "INITIAL_STATES",
    "INPUT_TYPES",
    "IN_MODES",
    "MODEL",
    "Connection",
    "DropMode",
    "Fixture",
    "InMode",
    "InitialState",
    "InputType",
    "RpcError",
    "ShellyOne",
    "ShellySettings",
    "device_id_for",
    "digest_response",
    "ha1",
    "load_fixture",
]

MODEL: Final = "S4SW-001X16EU"
ID_PREFIX: Final = "shelly1g4"

type InputType = Literal["switch", "button"]
type InMode = Literal["follow", "flip", "detached", "activate", "momentary"]
type InitialState = Literal["off", "on", "restore_last", "match_input"]

INPUT_TYPES: Final = get_args(InputType.__value__)
IN_MODES: Final = get_args(InMode.__value__)
INITIAL_STATES: Final = get_args(InitialState.__value__)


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


def load_fixture(model: str = MODEL, directory: Path = FIXTURE_DIR) -> Fixture:
    """Read ``<directory>/<model>.json`` (the Shelly 1 Gen4's unless another model is named)."""
    return _load_fixture(model, directory)


def device_id_for(mac: str) -> str:
    """The device's ID: ``shelly1g4-`` and the MAC in lower case (the prefix is assumed)."""
    return f"{ID_PREFIX}-{mac.lower()}"


class ShellyOne(ShellyRpcDevice):
    """The device: its relay, its input wired to the door's contact, and its RPC methods."""

    MODEL = MODEL
    ID_PREFIX = ID_PREFIX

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
        super().__init__(
            clock, mac=mac, name=name, password=password, fixture=fixture or load_fixture()
        )
        self.door = door
        self._apply_settings(settings)
        self._raw = door.contact_closed
        door.on_contact_change(self._contact_changed)
        self._power_up()

    # --- what the device knows --------------------------------------------------------------

    @property
    def input_config(self) -> dict[str, Any]:
        return dict(self.config["input:0"])

    def _input_type(self) -> InputType:
        kind = self.config["input:0"]["type"]
        return "button" if kind == "button" else "switch"

    def _active(self) -> bool:
        """The input's logical level: the contact's circuit, inverted if so configured."""
        return self._raw != bool(self.config["input:0"]["invert"])

    def input_state(self) -> bool | None:
        """The input's ``state``: the level for a switch input, ``null`` for a button."""
        return self._active() if self._input_type() == "switch" else None

    def _model_status(self, status: dict[str, Any]) -> None:
        status["input:0"] = {**status.get("input:0", {}), "id": 0, "state": self.input_state()}

    # --- settings ---------------------------------------------------------------------------

    def _apply_settings(self, settings: ShellySettings) -> list[str]:
        """Write the settings into the configuration; return the components that changed."""
        return self._write_config(
            {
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
        )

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
        self._announce(changed)
        if "input:0" in changed:
            self._notify_status({"input:0": {"id": 0, "state": self.input_state()}})
            # The documentation: after `invert` is set, the switch must be toggled once before
            # the state follows. The simulator applies the new level at once (a difference).
            if self._input_type() == before_type == "switch" and self._active() != before_active:
                self._input_level_changed(self._active())
        if self.output and not self.config["switch:0"]["auto_off"]:
            self._clear_auto_off()

    # --- the relay --------------------------------------------------------------------------

    def _relay_closed(self) -> None:
        # Last: the door may move, its contact change, and the input switch the relay again
        # (in_mode follow, flip or activate), which then comes after this change.
        self.door.impulse("relay")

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

    # --- power ------------------------------------------------------------------------------

    def _powered_again(self) -> None:
        self._raw = self.door.contact_closed

    def _initial_output(self, initial_state: str) -> bool:
        if initial_state == "match_input":
            return bool(self.input_state())
        return super()._initial_output(initial_state)

    # --- RPC --------------------------------------------------------------------------------

    def _call_model(self, method: str, params: dict[str, Any]) -> Any:
        if method in ("Input.GetConfig", "Input.GetStatus"):
            self._instance(params)
            if method.endswith("Config"):
                return copy.deepcopy(self.config["input:0"])
            return dict(self.status()["input:0"])
        if method in ("Switch.SetConfig", "Input.SetConfig"):
            return self._set_config(method, params)
        return super()._call_model(method, params)

    def _set_config(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        config = self._config_param(params)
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

    # --- the control API's view -------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """The device's state as the control API shows it."""
        base = self._snapshot()
        return {
            **base,
            "input_state": self.input_state(),
            "settings": {
                "input_type": self.config["input:0"]["type"],
                "input_invert": self.config["input:0"]["invert"],
                "in_mode": self.config["switch:0"]["in_mode"],
                "initial_state": self.config["switch:0"]["initial_state"],
                "auto_off": self.config["switch:0"]["auto_off"],
                "auto_off_delay": self.config["switch:0"]["auto_off_delay"],
            },
            "drop_next_command": self.drop_armed,
        }
