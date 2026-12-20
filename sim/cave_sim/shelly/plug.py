"""A simulated Shelly Plug M Gen3 (S3PL-30110EU) with a lamp behind it: a plug with one relay
(``switch:0``) that measures what it switches, its own button, and LEDs (``plugs_ui``).

What it answers, and where it comes from (all cited in ``sim/README.md``):

* The device's description, configuration and status are the fixture
  ``fixtures/S3PL-30110EU.json``, transcribed from Shelly's API documentation
  (shelly-api-docs.shelly.cloud/gen2: the Shelly Plug M Gen3 page for its components and its
  ``PLUGS_UI`` component; ``Shelly``, ``Sys``, ``WiFi``, ``Cloud``, ``BLE``, ``Mqtt``, ``Ws`` and
  ``Switch`` for their fields). Values the documentation does not give (firmware, application
  name, the ID's prefix, the switch's limits and factory ``initial_state``, the readings of
  voltage and temperature) are assumed and listed in ``sim/README.md``.
* The RPC frames, the authentication, the notifications, the relay's timers, the Wi-Fi and the
  power are what every simulated Shelly shares (:mod:`cave_sim.shelly.rpc`).

The meter, as the ``Switch`` component's status describes it for a switch with power metering:
``apower`` (W), ``voltage`` (V), ``current`` (A), ``aenergy`` (``total`` in Wh, ``by_minute``
in mWh for the last three complete minutes, the 0th the one before ``minute_ts``, the start of
the current minute) and ``temperature`` (``tC``, ``tF``). Behind the relay is a lamp that draws
``power`` watts while the relay is on and nothing while it is off; the energy grows with the
device's clock while it is on. At the start of every minute the device sends the energy
(``NotifyStatus`` with ``aenergy``), and with every change of the relay the whole status of
``switch:0``.

The plug has no ``input`` component. Its own button switches the relay while
``plugs_ui.controls.switch:0.in_mode`` is ``momentary`` (its documented default) and does nothing
while it is ``detached``. ``initial_state`` is ``off``, ``on`` or ``restore_last``: the
documentation's fourth value, ``match_input``, is refused, as the plug has no input (assumed).
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Any, Final, Literal, get_args

from cave_sim.clock import Clock, Timer
from cave_sim.shelly.rpc import ERROR_INVALID_ARGUMENT, Fixture, RpcError, ShellyRpcDevice

MODEL: Final = "S3PL-30110EU"
ID_PREFIX: Final = "shellyplugmg3"

type PlugInitialState = Literal["off", "on", "restore_last"]
type ButtonMode = Literal["momentary", "detached"]
type LedMode = Literal["power", "switch", "off"]

PLUG_INITIAL_STATES: Final = get_args(PlugInitialState.__value__)
BUTTON_MODES: Final = get_args(ButtonMode.__value__)
LED_MODES: Final = get_args(LedMode.__value__)

DEFAULT_LOAD: Final = 7.5  # W: an invented lamp
MAX_LOAD: Final = 3000.0  # W: the plug's rating for a resistive load (concept section 18.1)
VOLTAGE: Final = 230.0  # V: assumed, constant
TEMPERATURE: Final = 28.5  # °C: assumed, constant
MINUTE: Final = 60.0
KEPT_MINUTES: Final = 3


@dataclass(frozen=True)
class PlugSettings:
    """The plug's settings; ``None`` keeps the fixture's (factory) value."""

    initial_state: PlugInitialState | None = None

    def validate(self) -> None:
        """Raise ``ValueError`` for a value the device does not take."""
        if self.initial_state is not None and self.initial_state not in PLUG_INITIAL_STATES:
            raise ValueError(
                f"initial_state must be one of {', '.join(PLUG_INITIAL_STATES)} "
                "(match_input needs an input, which the plug has not)"
            )


def check_load(watts: float) -> None:
    """Raise ``ValueError`` for a lamp the plug cannot carry."""
    if not 0 <= watts <= MAX_LOAD:
        raise ValueError(f"from 0 to {MAX_LOAD:.0f} W, the plug's rating")


class ShellyPlugM(ShellyRpcDevice):
    """The plug, its meter and the lamp behind it."""

    MODEL = MODEL
    ID_PREFIX = ID_PREFIX

    def __init__(
        self,
        clock: Clock,
        *,
        mac: str,
        name: str | None,
        password: str | None = None,
        load: float = DEFAULT_LOAD,
        on: bool = False,
        settings: PlugSettings = PlugSettings(),
        fixture: Fixture | None = None,
    ) -> None:
        settings.validate()
        check_load(load)
        super().__init__(clock, mac=mac, name=name, password=password, fixture=fixture)
        self.load = float(load)
        self.button_presses = 0
        self._energy = 0.0  # Wh
        self._minutes: dict[int, float] = {}  # the start of a minute -> mWh in it
        self._accounted = clock.now()
        self._minute_timer = Timer(clock, self._minute_fired)
        self._write_config({"switch:0": {"initial_state": settings.initial_state}})
        # The relay as the plug has it when the simulation begins: no impulse, nothing sent.
        self.output = on
        self.output_source = "init"
        self._schedule_minute()

    # --- the meter --------------------------------------------------------------------------

    @property
    def apower(self) -> float:
        """What the lamp draws now, in W."""
        return self.load if self.output and self.powered else 0.0

    @property
    def energy(self) -> float:
        """The energy counter's total, in Wh, up to now."""
        self._settle()
        return self._energy

    def _settle(self) -> None:
        """Count the lamp's energy from the last count up to now, minute by minute."""
        now = self._clock.now()
        power = self.apower
        start = self._accounted
        while power and start < now:
            minute = math.floor(start / MINUTE) * MINUTE
            end = min(now, minute + MINUTE)
            watt_hours = power * (end - start) / 3600
            self._energy += watt_hours
            self._minutes[int(minute)] = self._minutes.get(int(minute), 0.0) + watt_hours * 1000
            start = end
        self._accounted = now
        current = int(math.floor(now / MINUTE) * MINUTE)
        for minute in [m for m in self._minutes if m < current - KEPT_MINUTES * MINUTE]:
            del self._minutes[minute]

    def _aenergy(self) -> dict[str, Any]:
        self._settle()
        current = int(math.floor(self._clock.now() / MINUTE) * MINUTE)
        return {
            "total": round(self._energy, 3),
            "by_minute": [
                round(self._minutes.get(current - n * int(MINUTE), 0.0), 3)
                for n in range(1, KEPT_MINUTES + 1)
            ],
            "minute_ts": current,
        }

    def _ret_aenergy(self) -> dict[str, Any]:
        """The returned energy: the meter counts it, and a lamp never gives any back."""
        current = int(math.floor(self._clock.now() / MINUTE) * MINUTE)
        return {"total": 0.0, "by_minute": [0.0] * KEPT_MINUTES, "minute_ts": current}

    def switch_status(self) -> dict[str, Any]:
        status = super().switch_status()
        power = self.apower
        status.update(
            apower=power,
            voltage=VOLTAGE,
            current=round(power / VOLTAGE, 3),
            aenergy=self._aenergy(),
            ret_aenergy=self._ret_aenergy(),
            temperature={"tC": TEMPERATURE, "tF": round(TEMPERATURE * 9 / 5 + 32, 1)},
        )
        return status

    def _schedule_minute(self) -> None:
        now = self._clock.now()
        self._minute_timer.start((math.floor(now / MINUTE) + 1) * MINUTE - now)

    def _minute_fired(self) -> None:
        self._notify_status({"switch:0": {"id": 0, "aenergy": self._aenergy()}})
        self._schedule_minute()

    def _before_output_change(self) -> None:
        self._settle()

    def _power_lost(self) -> None:
        self._minute_timer.cancel()

    def _powered_again(self) -> None:
        # Nothing was counted meanwhile: the relay is off until initial_state sets it, and the
        # count is settled, from then on, before it goes on.
        self._schedule_minute()

    def stop(self) -> None:
        """Cancel the device's timers, at the simulator's end."""
        self._minute_timer.cancel()
        self._timer.cancel()
        self._reboot.cancel()

    # --- the button and the settings --------------------------------------------------------

    @property
    def button_mode(self) -> ButtonMode:
        mode = self.config["plugs_ui"]["controls"]["switch:0"]["in_mode"]
        return "detached" if mode == "detached" else "momentary"

    def press_button(self) -> None:
        """A person presses the plug's own button: the relay toggles, unless the button is
        detached. Without power the button does nothing."""
        if not self.powered:
            return
        self.button_presses += 1
        if self.button_mode == "momentary":
            # Assumed: the status names the button as the source of the change.
            self._set_output(not self.output, "button")

    def configure(self, settings: PlugSettings) -> None:
        """Change settings, as the owner does in the plug's web page; a changed component
        emits ``config_changed``, on which Home Assistant reloads the entry."""
        settings.validate()
        changed = self._write_config({"switch:0": {"initial_state": settings.initial_state}})
        if changed:
            self._announce(changed)

    # --- RPC --------------------------------------------------------------------------------

    def _call_model(self, method: str, params: dict[str, Any]) -> Any:
        if method == "Switch.SetConfig":
            config = self._config_param(params)
            unknown = set(config) - {"initial_state", "id"}
            if unknown:
                raise RpcError(
                    ERROR_INVALID_ARGUMENT, f"not simulated: {', '.join(sorted(unknown))}"
                )
            try:
                self.configure(PlugSettings(initial_state=config.get("initial_state")))
            except ValueError as error:
                raise RpcError(ERROR_INVALID_ARGUMENT, str(error)) from None
            return {"restart_required": False}
        if method == "PLUGS_UI.GetConfig":
            return copy.deepcopy(self.config["plugs_ui"])
        if method == "PLUGS_UI.GetStatus":
            return {}
        if method == "PLUGS_UI.SetConfig":
            return self._plugs_ui_set_config(params)
        return super()._call_model(method, params)

    def _plugs_ui_set_config(self, params: dict[str, Any]) -> dict[str, Any]:
        config = params.get("config")
        if not isinstance(config, dict):
            raise RpcError(ERROR_INVALID_ARGUMENT, "Argument 'config' must be an object")
        merged = copy.deepcopy(self.config["plugs_ui"])
        _merge(merged, config, "config")
        if merged["leds"]["mode"] not in LED_MODES:
            raise RpcError(ERROR_INVALID_ARGUMENT, f"leds.mode: one of {', '.join(LED_MODES)}")
        if merged["controls"]["switch:0"]["in_mode"] not in BUTTON_MODES:
            raise RpcError(
                ERROR_INVALID_ARGUMENT,
                f"controls.switch:0.in_mode: one of {', '.join(BUTTON_MODES)}",
            )
        if merged != self.config["plugs_ui"]:
            self.config["plugs_ui"] = merged
            self._announce(["plugs_ui"])
        return {"restart_required": False}

    # --- the control API's view -------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """The plug's state as the control API shows it."""
        return {
            **self._snapshot(),
            "power": self.apower,
            "energy": round(self.energy, 3),
            "load": self.load,
            "initial_state": self.config["switch:0"]["initial_state"],
            "button": self.button_mode,
            "button_presses": self.button_presses,
        }


def _merge(target: dict[str, Any], change: dict[str, Any], where: str) -> None:
    """Merge ``change`` into ``target``; a key ``target`` does not have is refused."""
    for key, value in change.items():
        if key not in target:
            raise RpcError(ERROR_INVALID_ARGUMENT, f"{where}.{key}: not simulated")
        if isinstance(target[key], dict):
            if not isinstance(value, dict):
                raise RpcError(ERROR_INVALID_ARGUMENT, f"{where}.{key}: an object")
            _merge(target[key], value, f"{where}.{key}")
        else:
            target[key] = value
